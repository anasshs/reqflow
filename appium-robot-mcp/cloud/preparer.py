"""Prépare le dossier déployé sur Vercel : copie les pages QAFlow de l'atelier dans cloud/public/static (une seule
source : atelier/adapters/web/static ; cloud/public n'est pas versionné).

    python cloud/preparer.py && cd cloud && vercel deploy
"""
from __future__ import annotations

import shutil
from pathlib import Path

ICI = Path(__file__).resolve().parent
SOURCE = ICI.parent / "atelier" / "adapters" / "web" / "static"
CIBLE = ICI / "public" / "static"
FICHIERS = ("qaflow.html", "qaflow.css", "qaflow.js", "qaflow_graphe.css", "qaflow_icones.js", "graphe.js")


def preparer() -> list[str]:
    if CIBLE.exists():
        shutil.rmtree(CIBLE)
    CIBLE.mkdir(parents=True)
    for nom in FICHIERS:
        shutil.copy2(SOURCE / nom, CIBLE / nom)
    return list(FICHIERS)


if __name__ == "__main__":
    print("Copiés :", ", ".join(preparer()))
