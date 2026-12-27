from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from app.models import UserSession

ME = "/api/v1/auth/me"


def test_me_shows_my_own_account(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    sign_in("ravi@example.com")
    assert client.get(ME, headers=asha).json()["email"] == "asha@example.com"


def test_wrong_password_and_unknown_email_get_the_same_reply(client, sign_in):
    sign_in("asha@example.com")
    wrong = client.post("/api/v1/auth/login", json={"email": "asha@example.com", "password": "wrong"})
    unknown = client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrong"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_token_stops_working_after_sign_out(client, sign_in):
    asha, _ = sign_in("asha@example.com")
    assert client.post("/api/v1/auth/logout", headers=asha).status_code == 204
    assert client.get(ME, headers=asha).status_code == 401


def test_expired_token_is_refused(client, sign_in, db):
    asha, _ = sign_in("asha@example.com")
    db.execute(update(UserSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    db.commit()
    assert client.get(ME, headers=asha).status_code == 401


def test_same_email_cannot_register_twice(client, sign_in):
    sign_in("asha@example.com")
    again = client.post(
        "/api/v1/auth/register", json={"email": "ASHA@example.com", "password": "another long password"}
    )
    assert again.status_code == 409


def test_error_reply_never_repeats_the_password(client):
    reply = client.post("/api/v1/auth/register", json={"email": "asha@example.com", "password": "SECRET"})
    assert reply.status_code == 422
    assert "SECRET" not in reply.text
