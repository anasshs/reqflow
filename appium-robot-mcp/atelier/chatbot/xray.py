"""Publication d'un run chatbot dans Xray, sans faire grossir le référentiel Xray.

Une INTENTION = un test Xray, créé une seule fois (réglage `xray.tests` de chatbot/config.yaml : intention -> clé).
Un RUN = une Test Execution ; le statut d'un test est le pire verdict de ses formulations. Les formulations ne
deviennent rien de permanent dans Xray : elles sont listées dans le commentaire du résultat et dans un classeur Excel
joint. Les captures d'écran des formulations en échec (non validées, bloquées) sont jointes au résultat, toutes.
La Test Execution passe « en exécution » à l'ouverture de la publication puis « terminé » à la fin (transitions Jira,
réglage `xray.transitions`), et le rapport PDF du run lui est joint — si Jira est branché, sinon c'est dit.

Rien ne part sans décision du QA : `apercu` ne fait aucun appel réseau, `publier` écrit (et ne crée les tests manquants
que si on le lui demande). Une publication relancée met à jour la même Test Execution (reprise sans doublon)."""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from atelier.chatbot import campagne, classeur, jugement, referentiel

DEFAUT = {"dossier": "/Chatbot", "tests": {}, "plan": "",  # plan : Test Plan auquel chaque Test Execution publiée est rattachée
          "statuts": {"PASS": "PASSED", "FAIL": "FAILED", "BLOCKED": "FAILED", "NEEDS_REVIEW": "EXECUTING"},
          # transitions Jira de la Test Execution : nom de la transition ou du statut cible (vide : on n'y touche pas)
          "transitions": {"debut": "En exécution", "fin": "Terminé"}}
ECHECS = ("FAIL", "BLOCKED")  # verdicts dont la capture d'écran est jointe comme preuve
FORMAT = "xlsx+captures"      # ce qui est joint à un résultat ; changé, tout est rejoint (et l'ancien retiré)
LIBELLES = {"PASS": "VALIDÉ", "FAIL": "NON VALIDÉ", "NEEDS_REVIEW": "À QUALIFIER", "BLOCKED": "BLOQUÉ"}
ORDRE = ("FAIL", "BLOCKED", "NEEDS_REVIEW", "PASS")
COMMENTAIRE_MAX = 6000  # au-delà, la suite est dans le classeur joint


def reglages(cfg: dict | None = None) -> dict:
    x = (cfg or referentiel.configuration()).get("xray") or {}
    return {"dossier": str(x.get("dossier") or DEFAUT["dossier"]), "plan": str(x.get("plan") or "").strip().upper(), "tests": {str(k): str(v).upper() for k, v in (x.get("tests") or {}).items() if v},
            "statuts": {**DEFAUT["statuts"], **{k: str(v) for k, v in (x.get("statuts") or {}).items() if k in DEFAUT["statuts"] and v}},
            "transitions": {**DEFAUT["transitions"], **{k: str(v or "") for k, v in (x.get("transitions") or {}).items() if k in DEFAUT["transitions"]}}}


def _enregistrer(**champs) -> dict:
    referentiel.enregistrer_configuration({"xray": {**reglages(), **champs}})
    return reglages()


def lier(intent: str, cle: str) -> dict:
    """Rattache une intention à un test Xray existant (clé vide : détache). Aucun appel à Xray."""
    tests = dict(reglages()["tests"])
    cle = str(cle or "").strip().upper()
    if cle:
        tests[str(intent)] = cle
    else:
        tests.pop(str(intent), None)
    return _enregistrer(tests=tests)


def regler_plan(cle: str = "", creer: str = "", xray=None) -> dict:
    """Le Test Plan des exécutions du chatbot. cle : un plan existant (vérifié dans Xray) ; creer : nom d'un plan à créer,
    avec les tests des intentions déjà connus ; les deux vides : plus de plan (les exécutions déjà rattachées le restent).
    Les prochaines publications rattachent leur Test Execution à ce plan."""
    from atelier.integrations.xray import XrayClient

    cle, creer = str(cle or "").strip().upper(), " ".join(str(creer or "").split())
    if not cle and not creer:
        return _enregistrer(plan="")
    xray = xray or XrayClient()
    if creer:
        ids = xray.test_ids(sorted(set(reglages()["tests"].values())))
        _, cle = xray.create_plan(_projet(), creer[:250], sorted(ids.values()))
    else:
        info = xray.resolve(cle)
        if info.get("type") != "plan":
            raise ValueError(f"{cle} n'est pas un Test Plan Xray (type : {info.get('type')}).")
    return _enregistrer(plan=cle)


def rattacher(cid: str, xray=None) -> dict:
    """Rattache au plan réglé la Test Execution déjà publiée d'une campagne (sans rien republier)."""
    from atelier.integrations.xray import XrayClient

    e, plan = campagne.etat(cid), reglages()["plan"]
    deja = e.get("xray") or {}
    if not plan or not deja.get("execution_id"):
        raise ValueError("Aucun plan réglé." if not plan else "Cette campagne n'a pas encore de Test Execution dans Xray.")
    xray = xray or XrayClient()
    _au_plan(xray, plan, deja["execution_id"], sorted(xray.test_ids(sorted(set(reglages()["tests"].values()))).values()))
    _noter(cid, plan=plan)
    return {"execution": deja["execution"], "plan": plan}


def _au_plan(xray, plan: str, exec_id: str, test_ids: list[str]) -> None:
    info = xray.resolve(plan)
    if info.get("type") != "plan":
        raise ValueError(f"{plan} n'est pas un Test Plan Xray.")
    if test_ids:
        xray.add_tests_to_plan(info["issueId"], test_ids)  # un test créé depuis (nouvelle intention) entre au plan
    xray.add_execs_to_plan(info["issueId"], [exec_id])


def _projet() -> str:
    from atelier.domain import projets

    p = projets.cle_xray()
    if not p:
        raise ValueError("Projet Xray inconnu pour cette application (Paramètres › Projets).")
    return p


def _lignes(cid: str) -> tuple[dict, dict]:
    """(état de la campagne, {intention: lignes qualifiées}) ; refuse une campagne non qualifiée."""
    e = campagne.etat(cid)
    q = e.get("qualification")
    if not q:
        raise ValueError("Campagne pas encore qualifiée : rien à publier.")
    par: dict = {}
    for l in q["lignes"]:
        par.setdefault(l["intent"], []).append(l)
    return e, par


def _statut(lignes: list[dict]) -> str:
    vus = {l["statut"] for l in lignes}
    return next(s for s in ORDRE if s in vus)


def _commentaire(e: dict, intent: str, lignes: list[dict]) -> str:
    n = {s: sum(l["statut"] == s for l in lignes) for s in ORDRE}
    tete = [f"Chatbot · {intent} — run {e['id']} qualifié le {str(e['qualification']['date'])[:16].replace('T', ' à ')}",
            f"{len(lignes)} formulation(s) : {n['PASS']} validée(s), {n['FAIL']} non validée(s), {n['NEEDS_REVIEW']} à qualifier, {n['BLOCKED']} bloquée(s).",
            "Détail complet : classeur Excel joint à ce résultat" + (f", avec {n['FAIL'] + n['BLOCKED']} capture(s) d'écran des échecs." if n["FAIL"] + n["BLOCKED"] else "."), ""]
    corps = []
    for s in ORDRE[:3]:
        for l in (x for x in lignes if x["statut"] == s):
            rep = " ".join(l.get("textes") or [])[:220] or "(aucun texte)"
            corps += [f"{LIBELLES[s]} — « {l['user_input']} »", f"  Réponse : {rep}" + (f" [widget : {l['widget']}]" if l.get("widget") else "")]
            corps += [f"  Raison : {_court(r)[:260]}" for r in (l.get("raisons") or [])[:2]]
    valides = [l["user_input"] for l in lignes if l["statut"] == "PASS"]
    if valides:
        corps += ["", f"VALIDÉ ({len(valides)}) : " + " ; ".join(f"« {v} »" for v in valides)]
    texte = "\n".join(tete + corps)
    return texte if len(texte) <= COMMENTAIRE_MAX else texte[:COMMENTAIRE_MAX].rsplit("\n", 1)[0] + "\n… (suite dans le classeur joint)"


def _court(raison: str) -> str:
    """La raison sans le critère de pertinence recopié en entier (il est le même pour toutes les formulations sans attendu)."""
    return raison.replace(f"critère non satisfait selon l'agent : {jugement.PERTINENCE}", "réponse jugée non pertinente par l'agent")


def _classeur(lignes: list[dict], chemin: Path) -> Path:
    """Le détail des formulations de l'intention, en Excel."""
    return classeur.ecrire(chemin, ["Cas", "Formulation", "Verdict", "Widget affiché", "Réponse du chatbot", "Raisons", "Widget attendu", "Résultat attendu", "Capture"],
                           [[l["cas"], l["user_input"], LIBELLES[l["statut"]], l.get("widget", ""), " ".join(l.get("textes") or []), " | ".join(l.get("raisons") or []),
                             l.get("expected_widget", ""), "" if l.get("sans_attendu") else l.get("expected_result", ""),
                             Path(l["capture"]).name if l["statut"] in ECHECS and l.get("capture") else ""] for l in lignes],
                           feuille="Formulations", largeurs=[9, 42, 14, 22, 70, 70, 20, 40, 14])


def _captures(cid: str, lignes: list[dict]) -> list[str]:
    """Les captures d'écran des formulations en échec de l'intention (toutes : les preuves se cumulent)."""
    d = campagne.dossier(cid).resolve()
    out = []
    for l in lignes:
        f = d / str(l.get("capture") or "")
        if l["statut"] in ECHECS and l.get("capture") and f.is_file() and d in f.resolve().parents:
            out.append(str(f))
    return out


def _iso(texte: str) -> str | None:
    try:
        return datetime.strptime(str(texte)[:19], "%Y-%m-%dT%H:%M:%S").astimezone().isoformat(timespec="seconds")
    except ValueError:
        return None


def apercu(cid: str) -> dict:
    """Ce que la publication ferait, sans aucun appel à Xray : tests à créer, Test Execution, statut par intention."""
    e, par = _lignes(cid)
    r = reglages()
    lignes = [{"intent": i, "test": r["tests"].get(i, ""), "statut": _statut(l), "statut_xray": r["statuts"][_statut(l)], "formulations": len(l),
               "compte": {s: sum(x["statut"] == s for x in l) for s in ORDRE}} for i, l in sorted(par.items())]
    deja = e.get("xray") or {}
    if deja.get("run", e.get("run")) != e.get("run"):  # campagne rejouée depuis : la publication créera une nouvelle Test Execution
        deja = {}
    return {"campagne": cid, "projet": _projet(), "dossier": r["dossier"], "lignes": lignes, "a_creer": [x["intent"] for x in lignes if not x["test"]],
            "execution": deja.get("execution", ""), "publie": deja.get("publie", ""),
            "resume_execution": f"Chatbot · {e['nom'][:150]} · {e['id']}", "statuts": r["statuts"], "transitions": r["transitions"], "plan": r["plan"],
            "captures": sum(len(_captures(cid, l)) for l in par.values())}


def publier(cid: str, creer_tests: bool = False, xray=None, jira=None) -> dict:
    """Écrit le run dans Xray. creer_tests : crée (une fois) le test des intentions qui n'en ont pas ; sinon la
    publication est refusée tant qu'il en manque. Chaque étape est mémorisée dès qu'elle est faite : une publication
    interrompue se reprend sans créer de doublon."""
    from atelier.integrations.xray import XrayClient

    e, par = _lignes(cid)
    projet, r = _projet(), reglages()
    manquants = sorted(i for i in par if i not in r["tests"])
    if manquants and not creer_tests:
        raise ValueError(f"{len(manquants)} intention(s) sans test Xray : " + ", ".join(manquants[:8]) + ". Les créer, ou les rattacher à un test existant.")
    xray = xray or XrayClient()
    jira = jira or _jira()
    crees, avertissements = [], []
    for i in manquants:
        t = xray.creer_test_manuel(projet, f"Chatbot · {i}"[:250], [
            {"action": f"Envoyer au chatbot chaque formulation de l'intention « {i} » (référentiel de l'atelier, module Chatbot).",
             "donnees": "Formulations : gérées dans l'atelier, pas dans Xray.",
             "resultat": "Chaque réponse traite la demande : widget ou texte attendu quand il est défini, sinon pertinence de la réponse."}])
        r = lier(i, t["cle"])  # mémorisé tout de suite : pas de second test pour la même intention
        crees.append({"intent": i, "test": t["cle"]})
        try:
            try:
                xray.ranger_test(projet, t["issueId"], r["dossier"])
            except Exception:  # noqa: BLE001 — test tout juste créé, pas encore indexé par Xray : second essai
                time.sleep(3)
                xray.ranger_test(projet, t["issueId"], r["dossier"])
        except Exception as ex:  # noqa: BLE001 — test créé mais pas rangé : dit, sans bloquer la publication
            avertissements.append(f"{t['cle']} laissé à la racine du référentiel Xray ({str(ex)[:120]})")
    cles = {i: r["tests"][i] for i in par}
    ids = xray.test_ids(sorted(set(cles.values())))
    absents = sorted(k for k in set(cles.values()) if k not in ids)
    if absents:
        raise ValueError("Test(s) introuvable(s) dans Xray : " + ", ".join(absents) + " (réglage xray.tests de chatbot/config.yaml).")
    deja = e.get("xray") or {}
    if deja.get("execution_id") and deja.get("run", e.get("run")) != e.get("run"):
        # la campagne a été REJOUÉE depuis la dernière publication : nouvelle exécution = nouvelle Test Execution
        c = campagne._lire(cid, "campagne.json", {})
        c["xray_precedentes"] = [*(c.get("xray_precedentes") or []), deja.get("execution")]
        c.pop("xray", None)
        campagne._ecrire(cid, "campagne.json", c)
        e, deja = {**e, "xray": {}}, {}
    if deja.get("execution_id"):
        exec_id, exec_cle = deja["execution_id"], deja["execution"]
        xray.add_tests_to_exec(exec_id, sorted(ids.values()))
    else:
        exec_id, exec_cle = xray.create_execution(projet, f"Chatbot · {e['nom'][:150]} · {e['id']}", sorted(ids.values()), [])
        _noter(cid, execution=exec_cle, execution_id=exec_id, run=e.get("run", ""))
    if r["plan"] and (e.get("xray") or {}).get("plan") != r["plan"]:  # rattachée une fois au plan réglé
        try:
            _au_plan(xray, r["plan"], exec_id, sorted(ids.values()))
            _noter(cid, plan=r["plan"])
        except Exception as ex:  # noqa: BLE001 — plan injoignable : dit, la publication continue
            avertissements.append(f"{exec_cle} non rattachée au plan {r['plan']} ({str(ex)[:120]})")
    _transition(jira, exec_cle, r["transitions"]["debut"], avertissements)
    runs = xray.test_runs(exec_id, sorted(ids.values()))
    try:
        lus = xray.statuts(xray.id_projet(projet))
        connus, finaux = {s["name"] for s in lus}, {s["name"] for s in lus if s.get("final", True)}
    except Exception:  # noqa: BLE001 — statuts illisibles : ceux du réglage sont envoyés tels quels
        connus, finaux = set(), {"PASSED", "FAILED"}
    date_q, jointes = str(e["qualification"]["date"]), dict((e.get("xray") or {}).get("preuves") or {})
    res = campagne.resultats(cid)
    d = campagne.dossier(cid) / "xray"
    d.mkdir(exist_ok=True)
    publies, erreurs = [], []
    for i, lignes in sorted(par.items()):
        run = runs.get(ids[cles[i]])
        if not run:
            erreurs.append({"intent": i, "erreur": f"pas de résultat pour {cles[i]} dans {exec_cle}"})
            continue
        s = _statut(lignes)
        nom = r["statuts"][s]
        if connus and nom not in connus:
            nom = DEFAUT["statuts"][s]
        dates = sorted(x for x in (_iso((res.get(l["cas"]) or {}).get("date", "")) for l in lignes) if x)
        try:
            xray.set_status(run, nom)
            # Xray refuse une date de fin sur un statut non final (« à qualifier » -> EXECUTING)
            xray.update_run(run, started=dates[0] if dates else None, finished=dates[-1] if dates and nom in finaux else None,
                            comment=_commentaire(e, i, lignes))
            base = f"{e['id']}-{''.join(c if c.isalnum() else '_' for c in i)[:60]}"
            avant = jointes.get(i)
            avant = avant if isinstance(avant, dict) else {"date": avant, "format": "csv", "fichiers": [base + ".csv"] if avant else []}
            if (avant.get("date"), avant.get("format")) != (date_q, FORMAT):  # joint une fois par qualification, même si on republie
                if avant.get("fichiers"):
                    try:
                        xray.remove_evidence(run, avant["fichiers"])  # les preuves de la publication précédente, remplacées
                    except Exception as ex:  # noqa: BLE001
                        avertissements.append(f"{cles[i]} : anciennes preuves non retirées ({str(ex)[:100]})")
                fichiers = [str(_classeur(lignes, d / (base + ".xlsx")))] + _captures(cid, lignes)
                for k in range(0, len(fichiers), 4):  # par petits lots : une capture pèse plusieurs centaines de Ko
                    xray.add_evidence(run, fichiers[k:k + 4])
                jointes[i] = {"date": date_q, "format": FORMAT, "fichiers": [Path(f).name for f in fichiers]}
                _noter(cid, preuves=jointes)
            publies.append({"intent": i, "test": cles[i], "statut": s, "statut_xray": nom, "captures": [x for x in jointes[i]["fichiers"] if x.endswith(".png")]})
        except Exception as ex:  # noqa: BLE001 — une intention en erreur n'empêche pas les autres
            erreurs.append({"intent": i, "erreur": str(ex)[:300]})
    if jira and (e.get("xray") or {}).get("pdf") != date_q:  # le rapport du run, joint une fois par qualification
        try:
            from atelier.chatbot import rapport

            f = d / f"chatbot-{e['id']}.pdf"
            f.write_bytes(rapport.pdf(cid))
            jira.joindre(exec_cle, str(f))
            _noter(cid, pdf=date_q)
        except Exception as ex:  # noqa: BLE001 — rapport non joint : dit, la publication reste valable
            avertissements.append(f"rapport PDF non joint à {exec_cle} ({str(ex)[:120]})")
    if erreurs:
        avertissements.append(f"{exec_cle} laissée en exécution : {len(erreurs)} résultat(s) en erreur.")
    else:
        _transition(jira, exec_cle, r["transitions"]["fin"], avertissements)
    _noter(cid, publie=time.strftime("%Y-%m-%dT%H:%M:%S"))
    return {"execution": exec_cle, "plan": (campagne.etat(cid).get("xray") or {}).get("plan", ""), "tests_crees": crees, "publies": publies,
            "erreurs": erreurs, "avertissements": avertissements,
            "captures": sum(len(p["captures"]) for p in publies)}


def _jira():
    """Client Jira si le poste en a un de réglé, sinon None (la publication se fait alors sans transition ni PDF)."""
    try:
        from atelier.integrations.jira import JiraClient

        j = JiraClient()
        return j if j.enabled else None
    except Exception:  # noqa: BLE001 — Jira non réglé
        return None


def _transition(jira, cle: str, cible: str, avertissements: list) -> None:
    """Passe le ticket dans l'état voulu s'il n'y est pas déjà ; un refus du workflow est dit, sans bloquer."""
    if not cible:
        return
    if not jira:
        avertissements.append(f"{cle} : statut « {cible} » non posé, Jira n'est pas branché sur ce poste.")
        return
    try:
        possibles = jira.transitions(cle)
        if any(cible.casefold() in (str(t.get("transition", "")).casefold(), str(t.get("statut_cible", "")).casefold()) for t in possibles):
            jira.transition(cle, cible)
            try:  # changement de statut fait par l'atelier : historisé pour les durées des campagnes (dashboard)
                from atelier.intelligence import performance_campagnes

                performance_campagnes.noter_qaflow(performance_campagnes.EXECUTION, cle, cible, "atelier (run chatbot)")
            except Exception:  # noqa: BLE001 — l'historisation ne bloque jamais la publication
                pass
        # sinon : déjà dans cet état, ou le workflow ne le propose pas d'ici — rien à faire
    except Exception as ex:  # noqa: BLE001
        avertissements.append(f"{cle} : statut « {cible} » non posé ({str(ex)[:120]})")


def _noter(cid: str, **champs) -> None:
    c = campagne._lire(cid, "campagne.json", {})
    c["xray"] = {**(c.get("xray") or {}), **champs}
    campagne._ecrire(cid, "campagne.json", c)
