"""Profil applicatif : la connaissance déclarée d'une application, versée avant ou pendant sa Discovery
(cahier docs/APPLICATION_KNOWLEDGE_EVIDENCE.md, incrément 1).

Le profil est une clé de la fiche application (`app.yaml` › `profil`), jamais un dépôt à part. Il porte :
  ecrans     écrans attendus : nom métier, URL ou chemin (web) / activité (mobile), repère (texte ou identifiant
             toujours visible sur l'écran : ce qui reconnaît un écran mobile sans adresse), titre, module ;
  donnees    données de référence : ce que l'agent saisit par défaut (rien n'est bloqué) ; un secret reste au coffre ;
  regles     règles métier, messages attendus : {texte, cible} — la cible est un écran ou un module du profil (vide :
             toute l'application) ; dans le formulaire, « Panier : l'e-mail est obligatoire » rattache la règle au Panier ;
  technique  particularités techniques (texte) : application monopage, iframes, conventions de locators…

Tout ce qui vient du profil a la provenance « déclarée ». Il nourrit les référentiels existants (nom des écrans
observés, valeurs du référentiel Discovery, contexte de l'agent) et se confronte à l'observation : confirmé, attendu
non vu, nouveau, contredit. Une observation contradictoire n'écrase jamais la déclaration.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

SECTIONS = ("ecrans", "donnees", "regles", "technique")
MAX = {"ecrans": 200, "donnees": 200, "regles": 300}


def _norm(t: str) -> str:
    return " ".join(str(t or "").split()).casefold()


def _chemin(url_ou_contexte: str) -> str:
    """« https://site/cart », « site/cart », « /cart » -> « /cart » (sans barre finale) ; vide si rien."""
    v = str(url_ou_contexte or "").strip()
    if not v:
        return ""
    if "://" in v:
        p = urlparse(v).path or "/"
    elif v.startswith("/"):
        p = v
    else:
        p = "/" + v.split("/", 1)[1] if "/" in v else "/"
    p = p.split("#", 1)[0].split("?", 1)[0]
    return p.rstrip("/") or "/"


def cibles(ecrans: list[dict]) -> dict:
    """Noms qu'une règle peut viser : écrans et modules du profil (clé normalisée -> nom tel que déclaré)."""
    out = {}
    for e in ecrans or []:
        for v in (e.get("nom"), e.get("module")):
            if v and _norm(v) not in out:
                out[_norm(v)] = v
    return out


TYPES = ("règle", "comportement", "message", "donnée", "technique")
STATUTS = ("attendu", "observé", "supposé")  # « prouvé » se CALCULE (scénario fiabilisé), il ne se déclare pas
_SANS_ACCENT = {"regle": "règle", "regles": "règle", "rule": "règle", "donnee": "donnée", "observe": "observé", "suppose": "supposé",
                "hypothese": "supposé", "hypothèse": "supposé", "a confirmer": "supposé", "à confirmer": "supposé",
                "prouve": "observé", "prouvé": "observé", "regle metier": "règle", "règle métier": "règle"}


def id_regle(texte: str) -> str:
    import hashlib

    return "R-" + hashlib.sha1(" ".join(str(texte).split()).casefold().encode("utf-8")).hexdigest()[:10]


def _valeur(v, permis: tuple, defaut: str) -> str:
    n = _norm(v)
    n = _SANS_ACCENT.get(n, n)
    return n if n in permis else defaut


def _regle(x, connus: dict, ecrans: dict | None = None) -> dict | None:
    """Une règle, un fait : {id, texte (d'origine, jamais réécrit), module, ecran (facultatif : une règle transversale
    reste au module), type, statut (attendu / observé / supposé), source, element, cible}. Une chaîne « Cible : texte »
    est rattachée quand la cible est un écran ou un module connu ; un « : » ordinaire n'est pas une cible. « cible »
    (écran, sinon module) reste lu par le graphe, le MBT et le contexte de l'agent."""
    ecrans = ecrans or {}
    champs: dict = {}
    if isinstance(x, dict):
        texte, cible = str(x.get("texte") or "").strip(), str(x.get("cible") or "").strip()
        champs = x
    else:
        texte, cible = str(x or "").strip(), ""
        tete, sep, reste = texte.partition(":")
        if sep and reste.strip() and _norm(tete) in connus:
            cible, texte = connus[_norm(tete)], reste.strip()
    if not texte:
        return None
    sur = re.match(r"\s*sur\s+«\s*([^»]+?)\s*»\s*,\s*(.+)", texte, re.I)
    if sur:
        cible, texte = sur.group(1), sur.group(2)
    if cible and _norm(cible) in connus:
        cible = connus[_norm(cible)]
    module, ecran = str(champs.get("module") or "").strip(), str(champs.get("ecran") or "").strip()
    if not module and not ecran and cible:  # ancien format : la cible est un écran (son module suit) ou un module
        e = ecrans.get(_norm(cible))
        if e:
            ecran, module = e["nom"], e.get("module") or ""
        elif _norm(cible) in {_norm(m.get("module")) for m in ecrans.values() if m.get("module")}:
            module = cible
        else:
            ecran = cible  # écran du modèle (« Panier avec produit ») absent du profil : gardé tel quel, jamais inventé
    elif ecran and not module and _norm(ecran) in ecrans:
        module = ecrans[_norm(ecran)].get("module") or ""
    reponse = texte.casefold().startswith("non :") or " on arrive sur " in f" {texte.casefold()} "
    return {"id": str(champs.get("id") or id_regle(texte)), "texte": texte[:1000], "module": module[:80], "ecran": ecran[:80],
            "type": _valeur(champs.get("type"), TYPES, "comportement" if reponse else "règle"),
            "statut": _valeur(champs.get("statut"), STATUTS, "attendu"),
            "source": str(champs.get("source") or "").strip()[:80] or "profil",
            "element": str(champs.get("element") or champs.get("repere") or "").strip()[:160],
            "cible": (ecran or module)[:80]}


def ligne_regle(r: dict) -> str:
    """Règle telle qu'on l'écrit dans le formulaire (et telle qu'on la donne à lire à l'agent)."""
    return f"{r['cible']} : {r['texte']}" if r.get("cible") else r["texte"]


def _ecrans_par_nom(ecrans: list) -> dict:
    return {_norm(e.get("nom")): e for e in ecrans or [] if e.get("nom")}


def lire(app: str | None = None) -> dict:
    """Profil de l'application (active par défaut), normalisé : toutes les sections présentes. Les règles de l'ancien
    format ({texte, cible} ou texte seul) sont reprises sans perte au format étendu."""
    from atelier.discovery import carte

    p = dict((carte.config_app(app) or {}).get("profil") or {})
    ecrans = list(p.get("ecrans") or [])
    connus, par_nom = cibles(ecrans), _ecrans_par_nom(ecrans)
    return {"ecrans": ecrans, "donnees": list(p.get("donnees") or []),
            "regles": [r for r in (_regle(x, connus, par_nom) for x in p.get("regles") or []) if r], "technique": str(p.get("technique") or ""),
            "verifications": {str(k): list(v or []) for k, v in (p.get("verifications") or {}).items()},
            "equivalences": {str(k): str(v) for k, v in (p.get("equivalences") or {}).items()},
            # même clé que le stockage : enregistrer() réécrit le profil depuis lire(), rien ne doit s'y perdre
            "validations_qa": {str(k): dict(v) for k, v in (p.get("validations_qa") or {}).items() if isinstance(v, dict)},
            "maj": p.get("maj", "")}


def valider_regles(regles: list[dict], valider: bool = True, par: str = "", app: str | None = None) -> dict:
    """La QA valide d'un geste une règle qu'elle a vue fonctionner (observée en Discovery), sans attendre un run : la
    règle passe « validé » (décision humaine, tracée : qui, quand, sur quel énoncé). Ce n'est PAS « prouvé » (qui reste
    calculé par un test fiabilisé). Un énoncé modifié depuis la validation est « à revalider ».
    regles : [{"id", "texte"}] (le texte actuel, gardé avec la validation)."""
    from datetime import datetime

    from atelier.discovery import carte

    app = app or carte.app_courante()
    if not app:
        raise ValueError("Aucune application : la déclarer d'abord.")
    brut = dict((carte.config_app(app) or {}).get("profil") or {})
    vals = dict(brut.get("validations_qa") or {})
    maintenant = datetime.now().astimezone().isoformat(timespec="seconds")
    faits = []
    for r in regles or []:
        rid = str((r or {}).get("id") or "").strip()
        if not rid:
            continue
        if valider:
            vals[rid] = {"par": par or "automaticien", "date": maintenant, "texte": str(r.get("texte") or "")[:2000]}
        else:
            vals.pop(rid, None)
        faits.append(rid)
    if not faits:
        raise ValueError("Aucune règle choisie.")
    brut["validations_qa"] = vals
    brut["maj"] = maintenant
    carte.maj_app(app, profil=brut)
    return {"valider": valider, "regles": faits}


def _propre(champs: dict, ecrans_actuels: list | None = None) -> dict:
    """Contrôle du profil fourni par le formulaire ou par un fichier : une valeur refusée dit pourquoi."""
    out = {}
    if "ecrans" in champs:
        ecrans = []
        for x in champs["ecrans"] or []:
            nom = str((x or {}).get("nom") or "").strip()
            if not nom:
                continue
            ecrans.append({"nom": nom[:80], "url": str(x.get("url") or "").strip()[:300], "activite": str(x.get("activite") or "").strip()[:200],
                           "repere": str(x.get("repere") or "").strip()[:160],
                           "titre": str(x.get("titre") or "").strip()[:160], "module": str(x.get("module") or "").strip()[:80],
                           "description": str(x.get("description") or "").strip()[:500]})
        out["ecrans"] = ecrans[:MAX["ecrans"]]
    if "donnees" in champs:
        donnees = []
        for x in champs["donnees"] or []:
            cle = re.sub(r"[^A-Z0-9_]", "_", str((x or {}).get("cle") or "").strip().upper()).strip("_")
            if not cle:
                continue
            secret = bool(x.get("secret"))
            donnees.append({"cle": cle[:60], "valeur": "" if secret else str(x.get("valeur") if x.get("valeur") is not None else "")[:300],
                            "description": str(x.get("description") or "").strip()[:200], "secret": secret})
        out["donnees"] = donnees[:MAX["donnees"]]
    if "regles" in champs:
        r = champs["regles"]
        lignes = r.splitlines() if isinstance(r, str) else list(r or [])
        ecrans = out["ecrans"] if "ecrans" in out else ecrans_actuels or []
        connus, par_nom = cibles(ecrans), _ecrans_par_nom(ecrans)
        vus, regles = set(), []
        for x in (_regle(v, connus, par_nom) for v in lignes):
            if x and x["id"] not in vus:  # une même règle (même texte) n'est gardée qu'une fois
                vus.add(x["id"])
                regles.append({k: v for k, v in x.items() if k != "cible"})
        out["regles"] = regles[:MAX["regles"]]
    if "technique" in champs:
        out["technique"] = str(champs["technique"] or "").strip()[:4000]
    return out


def enregistrer(champs: dict, app: str | None = None) -> dict:
    """Met à jour les sections fournies du profil, puis verse les données de référence dans le référentiel Discovery."""
    from datetime import datetime

    from atelier.discovery import carte

    app = app or carte.app_courante()
    if not app:
        raise ValueError("Aucune application : la déclarer d'abord.")
    p = {k: v for k, v in lire(app).items() if k != "maj"}
    p.update(_propre(champs, p["ecrans"]))
    p["maj"] = datetime.now().astimezone().isoformat(timespec="seconds")
    carte.maj_app(app, profil=p)
    if "donnees" in champs:
        appliquer_donnees(app)
    return lire(app)


def _verification(regle_id: str, x: dict, cles_bdd: set | None = None) -> dict | None:
    """Une vérification élémentaire d'une règle : {id, texte, statut, preuve, scenarios, ecart}. « observé » exige une
    preuve citée (écran, transition, message vu) : sans elle, la vérification reste « supposé ». Un scénario inconnu est
    ignoré (jamais inventé)."""
    import hashlib

    texte = " ".join(str((x or {}).get("texte") or "").split())[:300]
    if not texte:
        return None
    preuve = " ".join(str(x.get("preuve") or "").split())[:300]
    statut = _valeur(x.get("statut"), STATUTS, "supposé")
    if statut == "observé" and not preuve:
        statut = "supposé"
    scen = [str(c) for c in x.get("scenarios") or [] if str(c).strip()]
    prop = [str(c) for c in x.get("proposes") or [] if str(c).strip()]
    if cles_bdd is not None:
        scen, prop = [c for c in scen if c in cles_bdd], [c for c in prop if c in cles_bdd]
    scen = list(dict.fromkeys(scen))[:20]
    return {"id": str(x.get("id") or "V-" + hashlib.sha1(f"{regle_id}|{texte.casefold()}".encode("utf-8")).hexdigest()[:10]),
            "texte": texte, "statut": statut, "preuve": preuve,
            "scenarios": scen,                                                         # liens CONFIRMÉS par le QA : comptent pour la preuve
            "proposes": [c for c in dict.fromkeys(prop) if c not in scen][:20],        # liens proposés par l'agent : à confirmer
            "ecartes": [str(c) for c in dict.fromkeys(x.get("ecartes") or []) if str(c).strip()][:40],  # liens refusés par le QA
            "ecart": " ".join(str(x.get("ecart") or "").split())[:300], "source": str(x.get("source") or "")[:60],
            "donnees": [re.sub(r"[^A-Z0-9_]", "", str(d).upper())[:60] for d in x.get("donnees") or [] if str(d).strip()][:10]}


def deposer_verifications(regle_id: str, verifications: list, source: str = "", app: str | None = None, par_agent: bool = False) -> list[dict]:
    """Vérifications d'une règle (découpe proposée par l'agent MBT, ou saisie) : rangées UNE fois, sous la règle, dans le
    profil — jamais dans chaque modèle MBT. Fusion par identifiant : les scénarios déjà liés sont gardés, un statut
    « observé » n'est pas rabaissé par une nouvelle proposition « supposé ». par_agent : les scénarios cités par l'agent
    sont des liens PROPOSÉS (le QA les confirme) — ils ne comptent jamais pour la preuve d'eux-mêmes."""
    from atelier.generation import bdd

    try:
        cles = {b["cle"] for b in bdd.lister()}
    except Exception:  # noqa: BLE001
        cles = None
    p = lire(app)
    actuelles = {v["id"]: v for v in p["verifications"].get(regle_id, [])}
    nouvelles: set = set()
    for x in verifications or []:
        x = {**(x or {}), "source": (x or {}).get("source") or source}
        if par_agent:
            x = {**x, "proposes": list(x.get("scenarios") or []) + list(x.get("proposes") or []), "scenarios": []}
        v = _verification(regle_id, x, cles)
        if not v:
            continue
        ancien = actuelles.get(v["id"])
        if ancien:
            v["scenarios"] = list(dict.fromkeys((ancien.get("scenarios") or []) + v["scenarios"]))
            v["ecartes"] = list(dict.fromkeys((ancien.get("ecartes") or []) + (v.get("ecartes") or [])))
            v["proposes"] = [c for c in dict.fromkeys((ancien.get("proposes") or []) + v["proposes"])
                             if c not in v["scenarios"] and c not in v["ecartes"]]
            if ancien.get("statut") == "observé" and v["statut"] == "supposé":
                v.update(statut="observé", preuve=ancien.get("preuve", ""))
        actuelles[v["id"]] = v
        nouvelles.add(v["id"])
    if par_agent and nouvelles:
        # la nouvelle découpe de l'agent remplace sa découpe précédente ; restent ce qui a été observé (avec preuve)
        # et ce que le QA a lié à un scénario
        actuelles = {k: v for k, v in actuelles.items() if k in nouvelles or not str(v.get("source") or "").startswith("agent")
                     or v.get("statut") == "observé" or v.get("scenarios")}
    p["verifications"][regle_id] = list(actuelles.values())[:30]
    _ecrire_verifications(p["verifications"], app)
    return p["verifications"][regle_id]


def enregistrer_regle(champs: dict, app: str | None = None) -> dict:
    """Ajoute ou modifie UNE règle (par son identifiant ; nouveau texte = nouvelle règle, l'ancienne est remplacée si son
    identifiant est donné). Le texte d'origine n'est jamais réécrit par l'atelier."""
    p = lire(app)
    ancien = str((champs or {}).get("id") or "")
    regles = [r for r in p["regles"] if r["id"] != ancien] if ancien else list(p["regles"])
    nouvelle = _regle({k: v for k, v in (champs or {}).items() if k != "id"}, cibles(p["ecrans"]), _ecrans_par_nom(p["ecrans"]))
    if not nouvelle:
        raise ValueError("Énoncé vide : la règle telle qu'elle est écrite est attendue.")
    if ancien and ancien in p["verifications"] and nouvelle["id"] != ancien:  # ses vérifications suivent la règle modifiée
        p["verifications"][nouvelle["id"]] = p["verifications"].pop(ancien)
        _ecrire_verifications(p["verifications"], app)
    if ancien and ancien in p["validations_qa"] and nouvelle["id"] != ancien:  # sa validation aussi : elle sera « à revalider »
        from atelier.discovery import carte

        a = app or carte.app_courante()
        brut = dict((carte.config_app(a) or {}).get("profil") or {})
        vals = dict(brut.get("validations_qa") or {})
        vals[nouvelle["id"]] = vals.pop(ancien, p["validations_qa"][ancien])
        brut["validations_qa"] = vals
        carte.maj_app(a, profil=brut)
    regles = [r for r in regles if r["id"] != nouvelle["id"]] + [nouvelle]
    return next(r for r in enregistrer({"regles": regles}, app)["regles"] if r["id"] == nouvelle["id"])


def supprimer_regle(rid: str, app: str | None = None) -> dict:
    """Retire une règle du profil (et ses vérifications). Les règles du graphe (US, Discovery) ne se suppriment pas ici."""
    p = lire(app)
    if not any(r["id"] == rid for r in p["regles"]):
        raise KeyError(f"Règle du profil inconnue : {rid}")
    if p["verifications"].pop(rid, None) is not None:
        _ecrire_verifications(p["verifications"], app)
    return enregistrer({"regles": [r for r in p["regles"] if r["id"] != rid]}, app)


COLONNES = {"module": "module", "écran": "ecran", "ecran": "ecran", "type": "type", "énoncé": "texte", "enonce": "texte", "règle": "texte",
            "regle": "texte", "texte": "texte", "élément ou repère": "element", "repère / adresse": "element", "repère": "element",
            "élément": "element", "element": "element", "source": "source", "statut": "statut"}


def _lignes_tableau(nom: str, contenu: bytes) -> list[list[str]]:
    """Lignes d'un tableau .csv (séparateur « ; », « , » ou tabulation) ou .xlsx (première feuille, bibliothèque
    standard : zip + XML)."""
    import csv
    import io
    import zipfile
    import xml.etree.ElementTree as ET

    if nom.lower().endswith(".xlsx"):
        ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        with zipfile.ZipFile(io.BytesIO(contenu)) as z:
            partages = []
            if "xl/sharedStrings.xml" in z.namelist():
                for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
                    partages.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
            feuille = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))[0]
            lignes = []
            for row in ET.fromstring(z.read(feuille)).iter("{%s}row" % ns["m"]):
                cellules: dict[int, str] = {}
                for c in row.findall("m:c", ns):
                    lettres = re.sub(r"\d", "", c.get("r", ""))
                    # position par la lettre de colonne : une cellule vide n'est pas écrite par Excel, les suivantes
                    # ne doivent pas se décaler (règle sans écran : son type serait lu comme l'écran)
                    col = (sum((ord(ch) - 64) * 26 ** i for i, ch in enumerate(reversed(lettres.upper()))) - 1) if lettres else len(cellules)
                    v = c.find("m:v", ns)
                    texte = "".join(t.text or "" for t in c.iter("{%s}t" % ns["m"])) if c.get("t") == "inlineStr" else (v.text if v is not None else "")
                    if c.get("t") == "s" and texte:
                        texte = partages[int(texte)]
                    cellules[col] = texte or ""
                lignes.append([cellules.get(i, "") for i in range(max(cellules) + 1)] if cellules else [])
            return lignes
    texte = contenu.decode("utf-8-sig", errors="replace")
    sep = max((";", ",", "\t"), key=lambda s: texte.splitlines()[0].count(s) if texte else 0)
    return [l for l in csv.reader(io.StringIO(texte), delimiter=sep)]


def importer_tableau(nom: str, contenu: bytes, app: str | None = None) -> dict:
    """Règles existantes d'un tableau (Module | Écran | Type | Énoncé | Élément ou repère | Source [| Statut]) : ajoutées
    au profil sans perte (texte d'origine gardé, doublons ignorés), au statut « attendu » par défaut. Aucun écran
    inventé : un écran inconnu reste tel qu'il est écrit."""
    lignes = [l for l in _lignes_tableau(nom, contenu) if any(str(c).strip() for c in l)]
    if not lignes:
        raise ValueError("Tableau vide.")
    entete = [COLONNES.get(_norm(c), "") for c in lignes[0]]
    if "texte" not in entete:
        raise ValueError("Colonne « Énoncé » introuvable : Module | Écran | Type | Énoncé | Élément ou repère | Source.")
    p = lire(app)
    ids = {r["id"] for r in p["regles"]}
    ajout, ignores = [], 0
    for l in lignes[1:]:
        x = {k: str(l[i]).strip() for i, k in enumerate(entete) if k and i < len(l)}
        r = _regle({**x, "source": x.get("source") or f"import {nom}"}, cibles(p["ecrans"]), _ecrans_par_nom(p["ecrans"]))
        if not r or r["id"] in ids:
            ignores += 1
            continue
        ids.add(r["id"])
        ajout.append(r)
    enregistrer({"regles": p["regles"] + ajout}, app)
    proches = regles_proches(ajout, p["regles"])
    return {"ajoutees": len(ajout), "ignorees": ignores, **({"proches": proches} if proches else {})}


SEUIL_PROCHE = 0.85


def regles_proches(nouvelles: list[dict], existantes: list[dict], seuil: float = SEUIL_PROCHE) -> list[dict]:
    """Règles ajoutées dont l'énoncé est presque celui d'une règle existante (texte retouché dans un fichier : c'est une
    NOUVELLE règle, l'ancienne reste) : signalées pour que l'automaticien garde l'une ou l'autre, rien n'est fusionné."""
    from difflib import SequenceMatcher

    out = []
    for n in nouvelles:
        a = _norm(n["texte"])
        meilleure = max(((SequenceMatcher(None, a, _norm(e["texte"])).ratio(), e) for e in existantes if e["id"] != n["id"]),
                        key=lambda x: x[0], default=(0, None))
        if meilleure[1] is not None and meilleure[0] >= seuil:
            out.append({"nouvelle": n["texte"], "existante": meilleure[1]["texte"], "ressemblance": round(meilleure[0], 2)})
    return out


def observer_verification(regle_id: str, verification_id: str, statut: str = "observé", preuve: str = "", ecart: str = "",
                          source: str = "", app: str | None = None) -> dict:
    """Constat d'une session (déroulé, exploration) déposé sur UNE vérification existante : son statut, sa preuve (ce qui
    a été vu, message exact, session), son écart éventuel. Ne touche pas à la découpe ; « observé » exige une preuve ;
    un « observé » n'est jamais rabaissé ; les scénarios liés restent."""
    p = lire(app)
    v = next((x for x in p["verifications"].get(regle_id, []) if x["id"] == verification_id), None)
    if not v:
        raise KeyError(f"Vérification inconnue : {verification_id}")
    preuve = " ".join(str(preuve or "").split())[:300]
    statut = _valeur(statut, STATUTS, "supposé")
    if statut == "observé" and not preuve:
        statut = "supposé"
    if not (v.get("statut") == "observé" and statut == "supposé"):
        v["statut"] = statut
        if preuve:
            v["preuve"] = preuve
    if ecart:
        v["ecart"] = " ".join(str(ecart).split())[:300]
    if source:
        v["source_constat"] = str(source)[:60]
    _ecrire_verifications(p["verifications"], app)
    return v


def lier_scenario(regle_id: str, verification_id: str, cle: str, lier: bool = True, app: str | None = None) -> dict:
    """Le QA confirme (ou retire) le lien entre une vérification et un scénario BDD existant."""
    p = lire(app)
    v = next((x for x in p["verifications"].get(regle_id, []) if x["id"] == verification_id), None)
    if not v:
        raise KeyError(f"Vérification inconnue : {verification_id}")
    l = [c for c in v.get("scenarios") or [] if c != cle]
    v["scenarios"] = l + ([cle] if lier else [])
    v["proposes"] = [c for c in v.get("proposes") or [] if c != cle]  # confirmé ou écarté : n'est plus une proposition
    v["ecartes"] = [c for c in v.get("ecartes") or [] if c != cle] + ([] if lier else [cle])  # écarté : jamais reproposé
    _ecrire_verifications(p["verifications"], app)
    return v


def proposer_liens(liens: list[dict], app: str | None = None) -> dict:
    """Liens scénario ↔ vérification PROPOSÉS par l'atelier (generation/liens_verifications.py) : à confirmer par le QA,
    ils ne comptent jamais pour la preuve. Un lien déjà confirmé ou écarté par le QA n'est pas reproposé."""
    p = lire(app)
    bilan = {"proposes": 0, "deja": 0, "ecartes": 0}
    for x in liens or []:
        v = next((y for y in p["verifications"].get(x.get("regle"), []) if y["id"] == x.get("verification")), None)
        cle = str(x.get("scenario") or "")
        if not v or not cle:
            continue
        if cle in (v.get("ecartes") or []):
            bilan["ecartes"] += 1
        elif cle in (v.get("scenarios") or []) or cle in (v.get("proposes") or []):
            bilan["deja"] += 1
        else:
            v["proposes"] = (v.get("proposes") or []) + [cle]
            bilan["proposes"] += 1
    if bilan["proposes"]:
        _ecrire_verifications(p["verifications"], app)
    return bilan


def _ecrire_verifications(verifs: dict, app: str | None = None):
    from datetime import datetime

    from atelier.discovery import carte

    app = app or carte.app_courante()
    if not app:
        raise ValueError("Aucune application : la déclarer d'abord.")
    brut = dict((carte.config_app(app) or {}).get("profil") or {})
    brut["verifications"] = {k: v for k, v in verifs.items() if v}
    brut["maj"] = datetime.now().astimezone().isoformat(timespec="seconds")
    carte.maj_app(app, profil=brut)


MODELES = {  # gabarits à remplir hors de l'atelier, puis à importer (Connaissance de l'application)
    "profil": ("profil_application.yaml", "application/x-yaml"),
    "regles": ("regles_parcours.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "regles-csv": ("regles_parcours.csv", "text/csv"),
}


def modele(genre: str, actuel: bool = False, app: str | None = None) -> tuple[str, bytes, str]:
    """(nom du fichier, contenu, type) d'un gabarit : profil YAML (un par application), tableau des règles d'un parcours
    (Excel avec un onglet Guide, ou CSV). actuel=True (profil) : le profil de l'application, sous le guide du gabarit,
    à compléter ; sans la section des règles, qui l'écraserait à l'import (elles se gèrent dans leur tableau)."""
    from pathlib import Path

    if genre == "classeur":  # tout dans un classeur Excel (Écrans, Données, Parcours, Règles) : le plus simple hors atelier
        from atelier.discovery import carte, classeur

        nom_app = (carte.config_app(app) or {}).get("nom") or "application" if actuel else ""
        suffixe = re.sub(r"[^a-z0-9]+", "_", nom_app.lower()).strip("_") if actuel else "modele"
        return (f"connaissance_{suffixe or 'application'}.xlsx", classeur.exporter(actuel, app),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if genre not in MODELES:
        raise KeyError(f"Modèle inconnu : {genre} (classeur, profil, regles, regles-csv).")
    nom, type_ = MODELES[genre]
    brut = (Path(__file__).resolve().parent / "modeles" / nom).read_bytes()
    if not (actuel and genre == "profil"):
        return nom, brut, type_
    import yaml

    from atelier.discovery import carte

    texte = brut.decode("utf-8")
    lignes = texte.splitlines()
    # le guide : tout l'en-tête commenté, jusqu'à la DERNIÈRE ligne « # ==== » avant le premier contenu
    premier = next((i for i, l in enumerate(lignes) if l.strip() and not l.lstrip().startswith("#")), len(lignes))
    fin = [i for i, l in enumerate(lignes[:premier]) if l.startswith("# ====")]
    guide = "\n".join(lignes[: fin[-1] + 1]) if fin else ""
    p = lire(app)
    from atelier.discovery import parcours_utilisateur as pu

    parcours = []
    for r in pu.lister():  # cadrage des parcours actifs : à compléter, l'import ne fait que créer ou compléter
        brut = pu._lire(r["id"])
        x = {"nom": brut.get("nom", ""), **{c: brut.get(c) for c in CHAMPS_PARCOURS if brut.get(c)}}
        if brut.get("pilote"):
            x["pilote"] = pu.pilote(brut)
        if brut.get("exigences"):
            x["exigences"] = list(brut["exigences"])
        parcours.append(x)
    sections = {"ecrans": [{k: v for k, v in e.items() if v} for e in p["ecrans"]],
                "donnees": [{k: v for k, v in d.items() if v not in ("", None) and not (k == "secret" and v is False)} for d in p["donnees"]],
                "technique": p["technique"], "parcours": parcours}
    corps = yaml.safe_dump({k: v for k, v in sections.items() if v}, allow_unicode=True, sort_keys=False, width=120)
    nom_app = (carte.config_app(app) or {}).get("nom") or "application"
    entete = (f"\n# PROFIL ACTUEL de « {nom_app} » : complète-le puis réimporte-le.\n"
              "# Les règles n'y sont pas : elles se gèrent dans l'onglet « 2 · Règles » (tableau Excel), et une section "
              "« regles: » ajoutée ici remplacerait toutes celles de l'atelier.\n\n")
    return f"profil_{re.sub(r'[^a-z0-9]+', '_', nom_app.lower()).strip('_') or 'application'}.yaml", (guide + entete + corps).encode("utf-8"), type_


def importer(texte: str, app: str | None = None) -> dict:
    """Profil fourni en YAML (ou JSON) : les sections reconnues remplacent celles du profil ; les autres restent."""
    from atelier.domain.yaml_rapide import charger as charger_yaml

    try:
        d = charger_yaml(texte or "") or {}
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"Fichier illisible : {e}") from None
    if isinstance(d, dict) and isinstance(d.get("profil"), dict):
        d = {**d["profil"], **({"parcours": d["parcours"]} if "parcours" in d else {})}
    if not isinstance(d, dict) or not any(k in d for k in (*SECTIONS, "parcours")):
        raise ValueError("Aucune section reconnue : ecrans, donnees, regles, technique, parcours.")
    r = enregistrer({k: d[k] for k in SECTIONS if k in d}, app) if any(k in d for k in SECTIONS) else lire(app)
    if "parcours" in d:  # les parcours ne sont pas une section du profil : créés ou complétés, jamais remplacés
        r = {**r, "parcours_importes": importer_parcours(d["parcours"])}
    return r


CHAMPS_PARCOURS = ("objectif", "point_depart", "resultat_attendu", "plateforme", "pilote", "environnement", "profil_donnees")


def importer_parcours(liste) -> dict:
    """Cadrage des parcours venu du fichier, SANS RÉGRESSION : un parcours inconnu (par son nom) est créé ; un parcours
    connu n'est que complété — un champ vide du fichier ne vide rien, une exigence n'est jamais retirée (ajout seulement),
    le nom, les sessions, les écrans validés et le statut ne changent pas ; rien n'est supprimé ni archivé. Un parcours
    identique au fichier n'est pas réécrit. Une erreur sur un parcours (exigence inconnue…) n'arrête pas les autres."""
    from atelier.discovery import parcours_utilisateur as pu

    if not isinstance(liste, list):
        raise ValueError("« parcours » doit être une liste (un tiret « - » par parcours).")
    connus = {p["nom"].strip().lower(): p for p in pu.lister()}  # parcours actifs (non archivés) de l'application
    out: dict = {"crees": [], "completes": [], "inchanges": [], "erreurs": []}
    for x in liste:
        nom = str((x or {}).get("nom") or "").strip() if isinstance(x, dict) else ""
        if not nom:
            out["erreurs"].append("Un parcours sans nom est ignoré.")
            continue
        champs = {c: x[c] for c in CHAMPS_PARCOURS if str(x.get(c) or "").strip()}
        exigences = [str(k).strip().upper() for k in (x.get("exigences") or []) if str(k).strip()]
        try:
            p = connus.get(nom.lower())
            if not p:
                p = pu.enregistrer("", {"nom": nom, **champs, **({"exigences": exigences} if exigences else {})})
                connus[nom.lower()] = p
                out["crees"].append(nom)
                continue
            actuel = pu._lire(p["id"])  # le parcours tel qu'enregistré (exigences = liste de clés)
            actuel = {**actuel, "pilote": pu.pilote(actuel)}
            a_changer = {c: v for c, v in champs.items() if str(actuel.get(c) or "") != str(v).strip()}
            deja = [str(k).upper() for k in actuel.get("exigences") or []]
            ajout = [k for k in exigences if k not in deja]
            if ajout:
                a_changer["exigences"] = [*deja, *ajout]  # ajout seulement : rien n'est retiré
            if not a_changer:
                out["inchanges"].append(nom)
                continue
            pu.enregistrer(p["id"], a_changer)
            out["completes"].append(nom)
        except (ValueError, KeyError, PermissionError) as e:
            out["erreurs"].append(f"{nom} : {e}")
    return out


def appliquer_donnees(app: str | None = None) -> list[str]:
    """Données de référence -> référentiel Discovery : variable créée au besoin, valeur par défaut réglée (ce que l'agent
    saisira). Un secret n'a pas de valeur dans le profil : il se règle au coffre, depuis Discovery › Données."""
    from atelier.discovery import donnees

    faites = []
    for x in lire(app)["donnees"]:
        try:
            donnees.variable(x["cle"])
        except Exception:  # noqa: BLE001 — variable inconnue : créée, décrite par le profil
            donnees.enregistrer_variable(x["cle"], {"nom": x.get("description") or x["cle"].replace("_", " ").capitalize(),
                                                    "type": "email" if "@" in str(x.get("valeur") or "") else "texte",
                                                    **({"sensibilite": "secrète"} if x.get("secret") else {})})
        if not x.get("secret") and str(x.get("valeur") or "") != "":
            donnees.definir_valeur(x["cle"], x["valeur"])
            faites.append(x["cle"])
    return faites


def a_le_repere(repere: str, elements) -> bool:
    """L'écran porte-t-il ce repère ? elements : itérable de (clé, libellé, [locators]). Le repère vaut un libellé exact,
    une clé d'élément, ou un identifiant présent dans un locator (« btnCheckout » dans « id=com.app:id/btnCheckout »)."""
    r = _norm(repere)
    if not r:
        return False
    for cle, libelle, locs in elements or []:
        if r in (_norm(libelle), _norm(cle)):
            return True
        if len(r) >= 4 and any(re.search(r"(^|[=/:#\"' .])" + re.escape(r) + r"($|[\"' \]\)])", _norm(l)) for l in locs or []):
            return True
    return False


def _elements_observes(elements) -> list:
    """Éléments d'une observation (liste de dicts) ou d'un écran de la carte (dict clé -> élément) -> (clé, libellé, locators)."""
    if isinstance(elements, dict):
        return [(k, (el or {}).get("libelle", ""), [l for ls in ((el or {}).get("locators") or {}).values() for l in (ls or [])])
                for k, el in elements.items()]
    return [((x or {}).get("key", ""), (x or {}).get("libelle", ""), list((x or {}).get("locators") or [])) for x in elements or []]


def ecran_attendu(contexte: str = "", titre: str = "", platform: str = "", app: str | None = None, elements=None) -> dict | None:
    """Écran du profil qui correspond à un écran observé : même chemin d'URL (web), même activité (mobile), sinon même
    repère visible (texte ou identifiant : le cas des apps mobiles à activité unique et d'iOS), sinon même titre quand le
    profil ne donne ni adresse ni repère. None si aucun."""
    ecrans = lire(app)["ecrans"]
    if not ecrans:
        return None
    obs = _elements_observes(elements) if elements else []
    if platform == "web" and contexte:
        ch = _chemin(contexte)
        x = next((e for e in ecrans if e.get("url") and _chemin(e["url"]) == ch), None)
        if x:
            return x
    elif contexte:
        # une activité partagée par plusieurs écrans attendus (app à activité unique) ne tranche pas : le repère décide
        memes = [e for e in ecrans if e.get("activite") and _norm(e["activite"]) == _norm(contexte)]
        if len(memes) == 1 and not memes[0].get("repere"):
            return memes[0]
        if obs:
            x = next((e for e in (memes or ecrans) if e.get("repere") and a_le_repere(e["repere"], obs)), None)
            if x:
                return x
        if len(memes) == 1:
            return memes[0]
    if obs:
        x = next((e for e in ecrans if e.get("repere") and not e.get("url") and a_le_repere(e["repere"], obs)), None)
        if x:
            return x
    if titre:
        return next((e for e in ecrans if not e.get("url") and not e.get("activite") and not e.get("repere") and e.get("titre")
                     and _norm(e["titre"]) == _norm(titre)), None)
    return None


def proposition_anomalie(attendu: dict, observe: dict) -> dict:
    """Contradiction attendu / observé, rédigée comme une anomalie : PROPOSÉE à l'automaticien, qui la transmet ou non
    (jamais créée dans Jira par l'atelier). Si c'est la déclaration qui est périmée, on corrige le profil à la place."""
    plats = observe.get("plateformes") or {}
    ou = attendu.get("url") or attendu.get("activite") or next((x.get("contexte") for x in plats.values() if isinstance(x, dict) and x.get("contexte")), "")
    titre = f"Écran « {attendu['nom']} » : titre « {observe.get('titre') or '?'} » au lieu de « {attendu.get('titre') or '?'} »"
    texte = (f"{titre}\n\nOù : {ou or '—'}\nAttendu (profil de l'application) : titre « {attendu.get('titre') or '?'} »\n"
             f"Observé (Discovery) : titre « {observe.get('titre') or '?'} »\nÉcran de la carte : {observe.get('nom') or observe.get('id')}\n\n"
             "À qualifier : défaut de l'application, évolution non reportée dans le profil, ou environnement mal réglé.")
    return {"titre": titre, "texte": texte}


def confronter(app: str | None = None) -> dict:
    """Écrans attendus face aux écrans observés de la carte : confirmés (même adresse ou même titre), attendus non vus,
    nouveaux (observés, absents du profil), contredits (même adresse, autre titre). Lecture seule."""
    from atelier.discovery import carte
    from atelier.discovery.carte import slug

    attendus = lire(app)["ecrans"]
    observes = carte.ecrans(app)
    vus: set = set()
    confirmes, contredits = [], []
    for a in attendus:
        trouve = None
        for e in observes:
            plats = e.get("plateformes") or {}
            ctx = ((plats.get("web") or {}).get("contexte") or "") if isinstance(plats, dict) else ""
            if a.get("url") and ctx and _chemin(a["url"]) == _chemin(ctx):
                trouve = e
                break
            if a.get("repere") and not a.get("url") and a_le_repere(a["repere"], _elements_observes(e.get("elements") or {})):
                trouve = e
                break
            if (e.get("nom") and slug(a["nom"]) == e.get("nom")) or (a.get("titre") and not a.get("url") and _norm(a["titre"]) == _norm(e.get("titre"))):
                trouve = e
                break
        if not trouve:
            continue
        vus.add(trouve["id"])
        ligne = {"attendu": a, "ecran": {"id": trouve["id"], "nom": trouve.get("nom") or "", "titre": trouve.get("titre") or ""}}
        textes = {_norm((el or {}).get("libelle")) for el in (trouve.get("elements") or {}).values()}
        par_adresse = bool(a.get("url") and _chemin(a["url"]) == _chemin(((trouve.get("plateformes") or {}).get("web") or {}).get("contexte") or ""))
        if not a.get("titre") or not trouve.get("titre") or _norm(a["titre"]) == _norm(trouve["titre"]) or _norm(a["titre"]) in textes:
            confirmes.append(ligne)
        elif par_adresse:
            # même adresse : c'est le bon écran ; le titre observé n'est qu'une supposition (texte de bouton, message…)
            # et le texte du titre n'a pas été capté — à vérifier, jamais une contradiction
            confirmes.append({**ligne, "titre_a_verifier": f"titre attendu « {a['titre']} » non capté (titre supposé « {trouve['titre']} »)"})
        else:
            contredits.append({**ligne, "motif": f"titre attendu « {a['titre']} », observé « {trouve['titre']} »",
                               "anomalie": proposition_anomalie(a, trouve)})
    trouves = {id(x["attendu"]) for x in confirmes + contredits}
    return {"confirmes": confirmes, "contredits": contredits,
            "non_vus": [a for a in attendus if id(a) not in trouves],
            "nouveaux": [{"id": e["id"], "nom": e.get("nom") or "", "titre": e.get("titre") or "", "module": e.get("module") or ""}
                         for e in observes if e["id"] not in vus]}


def etat_des_ecrans(app: str | None = None, conf: dict | None = None) -> dict:
    """Nom d'écran attendu -> {statut: confirmé | contredit | non vu, ecran: id observé, motif}."""
    c = conf or confronter(app)
    out = {x["attendu"]["nom"]: {"statut": "confirmé", "ecran": x["ecran"]["id"]} for x in c["confirmes"]}
    out.update({x["attendu"]["nom"]: {"statut": "contredit", "ecran": x["ecran"]["id"], "motif": x["motif"]} for x in c["contredits"]})
    out.update({a["nom"]: {"statut": "non vu"} for a in c["non_vus"]})
    return out


def modules_maitrises(p: dict, etats: dict) -> set:
    """Module maîtrisé : tous ses écrans attendus ont été observés tels que déclarés (aucun non vu, aucune contradiction).
    L'agent n'en reçoit que les noms : la connaissance détaillée va à ce qui reste à vérifier."""
    par_module: dict = {}
    for e in p["ecrans"]:
        if e.get("module"):
            par_module.setdefault(e["module"], []).append((etats.get(e["nom"]) or {}).get("statut"))
    return {m for m, sts in par_module.items() if sts and all(s == "confirmé" for s in sts)}


def _perimetre_du_parcours(parcours: str, p: dict, etats: dict) -> tuple[set, set] | None:
    """Écrans attendus et modules concernés par un parcours : ses écrans observés rapprochés du profil, les écrans du
    profil cités dans son cadre (objectif, départ, résultat attendu), puis leurs modules (le voisinage). None : parcours
    inconnu ou sans rien de rapprochable (on garde alors tout le profil)."""
    try:
        from atelier.discovery import parcours_utilisateur as pu

        pa = pu._lire(parcours)
    except Exception:  # noqa: BLE001
        return None
    observes = set(pa.get("ecrans") or []) | {pa.get(k) for k in ("point_depart_ecran", "point_arrivee_ecran") if pa.get(k)}
    cadre = _norm(" ".join(str(pa.get(k) or "") for k in ("nom", "objectif", "point_depart", "resultat_attendu")))
    noms = {e["nom"] for e in p["ecrans"] if (etats.get(e["nom"]) or {}).get("ecran") in observes
            or (len(_norm(e["nom"])) > 3 and _norm(e["nom"]) in cadre) or (e.get("titre") and _norm(e["titre"]) in cadre)}
    modules = {e["module"] for e in p["ecrans"] if e["nom"] in noms and e.get("module")}
    modules |= {m for m in {e.get("module") for e in p["ecrans"]} if m and len(_norm(m)) > 3 and _norm(m) in cadre}
    if not noms and not modules:
        return None
    noms |= {e["nom"] for e in p["ecrans"] if e.get("module") in modules}
    return noms, modules


def extrait(tache: str = "discovery", app: str | None = None, parcours: str = "") -> dict:
    """Ce que l'agent doit savoir de l'application pour cette tâche (RAG), provenance « déclarée » : à confirmer par
    l'observation, jamais une vérité à écrire telle quelle dans un test.

    Avec un parcours : seulement ses écrans, leurs modules et les règles qui les visent (plus les règles générales) ;
    ce qui reste à vérifier vient en tête (contradictions, écrans pas encore vus) ; d'un module maîtrisé, seuls les noms."""
    p = lire(app)
    if not any(p[k] for k in SECTIONS):
        return {}
    base = {"provenance": "déclarée (profil de l'application) : à confirmer par l'observation"}
    etats = etat_des_ecrans(app) if p["ecrans"] else {}
    ecrans, regles = p["ecrans"], p["regles"]
    maitrises: set = set()
    if parcours:
        per = _perimetre_du_parcours(parcours, p, etats)
        if per:
            noms, modules = per
            vises = {_norm(x) for x in noms | modules}
            ecrans = [e for e in ecrans if e["nom"] in noms]
            regles = [r for r in regles if not r.get("cible") or _norm(r["cible"]) in vises]
            base["perimetre"] = {"parcours": parcours, "modules": sorted(modules)}
        maitrises = modules_maitrises(p, etats)
    rang = {"contredit": 0, "non vu": 1, "confirmé": 2}
    ecrans = sorted(ecrans, key=lambda e: rang.get((etats.get(e["nom"]) or {}).get("statut"), 1))
    if tache == "discovery":
        detail, resume = [], {}
        for e in ecrans:
            st = etats.get(e["nom"]) or {}
            if e.get("module") in maitrises:
                resume.setdefault(e["module"], []).append(e["nom"])
                continue
            detail.append({**{k: e[k] for k in ("nom", "url", "activite", "repere", "titre", "module") if e.get(k)},
                           **({"etat": st["statut"]} if st.get("statut") else {}), **({"motif": st["motif"]} if st.get("motif") else {})})
        out = {**base, "ecrans_attendus": detail,
               "donnees_de_reference": [{"cle": d["cle"], "description": d.get("description", ""), "secret": d.get("secret", False)} for d in p["donnees"]],
               "regles": [ligne_regle(r) for r in regles[:40]], "technique": p["technique"][:1500]}
        if resume:
            out["modules_maitrises"] = {m: sorted(v) for m, v in resume.items()}
        return out
    if tache == "mbt":
        return {**base, "regles": [ligne_regle(r) for r in regles[:80]], "ecrans_attendus": [e["nom"] for e in ecrans]}
    if tache == "automatisation":
        return {**base, "technique": p["technique"][:2500], "donnees_de_reference": [d["cle"] for d in p["donnees"]]}
    return base
