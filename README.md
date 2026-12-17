# HungerGO

Application web qui calcule tes besoins nutritionnels et te propose chaque matin des repas qui respectent ton quota de calories et de macros.

## État du projet

| Étape | Contenu | État |
|---|---|---|
| 1 | Profil, calcul des besoins, base de recettes | ✅ fait |
| 2 | Menu du jour automatique + liste de courses (stock du frigo saisi à la main) | ✅ fait |
| 3 | Notification du matin sur le téléphone (PWA), hébergement sur Raspberry Pi | ✅ fait |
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

## Installer sur le Raspberry Pi

Ce qu'il faut : un Raspberry Pi (3, 4 ou 5) avec Raspberry Pi OS et un accès internet. Tout est gratuit.

### 1. Installer l'appli

```bash
sudo apt update && sudo apt install -y git python3-venv
git clone https://github.com/ogrefan4-spec/HungerGO.git
cd HungerGO
./deploy/installer.sh
```

Le script règle le fuseau horaire sur Paris, installe les dépendances et crée un service qui démarre HungerGO automatiquement (même après une coupure de courant).

Commandes utiles :

```bash
sudo systemctl status hungergo      # état
journalctl -u hungergo -f           # journaux en direct
git pull && sudo systemctl restart hungergo   # mettre à jour
```

### 2. Le HTTPS avec Tailscale (obligatoire pour les notifications)

Les téléphones n'autorisent les notifications web que sur une adresse en `https://`. Tailscale (gratuit pour un usage perso) donne au Pi une adresse HTTPS privée, accessible uniquement depuis tes appareils, même hors de chez toi.

Sur le Pi :

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up          # ouvre le lien affiché pour te connecter
```

Dans la console Tailscale (https://login.tailscale.com/admin/dns), active **MagicDNS** et **HTTPS Certificates**. Puis sur le Pi :

```bash
sudo tailscale serve --bg 8000
```

La commande affiche l'adresse de l'appli, du type `https://raspberrypi.ton-reseau.ts.net`.

### 3. Sur le téléphone

1. Installe l'appli **Tailscale** et connecte-toi avec le même compte.
2. Ouvre l'adresse `https://….ts.net` :
   - **Android (Chrome)** : menu ⋮ puis « Installer l'application ».
   - **iPhone (Safari, iOS 16.4 ou plus)** : bouton Partager puis « Sur l'écran d'accueil », puis ouvre HungerGO depuis l'icône.
3. Va dans **Notifications**, touche « Activer les notifications », puis « Envoyer un test ».
4. Choisis l'heure d'envoi (7 h 30 par défaut). Chaque matin, le menu du jour arrive en notification ; un appui ouvre le menu complet.

Si le Pi était éteint à l'heure prévue, la notification part dès qu'il redémarre, jusqu'à 3 h de retard.
Pour envoyer le menu à la main : `.venv/bin/python -m app.notifications`.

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

## Menu du jour

Chaque jour, l'appli choisit un petit-déjeuner, un déjeuner, une collation et un dîner :

1. elle garde les recettes compatibles avec ton régime et tes aliments à éviter ;
2. elle ajuste chaque portion (x0,5 à x2) pour approcher les calories prévues pour ce repas ;
3. elle teste toutes les combinaisons et garde celle qui colle le mieux à ta journée (calories, puis protéines, glucides, lipides), puis affine les portions ;
4. elle évite les recettes servies les 2 jours précédents et préfère ce qu'il y a déjà dans le frigo.

Le menu est enregistré pour la journée. Boutons disponibles :

- **Autre menu** : en propose un différent.
- **Avec ce que j'ai** : uniquement des recettes faisables avec le contenu du frigo (page Frigo).
- **J'ai cuisiné ce menu** : retire les ingrédients utilisés du frigo.

La **liste de courses** additionne les ingrédients des menus des 1, 3 ou 7 prochains jours, enlève ce qui est déjà dans le frigo et range le tout par rayon. Le bouton « J'ai acheté » ajoute les articles cochés au frigo.

L'API `GET /api/menu` renvoie le menu du jour en JSON (utilisée pour la notification du matin à l'étape 3).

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
  menu.py        générateur du menu du jour, liste de courses
  stock.py       contenu du frigo
  notifications.py  notifications push et envoi du matin
  nutrition.py   calcul des besoins
  recettes.py    calcul des valeurs d'une recette, filtres régime
  db.py          base SQLite et chargement des données
  templates/     pages HTML
  static/        CSS, icônes, service worker (sw.js)
data/            ingrédients et recettes de départ
deploy/          service systemd et script d'installation pour le Raspberry Pi
tests/           tests automatiques
```
