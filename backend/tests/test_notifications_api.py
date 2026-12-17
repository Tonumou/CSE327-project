# API tests for personal notifications (notifications.py) - the bell in the top bar.
from conftest import notifications_of, run_job
from notifications import notify, notify_operators


def test_notifications_need_login(client):
    assert client.get("/api/notifications").status_code == 401
    assert client.post("/api/notifications/read").status_code == 401


def test_each_account_sees_only_its_own_messages_newest_first(client, operator, driver, driver2):
    ids = {h["Authorization"]: client.get("/api/auth/me", headers=h).json()["id"] for h in (driver, driver2)}
    run_job(lambda cur: notify(cur, ids[driver["Authorization"]], "test", "First", "one"))
    run_job(lambda cur: notify(cur, ids[driver["Authorization"]], "test", "Second", "two"))
    run_job(lambda cur: notify(cur, ids[driver2["Authorization"]], "test", "Other", "three"))
    mine = notifications_of(client, driver)
    assert [n["title"] for n in mine] == ["Second", "First"]
    assert all(n["is_read"] is False for n in mine)
    assert [n["title"] for n in notifications_of(client, driver2)] == ["Other"]


def test_mark_all_read(client, driver):
    me = client.get("/api/auth/me", headers=driver).json()["id"]
    run_job(lambda cur: notify(cur, me, "test", "Hello", "msg"))
    assert client.post("/api/notifications/read", headers=driver).status_code == 200
    assert notifications_of(client, driver)[0]["is_read"] is True


def test_limit_is_kept_between_1_and_100(client, driver):
    me = client.get("/api/auth/me", headers=driver).json()["id"]
    for i in range(3):
        run_job(lambda cur, i=i: notify(cur, me, "test", f"N{i}", "msg"))
    assert len(client.get("/api/notifications?limit=2", headers=driver).json()) == 2
    assert len(client.get("/api/notifications?limit=0", headers=driver).json()) == 1


def test_operators_message_reaches_every_operator_only(client, operator, driver):
    run_job(lambda cur: notify_operators(cur, "test", "For admins", "msg"))
    assert [n["title"] for n in notifications_of(client, operator)] == ["For admins"]
    assert notifications_of(client, driver) == []


def test_booking_without_an_account_is_skipped_and_long_text_is_cut(client, driver):
    me = client.get("/api/auth/me", headers=driver).json()["id"]
    run_job(lambda cur: notify(cur, None, "test", "Nobody", "msg"))  # no error
    run_job(lambda cur: notify(cur, me, "test", "T" * 300, "M" * 900))
    n = notifications_of(client, driver)[0]
    assert len(n["title"]) == 120 and len(n["message"]) == 500
