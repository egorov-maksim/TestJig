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


def _edit(path, **changes):
    data = json.loads(config.editable_text(path))
    data.update(changes)
    return json.dumps(data)


def test_page_shows_rules_and_hides_passwords(setup):
    client, path = setup
    html = client.get("/settings").get_data(as_text=True)
    assert "Rules in force" in html and "13.5 V" in html
    assert "secret" not in html and config.PASSWORD_MASK in html


def test_save_applies_warnings_now_and_keeps_password(setup):
    client, path = setup
    text = _edit(path, warnings={"humidity_above": 70, "battery_voltage": {"amber_below": None}})
    r = client.post("/settings", data={"config": text}, follow_redirects=True)
    assert r.status_code == 200 and "Settings saved" in r.get_data(as_text=True)
    saved = json.loads(path.read_text())
    assert saved["jigs"][0]["password"] == "secret"
    assert saved["warnings"]["humidity_above"] == 70
    assert (path.parent / "config.json.bak").exists()
    html = client.get("/settings").get_data(as_text=True)
    assert "70 %" in html


@pytest.mark.parametrize("text, message", [
    ("{not json", "Not valid JSON"),
    ("[]", "one JSON object"),
    ('{"warnings": {"humidity_above": "high"}}', "humidity_above"),
    ('{"failure_gap_hours": 0}', "failure_gap_hours"),
    ('{"jigs": [{"name": "X", "host": "10.9.9.9", "password": "********"}]}', "type its password again"),
])
def test_bad_settings_are_not_saved(setup, text, message):
    client, path = setup
    before = path.read_text()
    r = client.post("/settings", data={"config": text})
    assert r.status_code == 400 and message in r.get_data(as_text=True)
    assert path.read_text() == before
    assert not (path.parent / "config.json.tmp").exists()


def test_only_this_computer_and_this_site_can_save(setup):
    client, path = setup
    text = _edit(path, failure_gap_hours=6)
    r = client.post("/settings", data={"config": text}, environ_base={"REMOTE_ADDR": "10.0.0.5"})
    assert r.status_code == 403
    r = client.post("/settings", data={"config": text}, headers={"Origin": "http://evil.example"})
    assert r.status_code == 403
    assert json.loads(path.read_text()).get("failure_gap_hours") is None
    html = client.get("/settings", environ_base={"REMOTE_ADDR": "10.0.0.5"}).get_data(as_text=True)
    assert "readonly" in html


def test_missing_file_shows_example(cfg, tmp_path):
    client = create_app(cfg, start_scheduler=False, config_path=tmp_path / "none.json").test_client()
    html = client.get("/settings").get_data(as_text=True)
    assert "not created yet" in html and "CHANGE_ME" in html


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
