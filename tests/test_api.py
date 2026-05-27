import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.main import app
from app.database import Base, get_db

# ── Test DB (in-memory SQLite) ────────────────────────────────────────────────
SQLALCHEMY_TEST_URL = "sqlite:///./test.db"
engine = create_engine(SQLALCHEMY_TEST_URL, connect_args={"check_same_thread": False})
TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


client = TestClient(app)

USER = {
    "email": "test@example.com",
    "username": "testuser",
    "password": "SecurePass1",
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def register_and_login():
    client.post("/api/v1/auth/register", json=USER)
    resp = client.post("/api/v1/auth/login", json={
        "email": USER["email"], "password": USER["password"]
    })
    return resp.json()["access_token"]


# ── Tests ─────────────────────────────────────────────────────────────────────

class TestHealth:
    def test_health_check(self):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "healthy"


class TestRegister:
    def test_register_success(self):
        resp = client.post("/api/v1/auth/register", json=USER)
        assert resp.status_code == 201
        data = resp.json()
        assert data["email"] == USER["email"]
        assert data["username"] == USER["username"]
        assert "hashed_password" not in data

    def test_register_duplicate_email(self):
        client.post("/api/v1/auth/register", json=USER)
        resp = client.post("/api/v1/auth/register", json=USER)
        assert resp.status_code == 400

    def test_register_weak_password(self):
        resp = client.post("/api/v1/auth/register", json={
            **USER, "password": "weakpass"
        })
        assert resp.status_code == 422

    def test_register_invalid_email(self):
        resp = client.post("/api/v1/auth/register", json={
            **USER, "email": "not-an-email"
        })
        assert resp.status_code == 422


class TestLogin:
    def test_login_success(self):
        client.post("/api/v1/auth/register", json=USER)
        resp = client.post("/api/v1/auth/login", json={
            "email": USER["email"], "password": USER["password"]
        })
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"

    def test_login_wrong_password(self):
        client.post("/api/v1/auth/register", json=USER)
        resp = client.post("/api/v1/auth/login", json={
            "email": USER["email"], "password": "WrongPass1"
        })
        assert resp.status_code == 401

    def test_login_unknown_email(self):
        resp = client.post("/api/v1/auth/login", json={
            "email": "nobody@example.com", "password": "AnyPass1"
        })
        assert resp.status_code == 401


class TestProtectedRoutes:
    def test_get_me_authenticated(self):
        token = register_and_login()
        resp = client.get("/api/v1/auth/me",
                          headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json()["email"] == USER["email"]

    def test_get_me_unauthenticated(self):
        resp = client.get("/api/v1/auth/me")
        assert resp.status_code == 403

    def test_get_me_invalid_token(self):
        resp = client.get("/api/v1/auth/me",
                          headers={"Authorization": "Bearer invalid.token.here"})
        assert resp.status_code == 401


class TestItems:
    def test_create_item(self):
        token = register_and_login()
        resp = client.post("/api/v1/items/",
                           json={"title": "Test Item", "price": 9.99},
                           headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 201
        assert resp.json()["title"] == "Test Item"

    def test_list_items_paginated(self):
        token = register_and_login()
        for i in range(5):
            client.post("/api/v1/items/",
                        json={"title": f"Item {i}", "price": float(i)},
                        headers={"Authorization": f"Bearer {token}"})
        resp = client.get("/api/v1/items/?page=1&per_page=3",
                          headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["items"]) == 3
        assert data["total"] == 5

    def test_update_item(self):
        token = register_and_login()
        create_resp = client.post("/api/v1/items/",
                                  json={"title": "Old Title"},
                                  headers={"Authorization": f"Bearer {token}"})
        item_id = create_resp.json()["id"]

        resp = client.patch(f"/api/v1/items/{item_id}",
                            json={"title": "New Title"},
                            headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200
        assert resp.json()["title"] == "New Title"

    def test_delete_item(self):
        token = register_and_login()
        create_resp = client.post("/api/v1/items/",
                                  json={"title": "To Delete"},
                                  headers={"Authorization": f"Bearer {token}"})
        item_id = create_resp.json()["id"]

        resp = client.delete(f"/api/v1/items/{item_id}",
                             headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 200

        resp = client.get(f"/api/v1/items/{item_id}",
                          headers={"Authorization": f"Bearer {token}"})
        assert resp.status_code == 404
