"""Génération du menu du jour.

Pour chaque repas (petit-déjeuner, déjeuner, collation, dîner), on prend les
recettes compatibles avec le régime, on ajuste la portion (x0,5 à x2, par pas
de 0,25) pour approcher les calories prévues pour ce repas, puis on teste
toutes les combinaisons et on garde celle qui colle le mieux à la journée :
calories d'abord, puis protéines, glucides et lipides.

On évite de reprendre une recette servie les 2 jours précédents, et on
favorise les recettes faisables avec le stock du frigo.

Mode « frigo » : uniquement des recettes dont tous les ingrédients sont dans
le stock, en quantité suffisante pour la journée entière quand c'est possible.
"""
import itertools
import json
import random
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

from . import recettes as rec
from . import stock as stk
from .nutrition import NOMS_REPAS, REPARTITION_REPAS, Besoins, Profil

FACTEUR_MIN, FACTEUR_MAX, PAS = 0.5, 2.0, 0.25
JOURS_SANS_REPETITION = 2


@dataclass
class Plat:
    repas: str
    recette: rec.Recette
    facteur: float

    @property
    def nom_repas(self) -> str:
        return NOMS_REPAS[self.repas]

    def _x(self, v: float) -> float:
        return v * self.facteur

    @property
    def kcal(self): return self._x(self.recette.kcal)
    @property
    def proteines(self): return self._x(self.recette.proteines)
    @property
    def glucides(self): return self._x(self.recette.glucides)
    @property
    def lipides(self): return self._x(self.recette.lipides)
    @property
    def fibres(self): return self._x(self.recette.fibres)

    def quantites(self) -> list[tuple[rec.Ligne, float]]:
        return [(l, arrondir_grammes(l.grammes * self.facteur)) for l in self.recette.lignes]


@dataclass
class Menu:
    jour: str
    mode: str
    plats: list[Plat]
    version: int = 0
    cuisine: bool = False
    alertes: list[str] | None = None

    def total(self, attr: str) -> float:
        return sum(getattr(p, attr) for p in self.plats)

    def besoins_ingredients(self) -> dict[int, float]:
        tot: dict[int, float] = {}
        for p in self.plats:
            for l, g in p.quantites():
                tot[l.ingredient_id] = tot.get(l.ingredient_id, 0) + g
        return tot


def sans_accents(texte: str) -> str:
    return unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()


def arrondir_grammes(g: float) -> float:
    if g < 20:
        return round(g)
    return round(g / 5) * 5


def facteur_pour(recette: rec.Recette, cible_kcal: float) -> float:
    if recette.kcal <= 0:
        return 1.0
    f = cible_kcal / recette.kcal
    f = round(f / PAS) * PAS
    return min(max(f, FACTEUR_MIN), FACTEUR_MAX)


def _manques(besoin: dict[int, float], stock: dict[int, float]) -> float:
    """Grammes manquants au total."""
    return sum(max(g - stock.get(iid, 0), 0) for iid, g in besoin.items())


def _faisable_avec_stock(r: rec.Recette, stock: dict[int, float]) -> bool:
    return all(stock.get(l.ingredient_id, 0) > 0 for l in r.lignes)


def generer(conn, jour: str, profil: Profil, besoins: Besoins, mode: str = "normal",
            exclure: set[int] | None = None, graine: int = 0) -> Menu:
    toutes = [r for r in rec.lister(conn) if r.compatible(profil.regime, profil.liste_exclusions())]
    stock = stk.lire(conn)
    recentes = recettes_recentes(conn, jour)
    exclure = exclure or set()
    alertes = []
    hasard = random.Random(f"{jour}-{graine}")

    candidats: dict[str, list[tuple[rec.Recette, float]]] = {}
    for repas in REPARTITION_REPAS:
        cible = besoins.par_repas[repas]["calories"]
        liste = [r for r in toutes if r.repas == repas]
        if mode == "frigo":
            faisables = [r for r in liste if _faisable_avec_stock(r, stock)]
            if not faisables:
                alertes.append(f"{NOMS_REPAS[repas]} : rien de faisable avec le frigo, il faudra acheter des ingrédients.")
            else:
                liste = faisables
        if not liste:
            continue
        sans_exclues = [r for r in liste if r.id not in exclure]
        liste = sans_exclues or liste
        candidats[repas] = [(r, facteur_pour(r, cible)) for r in liste]

    if not candidats:
        return Menu(jour, mode, [], alertes=["Aucune recette compatible avec ton profil."])

    cibles = (besoins.calories, besoins.proteines, besoins.glucides, besoins.lipides)
    poids_manque = 2.0 if mode == "frigo" else 0.15

    def score(combo) -> float:
        kcal = sum(r.kcal * f for r, f in combo)
        p = sum(r.proteines * f for r, f in combo)
        g = sum(r.glucides * f for r, f in combo)
        l = sum(r.lipides * f for r, f in combo)
        s = (3 * abs(kcal - cibles[0]) / cibles[0] + 2 * abs(p - cibles[1]) / cibles[1]
             + abs(g - cibles[2]) / max(cibles[2], 1) + abs(l - cibles[3]) / cibles[3])
        s += 0.4 * sum(1 for r, _ in combo if r.id in recentes)
        besoin: dict[int, float] = {}
        for r, f in combo:
            for li in r.lignes:
                besoin[li.ingredient_id] = besoin.get(li.ingredient_id, 0) + li.grammes * f
        s += poids_manque * _manques(besoin, stock) / max(sum(besoin.values()), 1)
        return s

    meilleur, meilleur_score = None, float("inf")
    for combo in itertools.product(*candidats.values()):
        sc = score(combo) + hasard.random() * 0.08  # un peu de variété entre deux menus proches
        if sc < meilleur_score:
            meilleur, meilleur_score = combo, sc

    # Ajustement fin des portions : on essaie +/- 0,25 sur chaque plat tant que ça améliore
    meilleur = list(meilleur)
    meilleur_score = score(meilleur)
    for _ in range(10):
        ameliore = False
        for i, (r, f) in enumerate(meilleur):
            for nf in (f - PAS, f + PAS):
                if not FACTEUR_MIN <= nf <= FACTEUR_MAX:
                    continue
                essai = meilleur[:i] + [(r, nf)] + meilleur[i + 1:]
                sc = score(essai)
                if sc < meilleur_score - 1e-9:
                    meilleur, meilleur_score, ameliore = essai, sc, True
        if not ameliore:
            break

    plats = [Plat(repas, r, f) for repas, (r, f) in zip(candidats.keys(), meilleur)]
    menu = Menu(jour, mode, plats, alertes=alertes)
    if mode == "frigo":
        manque = _manques(menu.besoins_ingredients(), stock)
        if manque > 0 and not alertes:
            alertes.append("Le frigo ne suffit pas pour toute la journée : regarde la liste de courses.")
    return menu


def recettes_recentes(conn, jour: str) -> set[int]:
    d = date.fromisoformat(jour)
    jours = [(d - timedelta(days=i)).isoformat() for i in range(1, JOURS_SANS_REPETITION + 1)]
    ids = set()
    for row in conn.execute(
        f"SELECT contenu FROM menus WHERE jour IN ({','.join('?' * len(jours))})", jours
    ):
        ids |= {p["recette_id"] for p in json.loads(row["contenu"])}
    return ids


def enregistrer(conn, menu: Menu) -> None:
    contenu = json.dumps([{"repas": p.repas, "recette_id": p.recette.id, "facteur": p.facteur} for p in menu.plats])
    conn.execute(
        """INSERT INTO menus (jour, mode, contenu, version, cuisine) VALUES (?, ?, ?, ?, 0)
           ON CONFLICT(jour) DO UPDATE SET mode=excluded.mode, contenu=excluded.contenu,
             version=excluded.version, cuisine=0""",
        (menu.jour, menu.mode, contenu, menu.version),
    )


def charger(conn, jour: str) -> Menu | None:
    row = conn.execute("SELECT * FROM menus WHERE jour = ?", (jour,)).fetchone()
    if row is None:
        return None
    plats = []
    for p in json.loads(row["contenu"]):
        r = rec.obtenir(conn, p["recette_id"])
        if r is not None:
            plats.append(Plat(p["repas"], r, p["facteur"]))
    return Menu(jour, row["mode"], plats, version=row["version"], cuisine=bool(row["cuisine"]), alertes=[])


def obtenir_ou_generer(conn, jour: str, profil: Profil, besoins: Besoins) -> Menu:
    menu = charger(conn, jour)
    if menu is None:
        menu = generer(conn, jour, profil, besoins)
        enregistrer(conn, menu)
        conn.commit()
    return menu


def regenerer(conn, jour: str, profil: Profil, besoins: Besoins, mode: str) -> Menu:
    ancien = charger(conn, jour)
    version = (ancien.version + 1) if ancien else 0
    exclure = {p.recette.id for p in ancien.plats} if ancien else set()
    menu = generer(conn, jour, profil, besoins, mode=mode, exclure=exclure, graine=version)
    menu.version = version
    enregistrer(conn, menu)
    conn.commit()
    return menu


def marquer_cuisine(conn, menu: Menu) -> None:
    """Retire du stock les ingrédients du menu."""
    if menu.cuisine:
        return
    stk.retirer(conn, menu.besoins_ingredients())
    conn.execute("UPDATE menus SET cuisine = 1 WHERE jour = ?", (menu.jour,))
    conn.commit()
    menu.cuisine = True


def liste_courses(conn, jour_debut: str, nb_jours: int, profil: Profil, besoins: Besoins):
    """Ingrédients à acheter pour les nb_jours à venir, stock déduit."""
    d = date.fromisoformat(jour_debut)
    total: dict[int, float] = {}
    menus = []
    for i in range(nb_jours):
        j = (d + timedelta(days=i)).isoformat()
        m = obtenir_ou_generer(conn, j, profil, besoins)
        menus.append(m)
        if m.cuisine:
            continue
        for iid, g in m.besoins_ingredients().items():
            total[iid] = total.get(iid, 0) + g
    stock = stk.lire(conn)
    a_acheter = []
    for iid, g in total.items():
        manque = g - stock.get(iid, 0)
        if manque > 0:
            row = conn.execute("SELECT nom, categorie FROM ingredients WHERE id = ?", (iid,)).fetchone()
            a_acheter.append({
                "ingredient_id": iid, "nom": row["nom"], "grammes": arrondir_grammes(manque),
                "rayon": stk.RAYONS.get(row["categorie"], "Autres"),
            })
    a_acheter.sort(key=lambda x: (x["rayon"], sans_accents(x["nom"])))
    return a_acheter, menus
