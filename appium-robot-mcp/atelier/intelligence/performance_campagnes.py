"""Performance des campagnes de tests (dashboard QAFlow) : durées des Test Plans et des Test Executions Xray, calculées
à partir de l'HISTORIQUE de leurs statuts — jamais du seul statut actuel, qui ne dit rien du temps passé.

- `status_history` (SQLite du projet, pilotage/historique_statuts.db) : chaque transition — entité, ancien statut, nouveau
  statut, date et heure, auteur, source (XRAY : lue dans l'historique Jira du ticket ; QAFlow : faite par l'atelier).
- Test Plan : à cadrer → campagne en cours → clôturé. Temps de cadrage, durée de campagne, durée du cycle complet.
- Test Execution : à faire → en cours d'exécution ⇄ pause / stopped → terminé. Temps avant démarrage, temps actif, temps
  en pause, temps en Stopped (interruption distincte de la pause), durée totale, reprises.

Règles : dates réelles des transitions ; une période n'est comptée qu'une fois ; une période encore ouverte n'entre dans
aucune moyenne de durée ; sans historique, la durée est absente (N/A côté écran), jamais estimée. Aucun workflow Xray
n'est modifié : l'atelier lit, classe les statuts par leur nom, et calcule."""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from atelier.domain import projet

PLAN, EXECUTION = "TEST_PLAN", "TEST_EXECUTION"
# classement d'un statut par son nom (les workflows ont changé de libellés dans le temps : les anciens noms sont reconnus)
CLASSES = {
    PLAN: (("cloture", r"cl[oô]tur|termin|done|ferm|closed|r[ée]solu"), ("annule", r"annul|cancel|abandon"),
           ("en_cours", r"campagne|en cours|in progress|ex[ée]cution"), ("a_cadrer", r"cadrer|[àa] faire|to do|backlog|selected|ouvert|open|nouveau|new")),
    EXECUTION: (("termine", r"termin|done|cl[oô]tur|ferm|closed|r[ée]solu"), ("annule", r"annul|cancel|abandon"), ("pause", r"pause"),
                ("stopped", r"stop|bloqu"), ("en_cours", r"en ex[ée]cution|en cours|in progress|ex[ée]cut"),
                ("a_faire", r"[àa] faire|to do|backlog|selected|ouvert|open|nouveau|new")),
}
LIBELLES = {"a_cadrer": "À cadrer", "en_cours": "En cours", "cloture": "Clôturé", "a_faire": "À faire", "pause": "Pause", "stopped": "Stopped",
            "termine": "Terminé", "annule": "Annulé", "autre": "Autre statut"}
FINALES = {"cloture", "termine", "annule"}


def classe(type_: str, statut: str) -> str:
    s = str(statut or "").casefold()
    return next((c for c, motif in CLASSES.get(type_, ()) if re.search(motif, s)), "autre")


# ----------------------------------------------------------------------------------------------- stockage
def _base() -> sqlite3.Connection:
    d = projet.PROJECT_DIR / "pilotage"
    d.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(d / "historique_statuts.db")
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS status_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT, entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, previous_status TEXT NOT NULL DEFAULT '',
        new_status TEXT NOT NULL, transition_date TEXT NOT NULL, changed_by TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT 'XRAY',
        UNIQUE(entity_id, transition_date, new_status))""")
    c.execute("""CREATE TABLE IF NOT EXISTS entites (
        entity_id TEXT PRIMARY KEY, entity_type TEXT NOT NULL, projet TEXT NOT NULL DEFAULT '', resume TEXT NOT NULL DEFAULT '', cree TEXT NOT NULL DEFAULT '',
        statut TEXT NOT NULL DEFAULT '', assigne TEXT NOT NULL DEFAULT '', versions TEXT NOT NULL DEFAULT '[]', type_campagne TEXT NOT NULL DEFAULT '',
        application TEXT NOT NULL DEFAULT '', mode TEXT NOT NULL DEFAULT '', importe TEXT NOT NULL DEFAULT '', historique INTEGER NOT NULL DEFAULT 0)""")
    return c


def _dt(texte: str) -> datetime | None:
    """Date Jira (« 2026-11-27T15:17:51.000+0100 ») ou ISO → instant daté, en UTC."""
    t = str(texte or "").strip()
    if not t:
        return None
    t = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", t.replace("Z", "+00:00"))
    try:
        d = datetime.fromisoformat(t)
    except ValueError:
        return None
    return (d if d.tzinfo else d.astimezone()).astimezone(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds")


def noter_qaflow(type_: str, cle: str, nouveau: str, auteur: str = "atelier", ancien: str = "", quand: str = "") -> None:
    """Transition de statut FAITE PAR L'ATELIER (finaliser une exécution, démarrer une campagne) : historisée à l'instant.
    L'import de l'historique Jira la reconnaîtra (même entité, même statut, à deux minutes près) au lieu de la doubler."""
    try:
        with closing(_base()) as c:
            c.execute("INSERT OR IGNORE INTO status_history (entity_type, entity_id, previous_status, new_status, transition_date, changed_by, source) "
                      "VALUES (?, ?, ?, ?, ?, ?, 'QAFlow')", (type_, str(cle).upper(), ancien, nouveau, _iso(_dt(quand) or datetime.now(timezone.utc)), auteur))
            c.commit()
    except sqlite3.Error:  # l'historisation ne bloque jamais l'action
        pass


def enregistrer(type_: str, cle: str, meta: dict, transitions: list[dict]) -> int:
    """Range une entité (ses caractéristiques) et ses transitions [{de, vers, date, par}] lues dans Xray / Jira. Rend le
    nombre de transitions nouvelles. Une transition déjà notée par l'atelier (QAFlow) est complétée, pas doublée."""
    cle = str(cle).upper()
    neuves = 0
    with closing(_base()) as c:
        c.execute("INSERT INTO entites (entity_id, entity_type) VALUES (?, ?) ON CONFLICT(entity_id) DO NOTHING", (cle, type_))
        avant = dict(c.execute("SELECT application, mode, type_campagne FROM entites WHERE entity_id = ?", (cle,)).fetchone())
        meta = {**meta, **{k: meta.get(k) or avant[k] for k in avant}}  # une relecture sans ces précisions garde celles déjà connues
        c.execute("UPDATE entites SET entity_type = ?, projet = ?, resume = ?, cree = ?, statut = ?, assigne = ?, versions = ?, type_campagne = ?, "
                  "application = ?, mode = ?, importe = ?, historique = 1 WHERE entity_id = ?",
                  (type_, meta.get("projet") or cle.rsplit("-", 1)[0], meta.get("resume", ""), _iso(_dt(meta.get("cree")) or datetime.now(timezone.utc)),
                   meta.get("statut", ""), meta.get("assigne", ""), json.dumps(meta.get("versions") or [], ensure_ascii=False),
                   meta.get("type_campagne", ""), meta.get("application", ""), meta.get("mode", ""), _iso(datetime.now(timezone.utc)), cle))
        qaflow = [dict(r) for r in c.execute("SELECT * FROM status_history WHERE entity_id = ? AND source = 'QAFlow'", (cle,))]
        for t in transitions:
            d = _dt(t.get("date"))
            if not d or not t.get("vers"):
                continue
            proche = next((q for q in qaflow if q["new_status"].casefold() == str(t["vers"]).casefold()
                           and abs((_dt(q["transition_date"]) - d).total_seconds()) <= 120), None)
            if proche:  # la même transition, faite par l'atelier : sa date et son auteur réels viennent de Jira, sa source reste QAFlow
                c.execute("UPDATE OR IGNORE status_history SET transition_date = ?, previous_status = ?, changed_by = ? WHERE id = ?",
                          (_iso(d), t.get("de", ""), t.get("par", "") or proche["changed_by"], proche["id"]))
                qaflow.remove(proche)
                continue
            cur = c.execute("INSERT OR IGNORE INTO status_history (entity_type, entity_id, previous_status, new_status, transition_date, changed_by, source) "
                            "VALUES (?, ?, ?, ?, ?, ?, 'XRAY')", (type_, cle, t.get("de", ""), t["vers"], _iso(d), t.get("par", "")))
            neuves += cur.rowcount
        c.commit()
    return neuves


def historique(cle: str) -> list[dict]:
    """Les transitions d'une entité, de la plus ancienne à la plus récente (structure status_history)."""
    with closing(_base()) as c:
        return [dict(r) for r in c.execute("SELECT * FROM status_history WHERE entity_id = ? ORDER BY transition_date, id", (str(cle).upper(),))]


# ----------------------------------------------------------------------------------------------- calcul (pur)
def periodes(type_: str, cree: datetime | None, statut_actuel: str, transitions: list[dict], maintenant: datetime | None = None) -> list[dict]:
    """La vie de l'entité en périodes successives [{classe, statut, debut, fin, ouverte}] : de sa création à sa première
    transition (dans le statut que cette transition quitte), puis de transition en transition. La dernière période est
    « ouverte » (fin = maintenant) : elle ne sert à aucune moyenne. Sans date de création ni transition : rien."""
    maintenant = maintenant or datetime.now(timezone.utc)
    ts = sorted(({**t, "_d": _dt(t.get("transition_date") or t.get("date"))} for t in transitions), key=lambda t: t["_d"] or maintenant)
    ts = [t for t in ts if t["_d"]]
    out = []
    if cree and ts:
        if ts[0]["_d"] > cree:
            premier = ts[0].get("previous_status") or ts[0].get("de") or ""
            out.append({"statut": premier, "debut": cree, "fin": ts[0]["_d"]})
    elif cree:
        out.append({"statut": statut_actuel, "debut": cree, "fin": None})
    for k, t in enumerate(ts):
        out.append({"statut": t.get("new_status") or t.get("vers") or "", "debut": t["_d"], "fin": ts[k + 1]["_d"] if k + 1 < len(ts) else None})
    for p in out:
        p["classe"] = classe(type_, p["statut"])
        p["ouverte"] = p["fin"] is None
        p["fin"] = p["fin"] or maintenant
        p["duree_s"] = max(0, int((p["fin"] - p["debut"]).total_seconds()))
    return out


def mesures_execution(cree: datetime | None, statut_actuel: str, transitions: list[dict], maintenant: datetime | None = None) -> dict:
    """Temps d'une Test Execution, en secondes ; None = pas mesurable (jamais une valeur inventée).
    attente : de la création au premier passage « en cours » ; actif / pause / stopped : somme des périodes FERMÉES de
    chaque état ; totale : de la création à l'entrée dans « terminé » ; reprises : retours à « en cours » après une
    pause ou un Stopped."""
    ps = periodes(EXECUTION, cree, statut_actuel, transitions, maintenant)
    fermees = [p for p in ps if not p["ouverte"]]
    demarrage = next((p["debut"] for p in ps if p["classe"] == "en_cours"), None)
    fin = next((p["debut"] for p in reversed(ps) if p["classe"] == "termine"), None)
    somme = lambda c: sum(p["duree_s"] for p in fermees if p["classe"] == c) if any(p["classe"] == c for p in fermees) else None  # noqa: E731
    reprises = sum(1 for k, p in enumerate(ps) if k and p["classe"] == "en_cours" and ps[k - 1]["classe"] in ("pause", "stopped"))
    return {"classe": ps[-1]["classe"] if ps else classe(EXECUTION, statut_actuel), "historique": bool(transitions),
            "attente_s": int((demarrage - cree).total_seconds()) if cree and demarrage and transitions else None,
            "actif_s": somme("en_cours"), "pause_s": somme("pause"), "stopped_s": somme("stopped"),
            "totale_s": int((fin - cree).total_seconds()) if cree and fin and transitions else None,
            "reprises": reprises if transitions else None, "fin": fin, "demarrage": demarrage}


def mesures_plan(cree: datetime | None, statut_actuel: str, transitions: list[dict], maintenant: datetime | None = None) -> dict:
    """Temps d'un Test Plan, en secondes ; None = pas mesurable. cadrage : de l'entrée « à cadrer » (sa création) au
    premier passage « campagne en cours » ; campagne : du début de campagne à la clôture ; cycle : de la création à la clôture."""
    ps = periodes(PLAN, cree, statut_actuel, transitions, maintenant)
    debut_campagne = next((p["debut"] for p in ps if p["classe"] == "en_cours"), None)
    entree_cadrage = next((p["debut"] for p in ps if p["classe"] == "a_cadrer"), None) or cree
    cloture = next((p["debut"] for p in reversed(ps) if p["classe"] == "cloture"), None)
    clos = bool(ps) and ps[-1]["classe"] == "cloture"  # un plan rouvert après une clôture n'a plus de durée de campagne arrêtée
    return {"classe": ps[-1]["classe"] if ps else classe(PLAN, statut_actuel), "historique": bool(transitions),
            "cadrage_s": int((debut_campagne - entree_cadrage).total_seconds()) if debut_campagne and entree_cadrage and transitions
            and debut_campagne >= entree_cadrage else None,
            "campagne_s": int((cloture - debut_campagne).total_seconds()) if clos and cloture and debut_campagne and cloture >= debut_campagne else None,
            "cycle_s": int((cloture - cree).total_seconds()) if clos and cloture and cree and transitions else None,
            "debut_campagne": debut_campagne, "cloture": cloture if clos else None}


def _moyenne(valeurs: list) -> int | None:
    v = [x for x in valeurs if x is not None]
    return int(sum(v) / len(v)) if v else None


# ----------------------------------------------------------------------------------------------- vue du dashboard
def vue(filtres: dict | None = None, maintenant: datetime | None = None) -> dict:
    """Les deux sections du dashboard : Test Plans (performance des campagnes) et Test Executions (performance
    d'exécution), pour les entités qui passent les filtres — periode (depuis, jusqu : date de création), application,
    projet, version, type_campagne, mode (manuel / automatique), responsable. Lecture seule, sans réseau."""
    f = {k: str(v).strip() for k, v in (filtres or {}).items() if str(v or "").strip()}
    maintenant = maintenant or datetime.now(timezone.utc)
    with closing(_base()) as c:
        entites = [dict(r) for r in c.execute("SELECT * FROM entites")]
        trans: dict = {}
        for r in c.execute("SELECT * FROM status_history ORDER BY transition_date, id"):
            trans.setdefault(r["entity_id"], []).append(dict(r))
        nb_transitions = sum(len(v) for v in trans.values())
    for e in entites:
        e["versions"] = json.loads(e["versions"] or "[]")
    possibles = {"applications": sorted({e["application"] for e in entites if e["application"]}), "projets": sorted({e["projet"] for e in entites if e["projet"]}),
                 "versions": sorted({v for e in entites for v in e["versions"]}), "types_campagne": sorted({e["type_campagne"] for e in entites if e["type_campagne"]}),
                 "responsables": sorted({e["assigne"] for e in entites if e["assigne"]}), "modes": ["manuel", "automatique"]}

    def garde(e: dict) -> bool:
        jour = (e["cree"] or "")[:10]
        return ((not f.get("depuis") or jour >= f["depuis"]) and (not f.get("jusqu") or jour <= f["jusqu"])
                and (not f.get("application") or e["application"] == f["application"]) and (not f.get("projet") or e["projet"] == f["projet"])
                and (not f.get("version") or f["version"] in e["versions"]) and (not f.get("responsable") or e["assigne"] == f["responsable"])
                and (not f.get("type_campagne") or e["entity_type"] != PLAN or e["type_campagne"] == f["type_campagne"])
                and (not f.get("mode") or e["entity_type"] != EXECUTION or e["mode"] == f["mode"]))

    plans, execs = [], []
    for e in filter(garde, entites):
        cree, ts = _dt(e["cree"]), trans.get(e["entity_id"], [])
        commun = {"cle": e["entity_id"], "resume": e["resume"], "statut": e["statut"], "projet": e["projet"], "application": e["application"],
                  "responsable": e["assigne"], "versions": e["versions"], "cree": (e["cree"] or "")[:10], "transitions": len(ts)}
        if e["entity_type"] == PLAN:
            m = mesures_plan(cree, e["statut"], ts, maintenant)
            plans.append({**commun, "type_campagne": e["type_campagne"], **{k: m[k] for k in ("classe", "historique", "cadrage_s", "campagne_s", "cycle_s")},
                          "cloture": _iso(m["cloture"])[:10] if m["cloture"] else ""})
        else:
            m = mesures_execution(cree, e["statut"], ts, maintenant)
            interruption = (m["pause_s"] or 0) + (m["stopped_s"] or 0) if (m["pause_s"] is not None or m["stopped_s"] is not None) else None
            execs.append({**commun, "mode": e["mode"], **{k: m[k] for k in ("classe", "historique", "attente_s", "actif_s", "pause_s", "stopped_s", "totale_s", "reprises")},
                          "interruption_s": interruption, "fin": _iso(m["fin"])[:10] if m["fin"] else "",
                          "demarrage": _iso(m["demarrage"])[:10] if m["demarrage"] and m["historique"] else ""})

    def compte(l, classes):
        return {k: sum(1 for x in l if x["classe"] == k) for k in classes} | {"autre": sum(1 for x in l if x["classe"] not in classes)}

    def par(l, cle, champs, date=""):
        g: dict = {}
        for x in l:
            for nom in (x[cle] if isinstance(x[cle], list) else [x[cle]]) or [""]:
                g.setdefault(nom or "—", []).append(x)
        return sorted(({"nom": nom, "n": len(xs), **{c: _moyenne([x[c] for x in xs]) for c in champs},
                        **{c.replace("_s", "_n"): sum(1 for x in xs if x[c] is not None) for c in champs}} for nom, xs in g.items()), key=lambda r: r["nom"])

    def par_mois(l, date, champs):
        g: dict = {}
        for x in l:
            if x[date]:
                g.setdefault(x[date][:7], []).append(x)
        return [{"mois": m, "n": len(xs), **{c: _moyenne([x[c] for x in xs]) for c in champs}} for m, xs in sorted(g.items())]

    sans = [x["cle"] for x in plans + execs if not x["historique"]]
    return {
        "filtres": f, "possibles": possibles,
        "plans": {"compte": compte(plans, ("a_cadrer", "en_cours", "cloture")),
                  "kpi": {"cadrage_s": _moyenne([p["cadrage_s"] for p in plans]), "cadrage_n": sum(p["cadrage_s"] is not None for p in plans),
                          "campagne_s": _moyenne([p["campagne_s"] for p in plans]), "campagne_n": sum(p["campagne_s"] is not None for p in plans),
                          "cycle_s": _moyenne([p["cycle_s"] for p in plans]), "cycle_n": sum(p["cycle_s"] is not None for p in plans)},
                  "clotures_par_mois": par_mois(plans, "cloture", ("campagne_s", "cycle_s")),
                  "par_projet": par(plans, "projet", ("cadrage_s", "campagne_s", "cycle_s")), "par_application": par(plans, "application", ("cadrage_s", "campagne_s", "cycle_s")),
                  "lignes": sorted(plans, key=lambda p: p["cree"], reverse=True)},
        "executions": {"compte": compte(execs, ("a_faire", "en_cours", "pause", "stopped", "termine")),
                       "kpi": {**{k: _moyenne([x[k] for x in execs]) for k in ("attente_s", "actif_s", "pause_s", "stopped_s", "totale_s")},
                               **{k.replace("_s", "_n"): sum(x[k] is not None for x in execs) for k in ("attente_s", "actif_s", "pause_s", "stopped_s", "totale_s")},
                               "reprises": (lambda v: round(sum(v) / len(v), 2) if v else None)([x["reprises"] for x in execs if x["reprises"] is not None])},
                       "temps": {k: sum(x[k] or 0 for x in execs) for k in ("attente_s", "actif_s", "pause_s", "stopped_s")},
                       "par_mois": par_mois(execs, "fin", ("actif_s", "totale_s", "interruption_s")),
                       "par_application": par(execs, "application", ("totale_s", "actif_s")), "par_mode": par(execs, "mode", ("totale_s", "actif_s")),
                       "lignes": sorted(execs, key=lambda x: x["cree"], reverse=True)},
        "historique": {"entites": len(entites), "transitions": nb_transitions, "sans_historique": sans,
                       "dernier_import": max((e["importe"] for e in entites), default="")},
        "libelles": LIBELLES}


# seuils de stagnation, en jours (les mêmes que l'onglet « À surveiller » : surveillance.SEUILS les reprend d'ici)
SEUILS_STAGNE = {"a_faire_j": 14, "en_cours_j": 7, "pause_j": 2, "stopped_j": 2, "campagne_sans_execution_j": 30}


def chronologie(jours: int = 90, maintenant: datetime | None = None) -> dict:
    """Les Test Plans suivis et leurs Test Executions DANS LE TEMPS (frise de type Gantt du pilotage) : pour chaque plan,
    son cycle de vie en périodes de statut, et sous lui chacune de ses exécutions, elle aussi en périodes de statut.
    Fenêtre : les `jours` derniers jours (0 = tout). Un ticket sans historique de statut n'a qu'une période, de sa
    création à maintenant s'il est ouvert, signalée « historique non lu » : sa durée par statut n'est pas inventée."""
    from atelier.discovery import carte
    from atelier.execution import centre
    from atelier.intelligence import patrimoine_xray

    maintenant = maintenant or datetime.now(timezone.utc)
    pat = patrimoine_xray.charger() or {}
    slug = carte.app_courante() if carte.app_courante() else ""
    with closing(_base()) as c:
        entites = {r["entity_id"]: dict(r) for r in c.execute("SELECT * FROM entites")}
        trans: dict = {}
        for r in c.execute("SELECT * FROM status_history ORDER BY transition_date, id"):
            trans.setdefault(r["entity_id"], []).append(dict(r))
    debut_fenetre = datetime.fromtimestamp(maintenant.timestamp() - jours * 86400, timezone.utc) if jours else None

    def barre(type_: str, cle: str, cree: str, statut: str) -> dict:
        e = entites.get(cle)
        ts = trans.get(cle, [])
        d = _dt((e or {}).get("cree") or cree)
        actuel = (e or {}).get("statut") or statut
        ps = periodes(type_, d, actuel, ts, maintenant) if d else []
        final = bool(ps) and ps[-1]["classe"] in FINALES
        m = (mesures_plan if type_ == PLAN else mesures_execution)(d, actuel, ts, maintenant) if d else {}
        return {"cle": cle, "statut": actuel, "classe": ps[-1]["classe"] if ps else classe(type_, actuel), "historique": bool(ts), "final": final,
                "mesures": {k: v for k, v in m.items() if k.endswith("_s") or k == "reprises"},
                "depuis_s": ps[-1]["duree_s"] if ps and not final else None,  # temps passé dans le statut actuel (ticket encore ouvert)
                "debut": _iso(ps[0]["debut"]) if ps else "", "fin": _iso(ps[-1]["debut"] if final else maintenant) if ps else "",
                "periodes": [{"statut": p["statut"] or "—", "classe": p["classe"], "debut": _iso(p["debut"]),
                              "fin": _iso(p["debut"] if (p["ouverte"] and p["classe"] in FINALES) else p["fin"]), "duree_s": p["duree_s"], "ouverte": p["ouverte"]} for p in ps]}

    execs_par_plan: dict = {}
    for e in pat.get("executions") or []:
        if slug and (e.get("applications") or []) and slug not in e["applications"]:
            continue
        for p in {x.get("cle") if isinstance(x, dict) else x for x in e.get("plans") or []}:
            execs_par_plan.setdefault(p, {})[e["cle"]] = e
    par_cle = {e["cle"]: e for e in pat.get("executions") or []}
    for cle, p in (pat.get("plans_suivis") or {}).items():
        for k in p.get("executions") or []:
            if k in par_cle:
                execs_par_plan.setdefault(cle, {})[k] = par_cle[k]
    plans_copie = {p["cle"]: p for p in [*((pat.get("plans_xray") or {}).get("plans") or []), *(pat.get("plans_suivis") or {}).values()] if p.get("cle")}
    lignes = []
    for p in centre.plans_suivis():
        cle, pc_ = p["cle"], plans_copie.get(p["cle"], {})
        b = barre(PLAN, cle, pc_.get("cree", ""), pc_.get("statut") or p.get("statut", ""))
        ex = []
        for k, e in sorted(execs_par_plan.get(cle, {}).items(), key=lambda kv: kv[1].get("cree") or ""):
            x = barre(EXECUTION, k, e.get("cree", ""), e.get("statut", ""))
            if not x["debut"]:
                continue
            runs = e.get("runs") or {}
            n = {"reussi": 0, "echec": 0, "autre": 0, "non_execute": 0}
            for r in runs.values():
                n[centre._classe_xray(r.get("statut"))] += 1
            seuil_j = {"a_faire": SEUILS_STAGNE["a_faire_j"], "en_cours": SEUILS_STAGNE["en_cours_j"], "pause": SEUILS_STAGNE["pause_j"], "stopped": SEUILS_STAGNE["stopped_j"]}.get(x["classe"])
            ex.append({**x, "resume": e.get("resume", ""), "responsable": e.get("assigne") or (entites.get(k) or {}).get("assigne", ""),
                       "mode": (entites.get(k) or {}).get("mode", ""), "tests": len(runs), **n,
                       "environnements": [str(v) for v in e.get("environnements") or [] if v], "lu": (entites.get(k) or {}).get("importe", ""),
                       "anomalies": [b["cle"] for b in e.get("bugs") or [] if not b.get("ferme")],
                       "stagne": bool(seuil_j and x["depuis_s"] is not None and x["depuis_s"] >= seuil_j * 86400), "seuil_j": seuil_j})
        if debut_fenetre:  # dans la fenêtre : ce qui était encore en vie après son début
            ex = [x for x in ex if _dt(x["fin"]) >= debut_fenetre]
            if not ex and (not b["debut"] or _dt(b["fin"]) < debut_fenetre):
                continue
        if not b["debut"] and not ex:
            continue
        derniere = max((_dt(x["debut"]) for x in ex), default=None)
        sans_exec_j = (maintenant - derniere).total_seconds() / 86400 if derniere else None
        ep = entites.get(cle) or {}
        lignes.append({**b, "resume": pc_.get("resume") or p.get("resume", ""), "roles": p.get("roles") or [], "executions": ex,
                       # version Jira affectée (fixVersion) : c'est elle qui relie le plan à la livraison
                       "versions": json.loads(ep.get("versions") or "[]") or list(pc_.get("versions") or []),
                       "responsable": ep.get("assigne") or pc_.get("assigne", ""), "lu": ep.get("importe", ""),
                       # campagne en cours sans exécution récente : même règle que l'onglet « À surveiller »
                       "stagne": b["classe"] == "en_cours" and (sans_exec_j is None or sans_exec_j >= SEUILS_STAGNE["campagne_sans_execution_j"]),
                       "sans_execution_j": round(sans_exec_j, 1) if sans_exec_j is not None else None,
                       "compte": {k: sum(1 for x in ex if x["classe"] == k) for k in ("a_faire", "en_cours", "pause", "stopped", "termine")}})
    lignes += _orphelines(pat, slug, execs_par_plan, lignes, barre, entites, debut_fenetre)
    dates = [_dt(x["debut"]) for l in lignes for x in [l, *l["executions"]] if x["debut"]]
    debut = max(min(dates), debut_fenetre) if dates and debut_fenetre else (min(dates) if dates else (debut_fenetre or maintenant))
    lignes.sort(key=lambda l: (l.get("orphelin", False), not l["roles"], l["final"], l["debut"] or "9999"))
    return {"debut": _iso(debut), "fin": _iso(maintenant), "jours": jours, "plans": lignes, "libelles": LIBELLES, "seuils": SEUILS_STAGNE,
            "sans_historique": sum(1 for l in lignes for x in [l, *l["executions"]] if not x["historique"]),
            "executions": sum(len(l["executions"]) for l in lignes)}


def _orphelines(pat: dict, slug: str, execs_par_plan: dict, lignes: list, barre, entites: dict, debut_fenetre) -> list[dict]:
    """Les Test Executions rattachées à AUCUN plan suivi, regroupées par version Jira (fixVersion) : une ligne
    « Sans plan de test » par version, pour qu'elles ne disparaissent pas du pilotage. Chaque groupe propose les plans
    suivis qui portent la même version (le plan est lié à la version Jira) : le rattachement reste une décision du QA,
    à faire dans Xray ; rien n'est modifié ici."""
    rattachees = {k for v in execs_par_plan.values() for k in v}
    groupes: dict = {}
    for e in pat.get("executions") or []:
        if e.get("cle") in rattachees or (slug and (e.get("applications") or []) and slug not in e["applications"]):
            continue
        x = barre(EXECUTION, e["cle"], e.get("cree", ""), e.get("statut", ""))
        if not x["debut"] or (debut_fenetre and _dt(x["fin"]) < debut_fenetre):
            continue
        ent = entites.get(e["cle"]) or {}
        runs = e.get("runs") or {}
        n = {"reussi": 0, "echec": 0, "autre": 0, "non_execute": 0}
        from atelier.execution import centre
        for r in runs.values():
            n[centre._classe_xray(r.get("statut"))] += 1
        versions = json.loads(ent.get("versions") or "[]")
        for v in versions or [""]:
            groupes.setdefault(v, []).append({**x, "resume": e.get("resume", ""), "responsable": e.get("assigne") or ent.get("assigne", ""), "mode": ent.get("mode", ""),
                                              "tests": len(runs), **n, "environnements": [str(v2) for v2 in e.get("environnements") or [] if v2], "lu": ent.get("importe", ""),
                                              "anomalies": [b["cle"] for b in e.get("bugs") or [] if not b.get("ferme")], "stagne": False, "seuil_j": None, "orpheline": True})
    out = []
    for k, (version, ex) in enumerate(sorted(groupes.items(), key=lambda kv: kv[0] or "~")):
        ex.sort(key=lambda x: x["debut"])
        suggeres = [{"cle": l["cle"], "resume": l["resume"]} for l in lignes if version and version in (l.get("versions") or [])]
        out.append({"cle": f"SANS-PLAN-{k + 1}", "orphelin": True, "resume": f"Exécutions sans plan de test{' · ' + version if version else ' ni version Jira'}",
                    "statut": "Sans plan de test", "classe": "autre", "historique": False, "final": False, "stagne": False, "roles": [], "mesures": {}, "depuis_s": None,
                    "versions": [version] if version else [], "responsable": "", "lu": "", "plans_suggeres": suggeres, "periodes": [],
                    "debut": min(x["debut"] for x in ex), "fin": max(x["fin"] for x in ex), "executions": ex, "sans_execution_j": None,
                    "compte": {c: sum(1 for x in ex if x["classe"] == c) for c in ("a_faire", "en_cours", "pause", "stopped", "termine")}})
    return out


def rattacher(plan: str, executions: list[str], xray=None) -> dict:
    """Rattache des Test Executions à un Test Plan DANS XRAY (addTestExecutionsToTestPlan), sur clic de l'utilisateur :
    jamais automatiquement. Vérifie que le plan est bien un Test Plan et chaque clé une Test Execution, puis met à jour
    la copie locale (le Pilotage les montre aussitôt dans le plan). Une clé refusée n'empêche pas les autres."""
    from atelier.integrations.xray import XrayClient
    from atelier.intelligence import patrimoine_xray

    xray = xray or XrayClient()
    plan = str(plan or "").strip().upper()
    info = xray.resolve(plan)
    if info.get("type") != "plan":
        raise ValueError(f"{plan} n'est pas un Test Plan Xray.")
    ids, refusees = {}, []
    for k in dict.fromkeys(str(x).strip().upper() for x in executions or [] if str(x).strip()):
        r = xray.resolve(k)
        (ids.__setitem__(k, r["issueId"]) if r.get("type") == "execution" else refusees.append({"cle": k, "raison": "pas une Test Execution"}))
    if ids:
        xray.add_execs_to_plan(info["issueId"], list(ids.values()))
        data = patrimoine_xray.charger()
        if data:
            for e in data.get("executions") or []:
                if e.get("cle") in ids and plan not in [p.get("cle") if isinstance(p, dict) else p for p in e.get("plans") or []]:
                    e.setdefault("plans", []).append(plan)
            patrimoine_xray.enregistrer(data, data.get("source") or "xray")  # la source de la copie ne change pas
    return {"plan": plan, "rattachees": sorted(ids), "refusees": refusees}


def identifier(cle: str) -> dict:
    """Ce qu'est un ticket pour le pilotage, d'après la copie locale (sans appel réseau) : plan de test, exécution,
    test, exigence ou inconnu. Sert à dire clairement « ce n'est pas un plan de test » quand on en cherche un."""
    from atelier.intelligence import patrimoine_xray

    cle = str(cle or "").strip().upper()
    with closing(_base()) as c:
        e = c.execute("SELECT entity_type, resume FROM entites WHERE entity_id = ?", (cle,)).fetchone()
    if e:
        return {"cle": cle, "type": e["entity_type"], "libelle": "plan de test" if e["entity_type"] == PLAN else "exécution de test", "resume": e["resume"]}
    pat = patrimoine_xray.charger() or {}
    for liste, type_, lib in (("plans", PLAN, "plan de test"), ("executions", EXECUTION, "exécution de test"), ("tests", "TEST", "test")):
        t = next((x for x in pat.get(liste) or [] if str(x.get("cle", "")).upper() == cle), None)
        if t:
            return {"cle": cle, "type": type_, "libelle": lib, "resume": t.get("resume", "")}
    x = next((x for x in pat.get("exigences") or [] if str(x.get("cle", "")).upper() == cle), None)
    if x:
        return {"cle": cle, "type": "EXIGENCE", "libelle": "epic" if x.get("type") == "epic" else "user story", "resume": x.get("resume", "")}
    return {"cle": cle, "type": "INCONNU", "libelle": "", "resume": ""}


def _semaine(jour: str) -> str:
    """Le lundi de la semaine d'un jour « AAAA-MM-JJ » (les semaines se comparent par leur lundi)."""
    from datetime import date, timedelta

    d = date.fromisoformat(jour)
    return (d - timedelta(days=d.weekday())).isoformat()


def debit(filtres: dict | None = None, semaines: int = 12, maintenant: datetime | None = None) -> dict:
    """Débit de la Testing Factory, semaine par semaine (lundi → dimanche) : exécutions créées, démarrées, terminées,
    plans clôturés ; et charge par responsable (à faire, en cours, interrompues, terminées sur la période). Une date de
    démarrage ou de fin ne vient que de l'historique des statuts : sans lui, l'exécution ne compte que dans « créées »."""
    from datetime import timedelta

    maintenant = maintenant or datetime.now(timezone.utc)
    v = vue(filtres, maintenant)
    execs, plans = v["executions"]["lignes"], v["plans"]["lignes"]
    lundi = maintenant.date() - timedelta(days=maintenant.date().weekday())
    cles = [(lundi - timedelta(weeks=k)).isoformat() for k in range(semaines - 1, -1, -1)]
    g = {s: {"semaine": s, "creees": 0, "demarrees": 0, "terminees": 0, "plans_clotures": 0, "actif": []} for s in cles}
    for x in execs:
        for champ, compteur in (("cree", "creees"), ("demarrage", "demarrees"), ("fin", "terminees")):
            if x.get(champ) and _semaine(x[champ]) in g:
                g[_semaine(x[champ])][compteur] += 1
        if x.get("fin") and _semaine(x["fin"]) in g and x["actif_s"] is not None:
            g[_semaine(x["fin"])]["actif"].append(x["actif_s"])
    for p in plans:
        if p.get("cloture") and _semaine(p["cloture"]) in g:
            g[_semaine(p["cloture"])]["plans_clotures"] += 1
    serie = [{**{k: s[k] for k in ("semaine", "creees", "demarrees", "terminees", "plans_clotures")}, "actif_s": _moyenne(s["actif"])} for s in g.values()]
    debut = cles[0]
    par: dict = {}
    for x in execs:
        r = par.setdefault(x["responsable"] or "Non assignée", {"nom": x["responsable"] or "Non assignée", "a_faire": 0, "en_cours": 0, "interrompues": 0, "terminees": 0, "actif": []})
        if x["classe"] == "a_faire":
            r["a_faire"] += 1
        elif x["classe"] == "en_cours":
            r["en_cours"] += 1
        elif x["classe"] in ("pause", "stopped"):
            r["interrompues"] += 1
        if x.get("fin") and x["fin"] >= debut:
            r["terminees"] += 1
            if x["actif_s"] is not None:
                r["actif"].append(x["actif_s"])
    personnes = sorted(({**{k: r[k] for k in ("nom", "a_faire", "en_cours", "interrompues", "terminees")}, "actif_s": _moyenne(r["actif"])} for r in par.values()),
                       key=lambda r: (-(r["en_cours"] + r["interrompues"]), -r["terminees"], -r["a_faire"], r["nom"]))
    pleines = serie[:-1] or serie  # la semaine en cours n'est pas finie : hors des moyennes
    moy = lambda k: round(sum(s[k] for s in pleines) / len(pleines), 1) if pleines else None  # noqa: E731
    mesurees = sum(1 for x in execs if x.get("fin"))
    return {"semaines": serie, "personnes": personnes, "filtres": v["filtres"], "possibles": v["possibles"],
            "kpi": {"terminees_par_semaine": moy("terminees"), "demarrees_par_semaine": moy("demarrees"), "creees_par_semaine": moy("creees"),
                    "terminees_semaine_en_cours": serie[-1]["terminees"], "en_cours": v["executions"]["compte"]["en_cours"],
                    "en_attente": v["executions"]["compte"]["a_faire"], "interrompues": v["executions"]["compte"]["pause"] + v["executions"]["compte"]["stopped"],
                    "solde": sum(s["creees"] for s in pleines) - sum(s["terminees"] for s in pleines), "semaines": len(pleines), "terminees_datees": mesurees},
            "historique": v["historique"]}


# ----------------------------------------------------------------------------------------------- import depuis Jira / Xray
def _a_importer(jours: int) -> list[tuple[str, str, dict]]:
    """[(type, clé, méta locale)] : les plans suivis de l'application et ses Test Executions de la période ; plus tout
    ce qui est déjà historisé et pas encore clos (son statut a pu changer)."""
    from atelier.discovery import carte
    from atelier.execution import centre
    from atelier.intelligence import patrimoine_xray

    slug = carte.app_courante() if carte.app_courante() else ""
    pat = patrimoine_xray.charger() or {}
    limite = _iso(datetime.now(timezone.utc))[:10]
    depuis = datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() - jours * 86400, timezone.utc).isoformat()[:10]
    automatiques = set(centre.runs_par_execution())
    try:
        from atelier.chatbot import campagne

        automatiques |= {(campagne.etat(c["id"]).get("xray") or {}).get("execution") for c in campagne.lister()} - {None, ""}
    except Exception:  # noqa: BLE001 — sans module chatbot : seuls les runs de la file comptent
        pass
    out, vus = [], set()
    for p in centre.plans_suivis():
        out.append((PLAN, p["cle"], {"application": slug}))
        vus.add(p["cle"])
    for e in pat.get("executions") or []:
        if e["cle"] in vus or (slug and (e.get("applications") or []) and slug not in e["applications"]):
            continue
        if depuis <= (e.get("cree") or "")[:10] <= limite:
            out.append((EXECUTION, e["cle"], {"application": slug, "mode": "automatique" if e["cle"] in automatiques else "manuel"}))
            vus.add(e["cle"])
    with closing(_base()) as c:  # déjà suivies et pas closes : à relire
        for r in c.execute("SELECT entity_id, entity_type, statut, application, mode FROM entites"):
            if r["entity_id"] not in vus and classe(r["entity_type"], r["statut"]) not in FINALES:
                out.append((r["entity_type"], r["entity_id"], {"application": r["application"], "mode": r["mode"]}))
    return out


def importer(jira=None, jours: int = 120, plafond: int = 150) -> dict:
    """Lit dans Jira (lecture seule) l'historique des statuts des Test Plans et des Test Executions de l'application —
    l'historique du ticket, avec la date réelle et l'auteur de chaque changement — et le range dans status_history.
    Une entité close et déjà historisée n'est pas relue. `plafond` : entités lues par appel (le reste au suivant)."""
    from atelier.integrations.jira import JiraClient

    jira = jira or JiraClient()
    if not getattr(jira, "enabled", True):
        raise RuntimeError("Jira non configuré (Paramètres › Connexions) : historique des statuts non lu.")
    with closing(_base()) as c:
        deja = {r["entity_id"]: dict(r) for r in c.execute("SELECT entity_id, entity_type, statut, historique FROM entites")}
    cibles = [x for x in _a_importer(jours) if not (x[1] in deja and deja[x[1]]["historique"] and classe(deja[x[1]]["entity_type"], deja[x[1]]["statut"]) in FINALES)]
    r = lire_tickets(cibles[:plafond], jira)
    return {**r, "restantes": max(0, len(cibles) - plafond)}


def lire_tickets(cibles: list[tuple[str, str, dict]], jira=None) -> dict:
    """Lit dans Jira (lecture seule) l'historique des statuts de ces tickets [(type, clé, méta)] et le range."""
    from atelier.integrations.jira import JiraClient

    jira = jira or JiraClient()
    if not getattr(jira, "enabled", True):
        raise RuntimeError("Jira non configuré (Paramètres › Connexions) : historique des statuts non lu.")
    champ_campagne = ""
    try:  # le champ « Type de campagne » des Test Plans, s'il existe sur ce Jira
        champ_campagne = next((x["id"] for x in jira.get("/rest/api/3/field") or [] if "type de campagne" in str(x.get("name", "")).casefold()), "")
    except Exception:  # noqa: BLE001
        pass
    champs = "status,created,assignee,fixVersions,project,issuetype,summary" + (f",{champ_campagne}" if champ_campagne else "")
    lues = transitions = 0
    erreurs = []
    for type_, cle, meta in cibles:
        try:
            d = jira.get(f"/rest/api/3/issue/{cle}?expand=changelog&fields={champs}") or {}
        except Exception as ex:  # noqa: BLE001 — un ticket illisible n'arrête pas les autres
            erreurs.append(f"{cle} : {str(ex)[:120]}")
            continue
        fd = d.get("fields") or {}
        nom_type = str((fd.get("issuetype") or {}).get("name", "")).casefold()
        type_ = PLAN if "plan" in nom_type else EXECUTION if "exec" in nom_type or "exéc" in nom_type else type_
        brut = fd.get(champ_campagne) if champ_campagne else None
        campagne_type = (brut.get("value") if isinstance(brut, dict) else ", ".join(x.get("value", "") for x in brut) if isinstance(brut, list) else brut) or ""
        ts = [{"de": it.get("fromString") or "", "vers": it.get("toString") or "", "date": h.get("created"), "par": (h.get("author") or {}).get("displayName", "")}
              for h in (d.get("changelog") or {}).get("histories") or [] for it in h.get("items") or [] if it.get("field") == "status"]
        transitions += enregistrer(type_, cle, {**meta, "projet": (fd.get("project") or {}).get("key", ""), "resume": fd.get("summary") or "", "cree": fd.get("created"),
                                                "statut": (fd.get("status") or {}).get("name", ""), "assigne": (fd.get("assignee") or {}).get("displayName", ""),
                                                "versions": [v.get("name") for v in fd.get("fixVersions") or [] if v.get("name")], "type_campagne": str(campagne_type)}, ts)
        lues += 1
    return {"entites": lues, "transitions_nouvelles": transitions, "erreurs": erreurs[:10]}


def temps(type_: str, cle: str, maintenant: datetime | None = None) -> dict | None:
    """Le temps passé par UN plan ou UNE exécution dans chacun de ses statuts, d'après son historique : périodes
    successives, total par statut, et ses mesures (cadrage / campagne / cycle, ou attente / actif / pause / Stopped /
    totale). None si le ticket n'a jamais été historisé (rien n'est estimé)."""
    cle = str(cle).upper()
    with closing(_base()) as c:
        e = c.execute("SELECT * FROM entites WHERE entity_id = ?", (cle,)).fetchone()
        ts = [dict(r) for r in c.execute("SELECT * FROM status_history WHERE entity_id = ? ORDER BY transition_date, id", (cle,))]
    if not e:
        return None
    cree = _dt(e["cree"])
    ps = periodes(type_, cree, e["statut"], ts, maintenant)
    par: dict = {}
    for p in ps:  # total par statut : toutes ses périodes, la période en cours comprise (signalée)
        x = par.setdefault(p["statut"] or "—", {"statut": p["statut"] or "—", "classe": p["classe"], "duree_s": 0, "passages": 0, "en_cours": False})
        x["duree_s"] += p["duree_s"]
        x["passages"] += 1
        x["en_cours"] = x["en_cours"] or p["ouverte"]
    m = mesures_plan(cree, e["statut"], ts, maintenant) if type_ == PLAN else mesures_execution(cree, e["statut"], ts, maintenant)
    return {"cle": cle, "historique": bool(ts), "transitions": len(ts), "lu": e["importe"],
            "periodes": [{"statut": p["statut"] or "—", "classe": p["classe"], "debut": _iso(p["debut"]), "fin": "" if p["ouverte"] else _iso(p["fin"]),
                          "duree_s": p["duree_s"], "ouverte": p["ouverte"]} for p in ps],
            "par_statut": list(par.values()),
            "mesures": {k: v for k, v in m.items() if k.endswith("_s") or k == "reprises"}}
