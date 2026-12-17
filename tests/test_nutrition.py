import pytest
from app.nutrition import Profil, calculer_besoins, metabolisme_base


def profil(**kw):
    base = dict(sexe="homme", age=30, poids=80, taille=180, activite="modere", objectif="maintien")
    base.update(kw)
    return Profil(**base)


def test_mifflin_st_jeor_homme():
    # 10*80 + 6.25*180 - 5*30 + 5 = 1780
    assert metabolisme_base(profil()) == pytest.approx(1780)


def test_mifflin_st_jeor_femme():
    # 10*60 + 6.25*165 - 5*25 - 161 = 1345.25
    assert metabolisme_base(profil(sexe="femme", poids=60, taille=165, age=25)) == pytest.approx(1345.25)


def test_maintien_et_macros_coherents():
    b = calculer_besoins(profil())
    assert b.calories == round(1780 * 1.55)
    assert b.proteines == round(1.4 * 80)
    total = b.proteines * 4 + b.glucides * 4 + b.lipides * 9
    assert total == pytest.approx(b.calories, abs=10)
    assert sum(r["calories"] for r in b.par_repas.values()) == pytest.approx(b.calories, abs=3)


def test_perte_applique_deficit_et_plancher():
    b = calculer_besoins(profil(objectif="perte"))
    assert b.calories == round(1780 * 1.55 * 0.8)
    petite = calculer_besoins(profil(sexe="femme", poids=40, taille=140, age=80, activite="sedentaire", objectif="perte"))
    assert petite.calories == 1200


def test_profil_invalide():
    with pytest.raises(ValueError):
        calculer_besoins(profil(age=5))
