import json

import pytesseract
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.auth import get_current_user
from app.api.transactions import add_transaction
from app.core.config import settings
from app.core.database import get_db
from app.core.rate_limit import check_rate
from app.models.models import Receipt, User
from app.schemas.schemas import ReceiptOut, TransactionCreate, TransactionOut
from app.services import finance
from app.services.ocr_service import UnreadableFile, extract_text, parse_receipt_text

router = APIRouter(prefix="/receipts", tags=["Receipt OCR"])


def to_out(r: Receipt) -> dict:
    return {"id": r.id, "filename": r.filename, "status": r.status, "transaction_id": r.transaction_id, "raw_text": r.raw_text,
            "parsed": json.loads(r.parsed), "created_at": r.created_at}


def get_owned(db: Session, user: User, receipt_id: str, lock: bool = False) -> Receipt:
    q = select(Receipt).where(Receipt.id == receipt_id, Receipt.user_id == user.id)
    receipt = db.scalar(q.with_for_update() if lock else q)
    if not receipt:
        raise HTTPException(404, "Receipt not found")
    return receipt


@router.post("/scan", response_model=ReceiptOut, status_code=201)
def scan_receipt(file: UploadFile | None = File(None), raw_text: str = Form("", max_length=20_000),
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Read a receipt into a draft. Nothing is added to the user's transactions until they confirm it."""
    check_rate(f"scan:{user.id}", 30, 600)
    text = raw_text.strip()
    if file and not text:
        limit = settings.MAX_UPLOAD_MB * 1024 * 1024
        data = file.file.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(413, f"Files can be up to {settings.MAX_UPLOAD_MB} MB")
        try:
            text = extract_text(data).strip()
        except UnreadableFile as e:
            raise HTTPException(415, str(e)) from e
        except pytesseract.TesseractNotFoundError as e:
            raise HTTPException(503, "Image scanning isn't available on this server. Paste the receipt text instead.") from e
        except RuntimeError as e:  # Tesseract failed or timed out
            raise HTTPException(422, "The image could not be read. Try a clearer photo, or paste the text.") from e
    if not text:
        raise HTTPException(422, "No text was found. Try a sharper, well-lit photo, or paste the receipt text.")

    parsed = parse_receipt_text(text.replace("\x00", ""))  # Postgres rejects NUL characters
    past = finance.merchant_history(db, user).get(parsed["merchant"].lower())
    parsed["category"] = past or parsed["category"]
    receipt = Receipt(user_id=user.id, filename=(file.filename or "")[:255] if file else None, merchant=parsed["merchant"],
                      total=parsed["total"], raw_text=text.replace("\x00", ""), parsed=json.dumps(parsed, ensure_ascii=False))
    db.add(receipt)
    db.commit()
    return to_out(receipt)


@router.post("/{receipt_id}/confirm", response_model=TransactionOut, status_code=201)
def confirm_receipt(receipt_id: str, data: TransactionCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Save the reviewed (and possibly corrected) receipt as one expense."""
    receipt = get_owned(db, user, receipt_id, lock=True)
    if receipt.status == "saved":
        raise HTTPException(409, "This receipt has already been saved")
    tx = add_transaction(db, user, data)
    receipt.transaction_id, receipt.status = tx.id, "saved"
    receipt.merchant, receipt.total = tx.merchant, tx.amount
    db.commit()
    return tx


@router.get("/", response_model=list[ReceiptOut])
def list_receipts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [to_out(r) for r in db.scalars(select(Receipt).where(Receipt.user_id == user.id).order_by(Receipt.created_at.desc()).limit(20))]


@router.delete("/{receipt_id}", status_code=204)
def delete_receipt(receipt_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Removes the scan only; a transaction saved from it stays."""
    db.delete(get_owned(db, user, receipt_id))
    db.commit()
    return Response(status_code=204)
