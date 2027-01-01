import os
import tempfile

# Set before the app is imported. CI also runs the suite against Postgres through TEST_DATABASE_URL.
_tmp = tempfile.mkdtemp(prefix="spendwise-test-")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db"
os.environ.update(RATE_LIMIT_ENABLED="false", GEMINI_API_KEY="", ENVIRONMENT="test")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

API = "/api/v1"


class Api:
    """A signed-in user."""

    def __init__(self, client, session):
        self.client, self.user = client, session["user"]
        self.headers = {"Authorization": f"Bearer {session['access_token']}"}

    def __call__(self, method, path, expect=200, **kw):
        res = self.client.request(method, API + path, headers=self.headers, **kw)
        assert res.status_code == expect, f"{method} {path}: {res.status_code} {res.text[:400]}"
        return res.json() if res.content and "json" in res.headers.get("content-type", "") else res

    def categories(self):
        return {c["name"]: c["id"] for c in self("GET", "/transactions/categories")}

    def balance(self):
        return self("GET", "/transactions/accounts")[0]["balance"]


@pytest.fixture(scope="session")
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def new_user(client):
    import uuid

    def make(name="Asha Rao"):
        res = client.post(f"{API}/auth/register", json={"email": f"{uuid.uuid4().hex}@example.com", "password": "correct-horse", "full_name": name})
        assert res.status_code == 201, res.text
        return Api(client, res.json())
    return make


@pytest.fixture
def api(new_user):
    return new_user()


@pytest.fixture(scope="session")
def demo(client):
    res = client.post(f"{API}/auth/demo")
    assert res.status_code == 201, res.text
    return Api(client, res.json())
