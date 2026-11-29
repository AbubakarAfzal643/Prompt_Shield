from app.storage import db


def test_delete_decision_removes_only_matching_log(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "decisions.sqlite3")
    monkeypatch.setattr(db, "SETTINGS_PATH", tmp_path / "settings.json")

    first_id = db.write_decision({"gateway_enabled": True, "prompt": "first"})
    second_id = db.write_decision({"gateway_enabled": True, "prompt": "second"})

    assert db.delete_decision(first_id) is True
    assert [item["id"] for item in db.list_decisions()] == [second_id]
    assert db.delete_decision(first_id) is False
