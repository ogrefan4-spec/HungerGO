"""Calcul des besoins énergétiques et nutritionnels.

- Métabolisme de base : équation de Mifflin-St Jeor (1990).
- Dépense totale : métabolisme de base x facteur d'activité.
- Objectif : déficit ou surplus appliqué en pourcentage de la dépense totale.
- Macros : protéines en g/kg selon l'objectif, lipides à 30 % des calories,
  glucides pour le reste. Fibres : 30 g/jour (repère ANSES pour un adulte).
"""
from dataclasses import dataclass, asdict

ACTIVITES = {
    "sedentaire": (1.2, "Sédentaire (peu ou pas de sport)"),
    "leger": (1.375, "Légèrement actif (sport 1 à 3 fois/semaine)"),
    "modere": (1.55, "Modérément actif (sport 3 à 5 fois/semaine)"),
    "actif": (1.725, "Très actif (sport 6 à 7 fois/semaine)"),
    "extreme": (1.9, "Extrêmement actif (travail physique + sport)"),
}

# (ajustement des calories, protéines en g par kg de poids)
OBJECTIFS = {
    "perte": (-0.20, 1.8, "Perdre du poids"),
    "maintien": (0.0, 1.4, "Maintenir mon poids"),
    "prise": (0.10, 1.8, "Prendre du muscle / du poids"),
}

REGIMES = {
    "omnivore": "Omnivore",
    "vegetarien": "Végétarien",
    "vegan": "Végétalien (vegan)",
}

# Répartition des calories de la journée entre les repas
REPARTITION_REPAS = {
    "petit_dejeuner": 0.25,
    "dejeuner": 0.35,
    "collation": 0.10,
    "diner": 0.30,
}
NOMS_REPAS = {
    "petit_dejeuner": "Petit-déjeuner",
    "dejeuner": "Déjeuner",
    "collation": "Collation",
    "diner": "Dîner",
}

PART_LIPIDES = 0.30
FIBRES_JOUR = 30.0
CALORIES_MIN = {"homme": 1500, "femme": 1200}


@dataclass
class Profil:
    sexe: str  # "homme" ou "femme"
    age: int
    poids: float  # kg
    taille: float  # cm
    activite: str
    objectif: str
    regime: str = "omnivore"
    exclusions: str = ""  # aliments à éviter, séparés par des virgules

    def valider(self) -> list[str]:
        erreurs = []
        if self.sexe not in ("homme", "femme"):
            erreurs.append("Le sexe doit être « homme » ou « femme ».")
        if not 15 <= self.age <= 100:
            erreurs.append("L'âge doit être compris entre 15 et 100 ans.")
        if not 30 <= self.poids <= 300:
            erreurs.append("Le poids doit être compris entre 30 et 300 kg.")
        if not 120 <= self.taille <= 230:
            erreurs.append("La taille doit être comprise entre 120 et 230 cm.")
        if self.activite not in ACTIVITES:
            erreurs.append("Niveau d'activité inconnu.")
        if self.objectif not in OBJECTIFS:
            erreurs.append("Objectif inconnu.")
        if self.regime not in REGIMES:
            erreurs.append("Régime inconnu.")
        return erreurs

    def liste_exclusions(self) -> list[str]:
        return [e.strip().lower() for e in self.exclusions.split(",") if e.strip()]


@dataclass
class Besoins:
    metabolisme_base: int
    depense_totale: int
    calories: int
    proteines: int
    lipides: int
    glucides: int
    fibres: int
    par_repas: dict

    def to_dict(self) -> dict:
        return asdict(self)


def metabolisme_base(p: Profil) -> float:
    base = 10 * p.poids + 6.25 * p.taille - 5 * p.age
    return base + 5 if p.sexe == "homme" else base - 161


def calculer_besoins(p: Profil) -> Besoins:
    erreurs = p.valider()
    if erreurs:
        raise ValueError(" ".join(erreurs))

    mb = metabolisme_base(p)
    facteur, _ = ACTIVITES[p.activite]
    dt = mb * facteur
    ajustement, prot_par_kg, _ = OBJECTIFS[p.objectif]
    calories = max(dt * (1 + ajustement), CALORIES_MIN[p.sexe])

    proteines = prot_par_kg * p.poids
    lipides = calories * PART_LIPIDES / 9
    glucides = max((calories - proteines * 4 - lipides * 9) / 4, 0)

    par_repas = {}
    for repas, part in REPARTITION_REPAS.items():
        par_repas[repas] = {
            "nom": NOMS_REPAS[repas],
            "calories": round(calories * part),
            "proteines": round(proteines * part),
            "lipides": round(lipides * part),
            "glucides": round(glucides * part),
        }

    return Besoins(
        metabolisme_base=round(mb),
        depense_totale=round(dt),
        calories=round(calories),
        proteines=round(proteines),
        lipides=round(lipides),
        glucides=round(glucides),
        fibres=round(FIBRES_JOUR),
        par_repas=par_repas,
    )
