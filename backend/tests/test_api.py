from datetime import timedelta

import pytest

from app.core.config import Settings, today
from tests.conftest import API, Api


def test_everything_needs_a_login(client):
    for path in ("/auth/me", "/transactions/", "/groups/", "/receipts/", "/intelligence/forecast", "/copilot/status"):
        assert client.get(API + path).status_code == 401


def test_password_change_signs_out_old_sessions(client, api):
    api("POST", "/auth/change-password", 400, json={"current_password": "wrong", "new_password": "another-pass"})
    new = api("POST", "/auth/change-password", json={"current_password": "correct-horse", "new_password": "another-pass"})
    api("GET", "/auth/me", 401)
    Api(client, new)("GET", "/auth/me")
    login = {"username": api.user["email"].upper(), "password": "another-pass"}
    assert client.post(f"{API}/auth/token", data=login).status_code == 200
    assert client.post(f"{API}/auth/token", data={**login, "password": "correct-horse"}).status_code == 401


def test_register_rejects_duplicates_and_weak_passwords(client, api):
    body = {"email": api.user["email"].upper(), "password": "correct-horse", "full_name": "X"}
    assert client.post(f"{API}/auth/register", json=body).status_code == 409
    assert client.post(f"{API}/auth/register", json={**body, "email": "a@example.com", "password": "short"}).status_code == 422


def test_production_refuses_the_dev_secret():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(ENVIRONMENT="production", SECRET_KEY="dev-only-secret-do-not-use-in-production")
    assert Settings(DATABASE_URL="postgres://u:p@h/db").DATABASE_URL == "postgresql+psycopg://u:p@h/db"


def test_balance_follows_create_edit_and_delete(api):
    tx = api("POST", "/transactions/", 201, json={"merchant": "Salary", "amount": 1000, "transaction_type": "income"})
    assert tx["category_name"] == "Income"
    food = api("POST", "/transactions/", 201, json={"merchant": "Swiggy", "amount": 250.5})
    assert food["category_name"] == "Food" and api.balance() == 749.5
    api("PUT", f"/transactions/{food['id']}", json={"merchant": "Swiggy", "amount": 100})
    assert api.balance() == 900
    api("DELETE", f"/transactions/{food['id']}", 204)
    assert api.balance() == 1000


@pytest.mark.parametrize("bad", [{"amount": 0}, {"amount": -5}, {"merchant": "  "}, {"transaction_type": "gift"},
                                 {"transaction_date": (today() + timedelta(days=5)).isoformat()}])
def test_invalid_transactions_are_rejected(api, bad):
    api("POST", "/transactions/", 422, json={"merchant": "Shop", "amount": 10, **bad})
    assert api.balance() == 0


def test_auto_category_learns_from_the_user(api):
    cats = api.categories()
    api("POST", "/transactions/", 201, json={"merchant": "Zorblax", "amount": 10, "category_id": cats["Healthcare"]})
    assert api("POST", "/transactions/", 201, json={"merchant": "zorblax", "amount": 12})["category_name"] == "Healthcare"


def test_users_cannot_touch_each_others_data(api, new_user):
    other = new_user("Mallory")
    tx = api("POST", "/transactions/", 201, json={"merchant": "Cafe", "amount": 50})
    body = {"merchant": "x", "amount": 1}
    other("PUT", f"/transactions/{tx['id']}", 404, json=body)
    other("DELETE", f"/transactions/{tx['id']}", 404)
    other("POST", "/transactions/", 404, json={**body, "category_id": api.categories()["Food"]})
    other("POST", "/transactions/", 404, json={**body, "account_id": tx["account_id"]})
    other("PUT", "/intelligence/budgets", 404, json={"category_id": api.categories()["Food"], "amount_limit": 5})
    assert len(other("GET", "/transactions/categories")) == 8

    group = api("POST", "/groups/", 201, json={"name": "Flat", "member_names": ["Ben"]})
    seats = [m["id"] for m in group["members"]]
    other("GET", f"/groups/{group['id']}", 404)
    other("DELETE", f"/groups/{group['id']}", 404)
    other("POST", f"/groups/{group['id']}/expenses", 404, json={"paid_by": seats[0], "amount": 5, "description": "x"})
    other("POST", f"/groups/{group['id']}/settlements", 404, json={"payer_id": seats[0], "payee_id": seats[1], "amount": 5})
    receipt = api("POST", "/receipts/scan", 201, data={"raw_text": "Cafe Mocha\nLatte 220\nTotal 220"})
    other("POST", f"/receipts/{receipt['id']}/confirm", 404, json=body)


def test_list_filters_and_totals(api):
    for i in range(5):
        api("POST", "/transactions/", 201, json={"merchant": f"Cafe {i}", "amount": 10})
    api("POST", "/transactions/", 201, json={"merchant": "100% Wool", "amount": 99})
    page = api("GET", "/transactions/?search=cafe&limit=2")
    assert (len(page["items"]), page["total"], page["expenses"]) == (2, 5, 50)
    assert api("GET", "/transactions/?search=%25")["total"] == 1  # % is literal, not a wildcard


def test_budgets_are_saved_and_unique_per_category(api):
    food = api.categories()["Food"]
    api("POST", "/transactions/", 201, json={"merchant": "Zomato", "amount": 300})
    api("PUT", "/intelligence/budgets", json={"category_id": food, "amount_limit": 1000})
    budgets = api("PUT", "/intelligence/budgets", json={"category_id": food, "amount_limit": 600})
    assert len(budgets) == 1 and budgets[0]["percentage"] == 50
    api("DELETE", f"/intelligence/budgets/{budgets[0]['id']}", 204)
    assert api("GET", "/intelligence/budgets") == []


def test_group_expenses_settlement_and_invite(api, new_user):
    group = api("POST", "/groups/", 201, json={"name": "Trip", "member_names": ["Ben", "Cy"]})
    url, (me, ben, cy) = f"/groups/{group['id']}", [m["id"] for m in group["members"]]
    g = api("POST", f"{url}/expenses", 201, json={"paid_by": me, "amount": 100, "description": "Dinner"})
    assert g["balances"] == {me: 66.66, ben: -33.33, cy: -33.33}
    custom = {"paid_by": ben, "amount": 90, "description": "Cab", "splits": [{"member_id": me, "amount_owed": 60}, {"member_id": ben, "amount_owed": 30}]}
    api("POST", f"{url}/expenses", 422, json={**custom, "amount": 91})
    g = api("POST", f"{url}/expenses", 201, json=custom)
    assert round(sum(g["balances"].values()), 2) == 0
    while g["suggested"]:
        p = g["suggested"][0]
        pay = {k: p[k] for k in ("payer_id", "payee_id", "amount")}
        g = api("POST", f"{url}/settlements", 201, json=pay)
        api("POST", f"{url}/settlements", 409, json=pay)  # a double click doesn't pay twice
    assert set(g["balances"].values()) == {0}

    friend = new_user("Benjamin")
    friend("POST", "/groups/join", 404, json={"invite_code": "nope"})
    preview = friend("GET", f"/groups/invite/{group['invite_code']}")
    assert [m["name"] for m in preview["open_seats"]] == ["Ben", "Cy"]
    joined = friend("POST", "/groups/join", json={"invite_code": group["invite_code"], "member_id": ben})
    assert joined["my_member_id"] == ben and len(joined["members"]) == 3
    friend("POST", "/groups/join", 409, json={"invite_code": group["invite_code"]})
    friend(*("DELETE", url), 403)
    new_user("Late")("POST", "/groups/join", 409, json={"invite_code": group["invite_code"], "member_id": ben})


def test_deleting_an_account_keeps_shared_groups_intact(api, new_user):
    friend = new_user("Dee")
    group = api("POST", "/groups/", 201, json={"name": "Shared"})
    friend("POST", "/groups/join", json={"invite_code": group["invite_code"]})
    api("POST", f"/groups/{group['id']}/expenses", 201, json={"paid_by": group["my_member_id"], "amount": 80, "description": "Gas"})
    api("POST", "/transactions/", 201, json={"merchant": "Cafe", "amount": 50})
    api("POST", "/auth/delete-account", 400, json={"password": "wrong"})
    api("POST", "/auth/delete-account", 204, json={"password": "correct-horse"})
    api("GET", "/auth/me", 401)
    left = friend("GET", f"/groups/{group['id']}")
    assert left["suggested"][0]["amount"] == 40 and left["members"][0]["user_id"] is None


def test_receipt_is_a_draft_until_confirmed_once(api):
    r = api("POST", "/receipts/scan", 201, data={"raw_text": "Cafe Mocha\nLatte Rs 220\nMuffin Rs 90\nTotal Rs 310"})
    assert r["status"] == "draft" and r["parsed"]["total"] == 310
    assert api("GET", "/transactions/")["total"] == 0
    body = {"merchant": "Cafe Mocha", "amount": 310}
    api("POST", f"/receipts/{r['id']}/confirm", 201, json=body)
    api("POST", f"/receipts/{r['id']}/confirm", 409, json=body)
    assert api("GET", "/transactions/")["total"] == 1 and api.balance() == -310


def test_unreadable_receipts_report_an_error_instead_of_inventing_one(api):
    api("POST", "/receipts/scan", 422)
    api("POST", "/receipts/scan", 415, files={"file": ("x.jpg", b"not an image", "image/jpeg")})
    api("POST", "/receipts/scan", 415, files={"file": ("x.pdf", b"%PDF-1.4 broken", "application/pdf")})
    api("POST", "/receipts/scan", 413, files={"file": ("x.jpg", b"0" * (8 * 1024 * 1024 + 1), "image/jpeg")})
    assert api("GET", "/receipts/") == []


def test_csv_round_trip_and_bank_format(api, new_user):
    bank = ("Txn Date,Narration,Withdrawal Amt.,Deposit Amt.\n05/01/2026,SWIGGY ORDER,\"1,250.50\",\n06/01/2026,ACME SALARY,,50000\n"
            "07/01/2026,Chai,20,\n07/01/2026,Chai,20,\nbad,Row,1,\n")
    files = {"file": ("bank.csv", bank.encode(), "text/csv")}
    res = api("POST", "/transactions/import/csv", files=files)
    assert res["imported"] == 4 and len(res["errors"]) == 1
    assert api.balance() == round(50000 - 1250.5 - 40, 2)
    assert api("POST", "/transactions/import/csv", files=files)["skipped"] == 4
    api("POST", "/transactions/", 201, json={"merchant": "=cmd()", "amount": 5})
    exported = api("GET", "/transactions/export/csv").content
    assert b"'=cmd()" in exported
    other = new_user()
    assert other("POST", "/transactions/import/csv", files={"file": ("e.csv", exported, "text/csv")})["imported"] == 5
    assert other.balance() == api.balance()
    api("POST", "/transactions/import/csv", 422, files={"file": ("x.csv", b"a,b\n1,2", "text/csv")})


def test_demo_users_are_isolated_and_have_useful_data(client, demo):
    second = Api(client, client.post(f"{API}/auth/demo").json())
    before = demo("GET", "/transactions/")["total"]
    second("POST", "/transactions/", 201, json={"merchant": "Mine", "amount": 1})
    assert demo("GET", "/transactions/")["total"] == before > 150
    assert {"Netflix", "Tech Corp Salary", "Prestige Rent"} <= {r["merchant"] for r in demo("GET", "/intelligence/recurring")}
    assert any(a["merchant"] == "Croma Electronics" for a in demo("GET", "/intelligence/anomalies"))
    forecast = demo("GET", "/intelligence/forecast?days=30")
    assert len(forecast["points"]) == 30 and forecast["backtest"]
    summary = demo("GET", "/transactions/summary/monthly")
    assert len(summary["trend"]) == 6 and summary["trend"][0]["income"] == 80000
    assert demo("GET", "/groups/")[0]["my_balance"] != 0
    assert demo("GET", "/intelligence/insights")


def test_expired_demos_are_purged(client):
    from sqlalchemy import select

    from app.core.database import SessionLocal
    from app.models.models import Group, User, utcnow
    old = Api(client, client.post(f"{API}/auth/demo").json())
    with SessionLocal() as db:
        db.get(User, old.user["id"]).created_at = utcnow() - timedelta(hours=48)
        db.commit()
    client.post(f"{API}/auth/demo")
    with SessionLocal() as db:
        assert db.get(User, old.user["id"]) is None
        assert not db.scalar(select(Group).where(Group.created_by == old.user["id"]))


def test_health_and_unknown_routes(client):
    assert client.get("/health").status_code == client.get("/health/ready").status_code == 200
    assert client.get("/api/v1/nope").status_code == 404
