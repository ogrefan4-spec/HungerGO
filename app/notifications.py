"""Notifications push (Web Push) et envoi automatique du menu chaque matin.

- Les clés VAPID sont créées au premier lancement dans data/vapid_prive.pem
  (fichier secret, jamais envoyé sur GitHub).
- Chaque téléphone/navigateur qui active les notifications enregistre un
  « abonnement » (table abonnements).
- Une tâche de fond vérifie toutes les 30 secondes s'il est l'heure d'envoyer
  le menu du jour (réglage dans la page Notifications).
"""
import asyncio
import base64
import json
import logging
import os
from datetime import date, datetime

from cryptography.hazmat.primitives import serialization

from . import db, menu as mn
from .nutrition import calculer_besoins

log = logging.getLogger("hungergo.notifications")

CLE_PRIVEE = db.DATA_DIR / "vapid_prive.pem"
CONTACT = os.environ.get("HUNGERGO_CONTACT", "mailto:hungergo@example.com")
HEURE_PAR_DEFAUT = "07:30"
EMOJIS = {"petit_dejeuner": "🥣", "dejeuner": "🍽️", "collation": "🍎", "diner": "🌙"}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


# --- Clés VAPID -------------------------------------------------------------

def _vapid():
    from py_vapid import Vapid02

    if CLE_PRIVEE.exists():
        return Vapid02.from_file(str(CLE_PRIVEE))
    v = Vapid02()
    v.generate_keys()
    v.save_key(str(CLE_PRIVEE))
    os.chmod(CLE_PRIVEE, 0o600)
    return v


def cle_publique() -> str:
    """Clé publique au format attendu par pushManager.subscribe (base64url)."""
    brute = _vapid().public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return base64.urlsafe_b64encode(brute).rstrip(b"=").decode()


# --- Réglages et abonnements ---------------------------------------------------

def lire_reglages(conn) -> dict:
    row = conn.execute("SELECT * FROM reglages_notif WHERE id = 1").fetchone()
    if row is None:
        return {"actif": True, "heure": HEURE_PAR_DEFAUT, "dernier_envoi": None}
    return {"actif": bool(row["actif"]), "heure": row["heure"], "dernier_envoi": row["dernier_envoi"]}


def ecrire_reglages(conn, actif: bool, heure: str) -> None:
    conn.execute(
        """INSERT INTO reglages_notif (id, actif, heure) VALUES (1, ?, ?)
           ON CONFLICT(id) DO UPDATE SET actif = excluded.actif, heure = excluded.heure""",
        (int(actif), heure),
    )
    conn.commit()


def _noter_envoi(conn, jour: str) -> None:
    r = lire_reglages(conn)
    conn.execute(
        """INSERT INTO reglages_notif (id, actif, heure, dernier_envoi) VALUES (1, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET dernier_envoi = excluded.dernier_envoi""",
        (int(r["actif"]), r["heure"], jour),
    )
    conn.commit()


def enregistrer_abonnement(conn, abonnement: dict, appareil: str = "") -> None:
    if not abonnement.get("endpoint") or not abonnement.get("keys"):
        raise ValueError("Abonnement invalide")
    conn.execute(
        """INSERT INTO abonnements (endpoint, donnees, appareil) VALUES (?, ?, ?)
           ON CONFLICT(endpoint) DO UPDATE SET donnees = excluded.donnees, appareil = excluded.appareil""",
        (abonnement["endpoint"], json.dumps(abonnement), appareil[:200]),
    )
    conn.commit()


def supprimer_abonnement(conn, endpoint: str) -> None:
    conn.execute("DELETE FROM abonnements WHERE endpoint = ?", (endpoint,))
    conn.commit()


def lister_abonnements(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT endpoint, appareil, cree_le FROM abonnements")]


# --- Contenu et envoi --------------------------------------------------------

def contenu_menu(conn, jour: str) -> dict | None:
    from .main import lire_profil  # import tardif pour éviter une boucle

    profil = lire_profil(conn)
    if profil is None:
        return None
    besoins = calculer_besoins(profil)
    m = mn.obtenir_ou_generer(conn, jour, profil, besoins)
    d = date.fromisoformat(jour)
    lignes = [f"{EMOJIS.get(p.repas, '•')} {p.recette.nom}" for p in m.plats]
    return {
        "title": f"Ton menu du {JOURS[d.weekday()]} · {round(m.total('kcal'))} kcal",
        "body": "\n".join(lignes),
        "url": f"/?jour={jour}",
        "tag": f"menu-{jour}",
    }


def envoyer(conn, message: dict, envoyeur=None) -> dict:
    """Envoie un message à tous les abonnements. Renvoie le nombre d'envois réussis."""
    from pywebpush import WebPushException, webpush

    envoyeur = envoyeur or webpush
    vapid = _vapid()
    ok, echecs = 0, 0
    for row in conn.execute("SELECT endpoint, donnees FROM abonnements").fetchall():
        try:
            envoyeur(
                subscription_info=json.loads(row["donnees"]),
                data=json.dumps(message, ensure_ascii=False),
                vapid_private_key=vapid,
                vapid_claims={"sub": CONTACT},
                ttl=6 * 3600,
                timeout=15,
            )
            ok += 1
        except WebPushException as e:
            echecs += 1
            statut = getattr(e.response, "status_code", None)
            if statut in (404, 410):  # abonnement expiré ou supprimé côté téléphone
                supprimer_abonnement(conn, row["endpoint"])
            log.warning("Échec d'envoi (%s) : %s", statut, e)
        except Exception as e:  # réseau, etc.
            echecs += 1
            log.warning("Échec d'envoi : %s", e)
    return {"envoyes": ok, "echecs": echecs}


def envoyer_menu_du_jour(conn, jour: str | None = None, envoyeur=None) -> dict:
    jour = jour or date.today().isoformat()
    message = contenu_menu(conn, jour)
    if message is None:
        return {"envoyes": 0, "echecs": 0, "erreur": "Aucun profil enregistré"}
    resultat = envoyer(conn, message, envoyeur)
    _noter_envoi(conn, jour)
    return resultat


FENETRE_HEURES = 3  # si le Pi était éteint à l'heure prévue, on rattrape pendant 3 h, pas après


def doit_envoyer(reglages: dict, maintenant: datetime) -> bool:
    if not reglages["actif"]:
        return False
    jour = maintenant.date().isoformat()
    if reglages["dernier_envoi"] == jour:
        return False
    h, m = (int(x) for x in reglages["heure"].split(":"))
    prevu = maintenant.replace(hour=h, minute=m, second=0, microsecond=0)
    ecart = (maintenant - prevu).total_seconds()
    return 0 <= ecart <= FENETRE_HEURES * 3600


async def boucle_planificateur(intervalle: float = 30) -> None:
    """Tâche de fond lancée avec l'appli : envoie le menu une fois par jour."""
    while True:
        try:
            conn = db.connect()
            try:
                if doit_envoyer(lire_reglages(conn), datetime.now()):
                    r = envoyer_menu_du_jour(conn)
                    log.info("Menu du jour envoyé : %s", r)
            finally:
                conn.close()
        except Exception:
            log.exception("Erreur du planificateur de notifications")
        await asyncio.sleep(intervalle)


if __name__ == "__main__":
    # python -m app.notifications : envoie tout de suite le menu du jour
    logging.basicConfig(level=logging.INFO)
    c = db.connect()
    db.init_db(c)
    print(envoyer_menu_du_jour(c))
