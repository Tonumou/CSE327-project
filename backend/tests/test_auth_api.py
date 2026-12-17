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
