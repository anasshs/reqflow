"""Vues de lecture de QAFlow (docs/REFONTE_UI_QAFLOW.md) : parcours avec leur statut métier et ce qui leur manque.

Rien n'est écrit ici : ce module assemble des lectures existantes (parcours utilisateur, scénarios BDD, cycle des tests
automatisés, implémentations par technologie) et les traduit dans le vocabulaire de QAFlow.

Statuts métier, quatre et pas plus (décision de l'utilisateur du 2026-11-25) : À faire, En cours, À valider, Validé.
Un blocage n'est pas un statut : c'est une alerte portée par l'objet, avec sa raison.
Un test automatisé porte trois notions distinctes : généré (script écrit), exécuté (run réel postérieur à la dernière
modification), validé par la QA (suite validée). Une génération n'est jamais présentée comme validée.
"""
from __future__ import annotations

import json

import re

A_FAIRE, EN_COURS, A_VALIDER, VALIDE = "À faire", "En cours", "À valider", "Validé"
STATUTS = (A_FAIRE, EN_COURS, A_VALIDER, VALIDE)


def _reperes(p: dict, sessions: list | None = None) -> dict:
    """Ce qui relie un parcours à ses scénarios BDD (identifiant, nœud, nom, sessions de Discovery)."""
    from atelier.discovery import parcours_utilisateur

    if sessions is None:
        try:
            sessions = parcours_utilisateur._lire(p["id"]).get("sessions", [])
        except (KeyError, ValueError):
            sessions = []
    return {"id": p.get("id"), "noeud": p.get("noeud"), "nom": p.get("nom"),
            "sessions_ids": [x if isinstance(x, str) else x.get("id") for x in sessions]}


def notions(cycle: dict | None) -> dict:
    """Les trois notions d'un test automatisé, chacune prouvée séparément."""
    c = cycle or {}
    return {"genere": bool(c.get("script")), "execute": bool(c.get("verifie")), "valide_qa": c.get("etat") == "Validé"}


def _scenarios(reperes: dict, tous: list[dict], cycles: dict) -> list[dict]:
    from atelier.generation import maintenance

    out = []
    for b in tous:
        if not maintenance.du_parcours(b, reperes):
            continue
        c = cycles.get(b["cle"])
        tests = (c or {}).get("detail", [])
        statuts = [t["statut"] for t in tests]
        dernier = "FAIL" if "FAIL" in statuts else "PASS" if statuts and all(x == "PASS" for x in statuts) else ""
        out.append({"cle": b["cle"], "titre": b.get("titre", ""), "scenarios": b.get("scenarios", 0), "origine": b.get("origine", ""),
                    "statut": VALIDE if b.get("statut") == "validé" else A_VALIDER,
                    "notions": notions(c), "suites": (c or {}).get("suites", []), "automatise": bool(tests),
                    "tests": tests, "dernier": dernier, "jdd": b.get("jdd", ""),
                    "suivante": maintenance.etape_bdd(b, c)["libelle"]})
    return out


def scenario(cle: str, parcours: str = "") -> dict:
    """Le scénario BDD tel qu'il est écrit (Gherkin) et le jeu de données qu'il utilise, pour le lire sans quitter
    QAFlow. Lecture seule ; aucune valeur sensible n'est renvoyée (mot de passe, identifiant, code : masqués)."""
    from atelier.discovery import donnees
    from atelier.execution import jdd as jdd_moteur
    from atelier.generation import bdd

    m = bdd.charger(cle)
    if not m:
        raise KeyError(f"Scénario BDD {cle} introuvable.")
    feat, _meta = bdd._fichiers(cle)
    texte = feat.read_text("utf-8") if feat.exists() else bdd.serialiser(m)
    noms = list(dict.fromkeys([m.get("jdd") or ""] + [j for s in m.get("scenarios") or [] for j in bdd.jeux_des_exemples(s)]))
    noms = [n for n in noms if n]
    try:  # jeux Robot cités dans les étapes (« Le Compte De Connexion Est ${COMPTE_VALIDE} ») : ce sont aussi ses données
        robot = {j["jeu"] for j in jdd_moteur.jeux_robot()}
        noms += [n for n in dict.fromkeys(re.findall(r"[$&]\{([A-Za-z][A-Za-z0-9_]*)\}", texte)) if n in robot and n not in noms]
    except Exception:  # noqa: BLE001 — dépôt Robot illisible
        pass
    env = donnees._env_du_parcours(parcours or m.get("parcours") or "")
    try:
        autres_env = [e for e in jdd_moteur.environnements() if e != env]
    except Exception:  # noqa: BLE001 — dossier data/jdd absent
        autres_env = []
    jeux, env_trouve = [], ""
    for n in noms:
        champs, source = [], ""
        try:
            try:
                brut = (jdd_moteur.lire(env, n) or {}).get("donnees") or {}
                source = f"data/jdd/{env}.yaml"
            except (FileNotFoundError, KeyError):
                # le jeu du parcours est écrit dans l'environnement de la session (ex. android_plateform) : le retrouver
                # là plutôt que de le dire introuvable parce que la fenêtre a été ouverte sans parcours (MBT, tests…)
                def contient(e):
                    try:
                        return n in (jdd_moteur._load(e) or {})
                    except Exception:  # noqa: BLE001 — fichier illisible : on passe au suivant
                        return False
                e2 = next((e for e in autres_env if contient(e)), "")
                if not e2:
                    raise
                brut = (jdd_moteur.lire(e2, n) or {}).get("donnees") or {}
                source = f"data/jdd/{e2}.yaml"
                env_trouve = env_trouve or e2
            champs = [{"champ": k, "valeur": donnees.MASQUE if donnees.SECRET.search(k.upper()) or jdd_moteur.CHAMP_SENSIBLE.search(k) or jdd_moteur.SECRET_RE.search(str(v))
                       else v} for k, v in brut.items()]
        except (FileNotFoundError, KeyError):
            r = next((j for j in jdd_moteur.jeux_robot() if j["jeu"] in (n, f"JDD_{n}")), None)
            if r:
                source = r["fichier"]
                champs = [{"champ": c["champ"], "valeur": donnees.MASQUE if c["secret"] else c["valeur"] if c["valeur"] is not None
                           else c["reference"]} for c in r["champs"]]
        jeux.append({"jeu": n, "source": source, "champs": champs, "trouve": bool(source)})
    mots = {"given": "Étant donné", "when": "Quand", "then": "Alors", "and": "Et", "but": "Mais"}
    scenarios = [{"nom": s.get("nom", ""), "etapes": [{"mot": mots.get(e.get("type"), e.get("type", "")), "texte": e.get("texte", ""),
                                                       "a_confirmer": bool(e.get("a_confirmer"))} for e in s.get("etapes") or []]}
                 for s in m.get("scenarios") or []]
    points = (m.get("mbt") or {}).get("a_confirmer") or []
    try:  # une question déjà tranchée dans le modèle (validée ou rejetée) n'est plus posée
        from atelier.domain import comportement as cm

        mod = cm.charger((m.get("mbt") or {}).get("model_id", "")) or {}
        points = [q for q in points if ((mod.get(q.get("collection")) or {}).get(q.get("id")) or {}).get("validation") not in ("validé", "rejeté")]
    except Exception:  # noqa: BLE001 — modèle illisible : les questions restent
        pass
    return {"cle": cle, "titre": m.get("titre", ""), "gherkin": texte, "jeux": jeux, "env": env_trouve or env, "scenarios": scenarios,
            "source": m.get("source", ""), "statut": m.get("statut", ""), "a_confirmer": points[:30],
            "modele": (m.get("mbt") or {}).get("model_id", "")}


def statut_parcours(statut_atelier: str, sessions: int, scenarios: list[dict]) -> str:
    """Statut atelier du parcours (Brouillon, Prêt, En cours, Exploré, Validé) traduit en statut QAFlow."""
    if statut_atelier == "Validé":
        return VALIDE
    if statut_atelier == "Exploré":
        return A_VALIDER
    if statut_atelier == "En cours" or sessions or scenarios:
        return EN_COURS
    return A_FAIRE


def _alertes(d: dict, scenarios: list[dict]) -> list[str]:
    """Ce qui manque réellement au parcours (pas une liste figée) : chaque alerte dit quoi faire."""
    c = d.get("controles") or {}
    out = list(c.get("bloquants") or [])
    if not d.get("sessions"):
        out.append("Aucune session déroulée : démarrer une session assistée pour capturer écrans et actions.")
    elif not scenarios:
        out.append("Aucun scénario BDD : les générer depuis la dernière session.")
    out += list(c.get("avertissements") or [])
    n = d.get("ecrans_a_valider") or 0
    if n:
        out.append(f"{n} écran(s) proposé(s) à valider.")
    a_valider = sum(1 for s in scenarios if s["statut"] == A_VALIDER)
    if a_valider:
        out.append(f"{a_valider} scénario(s) BDD à relire et valider.")
    non_executes = sum(1 for s in scenarios if s["notions"]["genere"] and not s["notions"]["execute"])
    if non_executes:
        out.append(f"{non_executes} test(s) généré(s) jamais exécutés en run réel.")
    don = d.get("donnees") or {}
    if don.get("bloquees"):
        out.append(f"{len(don['bloquees'])} donnée(s) du profil sans valeur.")
    return out


def _contexte():
    from atelier.generation import bdd, maintenance

    tous = bdd.lister()
    try:
        cycles = maintenance.cycle_bdd() if tous else {}
    except Exception:  # noqa: BLE001 — dépôt illisible : parcours servis sans l'avancement des tests
        cycles = {}
    return tous, cycles


def parcours(*a, **k):
    """Voir _parcours : calculé dans une portée (lectures coûteuses faites une seule fois)."""
    from atelier.domain import memo

    with memo.portee():
        return _parcours(*a, **k)


def _parcours() -> list[dict]:
    """Une ligne par parcours de l'application active : statut QAFlow, chiffres réels, alertes."""
    from atelier.discovery import parcours_utilisateur

    tous, cycles = _contexte()
    out = []
    for p in parcours_utilisateur.lister():
        sc = _scenarios(_reperes(p), tous, cycles)
        out.append({"id": p["id"], "nom": p["nom"], "objectif": p.get("objectif", ""), "plateforme": p.get("plateforme", ""),
                    "environnement": p.get("environnement", ""), "modifie": p.get("modifie", ""),
                    "statut": statut_parcours(p["statut"], p.get("sessions", 0), sc), "statut_atelier": p["statut"],
                    "ecrans": p.get("ecrans", 0), "sessions": p.get("sessions", 0), "exigences": p.get("exigences", []),
                    "bdd": {"total": len(sc), "valides": sum(1 for s in sc if s["statut"] == VALIDE)},
                    "a_automatiser": [s["cle"] for s in sc if not s["automatise"]],  # pour proposer « Automatiser » d'un clic
                    "tests": {"total": len(sc), "automatises": sum(1 for s in sc if s["automatise"]),
                              "en_echec": sum(1 for s in sc if s["dernier"] == "FAIL"),
                              "generes": sum(1 for s in sc if s["notions"]["genere"]),
                              "executes": sum(1 for s in sc if s["notions"]["execute"]),
                              "valides_qa": sum(1 for s in sc if s["notions"]["valide_qa"])}})
    return out


def parcours_detail(*a, **k):
    """Voir _parcours_detail : calculé dans une portée (lectures coûteuses faites une seule fois)."""
    from atelier.domain import memo

    with memo.portee():
        return _parcours_detail(*a, **k)


def _parcours_detail(pid: str) -> dict:
    """Espace de travail d'un parcours : cadrage, écrans, scénarios et leurs tests, données, sessions, historique."""
    from atelier.discovery import parcours_utilisateur
    from atelier.generation import perimetre

    d = parcours_utilisateur.obtenir(pid)
    tous, cycles = _contexte()
    sc = _scenarios(_reperes(d, [s["id"] for s in d.get("sessions", [])]), tous, cycles)
    try:
        par_bdd = {v: k for k, v in perimetre._bdd_par_cle_xray().items()}
        impl = perimetre._implementations()
    except Exception:  # noqa: BLE001 — dépôt ou projet Kotlin illisible : pas d'implémentation connue
        par_bdd, impl = {}, {}
    for s in sc:
        s["cle_xray"] = par_bdd.get(s["cle"], "")
        s["technologies"] = sorted(impl.get(s["cle_xray"] or s["cle"], {}))
    sc_jdd = jeux_de_donnees(pid, d, sc)
    return {**{k: d.get(k) for k in ("id", "nom", "objectif", "point_depart", "point_depart_ecran", "acces_depart", "pilotes",
                                     "resultat_attendu", "plateforme", "environnement", "controles",
                                     "pilote", "profil_donnees", "auteur", "cree", "modifie", "noeud", "session_active",
                                     "point_arrivee_ecran", "actions_autorisees", "liste_rouge_sur_le_chemin",
                                     "deconnexion_autorisee", "sans_restriction", "departs", "points_entree")},
            "dernier_deroule": parcours_utilisateur.dernier_deroule(pid),
            "statut": statut_parcours(d["statut"], len(d.get("sessions", [])), sc), "statut_atelier": d["statut"],
            "exigences": d.get("exigences", []), "ecrans": d.get("ecrans", []), "sessions": d.get("sessions", []),
            "donnees": d.get("donnees"), "scenarios": sc, "alertes": _alertes(d, sc) + sc_jdd["alertes"],
            "jdd": sc_jdd, "historique": d.get("historique", [])[:30]}


# --------------------------------------------------------------------------- jeux de données d'un parcours
def jeux_de_donnees(*a, **k):
    """Voir _jeux_de_donnees : calculé dans une portée (lectures coûteuses faites une seule fois)."""
    from atelier.domain import memo

    with memo.portee():
        return _jeux_de_donnees(*a, **k)


def _jeux_de_donnees(pid: str, d: dict | None = None, scenarios: list[dict] | None = None) -> dict:
    """Données du parcours, sous trois angles, chacun avec un statut QAFlow :
    - jeux des scénarios (&{JDD_<NOM>}, data/jdd/<env>.yaml) : Validé s'il existe dans l'environnement, À faire sinon,
      ou si une étape consomme une donnée sans jeu ;
    - données proposées par l'agent pendant les sessions : À valider (confirmées par l'automaticien) ;
    - profil de données de la Discovery : variables prêtes et sans valeur.
    Aucune valeur secrète n'est renvoyée."""
    from atelier.discovery import donnees, parcours_utilisateur
    from atelier.execution import donnees_tests, jdd

    d = d or parcours_utilisateur.obtenir(pid)
    env = donnees._env_du_parcours(pid) if d.get("environnement") else donnees_tests._env()  # « site public » -> site_public
    try:
        connus = {j["jeu"]: j for j in jdd.lister(env)}
        variantes = jdd.variantes(env)
    except Exception:  # noqa: BLE001 — fichier absent ou illisible : chaque jeu apparaît « à faire »
        connus, variantes = {}, {}
    if scenarios is None:
        scenarios = _scenarios(_reperes(d, [x["id"] for x in d.get("sessions", [])]), *_contexte())
    jeux, sans_jeu = {}, []
    from atelier.generation import bdd

    for s in scenarios:
        m = bdd.charger(s["cle"]) or {}
        noms = [m["jdd"]] if m.get("jdd") else []
        noms += [j for sc in m.get("scenarios") or [] for j in bdd.jeux_des_exemples(sc)]
        if not noms and bdd.etapes_avec_donnees(m):
            sans_jeu.append({"cle": s["cle"], "titre": s["titre"]})
        for n in dict.fromkeys(noms):
            j = jeux.setdefault(n, {"jeu": n, "statut": VALIDE if n in connus else A_FAIRE,
                                    "description": (connus.get(n) or {}).get("description", ""),
                                    "champs": (connus.get(n) or {}).get("champs", []),
                                    "variantes": [v["jeu"] for v in variantes.get(n, [])], "scenarios": []})
            j["scenarios"].append(s["cle"])
    try:
        proposees = donnees.propositions(pid)
    except Exception:  # noqa: BLE001 — référentiel illisible : rien de proposé plutôt qu'une erreur
        proposees = []
    proposees = [{"cle": p["cle"], "nom": p["nom"], "type": p["type"], "description": p["description"], "statut": A_VALIDER,
                  "valeur": "••••" if p["type"] in ("secret", "mot_de_passe") else p.get("valeur"), "par": p.get("par", "")}
                 for p in proposees]
    alertes = []
    absents = [j["jeu"] for j in jeux.values() if j["statut"] == A_FAIRE]
    if absents:
        alertes.append(f"Jeu(x) de données absent(s) de {env} : {', '.join(absents)}.")
    if sans_jeu:
        alertes.append(f"{len(sans_jeu)} scénario(s) consomment une donnée sans jeu de données.")
    if proposees:
        alertes.append(f"{len(proposees)} donnée(s) proposée(s) par l'agent à confirmer.")
    return {"environnement": env, "fichier": f"data/jdd/{env}.yaml", "jeux": list(jeux.values()), "sans_jeu": sans_jeu,
            "proposees": proposees, "profil": d.get("donnees"), "alertes": alertes,
            "variables": _variables_du_parcours(d.get("profil_donnees") or "", {p["cle"] for p in proposees}),
            # jeu de données des tests du parcours : nommé comme son profil, tenu à jour à chaque saisie ou modification
            "jeu_du_parcours": {"jeu": (d.get("profil_donnees") or "").upper(), "env": env,
                                "present": bool(d.get("profil_donnees")) and (d.get("profil_donnees") or "").upper() in connus,
                                "champs": (connus.get((d.get("profil_donnees") or "").upper()) or {}).get("champs", [])},
            "consignes": _consignes(d)}


def _variables_du_parcours(profil: str, proposees: set) -> list[dict]:
    """Données du profil du parcours (saisies et valeurs attendues des sessions comprises), valeur du profil : modifiables
    à tout moment. Une valeur secrète reste masquée."""
    from atelier.discovery import donnees

    if not profil:
        return []
    try:
        vs = donnees.variables(profil=profil)
    except Exception:  # noqa: BLE001 — référentiel illisible
        return []
    out = []
    for v in vs:
        val = v["valeurs"]["profils"].get(profil, v["valeurs"]["defaut"])
        secret = v["sensibilite"] == "secrète"
        if secret:  # la valeur d'un secret est au coffre (rangée pour le profil du parcours, ou par défaut) : on ne dit que sa présence
            try:
                present = bool(donnees._secret(v["cle"], "", profil))
            except Exception:  # noqa: BLE001 — coffre illisible
                present = False
            val = "••••" if present else None
        elif val in (None, "") and (v.get("source") or {}).get("type") == "generateur":  # tirée à chaque session : rien à saisir
            src = v["source"]
            val = f"(générée : {src.get('generateur')}{' ' + src['motif'] if src.get('motif') else ''})"
        out.append({"cle": v["cle"], "nom": v["nom"], "type": v["type"], "secret": secret,
                    "valeur": val, "attendu": v["cle"].startswith("ATTENDU_"), "profil": profil,
                    "statut": A_VALIDER if v["cle"] in proposees else VALIDE if val not in (None, "") else A_FAIRE})
    return out


def _consignes(d: dict) -> dict:
    """Saisies et vérifications faites depuis le miroir pendant les sessions du parcours (corrigeables, retirables)."""
    from atelier.discovery import sessions_discovery

    saisies, assertions = [], []
    for s in d.get("sessions", []):
        try:
            x = sessions_discovery._lire(s["id"])
        except (KeyError, ValueError, OSError):
            continue
        saisies += [{**a, "session": s["id"], "index": i} for i, a in enumerate(x.get("saisies") or [])]
        assertions += [{**a, "session": s["id"], "index": i} for i, a in enumerate(x.get("assertions") or [])]
    return {"saisies": saisies, "assertions": assertions}


# --------------------------------------------------------------------------- Centre d'activité IA
_ETAT_TRAVAIL = {"en_cours": "en_cours", "termine": "termine", "echec": "echec", "arrete": "echec", "annule": "annule"}
_ETAT_BOITE = {"en attente": "en_attente", "prise": "en_cours", "terminée": "termine", "échouée": "echec", "annulée": "annule"}
_LIVRABLES = ("bdd", "fichier", "suite", "run", "chemin", "cle_xray")


def _de_travail(t: dict) -> dict:
    etapes = t.get("etapes") or []
    decision = next((e for e in etapes if e.get("statut") == "attente_decision"), None)
    etat = "a_decider" if decision and t.get("statut") == "en_cours" else _ETAT_TRAVAIL.get(t.get("statut"), "en_cours")
    attend = next((e for e in etapes if e.get("statut") == "attente_ressource"), None)
    erreur = next((e.get("erreur") for e in etapes if e.get("erreur")), "")
    return {"id": t["id"], "source": "travail", "titre": t.get("titre", ""), "etat": etat, "debut": t.get("cree", ""),
            "fin": next((e.get("fin") for e in reversed(etapes) if e.get("fin")), "") if etat in ("termine", "echec") else "",
            "etapes": [{"id": e["id"], "titre": e.get("titre", ""), "type": e.get("type", ""), "statut": e.get("statut", ""),
                        "resultat": str(e.get("resultat") or "")[:200], "erreur": str(e.get("erreur") or "")[:200]} for e in etapes],
            "dependance": "attend un téléphone libre" if attend else "",
            "livrables": {k: v for k, v in (t.get("contexte") or {}).items() if k in _LIVRABLES and v},
            "erreur": str(erreur or "")[:300],
            "action": {"type": "decider", "etape": decision["id"], "libelle": decision.get("titre", "Décision attendue")} if decision else None,
            "lien": f"/plateforme#travaux/{t['id']}"}


def activite(limite: int = 30) -> dict:
    """Toutes les tâches IA et MCP en une liste : travaux de l'orchestrateur (étapes réelles, dépendance, livrables,
    erreur, décision attendue), demandes à l'agent (compte rendu ; suivi QAFlow si c'est une automatisation) et session
    Discovery en cours. Ce qui attend l'utilisateur d'abord, puis ce qui avance, puis le reste. Lecture seule."""
    from atelier.discovery import sessions_discovery
    from atelier.execution import orchestrateur
    from atelier.integrations import boite_cursor

    taches = []
    try:
        taches += [_de_travail(t) for t in orchestrateur.lister()[:limite]]
    except Exception:  # noqa: BLE001 — orchestrateur illisible : le reste reste visible
        pass
    try:
        boite = boite_cursor.etat(limite=limite)["demandes"]
    except Exception:  # noqa: BLE001
        boite = []
    from atelier.generation import suivi_automatisation

    suivis = {f.stem for f in suivi_automatisation._d().glob("DC-*.json")} if suivi_automatisation._d().exists() else set()
    from atelier.integrations import questions_agent

    try:
        ouvertes = {}
        for q in questions_agent.lister(ouvertes=True):
            ouvertes.setdefault(q["demande"], q)
    except Exception:  # noqa: BLE001 — questions illisibles : les demandes restent visibles
        ouvertes = {}
    for d in boite:
        if d.get("travail"):
            continue  # suivie dans son travail
        etat = _ETAT_BOITE.get(d.get("statut"), "en_attente")
        if etat == "echec" and str(d.get("erreur") or "").startswith("Aucune fin après"):
            etat = "interrompu"  # coupée par le délai de l'agent : le travail fait reste (pas un échec du test ni de l'agent)
        q = ouvertes.get(d["id"]) if etat == "en_cours" else None
        if q:
            etat = "a_decider"  # l'agent attend une réponse : le travail continue dès qu'elle est donnée
        taches.append({"id": d["id"], "source": "agent", "titre": d.get("titre", ""), "etat": etat, "debut": d.get("cree", ""),
                       "fin": d.get("fini", ""), "etapes": [], "dependance": "l'agent ne l'a pas encore prise" if etat == "en_attente" else "",
                       "livrables": {}, "erreur": str(d.get("erreur") or "")[:300], "compte_rendu": str(d.get("resultat") or "")[:400],
                       "action": {"type": "repondre", "libelle": q["question"][:160], "question": q["id"]} if q else None,
                       "lien": f"#automatisation/{d['id']}" if d["id"] in suivis and not q else f"#agent/{d['id']}",
                       "ecran": str(d.get("ecran") or "")})  # l'écran dont la demande met à jour les données
    try:  # runs réels de la file d'exécution (vérification, campagne…) : en cours et en attente
        from atelier.execution import centre

        jobs = ([(centre.FILE.en_cours, "en_cours")] if centre.FILE.en_cours else []) + [(j, "en_attente") for j in centre.FILE.attente()]
        for j, etat in jobs:
            p = j.get("params") or {}
            n = len(p.get("tests") or [])
            taches.append({"id": j.get("id", ""), "source": "execution",
                           "titre": f"Run réel · {j.get('nom') or 'exécution'}" + (f" ({n} élément(s))" if n else f" · {p.get('target') or ''}"),
                           "etat": etat, "debut": j.get("entre_le", ""), "fin": "", "etapes": [],
                           "dependance": "en file : un seul run à la fois sur l'appareil" if etat == "en_attente" else "",
                           "livrables": {}, "erreur": "", "compte_rendu": "", "action": None, "lien": f"#execution/{j.get('id', '')}"})
    except Exception:  # noqa: BLE001 — file illisible : le reste reste visible
        pass
    try:
        s = sessions_discovery.active()
    except Exception:  # noqa: BLE001
        s = None
    if s:
        cfg = s.get("config") or {}
        taches.append({"id": s["id"], "source": "session", "titre": f"Session assistée · {cfg.get('parcours_nom') or cfg.get('app_nom', '')}",
                       "etat": "en_cours", "debut": s.get("debut") or s.get("cree", ""), "fin": "", "etapes": [], "dependance": "",
                       "livrables": {}, "erreur": "", "action": None,
                       "lien": f"#session/{cfg['parcours']}/{s['id']}" if cfg.get("parcours") else ""})
    ordre = {"a_decider": 0, "en_cours": 1, "en_attente": 2}  # puis le reste (terminé, échoué), du plus récent au plus ancien
    taches = [t for t in taches if t["etat"] != "annule"]
    taches.sort(key=lambda t: t["debut"] or "", reverse=True)
    taches.sort(key=lambda t: ordre.get(t["etat"], 9))
    return {"taches": taches[:limite], "compteurs": {"a_decider": sum(t["etat"] == "a_decider" for t in taches),
                                                     "en_cours": sum(t["etat"] in ("en_cours", "en_attente") for t in taches)}}


def travail_agent(did: str) -> dict:
    """Travail de l'agent en direct : la demande (état, durée, compte rendu) et ses questions (ouvertes d'abord)."""
    from atelier.integrations import boite_cursor, questions_agent

    d = next((x for x in boite_cursor._lire() if x["id"] == did), None)
    if not d:
        raise KeyError(f"Demande inconnue : {did}")
    qs = questions_agent.lister(did, limite=100)
    qs.sort(key=lambda q: (q["statut"] != "ouverte", q["cree"]))
    return {"demande": {k: d.get(k, "") for k in ("id", "titre", "statut", "mode", "cree", "pris", "fini", "ecran", "agent")}
            | {"etat": _ETAT_BOITE.get(d.get("statut"), "en_attente"), "texte": str(d.get("texte") or "")[:4000],
               "compte_rendu": str(d.get("resultat") or "")[-3000:], "erreur": str(d.get("erreur") or "")[:3000]},
            "agent": boite_cursor.nom_agent(), "questions": qs, "natures": questions_agent.NATURES,
            "ouvertes": sum(q["statut"] == "ouverte" for q in qs), "tests": tests_de_la_demande(str(d.get("texte") or "")),
            "impactes": impactes_de_la_demande(str(d.get("texte") or ""), d), "rejeu": _rejeu(), "mobile": _app_mobile(),
            "hypotheses": hypotheses_de_la_demande(str(d.get("ecran") or ""))}


def hypotheses_par_parcours() -> dict:
    """Écran « Hypothèses » : pour chaque parcours de l'application active qui a un modèle MBT, ses hypothèses encore à
    trancher (mêmes éléments que le modèle : une décision prise ici vaut dans l'onglet MBT et les cas proposés)."""
    out = []
    try:
        from atelier.discovery import parcours_utilisateur as pu
    except Exception:  # noqa: BLE001
        return {"parcours": [], "total": 0}
    for p in pu.lister():
        if p.get("archive"):
            continue
        h = hypotheses_de_la_demande(f"#parcours/{p['id']}")
        if h and h["points"]:
            out.append({"id": p["id"], "nom": p.get("nom") or p["id"], **h})
    out.sort(key=lambda x: (-len(x["points"]), x["nom"].casefold()))
    return {"parcours": out, "total": sum(len(x["points"]) for x in out)}


def hypotheses_de_la_demande(ecran: str) -> dict | None:
    """Hypothèses du modèle MBT du parcours d'une demande (Dérouler le parcours, Analyse MBT : écran « #parcours/PU-… »
    ou « #session/PU-… ») encore à trancher, une fois chacune : tranchées depuis le compte rendu, elles ne sont plus
    reposées dans les cas proposés. Hors accès au point de départ (Setup du test). None sans parcours ni modèle."""
    import re

    mo = re.match(r"#(?:parcours|session)/(PU-[a-z0-9_]+)", ecran or "")
    if not mo:
        return None
    try:
        from atelier.discovery import parcours_utilisateur as pu
        from atelier.domain import comportement as cm
        from atelier.intelligence import mbt

        p = pu._lire(mo.group(1))
        m = cm.charger(cm.identifiant("parcours", p.get("noeud") or ""))
        if not m:
            return None
        acces = mbt.etats_acces(m)
        ts = [k for k, t in m["transitions"].items() if t.get("de") not in acces and t.get("vers") not in acces]
        return {"modele": m["id"], "parcours": p["id"], "points": mbt.points_a_confirmer(m, [], ts)}
    except Exception:  # noqa: BLE001 — parcours ou modèle illisible : le compte rendu s'affiche sans
        return None


def _rejeu() -> dict:
    from atelier.generation import flux

    return {"mode": flux.rejeu_impactes(), "modes": flux.REJEUX}


def _app_mobile() -> bool:
    """Application mobile (Android / iOS sans web) : le choix « avec ou sans écran » d'un navigateur n'a pas de sens."""
    try:
        from atelier.discovery import carte

        pl = {str(x).lower() for x in (carte.config_app().get("plateformes") or [])}
        return bool(pl) and not (pl & {"web", "navigateur", "browser"})
    except Exception:  # noqa: BLE001
        return False


def impactes_de_la_demande(texte: str, d: dict | None = None) -> list[dict]:
    """Tests existants à rejouer après la demande : ceux dont ce qu'ils exécutent a changé depuis son dépôt (photo de
    l'existant). Un ajout à un fichier partagé n'en rend aucun à rejouer. Sans photo (demande ancienne) : les tests qui
    partagent un fichier avec ceux de la demande et ne sont plus vérifiés."""
    from atelier.generation import maintenance

    if d and d.get("id"):
        from atelier.integrations import boite_cursor

        e = boite_cursor.ecart_existant(d)
        if e.get("photo"):
            return [{**x, "par": "agent"} for x in e["a_rejouer_par_agent"]] + [{**x, "par": "vous"} for x in e["a_rejouer_par_vous"]]

    ids = [i for t in tests_de_la_demande(texte) for i in t["tests"]]
    if not ids:
        return []
    try:
        return maintenance.tests_impactes(ids)["a_rejouer"]
    except Exception:  # noqa: BLE001
        return []


_CACHE_TESTS_DEMANDE: dict = {}  # texte de la demande -> (instant, tests) : l'écran se rafraîchit souvent, le dépôt rarement


def tests_de_la_demande(texte: str) -> list[dict]:
    """Tests BDD cités par une demande à l'agent, avec leur état À JOUR : niveau (conçu, généré, exécuté, fiabilisé, à
    reprouver), étape suivante, derniers runs réels, tests du dépôt (pour « Rejouer »). Lecture seule ; mis en cache
    quelques secondes."""
    import re
    import time

    from atelier.generation import bdd, maintenance

    cles = [b for b in bdd.lister() if re.search(r"(?<![\w-])" + re.escape(b["cle"]) + r"(?![\w-])", texte)]
    if not cles:
        return []
    vu = _CACHE_TESTS_DEMANDE.get(texte)
    if vu and time.time() - vu[0] < 8:
        return vu[1]
    try:
        cyc = maintenance.cycle_bdd()
    except Exception:  # noqa: BLE001 — dépôt illisible : on montre au moins les scénarios
        cyc = {}
    out = []
    for b in cles[:20]:
        c = cyc.get(b["cle"])
        detail = (c or {}).get("detail") or []
        dernier = max(detail, key=lambda x: x.get("fin") or "", default={})
        out.append({"cle": b["cle"], "titre": b.get("titre") or b["cle"], "statut_bdd": b.get("statut", ""),
                    "niveau": maintenance.niveau(b, c), "etape": maintenance.etape_bdd(b, c)["libelle"],
                    "suites": (c or {}).get("suites") or [], "tests": [x["id"] for x in detail if x.get("id")],
                    "historique": (detail[0].get("historique") if detail else []) or [],
                    "dernier": {"statut": dernier.get("statut", ""), "fin": dernier.get("fin", "")} if dernier else {}})
    _CACHE_TESTS_DEMANDE.clear()
    _CACHE_TESTS_DEMANDE[texte] = (time.time(), out)
    return out


CONSIGNE_MBT_IA = """Analyse comportementale (Model-Based Testing) du parcours « {nom} », par le MCP de l'atelier :
1. mbt_modele(perimetre="{noeud}") : lis le modèle (états, transitions, conditions, critères, informations manquantes,
   éléments déjà rejetés à ne pas reproposer).
2. Cherche ce qui manque au comportement : états, transitions (cas d'erreur, retours, annulations, délais), conditions,
   incohérences. N'invente jamais un message d'erreur ni une règle absente des textes fournis par mbt_modele.
   Une règle se rédige en phrase fonctionnelle (« Quand <situation>, l'application <comportement> », message exact entre
   guillemets) ; une idée de test n'est pas une règle (c'est un chemin proposé), un bug non plus (voir ANOMALIES).
3. mbt_deposer_propositions(modele=<id du modèle>, propositions={{...}}) : dépose ce que tu proposes, avec une
   justification pour chaque élément (tout reste « à valider » par la QA).
   PRÉALABLES : quand la Discovery (comptes rendus, règles observées) montre qu'une action ne marche qu'après d'autres
   (ex. « Réserver » reste inactif tant que l'e-mail n'est pas renseigné et le compte à débiter choisi), dépose aussi
   "prealables": [{{"transition": "<id de la transition de l'action>", "requiert": ["<condition : id ou libellé>"],
   "realise_par": ["<id de la transition qui la réalise, ex. valider les informations de voyage>"]}}] (la condition doit
   exister au modèle : dépose-la d'abord dans "conditions" si besoin). Les chemins proposés passeront alors par ces étapes
   avant l'action : un scénario généré est complet, il ne bute plus sur un bouton inactif.
   ANOMALIES : un constat qui paraît être un bug (valeur incohérente, unité fausse, nombre affiché qui ne correspond pas à
   la saisie, bouton grisé mais déclaré actif, message absent) se dépose comme vérification avec "ecart": "<ce qui est
   anormal, valeur vue contre valeur attendue>" et sa "preuve", sous la règle concernée (créée au besoin) : il apparaît
   alors en rouge et dans le menu Alertes. Jamais comme une simple règle « supposée ».
4. mbt_chemins(modele=<id du modèle>, strategie="transitions") : relis les chemins proposés après tes ajouts.
Ne crée aucun scénario BDD : la QA choisit les chemins dans QAFlow. Termine par un compte rendu SANS narration, en
quatre blocs exactement, chaque point sur une ligne (« - ») de 20 mots au plus, termes métier (pas d'identifiant technique) :
**Fait** (ce que tu as ajouté au modèle, chiffres compris) ; **Rapprochement** (une ligne par règle : « règle — vérifications
connues / observées / à vérifier / scénario proposé » ; « - rien » sans règle) ; **À trancher** (chaque hypothèse que la QA
doit confirmer, formulée en question fermée) ; **Bloqué** (ce qui t'a manqué : texte de règle, écran jamais vu… ; « - rien »
sinon)."""

CONSIGNE_RAPPROCHEMENT = """
Rapprochement des règles (règle d'origine → vérifications → scénarios → preuves) : pour CHAQUE règle ci-dessous [identifiant],
découpe-la en vérifications ÉLÉMENTAIRES, puis dépose-les dans mbt_deposer_propositions sous "verifications" :
[{{"regle": "<identifiant>", "texte": "…", "statut": "observé" | "supposé",
"preuve": "<écran, transition ou message vu, OBLIGATOIRE pour observé>", "scenarios": ["<clé d'un scénario BDD existant>"],
"donnees": ["<donnée de référence qui sert à la vérifier>"], "ecart": "<seulement si l'observation la contredit>"}}].
Découpe — une vérification = UNE chose qu'un test peut constater, de ces natures :
  action possible (on peut faire X) · effet attendu (après X, on voit / on arrive sur Y) · message affiché ·
  absence (Z n'est pas accessible / pas affiché) · état qui évolue (compteur, contenu, ajout ET retrait) ·
  calcul (chaque terme, puis le résultat, puis sa cohérence à l'écran) · donnée obligatoire (champ vide → refus).
Une règle n'a UNE seule vérification que si elle est vraiment atomique. Exemple :
  « Un utilisateur bloqué ne peut pas accéder à l'application » →
  1. la connexion d'un utilisateur bloqué est refusée ; 2. un message d'erreur s'affiche ; 3. le catalogue n'est pas
  accessible (on reste sur l'écran de connexion) — données : LOCKED_USERNAME, PASSWORD.
Garde le sens du texte d'origine, ne le réécris pas. Sans preuve citée, une vérification reste « supposé » ; une règle
ne devient pas une transition sans l'information nécessaire ; n'invente aucun écran ni aucun message (le texte exact
d'un message non vu reste « à préciser »). Redépose la liste COMPLÈTE des vérifications de chaque règle : elle remplace
ta découpe précédente (ce qui a été observé ou lié par le QA est gardé). Une vérification non couverte : propose le
chemin qui la couvre (cas proposé). Une règle PROPOSÉE (source Discovery ou agent) qui redit une règle du cahier :
dépose "equivalences": [{{"regle": "<id proposée>", "meme_que": "<id du cahier>"}}] — elle lui est rattachée, sans doublon."""


def analyse_mbt_ia(pid: str) -> dict:
    """Confie l'analyse comportementale d'un parcours à l'agent (Claude Code ou Cursor) par le MCP : la demande apparaît
    dans le centre d'activité IA ; ses propositions arrivent dans le modèle, « à valider »."""
    from atelier.discovery import parcours_utilisateur
    from atelier.integrations import boite_cursor

    p = parcours_utilisateur._lire(pid)
    if not p.get("noeud"):
        raise ValueError("Parcours sans nœud dans le Knowledge Graph : le cadrer d'abord.")
    texte = CONSIGNE_MBT_IA.format(nom=p["nom"], noeud=p["noeud"])
    try:  # règles du parcours (profil et US / Discovery), avec leur identifiant : à découper en vérifications et rapprocher
        a_rapprocher = regles_du_parcours(pid)
        if a_rapprocher:
            try:  # données de référence du parcours (par leur nom, jamais leur valeur) : celles qui servent aux vérifications
                from atelier.discovery import profil as _profil

                refs = [f"{d['cle']} ({d.get('description') or 'donnée'})" for d in _profil.extrait("discovery", parcours=pid).get("donnees_de_reference") or []]
            except Exception:  # noqa: BLE001
                refs = []
            obs = observations_du_parcours(pid)
            texte += CONSIGNE_RAPPROCHEMENT.format() + (("\nDonnées de référence disponibles : " + " ; ".join(refs[:30])) if refs else "") \
                + (("\nObservations des sessions Discovery (ce sont des PREUVES citables pour « observé ») :\n- " + "\n- ".join(obs)) if obs else "") + "\n" + "\n".join(
                f"- [{r['id']}] {r['cible'] + ' : ' if r['cible'] else ''}{r['texte'][:300]} ({r['type']}, {r['statut_affiche']}"
                f"{', ' + str(len(r['verifications'])) + ' vérification(s) déjà connue(s)' if r['verifications'] else ''})" for r in a_rapprocher[:40])
    except Exception:  # noqa: BLE001
        pass
    try:  # règles métier déclarées dans le profil de l'application : à vérifier, jamais à présenter comme observées
        from atelier.discovery import profil

        regles = profil.extrait("mbt", parcours=pid).get("regles") or []
        if regles:
            texte += ("\nRègles métier DÉCLARÉES par l'automaticien dans le profil de l'application : elles VALENT RÉPONSE. "
                      "Un élément que tu proposes et qui découle directement d'une règle porte \"regle_profil\" (le texte exact de la règle "
                      "ci-dessous) : il est alors validé par la règle. Ne mets dans « À trancher » que ce que ni ces règles ni le modèle "
                      "(observé ou déjà validé) ne disent ; ne redemande jamais ce qu'une règle affirme. Une règle « Non : … » dit "
                      "qu'un comportement N'EXISTE PAS : ne le propose pas. Un élément DÉJÀ au modèle qu'une règle confirme ou contredit "
                      "se cite dans \"citations\" ({element, regle_profil, sens: confirme|contredit}) : la règle le valide ou le rejette :\n- "
                      + "\n- ".join(regles[:40]))
    except Exception:  # noqa: BLE001
        pass
    return boite_cursor.deposer(f"Analyse MBT · {p['nom']}", texte,
                                ["mbt_modele", "mbt_deposer_propositions", "mbt_chemins"], ecran=f"#parcours/{pid}/mbt")


def arreter(tid: str, source: str) -> dict:
    """Arrêter une tâche du centre d'activité : un travail de l'orchestrateur (ses étapes restantes annulées, la demande à
    l'agent en cours coupée) ou une demande à l'agent (processus de l'agent coupé s'il tourne)."""
    from atelier.execution import orchestrateur
    from atelier.integrations import boite_cursor

    if source == "travail":
        t = orchestrateur.annuler(tid)
        return {"id": tid, "etat": "annule", "titre": t.get("titre", "")}
    if source == "agent":
        d = boite_cursor.annuler(tid)
        return {"id": tid, "etat": "annule", "titre": d.get("titre", "")}
    raise ValueError("Cette tâche ne s'arrête pas d'ici : une session assistée se termine depuis son écran.")


# --------------------------------------------------------------------------- Centre d'exécution
def execution(limite: int = 20) -> dict:
    """Centre d'exécution QAFlow : exécutions en cours et en file, compteurs (exécutions réussies / en échec, tests
    passés / échoués : des nombres, jamais un pourcentage global), exécutions récentes. Lecture seule."""
    from atelier.execution import centre, direct, historique

    v = centre.vue_ensemble(avec_instables=False)  # QAFlow n'affiche pas le taux d'instables : pas de graphe
    k = v.get("kpi") or {}
    try:  # le run qui tourne vraiment (suivi en direct par le listener), pas seulement la file
        en_direct = bool((direct.vue() or {}).get("en_cours"))
    except Exception:  # noqa: BLE001
        en_direct = False
    recents = []
    for r in historique.lister()[:limite]:
        ctx = r.get("contexte") or {}
        cb = historique.campagne_chatbot(r.get("suite"))
        recents.append({"id": r["id"], "nom": r.get("libelle") or r.get("suite") or r["id"],
                        "type": "Contrôle (dry-run)" if r.get("dry_run") else "Chatbot" if cb else "Exécution", "lien": f"#chatbot/resultats/{cb['id']}" if cb else "",
                        "plateforme": r.get("plateforme") or ctx.get("plateforme", ""), "environnement": ctx.get("environnement", ""),
                        "version": ctx.get("version_application", ""), "statut": r.get("statut", ""), "passes": r.get("passes", 0),
                        "echecs": r.get("echecs", 0), "debut": r.get("debut", ""), "fin": r.get("fin", ""), "xray": r.get("xray")})
    return {"compteurs": {"en_cours": int(bool(k.get("en_cours") or v.get("en_cours") or en_direct)), "en_file": len(v.get("file") or []),
                          "executions": len(recents), "reussies": sum(r["statut"] not in ("échec", "erreur", "arrêté") and not r["echecs"] for r in recents),
                          "en_echec": sum(r["statut"] in ("échec", "erreur") or bool(r["echecs"]) for r in recents),
                          "tests_passes": sum(r["passes"] or 0 for r in recents), "tests_echoues": sum(r["echecs"] or 0 for r in recents)},
            "en_cours": v.get("en_cours"), "file": v.get("file") or [], "recents": recents}


# --------------------------------------------------------------------------- processus d'une release
ETAPES_RELEASE = (("note", "Release Note analysée"), ("build", "Build reçu"), ("perimetre", "Périmètre validé"),
                  ("plan", "Test Plan Xray"), ("execution", "Test Execution Xray"), ("lancement", "Exécution lancée"),
                  ("resultats", "Résultats dans Xray"), ("verdict", "Verdict du build"))


def processus_release(rid: str, bid: str = "") -> dict:
    """La release comme un processus : de la Release Note à la Test Execution Xray, rangée dans le Test Plan de la
    release, exécutée, résultats écrits dans Xray, verdict du build. Chaque étape est faite ou non d'après les données
    (jamais déclarée) ; la première non faite est l'étape courante, avec l'action qui la fait avancer. Lecture seule."""
    from atelier.intelligence import builds, plan_release, releases

    r = releases._lire(rid)
    bs = r.get("builds") or []
    b = next((x for x in bs if x["id"] == bid), None) if bid else (bs[-1] if bs else None)
    try:
        etat = plan_release.etat(rid)
    except Exception as e:  # noqa: BLE001 — Xray non configuré : le processus reste lisible, l'étape le dira
        etat = {"plan": (r.get("plan") or {}).get("xray"), "executions": [dict(x, compte={}) for x in (r.get("plan") or {}).get("executions") or []],
                "environnements": [], "erreur": str(e)[:300]}
    execs = [e for e in etat["executions"] if b and e["build"] == b["id"]]
    campagnes = [c for c in (b or {}).get("campagnes") or [] if c.get("execution")]
    a_faire = sum((e.get("compte") or {}).get("TO DO", len(e["tests"])) for e in execs)
    faits = {"note": bool(r.get("evolutions")), "build": bool(b), "perimetre": bool(b and b.get("perimetre_valide")),
             "plan": bool(etat.get("plan")), "execution": bool(execs), "lancement": bool(campagnes),
             "resultats": bool(execs) and a_faire == 0, "verdict": bool(b and b.get("statut") in ("Passed", "Failed"))}
    details = {"note": f"{len(r.get('evolutions') or [])} évolution(s)",
               "build": f"build {b['numero']}" if b else "",
               "perimetre": f"{len((b or {}).get('perimetre_valide', {}).get('tests') or [])} test(s) retenu(s)" if faits["perimetre"] else "",
               "plan": (etat.get("plan") or {}).get("cle", ""),
               "execution": ", ".join(f"{e['xray']['cle']}" + (f" ({e['environnement']})" if e.get("environnement") else "") for e in execs),
               "lancement": f"{len(campagnes)} campagne(s)" if campagnes else "",
               "resultats": f"{a_faire} test(s) encore à exécuter" if execs and a_faire else "tous les tests ont un statut" if execs else "",
               "verdict": (b or {}).get("statut", "") if faits["verdict"] else ""}
    courante = next((k for k, _ in ETAPES_RELEASE if not faits[k]), "")
    return {"release": {k: r.get(k, "") for k in ("id", "nom", "version", "statut")},
            "build": {k: b.get(k) for k in ("id", "numero", "statut")} if b else None, "builds": [{"id": x["id"], "numero": x["numero"], "statut": x["statut"]} for x in bs],
            "etapes": [{"id": k, "libelle": lib, "fait": faits[k], "courante": k == courante, "detail": details[k]} for k, lib in ETAPES_RELEASE],
            "courante": courante, "plan": etat.get("plan"), "executions": execs, "environnements": etat.get("environnements") or [],
            "campagnes": campagnes, "xray_erreur": etat.get("erreur", ""),
            "decoupages": plan_release.DECOUPAGES, "categories": builds.CATEGORIES}


# --------------------------------------------------------------------------- session assistée en direct
def _pilote_ici(device: str) -> bool:
    """L'interface pilote-t-elle l'appareil de cette session ? Non pour l'appareil que l'IA pilote en parallèle (son miroir
    est alors en lecture seule : un clic agirait sur l'appareil de l'automaticien)."""
    from atelier.discovery import session

    mien = session.etat.get("udid") or ""
    return not device or device == "navigateur" or not mien or device == mien


def session_en_direct(sid: str) -> dict:
    """Ce que la session a capturé jusqu'ici : durée effective, compteurs, derniers événements (lecture seule)."""
    import time
    from datetime import datetime

    from atelier.discovery import sessions_discovery

    s = sessions_discovery.resultats(sid)
    tl = s.get("timeline") or []
    duree = 0.0
    for p in s.get("periodes") or []:
        fin = p.get("t1") or (time.time() if s["statut"] == "En cours" else p.get("t0", 0))
        duree += max(0.0, fin - p.get("t0", fin))
    r = s.get("resultats") or {}
    return {"id": s["id"], "statut": s["statut"], "parcours": s["config"].get("parcours", ""),
            "mode": s["config"].get("mode", ""), "pilote": s["config"].get("pilote", ""),
            "resultat_attendu": s["config"].get("resultat_attendu", ""),
            "attente": sessions_discovery.action_en_attente(sid) if s["statut"] == "En cours" else None,
            "plateforme": s["config"].get("plateforme", ""), "device": s["config"].get("device", ""),
            "pilote_ici": _pilote_ici(s["config"].get("device", "")),
            "environnement": s["config"].get("environnement", ""), "duree_s": int(duree),
            "compteurs": {"ecrans": len({e.get("ecran") for e in tl if e.get("ecran")}),
                          "nouveaux_ecrans": sum(1 for e in tl if e.get("type") == "ecran" and e.get("nouveau")),
                          "actions": sum(1 for e in tl if e.get("type") == "action"),
                          "transitions": sum(1 for e in tl if e.get("type") == "transition"),
                          "annotations": s.get("annotations", 0), "sensibles": s.get("sensibles", 0)},
            "resultats": r if s["statut"] == "Terminée" else None,
            "evenements": [{"type": e.get("type"), "detail": e.get("detail", ""), "t": e.get("t") or e.get("date", "")}
                           for e in tl[-20:]][::-1],
            "lu": datetime.now().astimezone().isoformat(timespec="seconds")}


def parallele(sid: str) -> dict:
    """« IA en parallèle » pendant une session : appareils Android branchés autres que celui de la session (ni déjà pris
    par une autre session), et parcours que l'IA peut dérouler seule (résultat attendu et point de départ écrits)."""
    from atelier.discovery import parcours_utilisateur as pu, session, sessions_discovery

    s = sessions_discovery._lire(sid)
    pris = {(x.get("config") or {}).get("device") for x in sessions_discovery.actives()}
    try:
        branches = [d["udid"] for d in session.diagnostic_devices().get("android_tous") or [] if d.get("etat") == "device"]
    except Exception:  # noqa: BLE001
        branches = []
    libres = [u for u in branches if u not in pris and u != (s.get("config") or {}).get("device")]
    out = []
    for p in pu.lister():
        if p["id"] == (s.get("config") or {}).get("parcours"):
            continue
        q = pu._lire(p["id"])
        if q.get("plateforme") not in ("android", ""):
            continue
        manque = [m for c, m in (("resultat_attendu", "résultat attendu"), ("point_depart_ecran", "écran de départ")) if not q.get(c)]
        out.append({"id": p["id"], "nom": p.get("nom", p["id"]), "pret": not manque,
                    "raison": f"à écrire dans la fiche : {', '.join(manque)}" if manque else ""})
    out.sort(key=lambda x: (not x["pret"], x["nom"]))
    return {"appareils": libres, "parcours": out, "session_appareil": (s.get("config") or {}).get("device", "")}


def retour_mbt(pid: str) -> dict | None:
    """Dernier retour de l'agent sur l'analyse MBT du parcours : son compte rendu et, s'il est écrit en récit, ses
    points « Fait » ; l'écran complète À trancher / Bloqué avec les chiffres du modèle qu'il a déjà (rien d'inventé)."""
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.integrations import boite_cursor

    p = pu._lire(pid)
    titre = f"Analyse MBT · {p.get('nom', '')}"
    d = next((x for x in reversed(boite_cursor._lire()) if x.get("titre") == titre), None)
    if not d:
        return None
    texte = str(d.get("resultat") or "")
    structure = all(re.search(rf"(?im)^\s*(\*\*|#+\s*){k}", texte) for k in ("Fait", "À trancher", "Bloqué"))
    out = {"demande": d["id"], "statut": d.get("statut", ""), "date": d.get("fini") or d.get("cree", ""), "compte_rendu": texte,
           "structure": structure, "fait": [], "a_trancher": [], "bloque": []}
    if not structure:
        out["fait"] = [re.sub(r"\*\*|`", "", l.strip()[2:]).split(" : ")[0].strip()[:140] for l in texte.splitlines() if l.strip().startswith("- ")][:4]
    return out


AUTEURS_MACHINE = ("atelier", "ia", "profil de l'application")

_STATUT_PROVENANCE = {"déclaré": "attendu", "observé": "observé", "déduit": "supposé"}


def _regles_du_graphe(app: str) -> list[dict]:
    """Règles textuelles DÉJÀ présentes dans le Knowledge Graph (critères d'US, déclarations, propositions d'agent) :
    reprises telles quelles, jamais copiées dans le profil. Leur statut suit leur provenance."""
    try:
        from atelier.discovery import connaissance

        g = connaissance.construire()
    except Exception:  # noqa: BLE001
        return []
    N = g.noeuds
    out, vus = [], set()
    for i, n in N.items():
        if n.type != "regle" or i.startswith("regle:profil-"):
            continue
        entrants = g.entrants(i)
        us = next((x.de for x in entrants if x.type == "contient" and N.get(x.de) and N[x.de].type == "user_story"), "")
        ecran = next((N[x.de].libelle for x in entrants if x.type == "contient" and N.get(x.de) and N[x.de].type == "ecran"), "")
        ecran = ecran or next((N[r.vers].libelle for r in g.sortants(i) if r.type == "concerne" and N.get(r.vers) and N[r.vers].type == "ecran"), "")
        module = next((N[x.de].libelle for x in entrants if x.type == "contient" and N.get(x.de) and N[x.de].type == "module"), "")
        if ecran and not module:
            eid = next((k for k, m in N.items() if m.type == "ecran" and m.libelle == ecran), "")
            module = next((N[x.de].libelle for x in g.entrants(eid) if x.type == "contient" and N[x.de].type == "module"), "") if eid else ""
        desc = str((n.proprietes or {}).get("description") or "")
        props = n.proprietes or {}
        message_vu = i.startswith("regle:obs_") or "observé pendant une session" in desc
        observations = [o for o in props.get("observations") or [] if isinstance(o, dict)]
        # vue à l'écran : message relevé en Discovery, preuve rattachée, ou agent qui dit l'avoir observée
        observe = message_vu or bool(observations) or bool(re.match(r"\s*(observ[ée]|vu à l'écran)", desc, re.I))
        if us:  # critère d'une US : c'est ce qui est attendu, quelle que soit la façon dont il a été rangé
            statut, source = "attendu", f"US {us.split(':', 1)[1]}"
        elif observe:
            statut, source = "observé", "Discovery"
        else:
            statut = _STATUT_PROVENANCE.get(n.provenance, "supposé")
            if n.provenance == "déduit" and n.statut == "validé":
                statut = "attendu"  # proposée par un agent puis validée par un humain
            source = n.source or "graphe"
        texte = " ".join(str(n.libelle or "").split())
        cle = (texte.casefold(), ecran, source if us else "")
        if not texte or cle in vus:  # le même message vu à plusieurs sessions : une ligne
            continue
        vus.add(cle)
        preuves = "".join(f"\nObservé : « {o.get('message', '')} »" + (f" (écran {o['ecran']})" if o.get("ecran") else "")
                          for o in observations[-3:])
        detail = (desc[:600] if desc and desc != texte else "") + preuves
        out.append({"id": i, "texte": texte, "module": module, "ecran": ecran, "type": "message" if message_vu else "règle", "statut": statut,
                    "source": source, "element": "", "cible": ecran or module, "origine": "graphe", "detail": detail.strip()})
    return _messages_en_preuves(out)


def _messages_en_preuves(regles: list[dict]) -> list[dict]:
    """Un message relevé en Discovery qui redit une règle connue n'est pas une ligne de plus : il en devient la preuve
    (la règle passe « observé » si elle n'était que supposée)."""
    from atelier.discovery import redaction_regles

    connues = [r for r in regles if r["type"] != "message"]
    gardees = []
    for r in regles:
        cible_id = redaction_regles.regle_correspondante(r["texte"], [(c["id"], c["texte"]) for c in connues]) \
            if r["type"] == "message" else ""
        cible = next((c for c in connues if c["id"] == cible_id), None)
        if not cible:
            gardees.append(r)
            continue
        if cible["statut"] == "supposé":
            cible["statut"] = "observé"
        cible["detail"] = (cible["detail"] + f"\nObservé : « {r['texte']} »" + (f" (écran {r['ecran']})" if r["ecran"] else "")).strip()
        cible.setdefault("aussi", []).append({"id": r["id"], "texte": r["texte"], "source": r["source"], "statut": r["statut"]})
        cible.setdefault("ids_rattaches", []).append(r["id"])
    return gardees


CONSIGNE_EXPLORATION = """
Cette session n'est PAS un déroulé nominal : son but est d'OBSERVER les vérifications encore supposées du parcours,
listées ci-dessous (cas d'erreur, variantes, effets). Pars du point de départ du parcours, avec les données de référence
citées (toujours par {{{{var:CLE}}}}). Pour chacune : provoque la situation, lis ce qui s'affiche (texte exact d'un message,
écran d'arrivée, compteur…), puis reviens à un état connu. Saute ce que tes outils ne permettent pas, en le notant ; ne
cherche pas à finir une commande si la vérification ne l'exige pas. Le résultat attendu du parcours ne s'applique pas :
termine par discovery_terminer.
CHAQUE CONSTAT EST UNE DONNÉE, déposée au fil de l'eau (pas seulement dans le compte rendu) :
mbt_deposer_propositions(modele=<id rendu par mbt_modele(perimetre="{noeud}")>, propositions={{"verifications": [
{{"regle": "<R-…>", "id": "<V-…>", "statut": "observé", "preuve": "<ce que tu as vu : écran, message exact, session>",
"ecart": "<seulement si ce que tu vois contredit la vérification>"}}]}}) — sans preuve, laisse « supposé ».
Compte rendu : une ligne par vérification — observée (ce qui a été vu) ou impossible (pourquoi).
Vérifications à observer [règle | vérification] :
{liste}"""


def explorer_a_verifier(pid: str) -> dict:
    """« Explorer ce qui reste à vérifier » : une session de Discovery sur CE parcours (pas un nouveau parcours), dont
    l'objectif est construit à partir de ses vérifications supposées. Ses observations nourrissent ensuite l'analyse MBT,
    qui fait passer les vérifications de « supposé » à « observé » avec leur preuve."""
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.integrations import boite_cursor

    p = pu._lire(pid)
    if pu.pilote(p) == "moi":
        raise ValueError("Ce parcours se déroule en « Je navigue » : l'exploration est confiée à l'IA (choisir « L'IA navigue »).")
    lignes = []
    for r in regles_du_parcours(pid):
        ou = r["ecran"] or r["module"] or "application"
        a_voir = [v for v in r["verifications"] if v["statut_affiche"] in ("supposé", "attendu")]
        for v in a_voir:
            lignes.append(f"- [{r['id']} | {v['id']}] [{ou}] {v['texte']}" + (f" (données : {', '.join(v['donnees'])})" if v.get("donnees") else ""))
        if not r["verifications"]:
            lignes.append(f"- [{ou}] {r['texte']} (règle pas encore découpée)")
    if not lignes:
        raise ValueError("Rien à vérifier : toutes les vérifications du parcours sont observées ou prouvées.")
    texte = pu.demande_cursor(p) + CONSIGNE_EXPLORATION.format(liste="\n".join(lignes[:60]), noeud=p.get("noeud") or "")
    d = boite_cursor.deposer(f"Explorer ce qui reste à vérifier · {p['nom']}", texte,
                             ["discovery_parcours_cadre", "start_session", "discovery_demarrer", "mbt_modele", "mbt_deposer_propositions",
                              "discovery_terminer"], ecran=f"#parcours/{pid}")
    with pu._verrou:
        q = pu._lire(pid)
        pu._journal(q, "exploration de ce qui reste à vérifier confiée à l'IA", detail=f"{len(lignes)} vérification(s) · demande {d['id']}")
        q["modifie"] = pu._maintenant()
        pu._ecrire(q)
    return {"demande": d["id"], "agent": boite_cursor.nom_agent(), "verifications": len(lignes)}


def observations_du_parcours(pid: str) -> list[str]:
    """Ce que les sessions Discovery ont LU pour ce parcours (valeurs attendues relevées, messages observés) : donné à
    l'analyse MBT pour qu'elle cite ces observations comme preuves au lieu de les croire absentes. Aucun secret."""
    from atelier.discovery import donnees, parcours_utilisateur as pu

    out = []
    try:
        prof = pu._lire(pid).get("profil_donnees") or ""
        for v in donnees.variables(profil=prof) if prof else []:
            if v["cle"].startswith("ATTENDU_") and v["sensibilite"] != "secrète":
                val = v["valeurs"]["profils"].get(prof, v["valeurs"]["defaut"])
                if val not in (None, ""):
                    out.append(f"valeur lue pendant une session : {v['cle']} = « {val} » ({v['nom']})")
    except Exception:  # noqa: BLE001
        pass
    try:
        for r in regles_du_parcours(pid):
            if r.get("origine") == "graphe" and r["statut"] == "observé":
                out.append(f"message observé sur « {r['ecran'] or '?'} » : « {r['texte'][:160]} »")
            elif r.get("origine") == "graphe" and r.get("detail") and "bserv" in r["detail"]:
                # constat rédigé par l'agent pendant une Discovery (proposition à valider) : ce qu'il a vu, mot pour mot
                out.append(f"constat de la Discovery sur « {r['ecran'] or '?'} » (proposé par l'agent, à valider par la QA) : "
                           f"{r['texte'][:140]} — {r['detail'][:300]}")
    except Exception:  # noqa: BLE001
        pass
    try:  # ce que l'agent a constaté pendant les dernières sessions de CE parcours (déroulé, exploration) : compte rendu
        from atelier.integrations import boite_cursor

        nom = pu._lire(pid).get("nom") or ""
        def _de_ce_parcours(d: dict) -> bool:
            if str(d.get("titre") or "") in (f"Dérouler le parcours · {nom}", f"Explorer ce qui reste à vérifier · {nom}"):
                return True
            discovery = any("discovery" in str(a) for a in d.get("attendus") or [])
            return discovery and (str(d.get("ecran") or "").rstrip("/").endswith(f"parcours/{pid}") or pid in str(d.get("texte") or ""))

        faites = [d for d in boite_cursor._lire() if d.get("statut") == "terminée" and d.get("resultat") and _de_ce_parcours(d)]
        for d in faites[-2:]:
            out.append(f"compte rendu de la session « {d['titre']} » ({str(d.get('fini') or '')[:16]}) :\n{str(d['resultat'])[:3500]}")
    except Exception:  # noqa: BLE001
        pass
    return out[:42]


def _ecrans_observes_du_parcours(pid: str) -> set:
    """Noms (normalisés) des écrans que les sessions du parcours ont réellement traversés, lus dans la carte : ce que la
    Discovery y a observé (messages, règles proposées par l'agent) concerne le parcours, même si le profil ne déclare
    aucun écran attendu."""
    from atelier.discovery import carte, parcours_utilisateur as pu, profil

    try:
        ids = set(pu._lire(pid).get("ecrans") or [])
        return {profil._norm(e.get("nom") or e.get("titre") or "") for e in carte.ecrans() if e.get("id") in ids} - {""}
    except Exception:  # noqa: BLE001 — carte illisible : seuls les écrans du profil comptent
        return set()


def regles_du_parcours(pid: str) -> list[dict]:
    """Règles qui concernent un parcours : celles de ses écrans et de ses modules (profil ou graphe), plus les règles
    transversales des modules qu'il traverse."""
    from atelier.discovery import profil

    x = profil.extrait("mbt", parcours=pid)
    ecrans = {profil._norm(e) for e in x.get("ecrans_attendus") or []}
    modules = {profil._norm(m) for m in (x.get("perimetre") or {}).get("modules") or []}
    lignes = {profil._norm(l) for l in x.get("regles") or []}
    ecrans |= _ecrans_observes_du_parcours(pid)
    out = []
    for r in regles_connaissance()["regles"]:
        if profil._norm(profil.ligne_regle(r)) in lignes or (r["ecran"] and profil._norm(r["ecran"]) in ecrans) \
                or (not r["ecran"] and r["module"] and profil._norm(r["module"]) in modules):
            out.append(r)
    return out


def rapprochement_du_parcours(pid: str) -> dict:
    """Résumé pour l'onglet MBT (une ligne) : écarts et vérifications à faire sur les règles du parcours."""
    try:
        l = regles_du_parcours(pid)
    except Exception:  # noqa: BLE001
        return {"regles": 0, "ecarts": 0, "a_verifier": 0, "a_decouper": 0, "prouve": 0}
    return {"regles": len(l), "ecarts": sum(1 for r in l if r["ecarts"]), "a_verifier": sum(r["a_verifier"] for r in l),
            "a_decouper": sum(1 for r in l if not r["verifications"]),
            "prouve": sum(1 for r in l for v in r["verifications"] if v["statut_affiche"] == "prouvé")}


_VIDES = set("le la les l un une des du de d à au aux et ou en sur pour par avec sans ne pas peut doit est sont son sa ses "
               "ce cette qui que dans après apres avant lorsque quand si lors une fois être etre "
               "the a an of to is be must can not when if after before".split())


def _mots(t: str) -> set:
    import re
    import unicodedata

    t = unicodedata.normalize("NFKD", str(t or "").casefold())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return {w for w in re.findall(r"[a-z0-9]+", t) if len(w) > 1 and w not in _VIDES}


def _rattacher_equivalentes(cahier: list[dict], proposees: list[dict], equivalences: dict) -> list[dict]:
    """Une règle proposée (Discovery, agent) qui redit une règle du cahier n'est pas une ligne de plus : elle lui est
    rattachée (« aussi proposée par »), ses vérifications la complètent. Équivalence décidée par l'agent MBT
    (« equivalences ») ou évidente : même écran, et au moins la moitié des mots qui comptent en commun."""
    par_id = {r["id"]: r for r in cahier}
    gardees = []
    for g in proposees:
        cible = par_id.get(str(equivalences.get(g["id"]) or ""))
        if not cible and g.get("ecran"):
            mg = _mots(g["texte"])
            meilleurs = sorted(((len(mg & _mots(r["texte"])) / max(1, len(mg | _mots(r["texte"]))), r) for r in cahier
                                if r.get("ecran") and r["ecran"].casefold() == g["ecran"].casefold()), key=lambda x: -x[0])
            if meilleurs and meilleurs[0][0] >= 0.4:
                cible = meilleurs[0][1]
        if cible:
            cible.setdefault("aussi", []).append({"id": g["id"], "texte": g["texte"], "source": g["source"], "statut": g["statut"]})
            cible.setdefault("ids_rattaches", []).append(g["id"])
        else:
            gardees.append(g)
    return cahier + gardees


def regles_connaissance(app: str | None = None) -> dict:
    """Le tableau de la connaissance : règles du profil ET règles textuelles déjà présentes (graphe), chacune avec ses
    vérifications élémentaires, leur statut et leur preuve. PROUVÉ se calcule : une vérification est prouvée quand un
    scénario BDD qui lui est lié est fiabilisé (runs réels réussis depuis sa dernière modification, validé). Écarts en
    tête, puis ce qui reste à vérifier. Lecture seule."""
    from atelier.discovery import carte, profil
    from atelier.generation import bdd, maintenance

    app = app or carte.app_courante()
    if not app:
        return {"regles": [], "compte": {}}
    p = profil.lire(app)
    graphe = _regles_du_graphe(app)
    from atelier.discovery.carte import slug

    par_slug = {slug(e["nom"]): e for e in p["ecrans"] if e.get("nom")}
    for r in graphe:  # écran de la carte (nom technique) -> son nom métier et son module déclarés au profil
        e = par_slug.get(slug(r["ecran"])) if r["ecran"] else None
        if e:
            r.update(ecran=e["nom"], module=r["module"] or e.get("module") or "", cible=e["nom"])
    regles = _rattacher_equivalentes([{**r, "origine": "profil"} for r in p["regles"]], graphe, p.get("equivalences") or {})
    try:
        cyc = maintenance.cycle_bdd()
        statuts_bdd = {b["cle"]: b for b in bdd.lister()}
    except Exception:  # noqa: BLE001
        cyc, statuts_bdd = {}, {}
    niveau = {c: maintenance.niveau(b, cyc.get(c)) for c, b in statuts_bdd.items()}
    contredits = {}
    try:
        for x in profil.confronter(app)["contredits"]:
            contredits[profil._norm(x["attendu"]["nom"])] = x["motif"]
    except Exception:  # noqa: BLE001
        pass
    compte = {"regles": 0, "verifications": 0, "prouve": 0, "observe": 0, "a_verifier": 0, "ecarts": 0, "sans_verification": 0}
    for r in regles:
        vs, vus_v = [], set()
        for v in p["verifications"].get(r["id"], []) + [x for i in r.get("ids_rattaches") or [] for x in p["verifications"].get(i, [])]:
            cle_v = " ".join(sorted(_mots(v["texte"])))
            if cle_v in vus_v:  # la même vérification déposée sous la règle proposée et sous celle du cahier : une fois
                continue
            vus_v.add(cle_v)
            prouve = any(niveau.get(c) == "fiabilisé" for c in v.get("scenarios") or [])
            st = "prouvé" if prouve else v["statut"]
            vs.append({**v, "statut_affiche": st,
                       "scenarios": [{"cle": c, "titre": (statuts_bdd.get(c) or {}).get("titre", c), "niveau": niveau.get(c, "inconnu")}
                                     for c in v.get("scenarios") or []],
                       "proposes": [{"cle": c, "titre": (statuts_bdd.get(c) or {}).get("titre", c), "niveau": niveau.get(c, "inconnu")}
                                    for c in v.get("proposes") or []]})
        ecart = [v["ecart"] for v in vs if v.get("ecart")]
        if r.get("ecran") and profil._norm(r["ecran"]) in contredits:
            ecart.append(contredits[profil._norm(r["ecran"])])
        val = p.get("validations_qa", {}).get(r["id"])
        valide = bool(val) and str(val.get("texte") or "") == str(r.get("texte") or "")   # énoncé changé : à revalider
        prouve_r = bool(vs) and all(v["statut_affiche"] == "prouvé" for v in vs)
        r.update(verifications=vs, ecarts=ecart,
                 a_verifier=sum(1 for v in vs if v["statut_affiche"] in ("supposé", "attendu")),
                 validation_qa=val if valide else None, a_revalider=bool(val) and not valide,
                 # prouvé (test fiabilisé) > validé (la QA l'a vu fonctionner) > statut déclaré ou observé
                 statut_affiche="prouvé" if prouve_r else "validé" if valide else r["statut"],
                 # vue (observée en Discovery, ou proposée par l'agent depuis ce qu'il a vu) mais pas encore validée ni prouvée
                 a_valider=not prouve_r and not valide and r["statut"] in ("observé", "supposé") and not ecart)
        compte["valide"] = compte.get("valide", 0) + (valide and not prouve_r)
        compte["a_valider"] = compte.get("a_valider", 0) + r["a_valider"]
        compte["regles"] += 1
        compte["verifications"] += len(vs)
        compte["prouve"] += sum(1 for v in vs if v["statut_affiche"] == "prouvé")
        compte["observe"] += sum(1 for v in vs if v["statut_affiche"] == "observé")
        compte["a_verifier"] += r["a_verifier"]
        compte["ecarts"] += bool(ecart)
        compte["sans_verification"] += not vs
        compte["liens_proposes"] = compte.get("liens_proposes", 0) + sum(len(v["proposes"]) for v in vs)
    regles.sort(key=lambda r: (not r["ecarts"], not r["a_verifier"], bool(r["verifications"]) is False, r["module"], r["ecran"], r["texte"]))
    modules = sorted({r["module"] for r in regles if r["module"]})
    return {"regles": regles, "compte": compte, "modules": modules, "types": list(profil.TYPES), "statuts": list(profil.STATUTS) + ["validé", "prouvé"],
            "ecrans": sorted({e["nom"] for e in p["ecrans"] if e.get("nom")} | {r["ecran"] for r in regles if r["ecran"]}),
            "scenarios": [{"cle": c, "titre": b.get("titre") or c, "niveau": niveau.get(c, "")} for c, b in list(statuts_bdd.items())[:400]]}


def _a_fiabiliser(liste: list, niveaux: dict, cyc: dict) -> list[dict]:
    """Tests exécutés pas encore fiabilisés (ou à reprouver) : parcours, suites, derniers résultats réels (pastilles),
    étapes du scénario (aperçu) et ce qui reste à faire. Les plus proches du but d'abord, à reprouver en tête."""
    from atelier.generation import bdd, maintenance

    try:
        from atelier.discovery import parcours_utilisateur

        noms = {}
        for p in parcours_utilisateur.lister(archives=True):
            noms[p["id"]] = p["nom"]
            if p.get("noeud"):
                noms[p["noeud"]] = p["nom"]
    except Exception:  # noqa: BLE001
        noms = {}
    out = []
    for b in liste:
        c = cyc.get(b["cle"]) or {}
        # déjà exécutés, à reprouver, ou générés dont le dernier run précède une modification (suite ou page) : à rejouer
        perime = niveaux[b["cle"]] == "généré" and any(d.get("statut") for d in c.get("detail") or [])
        if niveaux[b["cle"]] not in ("exécuté", "à reprouver") and not perime:
            continue
        try:
            sc = ((bdd.charger(b["cle"]) or {}).get("scenarios") or [{}])[0]
        except Exception:  # noqa: BLE001
            sc = {}
        detail = c.get("detail") or []
        out.append({"cle": b["cle"], "titre": b.get("titre", ""), "origine": b.get("origine", ""),
                    "parcours": noms.get(b.get("parcours") or "", "") or "Sans parcours", "suites": c.get("suites") or [],
                    "historique": (detail[0].get("historique") if detail else []) or [],
                    "etapes": [{"mot": e.get("mot", ""), "texte": e.get("texte", "")} for e in sc.get("etapes") or []][:30],
                    "manque": maintenance.manque_pour_fiabiliser(b, c), **maintenance.besoins_pour_fiabiliser(b, c)})
    out.sort(key=lambda x: (x["parcours"], not x["a_reprouver"], x["runs"], x["titre"]))
    return out[:100]


def _seuils() -> dict:
    try:
        from atelier.intelligence import gouvernance

        return gouvernance.parametres()["seuils"]
    except Exception:  # noqa: BLE001
        return {"runs_fiabilisation": 1}


def mesure_connaissance(conf: dict | None = None) -> dict:
    """Indicateurs du cahier (§ 8), tirés de l'existant, rien d'estimé : interventions humaines (décisions MBT, réponses
    aux questions de l'agent), questions tranchées d'office par le profil, questions MBT en attente, contradictions ;
    et par parcours modélisé. Lecture seule ; une source illisible compte zéro."""
    out = {"decisions_mbt": 0, "reponses_profil": 0, "questions_mbt_en_attente": 0, "questions_agent": 0,
           "questions_agent_ouvertes": 0, "contradictions": len((conf or {}).get("contredits") or []), "parcours": []}
    try:
        from atelier.integrations import questions_agent

        qs = questions_agent.lister(limite=100000)
        out["questions_agent"] = sum(1 for q in qs if q.get("statut") == "répondue")
        out["questions_agent_ouvertes"] = sum(1 for q in qs if q.get("statut") == "ouverte")
    except Exception:  # noqa: BLE001
        pass
    try:
        from atelier.domain import comportement as cm
        from atelier.intelligence import mbt

        for x in mbt.modeles():
            m = cm.charger(x["id"]) or {}
            if not m.get("transitions") and not m.get("conditions"):
                continue
            humaines = sum(1 for h in m.get("historique_validations") or [] if h.get("element") != "modèle"
                           and h.get("auteur") not in AUTEURS_MACHINE)
            profil_ = sum(1 for c in ("transitions", "conditions", "etats") for e in (m.get(c) or {}).values()
                          if "profil de l'application" in (e.get("valide_par"), e.get("rejete_par")))
            attente = len(mbt.points_a_confirmer(m, [], list(m.get("transitions") or {})))
            out["decisions_mbt"] += humaines
            out["reponses_profil"] += profil_
            out["questions_mbt_en_attente"] += attente
            out["parcours"].append({"modele": x["id"], "nom": m.get("nom") or x["id"], "decisions": humaines, "par_le_profil": profil_,
                                    "en_attente": attente})
    except Exception:  # noqa: BLE001
        pass
    out["interventions"] = out["decisions_mbt"] + out["questions_agent"]
    out["parcours"].sort(key=lambda r: -r["en_attente"])
    return out


def connaissance_application() -> dict:
    """Page « Connaissance de l'application » : le fil conducteur en trois étapes — Décrire (le profil), Confronter
    (écrans attendus face aux écrans observés), Fiabiliser (où en sont les tests : générés, exécutés, validés). Lecture
    seule."""
    from atelier.discovery import carte, profil
    from atelier.generation import bdd, maintenance

    app = carte.app_courante()
    cfg = carte.config_app(app) if app else {}
    p = profil.lire(app) if app else {"ecrans": [], "donnees": [], "regles": [], "technique": ""}
    conf = profil.confronter(app) if app else {"confirmes": [], "contredits": [], "non_vus": [], "nouveaux": []}
    try:
        cyc = maintenance.cycle_bdd()
    except Exception:  # noqa: BLE001 — dépôt illisible : pas d'avancement des tests
        cyc = {}
    liste = bdd.lister()
    niveaux = {b["cle"]: maintenance.niveau(b, cyc.get(b["cle"])) for b in liste}
    tests = {"bdd": len(liste), "valides": sum(1 for b in liste if b.get("statut") == "validé"),
             "generes": sum(1 for n in niveaux.values() if n != "conçu"),
             "executes": sum(1 for n in niveaux.values() if n in ("exécuté", "fiabilisé")),
             "fiabilises": sum(1 for n in niveaux.values() if n == "fiabilisé"),
             "a_reprouver": sum(1 for n in niveaux.values() if n == "à reprouver"),
             "valides_qa": sum(1 for b in liste if (cyc.get(b["cle"]) or {}).get("etat") == "Validé"),
             # les tests exécutés pas encore fiabilisés, avec ce qui leur manque (le plus proche du but d'abord)
             "a_fiabiliser": _a_fiabiliser(liste, niveaux, cyc)}
    decrit = sum(bool(p[k]) for k in ("ecrans", "donnees", "regles", "technique"))
    return {"application": {"slug": app or "", "nom": cfg.get("nom") or app or "", "type": cfg.get("type") or ""},
            "profil": p, "confrontation": conf, "tests": tests, "mesure": mesure_connaissance(conf),
            "seuils": _seuils(),
            "etapes": {"decrire": decrit, "confronter": len(conf["confirmes"]) + len(conf["contredits"]), "fiabiliser": tests["executes"]}}
