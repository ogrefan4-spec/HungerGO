"""HungerGO : application web de menus adaptés à vos besoins nutritionnels."""
import asyncio
import os
import re
import sqlite3
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import db, menu as mn, notifications as notif, recettes, stock as stk
from .nutrition import ACTIVITES, NOMS_REPAS, OBJECTIFS, REGIMES, Profil, calculer_besoins

BASE = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(_app):
    conn = db.connect()
    db.init_db(conn)
    conn.close()
    tache = None
    if os.environ.get("HUNGERGO_PLANIFICATEUR", "1") != "0":
        tache = asyncio.create_task(notif.boucle_planificateur())
    yield
    if tache:
        tache.cancel()


app = FastAPI(title="HungerGO", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")


def get_conn():
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


def lire_profil(conn) -> Profil | None:
    row = conn.execute("SELECT * FROM profil WHERE id = 1").fetchone()
    if row is None:
        return None
    d = dict(row)
    d.pop("id")
    return Profil(**d)


def page(request: Request, nom: str, **ctx):
    return templates.TemplateResponse(request, nom, {"noms_repas": NOMS_REPAS, **ctx})


def jour_valide(jour: str | None) -> str:
    try:
        return date.fromisoformat(jour).isoformat() if jour else date.today().isoformat()
    except ValueError:
        return date.today().isoformat()


@app.get("/", response_class=HTMLResponse)
def menu_du_jour(request: Request, jour: str | None = None, conn=Depends(get_conn)):
    profil = lire_profil(conn)
    if profil is None:
        return RedirectResponse("/profil", status_code=303)
    jour = jour_valide(jour)
    besoins = calculer_besoins(profil)
    menu = mn.obtenir_ou_generer(conn, jour, profil, besoins)
    d = date.fromisoformat(jour)
    return page(request, "menu.html", menu=menu, besoins=besoins, jour=d,
                veille=(d - timedelta(days=1)).isoformat(), lendemain=(d + timedelta(days=1)).isoformat(),
                aujourdhui=date.today())


@app.post("/menu/regenerer")
def menu_regenerer(jour: str = Form(...), mode: str = Form("normal"), conn=Depends(get_conn)):
    profil = lire_profil(conn)
    if profil is None:
        return RedirectResponse("/profil", status_code=303)
    jour = jour_valide(jour)
    mn.regenerer(conn, jour, profil, calculer_besoins(profil), "frigo" if mode == "frigo" else "normal")
    return RedirectResponse(f"/?jour={jour}", status_code=303)


@app.post("/menu/cuisine")
def menu_cuisine(jour: str = Form(...), conn=Depends(get_conn)):
    m = mn.charger(conn, jour_valide(jour))
    if m is not None:
        mn.marquer_cuisine(conn, m)
    return RedirectResponse(f"/?jour={jour_valide(jour)}", status_code=303)


@app.get("/api/menu")
def api_menu(jour: str | None = None, conn=Depends(get_conn)):
    profil = lire_profil(conn)
    if profil is None:
        raise HTTPException(404, "Aucun profil enregistré")
    besoins = calculer_besoins(profil)
    m = mn.obtenir_ou_generer(conn, jour_valide(jour), profil, besoins)
    return {
        "jour": m.jour,
        "mode": m.mode,
        "objectif_kcal": besoins.calories,
        "total_kcal": round(m.total("kcal")),
        "plats": [
            {"repas": p.nom_repas, "recette": p.recette.nom, "recette_id": p.recette.id,
             "portion": p.facteur, "kcal": round(p.kcal), "proteines": round(p.proteines),
             "glucides": round(p.glucides), "lipides": round(p.lipides)}
            for p in m.plats
        ],
    }


@app.get("/besoins", response_class=HTMLResponse)
def besoins_page(request: Request, conn=Depends(get_conn)):
    profil = lire_profil(conn)
    if profil is None:
        return RedirectResponse("/profil", status_code=303)
    return page(request, "accueil.html", profil=profil, besoins=calculer_besoins(profil),
                activites=ACTIVITES, objectifs=OBJECTIFS, regimes=REGIMES)


def noms_ingredients(conn) -> list[str]:
    return [i["nom"] for i in conn.execute("SELECT nom FROM ingredients ORDER BY nom")]


@app.get("/frigo", response_class=HTMLResponse)
def frigo(request: Request, conn=Depends(get_conn)):
    return page(request, "frigo.html", stock=stk.lister(conn), ingredients=noms_ingredients(conn), erreur=None)


@app.post("/frigo", response_class=HTMLResponse)
def frigo_maj(request: Request, ingredient: str = Form(...), grammes: str = Form("0"),
              action: str = Form("definir"), conn=Depends(get_conn)):
    row = conn.execute("SELECT id FROM ingredients WHERE nom = ?", (ingredient.strip(),)).fetchone()
    try:
        g = float(grammes.replace(",", "."))
    except ValueError:
        g = -1
    if row is None or g < 0:
        erreur = "Ingrédient inconnu." if row is None else "Quantité invalide."
        return templates.TemplateResponse(
            request, "frigo.html",
            {"stock": stk.lister(conn), "ingredients": noms_ingredients(conn), "erreur": erreur,
             "noms_repas": NOMS_REPAS}, status_code=422)
    if action == "ajouter":
        stk.ajouter(conn, {row["id"]: g})
    else:
        stk.definir(conn, row["id"], g)
    conn.commit()
    return RedirectResponse("/frigo", status_code=303)


@app.get("/courses", response_class=HTMLResponse)
def courses(request: Request, jours: int = 1, jour: str | None = None, conn=Depends(get_conn)):
    profil = lire_profil(conn)
    if profil is None:
        return RedirectResponse("/profil", status_code=303)
    jours = jours if jours in (1, 3, 7) else 1
    debut = jour_valide(jour)
    liste, menus = mn.liste_courses(conn, debut, jours, profil, calculer_besoins(profil))
    rayons: dict[str, list] = {}
    for item in liste:
        rayons.setdefault(item["rayon"], []).append(item)
    return page(request, "courses.html", rayons=rayons, jours=jours, debut=debut, menus=menus)


@app.post("/courses/achete")
async def courses_achete(request: Request, conn=Depends(get_conn)):
    form = await request.form()
    achats = {}
    for cle, valeur in form.multi_items():
        if cle.startswith("achat_"):
            try:
                achats[int(cle[6:])] = float(valeur)
            except ValueError:
                continue
    stk.ajouter(conn, achats)
    conn.commit()
    return RedirectResponse("/frigo", status_code=303)


@app.get("/profil", response_class=HTMLResponse)
def profil_form(request: Request, conn=Depends(get_conn)):
    return page(request, "profil.html", profil=lire_profil(conn), erreurs=[],
                activites=ACTIVITES, objectifs=OBJECTIFS, regimes=REGIMES)


@app.post("/profil", response_class=HTMLResponse)
def profil_enregistrer(
    request: Request,
    sexe: str = Form(...), age: int = Form(...), poids: float = Form(...), taille: float = Form(...),
    activite: str = Form(...), objectif: str = Form(...), regime: str = Form("omnivore"),
    exclusions: str = Form(""), conn=Depends(get_conn),
):
    profil = Profil(sexe, age, poids, taille, activite, objectif, regime, exclusions.strip())
    erreurs = profil.valider()
    if erreurs:
        return templates.TemplateResponse(
            request, "profil.html",
            {"profil": profil, "erreurs": erreurs, "activites": ACTIVITES, "objectifs": OBJECTIFS,
             "regimes": REGIMES, "noms_repas": NOMS_REPAS},
            status_code=422,
        )
    conn.execute(
        """INSERT INTO profil (id, sexe, age, poids, taille, activite, objectif, regime, exclusions)
           VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET sexe=excluded.sexe, age=excluded.age, poids=excluded.poids,
             taille=excluded.taille, activite=excluded.activite, objectif=excluded.objectif,
             regime=excluded.regime, exclusions=excluded.exclusions""",
        (profil.sexe, profil.age, profil.poids, profil.taille, profil.activite, profil.objectif,
         profil.regime, profil.exclusions),
    )
    # Le profil a changé : les menus à venir non cuisinés sont recalculés
    conn.execute("DELETE FROM menus WHERE jour >= ? AND cuisine = 0", (date.today().isoformat(),))
    conn.commit()
    return RedirectResponse("/", status_code=303)


@app.get("/recettes", response_class=HTMLResponse)
def recettes_liste(request: Request, repas: str | None = None, conn=Depends(get_conn)):
    if repas and repas not in NOMS_REPAS:
        repas = None
    profil = lire_profil(conn)
    liste = recettes.lister(conn, repas)
    return page(request, "recettes.html", recettes=liste, repas_actif=repas, profil=profil,
                besoins=calculer_besoins(profil) if profil else None)


@app.get("/recettes/nouvelle", response_class=HTMLResponse)
def recette_form(request: Request, conn=Depends(get_conn)):
    ingredients = conn.execute("SELECT nom FROM ingredients ORDER BY nom").fetchall()
    return page(request, "recette_form.html", ingredients=[i["nom"] for i in ingredients], erreurs=[])


@app.post("/recettes/nouvelle", response_class=HTMLResponse)
async def recette_creer(request: Request, conn=Depends(get_conn)):
    form = await request.form()
    nom = str(form.get("nom", "")).strip()
    repas = str(form.get("repas", ""))
    erreurs = []
    try:
        temps = int(form.get("temps") or 0)
    except ValueError:
        temps = 0
        erreurs.append("Le temps doit être un nombre de minutes.")
    etapes = [e.strip() for e in str(form.get("etapes", "")).splitlines() if e.strip()]
    ingredients: dict[str, float] = {}
    for nom_ing, grammes in zip(form.getlist("ingredient"), form.getlist("grammes")):
        if not nom_ing or not grammes:
            continue
        try:
            g = float(str(grammes).replace(",", "."))
        except ValueError:
            erreurs.append(f"Quantité invalide pour {nom_ing}.")
            continue
        if g > 0:
            ingredients[str(nom_ing)] = ingredients.get(str(nom_ing), 0) + g
    if not nom:
        erreurs.append("Donne un nom à la recette.")
    if repas not in NOMS_REPAS:
        erreurs.append("Choisis un type de repas.")
    if not ingredients:
        erreurs.append("Ajoute au moins un ingrédient avec une quantité.")
    if not erreurs:
        try:
            rid = db.ajouter_recette(conn, nom, repas, temps, ingredients, etapes)
            conn.commit()
            return RedirectResponse(f"/recettes/{rid}", status_code=303)
        except ValueError as e:
            conn.rollback()
            erreurs.append(str(e))
        except sqlite3.IntegrityError:
            conn.rollback()
            erreurs.append("Une recette porte déjà ce nom.")
    noms = [i["nom"] for i in conn.execute("SELECT nom FROM ingredients ORDER BY nom")]
    return templates.TemplateResponse(
        request, "recette_form.html",
        {"ingredients": noms, "erreurs": erreurs, "noms_repas": NOMS_REPAS}, status_code=422,
    )


@app.get("/recettes/{recette_id}", response_class=HTMLResponse)
def recette_detail(request: Request, recette_id: int, conn=Depends(get_conn)):
    r = recettes.obtenir(conn, recette_id)
    if r is None:
        raise HTTPException(404, "Recette introuvable")
    profil = lire_profil(conn)
    besoins = calculer_besoins(profil) if profil else None
    return page(request, "recette.html", r=r, besoins=besoins)


@app.get("/api/besoins")
def api_besoins(conn=Depends(get_conn)):
    profil = lire_profil(conn)
    if profil is None:
        raise HTTPException(404, "Aucun profil enregistré")
    return JSONResponse(calculer_besoins(profil).to_dict())


# --- PWA et notifications ------------------------------------------------------

@app.get("/manifest.webmanifest")
def manifeste():
    return JSONResponse({
        "name": "HungerGO",
        "short_name": "HungerGO",
        "description": "Ton menu du jour adapté à tes besoins nutritionnels",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#f6f7f4",
        "theme_color": "#2f8f5b",
        "lang": "fr",
        "icons": [
            {"src": "/static/icons/icone-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/static/icons/icone-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "/static/icons/icone-maskable-512.png", "sizes": "512x512", "type": "image/png",
             "purpose": "maskable"},
        ],
    }, media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    # Servi à la racine pour contrôler toute l'appli
    return FileResponse(BASE / "static" / "sw.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-cache"})


@app.get("/notifications", response_class=HTMLResponse)
def notifications_page(request: Request, conn=Depends(get_conn)):
    return page(request, "notifications.html", reglages=notif.lire_reglages(conn),
                abonnements=notif.lister_abonnements(conn), enregistre=request.query_params.get("ok"))


@app.post("/notifications")
def notifications_reglages(heure: str = Form(...), actif: str | None = Form(None), conn=Depends(get_conn)):
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", heure):
        raise HTTPException(422, "Heure invalide")
    notif.ecrire_reglages(conn, actif is not None, heure)
    return RedirectResponse("/notifications?ok=1", status_code=303)


@app.get("/api/push/cle")
def push_cle():
    return {"cle": notif.cle_publique()}


@app.post("/api/push/abonnement")
async def push_abonnement(request: Request, conn=Depends(get_conn)):
    corps = await request.json()
    try:
        notif.enregistrer_abonnement(conn, corps.get("abonnement") or {}, str(corps.get("appareil", "")))
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"ok": True}


@app.post("/api/push/desabonnement")
async def push_desabonnement(request: Request, conn=Depends(get_conn)):
    corps = await request.json()
    notif.supprimer_abonnement(conn, str(corps.get("endpoint", "")))
    return {"ok": True}


@app.post("/api/push/test")
def push_test(conn=Depends(get_conn)):
    message = notif.contenu_menu(conn, date.today().isoformat())
    if message is None:
        raise HTTPException(404, "Aucun profil enregistré")
    return notif.envoyer(conn, message)
