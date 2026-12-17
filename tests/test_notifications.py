import json
from datetime import datetime

import pytest
from pywebpush import WebPushException

from app import db, notifications as notif

ABO = {"endpoint": "https://push.example/abc", "keys": {"p256dh": "x", "auth": "y"}}
PROFIL = dict(sexe="homme", age="30", poids="80", taille="180", activite="modere",
              objectif="maintien", regime="omnivore", exclusions="")


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "n.db")
    c = db.connect()
    db.init_db(c)
    return c


def test_cle_publique_stable():
    cle = notif.cle_publique()
    assert len(cle) == 87 and "=" not in cle  # 65 octets en base64url
    assert notif.cle_publique() == cle
    assert oct(notif.CLE_PRIVEE.stat().st_mode)[-3:] == "600"


@pytest.mark.parametrize("heure,dernier,attendu", [
    ("07:30", None, True),
    ("07:30", "2026-12-17", False),   # déjà envoyé aujourd'hui
    ("08:00", None, False),           # trop tôt
    ("03:00", None, False),           # plus de 3 h de retard : on n'envoie pas
])
def test_doit_envoyer(heure, dernier, attendu):
    r = {"actif": True, "heure": heure, "dernier_envoi": dernier}
    assert notif.doit_envoyer(r, datetime(2026, 12, 17, 7, 45)) is attendu


def test_doit_envoyer_desactive():
    r = {"actif": False, "heure": "07:30", "dernier_envoi": None}
    assert not notif.doit_envoyer(r, datetime(2026, 12, 17, 7, 45))


def test_envoi_du_menu(conn, monkeypatch):
    conn.execute("""INSERT INTO profil VALUES (1, 'homme', 30, 80, 180, 'modere', 'maintien', 'omnivore', '')""")
    notif.enregistrer_abonnement(conn, ABO, "test")
    recus = []
    r = notif.envoyer_menu_du_jour(conn, "2026-12-17", envoyeur=lambda **kw: recus.append(kw))
    assert r == {"envoyes": 1, "echecs": 0}
    msg = json.loads(recus[0]["data"])
    assert msg["title"].startswith("Ton menu du jeudi") and "kcal" in msg["title"]
    assert msg["body"].count("\n") == 3 and msg["url"] == "/?jour=2026-12-17"
    assert recus[0]["vapid_claims"]["sub"].startswith("mailto:")
    assert notif.lire_reglages(conn)["dernier_envoi"] == "2026-12-17"


def test_abonnement_expire_supprime(conn):
    conn.execute("""INSERT INTO profil VALUES (1, 'homme', 30, 80, 180, 'modere', 'maintien', 'omnivore', '')""")
    notif.enregistrer_abonnement(conn, ABO)

    class Rep:
        status_code = 410

    def echec(**kw):
        raise WebPushException("parti", response=Rep())

    r = notif.envoyer_menu_du_jour(conn, "2026-12-17", envoyeur=echec)
    assert r["echecs"] == 1 and notif.lister_abonnements(conn) == []


def test_abonnement_invalide(conn):
    with pytest.raises(ValueError):
        notif.enregistrer_abonnement(conn, {"endpoint": "x"})


def test_routes_pwa(client):
    m = client.get("/manifest.webmanifest")
    assert m.status_code == 200 and m.json()["display"] == "standalone"
    sw = client.get("/sw.js")
    assert sw.status_code == 200 and "showNotification" in sw.text
    assert "javascript" in sw.headers["content-type"]
    assert client.get("/static/icons/icone-512.png").status_code == 200
    assert len(client.get("/api/push/cle").json()["cle"]) == 87


def test_page_et_reglages_notifications(client):
    r = client.post("/notifications", data={"heure": "06:45", "actif": "on"})
    assert r.status_code == 200 and 'value="06:45"' in r.text and "Réglages enregistrés" in r.text
    assert client.post("/notifications", data={"heure": "25:00"}).status_code == 422


def test_api_abonnement_et_test(client, monkeypatch):
    client.post("/profil", data=PROFIL)
    assert client.post("/api/push/abonnement", json={"abonnement": ABO, "appareil": "tel"}).json() == {"ok": True}
    assert client.post("/api/push/abonnement", json={"abonnement": {}}).status_code == 422
    import pywebpush
    envoyes = []
    monkeypatch.setattr(pywebpush, "webpush", lambda **kw: envoyes.append(kw))
    assert client.post("/api/push/test").json() == {"envoyes": 1, "echecs": 0}
    assert client.post("/api/push/desabonnement", json={"endpoint": ABO["endpoint"]}).json() == {"ok": True}
    assert client.post("/api/push/test").json() == {"envoyes": 0, "echecs": 0}
