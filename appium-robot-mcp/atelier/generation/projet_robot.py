"""Fichiers d'installation et d'intégration continue d'un projet de tests Robot généré, pour que l'automaticien lance les
tests HORS de l'atelier (Visual Studio Code, ligne de commande, GitLab). Écrits par l'atelier avec les suites ; ils portent
la marque ci-dessous, et un fichier modifié à la main n'est jamais écrasé.

Selon les plateformes de l'application (fiche application, « plateformes ») :
  - web : requirements.txt (Browser), .gitlab-ci.yml (rfbrowser init), LANCER_LES_TESTS.md ;
  - mobile (android / ios) : requirements.txt (AppiumLibrary), lancer_tests.py (vérifie le poste — bibliothèques, adb,
    appareil branché et autorisé, application installée, serveur Appium et son driver, secrets du .env — détecte
    l'appareil puis lance robot), .vscode/tasks.json et extensions.json (RobotCode), .gitlab-ci.yml pour un runner
    GitLab posé sur une machine qui voit l'appareil, LANCER_LES_TESTS.md avec les prérequis mobiles.

Versions épinglées : celles que l'atelier utilise (Robot 7.5.1, Browser 21.0.0, AppiumLibrary 3.2.1, PyYAML 6.0.3)."""
from __future__ import annotations

from atelier.domain import projet

MARQUE = "# généré par l'atelier (suites Robot) : mis à jour par l'atelier"
MARQUE_MD = "<!-- généré par l'atelier (suites Robot) : mis à jour par l'atelier ; retire cette ligne pour garder tes modifications -->"
MARQUE_JSON = "// généré par l'atelier (suites Robot) : mis à jour par l'atelier ; retire cette ligne pour garder tes modifications"
REQUIREMENTS = "requirements.txt"
CI = ".gitlab-ci.yml"
GUIDE = "LANCER_LES_TESTS.md"
GITIGNORE = ".gitignore"
LANCEUR = "lancer_tests.py"
TACHES = ".vscode/tasks.json"
EXTENSIONS = ".vscode/extensions.json"
IGNORES = (".env", "results/", ".venv/")  # secrets du poste, résultats régénérés, environnement Python local
VERSIONS = {"robot": "robotframework==7.5.1", "browser": "robotframework-browser==21.0.0",
            "appium": "robotframework-appiumlibrary==3.2.1", "yaml": "PyYAML==6.0.3"}

CI_WEB = f"""{MARQUE}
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
"""

GUIDE_WEB = MARQUE_MD + """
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
"""

CI_MOBILE = f"""{MARQUE}
# Tests mobiles sur GitLab : un runner partagé ne voit aucun téléphone. Il faut un runner GitLab (exécuteur « shell »)
# installé sur une machine où l'appareil est branché (ou l'émulateur lancé) et Appium installé, enregistré avec
# l'étiquette « appium ». lancer_tests.py vérifie le poste, choisit l'appareil puis lance robot.
# Variables du projet GitLab (masquées pour les secrets) : PASSWORD et les autres secrets de .env.exemple, JDD_ENV,
# DEVICE (udid, si plusieurs appareils sur la machine), APPIUM_URL (si Appium n'est pas sur 127.0.0.1:4723).
stages:
  - test

tests-mobile:
  stage: test
  tags:
    - appium
  script:
    - python -m pip install -r requirements.txt
    - python lancer_tests.py --demarrer-appium
  artifacts:
    when: always
    paths:
      - results/
"""

GUIDE_MOBILE = MARQUE_MD + """
# Lancer les tests sur ta machine (Visual Studio Code, ligne de commande, GitLab)

Les tests de ce dépôt pilotent l'application mobile __APPLI__ par Appium. Ils tournent sans l'atelier : il leur faut
Python et les bibliothèques, Appium, un appareil (ou un émulateur), les jeux de données (déjà dans le dépôt) et
**les secrets**, que tu fournis toi-même : ils ne sont jamais dans le dépôt.

`lancer_tests.py` fait le travail : il vérifie ton poste, dit précisément ce qui manque, détecte l'appareil, puis lance
les tests.

## 1. Une fois : installer
| Quoi | Comment | Vérifier |
|---|---|---|
| Python 3.10 ou plus | python.org | `python --version` |
| Bibliothèques des tests | `python -m venv .venv`, `.venv\\Scripts\\activate`, `pip install -r requirements.txt` | `python lancer_tests.py --verifier` |
| Node.js (LTS) | nodejs.org | `node --version` |
| Appium et son driver Android | `npm install -g appium`, puis `appium driver install uiautomator2` | `appium driver list --installed` |
| Outils Android (adb) | « Android SDK Platform-Tools », dossier ajouté au PATH (ou ANDROID_HOME posé) | `adb version` |
| Visual Studio Code | extension **RobotCode** (proposée à l'ouverture du dossier), interpréteur Python du dossier `.venv` | |
__IOS__
## 2. Une fois : l'appareil
1. Sur le téléphone : Options pour les développeurs › **Débogage USB** activé, câble branché, « Autoriser » accepté.
2. L'application de test (`__PAQUET__`) installée sur le téléphone.
3. `adb devices` doit afficher l'appareil avec l'état `device` (pas `unauthorized`).

## 3. Une fois : les secrets
1. Copie le fichier `.env.exemple` en `.env` (à la racine du dépôt).
2. Dans `.env`, mets la valeur de chaque secret après le `=`. La liste des secrets et leur rôle est dans
   `data/secrets.yaml`. **Ne commite jamais `.env`** : il est déjà dans `.gitignore`.
3. Plusieurs appareils branchés : mets l'udid de celui à utiliser dans `DEVICE=` (`adb devices` le donne).
   Appium ailleurs que sur ta machine : `APPIUM_URL=`.

`JDD_ENV` choisit les jeux de données lus (`data/jdd/<JDD_ENV>.yaml`).
Pour remplacer une valeur d'un jeu le temps d'un lancement : `JDD_<JEU>__<CHAMP>=valeur` dans `.env`.

## 4. Lancer
Dans le terminal de Visual Studio Code (dossier du dépôt, `.venv` activé) :

```powershell
python lancer_tests.py --verifier                              # le poste est-il prêt ? (rien n'est lancé)
python lancer_tests.py --demarrer-appium                       # tous les tests ; démarre Appium s'il ne tourne pas
python lancer_tests.py tests\\<dossier>                         # une suite ou un dossier
python lancer_tests.py --test "Nom du test" tests              # un test précis
python lancer_tests.py --device <udid> tests                   # un appareil choisi
```

Ou, dans Visual Studio Code : **Terminal › Exécuter la tâche** › « Tests : vérifier le poste », « Tests : tout lancer »
ou « Tests : lancer le fichier ouvert ». Le bouton ▶ de RobotCode marche aussi une fois Appium lancé (`appium`) et un
seul appareil branché.

Le rapport est dans `results/report.html`.

## Si un test échoue tout de suite
- Lance d'abord `python lancer_tests.py --verifier` : il dit ce qui manque (appareil non autorisé, application absente,
  Appium arrêté, driver manquant, secret vide).
- « AVERTISSEMENT jeux de données : valeur(s) absente(s) » : un secret manque dans `.env` (son nom est affiché).
- Une valeur venue d'une base ou d'une API (`{{requete:…}}`, `{{api:…}}`) ne se lit que dans l'atelier.
- Un seul lancement à la fois sur un appareil : un second lancement coupe la session du premier.

## GitLab
`.gitlab-ci.yml` lance les tests sur un **runner GitLab installé sur une machine qui voit l'appareil** (étiquette
`appium`) : un runner partagé n'a pas de téléphone. Les secrets sont des **variables masquées** du projet GitLab
(Paramètres › CI/CD › Variables), avec les mêmes noms que dans `.env.exemple`.
"""

GUIDE_IOS = """| iOS (sur Mac seulement) | Xcode, puis `appium driver install xcuitest` | `appium driver list --installed` |
"""

LANCEUR_SRC = MARQUE + '''
"""Lance les tests mobiles de ce dépôt sur ton poste, dans Visual Studio Code ou sur un runner GitLab.

Avant de lancer, vérifie le poste et dit précisément ce qui manque : bibliothèques Python, adb, appareil branché et
autorisé, application installée, serveur Appium et son driver, secrets du fichier .env. Puis choisit l'appareil (--device,
sinon DEVICE du .env, sinon le seul appareil branché) et lance robot avec DEVICE et APPIUM_URL.

  python lancer_tests.py --verifier                 vérifie seulement
  python lancer_tests.py [--demarrer-appium] [--device UDID] [options et cibles de robot]
Sans cible, tous les tests du dossier tests. Bibliothèque standard seulement. Aucun secret n'est affiché."""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent
PAQUET = os.environ.get("APP_PACKAGE") or "__PAQUET__"
DRIVER = "__DRIVER__"
BIBLIOTHEQUES = {"robot": "robotframework", "AppiumLibrary": "robotframework-appiumlibrary", "yaml": "PyYAML"}


def charger_env():
    """Fichier .env (NOM=valeur par ligne) : ne remplace pas une variable déjà posée (ex. variable GitLab)."""
    f = RACINE / ".env"
    if f.exists():
        for ligne in f.read_text("utf-8").splitlines():
            ligne = ligne.strip()
            if ligne and not ligne.startswith("#") and "=" in ligne:
                nom, valeur = (x.strip() for x in ligne.split("=", 1))
                if nom and valeur and nom not in os.environ:
                    os.environ[nom] = valeur


def adb():
    trouve = shutil.which("adb")
    if trouve:
        return trouve
    for base in (os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT")):
        if base:
            p = Path(base) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
            if p.exists():
                return str(p)
    return ""


def lancer(cmd, delai=60):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=delai)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def appareils(exe):
    """{udid: état} d'après « adb devices » (device, unauthorized, offline…)."""
    code, sortie = lancer([exe, "devices"])
    out = {}
    for ligne in sortie.splitlines()[1:]:
        morceaux = ligne.split()
        if len(morceaux) >= 2:
            out[morceaux[0]] = morceaux[1]
    return out


def appium_repond(url):
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/status", timeout=3) as r:
            return r.status == 200
    except OSError:
        return False


def demarrer_appium(url):
    exe = shutil.which("appium")
    if not exe:
        return False
    port = url.rstrip("/").rsplit(":", 1)[-1]
    journal = open(RACINE / "results" / "appium.log", "a", encoding="utf-8")
    subprocess.Popen([exe, "--port", port], stdout=journal, stderr=subprocess.STDOUT,
                     creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    for _ in range(30):
        time.sleep(1)
        if appium_repond(url):
            return True
    return False


def secrets_attendus():
    f = RACINE / ".env.exemple"
    if not f.exists():
        return []
    noms = [l.split("=", 1)[0].strip() for l in f.read_text("utf-8").splitlines() if "=" in l and not l.lstrip().startswith("#")]
    return [n for n in noms if n not in ("JDD_ENV", "DEVICE", "APPIUM_URL", "APP_PACKAGE")]


def verifier(args):
    """Rend (udid choisi, liste des problèmes). Chaque problème dit quoi faire."""
    pb = []
    for module, paquet in BIBLIOTHEQUES.items():
        if importlib.util.find_spec(module) is None:
            pb.append(f"Bibliothèque {paquet} absente : pip install -r requirements.txt (dans le .venv du dépôt).")
    exe = adb()
    udid = args.device or os.environ.get("DEVICE", "")
    if not exe:
        pb.append("adb introuvable : installe « Android SDK Platform-Tools » et ajoute son dossier au PATH (ou pose ANDROID_HOME).")
    else:
        liste = appareils(exe)
        prets = [u for u, e in liste.items() if e == "device"]
        for u, e in liste.items():
            if e == "unauthorized":
                pb.append(f"Appareil {u} non autorisé : accepte « Autoriser le débogage USB » sur le téléphone.")
            elif e != "device":
                pb.append(f"Appareil {u} dans l'état « {e} » : débranche puis rebranche le câble.")
        if udid and udid not in prets:
            pb.append(f"Appareil {udid} (DEVICE / --device) non branché ou non prêt. Branchés : {', '.join(prets) or 'aucun'}.")
        elif not udid:
            if not prets:
                pb.append("Aucun appareil prêt : branche le téléphone (débogage USB activé) ou lance un émulateur, puis « adb devices ».")
            elif len(prets) > 1:
                pb.append(f"Plusieurs appareils branchés ({', '.join(prets)}) : choisis-en un avec --device ou DEVICE= dans .env.")
            else:
                udid = prets[0]
        if udid and udid in prets and PAQUET and not PAQUET.startswith("__"):
            code, sortie = lancer([exe, "-s", udid, "shell", "pm", "list", "packages", PAQUET])
            if f"package:{PAQUET}" not in sortie.split():
                pb.append(f"L'application {PAQUET} n'est pas installée sur {udid} : installe la version de test.")
    url = os.environ.get("APPIUM_URL", "http://127.0.0.1:4723")
    if not appium_repond(url) and not (args.demarrer_appium and demarrer_appium(url)):
        if shutil.which("appium"):
            pb.append(f"Appium ne répond pas sur {url} : lance « appium » dans un autre terminal (ou ajoute --demarrer-appium).")
        else:
            pb.append("Appium absent : installe Node.js puis « npm install -g appium ».")
    if shutil.which("appium"):
        code, sortie = lancer([shutil.which("appium"), "driver", "list", "--installed", "--json"])
        try:
            installes = json.loads(sortie[sortie.index("{"):]) if "{" in sortie else {}
        except ValueError:
            installes = {}
        if code == 0 and DRIVER not in installes:
            pb.append(f"Driver Appium « {DRIVER} » absent : appium driver install {DRIVER}")
    vides = [n for n in secrets_attendus() if not os.environ.get(n)]
    if not (RACINE / ".env").exists() and vides:
        pb.append("Fichier .env absent : copie .env.exemple en .env et mets-y les secrets (voir LANCER_LES_TESTS.md).")
    elif vides:
        pb.append(f"Secret(s) vide(s) dans .env : {', '.join(vides)}.")
    return udid, pb


def main():
    p = argparse.ArgumentParser(description="Vérifie le poste puis lance les tests mobiles (voir LANCER_LES_TESTS.md).")
    p.add_argument("--verifier", action="store_true", help="vérifier seulement, sans lancer")
    p.add_argument("--device", default="", help="udid de l'appareil (sinon DEVICE du .env, sinon le seul branché)")
    p.add_argument("--demarrer-appium", action="store_true", help="démarrer Appium s'il ne répond pas")
    args, robot_args = p.parse_known_args()
    (RACINE / "results").mkdir(exist_ok=True)
    charger_env()
    udid, pb = verifier(args)
    print("Poste : " + ("prêt" if not pb else f"{len(pb)} point(s) à régler"))
    for x in pb:
        print("  - " + x)
    if udid:
        print(f"Appareil : {udid}")
    if args.verifier or pb:
        return 0 if not pb else 2
    url = os.environ.get("APPIUM_URL", "http://127.0.0.1:4723")
    cmd = [sys.executable, "-m", "robot", "--outputdir", str(RACINE / "results"),
           "--variable", f"DEVICE:{udid}", "--variable", f"APPIUM_URL:{url}"]
    if os.environ.get("APP_PACKAGE"):
        cmd += ["--variable", f"APP_PACKAGE:{os.environ['APP_PACKAGE']}"]
    cmd += robot_args or [str(RACINE / "tests")]
    return subprocess.call(cmd, cwd=RACINE)


if __name__ == "__main__":
    sys.exit(main())
'''

TACHES_SRC = MARQUE_JSON + """
{
  "version": "2.0.0",
  "tasks": [
    {"label": "Tests : vérifier le poste", "type": "process", "command": "${command:python.interpreterPath}",
     "args": ["lancer_tests.py", "--verifier"], "problemMatcher": []},
    {"label": "Tests : tout lancer", "type": "process", "command": "${command:python.interpreterPath}",
     "args": ["lancer_tests.py", "--demarrer-appium"], "problemMatcher": [], "group": "test"},
    {"label": "Tests : lancer le fichier ouvert", "type": "process", "command": "${command:python.interpreterPath}",
     "args": ["lancer_tests.py", "--demarrer-appium", "${file}"], "problemMatcher": [], "group": "test"}
  ]
}
"""

EXTENSIONS_SRC = MARQUE_JSON + """
{
  "recommendations": ["d-biehl.robotcode", "ms-python.python"]
}
"""


def _cible() -> dict:
    """Plateformes et paquet de l'application active (fiche application) ; web par défaut."""
    try:
        from atelier.discovery import carte

        cfg = carte.config_app(carte.app_courante()) or {}
    except Exception:  # noqa: BLE001 — aucune application active : projet web historique
        cfg = {}
    plateformes = {str(p).lower() for p in (cfg.get("plateformes") or [])}
    return {"mobile": bool(plateformes & {"android", "ios"}), "web": "web" in plateformes or not (plateformes & {"android", "ios"}),
            "ios": "ios" in plateformes, "android": "android" in plateformes or not ("ios" in plateformes),
            "paquet": str(((cfg.get("android") or {}).get("app_package")) or ""), "nom": str(cfg.get("nom") or "")}


def contenu(cible: dict | None = None) -> dict:
    """Fichiers à livrer pour cette application (chemin relatif → texte)."""
    c = _cible() if cible is None else cible
    if not c["mobile"]:
        return {REQUIREMENTS: f"{MARQUE}\n{VERSIONS['robot']}\n{VERSIONS['browser']}\n{VERSIONS['yaml']}\n", CI: CI_WEB, GUIDE: GUIDE_WEB}
    libs = [VERSIONS["robot"], VERSIONS["appium"]] + ([VERSIONS["browser"]] if c["web"] else []) + [VERSIONS["yaml"]]
    driver = "uiautomator2" if c["android"] else "xcuitest"
    paquet = c["paquet"] or "__PAQUET__"
    guide = (GUIDE_MOBILE.replace("__APPLI__", c["nom"] or "de ce dépôt").replace("__PAQUET__", c["paquet"] or "de test")
             .replace("__IOS__", GUIDE_IOS if c["ios"] else ""))
    return {REQUIREMENTS: f"{MARQUE}\n" + "\n".join(libs) + "\n", CI: CI_MOBILE, GUIDE: guide,
            LANCEUR: LANCEUR_SRC.replace("__PAQUET__", paquet).replace("__DRIVER__", driver),
            TACHES: TACHES_SRC, EXTENSIONS: EXTENSIONS_SRC}


def assurer() -> dict:
    """Écrit les fichiers de lancement hors atelier s'ils manquent ou portent encore la marque de l'atelier. Rend, pour
    chacun, « écrit », « à jour » ou « gardé à la main »."""
    rendu = {}
    racine = projet.racine_code()  # là où vivent les suites (le dépôt du code), pas la racine du projet de l'atelier
    for chemin, texte in contenu().items():
        cible = racine / chemin
        if cible.exists():
            actuel = cible.read_text("utf-8")
            if actuel == texte:
                rendu[chemin] = "à jour"
                continue
            if not actuel.startswith((MARQUE, MARQUE_MD, MARQUE_JSON)):
                rendu[chemin] = "gardé à la main"
                continue
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_text(texte, "utf-8", newline="")
        rendu[chemin] = "écrit"
    rendu[GITIGNORE] = _ignorer(racine)
    return rendu


def _ignorer(racine) -> str:
    """Ajoute à .gitignore les lignes manquantes (.env, results/, .venv/) ; le reste du fichier n'est jamais touché."""
    f = racine / GITIGNORE
    actuel = f.read_text("utf-8") if f.exists() else ""
    presentes = {l.strip().rstrip("/") for l in actuel.splitlines()}
    manquantes = [x for x in IGNORES if x.rstrip("/") not in presentes]
    if not manquantes:
        return "à jour"
    debut = actuel if not actuel or actuel.endswith("\n") else actuel + "\n"
    f.write_text(debut + ("# ajouté par l'atelier : secrets du poste, résultats et environnement Python\n" if actuel else "") + "\n".join(manquantes) + "\n",
                 "utf-8", newline="")
    return "complété"
