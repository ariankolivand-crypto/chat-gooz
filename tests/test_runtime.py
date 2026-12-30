import time

import main
import message_log


def login(client):
    response = client.post(
        "/admin/login",
        json={"username": main.OWNER_USERNAME, "password": main.ADMIN_PASSWORD},
    )
    assert response.status_code == 200
    assert response.get_json()["ok"] is True


def test_health_and_admin_login():
    client = main.app.test_client()
    health = client.get("/health")
    assert health.status_code == 200
    assert health.get_json()["ok"] is True
    assert health.get_json()["storage"] in {"sqlite", "postgresql"}

    login(client)
    assert client.get("/admin").status_code == 200
    assert client.get("/admin/dashboard").status_code == 200
    assert client.get("/admin/control").status_code == 200
    assert client.get("/admin/users").status_code == 200
    assert client.get("/admin/chat-messages").status_code == 200


def test_admin_send_message_and_history(monkeypatch):
    client = main.app.test_client()
    login(client)
    calls = []

    def fake_api(method, payload=None):
        calls.append((method, payload))
        return {"message_id": "ci-message"}

    monkeypatch.setattr(main, "api", fake_api)
    response = client.post(
        "/admin/send-message",
        json={"chat_id": "ci-chat", "text": "CI smoke test"},
    )
    assert response.status_code == 200
    assert response.get_json()["ok"] is True
    assert calls == [("sendMessage", {"chat_id": "ci-chat", "text": "CI smoke test"})]
    rows = message_log._list_messages(user_id="ci-chat", limit=20)
    assert any(row["text"] == "CI smoke test" for row in rows)


def test_postgres_failure_never_falls_back_to_sqlite(monkeypatch):
    monkeypatch.setattr(message_log, "_db_url", "postgresql://unavailable-test")

    def fail_connect():
        raise OSError("simulated database outage")

    monkeypatch.setattr(message_log, "_pg_connect", fail_connect)
    try:
        message_log._add("no-fallback-user", "test", "user", "must not be written")
    except OSError:
        pass
    else:
        raise AssertionError("PostgreSQL outage should be raised, not redirected to SQLite")
    monkeypatch.setattr(message_log, "_db_url", "")
    assert not any(
        row["userId"] == "no-fallback-user"
        for row in message_log._list_messages(limit=500)
    )


def test_worker_start_is_idempotent(monkeypatch):
    monkeypatch.setattr(main, "TOKEN", "ci-token")
    finished = __import__("threading").Event()

    def fake_poll():
        finished.wait(0.5)

    monkeypatch.setattr(main, "poll_loop", fake_poll)
    first = main.start_worker()
    second = main.start_worker()
    assert first is second
    assert first.is_alive()
    finished.set()
    first.join(timeout=1)
