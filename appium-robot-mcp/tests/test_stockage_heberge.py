"""Stockage hébergé (atelier/domain/stockage.py) : import d'un projet, miroir recopié puis renvoyé, conflits jamais
écrasés, périmètre (ni code des tests, ni jeux de données, ni secrets), clés forgées ignorées. Base simulée en mémoire."""
from pathlib import Path

import pytest

from atelier.domain import stockage


class FausseBase:
    def __init__(self):
        self.docs: dict[tuple, dict] = {}
        self.images: dict[str, bytes] = {}
        self.historique: list[tuple] = []
        self.seau = False

    def lister(self, projet, collection=stockage.COLLECTION, colonnes=""):
        return [{"cle": k[2], "version": v["version"], "doc": v["doc"]} for k, v in sorted(self.docs.items())
                if k[0] == projet and k[1] == collection]

    def lire_docs(self, projet, cles, collection=stockage.COLLECTION):
        return [x for x in self.lister(projet, collection) if x["cle"] in set(cles)]

    def inserer(self, projet, cle, doc, par, collection=stockage.COLLECTION):
        if (projet, collection, cle) in self.docs:
            raise stockage.Conflit(cle)
        self.docs[(projet, collection, cle)] = {"doc": doc, "version": 1}
        return 1

    def mettre_a_jour(self, projet, cle, doc, version, par, collection=stockage.COLLECTION):
        d = self.docs.get((projet, collection, cle))
        if not d or d["version"] != version:
            raise stockage.Conflit(cle)
        d.update(doc=doc, version=version + 1)
        return version + 1

    def supprimer(self, projet, cle, collection=stockage.COLLECTION):
        self.docs.pop((projet, collection, cle), None)

    def historiser(self, projet, cle, version, doc, op, par):
        self.historique.append((cle, version, op))

    def assurer_seau(self):
        self.seau = True

    def deposer_image(self, projet, rel, octets, type_mime):
        self.images[f"{projet}/{rel}"] = octets


def _projet(racine: Path) -> Path:
    for rel, texte in {"app_map/banque/app.yaml": "nom: Banque fictive\n", "bdd/virement.feature": "Fonctionnalité: Virement\n",
                       "discovery/parcours/PU-x.yaml": "nom: x\n", "discovery/donnees/referentiel.yaml": "MOT_DE_PASSE: secret\n",
                       "data/jdd/comptes.yaml": "password: x\n", "robot/tests/a.robot": "*** Test Cases ***\n",
                       "connaissance/.env": "CLE=1\n"}.items():
        p = racine / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(texte, "utf-8")
    (racine / "app_map" / "banque" / "vignettes").mkdir(parents=True)
    (racine / "app_map" / "banque" / "vignettes" / "e_1.png").write_bytes(b"\x89PNG")
    return racine


def test_import_puis_miroir_aller_retour(tmp_path):
    base = FausseBase()
    b = stockage.importer(base, "demo", _projet(tmp_path / "poste"))
    assert b["ajoutes"] == 3 and b["images"] == 1 and not b["conflits"] and base.seau
    cles = {k[2] for k in base.docs}
    assert cles == {"app_map/banque/app.yaml", "bdd/virement.feature", "discovery/parcours/PU-x.yaml"}  # ni données, ni code, ni secrets
    assert "demo/app_map/banque/vignettes/e_1.png" in base.images
    assert stockage.importer(base, "demo", tmp_path / "poste")["ajoutes"] == 0  # rien de neuf : rien renvoyé

    travail = tmp_path / "tmp"
    m = stockage.hydrater(base, "demo", travail)
    assert (travail / "bdd" / "virement.feature").read_text("utf-8") == "Fonctionnalité: Virement\n" and len(m) == 3
    (travail / "bdd" / "virement.feature").write_text("Fonctionnalité: Virement v2\n", "utf-8")
    (travail / "bdd" / "nouveau.feature").write_text("Fonctionnalité: Nouveau\n", "utf-8")
    (travail / "discovery" / "parcours" / "PU-x.yaml").unlink()
    r = stockage.pousser(base, "demo", travail, m, par="api")
    assert (r["modifies"], r["ajoutes"], r["supprimes"]) == (1, 1, 1)
    assert base.docs[("demo", "fichier", "bdd/virement.feature")]["version"] == 2
    assert ("discovery/parcours/PU-x.yaml", 1, "suppression") in base.historique


def test_conflit_jamais_ecrase_et_cle_forgee_ignoree(tmp_path):
    base = FausseBase()
    stockage.importer(base, "demo", _projet(tmp_path / "poste"), images=False)
    a, b = tmp_path / "a", tmp_path / "b"
    ma, mb = stockage.hydrater(base, "demo", a), stockage.hydrater(base, "demo", b)
    (a / "bdd" / "virement.feature").write_text("version A\n", "utf-8")
    (b / "bdd" / "virement.feature").write_text("version B\n", "utf-8")
    assert stockage.pousser(base, "demo", a, ma)["modifies"] == 1
    assert stockage.pousser(base, "demo", b, mb)["conflits"] == ["bdd/virement.feature"]
    assert base.docs[("demo", "fichier", "bdd/virement.feature")]["doc"]["texte"] == "version A\n"
    base.docs[("demo", "fichier", "bdd/../../evade.yaml")] = {"doc": {"texte": "x"}, "version": 1}
    stockage.hydrater(base, "demo", tmp_path / "c")
    assert not (tmp_path / "evade.yaml").exists()


@pytest.mark.parametrize("rel,ok", [("bdd/a.feature", True), ("discovery/donnees/x.yaml", False), ("robot/a.robot", False),
                                    ("data/jdd/a.yaml", False), ("connaissance/.env.local", False), ("studio/secrets/x", False)])
def test_perimetre(rel, ok):
    assert stockage.dans_le_perimetre(rel) is ok


def test_historique_efface_a_la_suppression_et_purge(monkeypatch):
    appels = []
    base = stockage.Supabase("https://exemple.supabase.co", "cle")
    monkeypatch.setattr(base, "_appel", lambda m, c, corps=None, **k: appels.append((m, c, corps)))
    monkeypatch.setitem(stockage._PURGE_HISTORIQUE, "t", -1e9)
    base.historiser("demo", "app_map/a/e.yaml", 3, {"texte": "Solde : 1 234 MAD"}, "suppression", "qaflow")
    assert appels[0][0] == "DELETE" and "cle=eq.app_map%2Fa%2Fe.yaml" in appels[0][1]  # versions passées effacées
    assert appels[1][0] == "POST" and appels[1][2][0]["doc"] is None  # trace sans contenu
    assert appels[2][0] == "DELETE" and "date=lt." in appels[2][1]  # purge au-delà de la rétention
    appels.clear()
    base.historiser("demo", "bdd/a.feature", 2, {"texte": "x"}, "ecriture", "qaflow")
    assert [a[0] for a in appels] == ["POST"]  # purge au plus une fois par heure


def test_patrimoine_xray_jamais_dans_la_base_et_efface(tmp_path):
    assert not stockage.dans_le_perimetre("patrimoine/xray.json") and stockage.dans_le_perimetre("bdd/a.feature")
    base = FausseBase()
    for rel in ("patrimoine/xray.json", "bdd/a.feature", "discovery/parcours/PU-x.yaml"):
        base.docs[("demo", "fichier", rel)] = {"doc": {"texte": "x", "sha": ""}, "version": 1}
    assert stockage.nettoyer(base, "demo") == ["patrimoine/xray.json"]
    assert {k[2] for k in base.docs} == {"bdd/a.feature", "discovery/parcours/PU-x.yaml"}
    assert ("patrimoine/xray.json", 0, "suppression") in base.historique
    p = tmp_path / "p"
    (p / "patrimoine").mkdir(parents=True)
    (p / "patrimoine" / "xray.json").write_text("{}", "utf-8")
    assert "patrimoine/xray.json" not in stockage.fichiers_locaux(p)  # le poste ne l'envoie pas
