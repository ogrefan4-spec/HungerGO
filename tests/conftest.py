import os

import pytest

os.environ["HUNGERGO_PLANIFICATEUR"] = "0"  # pas de tâche de fond pendant les tests


@pytest.fixture(autouse=True)
def cle_vapid_temporaire(tmp_path, monkeypatch):
    from app import notifications
    monkeypatch.setattr(notifications, "CLE_PRIVEE", tmp_path / "vapid_prive.pem")


@pytest.fixture
def client(tmp_path, monkeypatch):
    from app import db
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c
