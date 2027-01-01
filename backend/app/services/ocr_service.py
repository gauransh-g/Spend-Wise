"""Receipt OCR: image/PDF → text (Tesseract) → structured fields (line-based parser)."""
import re
from datetime import date
from io import BytesIO
from typing import Any

import pytesseract
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import today
from app.services.ml_service import categorize

_CURRENCY = r'(?:₹|rs\.?|inr|usd|\$)'
_NUM = r'((?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d{1,2})?)'

_AMOUNT_WITH_SYMBOL = re.compile(rf'{_CURRENCY}\s*{_NUM}', re.IGNORECASE)
_DECIMAL_AMOUNT = re.compile(r'\b(?:\d{1,3}(?:,\d{2,3})*|\d+)\.\d{2}\b')
_TRAILING_AMOUNT = re.compile(rf'(?:{_CURRENCY}\s*)?{_NUM}\s*$', re.IGNORECASE)
_DATE = re.compile(r'(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})')

_HEADER_METADATA_RE = re.compile(
    r'\b(?:phone|tel|mob|mobile|fax|gstin|tax\s+invoice|invoice\s+no|bill\s+no|bill\s+date|invoice\s+date|store\s+code|store\s*:|cashier|pos\s*:|pos\s*#|'
    r'sr\s+no|s\.no|item\s+description|item\s+name|hsn|hsn\s+code|mrp|amount\s*\(|survey\s+no|plot\s+no|floor|'
    r'avenue\s+supermarts|payment\s+mode|upi|transaction\s+id|upi\s+txn\s+id|paid\s+amount|thank\s+you|visit\s+us|save\s+money|'
    r'total\s+items|taxable\s+amount|rounded\s+off|amount\s+payable|grand\s+total|subtotal|sub\s+total|discount|cgst|sgst|igst|vat|tax|shipping|rupees)\b',
    re.IGNORECASE
)

_TOTAL_RE = re.compile(
    r'\b(?:amount\s+payable|paid\s+amount|grand\s+total|net\s+payable|amount\s+due|total\s+amount|bill\s+amount|net\s+amount|net\s+total|total\s+expense|to\s+pay)\b'
    r'|^\s*(?:grand\s+)?total\b[\s:]*(?:₹|rs\.?|inr|usd|\$|\d)',
    re.IGNORECASE
)

_TAX_RE = re.compile(
    r'\b(?:gst|cgst|sgst|igst|vat|tax|sales\s+tax|service\s+charge|service\s+tax|cess)\b',
    re.IGNORECASE
)


def _parse_valid_date(raw: str) -> str | None:
    """Accepts YYYY-MM-DD and day-first DD-MM-YYYY / DD-MM-YY; rejects impossible and future dates."""
    p1, p2, p3 = (int(p) for p in re.split(r'[-/]', raw))
    y, m, d = (p1, p2, p3) if p1 > 1000 else (p3 if p3 > 1000 else 2000 + p3, p2, p1)
    try:
        parsed = date(y, m, d)
    except ValueError:
        return None
    return parsed.isoformat() if date(2000, 1, 1) <= parsed <= today() else None


def _to_float(raw: str) -> float | None:
    try:
        val = float(raw.replace(',', ''))
        if 0 <= val <= 10_000_000:
            return val
    except (ValueError, TypeError):
        pass
    return None


def _amounts_in_line(line: str) -> list[float]:
    if _HEADER_METADATA_RE.search(line) and not _TOTAL_RE.search(line) and not _TAX_RE.search(line):
        return []

    found: list[float] = []
    for m in _AMOUNT_WITH_SYMBOL.finditer(line):
        v = _to_float(m.group(1))
        if v is not None:
            found.append(v)
    if found:
        return found

    for m in _DECIMAL_AMOUNT.finditer(line):
        v = _to_float(m.group(0))
        if v is not None:
            found.append(v)
    if found:
        return found

    if _DATE.search(line) and not re.search(_CURRENCY, line, re.I):
        return []
    m = _TRAILING_AMOUNT.search(line.strip())
    if m:
        v = _to_float(m.group(1))
        if v is not None:
            found.append(v)

    return found


def _is_total_line(line: str) -> bool:
    return bool(_TOTAL_RE.search(line.strip())) and not re.search(r'sub\s?total|taxable amount', line, re.I)


def _is_tax_line(line: str) -> bool:
    lower = line.lower()
    return bool(_TAX_RE.search(lower)) and not re.search(r'total|payable|paid amount|invoice|taxable', lower)


def _parse_item(line: str) -> dict[str, Any] | None:
    if _HEADER_METADATA_RE.search(line):
        return None

    cleaned = re.sub(r'(?<![\d.,₹])\b\d{4,8}\b(?![.,]\d)', '', line)  # HSN codes
    amounts = _amounts_in_line(cleaned) or _amounts_in_line(line)
    if not amounts or amounts[-1] <= 0:
        return None
    total = amounts[-1]

    # "x2" / "2 x" as its own token, so "Max 500" or "500mg" aren't read as quantities
    m = re.search(r'(?:^|\s)[x×]\s?(\d{1,3}(?:\.\d+)?)\b(?!\.\d)', cleaned, re.I) or \
        re.search(r'(?:^|\s)(\d{1,3})\s?[x×](?=\s)', cleaned, re.I)
    qty = float(m.group(1)) if m else 1.0
    if m and qty > 0:
        unit = round(total / qty, 2)
    elif len(amounts) > 1 and 0 < amounts[-2] <= total:
        unit = amounts[-2]
        qty = round(total / unit, 2)
    else:
        unit = total

    name = re.sub(r'^\W+', '', cleaned)
    name = re.sub(r'^\d{1,2}[.)]?\s+', '', name)
    if m:
        name = name.replace(m.group(0), ' ', 1)
    name = re.split(rf'\s@|\s{_CURRENCY}\s*\d', name, maxsplit=1, flags=re.I)[0]
    name = _DECIMAL_AMOUNT.sub('', name)
    name = re.sub(rf'(?:\s+{_NUM})+\s*$', '', name)
    name = re.sub(r'\s{2,}', ' ', name).strip(' -:|.,')
    if len(re.findall(r'[A-Za-z]', name)) < 2:
        return None
    return {"name": name[:200], "quantity": qty or 1.0, "unit_price": unit, "total_price": total}


def parse_receipt_text(raw_text: str) -> dict[str, Any]:
    """Parse receipt text into merchant, date, items, tax and total, with warnings for anything doubtful."""
    lines = [line.strip() for line in (raw_text or '').splitlines() if line.strip()]
    warnings: list[str] = []

    merchant = ""
    for line in lines[:5]:
        cleaned = re.sub(r'^\W+', '', line)
        if len(re.findall(r'[A-Za-z]', cleaned)) >= 3 and not (
                _DATE.search(cleaned) or _HEADER_METADATA_RE.search(cleaned) or _is_total_line(cleaned)):
            merchant = (re.split(r'\s[-|]\s|\|| Order #', cleaned)[0].strip() or cleaned)[:200]
            break
    if not merchant:
        merchant = "Unknown merchant"
        warnings.append("The merchant name could not be read.")

    found_date: str | None = None
    tax = total = printed_subtotal = discount = 0.0
    payable_seen = False
    items: list[dict[str, Any]] = []
    for line in lines:
        lower = line.lower()
        if not found_date:
            for m in _DATE.finditer(line):
                found_date = found_date or _parse_valid_date(m.group(1))
        amounts = _amounts_in_line(line)
        if re.search(r'sub\s?total', lower):
            # "Subtotal" lines are metadata to _amounts_in_line, so read the trailing amount directly.
            m = _TRAILING_AMOUNT.search(line)
            printed_subtotal = (_to_float(m.group(1)) or 0.0) if m else 0.0
        elif 'discount' in lower:
            m = _TRAILING_AMOUNT.search(line)
            discount = (_to_float(m.group(1)) or 0.0) if m else 0.0
        elif _is_tax_line(line) and amounts:
            tax += amounts[-1]
        elif _is_total_line(line) and amounts:
            payable = 'payable' in lower or 'paid amount' in lower  # the final figure, after rounding off
            if payable or (not payable_seen and 'grand' in lower) or not total:
                total = amounts[-1]
            payable_seen = payable_seen or payable
        elif item := _parse_item(line):
            items.append(item)

    item_sum = round(sum(i["total_price"] for i in items), 2)
    tax = round(tax, 2)
    if total and item_sum and total > 2.5 * item_sum:
        # Tesseract often reads "₹" as a leading digit, e.g. ₹1,155 → 21,155.
        digits = f"{total:.2f}"
        trimmed = _to_float(digits[1:]) or 0.0
        if digits[0] in '2z7' and abs(trimmed - item_sum) <= 0.3 * item_sum:
            total = trimmed
            warnings.append("The total looked misread, so it was corrected to match the items. Please check it.")
    if not total:
        total = item_sum
        if total:
            warnings.append("No total line was found, so this is the sum of the items.")
        else:
            warnings.append("No amounts could be read.")
    elif items and not any(abs(item_sum + extra - discount - total) <= max(2.0, 0.02 * total) for extra in (0, tax)):
        warnings.append("The items don't add up to the total, so some lines may be missing or misread.")
    if tax >= total:
        tax = 0.0
    if not found_date:
        warnings.append("No date was found, so today's date is used.")

    return {
        "merchant": merchant,
        "date": found_date or today().isoformat(),
        "date_found": bool(found_date),
        "subtotal": printed_subtotal or round(total - tax, 2),
        "tax": tax,
        "total": round(total, 2),
        "category": categorize(merchant, " ".join(i["name"] for i in items))[0],
        "items": items,
        "warnings": warnings,
    }


class UnreadableFile(Exception):
    """The upload isn't an image or PDF we can open."""


MAX_PIXELS = 40_000_000
MAX_PDF_PAGES = 3


def _ocr(image: Image.Image) -> str:
    image = ImageOps.exif_transpose(image).convert("L")  # phone photos store rotation in EXIF
    longest = max(image.size)
    if longest < 1600:  # Tesseract wants roughly 300 dpi
        image = image.resize([round(s * 1600 / longest) for s in image.size], Image.Resampling.LANCZOS)
    elif longest > 3000:
        image.thumbnail((3000, 3000))
    return pytesseract.image_to_string(ImageOps.autocontrast(image), config="--psm 6", timeout=90)


def extract_text(data: bytes) -> str:
    if data.startswith(b"%PDF"):
        import pypdfium2 as pdfium
        try:
            pdf = pdfium.PdfDocument(data)
            pages = [pdf[i] for i in range(min(len(pdf), MAX_PDF_PAGES))]
            text = "\n".join(p.get_textpage().get_text_range() for p in pages)
            if len(text.strip()) > 20:  # digital PDF: no OCR needed
                return text
            return "\n".join(_ocr(p.render(scale=min(2.5, 3000 / max(p.get_size()))).to_pil()) for p in pages)
        except pdfium.PdfiumError as e:
            raise UnreadableFile("This PDF could not be opened.") from e
    try:
        image = Image.open(BytesIO(data))
        if image.width * image.height > MAX_PIXELS:
            raise UnreadableFile("This image is too large. Please use one under 40 megapixels.")
        return _ocr(image)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as e:
        if isinstance(e, pytesseract.TesseractNotFoundError):
            raise
        raise UnreadableFile("This file could not be read as an image.") from e
