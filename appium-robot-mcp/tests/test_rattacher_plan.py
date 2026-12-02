"""Rattachement d'exécutions sans plan à un Test Plan (Pilotage) : sur demande, Xray simulé."""
import pytest

from atelier.intelligence import performance_campagnes as pc


class FauxXray:
    def __init__(self):
        self.ajouts = []

    def resolve(self, cle):
        types = {"QA-1": "plan", "QA-2": "execution", "QA-3": "execution", "QA-9": "test"}
        t = types.get(cle, "autre")
        return {"type": t, "key": cle, "issueId": "id-" + cle} if t != "autre" else {"type": t, "key": cle}

    def add_execs_to_plan(self, plan_id, exec_ids):
        self.ajouts.append((plan_id, exec_ids))


def test_rattache_les_executions_et_refuse_le_reste(monkeypatch):
    monkeypatch.setattr("atelier.intelligence.patrimoine_xray.charger", lambda: None)
    x = FauxXray()
    r = pc.rattacher("qa-1", ["QA-2", "QA-3", "QA-9"], xray=x)
    assert r["rattachees"] == ["QA-2", "QA-3"]
    assert r["refusees"] == [{"cle": "QA-9", "raison": "pas une Test Execution"}]
    assert x.ajouts == [("id-QA-1", ["id-QA-2", "id-QA-3"])]


def test_refuse_un_plan_qui_n_en_est_pas_un():
    with pytest.raises(ValueError):
        pc.rattacher("QA-2", ["QA-3"], xray=FauxXray())
