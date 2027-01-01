import io
import random
import shutil
from datetime import date, timedelta

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.services.insight_service import money
from app.services.ml_service import Tx, categorize, detect_anomalies, detect_recurring, forecast_cash_flow
from app.services.ocr_service import extract_text, parse_receipt_text
from app.services.split_service import equal_split, simplify_debts

NOW = date(2026, 6, 15)


def tx(day, amount, merchant="Shop", category="Shopping", kind="expense"):
    return Tx(f"{merchant}{day}{amount}", day, amount, kind, merchant, category)


def test_equal_split_never_loses_a_paisa():
    assert list(equal_split(100, ["a", "b", "c"]).values()) == [33.34, 33.33, 33.33]
    assert round(sum(equal_split(0.05, list("abcdefg")).values()), 2) == 0.05


def test_simplified_payments_clear_all_balances():
    rng = random.Random(1)
    for _ in range(200):
        net = {str(i): rng.randint(-10000, 10000) for i in range(rng.randint(1, 9))}
        net["last"] = -sum(net.values())
        payments = simplify_debts(net)
        assert len(payments) <= len(net) - 1
        for payer, payee, amount in payments:
            net[payer] += round(amount * 100)
            net[payee] -= round(amount * 100)
        assert not any(net.values())


@pytest.mark.parametrize("merchant,note,expected", [
    ("UBER TRIP", "", "Transport"), ("Hot Chocolate Cafe", "", "Food"),  # "chocolate" contains "ola"
    ("Spotify Premium", "", "Entertainment"), ("Corner Shop", "doctor visit", "Healthcare"), ("xqzv", "", "Other")])
def test_categorize(merchant, note, expected):
    assert categorize(merchant, note)[0] == expected


def test_recurring_needs_a_steady_rhythm_and_amount():
    monthly = [tx(date(2026, m, 12), 649, "Netflix") for m in range(1, 7)]
    assert [(r["merchant"], r["frequency"], r["next_date"]) for r in detect_recurring(monthly, NOW)] == [("Netflix", "monthly", date(2026, 7, 12))]
    assert detect_recurring([tx(date(2026, m, 12), a) for m, a in ((3, 100), (4, 900), (5, 2500))], NOW) == []
    assert detect_recurring(monthly[:3], NOW) == []  # lapsed in March


def test_anomalies_find_the_outlier_and_nothing_in_steady_data():
    steady = [tx(NOW - timedelta(days=i), 100 + i % 7 * 5, f"S{i}") for i in range(30)]
    assert detect_anomalies(steady, NOW) == []
    found = detect_anomalies([*steady, tx(NOW, 5000, "Big")], NOW)
    assert [a["merchant"] for a in found] == ["Big"]


def test_forecast_learns_weekday_pattern_and_schedules_bills():
    rng = random.Random(3)
    txs = [tx(d, (900 if d.weekday() >= 5 else 100) * rng.uniform(.9, 1.1), f"M{i % 40}", "Food")
           for i in range(1, 120) for d in [NOW - timedelta(days=i)]]
    txs += [tx(date(2026, m, 1), 50000, "Job", "Income", "income") for m in range(2, 7)]
    txs += [tx(date(2026, m, 3), 20000, "Rent", "Bills") for m in range(2, 7)]
    f = forecast_cash_flow(10000, txs, NOW)
    assert f["method"] == "regression" and f["backtest"]["regression_mae"] < f["backtest"]["average_mae"]
    by_day = {p["date"]: p for p in f["points"]}
    assert by_day[date(2026, 7, 1)]["income"] == 50000 and by_day[date(2026, 7, 3)]["expenses"] > 20000
    weekend = [p["expenses"] for d, p in by_day.items() if d.weekday() >= 5 and p["expenses"] < 5000]
    weekday = [p["expenses"] for d, p in by_day.items() if d.weekday() < 5 and p["expenses"] < 5000]
    assert min(weekend) > 3 * max(weekday)
    assert f["points"][-1]["high"] - f["points"][-1]["low"] > f["points"][0]["high"] - f["points"][0]["low"]


def test_forecast_without_history_stays_flat():
    f = forecast_cash_flow(500, [], NOW, 10)
    assert f["method"] == "average" and {p["balance"] for p in f["points"]} == {500}


def test_money_uses_indian_grouping():
    assert (money(1234567.5, "INR"), money(-950, "INR"), money(1234567, "USD")) == ("₹12,34,567.50", "-₹950", "$1,234,567")


DMART = """DMart Ready
Avenue Supermarts Ltd.
Phone: 020 6647 1888
TAX INVOICE
Bill No : DRPN240812001234  Store Code : 10023
Bill Date : 12-08-2024 18:42  Store : Viman Nagar, Pune
Sr No. Item Description HSN Qty MRP (₹) Amount (₹)
1 Daawat Rozana Basmati Rice 1kg 10063020 1 120.00 120.00
2 Amul Gold Milk 1L 04012010 2 64.00 128.00
3 Surf Excel Matic Top Load 1kg 34022020 1 270.00 270.00
Total Items: 3
Subtotal 518.00
Discount -0.00
Taxable Amount 518.00
CGST (2.5%) 12.95
SGST (2.5%) 12.95
Grand Total ₹543.90
Rounded Off 0.10
Amount Payable ₹544.00
Payment Mode : UPI
Paid Amount : ₹544.00"""


def test_parse_supermarket_invoice():
    r = parse_receipt_text(DMART)
    assert (r["merchant"], r["date"], r["total"], r["tax"], r["subtotal"]) == ("DMart Ready", "2024-08-12", 544, 25.9, 518)
    assert [(i["name"], i["quantity"], i["unit_price"], i["total_price"]) for i in r["items"]] == [
        ("Daawat Rozana Basmati Rice 1kg", 1, 120, 120), ("Amul Gold Milk 1L", 2, 64, 128), ("Surf Excel Matic Top Load 1kg", 1, 270, 270)]
    assert r["warnings"] == []


def test_parse_short_receipts():
    r = parse_receipt_text("Zomato - Food & Dining\nChicken Biryani x2 ₹480\nPaneer Tikka x1 ₹220\nDelivery ₹40\nGST ₹15\nTotal: ₹755")
    assert (r["merchant"], r["total"], r["tax"], r["category"]) == ("Zomato", 755, 15, "Food")
    assert r["items"][0] == {"name": "Chicken Biryani", "quantity": 2, "unit_price": 240, "total_price": 480}
    fuel = parse_receipt_text("BPCL Fuel Station\nPetrol 8L @ ₹106.19/L ₹849\nTotal: ₹849")
    assert fuel["items"][0]["name"] == "Petrol 8L" and fuel["category"] == "Transport"


def test_parse_flags_doubtful_results():
    misread = parse_receipt_text("Shop\nRice 1,100.00\nAmount Payable 21,155.00")
    assert misread["total"] == 1155 and any("misread" in w for w in misread["warnings"])
    missing = parse_receipt_text("Shop\nRice 300.00\nGrand Total 1000.00")
    assert missing["total"] == 1000 and any("don't add up" in w for w in missing["warnings"])
    assert any("No amounts" in w for w in parse_receipt_text("hello there")["warnings"])


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract isn't installed")
def test_ocr_reads_a_rendered_receipt_and_a_scanned_pdf():
    image = Image.new("RGB", (700, 420), "white")
    text = "STARBUCKS COFFEE\nDate: 12-03-2026\nCaffe Latte 250.00\nBlueberry Muffin 180.00\nGST 21.50\nTotal 451.50"
    ImageDraw.Draw(image).multiline_text((30, 30), text, fill="black", font=ImageFont.load_default(36), spacing=18)
    for fmt in ("JPEG", "PDF"):
        buf = io.BytesIO()
        image.save(buf, format=fmt)
        r = parse_receipt_text(extract_text(buf.getvalue()))
        assert (r["merchant"].upper(), r["date"], r["total"], r["tax"], r["category"]) == ("STARBUCKS COFFEE", "2026-03-12", 451.5, 21.5, "Food")
        assert [i["total_price"] for i in r["items"]] == [250, 180]
