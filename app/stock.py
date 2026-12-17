"""Stock du frigo et des placards (en grammes)."""

RAYONS = {
    "legume": "Fruits et légumes",
    "fruit": "Fruits et légumes",
    "cereale": "Féculents et pains",
    "legumineuse": "Légumineuses et tofu",
    "viande": "Viandes",
    "poisson": "Poissons",
    "oeuf": "Crèmerie et œufs",
    "laitier": "Crèmerie et œufs",
    "matiere_grasse": "Épicerie",
    "oleagineux": "Épicerie",
    "sucre": "Épicerie",
}


def lire(conn) -> dict[int, float]:
    return {r["ingredient_id"]: r["grammes"] for r in conn.execute("SELECT * FROM stock")}


def lister(conn) -> list[dict]:
    rows = conn.execute(
        """SELECT s.ingredient_id, s.grammes, i.nom, i.categorie FROM stock s
           JOIN ingredients i ON i.id = s.ingredient_id ORDER BY i.categorie, i.nom"""
    ).fetchall()
    items = [dict(r, rayon=RAYONS.get(r["categorie"], "Autres")) for r in rows]
    return sorted(items, key=lambda x: (x["rayon"], x["nom"].lower()))


def definir(conn, ingredient_id: int, grammes: float) -> None:
    if grammes <= 0:
        conn.execute("DELETE FROM stock WHERE ingredient_id = ?", (ingredient_id,))
    else:
        conn.execute(
            """INSERT INTO stock (ingredient_id, grammes) VALUES (?, ?)
               ON CONFLICT(ingredient_id) DO UPDATE SET grammes = excluded.grammes""",
            (ingredient_id, round(grammes)),
        )


def ajouter(conn, quantites: dict[int, float]) -> None:
    actuel = lire(conn)
    for iid, g in quantites.items():
        definir(conn, iid, actuel.get(iid, 0) + g)


def retirer(conn, quantites: dict[int, float]) -> None:
    actuel = lire(conn)
    for iid, g in quantites.items():
        if iid in actuel:
            definir(conn, iid, actuel[iid] - g)
