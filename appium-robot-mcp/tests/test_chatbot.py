"""Module chatbot : référentiel (une table), campagne (cas, suite Robot), lecture d'une réponse dans une hiérarchie
fictive, qualification (Python pour le déterministe, Promptfoo simulé pour le conversationnel). Aucun Appium, aucun
Promptfoo réel, aucun appel à Xray."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

CFG = {"ouvrir": "id=com.demo:id/btnChat", "champ": "id=com.demo:id/saisie", "envoyer": "id=com.demo:id/envoyer", "conteneur": "fil",
       "message_utilisateur": "texteClient", "texte_bot": "texteBot", "actions": "libelleBouton", "fin_reponse": "avis",
       "ignorer": ["bulle", "bulleBot"], "prerequis": "Je Suis Connecté", "attente_s": 5}
XML = (Path(__file__).parent / "fixtures" / "chatbot" / "reponse_virement.xml").read_text("utf-8")


@pytest.fixture
def chatbot(projet, monkeypatch):
    from atelier.chatbot import jugement, promptfoo, referentiel

    monkeypatch.setattr(jugement, "agent_pret", lambda: False)  # jamais le vrai agent du poste dans les tests
    monkeypatch.setattr(promptfoo, "commande", lambda: None)    # ni le vrai Promptfoo, s'il est installé sur le poste
    referentiel.enregistrer_configuration(CFG)
    return referentiel


def test_referentiel_une_table_et_validation_par_le_qa(chatbot):
    a = chatbot.ajouter("Virement", "  Je veux   faire un virement ", expected_widget="choixBeneficiaire", expected_result="contient: bénéficiaire")
    assert a["user_input"] == "Je veux faire un virement" and a["status"] == "validé" and a["source"] == "manuel"
    assert chatbot.ajouter("virement", "je veux faire un virement")["existant"] is True                 # pas de doublon
    ia = chatbot.ajouter("Virement", "Transfère de l'argent à un proche", source="IA", status="validé")
    assert ia["status"] == "à valider"                                                                  # l'IA propose, le QA décide
    chatbot.ajouter("Recharge", "Je veux recharger mon téléphone")
    assert {i["intent"]: (i["valides"], i["a_valider"]) for i in chatbot.intentions()} == {"Virement": (1, 1), "Recharge": (1, 0)}
    assert [r["id"] for r in chatbot.selection(intents=["Virement"])] == [a["id"]]                      # validés seulement
    assert len(chatbot.selection(intents=["Virement"], avec_non_valides=True)) == 2
    assert chatbot.valider([ia["id"]]) == 1 and len(chatbot.selection(tous=True)) == 3
    with pytest.raises(ValueError):
        chatbot.ajouter("", "x")
    with pytest.raises(ValueError):
        chatbot.selection()
    assert chatbot.supprimer([ia["id"]]) == 1 and chatbot.manques_configuration() == []


def test_lecture_de_la_reponse_sans_donnee_du_client():
    from atelier.chatbot.lib_robot import lire_reponse

    r = lire_reponse(XML, CFG, "Je veux faire un virement")
    assert r["trouve"] and r["complet"] and r["widget"] == "choixBeneficiaire" and r["actions"] == ["Ajouter un bénéficiaire"]
    assert r["textes"] == ["Vers quel bénéficiaire ? Compte <numéro>"]            # numéro masqué ; le nom de la liste n'est pas relevé
    assert "DUPONT" not in json.dumps(r, ensure_ascii=False)
    assert lire_reponse("<hierarchy/>", CFG)["trouve"] is False and lire_reponse("pas du xml", CFG)["trouve"] is False


def test_campagne_de_la_selection_au_rapport(chatbot, projet, monkeypatch):
    from atelier.chatbot import campagne, promptfoo
    from atelier.chatbot.lib_robot import ChatbotLib, lire_reponse

    chatbot.ajouter("Virement", "Je veux faire un virement", expected_widget="choixBeneficiaire", expected_result="contient: bénéficiaire")
    chatbot.ajouter("Virement", "Envoyer 500 DH à Ahmed", expected_widget="autreWidget")
    chatbot.ajouter("Recharge", "Je veux recharger mon téléphone")
    chatbot.ajouter("Recharge", "Recharge mon numéro", expected_result="Le bot propose de choisir un opérateur")
    monkeypatch.setattr(promptfoo, "commande", lambda: None)                       # Promptfoo absent du poste
    e = campagne.creer(tous=True, nouveaux=[{"intent": "Solde", "user_input": "Quel est mon solde ? #1 ${x}=2"}])
    assert e["phase"] == "préparée" and e["cas"] == 5
    suite = (projet / e["suite"]).read_text("utf-8")
    n = {c["user_input"]: c["cas"] for c in e["conversations"]}      # cas numérotés par intention, puis par ordre d'ajout
    VIR, AHMED, RECH, NUM, SOLDE = (n[x] for x in ("Je veux faire un virement", "Envoyer 500 DH à Ahmed", "Je veux recharger mon téléphone",
                                                     "Recharge mon numéro", "Quel est mon solde ? #1 ${x}=2"))
    assert f"Dérouler Un Message Du Chatbot    {VIR}    Je veux faire un virement" in suite and "    Je Suis Connecté\n" in suite
    assert "\\${x}\\=2" in suite and "lib_robot.py" in suite and "Xray" not in suite          # message neutralisé pour Robot
    assert "duree_s=${{ $fin - $debut }}" in suite
    p = campagne.params_run(e["id"], "TEL-1")
    assert p["xray_mode"] == "aucun" and p["cartographie"] is False and p["variables"]["OTP_MODE"] == "arret" and p["variables"]["UDID"] == "TEL-1"
    # le run : la bibliothèque Robot relève les réponses (ici la même hiérarchie fictive pour chaque cas, sauf le dernier)
    lib = ChatbotLib(str(projet / e["dossier"]), str(projet / e["dossier"] / "config.json"))
    for cas in (VIR, AHMED, RECH, NUM):
        lib.ecrire_le_resultat_du_cas(cas, "…", lire_reponse(XML, CFG), f"captures/{cas}.png", duree_s=4)
    lib.ecrire_le_resultat_du_cas(SOLDE, "…", capture=f"captures/{SOLDE}.png", erreur="Element not visible")
    lib.terminer_la_campagne()
    assert campagne.etat(e["id"])["phase"] == "exécutée"
    q = campagne.qualifier(e["id"])
    statuts = {l["cas"]: l["statut"] for l in q["qualification"]["lignes"]}
    assert statuts == {VIR: "PASS",             # widget attendu et « contient » satisfaits
                       AHMED: "FAIL",           # autre widget que celui attendu
                       RECH: "NEEDS_REVIEW",    # aucun attendu défini
                       NUM: "NEEDS_REVIEW",     # critère en langage naturel, pas de juge
                       SOLDE: "BLOCKED"}        # le chatbot n'a pas répondu
    assert q["qualification"]["compte"] == {"PASS": 1, "FAIL": 1, "BLOCKED": 1, "NEEDS_REVIEW": 2} and q["phase"] == "qualifiée"
    assert "widget attendu « autreWidget »" in next(l for l in q["qualification"]["lignes"] if l["cas"] == AHMED)["raisons"][0]
    assert f"{VIR};Virement;Je veux faire un virement;PASS;" in campagne.exporter_csv(e["id"])
    assert campagne.lister()[0]["compte"]["FAIL"] == 1

    # Promptfoo présent, avec un modèle juge : le critère en langage naturel est évalué par lui
    monkeypatch.setattr(promptfoo, "commande", lambda: ["promptfoo"])
    monkeypatch.setattr(promptfoo, "etat", lambda cfg=None: {"installe": True, "version": "x", "fournisseur": "echo", "variable_cle": "", "cle_presente": True,
                                                              "pret_juge": True, "installer": ""})

    def faux_promptfoo(ligne, cwd="", **k):
        assert ligne[1:3] == ["eval", "-c"] and k["env"]["PROMPTFOO_DISABLE_TELEMETRY"] == "1"
        conf = yaml.safe_load((Path(cwd) / "promptfooconfig.yaml").read_text("utf-8"))
        assert sorted(t["description"] for t in conf["tests"]) == sorted([VIR, NUM]) and conf["providers"][0]["id"] == "file://fournisseur_rejeu.py"
        res = [{"vars": t["vars"], "success": True, "gradingResult": {"pass": True, "componentResults": [
            {"assertion": a, "pass": a["type"] != "llm-rubric" or t["description"] != NUM, "reason": "le bot ne propose aucun opérateur"} for a in t["assert"]]}}
               for t in conf["tests"]]
        (Path(cwd) / "promptfoo_resultats.json").write_text(json.dumps({"results": {"results": res}}), "utf-8")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    chatbot.enregistrer_configuration({"pertinence_sans_attendu": False})  # ici : seuls les attendus écrits par le QA
    q = campagne.qualifier(e["id"], faux_promptfoo)
    l4 = next(l for l in q["qualification"]["lignes"] if l["cas"] == NUM)
    assert l4["statut"] == "FAIL" and "aucun opérateur" in l4["raisons"][0] and q["qualification"]["promptfoo"]["evalues"] == 2


def test_variantes_proposees_par_promptfoo_puis_validees_par_le_qa(chatbot, projet, monkeypatch):
    from atelier.chatbot import promptfoo

    base = chatbot.ajouter("Recharge", "Je veux recharger mon téléphone", expected_widget="favoris")
    monkeypatch.setattr(promptfoo, "commande", lambda: None)
    with pytest.raises(RuntimeError, match="n'est pas installé"):
        promptfoo.variantes(projet / "chatbot" / "variantes", [base], chatbot.configuration())

    def faux(ligne, cwd="", **k):
        assert ligne[1:3] == ["generate", "dataset"]
        (Path(cwd) / "variantes_sortie.yaml").write_text(
            "tests:\n- vars: {user_input: Je veux recharger mon téléphone}\n- vars: {user_input: Mets du crédit sur mon mobile}\n", "utf-8")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    v = promptfoo.variantes(projet / "chatbot" / "variantes", [base], chatbot.configuration(), lanceur=faux)
    assert [x["user_input"] for x in v] == ["Mets du crédit sur mon mobile"] and v[0]["expected_widget"] == "favoris"   # l'existant n'est pas reproposé
    n = chatbot.ajouter(source="IA", **v[0])
    assert n["status"] == "à valider" and n["source"] == "IA"
    assert promptfoo.assertions("contient: solde\nregex: \\d+ DH\nLe bot reste poli", False) == (
        [{"type": "icontains", "value": "solde"}, {"type": "regex", "value": "\\d+ DH"}], True)


def test_routes_du_module_chatbot(chatbot, projet, monkeypatch):
    """Les routes sont minces : référentiel, campagne préparée, mise en file du run (sans Xray), export CSV."""
    from fastapi.testclient import TestClient
    from web_app_loader import charger_app_web, module_web

    from atelier.chatbot import promptfoo

    monkeypatch.setattr(promptfoo, "commande", lambda: None)
    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    c.get("/qaflow")
    assert c.post("/api/chatbot/inputs", json={"intent": "Virement", "user_input": "Je veux faire un virement"}).status_code == 200
    e = c.get("/api/chatbot/etat").json()
    assert e["intentions"][0]["intent"] == "Virement" and e["manques"] == [] and e["promptfoo"]["installe"] is False
    camp = c.post("/api/chatbot/campagnes", json={"intents": ["Virement"]}).json()
    assert camp["phase"] == "préparée" and camp["cas"] == 1
    vus = []
    monkeypatch.setattr(module_web(), "_mettre_en_file", lambda params, *a, **k: vus.append(params) or {"ok": True, "run_id": "RUN-CB"})
    r = c.post(f"/api/chatbot/campagnes/{camp['id']}/lancer", json={"udid": "TEL-1"}).json()
    assert r["run_id"] == "RUN-CB" and vus[0]["xray_mode"] == "aucun" and vus[0]["target"].endswith("suite.robot")
    assert c.get(f"/api/chatbot/campagnes/{camp['id']}").json()["run"] == "RUN-CB"
    assert c.post("/api/chatbot/variantes", json={"intents": ["Virement"]}).status_code >= 400          # Promptfoo absent : dit, pas ignoré
    assert c.get(f"/api/chatbot/campagnes/{camp['id']}/capture/CB-001").status_code == 404
    assert c.get(f"/api/chatbot/campagnes/{camp['id']}/capture/..%2Fx").status_code in (400, 404)
    assert c.get(f"/api/chatbot/campagnes/{camp['id']}/export.csv").text.splitlines()[0].startswith("﻿cas;intention;input;statut")


def test_une_ancienne_reponse_n_est_pas_prise_pour_la_nouvelle(monkeypatch):
    """La bulle du message a défilé hors de l'écran : la réponse n'est acceptée que si le fil a changé depuis l'envoi ;
    restée identique jusqu'au délai, elle est rendue « incertaine » (à relire), jamais donnée pour sûre."""
    from atelier.chatbot.lib_robot import ChatbotLib, lire_reponse

    sans_bulle = XML.replace('text="Je veux faire un virement"', 'text=""')          # bulle de l'utilisateur hors écran
    assert lire_reponse(XML, CFG, "Je veux faire un virement")["ancre"] is True and lire_reponse(sans_bulle, CFG, "Autre message")["ancre"] is False
    ecrans = [sans_bulle]
    lib = ChatbotLib()
    lib.cfg = {**CFG, "attente_s": 0.2}
    monkeypatch.setattr(lib, "_appium", lambda: type("A", (), {"get_source": staticmethod(lambda: ecrans[0])})())
    monkeypatch.setattr("time.sleep", lambda s: None)
    lib.noter_l_etat_du_chatbot()
    r = lib.attendre_la_reponse_du_chatbot("Autre message")
    assert r["trouve"] and r["incertain"] is True                                      # même contenu qu'avant l'envoi
    lib.noter_l_etat_du_chatbot()
    ecrans[0] = sans_bulle.replace("Vers quel bénéficiaire ?", "Quelle recharge souhaitez-vous ?")
    lib.cfg["attente_s"] = 5
    r = lib.attendre_la_reponse_du_chatbot("Autre message")
    assert r["incertain"] is False and r["textes"][0].startswith("Quelle recharge")    # le fil a changé : nouvelle réponse


def test_formulations_proposees_par_l_agent_et_attendus_tires_de_l_observe(chatbot, projet):
    from atelier.chatbot import campagne, propositions

    v = chatbot.ajouter("Virement", "Je veux faire un virement")
    v2 = chatbot.ajouter("Virement", "Envoyer de l'argent")
    s = chatbot.ajouter("Solde", "Quel est mon solde ?", expected_widget="resume")
    # la demande part à l'agent de l'atelier (dépôt simulé) : intentions, axes manquants, fichier à écrire
    vu = {}
    d = propositions.demander(["Virement"], deposer=lambda titre, texte, ecran="": vu.update(titre=titre, texte=texte) or {"id": "DC-abc"})
    assert d["intentions"] == ["Virement"] and "Je veux faire un virement" in vu["texte"] and d["fichier"] in vu["texte"]
    # l'agent écrit son fichier : import « à valider », sans doublon, axe inconnu ignoré, fichier illisible signalé
    (propositions.dossier() / d["fichier"]).write_text(json.dumps([
        {"intent": "Virement", "user_input": "viremnt 200dh", "language": "fr", "axe": "fautes"},
        {"intent": "Virement", "user_input": "Je veux faire un virement", "axe": "registre"},
        {"intent": "Virement", "user_input": "Transfer money", "language": "en", "axe": "inventé"}, "pas un objet"]), "utf-8")
    (propositions.dossier() / "casse.json").write_text("{", "utf-8")
    r = propositions.importer()
    assert r["ajoutees"] == 2 and r["ignorees"] == 2 and len(r["erreurs"]) == 1
    nouvelles = {x["user_input"]: x for x in chatbot.lister("Virement") if x["source"] == "IA"}
    assert nouvelles["viremnt 200dh"]["status"] == "à valider" and nouvelles["viremnt 200dh"]["axe"] == "fautes" and nouvelles["Transfer money"]["axe"] == ""
    assert propositions.importer()["ajoutees"] == 0                                             # fichier déjà importé
    assert "fautes" not in next(c for c in propositions.couverture() if c["intent"] == "Virement")["manquants"]
    # attendus : l'observé d'une campagne est proposé, jamais écrit sans décision, jamais sur un input qui a déjà un attendu
    c = campagne.creer(ids=[v["id"], v2["id"], s["id"]])
    observe = {v["id"]: ("choixBeneficiaire", "Vers quel bénéficiaire envoyer ?"), v2["id"]: ("choixBeneficiaire", "Choisissez un bénéficiaire."),
               s["id"]: ("autre", "Voici vos comptes.")}
    cas = json.loads((campagne.dossier(c["id"]) / "cas.json").read_text("utf-8"))
    (campagne.dossier(c["id"]) / "resultats.jsonl").write_text("\n".join(json.dumps(
        {"cas": k["cas"], "trouve": True, "widget": observe[k["input"]][0], "widgets": [observe[k["input"]][0]], "textes": [observe[k["input"]][1]],
         "incertain": False, "erreur": ""}) for k in cas), "utf-8")
    p = propositions.attendus_proposes(c["id"])
    assert {l["input"] for l in p["lignes"]} == {v["id"], v2["id"]}                             # Solde a déjà son attendu
    assert all(l["widget"] == "choixBeneficiaire" and l["accord"] and l["contient"] == "bénéficiaire" for l in p["lignes"])
    assert chatbot.lister("Virement")[0]["expected_widget"] == ""
    assert propositions.adopter_attendus(c["id"], [v["id"]]) == {"adoptes": 1}
    adopte = next(x for x in chatbot.lister("Virement") if x["id"] == v["id"])
    assert adopte["expected_widget"] == "choixBeneficiaire" and adopte["expected_result"] == "contient: bénéficiaire"
    assert next(x for x in chatbot.lister("Virement") if x["id"] == v2["id"])["expected_widget"] == ""
    assert propositions.adopter_attendus(c["id"], [v["id"]]) == {"adoptes": 0}


def test_criteres_en_langage_naturel_juges_par_l_agent_de_l_atelier(chatbot, projet, monkeypatch):
    from atelier.chatbot import campagne, jugement
    from atelier.integrations import boite_cursor

    a = chatbot.ajouter("Recharge", "Je veux recharger", expected_result="le bot propose de choisir un opérateur")
    c = campagne.creer(ids=[a["id"]])
    d = campagne.dossier(c["id"])
    (d / "resultats.jsonl").write_text(json.dumps({"cas": "CB-001", "trouve": True, "widget": "", "widgets": [], "erreur": "",
                                                   "textes": ["Quel opérateur souhaitez-vous ?"], "incertain": False}), "utf-8")
    (d / "fin.json").write_text("{}", "utf-8")
    # personne pour juger : à relire, avec la raison
    q = campagne.qualifier(c["id"])["qualification"]
    assert q["juge"] == "" and q["lignes"][0]["statut"] == "NEEDS_REVIEW" and "aucun juge" in q["lignes"][0]["raisons"][0]
    # l'agent est branché : UNE demande déposée (pas une par qualification), le cas attend son jugement
    demandes = []
    monkeypatch.setattr(jugement, "agent_pret", lambda: True)
    monkeypatch.setattr(boite_cursor, "deposer", lambda titre, texte, ecran="": demandes.append(texte) or {"id": "DC-juge"})
    q = campagne.qualifier(c["id"])["qualification"]
    assert q["juge"] == "agent" and q["lignes"][0]["statut"] == "NEEDS_REVIEW" and "DC-juge" in q["lignes"][0]["raisons"][0]
    campagne.qualifier(c["id"])
    assert len(demandes) == 1 and "Quel opérateur souhaitez-vous ?" in demandes[0] and "jugements.json" in demandes[0]
    # l'agent rend son fichier : le cas est jugé (une ligne mal formée est ignorée)
    (d / "jugements.json").write_text(json.dumps([{"cas": "CB-001", "critere": "le bot propose de choisir un opérateur", "succes": True, "raison": "ok"},
                                                   {"cas": "CB-001", "critere": "x", "succes": "oui"}]), "utf-8")
    l = campagne.qualifier(c["id"])["qualification"]["lignes"][0]
    assert l["statut"] == "PASS" and l["controles"][-1]["par"] == "agent"
    (d / "jugements.json").write_text(json.dumps([{"cas": "CB-001", "critere": "le bot propose de choisir un opérateur", "succes": False, "raison": "aucun opérateur"}]), "utf-8")
    l = campagne.qualifier(c["id"])["qualification"]["lignes"][0]
    assert l["statut"] == "FAIL" and "aucun opérateur" in l["raisons"][0]
    # réglage « promptfoo » sans modèle juge : l'agent n'est pas sollicité
    chatbot.enregistrer_configuration({"juge": "promptfoo"})
    assert jugement.juge_effectif() == ""


def test_jugement_lu_dans_la_reponse_de_l_agent_quand_il_ne_peut_pas_ecrire(chatbot, projet, monkeypatch):
    from atelier.chatbot import campagne, jugement
    from atelier.integrations import boite_cursor

    a = chatbot.ajouter("Solde", "Quel est mon solde ?", expected_result="le bot montre les comptes")
    c = campagne.creer(ids=[a["id"]])
    d = campagne.dossier(c["id"])
    (d / "resultats.jsonl").write_text(json.dumps({"cas": "CB-001", "trouve": True, "widget": "resume", "widgets": ["resume"], "erreur": "",
                                                   "textes": [], "incertain": False}), "utf-8")
    (d / "fin.json").write_text("{}", "utf-8")
    boite, n = {}, [0]

    def deposer(titre, texte, ecran=""):
        n[0] += 1
        boite[f"DC-{n[0]}"] = {"id": f"DC-{n[0]}", "statut": "en attente"}
        return boite[f"DC-{n[0]}"]
    monkeypatch.setattr(jugement, "agent_pret", lambda: True)
    monkeypatch.setattr(boite_cursor, "deposer", deposer)
    monkeypatch.setattr(jugement, "_demande", lambda did: boite.get(did, {}))
    campagne.qualifier(c["id"])
    boite["DC-1"].update(statut="terminée", resultat="Jugé, mais je n'ai pas pu écrire le fichier.")   # réponse sans jugement lisible
    assert not jugement.recueillir(d)
    campagne.qualifier(c["id"])                                                                       # redemandé une fois…
    boite["DC-2"].update(statut="terminée", resultat="Encore rien.")
    l = campagne.qualifier(c["id"])["qualification"]["lignes"][0]
    assert n[0] == 2 and l["statut"] == "NEEDS_REVIEW" and "sans jugement lisible" in l["raisons"][0]  # …pas en boucle
    boite["DC-2"]["resultat"] = 'Voici.\n```json\n[{"cas": "CB-001", "critere": "le bot montre les comptes", "succes": true, "raison": "widget resume"}]\n```'
    assert jugement.nouveau(d) and (d / "jugements.json").exists()                                    # lu dans la réponse, écrit par l'atelier
    assert campagne.qualifier(c["id"])["qualification"]["lignes"][0]["statut"] == "PASS"


def test_reponse_sans_attendu_jugee_sur_sa_pertinence_et_attendu_defini_apres_le_run(chatbot, projet, monkeypatch):
    from atelier.chatbot import campagne, jugement
    from atelier.integrations import boite_cursor

    a = chatbot.ajouter("Solde", "Quel est mon solde ?")                      # aucun attendu : ni widget, ni résultat
    b = chatbot.ajouter("Agence", "Où est mon agence ?")
    c = campagne.creer(ids=[a["id"], b["id"]])
    d = campagne.dossier(c["id"])
    rel = lambda cas, texte: json.dumps({"cas": cas, "trouve": True, "widget": "", "widgets": [], "erreur": "", "textes": [texte], "incertain": False})  # noqa: E731
    (d / "resultats.jsonl").write_text(rel("CB-001", "Votre solde est affiché ci-dessous.") + "\n" + rel("CB-002", "Voici nos agences."), "utf-8")
    (d / "fin.json").write_text("{}", "utf-8")
    # personne pour juger : rien n'est inventé, la réponse reste à relire
    assert "Aucun attendu" in campagne.qualifier(c["id"])["qualification"]["lignes"][0]["raisons"][0]
    # un juge est là : la réponse est jugée sur sa pertinence, sans attendu écrit par le QA
    demandes = []
    monkeypatch.setattr(jugement, "agent_pret", lambda: True)
    monkeypatch.setattr(boite_cursor, "deposer", lambda titre, texte, ecran="": demandes.append(texte) or {"id": "DC-p"})
    l = campagne.qualifier(c["id"])["qualification"]["lignes"]
    assert l[0]["statut"] == "NEEDS_REVIEW" and "DC-p" in l[0]["raisons"][0] and jugement.PERTINENCE in demandes[0]
    (d / "jugements.json").write_text(json.dumps([{"cas": "CB-001", "critere": jugement.PERTINENCE, "succes": True, "raison": "ok"},
                                                   {"cas": "CB-002", "critere": jugement.PERTINENCE, "succes": False, "raison": "hors sujet"}]), "utf-8")
    l = campagne.qualifier(c["id"])["qualification"]["lignes"]
    assert [x["statut"] for x in l] == ["PASS", "FAIL"] and l[0]["sans_attendu"] and "hors sujet" in l[1]["raisons"][0]
    # un attendu défini APRÈS le run sert à la qualification suivante, sans rejouer le message
    chatbot.modifier(a["id"], expected_result="contient: agences")   # CB-002 : les cas sont rangés par intention
    l = campagne.qualifier(c["id"])["qualification"]["lignes"]
    assert l[1]["statut"] == "PASS" and l[1]["controles"][0]["type"] == "icontains" and "sans_attendu" not in l[1]
    # réglage coupé : une formulation sans attendu redevient « à relire »
    chatbot.enregistrer_configuration({"pertinence_sans_attendu": False})
    assert "Aucun attendu" in campagne.qualifier(c["id"])["qualification"]["lignes"][0]["raisons"][0]


def test_jugement_repris_d_une_reponse_tronquee_de_l_agent():
    from atelier.chatbot import jugement

    tronquee = 'cas": "CB-001", "critere": "c", "succes": true, "raison": "début perdu"},\n {"cas": "CB-002", "critere": "c", "succes": false, "raison": "hors sujet"}\n]\n```'
    assert [x["cas"] for x in jugement._liste_json(tronquee)] == ["CB-002"]          # l'objet entier est repris, le cas coupé sera redemandé
    assert jugement._liste_json("Jugé, sans bloc.") is None


def test_version_de_promptfoo_demandee_une_seule_fois(tmp_path, monkeypatch):
    from atelier.chatbot import promptfoo

    exe = tmp_path / "promptfoo.cmd"
    exe.write_text("", "utf-8")
    appels = []
    monkeypatch.setattr(promptfoo, "commande", lambda: [str(exe)])
    monkeypatch.setattr(promptfoo.subprocess, "run", lambda ligne, **k: appels.append(ligne) or SimpleNamespace(stdout="0.126.0\n"))
    monkeypatch.setattr(promptfoo, "_VERSIONS", {})
    assert [promptfoo.etat()["version"] for _ in range(3)] == ["0.126.0"] * 3 and len(appels) == 1   # l'écran ne relance pas la commande


def test_intention_renommee_et_widget_par_defaut_herite_par_ses_formulations(chatbot):
    from atelier.chatbot import campagne

    a = chatbot.ajouter("Recharge", "Je veux recharger", expected_widget="favoris")           # widget propre : le choix du QA prime
    b = chatbot.ajouter("Recharge", "Recharge mon numéro")
    c = chatbot.ajouter("Recharge", "Recharge par carte", expected_widget="aucun")            # explicitement : pas de widget
    chatbot.ajouter("Solde", "Mon solde ?")
    chatbot.enregistrer_configuration({"xray": {"tests": {"Recharge": "DEMO-1"}}})
    r = chatbot.modifier_intention("Recharge", nom="Recharge mobile", expected_widget="choixRecharge", expected_result="contient: recharge")
    lus = {i["id"]: i for i in chatbot.lister()}
    assert r == {"intent": "Recharge mobile", "attendus_poses": 3, "widget": "choixRecharge"} and lus[b["id"]]["intent"] == "Recharge mobile"
    assert [lus[x["id"]]["widget_effectif"] for x in (a, b, c)] == ["favoris", "choixRecharge", ""]                  # propre, hérité, aucun
    assert lus[b["id"]]["expected_widget"] == "" and chatbot.configuration()["widgets_intentions"] == {"Recharge mobile": "choixRecharge"}
    assert chatbot.configuration()["xray"]["tests"] == {"Recharge mobile": "DEMO-1"}                                  # le test Xray suit le renommage
    d = chatbot.ajouter("Recharge mobile", "Nouvelle formulation")                                                    # une formulation ajoutée ensuite hérite aussi
    cas = {x["input"]: x["expected_widget"] for x in campagne._lire(campagne.creer(intents=["Recharge mobile"])["id"], "cas.json", [])}
    assert cas == {a["id"]: "favoris", b["id"]: "choixRecharge", c["id"]: "", d["id"]: "choixRecharge"}               # la campagne contrôle le widget effectif
    assert set(chatbot.widgets_connus()) == {"favoris", "choixRecharge"}
    chatbot.modifier_intention("Recharge mobile", expected_widget="favoris")                  # la formulation qui répétait ce widget revient à l'héritage
    assert {i["id"]: i["expected_widget"] for i in chatbot.lister("Recharge mobile")}[a["id"]] == ""
    chatbot.modifier_intention("Recharge mobile", nom="Recharge tel")                         # renommer sans toucher au widget
    assert chatbot.configuration()["widgets_intentions"] == {"Recharge tel": "favoris"}
    chatbot.modifier_intention("Recharge tel", expected_widget="")                            # l'intention n'a plus de widget par défaut
    assert chatbot.configuration()["widgets_intentions"] == {} and chatbot.lister("Recharge tel")[1]["widget_effectif"] == ""
    chatbot.modifier_intention("Recharge tel", expected_widget="favoris")
    chatbot.supprimer([i["id"] for i in chatbot.lister("Recharge tel")])                      # intention supprimée : son widget par défaut aussi
    assert chatbot.configuration()["widgets_intentions"] == {}
    chatbot.ajouter("Recharge tel", "Je veux recharger")
    with pytest.raises(ValueError, match="existe déjà"):
        chatbot.modifier_intention("Recharge tel", nom="solde")
    with pytest.raises(KeyError):
        chatbot.modifier_intention("Inconnue", nom="x")

def test_propositions_pour_une_intention_couverte_et_quasi_doublons_ecartes(chatbot):
    from atelier.chatbot import propositions

    for axe in propositions.AXES:                                           # tous les axes de l'intention sont couverts
        chatbot.ajouter("Solde", f"Solde {axe}", source="IA", axe=axe)
    chatbot.ajouter("Solde", "Quel est mon solde ?")
    vu = {}
    d = propositions.demander(["Solde"], deposer=lambda titre, texte, ecran="": vu.update(texte=texte) or {"id": "DC-1"})
    assert d["intentions"] == ["Solde"] and "tous les axes couverts : 4 formulations nouvelles" in vu["texte"] and "Quel est mon solde ?" in vu["texte"]
    with pytest.raises(ValueError, match="inconnue"):
        propositions.demander(["Autre"], deposer=lambda *a, **k: {"id": "x"})
    (propositions.dossier() / d["fichier"]).write_text(json.dumps([
        {"intent": "Solde", "user_input": "quel est mon solde", "axe": "registre"},          # même phrase, sans ponctuation ni majuscule
        {"intent": "Solde", "user_input": "Combien il me reste ?", "axe": "registre"},
        {"intent": "solde", "user_input": "combien il me reste", "axe": "fautes"}]), "utf-8")  # doublon dans le même fichier
    assert propositions.importer() == {"ajoutees": 1, "ignorees": 2, "erreurs": []}


def test_propositions_lues_dans_la_reponse_de_l_agent_quand_il_ne_peut_pas_ecrire(chatbot, monkeypatch):
    from atelier.chatbot import jugement, propositions

    for k in range(8):
        chatbot.ajouter(f"Intention {k}", f"Demande {k}")
    n = [0]

    def deposer(titre, texte, ecran=""):
        n[0] += 1
        assert "bloc ```json" in texte and "ne demande aucune autorisation" in texte
        return {"id": f"DC-{n[0]}"}

    d = propositions.demander(deposer=deposer)
    assert len(d["demandes"]) == 2 and len(d["intentions"]) == 8                      # par lots : la réponse doit tenir dans la boîte
    boite = {"DC-1": {"statut": "prise"}, "DC-2": {"statut": "terminée", "resultat": "Je n'ai pas pu écrire le fichier."}}
    monkeypatch.setattr(jugement, "_demande", lambda did: boite.get(did, {}))
    r = propositions.importer()
    assert r["en_cours"] == ["DC-1"] and r["sans_suite"] == ["DC-2"] and r["ajoutees"] == 0
    bloc = json.dumps([{"intent": "Intention 0", "user_input": "Autre demande", "axe": "registre"}])
    boite["DC-1"] = {"statut": "terminée", "resultat": "Voici :" + chr(10) + "```json" + chr(10) + bloc + chr(10) + "```"}
    r = propositions.importer()
    assert r["ajoutees"] == 1 and "en_cours" not in r and [i["status"] for i in chatbot.lister("Intention 0")] == ["validé", "à valider"]
    assert propositions.importer()["ajoutees"] == 0                                    # repris une seule fois


def test_supervision_donne_de_quoi_relire_un_echec_et_la_regle_acceptee_requalifie(chatbot):
    from atelier.chatbot import campagne

    a = chatbot.ajouter("Recharge", "Recharge mon numéro", expected_widget="choixOperateur")
    c = campagne.creer(ids=[a["id"]])
    d = campagne.dossier(c["id"])
    (d / "resultats.jsonl").write_text(json.dumps({"cas": "CB-001", "trouve": True, "widget": "favoris", "widgets": ["favoris"], "erreur": "",
                                                   "textes": ["Que souhaitez-vous payer ?"], "incertain": False, "capture": "captures/CB-001.png"}), "utf-8")
    (d / "fin.json").write_text("{}", "utf-8")
    campagne.qualifier(c["id"])
    x = campagne.suivi(c["id"])["cas"][0]
    assert x["statut"] == "FAIL" and x["capture"] is True and x["reponse"] == "Que souhaitez-vous payer ?" and x["expected_widget"] == "choixOperateur"
    chatbot.modifier(a["id"], expected_widget=x["widget"])                  # « accepter ce comportement » : la règle devient l'observé
    campagne.qualifier(c["id"])
    assert campagne.suivi(c["id"])["cas"][0]["statut"] == "PASS"


def test_run_chatbot_nomme_par_sa_campagne_dans_les_executions(chatbot, projet):
    from atelier.chatbot import campagne
    from atelier.execution import historique

    a = chatbot.ajouter("Solde", "Mon solde ?")
    c = campagne.creer(ids=[a["id"]], nom="Recette du soir")
    cible = campagne.params_run(c["id"])["target"]
    assert historique.libelle({"target": cible}) == "Chatbot · Recette du soir" and historique.campagne_chatbot(cible)["id"] == c["id"]
    assert historique.libelle({"target": "chatbot/campagnes/CBC-20260101-000000/suite.robot"}) == "Chatbot · CBC-20260101-000000"   # campagne supprimée
    assert historique.libelle({"target": "tests/virement/virement.robot"}) == "Virement" and historique.campagne_chatbot(["tests"]) is None


def test_suite_generee_d_une_campagne_hors_des_tests_automatises(chatbot, projet):
    from atelier.chatbot import campagne
    from atelier.execution import depot_robot

    a = chatbot.ajouter("Solde", "Mon solde ?")
    c = campagne.creer(ids=[a["id"]])
    assert (campagne.dossier(c["id"]) / "suite.robot").exists()
    inv = depot_robot.lire_depot()
    assert "chatbot/campagnes" not in json.dumps(inv, default=str).replace("\\\\", "/")     # ni test, ni suite, ni fichier connu de l'inventaire
