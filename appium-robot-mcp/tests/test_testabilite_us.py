"""Testabilité des US : détection (lecture seule), analyse par règles, questions relues puis commentées, réponses,
cas proposés / validés, publication Xray + lien de couverture ; IA interchangeable (Cursor, LLM interne)."""
import json

import pytest


class FauxJira:
    enabled = True

    def __init__(self):
        self.commentaires_postes, self.liens = [], []
        self.reponses = []
        self.us = [
            {"key": "SQ1-10", "fields": {"summary": "Création d'une carte multi-usage", "status": {"name": "Ready"}, "issuetype": {"name": "Story"},
                                         "updated": "2026-11-14T10:00:00.000+0000",
                                         "description": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text":
                                             "En tant que conseiller je crée une carte rapidement pour le client, etc."}]}]}}},
            {"key": "SQ1-11", "fields": {"summary": "Consultation du plafond", "status": {"name": "Ready"}, "issuetype": {"name": "Story"},
                                         "updated": "2026-11-14T10:00:00.000+0000", "description": None,
                                         "issuelinks": [{"type": {"name": "Test"}, "inwardIssue": {"key": "TAM-900", "fields": {"issuetype": {"name": "Test"}}}}]}},
        ]

    def rechercher(self, jql, champs, limite):
        self.jql = jql
        return self.us

    def commenter(self, key, texte):
        self.commentaires_postes.append((key, texte))
        return {"id": "500", "auteur_id": "qa", "date": "2026-11-14T11:00:00.000+0000"}

    def commentaires(self, key):
        return [{"id": "500", "auteur": "QA", "auteur_id": "qa", "date": "2026-11-14T11:00:00.000+0000", "texte": "[Atelier QA] Questions de testabilité ..."},
                {"id": "400", "auteur": "PO", "auteur_id": "po", "date": "2026-11-13T09:00:00.000+0000", "texte": "ancien commentaire"}] + self.reponses

    def link(self, a, b, type_name="Relates"):
        self.liens.append((a, b, type_name))


class FauxXray:
    def __init__(self):
        self.manuels, self.cucumber = [], []

    def creer_test_manuel(self, projet, resume, etapes):
        self.manuels.append((projet, resume, etapes))
        return {"cle": f"{projet}-{1000 + len(self.manuels) + len(self.cucumber)}", "issueId": "1"}

    def creer_test_cucumber(self, projet, resume, gherkin):
        self.cucumber.append((projet, resume, gherkin))
        return {"cle": f"{projet}-{1000 + len(self.manuels) + len(self.cucumber)}", "issueId": "1"}


@pytest.fixture
def t(tmp_path, monkeypatch):
    from atelier.domain import projet
    from atelier.intelligence import testabilite_us

    monkeypatch.setattr(projet, "PROJECT_DIR", tmp_path)
    monkeypatch.setenv("IA_FOURNISSEUR", "aucun")
    testabilite_us.enregistrer_espace({"projet_jira": "sq1", "nom": "Squad Cartes", "statuts": ["Ready"], "projet_xray": "TAM", "portee": "statuts"})
    return testabilite_us


def test_cycle_complet(t):
    j, x = FauxJira(), FauxXray()
    with pytest.raises(ValueError):
        t.enregistrer_espace({"projet_jira": "sq 1"})
    r = t.detecter(jira=j)
    assert 'project = "SQ1"' in j.jql and 'status in ("Ready")' in j.jql
    assert r["nouvelles"] == 2 and r["deja_couvertes"] == 1
    st = {u["cle"]: u["statut"] for u in t.file()}
    assert st == {"SQ1-10": "Détectée", "SQ1-11": "Couverte (existant)"}
    # analyse par règles : constats explicables + brouillon de questions, rien n'est envoyé
    d = t.analyser("SQ1-10")
    codes = {c["code"] for c in d["constats"]}
    assert {"description_courte", "sans_criteres", "termes_vagues", "sans_cas_erreur"} <= codes and "sans_role" not in codes
    assert "rapidement" in next(c for c in d["constats"] if c["code"] == "termes_vagues")["message"]
    assert d["statut"] == "Analysée" and "critères d'acceptation" in d["questions"]["brouillon"] and not j.commentaires_postes
    # envoi explicite (après relecture) puis relevé des réponses postérieures, hors commentaires de l'atelier
    t.modifier_questions("SQ1-10", d["questions"]["brouillon"] + "\nQuel plafond par défaut ?")
    d = t.envoyer_questions("SQ1-10", jira=j)
    assert d["statut"] == "Questions envoyées" and j.commentaires_postes[0][1].startswith(t.MARQUEUR)
    assert t.relever_reponses(jira=j)["nouvelles"] == 0  # seul l'ancien commentaire existe
    j.reponses = [{"id": "501", "auteur": "PO", "auteur_id": "po", "date": "2026-11-14T12:00:00.000+0000",
                   "texte": "- Si le client a déjà 3 cartes, la création doit être refusée\n- Plafond par défaut 1000"}]
    assert t.relever_reponses(jira=j)["nouvelles"] == 1 and t.detail("SQ1-10")["statut"] == "Réponses reçues"
    # cas squelettes par règles, validation exigée (étapes complètes), publication + lien de couverture
    d = t.proposer_cas("SQ1-10")
    assert d["statut"] == "Cas proposés" and any("cas d'erreur" in c["titre"] for c in d["cas"]) and "Plafond par défaut" in d["cas"][0]["notes"]
    c = d["cas"][0]
    with pytest.raises(ValueError, match="non prêt"):
        t.decider_cas("SQ1-10", c["id"], "valider")
    t.modifier_cas("SQ1-10", c["id"], {"etapes": [{"action": "Créer une carte pour un client sans carte", "donnees": "client C1", "resultat": "Carte créée"}]})
    t.decider_cas("SQ1-10", c["id"], "valider")
    with pytest.raises(ValueError, match="motivé"):
        t.decider_cas("SQ1-10", d["cas"][1]["id"], "rejeter")
    r = t.publier_cas("SQ1-10", xray=x, jira=j)
    # BDD en priorité : Gherkin tiré des étapes (action → Quand, résultat → Alors)
    assert r["publies"] == ["TAM-1001"] and not x.manuels and x.cucumber[0][0] == "TAM"
    assert "When Créer une carte pour un client sans carte" in x.cucumber[0][2] and "Then Carte créée" in x.cucumber[0][2]
    assert j.liens == [("TAM-1001", "SQ1-10", "Test")] and r["statut"] == "Couverte"
    with pytest.raises(PermissionError):
        t.modifier_cas("SQ1-10", c["id"], {"titre": "x"})
    ind = t.indicateurs()
    assert ind["us"] == 2 and ind["couvertes"] == 2 and ind["taux_couverture"] == 100.0
    assert [e["op"] for e in t.journal("SQ1-10")][:2] == ["publication_xray", "cas_valider"]


def test_proposition_cursor_et_llm_interne(t, monkeypatch):
    from atelier.intelligence import fournisseur_ia

    t.detecter(jira=FauxJira())
    monkeypatch.setenv("IA_FOURNISSEUR", "cursor")
    assert t.analyser_ia("SQ1-10")["disponible"] is False  # l'atelier n'appelle rien : l'agent Cursor dépose
    a = t.a_traiter()
    assert a[0]["cle"] == "SQ1-10" and "conseiller" in a[0]["texte"]
    d = t.deposer_proposition("SQ1-10", [{"gravite": "haute", "message": "Nombre maximal de cartes non précisé", "question": "Combien de cartes au maximum ?"}],
                              [{"titre": "Refus au-delà du maximum", "etapes": [{"action": "Créer une 4e carte", "resultat": "Refus"}]}], "Cursor (MCP)")
    assert d["statut"] == "Cas proposés" and d["cas"][0]["statut"] == "Proposé" and "Combien de cartes" in d["questions"]["brouillon"]
    # LLM interne compatible OpenAI : texte masqué avant envoi, réponse JSON
    monkeypatch.setenv("IA_FOURNISSEUR", "interne")
    monkeypatch.setenv("IA_INTERNE_URL", "https://llm.interne.exemple/v1")
    monkeypatch.setenv("IA_INTERNE_MODELE", "modele-maison")
    envoyes = []

    def faux_http(m, url, data=None, headers=None, timeout=60, cafile=None):
        envoyes.append((url, json.loads(data)))
        return json.dumps({"choices": [{"message": {"content": '```json\n{"constats": [{"gravite": "moyenne", "message": "Délai non défini"}], "cas": []}\n``` fin'}}]})

    monkeypatch.setattr("atelier.integrations.http.http", faux_http)
    u = t._us()
    u["SQ1-10"]["description"] += " Contact : jean.dupont@exemple.fr"
    t._sauver_us(u)
    d = t.analyser_ia("SQ1-10")
    assert envoyes[0][0] == "https://llm.interne.exemple/v1/chat/completions" and envoyes[0][1]["model"] == "modele-maison"
    assert "jean.dupont" not in json.dumps(envoyes[0][1])  # masqué avant envoi
    assert any(c["message"] == "Délai non défini" and c["source"].startswith("IA interne") for c in d["constats"])
    assert fournisseur_ia.etat()["appel_direct"]


def test_non_testable_justifie(t):
    t.detecter(jira=FauxJira())
    with pytest.raises(ValueError):
        t.non_testable("SQ1-10", "non")
    assert t.non_testable("SQ1-10", "US purement technique, couverte par les tests unitaires")["statut"] == "Non testable"


class FauxJiraAgile(FauxJira):
    """Tableau Scrum avec un sprint actif (12) et un sprint futur (13) ; le backlog du sprint 12 évolue."""

    def __init__(self):
        super().__init__()
        self.backlog = {12: ["SQ1-10", "SQ1-11"], 13: ["SQ1-11"]}

    def tableaux(self, projet):
        return [{"id": 7, "nom": "Tableau SQ1", "type": "scrum"}]

    def sprints(self, tableau, etats="active,future,closed"):
        return [{"id": 13, "nom": "Sprint 13", "etat": "future", "debut": "", "fin": "", "objectif": "", "tableau": 7},
                {"id": 12, "nom": "Sprint 12", "etat": "active", "debut": "2026-11-10", "fin": "2026-11-24", "objectif": "Cartes", "tableau": 7}]

    def rechercher(self, jql, champs, limite):
        self.jql = jql
        num = int(jql.split("sprint = ")[1].split()[0])
        return [u for u in self.us if u["key"] in self.backlog[num]]


def test_sprint_backlog_fige_et_bilan(t):
    j = FauxJiraAgile()
    t.enregistrer_espace({"projet_jira": "SQ1", "projet_xray": "TAM"})  # portée par défaut : sprint actif
    r = t.detecter(jira=j)
    assert "sprint = 12" in j.jql and "status" not in j.jql and r["sprints"] == ["SQ1 · Sprint 12"] and r["us"] == 2
    assert {u["cle"] for u in t.file(sprint="12")} == {"SQ1-10", "SQ1-11"} and t.file(sprint="13") == []
    b = t.figer_sprint("SQ1", "12")
    assert b["fige"]["us"] == 2 and b["taux_couverture"] == 50.0 and b["non_couvertes"] == ["SQ1-10"]
    with pytest.raises(FileExistsError):
        t.figer_sprint("SQ1", "12")  # photo immuable
    # en cours de sprint, le PO retire SQ1-10 et ajoute SQ1-12
    j.us.append({"key": "SQ1-12", "fields": {"summary": "Opposition sur carte", "status": {"name": "To Do"}, "issuetype": {"name": "Story"},
                                             "updated": "2026-11-15T10:00:00.000+0000", "description": None}})
    j.backlog[12] = ["SQ1-11", "SQ1-12"]
    r = t.detecter(jira=j, sprint="12")
    assert r["retirees"] == 1 and "retirée du sprint Sprint 12" in t.detail("SQ1-10")["historique"][-1]["detail"]
    b = t.bilan_sprint("SQ1", "12")
    assert b["ajoutees"] == ["SQ1-12"] and b["retirees"] == ["SQ1-10"] and b["us"] == 2
    # portée « sprint actif + suivant » : préparation pendant le planning
    t.enregistrer_espace({"projet_jira": "SQ1", "projet_xray": "TAM", "portee": "sprint_et_suivant"})
    assert t.detecter(jira=j)["sprints"] == ["SQ1 · Sprint 12", "SQ1 · Sprint 13"]
    assert t.indicateurs("12")["us"] == 2



def test_recherche_projets_jira_pour_la_politique(t):
    class J(FauxJiraAgile):
        def projets(self, recherche="", limite=30):
            self.q = recherche
            return [{"cle": "SQ1", "nom": "Squad Cartes", "type": "software", "geree_par_equipe": False},
                    {"cle": "SQ2", "nom": "Squad Paiement", "type": "software", "geree_par_equipe": True}]

        def types_issue_projet(self, projet):
            return ["Epic", "Story", "Bug", "Task"]

        def statuts_projet(self, projet, issue_type=""):
            return ["To Do", "Ready", "In Progress", "Done"]

    j = J()
    l = t.chercher_projets_jira(" squad ", jira=j)
    assert j.q == "squad" and [p["suivi"] for p in l] == [True, False]  # SQ1 déjà suivi par la politique
    d = t.details_projet_jira("SQ1", jira=j)
    assert d["types"][1] == "Story" and d["sprint_actif"]["nom"] == "Sprint 12" and "Ready" in d["statuts"]



def test_lien_tested_by_vers_un_non_test_ne_couvre_pas(t):
    """Piège : « is tested by » vers une Task, une Test Execution ou un ticket sans type connu = pas de couverture."""
    liens = [{"type": {"name": "Test", "inward": "is tested by"}, "inwardIssue": {"key": "SQ1-5", "fields": {"issuetype": {"name": "Task"}}}},
             {"type": {"name": "Test"}, "inwardIssue": {"key": "TAM-50", "fields": {"issuetype": {"name": "Test Execution"}}}},
             {"type": {"name": "Test"}, "inwardIssue": {"key": "TAM-51"}},
             {"type": {"name": "Relates"}, "outwardIssue": {"key": "TAM-52", "fields": {"issuetype": {"name": "Test"}}}},
             {"type": {"name": "Blocks"}, "outwardIssue": {"key": "SQ1-6", "fields": {"issuetype": {"name": "Story"}}}}]
    tests, ignores = t.liens_de_test(liens)
    assert tests == ["TAM-52"]  # seul un ticket de type Test couvre, quel que soit le nom du lien
    assert {x["cle"] for x in ignores} == {"SQ1-5", "TAM-50", "TAM-51"}
    j = FauxJira()
    j.us[0]["fields"]["issuelinks"] = liens[:3]
    t.detecter(jira=j)
    d = t.detail("SQ1-10")
    assert d["statut"] == "Détectée" and d["tests_lies"] == [] and len(d["liens_ignores"]) == 3



def test_portees_prochain_sprint_et_backlog(t):
    j = FauxJiraAgile()
    t.enregistrer_espace({"projet_jira": "SQ1", "projet_xray": "TAM"})
    r = t.detecter(jira=j, portee="sprint_suivant")
    assert "sprint = 13" in j.jql and r["sprints"] == ["SQ1 · Sprint 13"]  # le prochain seul, sans le sprint actif
    assert {u["cle"] for u in t.file(sprint="13")} == {"SQ1-11"} and t.file(sprint="12") == []

    class SansProchain(FauxJiraAgile):
        def sprints(self, tableau, etats=""):
            return [s for s in super().sprints(tableau) if s["etat"] != "future"]

    r = t.detecter(jira=SansProchain(), portee="sprint_suivant")
    assert r["us"] == 0 and "aucun prochain sprint" in r["messages"][0]

    class Backlog(FauxJiraAgile):
        def rechercher(self, jql, champs, limite):
            self.jql = jql
            return self.us

    b = Backlog()
    t.detecter(jira=b, portee="backlog")
    assert "statusCategory != Done" in b.jql and "sprint" not in b.jql
    t.detecter(jira=b, portee="hors_sprint")
    assert "sprint is EMPTY" in b.jql


def test_deux_formats_bdd_et_etapes_manuelles(t):
    j = FauxJira()
    t.detecter(jira=j)
    d = t.proposer_cas("SQ1-10")
    c = d["cas"][0]
    # les deux formats sont vérifiés et visibles ; BDD en priorité (étapes manuelles en secours)
    assert c["format_publication"] == "Cucumber" and c["verification"]["manuel"] and c["verification"]["bdd"]
    # conversion Gherkin -> étapes, puis étapes -> Gherkin
    t.modifier_cas("SQ1-10", c["id"], {"gherkin": "Étant donné un client sans carte\nQuand le conseiller crée une carte\nAlors la carte est créée\nEt elle est inactive"})
    d = t.convertir_cas("SQ1-10", c["id"], "etapes")
    e = next(x for x in d["cas"] if x["id"] == c["id"])
    assert e["etapes"] == [{"action": "Prérequis : un client sans carte", "donnees": "", "resultat": ""},
                           {"action": "le conseiller crée une carte", "donnees": "", "resultat": "la carte est créée ; elle est inactive"}]
    assert e["verification"]["manuel"] == [] and e["verification"]["bdd"] == []
    d = t.convertir_cas("SQ1-10", c["id"], "gherkin")
    g = next(x for x in d["cas"] if x["id"] == c["id"])["gherkin"]
    assert g.splitlines() == ["Given un client sans carte", "When le conseiller crée une carte", "Then la carte est créée ; elle est inactive"]
    # espace Cucumber : la validation vérifie le Gherkin (et plus les étapes manuelles cachées)
    t.enregistrer_espace({"projet_jira": "sq1", "nom": "Squad Cartes", "statuts": ["Ready"], "projet_xray": "TAM", "portee": "statuts", "type_test": "Cucumber"})
    err = next(x for x in t.detail("SQ1-10")["cas"] if "cas d'erreur" in x["titre"])
    # Gherkin générique et étapes incomplètes : ni BDD ni secours manuel
    t.modifier_cas("SQ1-10", err["id"], {"gherkin": "Given ...\nWhen ...\nThen ...", "etapes": [{"action": "à compléter", "donnees": "", "resultat": "à préciser"}]})
    with pytest.raises(ValueError, match="générique"):
        t.decider_cas("SQ1-10", err["id"], "valider")
    t.modifier_cas("SQ1-10", err["id"], {"gherkin": "Given un client avec 3 cartes\nWhen le conseiller crée une carte\nThen la création est refusée",
                                         "etapes": [{"action": "à compléter", "donnees": "", "resultat": "à préciser"}]})
    t.decider_cas("SQ1-10", err["id"], "valider")  # étapes manuelles incomplètes : sans effet en Cucumber

    class XrayCucumber:
        def __init__(self):
            self.crees = []

        def creer_test_cucumber(self, projet, resume, gherkin):
            self.crees.append(gherkin)
            return {"cle": "TAM-2001", "issueId": "2"}

    x = XrayCucumber()
    r = t.publier_cas("SQ1-10", xray=x, jira=j)
    assert r["publies"] == ["TAM-2001"] and x.crees[0].startswith("Given un client avec 3 cartes")


def test_je_prends_je_ne_prends_pas_en_une_action(t):
    """« Je prends » : validation puis création dans Xray (BDD d'abord, étapes manuelles en secours) et lien à l'US,
    seulement pour les cas choisis ; un cas non prêt est refusé avec sa raison. « Je ne prends pas » : rejet motivé."""
    j, x = FauxJira(), FauxXray()
    t.detecter(jira=j)
    d = t.deposer_proposition("SQ1-10", [], [
        {"titre": "Création nominale", "gherkin": "Given un client sans carte\nWhen le conseiller crée une carte\nThen la carte est créée"},
        {"titre": "Refus au-delà de 3 cartes", "etapes": [{"action": "Créer une 4e carte", "donnees": "client C3", "resultat": "Création refusée"}]},
        {"titre": "Cas flou", "gherkin": "Given ...\nWhen ...\nThen ..."},
        {"titre": "Hors périmètre", "etapes": [{"action": "Imprimer la carte", "resultat": "Carte imprimée"}]}], "Cursor (MCP)")
    ids = {c["titre"]: c["id"] for c in d["cas"]}
    assert {c["titre"]: c["format_publication"] for c in d["cas"]}["Refus au-delà de 3 cartes"] == "Cucumber"
    r = t.prendre("SQ1-10", [ids["Création nominale"], ids["Refus au-delà de 3 cartes"], ids["Cas flou"]], xray=x, jira=j)
    assert len(r["publies"]) == 2 and len(x.cucumber) == 2 and not x.manuels
    assert [f["cas"] for f in r["refus"]] == [ids["Cas flou"]] and "non prêt" in r["refus"][0]["erreur"]
    st = {c["titre"]: c["statut"] for c in r["cas"]}
    assert st == {"Création nominale": "Publié", "Refus au-delà de 3 cartes": "Publié", "Cas flou": "Proposé", "Hors périmètre": "Proposé"}
    assert {(a, b) for a, b, _ in j.liens} == {(k, "SQ1-10") for k in r["publies"]}
    with pytest.raises(ValueError, match="motivé"):
        t.ne_pas_prendre("SQ1-10", [ids["Hors périmètre"]], " ")
    r = t.ne_pas_prendre("SQ1-10", [ids["Hors périmètre"], ids["Création nominale"]], "Hors du périmètre de la squad")
    st = {c["titre"]: c["statut"] for c in r["cas"]}
    assert st["Hors périmètre"] == "Rejeté" and st["Création nominale"] == "Publié" and len(r["refus"]) == 1  # déjà publié : refusé
    with pytest.raises(ValueError):
        t.prendre("SQ1-10", [], xray=x, jira=j)


def test_chercher_une_us_par_cle_ou_titre_et_la_suivre(projet):
    """Concevoir › User Stories : une US se trouve par sa clé ou son titre (Jira en lecture seule) et entre dans la file."""
    from atelier.intelligence import testabilite_us as t

    t.enregistrer_espace({"projet_jira": "SQ1", "nom": "Squad Cartes", "projet_xray": "TAM"})
    jira = FauxJira()
    assert "au moins deux" in t.chercher("a", jira)["message"]
    r = t.chercher('carte "multi"', jira)
    assert [x["cle"] for x in r["resultats"]] == ["SQ1-10", "SQ1-11"] and not r["resultats"][0]["suivie"]
    assert 'summary ~ "carte  multi "' in jira.jql and "project in (SQ1)" in jira.jql          # guillemets retirés de la requête
    assert "aucune squad" in t.chercher("AUTRE-5", jira)["message"]                              # clé d'un projet hors des squads : pas de lecture
    jira.us = jira.us[:1]
    u = t.suivre("sq1-10", jira)
    assert u["cle"] == "SQ1-10" and u["statut"] == "Détectée" and jira.jql == 'key = "SQ1-10"'
    assert [x["cle"] for x in t.file()] == ["SQ1-10"]
    r = t.chercher("SQ1-10", jira)
    assert r["resultats"][0]["suivie"] is True and len(r["resultats"]) == 1                      # déjà suivie : pas proposée deux fois
    with pytest.raises(ValueError, match="aucune squad"):
        t.suivre("AUTRE-5", jira)
    jira.us = []
    with pytest.raises(KeyError):
        t.suivre("SQ1-99", jira)


def test_ia_pas_rappelee_si_l_us_n_a_pas_change_et_us_relue_dans_jira(projet, monkeypatch):
    """L'IA n'est appelée que si elle a du nouveau à lire ; une US relue dans Jira et modifiée la rend de nouveau utile."""
    from atelier.intelligence import fournisseur_ia, jugement_ia, testabilite_us as t

    t.enregistrer_espace({"projet_jira": "SQ1", "nom": "Squad Cartes", "projet_xray": "TAM"})
    jira = FauxJira()
    jira.us = jira.us[:1]
    t.suivre("SQ1-10", jira)
    appels = []
    monkeypatch.setattr(fournisseur_ia, "fournisseur", lambda: "interne")
    monkeypatch.setattr(fournisseur_ia, "configure", lambda: True)
    monkeypatch.setattr(fournisseur_ia, "modele", lambda: "faux")
    monkeypatch.setattr(jugement_ia, "exiger_ia", lambda: None)
    import json

    reponse = json.dumps({"constats": [{"message": "Plafond non précisé"}],
                          "cas": [{"titre": "Créer une carte", "gherkin": "Given un client" + chr(10) + "When il crée une carte" + chr(10) + "Then la carte existe"}]})
    monkeypatch.setattr(fournisseur_ia, "completer", lambda systeme, demande, n=0: appels.append(demande) or reponse)
    u = t.analyser_ia("SQ1-10")
    assert len(appels) == 1 and u["ia_etat"]["a_jour"] and [c["titre"] for c in u["cas"]] == ["Créer une carte"]
    r = t.analyser_ia("SQ1-10")
    assert r["ia_inchangee"] is True and len(appels) == 1 and len(r["cas"]) == 1          # US inchangée : aucun appel, rien d'ajouté
    assert t.relire("SQ1-10", jira)["changee"] is False and len(appels) == 1
    jira.us[0]["fields"]["summary"] = "Création d'une carte multi-usage avec plafond"         # l'US change dans Jira
    jira.us[0]["fields"]["updated"] = "2026-11-20T10:00:00.000+0000"
    u = t.relire("SQ1-10", jira)
    assert u["changee"] is True and u["ia_etat"]["a_jour"] is False and u["alertes"]          # signalée « à revoir », l'IA redevient utile
    t.analyser_ia("SQ1-10")
    assert len(appels) == 2
    t.analyser_ia("SQ1-10", forcer=True)                                                      # décision explicite de l'utilisateur
    assert len(appels) == 3


def test_squelette_par_regles_marque_a_preciser_ce_qu_il_ne_sait_pas(projet):
    from atelier.intelligence import testabilite_us as t

    t.enregistrer_espace({"projet_jira": "SQ1", "nom": "Squad Cartes", "projet_xray": "TAM"})
    jira = FauxJira()
    jira.us = jira.us[:1]
    t.suivre("SQ1-10", jira)
    u = t.proposer_cas("SQ1-10")
    assert u["cas"] and all("le contexte de l'US est en place" not in c["gherkin"] for c in u["cas"])
    assert all(c["verification"]["bdd"] for c in u["cas"]) and any("à préciser" in c["gherkin"] for c in u["cas"])   # donc non validable tel quel
    with pytest.raises(ValueError):
        t.decider_cas("SQ1-10", u["cas"][0]["id"], "valider")


def test_couverture_des_us_d_un_sprint_par_les_tests(projet, monkeypatch):
    """Plans de test › Couverture des US : statut Jira, tests liés, dernier résultat connu, et ce qui reste à couvrir."""
    from atelier.intelligence import patrimoine_xray, testabilite_us as t

    t.enregistrer_espace({"projet_jira": "SQ1", "nom": "Squad Cartes", "projet_xray": "TAM"})
    d = {"SQ1-10": {"cle": "SQ1-10", "espace": "SQ1", "resume": "Créer une carte", "statut": "Couverte", "statut_jira": "En cours", "assigne": "Salma",
                    "tests_lies": ["TAM-1", "TAM-2"], "cas": [], "sprints": {"7": {"nom": "Sprint 7"}}},
         "SQ1-11": {"cle": "SQ1-11", "espace": "SQ1", "resume": "Plafond", "statut": "Cas proposés", "statut_jira": "Ouvert", "assigne": "",
                    "tests_lies": [], "cas": [{"statut": "Proposé"}], "sprints": {"7": {"nom": "Sprint 7"}}},
         "SQ1-12": {"cle": "SQ1-12", "espace": "SQ1", "resume": "Opposition", "statut": "Détectée", "statut_jira": "Ouvert", "assigne": "",
                    "tests_lies": ["TAM-3"], "cas": [], "sprints": {"8": {"nom": "Sprint 8"}}}}
    t._sauver_us(d)
    monkeypatch.setattr(patrimoine_xray, "charger", lambda: {"executions": [
        {"cle": "E-2", "cree": "2026-11-20", "runs": {"TAM-1": {"statut": "PASSED"}}},
        {"cle": "E-1", "cree": "2026-11-10", "runs": {"TAM-1": {"statut": "FAILED"}, "TAM-2": {"statut": "FAILED"}}}]})
    c = t.couverture_sprint("", "7")
    assert c["kpi"] == {"us": 2, "annulees": 0, "couvertes": 1, "sans_test": 1, "tests": 2, "taux": 50.0, "en_echec": 1, "reussies": 0, "en_conception": 1}
    par = {u["cle"]: u for u in c["us"]}
    assert par["SQ1-10"]["resultats"] == {"reussi": 1, "echec": 1, "autre": 0, "non_execute": 0} and par["SQ1-10"]["etat"] == "echec"   # dernier run de chaque test
    assert par["SQ1-11"]["etat"] == "sans_test" and par["SQ1-11"]["cas"] == 1 and c["us"][0]["cle"] == "SQ1-11"                       # à couvrir, en tête
    assert c["par_statut"] == [{"nom": "En cours", "us": 1, "couvertes": 1, "sans_test": 0, "tests": 2}, {"nom": "Ouvert", "us": 1, "couvertes": 0, "sans_test": 1, "tests": 0}]
    assert c["par_squad"][0]["nom"] == "Squad Cartes"
    tout = t.couverture_sprint()
    assert tout["kpi"]["us"] == 3 and {u["cle"]: u["etat"] for u in tout["us"]}["SQ1-12"] == "non_execute"                            # test lié, jamais exécuté
    # une US annulée reste listée (en dernier) mais sort de tous les chiffres : le taux ne porte que sur ce qui sera livré
    d["SQ1-11"]["statut_jira"] = "Annulé"
    t._sauver_us(d)
    c = t.couverture_sprint("", "7")
    assert c["kpi"]["us"] == 1 and c["kpi"]["annulees"] == 1 and c["kpi"]["taux"] == 100.0 and c["kpi"]["sans_test"] == 0
    assert [(u["cle"], u["annulee"]) for u in c["us"]] == [("SQ1-10", False), ("SQ1-11", True)] and [g["nom"] for g in c["par_statut"]] == ["En cours"]


def test_analyse_ia_confiee_a_l_agent_interrompue_n_est_pas_comptee_comme_faite(projet, monkeypatch):
    """Une demande partie à l'agent n'est « faite » qu'au dépôt de ses propositions : interrompue ou en échec, elle se relance."""
    from atelier.intelligence import fournisseur_ia, jugement_ia, testabilite_us as t

    t.enregistrer_espace({"projet_jira": "SQ1", "nom": "Squad Cartes", "projet_xray": "TAM"})
    jira = FauxJira()
    jira.us = jira.us[:1]
    t.suivre("SQ1-10", jira)
    boite, depots = {}, []
    monkeypatch.setattr(fournisseur_ia, "fournisseur", lambda: "cursor")
    monkeypatch.setattr(jugement_ia, "exiger_ia", lambda: None)
    monkeypatch.setattr(t, "_demande_agent", lambda did, cle="": boite.get(did, {}))

    def confier(titre, consigne, outils, ecran=""):
        depots.append(titre)
        boite[f"DC-{len(depots)}"] = {"id": f"DC-{len(depots)}", "statut": "prise"}
        return {"disponible": False, "envoye": True, "demande": f"DC-{len(depots)}", "raison": "Demandé à l'agent"}

    monkeypatch.setattr(fournisseur_ia, "confier_a_l_agent", confier)
    assert t.analyser_ia("SQ1-10")["envoye"] and t.detail("SQ1-10")["ia_etat"]["en_cours"] is True
    assert t.analyser_ia("SQ1-10").get("ia_en_cours") is True and len(depots) == 1                    # l'agent y travaille : pas de seconde demande
    boite["DC-1"] = {"id": "DC-1", "statut": "échouée", "erreur": "Interrompue : l'atelier a été arrêté pendant son traitement."}
    e = t.detail("SQ1-10")["ia_etat"]
    assert e["a_jour"] is False and e["en_cours"] is False and "Interrompue" in e["echec"]              # l'analyse n'a pas eu lieu
    assert t.analyser_ia("SQ1-10")["envoye"] and len(depots) == 2                                     # relancée sans « l'US n'a pas changé »
    t.deposer_proposition("SQ1-10", [{"message": "Plafond non précisé"}], [], source="Claude Code")   # l'agent rend son analyse
    boite["DC-2"]["statut"] = "terminée"
    assert t.detail("SQ1-10")["ia_etat"]["a_jour"] is True and t.analyser_ia("SQ1-10")["ia_inchangee"] is True and len(depots) == 2
