import pytest

from app import db, menu as mn, stock as stk
from app.nutrition import Profil, calculer_besoins

JOUR = "2026-12-17"


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    return c


def ing_id(conn, nom):
    return conn.execute("SELECT id FROM ingredients WHERE nom = ?", (nom,)).fetchone()["id"]


@pytest.mark.parametrize("profil", [
    Profil("homme", 30, 80, 180, "modere", "maintien"),
    Profil("femme", 28, 60, 165, "leger", "perte"),
    Profil("homme", 22, 70, 178, "actif", "prise"),
])
def test_menu_respecte_les_calories(conn, profil):
    b = calculer_besoins(profil)
    m = mn.generer(conn, JOUR, profil, b)
    assert [p.repas for p in m.plats] == ["petit_dejeuner", "dejeuner", "collation", "diner"]
    assert abs(m.total("kcal") - b.calories) / b.calories < 0.05
    assert abs(m.total("proteines") - b.proteines) / b.proteines < 0.20


def test_menu_respecte_regime_et_exclusions(conn):
    p = Profil("femme", 40, 70, 170, "sedentaire", "perte", "vegan", "amande")
    b = calculer_besoins(p)
    for jour in ("2026-12-17", "2026-12-18", "2026-12-19"):
        m = mn.generer(conn, jour, p, b)
        mn.enregistrer(conn, m)
        for plat in m.plats:
            assert plat.recette.vegane
            assert not any("amande" in l.nom.lower() for l in plat.recette.lignes)


def test_pas_de_repetition_immediate(conn):
    p = Profil("homme", 30, 80, 180, "modere", "maintien")
    b = calculer_besoins(p)
    m1 = mn.generer(conn, "2026-12-17", p, b)
    mn.enregistrer(conn, m1)
    m2 = mn.generer(conn, "2026-12-18", p, b)
    assert not {x.recette.id for x in m1.plats} & {x.recette.id for x in m2.plats}


def test_regenerer_change_le_menu(conn):
    p = Profil("homme", 30, 80, 180, "modere", "maintien")
    b = calculer_besoins(p)
    m1 = mn.obtenir_ou_generer(conn, JOUR, p, b)
    m2 = mn.regenerer(conn, JOUR, p, b, "normal")
    assert {x.recette.id for x in m1.plats} != {x.recette.id for x in m2.plats}
    assert mn.charger(conn, JOUR).version == 1


def test_mode_frigo_utilise_le_stock(conn):
    p = Profil("homme", 30, 80, 180, "modere", "maintien")
    b = calculer_besoins(p)
    # De quoi faire : porridge banane, wrap thon, kiwi chocolat, omelette champignons
    for nom in ["Flocons d'avoine", "Lait demi-écrémé", "Banane", "Amandes", "Tortilla de blé",
                "Thon au naturel (conserve)", "Avocat", "Salade verte", "Tomate", "Kiwi",
                "Chocolat noir 70%", "Œuf", "Champignons de Paris", "Emmental râpé", "Pain complet",
                "Huile d'olive"]:
        stk.definir(conn, ing_id(conn, nom), 2000)
    m = mn.generer(conn, JOUR, p, b, mode="frigo")
    stock = stk.lire(conn)
    for plat in m.plats:
        assert all(stock.get(l.ingredient_id, 0) > 0 for l in plat.recette.lignes), plat.recette.nom
    assert not m.alertes


def test_mode_frigo_vide_previent(conn):
    p = Profil("homme", 30, 80, 180, "modere", "maintien")
    m = mn.generer(conn, JOUR, p, calculer_besoins(p), mode="frigo")
    assert len(m.alertes) == 4 and len(m.plats) == 4


def test_courses_deduit_le_stock(conn):
    p = Profil("homme", 30, 80, 180, "modere", "maintien")
    b = calculer_besoins(p)
    liste, _ = mn.liste_courses(conn, JOUR, 1, p, b)
    assert liste
    premier = liste[0]
    stk.definir(conn, premier["ingredient_id"], premier["grammes"] + 10)
    liste2, _ = mn.liste_courses(conn, JOUR, 1, p, b)
    assert premier["ingredient_id"] not in {x["ingredient_id"] for x in liste2}


def test_courses_plusieurs_jours(conn):
    p = Profil("homme", 30, 80, 180, "modere", "maintien")
    b = calculer_besoins(p)
    l1, m1 = mn.liste_courses(conn, JOUR, 1, p, b)
    l7, m7 = mn.liste_courses(conn, JOUR, 7, p, b)
    assert len(m7) == 7 and sum(x["grammes"] for x in l7) > sum(x["grammes"] for x in l1)


def test_cuisiner_retire_du_stock(conn):
    p = Profil("homme", 30, 80, 180, "modere", "maintien")
    m = mn.obtenir_ou_generer(conn, JOUR, p, calculer_besoins(p))
    besoins = m.besoins_ingredients()
    for iid, g in besoins.items():
        stk.definir(conn, iid, g + 100)
    mn.marquer_cuisine(conn, m)
    mn.marquer_cuisine(conn, m)  # deux fois ne retire pas deux fois
    stock = stk.lire(conn)
    assert all(stock[iid] == 100 for iid in besoins)
