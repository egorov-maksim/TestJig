import json

import pytest

import config
from app import create_app


@pytest.fixture
def setup(cfg, tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({
        "database": cfg["database"],
        "jigs": [{"name": "Jig 1", "host": "10.0.0.1", "username": "u", "password": "secret"}],
        "warnings": {"humidity_above": 50},
    }))
    app = create_app(cfg, start_scheduler=False, config_path=path)
    return app.test_client(), path


@pytest.mark.parametrize("text, message", [
    ("{not json", "Not valid JSON"),
    ("[]", "one JSON object"),
    ('{"warnings": {"humidity_above": "high"}}', "humidity_above"),
    ('{"failure_gap_hours": 0}', "failure_gap_hours"),
    ('{"jigs": [{"name": "X", "host": "10.9.9.9", "password": "********"}]}', "type its password again"),
])
def test_bad_settings_are_not_saved(setup, text, message):
    _client, path = setup
    before = path.read_text()
    with pytest.raises(ValueError, match=message):
        config.save_text(path, text)
    assert path.read_text() == before
    assert not (path.parent / "config.json.tmp").exists()


def test_save_keeps_a_backup(setup):
    client, path = setup
    form = client.get("/api/settings").get_json()["settings"]
    form["failure_gap_hours"] = 6
    assert client.post("/api/settings", json={"settings": form, "password": "observer"}).status_code == 200
    assert (path.parent / "config.json.bak").exists()
    assert json.loads(path.read_text())["failure_gap_hours"] == 6


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    import app
    monkeypatch.setattr(app.time, "sleep", lambda _s: None)


def test_saving_needs_the_password(setup):
    client, path = setup
    for body in ({"settings": {"failure_gap_hours": 6}},
                 {"settings": {"failure_gap_hours": 6}, "password": "wrong"},
                 {"settings": {"failure_gap_hours": 6}, "password": 1234}):
        r = client.post("/api/settings", json=body)
        assert r.status_code == 401 and r.get_json()["code"] == "wrong_password", body
    assert json.loads(path.read_text()).get("failure_gap_hours") is None
    ok = client.post("/api/settings", json={"settings": {"failure_gap_hours": 6}, "password": "observer"},
                     environ_base={"REMOTE_ADDR": "10.31.146.40"})   # any PC that knows it
    assert ok.status_code == 200
    assert json.loads(path.read_text())["failure_gap_hours"] == 6


def test_only_this_site_can_save(setup):
    client, path = setup
    r = client.post("/api/settings", json={"settings": {"failure_gap_hours": 6}, "password": "observer"},
                    headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    assert json.loads(path.read_text()).get("failure_gap_hours") is None


def test_password_can_be_changed(cfg, tmp_path, monkeypatch):
    monkeypatch.setenv("SMARTWING_SETTINGS_PASSWORD", "s3cret")
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"database": cfg["database"]}))
    client = create_app(cfg, start_scheduler=False, config_path=path).test_client()
    body = {"settings": {"failure_gap_hours": 6}}
    assert client.post("/api/settings", json={**body, "password": "observer"}).status_code == 401
    assert client.post("/api/settings", json={**body, "password": "s3cret"}).status_code == 200


def test_missing_file_is_created_on_first_save(cfg, tmp_path):
    path = tmp_path / "none.json"
    client = create_app(cfg, start_scheduler=False, config_path=path).test_client()
    data = client.get("/api/settings").get_json()
    assert data["exists"] is False
    r = client.post("/api/settings", json={"settings": {"failure_gap_hours": 6}, "password": "observer"})
    assert r.status_code == 200 and path.exists()


# ---- JSON API (React UI form) ----------------------------------------------

def test_api_settings_get_is_the_form(setup):
    client, path = setup
    data = client.get("/api/settings").get_json()
    form = data["settings"]
    assert data["editable"] is True and data["exists"] is True
    assert form["jigs"][0]["password"] == config.PASSWORD_MASK and "secret" not in json.dumps(data)
    assert form["warnings"]["battery_voltage"] == {"red_at_or_below": 13.5, "amber_below": 15.0}
    assert form["failure_gap_hours"] == 12 and form["sync_interval_seconds"] == 15


def test_api_settings_form_save_round_trip(setup):
    client, path = setup
    form = client.get("/api/settings").get_json()["settings"]
    form["warnings"]["return_voltage"]["amber_below"] = 14.2
    form["warnings"]["humidity_above"] = None
    form["sync_interval_seconds"] = 30
    form["jigs"][0]["name"] = "Workshop jig"
    r = client.post("/api/settings", json={"settings": form, "password": "observer"})
    data = r.get_json()
    assert r.status_code == 200, data
    assert data["settings"]["warnings"]["return_voltage"]["amber_below"] == 14.2
    assert {"jigs", "sync_interval_seconds"} <= set(data["restart_needed"])
    saved = json.loads(path.read_text())
    assert saved["jigs"][0] == {"name": "Workshop jig", "host": "10.0.0.1", "username": "u", "password": "secret"}
    assert saved["warnings"]["humidity_above"] is None
    assert saved["database"]  # settings the form does not show are kept


def test_api_settings_rejects_bad_and_remote(setup):
    client, path = setup
    before = path.read_text()
    r = client.post("/api/settings", json={"settings": {"warnings": {"humidity_above": "high"}}, "password": "observer"})
    assert r.status_code == 400 and "humidity_above" in r.get_json()["error"]
    r = client.post("/api/settings", json={"settings": {"database": "x.db"}, "password": "observer"})
    assert r.status_code == 400 and "cannot be changed here" in r.get_json()["error"]
    r = client.post("/api/settings", json={"settings": {"jigs": [{"name": "New", "host": "10.9.9.9", "password": "********"}]}, "password": "observer"})
    assert r.status_code == 400 and "type its password again" in r.get_json()["error"]
    assert client.post("/api/settings", json={"password": "observer"}).status_code == 400
    assert path.read_text() == before
