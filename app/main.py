"""HungerGO : application web de menus adaptés à vos besoins nutritionnels."""
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import db, recettes
from .nutrition import ACTIVITES, NOMS_REPAS, OBJECTIFS, REGIMES, Profil, calculer_besoins

BASE = Path(__file__).resolve().parent


@asynccontextmanager
async def lifespan(_app):
    conn = db.connect()
    db.init_db(conn)
    conn.close()
    yield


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


@app.get("/", response_class=HTMLResponse)
def accueil(request: Request, conn=Depends(get_conn)):
    profil = lire_profil(conn)
    if profil is None:
        return RedirectResponse("/profil", status_code=303)
    return page(request, "accueil.html", profil=profil, besoins=calculer_besoins(profil),
                activites=ACTIVITES, objectifs=OBJECTIFS, regimes=REGIMES)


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
