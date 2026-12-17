"""Lecture des recettes et calcul de leurs valeurs nutritionnelles."""
import json
from dataclasses import dataclass, field

from .nutrition import NOMS_REPAS

CATEGORIES_VIANDE_POISSON = {"viande", "poisson"}
CATEGORIES_ANIMALES = CATEGORIES_VIANDE_POISSON | {"oeuf", "laitier"}
INGREDIENTS_ANIMAUX = {"miel"}


@dataclass
class Ligne:
    nom: str
    categorie: str
    grammes: float
    ingredient_id: int = 0


@dataclass
class Recette:
    id: int
    nom: str
    repas: str
    temps: int
    etapes: list[str]
    lignes: list[Ligne] = field(default_factory=list)
    kcal: float = 0
    proteines: float = 0
    glucides: float = 0
    lipides: float = 0
    fibres: float = 0

    @property
    def nom_repas(self) -> str:
        return NOMS_REPAS.get(self.repas, self.repas)

    @property
    def vegetarienne(self) -> bool:
        return not any(l.categorie in CATEGORIES_VIANDE_POISSON for l in self.lignes)

    @property
    def vegane(self) -> bool:
        return not any(
            l.categorie in CATEGORIES_ANIMALES or l.nom.lower() in INGREDIENTS_ANIMAUX
            for l in self.lignes
        )

    def compatible(self, regime: str, exclusions: list[str]) -> bool:
        if regime == "vegetarien" and not self.vegetarienne:
            return False
        if regime == "vegan" and not self.vegane:
            return False
        noms = [l.nom.lower() for l in self.lignes]
        return not any(ex in n for ex in exclusions for n in noms)


def _construire(conn, row) -> Recette:
    r = Recette(id=row["id"], nom=row["nom"], repas=row["repas"], temps=row["temps"],
                etapes=json.loads(row["etapes"]))
    lignes = conn.execute(
        """SELECT i.id, i.nom, i.categorie, i.kcal, i.proteines, i.glucides, i.lipides, i.fibres, ri.grammes
           FROM recette_ingredients ri JOIN ingredients i ON i.id = ri.ingredient_id
           WHERE ri.recette_id = ? ORDER BY ri.grammes DESC""",
        (row["id"],),
    ).fetchall()
    for l in lignes:
        f = l["grammes"] / 100
        r.lignes.append(Ligne(l["nom"], l["categorie"], l["grammes"], l["id"]))
        r.kcal += l["kcal"] * f
        r.proteines += l["proteines"] * f
        r.glucides += l["glucides"] * f
        r.lipides += l["lipides"] * f
        r.fibres += l["fibres"] * f
    for attr in ("kcal", "proteines", "glucides", "lipides", "fibres"):
        setattr(r, attr, round(getattr(r, attr), 1))
    return r


def lister(conn, repas: str | None = None) -> list[Recette]:
    if repas:
        rows = conn.execute("SELECT * FROM recettes WHERE repas = ? ORDER BY nom", (repas,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM recettes ORDER BY repas, nom").fetchall()
    return [_construire(conn, row) for row in rows]


def obtenir(conn, recette_id: int) -> Recette | None:
    row = conn.execute("SELECT * FROM recettes WHERE id = ?", (recette_id,)).fetchone()
    return _construire(conn, row) if row else None
