"""Où le connecteur range ses affaires sur le poste.

- programme : le code (connecteur + atelier) et son Python, là où l'installeur l'a posé (Windows :
  %LOCALAPPDATA%\\QA Intelligent : python\\, programme\\, lanceurs). Remplacé à chaque mise à jour : on n'y écrit jamais le travail.
- données du poste : configuration (adresse du site, identifiant du poste), réglages de l'atelier du connecteur
  (Windows : %LOCALAPPDATA%\\QA Intelligent\\donnees). Jamais de secret : le jeton est dans le coffre du système.
- Workspace-QA : le travail, visible, à un endroit choisi (défaut : ~/Workspace-QA, hors de Documents que OneDrive
  synchronise souvent). Un dossier par projet, CLAUDE.md et .mcp.json à la racine : Claude Code ouvert dans
  Workspace-QA y trouve le MCP de QA Intelligent et les règles. Aucun secret dedans : il peut être copié ou sauvegardé.

Variables pour imposer un emplacement : QAI_CONNECTEUR_DOSSIER (données du poste), QAI_WORKSPACE (dossier de travail).
Un poste déjà installé dans l'ancien dossier (~/.qa-intelligent-connecteur) le garde pour ses données.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

NOM_WORKSPACE = "Workspace-QA"
ANCIEN = Path.home() / ".qa-intelligent-connecteur"


def _base_locale() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "QA Intelligent"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "QA Intelligent"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "qa-intelligent"


def donnees() -> Path:
    """Configuration du poste et réglages de l'atelier du connecteur."""
    if os.environ.get("QAI_CONNECTEUR_DOSSIER"):
        return Path(os.environ["QAI_CONNECTEUR_DOSSIER"]).expanduser()
    if (ANCIEN / "config.json").exists():
        return ANCIEN  # poste appairé avant l'installeur : rien ne bouge
    return _base_locale() / "donnees"


def workspace(config: dict | None = None) -> Path:
    """Dossier de travail : variable QAI_WORKSPACE, sinon celui choisi à l'installation (config « workspace »),
    sinon ~/Workspace-QA."""
    v = os.environ.get("QAI_WORKSPACE") or (config or {}).get("workspace")
    return Path(v).expanduser() if v else Path.home() / NOM_WORKSPACE


def projet(config: dict | None, nom: str = "demo") -> Path:
    return workspace(config) / nom


def ancien_projet(nom: str = "demo") -> Path:
    return ANCIEN / "projets" / nom
