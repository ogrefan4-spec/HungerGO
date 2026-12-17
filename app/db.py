"""Base SQLite : profil, ingrédients, recettes."""
import csv
import json
import os
import sqlite3
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = Path(os.environ.get("HUNGERGO_DB", DATA_DIR / "hungergo.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS profil (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    sexe TEXT NOT NULL,
    age INTEGER NOT NULL,
    poids REAL NOT NULL,
    taille REAL NOT NULL,
    activite TEXT NOT NULL,
    objectif TEXT NOT NULL,
    regime TEXT NOT NULL DEFAULT 'omnivore',
    exclusions TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS ingredients (
    id INTEGER PRIMARY KEY,
    nom TEXT NOT NULL UNIQUE,
    categorie TEXT NOT NULL,
    kcal REAL NOT NULL,
    proteines REAL NOT NULL,
    glucides REAL NOT NULL,
    lipides REAL NOT NULL,
    fibres REAL NOT NULL,
    source TEXT NOT NULL DEFAULT 'approx'
);
CREATE TABLE IF NOT EXISTS recettes (
    id INTEGER PRIMARY KEY,
    nom TEXT NOT NULL UNIQUE,
    repas TEXT NOT NULL,
    temps INTEGER NOT NULL DEFAULT 0,
    etapes TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS stock (
    ingredient_id INTEGER PRIMARY KEY REFERENCES ingredients(id),
    grammes REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS menus (
    jour TEXT PRIMARY KEY,           -- date ISO, ex. 2026-12-17
    mode TEXT NOT NULL,              -- 'normal' ou 'frigo'
    contenu TEXT NOT NULL,           -- JSON : [{"repas", "recette_id", "facteur"}]
    version INTEGER NOT NULL DEFAULT 0,
    cuisine INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS reglages_notif (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    actif INTEGER NOT NULL DEFAULT 1,
    heure TEXT NOT NULL DEFAULT '07:30',  -- HH:MM, heure locale du serveur
    dernier_envoi TEXT                    -- date ISO du dernier envoi automatique
);
CREATE TABLE IF NOT EXISTS abonnements (
    endpoint TEXT PRIMARY KEY,
    donnees TEXT NOT NULL,
    appareil TEXT NOT NULL DEFAULT '',
    cree_le TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS recette_ingredients (
    recette_id INTEGER NOT NULL REFERENCES recettes(id) ON DELETE CASCADE,
    ingredient_id INTEGER NOT NULL REFERENCES ingredients(id),
    grammes REAL NOT NULL,
    PRIMARY KEY (recette_id, ingredient_id)
);
"""


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    # check_same_thread=False : FastAPI peut ouvrir et utiliser la connexion dans deux threads différents
    conn = sqlite3.connect(path or DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    # Toujours resynchroniser : les valeurs nutritionnelles du CSV font foi.
    charger_ingredients(conn, DATA_DIR / "ingredients.csv")
    # Ajoute les recettes de départ manquantes (sans toucher à celles déjà en base)
    charger_recettes(conn, DATA_DIR / "recettes.json")
    conn.commit()


def charger_ingredients(conn: sqlite3.Connection, chemin: Path, source: str = "approx") -> int:
    with open(chemin, encoding="utf-8") as f:
        lignes = list(csv.DictReader(f))
    for l in lignes:
        conn.execute(
            """INSERT INTO ingredients (nom, categorie, kcal, proteines, glucides, lipides, fibres, source)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(nom) DO UPDATE SET categorie=excluded.categorie, kcal=excluded.kcal,
                 proteines=excluded.proteines, glucides=excluded.glucides, lipides=excluded.lipides,
                 fibres=excluded.fibres, source=excluded.source""",
            (l["nom"], l["categorie"], float(l["kcal"]), float(l["proteines"]),
             float(l["glucides"]), float(l["lipides"]), float(l["fibres"]),
             l.get("source") or source),
        )
    return len(lignes)


def charger_recettes(conn: sqlite3.Connection, chemin: Path) -> int:
    with open(chemin, encoding="utf-8") as f:
        recettes = json.load(f)
    existantes = {row["nom"] for row in conn.execute("SELECT nom FROM recettes")}
    n = 0
    for r in recettes:
        if r["nom"] in existantes:
            continue
        ajouter_recette(conn, r["nom"], r["repas"], r.get("temps", 0), r["ingredients"], r.get("etapes", []))
        n += 1
    return n


def ajouter_recette(conn, nom: str, repas: str, temps: int, ingredients: dict[str, float], etapes: list[str]) -> int:
    ids = {}
    for nom_ing in ingredients:
        row = conn.execute("SELECT id FROM ingredients WHERE nom = ?", (nom_ing,)).fetchone()
        if row is None:
            raise ValueError(f"Ingrédient inconnu : {nom_ing}")
        ids[nom_ing] = row["id"]
    cur = conn.execute(
        "INSERT INTO recettes (nom, repas, temps, etapes) VALUES (?, ?, ?, ?)",
        (nom, repas, temps, json.dumps(etapes, ensure_ascii=False)),
    )
    rid = cur.lastrowid
    for nom_ing, grammes in ingredients.items():
        conn.execute(
            "INSERT INTO recette_ingredients (recette_id, ingredient_id, grammes) VALUES (?, ?, ?)",
            (rid, ids[nom_ing], float(grammes)),
        )
    return rid
