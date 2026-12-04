"""Discovery piloté par un agent (Cursor ou Claude via le MCP) : ce que l'agent comprend de l'application est déposé
dans le Knowledge Graph sous forme de **propositions** (déduites, à valider), avec leur provenance (agent, session).

- nom_ecran        : nom métier et module proposés pour un écran (appliqués seulement à la validation) ;
- fonctionnalite, parcours : nœud relié à l'écran (le nœud « contient » l'écran) ;
- regle, action, role, entite : nœud relié à l'écran (l'écran « contient » le nœud) ;
- lien_exigence    : l'exigence Jira « impacte » l'écran (clé présente dans la copie locale).

Les actions de l'agent sur le device pendant une session Discovery passent par le classement des actions
(classement.py) : interdites et sensibles refusées (la confirmation d'une action sensible est humaine, dans la
fenêtre Discovery), contrôlées selon l'environnement de la session ; les comportements observés sont enregistrés.
Hors session Discovery, les outils MCP gardent leur comportement historique (construction de tests).
"""
from __future__ import annotations

import re
from datetime import datetime

NATURES = ("nom_ecran", "fonctionnalite", "parcours", "regle", "action", "role", "entite", "lien_exigence")
CONTIENT_ECRAN = ("fonctionnalite", "parcours")
AGENTS = ("cursor", "claude_code", "claude", "ia", "automaticien")



def _autorisees(s: dict | None) -> list[str]:
    """Actions autorisées par le cadrage du parcours de la session (vide sans parcours)."""
    try:
        from atelier.discovery import parcours_utilisateur

        return parcours_utilisateur.actions_autorisees_session(s)
    except Exception:  # noqa: BLE001 — parcours illisible : aucune autorisation en plus
        return []

def _slug(t: str) -> str:
    from atelier.discovery import carte

    return carte.slug(t, 50)


def _contexte(agent: str) -> tuple[str, str]:
    from atelier.discovery import sessions_discovery

    s = sessions_discovery.active()
    sid = s["id"] if s else ""
    nom = {"cursor": "Cursor", "claude_code": "Claude Code", "claude": "Claude Desktop", "ia": "IA", "automaticien": "Automaticien"}.get(agent, agent)
    return sid, f"{nom} (MCP)" + (f" · session {sid}" if sid else "")


def proposer(nature: str, libelle: str, ecran: str = "", description: str = "", module: str = "", exigence: str = "",
             agent: str = "cursor") -> dict:
    """Dépose une proposition de l'agent ; rien n'est validé ni appliqué sans décision humaine."""
    from atelier.discovery import carte, sessions_discovery
    from atelier.domain import declarations

    if nature not in NATURES:
        raise ValueError(f"Nature : {', '.join(NATURES)}.")
    agent = agent if agent in AGENTS else "cursor"
    libelle = (libelle or "").strip()
    if not libelle and nature != "lien_exigence":
        raise ValueError("Libellé obligatoire.")
    type_noeud = nature
    if nature == "regle":  # une idée de test ou une question est refusée ; une anomalie constatée n'est pas une règle
        from atelier.discovery import redaction_regles

        if redaction_regles.nature_proposee(libelle, description) == "anomalie":
            type_noeud = "bug"
    sid, source = _contexte(agent)
    e = carte.ecran(ecran) if ecran else None
    if nature in ("nom_ecran", "lien_exigence") and not e:
        raise ValueError("Écran obligatoire (identifiant ou nom de la carte).")
    nid_ecran = f"ecran:{e.get('nom') or e['id']}" if e else ""
    out = {"nature": nature, "statut": "à valider", "source": source}

    if nature == "nom_ecran":
        props = e.setdefault("propositions_nom", [])
        if not any(p["nom"] == carte.slug(libelle) and p.get("module", "") == module for p in props):
            props.append({"nom": carte.slug(libelle), "module": module, "description": description[:300], "source": source,
                          "date": datetime.now().isoformat(timespec="seconds")})
            carte._save_ecran(e)
        out.update(ecran=e["id"], nom=carte.slug(libelle), module=module)
    elif nature == "lien_exigence":
        from atelier.intelligence import patrimoine_xray

        cle = (exigence or libelle).strip().upper()
        from atelier.discovery import parcours_utilisateur

        x = parcours_utilisateur._exigences_locales().get(cle)
        if not x:
            raise KeyError(f"Exigence {cle} absente de la copie locale Jira et des US suivies : synchroniser ou récupérer l'US d'abord.")
        r = declarations.ajouter_relation(f"{x['type']}:{cle}", nid_ecran, "impacte", auteur="ia", source=source)
        out.update(id=r["id"])
    else:
        nid = f"bug:obs-{_slug(libelle)}" if type_noeud == "bug" else f"{nature}:{_slug(libelle)}"
        props = {"origine": agent, "session": sid, "source_libelle": source, "ecran": e["id"] if e else ""}
        if type_noeud == "bug":
            props.update(qualification="anomalie constatée en Discovery, à qualifier", proposee_comme="regle")
            out["nature"] = "anomalie"
            out["note"] = "Comportement anormal : déposé comme anomalie à qualifier, pas comme règle."
        try:
            declarations.ajouter_noeud(nid, type_noeud, libelle[:150], description=description[:1000], proprietes=props,
                                       auteur="ia")
        except FileExistsError:
            pass  # déjà proposé : on ajoute seulement le lien à l'écran
        if type_noeud == "bug":  # une anomalie constatée est une alerte à trancher par la QA (menu Alertes)
            try:
                from atelier.intelligence import alertes

                alertes.signaler(libelle, description, ecran=(e.get("nom") or e["id"]) if e else "", preuve=source,
                                 par=source.split(" (")[0])
            except Exception:  # noqa: BLE001 — l'anomalie reste au graphe même si les alertes sont illisibles
                pass
        if e:
            de, vers = (nid, nid_ecran) if nature in CONTIENT_ECRAN or type_noeud == "bug" else (nid_ecran, nid)
            try:
                declarations.ajouter_relation(de, vers, "concerne" if type_noeud == "bug" else "contient", auteur="ia", source=source)
            except (PermissionError, ValueError):
                pass
        out.update(id=nid)
    if sid:
        sessions_discovery._evenement(sid, {"type": "proposition", "detail": f"{source} · {nature} : {libelle or exigence}"[:300],
                                            "ecran": e["id"] if e else ""})
    return out


def propositions(session: str = "") -> list[dict]:
    """Propositions à valider (déposées par un agent ou déduites des observations), filtrables par session."""
    from atelier.discovery import carte
    from atelier.domain import declarations

    d = declarations.charger()
    out = []
    for nid, n in d["noeuds"].items():
        p = n.get("proprietes") or {}
        if n.get("statut") == "à valider" and (not session or p.get("session") == session):
            out.append({"id": nid, "objet": "noeud", "type": n["type"], "libelle": n["libelle"], "source": p.get("source_libelle") or n.get("provenance"),
                        "ecran": p.get("ecran", "")})
    g = None
    for rid, r in d["relations"].items():
        if r.get("statut") == "à valider" and (not session or session in (r.get("source") or "")):
            from atelier.discovery import intelligence_app

            if g is None:
                try:
                    from atelier.discovery import connaissance

                    g = connaissance.construire()
                except Exception:  # noqa: BLE001 — graphe illisible : les identifiants restent affichés
                    g = False
            rel = intelligence_app.relation_lisible(r["de"], r["type"], r["vers"], g or None) if g else None
            out.append({"id": rid, "objet": "relation", "type": rel["verbe"] if rel else r["type"],
                        "libelle": rel["phrase"] if rel else f"{r['de']} — {r['type']} → {r['vers']}", "relation": rel, "source": r.get("source", "")})
    try:
        for e in carte.ecrans() if carte.app_courante() else []:
            for p in e.get("propositions_nom") or []:
                if not session or session in p.get("source", ""):
                    out.append({"id": f"nom:{e['id']}:{p['nom']}", "objet": "nom_ecran", "type": "nom_ecran", "ecran": e["id"],
                                "libelle": f"{e.get('nom') or e.get('titre') or e['id']} → {p['nom']}" + (f" (module {p['module']})" if p.get("module") else ""),
                                "source": p.get("source", "")})
    except Exception:  # noqa: BLE001
        pass
    return out


def decider(pid: str, valider: bool, motif: str = "") -> dict:
    """Décision humaine sur une proposition : nœud / relation (validation ou rejet définitif), nom d'écran (appliqué)."""
    from atelier.discovery import carte

    if pid.startswith("nom:"):
        _, eid, nom = pid.split(":", 2)
        e = carte.ecran(eid)
        p = next((p for p in e.get("propositions_nom") or [] if p["nom"] == nom), None)
        if not p:
            raise KeyError("Proposition de nom inconnue.")
        e["propositions_nom"] = [x for x in e["propositions_nom"] if x is not p]
        carte._save_ecran(e)
        if valider:
            carte.renommer(eid, p["nom"], p.get("module") or None)
        return {"id": pid, "valide": valider}
    from atelier.discovery import espaces

    if valider:
        espaces.valider(pid)
    else:
        espaces.rejeter(pid, motif or "rejeté pendant la Discovery")
    return {"id": pid, "valide": valider}


def ecran_courant(ia_suggestions: bool = False) -> dict:
    """Pour l'agent : écran courant (carte), ses éléments avec leur classe et l'autorisation dans la session, les
    actions sûres jamais essayées et les pistes de la carte, les propositions de nom déjà faites."""
    from atelier.discovery import assistance, classement, comportements, session, sessions_discovery
    from atelier.discovery.observation import carte_active, dernier_ecran_frais, observer

    if not session.plateforme() or not carte_active():
        raise RuntimeError("Aucun device ni navigateur, ou aucune application : start_session puis map_select_app.")
    s = sessions_discovery.active()
    env = (s or {}).get("config", {}).get("environnement", "")
    mobile = not session.is_web()
    frais = dernier_ecran_frais() if mobile else None  # écran stabilisé que le geste précédent vient de relire
    if frais and frais[0]:
        els, obs = frais
    else:
        els = session.current_elements(150)
        obs = observer(els)
    r = classement.regles()
    aut = _autorisees(s)  # lu une fois pour tout l'écran
    elements = []
    for el in els:
        # ce que l'agent peut faire ici : classe et autorisation pour l'environnement de la session et pour l'agent
        # (sinon il lirait « interdit » / « confirmation requise » là où son action serait acceptée)
        c = classement.classer(el, r=r, environnement=env, autorisees=aut)
        a = classement.autorise(el, "guidee", env, False, None, agent=True, autorisees=aut) if s else \
            {"autorise": True, "motif": "hors session Discovery"}
        elements.append({"cle": el["key"], "type": el.get("type"), "libelle": el.get("libelle", ""), "locator": (el.get("locators") or [""])[0],
                         "classe": c["classe"], "autorise": bool(a.get("autorise")), "motif": a.get("motif", "")})
    sug = assistance.suggerer(els, obs, session.etat["platform"], ia=ia_suggestions)
    from atelier.discovery import carte

    e = carte.ecran(obs["id"]) if obs else {}
    return {"session": {"id": s["id"], "statut": s["statut"], "environnement": env, "mode": s["config"]["mode"],
                        "perimetre": sug.get("perimetre")} if s else None,
            "ecran": {"id": obs.get("id"), "nom": obs.get("nom") or "", "titre": obs.get("titre") or "", "nouveau": obs.get("nouveau", False),
                      "module": e.get("module", ""), "propositions_nom": e.get("propositions_nom", [])} if obs else None,
            "elements": elements, "textes": [t for t in comportements.messages(els if mobile else comportements.etat_ecran())][:20],
            "a_essayer": [{"cle": x["cle"], "libelle": x["libelle"], "locator": x["locator"]} for x in sug["suggestions"]],
            "pistes": sug["pistes"]}


def action_mcp(nom: str, locator: str, fn, affiche: str = ""):
    """Action de l'agent (tap, type_text), toujours classée côté serveur (V2, phase 0 bis) :
    - hors session Discovery : liste rouge et actions sensibles refusées ; navigation et saisie (contrôlée) permises ;
    - pendant une session : autorisée selon l'environnement de la session, puis comportements observés."""
    from atelier.discovery import classement, comportements, session, sessions_discovery
    from atelier.discovery.observation import lecture_partagee, observer

    with lecture_partagee() as lu:  # une lecture de l'écran avant le geste et une après, partagées avec la carte
        return _action_mcp(nom, locator, fn, affiche, lu, classement, comportements, session, sessions_discovery, observer)


def _action_mcp(nom, locator, fn, affiche, lu, classement, comportements, session, sessions_discovery, observer):
    mobile = not session.is_web()  # web : etat_ecran ajoute les textes affichés, la carte ne lit que les éléments
    s = sessions_discovery.active()
    if not s or s["statut"] != "En cours":
        try:
            ecran_ = comportements.etat_ecran()
            if mobile and ecran_:
                lu["avant_els"] = ecran_
                lu["avant_obs"] = observer(ecran_)
        except Exception:  # noqa: BLE001 — écran illisible : classement sur le seul locator
            ecran_ = []
            lu.clear()
        el = next((e for e in ecran_ if locator in (e.get("locators") or [])), None) or {"key": re.sub(r"\W+", "_", locator)[:60], "libelle": "", "type": "element"}
        if nom == "type_text":
            el = {**el, "type": "champ"}
        try:  # hors session : les actions autorisées par les parcours de l'application (automatisation de leurs tests)
            from atelier.discovery import parcours_utilisateur

            aut = parcours_utilisateur.actions_autorisees_application()
        except Exception:  # noqa: BLE001
            aut = []
        # recette « sans restriction » : l'agent qui automatise ou vérifie un test agit aussi sans restriction
        v = classement.autorise(el, "guidee", classement.environnement_hors_session(), False, None, agent=True, autorisees=aut)
        if not v["autorise"]:
            raise PermissionError(f"Action refusée (hors session Discovery) : {v.get('motif') or 'non autorisée'} "
                                  "Pour une action sensible, démarrer une session Discovery sur un environnement autorisé.")
        return fn()
    avant = comportements.etat_ecran()
    el = next((e for e in avant if locator in (e.get("locators") or [])), None) or {"key": re.sub(r"\W+", "_", locator)[:60], "libelle": "", "type": "element"}
    if nom == "type_text":
        el = {**el, "type": "champ"}
    interdite = sessions_discovery._interdite_session(s, el)
    v = {"autorise": False, "classe": "forbidden", "motif": f"action interdite pour la session (« {interdite} »)"} if interdite else \
        classement.autorise(el, "guidee", s["config"].get("environnement", ""), False, s["config"]["app"], agent=True,
                            autorisees=_autorisees(s))
    if not v["autorise"]:
        motif = v.get("motif") or "action refusée"
        sessions_discovery._evenement(s["id"], {"type": "refus", "detail": f"agent · {el.get('libelle') or el.get('key')} : {motif}"[:300]})
        raise PermissionError(f"Discovery {s['id']} : {motif}")
    if s["config"].get("mode") == "assistee":  # « L'IA navigue, je confirme » : l'action attend l'accord de l'automaticien
        sessions_discovery.demander_confirmation(s, nom, el, locator, affiche)
    obs_avant = observer([e for e in avant if e.get("key")])
    ecran_avant = (obs_avant or {}).get("id")
    if mobile and avant and s["config"].get("mode") != "assistee":  # après une attente de confirmation : relire
        lu["avant_els"], lu["avant_obs"] = avant, obs_avant
    if v.get("par_agent"):  # trace de chaque action sensible faite par l'agent
        a = v.get("autorisation") or {}
        sessions_discovery._evenement(s["id"], {"type": "sensible_agent", "detail": f"agent · {el.get('libelle') or el.get('key')} "
                                                f"(autorisé sur {s['config'].get('environnement')} par {a.get('par', '?')} le {str(a.get('date', ''))[:10]})"[:300]})
    res = fn()
    try:
        if mobile and "apres_els" in lu:  # écran stabilisé relu par la carte après le geste
            apres, obs = lu["apres_els"], lu.get("apres_obs") or {}
        else:
            apres = comportements.etat_ecran()
            obs = observer([e for e in apres if e.get("key")]) or {}
        comps = comportements.comparer(avant, apres, el.get("libelle") or el.get("key"))
        if obs.get("id") != ecran_avant:
            comps = [c for c in comps if c["type"] == "message"]
        for c in comps[:20]:
            sessions_discovery._evenement(s["id"], {"type": "comportement", "detail": f"{c['type'].replace('_', ' ')} : {c['detail']}", "ecran": obs.get("id")})
        comportements.proposer_regles(comps, obs.get("nom") or obs.get("id", ""))
    except Exception:  # noqa: BLE001 - l'observation ne fait jamais échouer l'action
        pass
    return res



# --------------------------------------------------------------------------- noms des écrans, en une fois
_TITRES_VIDES = {"", "annuler", "retour", "ok", "hello", "bonjour", "menu", "accueil", "fermer", "valider", "suivant", "ios", "android"}


def _plus_proche(e: dict, candidats: list[dict]) -> str:
    """Nom de l'écran nommé le plus ressemblant (clés d'éléments communes, au moins la moitié), sinon « »."""
    import re

    def structure(x):  # éléments de structure : sans les lignes de liste numérotées ni les textes affichés (contenu variable)
        return {re.sub(r"_\d+$", "", k) for k in (x.get("elements") or {}) if not k.startswith("texte_")}

    cles = structure(e)
    meilleur, score = "", 0.0
    for c in candidats:
        autres = structure(c)
        s = len(cles & autres) / len(cles | autres) if cles | autres else 0.0
        if s > score:
            meilleur, score = c["nom"], s
    return meilleur if score >= 0.5 or (len(candidats) == 1 and not cles) else ""


def noms_ecrans() -> list[dict]:
    """Un nom pour chaque écran qui n'a que son identifiant technique (e_…), selon son rôle :
    1. le nom proposé par l'agent pendant le déroulé (il a vu l'écran dans son parcours) ;
    2. sinon le titre de l'écran (hors titres sans sens : « Annuler », « Hello », nom du client…) ;
    le module est celui proposé, sinon celui de l'écran d'où l'on vient. Un nom déjà porté par un autre écran
    signale le même écran probable (fusion, jamais faite sans être cochée). Rien n'est appliqué ici."""
    from collections import Counter

    from atelier.discovery import carte

    tous = carte.ecrans()
    par_id = {e["id"]: e for e in tous}
    nommes = {e["nom"]: e for e in tous if e.get("nom")}
    titres_nommes = Counter((e.get("titre") or "").strip().lower() for e in nommes.values())
    venant_de: dict = {}
    for t in carte.transitions():
        venant_de.setdefault(t["vers"], []).append(t["de"])
    out, pris = [], {}
    # nom choisi par l'agent pour un titre donné (unique) : les écrans de même titre sans proposition le rejoignent
    par_titre: dict = {}
    for e in tous:
        if not e.get("nom") and e.get("propositions_nom") and (e.get("titre") or "").strip():
            par_titre.setdefault(e["titre"].strip().lower(), set()).add(e["propositions_nom"][0]["nom"])
    for e in sorted(tous, key=lambda x: not x.get("propositions_nom")):  # les noms de l'agent d'abord
        if e.get("nom"):
            continue
        titre = (e.get("titre") or "").strip()
        props = e.get("propositions_nom") or []
        module = ""
        if props:
            nom, source, module = props[0]["nom"], f"proposé par l'agent ({props[0].get('source', '')})", props[0].get("module", "")
        elif titre.lower() not in _TITRES_VIDES and len(titre) > 2:
            nom, source = carte.slug(titre), "titre de l'écran"
        else:
            nom, source = "", ""
        if not module:
            mods = Counter(par_id[d].get("module") for d in venant_de.get(e["id"], []) if d in par_id and par_id[d].get("module"))
            module = mods.most_common(1)[0][0] if mods else ""
        fusion = ""
        if nom in nommes:
            fusion = nom
        elif nom in pris:
            fusion = pris[nom]
        elif not props and len(par_titre.get(titre.lower(), ())) == 1:
            fusion = next(iter(par_titre[titre.lower()]))
        elif not props and titre:  # même titre qu'un écran déjà nommé et mêmes éléments : même écran probable
            fusion = _plus_proche(e, [x for x in nommes.values() if (x.get("titre") or "").strip().lower() == titre.lower()])
        if nom and not fusion:
            pris[nom] = nom
        out.append({"ecran": e["id"], "titre": titre, "nom": fusion or nom, "module": module, "source": source,
                    "fusion_avec": fusion, "elements": len(e.get("elements") or {}),
                    "autres_propositions": [p["nom"] for p in props[1:]]})
    return out


def appliquer_noms(choix: list[dict]) -> dict:
    """Décision humaine en une fois : chaque {ecran, nom, module} cochée est appliquée (un nom déjà porté fusionne les
    deux écrans, comme un renommage). Les propositions de nom de ces écrans sont soldées."""
    from atelier.discovery import carte, connaissance

    faits, fusions, erreurs = 0, 0, []
    for c in choix or []:
        nom = carte.slug(str(c.get("nom") or ""))
        if not nom:
            continue
        try:
            e = carte.ecran(c["ecran"])
            if e.get("propositions_nom"):
                e["propositions_nom"] = []
                carte._save_ecran(e)
            existe = any(x.get("nom") == nom and x["id"] != e["id"] for x in carte.ecrans())
            carte.renommer(e["id"], nom, c.get("module") or None)
            faits += 1
            fusions += existe
        except Exception as ex:  # noqa: BLE001 — un écran disparu n'empêche pas les autres
            erreurs.append(f"{c.get('ecran')} : {ex}")
    connaissance.vider_cache()
    return {"nommes": faits, "fusionnes": fusions, "erreurs": erreurs}
