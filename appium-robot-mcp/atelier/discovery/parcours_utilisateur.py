"""Parcours utilisateur : cadrer une exploration avant de la dérouler (initiation de Discovery).

Avant de lancer l'application sur un device ou un navigateur, l'automaticien prépare le parcours : un nom, un objectif,
un point de départ et un résultat attendu, les exigences Jira (epic, US) que ce parcours réalise, le profil de données
à utiliser, la cible et qui navigue (lui, ou Cursor). Le parcours est enregistré : il se rouvre, se modifie et se
relance ; chaque déroulé est une session Discovery rattachée au parcours.

Ce que le cadrage apporte au Knowledge Graph :
- un nœud « parcours » déclaré (donc validé) dès l'enregistrement ;
- le lien exigence → parcours (« associe_a », lu « a le parcours »), validé d'office : c'est l'automaticien qui le
  déclare. Il n'entre dans aucun calcul de couverture ni de périmètre ;
- après un déroulé, les écrans traversés sont PROPOSÉS comme écrans du parcours (« contient », à valider) : ils ne
  deviennent officiels qu'à la validation du parcours, écran par écran ;
- les exigences du parcours sont proposées en priorité pour ces écrans dans Corrélation. Le lien écran ↔ exigence
  (« réalisé par ») reste une décision humaine, prise dans Corrélation, jamais ici.

Stockage : <projet>/discovery/parcours/<id>.json (un fichier par parcours, journal des modifications compris).
"""
from __future__ import annotations

import json
import re
import threading
import unicodedata
from datetime import datetime

from atelier.domain import projet

# Qui navigue pendant le déroulé, et le mode de la session Discovery qui en découle (imposé : l'agent ne le choisit pas) :
# - moi : l'automaticien navigue sur le miroir ; l'IA capture (session guidée) ;
# - ia_confirme : l'agent navigue, chaque action (tap, saisie) attend la confirmation de l'automaticien (session assistée) ;
# - ia : l'agent navigue seul du point de départ au résultat attendu (session autonome).
PILOTES = {"moi": "Je navigue", "ia_confirme": "L'IA navigue, je confirme chaque action", "ia": "L'IA navigue seule"}
MODE_PILOTE = {"moi": "guidee", "ia_confirme": "assistee", "ia": "autonome"}
ANCIENS_PILOTES = {"cursor": "ia"}  # « Cursor navigue » (avant 2026-11-26) : l'agent navigue seul


def pilote(p: dict) -> str:
    v = str(p.get("pilote") or "moi")
    v = ANCIENS_PILOTES.get(v, v)
    return v if v in PILOTES else "moi"

STATUTS = ("Brouillon", "Prêt", "En cours", "Exploré", "Validé", "Archivé")
TYPES_EXIGENCE = ("epic", "user_story", "bug")
LIMITES = {"nom": 120, "objectif": 1000, "point_depart": 150, "point_depart_ecran": 80, "resultat_attendu": 1000, "environnement": 60}
LIBELLES = {"nom": "nom", "objectif": "objectif", "point_depart": "point de départ", "resultat_attendu": "résultat attendu",
            "exigences": "exigences", "profil_donnees": "profil de données", "plateforme": "plateforme",
            "environnement": "environnement", "pilote": "qui navigue", "actions_autorisees": "actions autorisées pendant le Discovery",
            "point_depart_ecran": "écran de départ", "points_entree": "autres points d'entrée"}
JOURNAL_MAX = 300
_ID = re.compile(r"^PU-[a-z0-9_]{1,60}$")
_verrou = threading.RLock()
_index: dict = {"cle": None, "valeur": {}}


PRODUCTION = re.compile(r"\bprod(uction)?\b|\bprd\b", re.I)


def _d():
    return projet.PROJECT_DIR / "discovery" / "parcours"


def _maintenant() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _utilisateur() -> str:
    from atelier.domain import roles

    return roles.utilisateur()


def _lire(pid: str) -> dict:
    f = _d() / f"{pid}.json"
    if not _ID.match(str(pid or "")) or not f.exists():
        raise KeyError(f"Parcours inconnu : {pid}")
    return json.loads(f.read_text("utf-8"))


def _ecrire(p: dict):
    from atelier.intelligence.strategie import _ecrire_atomique

    p["historique"] = p.get("historique", [])[-JOURNAL_MAX:]
    _ecrire_atomique(_d() / f"{p['id']}.json", json.dumps(p, ensure_ascii=False, indent=1))


def _tous(app: str | None = None) -> list[dict]:
    d = _d()
    out = []
    for f in sorted(d.glob("PU-*.json")) if d.exists() else []:
        try:
            p = json.loads(f.read_text("utf-8"))
        except ValueError:
            continue  # fichier illisible : ignoré, jamais écrasé
        if app is None or p.get("app") == app:
            out.append(p)
    return out


def _journal(p: dict, action: str, **details):
    p.setdefault("historique", []).append({"date": _maintenant(), "par": _utilisateur(), "action": action, **details})


def _app() -> str:
    from atelier.discovery import carte

    app = carte.app_courante()
    if not app:
        raise ValueError("Aucune application : la déclarer d'abord (Paramètres › Applications).")
    return app


# --------------------------------------------------------------------------- contrôle des champs
def _exigences_locales() -> dict:
    """Exigences Jira connues localement : la copie Xray / Jira, plus les US lues pour la conception des tests
    (Concevoir › User Stories) et leurs epics — une epic se relie donc à un parcours sans synchronisation Xray."""
    from atelier.intelligence import patrimoine_xray

    pat = patrimoine_xray.charger() or {"exigences": []}
    out = {x["cle"]: x for x in pat.get("exigences", [])}
    try:
        from atelier.intelligence import testabilite_us

        for u in testabilite_us._us().values():
            out.setdefault(u["cle"], {"cle": u["cle"], "type": "user_story", "resume": u.get("resume", ""), "statut": u.get("statut_jira", ""),
                                      "description": u.get("description", "")})
            ep = u.get("epic") or {}
            if ep.get("cle"):
                out.setdefault(ep["cle"], {"cle": ep["cle"], "type": "epic", "resume": ep.get("resume", ""), "statut": ""})
    except Exception:  # noqa: BLE001 — US illisibles : la copie Xray suffit
        pass
    return out


def _texte(champ: str, valeur) -> str:
    t = str(valeur or "").strip()
    if len(t) > LIMITES[champ]:
        raise ValueError(f"Le champ « {LIBELLES[champ]} » dépasse {LIMITES[champ]} caractères.")
    return t


def _controler(champs: dict, p: dict, app: str) -> dict:
    """Valeurs contrôlées des seuls champs fournis ; une valeur refusée dit pourquoi, rien n'est corrigé en silence."""
    from atelier.discovery import carte, donnees

    out = {}
    for c in ("nom", "objectif", "point_depart", "resultat_attendu", "environnement"):
        if c in champs:
            out[c] = _texte(c, champs[c])
    if "nom" in out:
        if not out["nom"]:
            raise ValueError("Le nom du parcours est obligatoire.")
        homonyme = next((x for x in _tous(app) if x["id"] != p.get("id") and not x.get("archive")
                         and x["nom"].strip().lower() == out["nom"].lower()), None)
        if homonyme:
            raise ValueError(f"Un parcours « {homonyme['nom']} » existe déjà ({homonyme['id']}) : le rouvrir, ou choisir un autre nom.")
    if "exigences" in champs:
        connues = _exigences_locales()
        cles = list(dict.fromkeys(str(k).strip().upper() for k in champs["exigences"] or [] if str(k).strip()))
        absentes = [k for k in cles if k not in connues]
        if absentes:
            raise ValueError(f"Exigence(s) absente(s) de la copie locale Jira : {', '.join(absentes)} (synchroniser d'abord).")
        autres = [k for k in cles if connues[k].get("type") not in TYPES_EXIGENCE]
        if autres:
            raise ValueError(f"Seuls une epic, une US ou un bug se rattachent à un parcours : {', '.join(autres)}.")
        out["exigences"] = cles
    if "profil_donnees" in champs:
        profil = str(champs["profil_donnees"] or "").strip()
        if profil and profil not in donnees.profils_dict():
            raise ValueError(f"Profil de données inconnu : {profil} (Discovery › Données).")
        out["profil_donnees"] = profil
    if "plateforme" in champs:
        plateforme = str(champs["plateforme"] or "").strip()
        declarees = carte.config_app(app).get("plateformes") or []
        if plateforme and plateforme not in declarees:
            raise ValueError(f"Plateforme {plateforme} non déclarée pour l'application ({', '.join(declarees) or 'aucune'}).")
        out["plateforme"] = plateforme
    if "pilote" in champs:
        v = str(champs["pilote"] or "moi").strip()
        v = ANCIENS_PILOTES.get(v, v)
        if v not in PILOTES:
            raise ValueError(f"Qui navigue : {', '.join(PILOTES)}.")
        out["pilote"] = v
    if "actions_autorisees" in champs:
        out["actions_autorisees"] = _actions_autorisees(champs["actions_autorisees"])
    if "point_depart_ecran" in champs:  # écran connu de la carte : l'agent y va directement (chemin rejoué)
        eid = _texte("point_depart_ecran", champs["point_depart_ecran"])
        if eid:
            try:
                e = carte.ecran(eid)
            except KeyError:
                raise ValueError(f"Écran de départ inconnu de la carte : {eid}.") from None
            eid = e["id"]
            if not str(champs.get("point_depart") or "").strip():  # le nom de l'écran choisi, sauf texte donné avec
                out["point_depart"] = e.get("nom") or e.get("titre") or eid
        out["point_depart_ecran"] = eid
    if "points_entree" in champs:  # autres écrans par lesquels on entre dans le parcours (Menu › …, Virement › …)
        brut = champs["points_entree"] if isinstance(champs["points_entree"], list) else re.split(r"[,\n;]", str(champs["points_entree"] or ""))
        ids = []
        for x in (str(y).strip() for y in brut):
            if not x:
                continue
            try:
                ids.append(carte.ecran(x)["id"])
            except KeyError:
                raise ValueError(f"Point d'entrée inconnu de la carte : {x}.") from None
        out["points_entree"] = list(dict.fromkeys(ids))[:5]
    return out


def _norme_nom(t: str) -> str:
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().casefold()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def resoudre_depart(texte: str) -> list[str]:
    """Écrans de la carte que désigne un point de départ écrit en texte libre (« Virement », « Menu, Virement »,
    « à partir du menu > Ajout ») : le premier mot-écran de chaque entrée, retrouvé par le nom, le titre ou un alias
    d'un écran découvert. Rien d'inventé : un nom sans écran découvert ne donne rien (il le sera après une session)."""
    from atelier.discovery import carte

    entrees = [re.split(r"\s*[>›]\s*", x.strip())[0] for x in re.split(r"[,\n;]|\bou\b", str(texte or "")) if x.strip()]
    entrees = [re.sub(r"(?i)^(depuis|à partir|a partir)\s+(de\s+|du\s+|de la\s+|de l'|des\s+)?(l'écran\s+|l'ecran\s+|le\s+|la\s+)?", "", x).strip() for x in entrees]
    voulus = [_norme_nom(x) for x in entrees if _norme_nom(x)]
    if not voulus:
        return []
    index: dict = {}
    for e in carte.ecrans():
        for n in [e.get("nom"), e.get("titre"), *(e.get("alias") or [])]:
            if n:
                index.setdefault(_norme_nom(str(n).replace("_", " ")), e["id"])
    return list(dict.fromkeys(index[v] for v in voulus if v in index))


def ecrans_depart(p: dict) -> list[dict]:
    """Écrans de départ du parcours (le point de départ choisi et les autres points d'entrée), sinon ceux que désigne
    le point de départ écrit en texte libre : [{ecran, deduit}]. Ce qui les précède (connexion, menu…) est l'accès :
    le Setup du test, hors du parcours (modèle MBT, cas, couverture)."""
    choisis = [x for x in [p.get("point_depart_ecran") or "", *(p.get("points_entree") or [])] if x]
    if choisis:
        return [{"ecran": x, "deduit": False} for x in dict.fromkeys(choisis)]
    try:
        return [{"ecran": x, "deduit": True} for x in resoudre_depart(p.get("point_depart") or "")]
    except Exception:  # noqa: BLE001 — carte illisible : pas de départ déduit
        return []


def _actions_autorisees(v) -> list[str]:
    """Actions que le parcours autorise pendant ses sessions Discovery (motif de la liste rouge comme « checkout », ou
    libellé d'action sensible comme « Ajouter au panier ») : liste, ou texte séparé par des virgules / retours à la ligne.
    Décision humaine du cadrage, journalisée ; jamais déduite par l'IA."""
    brut = v if isinstance(v, list) else re.split(r"[,\n;]", str(v or ""))
    out = list(dict.fromkeys(str(x).strip() for x in brut if str(x).strip()))
    if len(out) > 20 or any(len(x) > 60 for x in out):
        raise ValueError("Actions autorisées : 20 au plus, 60 caractères chacune.")
    return out


def _extrait_profil(tache: str, parcours: str = "") -> dict:
    try:
        from atelier.discovery import profil

        return profil.extrait(tache, parcours=parcours)
    except Exception:  # noqa: BLE001 — profil illisible : l'agent part de l'observation seule
        return {}


def actions_autorisees_application() -> list[str]:
    """Actions autorisées par les parcours (non archivés) de l'application active : elles valent aussi quand l'agent
    automatise les tests de ces parcours hors session Discovery (clic de contrôle, mise au point d'un locator)."""
    try:
        return list(dict.fromkeys(a for p in _tous(_app()) if not p.get("archive") for a in p.get("actions_autorisees") or []))
    except Exception:  # noqa: BLE001 — aucune application : aucune autorisation en plus
        return []


def actions_autorisees_session(s: dict | None) -> list[str]:
    """Actions autorisées par le parcours de cette session Discovery (vide sans parcours)."""
    pid = ((s or {}).get("config") or {}).get("parcours") or ""
    if not pid:
        return []
    try:
        return list(_lire(pid).get("actions_autorisees") or [])
    except (KeyError, FileNotFoundError, OSError, ValueError):
        return []


# --------------------------------------------------------------------------- Knowledge Graph
def _noeud_ecran(eid: str) -> str:
    from atelier.discovery import carte

    e = carte.ecran(eid)
    return f"ecran:{e.get('nom') or e['id']}"


def _synchroniser_graphe(p: dict):
    """Nœud « parcours » déclaré et liens exigence → parcours, alignés sur le cadrage. Les liens vers les écrans ne sont
    jamais créés ici : ils viennent d'un déroulé, puis de la validation."""
    from atelier.discovery import carte, connaissance
    from atelier.domain import declarations

    nid = p.get("noeud") or f"parcours:{carte.slug(p['nom'], 50)}"
    p["noeud"] = nid
    data = declarations.charger()
    props = {"origine": "cadrage", "parcours_utilisateur": p["id"], "source_libelle": f"cadrage du parcours {p['id']}"}
    existant = data["noeuds"].get(nid)
    if existant is None:
        declarations.ajouter_noeud(nid, "parcours", p["nom"], description=p.get("objectif", ""), proprietes=props)
    elif (existant.get("libelle"), existant.get("description"), existant.get("statut"),
          (existant.get("proprietes") or {}).get("parcours_utilisateur")) != (p["nom"], p.get("objectif", ""), "validé", p["id"]):
        # nom ou objectif modifié, ou parcours déjà proposé par un agent sous ce nom : le cadrage le reprend et le valide
        declarations.modifier_noeud(nid, existant.get("statut", "validé"), libelle=p["nom"], description=p.get("objectif", ""),
                                    proprietes={**(existant.get("proprietes") or {}), **props}, statut="validé")
    connues = _exigences_locales()
    voulues = {f"{connues[k]['type']}:{k}" for k in p.get("exigences", []) if k in connues}
    actuelles = {rid: r for rid, r in declarations.charger()["relations"].items() if r["vers"] == nid and r["type"] == "associe_a"}
    source = f"cadrage du parcours {p['id']} par {_utilisateur()}"
    for de in sorted(voulues):
        if f"{de}|associe_a|{nid}" not in actuelles:
            declarations.ajouter_relation(de, nid, "associe_a", source=source)
    for rid, r in actuelles.items():
        if r["de"] not in voulues:
            declarations.supprimer_relation(rid, r.get("statut", "validé"))
    connaissance.vider_cache()


def _relation_ecran(p: dict, eid: str) -> str:
    return f"{p['noeud']}|contient|{_noeud_ecran(eid)}"


# --------------------------------------------------------------------------- vues
def statut(p: dict, sessions: list[dict] | None = None) -> str:
    if p.get("archive"):
        return "Archivé"
    etats = [s.get("statut") for s in (sessions if sessions is not None else _sessions(p))]
    if any(e in ("En cours", "En pause") for e in etats):
        return "En cours"
    if p.get("valide"):
        return "Validé"
    if "Terminée" in etats:
        return "Exploré"
    return "Prêt" if p.get("nom") and p.get("plateforme") else "Brouillon"


def _sessions(p: dict) -> list[dict]:
    from atelier.discovery import sessions_discovery

    out = []
    for sid in p.get("sessions", []):
        try:
            s = sessions_discovery._lire(sid)
        except KeyError:
            out.append({"id": sid, "statut": "introuvable"})
            continue
        r = s.get("resultats") or {}
        out.append({"id": sid, "statut": s["statut"], "debut": s.get("debut") or s.get("cree"), "fin": s.get("fin"),
                    "auteur": s.get("auteur", ""), "plateforme": s["config"].get("plateforme", ""),
                    "environnement": s["config"].get("environnement", ""), "device": s["config"].get("device", ""),
                    "ecrans_visites": r.get("ecrans_visites"), "nouveaux_ecrans": r.get("nouveaux_ecrans"),
                    "nouvelles_transitions": r.get("nouvelles_transitions")})
    return out


def _ecrans(p: dict) -> list[dict]:
    """Écrans du parcours dans l'ordre du déroulé, avec l'état de leur lien au parcours dans le Knowledge Graph."""
    from atelier.discovery import carte
    from atelier.domain import declarations

    from atelier.domain import memo

    # lus une fois par calcul d'écran (la couverture ouvre tous les parcours : 24 relectures de la carte et des déclarations)
    relations = memo.memoiser(("declarations",), declarations.charger)["relations"] if p.get("ecrans") else {}
    dernier = set((p.get("deroules") or [{}])[-1].get("chemin") or [])
    out, liste = [], memo.memoiser(("carte.ecrans", carte.app_courante()), carte.ecrans) if p.get("ecrans") else []
    for eid in p.get("ecrans", []):
        try:
            e = carte.ecran(eid, liste=liste)
        except KeyError:
            out.append({"id": eid, "nom": eid, "connu": False, "lien": "écran absent de la carte"})
            continue
        r = relations.get(f"{p['noeud']}|contient|ecran:{e.get('nom') or e['id']}") or {}
        vues = {pf: v.get("vignette") for pf, v in (e.get("plateformes") or {}).items() if isinstance(v, dict) and v.get("vignette")}
        vignette = vues.get(p.get("plateforme") or "") or next(iter(vues.values()), "")  # capture de la plateforme du parcours d'abord
        out.append({"id": eid, "nom": e.get("nom") or e.get("titre") or eid, "titre": e.get("titre", ""), "module": e.get("module", ""),
                    "vignette": vignette,
                    "nomme": bool(e.get("nom")), "connu": True, "lien": r.get("statut") or "sans lien",
                    "au_dernier_deroule": eid in dernier})
    return out


def _donnees(p: dict) -> dict | None:
    """Ce que le profil de données peut fournir avant de partir (aucune valeur n'est renvoyée ici)."""
    from atelier.discovery import donnees

    if not p.get("profil_donnees"):
        return None
    try:
        prep = donnees.preparer(p["profil_donnees"], p.get("environnement", ""))
    except Exception as e:  # noqa: BLE001 — profil supprimé depuis, référentiel illisible : dit, jamais bloquant ici
        return {"profil": p["profil_donnees"], "pret": False, "pretes": [], "bloquees": [], "erreur": str(e)[:300]}
    return {"profil": p["profil_donnees"], "pret": prep["pret"],
            "pretes": [{"cle": x["cle"], "origine": x.get("origine", "")} for x in prep["pretes"]],
            "bloquees": [{"cle": x["cle"], "raison": x.get("raison", "")} for x in prep["bloquees"]]}


def _us_filles() -> dict:
    """{clé d'epic: [US connues de l'atelier, lues avec « Récupérer depuis Jira »]} : ce sont elles qui héritent du
    parcours quand l'epic y est liée. Une US de l'epic jamais lue n'y figure pas."""
    out: dict = {}
    try:
        from atelier.intelligence import testabilite_us

        for u in testabilite_us._us().values():
            ep = (u.get("epic") or {}).get("cle")
            if ep:
                out.setdefault(ep, []).append({"cle": u["cle"], "resume": u.get("resume", "")})
    except Exception:  # noqa: BLE001
        pass
    return out


def _exigences(p: dict) -> list[dict]:
    connues = _exigences_locales()
    filles = _us_filles()
    out = []
    for k in p.get("exigences", []):
        x = connues.get(k)
        out.append({"cle": k, "type": x.get("type", ""), "resume": x.get("resume", ""), "statut": x.get("statut", ""),
                    "description": str(x.get("description") or "")[:1500], "criteres": list(x.get("criteres") or [])[:20],
                    "absente": False, **({"us_filles": sorted(filles.get(k, []), key=lambda f: f["cle"])} if x.get("type") == "epic" else {})}
                   if x else {"cle": k, "type": "", "resume": "", "criteres": [], "absente": True})
    return out


def _controles(p: dict, exigences: list[dict], donnees_: dict | None) -> dict:
    """Ce qui empêche de lancer (bloquants) et ce qui affaiblit le déroulé sans l'empêcher (avertissements)."""
    bloquants, avertissements = [], []
    if not p.get("plateforme"):
        bloquants.append("Choisir la plateforme (étape Cible).")
    if p.get("archive"):
        bloquants.append("Parcours archivé : le restaurer avant de le dérouler.")
    if not p.get("exigences"):
        avertissements.append("Aucune exigence rattachée : la corrélation des écrans ne sera pas ciblée.")
    absentes = [x["cle"] for x in exigences if x["absente"]]
    if absentes:
        avertissements.append(f"Exigence(s) absente(s) de la copie locale Jira : {', '.join(absentes)}.")
    if not p.get("profil_donnees"):
        avertissements.append("Aucun profil de données : les champs à saisir seront signalés comme manquants.")
    elif donnees_ and donnees_.get("erreur"):
        avertissements.append(f"Profil de données illisible : {donnees_['erreur']}")
    elif donnees_ and donnees_["bloquees"]:
        avertissements.append(f"{len(donnees_['bloquees'])} variable(s) du profil sans valeur : "
                              f"{', '.join(x['cle'] for x in donnees_['bloquees'][:6])}.")
    if PRODUCTION.search(str(p.get("environnement") or "")):
        avertissements.append("Environnement de production : explorer de préférence en recette. Les actions sensibles restent bloquées ; "
                              + ({"ia": "L'IA navigue seule, sans revue avant chaque clic.",
                                  "ia_confirme": "l'IA navigue, chaque action attend ta confirmation."}.get(pilote(p))
                                 or "aucune donnée réelle à saisir."))
    if pilote(p) != "moi" and not p.get("resultat_attendu"):
        bloquants.append("L'IA navigue : écrire le résultat attendu, c'est sa condition d'arrêt.")
    elif not p.get("objectif") or not p.get("resultat_attendu"):
        avertissements.append("Objectif ou résultat attendu vide : l'IA ne saura pas ce que le test doit prouver.")
    if pilote(p) != "moi" and not p.get("point_depart_ecran"):
        avertissements.append("Point de départ non choisi parmi les écrans connus : l'agent devra trouver le chemin lui-même.")
    if pilote(p) != "moi":
        rouges = liste_rouge_sur_le_chemin(p)
        if rouges:
            avertissements.append(f"L'objectif passe par {', '.join('« ' + x + ' »' for x in rouges)}, dans la liste rouge de "
                                  f"l'application pour « {p.get('environnement') or 'cet environnement'} » : l'IA s'y arrêtera. "
                                  "Si le parcours doit y passer, l'ajouter aux actions autorisées du parcours (cadrage).")
    return {"pret": not bloquants, "bloquants": bloquants, "avertissements": avertissements}


def liste_rouge_sur_le_chemin(p: dict) -> list[str]:
    """Motifs de la liste rouge de l'application (non levés pour l'environnement du parcours) que l'objectif ou le
    résultat attendu nomment : l'agent buterait dessus en cours de route (déroulé IA du 2026-11-28 sur « Checkout »).
    Ce qui est écrit à la négative (« ne jamais payer ») ne compte pas. Lecture seule."""
    try:
        from atelier.discovery import carte, classement

        app = p.get("app") or None
        r = classement.regles(app)
        if classement.sans_restriction(str(p.get("environnement") or ""), r):
            return []  # recette sans restriction : rien n'arrête le déroulé
        motifs = (r.get("liste_rouge") or {}).get("textes") or carte.LISTE_ROUGE_DEFAUT
        leves = classement.leves(r, str(p.get("environnement") or ""))
    except Exception:  # noqa: BLE001 — application inconnue : rien à signaler
        return []
    texte = f"{p.get('objectif') or ''}. {p.get('resultat_attendu') or ''}"
    texte = re.sub(r"(?i)\b(ne|n')\s*(jamais|pas|rien)\b[^.;,]*|\bsans\b[^.;,]*", " ", texte)  # les interdits écrits ne sont pas le chemin
    autorisees = [str(x) for x in p.get("actions_autorisees") or []]

    def couvert(m: str) -> bool:  # « checkout » autorisé, ou un libellé qui contient le motif (« Shipping & Payment Info »)
        return any(m.replace("\\b", "").lower() == a.lower() or m == a.strip() or re.search(m, a, re.I)
                   or m in classement.famille(a) for a in autorisees)
    return [m.replace("\\b", "") for m in motifs if m not in leves and not couvert(m) and re.search(m, texte, re.I)]


def _resume(p: dict) -> dict:
    return {**{k: p.get(k, "") for k in ("id", "nom", "objectif", "profil_donnees", "plateforme", "environnement",
                                           "auteur", "cree", "modifie", "noeud")}, "pilote": pilote(p),
            "exigences": list(p.get("exigences", [])), "statut": statut(p), "sessions": len(p.get("sessions", [])),
            "ecrans": len(p.get("ecrans", [])), "archive": bool(p.get("archive")), "valide": p.get("valide")}


def lister(archives: bool = False) -> list[dict]:
    """Parcours utilisateur de l'application active, du plus récemment modifié au plus ancien."""
    from atelier.discovery import carte

    app = carte.app_courante()
    if not app:
        return []
    return sorted((_resume(p) for p in _tous(app) if archives or not p.get("archive")), key=lambda x: x["modifie"], reverse=True)


def options() -> dict:
    """Ce que l'écran de cadrage propose : plateformes de l'application, profils de données, environnements, écrans connus."""
    from atelier.discovery import carte, donnees

    app = carte.app_courante()
    if not app:
        return {"application": None, "plateformes": [], "profils": [], "environnements": [], "ecrans": [], "pilotes": PILOTES}
    cfg = carte.config_app(app)
    try:
        envs = donnees._environnements_projet()
    except Exception:  # noqa: BLE001 — projet Xray non configuré : la saisie reste libre
        envs = []
    return {"application": {"slug": app, "nom": cfg.get("nom", app)}, "plateformes": cfg.get("plateformes") or [],
            "profils": [{"nom": x["nom"], "nature": x["nature"], "description": x["description"], "variables": len(x["variables"])}
                        for x in donnees.profils()],
            "environnements": envs, "pilotes": PILOTES, "jeux_tests": _jeux_tests(),
            "ecrans": sorted({e.get("nom") or e.get("titre") or e["id"] for e in carte.ecrans()}),
            # point de départ choisi parmi les écrans connus : l'agent y va directement (goto_screen)
            "ecrans_carte": ecrans_pour_depart()}


def _jeux_tests() -> list[dict]:
    from atelier.discovery import donnees

    try:
        return donnees.jeux_existants()
    except Exception:  # noqa: BLE001 — pas de dossier de jeux : seuls les profils sont proposés
        return []


def ecrans_pour_depart() -> list[dict]:
    """Écrans proposés comme point de départ, SANS doublons : un écran relevé plusieurs fois (même titre et mêmes
    identifiants, ou même titre et même image) n'apparaît qu'une fois, avec ses doublons (« doublons ») à fusionner d'un
    clic. Deux écrans différents de même titre (connexion complète / avec utilisateur mémorisé) se distinguent par leur
    nom, leur module ou leur identifiant, et par leur aperçu. {id, nom, libelle, module, plateformes, doublons, vignette}"""
    from atelier.discovery import carte, recalibrage

    es = carte.ecrans()
    try:
        groupes = recalibrage.doublons()
    except Exception:  # noqa: BLE001 — sans détection, la liste reste complète
        groupes = []
    absorbes, doublons = set(), {}
    for g in groupes:
        doublons.setdefault(g["garder"], []).extend(g["fusionner"])
        absorbes.update(g["fusionner"])
    out = []
    for e in es:
        if e["id"] in absorbes:
            continue
        pl = sorted((e.get("plateformes") or {}).keys()) if isinstance(e.get("plateformes"), dict) else list(e.get("plateformes") or [])
        nom = (e.get("nom") or e.get("titre") or e["id"]).strip()
        out.append({"id": e["id"], "nom": nom, "module": e.get("module") or "", "plateformes": pl, "doublons": doublons.get(e["id"], []),
                    "titre": (e.get("titre") or "").strip(), "elements": len(e.get("elements") or {}),
                    "vignette": next((f"{e['id']}_{p}.png" for p in pl if (carte._dir() / "vignettes" / f"{e['id']}_{p}.png").exists()), "")})
    memes = {}
    for x in out:
        memes.setdefault(x["nom"].casefold(), []).append(x)
    for l in memes.values():  # même libellé pour des écrans différents : le module, sinon l'identifiant, les distingue
        for x in l:
            x["libelle"] = x["nom"] if len(l) == 1 else f"{x['nom']} · {x['module'] or x['id']}"
    return sorted(out, key=lambda x: (x["module"], x["libelle"].casefold()))


def _deconnexion_env(p: dict) -> bool:
    """La déconnexion est-elle levée de la liste rouge pour l'environnement du parcours (tous parcours confondus) ?"""
    try:
        from atelier.discovery import classement

        return classement.deconnexion_autorisee(str(p.get("environnement") or ""), p.get("app") or None)
    except Exception:  # noqa: BLE001 — application inconnue
        return False


def _sans_restriction_env(p: dict) -> bool:
    """L'environnement du parcours est-il réglé « sans restriction » (tout est permis) ?"""
    try:
        from atelier.discovery import classement

        return classement.sans_restriction(str(p.get("environnement") or ""), classement.regles(p.get("app") or None))
    except Exception:  # noqa: BLE001 — application inconnue
        return False


def _departs_nommes(p: dict) -> list[dict]:
    from atelier.discovery import carte

    out = []
    for d in ecrans_depart(p):
        try:
            e = carte.ecran(d["ecran"])
            out.append({**d, "nom": e.get("nom") or e.get("titre") or d["ecran"]})
        except KeyError:
            continue
    return out


def obtenir(pid: str) -> dict:
    from atelier.domain import memo

    with memo.portee():  # le chemin vers le départ n'est calculé qu'une fois (fiche ET consigne de l'agent)
        return _obtenir(pid)


def _obtenir(pid: str) -> dict:
    p = _lire(pid)
    sessions = _sessions(p)
    exigences, donnees_ = _exigences(p), _donnees(p)
    ecrans = _ecrans(p)
    return {**_resume(p), "statut": statut(p, sessions), "point_depart": p.get("point_depart", ""),
            "point_depart_ecran": p.get("point_depart_ecran", ""), "point_arrivee_ecran": p.get("point_arrivee_ecran", ""), "acces_depart": acces_depart(p),
            "points_entree": list(p.get("points_entree") or []), "departs": _departs_nommes(p),
            "pilotes": PILOTES, "resultat_attendu": p.get("resultat_attendu", ""), "app": p.get("app", ""), "exigences": exigences,
            "actions_autorisees": list(p.get("actions_autorisees") or []), "liste_rouge_sur_le_chemin": liste_rouge_sur_le_chemin(p),
            "deconnexion_autorisee": _deconnexion_env(p), "sans_restriction": _sans_restriction_env(p), "donnees": donnees_, "controles": _controles(p, exigences, donnees_), "sessions": sessions, "ecrans": ecrans,
            "ecrans_a_valider": sum(e.get("lien") == "à valider" for e in ecrans),
            "session_active": next((s["id"] for s in sessions if s["statut"] in ("En cours", "En pause")), ""),
            "historique": list(reversed(p.get("historique", [])))[:60], "demande_cursor": demande_cursor(p)}


# --------------------------------------------------------------------------- enregistrement
def enregistrer(pid: str = "", champs: dict | None = None) -> dict:
    """Crée (sans identifiant) ou modifie un parcours. Seuls les champs fournis changent ; chaque changement est journalisé."""
    from atelier.discovery import carte
    from atelier.domain import roles

    roles.exiger("construire")
    champs = champs or {}
    creation = not pid
    with _verrou:
        app = _app()
        if pid:
            p = _lire(pid)
            if p.get("app") != app:
                raise ValueError(f"Ce parcours appartient à l'application « {p.get('app')} », pas à l'application active.")
        else:
            p = {"app": app, "nom": "", "objectif": "", "point_depart": "", "resultat_attendu": "", "exigences": [], "profil_donnees": "",
                 "plateforme": "", "environnement": "", "pilote": "moi", "point_depart_ecran": "", "sessions": [], "deroules": [], "ecrans": [], "historique": []}
            if "nom" not in champs:
                raise ValueError("Le nom du parcours est obligatoire.")
            plats = (carte.config_app() or {}).get("plateformes") or []
            if not champs.get("plateforme") and len(plats) == 1:
                champs = {**champs, "plateforme": plats[0]}
        valeurs = _controler(champs, p, app)
        if creation:
            base = f"PU-{carte.slug(valeurs['nom'], 40)}"
            pid, n = base, 1
            while (_d() / f"{pid}.json").exists():
                n += 1
                pid = f"{base}_{n}"
            p.update(id=pid, cree=_maintenant(), auteur=_utilisateur())
            _journal(p, "création", detail=valeurs["nom"])
        for c, v in valeurs.items():
            if p.get(c) != v:
                if not creation:
                    _journal(p, "modification", champ=LIBELLES[c], avant=p.get(c), apres=v)
                p[c] = v
        p["modifie"] = _maintenant()
        _synchroniser_graphe(p)
        _ecrire(p)
    return obtenir(pid)


def dupliquer(pid: str, nom: str) -> dict:
    """Nouveau parcours avec le même cadrage (variante d'un parcours) ; les déroulés et les écrans ne sont pas repris."""
    p = _lire(pid)
    return enregistrer("", {"nom": nom, **{c: p.get(c) for c in ("objectif", "point_depart", "point_depart_ecran", "resultat_attendu", "exigences",
                                                                   "profil_donnees", "plateforme", "environnement", "pilote", "actions_autorisees")}})


def archiver(pid: str, archive: bool = True, motif: str = "") -> dict:
    """Range ou restaure un parcours. Rien n'est supprimé : cadrage, déroulés et liens du Knowledge Graph sont gardés."""
    from atelier.domain import roles

    roles.exiger("construire")
    with _verrou:
        p = _lire(pid)
        if archive and statut(p) == "En cours":
            raise ValueError("Une session de ce parcours est en cours : la terminer avant d'archiver.")
        p["archive"] = bool(archive)
        _journal(p, "archivage" if archive else "restauration", detail=motif.strip()[:300])
        p["modifie"] = _maintenant()
        _ecrire(p)
    return obtenir(pid)


# --------------------------------------------------------------------------- déroulé (sessions Discovery)
def cadre_session(pid: str, app: str = "") -> dict:
    """Ce que le parcours apporte à la configuration d'une session Discovery (périmètre, point de départ, données)."""
    p = _lire(pid)
    if p.get("archive"):
        raise ValueError(f"Parcours {pid} archivé : le restaurer avant de le dérouler.")
    if app and p.get("app") != app:
        raise ValueError(f"Le parcours {pid} appartient à l'application « {p.get('app')} ».")
    return {"parcours": pid, "parcours_nom": p["nom"], "perimetre": p["nom"], "point_depart": p.get("point_depart", ""),
            "profil_donnees": p.get("profil_donnees", ""), "environnement": p.get("environnement", ""),
            "plateforme": p.get("plateforme", ""), "pilote": pilote(p), "mode": MODE_PILOTE[pilote(p)],
            "resultat_attendu": p.get("resultat_attendu", "")}


def rattacher_session(pid: str, sid: str):
    with _verrou:
        p = _lire(pid)
        if sid not in p["sessions"]:
            p["sessions"].append(sid)
            _journal(p, "déroulé lancé", detail=sid)
            p["modifie"] = _maintenant()
            _ecrire(p)


TRANSITOIRE = re.compile(r"(?i)loading|chargement|erreur|error|indisponible|permission|popup|dialog|toast|sablier")


def ecran_transitoire(e: dict) -> bool:
    """Écran de passage qui n'est pas une étape du parcours : chargement, erreur, permission système, fenêtre sans titre
    ni élément. Il reste proposé (à valider) au lieu d'entrer d'office dans le parcours."""
    texte = " ".join(str(e.get(k) or "") for k in ("nom", "titre", "module"))
    return bool(TRANSITOIRE.search(texte)) or (not e.get("titre") and not e.get("nom") and len(e.get("elements") or {}) < 3)


def chemin_de_session(sid: str) -> list[str]:
    """Écrans traversés, dans l'ordre : d'après les transitions (l'écran de départ déjà connu de la carte n'a pas
    d'événement « écran », seulement une transition qui en part), sinon d'après les événements « écran »."""
    from atelier.discovery import sessions_discovery

    evts = sessions_discovery.timeline(sid, 5000)
    chemin: list[str] = []
    derniere = -1
    for i, e in enumerate(evts):
        if e.get("type") == "transition" and e.get("vers"):
            derniere = i
            for x in ([e["de"]] if e.get("de") and not chemin else []) + [e["vers"]]:
                if not chemin or chemin[-1] != x:
                    chemin.append(x)
    if chemin:
        # écran atteint après la dernière transition, sans transition reliée (page qui a changé après sa relecture) :
        # c'est souvent l'écran d'arrivée du parcours, il ne doit pas disparaître du déroulé
        for e in evts[derniere + 1:]:
            if e.get("type") == "ecran" and e.get("ecran") and e["ecran"] not in chemin:
                chemin.append(e["ecran"])
        return chemin
    for e in evts:
        if e.get("type") == "ecran" and e.get("ecran") and (not chemin or chemin[-1] != e["ecran"]):
            chemin.append(e["ecran"])
    return chemin


def session_terminee(s: dict) -> dict | None:
    """À la fin d'une session rattachée : les écrans traversés, dans l'ordre, deviennent les écrans du parcours.
    Le parcours a été cadré par l'utilisateur et l'écran a été réellement traversé : c'est un fait observé, il est
    validé d'office (retirable ensuite) ; seuls les écrans de passage (chargement, erreur, permission) restent à
    valider. Un écran retiré ou rejeté pour ce parcours n'est jamais repris."""
    from atelier.discovery import carte, connaissance, sessions_discovery
    from atelier.domain import declarations

    pid = (s.get("config") or {}).get("parcours")
    if not pid:
        return None
    chemin = chemin_de_session(s["id"])
    with _verrou:
        p = _lire(pid)
        p["deroules"] = [d for d in p.get("deroules", []) if d.get("session") != s["id"]]
        p["deroules"].append({"session": s["id"], "date": s.get("fin") or _maintenant(), "chemin": chemin[:300]})
        source = f"déroulé du parcours « {p['nom']} » · session {s['id']}"
        relations = declarations.charger()["relations"]
        proposes = valides = 0
        for eid in dict.fromkeys(chemin):
            if eid in p.get("ecrans_retires", []):
                continue
            try:
                nid_ecran = _noeud_ecran(eid)
            except KeyError:
                continue  # écran retiré de la carte entre-temps
            if eid not in p["ecrans"]:
                p["ecrans"].append(eid)
            try:
                passage = ecran_transitoire(carte.ecran(eid))
            except (KeyError, ValueError, RuntimeError):
                passage = True
            rid = f"{p['noeud']}|contient|{nid_ecran}"
            if declarations.est_rejete(rid):
                p["ecrans"].remove(eid)  # lien rejeté auparavant : jamais reproposé
                continue
            if rid not in relations:
                declarations.ajouter_relation(p["noeud"], nid_ecran, "contient", auteur="ia" if passage else "automaticien",
                                              source=source + (" (écran de passage, à confirmer)" if passage else " (traversé)"))
                proposes += passage
                valides += not passage
            elif relations[rid].get("statut") != "validé" and not passage:
                declarations.valider_relation(rid)
                valides += 1
        ordre = {e: i for i, e in enumerate(dict.fromkeys(chemin))}  # l'ordre du déroulé fait foi pour les écrans traversés
        p["ecrans"] = sorted(p["ecrans"], key=lambda e: ordre.get(e, len(ordre)))
        _journal(p, "déroulé terminé", detail=f"{s['id']} · {len(set(chemin))} écran(s) traversé(s), {valides} ajouté(s) au parcours, "
                                              f"{proposes} écran(s) de passage à confirmer")
        if valides and not proposes and not p.get("valide"):
            p["valide"] = {"par": f"déroulé {s['id']}", "date": _maintenant(), "ecrans": len(p["ecrans"]), "automatique": True}
        p["modifie"] = _maintenant()
        _ecrire(p)
    connaissance.vider_cache()
    try:
        sessions_discovery._evenement(s["id"], {"type": "parcours", "detail": f"{p['nom']} : {valides} écran(s) ajouté(s) au parcours"
                                            + (f", {proposes} écran(s) de passage à confirmer" if proposes else "")})
    except OSError:
        pass
    return {"parcours": pid, "ecrans": len(p["ecrans"]), "proposes": proposes, "valides": valides}


def valider(pid: str, ecrans: list[str] | None = None) -> dict:
    """Décision humaine : les écrans gardés deviennent les écrans officiels du parcours ; les autres sont retirés et ne
    seront plus reproposés. Sans liste, tous les écrans du déroulé sont gardés."""
    from atelier.discovery import connaissance
    from atelier.domain import declarations, roles

    roles.exiger("construire")
    with _verrou:
        p = _lire(pid)
        if not p.get("ecrans"):
            raise ValueError("Aucun écran à valider : dérouler d'abord le parcours sur un device ou un navigateur.")
        gardes = set(p["ecrans"]) if ecrans is None else {e for e in ecrans if e in p["ecrans"]}
        if not gardes:
            raise ValueError("Garder au moins un écran, ou archiver le parcours.")
        relations = declarations.charger()["relations"]
        retires = []
        for eid in list(p["ecrans"]):
            try:
                rid = _relation_ecran(p, eid)
            except KeyError:
                p["ecrans"].remove(eid)
                continue
            r = relations.get(rid)
            if eid in gardes:
                if r is None:
                    de, _, vers = rid.split("|")
                    declarations.ajouter_relation(de, vers, "contient", source=f"validation du parcours {pid} par {_utilisateur()}")
                elif r.get("statut") != "validé":
                    declarations.valider_relation(rid)
            else:
                if r is not None and r.get("statut") != "validé":
                    declarations.rejeter(rid, f"retiré du parcours {pid} à la validation")
                elif r is not None:
                    declarations.supprimer_relation(rid, "validé")
                p["ecrans"].remove(eid)
                p.setdefault("ecrans_retires", []).append(eid)
                retires.append(eid)
        p["valide"] = {"par": _utilisateur(), "date": _maintenant(), "ecrans": len(p["ecrans"])}
        _journal(p, "validation", detail=f"{len(p['ecrans'])} écran(s) gardé(s), {len(retires)} retiré(s)")
        p["modifie"] = _maintenant()
        _ecrire(p)
    connaissance.vider_cache()
    try:  # le comportement du parcours est compris dès sa validation (MBT, en arrière-plan, sans IA)
        from atelier.intelligence import mbt

        mbt.construire("parcours", p["noeud"])
    except Exception:  # noqa: BLE001 — l'analyse comportementale n'empêche jamais la validation du parcours
        pass
    return obtenir(pid)


def valider_ecrans(pid: str, ecrans: list[str]) -> dict:
    """Décision humaine, écran par écran ou en lot : les écrans choisis sont confirmés dans le parcours (lien « contient »
    validé dans le Knowledge Graph). Contrairement à valider(), les écrans non choisis ne sont NI retirés NI rejetés : ils
    restent « à valider »."""
    from atelier.discovery import connaissance
    from atelier.domain import declarations, roles

    roles.exiger("construire")
    with _verrou:
        p = _lire(pid)
        choisis = [e for e in dict.fromkeys(ecrans or []) if e in (p.get("ecrans") or [])]
        if not choisis:
            raise ValueError("Aucun écran du parcours choisi.")
        relations = declarations.charger()["relations"]
        faits = 0
        for eid in choisis:
            try:
                rid = _relation_ecran(p, eid)
            except KeyError:
                continue  # écran absent de la carte : rien à confirmer
            r = relations.get(rid)
            if r is None:
                de, _, vers = rid.split("|")
                declarations.ajouter_relation(de, vers, "contient", source=f"validation de l'écran dans le parcours {pid} par {_utilisateur()}")
                declarations.valider_relation(rid)
            elif r.get("statut") != "validé":
                declarations.valider_relation(rid)
            else:
                continue
            faits += 1
        _journal(p, "écrans validés", detail=f"{faits} écran(s) confirmé(s) dans le parcours")
        p["modifie"] = _maintenant()
        _ecrire(p)
    connaissance.vider_cache()
    return {"valides": faits, "parcours": obtenir(pid)}


def definir_depart(pid: str, ecran: str, en_amont: list[str] | None = None) -> dict:
    """Décision humaine : le parcours COMMENCE à cet écran. Ce qui précède (connexion, tableau de bord, menus traversés
    pour y arriver) n'est pas le parcours : ces écrans `en_amont` en sont retirés (voir retirer_ecrans), l'écran devient
    l'écran de départ du cadrage (celui où l'agent se rend avant de dérouler). Le Knowledge Graph et la couverture suivent."""
    from atelier.domain import roles

    roles.exiger("construire")
    with _verrou:
        p = _lire(pid)
        if ecran not in (p.get("ecrans") or []):
            raise ValueError("Cet écran n'est pas dans le parcours.")
    amont = [e for e in dict.fromkeys(en_amont or []) if e != ecran and e in p["ecrans"]]
    retires = retirer_ecrans(pid, amont)["retires"] if amont else 0
    with _verrou:
        p = _lire(pid)
        p["point_depart_ecran"] = ecran
        _journal(p, "écran de départ", detail=f"départ fixé, {retires} écran(s) en amont retiré(s)")
        p["modifie"] = _maintenant()
        _ecrire(p)
    from atelier.discovery import connaissance

    connaissance.vider_cache()
    return {"depart": ecran, "retires": retires, "parcours": obtenir(pid)}


def definir_arrivee(pid: str, ecran: str = "") -> dict:
    """Décision humaine : le parcours S'ARRÊTE à cet écran (ex. le panier, pas le paiement). Les tests proposés par le
    MBT n'iront pas plus loin : c'est son état final. ecran vide : l'arrivée n'est plus imposée."""
    from atelier.domain import roles

    roles.exiger("construire")
    with _verrou:
        p = _lire(pid)
        if ecran and ecran not in (p.get("ecrans") or []):
            raise ValueError("Cet écran n'est pas dans le parcours.")
        p["point_arrivee_ecran"] = ecran
        _journal(p, "écran d'arrivée", detail="arrivée fixée" if ecran else "arrivée libre")
        p["modifie"] = _maintenant()
        _ecrire(p)
    from atelier.discovery import connaissance

    connaissance.vider_cache()
    return {"arrivee": ecran, "parcours": obtenir(pid)}


def retirer_ecrans(pid: str, ecrans: list[str]) -> dict:
    """Décision humaine : ces écrans ne font PAS partie du parcours (traversés par erreur pendant un déroulé, ou repris
    à tort d'un dépôt). Leur lien « contient » quitte le Knowledge Graph (rejeté s'il était à valider, supprimé s'il
    était validé) et ils ne seront plus reproposés ; la couverture du parcours se recalcule sans eux."""
    from atelier.discovery import connaissance
    from atelier.domain import declarations, roles

    roles.exiger("construire")
    with _verrou:
        p = _lire(pid)
        choisis = [e for e in dict.fromkeys(ecrans or []) if e in (p.get("ecrans") or [])]
        if not choisis:
            raise ValueError("Aucun écran du parcours choisi.")
        if len(choisis) >= len(p["ecrans"]):
            raise ValueError("Garder au moins un écran, ou archiver le parcours.")
        relations = declarations.charger()["relations"]
        for eid in choisis:
            try:
                rid = _relation_ecran(p, eid)
                r = relations.get(rid)
                if r is not None and r.get("statut") != "validé":
                    declarations.rejeter(rid, f"retiré du parcours {pid} par {_utilisateur()}")
                elif r is not None:
                    declarations.supprimer_relation(rid, "validé")
            except KeyError:
                pass  # écran absent de la carte : il sort seulement de la liste du parcours
            p["ecrans"].remove(eid)
            if eid not in p.setdefault("ecrans_retires", []):
                p["ecrans_retires"].append(eid)
        _journal(p, "écrans retirés", detail=f"{len(choisis)} écran(s) retiré(s) du parcours")
        p["modifie"] = _maintenant()
        _ecrire(p)
    connaissance.vider_cache()
    return {"retires": len(choisis), "parcours": obtenir(pid)}


# --------------------------------------------------------------------------- pour la corrélation et pour l'agent
def exigences_des_ecrans() -> dict:
    """{écran de la carte: {clé d'exigence: [noms des parcours]}} pour l'application active : les exigences d'un
    parcours sont des candidates prioritaires pour ses écrans (jamais un lien)."""
    from atelier.discovery import carte

    d = _d()
    fichiers = sorted(d.glob("PU-*.json")) if d.exists() else []
    app = carte.app_courante()
    cle = (str(d), app, tuple((f.name, f.stat().st_mtime_ns) for f in fichiers))
    if _index["cle"] != cle:
        index: dict = {}
        for p in _tous(app):
            if p.get("archive") or not p.get("exigences"):
                continue
            for eid in p.get("ecrans", []):
                for k in p["exigences"]:
                    index.setdefault(eid, {}).setdefault(k, []).append(p["nom"])
        _index.update(cle=cle, valeur=index)
    return _index["valeur"]


def acces_depart(p: dict) -> dict:
    """Comment l'agent rejoint le point de départ : le chemin connu de la carte, et les étapes déjà automatisées qui y
    mènent dans les tests du dépôt (préambule Given / And à reproduire à l'écran). Une fois par portée de calcul."""
    import copy

    from atelier.domain import memo

    cle = ("acces_depart", p.get("point_depart_ecran") or "", p.get("point_depart") or "", p.get("plateforme") or "")
    return copy.deepcopy(memo.memoiser(cle, lambda: _acces_depart(p)))


def _acces_depart(p: dict) -> dict:
    a = _acces_carte(p)
    noms = [a.get("nom") or "", p.get("point_depart") or ""]
    if a.get("ecran"):
        try:
            from atelier.discovery import carte

            e = carte.ecran(a["ecran"])
            noms += [e.get("titre") or "", *(e.get("alias") or [])]
        except Exception:  # noqa: BLE001 — écran disparu : les noms connus suffisent
            pass
    a["etapes_connues"] = etapes_vers_depart(noms)
    if a["etapes_connues"]["etapes"] and not a.get("trouve"):
        a["note"] = (f"Pas de chemin complet dans la carte, mais {a['etapes_connues']['tests']} test(s) du dépôt y arrivent déjà : "
                     "l'agent reproduit leurs étapes à l'écran (connexion avec les données du profil).")
    return a


def _acces_carte(p: dict) -> dict:
    """Chemin de la carte vers le point de départ : le chemin le plus fiable de la carte, depuis l'écran d'ouverture de
    l'application jusqu'à l'écran choisi (transitions déjà vues, rejouées par goto_screen). Les saisies (connexion…) n'y
    figurent pas : l'agent les fait avec les données du profil, par référence {{var:CLE}}.
    {ecran, nom, depuis, trouve, etapes: [{de, vers, action}], note}"""
    eid = p.get("point_depart_ecran") or ""
    if not eid:
        return {"ecran": "", "nom": p.get("point_depart", ""), "trouve": False, "etapes": [],
                "note": "Point de départ en texte libre : l'agent cherche l'écran lui-même." if p.get("point_depart") else ""}
    from atelier.discovery import carte, sessions_discovery

    try:
        e = carte.ecran(eid)
    except KeyError:
        return {"ecran": eid, "nom": p.get("point_depart", ""), "trouve": False, "etapes": [],
                "note": "Écran de départ disparu de la carte (fusionné ou supprimé) : le choisir à nouveau."}

    def nom(x: str) -> str:
        try:
            y = carte.ecran(x)
            return y.get("nom") or y.get("titre") or x
        except KeyError:
            return x

    try:
        c = sessions_discovery.chemin(eid, plateforme=p.get("plateforme") or "", sans_retours=True)
    except Exception as ex:  # noqa: BLE001 — carte sans écran d'ouverture : dit, jamais bloquant
        return {"ecran": eid, "nom": e.get("nom") or eid, "trouve": False, "etapes": [], "note": f"Chemin non calculable : {ex}"}
    etapes = []
    for t in c["etapes"]:
        a = t.get("action") or {}
        etapes.append({"de": nom(t["de"]), "vers": nom(t["vers"]),
                       "action": a.get("libelle") or a.get("cle") or a.get("texte") or a.get("type") or "action"})
    if c["depuis"] == eid:
        note = "C'est l'écran d'ouverture de l'application : rien à rejouer."
    elif c["trouve"]:
        note = f"{len(etapes)} transition(s) connue(s), rejouée(s) par goto_screen sans confirmation (navigation déjà vue)."
    else:
        note = ("Aucun chemin connu dans la carte depuis l'écran d'ouverture (souvent une connexion à saisir) : l'agent "
                "passe la connexion avec les données du profil, puis goto_screen depuis l'écran atteint.")
    try:  # écran d'ouverture non déclaré : celui du chemin est deviné (souvent faux), à faire régler
        devine = not (carte.config_app() or {}).get("ecran_depart")
    except Exception:  # noqa: BLE001
        devine = False
    return {"ecran": eid, "nom": e.get("nom") or e.get("titre") or eid, "depuis": nom(c["depuis"]) if c.get("depuis") else "",
            "depuis_id": c.get("depuis") or "", "ouverture_devinee": devine,
            "trouve": bool(c["trouve"]), "etapes": etapes, "note": note}


_SYNONYMES = {"dashboard": "tableau bord accueil", "login": "connexion", "home": "accueil", "accounts": "comptes",
              "transfer": "virement", "settings": "parametres reglages"}
_MOTS_VIDES = {"sur", "les", "des", "une", "est", "que", "suis", "dans", "ecran", "page", "vers", "avec", "pour", "the", "mes", "mon", "ses"}
_GIVEN = re.compile(r"^(given|and|étant donné|etant donne|et|soit)\b", re.I)


def _mots(t: str) -> set[str]:
    import unicodedata

    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    mots = set(re.findall(r"[a-z0-9]{3,}", t.replace("_", " ")))
    for m in list(mots):
        mots |= set(_SYNONYMES.get(m, "").split())
    return mots - _MOTS_VIDES


def etapes_vers_depart(noms: list[str]) -> dict:
    """Étapes déjà automatisées qui mènent au point de départ : le préambule (Given / And) des tests Robot du dépôt qui
    passent par cet écran (ex. « Le Compte De Connexion Est → Je Suis Sur L'Écran De Connexion → Je Me Connecte → Je Suis
    Sur Mes Opérations »). Le préambule le plus fréquent l'emporte. {etapes, tests, exemple} ; vide si rien ne correspond."""
    voulus = set().union(*(_mots(n) for n in noms if n)) if any(noms) else set()
    if not voulus:
        return {"etapes": [], "tests": 0, "exemple": ""}
    try:
        from atelier.execution import depot_robot

        inv = depot_robot.lire_depot()
    except Exception:  # noqa: BLE001 — dépôt illisible : pas d'étapes connues
        return {"etapes": [], "tests": 0, "exemple": ""}
    from collections import Counter

    prefixes, exemples, surplus = Counter(), {}, {}
    for t in inv["tests"].values():
        appels = [a for a in t.get("appels") or [] if _GIVEN.match(a)]
        for i, a in enumerate(appels):
            sans_mot = _GIVEN.sub("", a).strip()
            m = _mots(sans_mot)
            # l'étape qui « arrive » sur l'écran (Je Suis Sur…, J'Ouvre…) et le nomme (deux mots en commun s'il en a deux)
            if len(voulus & m) >= min(2, len(voulus)) and re.search(r"(?i)\b(suis|sur|ouvre|acc[eè]de|arrive|affich)", sans_mot):
                cle = tuple(appels[:i + 1])
                prefixes[cle] += 1
                exemples.setdefault(cle, t["id"])
                surplus[cle] = len(m - voulus)  # mots en plus de l'écran : « … Et Je Dispose D'Un Compte Titres »
                break
    if not prefixes:
        return {"etapes": [], "tests": 0, "exemple": ""}
    cle, n = max(prefixes.items(), key=lambda x: (-surplus[x[0]], x[1], -len(x[0])))  # l'étape la plus juste, puis la plus courante
    return {"etapes": list(cle), "tests": n, "exemple": exemples[cle]}


CONSIGNE_PILOTE = {
    "moi": "L'automaticien navigue : suis-le, propose ce que tu comprends, ne touche pas l'écran.",
    "ia_confirme": "Tu navigues, l'automaticien confirme : chaque tap et chaque saisie attend son accord dans QAFlow (jusqu'à "
                   "3 minutes). Une action refusée : lis le motif, propose autre chose ; ne la retente pas telle quelle.",
    "ia": "Tu navigues seul, sans confirmation : reste strictement dans le parcours ; les actions sensibles restent classées "
          "par l'atelier (une action refusée ne se contourne pas).",
}


def _ouverture_application(plateforme: str) -> str:
    """Arguments de start_session qui ouvrent directement l'application (paquet et activité de la fiche) : sans eux,
    l'agent ouvre une session vide puis la rouvre sur l'application (10 à 20 s perdues)."""
    try:
        from atelier.discovery import carte

        cfg = carte.config_app()
    except Exception:  # noqa: BLE001
        return ""
    plats = [plateforme] if plateforme else list(cfg.get("plateformes") or [])
    if "android" in plats:
        a = cfg.get("android") or {}
        if a.get("app_package"):
            act = f', app_activity="{a["app_activity"]}"' if a.get("app_activity") else ""
            return f', app_package="{a["app_package"]}"{act}'
    if "ios" in plats and (cfg.get("ios") or {}).get("bundle_id"):
        return f', bundle_id="{cfg["ios"]["bundle_id"]}"'
    return ""


def demande_cursor(p: dict) -> str:
    """Demande précise à l'agent pour dérouler ce parcours : rejoindre le point de départ par le chemin connu, avancer
    jusqu'au résultat attendu (sa condition d'arrêt), le vérifier, terminer."""
    pid, a, pl = p["id"], acces_depart(p), pilote(p)
    if a.get("ecran") and a.get("trouve"):
        trajet = " → ".join([a.get("depuis") or "ouverture"] + [x["vers"] for x in a["etapes"]])
        depart = f"Rejoins l'écran de départ « {a['nom']} » par goto_screen(\"{a['ecran']}\") : la carte connaît le chemin ({trajet})."
    elif a.get("ecran"):
        depart = (f"Rejoins l'écran de départ « {a['nom']} » ({a['ecran']}) : la carte n'a pas de chemin complet depuis "
                  "l'ouverture ; passe la connexion avec les données du profil (saisie par {{var:CLE}}), puis "
                  f"goto_screen(\"{a['ecran']}\").")
    else:
        depart = f"Rejoins le point de départ « {p.get('point_depart') or 'écran d’ouverture'} »."
    connues = (a.get("etapes_connues") or {}).get("etapes") or []
    if connues:
        depart += (" Les tests du dépôt y arrivent déjà par ces étapes (reproduis-les à l'écran, dans cet ordre ; ce seront "
                   "aussi les étapes « Étant donné » du scénario) : " + " → ".join(connues) + ".")
    attendu = p.get("resultat_attendu") or ""
    arret = (f"CONDITION D'ARRÊT : « {attendu} ». Dès que l'écran le montre, vérifie-le (discovery_verifier sur le texte ou "
             "l'élément qui le prouve) puis arrête de naviguer. Si tu ne peux pas l'atteindre, arrête-toi et dis pourquoi "
             "(écran, message) au lieu d'explorer ailleurs." if attendu else
             "Aucun résultat attendu n'est écrit : arrête-toi à la fin de l'objectif et dis ce que tu as observé.")
    plat = f", plateforme {p['plateforme']}" if p.get("plateforme") else ""
    plat += _ouverture_application(p.get("plateforme") or "")
    return (f"Déroule le parcours utilisateur « {p['nom']} » ({pid}). Commence par discovery_parcours_cadre(\"{pid}\") : "
            "objectif, point de départ, résultat attendu, exigences avec leurs critères d'acceptation, profil de données et "
            f"variables prêtes. Ouvre la session (start_session{plat}) puis discovery_demarrer(parcours=\"{pid}\") (le mode de "
            f"la session vient du parcours). {CONSIGNE_PILOTE[pl]} {depart} Puis avance écran par écran vers le résultat "
            "attendu, sans t'écarter du parcours ; saisis par référence {{var:CLE}} ; propose ce que tu comprends "
            "(discovery_proposer) ; dis pour chaque écran traversé si les exigences du parcours le concernent "
            f"(discovery_correlations_a_juger puis discovery_juger_correlations). {arret} {_consigne_sensibles(p)} puis "
            "discovery_terminer.")


TITRE_DEROULE = "Dérouler le parcours · {nom}"


def dernier_deroule(pid: str) -> dict | None:
    """Dernière demande de déroulé de ce parcours confiée à l'agent : {id, statut, fini, resultat} (compte rendu), pour y
    répondre et rejouer la Discovery depuis la fiche du parcours. None : jamais confié à l'agent."""
    try:
        from atelier.integrations import boite_cursor

        titre = TITRE_DEROULE.format(nom=_lire(pid).get("nom") or "")
        ds = [d for d in boite_cursor._lire() if str(d.get("titre") or "") == titre]
    except Exception:  # noqa: BLE001 — boîte illisible : rien à montrer
        return None
    if not ds:
        return None
    d = ds[-1]
    return {"id": d.get("id", ""), "statut": d.get("statut", ""), "cree": d.get("cree", ""), "fini": d.get("fini", ""),
            "resultat": str(d.get("resultat") or "")[:12000], "retour": d.get("retour_automaticien", "")}


def _consigne_retour(pid: str, retour: str) -> str:
    """Réponse de l'automaticien au compte rendu du déroulé précédent : jointe à la nouvelle demande, avec ce compte rendu."""
    prec = dernier_deroule(pid) or {}
    cr = (prec.get("resultat") or "").strip()
    # la réponse passe AVANT le compte rendu : une demande trop longue est coupée par la fin, jamais par la réponse
    return (f" REJEU après le déroulé précédent ({prec.get('id') or '—'}).\n"
            f"RÉPONSE DE L'AUTOMATICIEN AU COMPTE RENDU CI-DESSOUS (prioritaire sur tes déductions précédentes, applique-la) :\n<<<\n{retour}\n>>>\n"
            "Ne refais pas ce qui est déjà acquis sans raison ; reprends là où la réponse t'oriente.\n"
            f"Compte rendu du déroulé précédent :\n<<<\n{cr[:2500] or '(aucun)'}\n>>>")


def confier_deroule(pid: str, appareil: str = "", pilote_force: str = "", retour: str = "") -> dict:
    """L'IA navigue (ia_confirme / ia) : la demande de déroulé part à l'agent choisi (Claude Code ou Cursor), suivie dans
    Activité IA. QAFlow ne prend pas le téléphone : l'agent ouvre lui-même la session (un seul pilote à la fois).
    retour : réponse de l'automaticien au compte rendu du déroulé précédent (rejouer la Discovery en en tenant compte)."""
    from atelier.integrations import boite_cursor

    retour = str(retour or "").strip()[:3000]
    p = _lire(pid)
    if pilote_force:  # « IA en parallèle » : ce déroulé seulement, la fiche du parcours ne change pas
        if pilote_force not in ("ia", "ia_confirme") or not appareil:
            raise ValueError("IA en parallèle : pilote « ia » ou « ia_confirme », sur un appareil désigné.")
        p = {**p, "pilote": pilote_force}
    if pilote(p) == "moi":
        raise ValueError("Ce parcours se déroule en « Je navigue » : démarrer la session depuis QAFlow.")
    ctl = _controles(p, _exigences(p), _donnees(p))
    if not ctl["pret"]:
        raise ValueError("Parcours pas prêt : " + " ".join(ctl["bloquants"]))
    texte = demande_cursor(p) + (f" Appareil à utiliser : {appareil} (start_session avec ce udid)." if appareil else "")
    if retour:
        texte += _consigne_retour(pid, retour)
    attendus = ["discovery_parcours_cadre", "start_session", "discovery_demarrer", "goto_screen", "discovery_verifier",
                "discovery_terminer"]
    d = boite_cursor.deposer(TITRE_DEROULE.format(nom=p["nom"]), texte, attendus, ecran=f"#session/{pid}")
    if retour:
        try:  # la réponse reste lisible sur la fiche, à côté du compte rendu qu'elle suit
            boite_cursor._modifier(d["id"], retour_automaticien=retour)
        except Exception:  # noqa: BLE001
            pass
    with _verrou:
        q = _lire(pid)
        _journal(q, "déroulé rejoué avec ta réponse au compte rendu" if retour else "déroulé confié à l'IA",
                 detail=f"{PILOTES[pilote(q)]} · demande {d['id']}" + (f" · « {retour[:200]} »" if retour else ""))
        q["modifie"] = _maintenant()
        _ecrire(q)
    return {"demande": d["id"], "agent": boite_cursor.nom_agent(), "mode": d.get("mode", ""), "pilote": pilote(p),
            "consigne": texte}


def _consigne_sensibles(p: dict) -> str:
    """Sur un environnement où l'application permet à l'agent les actions sensibles (recette), il les fait ; sinon il
    les laisse à l'automaticien."""
    try:
        from atelier.discovery import classement

        permis = classement.regles().get("agent_sensible") or {}
        env = (p.get("environnement") or "").strip().lower()
        # « sans restriction » (recette) : tout est permis, l'agent compris
        if (env and env in permis) or (not env and permis) or (env and classement.sans_restriction(env)):
            return "Les actions sensibles (virement, paiement, données personnelles) sont permises sur cet environnement : fais-les si le parcours les demande,"
    except Exception:  # noqa: BLE001 — règles illisibles : prudence
        pass
    return "Laisse-moi les actions sensibles,"


def cadre_agent(pid: str = "") -> dict:
    """Lecture seule, pour l'agent : sans identifiant, les parcours préparés ; sinon le cadrage complet du parcours.
    Aucune valeur de donnée n'est renvoyée (les saisies passent par les références {{var:CLE}})."""
    if not pid:
        return {"parcours": [{k: x[k] for k in ("id", "nom", "statut", "exigences", "profil_donnees", "plateforme", "environnement")}
                             for x in lister()]}
    v = obtenir(pid)
    return {"id": v["id"], "nom": v["nom"], "statut": v["statut"], "objectif": v["objectif"], "point_depart": v["point_depart"],
            "point_depart_ecran": v["point_depart_ecran"], "acces_depart": v["acces_depart"],
            "resultat_attendu": v["resultat_attendu"], "condition_arret": v["resultat_attendu"],
            "pilote": v["pilote"], "qui_navigue": PILOTES[v["pilote"]], "mode_session": MODE_PILOTE[v["pilote"]],
            "plateforme": v["plateforme"], "environnement": v["environnement"],
            "exigences": [{k: x.get(k) for k in ("cle", "type", "resume", "description", "criteres")} for x in v["exigences"] if not x["absente"]],
            "donnees": v["donnees"], "ecrans_deja_traverses": [e["nom"] for e in v["ecrans"]],
            # ce que le profil de l'application déclare (écrans attendus, données de référence, règles, technique) :
            # provenance « déclarée », à confirmer par l'observation
            "profil_application": _extrait_profil("discovery", pid),
            # motifs de la liste rouge que l'objectif demande de toucher : à dire AVANT de naviguer, pas en cours de route
            "liste_rouge_sur_le_chemin": liste_rouge_sur_le_chemin(_lire(pid)),
            "actions_autorisees": v["actions_autorisees"],  # autorisées par le cadrage : les faire si le parcours les demande
            "consigne": "Reste dans ce parcours : du point de départ (goto_screen sur point_depart_ecran) au résultat attendu, "
                        "qui est ta condition d'arrêt : vérifie-le (discovery_verifier) puis arrête. " + CONSIGNE_PILOTE[v["pilote"]]
                        + (" Le chemin passe par des actions de la liste rouge (liste_rouge_sur_le_chemin) : pose ta question "
                           "(atelier_question) AVANT de naviguer, sans chercher à les contourner." if liste_rouge_sur_le_chemin(_lire(pid)) else "")
                        + " Les exigences listées sont celles que le parcours réalise ; le lien écran ↔ exigence reste une "
                        "proposition que l'automaticien confirme."}
