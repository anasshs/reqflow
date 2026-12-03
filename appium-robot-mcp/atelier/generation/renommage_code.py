"""Renommer la page d'un écran dans le code des tests, quand l'écran est renommé dans la carte.

Un écran d'abord sans nom a sa page « ecran_e_c5b3e212.resource » et sa variable « ${LOC_ECRAN_E_C5B3E212_ANDROID} ». Le
renommer « virement » dans la carte ne change pas le code (les tests tournent toujours) ; sur demande de l'automaticien,
la page suit le nom :
  - resources/**/ecran_e_c5b3e212.resource (page ET locators) -> virement.resource ;
  - ${LOC_ECRAN_E_C5B3E212_<PLATEFORME>} -> ${LOC_VIREMENT_<PLATEFORME>} ;
  - toutes les lignes « Resource …/ecran_e_c5b3e212.resource » des suites et des pages ;
  - le nom de la page dans sa documentation (« Page « ecran_e_c5b3e212 » »).
Les noms des keywords ne changent pas : ni les scénarios BDD ni Xray ne bougent. Un dry-run Robot de toutes les suites
est fait avant et après : un test qui ne passait plus le dry-run à cause du renommage remet TOUT comme avant.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

EXTENSIONS = (".robot", ".resource")
IGNORES = {"results", ".git", ".venv", "node_modules", "__pycache__", "corbeille"}


def _fichiers_code(racine: Path) -> list[Path]:
    return [f for f in racine.rglob("*") if f.suffix in EXTENSIONS and f.is_file() and not (IGNORES & set(f.relative_to(racine).parts))]


def _dry_run(racine: Path) -> tuple[bool, set[str]]:
    """Dry-run Robot de toutes les suites du dossier tests/ : (lancé, tests en échec)."""
    tests = racine / "tests"
    if not tests.is_dir():
        return False, set()
    sortie = racine / "results" / "renommage_dryrun.xml"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run([sys.executable, "-m", "robot", "--dryrun", "--log", "NONE", "--report", "NONE", "--output", str(sortie),
                        "--console", "none", str(tests)], cwd=str(racine), capture_output=True, timeout=600, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False, set()
    try:
        import xml.etree.ElementTree as ET

        r = ET.parse(sortie).getroot()
    except Exception:  # noqa: BLE001 — sortie absente : le dry-run n'a pas pu se faire
        return False, set()
    finally:
        sortie.unlink(missing_ok=True)
    return True, {t.get("name") or "" for t in r.iter("test") if (t.find("status") is not None and t.find("status").get("status") == "FAIL")}


def renommer_page(ancien: str, nouveau: str, verifier: bool = True) -> dict:
    """Renomme la page « ancien » en « nouveau » dans le code des tests (voir le module). Rend {fait, fichiers, modifies,
    motif}. Refusé si la page n'existe pas ou si « nouveau » existe déjà (jamais d'écrasement)."""
    from atelier.domain import projet

    a, n = str(ancien or "").strip(), projet.slug(str(nouveau or ""), 50, "")
    if not a or not n or a == n:
        return {"fait": False, "motif": "Rien à renommer.", "fichiers": [], "modifies": []}
    racine = projet.racine_code()
    res = racine / "resources"
    a_renommer = [f for f in res.rglob(f"{a}.resource")] if res.is_dir() else []
    if not a_renommer:
        return {"fait": False, "motif": f"Aucune page « {a} » dans le code.", "fichiers": [], "modifies": []}
    if any(f.with_name(f"{n}.resource").exists() for f in a_renommer):
        raise ValueError(f"Une page « {n} » existe déjà dans le code : renommage refusé (aucun écrasement).")
    avant_ok, avant_ko = _dry_run(racine) if verifier else (False, set())
    A, N = a.upper(), n.upper()
    motifs = [(re.compile(rf"(?<=[/\\]){re.escape(a)}\.resource\b"), f"{n}.resource"),
              (re.compile(rf"\bLOC_{re.escape(A)}(?=_(?:ANDROID|IOS|WEB)\b|\b)"), f"LOC_{N}")]
    sauvegarde: dict[Path, str] = {}
    modifies = []
    for f in _fichiers_code(racine):
        t = f.read_text("utf-8")
        u = t
        for rx, rep in motifs:
            u = rx.sub(rep, u)
        if f in a_renommer:
            u = u.replace(f"« {a} »", f"« {n} »")
        if u != t:
            sauvegarde[f] = t
            f.write_text(u, "utf-8")
            modifies.append(str(f.relative_to(racine)).replace("\\", "/"))
    renommes = []
    for f in a_renommer:
        cible = f.with_name(f"{n}.resource")
        f.rename(cible)
        renommes.append((f, cible))

    def defaire():
        for f, cible in reversed(renommes):
            if cible.exists():
                cible.rename(f)
        for f, t in sauvegarde.items():
            f.write_text(t, "utf-8")

    if verifier and avant_ok:
        apres_ok, apres_ko = _dry_run(racine)
        nouveaux = apres_ko - avant_ko
        if not apres_ok or nouveaux:
            defaire()
            raise RuntimeError("Renommage annulé : le dry-run échoue après le renommage"
                               + (f" ({', '.join(sorted(nouveaux)[:5])})" if nouveaux else "") + ". Le code est remis comme avant.")
    return {"fait": True, "ancien": a, "nouveau": n, "fichiers": [str(c.relative_to(racine)).replace("\\", "/") for _, c in renommes],
            "modifies": modifies, "verifie": bool(verifier and avant_ok)}
