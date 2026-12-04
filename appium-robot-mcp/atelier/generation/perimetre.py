"""Points d'entrée de l'automatisation : l'automaticien désigne un PARCOURS, une USER STORY ou un TEST PLAN Xray ; l'atelier
le résout en tests Xray, puis dépose une demande que le MCP (Claude Code ou Cursor) déroule test par test
(docs/AUTOMATISATION_MULTI_CIBLES.md § 4.6).

Pour chaque test : scénario BDD présent (clé BDD = clé Xray pour un dépôt adopté, sinon clé Xray retenue à la publication),
implémentations existantes par technologie (Robot : clé Xray en tag ; Kotlin : @Xray("CLE") ou méthode tam_<n>_… dans le
projet Kotlin), et « à concevoir » s'il n'a ni scénario BDD ni Gherkin.
"""
from __future__ import annotations

import re
from pathlib import Path

ENTREES = {"parcours": "Parcours", "us": "User Story", "plan": "Test Plan Xray", "test": "Test existant", "libre": "Expression libre",
           "tests": "Sélection de tests"}  # tests : clés séparées par des virgules (chemins MBT retenus, sélection d'écran)
SEUIL_LIBRE = 0.25  # mots communs (Jaccard) entre l'expression libre et le titre d'un test pour le proposer comme existant

CONSIGNE_LIBRE = ("Automatise avec le MCP de l'atelier, technologie « {techno} », la demande de l'automaticien : « {texte} ». "
                  "1) {recherche}2) sinon conçois le scénario BDD depuis le Knowledge Graph, les parcours et les exigences "
                  "(knowledge_graph, discovery_parcours_cadre, test_design_proposer ou discovery_parcours_vers_bdd), au statut "
                  "brouillon, sans donnée littérale (jeu de données) ; s'il manque une connaissance (écran jamais découvert), "
                  "arrête-toi et dis quelle Discovery faire ; 3) check_jdd, studio_socle(), studio_plan_automatisation(cle) ; "
                  "4) studio_generer_depuis_bdd(cle, ecrire=True, technologie=\"{techno}\") et complète ce qui reste « à implémenter » ; "
                  "5) contrôle (dry-run Robot, ou compilation Kotlin) ; {execution}6) ne publie rien dans Xray et ne valide rien : "
                  "généré, exécuté et validé par la QA restent distincts. Si le scénario BDD d'un test ne peut pas réussir tel quel (étapes incohérentes), ne le modifie pas et ne génère rien pour ce test : écris ta version corrigée dans studio/demandes_cursor/<identifiant de la demande>_bdd_propose_<clé du test>.feature (Gherkin complet, avec une ligne « # Test : <clé du test> » en tête), pose UNE question qui résume les corrections, puis termine : l'automaticien l'applique d'un clic sur l'écran de la demande et la reprend. Termine par atelier_demande_terminee avec la clé du "
                  "scénario BDD, le fichier écrit et l'état (automatisé et vérifié / à concevoir / bloqué : raison).")
RECHERCHE = ("cherche d'abord l'existant (scénarios BDD, tests Xray : xray_search_tests, parcours, keywords) : si un test couvre "
             "déjà la demande, automatise-le plutôt que d'en créer un ; ")
EXECUTION = "vérifie par un vrai run (run_tests) ; un échec de l'application est qualifié, jamais masqué ; "
CLE = re.compile(r"^[A-Z][A-Z0-9_]+-\d+$")

CONSIGNE = ("Automatise avec le MCP de l'atelier, technologie « {techno} », les tests suivants ({entree} {reference}) : {tests}. "
            "Pour chaque test, dans l'ordre : 1) scénario BDD : s'il manque, crée-le depuis Xray (Gherkin, ou étapes du test "
            "manuel) ; s'il n'y a rien à reprendre, propose les cas (test_design_proposer) et arrête-toi pour ce test ; "
            "2) check_jdd, studio_socle(), studio_plan_automatisation(cle) ; une étape formulée autrement qu'un keyword "
            "existant se lie sans réécrire Xray (décision de l'automaticien : la proposer, ne pas la prendre) ; "
            "3) studio_generer_depuis_bdd(cle, ecrire=True, technologie=\"{techno}\") ; complète ce qui reste « à implémenter » "
            "dans les pages / Page Objects existants, sans wrapper 1:1 ; 4) contrôle (dry-run Robot, ou compilation Kotlin) ; "
            "5) vérifie par un vrai run (run_tests) ; un échec de l'application est qualifié, jamais masqué ; MISE AU POINT : après un échec, ne relance pas tout le test : corrige puis run_tests_reprise(test, depuis_etape=<étape en échec>) (l'application est restée sur l'écran de l'échec) ; un seul run complet final pour la preuve ; lance SEULEMENT le test de "
            "la demande (identifiant « fichier::nom du test », jamais la suite entière) ; puis atelier_demande_impact(<identifiant de "
            "la demande>) : rejoue uniquement « a_rejouer_par_agent », jamais « a_rejouer_par_vous » (tests sensibles, cités dans ton "
            "compte rendu) ; 6) ne publie rien "
            "dans Xray (publication par l'automaticien). Si le scénario BDD d'un test ne peut pas réussir tel quel (étapes incohérentes), ne le modifie pas et ne génère rien pour ce test : écris ta version corrigée dans studio/demandes_cursor/<identifiant de la demande>_bdd_propose_<clé du test>.feature (Gherkin complet, avec une ligne « # Test : <clé du test> » en tête), pose UNE question qui résume les corrections, puis termine : l'automaticien l'applique d'un clic sur l'écran de la demande et la reprend. Termine par atelier_demande_terminee : pour chaque test, automatisé et "
            "vérifié / à concevoir / bloqué (raison).")


EXISTANT = (" EXISTANT : tu AJOUTES, tu ne modifies pas. Nouveaux keywords, nouveaux locators, nouveau test : oui. Corps "
            "d'un keyword existant, valeur d'un locator existant, test existant, Settings / Variables d'un fichier partagé : "
            "jamais. Un keyword ne porte jamais le nom d'un keyword existant d'un autre fichier (Robot ne saurait plus lequel "
            "appeler) : réutilise-le, ou donne un autre nom. Si un keyword existant doit vraiment changer (il est faux pour ton "
            "test), ne le change pas : pose la question (atelier_question, nature validation) avec la modification proposée et "
            "les tests qui l'utilisent. Avant de terminer, atelier_demande_impact doit montrer « existant_modifie » vide.")


REGLES_CODE = (" Organisation du code : une page par ÉCRAN (resources/pages/<application>/<écran>.resource), jamais nommée "
                "d'après un test ; les locators d'un écran vont dans le fichier que sa page importe déjà "
                "(resources/locators/<écran>.resource), jamais dans un second fichier pour le même écran ; une étape sans écran "
                "va dans la page de l'écran où elle se passe ; un message attendu se vérifie par le keyword générique "
                "(« le message « ${message} » s'affiche »), pas par un keyword par message.")


def reperes_pour_l_agent(cles: list[str]) -> str:
    """Ce que l'agent doit savoir du jeu de données et de l'existant pour ces tests : les données générées à chaque run
    (à ne jamais figer) et les autres scénarios de leurs parcours (leurs keywords sont à réutiliser, pas à dupliquer)."""
    from atelier.generation import bdd

    morceaux, parcours, vars_ = [], set(), set()
    for c in cles:
        m = bdd.charger(c) or {}
        parcours.add(m.get("parcours") or "")
        for s in m.get("scenarios") or []:
            vars_ |= {e.get("variable") for e in s.get("etapes") or [] if e.get("variable")}
    try:
        from atelier.discovery import donnees

        gen = sorted(v["cle"] for v in donnees.variables()
                     if v["cle"] in vars_ and (v.get("source") or {}).get("type") == "generateur")
    except Exception:  # noqa: BLE001
        gen = []
    if gen:
        morceaux.append(f" Données générées : {', '.join(gen)} prennent une valeur neuve à chaque test ({{{{gen:…}}}} du jeu, "
                        "renouvelée par l'initialisation) : ne les fige jamais, ne les recrée pas dans le test ; un test qui "
                        "les envoie avec succès crée une donnée réelle et porte le tag consomme_donnee.")
    parcours.discard("")
    autres = [b for b in bdd.lister() if b.get("parcours") in parcours and b["cle"] not in cles]
    if autres:
        morceaux.append(" Autres scénarios du même parcours (lis-les avant d'écrire un keyword, réutilise leurs étapes) : "
                        + " ; ".join(f"{b['cle']} « {b['titre'][:80]} » ({b['statut']})" for b in autres[:8]) + ".")
    return "".join(morceaux)


def _bdd_par_cle_xray() -> dict[str, str]:
    """Clé Xray -> clé du scénario BDD (identiques pour un dépôt adopté ; sinon clé Xray retenue à la publication)."""
    from atelier.generation import bdd, conception

    out = {}
    for b in bdd.lister():
        x = conception.cle_xray_du_scenario(b["cle"]) or (b["cle"] if CLE.match(b["cle"]) else "")
        if x:
            out.setdefault(x, b["cle"])
    return out


def _implementations() -> dict[str, dict]:
    """Clé Xray -> {technologie: [fichiers]} : Robot (tag), Kotlin (@Xray ou méthode tam_<n>_ du projet Kotlin)."""
    from atelier.domain import projet
    from atelier.execution import depot_robot

    out: dict[str, dict] = {}
    try:
        for t in depot_robot.lire_depot()["tests"].values():
            for k in t.get("cles_xray") or []:
                out.setdefault(k, {}).setdefault("robot", []).append(f"{t['fichier']}::{t['nom']}")
    except Exception:  # noqa: BLE001  (dépôt illisible : pas d'implémentation Robot connue)
        pass
    try:
        racine = projet.safe_path(dossier_kotlin())
    except ValueError:  # dépôt Kotlin hors des racines autorisées : aucune implémentation Kotlin lue
        racine = projet.PROJECT_DIR / "uiautomator"
    if racine.exists():
        for f in racine.rglob("*.kt"):
            try:
                texte = f.read_text("utf-8", errors="replace")
            except OSError:
                continue
            rel = relatif_projet(f)
            cles = set(re.findall(r'@Xray\("([A-Z][A-Z0-9_]+-\d+)"\)', texte))
            cles |= {f"{p.upper()}-{n}" for p, n in re.findall(r"\bfun\s+([a-z][a-z0-9]*)_(\d+)_\w*\(", texte)}
            for k in cles:
                techno = "espresso" if "espresso" in texte.lower() else "uiautomator"
                out.setdefault(k, {}).setdefault(techno, []).append(rel)
    return out


def consigne_reprise(did: str) -> str:
    """Ce que l'agent doit savoir pour reprendre une automatisation : où la précédente s'est arrêtée (compte rendu) et
    les réponses déjà données à ses questions. Rien de ce qui est fait (BDD, script, run) n'est à refaire."""
    from atelier.integrations import boite_cursor, questions_agent

    d = next((x for x in boite_cursor._lire() if x["id"] == did), None)
    if not d:
        raise KeyError(f"Demande à reprendre inconnue : {did}")
    cr = " ".join(str(d.get("erreur") or d.get("resultat") or "").split())[:1500]
    reponses = [f"« {q['question']} » → " + " ".join(x for x in (q.get("choix"), q.get("reponse")) if x)
                for q in questions_agent.lister(did, limite=20) if q["statut"] == "répondue"]
    return (f" REPRISE de la demande {did} ({d.get('statut', '')}). "
            + (f"Où elle s'est arrêtée : {cr} " if cr else "")
            + ("Réponses déjà données : " + " ; ".join(reponses) + ". " if reponses else "")
            + "Ne refais pas ce qui existe déjà (scénario BDD, script, keywords, run) : vérifie l'état réel dans l'atelier "
              "et reprends à la première étape non faite.")


def dossier_kotlin() -> str:
    """Projet Kotlin (UI Automator), sous une forme que projet.safe_path accepte :
    - l'application déclare un dépôt pour uiautomator (Paramètres › Dépôts) : son dossier, chemin absolu (le projet Kotlin
      est à sa racine, ou dans automatisation.projet_kotlin à l'intérieur) ;
    - sinon : automatisation.projet_kotlin du dépôt de tests (défaut « uiautomator »), relatif au projet."""
    from atelier.discovery import carte
    from atelier.domain import projet

    try:
        cfg = carte.config_app() if carte.app_courante() else {}
    except Exception:  # noqa: BLE001
        cfg = {}
    sous = str(((cfg or {}).get("automatisation") or {}).get("projet_kotlin") or "").strip().strip("/\\")
    d = next((x for x in projet.depots_application() if "uiautomator" in x["technologies"] and x.get("dossier")), None)
    if d:
        base = Path(d["dossier"]).expanduser()
        base = base if base.is_absolute() else projet.PROJECT_DIR / base
        return (base / sous if sous else base).resolve().as_posix()
    return sous or "uiautomator"


def relatif_projet(p: Path) -> str:
    """Chemin affiché : relatif au projet de tests s'il y est, sinon absolu (dépôt dédié d'une technologie)."""
    from atelier.domain import projet

    p = Path(p).resolve()
    try:
        return p.relative_to(projet.PROJECT_DIR.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def _cles_parcours(reference: str) -> list[str]:
    """Tests d'un parcours : ceux rattachés à son identifiant, et ceux rattachés à son nœud du graphe (les tests MBT se
    rattachent au nœud « parcours:… », pas à l'identifiant PU-…)."""
    from atelier.generation import bdd, conception

    noeuds = {reference}
    try:
        from atelier.discovery import parcours_utilisateur as pu

        noeuds |= {x["noeud"] for x in pu.lister() if x.get("id") == reference and x.get("noeud")}
    except Exception:  # noqa: BLE001 — parcours illisible : le rattachement direct reste
        pass
    return [conception.cle_xray_du_scenario(b["cle"]) or b["cle"] for b in bdd.lister() if b.get("parcours") in noeuds]


def _cles_us(reference: str) -> list[str]:
    """Tests de l'US : scénarios BDD qui portent son tag, et tests Xray reliés à l'US dans le Knowledge Graph."""
    from atelier.generation import bdd, conception

    cles = []
    for b in bdd.lister():
        m = bdd.charger(b["cle"]) or {}
        tags = set(m.get("tags") or []) | {t for s in m.get("scenarios") or [] for t in s.get("tags") or []}
        if reference in tags or f"@{reference}" in tags:
            cles.append(conception.cle_xray_du_scenario(b["cle"]) or b["cle"])
    try:
        from atelier.discovery import connaissance

        g = connaissance.construire()
        nid = f"user_story:{reference}"
        if nid in g.noeuds:
            cles += [r.vers.split(":", 1)[1] for r in g.sortants(nid) if r.type == "teste_par"]
    except Exception:  # noqa: BLE001
        pass
    return list(dict.fromkeys(cles))


def _tests_connus() -> list[dict]:
    """Tests connus de l'atelier : copie locale Xray, puis scénarios BDD qui n'y sont pas (clé, titre, type)."""
    from atelier.generation import bdd, conception
    from atelier.intelligence import patrimoine_xray

    out = [{"cle": t["cle"], "titre": t.get("resume", ""), "type": t.get("type", "")} for t in (patrimoine_xray.charger() or {}).get("tests", [])]
    vus = {t["cle"] for t in out}
    for b in bdd.lister():
        cle = conception.cle_xray_du_scenario(b["cle"]) or b["cle"]
        if cle not in vus:
            out.append({"cle": cle, "titre": b.get("titre", ""), "type": "BDD"})
            vus.add(cle)
    return out


def _test_existant(reference: str) -> dict:
    ref = reference.strip()
    t = next((x for x in _tests_connus() if x["cle"].upper() == ref.upper()), None)
    if not t:
        raise KeyError(f"Test inconnu : {ref} (ni dans la copie locale Xray, ni parmi les scénarios BDD).")
    return t


def _candidats_libres(texte: str, limite: int = 8) -> list[dict]:
    """Tests existants dont le titre partage assez de mots avec la demande en clair (les plus proches d'abord)."""
    from atelier.generation.reutilisation import mots

    voulu = mots(texte)
    if not voulu:
        return []
    notes = []
    for t in _tests_connus():
        m = mots(t["titre"])
        if m:
            score = len(voulu & m) / len(voulu | m)
            if score >= SEUIL_LIBRE:
                notes.append((score, t))
    return [{**t, "score": round(s, 2)} for s, t in sorted(notes, key=lambda x: -x[0])[:limite]]


def _cles_plan(reference: str, xray=None) -> list[dict]:
    """Tests d'un Test Plan Xray (clé, résumé, type), par pages de 100."""
    from atelier.integrations.xray import XrayClient

    x = xray or XrayClient()
    out, debut = [], 0
    while True:
        d = x.gql('query($j:String!,$s:Int){getTestPlans(jql:$j,limit:1){results{tests(limit:100,start:$s){total '
                  'results{jira(fields:["key","summary"]) testType{name}}}}}}', {"j": f'key = "{reference}"', "s": debut})
        res = d["getTestPlans"]["results"]
        if not res:
            raise KeyError(f"Test Plan Xray introuvable : {reference}")
        page = res[0]["tests"]
        out += [{"cle": t["jira"]["key"], "titre": t["jira"].get("summary", ""), "type": (t.get("testType") or {}).get("name", "")}
                for t in page["results"]]
        debut += 100
        if debut >= page["total"]:
            return out


def resoudre(entree: str, reference: str, xray=None) -> dict:
    """{entree, reference, tests: [{cle, titre, type, bdd, implementations, a_concevoir}], bilan}."""
    entree, reference = (entree or "").strip().lower(), (reference or "").strip()
    if entree not in ENTREES:
        raise ValueError(f"Point d'entrée : {', '.join(ENTREES)}.")
    if not reference:
        raise ValueError("Référence obligatoire (identifiant du parcours, clé de l'US, du Test Plan ou du test, ou la demande en clair).")
    if entree == "libre":
        bruts = _candidats_libres(reference)
    elif entree == "test":
        bruts = [_test_existant(reference)]
    elif entree == "tests":
        bruts = [_test_existant(k) for k in dict.fromkeys(x.strip() for x in reference.split(",") if x.strip())]
    elif entree == "plan":
        bruts = _cles_plan(reference.upper(), xray)
    else:
        bruts = [{"cle": c, "titre": "", "type": ""} for c in (_cles_parcours(reference) if entree == "parcours" else _cles_us(reference.upper()))]
    from atelier.generation import bdd

    par_xray, impl = _bdd_par_cle_xray(), _implementations()
    tests = []
    for t in bruts:
        cle_bdd = par_xray.get(t["cle"]) or (t["cle"] if bdd.charger(t["cle"]) else "")
        m = bdd.charger(cle_bdd) if cle_bdd else None
        tests.append({"cle": t["cle"], "titre": t["titre"] or (m or {}).get("titre", ""), "type": t["type"],
                      "bdd": cle_bdd, "implementations": impl.get(t["cle"], {}),
                      "a_concevoir": not cle_bdd and t["type"] not in ("Cucumber", "Gherkin"),
                      **({"score": t["score"]} if "score" in t else {})})
    return {"entree": entree, "libelle": ENTREES[entree], "reference": reference, "tests": tests,
            "bilan": {"tests": len(tests), "avec_bdd": sum(1 for t in tests if t["bdd"]),
                      "a_concevoir": sum(1 for t in tests if t["a_concevoir"]),
                      "robot": sum(1 for t in tests if "robot" in t["implementations"]),
                      "kotlin": sum(1 for t in tests if {"uiautomator", "espresso"} & set(t["implementations"]))}}


def automatiser(entree: str, reference: str, technologie: str = "", tests: list[str] | None = None, xray=None,
                mode: str = "", rechercher_existant: bool = True, executer: bool = True, ecran: str = "",
                reprise: str = "", precisions: str = "") -> dict:
    """Dépose la demande d'automatisation dans la boîte de l'atelier : le MCP la prend (atelier_demande_suivante).
    tests : sélection parmi le périmètre (vide = tous ; en expression libre, vide = concevoir depuis la demande).
    mode : boite / cli (vide = réglage du projet). rechercher_existant / executer : options de l'expression libre
    (chercher un test existant avant d'en concevoir un ; vérifier par un vrai run). Rien n'est jamais validé ici."""
    from atelier.generation import technologies
    from atelier.integrations import boite_cursor

    techno = technologie or technologies.par_defaut()
    technologies.obtenir(techno)  # inconnue ou indisponible : refus avant de déposer
    entree = (entree or "").strip().lower()
    p = resoudre(entree, reference, xray)
    choisis = [t for t in p["tests"] if tests and t["cle"] in tests] if entree == "libre" else \
        [t for t in p["tests"] if not tests or t["cle"] in tests]
    if entree == "libre" and not choisis:  # aucun test existant retenu : le MCP conçoit depuis la demande en clair
        texte = CONSIGNE_LIBRE.format(techno=techno, texte=" ".join(reference.split())[:600],
                                      recherche=RECHERCHE if rechercher_existant else "",
                                      execution=EXECUTION if executer else "")
        titre = f"Automatiser ({techno}) : « {' '.join(reference.split())[:80]} »"
    else:
        if not choisis:
            raise ValueError("Aucun test à automatiser dans ce périmètre.")
        texte = CONSIGNE.format(techno=techno, entree=p["libelle"].lower(), reference=reference if entree != "libre" else "en clair",
                                tests=", ".join(t["cle"] for t in choisis))
        if not executer:
            texte = re.sub(r"5\) vérifie par un vrai run.*?; 6\)", "6)", texte, count=1, flags=re.S)
        titre = f"Automatiser ({techno}) : {p['libelle']} {reference if entree != 'libre' else ''} — {len(choisis)} test(s)".replace("  ", " ")
    texte += EXISTANT
    cles = [t["cle"] for t in choisis]
    if cles:
        try:
            texte += REGLES_CODE + reperes_pour_l_agent(cles)
        except Exception:  # noqa: BLE001 — repères indisponibles : la consigne reste valable
            texte += REGLES_CODE
    if reprise:  # reprise d'une automatisation échouée ou interrompue, depuis son écran de suivi
        texte += consigne_reprise(reprise)
        titre = f"Reprise · {titre}"
    precisions = " ".join(str(precisions or "").split())[:2000]
    if precisions:
        texte += f" Précisions de l'automaticien (elles priment) : {precisions}"
    if not mode and boite_cursor.envoi() == "lien":
        # envoi jamais réglé (« lien » par défaut) : l'automatisation passe par le MCP, la demande attend donc dans la boîte
        # (atelier_demande_suivante) au lieu d'être refusée
        mode = "boite"
    d = boite_cursor.deposer(titre, texte, attendus=["studio_generer_depuis_bdd", "run_tests"], mode=mode, ecran=ecran)
    from atelier.generation import suivi_automatisation

    suivi_automatisation.enregistrer(d.get("id", ""), entree, reference, techno, cles, executer=executer)
    return {"demande": d.get("id", ""), "mode": d.get("mode", ""), "technologie": techno, "tests": cles,
            "a_concevoir": [t["cle"] for t in choisis if t["a_concevoir"]], "libre": entree == "libre" and not choisis}


# --------------------------------------------------------------------------- BDD corrigé proposé par l'agent
def _fichiers_bdd_proposes(did: str) -> list[Path]:
    from atelier.domain import projet

    d = projet.PROJECT_DIR / "studio" / "demandes_cursor"
    if not re.fullmatch(r"DC-[0-9a-f]{6,12}", did or "") or not d.is_dir():
        return []
    return sorted(d.glob(f"{did}_bdd_propose*.feature"))


def bdd_proposes(did: str) -> list[dict]:
    """Scénarios BDD corrigés que l'agent propose pour une demande (fichiers <demande>_bdd_propose*.feature, avec une
    ligne « # Test : <clé> ») : il ne modifie jamais lui-même un scénario validé. [{cle, fichier, gherkin, titre, applique}]"""
    from atelier.generation import bdd

    out = []
    for f in _fichiers_bdd_proposes(did):
        texte = f.read_text("utf-8", errors="replace")
        m = re.search(r"(?mi)^#\s*Test\s*:\s*([\w.\-]+)", texte)
        cle = m.group(1) if m else ""
        actuel = bdd.charger(cle) if cle else None
        if not actuel:
            continue  # scénario inconnu : rien à appliquer
        gherkin = "\n".join(l for l in texte.splitlines() if not l.lstrip().startswith("#") or l.lstrip().startswith("# language"))
        try:
            propose = [(e["mot"], e["texte"]) for sc in bdd.parser(gherkin)["scenarios"] for e in sc["etapes"]]
        except Exception:  # noqa: BLE001 — proposition illisible : montrée, mais pas applicable
            propose = []
        courant = [(e["mot"], e["texte"]) for sc in actuel.get("scenarios") or [] for e in sc["etapes"]]
        out.append({"cle": cle, "fichier": f.name, "titre": actuel.get("titre", ""), "gherkin": gherkin, "etapes": len(propose),
                    "applicable": bool(propose), "applique": bool(propose) and propose == courant})
    return out


def appliquer_bdd_propose(did: str, cle: str) -> dict:
    """L'automaticien applique le scénario corrigé proposé par l'agent : ses étapes remplacent celles du scénario (liens
    des étapes inchangées gardés). Décision humaine, tracée ; l'agent ne le fait jamais lui-même."""
    from atelier.domain import roles
    from atelier.generation import bdd

    roles.exiger("construire")
    p = next((x for x in bdd_proposes(did) if x["cle"] == cle), None)
    if not p:
        raise KeyError(f"Aucun BDD proposé par l'agent pour {cle} dans la demande {did}.")
    if not p["applicable"]:
        raise ValueError("La proposition de l'agent n'est pas un Gherkin lisible : la corriger dans Test Design.")
    m = bdd.depuis_texte(cle, p["gherkin"])
    jeu = ""
    try:  # le scénario lit des données et son parcours a un jeu : c'est le seul possible, il est associé d'office
        from atelier.generation import parcours_bdd

        jeu = parcours_bdd.jdd_du_scenario(m)
        if jeu:
            m = bdd.associer_jdd(cle, jeu)
    except Exception:  # noqa: BLE001 — parcours ou profil illisible : la validation dira ce qui manque
        pass
    return {"cle": cle, "etapes": p["etapes"], "statut": m.get("statut", ""), **({"jdd": jeu} if jeu else {})}
