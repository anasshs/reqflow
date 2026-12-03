"""Relais hébergé → poste : lectures fusionnées, réponses groupées, écritures jamais derrière les lectures."""
import base64
import threading
import time
import urllib.error
from datetime import datetime, timedelta, timezone

from atelier.domain import postes_heberges as ph
from connecteur.relais import Relais


class NuageFaux:
    def __init__(self, lot=True):
        self.appels, self.lot = [], lot
        self.verrou = threading.Lock()

    def appel(self, methode, chemin, corps=None, delai=40.0):
        if chemin == "/api/connecteur/reponses" and not self.lot:
            raise urllib.error.HTTPError(chemin, 404, "absent", {}, None)
        with self.verrou:
            self.appels.append((methode, chemin, corps))
        return {"ok": True}

    def rendues(self):
        out = {}
        for _, chemin, corps in self.appels:
            if chemin == "/api/connecteur/reponses":
                out.update({r["id"]: r for r in corps["reponses"]})
            elif chemin.startswith("/api/connecteur/commandes/"):
                out[chemin.rsplit("/", 1)[1]] = corps
        return out


def _cmd(i, methode="GET", chemin="/api/mcp/activite", age=0):
    cree = (datetime.now(timezone.utc) - timedelta(seconds=age)).isoformat(timespec="seconds")
    return {"id": f"c{i}", "methode": methode, "chemin": chemin, "corps": "", "type_contenu": "", "cree_le": cree}


def _attendre(cond, s=3.0):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_lectures_identiques_rejouees_une_seule_fois():
    n = {"rejeux": 0}
    feu = threading.Event()

    def rejouer(methode, chemin, corps, typ):
        n["rejeux"] += 1
        feu.wait(2)
        return 200, "application/json", b'{"ok":1}'
    nuage = NuageFaux()
    r = Relais(nuage, rejouer, journal=lambda m: None)
    for i in range(5):
        r.recevoir(_cmd(i))
    feu.set()
    assert _attendre(lambda: len(nuage.rendues()) == 5)
    assert n["rejeux"] == 1
    assert r.stats["fusionnees"] == 4
    assert all(base64.b64decode(x["corps"]) == b'{"ok":1}' for x in nuage.rendues().values())


def test_reponse_recente_servie_et_effacee_par_une_ecriture():
    n = {"get": 0, "post": 0}

    def rejouer(methode, chemin, corps, typ):
        n["get" if methode == "GET" else "post"] += 1
        return 200, "application/json", b"{}"
    nuage = NuageFaux()
    r = Relais(nuage, rejouer, journal=lambda m: None)
    r.recevoir(_cmd(1))
    assert _attendre(lambda: "c1" in nuage.rendues())
    r.recevoir(_cmd(2))  # moins d'1 s après : réponse récente
    assert _attendre(lambda: "c2" in nuage.rendues())
    assert n["get"] == 1 and r.stats["recentes"] == 1
    r.recevoir(_cmd(3, "POST", "/api/automatisation/lancer"))
    assert _attendre(lambda: "c3" in nuage.rendues())
    r.recevoir(_cmd(4))  # après une écriture : relu pour de vrai
    assert _attendre(lambda: "c4" in nuage.rendues())
    assert n["get"] == 2 and n["post"] == 1


def test_ecriture_jamais_bloquee_par_des_lectures_lentes():
    bloque = threading.Event()

    def rejouer(methode, chemin, corps, typ):
        if methode == "GET":
            bloque.wait(3)
        return 200, "application/json", b"{}"
    nuage = NuageFaux()
    r = Relais(nuage, rejouer, journal=lambda m: None, ouvriers_lecture=2)
    for i in range(10):
        r.recevoir(_cmd(i, chemin=f"/api/execution/direct?run={i}"))  # lectures toutes différentes, ouvriers saturés
    r.recevoir(_cmd(99, "POST", "/api/qaflow/questions/Q-1/repondre"))
    assert _attendre(lambda: "c99" in nuage.rendues(), 1.5)  # l'écriture passe pendant que les lectures attendent
    bloque.set()


def test_demande_perimee_ignoree():
    n = {"rejeux": 0}

    def rejouer(*a):
        n["rejeux"] += 1
        return 200, "application/json", b"{}"
    r = Relais(NuageFaux(), rejouer, journal=lambda m: None)
    r.recevoir(_cmd(1, age=120))
    time.sleep(0.2)
    assert n["rejeux"] == 0 and r.stats["perimees"] == 1


def test_api_ancienne_sans_envoi_groupe():
    nuage = NuageFaux(lot=False)
    r = Relais(nuage, lambda *a: (200, "application/json", b"{}"), journal=lambda m: None)
    r.recevoir(_cmd(1, chemin="/api/devices"))
    assert _attendre(lambda: "c1" in nuage.rendues())
    assert not r.lot_possible


def test_prendre_en_un_appel_et_reponses_groupees():
    t = ph.TablesMemoire()
    t.inserer("postes", {"id": "p1", "nom": "PC", "jeton_empreinte": "x", "vu_le": ""})
    ids = [ph.deposer(t, "p1", "GET", f"/api/devices?{i}") for i in range(3)] + [ph.deposer(t, "p1", "POST", "/api/run")]
    pris = ph.prendre(t, "p1")
    assert [c["methode"] for c in pris][0] == "POST"  # l'écriture d'abord
    assert {c["id"] for c in pris} == set(ids) and all(c["cree_le"] for c in pris)
    assert ph.prendre(t, "p1") == []  # déjà prises
    corps = base64.b64encode(b"{}").decode()
    b = ph.repondre_lot(t, "p1", [{"id": i, "statut": 200, "type": "application/json", "corps": corps} for i in ids]
                        + [{"id": "inconnue", "statut": 200, "corps": corps}])
    assert b == {"rendues": 4, "perdues": 1}
    assert ph.attendre(t, ids[0], delai_s=1)["statut"] == 200
