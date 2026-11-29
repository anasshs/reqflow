"""Référentiel des inputs conversationnels : une seule table, `conversation_inputs`, dans `chatbot/chatbot.db` du projet.

Champs : id, intent, user_input, expected_widget, expected_result, language, source (manuel / IA), status (à valider /
validé). Une formulation proposée par l'IA entre « à valider » : seul le QA la valide ; une campagne ne prend par défaut
que les inputs validés."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import yaml

from atelier.domain import projet

SOURCES = ("manuel", "IA")
STATUTS = ("à valider", "validé")
CHAMPS = ("intent", "user_input", "expected_widget", "expected_result", "language", "source", "status", "axe")
CONFIG_DEFAUT = {
    "plateforme": "android",
    # prérequis : ressources Robot du dépôt et keyword qui amène à l'écran d'où le chatbot s'ouvre (connexion comprise)
    "ressources": [], "prerequis": "", "retour": "",
    # locators du chatbot (ceux de l'application testée : jamais écrits dans l'atelier)
    "ouvrir": "", "champ": "", "envoyer": "",
    # facultatif : bouton « nouvelle conversation », touché avant chaque message — chaque cas part d'un fil vide, sa
    # réponse ne peut pas être confondue avec la précédente
    "nouvelle_conversation": "",
    "confirmer_nouvelle_conversation": "",   # bouton qui confirme, si l'application demande confirmation
    # lecture de la réponse dans la hiérarchie : identifiants courts (sans « paquet:id/ »)
    "conteneur": "", "message_utilisateur": "", "texte_bot": "", "actions": "", "fin_reponse": "",
    "widgets": {},            # identifiant du widget -> nom lisible
    # widget attendu par défaut d'une intention : toutes ses formulations l'héritent, sauf celle qui a le sien
    # (ou « aucun » : la formulation n'attend pas de widget, quoi que dise l'intention)
    "widgets_intentions": {},
    "ignorer": [],            # identifiants d'enfants du fil qui ne sont pas des widgets
    "attente_s": 30,
    # qui juge les critères en langage naturel : "" (automatique : Promptfoo s'il a un modèle, sinon l'agent de
    # l'atelier), "promptfoo" ou "agent" ; promptfoo.fournisseur : modèle juge de Promptfoo (sa clé reste dans l'environnement)
    "juge": "", "promptfoo": {},
    # une formulation sans aucun attendu (ni widget, ni résultat) est quand même jugée, sur la pertinence de la réponse
    "pertinence_sans_attendu": True,
    # publication d'un run dans Xray (xray.py) : dossier du référentiel Xray, intention -> clé du test, statuts
    "xray": {},
}


def dossier() -> Path:
    return projet.PROJECT_DIR / "chatbot"


def _base() -> sqlite3.Connection:
    d = dossier()
    d.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(d / "chatbot.db")
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS conversation_inputs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, intent TEXT NOT NULL, user_input TEXT NOT NULL,
        expected_widget TEXT NOT NULL DEFAULT '', expected_result TEXT NOT NULL DEFAULT '',
        language TEXT NOT NULL DEFAULT 'fr', source TEXT NOT NULL DEFAULT 'manuel', status TEXT NOT NULL DEFAULT 'validé',
        UNIQUE(intent, user_input))""")
    if "axe" not in {x[1] for x in c.execute("PRAGMA table_info(conversation_inputs)")}:  # axe de couverture (facultatif)
        c.execute("ALTER TABLE conversation_inputs ADD COLUMN axe TEXT NOT NULL DEFAULT ''")
    return c


def _propre(texte) -> str:
    return " ".join(str(texte or "").split())


def configuration() -> dict:
    """Réglages du chatbot de l'application (chatbot/config.yaml du projet), complétés par les valeurs par défaut."""
    f = dossier() / "config.yaml"
    try:
        lu = yaml.safe_load(f.read_text("utf-8")) if f.exists() else {}
    except (OSError, yaml.YAMLError) as e:
        raise ValueError(f"chatbot/config.yaml illisible : {e}") from e
    return {**CONFIG_DEFAUT, **(lu if isinstance(lu, dict) else {})}


def enregistrer_configuration(cfg: dict) -> dict:
    inconnus = set(cfg) - set(CONFIG_DEFAUT)
    if inconnus:
        raise ValueError(f"Réglage(s) inconnu(s) : {', '.join(sorted(inconnus))}.")
    d = dossier()
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.yaml").write_text(yaml.safe_dump({**configuration(), **cfg}, allow_unicode=True, sort_keys=False), "utf-8")
    return configuration()


def manques_configuration(cfg: dict | None = None) -> list[str]:
    """Ce qu'il faut régler avant de pouvoir exécuter (vide : prêt)."""
    cfg = cfg or configuration()
    lib = {"ouvrir": "le bouton qui ouvre le chatbot", "champ": "le champ de saisie", "envoyer": "le bouton d'envoi",
           "conteneur": "le fil des messages", "texte_bot": "le texte des réponses du bot"}
    return [f"{lib[k]} ({k})" for k in lib if not str(cfg.get(k) or "").strip()]


AUCUN_WIDGET = "aucun"  # valeur d'une formulation qui n'attend PAS de widget, même si son intention en a un


def widget_effectif(ligne: dict, par_intention: dict) -> str:
    """Le widget réellement attendu pour une formulation : le sien, sinon celui de son intention ; « aucun » = pas de widget."""
    propre = str(ligne.get("expected_widget") or "").strip()
    if propre.casefold() == AUCUN_WIDGET:
        return ""
    return propre or str(par_intention.get(ligne.get("intent", "")) or "")


def lister(intent: str = "", status: str = "") -> list[dict]:
    """Les formulations. `widget_effectif` : le widget attendu une fois l'héritage de l'intention appliqué (c'est lui
    qu'une campagne contrôle) ; `expected_widget` reste ce que la formulation porte en propre."""
    par_intention = configuration().get("widgets_intentions") or {}
    with closing(_base()) as c:
        q, args = "SELECT * FROM conversation_inputs WHERE 1=1", []
        if intent:
            q, args = q + " AND intent = ?", args + [intent]
        if status:
            q, args = q + " AND status = ?", args + [status]
        return [{**dict(r), "widget_effectif": widget_effectif(dict(r), par_intention)}
                for r in c.execute(q + " ORDER BY intent COLLATE NOCASE, id", args)]


def widgets_connus() -> list[str]:
    """Les widgets proposés dans les listes : ceux nommés dans la configuration, ceux des intentions, ceux déjà utilisés."""
    cfg = configuration()
    vus = [*(cfg.get("widgets") or {}), *(cfg.get("widgets_intentions") or {}).values()]
    with closing(_base()) as c:
        vus += [r[0] for r in c.execute("SELECT DISTINCT expected_widget FROM conversation_inputs WHERE expected_widget != ''")]
    return list(dict.fromkeys(w for w in vus if w and str(w).casefold() != AUCUN_WIDGET))


def intentions() -> list[dict]:
    """[{intent, inputs, valides, a_valider}] du référentiel."""
    out: dict = {}
    for r in lister():
        x = out.setdefault(r["intent"], {"intent": r["intent"], "inputs": 0, "valides": 0, "a_valider": 0})
        x["inputs"] += 1
        x["valides" if r["status"] == "validé" else "a_valider"] += 1
    return list(out.values())


def ajouter(intent: str, user_input: str, expected_widget: str = "", expected_result: str = "", language: str = "fr",
            source: str = "manuel", status: str = "", axe: str = "") -> dict:
    """Ajoute une formulation. Proposée par l'IA : « à valider » d'office. Déjà présente pour cette intention : rendue
    telle quelle (pas de doublon)."""
    intent, user_input = _propre(intent), _propre(user_input)
    if not intent or not user_input:
        raise ValueError("Intention et formulation obligatoires.")
    if len(user_input) > 500:
        raise ValueError("Formulation trop longue (500 caractères au plus).")
    if source not in SOURCES:
        raise ValueError(f"Source : {', '.join(SOURCES)}.")
    status = "à valider" if source == "IA" else (status or "validé")
    if status not in STATUTS:
        raise ValueError(f"Statut : {', '.join(STATUTS)}.")
    with closing(_base()) as c:
        deja = c.execute("SELECT * FROM conversation_inputs WHERE intent = ? COLLATE NOCASE AND user_input = ? COLLATE NOCASE",
                         (intent, user_input)).fetchone()
        if deja:
            return {**dict(deja), "existant": True}
        cur = c.execute("INSERT INTO conversation_inputs (intent, user_input, expected_widget, expected_result, language, source, status, axe) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (intent, user_input, _propre(expected_widget), str(expected_result or "").strip(), _propre(language) or "fr", source, status,
                         _propre(axe)))
        c.commit()
        return dict(c.execute("SELECT * FROM conversation_inputs WHERE id = ?", (cur.lastrowid,)).fetchone())


def modifier(iid: int, **champs) -> dict:
    inconnus = set(champs) - set(CHAMPS)
    if inconnus:
        raise ValueError(f"Champ(s) inconnu(s) : {', '.join(sorted(inconnus))}.")
    if "status" in champs and champs["status"] not in STATUTS:
        raise ValueError(f"Statut : {', '.join(STATUTS)}.")
    with closing(_base()) as c:
        if not c.execute("SELECT 1 FROM conversation_inputs WHERE id = ?", (iid,)).fetchone():
            raise KeyError(f"Input {iid} inconnu.")
        for k, v in champs.items():
            c.execute(f"UPDATE conversation_inputs SET {k} = ? WHERE id = ?",  # noqa: S608 — k vient de CHAMPS
                      (str(v).strip() if k == "expected_result" else _propre(v), iid))
        c.commit()
        return dict(c.execute("SELECT * FROM conversation_inputs WHERE id = ?", (iid,)).fetchone())


def modifier_intention(intent: str, nom: str = "", expected_widget: str | None = None, expected_result: str = "", remplacer: bool = False) -> dict:
    """Renomme une intention, règle son widget par défaut, et / ou donne un résultat attendu à ses formulations.
    expected_widget : None = on n'y touche pas ; « » = l'intention n'a plus de widget par défaut ; sinon le widget que
    toutes ses formulations héritent (celles qui portaient déjà ce même widget en propre sont remises à l'héritage ;
    avec `remplacer`, toutes le sont). Résultat attendu : vide = rien ne change ; sans `remplacer`, seules les
    formulations qui n'en ont pas le reçoivent. Le test Xray de l'intention (xray.tests) suit le renommage."""
    intent, nouveau = _propre(intent), _propre(nom) or _propre(intent)
    widget = None if expected_widget is None else _propre(expected_widget)
    attendus = {"expected_result": str(expected_result or "").strip()}
    with closing(_base()) as c:
        if not c.execute("SELECT 1 FROM conversation_inputs WHERE intent = ?", (intent,)).fetchone():
            raise KeyError(f"Intention « {intent} » inconnue.")
        if nouveau.casefold() != intent.casefold() and c.execute("SELECT 1 FROM conversation_inputs WHERE intent = ? COLLATE NOCASE", (nouveau,)).fetchone():
            raise ValueError(f"L'intention « {nouveau} » existe déjà : choisir un autre nom.")
        n = 0
        for champ, v in attendus.items():
            if v:
                n += c.execute(f"UPDATE conversation_inputs SET {champ} = ? WHERE intent = ?"  # noqa: S608 — champ : nom fixe ci-dessus
                               + ("" if remplacer else f" AND {champ} = ''"), (v, intent)).rowcount
        if widget:  # les formulations héritent : celles qui répétaient ce widget (ou toutes, sur demande) n'en portent plus en propre
            c.execute("UPDATE conversation_inputs SET expected_widget = '' WHERE intent = ?" + ("" if remplacer else " AND expected_widget = ?"),
                      (intent,) if remplacer else (intent, widget))
        if nouveau != intent:
            c.execute("UPDATE conversation_inputs SET intent = ? WHERE intent = ?", (nouveau, intent))
        c.commit()
    cfg = configuration()
    maj = {}
    par_intention = dict(cfg.get("widgets_intentions") or {})
    if widget is not None or (nouveau != intent and intent in par_intention):
        actuel = par_intention.pop(intent, "")
        valeur = actuel if widget is None else widget
        par_intention.pop(nouveau, None)
        if valeur:
            par_intention[nouveau] = valeur
        maj["widgets_intentions"] = par_intention
    if nouveau != intent:
        x = dict(cfg.get("xray") or {})
        tests = dict(x.get("tests") or {})
        if intent in tests:
            tests[nouveau] = tests.pop(intent)
            maj["xray"] = {**x, "tests": tests}
    if maj:
        enregistrer_configuration(maj)
    return {"intent": nouveau, "attendus_poses": n, "widget": (configuration().get("widgets_intentions") or {}).get(nouveau, "")}


def valider(ids: list[int]) -> int:
    """Décision du QA : ces formulations (proposées par l'IA ou saisies) entrent dans le référentiel validé."""
    with closing(_base()) as c:
        n = sum(c.execute("UPDATE conversation_inputs SET status = 'validé' WHERE id = ?", (int(i),)).rowcount for i in ids)
        c.commit()
        return n


def supprimer(ids: list[int]) -> int:
    with closing(_base()) as c:
        n = sum(c.execute("DELETE FROM conversation_inputs WHERE id = ?", (int(i),)).rowcount for i in ids)
        c.commit()
        restantes = {r[0] for r in c.execute("SELECT DISTINCT intent FROM conversation_inputs")}
    par_intention = configuration().get("widgets_intentions") or {}
    if any(i not in restantes for i in par_intention):  # une intention sans formulation n'existe plus : son widget par défaut non plus
        enregistrer_configuration({"widgets_intentions": {i: w for i, w in par_intention.items() if i in restantes}})
    return n


def selection(intents: list[str] | None = None, ids: list[int] | None = None, tous: bool = False, avec_non_valides: bool = False) -> list[dict]:
    """Inputs d'une campagne : par intentions, par identifiants, ou tout le référentiel ; validés seulement, sauf demande."""
    tout = lister()
    if ids:
        voulu = {int(i) for i in ids}
        out = [r for r in tout if r["id"] in voulu]
    elif intents:
        voulu = {i.casefold() for i in intents}
        out = [r for r in tout if r["intent"].casefold() in voulu]
    elif tous:
        out = tout
    else:
        raise ValueError("Choisir des intentions, des inputs, ou tout le référentiel.")
    return out if (avec_non_valides or ids) else [r for r in out if r["status"] == "validé"]
