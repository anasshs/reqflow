"""Recalibrage du Knowledge Graph par les parcours fonctionnels (docs/RECALIBRAGE.md).

Principe : le parcours apprend au système comment l'application fonctionne ; les scripts lui apprennent comment elle est
automatisée ; le recalibrage confronte les deux. Le parcours observé (Discovery, run cartographié) fait référence ; ce
qui vient du dépôt Robot (pages de locators importées, liens déduits) reste une connaissance technique candidate.

Quatre statuts, calculés (jamais saisis) :
- observé : rencontré pendant une découverte ou un run ;
- identifié : trouvé dans les scripts, sans confirmation fonctionnelle ;
- à vérifier : incohérence ou rapprochement incertain ;
- hors périmètre : sans rapport avec le parcours étudié (toujours relatif à UN parcours, jamais à l'écran en général).

Règles : rien n'est supprimé d'office (un écran non rencontré appartient peut-être à un autre parcours) ; une fusion ne
se fait seule que si elle est sûre (même titre, mêmes identifiants), le reste est proposé à l'automaticien ; chaque
consolidation est journalisée. Une page de locators du dépôt couvre souvent PLUSIEURS écrans : elle est reliée aux
écrans observés qu'elle couvre, jamais fusionnée d'office avec l'un d'eux.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

from atelier.domain import projet

STATUTS = {"observe": "Observé", "identifie": "Identifié", "a_verifier": "À vérifier", "hors_perimetre": "Hors périmètre"}
SEUIL_SUR = 0.9       # même titre et identifiants quasi identiques : fusion sans validation
COUVRE_MIN = 2        # identifiants communs pour dire qu'une page du dépôt couvre un écran observé
_verrou = threading.Lock()


def _maintenant() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _dossier() -> Path:
    d = Path(projet.PROJECT_DIR) / "discovery" / "recalibrage"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _lire(nom: str, defaut):
    f = _dossier() / nom
    try:
        return json.loads(f.read_text("utf-8")) if f.exists() else defaut
    except (OSError, ValueError):
        return defaut


def _ecrire(nom: str, data) -> None:
    f = _dossier() / nom
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), "utf-8")
    os.replace(tmp, f)


def journal(limite: int = 100) -> list[dict]:
    """Consolidations faites par le recalibrage et décisions de l'automaticien, la plus récente d'abord."""
    f = _dossier() / "journal.jsonl"
    if not f.exists():
        return []
    lignes = [l for l in f.read_text("utf-8").splitlines() if l.strip()][-limite:]
    out = []
    for l in reversed(lignes):
        try:
            out.append(json.loads(l))
        except ValueError:
            continue
    return out


def _noter(action: str, auteur: str = "recalibrage", **detail) -> None:
    with (_dossier() / "journal.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"date": _maintenant(), "action": action, "auteur": auteur, **detail}, ensure_ascii=False, default=str) + "\n")


# --------------------------------------------------------------------------- écrans, pages du dépôt, statuts
def est_page_depot(e: dict) -> bool:
    """Écran créé par l'import d'un fichier de locators du dépôt et jamais vu sur l'appareil : une page technique."""
    return bool(e.get("importe_de")) and not any((p or {}).get("signature") for p in (e.get("plateformes") or {}).values())


def _libelle(e: dict) -> str:
    return e.get("nom") or e.get("titre") or e["id"]


def _ids(e: dict) -> set:
    from atelier.discovery import carte

    return {i for p in (list(e.get("plateformes") or {}) or ["android", "ios", "web"]) for i in carte.ids_connus(e, p)}


def pages_du_depot(ecrans: list[dict] | None = None) -> list[dict]:
    """Chaque page de locators importée du dépôt et les écrans OBSERVÉS qu'elle couvre (identifiants de test communs).
    « non_confirmes » : ses identifiants jamais vus sur aucun écran observé — pas forcément obsolètes (écran pas encore
    parcouru), à confirmer par un parcours."""
    from atelier.discovery import carte

    ecrans = ecrans if ecrans is not None else carte.ecrans()
    observes = [(e, _ids(e)) for e in ecrans if not est_page_depot(e)]
    vus = set().union(*(i for _, i in observes)) if observes else set()
    # un identifiant présent sur beaucoup d'écrans (« btnContinue », « editTextInput ») ne dit pas quel écran une page couvre
    freq: dict = {}
    for _, i in observes:
        for x in i:
            freq[x] = freq.get(x, 0) + 1
    banals = {x for x, n in freq.items() if n > max(4, len(observes) // 10)}
    out = []
    for p in ecrans:
        if not est_page_depot(p):
            continue
        pi = _ids(p)
        propres = pi - banals
        couvre = sorted(({"ecran": e["id"], "libelle": _libelle(e), "communs": len(propres & i)} for e, i in observes if len(propres & i) >= COUVRE_MIN),
                        key=lambda x: -x["communs"])
        out.append({"page": p["id"], "nom": p.get("nom") or p["id"], "fichier": str(p.get("importe_de") or ""), "identifiants": len(pi),
                    "couvre": couvre[:12], "non_confirmes": sorted(pi - vus)[:40], "nb_non_confirmes": len(pi - vus)})
    return sorted(out, key=lambda x: (-len(x["couvre"]), x["nom"]))


def doublons(ecrans_ignores: set | None = None) -> list[dict]:
    """Groupes d'écrans à rapprocher, avec « sur » : même titre et identifiants quasi identiques (fusion possible sans
    validation). Un rapprochement refusé par l'automaticien (« distincts ») n'est plus proposé."""
    from atelier.discovery import carte

    refus = {tuple(sorted(x)) for x in _lire("decisions.json", {}).get("distincts", [])}
    par_id = {e["id"]: e for e in carte.ecrans()}
    out = []
    for g in carte.doublons_d_ecrans():
        gardes = [x for x in g["fusionner"] if tuple(sorted((g["garder"], x))) not in refus]
        if not gardes:
            continue
        a = par_id.get(g["garder"]) or {}
        scores = []
        for x in gardes:
            b = par_id.get(x) or {}
            plats = set(a.get("plateformes") or {}) & set(b.get("plateformes") or {})
            ia, ib = (set().union(*(carte.ids_connus(a, p) for p in plats)) if plats else set()), (set().union(*(carte.ids_connus(b, p) for p in plats)) if plats else set())
            scores.append(len(ia & ib) / len(ia | ib) if ia | ib else 0.0)
        out.append({**g, "fusionner": gardes, "libelles": [_libelle(par_id[x]) for x in gardes if x in par_id],
                    "ressemblance": round(min(scores), 2) if scores else 0.0, "sur": bool(scores) and min(scores) >= SEUIL_SUR})
    deja = {x for g in out for x in [g["garder"], *g["fusionner"]]}
    try:  # même titre, miniatures presque identiques, identifiants différents (capture pendant un chargement) : à confirmer
        visuels = carte.doublons_visuels()
    except Exception:  # noqa: BLE001
        visuels = []
    for g in visuels:
        gardes = [x for x in g["fusionner"] if x not in deja and g["garder"] not in deja and tuple(sorted((g["garder"], x))) not in refus]
        if gardes:
            out.append({**g, "fusionner": gardes, "libelles": [_libelle(par_id[x]) for x in gardes if x in par_id],
                        "ressemblance": round(1 - max(g["distances"][x] for x in gardes) / 64, 2), "sur": False,
                        "motif": "même titre et même image (identifiants différents : relevé pendant un chargement)"})
    return out


def statuts_du_parcours(q: dict, ecrans: dict, relations: dict, en_doublon: set) -> dict:
    """{écran: statut} pour les écrans du parcours et ceux qu'il a écartés."""
    from atelier.discovery import parcours_utilisateur as pu

    out = {}
    for eid in q.get("ecrans") or []:
        e = ecrans.get(eid)
        if e is None:
            out[eid] = "a_verifier"  # cité par le parcours, absent de la carte
            continue
        try:
            r = relations.get(pu._relation_ecran(q, eid)) or {}
        except KeyError:
            r = {}
        if est_page_depot(e) or (r.get("provenance") == "déduit" and r.get("statut") != "validé"):
            out[eid] = "identifie"
        elif eid in en_doublon or e.get("a_revoir"):
            out[eid] = "a_verifier"
        else:
            out[eid] = "observe"
    for eid in list(q.get("ecrans_hors_perimetre") or {}) + list(q.get("ecrans_retires") or []):
        out.setdefault(eid, "hors_perimetre")
    return out


# --------------------------------------------------------------------------- les huit contrôles, par parcours
def _controle_parcours(p: dict, ctx: dict) -> dict:
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.generation import adoption

    q = pu._lire(p["id"])
    ecrans, canon, trans = ctx["ecrans"], ctx["canon"], ctx["transitions"]
    cles = ctx["cles"].get(p["id"]) or set()
    siens = [canon.get(e, e) for e in q.get("ecrans") or []]
    statuts = statuts_du_parcours(q, ecrans, ctx["relations"], ctx["en_doublon"])
    nom = lambda i: _libelle(ecrans[i]) if i in ecrans else i  # noqa: E731
    # écrans inconnus : traversés par le corps d'un test (trace qui fait foi) et absents du parcours
    corps, fiables = adoption._ecrans_du_corps(cles, canon, canon.get(q.get("point_depart_ecran") or "", ""))
    ecartes = set(q.get("ecrans_retires") or []) | set(q.get("ecrans_hors_perimetre") or {})
    inconnus = sorted(i for i in corps if i not in siens and i not in ecartes and i in ecrans)
    non_observes = [i for i in siens if statuts.get(i) == "identifie"]
    # hors périmètre : déjà marqués, et candidats (rattachés par un run, hors du corps des tests ou écran de service)
    candidats = ctx["assainir"].get(p["id"], {}).get("retire", [])
    # composants et locators : ce que les scripts connaissent des écrans du parcours, et ce qu'ils n'en connaissent pas
    ids_parcours = set().union(*(_ids(ecrans[i]) for i in siens if i in ecrans and not est_page_depot(ecrans[i]))) if siens else set()
    pages = [pg for pg in ctx["pages"] if any(c["ecran"] in siens for c in pg["couvre"]) or pg["page"] in siens]
    ids_scripts = set().union(*(_ids(ecrans[pg["page"]]) for pg in pages)) if pages else set()
    composants = {"automatises": len(ids_parcours & ids_scripts), "observes_sans_script": sorted(ids_parcours - ids_scripts)[:30],
                  "nb_observes_sans_script": len(ids_parcours - ids_scripts),
                  "pages": [{"nom": pg["nom"], "fichier": pg["fichier"], "couvre": [c["libelle"] for c in pg["couvre"] if c["ecran"] in siens][:6],
                             "non_confirmes": pg["nb_non_confirmes"]} for pg in pages]}
    locators = [{"page": pg["nom"], "identifiants": pg["non_confirmes"][:12], "nombre": pg["nb_non_confirmes"]} for pg in pages if pg["nb_non_confirmes"]]
    # transitions observées entre les écrans du parcours
    ts = [t for t in trans if canon.get(t["de"], t["de"]) in siens and canon.get(t["vers"], t["vers"]) in siens]
    en_echec = [t for t in ts if (t.get("essais") or 0) > 0 and not (t.get("reussites") or 0)]
    sortantes = {canon.get(t["de"], t["de"]) for t in ts} | {canon.get(t["vers"], t["vers"]) for t in ts}
    isoles = [i for i in siens if i in ecrans and not est_page_depot(ecrans[i]) and i not in sortantes and len(siens) > 1]
    transitions = {"observees": len(ts), "a_verifier": [{"de": nom(canon.get(t["de"], t["de"])), "vers": nom(canon.get(t["vers"], t["vers"])),
                                                         "motif": "jamais réussie"} for t in en_echec][:20]}
    # relations
    relations = {"sans_depart": not q.get("point_depart_ecran"), "ecrans_isoles": [nom(i) for i in isoles][:20],
                 "ecrans_absents_de_la_carte": [i for i in siens if i not in ecrans]}
    compte = {s: sum(1 for i in siens if statuts.get(i) == s) for s in ("observe", "identifie", "a_verifier")}
    compte["hors_perimetre"] = len(ecartes)
    return {"id": p["id"], "nom": q.get("nom") or p["id"], "ecrans": len(siens), "tests_joues_avec_trace": len(fiables), "statuts": compte,
            "detail": [{"ecran": i, "libelle": nom(i), "statut": statuts.get(i, "observe")} for i in siens],
            "controles": {"ecrans_inconnus": [{"ecran": i, "libelle": nom(i)} for i in inconnus],
                          "ecrans_non_observes": [{"ecran": i, "libelle": nom(i)} for i in non_observes],
                          "hors_perimetre": {"marques": [{"ecran": i, "libelle": nom(i), **(v if isinstance(v, dict) else {})}
                                                         for i, v in (q.get("ecrans_hors_perimetre") or {}).items()],
                                             "candidats": candidats},
                          "composants": composants, "locators": locators, "transitions": transitions, "relations": relations}}


def analyser(pid: str = "") -> dict:
    """Le rapport de recalibrage : doublons d'écrans, pages du dépôt et ce qu'elles couvrent, et, parcours par parcours,
    écrans inconnus, non observés, hors périmètre, composants, locators, transitions et relations. Lecture seule."""
    from atelier.discovery import carte, parcours_utilisateur as pu
    from atelier.domain import declarations
    from atelier.generation import adoption

    liste = carte.ecrans()
    ecrans = {e["id"]: e for e in liste}
    dbl = doublons()
    ctx = {"ecrans": ecrans, "canon": adoption._canoniques(), "transitions": carte.transitions(), "relations": declarations.charger()["relations"],
           "cles": adoption._cles_des_parcours(), "pages": pages_du_depot(liste), "assainir": adoption.assainir_parcours()["parcours"],
           "en_doublon": {x for g in dbl for x in [g["garder"]] + g["fusionner"]}}
    parcours = [_controle_parcours(p, ctx) for p in pu.lister() if not pid or p["id"] == pid]
    relations = ctx["relations"]
    noeuds_ecran = {f"ecran:{e.get('nom') or e['id']}" for e in liste} | {f"ecran:{e['id']}" for e in liste}
    pendantes = sorted(k for k in relations if "|contient|ecran:" in k and k.split("|contient|")[1] not in noeuds_ecran)
    observes = [e for e in liste if not est_page_depot(e)]
    synthese = {"ecrans": len(liste), "observes": len(observes), "identifies": len(liste) - len(observes),
                "sans_nom_metier": sum(1 for e in observes if not e.get("nom")),
                "doublons": sum(len(g["fusionner"]) for g in dbl), "doublons_surs": sum(len(g["fusionner"]) for g in dbl if g["sur"]),
                "pages_du_depot": len(ctx["pages"]), "pages_sans_ecran_observe": sum(1 for pg in ctx["pages"] if not pg["couvre"]),
                "ecrans_inconnus": sum(len(x["controles"]["ecrans_inconnus"]) for x in parcours),
                "hors_perimetre_candidats": sum(len(x["controles"]["hors_perimetre"]["candidats"]) for x in parcours),
                "relations_pendantes": len(pendantes)}
    return {"date": _maintenant(), "parcours_demande": pid, "synthese": synthese, "doublons": dbl, "pages": ctx["pages"] if not pid else
            [pg for pg in ctx["pages"] if any(pg["nom"] == x["nom"] for pc in parcours for x in pc["controles"]["composants"]["pages"])],
            "parcours": parcours, "relations_pendantes": pendantes[:60], "statuts": STATUTS}


# --------------------------------------------------------------------------- consolidation et décisions
def _suivre_fusion() -> None:
    """Après une fusion : un parcours ne cite pas deux fois le même écran, ni un identifiant absorbé."""
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.generation import adoption

    canon = adoption._canoniques()
    for p in pu.lister():
        with pu._verrou:
            q = pu._lire(p["id"])
            vus, gardes = set(), []
            for eid in q.get("ecrans") or []:
                c = canon.get(eid, eid)
                if c not in vus:
                    vus.add(c)
                    gardes.append(c)
            if gardes != (q.get("ecrans") or []):
                q["ecrans"] = gardes
                if q.get("point_depart_ecran"):
                    q["point_depart_ecran"] = canon.get(q["point_depart_ecran"], q["point_depart_ecran"])
                pu._journal(q, "écrans fusionnés", detail="identifiants d'écrans fusionnés remplacés par l'écran gardé")
                q["modifie"] = pu._maintenant()
                pu._ecrire(q)


def fusionner(garder: str, absorber: list[str], auteur: str = "automaticien") -> dict:
    """Fusion d'écrans : l'écran gardé reçoit éléments, locators, tests, alias et anciens identifiants des autres (aucune
    référence perdue : un scénario ou un script qui cite l'ancien écran le retrouve)."""
    from atelier.discovery import carte, connaissance

    faits = []
    with _verrou:
        for x in absorber:
            if x == garder:
                continue
            avant = carte.ecran(x)
            carte.fusionner(x, garder)
            faits.append(x)
            _noter("fusion", auteur, garder=garder, absorbe=x, libelle=_libelle(avant), tests=len(avant.get("utilise_par") or []))
        if faits:
            _suivre_fusion()
            connaissance.vider_cache()
    return {"garder": garder, "fusionnes": faits}


def decider(decision: str, garder: str, autres: list[str], auteur: str = "automaticien") -> dict:
    """Décision de l'automaticien sur un rapprochement proposé : « fusionner », ou « distincts » (jamais reproposé)."""
    if decision == "fusionner":
        return fusionner(garder, autres, auteur)
    if decision != "distincts":
        raise ValueError("Décision : fusionner ou distincts.")
    with _verrou:
        d = _lire("decisions.json", {})
        for x in autres:
            paire = sorted((garder, x))
            if paire not in d.setdefault("distincts", []):
                d["distincts"].append(paire)
        _ecrire("decisions.json", d)
    _noter("écrans distincts", auteur, garder=garder, autres=autres)
    return {"distincts": autres}


def consolider(rapport: dict | None = None) -> dict:
    """Ce qui est sûr se fait seul : fusion des doublons dont le titre et les identifiants sont identiques. Tout le reste
    (rapprochement incertain, hors périmètre, pages du dépôt) reste proposé. Chaque action est journalisée."""
    rapport = rapport or analyser()
    fusions = []
    for g in rapport.get("doublons") or []:
        if g.get("sur"):
            fusions.append(fusionner(g["garder"], g["fusionner"], auteur="recalibrage"))
    return {"fusions": fusions, "nombre": sum(len(f["fusionnes"]) for f in fusions)}


def lancer(pid: str = "", consolidation: bool = True) -> dict:
    """Run de recalibrage : analyse, consolidation de ce qui est sûr, puis nouvelle analyse. Le rapport est gardé
    (« dernier »). Jamais d'exception vers l'appelant d'un run : voir lancer_en_fond."""
    rapport = analyser(pid)
    fait = {"fusions": [], "nombre": 0}
    if consolidation and (rapport["synthese"]["doublons_surs"]):
        fait = consolider(rapport)
        rapport = analyser(pid)
    rapport["consolidation"] = fait
    _ecrire("dernier.json", rapport)
    return rapport


def dernier() -> dict:
    """Le dernier rapport gardé (vide si aucun recalibrage n'a encore tourné)."""
    return _lire("dernier.json", {})


def lancer_en_fond(pid: str = "") -> None:
    """Après une découverte ou un run : le recalibrage tourne à part, sans bloquer ni faire échouer ce qui l'a lancé."""
    if os.environ.get("PYTEST_CURRENT_TEST"):  # tests : aucun fil qui survive au projet temporaire (ils appellent lancer())
        return

    def tache():
        try:
            lancer(pid)
        except Exception as e:  # noqa: BLE001 — invariant : le recalibrage n'interrompt jamais une découverte ni un run
            try:
                _noter("recalibrage en échec", erreur=str(e)[:300])
            except Exception:  # noqa: BLE001
                pass

    threading.Thread(target=tache, name="recalibrage", daemon=True).start()
