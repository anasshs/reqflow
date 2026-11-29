"""Jeux de données des suites Robot générées, lançables HORS atelier (Visual Studio, GitLab, robot en ligne de commande).

L'atelier injecte les jeux à son lancement (--variablefile, coffre compris). Un lancement hors atelier n'a que le fichier
data/jdd/<environnement>.yaml du projet : resources/variables/jeux_de_donnees.py le lit, avec les secrets pris dans les
variables d'environnement. Une valeur {{gen:…}} est renouvelée à chaque test (Valeurs Fraiches dans la suite).

Le fichier est écrit par l'atelier dans chaque projet qui en a besoin. Il porte la marque ci-dessous : l'atelier le met à
jour quand il change ; un fichier sans cette marque (modifié à la main) n'est jamais écrasé."""
from __future__ import annotations

import re

from atelier.domain import projet

CHEMIN = "resources/variables/jeux_de_donnees.py"
MARQUE = "# généré par l'atelier (jeux de données des suites Robot) : mis à jour par l'atelier, ne pas modifier à la main"

SOURCE = MARQUE + "\n" + r'''"""Jeux de données de la suite (data/jdd/<environnement>.yaml), pour un lancement HORS atelier : Visual Studio, GitLab,
robot en ligne de commande. Aucune valeur sensible dans le dépôt.

Configuration (variables d'environnement, à régler sur le poste ou dans les variables masquées de GitLab) :
  JDD_ENV                       environnement lu : recette (défaut), puis tout autre data/jdd/<JDD_ENV>.yaml
  JDD_<JEU>__<CHAMP>            remplace une valeur du jeu pour ce lancement, ex.
                                JDD_PARCOURS_INSCRIPTION_D_UN_CLIENT__FIRST_NAME=Marie
  NOM_SECRET (ex. PASSWORD)     secret {{env:NOM_SECRET}} du jeu ; absent : chaîne vide et avertissement

Valeurs du fichier : {{env:NOM}} (secret), {{date:+N:format}} (date du jour décalée) et {{gen:CLE}} (valeur neuve, forme
qa_xxxxxxxx). Les valeurs {{gen:…}} sont renouvelées à CHAQUE test par Valeurs Fraiches : un test qui crée un compte ne
réutilise pas celui d'un autre test.

Lancé par l'atelier, son --variablefile (valeurs résolues par l'atelier, coffre compris) prime sur ce module.
"""
import os
import re
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

try:
    import yaml
except ImportError:  # pas de PyYAML : aucun jeu lu ici, l'atelier (ou --variablefile) fournit les valeurs
    yaml = None

RACINE = Path(__file__).resolve().parents[2]  # racine du projet de tests
JETON = re.compile(r"\{\{\s*(env|date)\s*:\s*([^}]+?)\s*\}\}")
GENERE = re.compile(r"\{\{\s*gen\s*:\s*([^}]+?)\s*\}\}")
ENVIRONNEMENT = os.environ.get("JDD_ENV", "recette").strip().lower()


def _valeur(valeur, jeu: str, champ: str, manquants: list):
    if not isinstance(valeur, str):
        return valeur
    surcharge = os.environ.get(f"JDD_{jeu}__{champ}")
    if surcharge is not None:
        return surcharge
    if GENERE.search(valeur):  # renouvelée par Valeurs Fraiches, à chaque test
        return valeur
    if re.search(r"\{\{\s*(requete|api)\s*:", valeur):  # base ou API : seul l'atelier sait les interroger
        manquants.append(f"{valeur} (jeu {jeu}, champ {champ}) : requête ou API, à lancer depuis l'atelier")
        return ""

    def remplacer(m):
        genre, ref = m.group(1), m.group(2)
        if genre == "date":
            decalage, _, fmt = ref.partition(":")
            return (date.today() + timedelta(days=int(decalage or 0))).strftime(fmt or "%d/%m/%Y")
        val = os.environ.get(ref)
        if val is None:
            manquants.append(f"{ref} (jeu {jeu}, champ {champ})")
            return ""
        return val

    return JETON.sub(remplacer, valeur)


def _declarations() -> dict:
    """data/secrets.yaml : pour l'environnement lu, le nom de chaque secret et à quoi il sert (jamais sa valeur)."""
    f = RACINE / "data" / "secrets.yaml"
    if yaml is None or not f.exists():
        return {}
    try:
        with open(f, encoding="utf-8") as h:
            return dict((yaml.safe_load(h) or {}).get(ENVIRONNEMENT) or {})
    except (OSError, yaml.YAMLError, AttributeError):
        return {}


def get_variables() -> dict:
    """Appelé par Robot (Variables) : un dictionnaire &{JDD_<JEU>} par jeu de l'environnement. Fichier absent : aucun jeu
    (l'atelier ou --variablefile les fournit)."""
    fichier = RACINE / "data" / "jdd" / f"{ENVIRONNEMENT}.yaml"
    if yaml is None or not fichier.exists():
        return {}
    with open(fichier, encoding="utf-8") as f:
        contenu = yaml.safe_load(f) or {}
    manquants: list = []
    out = {}
    for jeu, fiche in contenu.items():
        donnees = (fiche or {}).get("donnees") or {}
        out[f"JDD_{str(jeu).upper()}"] = {str(k): _valeur(v, str(jeu).upper(), str(k).upper(), manquants)
                                          for k, v in donnees.items()}
    if manquants:
        decl = _declarations()
        lignes = [m + (f" — {decl[m.split(' (')[0]]}" if decl.get(m.split(" (")[0]) else "") for m in manquants]
        print("AVERTISSEMENT jeux de données : valeur(s) absente(s), laissées vides :\n  - " + "\n  - ".join(lignes)
              + "\nLes régler : variable d'environnement du même nom (poste, ou variable masquée GitLab), ou lancer depuis l'atelier "
              "(coffre QAFlow).", file=sys.stderr)
    return out


def valeurs_fraiches(**jdd) -> dict:
    """Pour la suite : chaque valeur {{gen:…}} restante prend une valeur neuve ; les autres ne changent pas (une valeur
    déjà neuve, venue de l'atelier, reste telle quelle)."""
    return {k: (f"qa_{uuid.uuid4().hex[:8]}" if isinstance(v, str) and GENERE.search(v) else v) for k, v in jdd.items()}
'''


def assurer() -> str:
    """Écrit le loader dans le projet s'il manque, ou s'il porte encore la marque de l'atelier (version à jour). Un fichier
    modifié à la main (sans marque) n'est jamais écrasé. Rend « écrit », « à jour » ou « gardé à la main »."""
    f = projet.safe_path(CHEMIN)
    if f.exists():
        actuel = projet.lire_fichier(CHEMIN)
        if actuel == SOURCE:
            return "à jour"
        if not actuel.startswith(MARQUE):
            return "gardé à la main"
    projet.ecrire_fichier(CHEMIN, SOURCE, True)
    return "écrit"


# --------------------------------------------------------------------------- secrets déclarés (data/secrets.yaml)
SECRETS = "data/secrets.yaml"
MARQUE_SECRETS = "# généré par l'atelier depuis les jeux de données et le référentiel : aucune valeur ici, seulement les noms"
_ENV_REF = re.compile(r"\{\{\s*env\s*:\s*([^}]+?)\s*\}\}")


def secrets_du_projet() -> dict:
    """{environnement: {NOM: rôle}} : chaque {{env:NOM}} des jeux, avec le libellé du référentiel (jamais une valeur)."""
    from atelier.discovery import donnees
    from atelier.domain import projet

    racine = projet.racine_code()
    libelles = {}
    try:
        for v in donnees.variables():
            libelles[v["cle"]] = " ".join(str(v.get("nom") or v.get("description") or "").split())
    except Exception:  # noqa: BLE001 — référentiel illisible : les noms restent, sans rôle
        pass
    out: dict = {}
    for f in sorted((racine / "data" / "jdd").glob("*.yaml")) if (racine / "data" / "jdd").is_dir() else []:
        env = f.stem.lower()
        noms = set()
        for m in _ENV_REF.finditer(f.read_text("utf-8", errors="replace")):
            noms.add(m.group(1).strip())
        if noms:
            out[env] = {n: libelles.get(n) or "secret du jeu de données" for n in sorted(noms)}
    return out


def assurer_secrets() -> str:
    """Écrit data/secrets.yaml (noms et rôles des secrets par environnement) ; un fichier modifié à la main est gardé."""
    tous = secrets_du_projet()
    lignes = [MARQUE_SECRETS]
    for env, secrets in tous.items():
        lignes.append(f"{env}:")
        lignes += [f"  {nom}: {role}" for nom, role in secrets.items()]
    texte = "\n".join(lignes) + "\n" if tous else MARQUE_SECRETS + "\n{}\n"
    cible = projet.racine_code() / SECRETS
    if cible.exists():
        actuel = cible.read_text("utf-8")
        if actuel == texte:
            return "à jour"
        if not actuel.startswith(MARQUE_SECRETS):
            return "gardé à la main"
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text(texte, "utf-8", newline="")
    return "écrit"
