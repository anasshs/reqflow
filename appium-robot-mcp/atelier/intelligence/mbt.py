"""Model-Based Testing : construction du modèle comportemental et moteur d'exploration (cahier MBT, § 5 à 9, 13 à 15).

Tout ce module est DÉTERMINISTE (aucun appel d'IA) : construction depuis le Knowledge Graph, la Discovery, les critères
d'acceptation et les règles ; exploration des chemins ; stratégies de couverture ; couverture comportementale ; impact
entre versions ; préparation à l'automatisation. L'IA n'intervient que par `proposer_ia` (propositions à valider).

Le modèle est stocké par atelier/domain/comportement.py ; un chemin devient un scénario BDD par
atelier/generation/mbt_bdd.py (référentiel et éditeur BDD existants).
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import deque

from atelier.domain import comportement as cm

STRATEGIES = {
    "etats": ("Couverture des états", "Chaque état est visité au moins une fois."),
    "transitions": ("Couverture des transitions", "Chaque transition est parcourue au moins une fois."),
    "paires": ("Couverture des paires de transitions", "Chaque enchaînement de deux transitions consécutives est vérifié."),
    "conditions": ("Couverture des conditions", "Chaque issue (vraie, fausse) de chaque condition métier est vérifiée."),
    "chemins": ("Couverture des chemins", "Les chemins possibles d'un état initial à un état final (boucles limitées)."),
    "critiques": ("Chemins critiques (orientée risque)", "Les chemins au plus fort risque métier : opérations sensibles, engagements, refus, priorités."),
}
LIMITES_DEFAUT = {"profondeur": 12, "chemins": 40, "transitions_par_scenario": 10, "passages_boucle": 1}
POIDS_PRIORITE = {"haute": 3, "normale": 1, "basse": 0}
NEGATIF = re.compile(r"(?i)\b(refus|rejet|interdit|invalide|erron|erreur|impossible|bloqu|insuffisant|dépass|depass|ne\s+\w+\s+pas|n'est pas|incorrect|échec|echec|manquant)")
MOTS_VIDES = {"le", "la", "les", "de", "des", "du", "un", "une", "et", "ou", "je", "il", "elle", "sur", "dans", "pour", "par", "avec", "que",
              "qui", "est", "sont", "son", "sa", "ses", "au", "aux", "en", "à", "l", "d", "on", "se", "si", "lorsque", "quand", "alors", "doit"}
_CACHE: dict = {}
_ACTUALISATION: dict = {}  # dernière actualisation des modèles (empreinte du projet, évolutions)


def _mots(t: str) -> set:
    import unicodedata

    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return {m for m in re.findall(r"[a-z0-9]+", t) if m not in MOTS_VIDES and len(m) > 2}


def _h(*parts) -> str:
    return hashlib.blake2b("|".join(map(str, parts)).encode(), digest_size=5).hexdigest()


def _graphe(g=None):
    if g is not None:
        return g
    from atelier.discovery import connaissance
    from atelier.domain import memo

    # dans une portée (un affichage de l'onglet MBT) : un seul graphe pour tous les cas, que le MBT ne modifie pas
    return memo.memoiser(("mbt_graphe",), connaissance.construire)


# =========================================================================== périmètres
NOMS_PERIMETRE = {"application": "Application", "module": "Module", "fonctionnalite": "Fonctionnalité", "parcours": "Parcours",
                  "user_story": "User Story", "ecran": "Écran", "regle": "Règle métier"}


# =========================================================================== application du projet
def _app_courante() -> tuple[str, str]:
    """(slug, nom) de l'application active du projet ; (« », « ») sans application."""
    try:
        from atelier.discovery import carte

        s = carte.app_courante() or ""
        return s, (carte.config_app(s).get("nom") or s) if s else ""
    except Exception:  # noqa: BLE001
        return "", ""


def _ecrans_app(slug: str = "") -> set:
    """Écrans (« ecran:<id> ») de la carte d'une application (l'active par défaut)."""
    try:
        from atelier.discovery import carte

        return {f"ecran:{x}" for e in carte.ecrans(slug or None) for x in (e.get("id"), e.get("nom")) if x}
    except Exception:  # noqa: BLE001
        return set()


def _parcours_app(slug: str = "") -> set:
    """Parcours utilisateur (PU-…) préparés pour une application (l'active par défaut), noms de nœud compris (parcours:…)."""
    try:
        from atelier.discovery import carte, parcours_utilisateur

        s = slug or carte.app_courante() or ""
        return {x for p in parcours_utilisateur._tous(s) for x in (p.get("id"), p.get("noeud")) if x} if s else set()
    except Exception:  # noqa: BLE001
        return set()


def application_du_modele(m: dict) -> str:
    """Application d'un modèle : celle de ses écrans, sinon celle du parcours qu'il modélise, sinon celle qu'il porte."""
    ecrans = {e.get("ecran") for e in (m.get("etats") or {}).values() if e.get("ecran")}
    app = application_des_ecrans(ecrans) if ecrans else ""
    per = (m.get("perimetre") or {}).get("id", "")
    if not app and per.startswith("parcours:"):
        try:
            from atelier.discovery import carte

            app = next((a["slug"] for a in carte.apps() if per in _parcours_app(a["slug"])), "")
        except Exception:  # noqa: BLE001
            app = ""
    if not app:
        slug, nom = _app_courante()
        porte = str(m.get("application") or "")
        app = slug if porte and porte in (slug, nom) else porte
    return app


def application_des_ecrans(ecrans) -> str:
    """L'application du projet à laquelle appartiennent ces écrans (celle qui en a le plus) ; « » si aucune."""
    try:
        from atelier.discovery import carte

        slugs = [a["slug"] for a in carte.apps()]
    except Exception:  # noqa: BLE001
        return ""
    ecrans = set(ecrans)
    scores = sorted(((len(ecrans & _ecrans_app(s)), s) for s in slugs), reverse=True)
    return scores[0][1] if scores and scores[0][0] else ""


def _de_l_application(g, type_: str, nid: str, mien: set, pu: set) -> bool:
    """Le périmètre appartient-il à l'application active ? Le Knowledge Graph du projet contient aussi les parcours,
    règles et écrans des autres applications : sans ce tri, l'analyse comportementale les mélangeait."""
    if type_ in ("application", "user_story"):  # l'application active ; les US viennent de Jira, au niveau du projet
        return True
    n = g.noeuds[nid]
    if type_ == "parcours" and (n.proprietes or {}).get("parcours_utilisateur"):
        return n.proprietes["parcours_utilisateur"] in pu
    if type_ == "ecran":
        return nid in mien
    e = (n.proprietes or {}).get("ecran")
    if e:
        return f"ecran:{e}" in mien
    ecrans, _ = _ecrans_perimetre(g, type_, nid)
    return bool(set(ecrans) & mien)


def perimetres(g=None) -> dict:
    """Périmètres modélisables de l'application active seulement (modules, parcours, écrans, règles qui la concernent)."""
    g = _graphe(g)
    out = {t: [] for t in cm.TYPES_PERIMETRE}
    mien, pu = _ecrans_app(), _parcours_app()
    for i, n in sorted(g.noeuds.items()):
        if n.type in out and (not mien or _de_l_application(g, n.type, i, mien, pu)):
            out[n.type].append({"id": i, "libelle": n.libelle, "statut": n.statut})
    return out


def modeles() -> list[dict]:
    """Modèles comportementaux de l'application active. L'application d'un modèle se lit dans ses écrans (un modèle
    construit avant le 2026-11-22 a pu recevoir l'autre application du projet) ; un modèle sans écran garde celle qu'il porte."""
    slug, _nom = _app_courante()
    out = [{**x, "application": application_du_modele(cm.charger(x["id"]) or {})} for x in cm.lister()]
    return [x for x in out if not slug or x["application"] in (slug, "")]


def _noeud_perimetre(g, type_: str, id_: str) -> str:
    if type_ == "application":
        apps = sorted(i for i, n in g.noeuds.items() if n.type == "application")
        if id_ and id_ in apps:
            return id_
        if not apps:
            raise KeyError("Aucune application cartographiée : lancer une Discovery.")
        return apps[0]
    nid = id_ if id_.startswith(f"{type_}:") else f"{type_}:{id_}"
    if nid not in g.noeuds:
        raise KeyError(f"Élément inconnu : {nid}")
    return nid


def _ecrans_perimetre(g, type_: str, nid: str) -> tuple[list[str], list[str]]:
    """Écrans du périmètre (ordonnés pour un parcours) et ce qui manque pour le modéliser."""
    N, manquant = g.noeuds, []
    if type_ == "application":
        return sorted(i for i, n in N.items() if n.type == "ecran"), manquant
    if type_ == "module":
        return sorted(r.vers for r in g.sortants(nid) if r.type == "contient" and N[r.vers].type == "ecran"), manquant
    if type_ == "parcours":
        rels = sorted((r for r in g.sortants(nid, False) if r.type == "contient" and r.vers.startswith("ecran:")),
                      key=lambda r: (r.proprietes.get("ordre", 0), r.vers))
        if not rels:
            manquant.append("Parcours déclaré sans écran : le dérouler dans Discovery pour observer ses écrans et transitions.")
        return list(dict.fromkeys(r.vers for r in rels)), manquant
    if type_ == "ecran":
        voisins = {r.vers for r in g.sortants(nid) if r.type == "navigue_vers"} | {r.de for r in g.entrants(nid) if r.type == "navigue_vers"}
        return [nid] + sorted(voisins), manquant
    conf = g.confirme()
    proches = conf.voisinage([nid], 2).noeuds
    ecrans = sorted(i for i in proches if N[i].type == "ecran")
    if not ecrans:
        modules = [r.de for r in g.entrants(nid) if r.type == "contient" and N[r.de].type == "module"]
        ecrans = sorted({r.vers for m in modules for r in g.sortants(m) if r.type == "contient" and N[r.vers].type == "ecran"})
    if not ecrans:
        manquant.append(f"Aucun écran relié à {N[nid].libelle} : relier l'exigence à ses écrans (Discovery › Corrélation) ou "
                        "déclarer les états du comportement.")
    return ecrans, manquant


def _us_perimetre(g, type_: str, nid: str) -> list[str]:
    N = g.noeuds
    if type_ == "user_story":
        return [nid]
    if type_ in ("module", "fonctionnalite", "epic"):
        return sorted(r.vers for r in g.sortants(nid) if r.type == "contient" and N[r.vers].type == "user_story")
    if type_ == "parcours":
        return sorted(r.de for r in g.entrants(nid) if r.type == "associe_a" and N[r.de].type == "user_story")
    return []


def us_du_parcours(nid: str, g=None) -> list[str]:
    """Clés des US que couvre un parcours : celles qui lui sont liées, et les US filles des epics qui lui sont liés (lier
    l'epic vaut pour toutes ses US). Sert à la traçabilité scénario ↔ US ; le modèle, lui, n'en reçoit pas les critères."""
    g = g or _graphe()
    N = g.noeuds
    if nid not in N:
        return []
    directes = {r.de for r in g.entrants(nid) if r.type == "associe_a" and N[r.de].type == "user_story"}
    epics = [r.de for r in g.entrants(nid) if r.type == "associe_a" and N[r.de].type == "epic"]
    filles = {r.vers for e in epics for r in g.sortants(e) if r.type == "contient" and N[r.vers].type == "user_story"}
    return sorted(u.split(":", 1)[1] for u in directes | filles)


def _criteres_us(g, us_id: str) -> list[str]:
    from atelier.discovery.intelligence_app import criteres

    cle = us_id.split(":", 1)[1]
    try:
        from atelier.intelligence import testabilite_us

        u = testabilite_us._us().get(cle)
    except Exception:  # noqa: BLE001
        u = None
    if u:
        return criteres({"description": "\n".join(x for x in (u.get("description"), u.get("criteres_jira")) if x)})
    p = g.noeuds[us_id].proprietes
    if isinstance(p.get("criteres"), list):
        return [str(c) for c in p["criteres"] if str(c).strip()]
    return criteres({"description": p.get("description") or ""})


_PASSAGE = re.compile(r"(?i)chargement|loading|sablier|patienter|veuillez patienter")


def _passage(nom: str) -> bool:
    """Écran d'attente seulement : une popup (confirmation de déconnexion) ou une erreur sont de vraies étapes du MBT."""
    return bool(_PASSAGE.search(nom or ""))


def _replier_passages(m: dict) -> None:
    """Écran de passage (chargement, attente) entre deux écrans : ses transitions entrantes et sortantes deviennent une
    transition directe (« via » le passage) ; l'écran sort du modèle. Sans sortie connue, il reste (le manque se voit)."""
    for sid, s in list(m["etats"].items()):
        if s.get("type") != "ecran" or not _passage(s.get("nom", "")):
            continue
        entrantes = [(k, t) for k, t in m["transitions"].items() if t.get("vers") == sid and t.get("de") != sid]
        sortantes = [(k, t) for k, t in m["transitions"].items() if t.get("de") == sid and t.get("vers") != sid]
        if not sortantes:
            continue
        for _, a in entrantes:
            for _, b in sortantes:
                if a["de"] == b["vers"]:
                    continue
                tid = "T-" + _h(a["de"], b["vers"], a.get("action", ""), "via", sid)
                m["transitions"].setdefault(tid, {**a, "vers": b["vers"], "via": s.get("nom", ""),
                                                  "postconditions": b.get("postconditions") or a.get("postconditions", "")})
        for k, _ in entrantes + sortantes:
            m["transitions"].pop(k, None)
        m["etats"].pop(sid, None)


def _noms_carte() -> dict:
    """Identifiant de la carte (fusionnés compris) -> nom de l'écran (celui des états du modèle)."""
    from atelier.discovery import carte

    out = {}
    for e in carte.ecrans():
        nom = e.get("nom") or e["id"]
        out[e["id"]] = nom
        for i in e.get("ids_fusionnes") or []:
            out[i] = nom
    return out


def _traces_du_parcours(nid: str) -> list[tuple[str, dict]]:
    """[(test, trace la plus récente)] des tests du parcours (scénarios BDD rattachés à son parcours utilisateur)."""
    try:
        from atelier.discovery import carte, parcours_utilisateur as pu
        from atelier.generation import bdd, conception

        p = next((x for x in pu.lister() if x.get("noeud") == nid), None)
        if not p:
            return []
        cles = set()
        for b in bdd.lister():
            if (bdd.charger(b["cle"]) or {}).get("parcours") == p["id"]:
                cles |= {b["cle"], conception.cle_xray_du_scenario(b["cle"]) or b["cle"]}
        return [(k, v[0]) for k, v in carte.traces().items() if k in cles and v]
    except Exception:  # noqa: BLE001 — traces illisibles : aucune
        return []


def _depart_par_traces(nid: str, m: dict) -> str:
    """Sans point de départ choisi : l'écran où commence le CORPS des tests du parcours (après le préambule de connexion),
    le plus fréquent. Nœud écran, ou vide."""
    noms = _noms_carte()
    vus: dict = {}
    for _, tr in _traces_du_parcours(nid):
        corps = [e for e in tr.get("etapes") or [] if e.get("phase") == "corps"]
        if not corps:
            continue
        e0 = corps[0]
        eid = e0.get("de") if e0.get("type") == "passage" else e0.get("ecran")
        if eid:
            n = "ecran:" + noms.get(eid, eid)
            if _sid(n) in m["etats"] and not _passage(noms.get(eid, "")):
                vus[n] = vus.get(n, 0) + 1
    return max(vus, key=vus.get) if vus else ""


def _entree_par_la_carte(m: dict) -> str:
    """État par lequel les runs ENTRENT dans le périmètre : celui qui reçoit le plus de passages depuis un écran hors du
    modèle (tableau de bord, menu). Vide si la carte n'en montre aucun."""
    try:
        from atelier.discovery import carte

        noms = _noms_carte()
        sid = lambda eid: _sid("ecran:" + noms.get(eid, eid))  # noqa: E731
        poids: dict = {}
        for t in carte.transitions():
            de, vers = sid(t["de"]), sid(t["vers"])
            if vers in m["etats"] and de not in m["etats"] and not _passage(noms.get(t["vers"], "")):
                poids[vers] = poids.get(vers, 0) + max(len(t.get("tests") or []), 1)
        return max(poids, key=poids.get) if poids else ""
    except Exception:  # noqa: BLE001 — carte illisible : pas de repli
        return ""


def _fins_par_traces(nid: str, m: dict) -> list[str]:
    """États où se terminent les tests RÉUSSIS du parcours (dernier écran de leur corps)."""
    noms = _noms_carte()
    fins: dict = {}
    for _, tr in _traces_du_parcours(nid):
        if tr.get("statut") != "PASS":
            continue
        dernier = next((e.get("ecran") for e in reversed(tr.get("etapes") or []) if e.get("ecran") and e.get("phase") == "corps"), "")
        k = _sid("ecran:" + noms.get(dernier, dernier)) if dernier else ""
        if k in m["etats"] and not _passage(noms.get(dernier, "")):
            fins[k] = fins.get(k, 0) + 1
    return sorted(fins, key=fins.get, reverse=True)[:3]


def _departs_du_parcours(nid: str) -> list[str]:
    """Nœuds écran des points de départ du parcours utilisateur : l'écran choisi au cadrage et les autres points d'entrée,
    sinon ceux que désigne le point de départ écrit en texte (« Virement », « Menu, Virement »). Vide s'il n'y en a pas."""
    try:
        from atelier.discovery import parcours_utilisateur as pu

        p = next((x for x in pu.lister() if x.get("noeud") == nid), None)
        if not p:
            return []
        out = []
        for d in pu.ecrans_depart(pu._lire(p["id"])):
            try:
                out.append(pu._noeud_ecran(d["ecran"]))
            except KeyError:
                continue
        return out
    except Exception:  # noqa: BLE001 — parcours déclaré ailleurs, écran disparu : pas de départ connu
        return []


def _depart_du_parcours(nid: str) -> str:
    """Nœud écran du (premier) point de départ du parcours utilisateur (vide s'il n'y en a pas)."""
    return next(iter(_departs_du_parcours(nid)), "")


def _arrivee_du_parcours(nid: str) -> str:
    """Nœud écran de l'arrivée choisie pour le parcours utilisateur (vide s'il n'y en a pas)."""
    try:
        from atelier.discovery import parcours_utilisateur as pu

        p = next((x for x in pu.lister() if x.get("noeud") == nid), None)
        eid = (pu._lire(p["id"]).get("point_arrivee_ecran") or "") if p else ""
        return pu._noeud_ecran(eid) if eid else ""
    except Exception:  # noqa: BLE001 — parcours déclaré ailleurs, écran disparu : pas d'arrivée connue
        return ""


def _sid(ecran: str) -> str:
    return "E-" + cm.slug(ecran.split(":", 1)[1], 60)


# =========================================================================== construction progressive
def construire(type_: str, id_: str = "", g=None, auteur: str = "atelier") -> dict:
    """Construit (ou actualise) le modèle comportemental d'un périmètre depuis le Knowledge Graph (écrans, actions,
    transitions et conditions observées), les règles métier et les critères d'acceptation (exigences explicites : niveau
    « Confirmé »), puis propose comme HYPOTHÈSES les comportements non documentés (issue contraire d'une condition,
    session expirée, perte de connexion, double soumission, retour arrière, annulation, interruption et reprise, accès non
    autorisé, formulaire invalide). Les déclarations, corrections et décisions du QA sont conservées ; une hypothèse
    rejetée n'est jamais reproposée ; une nouvelle version n'est créée que si le comportement change."""
    from atelier.discovery.intelligence_app import structurer

    g = _graphe(g)
    N = g.noeuds
    nid = _noeud_perimetre(g, type_, id_)
    slug, _nom = _app_courante()  # l'application active, pas la première du graphe (le projet peut en avoir plusieurs)
    existant = cm.charger(cm.identifiant(type_, nid))
    if existant and slug:
        autre = application_du_modele(existant)
        if autre and autre != slug:  # reconstruit depuis le graphe d'une autre application, il serait vidé
            raise ValueError(f"Le modèle {existant['id']} appartient à l'application « {autre} » : la choisir (header) pour l'actualiser.")
    courante = next((i.split(":", 1)[1] for i, n in N.items() if n.type == "version" and n.proprietes.get("courante")), "")
    m = cm.nouveau(type_, nid, nom=f"{NOMS_PERIMETRE[type_]} {N[nid].libelle}", application=slug,
                   version_application=courante)
    ecrans, manquant = _ecrans_perimetre(g, type_, nid)
    dans = set(ecrans)
    # un écran seulement DÉDUIT pour un parcours (ses tests utilisent un locator de l'écran) n'est pas un écran observé du
    # parcours : il entre comme hypothèse à confirmer, jamais comme fait
    deduits = {r.vers for r in g.sortants(nid, False) if r.type == "contient" and r.statut != "validé"} if type_ == "parcours" else set()
    # ------------------------------------------------------------- états d'écran et transitions observées
    for e in ecrans:
        if e in deduits:
            m["etats"][_sid(e)] = cm.element("déduit", "tests du parcours (locators de l'écran utilisés) : à confirmer", "à valider",
                                             nom=N[e].libelle, type="ecran", ecran=e, description="", contexte="", initial=False, final=False)
            continue
        m["etats"][_sid(e)] = cm.element("observé", "carte (Discovery)", nom=N[e].libelle, type="ecran", ecran=e, description="",
                                         contexte="", initial=False, final=False)
    for e in ecrans:
        for r in g.sortants(e):
            if r.type != "permet" or N[r.vers].type != "action":
                continue
            a = N[r.vers]
            for r2 in g.sortants(a.id):
                if r2.type != "aboutit_a" or r2.vers not in dans or r2.vers == e or r2.proprietes.get("interdite"):
                    continue
                aid = "A-" + cm.slug(a.id.split(":", 1)[1], 70)
                if aid not in m["actions"]:
                    locs, kws = _technique_action(g, a)
                    m["actions"][aid] = cm.element("observé", "carte (Discovery)", libelle=a.libelle, ecran=e, cle=a.proprietes.get("cle", ""),
                                                   genre=a.proprietes.get("genre", ""), noeud=a.id, locators=locs, keywords=kws)
                garde = ""
                if r2.proprietes.get("condition"):
                    lib = str(r2.proprietes["condition"])
                    garde = cm.condition_commune(m, lib) or "C-" + cm.slug(lib, 50)
                    m["conditions"].setdefault(garde, cm.element("observé", "carte (condition observée pendant la Discovery)", libelle=lib, regle=""))
                tid = "T-" + _h(e, r2.vers, a.id)
                ok = r.statut == "validé" and r2.statut == "validé"
                m["transitions"][tid] = cm.element(
                    "observé", f"carte ({r2.source or 'Discovery'})", "validé" if ok else "à valider", de=_sid(e), vers=_sid(r2.vers), action=aid,
                    evenement=f"{GENRES.get(a.proprietes.get('genre', ''), 'action')} sur « {a.libelle} »", garde=garde, issue="vraie" if garde else "",
                    preconditions="", postconditions=f"l'écran {N[r2.vers].libelle} est affiché", priorite="normale",
                    alternative=bool(r2.proprietes.get("alternative")), fiabilite=r2.proprietes.get("fiabilite"))
    _replier_passages(m)  # « Chargement … » n'est pas une étape : A → chargement → B devient A → B
    # ------------------------------------------------------------- états initiaux et finaux
    entrees = {t["vers"] for t in m["transitions"].values()}
    sorties = {t["de"] for t in m["transitions"].values()}
    if type_ == "parcours" and ecrans:
        ordonnes = any(r.proprietes.get("ordre") for r in g.sortants(nid, False) if r.type == "contient")
        depart = _depart_du_parcours(nid) or _depart_par_traces(nid, m)
        if depart and _sid(depart) in m["etats"]:  # point de départ choisi au cadrage : c'est l'état initial
            m["etats"][_sid(depart)]["initial"] = True
        elif ordonnes:  # ordre de passage connu (déroulé) : le premier écran
            m["etats"][_sid(ecrans[0])]["initial"] = True
        else:  # sinon (écrans sans ordre) : ceux où aucune transition n'arrive, jamais l'ordre alphabétique
            for sid in m["etats"]:
                if sid not in entrees and sid in sorties:
                    m["etats"][sid]["initial"] = True
        if ordonnes:
            m["etats"][_sid(ecrans[-1])]["final"] = True
        else:
            for sid in m["etats"]:
                if sid not in sorties and sid in entrees:
                    m["etats"][sid]["final"] = True
        if not any(s["initial"] for s in m["etats"].values()):
            entree = _entree_par_la_carte(m)  # parcours en boucle (liste ↔ détail) : l'écran par lequel on y ENTRE
            if entree:
                m["etats"][entree]["initial"] = True
        if not any(s["final"] for s in m["etats"].values()):
            for sid in _fins_par_traces(nid, m):  # là où les tests réussis du parcours s'arrêtent
                m["etats"][sid]["final"] = True
        if not any(s["initial"] for s in m["etats"].values()):
            manquant.append("État initial inconnu : choisir le point de départ du parcours (écran connu) ou le dérouler.")
    else:
        for sid, s in m["etats"].items():
            s["initial"] = sid not in entrees
            s["final"] = sid not in sorties
        if m["etats"] and not any(s["initial"] for s in m["etats"].values()):
            m["etats"][_sid(ecrans[0])]["initial"] = True
    # ------------------------------------------------------------- règles métier : conditions explicites (à rattacher)
    us = _us_perimetre(g, type_, nid)
    textes = []
    for r in list(g.sortants(nid)) + [x for u in us for x in g.sortants(u)]:
        if r.type in ("contient", "possede") and N[r.vers].type == "regle":
            rg = N[r.vers]
            textes.append(f"{rg.libelle} {rg.proprietes.get('description', '')}")
            cid = cm.condition_commune(m, rg.libelle) or "C-R-" + cm.slug(rg.id.split(":", 1)[1], 50)
            m["conditions"].setdefault(cid, cm.element(rg.provenance if rg.provenance != "déduit" else "déduit", f"règle métier {rg.id}",
                                                       "validé" if rg.statut == "validé" else "à valider", justification=rg.proprietes.get("description", ""),
                                                       libelle=rg.libelle, regle=rg.id, exigence=rg.statut == "validé"))
    # règles DÉCLARÉES dans le profil de l'application qui concernent un écran du modèle (ou son module) : conditions
    # attendues, provenance « déclaré », à valider tant que l'observation ou le QA ne les a pas confirmées
    deja = {_forme_question(c.get("libelle", "")) for c in m["conditions"].values()}
    ecrans_m = {e.get("ecran") for e in m["etats"].values() if e.get("ecran") in N}
    vises = ecrans_m | {r.de for x in ecrans_m for r in g.entrants(x) if r.type == "contient" and r.de.startswith("module:")}
    for v in sorted(vises):
        for r in g.entrants(v):
            if r.type != "concerne" or not r.de.startswith("regle:profil-") or r.de not in N:
                continue
            rg = N[r.de]
            texte = rg.proprietes.get("texte") or rg.libelle
            forme = _forme_question(texte)
            # réponse à une question de transition (« je touche … : on arrive sur … ») ou condition déjà au modèle :
            # elle tranche une question (_confirmer_par_le_profil), elle n'est pas une condition de plus
            if forme in deja or forme.startswith("sur ") or re.search(r"\b(on arrive sur|reste affiché)\b", forme):
                continue
            deja.add(forme)
            textes.append(texte)
            cid = cm.condition_commune(m, texte) or "C-P-" + rg.id.split("-", 1)[1]
            cond = m["conditions"].setdefault(cid, cm.element("déclaré", "profil de l'application", "à valider",
                                                              justification=f"Règle déclarée : {texte}", libelle=texte[:200], regle=rg.id))
            if v in ecrans_m:
                cond.setdefault("ecran", v)
    # ------------------------------------------------------------- critères d'acceptation (exigences explicites)
    initial = next((k for k, s in m["etats"].items() if s.get("initial")), "")
    champs = {}  # racines des champs SAISIS de chaque écran : un critère qui cite un champ s'applique à l'écran qui le saisit
    for k, e in m["etats"].items():
        if e.get("ecran") in N:
            champs[k] = set().union(*[_racines(N[r.vers].libelle) for r in g.sortants(e["ecran"]) if r.type == "contient"
                                      and N[r.vers].type == "composant" and N[r.vers].proprietes.get("type") in ("champ", "input", "")] or [set()])
    profondeur = _profondeurs(m)
    for u in us:
        cle = u.split(":", 1)[1]
        for n, c in enumerate(_criteres_us(g, u), 1):
            textes.append(c)
            s = structurer(c)
            source = f"US {cle}, critère {n}"
            cid = ""
            if s["condition"]:
                cid = cm.condition_commune(m, s["condition"]) or f"C-US-{cm.slug(cle, 30)}-{n}"
                cond = m["conditions"].setdefault(cid, cm.element("observé", source, "validé", justification=c, libelle=s["condition"][:200], regle="",
                                                                  exigence=True, us=u))
                cond.setdefault("exigences", [])
                if u not in cond["exigences"]:
                    cond["exigences"].append(u)
            tid_ref = _transition_proche(m, c, champs, s["condition"], profondeur)
            src = m["transitions"][tid_ref]["de"] if tid_ref else _etat_cite(m, c) or initial
            if not src:
                manquant.append(f"{source} : aucun état où l'appliquer (écrans à découvrir ou à relier).")
                continue
            if NEGATIF.search(c):
                eid = f"E-ERR-{cm.slug(cle, 30)}-{n}"
                res = _consequence(c, s)  # ce que le critère dit du refus (jamais inventé)
                m["etats"][eid] = cm.element("déduit", source, justification=c, nom=f"Refus : {res or 'résultat à confirmer'}"[:120], type="erreur",
                                             ecran=m["etats"][src].get("ecran", ""), description=c, contexte="", initial=False, final=True, us=u,
                                             calcul=True, a_confirmer=not res)
                m["transitions"]["T-" + _h(src, eid, cid or c)] = cm.element(
                    "déduit", source, justification=c, de=src, vers=eid, action=m["transitions"][tid_ref]["action"] if tid_ref else "",
                    evenement=m["transitions"][tid_ref].get("evenement", "") if tid_ref else "", garde=cid, issue="vraie" if cid else "",
                    preconditions="", postconditions=res, postconditions_a_confirmer=not res, priorite="haute", us=u, exigences=[u], calcul=True)
                if cid and tid_ref and not m["transitions"][tid_ref].get("garde"):  # le chemin nominal : la condition de refus n'est pas remplie
                    m["transitions"][tid_ref].update(garde=cid, issue="fausse", garde_deduite=True)
                elif cid and tid_ref and m["transitions"][tid_ref].get("issue") == "vraie":
                    # le nominal porte déjà la condition positive d'un autre critère : les deux conditions sont contraires
                    g1 = m["transitions"][tid_ref]["garde"]
                    m["conditions"][cid]["contraire"] = g1
                    m["conditions"][g1]["contraire"] = cid
                if not res:
                    manquant.append(f"{source} : résultat attendu du refus non précisé (message, état) : à confirmer.")
            elif tid_ref:
                t = m["transitions"][tid_ref]
                t.setdefault("exigences", [])
                if u not in t["exigences"]:
                    t["exigences"].append(u)
                attendu = _consequence(c, s)  # « le tableau de bord s'affiche » : la conséquence écrite dans le critère
                if attendu:
                    t["attendu_exigence"] = attendu
                if cid and not t.get("garde"):
                    t.update(garde=cid, issue="vraie", garde_deduite=True)
            else:
                manquant.append(f"{source} : aucune transition observée ne correspond à « {(s['action'] or c)[:80]} ».")
    m["us"] = us
    m["manquant"] = manquant
    m["hypotheses"] = _hypotheses(m, g, textes)
    m = _fusionner(cm.charger(m["id"]), m)
    departs = [_sid(d) for d in _departs_du_parcours(nid)] if type_ == "parcours" else []
    departs = [d for d in departs if d in m["etats"]]
    if departs:  # points de départ du parcours : les états initiaux ; ce qui les précède est l'accès (Setup du test)
        for e_ in m["etats"].values():
            e_["initial"] = False
        for d in departs:
            m["etats"][d]["initial"] = True
        m["depart_choisi"] = True
        m["manquant"] = [x for x in m.get("manquant") or [] if not str(x).startswith("État initial inconnu")]
    else:
        m.pop("depart_choisi", None)
    arrivee = _arrivee_du_parcours(nid) if type_ == "parcours" else ""
    if arrivee and _sid(arrivee) in m["etats"]:  # « Arrivée ici » : le parcours s'arrête à cet écran, c'est son seul état final
        for e_ in m["etats"].values():
            e_["final"] = False
        m["etats"][_sid(arrivee)]["final"] = True
        m["arrivee"] = _sid(arrivee)
    else:
        m.pop("arrivee", None)
    _pre_post(m, _apres_authentification(m))  # préconditions et postconditions structurées, sourcées
    _confirmer_par_le_profil(m)
    return cm.sauver(m, "reconstruction depuis le Knowledge Graph")


def _forme_question(t: str) -> str:
    """Forme comparable d'une question du MBT ou d'une règle : casse, espaces, guillemets et ponctuation finale."""
    t = re.sub(r"[«»\"“”]", " ", str(t or "")).replace("’", "'")
    return re.sub(r"\s+([,:;])", r"\1", " ".join(t.split())).casefold().rstrip(" ?.!")


def _regles_reponses() -> tuple[set, dict]:
    """Règles du profil, sous la forme des questions du MBT : « Fiche produit : je touche « X » : on arrive sur « Y » »
    vaut « Sur « Fiche produit », je touche « X » : on arrive sur « Y » ? ». Rend (oui, non) : une règle qui commence
    par « Non : » dit qu'un comportement N'EXISTE PAS (forme -> texte de la règle, pour le motif du rejet)."""
    try:
        from atelier.discovery import profil

        regles = profil.lire()["regles"]
    except Exception:  # noqa: BLE001 — pas de profil : aucune réponse d'office
        return set(), {}
    oui, non = set(), {}
    for r in regles:
        brutes = [r["texte"]]
        if r.get("cible"):
            brutes.append(f"Sur « {r['cible']} », {r['texte']}")
        tete, sep, reste = r["texte"].partition(":")  # « Écran du modèle : je touche … » (écran absent du profil)
        if sep and reste.strip():
            brutes.append(f"Sur « {tete.strip()} », {reste.strip()}")
        for b in brutes:
            x = re.match(r"(?is)^(sur\s+«[^»]*»\s*,\s*)?non\s*:\s*(.+)$", b.strip())
            if x:
                f = _forme_question((x.group(1) or "") + x.group(2))
                if f:
                    non[f] = r["texte"]
            elif _forme_question(b):
                oui.add(_forme_question(b))
    return oui, non


def regle_de_la_reponse(m: dict, collection: str, eid: str) -> dict | None:
    """La question du MBT sur cet élément, écrite comme une règle du profil : {texte, cible}. Transition : cible = écran
    de départ, texte = « je touche « X » : on arrive sur « Y » » ; condition : son libellé, cible = écran où elle se
    pose. None si l'élément n'est pas une question en attente."""
    q = next((x for x in points_a_confirmer(m, [], list(m["transitions"])) if x["collection"] == collection and x["id"] == eid), None)
    if not q:
        return None
    question = (q.get("forme_ecrite") or q["question"]).rstrip(" ?")  # la forme affirmative, pas la question affichée
    if collection == "transitions":
        de = nom_lisible(m["etats"][m["transitions"][eid]["de"]])
        tete = f"Sur « {de} », "
        texte = question[len(tete):] if question.startswith(tete) else question
        return {"texte": texte, "cible": de}
    t = next((t for t in m["transitions"].values() if t.get("garde") == eid), None)
    return {"texte": question, "cible": nom_lisible(m["etats"][t["de"]]) if t and t.get("de") in m["etats"] else ""}


def _retenir(m: dict, regle: dict | None, valider_qa: bool = False, par: str = ""):
    """Ajoute la réponse aux règles du profil de l'application du modèle (une seule fois). valider_qa : la QA a dit
    « oui, c'est la règle » : la règle (nouvelle ou déjà au profil) passe « validé » dans Connaissance (décision humaine
    tracée), puis « prouvé » quand un test fiabilisé la couvre. Un profil illisible n'empêche jamais la décision."""
    if not regle:
        return
    try:
        from atelier.discovery import profil

        app = application_du_modele(m) or None
        regles = profil.lire(app)["regles"]
        forme = _forme_question(profil.ligne_regle(regle))
        if forme not in {_forme_question(profil.ligne_regle(x)) for x in regles}:
            profil.enregistrer({"regles": regles + [regle]}, app)
        if valider_qa:
            cible = next((x for x in profil.lire(app)["regles"] if _forme_question(profil.ligne_regle(x)) == forme), None)
            if cible:
                profil.valider_regles([{"id": cible["id"], "texte": cible["texte"]}], True, par, app)
    except Exception:  # noqa: BLE001
        pass


def valider_et_retenir(mid: str, collection: str, eid: str, auteur: str = "automaticien") -> dict:
    """« Oui, c'est la règle » : l'élément est validé dans le modèle ET la réponse rejoint les règles métier du profil de
    l'application, rattachée à son écran — elle sert aux autres parcours qui passent par là, aux prochaines
    reconstructions du modèle et au contexte de l'agent."""
    m = cm.exiger(mid)
    regle = regle_de_la_reponse(m, collection, eid) if collection in ("transitions", "conditions") else None
    r = cm.valider(mid, collection, eid, auteur)
    _retenir(m, regle, valider_qa=True, par=auteur)
    return r


def rejeter_et_retenir(mid: str, collection: str, eid: str, motif: str, auteur: str = "automaticien") -> dict:
    """« Non » : l'élément est rejeté (avec son motif) ET la réponse rejoint le profil sous la forme « Non : … » : la même
    question n'est plus posée, ni dans ce modèle reconstruit ni dans un autre parcours qui passe par cet écran."""
    m = cm.exiger(mid)
    regle = regle_de_la_reponse(m, collection, eid) if collection in ("transitions", "conditions") else None
    r = cm.rejeter(mid, collection, eid, motif, auteur)
    if regle:
        _retenir(m, {**regle, "texte": f"Non : {regle['texte']}"})
    return r


def _deposer_verifications(verifs: list, source: str) -> dict:
    """Rapprochement de l'agent : vérifications élémentaires de règles CONNUES (identifiant de la consigne), rangées sous
    leur règle dans le profil (une seule fois, quel que soit le parcours). Règle inconnue : ignorée (jamais inventée)."""
    if not verifs:
        return {"deposees": 0, "ignorees": 0}
    try:
        from atelier.discovery import profil
        from atelier.intelligence import qaflow

        vue = qaflow.regles_connaissance()["regles"]
        connues = {r["id"] for r in vue} | {i for r in vue for i in r.get("ids_rattaches") or []}
        existantes = {(rid, v["id"]) for rid, l in profil.lire()["verifications"].items() for v in l}
    except Exception:  # noqa: BLE001
        return {"deposees": 0, "ignorees": len(verifs)}
    par_regle: dict = {}
    ignorees = constats = 0
    for v in verifs:
        rid = str((v or {}).get("regle") or "").strip().strip("[]")
        vid = str((v or {}).get("id") or "").strip().strip("[]")
        if rid in connues and vid and (rid, vid) in existantes:  # CONSTAT sur une vérification connue : la découpe ne bouge pas
            profil.observer_verification(rid, vid, v.get("statut") or "observé", v.get("preuve") or "", v.get("ecart") or "",
                                         source=f"agent ({source})")
            constats += 1
            continue
        if rid not in connues:
            ignorees += 1
            continue
        par_regle.setdefault(rid, []).append(v)
    n = 0
    for rid, l in par_regle.items():
        profil.deposer_verifications(rid, l, source=f"agent MBT ({source})", par_agent=True)
        n += len(l)
    return {"deposees": n, "constats": constats, "ignorees": ignorees}


def _deposer_equivalences(eq: list) -> int:
    """« Cette règle proposée redit telle règle du cahier » : [{"regle": "<id proposée>", "meme_que": "<id du cahier>"}].
    Les deux doivent exister ; la règle du cahier reste la référence (texte d'origine)."""
    if not eq:
        return 0
    try:
        from atelier.discovery import profil
        from atelier.discovery.carte import app_courante, config_app, maj_app
        from atelier.intelligence import qaflow

        ids = {r["id"] for r in qaflow.regles_connaissance()["regles"]} | {i for r in qaflow.regles_connaissance()["regles"] for i in r.get("ids_rattaches") or []}
        cahier = {r["id"] for r in profil.lire()["regles"]}
        app = app_courante()
        brut = dict((config_app(app) or {}).get("profil") or {})
        m = dict(brut.get("equivalences") or {})
        n = 0
        for x in eq:
            a, b = str((x or {}).get("regle") or ""), str((x or {}).get("meme_que") or "")
            if a in ids and b in cahier and a not in cahier:
                m[a] = b
                n += 1
        if n:
            brut["equivalences"] = m
            maj_app(app, profil=brut)
        return n
    except Exception:  # noqa: BLE001
        return 0


def deposer_propositions(mid: str, propositions: dict, source: str = "Cursor (MCP)") -> dict:
    """Propositions de l'agent (toujours « déduit », « à valider »), puis : un élément qui CITE une règle du profil de
    l'application (« regle_profil », texte exact tel que fourni dans la consigne) est validé par cette règle — l'agent ne
    valide rien, il cite ; c'est la règle déclarée par l'automaticien qui répond. Une citation qui ne correspond à
    aucune règle actuelle laisse l'élément à valider. Enfin, les questions que le profil tranche déjà (oui comme non)
    sont tranchées d'office."""
    r = cm.deposer_propositions(mid, propositions or {}, source=source)
    r["verifications"] = _deposer_verifications((propositions or {}).get("verifications") or [], source)
    r["equivalences"] = _deposer_equivalences((propositions or {}).get("equivalences") or [])
    try:
        from atelier.discovery import profil

        regles = {_forme_question(profil.ligne_regle(x)) for x in profil.lire()["regles"]}
        regles |= {_forme_question(x["texte"]) for x in profil.lire()["regles"]}
    except Exception:  # noqa: BLE001
        regles = set()
    m = cm.exiger(mid)
    faits = []
    for ref in r["ajoutes"] if regles else []:
        coll, _, eid = ref.partition("/")
        el = (m.get(coll) or {}).get(eid)
        if el and el.get("regle_profil") and _forme_question(el["regle_profil"]) in regles \
                and not _forme_question(el["regle_profil"]).startswith("non:"):
            el.update(validation="validé", valide_par="profil de l'application", postconditions_a_confirmer=False, maj=cm._maintenant())
            el["confiance"], el["niveau"] = cm.confiance(el), cm.niveau(el)
            faits.append(ref)
    # citations sur des éléments DÉJÀ au modèle : la règle citée (texte exact) confirme ou contredit l'élément ;
    # une décision du QA n'est jamais changée, une citation inventée ne fait rien
    for c in (propositions or {}).get("citations") or []:
        if not isinstance(c, dict) or _forme_question(c.get("regle_profil", "")) not in regles:
            continue
        coll, _, eid = str(c.get("element") or "").partition("/")
        el = (m.get(coll) or {}).get(eid) if coll in ("etats", "transitions", "conditions") else None
        if not el or el.get("validation") == "rejeté" or (el.get("valide_par") and el["valide_par"] != "profil de l'application"):
            continue
        if c.get("sens") == "contredit":
            el.update(validation="rejeté", rejete_par="profil de l'application", motif_rejet=f"Règle déclarée : {c['regle_profil']}",
                      maj=cm._maintenant())
        else:
            el.update(validation="validé", valide_par="profil de l'application", postconditions_a_confirmer=False, maj=cm._maintenant())
        el["confiance"], el["niveau"] = cm.confiance(el), cm.niveau(el)
        faits.append(f"{coll}/{eid}")
    tranches = _confirmer_par_le_profil(m)
    r["prealables"] = _deposer_prealables(m, (propositions or {}).get("prealables") or [], source)
    r["keywords"] = _deposer_keywords(m, (propositions or {}).get("keywords") or [], source)
    if faits or tranches or r["prealables"]["lies"] or r["keywords"]["juges"]:
        r["modele"] = cm.sauver(m, f"{len(faits) + len(tranches)} proposition(s) tranchée(s) par les règles du profil"
                                   + (f", {len(r['prealables']['lies'])} préalable(s) lié(s)" if r["prealables"]["lies"] else ""))
    r["valides_par_le_profil"] = faits + [x for x in tranches if x not in faits]
    return r


def _deposer_keywords(m: dict, jugements: list, source: str) -> dict:
    """Jugements de l'agent sur les étapes des cas proposés, AVANT qu'ils soient retenus : [{"etape": "<texte exact de
    l'étape>", "verdict": "reutiliser" | "creer", "keyword": "<nom exact d'un keyword du dépôt>", "justification"}].
    Rangés par texte d'étape (m["jugements_keywords"]) : l'aperçu des cas les montre comme suggestions, l'automaticien
    tranche (Reprendre / Nouveau). Un keyword absent du dépôt ou sans justification est ignoré, jamais inventé."""
    from atelier.generation import mbt_bdd, reutilisation

    juges, ignores = [], []
    try:
        noms = {k["nom"] for k in reutilisation.Rapprocheur().kws.values()}
    except Exception:  # noqa: BLE001
        noms = set()
    for j in jugements:
        if not isinstance(j, dict) or not str(j.get("etape") or "").strip():
            continue
        v = reutilisation._verdict(j.get("verdict"))
        kw, just = str(j.get("keyword") or "").strip(), str(j.get("justification") or "").strip()
        if v not in ("reutiliser", "creer") or not just or (v == "reutiliser" and kw not in noms):
            ignores.append(f"{j.get('etape')} : " + ("keyword inconnu du dépôt" if v == "reutiliser" and kw not in noms else "verdict ou justification manquant"))
            continue
        m.setdefault("jugements_keywords", {})[mbt_bdd.cle_etape(j["etape"])] = {
            "verdict": v, "keyword": kw if v == "reutiliser" else "", "justification": just[:300], "source": source, "date": cm._maintenant()}
        juges.append(str(j["etape"])[:80])
    return {"juges": juges, "ignores": ignores}


def _deposer_prealables(m: dict, prealables: list, source: str) -> dict:
    """Préalables observés en Discovery (« Réserver ne s'active qu'avec l'e-mail et le compte ») :
    [{"transition": "<id>", "requiert": ["<condition : id ou libellé>"], "realise_par": ["<id de transition>"]}].
    La transition « requiert » la condition, chaque transition de « realise_par » la « réalise » : les chemins proposés
    passent alors d'abord par elle (_avec_prealables). Une condition inconnue (ni id ni libellé du modèle) ou une
    transition inconnue est ignorée et signalée, jamais inventée."""
    def norm(x):
        return " ".join(str(x or "").lower().split())
    par_libelle = {norm(c.get("libelle")): k for k, c in m["conditions"].items()}
    lies, ignores = [], []
    for p in prealables:
        if not isinstance(p, dict):
            continue
        tid = str(p.get("transition") or "")
        if tid not in m["transitions"]:
            ignores.append(f"transition inconnue : {tid}")
            continue
        for c in p.get("requiert") or []:
            cid = c if c in m["conditions"] else par_libelle.get(norm(c))
            if not cid:
                ignores.append(f"condition inconnue : {c}")
                continue
            t = m["transitions"][tid]
            if cid not in (t.get("requiert") or []):
                t["requiert"] = [*(t.get("requiert") or []), cid]
            for rid in p.get("realise_par") or []:
                if rid not in m["transitions"]:
                    ignores.append(f"transition inconnue : {rid}")
                    continue
                r = m["transitions"][rid]
                if cid not in (r.get("realise") or []):
                    r["realise"] = [*(r.get("realise") or []), cid]
            t["prealables_source"] = source
            lies.append(f"{tid} requiert {cid}")
    return {"lies": lies, "ignores": ignores}


def _confirmer_par_le_profil(m: dict) -> list[str]:
    """Une question du MBT dont la réponse est écrite dans le profil de l'application (règle métier déclarée) est
    tranchée d'office : « oui » → validée, « Non : … » → rejetée avec la règle pour motif ; elle ne repasse plus en
    question. Une décision du QA n'est jamais changée."""
    # condition venue du profil qui double une condition déjà au modèle (même libellé) : retirée, pas de « fusionner ? »
    autres = {_forme_question(c.get("libelle", "")) for c in m["conditions"].values() if c.get("source") != "profil de l'application"}
    gardes = {t.get("garde") for t in m["transitions"].values()}
    for k in [k for k, c in m["conditions"].items() if c.get("source") == "profil de l'application" and not c.get("valide_par")
              and k not in gardes and _forme_question(c.get("libelle", "")) in autres]:
        del m["conditions"][k]
    oui, non = _regles_reponses()
    if not oui and not non:
        return []
    faits = []
    for q in points_a_confirmer(m, [], list(m["transitions"])):
        el = m[q["collection"]].get(q["id"])
        if not el or el.get("validation") == "rejeté":
            continue
        # la règle peut être écrite comme la question affichée, ou comme son ancienne forme (« X : je touche … : on arrive … »)
        f = next((x for x in (_forme_question(q["question"]), _forme_question(q.get("forme_ecrite", ""))) if x in non or x in oui), "")
        if f in non:
            el.update(validation="rejeté", rejete_par="profil de l'application", motif_rejet=f"Règle déclarée : {non[f]}", maj=cm._maintenant())
        elif f in oui:
            el.update(validation="validé", valide_par="profil de l'application", maj=cm._maintenant())
            if q["collection"] == "transitions":
                el["postconditions_a_confirmer"] = False
        else:
            continue
        el["confiance"], el["niveau"] = cm.confiance(el), cm.niveau(el)
        faits.append(f"{q['collection']}/{q['id']}")
    return faits


def _technique_action(g, a) -> tuple[list[str], list[str]]:
    """Locators de l'élément actionné et keywords qui les utilisent (préparation à l'automatisation)."""
    ecran, cle = a.proprietes.get("ecran", ""), a.proprietes.get("cle", "")
    if not cle:
        return [], []
    locs = sorted(i for i in g.noeuds if i.startswith(f"locator:{ecran}.{cle}@"))
    kws = sorted({r.de for l in locs for r in g.entrants(l) if r.type == "utilise" and g.noeuds[r.de].type == "keyword"})
    return locs, kws


def _racines(t: str) -> set:
    """Mots significatifs réduits à leur racine (5 lettres) : « confirme » et « confirmer », « ajout » et « ajouter »."""
    return {w[:5] for w in _mots(t)}


def _profondeurs(m: dict) -> dict:
    succ: dict = {}
    for t in m["transitions"].values():
        succ.setdefault(t["de"], []).append(t["vers"])
    prof = {k: 0 for k, e in m["etats"].items() if e.get("initial")}
    file = list(prof)
    while file:
        x = file.pop(0)
        for y in succ.get(x, []):
            if y not in prof:
                prof[y] = prof[x] + 1
                file.append(y)
    return prof


def _consequence(critere: str, s: dict) -> str:
    """Conséquence écrite dans le critère (« l'ajout du bénéficiaire est refusé »), sans la condition ; vide si le
    critère ne dit rien du résultat (il restera « à confirmer »)."""
    reste = re.sub(r"(?i)^\s*(si|quand|lorsque|lorsqu'|en cas d[e'])\s*[^,]+,\s*", "", critere).strip(" .")
    if reste and reste != critere.strip(" .") and len(reste) > 6:
        return reste[0].lower() + reste[1:]
    return s.get("resultat") or ""


def _transition_proche(m: dict, texte: str, champs: dict | None = None, condition: str = "", profondeur: dict | None = None) -> str:
    """Transition observée à laquelle s'applique un critère. D'abord la condition : si elle cite un champ SAISI sur un
    écran (« l'IBAN », « le montant »), le critère s'applique à la soumission de cet écran. Sinon, les mots du critère
    et de l'action (« confirme un virement » → « Confirmer le virement »). À égalité, la plus avancée dans le parcours
    (un refus survient au moment de l'engagement, pas en ouvrant l'écran)."""
    obs = {tid: t for tid, t in m["transitions"].items() if t.get("provenance") == "observé"}
    champs, prof = champs or {}, profondeur or {}
    # rareté de chaque racine (un mot présent partout, comme « bénéficiaire » dans une appli de virement, départage peu)
    docs = [_racines(m["actions"].get(t.get("action"), {}).get("libelle", "")) for t in obs.values()] + list(champs.values()) \
        + [_racines(e.get("nom", "")) for e in m["etats"].values()]
    df = lambda w: max(1, sum(1 for d in docs if w in d))  # noqa: E731
    rc, rt = _racines(condition or texte), _racines(texte)
    meilleur, cle_max = "", None
    for tid in sorted(obs):
        t = obs[tid]
        a = m["actions"].get(t.get("action"), {})
        score = sum(3 / df(w) for w in rc & champs.get(t["de"], set())) + sum(1 / df(w) for w in rt & _racines(a.get("libelle", "")))
        if score <= 0:
            continue
        cle = (round(score, 3), prof.get(t["de"], 0))
        if cle_max is None or cle > cle_max:
            meilleur, cle_max = tid, cle
    return meilleur


def _etat_cite(m: dict, texte: str) -> str:
    mt = _mots(texte)
    return next((k for k, s in m["etats"].items() if s.get("type") == "ecran" and _mots(s.get("nom", "")) & mt), "")


def _fusionner(ancien: dict | None, neuf: dict) -> dict:
    """Garde ce que le QA a déclaré, corrigé ou décidé (hypothèses comprises) ; rafraîchit ce qui vient des sources."""
    if not ancien:
        return neuf
    for k in ("statut", "cree", "chemins_generes", "chemins_ecartes", "historique_validations", "incoherences_signalees", "description",
              "revisions_proposees"):
        if k in ancien:
            neuf[k] = ancien[k]
    if ancien.get("nom_edite"):
        neuf["nom"], neuf["nom_edite"] = ancien["nom"], True
    for c in cm.COLLECTIONS:
        a, n = ancien.get(c) or {}, neuf[c]
        for k, el in a.items():
            if el.get("source") == "profil de l'application" and k not in n and not el.get("valide_par") and el.get("validation") != "rejeté":
                continue  # règle retirée ou réécrite dans le profil : sa condition part avec elle
            if el.get("provenance") == "déclaré" or el.get("edite") or el.get("hypothese") or (k not in n and el.get("provenance") == "déduit"
                                                                                          and (el.get("valide_par") or el.get("auteur") == "ia")):
                # déclaré, corrigé, hypothèse acceptée, proposition d'IA en attente de décision ou validée par le QA :
                # une décision (ou une question posée au QA) ne se perd pas à la reconstruction
                n[k] = {**el, **({"source_disparue": True} if k not in n and el.get("provenance") == "observé" else {})}
                continue
            if k in n:
                if el.get("validation") == "rejeté" or el.get("valide_par"):
                    n[k].update({x: el[x] for x in ("validation", "valide_par", "motif_rejet") if x in el})
                n[k]["cree"] = el.get("cree", n[k]["cree"])
                # préalables observés en Discovery (requiert / réalise) : liés par l'agent, ils ne viennent pas des sources
                n[k].update({x: el[x] for x in ("requiert", "realise", "prealables_source") if el.get(x)})
            elif el.get("validation") == "rejeté":
                n[k] = el  # gardé pour ne pas être reproposé ; jamais exploité
    for k, h in (ancien.get("hypotheses") or {}).items():
        if h.get("statut") in ("acceptée", "rejetée"):
            neuf["hypotheses"][k] = h  # une décision du QA ne se perd pas ; une hypothèse rejetée n'est jamais reproposée
    return neuf


# =========================================================================== moteur : structure et chemins
def _est_retour(m: dict, t: dict) -> bool:
    a = m["actions"].get(t.get("action") or "", {}) or {}
    return bool(_RETOUR.match(str(a.get("libelle") or "").strip()) or re.search(r"(?i)press[ _]?back|retour arri", t.get("evenement") or "")
                or re.search(r"(?i)press[ _]?back", str(a.get("libelle") or "")))


_SORTIE = re.compile(r"(?i)logout|d[ée]connex|se d[ée]connecter|_navigation\b|\bnavigation_")


def _est_sortie(m: dict, t: dict) -> bool:
    """Geste qui QUITTE le parcours : retour arrière, déconnexion, onglet de la barre de navigation (Accueil, Menu…)."""
    a = m["actions"].get(t.get("action") or "", {}) or {}
    texte = " ".join(str(x or "") for x in (a.get("libelle"), a.get("cle"), t.get("evenement")))
    return _est_retour(m, t) or bool(_SORTIE.search(texte))


def etats_acces(m: dict) -> set[str]:
    """États HORS du parcours quand un point de départ est choisi : l'accès au départ (connexion, popups d'accueil, tableau
    de bord…) et ce qu'on n'atteint qu'en quittant le parcours. Ils sont le Setup du test : ni cas, ni question, ni
    couverture. = états que le départ n'atteint pas en avançant (sans retour arrière, déconnexion ni onglet de la barre de
    navigation, qui quittent le parcours). Vide si le modèle n'a pas de point de départ choisi (« depart_choisi »)."""
    if not m.get("depart_choisi"):
        return set()
    departs = {k for k, e in m["etats"].items() if e.get("initial")}
    if not departs:
        return set()
    succ: dict = {}
    for t in m["transitions"].values():
        if t.get("validation") != "rejeté" and not _est_sortie(m, t):
            succ.setdefault(t["de"], set()).add(t["vers"])
    vus, pile = set(departs), list(departs)
    while pile:
        for x in succ.get(pile.pop(), ()):
            if x not in vus:
                vus.add(x)
                pile.append(x)
    return set(m["etats"]) - vus


def _actifs(m: dict, mode: str) -> tuple[dict, dict]:
    """mode « verifie » : éléments ÉTABLIS seulement (Confirmé, Observé) ; « exploratoire » : tout sauf le rejeté.
    Les états d'accès (avant le point de départ du parcours) n'en font jamais partie : c'est le Setup du test."""
    ok = cm.etabli if mode == "verifie" else (lambda e: e.get("validation") != "rejeté")
    acces = etats_acces(m)
    etats = {k: e for k, e in m["etats"].items() if ok(e) and k not in acces}
    trans = {}
    for k, t in m["transitions"].items():
        if not (ok(t) and t.get("de") in etats and t.get("vers") in etats):
            continue
        c = m["conditions"].get(t.get("garde") or "")
        if t.get("garde") and (not c or c.get("validation") == "rejeté" or not ok(c)):
            if not t.get("garde_deduite"):
                continue  # transition qui n'existe que par une condition écartée (ou non établie en mode vérifié)
            t = {**t, "garde": "", "issue": ""}  # transition observée : seule la garde rattachée par calcul est écartée
        trans[k] = t
    # transitions jumelles : même départ, même arrivée, même action — l'une observée, l'autre proposée avec une condition.
    # C'est UNE transition (sinon chaque stratégie la couvre deux fois et propose deux fois le même test) : l'établie
    # reste, et reprend la condition de sa jumelle si elle n'en a pas.
    vues: dict = {}
    for k in sorted(trans, key=lambda k: (not cm.etabli(trans[k]), k)):
        t = trans[k]
        a = m["actions"].get(t.get("action") or "", {})
        cle = (t["de"], t["vers"], cm.slug(str(a.get("cle") or a.get("libelle") or t.get("action") or t.get("evenement") or ""), 80), t.get("issue") == "fausse")
        if cle not in vues:
            vues[cle] = k
            continue
        g = vues[cle]
        if t.get("garde") and not trans[g].get("garde"):
            trans[g] = {**trans[g], "garde": t["garde"], "issue": t.get("issue") or "vraie"}
        trans.pop(k)
    # boucle sur l'écran (« le formulaire reste affiché ») qui double un refus modélisé comme état d'erreur : même
    # départ, même action, même condition. Le refus garde l'état d'erreur (son message, sa correction) ; la boucle
    # proposerait le même test une seconde fois, sans résultat attendu.
    def _sign(t):
        a = m["actions"].get(t.get("action") or "", {})
        return (t["de"], cm.slug(str(a.get("cle") or a.get("libelle") or t.get("action") or ""), 80), t.get("garde") or "", t.get("issue") or "")

    refus = {_sign(t) for t in trans.values() if etats[t["vers"]].get("type") == "erreur" and t.get("garde")}
    trans = {k: t for k, t in trans.items() if not (t["de"] == t["vers"] and t.get("garde") and _sign(t) in refus)}
    # écran d'arrivée choisi pour le parcours : le parcours s'arrête là, rien n'est proposé au-delà
    arrivee = m.get("arrivee") or ""
    if arrivee in etats:
        trans = {k: t for k, t in trans.items() if t["de"] != arrivee}
    return etats, trans


def _structure(m: dict, etats: dict, trans: dict) -> dict:
    succ: dict = {k: [] for k in etats}
    pred: dict = {k: [] for k in etats}
    for tid, t in sorted(trans.items()):
        succ[t["de"]].append(tid)
        pred[t["vers"]].append(tid)
    initiaux = [k for k, e in etats.items() if e.get("initial")] or [k for k in etats if not pred[k]] or sorted(etats)[:1]
    finaux = {k for k, e in etats.items() if e.get("final")} or {k for k in etats if not succ[k]}
    vus, file = set(initiaux), deque(initiaux)
    while file:
        x = file.popleft()
        for tid in succ[x]:
            v = trans[tid]["vers"]
            if v not in vus:
                vus.add(v)
                file.append(v)
    atteint: dict = {}  # pour chaque état, les états qu'il atteint (détection des boucles)
    for s in etats:
        a, f = set(), deque([s])
        while f:
            x = f.popleft()
            for tid in succ[x]:
                v = trans[tid]["vers"]
                if v not in a:
                    a.add(v)
                    f.append(v)
        atteint[s] = a
    boucles = sorted(tid for tid, t in trans.items() if t["de"] in atteint[t["vers"]] or t["de"] == t["vers"])
    return {"succ": succ, "pred": pred, "initiaux": initiaux, "finaux": finaux, "accessibles": vus, "boucles": boucles}


def _plus_court(st: dict, trans: dict, depart: list[str], cible) -> list[str] | None:
    """Plus court chemin (transitions) d'un des états de départ vers un état qui satisfait `cible`."""
    prec, file = {d: None for d in depart}, deque(depart)
    while file:
        x = file.popleft()
        if cible(x):
            chemin = []
            while prec[x] is not None:
                tid = prec[x]
                chemin.append(tid)
                x = trans[tid]["de"]
            return chemin[::-1]
        for tid in st["succ"][x]:
            v = trans[tid]["vers"]
            if v not in prec:
                prec[v] = tid
                file.append(v)
    return None


def _complet(st, trans, prefixe: list[str], depart_etat: str, lim: dict) -> list[str]:
    """Préfixe prolongé jusqu'au plus proche état final, sans dépasser le nombre de transitions par scénario."""
    if depart_etat in st["finaux"]:
        return prefixe
    fin = _plus_court(st, trans, [depart_etat], lambda x: x in st["finaux"]) or []
    return prefixe + fin if len(prefixe) + len(fin) <= lim["transitions_par_scenario"] else prefixe


def _par_strategie(strategie: str, m: dict, etats: dict, trans: dict, st: dict, lim: dict, deja: dict | None = None) -> list:
    """Chemins candidats (transitions), leur justification et leur APPORT (ce qu'ils couvrent de nouveau), minimisés.
    `deja` : ce que les scénarios existants couvrent déjà (exclu des cibles : on ne regénère pas l'existant)."""
    deja = deja or {"transitions": set(), "etats": set(), "issues": set(), "paires": set(), "sequences": []}
    nom_e = lambda k: etats[k].get("nom", k)  # noqa: E731
    nom_t = lambda tid: f"{nom_e(trans[tid]['de'])} → {nom_e(trans[tid]['vers'])}"  # noqa: E731
    etab_t = {t for t, x in trans.items() if cm.etabli(x)}
    etab_e = {k for k, x in etats.items() if cm.etabli(x)}

    def vers_etat(e):
        return _plus_court(st, trans, st["initiaux"], lambda x: x == e)

    def via(seq: list[str]) -> list[str] | None:
        p = vers_etat(trans[seq[0]]["de"])
        if p is None:
            return None
        return _complet(st, trans, p + seq, trans[seq[-1]]["vers"], lim)

    cand: list = []
    if strategie == "etats":
        cibles = {e for e in etats if e in st["accessibles"] and e not in deja["etats"]} - set(st["initiaux"])
        etablis = etab_e
        for e in sorted(cibles, key=lambda k: (k not in etab_e, -len(vers_etat(k) or []), k)):
            p = _complet(st, trans, vers_etat(e) or [], e, lim)
            if p:
                cand.append((p, f"Atteint l'état « {nom_e(e)} »."))
    elif strategie in ("transitions", "conditions"):
        ts = [t for t in trans if trans[t]["de"] in st["accessibles"]]
        if strategie == "conditions":
            ts = [t for t in ts if trans[t].get("garde") and (trans[t]["garde"], trans[t].get("issue") or "vraie") not in deja["issues"]]
            cibles = {(trans[t]["garde"], trans[t].get("issue") or "vraie") for t in ts}
            etablis = {(trans[t]["garde"], trans[t].get("issue") or "vraie") for t in ts if t in etab_t}
        else:
            ts = [t for t in ts if t not in deja["transitions"]]
            cibles, etablis = set(ts), etab_t
        for tid in sorted(ts, key=lambda t: (t not in etab_t, -POIDS_PRIORITE.get(trans[t].get("priorite"), 1), t)):
            p = via([tid])
            if p is None:
                continue
            if strategie == "conditions":
                c = m["conditions"].get(trans[tid]["garde"], {})
                cand.append((p, f"Vérifie l'issue {trans[tid].get('issue') or 'vraie'} de la condition « {c.get('libelle', trans[tid]['garde'])} »."))
            else:
                cand.append((p, f"Parcourt la transition « {nom_t(tid)} »."))
    elif strategie == "paires":
        paires = [(t1, t2) for t1 in sorted(trans) for t2 in st["succ"][trans[t1]["vers"]]
                  if trans[t1]["de"] in st["accessibles"] and (t1, t2) not in deja["paires"]]
        cibles = set(paires)
        etablis = {x for x in paires if x[0] in etab_t and x[1] in etab_t}
        for t1, t2 in paires[: lim["chemins"] * 3]:
            p = via([t1, t2])
            if p is not None:
                cand.append((p, f"Enchaîne « {nom_t(t1)} » puis « {nom_t(t2)} »."))
    elif strategie in ("chemins", "critiques"):
        bruts: list = []

        def dfs(x, chemin, usages):
            if len(bruts) >= lim["chemins"] * 3:
                return
            if (x in st["finaux"] and chemin) or len(chemin) >= min(lim["profondeur"], lim["transitions_par_scenario"]):
                bruts.append((list(chemin), "Chemin d'un état initial à un état final." if x in st["finaux"] else "Chemin tronqué à la profondeur maximale."))
                return
            suite = [t for t in st["succ"][x] if usages.get(t, 0) < (1 + lim["passages_boucle"] if t in st["boucles"] else 1)]
            if not suite and chemin:
                bruts.append((list(chemin), "Chemin jusqu'à une impasse (état sans sortie)."))
                return
            for t in suite:
                usages[t] = usages.get(t, 0) + 1
                chemin.append(t)
                dfs(trans[t]["vers"], chemin, usages)
                chemin.pop()
                usages[t] -= 1
        for i in st["initiaux"]:
            dfs(i, [], {})
        bruts = [b for b in bruts if not any(_contient(s, b[0]) for s in deja["sequences"])]  # déjà couverts par un scénario
        if strategie == "critiques":
            bruts = sorted(bruts, key=lambda x: (-_score(x[0], trans, st, m), len(x[0])))[: max(1, min(lim["chemins"], 10))]
            bruts = [(p, f"Chemin prioritaire (score de risque {_score(p, trans, st, m)}) : " + j) for p, j in bruts]
        cand = bruts
        cibles = {tuple(p) for p, _ in cand}
        etablis = {tuple(p) for p, _ in cand if all(t in etab_t for t in p)}
    else:
        raise ValueError(f"Stratégie inconnue : {strategie} ({', '.join(STRATEGIES)})")
    choisis = _abreger(strategie, _minimiser(strategie, _reduire(cand), trans, cibles, etablis)[: lim["chemins"]], trans, st)
    return [(_avec_prealables(x[0], trans, st, m), *x[1:]) for x in choisis]


def _requis(t: dict, m: dict | None) -> list[str]:
    """Conditions que la transition exige (préalables observés en Discovery), sauf celles que le QA a rejetées."""
    conds = (m or {}).get("conditions") or {}
    return [c for c in t.get("requiert") or [] if (conds.get(c) or {}).get("validation") != "rejeté"]


def _avec_prealables(p: list[str], trans: dict, st: dict, m: dict | None = None) -> list[str]:
    """Le chemin passe d'abord par ce qu'exige chaque transition : avant une transition qui « requiert » une condition
    pas encore réalisée sur le chemin, la plus courte boucle qui la « réalise » (une transition qui la réalise) et revient
    au même état est insérée. Ex. « Réserver » requiert l'e-mail et le compte : Validation → Informations de voyage →
    Validation, puis Validation → Compte → Validation, avant « Réserver ». Une condition sans boucle connue reste telle
    quelle (le chemin ne l'invente pas)."""
    if not p or not any(_requis(trans[t], m) for t in p if t in trans):
        return p
    out, realisees = [], set()
    for tid in p:
        t = trans.get(tid) or {}
        for c in _requis(t, m):
            if c in realisees:
                continue
            s = t["de"]
            meilleur = None
            for rid, r in trans.items():
                if c not in (r.get("realise") or []):
                    continue
                aller = [] if r["de"] == s else _plus_court(st, trans, [s], lambda x, cible=r["de"]: x == cible)
                retour = [] if r["vers"] == s else _plus_court(st, trans, [r["vers"]], lambda x: x == s)
                if aller is None or retour is None:
                    continue
                boucle = aller + [rid] + retour
                if meilleur is None or len(boucle) < len(meilleur):
                    meilleur = boucle
            if meilleur:
                out += meilleur
                for x in meilleur:
                    realisees |= set(trans[x].get("realise") or [])
        out.append(tid)
        realisees |= set(t.get("realise") or [])
    return out


def _abreger(strategie: str, choisis: list, trans: dict, st: dict) -> list:
    """Des tests lisibles plutôt qu'un seul chemin interminable : d'abord le parcours de bout en bout (le plus court, de
    l'état initial à un état final), puis chaque variante, coupée juste après ce qu'elle apporte de nouveau. Sans cela
    le calcul du minimum fabrique un chemin qui enchaîne toutes les variantes, ou des variantes qui rejouent tout le
    parcours après leur étape utile (« Back to store » puis de nouveau tout le nominal). Les stratégies qui visent des
    chemins entiers (chemins, critiques) ne sont pas touchées."""
    if strategie in ("chemins", "critiques") or not choisis:
        return choisis
    cibles = set().union(*(a for _, _, a in choisis))
    out, couverts = [], set()
    nominal = _plus_court(st, trans, st["initiaux"], lambda x: x in st["finaux"]) if st["finaux"] else None
    if nominal and _unites(strategie, trans, nominal) & cibles:
        couverts = _unites(strategie, trans, nominal) & cibles
        out.append((nominal, "Parcours de bout en bout, de l'état initial à l'état final.", set(couverts)))
    for p, j, apport in choisis:
        reste = apport - couverts
        if not reste:
            continue  # tout ce que ce chemin apportait est déjà dans un chemin plus court
        dernier = -1
        for i, t in enumerate(p):
            utile = (strategie == "transitions" and t in reste)                 or (strategie == "etats" and (trans[t]["vers"] in reste or (i == 0 and trans[t]["de"] in reste)))                 or (strategie == "paires" and i > 0 and (p[i - 1], t) in reste)                 or (strategie == "conditions" and trans[t].get("garde") and (trans[t]["garde"], trans[t].get("issue") or "vraie") in reste)
            if utile:
                dernier = i
        coupe = p[:dernier + 1] if 0 <= dernier < len(p) - 1 else p
        if any(coupe == x[0] for x in out):
            continue
        acquis = _unites(strategie, trans, coupe) & reste
        out.append((coupe, j, acquis or reste))
        couverts |= acquis
    return out


def _score(p: list[str], trans: dict, st: dict, m: dict | None = None) -> int:
    """Score de risque d'un chemin (stratégie orientée risque) : priorité des transitions, risque métier des actions
    traversées (opération sensible, engagement), refus ou état d'erreur vérifié, état final atteint."""
    s = sum(POIDS_PRIORITE.get(trans[t].get("priorite"), 1) for t in p) + (2 if p and trans[p[-1]]["vers"] in st["finaux"] else 0)
    if m:
        for t in p:
            a = m["actions"].get(trans[t].get("action"), {}).get("libelle", "")
            s += RISQUES[_risque_action(a, m["etats"].get(trans[t]["de"], {}).get("nom", ""))] - 1
            if m["etats"].get(trans[t]["vers"], {}).get("type") == "erreur":
                s += 2
    return s


def _contient(grand: list[str], petit: list[str]) -> bool:
    n = len(petit)
    return any(grand[i:i + n] == petit for i in range(len(grand) - n + 1))


def _reduire(chemins: list[tuple[list[str], str]]) -> list[tuple[list[str], str]]:
    """Élimine les doublons et les chemins entièrement contenus dans un autre chemin retenu (redondants)."""
    uniques = list({tuple(p): (p, j) for p, j in chemins if p}.values())
    return [(p, j) for p, j in uniques if not any(q is not p and len(q) > len(p) and _contient(q, p) for q, _ in uniques)]


# =========================================================================== analyse complète
def analyser(mid: str, strategie: str = "transitions", limites: dict | None = None, mode: str = "exploratoire",
             inclure_couverts: bool = False) -> dict:
    """Analyse du modèle : structure (accessibles, inaccessibles, impasses, boucles, transitions non couvertes),
    informations manquantes, hypothèses, incohérences, et le MINIMUM de chemins qui atteint la couverture demandée,
    chacun avec sa valeur ajoutée. Par défaut, ce que les scénarios existants couvrent déjà n'est pas reciblé (ils sont
    listés comme réutilisés). mode « verifie » : éléments établis seulement. Mis en cache tant que rien n'a changé."""
    m = cm.exiger(mid)
    lim = {**LIMITES_DEFAUT, **{k: int(v) for k, v in (limites or {}).items() if k in LIMITES_DEFAUT and v}}
    if mode not in ("exploratoire", "verifie"):
        raise ValueError("Mode : exploratoire ou verifie.")
    cle = (mid, m.get("empreinte"), m.get("version"), strategie, json.dumps(lim, sort_keys=True), mode, bool(inclure_couverts), _empreinte_bdd(),
           json.dumps({k: h.get("statut") for k, h in (m.get("hypotheses") or {}).items()}, sort_keys=True),
           json.dumps(sorted(m.get("chemins_ecartes") or {})), len(m.get("manquant") or []), len(m.get("incoherences_signalees") or []),
           json.dumps(sorted((k, e.get("validation") or "") for c in cm.COLLECTIONS for k, e in (m.get(c) or {}).items())))
    if cle in _CACHE:
        return json.loads(_CACHE[cle])
    etats, trans = _actifs(m, mode)
    st = _structure(m, etats, trans)
    conception = couverture_conception(m)
    deja = None if inclure_couverts else _deja(m, trans, conception)
    bruts = _par_strategie(strategie, m, etats, trans, st, lim, deja) if etats else []
    try:
        from atelier.discovery import connaissance

        gk = connaissance.construire() if bruts else None
    except Exception:  # noqa: BLE001
        gk = None
    _nommer(m)  # noms d'états uniques et parlants pour les titres, les étapes et les questions
    chemins = [_decrire(m, etats, trans, st, p, j, strategie, conception, apport, gk) for p, j, apport in bruts]
    ecartes = m.get("chemins_ecartes") or {}
    chemins = [c for c in chemins if c["id"] not in ecartes]  # écartés par la QA : plus reproposés
    gardes = {t.get("garde") for t in trans.values() if t.get("garde")}
    issues = {(t["garde"], t.get("issue") or "vraie") for t in trans.values() if t.get("garde")}
    reutilises = [{"scenario": cle_s, "transitions": len(ts), "explicite": cle_s in conception["explicites"]}
                  for cle_s, ts in sorted(conception["par_scenario"].items())]
    hyp = [h for h in (m.get("hypotheses") or {}).values() if h.get("statut") == "proposée"]
    res = {
        "modele": resume(m), "strategie": strategie, "libelle_strategie": STRATEGIES[strategie][0], "mode": mode, "limites": lim,
        "inclure_couverts": bool(inclure_couverts),
        "structure": {"etats": len(etats), "transitions": len(trans), "conditions": len([c for c in m["conditions"].values() if c.get("validation") != "rejeté"]),
                      "initiaux": [_ref(etats, k) for k in st["initiaux"]], "finaux": [_ref(etats, k) for k in sorted(st["finaux"])],
                      "accessibles": len(st["accessibles"]),
                      "inaccessibles": [_ref(etats, k) for k in sorted(set(etats) - st["accessibles"])],
                      "impasses": [_ref(etats, k) for k in sorted(etats) if not st["succ"][k] and k not in st["finaux"]],
                      "boucles": st["boucles"],
                      "transitions_non_couvertes": sorted(set(trans) - set(conception["transitions"])),
                      "conditions_non_rattachees": sorted(k for k, c in m["conditions"].items() if c.get("validation") != "rejeté" and k not in gardes),
                      "issues_non_modelisees": sorted(f"{g} : issue {'fausse' if i == 'vraie' else 'vraie'}" for g, i in issues
                                                      if (g, "fausse" if i == "vraie" else "vraie") not in issues),
                      "niveaux": {n: sum(1 for c in cm.COLLECTIONS for e in m[c].values() if e.get("niveau") == n) for n in cm.NIVEAUX}},
        "chemins": chemins, "reutilises": reutilises, "hypotheses": hyp,
        "manquant": list(m.get("manquant") or []) + _a_confirmer(m), "incoherences": incoherences(m),
    }
    _CACHE[cle] = json.dumps(res, ensure_ascii=False, default=str)
    if len(_CACHE) > 64:
        _CACHE.pop(next(iter(_CACHE)))
    return res


def _ref(etats: dict, k: str) -> dict:
    return {"id": k, "nom": etats[k].get("nom", k), "type": etats[k].get("type", "")}


def _a_confirmer(m: dict) -> list[str]:
    out = []
    for tid, t in m["transitions"].items():
        if t.get("validation") == "rejeté":
            continue
        if t.get("postconditions_a_confirmer"):
            out.append(f"Résultat attendu de la transition {tid} ({m['etats'].get(t['vers'], {}).get('nom', t['vers'])}) : à confirmer.")
    return out


def incoherences(m: dict) -> list[str]:
    out = []
    for tid, t in m["transitions"].items():
        if t.get("validation") == "rejeté":
            continue
        for x in (t.get("de"), t.get("vers")):
            if x not in m["etats"]:
                out.append(f"Transition {tid} : état {x} inconnu.")
            elif m["etats"][x].get("validation") == "rejeté":
                out.append(f"Transition {tid} : relie l'état rejeté {x}.")
        if t.get("garde") and t["garde"] not in m["conditions"]:
            out.append(f"Transition {tid} : condition {t['garde']} inconnue.")
    vus: dict = {}
    for tid, t in m["transitions"].items():
        k = (t.get("de"), t.get("vers"), t.get("action"), t.get("garde"), t.get("issue"))
        if k in vus and t.get("validation") != "rejeté":
            out.append(f"Transitions {vus[k]} et {tid} identiques.")
        vus[k] = tid
    for k, e in m["etats"].items():
        if e.get("source_disparue"):
            out.append(f"État {k} corrigé par le QA mais disparu de sa source (écran retiré ?) : à revoir.")
    out += [x["texte"] for x in m.get("incoherences_signalees") or []]
    return out


# --------------------------------------------------------------------------- lisibilité (titres, étapes, points à confirmer)
_ID_ENTRE_PARENTHESES = re.compile(r"\s*\((?:[a-z0-9]+_)+[a-z0-9]+\)")
_VERBES_IR = {"saisir": "saisis", "choisir": "choisis", "remplir": "remplis", "ouvrir": "ouvre", "revenir": "reviens", "définir": "définis"}


def _sans_id(texte: str) -> str:
    """« continuer (fact_ligne_continuer_btn) » -> « continuer » : l'identifiant technique reste dans la traçabilité."""
    return " ".join(_ID_ENTRE_PARENTHESES.sub("", texte or "").split())


_GENERIQUES = {"", "tap", "toucher", "cliquer", "click element", "attendre et cliquer", "attendre et toucher", "tap element"}
_ID_SEUL_PARENTHESES = re.compile(r"\s*\([A-Za-z][A-Za-z0-9_]*\)")
_PREFIXES_CLE = re.compile(r"^(bouton|image|lien|champ|texte|case|onglet|menu|icone)_")
_PREFIXES_ID = re.compile(r"^(btn|iv|tv|img|ib|et|cb|rb|ll|rl|cl|fl)(?=[a-z])")


_INDEX_CARTE: dict = {"t": 0.0, "ecrans": {}}


def _ecran_carte(eid: str) -> dict:
    """Écran de la carte par identifiant (ou ancien identifiant fusionné), depuis un index relu toutes les 10 s : la
    carte entière n'est pas relue pour chaque nom d'action ou d'écran (des centaines par analyse)."""
    import time

    from atelier.discovery import carte

    if time.time() - _INDEX_CARTE["t"] > 10:
        idx = {}
        for e in carte.ecrans():
            for k in [e.get("id"), e.get("nom")] + list(e.get("ids_fusionnes") or []) + list(e.get("alias") or []):
                if k:
                    idx.setdefault(k, e)
        _INDEX_CARTE.update(t=time.time(), ecrans=idx)
    e = _INDEX_CARTE["ecrans"].get(eid)
    if e is None:
        raise KeyError(eid)
    return e


_TECH_MOTS = {"btn", "iv", "tv", "img", "ib", "bg", "et", "cb", "ll", "rl", "cl", "fl", "view", "button", "bouton", "image", "lien", "texte"}
_PAS_UNE_BRANCHE = re.compile(r"(view|overlay|panel|space|container|indicator|layout|scroll|background|gradient|separator|divider|"
                              r"subtitles?|chip|card|blur|root|content|shimmer|placeholder|progress|loader|^dot$|traduction|input|field|champ)", re.I)


def _nom_branche(lib: str, cle: str) -> str:
    """Nom d'un bouton jamais touché pour le graphe : son texte s'il en a un (« Deviens client »), sinon son identifiant
    rendu lisible (« btnOpenAccount » -> « Open account ») ; vide pour un conteneur de mise en page (pas une branche)."""
    if lib and " " in lib and not re.match(r"^\w+$", lib):
        return "" if _PAS_UNE_BRANCHE.search(lib) and len(lib.split()) <= 2 else lib
    brut = lib or re.sub(r"^(bouton|lien|onglet)_", "", cle)
    mots = [m.lower() for m in re.findall(r"[A-ZÀ-Ý]?[a-zà-ÿ]+|[A-Z]+(?![a-z])|\d+", brut.replace("_", " "))]
    while mots and mots[0] in _TECH_MOTS:
        mots.pop(0)
    mots = [m for m in mots if m not in ("view", "button")]
    nom = " ".join(mots)
    if not nom or _PAS_UNE_BRANCHE.search(" ".join(mots)) or len(nom) < 3:
        return ""
    return nom[:1].upper() + nom[1:]


def _cle_lisible(cle: str) -> str:
    """« bouton_btnadd » -> « Add », « login_submit_btn » -> « Login submit »."""
    c = _PREFIXES_CLE.sub("", cle or "")
    c = _PREFIXES_ID.sub("", c)
    c = re.sub(r"_?(btn|button|bouton)$", "", c)
    c = re.sub(r"([a-z])([A-Z])", r"\1 \2", c).replace("_", " ").strip()
    return c[:1].upper() + c[1:] if c else ""


def _phrase_normale(lib: str) -> str:
    """« Passer L Ecran De Selection » (nom de keyword Robot) -> « Passer l'ecran de selection »."""
    mots = lib.split()
    if len(mots) >= 3 and sum(1 for w in mots if w[:1].isupper()) >= len(mots) - 1:
        lib = re.sub(r"^([LDJ]')(\w)", lambda x: x.group(1) + x.group(2).lower(), mots[0]) + " " + " ".join(w if w.isupper() and len(w) > 1 else w.lower() for w in mots[1:])
        lib = re.sub(r"\b([ldj]) (?=[aeiouyéèêàâ])", r"\1'", lib, flags=re.I)
    return lib


def libelle_action(m: dict, a: dict, evenement: str = "") -> str:
    """Libellé humain d'une action du modèle : son libellé s'il dit quelque chose, sinon celui de l'élément touché dans
    la carte (« tap », « Attendre Et Cliquer » ne disent rien), sinon la clé de l'élément rendue lisible."""
    lib = str((a or {}).get("libelle") or evenement or "").strip()
    if lib.lower().startswith("tap "):
        lib = lib[4:]
    m_lien = re.match(r"(?i)^(?:sur\s+)?(?:le |la |l'|un |une )?(?:lien|bouton|onglet|menu)\s+(.+)$", lib)
    if m_lien:  # « sur le lien « politique de retour » du footer » -> « politique de retour »
        cible = m_lien.group(1).strip()
        g = re.match(r"^«\s*([^»]+?)\s*»", cible)
        lib = g.group(1) if g else re.sub(r"(?i)^sur\s+", "", lib)  # sans nom entre guillemets : « un lien du footer »
    lib = _ID_SEUL_PARENTHESES.sub("", _sans_id(lib)).strip()
    lib = re.sub(r"^(given|when|then|and|but|étant donné( que)?|quand|alors|et|mais)\s+", "", lib, flags=re.I).strip()
    technique = bool(lib) and " " not in lib and ("_" in lib or lib.lower() == lib)
    if lib.lower() in _GENERIQUES or technique:
        cle = (a or {}).get("cle") or (lib if technique and lib.lower() not in _GENERIQUES else "")
        el_lib = ""
        try:
            from atelier.discovery import carte
            from atelier.discovery.parsing import donnee_probable

            el = ((_ecran_carte(((a or {}).get("ecran") or "").split(":", 1)[-1]).get("elements") or {}).get(cle) or {}) if cle else {}
            x = str(el.get("libelle") or "").strip()
            if x and (" " in x or x[:1].isupper()) and not donnee_probable(x):
                el_lib = x
        except (KeyError, ValueError, RuntimeError):
            pass
        lib = el_lib or _cle_lisible(cle) or _nom_dans_locator(a) or ("Toucher l'écran" if lib.lower() in _GENERIQUES else lib)
    return _phrase_normale(lib)


_NOM_LOCATOR = re.compile(r"""(?:\[name=|\bname=|^text=|\btext=|has-text\(|accessibility_id=|content-desc=)\s*["']?([^"'\]\)]{2,60})""", re.I)


def _nom_dans_locator(a: dict) -> str:
    """Élément touché que la carte n'a pas reconnu (« role=link[name="1 month consulting" i] >> nth=0 ») : son nom
    accessible ou son texte, lu dans le locator. Mieux que « je touche l'écran ». Web et mobile."""
    for loc in list((a or {}).get("locators") or []) + [str((a or {}).get("locator") or "")]:
        m = _NOM_LOCATOR.search(str(loc).split(":", 1)[-1] if re.match(r"^(web|android|ios):", str(loc)) else str(loc))
        if m:
            return m.group(1).strip()
    return ""


# Libellés d'éléments en « -er » qui ne sont pas des verbes français : « Register » n'est pas « je registe »
_PAS_UN_VERBE = frozenset("""register order filter transfer customer user footer header banner number other enter answer offer partner
    manager browser server power cover master never under after later member letter center computer newsletter folder reminder
    consumer provider helper viewer player owner seller buyer reader writer loader checker picker slider poster trigger buffer
    counter printer scanner router carrier courier cashier dossier panier papier premier dernier fichier clavier calendrier
    courrier atelier particulier financier""".split())


def _je(verbe_phrase: str) -> str:
    """« saisir la référence puis valider » -> « je saisis la référence puis je valide »."""
    morceaux = []
    for bout in re.split(r"\s+puis\s+", verbe_phrase.strip()):
        mots = bout.split(" ", 1)
        v = mots[0].lower()
        if "&" in bout or re.search(r"(?i)\s(et|&)\s+\w+er\b", bout):  # libellé de bouton à deux verbes (« Payer & Envoyer ») : pas une phrase
            morceaux.append(bout)
            continue
        if v in _VERBES_IR:
            c = _VERBES_IR[v]
        elif v.endswith("er") and len(v) > 3 and v not in _PAS_UN_VERBE:
            c = re.sub(r"é([^aeéèêiouy]+)$", r"è\1", v[:-2]) + "e"  # gérer -> je gère, régler -> je règle
        else:
            morceaux.append(bout)
            continue
        sujet = "j'" if c[:1] in "aeéèêiouy" else "je "
        morceaux.append(sujet + c + (" " + mots[1] if len(mots) > 1 else ""))
    return " puis ".join(morceaux)


import threading as _threading

_CTX = _threading.local()  # noms uniques du modèle que CE fil est en train de rédiger (posés par _nommer)
_GENERIQUE = re.compile(r"^(Écran sans titre|Écran de .+)$")


def _textes_ecran(etat: dict) -> list[str]:
    """Vrais textes affichés par l'écran d'un état (ni identifiant, ni donnée, ni élément variable), dans l'ordre de la carte."""
    from atelier.discovery.parsing import donnee_probable

    try:
        e = _ecran_carte((etat.get("ecran") or "").split(":", 1)[-1])
    except (KeyError, ValueError, RuntimeError):
        return []
    out = []
    for el in (e.get("elements") or {}).values():
        x = " ".join(str(el.get("libelle") or "").split())
        if 4 <= len(x) <= 40 and (" " in x or x[:1].isupper()) and not re.match(r"^[a-z]+[A-Z]\w*$|^\w+_\w+$", x) \
                and not donnee_probable(x) and not el.get("variable") and x not in out:
            out.append(x)
    return out


def _nommer(m: dict) -> dict:
    """Donne à chaque état du modèle un nom UNIQUE et parlant, sans rien écrire dans le modèle :
    - un écran sans titre prend le nom de l'action qui y mène (« Après « Se connecter » ») ;
    - plusieurs écrans de même titre (les étapes d'un formulaire sous le même bandeau) sont distingués par un texte que
      seul cet écran affiche (« Transfert de scolarité · Bénéficiaire »), sinon par l'action qui y mène.
    {état: nom}. Les fonctions de rédaction (titres, étapes, graphe) lisent ces noms par nom_lisible."""
    etats = {k: e for k, e in (m.get("etats") or {}).items() if e.get("validation") != "rejeté"}
    base = {k: _nom_brut({**e, "id": k}) for k, e in etats.items()}
    arrivees: dict = {}
    for tr in (m.get("transitions") or {}).values():
        if tr.get("validation") == "rejeté" or tr.get("vers") not in etats or tr.get("de") == tr.get("vers"):
            continue
        g = libelle_action(m, (m.get("actions") or {}).get(tr.get("action")) or {}, tr.get("evenement") or "")
        if g and g != "Toucher l'écran":
            arrivees.setdefault(tr["vers"], []).append(g)
    par = lambda k: max(set(arrivees[k]), key=arrivees[k].count) if arrivees.get(k) else ""  # noqa: E731
    noms = dict(base)
    for k in etats:  # écran sans titre : nommé par la façon d'y arriver
        if _GENERIQUE.match(base[k]) and par(k):
            noms[k] = f"Après « {par(k)} »"
    groupes: dict = {}
    for k, n in noms.items():
        groupes.setdefault(n.casefold(), []).append(k)
    for ks in groupes.values():
        if len(ks) < 2:
            continue
        textes = {k: _textes_ecran(etats[k]) for k in ks}
        pris: set = set()
        for i, k in enumerate(ks):
            ailleurs = {x for j in ks if j != k for x in textes[j]}
            propre = next((x for x in textes[k] if x not in ailleurs and x.casefold() != noms[k].casefold()), "")
            suffixe = propre or (f"après « {par(k)} »" if par(k) else "")
            candidat = f"{noms[k]} · {suffixe}" if suffixe else noms[k]
            if candidat.casefold() in pris or not suffixe:
                candidat = f"{candidat} ({i + 1})" if i or candidat.casefold() in pris else candidat
            pris.add(candidat.casefold())
            noms[k] = candidat
    contexte: dict = {}
    for k, e in etats.items():
        cle = (str(e.get("nom") or k), e.get("ecran") or "")
        contexte[cle] = noms[k] if cle not in contexte else contexte[cle]  # deux états de même nom et même écran : le premier
    _CTX.noms, _CTX.modele = contexte, m.get("id")
    return noms


def nom_lisible(etat: dict) -> str:
    """Nom d'un état pour un humain : celui, unique dans son modèle, que _nommer lui a donné ; sinon son nom brut."""
    connu = (getattr(_CTX, "noms", None) or {}).get((str(etat.get("nom") or etat.get("id") or ""), etat.get("ecran") or ""))
    return connu or _nom_brut(etat)


def _nom_brut(etat: dict) -> str:
    """« login_formulaire_vide » -> « Login formulaire vide » ; un écran sans nom (« e_b70c0fb6 ») prend son titre dans
    la carte, sinon le premier vrai texte qu'il affiche."""
    nom = str(etat.get("nom") or etat.get("id") or "")
    if " " in nom:
        return nom
    if etat.get("type") != "ecran":
        return (nom.replace("_", " ")[:1].upper() + nom.replace("_", " ")[1:]) if "_" in nom else nom
    if re.match(r"^e_[0-9a-f]{6,}$|^[a-z]+[A-Z]\w*$", nom):  # identifiant d'écran ou nom technique (« tvLabel »)
        try:
            from atelier.discovery import carte

            e = _ecran_carte((etat.get("ecran") or nom).split(":", 1)[-1])
            titre = (e.get("titre") or "").strip()
            if titre and (" " in titre or not re.match(r"^[a-z]+[A-Z]\w*$|^\w+_\w+$", titre)):
                return titre
            if e.get("nom") and not re.match(r"^e_[0-9a-f]{6,}$", e["nom"]):
                return e["nom"].replace("_", " ").capitalize()
            from atelier.discovery.parsing import donnee_probable

            for el in (e.get("elements") or {}).values():  # le premier vrai texte affiché (pas un identifiant, pas une donnée)
                x = str(el.get("libelle") or "").strip()
                if 4 <= len(x) <= 50 and (" " in x or x[:1].isupper()) and not re.match(r"^[a-z]+[A-Z]\w*$|^\w+_\w+$", x) \
                        and not donnee_probable(x) and not el.get("variable"):
                    return x
            return f"Écran de {e['module']}" if e.get("module") else "Écran sans titre"
        except (KeyError, ValueError, RuntimeError):
            return "Écran sans titre"
    if "_" not in nom:
        # « panier » comme « Fiche produit » : un nom d'écran en un mot prend aussi sa majuscule (sigles inchangés)
        return nom[:1].upper() + nom[1:] if etat.get("type") == "ecran" and nom.islower() else nom
    n = nom.replace("_", " ").strip()
    return n[:1].upper() + n[1:]


def action_lisible(a: dict, evenement: str = "", m: dict | None = None) -> str:
    """Une action du modèle en étape métier : « je saisis la référence », « j'ouvre l'écran du facturier »,
    « la réponse du facturier arrive » (événement du système, pas un geste)."""
    lib = libelle_action(m or {}, a, evenement)
    if not lib:
        return "l'événement attendu se produit"
    if lib.strip().lower() == "navigation":  # changement de page dont aucun geste n'a été relevé : ce n'est pas un « toucher »
        return "la page change (geste non relevé, à préciser)"
    bas = lib[:1].lower() + lib[1:] if lib[1:2].islower() else lib
    if bas.startswith(("je ", "j'")):
        return bas
    if bas.startswith(("ouverture de ", "ouverture du ")):
        return "j'ouvre " + bas.split(" ", 2)[2]
    if bas.startswith("clic sur "):  # « clic sur « Store » » : un geste, pas un élément à toucher
        return "je clique sur " + bas[len("clic sur "):]
    for debut, verbe in (("saisie d'une ", "je saisis une "), ("saisie d'un ", "je saisis un "), ("saisie de la ", "je saisis la "),
                         ("saisie du ", "je saisis le "), ("saisie des ", "je saisis les "), ("saisie de ", "je saisis ")):
        if bas.startswith(debut):
            return verbe + bas[len(debut):]
    geste = _geste_nomme(bas)  # « retrait du produit » -> « je retire le produit » : un geste, pas un élément à toucher
    if geste:
        return geste
    if bas.startswith(("réponse ", "retour ", "fin ", "chargement ", "affichage ", "expiration ")):
        art = "l'" if bas[:1] in "aeéèêiouy" else ("la " if bas.startswith(("réponse", "fin", "expiration")) else "le ")
        return f"{art}{bas} arrive"
    phrase = _je(bas)
    if phrase != bas:
        return phrase
    return "je touche l'écran" if lib == "Toucher l'écran" else f"je touche « {lib} »"


_NOMS_DE_GESTE = {"envoi": "j'envoie", "soumission": "je soumets", "correction": "je corrige", "ouverture": "j'ouvre",
                   "retrait": "je retire", "modification": "je modifie", "suppression": "je supprime", "ajout": "j'ajoute",
                   "validation": "je valide", "sélection": "je sélectionne", "selection": "je sélectionne", "annulation": "j'annule",
                   "confirmation": "je confirme", "fermeture": "je ferme", "choix": "je choisis", "activation": "j'active",
                   "désactivation": "je désactive", "consultation": "je consulte", "recherche": "je recherche"}
_ARTICLES = (("de la ", "la "), ("de l'", "l'"), ("du ", "le "), ("des ", "les "), ("d'une ", "une "), ("d'un ", "un "), ("de ", ""))


def _geste_nomme(bas: str) -> str:
    """Geste de l'utilisateur écrit comme un nom (libellé proposé par l'IA ou un humain) remis en étape « je … » :
    « retrait du produit du panier » -> « je retire le produit du panier », « retour au magasin » -> « je reviens au
    magasin », « retour arrière » -> « je reviens en arrière ». Vide si ce n'est pas un geste nommé."""
    b = bas.strip()
    if re.match(r"^retour (en )?arrière\b", b):  # « retour arrière du navigateur »
        return "je reviens en arrière"
    m = re.match(r"^(double[- ]clic|double[- ]toucher|appui long|clic) sur (?:le |la |l'|un |une )?(.+)$", b)
    if m:  # « double clic sur bouton_add_to_bag » -> « je touche deux fois « Add to bag » »
        cible = m.group(2).strip(" «»\"")
        cible = _cle_lisible(cible) if re.fullmatch(r"[a-z0-9]+(_[a-z0-9]+)+", cible) else cible
        geste = {"clic": "je touche", "appui long": "j'appuie longuement sur"}.get(m.group(1).replace("-", " "), "je touche deux fois")
        return f"{geste} « {cible} »"
    m = re.match(r"^retour (au |aux |à la |à l'|à |en |vers )(.+)$", b)
    if m:
        return f"je reviens {m.group(1)}{m.group(2)}"
    m = re.match(r"^nouvel(?:le)? (.+)$", b)
    if m:  # « nouvel envoi du formulaire » -> « j'envoie de nouveau le formulaire »
        suite = m.group(1)
        g = next((v + suite[len(d):] for d, v in (("saisie de la ", "je saisis la "), ("saisie du ", "je saisis le "), ("saisie des ", "je saisis les "),
                                                   ("saisie de ", "je saisis ")) if suite.startswith(d)), "") or _geste_nomme(suite)
        if g:
            mots = g.split(" ", 2) if g.startswith("je ") else [""] + g.split(" ", 1)
            verbe, reste = (f"je {mots[1]}" if g.startswith("je ") else mots[1]), (mots[2] if len(mots) > 2 else "")
            return f"{verbe} de nouveau {reste}".rstrip()
    if b.startswith("saisie "):  # « saisie d'un nouvel identifiant, du mot de passe… » : laissé aux règles « saisie de … »
        return ""
    mot, _, reste = b.partition(" ")
    verbe = _NOMS_DE_GESTE.get(mot)
    if not verbe or not reste:
        return ""
    for de, art in _ARTICLES:
        if reste.startswith(de):
            return f"{verbe} {art}{reste[len(de):]}"
    return ""


def resultat_lisible(etat: dict) -> str:
    if etat.get("type") == "erreur":
        return f"le message « {nom_lisible(etat)} » s'affiche"
    if etat.get("type") == "ecran":
        return f"l'écran « {nom_lisible(etat)} » s'affiche"
    return f"« {nom_lisible(etat)} » s'affiche"


def titre_metier(m: dict, sts: list[str], p: list[str], conds: list[dict], apport: set | None = None) -> str:
    """Ce que le test vérifie, en une ligne, sans flèches : « Paiement effectué, puis fermer », « Aucune facture à payer,
    puis retour à … ». Le chemin complet reste dans « chemin_complet »."""
    etats, trans = m["etats"], m["transitions"]
    if not sts:
        return "Parcours vide"
    erreurs = [x for x in sts if etats[x].get("type") == "erreur"]
    if erreurs:  # le cas existe pour CE refus : c'est lui qui le nomme (trois refus = trois titres distincts dès le début)
        noms = [nom_lisible(etats[x]) for x in erreurs]  # « Inscription refusée : identifiant déjà utilisé »
        tete = noms[-1].split(" : ", 1)[0] if " : " in noms[-1] else "Refus"
        motifs = [n.split(" : ", 1)[1] if " : " in n else n for n in noms]
        if len(motifs) == 1:
            titre = f"{motifs[0][:1].upper() + motifs[0][1:]} : {tete[:1].lower() + tete[1:]}"
        elif len(set(motifs)) == 1:  # le même refus deux fois : le nouvel envoi est encore refusé
            titre = f"{motifs[0][:1].upper() + motifs[0][1:]} : {tete[:1].lower() + tete[1:]}, puis de nouveau au nouvel envoi"
        else:  # un refus, puis un autre : les deux motifs, dans l'ordre
            suite = [x for i, x in enumerate(motifs) if i == 0 or x != motifs[i - 1]]
            titre = f"{suite[0][:1].upper() + suite[0][1:]}, puis {', puis '.join(suite[1:])} : {tete[:1].lower() + tete[1:]} à chaque envoi"
        return (titre if sts[-1] == erreurs[-1] else f"{titre}, puis acceptée après correction")[:160]
    fin0 = etats[sts[-1]]
    if fin0.get("type") == "metier" and len(sts) > 1:  # parcours qui aboutit à un état métier : son objectif
        base = re.sub(r"^(Parcours|Module|Fonctionnalité)\s+", "", str(m.get("nom") or "")).strip()
        nf = nom_lisible(fin0)
        return (f"{base} : {nf[:1].lower() + nf[1:]}" if base else nf)[:160]
    nouvelles = [x for x in p if apport and x in apport]
    base = re.sub(r"^(Parcours|Module|Fonctionnalité)\s+", "", str(m.get("nom") or "")).strip()
    if base and p:  # titre métier : l'objectif du parcours, puis ce que ce cas a de propre (jamais « écran : action, vers … »)
        titre = _titre_objectif(m, base, sts, p, nouvelles)
        cond = next((c for c in reversed(conds) if c["id"] == trans[p[-1]].get("garde")), None)
        if cond:
            titre += f" — si « {cond['libelle'][:60]} » {'n’est pas vrai' if cond['issue'] == 'fausse' else ''}".rstrip()
        return _court(titre, 140)
    if nouvelles and len(p) > 1:  # le cas existe pour CETTE transition jamais testée : c'est elle qui le nomme
        tn = trans[nouvelles[-1]]  # la plus proche de la fin : la plus distinctive
        g = libelle_action(m, m["actions"].get(tn.get("action"), {}) or {}, tn.get("evenement", ""))
        titre = f"{nom_lisible(etats[tn['de']])} : {g[:1].lower() + g[1:] if g[1:2].islower() else g}"
        if tn["vers"] != tn["de"]:
            titre += f", vers « {nom_lisible(etats[tn['vers']])} »"
        return titre[:160]
    fin = etats[sts[-1]]
    nom_fin = nom_lisible(fin)
    avant = nom_lisible(etats[sts[-2]]) if len(sts) > 1 else ""
    derniere = trans[p[-1]] if p else {}
    geste = libelle_action(m, m["actions"].get(derniere.get("action"), {}) or {}, derniere.get("evenement", "")) if derniere else ""
    geste = geste[:1].lower() + geste[1:] if geste[1:2].islower() else geste  # « OK », « OTP » gardent leurs capitales
    if len(sts) == 1:
        titre = nom_fin
    elif len(sts) > 1 and sts[-1] == sts[-2]:  # reste sur le même état (saisie refusée, case cochée…)
        titre = f"{nom_fin} : {geste}" if geste else nom_fin
    elif sts[-1] in sts[:-1]:
        titre = f"{avant} : {geste}, retour à « {nom_fin} »" if geste else f"{avant}, puis retour à « {nom_fin} »"
    elif " " not in str(fin.get("nom") or "") and fin.get("type") == "ecran" and avant:
        titre = f"{avant}, puis {geste}" if geste else f"{avant}, puis « {nom_fin} »"
    else:
        titre = f"Jusqu'à « {nom_fin} »"
    cond = next((c for c in reversed(conds) if p and c["id"] == trans[p[-1]].get("garde")), None)
    if cond:
        titre += f" — si « {cond['libelle'][:60]} » {'n’est pas vrai' if cond['issue'] == 'fausse' else ''}".rstrip()
    return titre[:160]


def _titre_affiche(etat: dict) -> str:
    """Ce que l'utilisateur lit en haut de l'écran (titre de la carte : « Code de confirmation »), sinon le nom lisible
    de l'état : un titre de cas parle de ce qu'on voit, pas du nom interne de l'écran (« confirmation_achat »)."""
    try:
        t = str((_ecran_carte((etat.get("ecran") or "").split(":", 1)[-1]) or {}).get("titre") or "").strip()
    except (KeyError, ValueError, RuntimeError):
        t = ""
    return t if t and not _GENERIQUE.match(t) and len(t) > 2 else nom_lisible(etat).strip()


_BOUTONS = {"close": "Fermer", "negative": "Annuler", "positive": "Confirmer", "validate": "Valider", "cancel": "Annuler",
            "ok": "OK", "back": "Retour", "next": "Suivant", "continue": "Continuer", "submit": "Envoyer", "delete": "Supprimer"}


def _court(t: str, n: int = 40) -> str:
    return t if len(t) <= n else t[:n - 1].rsplit(" ", 1)[0] + "…"


def _geste_titre(m: dict, t: dict) -> str:
    """Le geste d'une transition pour un titre : « retour arrière », sinon le libellé du bouton entre guillemets."""
    a = m["actions"].get(t.get("action"), {}) or {}
    lib = str(a.get("libelle") or "").strip()
    if re.fullmatch(r"[«\"][^«»\"]*[»\"]", lib):  # libellé entièrement entre guillemets : sans eux (jamais un seul retiré)
        lib = lib[1:-1].strip()
    if _RETOUR.match(lib) or _RETOUR.match(action_lisible(a, t.get("evenement", ""), m).strip()):
        return "retour arrière"
    if not lib or re.fullmatch(r"[a-z0-9]+(_[a-z0-9]+)+", lib):  # pas d'action nommée, ou une clé technique
        # (« bouton_btnnegative ») : le geste lisible à l'infinitif (« j'annule » -> « annuler », « je touche « X » » -> « X »)
        g = action_lisible(a, t.get("evenement", ""), m).strip()
        mo = re.fullmatch(r"je touche « (.+) »", g)
        if mo:  # bouton nommé en anglais par son identifiant (btnClose) : son libellé français habituel
            return f"« {_BOUTONS.get(mo.group(1).strip().lower(), mo.group(1))} »"
        mo = re.fullmatch(r"(?:je |j')(\w+?)(e|es)\b(.*)", g)
        if mo and not g.startswith(("je touche", "je clique")):
            return re.sub(r"è([^aeéèêiouy]+)$", r"é\1", mo.group(1)) + "er" + mo.group(3)
        lib = g or "l'action"
    lib = _cle_lisible(lib) if re.fullmatch(r"[a-z0-9]+(_[a-z0-9]+)+", lib) else lib
    if lib[:1].islower() and " " in lib:  # déjà une phrase (« je touche l'écran », « fin du chargement ») : sans guillemets
        return re.sub(r"^je ", "", re.sub(r"^je (touche|tape|clique)( sur)? ", "toucher ", lib))
    return f"« {lib} »"


def _titre_objectif(m: dict, base: str, sts: list[str], p: list[str], nouvelles: list[str]) -> str:
    """« Ajout de bénéficiaire jusqu'à « Code de confirmation » », « Ajout de bénéficiaire : « Annuler » sur « Confirmes-tu
    l'ajout ? » », « Ajout de bénéficiaire : retour arrière depuis « Bénéficiaires » »."""
    E, T = m["etats"], m["transitions"]
    fin, tn = E[sts[-1]], T[(nouvelles or p)[-1]]
    if tn is T[p[-1]] and (fin.get("final") or not nouvelles) and sts[-1] not in sts[:-1]:
        return f"{base} jusqu'à « {_court(_titre_affiche(fin))} »"
    g, de = _geste_titre(m, tn), _court(nom_lisible(E[tn["de"]]).strip())
    titre = f"{base} : {g} depuis « {de} »" if g == "retour arrière" else f"{base} : {g} sur « {de} »"
    if sts[-1] in sts[:-1] and tn is T[p[-1]]:
        titre += f", retour à « {_court(nom_lisible(fin).strip(), 30)} »"
    return titre


def documentation_cas(m: dict, sts: list[str], p: list[str], conds: list[dict]) -> list[str]:
    """Ce que fait le test, en quelques lignes lisibles par un non-automaticien : ce qu'il vérifie, d'où il part, son
    déroulé (gestes clés) et le résultat attendu. Tiré du modèle seulement : rien n'est inventé."""
    E, T, A = m["etats"], m["transitions"], m["actions"]
    if not sts:
        return []
    fin = nom_lisible(E[sts[-1]])
    erreurs = [x for x in sts if E[x].get("type") == "erreur"]
    if erreurs:
        refus = " puis « ".join(dict.fromkeys(nom_lisible(E[x]) for x in erreurs)).replace(" puis « ", " », puis « ")
        repete = len(erreurs) > 1 and len({nom_lisible(E[x]) for x in erreurs}) == 1
        lignes = [f"Vérifie le refus « {refus} »" + (" (encore refusé au nouvel envoi)" if repete else "")
                  + (", puis que la correction est acceptée." if sts[-1] != erreurs[-1] else ".")]
    else:
        lignes = [f"Vérifie que le parcours aboutit à « {fin} »."]
    lignes.append(f"Départ : {nom_lisible(E[sts[0]])}.")
    gestes = []
    for t in p:
        g = libelle_action(m, A.get(T[t].get("action"), {}) or {}, T[t].get("evenement") or "").strip()
        if g and (not gestes or gestes[-1] != g):
            gestes.append(g)
    if gestes:
        lignes.append("Déroulé : " + " → ".join(gestes[:6]) + (" → …" if len(gestes) > 6 else "") + ".")
    situations = [c["libelle"][:160] + (" (non remplie)" if c.get("issue") == "fausse" else "") for c in conds if c.get("libelle")]
    if situations:
        lignes.append("Situation : " + " ; ".join(dict.fromkeys(situations)) + ".")
    post = str(T[p[-1]].get("postconditions") or "").strip() if p else ""
    lignes.append(f"Résultat attendu : {post or fin}".rstrip(".") + ".")
    return lignes


def etapes_lisibles(m: dict, sts: list[str], p: list[str]) -> list[dict]:
    """Étapes Gherkin lisibles du chemin, chacune marquée sûre (observée, validée) ou à confirmer : la pastille remplace
    les « (à confirmer) » répétés dans le texte. {mot, texte, sur, transition, condition}."""
    E, T, A, C = m["etats"], m["transitions"], m["actions"], m["conditions"]
    out = []
    if not sts:
        return out
    e0 = E[sts[0]]
    ecran0 = str(e0.get("ecran") or "").split(":", 1)[-1] if str(e0.get("ecran") or "").startswith("ecran:") else ""
    out.append({"mot": "Étant donné", "texte": f"que je suis sur l'écran {nom_lisible(e0) if e0.get('type') == 'ecran' else ecran0}"
                 if e0.get("type") == "ecran" or ecran0
                 else f"que je suis sur « {nom_lisible(e0)} »", "sur": cm.etabli(e0)})
    for tid in p:
        t = T[tid]
        if t.get("garde") and C.get(t["garde"], {}).get("validation") != "rejeté":
            c = C.get(t["garde"], {})
            lib = str(c.get("libelle") or "")
            premier = re.split(r"[\s'’]", lib, maxsplit=1)[0]
            lib = lib if len(premier) > 1 and premier.isupper() else lib[:1].lower() + lib[1:]  # « OTP correct » garde son sigle
            out.append({"mot": "Étant donné", "texte": f"que {lib}" if t.get("issue") != "fausse" else f"que ce n'est pas le cas : {lib}",
                        "sur": c.get("confiance") == "confirmée", "condition": t["garde"]})
        out.append({"mot": "Quand", "texte": action_lisible(A.get(t.get("action"), {}), t.get("evenement", ""), m),
                    "sur": cm.etabli(t), "transition": tid})
        cible = E[t["vers"]]
        texte = t.get("postconditions") if t.get("postconditions") and not t.get("postconditions_a_confirmer") else resultat_lisible(cible)
        if re.match(r"^l'écran .+ est affiché$", texte or ""):  # postcondition tirée d'un identifiant : le nom lisible
            texte = resultat_lisible(cible)
        if t["de"] == t["vers"] and not (t.get("postconditions") and not t.get("postconditions_a_confirmer")):
            # même écran avant et après : « l'écran Panier s'affiche » ne prouve rien ; c'est l'effet du geste qui compte
            texte = effet_attendu(A.get(t.get("action"), {}), t.get("evenement", ""), m, cible)
        out.append({"mot": "Alors", "texte": texte, "sur": cm.etabli(t) and not t.get("postconditions_a_confirmer"), "transition": tid})
    return out


_PARTICIPES = {"modification": "mis à jour", "mise à jour": "mis à jour", "retrait": "retiré", "suppression": "supprimé",
               "ajout": "ajouté", "sélection": "sélectionné", "selection": "sélectionné", "validation": "validé",
               "activation": "activé", "désactivation": "désactivé", "choix": "choisi", "annulation": "annulé",
               "confirmation": "confirmé", "saisie": "pris en compte"}


def _accorder(participe: str, article: str) -> str:
    """« mis à jour » + « la » -> « mise à jour » ; + « les » -> « mis à jour » au pluriel (« retirés »)."""
    premier, _, reste = participe.partition(" ")
    if article in ("la ", "une "):
        premier = premier + "e"
    elif article == "les ":
        premier = premier + ("" if premier.endswith("s") else "s")
    return f"{premier} {reste}".strip()


def effet_attendu(a: dict, evenement: str = "", m: dict | None = None, ecran: dict | None = None) -> str:
    """Résultat d'un geste qui laisse sur le même écran : son effet, tiré du libellé du geste (« modification de la
    quantité du produit » -> « la quantité du produit est mise à jour ») ; sinon une phrase qui demande de le préciser
    (l'étape reste à confirmer). Valable pour toute application."""
    lib = libelle_action(m or {}, a, evenement).strip()
    bas = lib[:1].lower() + lib[1:]
    for nom, participe in sorted(_PARTICIPES.items(), key=lambda x: -len(x[0])):
        if bas.startswith(nom + " "):
            reste = bas[len(nom) + 1:]
            for de, art in (("de la ", "la "), ("de l'", "l'"), ("du ", "le "), ("des ", "les "), ("d'une ", "une "), ("d'un ", "un ")):
                if reste.startswith(de):
                    objet = art + reste[len(de):]
                    return f"{objet} {'sont' if art == 'les ' else 'est'} {_accorder(participe, art)}"
    nom = nom_lisible(ecran) if ecran else "l'écran"
    return f"l'écran « {nom} » reste affiché et montre l'effet de l'action (à préciser)"


def points_a_confirmer(m: dict, sts: list[str], p: list[str]) -> list[dict]:
    """Hypothèses du chemin, une par élément du modèle, à trancher d'un clic : {collection, id, question}."""
    E, T, A, C = m["etats"], m["transitions"], m["actions"], m["conditions"]
    out, vus = [], set()
    for tid in p:
        t = T[tid]
        if t.get("garde") and t["garde"] not in vus and C.get(t["garde"], {}).get("confiance") != "confirmée" \
                and C.get(t["garde"], {}).get("validation") != "rejeté":
            vus.add(t["garde"])
            c = C[t["garde"]]
            out.append({"collection": "conditions", "id": t["garde"], "question": c.get("question") or f"Règle : {c.get('libelle', '')} ?",
                        "detail": _pourquoi(c), "forme_ecrite": f"{c.get('libelle', '')} ?"})
        if not cm.etabli(t) and tid not in vus and t.get("validation") != "rejeté":  # un rejet est une réponse
            vus.add(tid)
            out.append({"collection": "transitions", "id": tid, "question": t.get("question") or question_metier(m, t), "detail": _pourquoi(t),
                        "forme_ecrite": _forme_ecrite(m, t)})
    return out


def _forme_ecrite(m: dict, t: dict) -> str:
    """Forme « écran : geste : résultat » d'une transition : celle qu'une règle du profil peut reprendre pour y répondre."""
    E, A = m["etats"], m["actions"]
    geste = action_lisible(A.get(t.get("action"), {}) or {}, t.get("evenement", ""), m)
    geste = geste[:1].lower() + geste[1:]
    if t["de"] == t["vers"]:
        return f"Sur « {nom_lisible(E[t['de']])} », {geste} : {effet_attendu(A.get(t.get('action'), {}) or {}, t.get('evenement', ''), m, E[t['vers']])} ?"
    return f"Sur « {nom_lisible(E[t['de']])} », {geste} : on arrive sur « {nom_lisible(E[t['vers']])} » ?"


_RETOUR = re.compile(r"(?i)^(je )?(touche |appuie sur )?«?\s*(press[ _]?back|back|retour( arri[eè]re)?)\s*»?$")


def question_metier(m: dict, t: dict) -> str:
    """Question posée à la QA sur une transition supposée, en mots de l'utilisateur : « Depuis « Bénéficiaires », le retour
    arrière ramène-t-il à « Virement » ? » ; jamais « je touche « Press back » : on arrive sur … »."""
    E, A = m["etats"], m["actions"]
    a = A.get(t.get("action"), {}) or {}
    de, vers = nom_lisible(E[t["de"]]).strip(), nom_lisible(E[t["vers"]]).strip()
    geste = action_lisible(a, t.get("evenement", ""), m).strip()
    if _RETOUR.match(geste) or _RETOUR.match(str(a.get("libelle") or "").strip()):
        return f"Depuis « {de} », le retour arrière ramène-t-il à « {vers} » ?"
    g = _geste_titre(m, t)
    if t["de"] == t["vers"]:  # reste sur l'écran : le geste à la première personne (« je modifie la quantité… ») et son effet
        return f"Sur « {de} », {geste[:1].lower() + geste[1:]} : {effet_attendu(a, t.get('evenement', ''), m, E[t['vers']])} ?"
    if g.startswith("«"):
        return f"Depuis « {de} », toucher {g} mène-t-il à « {vers} » ?"
    if g.startswith("toucher"):
        return f"Depuis « {de} », {g} mène-t-il à « {vers} » ?"
    return f"Depuis « {de} », après {g}, arrive-t-on sur « {vers} » ?"


def _pourquoi(x: dict) -> str:
    """Ce qui a fait supposer l'élément (justification de l'agent ou de l'atelier), en une phrase courte."""
    j = " ".join(str(x.get("justification") or "").split())
    return j if len(j) <= 180 else j[:177].rsplit(" ", 1)[0] + "…"


def _decrire(m, etats, trans, st, p: list[str], justification: str, strategie: str, conception: dict, apport: set | None = None, g=None) -> dict:
    sts = [trans[p[0]]["de"]] + [trans[t]["vers"] for t in p] if p else []
    conds = [{"id": trans[t]["garde"], "libelle": m["conditions"][trans[t]["garde"]].get("libelle", ""), "issue": trans[t].get("issue") or "vraie",
              "confiance": m["conditions"][trans[t]["garde"]].get("confiance"), "niveau": m["conditions"][trans[t]["garde"]].get("niveau")}
             for t in p if trans[t].get("garde")]
    elements = [etats[s] for s in sts] + [trans[t] for t in p] + [m["conditions"][c["id"]] for c in conds] \
        + [m["actions"][trans[t]["action"]] for t in p if trans[t].get("action") in m["actions"]]
    manquant = []
    for t in p:
        x = trans[t]
        if not cm.etabli(x):
            manquant.append(f"Transition {etats[x['de']]['nom']} → {etats[x['vers']]['nom']} : {x.get('niveau')} (hypothèse, pas une exigence).")
        if x.get("postconditions_a_confirmer"):
            manquant.append(f"Résultat attendu après « {etats[x['vers']]['nom']} » : à confirmer (exigence ou validation).")
    manquant += [f"Condition « {c['libelle']} » : {c['niveau']}." for c in conds if c["niveau"] not in cm.ETABLIS]
    fin = etats[sts[-1]] if sts else {}
    type_ = "negatif" if fin.get("type") in ("erreur", "systeme") and not cm.etabli(fin) or fin.get("type") == "erreur" else \
        "alternatif" if any(trans[t].get("alternative") for t in p) \
        or any(etats[s].get("type") == "erreur" for s in sts[:-1]) else "principal"  # refusé puis corrigé : une variante
    prio = max((POIDS_PRIORITE.get(trans[t].get("priorite"), 1) for t in p), default=1)
    existants = sorted({s for s, ts in conception["par_scenario"].items() if set(p) <= set(ts)})
    apport = apport or set()

    def lib_unite(u):
        if isinstance(u, tuple) and len(u) == 2 and u[0] in trans and u[1] in trans:
            return f"« {etats[trans[u[0]]['de']]['nom']} → {etats[trans[u[0]]['vers']]['nom']} » puis « {etats[trans[u[1]]['vers']]['nom']} »"
        if isinstance(u, tuple) and len(u) == 2:
            return f"« {m['conditions'].get(u[0], {}).get('libelle', u[0])} » ({u[1]})"
        if isinstance(u, tuple):
            return "le parcours complet"
        if u in trans:
            return f"« {etats[trans[u]['de']]['nom']} → {etats[trans[u]['vers']]['nom']} »"
        return f"« {etats.get(u, {}).get('nom', u)} »"
    nature = {"transitions": "transition(s)", "etats": "état(s)", "paires": "enchaînement(s)", "conditions": "issue(s) de condition",
              "chemins": "parcours", "critiques": "parcours critique"}[strategie]
    valeur = f"Couvre {len(apport)} {nature} jamais vérifié(s) par un scénario : " + ", ".join(lib_unite(u) for u in sorted(apport, key=str)[:6]) \
        if apport else "Aucune couverture nouvelle (chemin redondant)."
    pid = "P-" + _h(*p)
    hypothese = any(not cm.etabli(e) for e in elements)
    noms = [etats[x]["nom"] for x in sts]
    court = noms if len(noms) <= 5 else noms[:2] + ["…"] + noms[-2:]  # titre lisible : le chemin complet est dans « etats »
    cond_finale = next((c for c in reversed(conds) if c["id"] == trans[p[-1]].get("garde")), None) if p else None
    titre = " → ".join(court) + (f" (si « {cond_finale['libelle'][:70]} » {'non remplie' if cond_finale['issue'] == 'fausse' else 'remplie'})"
                                 if cond_finale else "")
    return {"id": pid, "titre": titre_metier(m, sts, p, conds, apport), "titre_chemin": titre, "chemin_complet": " → ".join(noms),
            "documentation": documentation_cas(m, sts, p, conds),
            "etapes": etapes_lisibles(m, sts, p), "points": points_a_confirmer(m, sts, p),
            "pas": [{"libelle": (lambda x: x[:1].upper() + x[1:])(libelle_action(m, m["actions"].get(trans[t].get("action"), {}) or {},
                                                                                trans[t].get("evenement") or "")) or "Étape",
                     "sur": cm.etabli(trans[t]) and not trans[t].get("postconditions_a_confirmer")} for t in p],
            "genere": ((m.get("chemins_generes") or {}).get("P-" + _h(*p)) or {}).get("scenario", ""),
            "description": [_phrase(m, etats, trans[t]) for t in p], "etats": sts, "transitions": p,
            "actions": [trans[t]["action"] for t in p if trans[t].get("action")], "conditions": conds, "type": type_,
            "priorite": {3: "haute", 1: "normale", 0: "basse"}.get(prio, "normale"), "justification": justification, "strategie": strategie,
            "valeur_ajoutee": valeur, "apport": len(apport), "hypothese": hypothese,
            "couvre": _couvre_court(m, apport, nature),
            "confirme": not hypothese, "manquant": manquant, "scenarios_existants": existants, "atteint_final": bool(sts) and sts[-1] in st["finaux"],
            "exigences": sorted({u for t in p for u in trans[t].get("exigences") or []}), "automatisation": preparation(m, p, g)}


def _phrase(m, etats, t) -> str:
    a = m["actions"].get(t.get("action"), {}).get("libelle", "")
    g = m["conditions"].get(t.get("garde"), {}).get("libelle", "")
    cond = f" si « {g} » {'n’est pas remplie' if t.get('issue') == 'fausse' else 'est remplie'}" if g else ""
    return f"Depuis « {etats[t['de']]['nom']} »{f', « {a} »' if a else ''}{cond} mène à « {etats[t['vers']]['nom']} »."


def resume(m: dict) -> dict:
    return {"id": m["id"], "nom": m.get("nom"), "perimetre": m.get("perimetre"), "version": m.get("version"), "statut": m.get("statut"),
            "statut_libelle": cm.LIBELLES_STATUT.get(m.get("statut"), m.get("statut")), "maj": m.get("maj"),
            "version_application": m.get("version_application", ""),
            **{f"nb_{c}": sum(1 for e in m[c].values() if e.get("validation") != "rejeté") for c in cm.COLLECTIONS},
            "a_valider": sum(1 for c in cm.COLLECTIONS for e in m[c].values() if e.get("validation") == "à valider")}


# =========================================================================== couverture comportementale (lot 6)
def _empreinte_bdd() -> str:
    import os

    try:
        from atelier.generation import bdd

        d = bdd._dossier()
        st = [(f.name, f.stat().st_size, f.stat().st_mtime_ns) for f in sorted(d.glob("*.yaml"))] if d.exists() else []
    except Exception:  # noqa: BLE001
        st = []
    try:
        from atelier.domain import projet

        r = projet.PROJECT_DIR / "results"
        st.append(max((os.stat(os.path.join(a, f)).st_mtime_ns for a, _, fs in os.walk(r) for f in fs if f == "output.xml"), default=0) if r.exists() else 0)
    except OSError:
        pass
    return _h(*st)


def _scenarios() -> list[dict]:
    from atelier.generation import bdd

    out = []
    for b in bdd.lister():
        try:
            m = bdd.charger(b["cle"]) or {}
        except Exception:  # noqa: BLE001
            continue
        out.append(m)
    return out


def couverture_conception(m: dict, scenarios: list[dict] | None = None) -> dict:
    """Transitions et états vérifiés par un scénario BDD : traçabilité MBT explicite (identifiants de transitions, ceux
    d'un autre modèle valent pour les mêmes transitions observées), sinon enchaînement des écrans des étapes (écran A
    puis écran B = transition A → B, action reconnue si possible). Les conditions et les états d'erreur ne sont couverts
    que par la traçabilité explicite."""
    scenarios = _scenarios() if scenarios is None else scenarios
    par_ecran: dict = {}
    for k, e in m["etats"].items():
        if e.get("ecran") and e.get("type") == "ecran":
            par_ecran.setdefault(e["ecran"].split(":", 1)[-1], k)
    par_paire: dict = {}
    for tid, t in m["transitions"].items():
        if t.get("validation") != "rejeté" and (not t.get("garde") or t.get("garde_deduite")):
            par_paire.setdefault((t["de"], t["vers"]), []).append(tid)
    par_scenario, etats_couverts, explicites = {}, set(), set()
    for s in scenarios:
        cle = s.get("cle", "")
        x = s.get("mbt") or {}
        ts = [t for t in x.get("transition_ids") or [] if t in m["transitions"]]
        if ts:
            par_scenario[cle] = ts
            explicites.add(cle)
            etats_couverts |= {e for e in x.get("state_ids") or [] if e in m["etats"]}
            continue
        etapes = [e for sc in s.get("scenarios", []) for e in sc.get("etapes", [])]
        seq = [par_ecran[e["ecran"]] for e in etapes if e.get("ecran") in par_ecran]
        seq = [v for i, v in enumerate(seq) if i == 0 or v != seq[i - 1]]
        etats_couverts |= set(seq)
        ts = []
        texte = " ".join(e.get("texte", "") for e in etapes)
        for a, b in zip(seq, seq[1:]):
            cands = par_paire.get((a, b), [])
            meilleur = [t for t in cands if _mots(m["actions"].get(m["transitions"][t].get("action"), {}).get("libelle", "")) & _mots(texte)]
            ts += meilleur or cands[:1]
        if ts:
            par_scenario[cle] = ts
    transitions = sorted({t for ts in par_scenario.values() for t in ts})
    return {"transitions": transitions, "etats": sorted(etats_couverts & set(m["etats"])), "par_scenario": par_scenario,
            "explicites": sorted(explicites)}


NIVEAUX = ("conception", "bdd", "automatisation", "execution", "validee")


def _niveaux(m: dict, g) -> tuple[dict, dict]:
    """Par niveau de couverture (conception → validée) : (transitions, états) couverts ; et la couverture de conception."""
    bdd = couverture_conception(m)
    cas = _cas_us(m)
    niv = {"conception": (set(bdd["transitions"]) | cas["transitions"], set(bdd["etats"]) | cas["etats"]),
           "bdd": (set(bdd["transitions"]), set(bdd["etats"]))}
    auto, execu, valide = (set(), set()), (set(), set()), (set(), set())
    for cle, ts in bdd["par_scenario"].items():
        sid = f"scenario:{cle}"
        robots = [r.vers for r in g.sortants(sid) if r.type == "implemente_par" and r.confirmee] if sid in g.noeuds else []
        if not robots:
            continue
        es = {m["transitions"][t]["de"] for t in ts if t in m["transitions"]} | {m["transitions"][t]["vers"] for t in ts if t in m["transitions"]}
        auto[0].update(ts), auto[1].update(es)
        statuts = [g.noeuds[r].proprietes.get("dernier_statut") for r in robots if r in g.noeuds]
        if any(statuts):
            execu[0].update(ts), execu[1].update(es)
        if any(s == "PASS" for s in statuts):
            valide[0].update(ts), valide[1].update(es)
    # traversé pendant un run cartographié d'un test (preuve d'exécution, même sans scénario BDD qui cite l'écran)
    for tid, (ok, es) in _traversees_par_les_runs(m, g).items():
        auto[0].add(tid), auto[1].update(es), execu[0].add(tid), execu[1].update(es)
        if ok:
            valide[0].add(tid), valide[1].update(es)
    niv.update(automatisation=auto, execution=execu, validee=valide)
    return niv, bdd


def _traversees_par_les_runs(m: dict, g) -> dict:
    """Transition du modèle -> (validée, états) quand un test l'a traversée pendant un run cartographié (la carte retient les
    tests de chaque transition observée) ; validée si l'un de ces tests a réussi à son dernier run."""
    try:
        from atelier.discovery import carte

        ecrans_ = carte.ecrans()
        transitions_ = carte.transitions()
    except Exception:  # noqa: BLE001 — carte illisible : pas de preuve par les runs
        return {}
    noms = {}
    for e in ecrans_:
        nom = e.get("nom") or e["id"]
        noms[e["id"]] = nom
        for i in e.get("ids_fusionnes") or []:
            noms[i] = nom
    statut: dict = {}
    for n in g.noeuds.values():
        if n.type == "test_robot":
            for k in n.proprietes.get("cles_xray") or []:
                statut[k] = statut.get(k) if statut.get(k) == "PASS" else n.proprietes.get("dernier_statut")
    par_paire: dict = {}
    for tid, t in m["transitions"].items():
        par_paire.setdefault((t.get("de"), t.get("vers")), []).append(tid)
    out = {}
    for t in transitions_:
        if not t.get("tests"):
            continue
        cle = (_sid("ecran:" + noms.get(t["de"], t["de"])), _sid("ecran:" + noms.get(t["vers"], t["vers"])))
        for tid in par_paire.get(cle, []):
            ok = any(statut.get(k) == "PASS" for k in t["tests"]) or out.get(tid, (False,))[0]
            out[tid] = (ok, set(cle))
    return out


def carte(mid: str) -> dict:
    """Vue visuelle du modèle : états (nœuds) et transitions, chacun avec son niveau de couverture et ses MANQUES, pour
    voir d'un coup d'œil où le parcours n'est pas testé ou pas modélisé :
    - transition sans scénario ; hypothèse (Déduit / À confirmer) à confirmer ;
    - état sans sortie (impasse, s'il n'est pas final), état jamais atteint (ni initial ni cible), état non couvert ;
    - condition dont une seule issue est modélisée (l'autre branche manque) ; aucun état final.
    Les éléments rejetés ne sont pas montrés. Lecture seule."""
    from atelier.discovery import connaissance

    m = cm.exiger(mid)
    niv, bdd = _niveaux(m, connaissance.construire())
    etats = {k: e for k, e in m["etats"].items() if e.get("validation") != "rejeté"}
    trans = {k: t for k, t in m["transitions"].items() if t.get("validation") != "rejeté" and t.get("de") in etats and t.get("vers") in etats}
    noms_uniques = _nommer(m)
    nom = lambda k: noms_uniques.get(k) or nom_lisible({**etats[k], "id": k}) or k  # noqa: E731 — unique et lisible, pas l'identifiant

    def niveau(ts_ou_es: str, k: str) -> str:
        i = 0 if ts_ou_es == "t" else 1
        return next((n for n in reversed(NIVEAUX) if k in niv[n][i]), "")

    hypothese = lambda x: x.get("niveau") in ("Déduit", "À confirmer")  # noqa: E731
    sortants, entrants = {}, {}
    for k, t in trans.items():
        sortants.setdefault(t["de"], []).append(k)
        entrants.setdefault(t["vers"], []).append(k)
    issues_par_garde: dict = {}
    for t in trans.values():
        if t.get("garde"):
            issues_par_garde.setdefault(t["garde"], set()).add(t.get("issue") or "vraie")
    sans_final = not any(e.get("final") for e in etats.values())
    # états d'écran : une hypothèse (« formulaire vide », « erreur affichée ») sur le même écran qu'un état observé en est
    # un ÉTAT, pas un autre écran ; atteinte si son écran l'est
    ecran_obs = {e.get("ecran"): k for k, e in etats.items() if e.get("type") == "ecran" and not hypothese(e) and e.get("ecran")}
    etat_de = {k: ecran_obs[e["ecran"]] for k, e in etats.items()
               if e.get("ecran") in ecran_obs and ecran_obs[e["ecran"]] != k}
    vu = _vu_par_les_runs(m, etats)
    acces = etats_acces(m)  # Setup du test : montrés grisés, sans manque (ils ne sont pas le parcours)
    out_e = []
    for k, e in etats.items():
        if k in acces:
            out_e.append({"id": k, "nom": nom(k), "type": e.get("type", ""), "initial": False, "final": False, "acces": True,
                          "niveau_modele": e.get("niveau", ""), "couverture": "", "manques": [], "ecran": e.get("ecran", ""),
                          "description": "Accès au point de départ : fait par le Setup du test (préambule commun), hors du parcours.",
                          "etat_de": "", "attendus": [], "donnees": [], "ruptures": [], "non_touches": [], "nb_non_touches": 0,
                          "sorties": [], "sur_place": []})
            continue
        manques = []
        parent = etat_de.get(k)
        atteint_par_parent = bool(parent and (entrants.get(parent) or etats[parent].get("initial")))
        if not sortants.get(k) and not e.get("final") and not parent:
            manques.append("Impasse : aucune transition ne sort de cet état (ni marqué final).")
        if not entrants.get(k) and not e.get("initial") and not atteint_par_parent:
            manques.append("Jamais atteint : aucune transition n'y mène.")
        info = vu.get(k, {})
        if info.get("ruptures"):
            manques.append(f"Point de rupture : {len(info['ruptures'])} test(s) échouent ici (écran changé ou élément absent).")
        if hypothese(e):
            manques.append(f"Hypothèse à confirmer ({e.get('niveau')}).")
        if not niveau("e", k):
            manques.append("Aucun scénario ne passe par cet état.")
        out_e.append({"id": k, "nom": nom(k), "type": e.get("type", ""), "initial": bool(e.get("initial")), "final": bool(e.get("final")),
                      "niveau_modele": e.get("niveau", ""), "couverture": niveau("e", k), "manques": manques,
                      "ecran": e.get("ecran", ""), "description": e.get("description", ""), "etat_de": nom(parent) if parent else "",
                      "attendus": info.get("attendus", [])[:6], "donnees": info.get("donnees", [])[:8],
                      "ruptures": info.get("ruptures", [])[:5], "non_touches": info.get("non_touches", [])[:12],
                      "nb_non_touches": info.get("nb_non_touches", 0), "sorties": info.get("sorties", []),
                      "sur_place": info.get("sur_place", [])})
    out_t = []
    for k, t in trans.items():
        manques = []
        c = niveau("t", k)
        if not c:
            manques.append("Aucun scénario ne couvre cette transition.")
        if hypothese(t):
            manques.append(f"Hypothèse à confirmer ({t.get('niveau')}).")
        g_ = t.get("garde")
        if g_ and len(issues_par_garde.get(g_, set())) < 2:
            cond = (m["conditions"].get(g_) or {}).get("libelle") or g_
            manques.append(f"Condition « {cond} » : une seule issue modélisée (l'autre branche manque).")
        if t.get("postconditions_a_confirmer"):
            manques.append("Résultat attendu à confirmer.")
        a = m["actions"].get(t.get("action") or "", {})
        hors = t["de"] in acces or t["vers"] in acces  # chemin d'accès (Setup) ou sortie du parcours vers l'accès
        out_t.append({"id": k, "de": t["de"], "vers": t["vers"], "libelle": libelle_action(m, a, t.get("evenement") or "") if (a or t.get("evenement")) else "",
                      "condition": ((m["conditions"].get(g_) or {}).get("libelle") or g_) if g_ else "", "issue": t.get("issue") or "",
                      "niveau_modele": t.get("niveau", ""), "couverture": "" if hors else c, "manques": [] if hors else manques,
                      "acces": hors, "scenarios": sorted(s_ for s_, ts in bdd["par_scenario"].items() if k in ts)})
    dedans_e = [e for e in out_e if not e.get("acces")]
    dedans_t = [t for t in out_t if not t.get("acces")]
    return {"id": mid, "nom": m.get("nom", mid), "etats": out_e, "transitions": out_t, "acces": sorted(acces),
            "manques_modele": list(dict.fromkeys(
                (["Aucun run n'a traversé ce parcours : ses écrans viennent du code des tests, sans enchaînement. Lancer ses tests "
                  "avec la mise à jour du graphe, ou le dérouler en Discovery."] if out_e and not out_t else [])
                + (["Aucun état final : le modèle ne dit pas où le parcours se termine."] if sans_final and out_t else [])
                + [str(x) for x in (m.get("manquant") or [])][:8])),
            "communs_non_touches": vu.get("__communs__", []),
            "compteurs": {"etats": len(dedans_e), "transitions": len(dedans_t), "sorties": sum(len(e.get("sorties") or []) for e in dedans_e),
                          "transitions_sans_test": sum(1 for t in dedans_t if not t["couverture"]),
                          "hypotheses": sum(1 for x in dedans_e + dedans_t if x["niveau_modele"] in ("Déduit", "À confirmer")),
                          "impasses": sum(1 for e in dedans_e if any(x.startswith("Impasse") for x in e["manques"])),
                          "jamais_atteints": sum(1 for e in dedans_e if any(x.startswith("Jamais") for x in e["manques"])),
                          "branches_manquantes": sum(1 for t in dedans_t if any("une seule issue" in x for x in t["manques"])),
                          "ruptures": sum(len(e["ruptures"]) for e in dedans_e), "acces": len(acces)},
            "chemins_observes": vu.get("__chemins__", []),
            "niveaux": list(NIVEAUX)}


_CONTENEUR = re.compile(r"(?i)(content|container|layout|nav_host|root|scroll|frame|toolbar|appbar|insets|gradient|blur|"
                        r"recycler|pager|viewgroup|composeview|header|_view$|skeleton|shimmer|background)")


def _vu_par_les_runs(m: dict, etats: dict) -> dict:
    """Ce que les traces des runs cartographiés disent de chaque état du modèle : résultats attendus vérifiés à cet endroit,
    données saisies (références), points de rupture (tests qui échouent ici), éléments interactifs que personne n'a jamais
    touchés (cibles pour la Discovery) ; et « __chemins__ » : les chemins réellement parcourus par les tests (corps)."""
    out: dict = {}
    sid_de = {e.get("ecran"): k for k, e in etats.items() if e.get("ecran")}
    # un écran -> son état OBSERVÉ (pas une hypothèse de l'IA posée sur le même écran)
    sid_de.update({e.get("ecran"): k for k, e in etats.items()
                   if e.get("ecran") and e.get("type") == "ecran" and e.get("niveau") not in ("Déduit", "À confirmer")})
    try:
        noms = _noms_carte()
    except Exception:  # noqa: BLE001
        return out
    etat = lambda eid: sid_de.get("ecran:" + noms.get(eid, eid)) if eid else None  # noqa: E731
    p = m.get("perimetre") or {}
    chemins = []
    for test, tr in (_traces_du_parcours(p.get("id", "")) if p.get("type") == "parcours" else []):
        suite = []
        for x in tr.get("etapes") or []:
            k = etat(x.get("ecran"))
            if x.get("type") == "passage":
                d = etat(x.get("de"))
                if x.get("phase") == "corps":
                    for y in (d, k):
                        if y and (not suite or suite[-1] != y):
                            suite.append(y)
            if not k:
                continue
            if x.get("type") == "verification":
                v = x.get("verification", "") + (f" · {x['cible']}" if x.get("cible") and "${" not in x["cible"] else "")
                out.setdefault(k, {}).setdefault("attendus", [])
                if v not in out[k]["attendus"]:
                    out[k]["attendus"].append(v)
            if x.get("type") == "saisie":
                out.setdefault(k, {}).setdefault("donnees", [])
                if x.get("donnee") not in out[k]["donnees"]:
                    out[k]["donnees"].append(x.get("donnee"))
        r = tr.get("rupture")
        if r and etat(r.get("ecran")):
            out.setdefault(etat(r.get("ecran")), {}).setdefault("ruptures", []).append(
                {"test": test, "nom": tr.get("nom", ""), "message": r.get("message", "")[:200], "etape": r.get("etape", "")})
        if suite:
            chemins.append({"test": test, "nom": tr.get("nom", ""), "statut": tr.get("statut", ""), "etats": [etats[s].get("nom") for s in suite]})
    try:  # éléments manipulés (transitions ET actions sans changement d'écran) ; ceux que personne n'a jamais touchés
        from atelier.discovery import carte

        ident = lambda l: {i for i in carte.identites_locator(l) if ":" not in i}  # noqa: E731 — identifiant, quelle que soit la forme
        faits_de: dict = {}
        quittent: dict = {}
        for t in carte.transitions():
            a = t.get("action") or {}
            refs = ({a.get("cle"), a.get("locator")} | ident(a.get("locator"))) - {None, ""}
            faits_de.setdefault(t["de"], set()).update(refs)
            quittent.setdefault(t["de"], set()).update(refs)
        sur_place_de: dict = {}
        for eid, d in carte.touches().items():
            for ref, x in d.items():
                faits_de.setdefault(eid, set()).add(ref)
                sur_place_de.setdefault(eid, {})[ref] = x
        partout = set().union(*faits_de.values()) if faits_de else set()
        tous = carte.ecrans()
        interactif = lambda el: el.get("type") in ("bouton", "lien", "onglet", "case", "interrupteur", "champ")  # noqa: E731
        ids_el = lambda el: set().union(*[ident(l) for l in sum((el.get("locators") or {}).values(), [])] or [set()])  # noqa: E731
        presence: dict = {}
        for e in tous:
            for i in set().union(*[ids_el(el) for el in (e.get("elements") or {}).values() if interactif(el)] or [set()]):
                presence[i] = presence.get(i, 0) + 1
        observes = sum(1 for e in tous if e.get("plateformes"))
        seuil = max(4, observes // 10)  # présent sur beaucoup d'écrans : composant commun (barre de navigation, avatar, assistant)
        communs: dict = {}
        for e in tous:
            k = sid_de.get("ecran:" + (e.get("nom") or e["id"]))
            if not k:
                continue
            ids = {e["id"], *(e.get("ids_fusionnes") or [])}
            faits = set().union(*[faits_de.get(i, set()) for i in ids])
            elements = e.get("elements") or {}
            faits_ids = {str(x).casefold() for x in faits if x and "=" not in str(x) and "/" not in str(x)}                 | set().union(*[ids_el(elements[x]) for x in faits if x in elements] or [set()])
            libres, sorties = [], []
            for c, el in elements.items():
                # seulement les éléments IDENTIFIÉS (resource-id / testTag), désignés par leur clé : jamais un texte affiché,
                # qui peut être une donnée (nom d'un bénéficiaire, libellé d'une opération)
                if not interactif(el) or el.get("variable") or _CONTENEUR.search(c) or not ids_el(el):
                    continue
                if c in faits or ids_el(el) & faits or set(sum((el.get("locators") or {}).values(), [])) & faits:
                    continue
                # conteneur d'un élément touché (« checkBoxRememberUser » autour de « checkBox ») : touché lui aussi
                if any(len(x) >= 5 and len(i) >= 5 and (x in i or i in x) for x in faits_ids for i in ids_el(el)):
                    continue
                commun = any(presence.get(i, 0) >= seuil for i in ids_el(el))
                nom_b = _nom_branche(str(el.get("libelle") or ""), c) if el.get("type") in ("bouton", "lien", "onglet") else ""
                if commun:  # compté une fois pour l'application, pas sur chaque écran ; touché ailleurs = connu
                    if nom_b and not (ids_el(el) & partout):
                        communs[nom_b] = communs.get(nom_b, 0) + 1
                    continue
                libres.append(c)
                if nom_b and nom_b.lower() not in {x.lower() for x in sorties}:
                    sorties.append(nom_b)
            if libres:
                out.setdefault(k, {}).update(non_touches=sorted(set(libres))[:12], nb_non_touches=len(set(libres)))
            if sorties:
                out.setdefault(k, {})["sorties"] = sorties[:8]
            # actions faites sur l'écran sans le quitter (case cochée, œil du mot de passe, saisie) : couvertes, sans transition
            sur_place = []
            for i in ids:
                for ref, x in (sur_place_de.get(i) or {}).items():
                    if ref in set().union(*[quittent.get(j, set()) for j in ids]):
                        continue
                    el = elements.get(ref) or {}
                    nom_a = _nom_branche(str(el.get("libelle") or ""), ref) or _cle_lisible(ref)
                    if nom_a and nom_a not in [s["nom"] for s in sur_place]:
                        sur_place.append({"nom": nom_a, "type": x.get("type", ""), "tests": len(x.get("tests") or []), "etape": x.get("libelle", "")})
            if sur_place:
                out.setdefault(k, {})["sur_place"] = sur_place[:10]
        out["__communs__"] = sorted(communs)[:12]
    except Exception:  # noqa: BLE001
        pass
    out["__chemins__"] = chemins[:20]
    return out


def couverture(mid: str) -> dict:
    """Couverture comportementale (cahier d'évolution § 9). Dénominateurs : éléments ÉTABLIS (Confirmé, Observé) ; les
    hypothèses (Déduit, À confirmer) n'entrent jamais dans les indicateurs officiels. Cinq niveaux, jamais confondus :
    conception (cas conçus ou scénarios), scénarios BDD, automatisation (test Robot relié), exécution (test exécuté),
    validée (dernière exécution réussie). « Vérifié » = validé : un scénario conçu n'est pas un comportement vérifié."""
    from atelier.domain import memo

    with memo.portee():  # un seul graphe pour la couverture et les évolutions
        return _couverture(mid)


def _couverture(mid: str) -> dict:
    m = cm.exiger(mid)
    g = _graphe()
    acces = etats_acces(m)  # le Setup du test (connexion, menu…) ne compte pas dans la couverture du parcours
    etats = {k: e for k, e in m["etats"].items() if cm.etabli(e) and k not in acces}
    trans = {k: t for k, t in m["transitions"].items() if cm.etabli(t) and t.get("de") in etats and t.get("vers") in etats}
    issues = {(t["garde"], t.get("issue") or "vraie") for t in trans.values() if t.get("garde") and cm.etabli(m["conditions"].get(t["garde"], {}))}
    niv, bdd = _niveaux(m, g)
    try:
        retenus = [p for p in analyser(mid, "chemins", {"chemins": 30}, "verifie", True)["chemins"] if p["atteint_final"]]
    except Exception:  # noqa: BLE001
        retenus = []

    def bloc(ts: set, es: set) -> dict:
        ti = set(ts) & set(trans)
        iss = {(trans[t]["garde"], trans[t].get("issue") or "vraie") for t in ti if trans[t].get("garde")} & issues
        return {"etats": len(set(es) & set(etats)), "transitions": len(ti), "issues": len(iss),
                "chemins": sum(1 for p in retenus if set(p["transitions"]) <= ti),
                "taux": round(len(ti) / len(trans), 3) if trans else None}
    niveaux = {k: bloc(*v) for k, v in niv.items()}
    gen = m.get("chemins_generes") or {}
    inconnus = sum(1 for c in cm.COLLECTIONS for e in m[c].values() if e.get("niveau") in ("Déduit", "À confirmer")) \
        + sum(1 for h in (m.get("hypotheses") or {}).values() if h.get("statut") == "proposée")
    try:
        evo = evolutions(mid)
    except Exception:  # noqa: BLE001
        evo = {"chemins_impactes": []}
    bdd_t = set(bdd["transitions"])
    return {
        "modele": {"etats": len(etats), "transitions": len(trans), "issues": len(issues), "chemins": len(retenus),
                   "etats_confirmes": sum(e.get("niveau") == "Confirmé" for e in etats.values()),
                   "transitions_confirmees": sum(t.get("niveau") == "Confirmé" for t in trans.values()),
                   "conditions": sum(1 for c in m["conditions"].values() if c.get("validation") != "rejeté")},
        **niveaux,
        "indicateurs": {"etats": {"verifies": niveaux["validee"]["etats"], "etablis": len(etats)},
                        "transitions": {"verifiees": niveaux["validee"]["transitions"], "etablies": len(trans)},
                        "conditions": {"issues_verifiees": niveaux["validee"]["issues"], "issues_etablies": len(issues)},
                        "chemins": {"couverts": niveaux["bdd"]["chemins"], "retenus": len(retenus)},
                        "inconnus": inconnus, "scenarios_reutilises": len([s for s in bdd["par_scenario"] if s not in {v.get("scenario") for v in gen.values()}]),
                        "scenarios_generes": len(gen), "chemins_impactes": len(evo.get("chemins_impactes") or [])},
        "transitions_non_couvertes": [{"id": t, "libelle": f"{etats[trans[t]['de']]['nom']} → {etats[trans[t]['vers']]['nom']}"}
                                      for t in sorted(set(trans) - bdd_t)],
        "conditions_non_verifiees": sorted({g_ for g_, i in issues if (g_, i) not in {(trans[t]["garde"], trans[t].get("issue") or "vraie") for t in bdd_t & set(trans) if trans[t].get("garde")}}),
        "definitions": {"conception": "cas conçus (Test Design, traçabilité MBT) ou scénarios BDD", "bdd": "scénarios BDD du référentiel",
                        "automatisation": "scénario relié à un test Robot (identifiant en tag, lien confirmé)",
                        "execution": "test Robot exécuté (output.xml)", "validee": "dernière exécution réussie",
                        "etablis": "dénominateurs : éléments Confirmés ou Observés ; les hypothèses n'entrent pas dans les indicateurs officiels",
                        "remarque": "générer ou concevoir un scénario n'est jamais une preuve d'exécution"},
    }


def couverture_globale() -> dict:
    """Indicateurs comportementaux de tous les modèles (Dashboard, écran Couverture). Les modèles sont d'abord actualisés
    si le Knowledge Graph a changé (MBT incrémental)."""
    try:
        evol = actualiser_tous()
    except Exception:  # noqa: BLE001
        evol = []
    modeles = globals()["modeles"]()  # l'application active seulement
    total = {"modeles": len(modeles), "parcours_identifies": 0, "parcours_couverts": 0, "transitions": 0, "transitions_couvertes": 0,
             "transitions_non_couvertes": 0, "conditions_non_verifiees": 0, "scenarios_manquants": 0,
             "etats_etablis": 0, "etats_verifies": 0, "transitions_verifiees": 0, "issues_etablies": 0, "issues_verifiees": 0,
             "inconnus": 0, "scenarios_reutilises": 0, "scenarios_generes": 0, "chemins_impactes": 0,
             "niveaux": {k: 0 for k in ("conception", "bdd", "automatisation", "execution", "validee")}}
    details = []
    for x in modeles:
        try:
            c = couverture(x["id"])
            manquants = analyser(x["id"], "transitions", mode="verifie")["chemins"]
        except Exception:  # noqa: BLE001 — un modèle illisible n'empêche pas les autres
            continue
        i = c["indicateurs"]
        total["parcours_identifies"] += i["chemins"]["retenus"]
        total["parcours_couverts"] += i["chemins"]["couverts"]
        total["transitions"] += c["modele"]["transitions"]
        total["transitions_couvertes"] += c["bdd"]["transitions"]
        total["transitions_non_couvertes"] += len(c["transitions_non_couvertes"])
        total["conditions_non_verifiees"] += len(c["conditions_non_verifiees"])
        total["scenarios_manquants"] += len(manquants)
        total["etats_etablis"] += i["etats"]["etablis"]
        total["etats_verifies"] += i["etats"]["verifies"]
        total["transitions_verifiees"] += i["transitions"]["verifiees"]
        total["issues_etablies"] += i["conditions"]["issues_etablies"]
        total["issues_verifiees"] += i["conditions"]["issues_verifiees"]
        for k in ("inconnus", "scenarios_reutilises", "scenarios_generes", "chemins_impactes"):
            total[k] += i[k]
        for k in total["niveaux"]:
            total["niveaux"][k] += c[k]["transitions"]
        details.append({"id": x["id"], "nom": x["nom"], "transitions": c["modele"]["transitions"], "conception": c["conception"]["transitions"],
                        "bdd": c["bdd"]["transitions"], "automatisation": c["automatisation"]["transitions"], "execution": c["execution"]["transitions"],
                        "validee": c["validee"]["transitions"], "inconnus": i["inconnus"], "chemins_impactes": i["chemins_impactes"]})
    return {**total, "modeles_detail": details, "evolutions": [e for e in evol if not e.get("erreur")]}


# =========================================================================== impact entre versions (lot 6)
def impact(mid: str, de: int | str, vers: int | str = "courante") -> dict:
    """Ce qu'une évolution du modèle touche : éléments changés, chemins et scénarios impactés (directement par leur
    traçabilité, potentiellement par leurs écrans), automatisations, couverture avant / après, actions proposées. La TNR
    ne retient que les scénarios touchés par des éléments ÉTABLIS. Rien n'est supprimé."""
    diff = cm.comparer(mid, de, vers)
    va, vb = cm.version(mid, de), cm.version(mid, vers)
    touches = {c: set(diff[c]["ajoutes"]) | set(diff[c]["retires"]) | {x["id"] for x in diff[c]["modifies"]} for c in cm.COLLECTIONS}
    for c in ("actions", "conditions"):
        cle = "action" if c == "actions" else "garde"
        for v in (va, vb):
            touches["transitions"] |= {k for k, t in (v.get("transitions") or {}).items() if t.get(cle) in touches[c]}
    etablis_t = {k for v in (va, vb) for k, t in (v.get("transitions") or {}).items() if k in touches["transitions"] and cm.etabli(t)}
    ecrans = {e.get("ecran", "").split(":", 1)[-1] for v in (va, vb) for k, e in (v.get("etats") or {}).items() if k in touches["etats"]}
    ecrans |= {(v.get("etats") or {}).get(t.get("de"), {}).get("ecran", "").split(":", 1)[-1]
               for v in (va, vb) for k, t in (v.get("transitions") or {}).items() if k in touches["transitions"]}
    ecrans.discard("")
    directs, potentiels = [], []
    for s in _scenarios():
        x = s.get("mbt") or {}
        ts = set(x.get("transition_ids") or [])
        if ts & touches["transitions"] or set(x.get("state_ids") or []) & touches["etats"]:
            directs.append({"cle": s["cle"], "titre": s.get("titre", ""), "officiel": bool(ts & etablis_t),
                            "raison": "généré depuis un chemin qui passe par un élément changé"})
        elif {e.get("ecran") for sc in s.get("scenarios", []) for e in sc.get("etapes", [])} & ecrans:
            potentiels.append({"cle": s["cle"], "titre": s.get("titre", ""), "raison": "passe par un écran concerné"})
    avant = couverture_conception({**va, **{k: va.get(k) or {} for k in cm.COLLECTIONS}})
    apres = couverture_conception({**vb, **{k: vb.get(k) or {} for k in cm.COLLECTIONS}})
    nouvelles = sorted(t for t in diff["transitions"]["ajoutes"] if t not in apres["transitions"])
    actions = [f"Relire {len(directs)} scénario(s) généré(s) depuis les éléments changés (aucun n'est supprimé)."] if directs else []
    if nouvelles:
        actions.append(f"Générer les scénarios des {len(nouvelles)} nouvelle(s) transition(s) (stratégie « transitions »).")
    if diff["transitions"]["retires"]:
        actions.append(f"{len(diff['transitions']['retires'])} transition(s) retirée(s) : vérifier que les scénarios qui les parcourent restent valides.")
    evo = evolutions(mid, de, vers)
    return {"difference": diff, "scenarios_impactes": directs, "scenarios_potentiels": potentiels,
            "chemins_impactes": evo["chemins_impactes"], "automatisations_impactees": evo["automatisations"], "revisions": evo["revisions"],
            "couverture_avant": {"transitions": len(avant["transitions"]), "total": len(va.get("transitions") or {})},
            "couverture_apres": {"transitions": len(apres["transitions"]), "total": len(vb.get("transitions") or {})},
            "transitions_nouvelles_non_couvertes": nouvelles, "actions_proposees": actions,
            "tags_tnr": sorted({d["cle"] for d in directs if d["officiel"]}),
            "a_examiner": sorted({d["cle"] for d in directs if not d["officiel"]})}


def impact_element(g, noeud: str) -> dict:
    """Pour l'analyse d'impact du graphe et la non-régression d'un build : modèles, transitions et scénarios générés
    concernés par un élément changé. Écran, action, locator ou keyword : ce qui le touche ; module : ses écrans ; User
    Story ou règle : les transitions qui portent ses critères ou ses conditions. Scénarios renvoyés avec leurs tests
    Robot et leur clé Xray quand elles existent (pour le périmètre de non-régression)."""
    N = g.noeuds
    vide = {"modeles": [], "transitions": 0, "scenarios": [], "tests_robot": [], "tests_xray": []}
    if noeud not in N:
        return vide
    n = N[noeud]
    ecrans = set()
    if n.type == "ecran":
        ecrans.add(noeud)
    elif n.type in ("locator", "action"):
        ecrans.add("ecran:" + (n.proprietes.get("ecran") or noeud.split(":", 1)[1].split(".", 1)[0].split("@", 1)[0]))
    elif n.type == "module":
        ecrans |= {r.vers for r in g.sortants(noeud) if r.type == "contient" and N[r.vers].type == "ecran"}
    out, scen = [], set()
    for x in cm.lister():
        m = cm.charger(x["id"]) or {}
        E, T, A, C = (m.get(k) or {} for k in ("etats", "transitions", "actions", "conditions"))
        etats = {k for k, e in E.items() if e.get("ecran") in ecrans or e.get("us") == noeud}
        conds = {k for k, c in C.items() if c.get("us") == noeud or noeud in (c.get("exigences") or []) or c.get("regle") == noeud}
        ts = {k for k, t in T.items() if t.get("de") in etats or t.get("vers") in etats or t.get("garde") in conds
              or noeud in (t.get("exigences") or []) or t.get("us") == noeud
              or noeud in A.get(t.get("action"), {}).get("locators", []) or noeud in A.get(t.get("action"), {}).get("keywords", [])}
        if not ts and not etats:
            continue
        scen |= {v.get("scenario") for v in (m.get("chemins_generes") or {}).values() if set(v.get("transitions") or []) & ts and v.get("scenario")}
        out.append({"id": x["id"], "nom": x["nom"], "etats": len(etats), "transitions": len(ts)})
    robots, xray = set(), set()
    for s in scen:
        sid = f"scenario:{s}"
        if sid in N:
            robots |= {r.vers for r in g.sortants(sid) if r.type == "implemente_par" and r.confirmee}
            if N[sid].proprietes.get("cle_xray"):
                xray.add(N[sid].proprietes["cle_xray"])
    return {"modeles": out, "transitions": sum(x["transitions"] for x in out), "scenarios": sorted(scen),
            "tests_robot": sorted(robots), "tests_xray": sorted(xray)}


# =========================================================================== automatisation (lot 7)
def preparation(m: dict, chemin: list[str], g=None) -> dict:
    """Préparation à l'automatisation d'un chemin : actions, locators, keywords (existants d'abord), Page Object,
    données de test, préconditions, environnement. Jamais « prêt » tant qu'un élément manque : ce qui manque est listé
    (à découvrir ou à créer)."""
    if g is None:
        try:
            from atelier.discovery import connaissance

            g = connaissance.construire()
        except Exception:  # noqa: BLE001
            g = None
    N = g.noeuds if g is not None else {}
    etapes, manque = [], []
    champs_requis, champs_ok = set(), set()
    for tid in chemin:
        t = m["transitions"].get(tid, {})
        a = m["actions"].get(t.get("action"), {})
        if not a:
            manque.append(f"Transition {tid} : action inconnue (à découvrir).")
            etapes.append({"transition": tid, "action": "", "locators": [], "keywords": [], "page_objects": [], "statut": "à découvrir"})
            continue
        locs = [x for x in a.get("locators") or [] if not N or x in N]
        kws = [x for x in a.get("keywords") or [] if not N or x in N]
        poms = sorted({r.de for k in kws for r in (g.entrants(k) if g is not None and k in N else []) if r.type == "contient"
                       and N[r.de].type == "resource" and any(x.type == "contient" and N[x.vers].type == "locator" for x in g.sortants(r.de))})
        statut = "prêt" if locs and kws else "locator seul" if locs else "à découvrir"
        if not locs:
            manque.append(f"« {a.get('libelle')} » : aucun locator connu (Discovery de l'écran à refaire, ou locator à déclarer).")
        elif not kws:
            manque.append(f"« {a.get('libelle')} » : aucun keyword Robot existant n'utilise ce locator (à créer dans Automation Studio).")
        elif not poms:
            manque.append(f"« {a.get('libelle')} » : keyword hors Page Object (resource qui définit les locators de l'écran) : à ranger.")
        ecran = (m["etats"].get(t.get("de"), {}).get("ecran") or "")
        if g is not None and ecran in N:
            for r in g.sortants(ecran):
                c = N[r.vers]
                if r.type == "contient" and c.type == "composant" and c.proprietes.get("genre") == "champ":
                    champs_requis.add(r.vers)
                    if any(x.type == "utilise" and N[x.vers].type == "variable" for x in g.sortants(r.vers)) or any(
                            c.proprietes.get("nom_technique") in (j.proprietes.get("champs") or []) for j in N.values() if j.type == "jdd"):
                        champs_ok.add(r.vers)
        etapes.append({"transition": tid, "action": a.get("libelle", ""), "locators": locs, "keywords": kws, "page_objects": poms, "statut": statut})
    donnees_manquantes = sorted(champs_requis - champs_ok)
    for c in donnees_manquantes:
        manque.append(f"Champ « {N[c].libelle} » : aucune donnée de test (variable du référentiel ou jeu de données) à associer.")
    preconditions = sorted({m["transitions"][t].get("preconditions") for t in chemin if m["transitions"].get(t, {}).get("preconditions")})
    debut = m["etats"].get(m["transitions"][chemin[0]]["de"], {}) if chemin and chemin[0] in m["transitions"] else {}
    if debut and not debut.get("initial"):
        preconditions.append(f"Atteindre « {debut.get('nom')} » avant le scénario.")
    environnements = []
    try:
        from atelier.execution import jdd

        environnements = jdd.environnements()
    except Exception:  # noqa: BLE001
        pass
    if not environnements and champs_requis:
        manque.append("Aucun environnement de données (data/jdd/<env>.yaml) : impossible de fournir les données au test.")
    pret = bool(etapes) and all(e["statut"] == "prêt" for e in etapes) and not donnees_manquantes and (environnements or not champs_requis)
    return {"statut": "prêt" if pret else "partiel" if any(e["locators"] for e in etapes) else "à découvrir", "etapes": etapes, "manquant": manque,
            "donnees": {"champs": len(champs_requis), "manquantes": [N[c].libelle for c in donnees_manquantes]},
            "preconditions": preconditions, "environnements": environnements,
            "cibles": {"robot": True, "playwright": False, "cypress": False}}


# =========================================================================== mode automatique : cas pour une US
def cas_pour_us(cle: str, g=None) -> dict:
    """Mode automatique (génération des cas d'une US) : modèle de l'US construit ou actualisé en arrière-plan, minimum de
    chemins des transitions et des conditions qui ne sont pas déjà couverts, convertis en cas proposés (même forme que les
    cas par catégorie). Les scénarios existants qui couvrent déjà le comportement sont renvoyés comme réutilisables."""
    g = _graphe(g)
    if f"user_story:{cle}" not in g.noeuds:
        return {"cas": [], "reutilisables": [], "manquant": [f"US {cle} absente du Knowledge Graph : pas d'analyse comportementale."], "modele": None}
    m = construire("user_story", cle, g)
    chemins, vus, reutilisables = [], set(), []
    for s in ("conditions", "transitions"):
        a = analyser(m["id"], s)
        for p in a["chemins"]:
            if p["id"] not in vus:
                vus.add(p["id"])
                chemins.append(p)
        reutilisables = a["reutilises"]
    from atelier.generation import bdd, mbt_bdd

    cas = []
    for p in chemins:
        etapes = [{"action": phrase, "donnees": "", "resultat": ""} for phrase in p["description"]]
        if etapes:
            dernier = m["etats"][p["etats"][-1]]
            etapes[-1]["resultat"] = (m["transitions"][p["transitions"][-1]].get("postconditions") or f"« {dernier['nom']} » est atteint") + \
                (" (à confirmer)" if m["transitions"][p["transitions"][-1]].get("postconditions_a_confirmer") else "")
        cat = {"negatif": "negatif", "alternatif": "alternatif"}.get(p["type"], "navigation")
        lignes, prec = [], ""
        for e in mbt_bdd.modele_bdd(p, m, "US_MBT")["scenarios"][0]["etapes"]:
            t = e["type"] if e["type"] in ("given", "when", "then") else prec or "given"
            lignes.append(("And" if t == prec else bdd.MOTS_EN[t]) + " " + e["texte"])
            prec = t
        cas.append({"categorie": cat, "titre": f"{p['titre']}"[:250], "etapes": etapes, "gherkin": "\n".join(lignes),
                    "source_detail": f"analyse comportementale : modèle {m['id']} v{m['version']}, chemin {p['id']}",
                    "justification": f"{p['justification']} {p['valeur_ajoutee']}", "confiance": 0.8 if p["confirme"] else 0.5,
                    "provenance": "observé" if p["confirme"] else "déduit", "manquant": p["manquant"],
                    "mbt": {"model_id": m["id"], "model_version": m["version"], "source_path_id": p["id"], "transition_ids": p["transitions"],
                            "state_ids": p["etats"], "coverage_strategy": p["strategie"], "generation_origin": "US_MBT"}})
    return {"cas": cas, "reutilisables": reutilisables, "manquant": list(m.get("manquant") or []), "modele": resume(m),
            "hypotheses": sum(1 for h in (m.get("hypotheses") or {}).values() if h.get("statut") == "proposée")}


# =========================================================================== IA : propositions à valider
SYSTEME_IA = """Tu enrichis un modèle comportemental de test (états, transitions, conditions) d'une application.
Règles : ne JAMAIS inventer un message d'erreur exact ni une règle métier absente des textes fournis ; distinguer un
écran d'un état métier (un écran peut porter plusieurs états : formulaire vide, renseigné, invalide, opération en
attente, acceptée, refusée) ; propose des états manquants, des transitions possibles, l'issue contraire des conditions,
les comportements exceptionnels pertinents (session expirée, perte de connexion, double soumission, retour arrière,
annulation, interruption, reprise, accès non autorisé) seulement comme hypothèses, des incohérences, et, si des
évolutions sont fournies, des révisions des scénarios concernés (jamais leur suppression). Chaque élément cite le texte
source dans sa justification. Ne repropose aucun élément de « rejetes ». Réponds uniquement en JSON :
{"etats": [{"nom": "", "type": "metier|erreur|systeme", "justification": ""}],
 "transitions": [{"de": "<nom ou id d'état>", "vers": "<nom ou id d'état>", "action": "", "garde": "<libellé de condition>", "issue": "vraie|fausse", "justification": ""}],
 "conditions": [{"libelle": "", "justification": ""}], "incoherences": [""], "revisions": [{"scenario": "", "proposition": ""}]}"""


def lecture_pour_ia(mid: str) -> dict:
    """Ce que l'IA (ou Cursor par le MCP) lit : le modèle résumé avec les niveaux de confiance, les critères des US, les
    informations manquantes, les hypothèses, les dernières évolutions et ce qui a été rejeté (à ne pas reproposer)."""
    m = cm.exiger(mid)
    from atelier.discovery import connaissance

    g = connaissance.construire()
    evo = evolutions(mid)
    return {"modele": mid, "version": m["version"], "perimetre": m["perimetre"],
            "etats": [{"id": k, "nom": e.get("nom"), "type": e.get("type"), "ecran": e.get("ecran", ""), "niveau": e.get("niveau")}
                      for k, e in m["etats"].items() if e.get("validation") != "rejeté"],
            "transitions": [{"id": k, "de": t["de"], "vers": t["vers"], "evenement": t.get("evenement", ""),
                             "action": m["actions"].get(t.get("action"), {}).get("libelle", ""),
                             "garde": m["conditions"].get(t.get("garde"), {}).get("libelle", ""), "issue": t.get("issue", ""),
                             "resultat": t.get("postconditions", ""), "niveau": t.get("niveau")}
                            for k, t in m["transitions"].items() if t.get("validation") != "rejeté"],
            "conditions": [{"id": k, "libelle": c.get("libelle"), "niveau": c.get("niveau")} for k, c in m["conditions"].items() if c.get("validation") != "rejeté"],
            "criteres": {u: _criteres_us(g, u) for u in m.get("us") or [] if u in g.noeuds},
            "hypotheses": [{"id": h["id"], "categorie": h["categorie_libelle"], "libelle": h["libelle"], "statut": h["statut"]}
                           for h in (m.get("hypotheses") or {}).values()],
            "evolutions": {k: evo[k] for k in ("de", "vers", "nouveaux_etats", "etats_supprimes", "nouvelles_transitions", "transitions_retirees",
                                               "conditions_ajoutees", "conditions_supprimees", "scenarios")},
            "manquant": m.get("manquant") or [],
            "rejetes": [e.get("nom") or e.get("libelle") for c in cm.COLLECTIONS for e in m[c].values() if e.get("validation") == "rejeté"]
            + [h["libelle"] for h in (m.get("hypotheses") or {}).values() if h.get("statut") == "rejetée"]}


def proposer_ia(mid: str) -> dict:
    """Propositions d'IA déposées « déduit / à valider » (jamais validées automatiquement). Avec Cursor : l'agent lit
    par mbt_modele et dépose par mbt_deposer_propositions. Coût journalisé par l'orchestrateur (opération conception.mbt)."""
    from atelier.intelligence import fournisseur_ia

    f = fournisseur_ia.fournisseur()
    if f == "cursor":  # l'agent choisi enrichit le modèle par le MCP
        r = fournisseur_ia.confier_a_l_agent(f"Enrichir le modèle MBT · {mid}",
                                             f"Enrichis le modèle comportemental {mid} : états, transitions (erreurs, retours, annulations), "
                                             "conditions et incohérences qui manquent. N'invente aucun message ni règle absents des textes "
                                             "fournis par mbt_modele.", "mbt_modele puis mbt_deposer_propositions puis mbt_chemins")
        return {**r, "cursor": True}
    if not fournisseur_ia.configure() or fournisseur_ia.applicatif("conception.mbt"):
        return {"disponible": False, "raison": "Aucune IA configurée pour l'analyse comportementale : le modèle reste construit par règles."}
    texte = fournisseur_ia.completer(SYSTEME_IA, json.dumps(lecture_pour_ia(mid), ensure_ascii=False)[:12000], 1500)
    props = fournisseur_ia.extraire_json(texte) or {}
    if not isinstance(props, dict):
        return {"disponible": True, "ajoutes": [], "raison": "Réponse de l'IA illisible : rien n'a été ajouté."}
    r = cm.deposer_propositions(mid, props, source=f"IA ({f})")
    return {"disponible": True, "ajoutes": r["ajoutes"], "ignores": r["ignores"], "modele": resume(r["modele"])}


def vider_cache():
    _CACHE.clear()


GENRES = {"tap": "clic", "click": "clic", "type": "saisie", "swipe": "défilement", "press_back": "retour arrière", "open_url": "ouverture d'adresse"}


SOUMISSION = re.compile(r"(?i)valid|confirm|envoy|soumet|soumission|enregistr|pay|command|signer|souscri|transf|virement|connecter")


SENSIBLE = re.compile(r"(?i)virement|paiement|payer|transf|command|souscri|signer|supprim")


AUTH = re.compile(r"(?i)connexion|login|authentif|identifi|mot.de.passe")


DOCUMENTE = {"session_expiree": r"session|expir|déconnect|deconnect", "perte_connexion": r"réseau|reseau|connexion (perdue|interrompue)|hors.ligne",
             "double_soumission": r"double|deux fois|plusieurs fois", "retour_arriere": r"retour arri|bouton retour|précédent|precedent",
             "annulation": r"annul", "interruption": r"interrompu|interruption", "reprise": r"repris|reprendre",
             "acces_non_autorise": r"autoris|droit|habilit|interdit|rôle|role", "formulaire_invalide": r"obligatoire|invalide|format"}


MAX_HYPOTHESES = 30


def _hypotheses(m: dict, g, textes: list[str]) -> dict:
    """Comportements exceptionnels NON documentés, proposés comme hypothèses (jamais comme exigences, jamais avec un
    résultat attendu inventé). Un comportement que les critères ou les règles décrivent déjà n'est pas proposé."""
    tout = " ".join(textes)
    documente = {k for k, motif in DOCUMENTE.items() if re.search(motif, tout, re.I)}
    out: dict = {}
    E, T, A, C = m["etats"], m["transitions"], m["actions"], m["conditions"]

    def ajouter(cat, de, libelle, etat_nom, etat_type="erreur", action="", evenement="", condition="", issue="", description=""):
        if cat in documente or len(out) >= MAX_HYPOTHESES:
            return
        hid = f"H-{cat}-{_h(de, action, condition, issue, evenement)}"
        risque = "élevé" if cat in ("acces_non_autorise", "interruption", "double_soumission") and SENSIBLE.search(action or libelle) \
            else "élevé" if cat == "acces_non_autorise" else _risque_action(action, E.get(de, {}).get("nom", ""))
        out[hid] = {"id": hid, "categorie": cat, "categorie_libelle": cm.CATEGORIES_HYPOTHESE[cat], "libelle": libelle, "description": description,
                    "risque": risque,
                    "de": de, "action": action, "evenement": evenement, "condition": condition, "issue": issue, "etat_nom": etat_nom,
                    "etat_type": etat_type, "statut": "proposée", "source": "catalogue des comportements exceptionnels de l'atelier",
                    "justification": "Comportement non décrit par les exigences ni par les règles : à confirmer avec l'équipe (résultat attendu inconnu)."}

    # issue contraire d'une condition établie dont une seule issue est modélisée
    issues: dict = {}
    for t in T.values():
        if t.get("garde") and t.get("validation") != "rejeté":
            issues.setdefault(t["garde"], {})[t.get("issue") or "vraie"] = t
    for cid, par in issues.items():
        if len(par) == 1 and cid in C and not C[cid].get("contraire"):
            iss, t = next(iter(par.items()))
            contraire = "fausse" if iss == "vraie" else "vraie"
            lib = C[cid].get("libelle", cid)
            out_lib = f"« {lib} » {'non remplie' if contraire == 'fausse' else 'remplie'} : comportement à confirmer"
            if len(out) < MAX_HYPOTHESES:
                hid = f"H-condition_inverse-{_h(cid, contraire)}"
                out[hid] = {"id": hid, "categorie": "condition_inverse", "categorie_libelle": cm.CATEGORIES_HYPOTHESE["condition_inverse"],
                            "libelle": f"Issue {contraire} de « {lib} »", "description": f"Depuis « {E[t['de']]['nom']} », que se passe-t-il si la condition est "
                            f"{'non remplie' if contraire == 'fausse' else 'remplie'} ? Aucune règle connue ne le dit.", "de": t["de"],
                            "action": A.get(t.get("action"), {}).get("libelle", ""), "evenement": t.get("evenement", ""), "condition": lib, "issue": contraire,
                            "etat_nom": out_lib[:120], "etat_type": "erreur", "statut": "proposée", "source": f"condition {cid}",
                            "justification": "La condition inverse doit être étudiée ; son résultat n'est proposé que si une règle le décrit.",
                            "risque": _risque_action(A.get(t.get("action"), {}).get("libelle", ""), E[t["de"]].get("nom", ""))}
    # soumissions : double soumission, perte de connexion, retour arrière, interruption et reprise, session expirée
    authentifie = any(AUTH.search(e.get("nom", "")) for e in E.values())
    engage = re.compile(r"(?i)valid|confirm|envoy|soumet|payer|signer|souscri|command")
    soumissions = [(k, t) for k, t in sorted(T.items()) if t.get("validation") != "rejeté" and t.get("provenance") == "observé"
                   and engage.search(A.get(t.get("action"), {}).get("libelle", "") + " " + A.get(t.get("action"), {}).get("cle", ""))]
    sensibles = [(k, t) for k, t in soumissions if SENSIBLE.search(A.get(t.get("action"), {}).get("libelle", ""))]
    session_faite = False
    for k, t in sensibles + [x for x in soumissions if x not in sensibles]:
        a = A.get(t.get("action"), {}).get("libelle", "")
        de = t["de"]
        ajouter("double_soumission", de, f"Double soumission de « {a} »", f"Double soumission de « {a} » : comportement à confirmer",
                action=a, evenement=f"double clic sur « {a} »", description="L'opération ne doit-elle être traitée qu'une fois ?")
        ajouter("perte_connexion", de, f"Perte de connexion pendant « {a} »", f"Perte de connexion pendant « {a} » : comportement à confirmer",
                "systeme", action=a, evenement="perte de connexion pendant le traitement")
        ajouter("retour_arriere", de, f"Retour arrière pendant « {a} »", f"Retour arrière pendant « {a} » : comportement à confirmer",
                action=a, evenement="retour arrière pendant le traitement")
        if SENSIBLE.search(a):
            ajouter("interruption", de, f"Interruption pendant « {a} »", f"Transaction « {a} » interrompue : comportement à confirmer", "systeme",
                    action=a, evenement="interruption pendant la transaction")
            ajouter("reprise", de, f"Reprise après interruption de « {a} »", f"Reprise de « {a} » après interruption : comportement à confirmer",
                    "metier", action=a, evenement="reprise après interruption")
        if authentifie and not AUTH.search(E[de].get("nom", "")) and not session_faite:
            session_faite = True  # une fois par modèle, sur l'opération la plus engageante
            ajouter("session_expiree", de, f"Session expirée pendant « {a} »", f"Session expirée pendant « {a} » : comportement à confirmer",
                    "systeme", action=a, evenement="expiration de la session")
    # formulaires : invalide, annulation
    for k, e in sorted(E.items()):
        if e.get("type") != "ecran" or e.get("ecran") not in g.noeuds:
            continue
        champs = [r.vers for r in g.sortants(e["ecran"]) if r.type == "contient" and g.noeuds[r.vers].type == "composant"
                  and g.noeuds[r.vers].proprietes.get("genre") == "champ"]
        sorties = [t for t in T.values() if t.get("de") == k and t.get("validation") != "rejeté"]
        if not champs or not sorties:
            continue
        if not any(E.get(t["vers"], {}).get("type") == "erreur" for t in sorties):
            ajouter("formulaire_invalide", k, f"Formulaire « {e['nom']} » invalide", f"Formulaire « {e['nom']} » invalide : comportement à confirmer",
                    condition=f"les champs obligatoires de « {e['nom']} » sont valides", issue="fausse",
                    description=f"{len(champs)} champ(s) : obligatoire manquant ou format invalide.")
        if not any(re.search(r"(?i)annul|retour|fermer", A.get(t.get("action"), {}).get("libelle", "")) for t in sorties):
            ajouter("annulation", k, f"Annulation depuis « {e['nom']} »", f"Opération annulée depuis « {e['nom']} » : comportement à confirmer",
                    "metier", evenement="annulation de l'opération")
    # accès non autorisé : un écran atteint après l'authentification, demandé directement
    if authentifie:
        apres = [k for k, e in sorted(E.items()) if e.get("type") == "ecran" and not e.get("initial") and not AUTH.search(e.get("nom", ""))]
        init = next((k for k, e in E.items() if e.get("initial")), "")
        for k in apres[:2]:
            if init:
                ajouter("acces_non_autorise", init, f"Accès direct à « {E[k]['nom']} » sans être authentifié",
                        f"Accès à « {E[k]['nom']} » refusé : comportement à confirmer", evenement=f"accès direct à « {E[k]['nom']} »")
    return dict(sorted(out.items(), key=lambda kv: (-RISQUES.get(kv[1].get("risque"), 1), kv[0])))  # le plus risqué d'abord


def _issues(trans: dict, p: list[str]) -> set:
    return {(trans[t]["garde"], trans[t].get("issue") or "vraie") for t in p if trans[t].get("garde")}


def _unites(strategie: str, trans: dict, p: list[str]) -> set:
    """Ce qu'un chemin couvre, au sens de la stratégie (pour minimiser le nombre de chemins)."""
    if strategie == "etats":
        return {trans[p[0]]["de"]} | {trans[t]["vers"] for t in p} if p else set()
    if strategie == "paires":
        return set(zip(p, p[1:]))
    if strategie == "conditions":
        return _issues(trans, p)
    if strategie in ("chemins", "critiques"):
        return {tuple(p)}
    return set(p)


def _minimiser(strategie: str, candidats: list, trans: dict, cibles: set, etablis: set) -> list:
    """Le plus petit ensemble de chemins qui couvre les cibles (glouton : à chaque tour, le chemin qui apporte le plus
    d'éléments encore non couverts, établis d'abord, le plus court à égalité). Un chemin sans apport est écarté."""
    reste, choisis = set(cibles), []
    pool = list(candidats)
    while reste and pool:
        def gain(c):
            u = _unites(strategie, trans, c[0]) & reste
            return (len(u & etablis) if strategie not in ("chemins", "critiques") else 0, len(u), -len(c[0]))
        meilleur = max(pool, key=gain)
        apport = _unites(strategie, trans, meilleur[0]) & reste
        if not apport:
            break
        choisis.append((meilleur[0], meilleur[1], apport))
        reste -= apport
        pool.remove(meilleur)
    return choisis


def _deja(m: dict, trans: dict, conc: dict) -> dict:
    seqs = list(conc["par_scenario"].values())
    return {"transitions": set(conc["transitions"]), "etats": set(conc["etats"]),
            "issues": {(trans[t]["garde"], trans[t].get("issue") or "vraie") for t in conc["transitions"] if t in trans and trans[t].get("garde")},
            "paires": {p for s in seqs for p in zip(s, s[1:])}, "sequences": seqs}


def _cas_us(m: dict) -> dict:
    """Cas de test conçus dans Test Design (US) qui portent une traçabilité MBT : couverture de CONCEPTION."""
    try:
        from atelier.intelligence import testabilite_us

        d = testabilite_us._us()
    except Exception:  # noqa: BLE001
        return {"transitions": set(), "etats": set()}
    ts, es = set(), set()
    for u in d.values():
        for c in u.get("cas") or []:
            x = c.get("mbt") or {}
            if c.get("statut") in ("Rejeté", "Regroupé") or not x:
                continue
            ts |= {t for t in x.get("transition_ids") or [] if t in m["transitions"]}
            es |= {e for e in x.get("state_ids") or [] if e in m["etats"]}
    return {"transitions": ts, "etats": es}


def actualiser_tous(g=None, forcer: bool = False) -> list[dict]:
    """MBT incrémental : quand le Knowledge Graph change (nouvelle version d'une US, d'un écran, d'une règle), chaque
    modèle existant est reconstruit ; ceux dont le comportement a changé reçoivent une nouvelle version, et leurs
    évolutions (éléments, chemins, scénarios, automatisations impactés) sont renvoyées. Rien n'est supprimé."""
    from atelier.discovery import connaissance

    try:
        emp = connaissance._empreinte_projet()[0]
    except Exception:  # noqa: BLE001
        emp = ""
    if not forcer and emp and _ACTUALISATION.get("empreinte") == emp:
        return _ACTUALISATION.get("resultat", [])
    g = _graphe(g)
    out = []
    for x in modeles():  # l'application active seulement : le graphe des autres n'a pas leurs écrans
        per = x.get("perimetre") or {}
        try:
            avant = x.get("version")
            m = construire(per.get("type", ""), per.get("id", ""), g)
        except Exception as e:  # noqa: BLE001 — un périmètre disparu n'empêche pas les autres
            out.append({"id": x["id"], "nom": x["nom"], "erreur": str(e)[:200]})
            continue
        if m["version"] != avant:
            out.append({"id": m["id"], "nom": m["nom"], "de": avant, "vers": m["version"], "evolutions": evolutions(m["id"])})
    _ACTUALISATION.update(empreinte=emp, resultat=out)
    vider_cache()
    return out


def evolutions(mid: str, de: int | str | None = None, vers: int | str = "courante") -> dict:
    """Ce qui a changé entre deux versions (par défaut : la précédente et la courante) : nouveaux états, états supprimés
    ou modifiés, transitions nouvelles, modifiées ou retirées, conditions ajoutées ou supprimées, chemins générés
    impactés, scénarios BDD et automatisations concernés, et les révisions proposées (jamais appliquées)."""
    m = cm.exiger(mid)
    if de is None:
        de = (m.get("version") or 1) - 1
    if not de or int(de) < 1:
        return {"modele": mid, "de": None, "vers": m.get("version"), "nombre": 0, "chemins_impactes": [], "scenarios": [], "automatisations": [],
                "revisions": [], "nouveaux_etats": [], "etats_supprimes": [], "etats_modifies": [], "nouvelles_transitions": [],
                "transitions_modifiees": [], "transitions_retirees": [], "conditions_ajoutees": [], "conditions_supprimees": []}
    d = cm.comparer(mid, de, vers)
    va, vb = cm.version(mid, de), cm.version(mid, vers)
    touches_t = set(d["transitions"]["ajoutes"]) | set(d["transitions"]["retires"]) | {x["id"] for x in d["transitions"]["modifies"]}
    touches_e = set(d["etats"]["retires"]) | {x["id"] for x in d["etats"]["modifies"]}
    for v in (va, vb):
        touches_t |= {k for k, t in (v.get("transitions") or {}).items() if t.get("de") in touches_e or t.get("vers") in touches_e
                      or t.get("garde") in set(d["conditions"]["retires"]) | {x["id"] for x in d["conditions"]["modifies"]}
                      or t.get("action") in {x["id"] for x in d["actions"]["modifies"]} | set(d["actions"]["retires"])}
    chemins = []
    for pid, c in (m.get("chemins_generes") or {}).items():
        t = set(c.get("transitions") or []) & touches_t
        e = set(c.get("etats") or []) & touches_e
        if t or e:
            chemins.append({"chemin": pid, "scenario": c.get("scenario"), "transitions": sorted(t), "etats": sorted(e)})
    scen = {c["scenario"] for c in chemins if c.get("scenario")}
    for s in _scenarios():
        if set((s.get("mbt") or {}).get("transition_ids") or []) & touches_t:
            scen.add(s["cle"])
    automatisations = []
    try:
        from atelier.discovery import connaissance

        g = connaissance.construire()
        for s in sorted(scen):
            for r in g.sortants(f"scenario:{s}") if f"scenario:{s}" in g.noeuds else []:
                if r.type == "implemente_par":
                    automatisations.append({"scenario": s, "test_robot": r.vers, "libelle": g.noeuds[r.vers].libelle})
    except Exception:  # noqa: BLE001
        pass
    revisions = []
    for c in chemins:
        for t in c["transitions"]:
            if t in d["transitions"]["retires"]:
                revisions.append({"scenario": c["scenario"], "proposition": f"La transition {t} n'existe plus : relire les étapes correspondantes (ne rien supprimer sans décision)."})
            else:
                champs = next((x["champs"] for x in d["transitions"]["modifies"] if x["id"] == t), [])
                revisions.append({"scenario": c["scenario"], "proposition": f"Transition {t} modifiée ({', '.join(champs) or 'éléments liés'}) : vérifier l'étape et le résultat attendu."})
        for e in c["etats"]:
            revisions.append({"scenario": c["scenario"], "proposition": f"État {e} modifié ou retiré : vérifier l'étape « Alors » correspondante."})
    for t in d["transitions"]["ajoutes"]:
        tb = (vb.get("transitions") or {}).get(t, {})
        revisions.append({"scenario": "", "proposition": f"Nouvelle transition {t} ({(vb.get('etats') or {}).get(tb.get('de'), {}).get('nom', tb.get('de'))} → "
                                                         f"{(vb.get('etats') or {}).get(tb.get('vers'), {}).get('nom', tb.get('vers'))}) : générer ou compléter un scénario."})
    for r in (m.get("revisions_proposees") or [])[-20:]:
        revisions.append({**r, "source": r.get("source", "IA")})
    return {"modele": mid, "de": d["de"], "vers": d["vers"], "nombre": d["nombre"],
            "nouveaux_etats": d["etats"]["ajoutes"], "etats_supprimes": d["etats"]["retires"], "etats_modifies": d["etats"]["modifies"],
            "nouvelles_transitions": d["transitions"]["ajoutes"], "transitions_modifiees": d["transitions"]["modifies"],
            "transitions_retirees": d["transitions"]["retires"], "conditions_ajoutees": d["conditions"]["ajoutes"],
            "conditions_supprimees": d["conditions"]["retires"], "chemins_impactes": chemins, "scenarios": sorted(scen),
            "automatisations": automatisations, "revisions": revisions}


def tracabilite(cle: str) -> dict:
    """Chaîne de traçabilité d'un scénario BDD : exigence → Knowledge Graph → modèle → transitions → chemin → scénario →
    automatisation → exécution. Chaque maillon dit s'il est établi ; un maillon absent est signalé, jamais supposé."""
    from atelier.discovery import connaissance
    from atelier.generation import bdd

    s = bdd.charger(cle)
    if not s:
        raise KeyError(f"Scénario BDD inconnu : {cle}")
    x = s.get("mbt") or {}
    g = connaissance.construire()
    m = cm.charger(x.get("model_id", "")) if x.get("model_id") else None
    trans = [{"id": t, "libelle": (m["etats"].get(m["transitions"][t]["de"], {}).get("nom", "") + " → " + m["etats"].get(m["transitions"][t]["vers"], {}).get("nom", "")),
              "niveau": m["transitions"][t].get("niveau")} for t in x.get("transition_ids") or [] if m and t in m["transitions"]]
    exig = sorted(set(x.get("related_user_story_ids") or []) | {u for t in x.get("transition_ids") or [] if m and t in m["transitions"]
                                                                for u in m["transitions"][t].get("exigences") or []})
    sid = f"scenario:{cle}"
    robots = [r.vers for r in g.sortants(sid) if r.type == "implemente_par"] if sid in g.noeuds else []
    return {"scenario": cle, "titre": s.get("titre", ""),
            "chaine": [
                {"maillon": "Exigence", "elements": [{"id": u, "libelle": g.noeuds[u].libelle if u in g.noeuds else u} for u in exig]},
                {"maillon": "Knowledge Graph", "elements": [{"id": e, "libelle": g.noeuds[e].libelle} for e in
                                                            sorted({m["etats"][st].get("ecran") for st in x.get("state_ids") or [] if m and st in m["etats"]} - {"", None}) if e in g.noeuds]},
                {"maillon": "Modèle MBT", "elements": [{"id": x.get("model_id"), "libelle": f"{m['nom']} v{x.get('model_version')}"}] if m else []},
                {"maillon": "Transitions", "elements": trans},
                {"maillon": "Chemin", "elements": [{"id": x.get("source_path_id"), "libelle": x.get("coverage_strategy", "")}] if x.get("source_path_id") else []},
                {"maillon": "Scénario BDD", "elements": [{"id": cle, "libelle": s.get("titre", ""), "statut": s.get("statut")}]},
                {"maillon": "Automatisation", "elements": [{"id": r, "libelle": g.noeuds[r].libelle} for r in robots]},
                {"maillon": "Exécution", "elements": [{"id": r, "libelle": g.noeuds[r].proprietes.get("dernier_statut")} for r in robots
                                                      if g.noeuds[r].proprietes.get("dernier_statut")]},
            ],
            "a_confirmer": [e["texte"] for sc in s.get("scenarios", []) for e in sc.get("etapes", []) if "à confirmer" in e.get("texte", "")],
            "remarque": "Un scénario conçu ou généré n'est jamais une preuve de validation : seule une exécution réussie l'est."}


RISQUES = {"élevé": 3, "moyen": 2, "faible": 1}


def _risque_action(libelle: str, etat_nom: str = "") -> str:
    """Risque métier d'une action : élevé si elle engage de l'argent ou des données sensibles (virement, paiement,
    signature, suppression), moyen si elle engage l'utilisateur (valider, confirmer, envoyer), faible sinon."""
    if SENSIBLE.search(libelle or ""):
        return "élevé"
    if re.search(r"(?i)valid|confirm|envoy|soumet|enregistr|command|souscri", libelle or ""):
        return "élevé" if SENSIBLE.search(etat_nom or "") else "moyen"
    return "faible"


def _pre_post(m: dict, auth: set) -> None:
    """Préconditions et postconditions structurées de chaque transition, chacune avec sa source (jamais inventées) :
    - précondition « Utilisateur authentifié » quand l'état de départ n'est atteignable qu'après un écran
      d'authentification (observé) ; la condition gardant la transition (issue vraie ou fausse, niveau de la condition) ;
    - postcondition : l'état atteint (observé), le résultat écrit dans l'exigence (Confirmé), ou « à confirmer »."""
    for t in m["transitions"].values():
        pre, post = [], []
        if t["de"] in auth:
            pre.append({"texte": "Utilisateur authentifié", "source": "navigation observée (écran d'authentification en amont)", "niveau": "Observé"})
        c = m["conditions"].get(t.get("garde") or "")
        if c:
            pre.append({"texte": c.get("libelle", "") if t.get("issue") != "fausse" else f"non : {c.get('libelle', '')}",
                        "source": c.get("source", ""), "niveau": cm.niveau(c)})
        cible = m["etats"].get(t["vers"], {})
        if cible.get("type") == "ecran":
            post.append({"texte": f"L'écran « {cible.get('nom')} » est affiché", "source": "carte (Discovery)", "niveau": "Observé"})
        if t.get("attendu_exigence"):
            post.append({"texte": t["attendu_exigence"][0].upper() + t["attendu_exigence"][1:], "source": ", ".join(t.get("exigences") or []) or "exigence",
                         "niveau": "Confirmé"})
        if cible.get("type") in ("erreur", "systeme", "metier"):
            if t.get("postconditions") and not t.get("postconditions_a_confirmer"):
                post.append({"texte": t["postconditions"][0].upper() + t["postconditions"][1:], "source": t.get("source", ""), "niveau": "Confirmé" if t.get("exigences") else cm.niveau(t)})
            else:
                post.append({"texte": "Résultat attendu à confirmer", "source": "aucune exigence ne le précise", "niveau": "À confirmer"})
        t["preconditions_liste"], t["postconditions_liste"] = pre, post


_NON_CONNECTE = re.compile(r"(?i)non connect|non authentifi|d[ée]connect|visiteur|anonyme|logged out")


def _apres_authentification(m: dict) -> set:
    """États atteints APRÈS un écran d'authentification (connexion, login) : ils supposent un utilisateur authentifié."""
    succ: dict = {}
    for t in m["transitions"].values():
        succ.setdefault(t["de"], set()).add(t["vers"])
    # l'état initial est celui de l'ouverture de l'application : il n'exige jamais d'être authentifié, même si un cycle
    # (déconnexion → accueil) y ramène depuis un écran de connexion
    initiaux = {k for k, e in m["etats"].items() if e.get("initial")}
    vus, file = set(), [k for k, e in m["etats"].items() if AUTH.search(e.get("nom", "")) and e.get("type") == "ecran"]
    file = [y for x in file for y in succ.get(x, ())]
    while file:
        x = file.pop()
        if x in vus or x in initiaux or AUTH.search(m["etats"].get(x, {}).get("nom", "")) or _NON_CONNECTE.search(m["etats"].get(x, {}).get("nom", "")):
            continue  # « Visiteur non connecté », « Déconnecté » : l'état dit lui-même qu'on n'est pas authentifié
        vus.add(x)
        file += list(succ.get(x, ()))
    return vus


def _couvre_court(m: dict, apport: set, nature: str) -> str:
    """Ce que le cas apporte, en une phrase sans flèches : « 2 transition(s) jamais testée(s) : continuer sans saisie… »."""
    if not apport:
        return "rien de nouveau : déjà couvert par les scénarios existants"
    trans = m["transitions"]
    gestes = []
    for u in sorted(apport, key=str):
        t = trans.get(u) if isinstance(u, str) else None
        if t:
            g = libelle_action(m, m["actions"].get(t.get("action"), {}) or {}, t.get("evenement") or "")
            if g:
                gestes.append(f"« {g[:1].lower() + g[1:] if g[1:2].islower() else g} » depuis « {nom_lisible(m['etats'][t['de']])} »")
    n = len(apport)
    debut = f"{n} {nature.replace('(s)', 's' if n > 1 else '')} jamais testé{'e' if 'transition' in nature or 'issue' in nature else ''}{'s' if n > 1 else ''}"
    return debut + (f" : {', '.join(gestes[:2])}{'…' if len(gestes) > 2 else ''}" if gestes else "")


def ecarter_chemin(mid: str, chemin: str, motif: str = "", auteur: str = "automaticien") -> dict:
    """La QA écarte un cas proposé : il n'est plus reproposé (gardé dans le modèle avec son motif, versionné)."""
    m = cm.exiger(mid)
    m.setdefault("chemins_ecartes", {})[chemin] = {"motif": (motif or "")[:300], "par": auteur, "date": cm._maintenant()}
    cm.sauver(m, f"cas {chemin} écarté")
    vider_cache()
    return {"ecarte": chemin, "modele": mid}


def retablir_chemin(mid: str, chemin: str = "", auteur: str = "automaticien") -> dict:
    """La QA revient sur un cas écarté (ou sur tous, sans identifiant) : il est de nouveau proposé. Tracé, versionné."""
    m = cm.exiger(mid)
    ecartes = m.get("chemins_ecartes") or {}
    cibles = [chemin] if chemin else list(ecartes)
    retablis = [c for c in cibles if ecartes.pop(c, None) is not None]
    if retablis:
        m["chemins_ecartes"] = ecartes
        cm.sauver(m, f"cas rétabli(s) : {', '.join(retablis)}")
        vider_cache()
    return {"retablis": retablis, "modele": mid}


def modele_du_parcours(noeud: str) -> dict | None:
    """Le modèle d'un parcours, lu directement (sans lister tous les modèles de l'application, coûteux)."""
    if not noeud:
        return None
    m = cm.charger(cm.identifiant("parcours", noeud))
    if not m:
        return None
    return {**resume(m), "nb_etats": len(m.get("etats") or {}), "nb_transitions": len(m.get("transitions") or {}),
            "nb_conditions": len(m.get("conditions") or {})}
