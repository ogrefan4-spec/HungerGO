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


def kcal(nom):
    import csv
    from app.db import DATA_DIR
    with open(DATA_DIR / "ingredients.csv", encoding="utf-8") as f:
        return next(float(l["kcal"]) for l in csv.DictReader(f) if l["nom"] == nom)


def test_valeurs_recette():
    from app import db, recettes
    conn = db.connect(":memory:")
    db.init_db(conn)
    r = next(x for x in recettes.lister(conn) if x.nom == "Porridge banane et amandes")
    # 60g avoine + 200g lait + 100g banane + 15g amandes
    attendu = (kcal("Flocons d'avoine") * .6 + kcal("Lait demi-écrémé") * 2
               + kcal("Banane") + kcal("Amandes") * .15)
    assert abs(r.kcal - attendu) < 1
    assert r.vegetarienne and not r.vegane


def test_creer_recette(client):
    r = client.post("/recettes/nouvelle", data={
        "nom": "Test", "repas": "collation", "temps": "2",
        "ingredient": ["Pomme", "Amandes"], "grammes": ["100", "20"], "etapes": "Manger",
    })
    assert r.status_code == 200 and "Test" in r.text
    assert f"{round(kcal('Pomme') + kcal('Amandes') * .2)}<span>kcal" in r.text


def test_creer_recette_ingredient_inconnu(client):
    r = client.post("/recettes/nouvelle", data={
        "nom": "X", "repas": "collation", "ingredient": ["Licorne"], "grammes": ["10"],
    })
    assert r.status_code == 422 and "Ingrédient inconnu" in r.text


def test_menu_du_jour_et_regeneration(client):
    client.post("/profil", data=PROFIL)
    r = client.get("/")
    assert r.status_code == 200 and "Petit-déjeuner" in r.text and "Dîner" in r.text
    r = client.post("/menu/regenerer", data={"jour": "2026-12-17", "mode": "frigo"})
    assert r.status_code == 200 and "avec ce que j" in r.text
    api = client.get("/api/menu?jour=2026-12-17").json()
    assert api["mode"] == "frigo" and len(api["plats"]) == 4


def test_frigo_et_courses(client):
    client.post("/profil", data=PROFIL)
    r = client.post("/frigo", data={"ingredient": "Banane", "grammes": "300", "action": "ajouter"})
    assert r.status_code == 200 and "Banane" in r.text
    r = client.post("/frigo", data={"ingredient": "Licorne", "grammes": "3"})
    assert r.status_code == 422
    r = client.get("/courses?jours=3")
    assert r.status_code == 200 and "J'ai acheté" in r.text
    r = client.post("/courses/achete", data={"achat_1": "500"})
    assert r.status_code == 200 and "Flocons d" in r.text


def test_changer_profil_recalcule_menu(client):
    client.post("/profil", data=PROFIL)
    avant = client.get("/api/menu").json()["objectif_kcal"]
    client.post("/profil", data={**PROFIL, "objectif": "perte"})
    apres = client.get("/api/menu").json()
    assert apres["objectif_kcal"] < avant
    assert abs(apres["total_kcal"] - apres["objectif_kcal"]) / apres["objectif_kcal"] < 0.1
