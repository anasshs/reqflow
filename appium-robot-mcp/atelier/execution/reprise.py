"""Mise au point sans tout relancer : après un échec, l'application reste sur l'écran où le test s'est arrêté (fermer la
session Appium ne ferme pas l'application). Une suite temporaire rejoue SEULEMENT les étapes à partir de celle qui a
échoué, avec REPRISE=True : le socle ouvre la session sans arrêter ni relancer l'application (pas de reconnexion, pas
de navigation). Un run complet reste la preuve finale ; la reprise n'en est jamais une.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from atelier.domain import projet

_SECTION = re.compile(r"^\*{3}\s*([A-Za-z ]+?)\s*\*{3}", re.I)
_REGLAGE = re.compile(r"^\s+\[(\w+)\]")
# étape de préparation en tête de test : affectation de variable (« &{JDD}=    Valeurs Fraiches ») ou initialisation
_PREPARATION = re.compile(r"^\s*[$&@]\{[^}]*\}\s*=|^\s*initialiser\b", re.I)


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", str(t or "").casefold())
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).split())


def _sections(lignes: list[str]) -> list[tuple[str, int, int]]:
    """(nom normalisé, début, fin exclue) de chaque section *** … ***."""
    debuts = [(i, _norm(m.group(1))) for i, l in enumerate(lignes) if (m := _SECTION.match(l))]
    return [(nom, i, (debuts[k + 1][0] if k + 1 < len(debuts) else len(lignes))) for k, (i, nom) in enumerate(debuts)]


def suite_de_reprise(test: str, depuis: str) -> tuple[Path, str, int]:
    """Écrit à côté de la suite une suite temporaire « _reprise_<suite>.robot » : mêmes réglages, variables et keywords,
    un seul test qui commence à l'étape « depuis » (numéro 1-based d'étape, ou texte contenu dans l'étape).
    Rend (chemin, nom du test de reprise, numéro de l'étape de départ)."""
    fichier, _, nom = str(test).partition("::")
    if not nom:
        raise ValueError("Reprise : un test précis « fichier::nom du test ».")
    src = projet.safe_path(fichier)
    lignes = src.read_text("utf-8").splitlines()
    secs = _sections(lignes)
    cas = next(((d, f) for n, d, f in secs if n in ("test cases", "test case", "tasks", "cas de test")), None)
    if not cas:
        raise ValueError(f"Pas de section *** Test Cases *** dans {fichier}.")
    d, f = cas
    debut = next((i for i in range(d + 1, f) if lignes[i].strip() and not lignes[i][0].isspace()
                  and _norm(lignes[i]) == _norm(nom)), None)
    if debut is None:
        raise KeyError(f"Test introuvable dans {fichier} : {nom}")
    fin = next((i for i in range(debut + 1, f) if lignes[i].strip() and not lignes[i][0].isspace()), f)
    corps = lignes[debut + 1:fin]
    reglages, etapes, reglage = [], [], ""  # [Tags], [Setup]… gardés (garde des tests sensibles) ; [Documentation] non
    for l in corps:
        if not l.strip() or l.strip().startswith("#"):
            continue
        m = _REGLAGE.match(l)
        if m:
            reglage = m.group(1).lower()
        elif not (reglage and l.strip().startswith("...")):
            reglage = ""
            etapes.append(l)
            continue
        if reglage != "documentation":
            reglages.append(l)
    if not etapes:
        raise ValueError(f"Le test « {nom} » n'a aucune étape.")
    marge = len(etapes[0]) - len(etapes[0].lstrip())
    fin_bloc = re.compile(r"^(END|ELSE|ELSE IF|EXCEPT|FINALLY)(\s{2,}|\t|$)")  # fin ou suite d'un bloc : pas une étape
    haut = [k for k, l in enumerate(etapes) if len(l) - len(l.lstrip()) == marge and not l.strip().startswith("...")
            and not fin_bloc.match(l.strip())]
    if str(depuis).strip().isdigit():
        n = int(str(depuis).strip())
        if not 1 <= n <= len(haut):
            raise ValueError(f"Étape {n} : le test en a {len(haut)}.")
        k = haut[n - 1]
    else:
        cible = _norm(depuis)
        trouve = next((k for k, l in enumerate(etapes) if cible and cible in _norm(l)), None)
        if trouve is None:
            raise KeyError(f"Aucune étape ne contient « {depuis} » dans « {nom} ».")
        k = max(h for h in haut if h <= trouve)  # une étape dans un FOR / IF : le bloc entier est repris
    numero = haut.index(k) + 1
    # préambule : la préparation écrite dans le corps du test (« Initialiser Le Test », données fraîches) est toujours
    # rejouée, sinon aucune session n'est ouverte ; c'est elle qui, avec REPRISE=True, s'accroche à l'application ouverte
    preambule = []
    for h in haut:
        if h >= k or not _PREPARATION.search(etapes[h]):
            break
        fin_h = next((x for x in haut if x > h), len(etapes))
        preambule += etapes[h:fin_h]
    nom_reprise = f"{nom} (reprise à l'étape {numero})"
    test_reprise = [nom_reprise] + reglages + preambule + etapes[k:]
    nouvelles = lignes[:d + 1] + test_reprise + [""] + lignes[f:]
    cible_f = src.with_name(f"_reprise_{src.stem}.robot")
    cible_f.write_text("\n".join(nouvelles) + "\n", "utf-8")
    return cible_f, nom_reprise, numero
