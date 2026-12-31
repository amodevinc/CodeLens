import os
import sys
import tempfile
import uuid

# Point at a throwaway sqlite DB for the whole test session, before app modules
# (which read DATABASE_URL at import time) get imported.
_tmp_dir = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_dir.name}/reviews.db"
os.environ["SECRET_KEY"] = "test-secret-" * 4
os.environ["OPENAI_API_KEY"] = ""

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture()
def client():
    return TestClient(app)


@pytest.fixture()
def auth_headers(client):
    # Unique email per test so review/stat counts don't bleed across tests
    # that share the same sqlite file within a test session.
    email = f"dev-{uuid.uuid4().hex[:8]}@example.com"
    client.post("/auth/register", json={"email": email, "password": "password123"})
    resp = client.post("/auth/login", data={"username": email, "password": "password123"})
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
