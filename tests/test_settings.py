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
    assert client.post("/api/settings", json={"settings": form}).status_code == 200
    assert (path.parent / "config.json.bak").exists()
    assert json.loads(path.read_text())["failure_gap_hours"] == 6


def test_only_this_computer_and_this_site_can_save(setup):
    client, path = setup
    body = {"settings": {"failure_gap_hours": 6}}
    assert client.post("/api/settings", json=body, environ_base={"REMOTE_ADDR": "10.0.0.5"}).status_code == 403
    assert client.post("/api/settings", json=body, headers={"Origin": "http://evil.example"}).status_code == 403
    assert json.loads(path.read_text()).get("failure_gap_hours") is None


@pytest.mark.parametrize("allowed, addr, ok", [
    ("172.16.0.0/12", "172.18.0.1", True),     # Docker's bridge: the browser on the same computer
    ("172.16.0.0/12", "10.0.0.5", False),
    ("10.0.0.5, 10.0.0.6", "10.0.0.6", True),
    ("any", "192.168.1.20", True),
    ("", "10.0.0.5", False),
])
def test_settings_from_widens_who_can_save(cfg, tmp_path, monkeypatch, allowed, addr, ok):
    monkeypatch.setenv("SMARTWING_SETTINGS_FROM", allowed)
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"database": cfg["database"]}))
    client = create_app(cfg, start_scheduler=False, config_path=path).test_client()
    r = client.post("/api/settings", json={"settings": {"failure_gap_hours": 6}},
                    environ_base={"REMOTE_ADDR": addr})
    assert (r.status_code == 200) is ok, r.get_json()
    assert client.get("/api/settings", environ_base={"REMOTE_ADDR": addr}).get_json()["editable"] is ok


def test_missing_file_is_created_on_first_save(cfg, tmp_path):
    path = tmp_path / "none.json"
    client = create_app(cfg, start_scheduler=False, config_path=path).test_client()
    data = client.get("/api/settings").get_json()
    assert data["exists"] is False
    r = client.post("/api/settings", json={"settings": {"failure_gap_hours": 6}})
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
    r = client.post("/api/settings", json={"settings": form})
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
    r = client.post("/api/settings", json={"settings": {"warnings": {"humidity_above": "high"}}})
    assert r.status_code == 400 and "humidity_above" in r.get_json()["error"]
    r = client.post("/api/settings", json={"settings": {"database": "x.db"}})
    assert r.status_code == 400 and "cannot be changed here" in r.get_json()["error"]
    r = client.post("/api/settings", json={"settings": {"jigs": [{"name": "New", "host": "10.9.9.9", "password": "********"}]}})
    assert r.status_code == 400 and "type its password again" in r.get_json()["error"]
    assert client.post("/api/settings", json={}).status_code == 400
    r = client.post("/api/settings", json={"settings": {}}, environ_base={"REMOTE_ADDR": "10.0.0.5"})
    assert r.status_code == 403
    assert client.get("/api/settings", environ_base={"REMOTE_ADDR": "10.0.0.5"}).get_json()["editable"] is False
    assert path.read_text() == before
