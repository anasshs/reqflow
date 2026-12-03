"""Prépare le dossier déployé sur Vercel : copie les pages QAFlow de l'atelier dans cloud/public/static et le paquet
atelier/ dans cloud/atelier (une seule source ; ces copies ne sont pas versionnées).

    python cloud/preparer.py && cd cloud && vercel deploy
"""
from __future__ import annotations

import shutil
from pathlib import Path

ICI = Path(__file__).resolve().parent
SOURCE = ICI.parent / "atelier" / "adapters" / "web" / "static"
CIBLE = ICI / "public" / "static"
FICHIERS = ("qaflow.html", "qaflow.css", "qaflow.js", "qaflow_graphe.css", "qaflow_icones.js", "graphe.js")


PAQUET = ICI.parent / "atelier"
PAQUET_CIBLE = ICI / "atelier"
DEMO = ICI.parent / "demo" / "banque_connexion"  # projet fictif du dépôt : amorce le projet « demo » de la base
DEMO_CIBLE = ICI / "demo_projet"  # moteurs de l'atelier, appelés tels quels par l'API hébergée sur le miroir du projet


def preparer() -> list[str]:
    if CIBLE.exists():
        shutil.rmtree(CIBLE)
    CIBLE.mkdir(parents=True)
    for nom in FICHIERS:
        shutil.copy2(SOURCE / nom, CIBLE / nom)
    for page in (ICI / "pages").glob("*.html"):  # pages propres à la version hébergée (connecteur…)
        shutil.copy2(page, CIBLE / page.name)
    if PAQUET_CIBLE.exists():
        shutil.rmtree(PAQUET_CIBLE)
    shutil.copytree(PAQUET, PAQUET_CIBLE, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "static"))
    regles = ICI / "regles_cursor"  # règles servies par le MCP hébergé (outil cursor_regles)
    if regles.exists():
        shutil.rmtree(regles)
    shutil.copytree(ICI.parent / "regles_cursor", regles)
    if DEMO_CIBLE.exists():
        shutil.rmtree(DEMO_CIBLE)
    shutil.copytree(DEMO, DEMO_CIBLE, ignore=shutil.ignore_patterns("data", "tests", "resources", "api", "app", "*.robot"))
    return list(FICHIERS) + ["atelier/", "regles_cursor/", "demo_projet/"]


if __name__ == "__main__":
    print("Copiés :", ", ".join(preparer()))
