"""Génération BDD depuis le MBT (cahier MBT, § 10) : un chemin du modèle comportemental devient un scénario du
référentiel BDD EXISTANT (même modèle YAML / .feature, même éditeur, mêmes contrôles), jamais un second générateur ni
un second référentiel.

Traçabilité gardée dans le scénario (`mbt`) : model_id, model_version, state_ids, transition_ids, action_ids,
condition_ids, source_path_id, coverage_strategy, related_user_story_ids, generation_origin, generation_date.
Avant toute création, le chemin est comparé aux scénarios existants (doublon, variante, redondance partielle,
complémentaire, nouveau) : un doublon n'est pas recréé, aucune fusion n'est automatique. Une étape non
confirmée porte « a_confirmer » (pastille orange dans QAFlow) au lieu d'un « (à confirmer) » répété dans le texte : le
message exact vient d'une exigence ou d'une validation, jamais d'une invention. Le titre dit ce que le test vérifie.
"""
from __future__ import annotations

import re
from datetime import datetime

from atelier.domain import comportement as cm
from atelier.generation import bdd
from atelier.intelligence import mbt

ORIGINES = ("US_AI", "MBT", "US_MBT", "Manual")
# Trois décisions : Réutilisation (un scénario existant couvre déjà ce chemin : rien n'est créé), Complémentaire (un
# scénario existant en couvre une partie : le nouveau le prolonge ou en est une variante), Nouveau.
CLASSES = ("Réutilisation", "Complémentaire", "Nouveau")


def classer(chemin: dict, modele: dict, scenarios: list[dict] | None = None) -> dict:
    """Comparaison d'un chemin aux scénarios existants : transitions parcourues (traçabilité MBT ou écrans des étapes),
    états traversés, conditions et issues. Renvoie la classe la plus proche et le scénario concerné."""
    scenarios = mbt._scenarios() if scenarios is None else scenarios
    conc = mbt.couverture_conception(modele, scenarios)
    p, etats = list(chemin["transitions"]), set(chemin["etats"])
    issues = {(c["id"], c["issue"]) for c in chemin["conditions"]}
    meilleur = {"classe": "Nouveau", "nuance": "", "scenario": "", "raison": "aucun scénario ne parcourt ces transitions"}
    rang = {c: i for i, c in enumerate(CLASSES)}
    for s in scenarios:
        cle = s.get("cle", "")
        ts = conc["par_scenario"].get(cle)
        if not ts:
            continue
        x = s.get("mbt") or {}
        if ts == p or (set(ts) == set(p) and len(ts) == len(p)):
            c, nu, r = "Réutilisation", "identique", "mêmes transitions, mêmes conditions : réutiliser le scénario existant"
        elif mbt._contient(ts, p):
            c, nu, r = "Réutilisation", "contenu", "le scénario existant parcourt déjà tout ce chemin : le réutiliser"
        elif mbt._contient(p, ts):
            c, nu, r = "Complémentaire", "prolonge", f"prolonge le scénario existant {cle} (même début, comportement supplémentaire)"
        elif x.get("state_ids") and set(x["state_ids"]) == etats and {(i["id"], i["issue"]) for i in x.get("conditions") or []} != issues:
            c, nu, r = "Complémentaire", "variante", "mêmes états, conditions ou issues différentes (variante)"
        elif set(ts) & set(p):
            c, nu, r = "Complémentaire", "partiel", "transitions en partie communes"
        else:
            continue
        if rang[c] < rang[meilleur["classe"]]:
            meilleur = {"classe": c, "nuance": nu, "scenario": cle, "raison": r}
    return meilleur


def _texte_action(a: dict) -> str:
    lib = (a.get("libelle") or "l'élément").strip()
    if a.get("provenance") == "déclaré" and " " in lib and lib[:1].islower():
        return f"je {lib}" if not lib.lower().startswith(("je ", "j'")) else lib
    return f"je touche {lib.lower()}"


def _constats_des_sessions(m: dict) -> tuple[dict, dict, str]:
    """Ce que l'automaticien a fait sur chaque écran pendant les sessions du parcours : {écran: saisies}, {écran:
    vérifications}, et le résultat attendu du cadrage. Un chemin calculé qui traverse ces écrans doit les reprendre :
    sans la saisie de l'e-mail, « Checkout » ne passe pas ; sans vérification, le test ne prouve rien."""
    saisies: dict = {}
    verifs: dict = {}
    attendu = ""
    try:
        from atelier.discovery import carte, parcours_utilisateur as pu, sessions_discovery

        noeud = (m.get("perimetre") or {}).get("id") or ""
        p = next((x for x in pu.lister() if x.get("noeud") == noeud), None) if (m.get("perimetre") or {}).get("type") == "parcours" else None
        if not p:
            return saisies, verifs, attendu
        attendu = str(pu._lire(p["id"]).get("resultat_attendu") or "").strip()
        canon = lambda i: carte.ecran(i)["id"]  # noqa: E731
        for s in sessions_discovery.lister():
            if (s.get("config") or {}).get("parcours") != p["id"]:
                continue
            d = sessions_discovery._lire(s["id"])
            for x in d.get("saisies") or []:
                try:
                    l = saisies.setdefault(canon(x.get("ecran") or ""), [])
                except KeyError:
                    continue
                if x.get("locator") and all(y["locator"] != x["locator"] for y in l):
                    l.append(x)
            for x in d.get("assertions") or []:
                try:
                    l = verifs.setdefault(canon(x.get("ecran") or ""), [])
                except KeyError:
                    continue
                if not x.get("locator"):
                    continue
                meme = next((i for i, y in enumerate(l) if y["locator"] == x["locator"]
                             or (x.get("element") and y.get("element") == x.get("element") and y.get("variable") == x.get("variable"))), None)
                if meme is None:
                    l.append(x)
                else:
                    l[meme] = x  # la dernière vérification de cet élément (celle qui a réussi) fait foi
    except Exception:  # noqa: BLE001 — pas de session lisible : le chemin garde ses seules étapes calculées
        pass
    return saisies, verifs, attendu


def _plusieurs_fins(m: dict) -> bool:
    """Le modèle a-t-il plusieurs écrans finaux observés (pied de page : une page par lien) ? Le résultat attendu du cadrage
    décrit alors l'ensemble, pas un seul de ces chemins."""
    return sum(1 for e in m.get("etats", {}).values() if e.get("final") and e.get("provenance") == "observé") > 1


def modele_bdd(chemin: dict, m: dict, origine: str = "MBT", us: list[str] | None = None) -> dict:
    """Scénario BDD (modèle du référentiel) d'un chemin : Étant donné l'état initial, puis pour chaque transition la
    condition (Et), l'action (Quand) et le résultat (Alors). Locators repris de la Discovery quand ils sont connus."""
    E, T, A, C = m["etats"], m["transitions"], m["actions"], m["conditions"]

    def ecran(eid):
        return (E[eid].get("ecran") or "").split(":", 1)[-1]

    etapes = []
    saisies, verifs, attendu = _constats_des_sessions(m)

    def id_carte(eid):  # identifiant de la carte de l'écran d'un état (vide : état métier, ou écran absent de la carte)
        n = ecran(eid)
        try:
            return (mbt._ecran_carte(n).get("id") or n) if n else ""
        except (KeyError, ValueError, RuntimeError):
            return ""


    deja_saisis: set = set()  # une donnée saisie une fois dans le scénario ne se ressaisit pas à chaque passage sur l'écran

    def etapes_saisies(eid):  # avant de quitter un écran : ce qui y a été saisi pendant les sessions
        a_faire = [x for x in saisies.get(id_carte(eid), []) if (x.get("locator"), x.get("variable")) not in deja_saisis]
        deja_saisis.update((x.get("locator"), x.get("variable")) for x in a_faire)
        return [bdd._etape("Et", f"je renseigne {(x.get('champ') or 'le champ').lower()} avec la donnée {x['variable']}" if x.get("variable")
                           else f"je renseigne {(x.get('champ') or 'le champ').lower()} avec le jeu de données",
                           ecran=ecran(eid), locator=x.get("locator", ""), jdd=(x.get("variable") or "").lower(), variable=x.get("variable", ""))
                for x in a_faire]

    def etapes_verifs(eid):  # en arrivant sur un écran : ce qui y a été vérifié pendant les sessions
        out = []
        for x in verifs.get(id_carte(eid), []):
            lib = (x.get("element") or "l'élément").strip()
            if re.match(r"^[A-Z0-9]+(_[A-Z0-9]+)+$", lib):  # nom de donnée (« CHAMPS_CARTE_VISIBLES ») : en mots, entre guillemets
                lib = "« " + lib.replace("_", " ").capitalize() + " »"
            else:
                lib = lib.lower()
            if x.get("mode") == "texte" and x.get("variable"):
                out.append(bdd._etape("Et", f"{lib} affiche la donnée {x['variable']}", ecran=ecran(eid), locator=x.get("locator", ""),
                                      jdd=x["variable"].lower(), variable=x["variable"], assertion=True))
            else:
                out.append(bdd._etape("Et", f"{lib} est affiché", ecran=ecran(eid), locator=x.get("locator", ""), assertion=True))
        return out

    mbt._nommer(m)  # noms d'états uniques de CE modèle pour la rédaction
    lisibles = mbt.etapes_lisibles(m, chemin["etats"], chemin["transitions"])
    e0 = lisibles[0]
    etapes.append({**bdd._etape(e0["mot"], e0["texte"], ecran=ecran(chemin["etats"][0])), "a_confirmer": not e0["sur"]})
    t0 = T[chemin["transitions"][0]] if chemin["transitions"] else {}
    if any(x["texte"] == "Utilisateur authentifié" for x in t0.get("preconditions_liste") or []):  # précondition du point de départ
        etapes.append(bdd._etape("Et", "que je suis authentifié", ecran=ecran(chemin["etats"][0])))
    for x in lisibles[1:]:
        tr = T.get(x.get("transition") or "", {})
        if x.get("condition"):
            tr = next((T[k] for k in chemin["transitions"] if T[k].get("garde") == x["condition"]), {})
            etapes.append({**bdd._etape(x.get("mot") or "Et", x["texte"], ecran=ecran(tr["de"]) if tr else ""), "a_confirmer": not x["sur"]})
            continue
        if x["mot"] == "Quand":
            a = A.get(tr.get("action"), {})
            if tr.get("de") != tr.get("vers") and E[tr["vers"]].get("type") != "erreur" and tr.get("issue") != "fausse":
                # les données saisies sur cet écran, avant de le quitter — sauf vers une erreur : le cas négatif tient
                # justement à une donnée absente ou invalide, que l'automaticien précise
                etapes += etapes_saisies(tr["de"])
            etapes.append({**bdd._etape("Quand", x["texte"], ecran=ecran(tr["de"]), locator=""), "a_confirmer": not x["sur"]})
            if a.get("locators"):
                etapes[-1]["cle_locator"] = a["locators"][0].split(":", 1)[1].split("@", 1)[0]
            continue
        cible = E[tr["vers"]]
        etapes.append({**bdd._etape("Alors", x["texte"], ecran=ecran(tr["vers"]) if cible.get("type") == "ecran" else ecran(tr["de"]),
                                    resultat_attendu="" if tr.get("postconditions_a_confirmer") else (tr.get("postconditions") or "")),
                       "a_confirmer": not x["sur"]})
        if cible.get("type") == "ecran" and tr.get("attendu_exigence"):  # postcondition écrite dans l'exigence (Confirmé)
            etapes.append(bdd._etape("Et", tr["attendu_exigence"], ecran=ecran(tr["vers"]), resultat_attendu=tr["attendu_exigence"]))
        if cible.get("type") == "ecran" and tr.get("de") != tr.get("vers"):
            etapes += etapes_verifs(tr["vers"])  # ce que l'automaticien a vérifié sur cet écran
    arrivee = m.get("arrivee") or ""
    if attendu and chemin.get("atteint_final") and chemin.get("type") == "principal" and chemin["transitions"] \
            and (not _plusieurs_fins(m) or chemin["etats"][-1] == arrivee):
        # le parcours de bout en bout porte le résultat attendu du cadrage : c'est ce que le test doit prouver
        etapes.append(bdd._etape("Alors", f"le résultat attendu est obtenu : {attendu}", ecran=ecran(chemin["etats"][-1]), resultat_attendu=attendu))
    titre = chemin["titre"][:200]
    us = us if us is not None else list(m.get("us") or [])
    trace = {"model_id": m["id"], "model_version": m["version"], "state_ids": chemin["etats"], "transition_ids": chemin["transitions"],
             "action_ids": chemin["actions"], "condition_ids": [c["id"] for c in chemin["conditions"]],
             "conditions": [{"id": c["id"], "issue": c["issue"]} for c in chemin["conditions"]],
             "source_path_id": chemin["id"], "coverage_strategy": chemin["strategie"],
             "related_user_story_ids": sorted(set(us) | set(chemin.get("exigences") or [])), "hypothese": bool(chemin.get("hypothese")),
             "generation_origin": origine, "generation_date": datetime.now().astimezone().isoformat(timespec="seconds")}
    per = m.get("perimetre") or {}
    jeu = ""
    if per.get("type") == "parcours" and any(e.get("variable") for e in etapes):  # le jeu de données du parcours, d'office
        try:
            from atelier.generation import parcours_bdd

            jeu = parcours_bdd.jdd_du_scenario({"parcours": per.get("id", ""), "scenarios": [{"etapes": etapes}]})
        except Exception:  # noqa: BLE001 — sans jeu : la validation le signalera
            jeu = ""
    n_conf = sum(1 for e in etapes if e.get("a_confirmer"))
    description = [f"Proposé par le MBT (modèle {m['id']} v{m['version']}) : à relire." + (f" {n_conf} étape(s) à confirmer (pastilles dans QAFlow)." if n_conf else ""),
                   f"Couvre : {chemin.get('valeur_ajoutee', '')}".replace("Couvre : Couvre ", "Couvre ")]
    return {"langue": "fr", "feature": titre, "titre": titre, "description": description, "contexte": [], "tags": [],
            "source": "mbt", "sources_generation": ["US", "MBT"] if origine == "US_MBT" else [origine], "statut": "brouillon",
            "module": per.get("id", "").split(":", 1)[1] if per.get("type") == "module" else "",
            "parcours": per.get("id", "") if per.get("type") == "parcours" else "", "jdd": jeu, "mbt": {**trace, "a_confirmer": chemin.get("points") or [],
                                                                                          "chemin_complet": chemin.get("chemin_complet", "")},
            "scenarios": [{"id": bdd._id(), "nom": titre, "type": chemin["type"] if chemin["type"] in bdd.TYPES_SCENARIO else "principal",
                           "tags": ["mbt"] + (["a_confirmer"] if chemin["manquant"] else []), "depuis": "", "etapes": etapes}]}


def generer(mid: str, chemins: list[str] | None = None, strategie: str = "transitions", forcer: bool = False,
            origine: str = "MBT", limites: dict | None = None, auteur: str = "automaticien", inclure_couverts: bool = False) -> dict:
    """Crée les scénarios BDD (brouillons) des chemins choisis (tous ceux de la stratégie si aucun n'est choisi). Un
    doublon n'est créé qu'avec `forcer` ; chaque création est tracée dans le modèle (chemins générés)."""
    if origine not in ORIGINES:
        raise ValueError(f"Origine inconnue : {origine}")
    m = cm.exiger(mid)
    a = mbt.analyser(mid, strategie, limites, inclure_couverts=inclure_couverts)
    choisis = [p for p in a["chemins"] if not chemins or p["id"] in chemins]
    inconnus = sorted(set(chemins or []) - {p["id"] for p in choisis})
    scenarios = mbt._scenarios()
    crees, ignores = [], []
    for p in choisis:
        cl = classer(p, m, scenarios)
        if cl["classe"] == "Réutilisation" and not forcer:
            ignores.append({"chemin": p["id"], "titre": p["titre"], **cl})
            continue
        s = modele_bdd(p, m, origine)
        base = bdd._slug(f"mbt_{cm.slug(m['perimetre']['id'].split(':', 1)[-1], 30)}_{p['id'][2:]}")
        cle, n = base, 2
        while bdd.charger(cle):
            cle, n = f"{base}_{n}", n + 1
        s["cle"] = cle
        s["comparaison"] = cl
        bdd.sauver(s, auteur=auteur)
        scenarios.append(s)
        m["chemins_generes"][p["id"]] = {"scenario": cle, "version": m["version"], "strategie": strategie, "transitions": p["transitions"],
                                         "etats": p["etats"], "date": s["mbt"]["generation_date"], "classe": cl["classe"]}
        crees.append({"cle": cle, "chemin": p["id"], "titre": p["titre"], "type": p["type"], "comparaison": cl,
                      "a_confirmer": len(p["manquant"]), "automatisation": p["automatisation"]["statut"]})
    cm.sauver(m, "scénarios générés")
    mbt.vider_cache()
    return {"crees": crees, "ignores": ignores, "inconnus": inconnus, "modele": mbt.resume(cm.exiger(mid))}


def analyser_avec_bdd(mid: str, strategie: str = "transitions", limites: dict | None = None, mode: str = "exploratoire",
                      inclure_couverts: bool = False) -> dict:
    """L'analyse MBT, dont chaque cas montre les étapes du BDD qui sera réellement créé (saisies, vérifications, résultat
    attendu compris) : l'aperçu des « Cas proposés » et le BDD gardé disent la même chose. Lecture seule."""
    a = mbt.analyser(mid, strategie, limites, mode, inclure_couverts)
    try:
        m = cm.exiger(mid)
    except Exception:  # noqa: BLE001 — modèle illisible : l'analyse telle quelle
        return a
    try:  # tests du dépôt qui portent la clé d'un scénario (tag) : le cas est automatisé
        from atelier.execution.depot_robot import lire_depot

        tags = {t for x in lire_depot()["tests"].values() for t in x.get("tags") or []}
    except Exception:  # noqa: BLE001 — dépôt illisible : l'automatisation n'est pas affirmée
        tags = set()
    for c in a.get("chemins") or []:
        if c.get("genere"):  # où en est le scénario BDD créé depuis ce cas : brouillon, validé, automatisé
            sb = bdd.charger(c["genere"]) or {}
            c["bdd_statut"] = sb.get("statut", "")
            c["automatise"] = c["genere"] in tags
        try:
            s = modele_bdd(c, m)
            c["etapes"] = [{"mot": e["mot"], "texte": e["texte"], "sur": not e.get("a_confirmer")}
                           for e in (s.get("scenarios") or [{}])[0].get("etapes") or []]
        except Exception:  # noqa: BLE001 — un cas illisible garde ses étapes calculées
            continue
    return a
