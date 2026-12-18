import os
import tempfile
from pathlib import Path

# Must be set before the app (and its settings / engine) is imported. Real env vars beat .env.
_tmp = Path(tempfile.mkdtemp())
os.environ.update(
    DATABASE_URL=f"sqlite+aiosqlite:///{(_tmp / 'test.db').as_posix()}",
    CASHFREE_APP_ID="test_app",
    CASHFREE_SECRET_KEY="test_secret",
    CASHFREE_ENV="sandbox",
    SHAGUN_AMOUNT="51",
    SHAGUN_MAX_AMOUNT="10000",
    SHAGUN_PRESETS="51,101,251,501,1100",
    RESEND_API_KEY="",
    EMAIL_REPLY_TO="help@example.com",
    ORDER_PREFIX="diwali",
    BACKEND_PUBLIC_URL="",
    SUPABASE_URL="http://127.0.0.1:9",  # never contacted: tests swap in FakeStorage
    SUPABASE_SERVICE_KEY="test_service_key",
    MAX_PHOTOS="3",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.deps import get_cashfree, get_storage  # noqa: E402
from app.main import app  # noqa: E402
from app.services.cashfree import CashfreeClient  # noqa: E402
from app.services import receipts  # noqa: E402
from app.services.storage import SupabaseStorage  # noqa: E402


class FakeCashfree(CashfreeClient):
    """Stands in for Cashfree's API. Tests set `order_states[order_id]` to simulate payment."""

    def __init__(self):
        super().__init__(get_settings())
        self.created: list[dict] = []
        self.order_states: dict[str, str] = {}
        self.order_amounts: dict[str, float] = {}

    async def create_order(self, **kw):
        self.created.append(kw)
        self.order_states[kw["order_id"]] = "ACTIVE"
        self.order_amounts.setdefault(kw["order_id"], kw["amount_paise"] / 100)
        return {"order_id": kw["order_id"], "cf_order_id": 12345, "payment_session_id": f"session_{kw['order_id']}"}

    async def get_order(self, order_id):
        return {
            "order_id": order_id,
            "order_status": self.order_states[order_id],
            "order_amount": self.order_amounts[order_id],
            "order_currency": "INR",
        }

    async def get_payments(self, order_id):
        return [{"payment_status": "SUCCESS", "cf_payment_id": 999, "payment_group": "upi"}]


@pytest.fixture
def fake_cashfree():
    return FakeCashfree()


class FakeStorage(SupabaseStorage):
    """Keeps 'uploaded' files in memory instead of Supabase."""

    def __init__(self):
        super().__init__(get_settings())
        self.files: dict[str, bytes] = {}

    async def upload(self, path, data, content_type):
        assert content_type == "image/jpeg"
        self.files[path] = data

    async def signed_urls(self, paths, expires_in=6 * 3600):
        return {p: f"https://storage.test/{p}?token=t" for p in paths if p in self.files}

    async def remove(self, paths):
        for p in paths:
            self.files.pop(p, None)


@pytest.fixture
def fake_storage():
    return FakeStorage()


@pytest.fixture
def client(fake_cashfree, fake_storage):
    app.dependency_overrides[get_cashfree] = lambda: fake_cashfree
    app.dependency_overrides[get_storage] = lambda: fake_storage
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def thali_body():
    return {
        "thali": {
            "from": "Priya",
            "to": "Maa",
            "items": ["diya", "mithai", "pooja"],
            "styles": {"diya": ["golden"], "mithai": ["jalebi", "kaju-katli"], "pooja": ["moli"]},
            "note": "Happy Diwali! 🪔",
        },
        "phone": "+91 98765 43210",
        "email": "Priya@Example.com",
    }


@pytest.fixture
def sent_emails(monkeypatch):
    """Capture receipt emails instead of calling Resend."""
    outbox = []

    async def fake_send_email(**kw):
        outbox.append(kw)
        return True

    monkeypatch.setattr(receipts, "send_email", fake_send_email)
    return outbox
