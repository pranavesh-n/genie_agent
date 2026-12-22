from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import verify_password
from app.models.user import User


def test_register_login_and_password_security(client: TestClient, db_session: Session):
    resp = client.post(
        "/api/auth/register",
        json={
            "name": "Asha Rao",
            "email": "asha@example.com",
            "password": "StrongPassword!123",
            "city": "Bengaluru",
            "address": "12 MG Road, Bengaluru",
            "diet": "veg",
            "allergens": ["peanuts", "PEANUT"],
            "default_budget": 450,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert "access_token" in data
    assert "password" not in data["user"]
    assert "password_hash" not in data["user"]
    # Allergen aliases deduplicated and normalized
    assert data["user"]["allergens"] == ["peanut"]

    # Stored password must be Argon2id hashed, never plaintext
    db_user = db_session.scalar(select(User).where(User.email == "asha@example.com"))
    assert db_user is not None
    assert db_user.password_hash != "StrongPassword!123"
    assert db_user.password_hash.startswith("$argon2")
    assert verify_password("StrongPassword!123", db_user.password_hash)

    # Duplicate registration returns 409
    dup = client.post(
        "/api/auth/register",
        json={"name": "Asha", "email": "asha@example.com", "password": "StrongPassword!123"},
    )
    assert dup.status_code == 409

    # Wrong password rejected
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "asha@example.com", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    # Correct login succeeds
    good_login = client.post(
        "/api/auth/login",
        json={"email": "asha@example.com", "password": "StrongPassword!123"},
    )
    assert good_login.status_code == 200
    assert good_login.json()["access_token"]


def test_eval_token_and_profile_access(client: TestClient):
    # Unauthenticated profile access is rejected
    assert client.get("/api/profile").status_code == 401

    eval_resp = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": ["peanuts"],
            "city": "Chennai",
            "budget": 500,
        },
    )
    assert eval_resp.status_code == 201
    token = eval_resp.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    profile_resp = client.get("/api/profile", headers=headers)
    assert profile_resp.status_code == 200
    profile = profile_resp.json()
    assert profile["diet"] == "veg"
    assert profile["allergens"] == ["peanut"]
    assert profile["city"] == "Chennai"
    assert float(profile["default_budget"]) == 500.0
    assert "password_hash" not in profile

    # Update profile
    patch_resp = client.patch(
        "/api/profile",
        headers=headers,
        json={"address": "42 Anna Salai, Chennai", "diet": "jain"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["diet"] == "jain"
    assert patch_resp.json()["address"] == "42 Anna Salai, Chennai"
