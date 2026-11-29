"""Publication d'un run chatbot dans Xray : une intention = un test, un run = une Test Execution. Xray est simulé."""
import json
from pathlib import Path

import pytest

from tests.test_chatbot import CFG


class FauxXray:
    """Xray simulé : retient ce qui est créé et écrit."""

    def __init__(self):
        self.tests, self.executions, self.statuts_ecrits, self.commentaires, self.preuves, self.ranges = {}, [], {}, {}, {}, []

    def creer_test_manuel(self, projet, resume, etapes):
        cle = f"{projet}-{100 + len(self.tests)}"
        self.tests[cle] = {"resume": resume, "etapes": etapes}
        return {"cle": cle, "issueId": "id-" + cle, "avertissements": []}

    def ranger_test(self, projet, issue_id, chemin):
        self.ranges.append((issue_id, chemin))

    def test_ids(self, cles):
        return {k: "id-" + k for k in cles if k in self.tests}

    def create_execution(self, projet, resume, ids, envs):
        self.executions.append({"resume": resume, "tests": list(ids)})
        return "exec-1", f"{projet}-900"

    def create_plan(self, projet, resume, ids):
        self.plans = getattr(self, "plans", {})
        cle = f"{projet}-{800 + len(self.plans)}"
        self.plans[cle] = {"resume": resume, "tests": set(ids), "execs": []}
        return "plan-" + cle, cle

    def resolve(self, cle):
        if cle in getattr(self, "plans", {}):
            return {"type": "plan", "key": cle, "issueId": "plan-" + cle}
        return {"type": "test" if cle in self.tests else "autre", "key": cle}

    def add_tests_to_plan(self, plan_id, ids):
        self.plans[plan_id[5:]]["tests"] |= set(ids)

    def add_execs_to_plan(self, plan_id, ids):
        self.plans[plan_id[5:]]["execs"] += [i for i in ids if i not in self.plans[plan_id[5:]]["execs"]]

    def add_tests_to_exec(self, exec_id, ids):
        self.executions[-1]["tests"] = sorted(set(self.executions[-1]["tests"]) | set(ids))

    def test_runs(self, exec_id, ids):
        return {i: "run-" + i for i in ids}

    def id_projet(self, projet):
        return "10000"

    def statuts(self, pid):
        return [{"name": n, "final": n in ("PASSED", "FAILED")} for n in ("TODO", "EXECUTING", "PASSED", "FAILED")]

    def set_status(self, run, statut):
        self.statuts_ecrits[run] = statut

    def update_run(self, run, started=None, finished=None, comment=None):
        if finished and self.statuts_ecrits.get(run) not in ("PASSED", "FAILED"):
            raise RuntimeError("Cannot set finishedOn because test run status is not final.")
        self.commentaires[run] = comment

    def add_evidence(self, run, fichiers):
        assert all(Path(f).is_file() for f in fichiers)
        self.preuves.setdefault(run, []).extend(Path(f).name for f in fichiers)

    def remove_evidence(self, run, noms):
        self.preuves[run] = [n for n in self.preuves.get(run, []) if n not in noms]


class FauxJira:
    enabled = True

    def __init__(self):
        self.etat, self.pieces, self.passages = "À faire", [], []

    def transitions(self, cle):
        return [{"transition": "Démarrer", "statut_cible": "En exécution"}] if self.etat == "À faire" else [{"transition": "Terminer l'exécution", "statut_cible": "Terminé"}]

    def transition(self, cle, nom):
        self.etat = nom
        self.passages.append(nom)

    def joindre(self, cle, chemin):
        self.pieces.append(Path(chemin).name)


@pytest.fixture
def run_qualifie(projet, monkeypatch):
    from atelier.chatbot import campagne, jugement, promptfoo, referentiel
    from atelier.domain import projets

    monkeypatch.setattr(jugement, "agent_pret", lambda: False)
    monkeypatch.setattr(promptfoo, "commande", lambda: None)
    monkeypatch.setattr(projets, "cle_xray", lambda: "DEMO")
    from atelier.chatbot import rapport, xray

    monkeypatch.setattr(xray, "_jira", lambda: None)                      # jamais le vrai Jira du poste
    monkeypatch.setattr(rapport, "pdf", lambda cid, lanceur=None: b"%PDF-faux")  # ni le vrai navigateur
    referentiel.enregistrer_configuration(CFG)
    a = referentiel.ajouter("Virement", "Je veux faire un virement", expected_result="contient: bénéficiaire")
    b = referentiel.ajouter("Virement", "Envoyer de l'argent", expected_result="contient: bénéficiaire")
    c = referentiel.ajouter("Solde", "Quel est mon solde ?", expected_widget="resumeCompte")
    e = campagne.creer(ids=[a["id"], b["id"], c["id"]])
    d = campagne.dossier(e["id"])
    rel = lambda cas, texte, widget="": json.dumps({"cas": cas, "trouve": True, "widget": widget, "widgets": [widget] if widget else [], "erreur": "",  # noqa: E731
                                                     "textes": [texte], "incertain": False, "date": "2026-11-27T10:00:0" + cas[-1],
                                                     "capture": f"captures/{cas}.png"})
    par_message = {"Je veux faire un virement": ("Choisissez un bénéficiaire", ""), "Envoyer de l'argent": ("Je n'ai pas compris", ""),
                   "Quel est mon solde ?": ("", "resumeCompte")}
    (d / "resultats.jsonl").write_text("\n".join(rel(x["cas"], *par_message[x["user_input"]]) for x in campagne._lire(e["id"], "cas.json", [])), "utf-8")
    for x in campagne._lire(e["id"], "cas.json", []):
        (d / "captures" / f"{x['cas']}.png").write_bytes(b"png")
    (d / "fin.json").write_text("{}", "utf-8")
    campagne.qualifier(e["id"])
    return e["id"]


def test_apercu_sans_appel_et_refus_sans_tests(run_qualifie):
    from atelier.chatbot import xray

    a = xray.apercu(run_qualifie)
    assert a["projet"] == "DEMO" and a["a_creer"] == ["Solde", "Virement"] and not a["execution"]
    assert {l["intent"]: (l["statut"], l["statut_xray"], l["formulations"]) for l in a["lignes"]} == {"Solde": ("PASS", "PASSED", 1), "Virement": ("FAIL", "FAILED", 2)}
    faux = FauxXray()
    with pytest.raises(ValueError, match="sans test Xray"):
        xray.publier(run_qualifie, xray=faux)                                    # rien n'est créé sans décision
    assert not faux.tests and not faux.executions


def test_publication_une_intention_un_test_un_run_une_execution(run_qualifie):
    from atelier.chatbot import campagne, referentiel, xray

    faux = FauxXray()
    r = xray.publier(run_qualifie, creer_tests=True, xray=faux)
    assert len(faux.tests) == 2 and {t["resume"] for t in faux.tests.values()} == {"Chatbot · Solde", "Chatbot · Virement"}   # 3 formulations, 2 tests
    assert r["execution"] == "DEMO-900" and len(faux.executions) == 1 and not r["erreurs"] and len(faux.ranges) == 2
    cles = xray.reglages()["tests"]
    assert set(cles) == {"Solde", "Virement"} and referentiel.configuration()["xray"]["tests"] == cles                         # mémorisé dans le projet
    run_v, run_s = "run-id-" + cles["Virement"], "run-id-" + cles["Solde"]
    assert faux.statuts_ecrits == {run_v: "FAILED", run_s: "PASSED"}                                                           # pire verdict de l'intention
    com = faux.commentaires[run_v]
    assert "2 formulation(s) : 1 validée(s), 1 non validée(s)" in com and "NON VALIDÉ — « Envoyer de l'argent »" in com and "Je n'ai pas compris" in com
    assert "VALIDÉ (1) : « Je veux faire un virement »" in com
    echec = next(l["cas"] for l in campagne.etat(run_qualifie)["qualification"]["lignes"] if l["statut"] == "FAIL")
    assert sorted(faux.preuves[run_v]) == sorted([f"{run_qualifie}-Virement.xlsx", f"{echec}.png"])                          # Excel + capture de l'échec seulement
    assert faux.preuves[run_s] == [f"{run_qualifie}-Solde.xlsx"] and r["captures"] == 1                                       # pas de capture pour un test validé
    import zipfile
    feuille = zipfile.ZipFile(campagne.dossier(run_qualifie) / "xray" / f"{run_qualifie}-Virement.xlsx").read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert "Envoyer de l&apos;argent" in feuille or "Envoyer de l'argent" in feuille
    assert "NON VALIDÉ" in feuille and "Je n" in feuille
    assert campagne.etat(run_qualifie)["xray"]["execution"] == "DEMO-900"
    # republier (après une requalification, par exemple) : mêmes tests, même Test Execution
    xray.publier(run_qualifie, xray=faux)
    assert len(faux.tests) == 2 and len(faux.executions) == 1 and len(faux.preuves[run_v]) == 2 and len(faux.preuves[run_s]) == 1  # preuves jointes une seule fois
    # une publication faite avant (CSV seul) est remplacée par l'Excel et les captures
    c = campagne._lire(run_qualifie, "campagne.json", {})
    c["xray"]["preuves"]["Virement"] = campagne.etat(run_qualifie)["qualification"]["date"]  # ancien format : la date seule
    campagne._ecrire(run_qualifie, "campagne.json", c)
    faux.preuves[run_v] = [f"{run_qualifie}-Virement.csv"]
    xray.publier(run_qualifie, xray=faux)
    assert sorted(faux.preuves[run_v]) == sorted([f"{run_qualifie}-Virement.xlsx", f"{echec}.png"])
    assert xray.apercu(run_qualifie)["a_creer"] == [] and xray.apercu(run_qualifie)["execution"] == "DEMO-900"


def test_intention_rattachee_a_un_test_existant_et_statut_inconnu_du_projet(run_qualifie):
    from atelier.chatbot import referentiel, xray

    faux = FauxXray()
    faux.tests["DEMO-7"] = {"resume": "déjà là"}
    xray.lier("Virement", "demo-7")
    referentiel.enregistrer_configuration({"xray": {**xray.reglages(), "statuts": {"FAIL": "KO_MAISON"}}})                   # statut absent du projet Xray
    r = xray.publier(run_qualifie, creer_tests=True, xray=faux)
    assert [t["intent"] for t in r["tests_crees"]] == ["Solde"] and faux.statuts_ecrits["run-id-DEMO-7"] == "FAILED"          # repli sur le statut standard
    xray.lier("Solde", "")
    assert "Solde" not in xray.reglages()["tests"]
    xray.lier("Solde", "DEMO-404")
    with pytest.raises(ValueError, match="introuvable"):
        xray.publier(run_qualifie, xray=faux)


def test_routes_de_publication(run_qualifie, monkeypatch):
    from fastapi.testclient import TestClient
    from web_app_loader import charger_app_web

    from atelier.chatbot import xray

    faux = FauxXray()
    vrai = xray.publier
    monkeypatch.setattr(xray, "publier", lambda cid, creer_tests=False: vrai(cid, creer_tests, xray=faux))
    c = TestClient(charger_app_web(), base_url="http://127.0.0.1:8765")
    c.get("/qaflow")
    a = c.get(f"/api/chatbot/campagnes/{run_qualifie}/xray").json()
    assert a["a_creer"] == ["Solde", "Virement"]
    assert c.post(f"/api/chatbot/campagnes/{run_qualifie}/xray", json={}).status_code >= 400
    r = c.post(f"/api/chatbot/campagnes/{run_qualifie}/xray", json={"creer_tests": True}).json()
    assert r["execution"] == "DEMO-900" and len(r["publies"]) == 2
    assert c.post("/api/chatbot/xray/lier", json={"intent": "Solde", "test": "demo-1"}).json()["tests"]["Solde"] == "DEMO-1"


def test_intention_a_qualifier_publiee_sans_date_de_fin(run_qualifie):
    """« À qualifier » part en EXECUTING, statut non final : Xray refuserait une date de fin."""
    from atelier.chatbot import campagne, xray

    q = campagne._lire(run_qualifie, "qualification.json", {})
    for l in q["lignes"]:
        if l["intent"] == "Solde":
            l["statut"] = "NEEDS_REVIEW"
    campagne._ecrire(run_qualifie, "qualification.json", q)
    faux = FauxXray()
    r = xray.publier(run_qualifie, creer_tests=True, xray=faux)
    assert not r["erreurs"] and faux.statuts_ecrits["run-id-" + xray.reglages()["tests"]["Solde"]] == "EXECUTING"


def test_execution_en_execution_puis_terminee_et_pdf_joint(run_qualifie):
    from atelier.chatbot import xray

    faux, jira = FauxXray(), FauxJira()
    r = xray.publier(run_qualifie, creer_tests=True, xray=faux, jira=jira)
    assert jira.passages == ["En exécution", "Terminé"] and jira.pieces == [f"chatbot-{run_qualifie}.pdf"] and not r["avertissements"]
    xray.publier(run_qualifie, xray=faux, jira=jira)
    assert jira.pieces == [f"chatbot-{run_qualifie}.pdf"]                              # le PDF n'est joint qu'une fois
    # sans Jira : la publication se fait, et dit ce qui manque
    r = xray.publier(run_qualifie, xray=faux)
    assert any("Jira n'est pas branché" in a for a in r["avertissements"])


def test_classeur_excel_lisible(tmp_path):
    import zipfile

    from atelier.chatbot import classeur

    f = classeur.ecrire(tmp_path / "a.xlsx", ["A", "B"], [["=1+1", "x < y & z"], ["é", None]], largeurs=[10, 20])
    z = zipfile.ZipFile(f)
    assert {"[Content_Types].xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml", "xl/styles.xml"} <= set(z.namelist())
    x = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert 't="inlineStr"' in x and "=1+1" in x and "x &lt; y &amp; z" in x and "" not in x      # texte, jamais une formule
    import xml.dom.minidom

    for n in z.namelist():
        xml.dom.minidom.parseString(z.read(n))


def test_campagne_rejouee_nouvelle_test_execution(run_qualifie):
    from atelier.chatbot import campagne, xray

    faux = FauxXray()
    xray.publier(run_qualifie, creer_tests=True, xray=faux)
    campagne.noter_run(run_qualifie, "run-2")                                  # la même campagne, exécutée une seconde fois
    campagne.qualifier(run_qualifie)
    assert not xray.apercu(run_qualifie)["execution"]                           # l'aperçu annonce une nouvelle Test Execution
    xray.publier(run_qualifie, xray=faux)
    assert len(faux.executions) == 2 and len(faux.tests) == 2                   # nouvelle exécution, mêmes tests
    assert campagne._lire(run_qualifie, "campagne.json", {})["xray_precedentes"] == ["DEMO-900"]


def test_plan_de_test_dedie_cree_modifiable_et_executions_rattachees(run_qualifie):
    from atelier.chatbot import campagne, xray

    faux = FauxXray()
    r = xray.publier(run_qualifie, creer_tests=True, xray=faux)                     # publiée avant qu'un plan existe
    assert r["plan"] == "" and xray.apercu(run_qualifie)["plan"] == ""
    assert xray.regler_plan(creer="Chatbot Simple", xray=faux)["plan"] == "DEMO-800"
    assert faux.plans["DEMO-800"]["resume"] == "Chatbot Simple" and len(faux.plans["DEMO-800"]["tests"]) == 2   # les tests des intentions y sont
    assert xray.rattacher(run_qualifie, xray=faux) == {"execution": "DEMO-900", "plan": "DEMO-800"}             # l'exécution déjà publiée
    assert faux.plans["DEMO-800"]["execs"] == ["exec-1"]
    campagne.noter_run(run_qualifie, "run-2")                                       # prochaine exécution : rattachée d'office
    campagne.qualifier(run_qualifie)
    assert xray.apercu(run_qualifie)["plan"] == "DEMO-800"
    r = xray.publier(run_qualifie, xray=faux)
    assert r["plan"] == "DEMO-800" and len(faux.executions) == 2 and not any("plan" in x for x in r["avertissements"])
    # le plan se change : un autre plan existant, une clé qui n'est pas un plan (refusée), puis plus de plan
    faux.plans["DEMO-801"] = {"resume": "autre", "tests": set(), "execs": []}
    assert xray.regler_plan("demo-801", xray=faux)["plan"] == "DEMO-801"
    with pytest.raises(ValueError, match="n'est pas un Test Plan"):
        xray.regler_plan("DEMO-100", xray=faux)
    assert xray.reglages()["plan"] == "DEMO-801" and xray.regler_plan()["plan"] == ""
    with pytest.raises(ValueError, match="Aucun plan"):
        xray.rattacher(run_qualifie, xray=faux)
