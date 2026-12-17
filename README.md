# HungerGO

Application web qui calcule tes besoins nutritionnels et te propose chaque matin des repas qui respectent ton quota de calories et de macros.

## État du projet

| Étape | Contenu | État |
|---|---|---|
| 1 | Profil, calcul des besoins, base de recettes | ✅ fait |
| 2 | Menu du jour automatique + liste de courses (stock du frigo saisi à la main) | à venir |
| 3 | Notification du matin sur le téléphone (PWA), hébergement sur Raspberry Pi | à venir |
| 4 | Caméra dans le frigo qui détecte les aliments | à venir |

## Lancer l'application

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Puis ouvre http://localhost:8000 (ou `http://<ip-du-raspberry>:8000` depuis un autre appareil du réseau).
La base SQLite est créée automatiquement dans `data/hungergo.db` au premier lancement.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## Comment les besoins sont calculés

- **Métabolisme de base** : équation de Mifflin-St Jeor.
- **Dépense totale** : métabolisme de base x facteur d'activité (1,2 à 1,9).
- **Objectif** : -20 % pour perdre du poids, +10 % pour en prendre, avec un plancher de 1 200 kcal (femme) / 1 500 kcal (homme).
- **Macros** : protéines 1,4 g/kg (maintien) ou 1,8 g/kg (perte ou prise), lipides 30 % des calories, glucides pour le reste, fibres 30 g.
- **Répartition** : petit-déjeuner 25 %, déjeuner 35 %, collation 10 %, dîner 30 %.

Ce sont des estimations, pas un avis médical.

## Données

- `data/ingredients.csv` : valeurs nutritionnelles pour 100 g des ingrédients de l'appli, issues de la **table Ciqual 2025 de l'ANSES** (colonne `source` = code Ciqual).
- `data/ciqual_2025.csv` : extrait de toute la table Ciqual 2025 (3 484 aliments) avec les valeurs utiles à l'appli.
- `data/correspondance_ciqual.csv` : quel aliment Ciqual correspond à quel ingrédient de l'appli.

Pour mettre à jour à partir d'une nouvelle version de Ciqual (fichier .xlsx téléchargé sur https://ciqual.anses.fr, rubrique Téléchargement) :

```bash
pip install openpyxl
python scripts/import_ciqual.py Table_Ciqual_2025_FR_2025_11_03.xlsx
```

Source des données nutritionnelles : ANSES, Table de composition nutritionnelle des aliments Ciqual 2025, Licence Ouverte / Etalab.
- `data/recettes.json` : recettes de départ (quantités pour 1 portion). On peut en ajouter depuis l'appli (page Recettes, bouton « + Ajouter »).

## Structure

```
app/
  main.py        routes web (FastAPI)
  nutrition.py   calcul des besoins
  recettes.py    calcul des valeurs d'une recette, filtres régime
  db.py          base SQLite et chargement des données
  templates/     pages HTML
  static/        CSS
data/            ingrédients et recettes de départ
tests/           tests automatiques
```
