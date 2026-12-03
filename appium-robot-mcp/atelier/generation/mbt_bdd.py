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
    sans la saisie de l'e-mail, « Checkout » ne passe pas ; sans vérification, le test ne prouve rien.
    Dans une portée (memo) : lu une fois pour tous les cas du modèle, rendu en copie (modele_bdd ne doit pas le partager)."""
    import copy

    from atelier.domain import memo

    return copy.deepcopy(memo.memoiser(("mbt_constats", m.get("id"), str(m.get("perimetre"))), lambda: _lire_constats(m)))


def _lire_constats(m: dict) -> tuple[dict, dict, str]:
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


def _saisies_par_variable(m: dict) -> dict:
    """Toutes les saisies des sessions du parcours : variable -> locator où elle a été tapée (la première fois). C'est ce
    qui dit, par exemple, que WRONG_CONFIRM va dans la confirmation du mot de passe."""
    out: dict = {}
    try:
        from atelier.discovery import parcours_utilisateur as pu, sessions_discovery

        noeud = (m.get("perimetre") or {}).get("id") or ""
        p = next((x for x in pu.lister() if x.get("noeud") == noeud), None)
        if not p:
            return out
        for s in sessions_discovery.lister():
            if (s.get("config") or {}).get("parcours") != p["id"]:
                continue
            for x in sessions_discovery._lire(s["id"]).get("saisies") or []:
                if x.get("variable") and x.get("locator"):
                    out.setdefault(x["variable"], x["locator"])
    except Exception:  # noqa: BLE001
        pass
    return out


_GUILLEMETS = re.compile(r"«\s*([^»<>]{3,160}?)\s*»")


def declencheur_erreur(etat: str, nominales: dict, par_variable: dict, verifs: list | None = None) -> dict:
    """Ce qui provoque un état d'erreur, d'après la connaissance (vérifications rapprochées) : la donnée qui remplace la
    donnée valide (« Confirmation différente… » : WRONG_CONFIRM dans la confirmation), le champ laissé vide (« Prénom
    vide »), et le message réellement observé (« Passwords did not match. »). nominales : variable -> locator des saisies
    valides ; par_variable : variable -> locator de toutes les saisies des sessions. Rien de trouvé : {}."""
    from atelier.intelligence import qaflow

    if verifs is None:
        try:
            verifs = [v for r in qaflow.regles_connaissance()["regles"] for v in r["verifications"]]
        except Exception:  # noqa: BLE001
            verifs = []
    me = qaflow._mots(etat)
    if not me or not verifs:
        return {}
    notes = sorted(((len(me & qaflow._mots(v["texte"])) / len(me), v) for v in verifs), key=lambda x: -x[0])
    meilleur = notes[0][0]
    if meilleur < 0.4:
        return {}
    retenues = [v for n, v in notes if n >= max(0.4, meilleur - 0.15)]
    out: dict = {"saisies": {}, "vider": {}, "message": ""}
    # donnée déclenchante : citée par la vérification, absente des saisies valides, tapée quelque part pendant une session
    for v in retenues:
        for d in v.get("donnees") or []:
            if d not in nominales and par_variable.get(d):
                out["saisies"][par_variable[d]] = d
    # champ laissé vide : « <libellé de la donnée> vide » (« Prénom vide ») dans le texte d'une vérification
    if not out["saisies"]:
        candidates = retenues if any(re.search(r"\bvide\b", v["texte"], re.I) for v in retenues) else \
            ([v for v in verifs if re.search(r"\bvide\b", v["texte"], re.I)] if re.search(r"manquant|vide|missing|empty", etat, re.I) else [])
        noms = _noms_variables()

        def vide_de(cle):  # une vérification « <libellé de la donnée> vide » pour cette donnée ?
            libs = qaflow._mots(noms.get(cle, "")) | qaflow._mots(cle)
            for v in candidates:
                m_ = re.search(r"((?:[\w'’]+\s+){1,3})vide\b", v["texte"], re.I)
                if not m_:
                    continue
                mots_avant = m_.group(1).split()
                if any(qaflow._mots(" ".join(mots_avant[-k:])) and qaflow._mots(" ".join(mots_avant[-k:])) <= libs for k in (1, 2, 3)):
                    return v
            return None

        out["variantes"] = []  # chaque champ dont la connaissance dit « <champ> vide … « message » » : une ligne d'exemples
        for cle, loc in nominales.items():
            v = vide_de(cle)
            msg = next(iter(_GUILLEMETS.findall(v["texte"])), "") if v else ""
            if msg:
                out["variantes"].append({"locator": loc, "cle": cle, "message": msg})
        for cle, loc in nominales.items():  # le premier champ du formulaire (ordre de saisie) qui a sa vérification « vide »
            v = vide_de(cle)
            if v:
                out["vider"][loc] = cle
                out["message"] = next(iter(_GUILLEMETS.findall(v["texte"])), "")
                out["champ_vide"] = noms.get(cle, cle).split(" ")[0]
                break
    if not out["message"]:  # le message : dans les vérifications retenues, ou celles qui citent la donnée déclenchante
        avec_donnee = [v for v in verifs if set(v.get("donnees") or []) & set(out["saisies"].values())]
        out["message"] = next((x for v in retenues + avec_donnee for x in _GUILLEMETS.findall(v["texte"])), "")
    return out if (out["saisies"] or out["vider"] or out["message"]) else {}


_SAISIE = re.compile(r"^(que )?je (renseigne|laisse|vide)\b", re.I)


def conditions_realisees(etapes: list[dict]) -> list[dict]:
    """Une condition du modèle (« Étant donné que formulaire complet… ») suivie des saisies qui la réalisent n'est pas une
    étape : elle deviendrait un keyword sans action. Elle disparaît ; la première saisie prend « Quand » (une action après
    un résultat). Une condition que rien ne réalise reste, à préciser par l'automaticien."""
    out, bloc = [], ""
    for i, e in enumerate(etapes):
        cond = e.pop("_condition", False)
        suiv = etapes[i + 1] if i + 1 < len(etapes) else {}
        if cond and _SAISIE.match(suiv.get("texte") or ""):
            if suiv.get("mot") in ("Et", "Étant donné") and out:
                suiv["mot"] = "Quand"
            continue
        if bloc == "Alors" and e.get("mot") in ("Et", "Étant donné") and _ACTION_JE.match(e.get("texte") or ""):
            e["mot"] = "Quand"  # une action après un résultat ouvre un nouveau « Quand » (pas « Et », qui la lirait comme un résultat)
        if e.get("mot") == "Quand" and out and out[-1].get("mot") == "Quand":
            e["mot"] = "Et"  # deux actions de suite : « Quand … Et … »
        if e.get("mot") in ("Étant donné", "Quand", "Alors"):
            bloc = e["mot"]
        out.append(e)
    return out


_ACTION_JE = re.compile(r"(?i)^(que )?je\b")


def _variables_generees() -> set:
    """Données dont la valeur est générée à chaque run (identifiant unique, e-mail) : un envoi accepté avec l'une d'elles
    crée une donnée réelle dans l'application."""
    try:
        from atelier.discovery import donnees

        return {v["cle"] for v in donnees.variables() if (v.get("source") or {}).get("type") == "generateur"}
    except Exception:  # noqa: BLE001
        return set()


def cree_donnee(etapes: list[dict], chemin: dict, m: dict) -> bool:
    """Le scénario crée-t-il une donnée réelle à chaque run ? Il saisit une donnée générée (unique par run) et finit sur
    un écran accepté (pas un refus) : le test doit être tagué consomme_donnee."""
    fin = (m.get("etats") or {}).get((chemin.get("etats") or [""])[-1], {})
    if fin.get("type") == "erreur" or not chemin.get("transitions"):
        return False
    generees = _variables_generees()
    return any(e.get("variable") in generees for e in etapes if e.get("variable"))


def _noms_variables() -> dict:
    try:
        from atelier.discovery import donnees

        return {v["cle"]: f"{v.get('nom') or ''} {v['cle']}" for v in donnees.variables()}
    except Exception:  # noqa: BLE001
        return {}


def _plusieurs_fins(m: dict) -> bool:
    """Le modèle a-t-il plusieurs écrans finaux observés (pied de page : une page par lien) ? Le résultat attendu du cadrage
    décrit alors l'ensemble, pas un seul de ces chemins."""
    return sum(1 for e in m.get("etats", {}).values() if e.get("final") and e.get("provenance") == "observé") > 1


_GHERKIN = re.compile(r"(?i)^(given|when|then|and|but|étant donné|etant donne|quand|alors|et|mais)\s+")


def cle_etape(texte: str) -> str:
    """Clé d'une étape pour les choix et jugements de keywords gardés dans le modèle (casse, espaces, guillemets)."""
    return " ".join(re.sub(r"[«»\"“”]", " ", str(texte or "")).split()).casefold()


def _rapprocheur():
    from atelier.domain import memo
    from atelier.generation import reutilisation

    return memo.memoiser(("mbt_rapprocheur",), reutilisation.Rapprocheur)


def _page_de(fichier: str) -> str:
    """Écran d'une page Page Object (« resources/pages/simpleqa/esim_selection_date.resource:12 » -> « esim_selection_date ») ;
    vide pour le socle commun (common, socle, keywords partagés)."""
    f = str(fichier or "").replace("\\", "/").split(":", 1)[0]
    if "/pages/" not in f:
        return ""
    stem = f.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return "" if re.search(r"(?i)common|commun|socle|partag", stem) else stem


def aligner_keywords(etapes: list[dict], m: dict) -> None:
    """Chaque étape proposée par le MBT, rapprochée des keywords du dépôt AVANT d'être retenue :
    - même étape écrite autrement : le texte devient le libellé exact du keyword existant (aucune revue ensuite) ;
    - même nom qu'un keyword d'un AUTRE écran (« je valide » de l'eSIM sur le formulaire bénéficiaire) : l'étape est
      renommée avec son écran (Robot refuse deux keywords de même nom dans une suite) ;
    - proche d'un keyword (mots, ou jugement de l'agent sur le sens) : « proches » à trancher (Reprendre / Nouveau) ;
    - choix déjà fait par l'automaticien sur ce texte (m["choix_keywords"]) : appliqué.
    Les étapes gardent « texte_origine » (clé des choix). Jamais bloquant : un dépôt illisible laisse les étapes telles quelles."""
    try:
        r = _rapprocheur()
    except Exception:  # noqa: BLE001
        return
    choix, juges = m.get("choix_keywords") or {}, m.get("jugements_keywords") or {}
    for e in etapes:
        texte = e.get("texte") or ""
        if not texte or "<" in texte:
            continue
        k = cle_etape(texte)
        e["texte_origine"] = texte
        c = choix.get(k)
        if c:
            if c.get("keyword"):
                e.update(texte=_GHERKIN.sub("", c["keyword"]).strip(), keyword=c["keyword"], alignement="choisi")
            else:
                e.update(keyword_nouveau=True, alignement="nouveau")
            continue
        try:
            x = r.etape(texte, e.get("type", ""))
        except Exception:  # noqa: BLE001
            continue
        if x["statut"] == "existant":
            page, ecran = _page_de(x.get("fichier")), (e.get("ecran") or "").split(":", 1)[-1]
            pages = _pages_ecran(ecran)
            autre = page and page not in pages and (_ecran_de_page(x.get("fichier")) or "") not in pages | {""}
            if (e.get("type") != "then" and autre and x.get("correspondance") != "arguments intégrés"):
                # même nom, autre écran (la page dit « carte : e_… » d'un autre écran) : jamais le keyword d'un autre écran
                propre = _keyword_de_la_page(r, texte, pages)  # « je valide le bénéficiaire » déjà dans la page de l'écran
                if propre:
                    e.update(alignement="proche", proches=[{"keyword": propre, "page": True}],
                             keyword_conflit={"keyword": x["keyword"], "fichier": x["fichier"]})
                else:
                    e.update(texte=f"{texte} sur l'écran « {_nom_ecran(ecran)} »", alignement="renomme",
                             keyword_conflit={"keyword": x["keyword"], "fichier": x["fichier"]})
                continue
            nom = _GHERKIN.sub("", x["keyword"]).strip()
            e.update(keyword=x["keyword"], alignement="aligne" if cle_etape(nom) != k else "existant")
            if x.get("correspondance") == "même étape (forme)":
                e["texte"] = nom
            continue
        proches = [{"keyword": p["keyword"], "score": p.get("score"), "fichier": p.get("fichier", "")} for p in x.get("proches") or []][:2]
        j = juges.get(k) or {}
        if j.get("verdict") == "reutiliser" and j.get("keyword"):
            proches = [{"keyword": j["keyword"], "agent": True, "justification": j.get("justification", "")}] + \
                      [p for p in proches if p["keyword"] != j["keyword"]][:1]
        if proches:
            e.update(alignement="proche", proches=proches)
        elif j.get("verdict") == "creer":
            e.update(alignement="nouveau_agent")


def _pages_ecran(ecran: str) -> set[str]:
    """Noms possibles du fichier Page Object d'un écran : son identifiant, son nom métier, « ecran_<id> », ses anciens ids."""
    if not ecran:
        return set()
    out = {ecran, f"ecran_{ecran}"}
    try:
        e = mbt._ecran_carte(ecran) or {}
        for n in [e.get("id"), e.get("nom"), *(e.get("ids_fusionnes") or [])]:
            if n:
                out |= {str(n), f"ecran_{n}"}
    except Exception:  # noqa: BLE001
        pass
    return out


_ECRAN_PAGE: dict = {}
_CARTE_DOC = re.compile(r"carte\s*:\s*(e_[0-9a-f]{6,})")


def _ecran_de_page(fichier: str) -> str:
    """Écran de la carte d'une page Page Object, d'après sa documentation ou celle de ses locators (« carte : e_8db9cd2f ») ;
    vide si la page ne le dit pas (alors on ne conclut à aucun conflit)."""
    from atelier.domain import projet

    rel = str(fichier or "").replace("\\", "/").split(":", 1)[0]
    if "/pages/" not in rel:
        return ""
    f = projet.PROJECT_DIR / rel
    try:
        cle = (str(f), f.stat().st_mtime)
    except OSError:
        return ""
    if cle not in _ECRAN_PAGE:
        loc = f.parent.parent.parent / "locators" / f.name if f.parent.parent.name == "pages" else f.parent.parent / "locators" / f.name
        trouve = ""
        for g in (f, loc):
            try:
                mo = _CARTE_DOC.search(g.read_text("utf-8")[:3000])
            except OSError:
                continue
            if mo:
                trouve = mo.group(1)
                break
        _ECRAN_PAGE[cle] = trouve
    return _ECRAN_PAGE[cle]


def _keyword_de_la_page(r, texte: str, pages: set[str]) -> str:
    """Keyword de la page de CET écran qui commence comme l'étape (« je valide » -> « je valide le bénéficiaire »)."""
    from atelier.generation import reutilisation

    debut = reutilisation.normaliser(texte)
    for k in r.kws.values():
        fic = f"{k.get('fichier', '')}"
        if ((_page_de(fic) in pages or _ecran_de_page(fic) in pages)
                and reutilisation.normaliser(_GHERKIN.sub("", k["nom"])).startswith(debut)):
            return k["nom"]
    return ""


def _nom_ecran(ecran: str) -> str:
    try:
        e = mbt._ecran_carte(ecran) or {}
        return e.get("titre") or mbt.nom_lisible(e) or ecran
    except Exception:  # noqa: BLE001
        return ecran


def choisir_keyword(mid: str, etape: str, keyword: str = "") -> dict:
    """Choix de l'automaticien sur une étape proposée par le MBT : reprendre ce keyword existant, ou (keyword vide) en
    créer un nouveau. Gardé dans le modèle par texte d'étape : vaut pour tous les cas qui ont cette étape."""
    if not str(etape or "").strip():
        raise ValueError("Étape vide.")
    if keyword:
        r = _rapprocheur()
        if keyword not in {k["nom"] for k in r.kws.values()}:
            raise ValueError(f"Keyword inconnu du dépôt : {keyword}.")
    m = cm.exiger(mid)
    m.setdefault("choix_keywords", {})[cle_etape(etape)] = {"keyword": keyword, "etape": etape,
                                                           "date": datetime.now().astimezone().isoformat(timespec="seconds")}
    cm.sauver(m, f"choix de keyword : {etape[:60]}")
    return {"etape": etape, "keyword": keyword}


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
    # chemin vers un état d'erreur : la connaissance dit ce qui le provoque (donnée invalide, champ vide) et le message vu
    nominales: dict = {}  # donnée valide -> champ où elle est saisie EN PREMIER (le mot de passe, pas sa confirmation)
    for l in saisies.values():
        for x in l:
            if x.get("variable") and x.get("locator"):
                nominales.setdefault(x["variable"], x["locator"])
    plan: dict = {}  # plan de scénario (tableau d'exemples) quand un refus a plusieurs variantes connues
    _decls: dict = {}

    def decl_de(sid) -> dict:  # ce qui provoque CET état d'erreur (donnée fautive, champ vide) et le message observé
        if sid not in _decls:
            e = E.get(sid, {})
            _decls[sid] = declencheur_erreur(e.get("nom") or "", nominales, _saisies_par_variable(m)) if e.get("type") == "erreur" else {}
        return _decls[sid]

    def champs_de(d: dict) -> set:  # locators que le déclencheur d'un refus touche
        return set(d.get("saisies") or {}) | set(d.get("vider") or {})

    def etapes_saisies(eid, decl: dict | None = None, reprendre: set | None = None):
        """Saisies de l'écran avant un envoi. decl : le refus visé (sa donnée fautive remplace la donnée valide, son champ
        reste vide). reprendre : champs à ressaisir même s'ils l'ont déjà été (la correction après un refus)."""
        decl = decl or {}
        forces = champs_de(decl) | set(reprendre or ())
        a_faire = [x for x in saisies.get(id_carte(eid), [])
                   if (x.get("locator"), x.get("variable")) not in deja_saisis or x.get("locator") in forces]
        deja_saisis.update((x.get("locator"), x.get("variable")) for x in a_faire)
        out = []
        for x in a_faire:
            loc, var = x.get("locator", ""), x.get("variable", "")
            champ = (x.get("champ") or "le champ").lower()
            if loc in (decl.get("vider") or {}):  # le cas d'erreur tient à ce champ laissé vide
                out.append(bdd._etape("Et", f"je laisse {champ} vide", ecran=ecran(eid), locator=loc, jdd="", variable=""))
                continue
            var = (decl.get("saisies") or {}).get(loc, var)  # la donnée qui provoque l'erreur remplace la donnée valide
            out.append(bdd._etape("Et", f"je renseigne {champ} avec la donnée {var}" if var else f"je renseigne {champ} avec le jeu de données",
                                  ecran=ecran(eid), locator=loc, jdd=(var or "").lower(), variable=var))
        return out

    def etapes_verifs(eid):  # en arrivant sur un écran : ce qui y a été vérifié pendant les sessions
        out = []
        # un élément vérifié plusieurs fois pendant les sessions (présence, texte, « … visible ») : UNE vérification, celle
        # du texte attendu si elle existe (elle prouve aussi la présence)
        def cles(x) -> set:  # même locator, ou même nom (« … visible » compris)
            nom = re.sub(r"(?i)[\s_]+visibles?$", "", (x.get("element") or "").strip()).lower()
            return {c for c in ("loc:" + (x.get("locator") or "") if x.get("locator") else "", "nom:" + nom if nom else "") if c}

        texte = lambda x: x.get("mode") == "texte" and x.get("variable")  # noqa: E731
        par_texte = set().union(*[cles(x) for x in verifs.get(id_carte(eid), []) if texte(x)])
        vus: set = set()
        uniques = []
        for x in verifs.get(id_carte(eid), []):
            k = cles(x)
            if k & vus or (k & par_texte and not texte(x)):
                continue
            vus |= k
            uniques.append(x)
        for x in uniques:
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
    if (not E.get(chemin["etats"][0], {}).get("initial")  # l'ouverture de l'application n'exige jamais d'être authentifié
            and any(x["texte"] == "Utilisateur authentifié" for x in t0.get("preconditions_liste") or [])):  # précondition du point de départ
        etapes.append(bdd._etape("Et", "que je suis authentifié", ecran=ecran(chemin["etats"][0])))
    for x in lisibles[1:]:
        tr = T.get(x.get("transition") or "", {})
        if x.get("condition"):
            tr = next((T[k] for k in chemin["transitions"] if T[k].get("garde") == x["condition"]), {})
            etapes.append({**bdd._etape(x.get("mot") or "Et", x["texte"], ecran=ecran(tr["de"]) if tr else ""), "a_confirmer": not x["sur"],
                           "_condition": True})
            continue
        if x["mot"] == "Quand":
            a = A.get(tr.get("action"), {})
            navigation = re.search(r"\blien\b|^lien_|\blink\b", f"{a.get('libelle') or ''} {x['texte']}", re.I)
            vers_refus, de_refus = E[tr["vers"]].get("type") == "erreur", E[tr["de"]].get("type") == "erreur"
            if navigation:
                pass  # un lien ne soumet aucun formulaire : les champs de l'écran quitté n'ont rien à y faire
            elif vers_refus and de_refus:
                pass  # second refus de suite : la condition du modèle dit la situation ; aucune saisie n'est inventée
            elif vers_refus:
                # envoi qui doit être refusé : le formulaire est rempli AVANT, avec ce qui provoque ce refus (donnée
                # fautive, champ laissé vide). Déclencheur inconnu de la connaissance : rien n'est saisi ici (des données
                # toutes valides ne provoqueraient pas le refus) — l'automaticien précise.
                d = decl_de(tr["vers"])
                variantes = [v for v in d.get("variantes") or [] if v.get("message")]
                if len(variantes) >= 2 and not plan:
                    # plusieurs champs obligatoires connus, chacun avec son message : UN plan de scénario, une ligne par
                    # champ (formulaire valide, puis le champ de la ligne est vidé)
                    etapes += etapes_saisies(tr["de"])
                    etapes.append(bdd._etape("Et", "je vide le champ <champ>", ecran=ecran(tr["de"])))
                    # nom court du champ : « customer.address.street » se lit « street »
                    champ_de = {x.get("locator"): (x.get("champ") or "").lower().rsplit(".", 1)[-1] for l in saisies.values() for x in l}
                    plan["exemples"] = ["| champ | message |"] + [f"| {champ_de.get(v['locator']) or v['cle'].lower()} | {v['message']} |" for v in variantes]
                    plan["plan"] = True
                elif champs_de(d):
                    etapes += etapes_saisies(tr["de"], d)
            elif tr.get("de") != tr.get("vers") and tr.get("issue") != "fausse":
                # sortie normale de l'écran ; après un refus : seul le champ fautif est ressaisi, avec la donnée valide
                if de_refus and plan.get("exemples"):
                    etapes.append(bdd._etape("Et", "je renseigne de nouveau le champ <champ>", ecran=ecran(tr["de"])))
                else:
                    etapes += etapes_saisies(tr["de"], None, champs_de(decl_de(tr["de"])) if de_refus else None)
            if x["texte"] == "je touche l'écran" and saisies.get(id_carte(tr["de"])):
                x = {**x, "texte": "je valide le formulaire"}  # geste sans cible nommée, après des saisies : l'envoi du formulaire
            etapes.append({**bdd._etape("Quand", x["texte"], ecran=ecran(tr["de"]), locator=""), "a_confirmer": not x["sur"]})
            if a.get("locators"):
                etapes[-1]["cle_locator"] = a["locators"][0].split(":", 1)[1].split("@", 1)[0]
            continue
        cible = E[tr["vers"]]
        decl = decl_de(tr["vers"])
        if cible.get("type") == "erreur" and E[tr["de"]].get("type") == "erreur":
            # second refus de suite : son message n'est pas déduit du premier ; dit sans l'inventer, à préciser
            x = {**x, "texte": f"« {mbt.nom_lisible(cible)} » s'affiche de nouveau (message à préciser)", "sur": False}
        elif cible.get("type") == "erreur" and plan.get("exemples"):
            x = {**x, "texte": "le message « <message> » s'affiche"}
        elif cible.get("type") == "erreur" and decl.get("message"):  # le message réellement observé, pas le nom de l'état
            x = {**x, "texte": f"le message « {decl['message']} » s'affiche"}
        elif cible.get("type") == "erreur" and decl.get("vider"):  # message pas encore relevé : dit sans l'inventer
            x = {**x, "texte": "un message d'erreur s'affiche pour le champ laissé vide", "sur": False}
        etapes.append({**bdd._etape("Alors", x["texte"], ecran=ecran(tr["vers"]) if cible.get("type") == "ecran" else ecran(tr["de"]),
                                    resultat_attendu="" if tr.get("postconditions_a_confirmer") else (tr.get("postconditions") or "")),
                       "a_confirmer": not x["sur"]})
        if cible.get("type") == "ecran" and tr.get("attendu_exigence"):  # postcondition écrite dans l'exigence (Confirmé)
            etapes.append(bdd._etape("Et", tr["attendu_exigence"], ecran=ecran(tr["vers"]), resultat_attendu=tr["attendu_exigence"]))
        if cible.get("type") == "ecran" and tr.get("de") != tr.get("vers"):
            etapes += etapes_verifs(tr["vers"])  # ce que l'automaticien a vérifié sur cet écran
    etapes = conditions_realisees(etapes)
    arrivee = m.get("arrivee") or ""
    if attendu and chemin.get("atteint_final") and chemin.get("type") == "principal" and chemin["transitions"] \
            and (not _plusieurs_fins(m) or chemin["etats"][-1] == arrivee):
        # le parcours de bout en bout porte le résultat attendu du cadrage : c'est ce que le test doit prouver
        etapes.append(bdd._etape("Alors", f"le résultat attendu est obtenu : {attendu}", ecran=ecran(chemin["etats"][-1]), resultat_attendu=attendu))
    aligner_keywords(etapes, m)  # conforme au dépôt dès la proposition : le BDD retenu ne change plus à l'automatisation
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
    description = [*(chemin.get("documentation") or []), f"Proposé par le MBT (modèle {m['id']} v{m['version']}) : à relire." + (f" {n_conf} étape(s) à confirmer (pastilles dans QAFlow)." if n_conf else ""),
                   f"Couvre : {chemin.get('valeur_ajoutee', '')}".replace("Couvre : Couvre ", "Couvre ")]
    r = {"langue": "fr", "feature": titre, "titre": titre, "description": description, "contexte": [], "tags": [],
            "source": "mbt", "sources_generation": ["US", "MBT"] if origine == "US_MBT" else [origine], "statut": "brouillon",
            "module": per.get("id", "").split(":", 1)[1] if per.get("type") == "module" else "",
            "parcours": per.get("id", "") if per.get("type") == "parcours" else "", "jdd": jeu, "mbt": {**trace, "a_confirmer": chemin.get("points") or [],
                                                                                          "chemin_complet": chemin.get("chemin_complet", "")},
            "scenarios": [{"id": bdd._id(), "nom": titre, "documentation": " ".join(chemin.get("documentation") or []),
                           "type": chemin["type"] if chemin["type"] in bdd.TYPES_SCENARIO else "principal",
                           "tags": ["mbt"] + (["a_confirmer"] if chemin["manquant"] else [])
                           + (["consomme_donnee"] if cree_donnee(etapes, chemin, m) else []), "depuis": "", "etapes": etapes, **plan}]}
    if per.get("type") == "parcours":  # les US du parcours que CE scénario couvre (message de leurs critères, même sujet)
        from atelier.generation import liens_us

        couvertes = [f"user_story:{c}" for c in liens_us.us_du_scenario(r, per.get("id", ""))]
        r["mbt"]["related_user_story_ids"] = sorted(set(r["mbt"]["related_user_story_ids"]) | set(couvertes))
    return r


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
        try:  # liens avec les vérifications que ce scénario couvre : proposés, à confirmer par le QA
            from atelier.generation import liens_verifications

            liens_verifications.proposer([cle])
        except Exception:  # noqa: BLE001 — la proposition de liens n'empêche jamais la création du scénario
            pass
    cm.sauver(m, "scénarios générés")
    mbt.vider_cache()
    return {"crees": crees, "ignores": ignores, "inconnus": inconnus, "modele": mbt.resume(cm.exiger(mid))}


def scenarios_perimes(m: dict) -> list[dict]:
    """Scénarios créés depuis ce modèle dont le chemin ne part pas de son état initial actuel : le point de départ a
    changé depuis (ou n'était pas posé). Ils ne décrivent plus un test jouable depuis l'ouverture de l'application :
    à écarter ou à régénérer, décision de la QA. Sans état initial dans le modèle : rien n'est dit."""
    etats = m.get("etats") or {}
    initiaux = {k for k, e in etats.items() if e.get("initial")}
    if not initiaux:
        return []
    out = []
    for b in bdd.lister():
        t = (bdd.charger(b["cle"]) or {}).get("mbt") or {}
        ids = t.get("state_ids") or []
        if t.get("model_id") != m.get("id") or not ids:
            continue
        if ids[0] not in initiaux:
            out.append({"cle": b["cle"], "titre": b.get("titre", ""), "statut": b.get("statut", ""),
                        "depart": mbt.nom_lisible(etats[ids[0]]) if ids[0] in etats else ids[0]})
    return out


def analyser_avec_bdd(mid: str, strategie: str = "transitions", limites: dict | None = None, mode: str = "exploratoire",
                      inclure_couverts: bool = False) -> dict:
    """L'analyse MBT, dont chaque cas montre les étapes du BDD qui sera réellement créé (saisies, vérifications, résultat
    attendu compris) : l'aperçu des « Cas proposés » et le BDD gardé disent la même chose. Lecture seule.
    Une portée de calcul : le graphe de connaissance et les constats des sessions ne sont lus qu'une fois pour tous les cas."""
    from atelier.domain import memo

    with memo.portee():
        return _analyser_avec_bdd(mid, strategie, limites, mode, inclure_couverts)


def _analyser_avec_bdd(mid, strategie, limites, mode, inclure_couverts) -> dict:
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
    a["perimes"] = scenarios_perimes(m)
    a["ecartes"] = [{"chemin": k, **{c: v.get(c, "") for c in ("motif", "par", "date")}} for k, v in (m.get("chemins_ecartes") or {}).items()]
    for c in a.get("chemins") or []:
        if c.get("genere"):  # où en est le scénario BDD créé depuis ce cas : brouillon, validé, automatisé
            sb = bdd.charger(c["genere"]) or {}
            c["bdd_statut"] = sb.get("statut", "")
            c["automatise"] = c["genere"] in tags
        try:
            s = modele_bdd(c, m)
            c["etapes"] = [{"mot": e["mot"], "texte": e["texte"], "sur": not e.get("a_confirmer"),
                            **{k: e[k] for k in ("texte_origine", "keyword", "alignement", "proches", "keyword_conflit") if e.get(k)}}
                           for e in (s.get("scenarios") or [{}])[0].get("etapes") or []]
            c["a_rapprocher"] = sum(1 for e in c["etapes"] if e.get("alignement") == "proche")
        except Exception:  # noqa: BLE001 — un cas illisible garde ses étapes calculées
            continue
    return a
