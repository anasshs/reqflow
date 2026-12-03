"""Écran renommé : sa page dans le code des tests suit le nom (fichiers, variable des locators, imports), vérifiée par un
dry-run Robot, et rien n'est écrasé ; sans renommage du code, la page existante est réutilisée (jamais une deuxième)."""
from pathlib import Path

import pytest


def _depot(racine: Path, page: str = "ecran_e_c5b3e212"):
    loc = racine / "resources" / "locators" / f"{page}.resource"
    pg = racine / "resources" / "pages" / "app" / f"{page}.resource"
    suite = racine / "tests" / "app" / "virement.robot"
    for f in (loc, pg, suite):
        f.parent.mkdir(parents=True, exist_ok=True)
    autre = racine / "resources" / "locators" / f"{page}_sans_connexion.resource"  # même préfixe : jamais touché
    autre.write_text("*** Variables ***\n&{LOC_" + page.upper() + "_SANS_CONNEXION_ANDROID}    titre=id=x\n", "utf-8")
    loc.write_text("*** Settings ***\nDocumentation    Locators de l'écran « Virement » (carte : e_c5b3e212).\n\n*** Variables ***\n"
                   f"&{{LOC_{page.upper()}_ANDROID}}    titre=id=app:id/title\n", "utf-8")
    pg.write_text(f"*** Settings ***\nDocumentation    Page « {page} » (Page Object Model).\nResource    ../../locators/{page}.resource\n\n"
                  "*** Keywords ***\nl'écran « Virement » s'affiche\n"
                  f"    Log    ${{LOC_{page.upper()}_ANDROID}}[titre]\n", "utf-8")
    suite.write_text(f"*** Settings ***\nResource    ../../resources/pages/app/{page}.resource\n\n*** Test Cases ***\n"
                     "Virement affiché\n    l'écran « Virement » s'affiche\n", "utf-8")
    return loc, pg, suite, autre


def test_la_page_du_code_suit_le_nouveau_nom_de_l_ecran(projet):
    from atelier.generation import renommage_code

    loc, pg, suite, autre = _depot(projet)
    avant_autre = autre.read_text("utf-8")
    r = renommage_code.renommer_page("ecran_e_c5b3e212", "virement")
    assert r["fait"] and r["verifie"], r
    assert not loc.exists() and not pg.exists()
    nloc = projet / "resources" / "locators" / "virement.resource"
    npg = projet / "resources" / "pages" / "app" / "virement.resource"
    assert "&{LOC_VIREMENT_ANDROID}" in nloc.read_text("utf-8")
    t = npg.read_text("utf-8")
    assert "../../locators/virement.resource" in t and "${LOC_VIREMENT_ANDROID}[titre]" in t and "Page « virement »" in t
    assert "pages/app/virement.resource" in suite.read_text("utf-8")
    assert autre.read_text("utf-8") == avant_autre  # LOC_…_SANS_CONNEXION_ANDROID : une autre page, jamais touchée


def test_jamais_d_ecrasement_et_retour_arriere_si_le_dry_run_casse(projet, monkeypatch):
    from atelier.generation import renommage_code

    loc, pg, suite, _ = _depot(projet)
    (projet / "resources" / "pages" / "app" / "virement.resource").write_text("existe", "utf-8")
    with pytest.raises(ValueError, match="existe déjà"):
        renommage_code.renommer_page("ecran_e_c5b3e212", "virement")
    (projet / "resources" / "pages" / "app" / "virement.resource").unlink()
    avant = {f: f.read_text("utf-8") for f in (loc, pg, suite)}
    appels = []

    def dry(racine):  # avant : tout passe ; après : un test casse -> tout est remis comme avant
        appels.append(1)
        return True, (set() if len(appels) == 1 else {"Virement affiché"})
    monkeypatch.setattr(renommage_code, "_dry_run", dry)
    with pytest.raises(RuntimeError, match="remis comme avant"):
        renommage_code.renommer_page("ecran_e_c5b3e212", "virement")
    assert {f: f.read_text("utf-8") for f in (loc, pg, suite)} == avant
    assert not (projet / "resources" / "locators" / "virement.resource").exists()


def test_ecran_renomme_sans_le_code_la_page_existante_est_reutilisee(projet, monkeypatch):
    from atelier.generation import pom

    _depot(projet)
    ecran = {"id": "e_c5b3e212", "nom": "virement", "plateformes": {}}
    monkeypatch.setattr("atelier.discovery.carte.ecran", lambda ref, s=None: ecran)
    assert pom.nom_page("e_c5b3e212") == "ecran_e_c5b3e212"  # « ecran_<id> » existe : jamais une page « virement » en plus
    ecran.update(id="e_aaaaaaaa", ids_fusionnes=[], anciens_noms=[])
    assert pom.nom_page("e_aaaaaaaa") == "virement"  # aucune page pour cet écran : son nom
    ecran.update(id="e_c5b3e212")
    assert pom.page_existante(ecran) == "ecran_e_c5b3e212"
