PROFIL = dict(sexe="homme", age="30", poids="80", taille="180", activite="modere",
              objectif="maintien", regime="vegetarien", exclusions="noix")


def test_redirige_vers_profil_si_vide(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/profil"


def test_enregistrer_profil_puis_besoins(client):
    r = client.post("/profil", data=PROFIL)
    assert r.status_code == 200 and "2759" in r.text
    assert client.get("/api/besoins").json()["calories"] == 2759


def test_profil_invalide_affiche_erreur(client):
    r = client.post("/profil", data={**PROFIL, "age": "5"})
    assert r.status_code == 422 and "âge" in r.text.lower()


def test_liste_et_detail_recettes(client):
    r = client.get("/recettes?repas=petit_dejeuner")
    assert r.status_code == 200 and "Porridge banane et amandes" in r.text
    assert "Saumon" not in r.text
    r = client.get("/recettes/1")
    assert r.status_code == 200 and "kcal" in r.text


def test_regime_grise_recettes_incompatibles(client):
    client.post("/profil", data=PROFIL)
    r = client.get("/recettes?repas=diner")
    assert "hors de ton régime" in r.text  # saumon, cabillaud...


def test_valeurs_recette():
    from app import db, recettes
    conn = db.connect(":memory:")
    db.init_db(conn)
    r = next(x for x in recettes.lister(conn) if x.nom == "Porridge banane et amandes")
    # 60g avoine + 200g lait + 100g banane + 15g amandes
    attendu = 372 * .6 + 46 * 2 + 90 + 634 * .15
    assert abs(r.kcal - attendu) < 1
    assert r.vegetarienne and not r.vegane


def test_creer_recette(client):
    r = client.post("/recettes/nouvelle", data={
        "nom": "Test", "repas": "collation", "temps": "2",
        "ingredient": ["Pomme", "Amandes"], "grammes": ["100", "20"], "etapes": "Manger",
    })
    assert r.status_code == 200 and "Test" in r.text
    assert str(round(54 + 634 * .2)) in r.text


def test_creer_recette_ingredient_inconnu(client):
    r = client.post("/recettes/nouvelle", data={
        "nom": "X", "repas": "collation", "ingredient": ["Licorne"], "grammes": ["10"],
    })
    assert r.status_code == 422 and "Ingrédient inconnu" in r.text
