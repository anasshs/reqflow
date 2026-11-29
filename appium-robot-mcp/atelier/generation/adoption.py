"""Adopter un dépôt Robot existant (application déjà automatisée) sans repartir de zéro.

Le dépôt a déjà ses tests, en Page Object Model, avec leur tag Xray. Plutôt qu'une Discovery, l'atelier en tire la
connaissance et la conception :
1. Analyse (lecture seule) : suites, tests, ceux écrits en Gherkin (Given / When / Then, ou Étant donné / Quand /
   Alors), leur clé Xray, leur jeu de données (&{JDD_<jeu>}) ; une proposition de parcours par suite, marquée
   « technique » quand la suite n'est pas un parcours métier (connexion, smoke, commun…) ou n'a aucun test Gherkin.
2. Import des scénarios : chaque test Gherkin devient un scénario BDD de Test Design (clé = clé Xray si le test en a
   une : le scénario, le test Robot et le test Xray sont alors reliés d'office), étapes reprises telles quelles,
   jeu de données associé, rattaché à l'application. Un scénario qui existe déjà n'est jamais écrasé.
3. Parcours : les suites gardées par l'automaticien (renommées, fusionnées) deviennent des parcours utilisateur ;
   leurs scénarios y sont rattachés (Kanban : un couloir par parcours).
4. Run cartographié : les tests existants, joués sur le téléphone avec la cartographie, remplissent la carte
   (écrans, captures, transitions, tests Xray qui passent par chaque écran) ; les écrans qu'un parcours traverse
   lui sont alors donnés. C'est la Discovery faite par les tests.
Ensuite : MBT sur ces parcours pour voir ce qui manque, et une Discovery seulement là où la carte a des trous.
"""
from __future__ import annotations

import re
from pathlib import Path

from atelier.domain import projet

PREFIXES = {"given": "given", "when": "when", "then": "then", "and": "and", "but": "but",
            "étant donné": "given", "etant donne": "given", "soit": "given", "quand": "when", "lorsque": "when", "alors": "then",
            "et": "and", "mais": "but"}
_RE_PREFIXE = re.compile(r"^(" + "|".join(sorted(map(re.escape, PREFIXES), key=len, reverse=True)) + r")\s+(.+)$", re.IGNORECASE)
TECHNIQUE = re.compile(r"(?i)^(login|logout|connexion|deconnexion|smoke|sanity|setup|teardown|commun|common|utils?|outils|init|"
                       r"healthcheck|exemple)([_\-\s.]|$)")  # début du nom de la suite : « …avant_connexion » reste un parcours
EN = {"given": "Given", "when": "When", "then": "Then", "and": "And", "but": "But"}
FR = {"given": "Étant donné", "when": "Quand", "then": "Alors", "and": "Et", "but": "Mais"}


def _cle_xray():
    from atelier.integrations.xray import KEY_RE

    return KEY_RE


def _cellules(ligne: str) -> list[str]:
    return [c for c in re.split(r"\s{2,}|\t", ligne.strip()) if c]


def lire_suite(fichier: str, racine: Path | None = None) -> dict:
    """Titre, documentation et tests d'une suite : pour chaque test, ses étapes Gherkin, ses tags, son jeu de données.
    racine : dossier d'un autre projet (aperçu avant activation), sinon le projet actif."""
    chemin = (racine / fichier) if racine else projet.safe_path(fichier)
    texte = chemin.read_text("utf-8", errors="replace")
    section, tests, courant, doc_suite = "", [], None, ""
    for brute in texte.splitlines():
        if brute.strip().startswith("***"):
            section = brute.strip("* \t").lower()
            courant = None
            continue
        if not brute.strip() or brute.lstrip().startswith("#"):
            continue
        if section.startswith("setting") and brute.lower().startswith("documentation"):
            doc_suite = " ".join(_cellules(brute)[1:])
        if not section.startswith("test case"):
            continue
        if not brute[:1].isspace():
            courant = {"nom": brute.strip(), "etapes": [], "tags": [], "doc": "", "jdd": "", "langue": ""}
            tests.append(courant)
            continue
        if courant is None:
            continue
        c = _cellules(brute)
        if not c:
            continue
        if c[0].lower() == "[tags]":
            courant["tags"] += c[1:]
        elif c[0].lower() == "[documentation]":
            courant["doc"] = " ".join(c[1:])
        elif c[0].startswith("[") or c[0] == "...":
            continue
        else:
            m = _RE_PREFIXE.match(c[0])
            if m:
                mot = m.group(1).lower()
                # arguments du mot-clé (cellules suivantes) gardés dans l'étape : « Le Compte De Connexion Est ${COMPTE} »
                courant["etapes"].append((PREFIXES[mot], " ".join([m.group(2).strip(), *c[1:]]).strip()))
                courant["langue"] = courant["langue"] or ("en" if mot in EN else "fr")
            j = re.search(r"&\{JDD_([A-Za-z0-9_]+)\}", brute)
            if j and not courant["jdd"]:
                courant["jdd"] = j.group(1)
    stem = Path(fichier).stem
    titre = re.split(r"\s+[—–]\s+|\s+-\s+|\.\s", doc_suite)[0].strip() if doc_suite else ""  # sans la note qui suit le tiret
    return {"fichier": fichier, "titre": titre[:120] or stem.replace("_", " ").strip().capitalize(),
            "doc": doc_suite, "tests": tests}


def _cle_bdd(t: dict, suite: str) -> str:
    from atelier.generation import bdd

    x = next((g for g in t["tags"] if _cle_xray().match(g)), "")
    return x or bdd._slug(f"{Path(suite).stem}_{t['nom']}")[:80]


def analyser() -> dict:
    """Ce que le dépôt apporte, et ce que l'atelier propose d'en faire (aucune écriture)."""
    from atelier.discovery import carte, parcours_utilisateur as pu
    from atelier.execution.depot_robot import lire_depot
    from atelier.generation import bdd, lots

    inv = lire_depot()
    par_bdd, _ = lots._index_tests()
    lie = {t["id"]: cle for cle, ts in par_bdd.items() for t in ts}  # test déjà relié à un scénario (par son tag)
    app = carte.app_courante() or ""
    suites = sorted({t["fichier"] for t in inv["tests"].values() if t["fichier"].startswith("tests/")})
    if app:  # application active : ses suites seulement quand le dépôt range ses tests par application (tests/<app>/)
        propres = [s for s in suites if s.startswith(f"tests/{app}/")]
        suites = propres or suites
    existants = {b["cle"] for b in bdd.lister()}
    parcours = {p["nom"].lower(): p["id"] for p in pu.lister()}
    out, n_gherkin, n_xray = [], 0, 0
    for s in suites:
        try:
            x = lire_suite(s)
        except (OSError, ValueError):
            continue
        tests = []
        for t in x["tests"]:
            tid = f"{s}::{t['nom']}"
            cle = lie.get(tid) or _cle_bdd(t, s)
            g = bool(t["etapes"])
            xray = next((g2 for g2 in t["tags"] if _cle_xray().match(g2)), "")
            n_gherkin += g
            n_xray += bool(xray)
            tests.append({"id": tid, "nom": t["nom"], "gherkin": g, "etapes": len(t["etapes"]), "xray": xray, "jdd": t["jdd"],
                          "cle_bdd": cle, "deja": tid in lie or cle in existants})
        technique = bool(TECHNIQUE.search(Path(s).stem)) or not any(t["gherkin"] for t in tests)
        out.append({"suite": s, "nom": x["titre"], "doc": x["doc"], "tests": tests, "type": "technique" if technique else "parcours",
                    "raison": ("nom de suite technique" if TECHNIQUE.search(Path(s).stem) else "aucun test Gherkin") if technique else "",
                    "parcours_existant": parcours.get(x["titre"].lower(), "")})
    return {"application": app, "suites": out, "tests": sum(len(s["tests"]) for s in out), "gherkin": n_gherkin, "avec_xray": n_xray,
            "keywords": len(inv.get("keywords") or {}), "locators": len(inv.get("locators") or {}),
            "pages": len({k["fichier"] for k in (inv.get("keywords") or {}).values()}),
            "carte": {"ecrans": len(carte.ecrans()) if app else 0}}


def apercu(dossier: str | Path) -> dict:
    """Ce qu'un dossier de projet apporte à l'adoption, sans l'activer (ajout ou modification d'un projet) : suites et
    tests Robot du dépôt, tests Gherkin, clés Xray ; et la connaissance de l'atelier déjà présente (carte, parcours,
    scénarios BDD), que l'adoption complète sans jamais l'écraser."""
    from atelier.domain import synchro

    d = Path(dossier).expanduser()
    out = {"dossier": str(d), "suites": 0, "tests": 0, "gherkin": 0, "avec_xray": 0, "connaissance": {}, "a_adopter": False}
    if not d.is_dir():
        return out
    for f in sorted((d / "tests").rglob("*.robot")) if (d / "tests").is_dir() else []:
        try:
            s = lire_suite(f.relative_to(d).as_posix(), d)
        except (OSError, ValueError):
            continue
        if not s["tests"]:
            continue
        out["suites"] += 1
        out["tests"] += len(s["tests"])
        out["gherkin"] += sum(bool(t["etapes"]) for t in s["tests"])
        out["avec_xray"] += sum(any(_cle_xray().match(g) for g in t["tags"]) for t in s["tests"])
    for p in synchro.CONNAISSANCE + ("conception/",):
        r = d / p.rstrip("/")
        n = sum(1 for f in r.rglob("*") if f.is_file()) if r.is_dir() else 0
        if n:
            out["connaissance"][p.rstrip("/")] = n
    out["a_adopter"] = out["tests"] > 0
    return out


def _gherkin(suite: dict, t: dict) -> str:
    mots = EN if t["langue"] == "en" else FR
    lignes = [f"# language: {t['langue'] or 'fr'}"]
    tags = [g for g in t["tags"] if not _cle_xray().match(g)]
    if tags:
        lignes.append(" ".join("@" + re.sub(r"\s+", "_", g) for g in tags))
    lignes.append(f"{'Feature' if t['langue'] == 'en' else 'Fonctionnalité'}: {suite['titre']}")
    if t["doc"]:
        lignes.append(f"  {t['doc']}")
    lignes.append(f"  {'Scenario' if t['langue'] == 'en' else 'Scénario'}: {t['nom']}")
    lignes += [f"    {mots[m]} {texte}" for m, texte in t["etapes"]]
    return "\n".join(lignes) + "\n"


def importer_scenarios(tests: list[str] | None = None) -> dict:
    """Les tests Gherkin du dépôt (tous, ou ceux donnés « fichier::nom ») deviennent des scénarios BDD validés (ils
    tournent déjà) ; un scénario existant n'est jamais touché. Décision de l'automaticien (bouton de l'écran)."""
    from atelier.discovery import carte
    from atelier.generation import bdd

    a = analyser()
    choisis = set(tests or [])
    crees, deja, refus = [], [], []
    for s in a["suites"]:
        suite = None
        for t in s["tests"]:
            if not t["gherkin"] or (choisis and t["id"] not in choisis):
                continue
            if t["deja"] or bdd.charger(t["cle_bdd"]):
                deja.append(t["cle_bdd"])
                continue
            suite = suite or lire_suite(s["suite"])
            brut = next(x for x in suite["tests"] if x["nom"] == t["nom"])
            try:
                bdd.creer(t["cle_bdd"], t["nom"], jdd=t["jdd"])
                bdd.depuis_texte(t["cle_bdd"], _gherkin(suite, brut))
                m = bdd.charger(t["cle_bdd"])
                m.update(application=carte.app_courante() or "", origine={"type": "depot", "suite": s["suite"], "test": t["id"]})
                if t["jdd"]:
                    m["jdd"] = t["jdd"]
                bdd.sauver(m)
                try:
                    bdd.valider(t["cle_bdd"])  # le test tourne déjà : ses étapes sont les bonnes
                except ValueError:
                    pass  # contrôle de gravité haute : reste en brouillon, à relire dans Test Design
                crees.append(t["cle_bdd"])
            except Exception as e:  # noqa: BLE001 — un test illisible n'empêche pas les autres
                refus.append({"test": t["id"], "erreur": str(e)[:200]})
    return {"crees": crees, "deja": deja, "refus": refus}


def creer_parcours(choix: list[dict]) -> dict:
    """choix : [{suite, nom, garder}] (plusieurs suites au même nom = un seul parcours). Chaque suite gardée devient un
    parcours (ou rejoint celui qui porte déjà ce nom) ; les scénarios de ses tests y sont rattachés."""
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.generation import bdd

    a = {s["suite"]: s for s in analyser()["suites"]}
    par_nom = {p["nom"].lower(): p["id"] for p in pu.lister()}
    crees, rattaches = [], 0
    for c in choix:
        if not c.get("garder") or c.get("suite") not in a:
            continue
        nom = str(c.get("nom") or a[c["suite"]]["nom"]).strip()
        if not nom:
            continue
        pid = par_nom.get(nom.lower())
        if not pid:
            p = pu.enregistrer("", {"nom": nom, "objectif": a[c["suite"]]["doc"][:500] or f"Parcours repris de la suite {c['suite']}"})
            pid = par_nom[nom.lower()] = p["id"]
            crees.append(pid)
        for t in a[c["suite"]]["tests"]:
            m = bdd.charger(t["cle_bdd"])
            if m and not m.get("parcours"):
                m["parcours"] = pid
                bdd.sauver(m)
                rattaches += 1
    return {"parcours_crees": crees, "scenarios_rattaches": rattaches}


# keyword de garde : il touche un écran « au cas où » (popup, erreur), ce n'est pas un passage par cet écran
CONDITIONNEL = re.compile(r"(?i)\bsi\b.*\b(affich|pr[ée]sent|visible|ouvert|n[ée]cessaire)|\bau besoin\b|\b[ée]ventuel")


# fichiers de locators partagés importés comme « écrans » : dialogues d'erreur, popups communes ; jamais un écran de parcours
PAS_UN_ECRAN = {"common", "commun", "communs", "shared", "global", "popups"}


def _feature(fichier: str) -> str:
    """Fonctionnalité d'un fichier du dépôt : tests/vol/vol.robot, resources/locators/vol/… → « vol »."""
    parts = [x for x in str(fichier or "").replace("\\", "/").split("/") if x]
    for racine in ("tests", "locators", "keywords", "steps", "pages", "variables"):
        if racine in parts and parts.index(racine) + 1 < len(parts) - 1:
            return parts[parts.index(racine) + 1].lower()
    return ""


def _ecrans_par_tests_du_depot() -> dict[str, dict]:
    """Écran de la carte -> {clé Xray du test: [(identité du locator, fonctionnalité de son fichier)]} : écrans que le
    CORPS des tests traverse (étapes Quand / Alors et ce qu'elles appellent). Ne comptent ni le préambule (« Étant donné » :
    connexion, écran de départ), ni les keywords de garde (« … si affichée »), ni le socle commun appelé par la plupart des
    tests : ils touchent des écrans sans que le parcours y passe."""
    from atelier.discovery import connaissance

    g = connaissance.construire()
    N = g.noeuds

    def sortants(i, t, corps=False):
        return [x.vers for x in g.sortants(i) if x.type == t and x.vers in N and not (corps and x.proprietes.get("etape") == "preambule")]

    tests = [i for i, n in N.items() if n.type == "test_robot"]
    fermetures = {}
    for tid in tests:
        vus, pile = set(), sortants(tid, "appelle", corps=True)
        while pile:
            k = pile.pop()
            if k in vus or N[k].type != "keyword" or CONDITIONNEL.search(N[k].libelle):
                continue
            vus.add(k)
            pile += sortants(k, "appelle")
        fermetures[tid] = vus
    appels: dict[str, int] = {}
    for vus in fermetures.values():
        for k in vus:
            appels[k] = appels.get(k, 0) + 1
    socle = {k for k, nb in appels.items() if len(tests) >= 5 and nb / len(tests) >= 0.6}
    out: dict[str, dict] = {}
    for tid, vus in fermetures.items():
        cles = N[tid].proprietes.get("cles_xray") or []
        if not cles:
            continue
        for k in vus - socle:
            for loc in sortants(k, "utilise"):
                p = N[loc].proprietes
                if not p.get("fichier"):  # locator de la carte : atteint par celui du dépôt qui lui correspond
                    continue
                ident = connaissance.identifiant_locator(p.get("valeur") or "") or loc
                feat = _feature(p.get("fichier"))
                for c in p.get("correspond_a") or []:
                    for e in (x.de for x in g.entrants(c) if x.type == "contient"):
                        if N.get(e) and N[e].type == "ecran" and N[e].source == "carte" and N[e].libelle.lower() not in PAS_UN_ECRAN:
                            for cle in cles:
                                out.setdefault(e, {}).setdefault(cle, set()).add((ident, feat))
    return out


def _ecrans_du_parcours(cles: set, statiques: dict, features: set) -> set[str]:
    """Écrans (nœuds) que les tests du parcours traversent. Un écran d'une AUTRE fonctionnalité n'est retenu que s'il
    apporte un élément que les écrans du parcours n'ont pas : un widget partagé (calendrier, choix des passagers déclaré
    pour la nuitée et réutilisé par le vol) ne fait pas entrer l'écran de la nuitée dans le parcours du vol."""
    touches = {e: set().union(*[v for k, v in d.items() if k in cles]) for e, d in statiques.items() if cles & set(d)}
    if not features:
        return set(touches)
    propres = {e for e, x in touches.items() if any(f in features for _, f in x)}
    idents_propres = {i for e in propres for i, _ in touches[e]}
    autres = {e for e, x in touches.items() if e not in propres and {i for i, _ in x} - idents_propres}
    return propres | autres


SOURCE_DEDUITE = "tests du parcours"


def _retirer_deduits_perimes(q: dict, justifies: set) -> int:
    """Écrans DÉDUITS du dépôt pour ce parcours (à valider, posés par l'atelier) que plus aucun test ne justifie : la
    relation et l'écran du parcours sont retirés. Un écran observé, validé ou déclaré à la main n'est jamais touché."""
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.domain import declarations

    rels = declarations.charger()["relations"]
    n = 0
    for eid in list(q.get("ecrans") or []):
        if eid in justifies:
            continue
        try:
            nid = pu._noeud_ecran(eid)
        except KeyError:
            continue
        rid = f"{q['noeud']}|contient|{nid}"
        r = rels.get(rid)
        if not r or r.get("provenance") != "déduit" or r.get("statut") == "validé" or not str(r.get("source", "")).startswith(SOURCE_DEDUITE):
            continue
        declarations.supprimer_relation(rid, r.get("statut", "à valider"), auteur="ia")
        q["ecrans"].remove(eid)
        n += 1
    return n


def _features_des_tests(cles: set) -> set[str]:
    """Fonctionnalités (dossiers tests/<f>/) des tests Robot qui portent ces clés."""
    from atelier.execution import depot_robot

    try:
        return {_feature(t["fichier"]) for t in depot_robot.lire_depot()["tests"].values()
                if set(t.get("cles_xray") or []) & cles} - {""}
    except Exception:  # noqa: BLE001 — dépôt illisible : aucune préférence de fonctionnalité
        return set()


SOURCE_RUN = "run cartographié des tests du parcours"


def _canoniques() -> dict:
    """Identifiant d'écran (fusionnés compris) -> identifiant courant : un écran fusionné ne compte qu'une fois."""
    from atelier.discovery import carte

    out = {}
    for e in carte.ecrans():
        out[e["id"]] = e["id"]
        for i in e.get("ids_fusionnes") or []:
            out.setdefault(i, e["id"])
    return out


def _cles_des_parcours() -> dict:
    """{parcours: clés de ses tests} (clé du scénario BDD et clé Xray quand elle diffère)."""
    from atelier.discovery import parcours_utilisateur as pu
    from atelier.generation import bdd, conception

    out = {}
    scenarios = [(b["cle"], (bdd.charger(b["cle"]) or {}).get("parcours")) for b in bdd.lister()]
    for p in pu.lister():
        cles = set()
        for cle, parcours in scenarios:
            if parcours == p["id"]:
                cles.add(cle)
                try:
                    cles.add(conception.cle_xray_du_scenario(cle) or cle)
                except Exception:  # noqa: BLE001 — scénario sans test Xray : sa clé suffit
                    pass
        out[p["id"]] = cles
    return out


def _ecrans_du_corps(cles: set, canon: dict, depart: str = "") -> tuple[set, set]:
    """(écrans vus dans le CORPS des tests, tests dont la trace fait foi). Le corps exclut la mise en situation
    (connexion) et la clôture (déconnexion). Seule la trace la plus récente compte, et seulement si ses phases viennent
    de la structure du test : une trace plus ancienne confondait corps et clôture, elle ne prouve rien.
    depart : écran de départ choisi pour le parcours ; ce que le test traverse AVANT d'y arriver ne compte pas."""
    from atelier.discovery import carte

    c = lambda i: canon.get(i, i)  # noqa: E731
    vus, fiables = set(), set()
    for cle, liste in carte.traces().items():
        if cle not in cles or not liste or liste[0].get("phases") != "structure":
            continue
        fiables.add(cle)
        corps = [e for e in liste[0].get("etapes") or [] if e.get("phase") == "corps"]
        if depart:
            debut = next((k for k, e in enumerate(corps) if depart in (c(e.get("ecran") or ""), c(e.get("de") or ""))), None)
            if debut is not None:
                premier = corps[debut]
                corps = corps[debut:]
                if c(premier.get("ecran") or "") == depart and c(premier.get("de") or "") != depart:
                    corps = [{**premier, "de": ""}] + corps[1:]  # on ARRIVE au départ : l'écran d'avant n'en fait pas partie
        if corps and corps[0].get("type") == "passage" and corps[0].get("de"):
            vus.add(c(corps[0]["de"]))  # l'écran d'où part la première action du corps
        vus |= {c(e["ecran"]) for e in corps if e.get("ecran")}
    return vus, fiables


def _ecrans_communs(ecrans: list[dict], cles_par_parcours: dict) -> set:
    """Écrans que traversent les tests d'au moins la moitié des parcours (trois au moins) : connexion, choix du profil,
    tableau de bord, déconnexion. Ce sont des écrans de service, pas des étapes d'un parcours en particulier."""
    avec = {pid: c for pid, c in cles_par_parcours.items() if c and any(c & set(e.get("utilise_par") or []) for e in ecrans)}
    seuil = max(3, -(-len(avec) // 2))
    return {e["id"] for e in ecrans if sum(1 for c in avec.values() if c & set(e.get("utilise_par") or [])) >= seuil}


def _du_sujet(e: dict, nom_parcours: str) -> bool:
    """L'écran porte le nom du parcours (« login » pour le parcours Login) : commun aux autres, mais sujet de celui-ci."""
    mots = lambda t: {m[:5] for m in re.findall(r"[a-zà-ÿ]{4,}", str(t or "").lower().replace("_", " "))}  # noqa: E731
    return bool(mots(nom_parcours) & mots(" ".join(str(e.get(k) or "") for k in ("nom", "titre", "module"))))


def _traverses_du_parcours(nom: str, cles: set, ecrans: list[dict], communs: set, canon: dict, depart: str = "") -> tuple[list[str], str]:
    """(écrans du parcours d'après ses runs, règle appliquée). Test par test : si sa trace distingue les phases, seuls
    les écrans de son corps comptent ; sinon ses écrans comptent, sauf les écrans de service communs à la plupart des
    parcours. Un parcours qui EST la connexion (suite technique) garde ses écrans communs : ils sont son sujet."""
    corps, fiables = _ecrans_du_corps(cles, canon, canon.get(depart, depart) if depart else "")
    sujet_technique = bool(TECHNIQUE.match(re.sub(r"\s+", "_", (nom or "").strip().lower())))
    gardes, joues = [], set()
    for e in ecrans:
        par = cles & set(e.get("utilise_par") or [])
        if not par:
            continue
        joues |= par
        if e["id"] in corps or (par - fiables and (sujet_technique or e["id"] not in communs or _du_sujet(e, nom))):
            gardes.append(e["id"])
    # « corps » : tous les tests du parcours qui ont été joués ont une trace qui fait foi (un test jamais joué ne compte pas)
    return gardes, "corps" if fiables and not (joues - fiables) else "communs" if not fiables else "mixte"


def assainir_parcours(appliquer: bool = False, seulement_prouves: bool = False) -> dict:
    """Écrans rattachés à tort à un parcours par un run cartographié : doublons (deux identifiants d'un même écran
    fusionné), écrans de la mise en situation ou de la clôture, écrans de service communs à la plupart des parcours.
    Sans « appliquer » : la liste seulement. Jamais touché : un écran ajouté ou validé à la main, un écran venu d'une
    Discovery, le point de départ choisi. Un écran écarté ici n'est pas « rejeté » : un run dont le corps y passe le
    rattachera de nouveau."""
    from atelier.discovery import carte, connaissance, parcours_utilisateur as pu
    from atelier.domain import declarations

    ecrans = sorted(carte.ecrans(), key=lambda e: e.get("cree") or "")
    par_id = {e["id"]: e for e in ecrans}
    canon, cles_pp = _canoniques(), _cles_des_parcours()
    communs = _ecrans_communs(ecrans, cles_pp)
    nom_de = lambda i: (par_id.get(i) or {}).get("nom") or i  # noqa: E731
    bilan = {}
    for p in pu.lister():
        with pu._verrou:
            q = pu._lire(p["id"])
            actuels = list(q.get("ecrans") or [])
            gardes, doublons, retires, vus = [], [], [], set()
            justes, regle = _traverses_du_parcours(q.get("nom") or p["id"], cles_pp.get(p["id"]) or set(), ecrans, communs, canon,
                                                   q.get("point_depart_ecran") or "")
            if seulement_prouves and regle != "corps":  # après un run : seuls les parcours dont TOUS les tests font foi
                continue
            relations = declarations.charger()["relations"]
            depart = canon.get(q.get("point_depart_ecran") or "", "")
            for eid in actuels:
                c = canon.get(eid, eid)
                if c in vus:
                    doublons.append(eid)
                    continue
                vus.add(c)
                try:
                    rid = pu._relation_ecran(q, c)
                except KeyError:
                    gardes.append(eid)
                    continue
                r = relations.get(rid) or {}
                du_run = str(r.get("source", "")).startswith(SOURCE_RUN)
                if du_run and cles_pp.get(p["id"]) and c not in justes and c != depart:
                    retires.append((eid, rid, "écran de service commun aux parcours" if c in communs else "hors du corps des tests"))
                else:
                    gardes.append(eid)
            if not gardes and retires:  # jamais un parcours vidé : on ne retire rien, on le signale
                bilan[p["id"]] = {"nom": q.get("nom"), "regle": regle, "garde": [nom_de(canon.get(e, e)) for e in actuels], "retire": [], "doublons": [],
                                  "alerte": "tous ses écrans viennent de la mise en situation : à dérouler ou à cadrer"}
                continue
            if not doublons and not retires:
                continue
            bilan[p["id"]] = {"nom": q.get("nom"), "regle": regle, "garde": [nom_de(canon.get(e, e)) for e in gardes],
                              "retire": [{"ecran": nom_de(canon.get(e, e)), "motif": m} for e, _, m in retires],
                              "doublons": [nom_de(canon.get(e, e)) for e in doublons]}
            if appliquer:
                hors = q.setdefault("ecrans_hors_perimetre", {})
                for eid, rid, motif in retires:
                    if rid in relations:
                        declarations.supprimer_relation(rid, relations[rid].get("statut", "validé"))
                    # rien n'est effacé : l'écran reste dans la carte, et le parcours garde la trace qu'il l'a écarté et pourquoi
                    hors[canon.get(eid, eid)] = {"motif": motif, "date": pu._maintenant()}
                q["ecrans"] = gardes
                pu._journal(q, "écrans assainis", detail=f"{len(retires)} écran(s) hors parcours retiré(s), {len(doublons)} doublon(s)")
                q["modifie"] = pu._maintenant()
                pu._ecrire(q)
    if appliquer and bilan:
        connaissance.vider_cache()
    return {"applique": bool(appliquer), "parcours": bilan,
            "ecrans_de_service": sorted(nom_de(i) for i in communs)}


def ecrans_des_parcours(depuis_depot: bool = True) -> dict:
    """À chaque parcours, les écrans que ses tests traversent, dans l'ordre où la carte les a découverts :
    - run cartographié : les écrans vus dans le CORPS de ses tests (ni la mise en situation, ni la clôture) ; quand la
      trace ne distingue pas le corps, les écrans de service communs à la plupart des parcours sont écartés ; fait
      observé, lien validé ;
    - depuis_depot : écrans dont les locators sont utilisés par les keywords de ses tests Robot (dépôt relié à la carte)
      : lien déduit, proposé « à valider ». Les écrans de passage (chargement, erreur) ne sont jamais déduits.
    Un lien retiré ou rejeté n'est jamais repris."""
    from atelier.discovery import carte, connaissance, parcours_utilisateur as pu
    from atelier.domain import declarations
    from atelier.generation import bdd

    ecrans = sorted(carte.ecrans(), key=lambda e: e.get("cree") or "")
    statiques = _ecrans_par_tests_du_depot() if depuis_depot else {}
    bilan, deduits_total = {}, 0
    canon, cles_pp = _canoniques(), _cles_des_parcours()
    communs = _ecrans_communs(ecrans, cles_pp)
    for p in pu.lister():
        cles = {b["cle"] for b in bdd.lister() if (bdd.charger(b["cle"]) or {}).get("parcours") == p["id"]}
        if not cles:
            continue
        retenus = _ecrans_du_parcours(cles, statiques, _features_des_tests(cles)) if statiques else set()
        # clés que la carte retient par écran : la clé Xray du test (scénarios repris du dépôt : clé BDD = clé Xray)
        traverses, regle = _traverses_du_parcours(p.get("nom") or p["id"], cles | (cles_pp.get(p["id"]) or set()), ecrans, communs, canon,
                                                  pu._lire(p["id"]).get("point_depart_ecran") or "")
        # un parcours dont tous les tests ont une trace qui fait foi est connu par ses écrans TRAVERSÉS : plus rien n'est
        # déduit des locators du dépôt (une page de locators couvre plusieurs écrans, ce n'est pas un écran)
        deduits = [] if regle == "corps" else [
            e["id"] for e in ecrans if e["id"] not in traverses and not pu.ecran_transitoire(e)
            and f"ecran:{e.get('nom') or e['id']}" in retenus]
        with pu._verrou:
            q = pu._lire(p["id"])
            retires = _retirer_deduits_perimes(q, set(traverses) | set(deduits)) if depuis_depot or regle == "corps" else 0
            if not traverses and not deduits:
                if retires:
                    pu._ecrire(q)
                continue
            ajoutes = proposes = 0
            deja = {canon.get(x, x) for x in q["ecrans"]}  # un écran fusionné depuis n'est pas rattaché une seconde fois
            for eid, observe in [(e, True) for e in traverses] + [(e, False) for e in deduits]:
                if eid in q.get("ecrans_retires", []) or eid in deja:
                    continue
                if eid in (q.get("ecrans_hors_perimetre") or {}):
                    if not observe:
                        continue  # écarté du parcours : une simple déduction du dépôt ne le ramène pas
                    q["ecrans_hors_perimetre"].pop(eid, None)  # le corps d'un test y passe désormais : il revient
                deja.add(eid)
                try:
                    nid = pu._noeud_ecran(eid)
                except KeyError:
                    continue
                rid = f"{q['noeud']}|contient|{nid}"
                if declarations.est_rejete(rid):
                    continue
                q["ecrans"].append(eid)
                if rid not in declarations.charger()["relations"]:
                    if observe:
                        declarations.ajouter_relation(q["noeud"], nid, "contient", auteur="automaticien",
                                                      source=f"run cartographié des tests du parcours « {q['nom']} »")
                    else:
                        declarations.ajouter_relation(q["noeud"], nid, "contient", auteur="ia",
                                                      source=f"tests du parcours « {q['nom']} » : leurs keywords utilisent les locators de l'écran")
                ajoutes += observe
                proposes += not observe
            if ajoutes or proposes or retires:
                pu._journal(q, "écrans des tests du parcours",
                            detail=f"{ajoutes} écran(s) traversé(s) au run cartographié, {proposes} déduit(s) du dépôt (à valider)"
                                   + (f", {retires} déduction(s) périmée(s) retirée(s)" if retires else ""))
                q["modifie"] = pu._maintenant()
                pu._ecrire(q)
        bilan[p["id"]] = ajoutes + proposes
        deduits_total += proposes
    connaissance.vider_cache()
    # ce que le corps des tests ne prouve plus sort du parcours (écrans de la mise en situation ou d'avant le départ,
    # rattachés par un run plus ancien) — seulement pour les parcours dont tous les tests ont une trace qui fait foi
    assainis = assainir_parcours(appliquer=True, seulement_prouves=True)["parcours"]
    return {"parcours": bilan, "deduits_du_depot": deduits_total,
            "assainis": {pid: len(b["retire"]) + len(b["doublons"]) for pid, b in assainis.items()}}


def importer_locators() -> dict:
    """Amorce la carte avec les locators des pages du dépôt (Page Object Model : une page ≈ un écran)."""
    from atelier.discovery import carte_outils

    # pages en .resource, ou fichiers de locators en .robot sous resources/locators (convention de nombreux dépôts)
    total = {"ecrans_crees": 0, "locators_importes": 0}
    for motif in ("**/*.resource", "resources/locators/**/*.robot"):
        r = carte_outils.map_import_existing(motif)
        total = {k: total[k] + r.get(k, 0) for k in total}
    return total
