"""Import de la table Ciqual (ANSES) dans HungerGO.

Usage :
    pip install openpyxl
    python scripts/import_ciqual.py chemin/Table_Ciqual_2025_FR_2025_11_03.xlsx

Le fichier se télécharge sur https://ciqual.anses.fr (rubrique Téléchargement).

Le script :
1. écrit data/ciqual_2025.csv : tous les aliments Ciqual avec les valeurs utiles
   à l'appli (pour 100 g) ;
2. met à jour data/ingredients.csv à partir de data/correspondance_ciqual.csv,
   qui associe chaque ingrédient de l'appli à un code d'aliment Ciqual.

Conventions : « < x » et « traces » valent 0, « - » (non renseigné) vaut 0.
Données Ciqual : Licence Ouverte / Etalab, source ANSES.
"""
import csv
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

# Début du nom de colonne Ciqual (sauts de ligne remplacés par des espaces) -> nom dans notre CSV
COLONNES = {
    "alim_code": "code",
    "alim_nom_fr": "nom",
    "alim_grp_nom_fr": "groupe",
    "alim_ssgrp_nom_fr": "sous_groupe",
    "Energie, Règlement UE N° 1169 2011 (kcal": "kcal",
    "Protéines, N x facteur de Jones": "proteines",
    "Glucides (g": "glucides",
    "Lipides (g": "lipides",
    "Fibres alimentaires": "fibres",
    "Sucres (g": "sucres",
    "AG saturés": "ag_satures",
    "Sel chlorure de sodium": "sel",
}
NUMERIQUES = ["kcal", "proteines", "glucides", "lipides", "fibres", "sucres", "ag_satures", "sel"]


def nombre(v) -> float:
    if v is None:
        return 0.0
    s = str(v).strip().replace(",", ".")
    if not s or s == "-" or s.lower() == "traces" or s.startswith("<"):
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def lire_xlsx(chemin: Path) -> list[dict]:
    import openpyxl

    wb = openpyxl.load_workbook(chemin, read_only=True)
    ws = wb.worksheets[0]
    lignes = ws.iter_rows(values_only=True)
    entetes = [" ".join(str(c or "").split()) for c in next(lignes)]
    index = {}
    for debut, cle in COLONNES.items():
        trouves = [i for i, e in enumerate(entetes) if e.startswith(debut)]
        if not trouves:
            raise SystemExit(f"Colonne introuvable dans le fichier Ciqual : {debut}")
        index[cle] = trouves[0]
    aliments = []
    for row in lignes:
        if not row or row[index["code"]] is None:
            continue
        a = {cle: row[i] for cle, i in index.items()}
        for k in NUMERIQUES:
            a[k] = round(nombre(a[k]), 2)
        a["code"] = str(a["code"]).strip()
        aliments.append(a)
    return aliments


def ecrire_ciqual(aliments: list[dict], chemin: Path) -> None:
    with open(chemin, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(COLONNES.values()))
        w.writeheader()
        w.writerows(aliments)


def maj_ingredients(aliments: list[dict]) -> int:
    par_code = {a["code"]: a for a in aliments}
    with open(DATA / "correspondance_ciqual.csv", encoding="utf-8") as f:
        correspondance = {l["nom"]: l["code_ciqual"] for l in csv.DictReader(f)}
    chemin = DATA / "ingredients.csv"
    with open(chemin, encoding="utf-8") as f:
        ingredients = list(csv.DictReader(f))
    n = 0
    for ing in ingredients:
        code = correspondance.get(ing["nom"])
        if not code:
            continue
        if code not in par_code:
            print(f"Attention : code {code} absent de Ciqual pour {ing['nom']}")
            continue
        a = par_code[code]
        for k in ("kcal", "proteines", "glucides", "lipides", "fibres"):
            ing[k] = a[k]
        ing["source"] = f"ciqual:{code}"
        if not a["kcal"]:
            # Énergie non renseignée par Ciqual : on la recalcule à partir des macros
            # (coefficients du règlement UE 1169/2011).
            ing["kcal"] = round(4 * a["proteines"] + 4 * a["glucides"] + 9 * a["lipides"] + 2 * a["fibres"], 1)
            ing["source"] += " (kcal recalculées)"
        n += 1
    champs = ["nom", "categorie", "kcal", "proteines", "glucides", "lipides", "fibres", "source"]
    with open(chemin, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=champs)
        w.writeheader()
        for ing in ingredients:
            ing["source"] = ing.get("source") or "approx"
            w.writerow({k: ing[k] for k in champs})
    return n


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    aliments = lire_xlsx(Path(sys.argv[1]))
    ecrire_ciqual(aliments, DATA / "ciqual_2025.csv")
    print(f"{len(aliments)} aliments écrits dans data/ciqual_2025.csv")
    print(f"{maj_ingredients(aliments)} ingrédients mis à jour dans data/ingredients.csv")


if __name__ == "__main__":
    main()
