"""QA Agent Assistant : le chat de QA Intelligent, en langage naturel, à deux vitesses.

1. Voie rapide (instantanée, sans modèle) : les demandes fréquentes sont reconnues par leurs mots et servies par les
   moteurs de l'atelier, sur les données déjà là (copie locale Xray / Jira, connaissance, dépôt, runs) :
   - les bugs / anomalies d'un Test Plan (« affiche les bugs du plan SQ-12 ») ;
   - les alertes (bugs possibles de l'application) ;
   - où en est un test (« statut du test mbt_esim_… », « le test Réserver passe-t-il ? ») ;
   - une question sur l'application courante, répondue avec la connaissance acquise (cerveau) ;
   - des ACTIONS, toujours proposées puis confirmées par l'utilisateur dans le chat : exécuter un test ou une suite (run
     réel à la file), automatiser un test (demande à l'agent), couvrir une US par des tests (Test Design par l'agent).
2. Le reste part à l'agent (Claude Code ou Cursor par le MCP, avec tous les outils de l'atelier) : une demande suivie dans
   Activité IA, dont le compte rendu revient dans le chat.
Rien n'est exécuté sans confirmation ; rien n'est écrit dans Jira / Xray ; aucune donnée secrète n'est affichée.
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime

from atelier.domain import projet

CLE_JIRA = re.compile(r"\b([A-Z][A-Z0-9]{1,14}-\d+)\b")
MOTS_ACTION = {
    "executer": r"\b(ex[ée]cute|lance|rejoue|run|v[ée]rifie)\b",
    "automatiser": r"\bautomatis",
    "couvrir": r"\b(couvr|con[cç]oi[st]|propose).{0,30}\b(us|user stor|story|tests?)\b",
}


def _plat(t: str) -> str:
    t = unicodedata.normalize("NFD", str(t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _f():
    return projet.PROJECT_DIR / "studio" / "assistant.jsonl"


def _journal(role: str, texte: str, **extra):
    try:
        _f().parent.mkdir(parents=True, exist_ok=True)
        with _f().open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"date": datetime.now().astimezone().isoformat(timespec="seconds"), "role": role,
                                 "texte": str(texte)[:4000], **extra}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def historique(limite: int = 40) -> list[dict]:
    try:
        lignes = _f().read_text("utf-8").splitlines()[-limite:]
    except OSError:
        return []
    out = []
    for l in lignes:
        try:
            out.append(json.loads(l))
        except ValueError:
            continue
    return out


# --------------------------------------------------------------------------- trouver un test
def _tests() -> list[dict]:
    from atelier.generation import maintenance

    return [{**t, "suite": s["fichier"]} for s in maintenance.vue()["suites"] for t in s["tests"]]


def trouver_tests(texte: str) -> list[dict]:
    """Tests du dépôt désignés par la demande : clé Xray ou identifiant BDD cités, fichier de suite, sinon les mots du nom."""
    tous = _tests()
    plat = _plat(texte)
    cles = {c.upper() for c in CLE_JIRA.findall(texte)} | set(re.findall(r"\b(mbt_[a-z0-9_]+)\b", texte.lower()))
    par_cle = [t for t in tous if cles & ({c.upper() for c in t.get("cles") or []} | set(t.get("bdd") or []))]
    if par_cle:
        return par_cle
    if re.search(r"\bsuites?\b", plat):  # « la suite eSIM » : toute la suite ; sinon un mot du nom du fichier ne suffit pas
        suites = [t for t in tous if _plat(t["suite"].rsplit("/", 1)[-1].removesuffix(".robot")).replace("_", " ") in plat.replace("_", " ")
                  or any(m in plat for m in _plat(t["suite"].rsplit("/", 1)[-1].removesuffix(".robot")).split("_") if len(m) >= 4)]
        if suites:
            return suites
    mots = {m for m in re.findall(r"[a-z0-9]{4,}", plat)} - {"test", "tests", "teste", "execute", "lance", "automatise", "suite", "statut",
                                                              "passe", "rejoue", "verifie", "est-ce", "quel", "quels", "dernier"}
    scores = sorted(((len(mots & set(re.findall(r"[a-z0-9]{4,}", _plat(t["nom"])))), t) for t in tous), key=lambda x: -x[0])
    meilleur = scores[0][0] if scores else 0
    return [t for s, t in scores if s and s == meilleur][:5] if meilleur >= 1 else []


def _ligne_test(t: dict) -> str:
    d = t.get("dernier") or {}
    etat = "vérifié en run réel" if t.get("verifie") else ("dernier run : " + (d.get("statut") or "jamais exécuté"))
    return f"{t['nom']} — {etat}{' le ' + d['fin'][:16].replace('T', ' ') if d.get('fin') else ''} ({t['suite']})"


# --------------------------------------------------------------------------- intentions rapides
def _bugs_plan(cle: str) -> dict:
    from atelier.execution import centre

    s = centre.suivi_plan(cle)
    if not s["plan"]["connu"] and not s["tests"]:
        return {"reponse": f"Je ne connais pas le Test Plan {cle} : il n'est pas dans la copie locale de Xray (Plans de test › "
                           "suivre ce plan, ou rafraîchir Xray).", "voie": "rapide"}
    bugs = s.get("bugs") or []
    echecs = [l for l in s["tests"] if l["classe"] == "echec"]
    lignes = [f"- {b.get('cle')} · {b.get('resume') or b.get('titre') or ''}{' (fermé)' if b.get('ferme') else ''}" for b in bugs[:30]]
    txt = (f"Test Plan {cle}{' — ' + s['plan']['resume'] if s['plan'].get('resume') else ''} : {len(bugs)} anomalie(s) rattachée(s)"
           + (f", {len(echecs)} test(s) en échec" if echecs else "") + ".")
    if lignes:
        txt += "\n" + "\n".join(lignes)
    if echecs:
        txt += "\nTests en échec : " + ", ".join(f"{l['cle']} ({l.get('statut') or 'échec'})" for l in echecs[:15])
    return {"reponse": txt, "voie": "rapide", "lien": "#plans"}


def _alertes() -> dict:
    from atelier.intelligence import alertes

    r = alertes.lister()
    if not r["alertes"]:
        return {"reponse": "Aucune alerte : aucune règle contredite, aucun constat d'anomalie, aucun échec dû à l'application.", "voie": "rapide"}
    lignes = [f"- [{a['source_libelle']}] {a['titre'][:140]}" + (f" — {(a['decision'] or {}).get('decision')}" if a.get("decision") else "")
              for a in r["alertes"][:15]]
    return {"reponse": f"{r['a_traiter']} alerte(s) à trancher, {r['bugs']} bug(s) confirmé(s) :\n" + "\n".join(lignes),
            "voie": "rapide", "lien": "#alertes"}


def _statut_tests(texte: str) -> dict | None:
    ts = trouver_tests(texte)
    if not ts:
        return None
    return {"reponse": "\n".join("- " + _ligne_test(t) for t in ts), "voie": "rapide", "lien": "#tests"}


def _action(texte: str, plat: str) -> dict | None:
    if re.search(MOTS_ACTION["couvrir"], plat):
        cles = CLE_JIRA.findall(texte)
        if cles:
            return {"reponse": f"Je confie à l'agent la conception des tests de l'US {cles[0]} (cas proposés, à valider ensuite). Je lance ?",
                    "voie": "rapide", "action": {"type": "couvrir", "us": cles[0], "libelle": f"Couvrir l'US {cles[0]} par des tests"}}
    for genre in ("automatiser", "executer"):
        if re.search(MOTS_ACTION[genre], plat):
            ts = trouver_tests(texte)
            if not ts:
                return {"reponse": "Je n'ai pas trouvé le test : donne sa clé (ex. SQ-12, mbt_esim_…), le nom de sa suite ou des mots de son titre.",
                        "voie": "rapide"}
            if genre == "executer":
                suites = sorted({t["suite"] for t in ts})
                cible = suites if len(ts) > 1 and len(suites) == 1 and len(ts) == sum(1 for x in _tests() if x["suite"] == suites[0]) else [t["id"] for t in ts]
                return {"reponse": "Je lance un run réel (file d'exécution, un run à la fois sur l'appareil) de :\n"
                                   + "\n".join("- " + _ligne_test(t) for t in ts) + "\nJe lance ?",
                        "voie": "rapide", "action": {"type": "executer", "tests": cible, "libelle": f"Exécuter {len(ts)} test(s)"}}
            cles = sorted({c for t in ts for c in (t.get("bdd") or t.get("cles") or [])})
            if not cles:
                return {"reponse": "Ce test n'est relié à aucun scénario BDD : l'automatisation part d'un scénario (Test Design).", "voie": "rapide"}
            return {"reponse": f"Je confie à l'agent l'automatisation de : {', '.join(cles)} (génération, dry-run, run réel). Je lance ?",
                    "voie": "rapide", "action": {"type": "automatiser", "tests": cles, "libelle": f"Automatiser {', '.join(cles)}"}}
    return None


GROUPES = (("regle", "Règles"), ("comportement", "Règles"), ("ecran", "Écrans"), ("parcours", "Parcours"),
           ("scenario", "Tests"), ("test_robot", "Tests"), ("keyword", "Étapes automatisées"), ("variable", "Données"),
           ("action", "Actions"), ("fonctionnalite", "Fonctionnalités"))


def resume_connaissance(elements: list[dict]) -> str:
    """Les faits trouvés dans la connaissance, dits comme un collègue : une phrase, puis par nature (règles d'abord),
    trois au plus par groupe, sans identifiant ni type technique ; ce qui reste à valider est signalé en clair."""
    par: dict = {}
    for e in elements:
        g = next((lib for t, lib in GROUPES if t == e.get("type")), None)
        lib = " ".join(str(e.get("libelle") or "").split())
        if g == "Règles" and len(lib.split()) < 4:
            continue  # un libellé de bouton ou de message seul (« Confirmer ») n'est pas une règle à présenter
        if g and lib and lib not in [x for x, _ in par.get(g, [])]:
            par.setdefault(g, []).append((lib, e.get("statut") in ("à valider", "proposé")))
    if not par:
        return "Je n'ai rien de précis là-dessus dans la connaissance de l'application."
    court = lambda t, n=100: t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"  # noqa: E731
    lignes = []
    regles = par.pop("Règles", [])
    if regles:
        a_valider = sum(v for _, v in regles)
        lignes.append(f"J'ai {len(regles)} règle(s) sur ce sujet" + (f", dont {a_valider} encore à valider" if a_valider else "") + " :")
        lignes += [f"- {court(t)}" for t, _ in regles[:4]]
    autres = [g for _, g in GROUPES if g in par]
    for g in list(dict.fromkeys(autres))[:3]:
        noms = [t for t, _ in par[g]]
        lignes.append(f"{g} : " + ", ".join(court(t, 60) for t in noms[:3]) + (f" (+{len(noms) - 3})" if len(noms) > 3 else ""))
    return "\n".join(lignes)


def _nom_ecran(e: dict) -> str:
    nom, titre = str(e.get("nom") or "").strip(), str(e.get("titre") or "").strip()
    return (titre if "_" in nom and titre else nom or titre).strip(" …")


# noms d'actions techniques du modèle (gestes, identifiants d'éléments) -> ce que fait l'utilisateur
GESTES = {"swipe": "Fais défiler l'écran", "scroll": "Fais défiler l'écran", "press back": "Reviens en arrière",
          "toucher l'ecran": "Touche l'écran", "right": "Touche l'icône du profil", "switchuser": "Change d'utilisateur",
          "fin de la connexion": "Attends la fin de la connexion", "compte": "Choisis le compte"}


def _chemin_du_modele(noeud: str) -> list[str]:
    """Le chemin nominal du modèle MBT du parcours, en étapes lisibles « action → écran » : du départ jusqu'à l'écran de
    confirmation (OTP) s'il existe, sinon jusqu'à l'état le plus éloigné. Vide sans modèle."""
    from collections import deque

    from atelier.domain import comportement as cm
    from atelier.intelligence import mbt

    try:
        mod = mbt.modele_du_parcours(noeud) if noeud else None
        m = cm.exiger(mod["id"]) if mod else None
    except Exception:  # noqa: BLE001
        return []
    if not m:
        return []
    E, T = m["etats"], m["transitions"]
    st = mbt._structure(m, E, T)
    if not st["initiaux"]:
        return []
    cible = {k for k, e in E.items() if re.search(r"(?i)\botp\b|confirmation", f"{mbt.nom_lisible(e)} {e.get('ecran', '')}")}
    chemin = mbt._plus_court(st, T, st["initiaux"], lambda x: x in cible) if cible else None
    if not chemin:
        dist, f = {i: [] for i in st["initiaux"]}, deque(st["initiaux"])
        while f:
            x = f.popleft()
            for t in st["succ"][x]:
                if T[t]["vers"] not in dist:
                    dist[T[t]["vers"]] = dist[x] + [t]
                    f.append(T[t]["vers"])
        chemin = max(dist.values(), key=len)
    chemin = mbt._avec_prealables(chemin, T, st, m)  # ce que l'action finale exige (e-mail, compte…) passe avant elle
    etapes = [f"Pars de l'écran « {mbt.nom_lisible(E[T[chemin[0]]['de']])} »"] if chemin else []
    for t in chemin:
        geste = mbt.libelle_action(m, m["actions"].get(T[t].get("action"), {}) or {}, T[t].get("evenement", ""))
        geste = re.sub(r"^je\s+", "", str(geste or "").strip()).rstrip(".")
        geste = GESTES.get(_plat(geste), geste)
        vers = mbt.nom_lisible(E[T[t]["vers"]]).strip()
        etapes.append(f"{geste[:1].upper() + geste[1:]} → « {vers} »" if geste else f"« {vers} »")
    return etapes


def _comment(texte: str, plat: str) -> dict | None:
    """« Comment acheter une eSIM ? » : les étapes du parcours concerné, dans l'ordre des écrans découverts (sans écrans
    de chargement ni doublons), puis ce qu'il faut savoir (règles du parcours). Aucun parcours reconnu : None."""
    from atelier.discovery import parcours_utilisateur as pu

    try:
        parcours = pu.lister()
    except Exception:  # noqa: BLE001
        return None
    mots_q = set(re.findall(r"[a-z0-9]{3,}", plat))
    choix = sorted(((len(mots_q & set(re.findall(r"[a-z0-9]{3,}", _plat(p["nom"])))), p) for p in parcours), key=lambda x: -x[0])
    if not choix or not choix[0][0]:
        return None
    p = pu.obtenir(choix[0][1]["id"])
    etapes = _chemin_du_modele(p.get("noeud") or "")
    if not etapes:  # pas de modèle MBT : les écrans découverts (ordre de découverte, approximatif)
        for e in p.get("ecrans") or []:
            n = _nom_ecran(e)
            if n and not re.match(r"(?i)chargement", n) and (not etapes or _plat(etapes[-1]) != _plat(n)):
                etapes.append(n)
    if len(etapes) < 2:
        return None
    lignes = [f"Voici comment faire, d'après le parcours « {p['nom']} » observé dans l'application :"]
    lignes += [f"{i}. {n}" for i, n in enumerate(etapes[:14], 1)]
    try:
        from atelier.intelligence import cerveau

        regles = [e["libelle"] for e in cerveau.demander(p["nom"] + " " + texte).get("elements") or []
                  if e.get("type") == "regle" and len(str(e.get("libelle") or "").split()) >= 5
                  and not re.search(r"on arrive sur|^je |^non :", str(e.get("libelle") or ""), re.I)][:3]
    except Exception:  # noqa: BLE001
        regles = []
    if regles:
        lignes.append("À savoir : " + " ; ".join(regles) + ".")
    return {"reponse": "\n".join(lignes), "voie": "rapide", "lien": f"#parcours/{p['id']}",
            "suite_agent": "Tu veux le détail de chaque étape (actions, données saisies) ? Dis « approfondis »."}


OUI = re.compile(r"^\s*(oui|ok|d.accord|vas-y|valide[- ]les|valide)\s*[.!]*\s*$")


def _valider_regles(texte: str, plat: str, contexte: str = "") -> dict | None:
    """« Valide les règles sur la connexion » (ou « oui » après une réponse sur des règles) : les règles à valider qui
    correspondent au sujet sont listées, puis validées par l'utilisateur d'un clic (action confirmée, décision humaine
    tracée comme dans Connaissance › Règles). Rien n'est validé sans confirmation."""
    from atelier.intelligence import qaflow

    sujet = _plat(f"{contexte} {texte}")
    mots = {m for m in re.findall(r"[a-z0-9]{4,}", sujet)} - {"valide", "valider", "regle", "regles", "oui", "quelles", "sont",
                                                             "avons", "nous", "observees", "lesquelles", "restent", "simpleqa"}
    toutes = qaflow.regles_connaissance().get("regles") or []
    sujet_de = lambda r: mots & set(re.findall(r"[a-z0-9]{4,}", _plat(f"{r['texte']} {r.get('ecran', '')} {r.get('module', '')}")))  # noqa: E731
    # demandée explicitement : toute règle du sujet ni prouvée, ni déjà validée, ni en écart (un écart se tranche dans Alertes)
    choisies = [r for r in toutes if sujet_de(r) and r.get("statut_affiche") not in ("prouvé", "validé") and not r.get("ecarts")]
    en_ecart = [r for r in toutes if sujet_de(r) and r.get("ecarts")]
    note = (f"\n{len(en_ecart)} autre(s) règle(s) sur ce sujet sont contredites par l'observation : à trancher d'abord dans Alertes."
            if en_ecart else "")
    if not choisies:
        return {"reponse": "Je n'ai trouvé aucune règle à valider sur ce sujet." + note, "voie": "rapide", **({"lien": "#alertes"} if en_ecart else {})}
    return {"reponse": f"Je valide ces {len(choisies)} règle(s) en ton nom (tu les as vues fonctionner) :\n"
                       + "\n".join(f"- {r['texte'][:140]}" for r in choisies[:10]) + note + "\nJe confirme ?",
            "voie": "rapide", "action": {"type": "valider_regles", "ids": [r["id"] for r in choisies[:10]],
                                         "libelle": f"Valider {len(choisies[:10])} règle(s)"}}


def comprendre(texte: str) -> dict:
    """Réponse immédiate si la demande est reconnue ; sinon {"voie": "agent"} (à confier à l'agent)."""
    texte = " ".join(str(texte or "").split())[:1500]
    if len(texte) < 3:
        raise ValueError("Pose une question ou demande une action (ex. « affiche les bugs du plan SQ-12 »).")
    plat = _plat(texte)
    if re.search(r"\bvalide\w*\b.*\bregles?\b|\bregles?\b.*\bvalide\w*\b", plat) and not re.search(r"\b(quelles?|lesquelles|combien)\b", plat):
        return _valider_regles(texte, plat)
    act = _action(texte, plat)
    if act:
        return act
    cles = CLE_JIRA.findall(texte)
    if re.search(r"\b(bug|bugs|anomalie|anomalies|defaut|defauts)\b", plat) and re.search(r"\b(plan|campagne)\b", plat) and cles:
        return _bugs_plan(cles[0])
    if re.search(r"\b(alerte|alertes|bug|bugs|anomalie|anomalies)\b", plat) and not cles:
        return _alertes()
    if re.search(r"\b(statut|etat|ou en est|passe|passent|echoue|resultat|dernier run)\b", plat):
        s = _statut_tests(texte)
        if s:
            return s
    if re.match(r"\s*(comment|quelles? (sont les )?etapes)\b", plat):
        c = _comment(texte, plat)
        if c:
            return c
    if re.search(r"\b(quel|quels|quelle|quelles|comment|pourquoi|qu.est|que sait|est-ce|regle|regles|ecran|ecrans|parcours|module)\b", plat):
        from atelier.intelligence import cerveau

        try:
            r = cerveau.demander(texte)
        except Exception:  # noqa: BLE001 — connaissance illisible : l'agent prend la question
            r = None
        if r and r.get("elements"):
            return {"reponse": resume_connaissance(r["elements"]), "voie": "rapide",
                    "suite_agent": "Tu veux une réponse rédigée ? Dis « approfondis ».",
                    **({"reponse": r["reponse"]} if r.get("mode") == "ia" else {})}
    return {"voie": "agent"}


# --------------------------------------------------------------------------- dialogue
def message(texte: str) -> dict:
    _journal("utilisateur", texte)
    plat = _plat(texte)
    precedent = next((h for h in reversed(historique(10)) if h["role"] == "utilisateur" and h["texte"] != texte), None)
    derniere = next((h for h in reversed(historique(10)) if h["role"] == "assistant"), None)
    if plat.strip() in ("approfondis", "approfondir", "detaille", "plus de details") and precedent:
        r = confier(precedent["texte"])
    elif OUI.match(plat) and precedent and derniere and re.search(r"(?i)\bvalide", derniere.get("texte", "")) \
            and re.search(r"(?i)r[eè]gle", derniere.get("texte", "")):
        r = _valider_regles(texte, plat, precedent["texte"])  # « Je les valide ? » → « oui » : on reprend le sujet précédent
    else:
        r = comprendre(texte)
        if r["voie"] == "agent":
            r = confier(texte)  # comme la Discovery ou l'automatisation : l'agent du projet, par le MCP
    _journal("assistant", r.get("reponse", ""), voie=r.get("voie"), action=r.get("action"), demande=r.get("demande"))
    return r


def confier(texte: str) -> dict:
    """Demande que la voie rapide ne sait pas servir : à l'agent, avec tous les outils de l'atelier (réponse dans le chat)."""
    from atelier.integrations import boite_cursor

    consigne = (f"Demande de l'utilisateur dans le QA Agent Assistant (chat de QA Intelligent) : « {texte} ».\n"
                "Réponds à cette demande avec les outils MCP de l'atelier (Jira / Xray par les copies et outils de l'atelier, "
                "connaissance de l'application : cerveau_application, cerveau_question, carte, parcours, MBT, tests du dépôt, "
                "runs). Une action qui change quelque chose (lancer un run, automatiser, publier, écrire dans Jira / Xray) : "
                "ne la fais PAS, propose-la dans ta réponse ; l'utilisateur la confirmera.\n"
                "FORME DE LA RÉPONSE (c'est un chat, pas un rapport) — passe-la à atelier_demande_terminee :\n"
                "- commence par la réponse directe, en une ou deux phrases, comme un collègue QA qui répond à l'oral ;\n"
                "- puis au plus 5 points courts (« - ») si c'est utile, chacun une idée, en langage métier ;\n"
                "- jamais d'identifiant technique (regle:…, e_…, PU-…, DC-…, chemins de fichiers, noms d'outils) : le nom "
                "lisible suffit (« la règle sur « Se souvenir de moi » », « le parcours Réservation d'hôtel ») ; une clé Jira / "
                "Xray (SQ-12) reste citée ;\n"
                "- 120 mots au plus ; pas de titres, pas de tableau ;\n"
                "- termine, si une suite s'impose, par UNE question courte qui propose l'action (« Je les valide ? »).")
    d = boite_cursor.deposer(f"Assistant · {texte[:80]}", consigne, ["atelier_demande_terminee"], ecran="/qaflow#accueil")
    return {"reponse": f"Je confie ta demande à {boite_cursor.nom_agent()} : la réponse arrive ici dès qu'il a fini "
                       "(environ une minute).", "voie": "agent", "demande": d["id"]}


def suite_demande(did: str) -> dict:
    """Où en est une demande confiée à l'agent depuis le chat : sa réponse quand elle est là."""
    from atelier.integrations import boite_cursor

    d = next((x for x in boite_cursor._lire() if x["id"] == did), None)
    if not d:
        raise KeyError(f"Demande inconnue : {did}")
    fini = d.get("statut") in ("terminée", "échouée", "annulée")
    texte = str(d.get("resultat") or d.get("erreur") or "") if fini else ""
    if fini:
        _journal("assistant", texte, voie="agent", demande=did)
    return {"demande": did, "statut": d.get("statut"), "fini": fini, "reponse": texte[-4000:]}


def agir(action: dict) -> dict:
    """Action confirmée par l'utilisateur dans le chat. « executer » est mis en file par l'adaptateur web (file
    d'exécution) ; ici : automatiser (demande à l'agent) et couvrir une US (Test Design par l'agent)."""
    genre = (action or {}).get("type")
    if genre == "valider_regles":
        from atelier.discovery import profil
        from atelier.intelligence import qaflow

        textes = {r["id"]: r.get("texte", "") for r in qaflow.regles_connaissance().get("regles") or []}
        ids = [i for i in action.get("ids") or [] if i in textes]
        if not ids:
            raise ValueError("Ces règles n'existent plus : rien à valider.")
        profil.valider_regles([{"id": i, "texte": textes[i]} for i in ids], True, str(action.get("par") or ""))
        r = {"reponse": f"C'est fait : {len(ids)} règle(s) validée(s) dans la connaissance (Connaissance › Règles, statut « validé »)."}
        _journal("assistant", r["reponse"], voie="action")
        return r
    if genre == "automatiser":
        from atelier.generation import perimetre

        tests = [str(t) for t in action.get("tests") or []]
        d = perimetre.automatiser("tests", ",".join(tests), tests=tests, ecran="/qaflow#accueil")
        r = {"reponse": f"Automatisation lancée (demande {d['demande']}) : suis-la dans Activité IA.", "demande": d["demande"]}
    elif genre == "couvrir":
        from atelier.intelligence import fournisseur_ia

        us = str(action.get("us") or "")
        x = fournisseur_ia.confier_a_l_agent(f"Couvrir l'US {us} par des tests",
                                             f"Conçois les cas de test de l'US {us} (toutes catégories utiles), en t'appuyant sur la connaissance "
                                             "de l'application et les parcours liés ; rien n'est validé ni publié par toi.",
                                             "test_design_proposer, test_design_proposer_regroupements, cerveau_question", "/qaflow#us")
        r = {"reponse": x.get("raison", ""), "demande": x.get("demande")}
    else:
        raise ValueError(f"Action inconnue : {genre}")
    _journal("assistant", r["reponse"], voie="action", demande=r.get("demande"))
    return r
