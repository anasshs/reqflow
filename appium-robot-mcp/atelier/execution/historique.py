"""Historique des exécutions lancées depuis l'atelier et détail d'un test (étapes, logs, preuves).

Chaque run lancé par l'interface écrit ses résultats dans un dossier propre (results/runs/<id>/) et
son bilan dans results/runs/<id>/bilan.json : les runs ne s'écrasent plus.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path

from atelier.domain import projet

RACINE = "results/runs"


def nouvel_id() -> str:
    return f"RUN-{datetime.now():%Y%m%d-%H%M%S}"


def dossier(run_id: str) -> Path:
    if not re.fullmatch(r"RUN-\d{8}-\d{6}(-\d+)?", run_id):
        raise ValueError("Identifiant de run invalide.")
    return projet.safe_path(f"{RACINE}/{run_id}")


def enregistrer(run_id: str, params: dict, bilan: dict | None, debut: str, fin: str | None = None):
    d = dossier(run_id)
    d.mkdir(parents=True, exist_ok=True)
    (d / "bilan.json").write_text(json.dumps({"id": run_id, "params": params, "bilan": bilan, "debut": debut, "fin": fin},
                                             ensure_ascii=False, indent=1, default=str), "utf-8")


def cloturer_interrompus() -> list[str]:
    """Au démarrage de l'atelier : un run resté « en cours » (sans fin) dont aucun processus Robot ne tourne plus a été
    interrompu par l'arrêt de l'atelier. Il est clos « arrêté », avec la raison, au lieu de rester « en cours » pour
    toujours dans la liste des exécutions. Un run encore vivant (lancé avant le redémarrage) n'est pas touché."""
    from atelier.execution import robot

    restes = [r for r in lister(200) if r["statut"] == "en cours"]
    if not restes:
        return []
    vivants = {o["run"] for o in robot.runs_orphelins()}
    clos = []
    for r in restes:
        if r["id"] in vivants:
            continue
        if _clore_depuis_output(r["id"]):
            clos.append(r["id"])
    return clos


ERREUR_INTERROMPU = "Interrompu : l'atelier a été arrêté pendant le run."


def _clore_depuis_output(run_id: str) -> bool:
    """Run sans processus : son résultat réel si Robot a écrit un output.xml complet (il a fini pendant que l'atelier
    était arrêté), sinon « arrêté » avec la raison."""
    from atelier.execution import robot

    try:  # données du run résolues en clair (secrets compris) : le processus qui devait les effacer n'existe plus
        (dossier(run_id) / ".jdd_resolu.yaml").unlink(missing_ok=True)
    except OSError:
        pass

    try:
        d = json.loads((dossier(run_id) / "bilan.json").read_text("utf-8"))
    except (OSError, ValueError):
        return False
    b = {k: v for k, v in (d.get("bilan") or {}).items() if k not in ("arrete", "erreur")}
    out = dossier(run_id) / "output.xml"
    try:
        b["resultat"] = robot.parse_robot_output(str(out))
        b["suivi_apres_redemarrage"] = True
    except Exception:  # noqa: BLE001 — absent ou tronqué : le run a bien été coupé
        b.update(arrete=True, erreur=ERREUR_INTERROMPU)
    enregistrer(run_id, d.get("params") or {}, b, d.get("debut") or "", datetime.now().isoformat(timespec="seconds"))
    return True


def suivre_orphelins(pause_s: float = 30.0, stop=None) -> list[str]:
    """Au démarrage : un run Robot lancé par une instance précédente de l'atelier et qui TOURNE ENCORE est rouvert « en
    cours » (s'il avait été clos à tort), puis suivi en arrière-plan : à la fin du processus, son résultat réel est lu
    dans output.xml. Rend les runs suivis."""
    import threading

    from atelier.execution import robot

    vivants = sorted({o["run"] for o in robot.runs_orphelins() if o.get("run")})
    for rid in vivants:
        try:
            d = json.loads((dossier(rid) / "bilan.json").read_text("utf-8"))
        except (OSError, ValueError):
            continue
        b = d.get("bilan") or {}
        if d.get("fin") and b.get("erreur") == ERREUR_INTERROMPU:  # clos à tort pendant qu'il tournait : rouvert
            enregistrer(rid, d.get("params") or {}, {k: v for k, v in b.items() if k not in ("arrete", "erreur")},
                        d.get("debut") or "", None)

    def veiller():
        restants = set(vivants)
        while restants and not (stop and stop.is_set()):
            (stop.wait if stop else time.sleep)(pause_s)
            encore = {o["run"] for o in robot.runs_orphelins()}
            for rid in sorted(restants - encore):
                _clore_depuis_output(rid)
                restants.discard(rid)

    if vivants:
        threading.Thread(target=veiller, daemon=True, name="suivi-runs-orphelins").start()
    return vivants


def libelle(params: dict) -> str:
    """Nom lisible d'un run : la campagne, sinon les tests précis lancés, sinon la ou les suites (« tests/virement/virement.robot »
    → « Virement ») ; le dossier racine seul (« tests ») devient « Tous les tests »."""
    if params.get("campagne_nom") or params.get("campagne"):
        return str(params.get("campagne_nom") or params["campagne"])
    tests = [str(t).rsplit("::", 1)[-1].strip() for t in params.get("tests") or [] if t]  # « tests/x.robot::Nom » → « Nom »
    if tests:
        return tests[0] + (f" + {len(tests) - 1} autre(s)" if len(tests) > 1 else "")
    cibles = params.get("target") or ""
    cb = campagne_chatbot(cibles)
    if cb:  # run d'une campagne du module Chatbot : sa suite s'appelle toujours « suite.robot », son nom est celui de la campagne
        return f"Chatbot · {cb['nom']}"
    cibles = [c for c in (cibles if isinstance(cibles, list) else str(cibles).replace(",", " ").split()) if c]
    if not cibles or all(c.strip("/\\. ") in ("tests", "") for c in cibles):
        return "Tous les tests"
    noms = [Path(c.rstrip("/\\")).stem.replace("_", " ").replace("-", " ").strip().capitalize() for c in cibles]
    return ", ".join(noms[:2]) + (f" + {len(noms) - 2} autre(s)" if len(noms) > 2 else "")


_CHATBOT = re.compile(r"^chatbot/campagnes/(CBC-[\w-]+)/suite\.robot$")


def campagne_chatbot(cible) -> dict | None:
    """{id, nom} de la campagne Chatbot dont cette cible est la suite, sinon None (lecture du fichier de la campagne)."""
    m = _CHATBOT.match(str(cible or "").replace("\\", "/")) if isinstance(cible, str) else None
    if not m:
        return None
    try:
        nom = json.loads((projet.PROJECT_DIR / "chatbot" / "campagnes" / m.group(1) / "campagne.json").read_text("utf-8")).get("nom") or m.group(1)
    except (OSError, ValueError):
        nom = m.group(1)  # campagne supprimée depuis : son identifiant reste lisible
    return {"id": m.group(1), "nom": str(nom)}


def lister(limite: int = 50) -> list[dict]:
    base = projet.PROJECT_DIR / RACINE
    out = []
    for f in sorted(base.glob("RUN-*/bilan.json"), reverse=True)[:limite] if base.exists() else []:
        try:
            d = json.loads(f.read_text("utf-8"))
        except json.JSONDecodeError:
            continue
        b = d.get("bilan") or {}
        r = b.get("resultat") or {}
        statut = "en cours" if not d.get("fin") else "arrêté" if b.get("arrete") else "bloqué données" \
            if b.get("statut") == "bloqué données" else "erreur" if b.get("statut") == "erreur" or "resultat" not in b \
            else "échec" if r.get("echecs") else "réussi"
        out.append({"id": d["id"], "suite": (d.get("params") or {}).get("target"), "libelle": libelle(d.get("params") or {}),
                    "debut": d.get("debut"),
                    "fin": d.get("fin"), "statut": statut, "passes": r.get("passes"), "echecs": r.get("echecs"),
                    "plateforme": ((d.get("params") or {}).get("variables") or {}).get("PLATFORM", ""),
                    "xray": (b.get("xray") or {}).get("execution"), "xray_plan": (b.get("xray") or {}).get("plan"), "dry_run": bool((d.get("params") or {}).get("dry_run")),
                    "campagne": (d.get("params") or {}).get("campagne", ""), "priorite": (d.get("params") or {}).get("priorite", ""),
                    "contexte": (d.get("params") or {}).get("contexte") or {},
                    "tests": list((d.get("params") or {}).get("tests") or []),  # tests précis (Tests automatisés › Vérifier)
                    "erreur": str(b.get("erreur") or "; ".join(str(x) for x in b.get("erreurs") or []) or b.get("conseil") or "")[:300],
                    "tentatives": len(b.get("tentatives") or []) or (1 if "resultat" in b else 0), "instables": b.get("instables") or []})
    return out


def detail(run_id: str) -> dict:
    d = dossier(run_id)
    f = d / "bilan.json"
    if not f.exists():
        raise KeyError(f"Run {run_id} inconnu.")
    data = json.loads(f.read_text("utf-8"))
    data["tests"] = _tests(_sortie(data))
    return data


def _sortie(data: dict) -> Path:
    """Dossier de résultats du run (une relance des échecs réutilise celui du run d'origine)."""
    return projet.safe_path((data.get("params") or {}).get("output_dir") or f"{RACINE}/{data['id']}") / "output.xml"


def _tests(output: Path) -> list[dict]:
    if not output.exists():
        return []
    from robot.api import ExecutionResult

    from atelier.integrations.xray import KEY_RE

    try:
        res = ExecutionResult(str(output))
    except Exception:  # noqa: BLE001 - output.xml vide ou tronqué (run arrêté, délai dépassé, plantage) : le bilan reste lisible
        return []
    return [{"id": t.id, "nom": t.name, "suite": t.parent.name, "statut": t.status, "message": t.message[:500],
             "cles_xray": [x for x in t.tags if KEY_RE.match(x)], "tags": list(t.tags),
             "debut": str(t.start_time or ""), "duree_s": round(t.elapsed_time.total_seconds(), 2)}
            for t in res.suite.all_tests]


def detail_test(run_id: str, test_id: str) -> dict:
    """Étapes (keywords de premier niveau et leurs sous-keywords), messages de log, captures du test."""
    from robot.api import ExecutionResult

    data = json.loads((dossier(run_id) / "bilan.json").read_text("utf-8"))
    sortie = _sortie(data)
    d = sortie.parent
    try:
        res = ExecutionResult(str(sortie))
    except Exception as e:  # noqa: BLE001 - output.xml vide ou tronqué
        raise KeyError(f"Rapport Robot du run {run_id} illisible (run interrompu ?) : {str(e)[:200]}") from e
    test = next((t for t in res.suite.all_tests if t.id == test_id), None)
    if test is None:
        raise KeyError(f"Test {test_id} absent du run {run_id}.")
    captures, logs = [], []

    def etape(kw, niveau=0) -> dict:
        enfants = [x for x in getattr(kw, "body", []) if getattr(x, "type", "") in ("KEYWORD", "SETUP", "TEARDOWN")]
        for m in [x for x in getattr(kw, "body", []) if getattr(x, "type", "") == "MESSAGE"]:
            txt = m.message
            for src in re.findall(r'src="([^"]+\.png)"', txt):
                captures.append(src)
            logs.append({"heure": str(m.timestamp or ""), "niveau": m.level, "keyword": kw.name,
                         "message": re.sub(r"<[^>]+>", "", txt)[:800]})
        return {"nom": kw.name, "bibliotheque": str(getattr(kw, "owner", "") or ""), "args": [str(a) for a in getattr(kw, "args", ())][:6], "statut": kw.status,
                "debut": str(kw.start_time or ""), "duree_s": round(kw.elapsed_time.total_seconds(), 2),
                "message": getattr(kw, "message", "")[:500],
                "sous_etapes": [etape(x, niveau + 1) for x in enfants] if niveau < 2 else []}
    # setup et teardown du test (RF 7 : hors de test.body) : la capture d'échec est souvent prise au teardown
    corps = ([test.setup] if test.setup else []) + [k for k in test.body if getattr(k, "type", "") in ("KEYWORD", "SETUP", "TEARDOWN")] \
        + ([test.teardown] if test.teardown else [])
    etapes = [etape(k) for k in corps]
    fautive = next((i for i, e in enumerate(etapes) if e["statut"] == "FAIL"), None)
    captures = [c for c in dict.fromkeys(captures) if (d / c).exists()]
    try:
        fichier = Path(str(test.source)).resolve().relative_to(projet.PROJECT_DIR).as_posix()
    except (ValueError, TypeError):
        fichier = str(test.source or "")
    plateforme = ((data.get("params") or {}).get("variables") or {}).get("PLATFORM", "")
    references = _references_carte(plateforme)
    definitions, valeurs = _definitions_keywords(), _valeurs_locators(plateforme)
    for e in etapes:
        _enrichir(e, references, definitions, valeurs, plateforme)
    toutes = ((data.get("bilan") or {}).get("jdd") or {}).get("valeurs") or {}
    jeux = {j.upper() for e in etapes for j in _jdd_cites(e)}  # seulement le(s) jeu(x) passé(s) par ce test
    donnees = {k: v for k, v in toutes.items() if k.upper() in jeux} if jeux else toutes
    return {"id": test.id, "nom": test.name, "statut": test.status, "message": test.message, "tags": list(test.tags),
            "fichier": fichier, "ligne": test.lineno, "plateforme": plateforme,
            "donnees": donnees,
            "etapes": etapes, "etape_en_echec": fautive, "logs": logs[-300:], "captures": captures,
            "dossier": d.relative_to(projet.PROJECT_DIR).as_posix()}


LOCATOR = re.compile(r"^(id|accessibility_id|xpath|android|nsp|chain|class|name|css|data-testid|text|role)=|^//")
STRATEGIES = {"id": "id (resource-id)", "accessibility_id": "accessibility id", "xpath": "xpath", "//": "xpath",
              "android": "android uiautomator", "nsp": "iOS predicate", "chain": "iOS class chain", "class": "class name",
              "name": "name", "css": "css (Playwright)", "data-testid": "data-testid (Playwright)", "text": "texte (Playwright)",
              "role": "rôle ARIA (Playwright)"}


def _references_carte(plateforme: str) -> dict:
    """{valeur de locator: écran de la carte qui le contient (nom, vignette de la plateforme)}."""
    from atelier.discovery import carte

    out: dict = {}
    try:
        if not carte.app_courante():
            return out
        for ec in carte.ecrans():
            for el in (ec.get("elements") or {}).values():
                for plat, locs in (el.get("locators") or {}).items():
                    if plateforme and plat != plateforme:
                        continue
                    vignette = ((ec.get("plateformes") or {}).get(plat) or {}).get("vignette")
                    for loc in locs or []:
                        out.setdefault(loc, {"ecran": ec.get("nom") or ec["id"], "id": ec["id"], "plateforme": plat,
                                             "vignette": vignette})
    except Exception:
        pass
    return out


def _definitions_keywords() -> dict:
    try:
        from atelier.execution import depot_robot

        inv = depot_robot.lire_depot()
        return {k: {"fichier": v["fichier"], "ligne": v["ligne"]} for k, v in inv["keywords"].items()}
    except Exception:
        return {}


def _jdd_cites(e: dict):
    for a in e["args"]:
        yield from re.findall(r"JDD_([A-Za-z0-9_]+)", a)
    for x in e["sous_etapes"]:
        yield from _jdd_cites(x)


def _valeurs_locators(plateforme: str) -> dict:
    """« ecran.cle@plateforme » -> valeur, depuis les &{LOC_<ECRAN>_<PLATEFORME>} du dépôt."""
    try:
        from atelier.execution import depot_robot

        return {k: v["valeur"] for k, v in depot_robot.lire_depot()["locators"].items() if v.get("valeur")}
    except Exception:
        return {}


def _resoudre(arg: str, valeurs: dict, plateforme: str) -> str:
    """${LOC_ECRAN_WEB.cle} ou ${LOC_ECRAN_${PLATFORM}.cle} -> valeur du locator déclarée dans le dépôt."""
    from atelier.execution.depot_robot import PLATEFORMES, REF_CLE

    m = REF_CLE.search(arg)
    if not m:
        return arg
    plat = PLATEFORMES.get(m.group(2), plateforme)
    return valeurs.get(f"{m.group(1).lower()}.{m.group(3)}@{plat}", arg)


def _enrichir(e: dict, references: dict, definitions: dict, valeurs: dict | None = None, plateforme: str = ""):
    """Locator utilisé (dans l'étape ou ses sous-étapes, la sous-étape en échec d'abord), stratégie,
    écran de référence, définition du keyword."""
    from atelier.execution.depot_robot import normaliser

    valeurs = valeurs or {}

    def locators(x):
        yield from (a for a in (_resoudre(a, valeurs, plateforme) for a in x["args"]) if LOCATOR.match(a))
        for s in sorted(x["sous_etapes"], key=lambda s: s["statut"] != "FAIL"):
            yield from locators(s)
    loc = next(locators(e), "")
    e["locator"] = loc
    prefixe = "//" if loc.startswith("//") else loc.split("=", 1)[0] if loc else ""
    e["type_locator"] = prefixe.replace("//", "xpath") if loc else ""
    e["strategie"] = ("id (attribut HTML)" if prefixe == "id" and plateforme == "web" else STRATEGIES.get(prefixe, "")) if loc else ""
    e["ecran_reference"] = references.get(loc)
    from atelier.execution.depot_robot import cle_appel
    e["definition"] = definitions.get(normaliser(e["nom"])) or definitions.get(cle_appel(e["nom"]))
