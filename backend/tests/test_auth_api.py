# API tests for accounts (auth.py): register, login, logout, profile, password.
# They need XAMPP MySQL running (see conftest.py).
from conftest import register


def test_first_account_is_operator_second_is_driver(client):
    first = register(client, "First User", "first@test.com")
    second = register(client, "Second User", "second@test.com")
    assert first["user"]["role"] == "operator"
    assert second["user"]["role"] == "driver"
    assert len(first["token"]) == 64


def test_register_rejects_bad_input(client):
    cases = [
        ({"full_name": "A", "email": "a@test.com", "password": "secret123"}, "full name"),
        ({"full_name": "Abc", "email": "not-an-email", "password": "secret123"}, "valid email"),
        ({"full_name": "Abc", "email": "a@test.com", "password": "123"}, "at least 6"),
    ]
    for body, message in cases:
        r = client.post("/api/auth/register", json=body)
        assert r.status_code == 400
        assert message in r.json()["detail"]


def test_register_same_email_twice(client):
    register(client, "Someone", "same@test.com")
    r = client.post("/api/auth/register",
                    json={"full_name": "Other", "email": "SAME@test.com", "password": "secret123"})
    assert r.status_code == 400
    assert "already exists" in r.json()["detail"]


def test_login_with_right_and_wrong_password(client):
    register(client, "Someone", "login@test.com")
    ok = client.post("/api/auth/login", json={"email": "Login@Test.com", "password": "secret123"})
    assert ok.status_code == 200
    assert ok.json()["user"]["email"] == "login@test.com"

    wrong = client.post("/api/auth/login", json={"email": "login@test.com", "password": "wrong-pass"})
    unknown = client.post("/api/auth/login", json={"email": "nobody@test.com", "password": "secret123"})
    # same answer for both, so nobody can find out which emails have accounts
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_me_needs_a_valid_token(client, driver):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer abc"}).status_code == 401
    r = client.get("/api/auth/me", headers=driver)
    assert r.status_code == 200
    assert r.json()["email"] == "driver@test.com"


def test_logout_ends_the_session(client, driver):
    assert client.post("/api/auth/logout", headers=driver).status_code == 200
    assert client.get("/api/auth/me", headers=driver).status_code == 401


def test_update_profile_name(client, driver):
    r = client.put("/api/auth/me", json={"full_name": "  New Name  "}, headers=driver)
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers=driver).json()["full_name"] == "New Name"
    assert client.put("/api/auth/me", json={"full_name": "x"}, headers=driver).status_code == 400


def test_change_password_logs_out_other_devices(client, driver):
    other = client.post("/api/auth/login", json={"email": "driver@test.com", "password": "secret123"})
    other_headers = {"Authorization": f"Bearer {other.json()['token']}"}

    bad = client.post("/api/auth/password", headers=driver,
                      json={"current_password": "wrong", "new_password": "newpass1"})
    assert bad.status_code == 400

    r = client.post("/api/auth/password", headers=driver,
                    json={"current_password": "secret123", "new_password": "newpass1"})
    assert r.status_code == 200
    assert client.get("/api/auth/me", headers=driver).status_code == 200       # this device stays in
    assert client.get("/api/auth/me", headers=other_headers).status_code == 401  # other one is out
    assert client.post("/api/auth/login",
                       json={"email": "driver@test.com", "password": "newpass1"}).status_code == 200


# ---------- Feature 5: Google sign-in ----------
# Google itself is not contacted: verify_google_token() is replaced with a
# fake that returns the claims a real Google ID token would carry.
import pytest  # noqa: E402

import auth  # noqa: E402
import config  # noqa: E402

CLIENT_ID = "test-client.apps.googleusercontent.com"


def google_claims(sub="g-123", email="g.user@gmail.com", name="Google User", verified=True):
    return {"sub": sub, "email": email, "name": name, "email_verified": verified}


@pytest.fixture
def google_on(monkeypatch):
    """Google sign-in switched on, with a fake token check that reads the
    claims straight out of the 'credential' dict the test sends."""
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", CLIENT_ID)
    tokens = {}
    monkeypatch.setattr(auth, "verify_google_token", lambda credential: tokens[credential])
    return tokens


def google_login(client, tokens, **claims):
    tokens["tok"] = google_claims(**claims)
    return client.post("/api/auth/google", json={"credential": "tok"})


def test_google_config_reports_if_it_is_set_up(client, monkeypatch):
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "")
    assert client.get("/api/auth/google/config").json() == {"enabled": False, "client_id": ""}
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", CLIENT_ID)
    assert client.get("/api/auth/google/config").json() == {"enabled": True, "client_id": CLIENT_ID}


def test_google_login_refused_when_not_set_up(client, monkeypatch):
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "")
    r = client.post("/api/auth/google", json={"credential": "anything"})
    assert r.status_code == 503


def test_google_login_rejects_a_fake_token(client, monkeypatch):
    """The real check (google-auth library) runs: a made-up token is refused."""
    pytest.importorskip("google.oauth2.id_token")
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", CLIENT_ID)
    r = client.post("/api/auth/google", json={"credential": "not-a-real-jwt"})
    assert r.status_code == 401
    assert "not valid" in r.json()["detail"]


def test_first_google_login_creates_an_account(client, google_on):
    r = google_login(client, google_on)
    assert r.status_code == 200
    data = r.json()
    assert data["created"] is True
    assert data["user"]["email"] == "g.user@gmail.com"
    assert data["user"]["role"] == "operator"          # first account ever = admin
    assert data["user"]["google"] is True and data["user"]["has_password"] is False
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {data['token']}"})
    assert me.status_code == 200


def test_second_google_login_uses_the_same_account(client, google_on):
    first = google_login(client, google_on).json()
    again = google_login(client, google_on, email="G.User@gmail.com").json()
    assert again["created"] is False
    assert again["user"]["id"] == first["user"]["id"]


def test_google_login_links_existing_email_account(client, google_on):
    made = register(client, "Email User", "same@gmail.com")
    r = google_login(client, google_on, sub="g-999", email="same@gmail.com").json()
    assert r["created"] is False
    assert r["user"]["id"] == made["user"]["id"]
    assert r["user"]["google"] is True and r["user"]["has_password"] is True
    # the password still works too
    assert client.post("/api/auth/login",
                       json={"email": "same@gmail.com", "password": "secret123"}).status_code == 200


def test_google_login_needs_a_verified_email(client, google_on):
    r = google_login(client, google_on, verified=False)
    assert r.status_code == 401
    assert "not verified" in r.json()["detail"]


def test_google_only_account_cannot_use_password_login_but_can_set_one(client, google_on):
    data = google_login(client, google_on).json()
    headers = {"Authorization": f"Bearer {data['token']}"}
    login = client.post("/api/auth/login", json={"email": "g.user@gmail.com", "password": ""})
    assert login.status_code == 401
    assert "Continue with Google" in login.json()["detail"]

    r = client.post("/api/auth/password", headers=headers, json={"new_password": "mypass1"})
    assert r.status_code == 200
    assert r.json()["message"] == "Password set"
    assert client.post("/api/auth/login",
                       json={"email": "g.user@gmail.com", "password": "mypass1"}).status_code == 200
