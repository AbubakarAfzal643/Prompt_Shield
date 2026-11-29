import pytest
from fastapi import HTTPException

from app import main


def test_delete_log_returns_success(monkeypatch) -> None:
    monkeypatch.setattr(main.store, "delete_decision", lambda _log_id: True)

    assert main.delete_log(12) == {"deleted": True}


def test_delete_log_returns_404_for_missing_entry(monkeypatch) -> None:
    monkeypatch.setattr(main.store, "delete_decision", lambda _log_id: False)

    with pytest.raises(HTTPException) as error:
        main.delete_log(12)

    assert error.value.status_code == 404
