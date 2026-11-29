"""Fichiers d'installation et d'intégration continue d'un projet de tests Robot généré : requirements.txt (ce qu'il faut
installer pour lancer la suite, hors atelier) et .gitlab-ci.yml (lancement sur GitLab). Écrits par l'atelier avec les
suites ; ils portent la marque ci-dessous, et un fichier modifié à la main n'est jamais écrasé.

Versions épinglées : celles que l'atelier utilise (Robot 7.5.1, Browser 21.0.0, PyYAML 6.0.3)."""
from __future__ import annotations

from atelier.domain import projet

MARQUE = "# généré par l'atelier (suites Robot) : mis à jour par l'atelier"
REQUIREMENTS = "requirements.txt"
CI = ".gitlab-ci.yml"

CONTENU = {
    REQUIREMENTS: f"""{MARQUE}
robotframework==7.5.1
robotframework-browser==21.0.0
PyYAML==6.0.3
""",
    CI: f"""{MARQUE}
# Lancement de la suite sur GitLab. Les secrets et la configuration sont des variables du projet GitLab (masquées) :
#   PASSWORD (et les autres secrets du jeu), JDD_ENV (défaut : recette), JDD_<JEU>__<CHAMP> si besoin.
# Chemin des tests : adapter à votre projet (ici tous les tests du dépôt).
image: python:3.12

stages:
  - test

tests-robot:
  stage: test
  variables:
    JDD_ENV: recette
  before_script:
    - pip install -r requirements.txt
    - rfbrowser init
  script:
    - robot --outputdir results tests
  artifacts:
    when: always
    paths:
      - results/
""",
}


def assurer() -> dict:
    """Écrit requirements.txt et .gitlab-ci.yml s'ils manquent ou portent encore la marque de l'atelier. Rend, pour
    chacun, « écrit », « à jour » ou « gardé à la main »."""
    rendu = {}
    racine = projet.racine_code()  # là où vivent les suites (le dépôt du code), pas la racine du projet de l'atelier
    for chemin, texte in CONTENU.items():
        cible = racine / chemin
        if cible.exists():
            actuel = cible.read_text("utf-8")
            if actuel == texte:
                rendu[chemin] = "à jour"
                continue
            if not actuel.startswith(MARQUE):
                rendu[chemin] = "gardé à la main"
                continue
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_text(texte, "utf-8", newline="")
        rendu[chemin] = "écrit"
    return rendu
