"""Fichiers d'installation et d'intégration continue d'un projet de tests Robot généré : requirements.txt (ce qu'il faut
installer pour lancer la suite, hors atelier) et .gitlab-ci.yml (lancement sur GitLab). Écrits par l'atelier avec les
suites ; ils portent la marque ci-dessous, et un fichier modifié à la main n'est jamais écrasé.

Versions épinglées : celles que l'atelier utilise (Robot 7.5.1, Browser 21.0.0, PyYAML 6.0.3)."""
from __future__ import annotations

from atelier.domain import projet

MARQUE = "# généré par l'atelier (suites Robot) : mis à jour par l'atelier"
MARQUE_MD = "<!-- généré par l'atelier (suites Robot) : mis à jour par l'atelier ; retire cette ligne pour garder tes modifications -->"
REQUIREMENTS = "requirements.txt"
CI = ".gitlab-ci.yml"
GUIDE = "LANCER_LES_TESTS.md"
GITIGNORE = ".gitignore"
IGNORES = (".env", "results/")  # le .env porte les secrets du poste ; les résultats se régénèrent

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
    GUIDE: MARQUE_MD + """
# Lancer les tests hors de l'atelier (Visual Studio Code, ligne de commande, GitLab)

Les tests de ce dépôt tournent aussi sans l'atelier. Il leur faut trois choses : Python et les bibliothèques, les jeux de
données (déjà dans le dépôt) et **les secrets**, que tu fournis toi-même : ils ne sont jamais dans le dépôt.

## 1. Une fois : installer
Dans un terminal ouvert à la racine du dépôt :

```powershell
python -m venv .venv
.venv\\Scripts\\activate
pip install -r requirements.txt
```

- Application **web** : ajoute `rfbrowser init` (navigateurs de la bibliothèque Browser).
- Application **mobile** : Appium doit être lancé (`appium`) et l'appareil ou l'émulateur branché (`adb devices`).
- Visual Studio Code : installe l'extension **RobotCode** et choisis l'interpréteur Python du dossier `.venv`.

## 2. Une fois : fournir les secrets
1. Copie le fichier `.env.exemple` en `.env` (à la racine du dépôt).
2. Dans `.env`, mets la valeur de chaque secret après le `=` (exemple : `PASSWORD=...`). La liste des secrets et
   leur rôle est dans `data/secrets.yaml`.
3. **Ne commite jamais `.env`** : il est déjà dans `.gitignore`.

`JDD_ENV` choisit les jeux de données lus (`data/jdd/<JDD_ENV>.yaml`, `recette` par défaut).
Pour remplacer une valeur d'un jeu le temps d'un lancement : `JDD_<JEU>__<CHAMP>=valeur` dans `.env`.

## 3. Lancer
- Visual Studio Code : bouton ▶ de RobotCode à côté d'un test ou d'une suite.
- Ligne de commande :

```powershell
robot --outputdir results tests
robot --outputdir results --test "Nom du test" tests
```

Le rapport est dans `results/report.html`.

## Si un test échoue tout de suite
- « AVERTISSEMENT jeux de données : valeur(s) absente(s) » : un secret manque dans `.env` (son nom est affiché).
- Une valeur venue d'une base ou d'une API (`{{requete:…}}`, `{{api:…}}`) ne se lit que dans l'atelier : lance ce test
  depuis l'atelier.
- Les valeurs générées (`{{gen:…}}`, ex. un identifiant d'inscription) sont renouvelées à chaque test, au format
  `qa_xxxxxxxx`.

## GitLab
`.gitlab-ci.yml` lance la suite. Les secrets sont des **variables masquées** du projet GitLab (Paramètres › CI/CD ›
Variables), avec les mêmes noms que dans `.env.exemple`.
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
            if not actuel.startswith((MARQUE, MARQUE_MD)):
                rendu[chemin] = "gardé à la main"
                continue
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_text(texte, "utf-8", newline="")
        rendu[chemin] = "écrit"
    rendu[GITIGNORE] = _ignorer(racine)
    return rendu


def _ignorer(racine) -> str:
    """Ajoute à .gitignore les lignes manquantes (.env, results/) ; le reste du fichier n'est jamais touché."""
    f = racine / GITIGNORE
    actuel = f.read_text("utf-8") if f.exists() else ""
    presentes = {l.strip().rstrip("/") for l in actuel.splitlines()}
    manquantes = [x for x in IGNORES if x.rstrip("/") not in presentes]
    if not manquantes:
        return "à jour"
    debut = actuel if not actuel or actuel.endswith("\n") else actuel + "\n"
    f.write_text(debut + ("# ajouté par l'atelier : secrets du poste et résultats\n" if actuel else "") + "\n".join(manquantes) + "\n",
                 "utf-8", newline="")
    return "complété"
