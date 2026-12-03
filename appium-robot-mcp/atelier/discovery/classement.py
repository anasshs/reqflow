"""Classement des actions de l'application (cahier Discovery : Safe / Controlled / Sensitive / Forbidden).

- **forbidden** (interdite)  : liste rouge de l'application ; jamais exécutée par l'atelier, en aucun mode ;
- **sensitive** (sensible)   : action métier à conséquence, c.-à-d. un sujet sensible (virement, paiement,
  bénéficiaire, plafond…) ET un verbe d'action (effectuer, confirmer, ajouter, supprimer, modifier, nouveau…), ou
  élément marqué sensible pendant une session. Un menu, un onglet ou un lien qui ne fait que naviguer vers le sujet
  (« Virements », « Mes bénéficiaires ») reste de la navigation ; exécutée seulement sur un environnement qui l'autorise ET après confirmation
  explicite ; jamais par l'exploration autonome ni sur suggestion de l'IA ;
- **controlled** (contrôlée) : saisie ou sélection (champ, case à cocher) : faite à la main, jamais par l'exploration ;
- **safe** (sûre)            : navigation (bouton, lien, onglet, élément de liste) : seule classe que l'exploration
  autonome et les suggestions touchent.

Règles par application (app.yaml, clé « classement ») : motifs sensibles, classement manuel par clé d'élément,
classes autorisées par environnement, et par environnement (décision humaine journalisée dans
discovery/autorisations.jsonl) :
- motifs de la liste rouge levés sur cet environnement (actions guidées : automaticien ou agent ; l'exploration
  autonome garde toujours la liste rouge complète) ;
- agent autorisé : Cursor / Claude peuvent exécuter les actions sensibles pendant une session Discovery sur cet
  environnement (sinon la confirmation d'une action sensible reste humaine) ;
- exploration sans restriction : l'exploration autonome (et ses suggestions) touche aussi les actions sensibles et les
  motifs de liste rouge levés pour cet environnement (décision de l'automaticien, ex. une recette jetable). L'invariant de sécurité 6 s'applique : une action sensible n'est exécutée que
si elle est explicitement autorisée, sur un environnement autorisé.
"""
from __future__ import annotations

import re

CLASSES = ("safe", "controlled", "sensitive", "forbidden")
LIBELLES = {"safe": "Safe", "controlled": "Controlled", "sensitive": "Sensitive", "forbidden": "Forbidden"}
SENSIBLES_DEFAUT = [
    r"virement", r"paiement", r"\bpay", r"b[ée]n[ée]ficiaire", r"plafond", r"supprim", r"opposition", r"r[ée]sili",
    r"mot de passe", r"code secret", r"\botp\b", r"cl[ée] de s[ée]curit", r"ajouter un", r"modifier",
]
CONTROLES = ("champ", "case")
# verbes (et marques) d'action : sans l'un d'eux, un sujet sensible n'est qu'une destination de navigation
VERBES_ACTION = re.compile(
    r"effectu|confirm|valid|envoy|\bpa(y|i)(e|er|ez)\b|r[eè]gl(er|ez)\b|ajout|supprim|modifi|enregistr|souscri|sign|transf[eé]r|[eé]met|"
    r"oppos|bloqu|d[ée]bloqu|r[ée]sili|accept|command|recharg|initi|programm|nouveau|nouvelle|cr[ée]er|activer|d[ée]sactiver|"
    r"changer|r[ée]initialis|annuler|retirer|verser|ordonn", re.I)
# familles d'actions de la liste rouge : autoriser ou lever l'une vaut pour toutes (« déconnexion » d'un cadrage couvre
# aussi le bouton btnLogout, que seul le motif « logout » désigne)
FAMILLES = {"deconnexion": (r"d[ée]connex", r"d[ée]connecter", r"logout")}
# classes autorisées en guidé (action déclenchée depuis le Studio) quand l'environnement n'est pas déclaré
POLITIQUE_DEFAUT = ["safe", "controlled"]
CONTEXTES = ("exploration", "suggestion", "guidee")


def regles(app: str | None = None) -> dict:
    from atelier.discovery import carte

    cfg = carte.config_app(app)
    c = cfg.get("classement") or {}
    lr = cfg.get("liste_rouge") or {}
    return {"liste_rouge": {"cles": list(lr.get("cles") or []), "textes": list(lr.get("textes") or [])},  # lue une fois
            "sensibles": c.get("sensibles") or list(SENSIBLES_DEFAUT), "cles": dict(c.get("cles") or {}),
            "environnements": {k: list(v) for k, v in (c.get("environnements") or {}).items()},
            "liste_rouge_levee": {k: list(v) for k, v in (c.get("liste_rouge_levee") or {}).items() if v},
            "agent_sensible": {k: dict(v) for k, v in (c.get("agent_sensible") or {}).items() if (v or {}).get("actif")},
            "exploration_libre": {k: dict(v) for k, v in (c.get("exploration_libre") or {}).items() if (v or {}).get("actif")},
            "sans_restriction": {k: dict(v) for k, v in (c.get("sans_restriction") or {}).items() if (v or {}).get("actif")}}


# un environnement de production garde ses garde-fous (décision de l'utilisateur du 2026-11-28 : en recette rien n'est
# bloqué, la protection ne vaut que pour la production) ; « préprod » / « pre-prod » n'en est pas
PRODUCTION = re.compile(r"(?i)(?<![a-z])(prod|production|prd|live)(?![a-z])")


def sans_restriction(environnement: str, r: dict | None = None) -> bool:
    """Tout est-il permis sur cet environnement (payer, envoyer, ajouter, supprimer, se déconnecter…), pour
    l'automaticien, l'agent et l'exploration, sans liste rouge ni confirmation ? Réglage journalisé, refusé en production."""
    r = r or regles()
    return bool(environnement) and bool(env_cle(r.get("sans_restriction") or {}, environnement))


def autoriser_sans_restriction(environnement: str, autoriser: bool = True, app: str | None = None) -> dict:
    """Active (ou retire) « sans restriction » pour un environnement de recette. Décision humaine journalisée
    (discovery/autorisations.jsonl). Refusé pour un environnement de production."""
    from datetime import datetime
    import os

    from atelier.discovery import carte

    env = str(environnement or "").strip()
    if not env:
        raise ValueError("Environnement obligatoire : « sans restriction » se règle pour un environnement (ex. la recette).")
    if autoriser and PRODUCTION.search(env):
        raise ValueError(f"« {env} » est un environnement de production : ses garde-fous restent actifs.")
    r = regles(app)
    cle = env.lower()
    avant = bool(env_cle(r["sans_restriction"], env))
    nouveau = {k: v for k, v in r["sans_restriction"].items() if k.strip().lower() != cle}
    if autoriser:
        nouveau[cle] = env_cle(r["sans_restriction"], env) or {
            "actif": True, "par": os.environ.get("USERNAME") or os.environ.get("USER") or "automaticien",
            "date": datetime.now().astimezone().isoformat(timespec="seconds")}
    if avant != bool(autoriser):
        _journaliser(app, "sans restriction (toutes les actions permises)", env, avant, bool(autoriser))
    r["sans_restriction"] = nouveau
    carte.maj_app(app, classement=r)
    return {"environnement": env, "sans_restriction": bool(autoriser)}


def environnement_hors_session(r: dict | None = None) -> str:
    """Hors session Discovery (agent qui automatise ou vérifie un test), l'environnement n'est pas connu : on prend
    l'environnement « sans restriction » du projet, à condition qu'aucun jeu de données du projet ne soit de production
    (sinon le téléphone pourrait être branché sur la production). Vide sinon."""
    r = r or regles()
    if not r.get("sans_restriction"):
        return ""
    try:
        from atelier.execution import jdd

        envs = jdd.environnements()
    except Exception:  # noqa: BLE001 — projet sans jeux de données
        envs = []
    if any(PRODUCTION.search(e) for e in envs):
        return ""
    return next(iter(sorted(r["sans_restriction"])), "")


def exploration_libre(environnement: str, r: dict | None = None) -> bool:
    """L'exploration autonome est-elle sans restriction sur cet environnement (réglage journalisé) ?"""
    r = r or regles()
    return bool(environnement) and (bool(r.get("exploration_libre", {}).get(environnement.strip().lower()))
                                    or sans_restriction(environnement, r))


def environnement_session() -> str:
    """Environnement de la session Discovery en cours (vide sans session)."""
    try:
        from atelier.discovery import sessions_discovery

        s = sessions_discovery.active()
        return ((s or {}).get("config") or {}).get("environnement", "") if s else ""
    except Exception:  # noqa: BLE001
        return ""


def _journaliser(app: str | None, quoi: str, environnement: str, avant, apres):
    import json
    import os
    from datetime import datetime

    from atelier.domain import projet

    f = projet.PROJECT_DIR / "discovery" / "autorisations.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"date": datetime.now().astimezone().isoformat(timespec="seconds"),
                             "auteur": os.environ.get("USERNAME") or os.environ.get("USER") or "automaticien",
                             "application": app or "", "environnement": environnement, "quoi": quoi, "avant": avant, "apres": apres},
                            ensure_ascii=False) + "\n")


def journal_autorisations(limite: int = 100) -> list[dict]:
    import json

    from atelier.domain import projet

    f = projet.PROJECT_DIR / "discovery" / "autorisations.jsonl"
    return [json.loads(x) for x in f.read_text("utf-8").splitlines() if x.strip()][-limite:][::-1] if f.exists() else []


def maj_regles(sensibles: list[str] | None = None, environnements: dict | None = None, app: str | None = None,
               liste_rouge_levee: dict | None = None, agent_sensible: dict | None = None,
               exploration_libre: dict | None = None) -> dict:
    from atelier.discovery import carte

    r = regles(app)
    if liste_rouge_levee is not None:  # liste rouge de l'application, sinon celle par défaut (celle qui s'applique)
        rouge = set((carte.config_app(app).get("liste_rouge") or {}).get("textes") or carte.LISTE_ROUGE_DEFAUT)
        nouveau = {}
        for env, motifs in liste_rouge_levee.items():
            env, m = str(env).strip(), [x.strip() for x in motifs or [] if str(x).strip()]
            inconnus = [x for x in m if x not in rouge]
            if inconnus:
                raise ValueError(f"Pas dans la liste rouge de l'application : {', '.join(inconnus)}.")
            if env and m:
                nouveau[env] = sorted(set(m))
        for env in set(nouveau) | set(r["liste_rouge_levee"]):
            if nouveau.get(env) != r["liste_rouge_levee"].get(env):
                _journaliser(app, "liste rouge levée", env, r["liste_rouge_levee"].get(env, []), nouveau.get(env, []))
        r["liste_rouge_levee"] = nouveau
    if agent_sensible is not None:
        from datetime import datetime
        import os

        nouveau = {}
        for env, actif in agent_sensible.items():
            env = str(env).strip()
            if env and actif:
                nouveau[env] = r["agent_sensible"].get(env) or {
                    "actif": True, "par": os.environ.get("USERNAME") or os.environ.get("USER") or "automaticien",
                    "date": datetime.now().astimezone().isoformat(timespec="seconds")}
        for env in set(nouveau) | set(r["agent_sensible"]):
            if bool(nouveau.get(env)) != bool(r["agent_sensible"].get(env)):
                _journaliser(app, "agent autorisé sur les actions sensibles", env, bool(r["agent_sensible"].get(env)), bool(nouveau.get(env)))
        r["agent_sensible"] = nouveau
    if exploration_libre is not None:
        from datetime import datetime
        import os

        nouveau = {}
        for env, actif in exploration_libre.items():
            env = str(env).strip().lower()
            if env and actif:
                nouveau[env] = r["exploration_libre"].get(env) or {
                    "actif": True, "par": os.environ.get("USERNAME") or os.environ.get("USER") or "automaticien",
                    "date": datetime.now().astimezone().isoformat(timespec="seconds")}
        for env in set(nouveau) | set(r["exploration_libre"]):
            if bool(nouveau.get(env)) != bool(r["exploration_libre"].get(env)):
                _journaliser(app, "exploration autonome sans restriction", env, bool(r["exploration_libre"].get(env)), bool(nouveau.get(env)))
        r["exploration_libre"] = nouveau
    if sensibles is not None:
        motifs = [s.strip() for s in sensibles if str(s).strip()]
        for m in motifs:
            re.compile(m)  # motif invalide : erreur explicite plutôt qu'un classement faux
        r["sensibles"] = motifs
    if environnements is not None:
        envs = {}
        for env, cl in environnements.items():
            env = str(env).strip()
            if not env:
                continue
            inconnues = set(cl) - set(CLASSES)
            if inconnues:
                raise ValueError(f"Classe inconnue : {', '.join(sorted(inconnues))} ({', '.join(CLASSES)}).")
            if "forbidden" in cl:
                raise ValueError("Une action interdite (liste rouge) n'est autorisée sur aucun environnement.")
            envs[env] = [c for c in CLASSES if c in cl]
        r["environnements"] = envs
    carte.maj_app(app, classement=r)
    return r


def deconnexion_autorisee(environnement: str, app: str | None = None) -> bool:
    """La déconnexion (famille « déconnexion » de la liste rouge) est-elle levée pour cet environnement ?"""
    r = regles(app)
    return bool(environnement) and (sans_restriction(environnement, r) or bool(leves(r, environnement) & set(FAMILLES["deconnexion"])))


def autoriser_deconnexion(environnement: str, autoriser: bool = True, app: str | None = None) -> dict:
    """Lève (ou remet) la déconnexion de la liste rouge pour un environnement : l'automaticien et l'agent peuvent alors
    se déconnecter pendant une session (Discovery, vérification d'un test) sur cet environnement, quel que soit le
    parcours. Décision humaine journalisée (discovery/autorisations.jsonl) ; l'exploration autonome ne la touche pas."""
    from atelier.discovery import carte

    env = str(environnement or "").strip()
    if not env:
        raise ValueError("Environnement obligatoire : la déconnexion s'autorise pour un environnement (ex. la recette).")
    r = regles(app)
    rouge = (carte.config_app(app).get("liste_rouge") or {}).get("textes") or carte.LISTE_ROUGE_DEFAUT
    famille_ = [m for m in rouge if m in FAMILLES["deconnexion"]]
    if autoriser and not famille_:  # rien à lever : sans ce message, la case se décocherait sans explication
        raise ValueError("La liste rouge de cette application ne contient pas la déconnexion : elle n'a pas à être autorisée.")
    cle = next((k for k in r["liste_rouge_levee"] if k.strip().lower() == env.lower()), env)
    actuels = [m for m in r["liste_rouge_levee"].get(cle, []) if m not in FAMILLES["deconnexion"]]
    nouveau = {k: v for k, v in r["liste_rouge_levee"].items() if k != cle}
    if autoriser or actuels:
        nouveau[cle] = sorted(set(actuels) | (set(famille_) if autoriser else set()))
    maj_regles(app=app, liste_rouge_levee=nouveau)
    return {"environnement": cle, "deconnexion_autorisee": deconnexion_autorisee(cle, app)}


def marquer(cle: str, classe: str, app: str | None = None) -> dict:
    """Classement manuel d'un élément (par sa clé) ; « auto » retire le classement manuel."""
    from atelier.discovery import carte

    if not cle.strip():
        raise ValueError("Clé d'élément obligatoire.")
    if classe not in CLASSES + ("auto",):
        raise ValueError(f"Classe : {', '.join(CLASSES)} ou auto.")
    r = regles(app)
    if classe == "auto":
        r["cles"].pop(cle, None)
    else:
        r["cles"][cle] = classe
    carte.maj_app(app, classement=r)
    return r


def famille(motif_ou_mot: str) -> tuple[str, ...]:
    """Motifs de la famille d'actions que désigne un motif de liste rouge (« d[ée]connex ») ou un mot
    (« déconnexion », « Se déconnecter », « logout ») ; vide hors famille."""
    x = str(motif_ou_mot or "").strip()
    for motifs in FAMILLES.values():
        if x in motifs or any(re.search(m, x, re.I) for m in motifs):
            return motifs
    return ()


def env_cle(d: dict, environnement: str):
    """Valeur d'un réglage par environnement, nom comparé sans casse ni espaces (« Android_plateform » = « android_plateform »)."""
    e = str(environnement or "").strip().lower()
    return next((v for k, v in (d or {}).items() if str(k).strip().lower() == e), None) if e else None


def leves(r: dict, environnement: str) -> set[str]:
    """Motifs de liste rouge levés pour l'environnement, familles comprises."""
    out = set(env_cle(r.get("liste_rouge_levee") or {}, environnement) or [])
    return out | {m for x in list(out) for m in famille(x)}


def autorisee_par_le_parcours(element: dict, autorisees) -> str:
    """Action autorisée par le cadrage du parcours de la session (motif de liste rouge comme « checkout », ou libellé
    comme « Ajouter au panier ») qui désigne cet élément ; vide sinon. Comparaison sans casse, sur la clé et le libellé.
    Un motif de la liste rouge (« d[ée]connex ») vaut comme motif ; une famille (« déconnexion ») vaut pour tous ses motifs."""
    if not autorisees:
        return ""
    from atelier.discovery import carte

    brut = f"{element.get('key', '')} {element.get('libelle', '')}"
    txt = brut.lower()
    txt_mots = re.sub(r"[_\W]+", " ", txt)
    for a in autorisees:
        x = str(a or "").strip().lower()
        if not x:
            continue
        if x in txt or re.sub(r"[_\W]+", " ", x).strip() in txt_mots:
            return str(a)
        motifs = set(famille(a)) | ({str(a).strip()} if str(a).strip() in carte.LISTE_ROUGE_DEFAUT else set())
        if any(re.search(m, brut, re.I) for m in motifs):
            return str(a)
    return ""


def interdit(element: dict, app: str | None = None, r: dict | None = None, environnement: str = "", autorisees=()) -> str:
    """Motif de la liste rouge qui interdit l'élément (vide sinon) ; les motifs levés pour l'environnement ne
    comptent pas (sans environnement : liste rouge complète), ni ceux que le parcours de la session autorise."""
    from atelier.discovery import carte

    r = r or regles(app)
    # liste rouge portée par les règles (lues une fois pour tout un graphe : 2 300 éléments relisaient la fiche, ≈ 7 s)
    lr = r["liste_rouge"] if "liste_rouge" in r else (carte.config_app(app).get("liste_rouge") or {})
    if environnement and sans_restriction(environnement, r):  # tout est permis sur cet environnement de recette
        return ""
    if element.get("key") in (lr.get("cles") or []):
        return element.get("key")
    if environnement and exploration_libre(environnement, r):  # sans restriction : seules les clés interdites une à une restent
        return ""
    levés = leves(r, environnement) if environnement else set()
    if autorisee_par_le_parcours(element, autorisees):
        return ""  # le cadrage du parcours autorise explicitement cette action (décision humaine journalisée)
    txt = f"{element.get('key', '')} {element.get('libelle', '')}"
    return next((m for m in (lr.get("textes") or carte.LISTE_ROUGE_DEFAUT) if m not in levés and re.search(m, txt, re.I)), "")


def classer(element: dict, app: str | None = None, r: dict | None = None, environnement: str = "", autorisees=()) -> dict:
    """Classe d'un élément observé ({key, type, libelle}) et raison, du plus strict au moins strict. environnement :
    les motifs de liste rouge levés pour cet environnement ne s'appliquent pas (actions guidées seulement)."""
    r = r or regles(app)
    cle = element.get("key") or ""
    txt = f"{cle} {element.get('libelle') or ''}"
    rouge = interdit(element, app, r, environnement, autorisees)
    if rouge:
        return {"classe": "forbidden", "raison": f"liste rouge de l'application (« {rouge} »)"}
    manuel = r["cles"].get(cle)
    if manuel:
        return {"classe": manuel, "raison": "classement manuel"}
    motif = next((m for m in r["sensibles"] if re.search(m, txt, re.I)), None)
    verbe = VERBES_ACTION.search(txt)
    if motif and verbe:
        return {"classe": "sensitive", "raison": f"action « {verbe.group(0)} » sur un sujet sensible (« {motif} »)"}
    if element.get("type") in CONTROLES:
        return {"classe": "controlled", "raison": "saisie ou sélection"}
    if motif:
        return {"classe": "safe", "raison": f"navigation vers un sujet sensible (« {motif} »), sans action"}
    return {"classe": "safe", "raison": "navigation"}


def autorise(element: dict, contexte: str = "guidee", environnement: str = "", confirme: bool = False,
             app: str | None = None, agent: bool = False, autorisees=()) -> dict:
    """L'atelier peut-il exécuter cette action ? exploration et suggestion : « safe » seulement ; guidé : classes
    autorisées pour l'environnement ; une action sensible exige en plus une confirmation explicite.
    autorisees : actions autorisées par le cadrage du parcours de la session (guidé seulement, automaticien ou agent) :
    ni liste rouge ni confirmation pour elles, l'environnement devant toujours permettre leur classe (invariant 6)."""
    if contexte not in CONTEXTES:
        raise ValueError(f"Contexte : {', '.join(CONTEXTES)}.")
    r = regles(app)
    if sans_restriction(environnement, r):  # recette « sans restriction » : payer, envoyer, ajouter… sans confirmation
        return {**classer(element, app, r, environnement), "autorise": True, "motif": "", "sans_restriction": True}
    libre = contexte in ("exploration", "suggestion") and exploration_libre(environnement, r)
    # exploration : liste rouge complète, sauf exploration sans restriction sur cet environnement
    par_parcours = autorisee_par_le_parcours(element, autorisees) if contexte == "guidee" else ""
    c = classer(element, app, r, environnement if contexte == "guidee" or libre else "", autorisees if par_parcours else ())
    classe = c["classe"]
    if classe == "forbidden":
        return {**c, "autorise": False, "motif": "Action interdite (liste rouge) : jamais exécutée par l'atelier."}
    if libre:
        return {**c, "autorise": True, "motif": "", "exploration_libre": True}
    if contexte in ("exploration", "suggestion"):
        ok = classe == "safe"
        return {**c, "autorise": ok, "motif": "" if ok else f"Action {LIBELLES[classe]} : jamais en {contexte}, à faire à la main."}
    permises = env_cle(r["environnements"], environnement)
    if permises is None:  # environnement non réglé ; une liste vide, elle, veut dire « rien n'est permis »
        permises = POLITIQUE_DEFAUT
    if classe not in permises:
        return {**c, "autorise": False,
                "motif": f"Action {LIBELLES[classe]} non autorisée sur l'environnement « {environnement or 'non précisé'} » "
                         f"(autorisées : {', '.join(LIBELLES[x] for x in permises)})."}
    if par_parcours:
        return {**c, "autorise": True, "motif": "", "par_parcours": par_parcours}
    if classe == "sensitive" and agent:
        a = env_cle(r["agent_sensible"], environnement)
        if not a:
            return {**c, "autorise": False, "confirmation": True,
                    "motif": f"Action sensible : réservée à l'automaticien sur « {environnement or 'environnement non précisé'} » "
                             "(Discovery › Settings : autoriser l'agent sur cet environnement)."}
        return {**c, "autorise": True, "motif": "", "par_agent": True, "autorisation": a}
    if classe == "sensitive" and not confirme:
        return {**c, "autorise": False, "confirmation": True, "motif": "Action sensible : confirmation explicite requise."}
    return {**c, "autorise": True, "motif": ""}
