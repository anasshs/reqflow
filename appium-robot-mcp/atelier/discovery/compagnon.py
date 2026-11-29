"""Compagnon de session : pendant que l'automaticien teste un parcours à la main (Discovery), l'atelier lui dit en direct,
pour l'écran affiché, ce qu'il reste à faire pour que le parcours soit complet. Aucune IA, aucun coût, relu à chaque
changement d'écran :

- boutons jamais touchés depuis cet écran (ni par une session, ni par un run de tests) : des branches du parcours encore
  inconnues du graphe et du MBT ; les actions sensibles (paiement, validation, suppression…) sont signalées, jamais
  proposées comme à essayer ;
- vérifications proposées : le titre de l'écran, ses libellés fixes (présence ou texte), et ses valeurs qui changent
  (montant, solde, date : vérifiées comme données du jeu, jamais en littéral) — sauf celles déjà faites dans la session ;
- écrans du parcours pas encore visités pendant cette session ; résultat attendu du parcours (condition d'arrêt) ;
- questions de l'agent en attente de réponse (fil de l'agent, sans arrêter la session).

Les questions de l'agent restent le canal de l'IA en parallèle (questions_agent) : le compagnon les fait remonter ici."""
from __future__ import annotations

import json
import re

_CONTENEURS = re.compile(r"(Layout|ViewGroup|FrameLayout|RecyclerView|ScrollView|ViewPager|^View$|ComposeView|WebView)$")
_ID = re.compile(r"id/([A-Za-z0-9_]+)")
_TECHNIQUE = re.compile(r"^[a-z][A-Za-z0-9_]*$")  # libellé = identifiant (containerLogin, nav_host_fragment)
MAX = 8


def _ids_locator(loc: str) -> set[str]:
    return set(_ID.findall(loc or "")) | ({loc.split("=", 1)[1]} if (loc or "").startswith("accessibility_id=") else set())


def _ids_element(el: dict) -> set[str]:
    out: set[str] = set()
    for locs in (el.get("locators") or {}).values():
        for loc in locs or []:
            out |= _ids_locator(loc)
    return out


def _utile(el: dict) -> bool:
    """Élément que l'utilisateur voit et touche : pas un conteneur de mise en page au libellé technique."""
    classe = " ".join((el.get("classes") or {}).values())
    lib = str(el.get("libelle") or "")
    if el.get("type") in ("champ", "case", "lien", "onglet"):
        return True
    if _CONTENEURS.search(classe) and (not lib or _TECHNIQUE.match(lib)):
        return False
    return bool(lib) and not (_TECHNIQUE.match(lib) and "_" in lib)


def _actions_session(tl: list[dict]) -> set[str]:
    """Identifiants touchés pendant la session (événements « action »)."""
    out: set[str] = set()
    for e in tl:
        if e.get("type") != "action":
            continue
        m = re.match(r"^\w+ (\{.*\})$", e.get("detail") or "")
        if m:
            try:
                out |= _ids_locator(json.loads(m.group(1)).get("locator") or "")
            except ValueError:
                pass
    return out


def conseils(sid: str) -> dict:
    """{ecran, a_toucher, sensibles, verifications, deja_verifie, parcours: {a_visiter, visites, resultat_attendu},
    questions} pour l'écran affiché dans la session."""
    from atelier.discovery import carte, classement, sessions_discovery

    s = sessions_discovery._lire(sid)
    tl = sessions_discovery.timeline(sid)
    courant = next((e["ecran"] for e in reversed(tl) if e.get("ecran")), "")
    out = {"session": sid, "statut": s["statut"], "ecran": None, "a_toucher": [], "sensibles": [], "verifications": [],
           "deja_verifie": [], "parcours": None, "questions": _questions()}
    pid = s["config"].get("parcours")
    visites = []
    for eid in dict.fromkeys(e["ecran"] for e in tl if e.get("ecran")):
        try:
            visites.append(carte.ecran(eid)["id"])
        except KeyError:
            visites.append(eid)
    if pid:
        try:
            from atelier.discovery import parcours_utilisateur as pu

            p = pu._lire(pid)
            noms = {}
            for eid in p.get("ecrans") or []:
                try:
                    x = carte.ecran(eid)  # identifiant résolu (écran fusionné depuis)
                except KeyError:
                    continue
                noms[x["id"]] = x.get("titre") or x.get("nom") or eid
            out["parcours"] = {"id": pid, "nom": p.get("nom", ""), "resultat_attendu": p.get("resultat_attendu", ""),
                               "visites": len([e for e in visites if e in noms]), "total": len(noms),
                               "a_visiter": [{"id": k, "nom": v} for k, v in noms.items() if k not in visites][:MAX]}
        except (KeyError, ValueError):
            pass
    if not courant:
        return out
    try:
        e = carte.ecran(courant)
    except KeyError:
        return out
    out["ecran"] = {"id": e["id"], "nom": e.get("nom", ""), "titre": e.get("titre", ""), "module": e.get("module", "")}
    touches = _actions_session(tl)
    for t in carte.transitions():
        if t.get("de") == e["id"]:
            a = t.get("action") or {}
            touches |= _ids_locator(a.get("locator") or "")
            if a.get("cle"):
                touches.add(a["cle"])
    regles = classement.regles()
    plat = s["config"].get("plateforme") or "android"
    loc = lambda el: next(iter(((el.get("locators") or {}).get(plat) or [])), "")  # noqa: E731
    faites = [a for a in s.get("assertions") or [] if a.get("ecran") == e["id"]]
    deja = {str(a.get("element") or "").strip().lower() for a in faites}
    out["deja_verifie"] = [{"element": a.get("element"), "mode": a.get("mode"), "variable": a.get("variable", "")} for a in faites]
    from atelier.discovery.parsing import donnee_probable

    for cle, el in (e.get("elements") or {}).items():
        if not _utile(el):
            continue
        lib = str(el.get("libelle") or cle)
        if donnee_probable(lib) or (el.get("variable") and not _ids_element(el)):
            continue  # ligne de données (opération, bénéficiaire) : ni bouton à essayer ni libellé à vérifier
        c = classement.classer({"key": cle, "libelle": lib, "type": el.get("type") or "bouton"}, r=regles)
        ids = _ids_element(el)
        clicable = el.get("type") in ("bouton", "lien", "onglet", "case")
        if clicable and not (ids & touches or cle in touches):
            (out["sensibles"] if c["classe"] in ("sensitive", "forbidden") else out["a_toucher"]).append(
                {"cle": cle, "libelle": lib, "type": el.get("type"), "raison": c.get("raison", "") if c["classe"] != "safe" else ""})
        if lib.lower() in deja or el.get("type") == "champ":
            continue
        if el.get("variable"):  # valeur qui change (montant, date…) : vérifiée comme donnée
            out["verifications"].append({"cle": cle, "libelle": lib, "mode": "texte", "locator": loc(el),
                                         "pourquoi": "valeur variable : vérifiée comme donnée du jeu"})
        elif (el.get("type") == "texte" or not clicable) and not _TECHNIQUE.match(lib):  # « ivLogo » : pas un texte affiché
            out["verifications"].append({"cle": cle, "libelle": lib, "mode": "texte", "locator": loc(el), "pourquoi": "libellé fixe de l'écran"})
    titre = (e.get("titre") or "").strip()
    porteur = next((el for el in (e.get("elements") or {}).values() if str(el.get("libelle") or "").strip() == titre), None)
    if titre and titre.lower() not in deja and porteur:
        out["verifications"].insert(0, {"cle": "", "libelle": titre, "mode": "texte", "locator": loc(porteur),
                                        "pourquoi": "titre de l'écran : prouve qu'on y est"})
    out["verifications"] = [v for v in out["verifications"] if v.get("locator")]  # vérifiable d'un clic seulement
    for cle_liste in ("verifications", "a_toucher"):  # un même libellé une seule fois
        vus: set[str] = set()
        out[cle_liste] = [x for x in out[cle_liste] if not (" ".join(x["libelle"].split()).lower() in vus or vus.add(" ".join(x["libelle"].split()).lower()))]
    out["a_toucher"] = out["a_toucher"][:MAX]
    out["sensibles"] = out["sensibles"][:MAX]
    out["verifications"] = out["verifications"][:MAX]
    return out


def _questions() -> list[dict]:
    try:
        from atelier.integrations import questions_agent

        return [{"id": q["id"], "demande": q.get("demande", ""), "question": q.get("question", "")[:300]} for q in questions_agent.lister(ouvertes=True, limite=5)]
    except Exception:  # noqa: BLE001 — le compagnon n'échoue jamais pour une question illisible
        return []
