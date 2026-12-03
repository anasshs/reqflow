"""Paquet du connecteur pour un poste client (Windows) : dist/QA-Intelligent-<version>/.

    python connecteur/paquet.py --python-zip python-3.12.10-embed-amd64.zip
    python connecteur/paquet.py --telecharger        # prend le Python embarqué officiel sur python.org
    python connecteur/paquet.py --telecharger --exe  # + l'installeur dist/QA-Intelligent-Setup-<version>.exe
    python connecteur/paquet.py --exe-seulement      # installeur du paquet déjà construit

Le paquet se suffit à lui-même : un Python embarqué (aucune installation de Python sur le poste) avec les dépendances
de l'atelier déjà dedans, le code (connecteur + atelier, sans les tests, le site hébergé ni les environnements), et les
lanceurs. L'installeur (Inno Setup, étape 3) le copie dans %LOCALAPPDATA%\\QA Intelligent\\programme.

    QA-Intelligent-<version>/
      python/          Python embarqué + Lib/site-packages (dépendances de requirements.txt, sans les outils de test)
      programme/       code de l'atelier et du connecteur
      Demarrer-connecteur.cmd   Appairer.cmd   Claude-Workspace-QA.cmd

Construit avec le Python du poste de build, qui doit être de la même version (3.12, 64 bits) que le Python embarqué :
les paquets compilés (pydantic-core, oracledb…) sont pris pour cette version.
Ce qui n'est pas dans le paquet (Node, Appium, Java, outils Android, Claude Code, Cursor, navigateurs de Playwright) est
vérifié et installé par l'assistant « Préparer le poste » (étape 2).
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))

VERSION_PYTHON = "3.12.10"
URL_PYTHON = f"https://www.python.org/ftp/python/{VERSION_PYTHON}/python-{VERSION_PYTHON}-embed-amd64.zip"
# Jamais dans le paquet : tests, site hébergé (cloud/), environnements, sorties, outils de construction du dépôt
EXCLUS = ("tests/", "cloud/", "dist/", ".venv/", "outils/paquet.py", "connecteur/paquet.py", ".claude/", "captures/")
SUFFIXES_EXCLUS = (".pyc", ".env", ".db", ".sqlite", ".log", ".pptx")
DEPENDANCES_EXCLUES = ("pytest",)  # outils de test du dépôt

UTF8 = "chcp 65001 >nul\r\nset PYTHONUTF8=1\r\nset PYTHONIOENCODING=utf-8\r\n"  # accents lisibles dans la console
LANCEURS = {
    "Demarrer-connecteur.cmd": '@echo off\r\n' + UTF8 + 'title QA Intelligent - connecteur\r\n'
                               '"%~dp0python\\python.exe" -m connecteur %*\r\npause\r\n',
    "Appairer.cmd": '@echo off\r\n' + UTF8 + 'set /p CODE=Code d\'appairage (cree sur la page Connecteur du site) : \r\n'
                    '"%~dp0python\\python.exe" -m connecteur appairer %CODE%\r\npause\r\n',
    "Preparer-le-poste.cmd": '@echo off\r\n' + UTF8 + 'title QA Intelligent - preparer le poste\r\n'
                             '"%~dp0python\\python.exe" -m connecteur poste\r\n',
    "Claude-Workspace-QA.cmd": '@echo off\r\n' + UTF8 + '"%~dp0python\\python.exe" -m connecteur claude\r\n',
}


def version() -> str:
    f = RACINE / "VERSION"
    return f.read_text("utf-8").strip() if f.exists() else "0.0.0"


def fichiers_du_code() -> list[str]:
    from outils.paquet import fichiers  # fichiers suivis et nouveaux, jamais un fichier ignoré par Git (.env…)

    racine = RACINE.as_posix().rstrip("/") + "/"
    out = []
    for f in fichiers():
        f = f.replace("\\", "/")
        f = f[len(racine):] if f.startswith(racine) else f
        if f.startswith(EXCLUS) or f.endswith(SUFFIXES_EXCLUS) or "__pycache__/" in f:
            continue
        if (RACINE / f).is_file():
            out.append(f)
    return out


def dependances() -> list[str]:
    lignes = []
    for l in (RACINE / "requirements.txt").read_text("utf-8").splitlines():
        l = l.split("#", 1)[0].strip()
        if l and not l.lower().startswith(DEPENDANCES_EXCLUES):
            lignes.append(l)
    return lignes


def verifier_python_de_build() -> None:
    attendu = tuple(int(x) for x in VERSION_PYTHON.split(".")[:2])
    if sys.version_info[:2] != attendu or sys.maxsize <= 2**32:
        raise SystemExit(f"Construire avec Python {attendu[0]}.{attendu[1]} 64 bits (actuel : {sys.version.split()[0]}).")


def preparer_python(zip_python: Path, cible: Path) -> None:
    with zipfile.ZipFile(zip_python) as z:
        z.extractall(cible)
    pth = next(cible.glob("python3*._pth"))
    archive = next(cible.glob("python3*.zip")).name
    # chemin de recherche du Python embarqué : sa bibliothèque, ses paquets, puis le code ; « import site » pour les .pth
    pth.write_text(f"{archive}\n.\nLib\\site-packages\n..\\programme\nimport site\n", "utf-8")


def installer_dependances(cible_python: Path) -> None:
    sp = cible_python / "Lib" / "site-packages"
    sp.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                    "--target", str(sp), *dependances()], check=True)


def copier_code(cible: Path) -> int:
    n = 0
    for f in fichiers_du_code():
        d = cible / f
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(RACINE / f, d)
        n += 1
    return n


def construire(zip_python: Path, sortie: Path, avec_dependances: bool = True) -> Path:
    verifier_python_de_build()
    dossier = sortie / f"QA-Intelligent-{version()}"
    if dossier.exists():
        shutil.rmtree(dossier)
    dossier.mkdir(parents=True)
    preparer_python(zip_python, dossier / "python")
    n = copier_code(dossier / "programme")
    if avec_dependances:
        installer_dependances(dossier / "python")
    for nom, texte in LANCEURS.items():
        (dossier / nom).write_bytes(texte.encode("ascii"))
    print(f"Paquet : {dossier} ({n} fichiers de code)")
    return dossier


def telecharger(cache: Path) -> Path:
    cache.mkdir(parents=True, exist_ok=True)
    f = cache / URL_PYTHON.rsplit("/", 1)[1]
    if not f.exists():
        print(f"Téléchargement de {URL_PYTHON}")
        with urllib.request.urlopen(URL_PYTHON, timeout=120) as r:  # noqa: S310 — python.org, adresse fixe
            f.write_bytes(r.read())
    return f


ISS = RACINE / "connecteur" / "installeur" / "qa-intelligent.iss"


def iscc() -> str:
    """Compilateur d'Inno Setup 6 (installé pour l'utilisateur ou pour la machine)."""
    import os

    for c in (shutil.which("ISCC"), Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
              Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6" / "ISCC.exe",
              Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6" / "ISCC.exe"):
        if c and Path(c).is_file():
            return str(c)
    raise SystemExit("Inno Setup 6 introuvable (ISCC.exe) : « winget install JRSoftware.InnoSetup ».")


def compiler_exe(dossier: Path) -> Path:
    """dist/QA-Intelligent-Setup-<version>.exe à partir du paquet déjà construit."""
    if not (dossier / "python" / "python.exe").exists():
        raise SystemExit(f"Paquet absent ou incomplet : {dossier} (le construire d'abord).")
    subprocess.run([iscc(), f"/DVersion={version()}", f"/DSource={dossier}", f"/O{dossier.parent}", str(ISS)], check=True)
    exe = dossier.parent / f"QA-Intelligent-Setup-{version()}.exe"
    print(f"Installeur : {exe}")
    return exe


def main(argv=None) -> None:
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--python-zip", default="", help=f"Python embarqué officiel ({URL_PYTHON})")
    a.add_argument("--telecharger", action="store_true", help="télécharge le Python embarqué depuis python.org")
    a.add_argument("--sortie", default=str(RACINE / "dist"))
    a.add_argument("--sans-dependances", action="store_true", help="essai rapide : code et Python seulement")
    a.add_argument("--exe", action="store_true", help="compile aussi l'installeur (Inno Setup 6)")
    a.add_argument("--exe-seulement", action="store_true", help="compile l'installeur du paquet déjà construit")
    o = a.parse_args(argv)
    if o.exe_seulement:
        compiler_exe(Path(o.sortie) / f"QA-Intelligent-{version()}")
        return
    if o.python_zip:
        z = Path(o.python_zip)
    elif o.telecharger:
        z = telecharger(Path(o.sortie) / "cache")
    else:
        raise SystemExit(f"Donner --python-zip (Python embarqué {VERSION_PYTHON}) ou --telecharger.")
    dossier = construire(z, Path(o.sortie), not o.sans_dependances)
    if o.exe:
        compiler_exe(dossier)


if __name__ == "__main__":
    main()
