"""Campagne de tests du chatbot : des inputs choisis au rapport.

1. creer     : inputs du référentiel -> cas (cas.json), suite Robot (suite.robot) et réglages lus par la bibliothèque ;
2. params_run: paramètres du run pour la file d'exécution de l'atelier (un seul run à la fois sur le téléphone) ;
3. le run    : Appium ouvre le chatbot, envoie chaque message, attend la réponse, relève texte / widget / boutons et
               une capture (resultats.jsonl) — il ne clique jamais dans une réponse ;
4. qualifier : Python contrôle le déterministe (widget attendu, « contient », « regex ») ; Promptfoo qualifie le
               conversationnel ; statut par cas : PASS, FAIL, BLOCKED (pas de réponse exploitable), NEEDS_REVIEW (rien
               à contrôler, critère sans juge, formulation non validée).

Tout vit dans chatbot/campagnes/<id>/ du projet. Aucun appel à Xray ni à Jira."""
from __future__ import annotations

import csv
import io
import json
import re
import time
from pathlib import Path

from atelier.chatbot import jugement, promptfoo, referentiel
from atelier.domain import projet

STATUTS = ("PASS", "FAIL", "BLOCKED", "NEEDS_REVIEW")
_ID = re.compile(r"^CBC-\d{8}-\d{6}$")

SUITE = """*** Settings ***
Documentation     Campagne chatbot {cid} — générée par l'atelier (régénérée à chaque campagne : ne pas modifier ici).
...               Chaque test envoie UN message au chatbot et relève sa réponse ; rien n'est cliqué dans une réponse.
Library           AppiumLibrary
Library           {lib}    {dossier}    {dossier}/config.json
{ressources}
Suite Setup       Ouvrir Le Chatbot
Suite Teardown    Quitter Le Chatbot
Test Tags         chatbot

*** Variables ***
${{CB_OUVRIR}}     {ouvrir}
${{CB_CHAMP}}      {champ}
${{CB_ENVOYER}}    {envoyer}
${{CB_DOSSIER}}    {dossier}
${{CB_NOUVELLE}}   {nouvelle}
${{CB_CONFIRMER}}  {confirmer}

*** Keywords ***
Ouvrir Le Chatbot
{prerequis}    Wait Until Element Is Visible    ${{CB_OUVRIR}}    25s
    Click Element    ${{CB_OUVRIR}}
    Wait Until Element Is Visible    ${{CB_CHAMP}}    25s

Quitter Le Chatbot
    Terminer La Campagne
{retour}
Repartir D Une Conversation Neuve
    [Documentation]    Si l'application a un bouton « nouvelle conversation » (réglage nouvelle_conversation) : chaque cas
    ...                part d'un fil vide. Sans effet s'il n'est pas réglé ou pas affiché (fil déjà vide).
    IF    $CB_NOUVELLE != "${{EMPTY}}"
        ${{present}}=    Run Keyword And Return Status    Wait Until Element Is Visible    ${{CB_NOUVELLE}}    3s
        IF    ${{present}}    Run Keyword And Ignore Error    Wait Until Keyword Succeeds    8s    1s    Element Should Be Enabled    ${{CB_NOUVELLE}}
        IF    ${{present}}    Click Element    ${{CB_NOUVELLE}}
        IF    ${{present}} and $CB_CONFIRMER != "${{EMPTY}}"    Confirmer La Conversation Neuve
        IF    ${{present}}    Sleep    1.5s
    END

Confirmer La Conversation Neuve
    [Documentation]    L'application demande de confirmer l'abandon de la discussion en cours (réglage
    ...                confirmer_nouvelle_conversation) : seule la discussion de test est supprimée.
    ${{demande}}=    Run Keyword And Return Status    Wait Until Element Is Visible    ${{CB_CONFIRMER}}    3s
    IF    ${{demande}}    Click Element    ${{CB_CONFIRMER}}

Envoyer Le Message
    [Documentation]    Saisit le message et l'envoie, puis vérifie qu'il a quitté le champ de saisie. Tant que le bot écrit
    ...                encore la réponse précédente, le bouton d'envoi peut servir à l'interrompre : nouvel essai.
    [Arguments]    ${{message}}
    Input Text    ${{CB_CHAMP}}    ${{message}}
    FOR    ${{essai}}    IN RANGE    3
        Click Element    ${{CB_ENVOYER}}
        Sleep    1s
        ${{reste}}=    Get Text    ${{CB_CHAMP}}
        IF    $reste.strip() != $message.strip()    RETURN
        Sleep    2s
    END
    Fail    Le message n'est pas parti : il est resté dans le champ de saisie

Capturer Le Cas
    [Arguments]    ${{cas}}
    ${{ok}}    ${{chemin}}=    Run Keyword And Ignore Error    Capture Page Screenshot    ${{CB_DOSSIER}}/captures/${{cas}}.png
    RETURN    captures/${{cas}}.png

Dérouler Un Message Du Chatbot
    [Arguments]    ${{cas}}    ${{message}}
    ${{debut}}=    Get Time    epoch
    TRY
        Repartir D Une Conversation Neuve
        Wait Until Element Is Visible    ${{CB_CHAMP}}    20s
        Noter L Etat Du Chatbot
        Envoyer Le Message    ${{message}}
        ${{reponse}}=    Attendre La Reponse Du Chatbot    ${{message}}
    EXCEPT    AS    ${{erreur}}
        ${{capture}}=    Capturer Le Cas    ${{cas}}
        Ecrire Le Resultat Du Cas    ${{cas}}    ${{message}}    capture=${{capture}}    erreur=${{erreur}}
        Fail    Chatbot injoignable : ${{erreur}}
    END
    ${{capture}}=    Capturer Le Cas    ${{cas}}
    ${{fin}}=    Get Time    epoch
    Ecrire Le Resultat Du Cas    ${{cas}}    ${{message}}    ${{reponse}}    ${{capture}}    duree_s=${{{{ $fin - $debut }}}}
    Should Be True    ${{reponse}}[trouve]    Aucune réponse du chatbot à ce message

*** Test Cases ***
{tests}"""


def _racine() -> Path:
    return referentiel.dossier() / "campagnes"


def dossier(cid: str) -> Path:
    if not _ID.match(cid or ""):
        raise ValueError("Identifiant de campagne attendu (CBC-AAAAMMJJ-HHMMSS).")
    return _racine() / cid


def _cellule(texte: str) -> str:
    """Texte d'un message comme cellule Robot : ni variable, ni commentaire, ni argument nommé, ni séparateur de cellules."""
    t = " ".join(str(texte).split())
    t = t.replace("\\", "\\\\").replace("${", "\\${").replace("@{", "\\@{").replace("&{", "\\&{").replace("%{", "\\%{").replace("=", "\\=")
    return ("\\" + t) if t.startswith("#") else t


def _lire(cid: str, nom: str, defaut):
    f = dossier(cid) / nom
    try:
        return json.loads(f.read_text("utf-8")) if f.exists() else defaut
    except ValueError:
        return defaut


def _ecrire(cid: str, nom: str, data) -> None:
    d = dossier(cid)
    d.mkdir(parents=True, exist_ok=True)
    (d / nom).write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")


def creer(intents: list[str] | None = None, ids: list[int] | None = None, tous: bool = False, avec_non_valides: bool = False,
          nouveaux: list[dict] | None = None, nom: str = "") -> dict:
    """Prépare une campagne. nouveaux : demandes saisies à l'instant ({intent, user_input, …}), ajoutées au référentiel
    (source manuel) puis jouées. Rien n'est exécuté ici."""
    cfg = referentiel.configuration()
    ajoutes = [referentiel.ajouter(x.get("intent", ""), x.get("user_input", ""), x.get("expected_widget", ""), x.get("expected_result", ""),
                                   x.get("language") or "fr")["id"] for x in nouveaux or []]
    inputs = referentiel.selection(intents, ids, tous, avec_non_valides) if (intents or ids or tous) else []
    vus = {i["id"] for i in inputs}
    inputs += [i for i in referentiel.lister() if i["id"] in ajoutes and i["id"] not in vus]
    if not inputs:
        raise ValueError("Aucun input validé dans cette sélection : en valider dans le référentiel, ou choisir d'inclure les formulations à valider.")
    cid = time.strftime("CBC-%Y%m%d-%H%M%S")
    while dossier(cid).exists():
        time.sleep(1.05)
        cid = time.strftime("CBC-%Y%m%d-%H%M%S")
    # expected_widget d'un cas = le widget EFFECTIF (celui de la formulation, sinon celui de son intention)
    cas = [{"cas": f"CB-{n:03d}", "input": i["id"], **{k: i[k] for k in ("intent", "user_input", "expected_result", "language", "source", "status")},
            "expected_widget": i.get("widget_effectif", i["expected_widget"])}
           for n, i in enumerate(inputs, 1)]
    d = dossier(cid)
    (d / "captures").mkdir(parents=True, exist_ok=True)
    _ecrire(cid, "cas.json", cas)
    _ecrire(cid, "config.json", {k: cfg.get(k) for k in ("conteneur", "message_utilisateur", "texte_bot", "actions", "fin_reponse", "ignorer", "attente_s")})
    _ecrire(cid, "campagne.json", {"id": cid, "nom": " ".join(str(nom or "").split())[:120] or f"{len(cas)} input(s) · {', '.join(sorted({c['intent'] for c in cas}))[:80]}",
                                   "cree": time.strftime("%Y-%m-%dT%H:%M:%S"), "run": "", "intentions": sorted({c["intent"] for c in cas})})
    (d / "suite.robot").write_text(_suite(cid, cas, cfg), "utf-8")
    return etat(cid)


def _suite(cid: str, cas: list[dict], cfg: dict) -> str:
    d = dossier(cid).as_posix()
    lib = (Path(__file__).parent / "lib_robot.py").as_posix()
    ressources = "\n".join(f"Resource          {projet.safe_path(r).as_posix()}" for r in cfg.get("ressources") or [])
    kw = lambda nom: f"    {nom}\n" if str(nom or "").strip() else ""  # noqa: E731
    tests = "\n\n".join(f"{c['cas']} {_cellule(c['intent'])} · {_cellule(c['user_input'])[:80]}\n"
                        f"    [Tags]    intention:{re.sub(r'[^A-Za-z0-9_-]+', '_', c['intent'])}\n"
                        f"    Dérouler Un Message Du Chatbot    {c['cas']}    {_cellule(c['user_input'])}" for c in cas)
    retour = f"    Run Keyword And Ignore Error    {cfg['retour']}\n" if str(cfg.get("retour") or "").strip() else ""
    return SUITE.format(cid=cid, lib=lib, dossier=d, ressources=ressources, ouvrir=cfg.get("ouvrir") or "", champ=cfg.get("champ") or "",
                        envoyer=cfg.get("envoyer") or "", nouvelle=cfg.get("nouvelle_conversation") or "${EMPTY}",
                        confirmer=cfg.get("confirmer_nouvelle_conversation") or "${EMPTY}", prerequis=kw(cfg.get("prerequis")), retour=retour, tests=tests) + "\n"


def params_run(cid: str, udid: str = "") -> dict:
    """Paramètres du run Robot de la campagne, pour la file d'exécution. Sans Xray, sans mise à jour du graphe (les écrans
    d'une conversation portent des données du client), opérations jamais validées (OTP_MODE=arret)."""
    cfg = referentiel.configuration()
    manques = referentiel.manques_configuration(cfg)
    if manques:
        raise ValueError("Chatbot pas encore réglé pour cette application : " + ", ".join(manques) + " (chatbot/config.yaml).")
    d = dossier(cid)
    if not (d / "suite.robot").exists():
        raise KeyError(f"Campagne {cid} inconnue.")
    for f in ("resultats.jsonl", "fin.json", "qualification.json"):
        (d / f).unlink(missing_ok=True)  # nouveau run de la même campagne : résultats repris de zéro
    n = len(_lire(cid, "cas.json", []))
    variables = {"PLATFORM": str(cfg.get("plateforme") or "android"), "OTP_MODE": "arret"}
    if udid:
        variables["UDID"] = udid
    return {"target": (d / "suite.robot").relative_to(projet.PROJECT_DIR).as_posix(), "variables": variables, "xray_mode": "aucun",
            "cartographie": False, "timeout_s": max(900, 120 + n * (int(cfg.get("attente_s") or 30) + 30))}


def noter_run(cid: str, run_id: str) -> None:
    c = _lire(cid, "campagne.json", {})
    c["run"], c["lance"] = run_id, time.strftime("%Y-%m-%dT%H:%M:%S")
    _ecrire(cid, "campagne.json", c)


def resultats(cid: str) -> dict:
    """{cas: dernière ligne relevée par le run}."""
    f = dossier(cid) / "resultats.jsonl"
    out = {}
    if f.exists():
        for ligne in f.read_text("utf-8").splitlines():
            try:
                x = json.loads(ligne)
                out[x["cas"]] = x
            except (ValueError, KeyError):
                continue
    return out


def _controles_python(c: dict, r: dict) -> list[dict]:
    """Contrôles déterministes, sans IA : widget attendu, lignes « contient: », « contient pas: », « regex: », « égal: »."""
    texte = " ".join(r.get("textes") or [])
    out = []
    attendu = str(c.get("expected_widget") or "").strip()
    if attendu:
        vus = r.get("widgets") or ([r["widget"]] if r.get("widget") else [])
        out.append({"type": "widget", "valeur": attendu, "succes": attendu in vus,
                    "raison": "" if attendu in vus else f"widget attendu « {attendu} », affiché : {', '.join(vus) or 'aucun'}"})
    for a in promptfoo.assertions(c.get("expected_result", ""), False)[0]:
        v, bas = a["value"], texte.casefold()
        ok = {"icontains": v.casefold() in bas, "not-icontains": v.casefold() not in bas, "equals": texte.strip() == v.strip(),
              "regex": bool(_regex(v, texte))}[a["type"]]
        out.append({"type": a["type"], "valeur": v, "succes": ok, "raison": "" if ok else f"la réponse ne satisfait pas « {a['type']} : {v} »"})
    return out


def _regex(motif: str, texte: str):
    try:
        return re.search(motif, texte, re.I | re.S)
    except re.error:
        return None


def _verdict(c: dict, r: dict | None, x: dict | None, pf_etat: dict, pf_erreur: str = "", fini: bool = True) -> tuple:
    """(statut, raisons, contrôles) d'un cas. r : sa ligne relevée (None : pas atteint) ; x : le jugement de Promptfoo
    s'il y en a un. Sert à la qualification finale et au suivi en direct (où Promptfoo n'a pas encore jugé)."""
    controles, raisons = [], []
    if not r:
        return ("BLOCKED", ["Cas non exécuté : le run n'a pas atteint ce message."], []) if fini else ("EN_ATTENTE", [], [])
    if r.get("erreur") or not r.get("trouve"):
        return "BLOCKED", [r.get("erreur") or "Aucune réponse du chatbot dans le délai."], []
    controles = _controles_python(c, r)
    if x:  # Promptfoo : seuls ses critères en langage naturel s'ajoutent (le déterministe est déjà contrôlé ici)
        controles += [{"par": "promptfoo", **k} for k in x["controles"] if k["type"] == "llm-rubric"]
        if x.get("erreur"):
            raisons.append("Promptfoo : " + x["erreur"])
    # un critère en langage naturel existe-t-il, et Promptfoo l'a-t-il jugé ?
    rubriques = len(promptfoo.assertions(c.get("expected_result", ""), True)[0]) - len(promptfoo.assertions(c.get("expected_result", ""), False)[0])
    a_juger = rubriques > sum(1 for k in controles if k["type"] == "llm-rubric")
    echecs = [k for k in controles if not k["succes"]]
    if r.get("incertain"):  # avant tout contrôle : on ne juge pas une réponse qui n'est peut-être pas celle du message
        statut = "NEEDS_REVIEW"
        raisons.append("Réponse identique à la précédente et bulle du message hors de l'écran : impossible d'affirmer que c'est la réponse à CE message. Voir la capture.")
    elif echecs:
        statut, raisons = "FAIL", raisons + [k["raison"] for k in echecs]
    elif a_juger:
        statut = "NEEDS_REVIEW"
        raisons.append("Critère en langage naturel non évalué : " + (pf_erreur or (
            "Promptfoo n'est pas installé." if not pf_etat.get("installe") else "aucun modèle juge réglé pour Promptfoo.")))
    elif not controles:
        statut, raisons = "NEEDS_REVIEW", ["Aucun attendu défini pour cet input (widget ou résultat) : réponse à relire."]
    else:  # la RÉPONSE est jugée pour elle-même ; que la formulation soit encore « à valider » se lit dans le référentiel
        statut = "PASS"
    return statut, raisons, controles


def suivi(cid: str) -> dict:
    """Supervision d'un run : chaque cas est qualifié dès que sa réponse est relevée (contrôles déterministes ; un
    critère en langage naturel reste « à qualifier » jusqu'à la qualification finale). Par intention et au total."""
    e = etat(cid)
    q = {l["cas"]: l for l in (e.get("qualification") or {}).get("lignes") or []}
    res, fini = resultats(cid), e["phase"] in ("exécutée", "qualifiée")
    cas, courant, cfg = [], "", referentiel.configuration()
    for c in _lire(cid, "cas.json", []):
        r = res.get(c["cas"])
        if c["cas"] in q:
            statut, raisons = q[c["cas"]]["statut"], q[c["cas"]]["raisons"]
        else:
            statut, raisons, _ = _verdict(jugement.avec_pertinence(c, cfg), r, None, {"installe": True}, "jugement à la qualification, en fin de run.", fini=fini)
        if statut == "EN_ATTENTE" and not courant and e["phase"] == "en cours":
            statut, courant = "EN_COURS", c["cas"]
        cas.append({"cas": c["cas"], "input": c.get("input"), "intent": c["intent"], "user_input": c["user_input"], "statut": statut,
                    "raisons": raisons, "heure": str((r or {}).get("date") or "")[11:19], "widget": (r or {}).get("widget", ""),
                    "texte": " ".join((r or {}).get("textes") or [])[:240], "duree_s": (r or {}).get("duree_s", 0),
                    # pour relire un échec depuis la supervision : la réponse entière, la capture, la règle actuelle
                    "reponse": " ".join((r or {}).get("textes") or [])[:1500], "capture": bool((r or {}).get("capture")),
                    "expected_widget": c.get("expected_widget", ""), "expected_result": c.get("expected_result", "")})
    cles = (*STATUTS, "EN_COURS", "EN_ATTENTE")
    intentions: dict = {}
    for x in cas:
        i = intentions.setdefault(x["intent"], {"intent": x["intent"], "total": 0, "faits": 0, "heure": "", "compte": dict.fromkeys(cles, 0)})
        i["total"] += 1
        i["compte"][x["statut"]] += 1
        if x["heure"]:
            i["faits"], i["heure"] = i["faits"] + 1, max(i["heure"], x["heure"])
    for i in intentions.values():
        k = i["compte"]
        i["statut"] = ("EN_COURS" if k["EN_COURS"] else "EN_ATTENTE" if not i["faits"] else "FAIL" if k["FAIL"] else "BLOCKED" if k["BLOCKED"]
                       else "NEEDS_REVIEW" if k["NEEDS_REVIEW"] or k["EN_ATTENTE"] else "PASS")
    debut = _instant(e.get("lance") or "") or min((_instant(r.get("date", "")) or 9e18 for r in res.values()), default=0)
    f = dossier(cid) / "fin.json"
    arret = f.stat().st_mtime if f.exists() else (time.time() if e["phase"] == "en cours" else max((_instant(r.get("date", "")) or 0 for r in res.values()), default=0))
    return {"id": e["id"], "nom": e["nom"], "phase": e["phase"], "run": e.get("run", ""), "total": len(cas), "courant": courant,
            "ecoule_s": int(max(0, arret - debut)) if debut and debut < 9e17 else 0,
            "compte": {k: sum(x["statut"] == k for x in cas) for k in cles}, "intentions": list(intentions.values()), "cas": cas}


def _instant(texte: str) -> float:
    try:
        return time.mktime(time.strptime(str(texte)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return 0.0


def _attendus_a_jour(cid: str) -> list[dict]:
    """Les cas de la campagne, avec l'attendu et le statut ACTUELS du référentiel : un attendu défini (ou adopté) après
    le run sert à la qualification suivante, sans rejouer le message. Une formulation supprimée garde ce qu'elle avait."""
    cas = _lire(cid, "cas.json", [])
    ref = {i["id"]: i for i in referentiel.lister()}
    change = False
    for c in cas:
        i = ref.get(c.get("input"))
        for k, v in ((("expected_widget", i["widget_effectif"]), ("expected_result", i["expected_result"]), ("status", i["status"])) if i else ()):
            if c.get(k) != v:
                c[k], change = v, True
    if change:
        _ecrire(cid, "cas.json", cas)
    return cas


def qualifier(cid: str, lanceur=None) -> dict:
    """Qualifie les résultats relevés (voir le module). Écrit qualification.json et rend l'état de la campagne."""
    cas, res, cfg = _attendus_a_jour(cid), resultats(cid), referentiel.configuration()
    pf_etat = promptfoo.etat(cfg)
    juge = jugement.juge_effectif(cfg, pf_etat)
    if juge:  # sans juge, une formulation sans attendu reste « aucun attendu défini » : personne ne peut dire si la réponse convient
        cas = [jugement.avec_pertinence(c, cfg) for c in cas]
    if juge != "promptfoo":  # Promptfoo ne juge pas : il ne reçoit que les contrôles déterministes
        cfg = {**cfg, "promptfoo": {}}
    reponses = {k: " ".join(r.get("textes") or []) + (f" [widget : {r['widget']}]" if r.get("widget") else "") for k, r in res.items() if r.get("trouve")}
    prep = promptfoo.ecrire_configuration(dossier(cid), cas, reponses, cfg)
    pf, pf_erreur = {}, ""
    # Promptfoo n'est lancé que s'il juge (ses contrôles déterministes sont déjà faits ici, en Python) : sinon une
    # requalification attendrait une demi-minute pour un résultat qui ne sert pas au verdict
    if prep["tests"] and (lanceur or (juge == "promptfoo" and pf_etat["installe"])):
        try:
            pf = promptfoo.evaluer(dossier(cid), lanceur)
        except Exception as e:  # noqa: BLE001 — Promptfoo en panne n'empêche pas la qualification déterministe
            pf_erreur = str(e)[:300]
    attente = pf_erreur
    if juge == "agent":  # l'agent de l'atelier juge les critères en langage naturel : ses jugements arrivent par fichier
        jugement.recueillir(dossier(cid))
        voulus = {c["cas"]: set(jugement.criteres(c.get("expected_result", ""))) for c in cas}
        for k, x in jugement.lire(dossier(cid)).items():  # un jugement sur un critère qui n'est plus celui du cas est laissé de côté
            gardes = [j for j in x["controles"] if j["valeur"] in voulus.get(k, ())]
            pf.setdefault(k, {"controles": []})["controles"] = [*pf.get(k, {}).get("controles", []), *gardes]
        try:
            note = jugement.demander(dossier(cid), cas, res)
        except Exception as e:  # noqa: BLE001 — agent injoignable : les cas restent à relire, avec la raison
            note, attente = {}, f"l'agent de l'atelier n'a pas pu être sollicité ({str(e)[:160]})"
        if note.get("abandon"):
            attente = f"l'agent de l'atelier a répondu sans jugement lisible (demande {note.get('demande', '')}) : réponse à relire."
        elif note:
            attente = f"jugement demandé à l'agent de l'atelier (demande {note.get('demande', '')}) : il s'affichera ici à son retour."
    elif not juge and not attente:
        attente = "aucun juge sur ce poste : régler un modèle pour Promptfoo, ou brancher l'agent de l'atelier."
    lignes = []
    for c in cas:
        r = res.get(c["cas"])
        statut, raisons, controles = _verdict(c, r, pf.get(c["cas"]), pf_etat, attente)
        lignes.append({**c, "statut": statut, "raisons": raisons, "controles": controles, "textes": (r or {}).get("textes", []),
                       "widget": (r or {}).get("widget", ""), "widgets": (r or {}).get("widgets", []), "actions": (r or {}).get("actions", []),
                       "capture": (r or {}).get("capture", ""), "duree_s": (r or {}).get("duree_s", 0)})
    q = {"date": time.strftime("%Y-%m-%dT%H:%M:%S"), "lignes": lignes, "compte": {s: sum(l["statut"] == s for l in lignes) for s in STATUTS},
         "promptfoo": {**pf_etat, "tests": prep["tests"], "evalues": len(pf), "erreur": pf_erreur}, "juge": juge}
    _ecrire(cid, "qualification.json", q)
    return etat(cid)


def etat(cid: str) -> dict:
    """État d'une campagne : préparée, en cours (cas déjà relevés), exécutée (à qualifier) ou qualifiée."""
    c = _lire(cid, "campagne.json", None)
    if c is None:
        raise KeyError(f"Campagne {cid} inconnue.")
    cas, res, q = _lire(cid, "cas.json", []), resultats(cid), _lire(cid, "qualification.json", None)
    fini = (dossier(cid) / "fin.json").exists()
    phase = "qualifiée" if q else "exécutée" if fini else "en cours" if c.get("run") else "préparée"
    rel = dossier(cid).relative_to(projet.PROJECT_DIR).as_posix()
    return {**c, "phase": phase, "dossier": rel, "cas": len(cas), "releves": len(res),
            "conversations": [{**x, **({k: res[x["cas"]].get(k) for k in ("textes", "widget", "widgets", "actions", "capture", "erreur", "trouve", "duree_s")}
                                       if x["cas"] in res else {})} for x in cas],
            "qualification": q, "suite": f"{rel}/suite.robot"}


def lister() -> list[dict]:
    d = _racine()
    out = []
    for x in sorted(d.iterdir(), reverse=True) if d.exists() else []:
        if x.is_dir() and _ID.match(x.name):
            try:
                e = etat(x.name)
                out.append({k: e.get(k) for k in ("id", "nom", "cree", "phase", "cas", "releves", "run", "intentions")}
                           | {"compte": (e.get("qualification") or {}).get("compte")})
            except (KeyError, ValueError):
                continue
    return out[:50]


def exporter_csv(cid: str) -> str:
    """Résultats de la campagne en CSV (séparateur « ; », lisible par un tableur) — base d'un futur export Xray."""
    q = (etat(cid).get("qualification") or {}).get("lignes") or []
    s = io.StringIO()
    w = csv.writer(s, delimiter=";", lineterminator="\n")
    w.writerow(["cas", "intention", "input", "statut", "widget attendu", "widget affiché", "réponse du bot", "boutons", "anomalies", "capture"])
    for l in q:
        w.writerow([l["cas"], l["intent"], l["user_input"], l["statut"], l.get("expected_widget", ""), ", ".join(l.get("widgets") or []),
                    " | ".join(l.get("textes") or []), ", ".join(l.get("actions") or []), " | ".join(l.get("raisons") or []), l.get("capture", "")])
    return s.getvalue()
