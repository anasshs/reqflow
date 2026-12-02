"""Soldes de tokens déclarés par fournisseur : ce qui reste après la consommation mesurée depuis la déclaration."""
import pytest


def test_solde_declare_et_reste_jamais_negatif(projet):
    from atelier.intelligence.ia import soldes

    assert soldes.etat() == []
    e = soldes.regler("Fournisseur-Test", 1000, "console du 29/11")
    assert e[0]["fournisseur"] == "fournisseur-test" and e[0]["tokens_restants_declares"] == 1000
    assert e[0]["reste_estime"] == 1000 and e[0]["consomme_mesure_depuis"] == 0
    e = soldes.regler("fournisseur-test", 500)  # la déclaration suivante remplace la précédente
    assert len(e) == 1 and e[0]["tokens_restants_declares"] == 500


def test_solde_invalide_refuse(projet):
    from atelier.intelligence.ia import soldes

    with pytest.raises(ValueError):
        soldes.regler("", 10)
    with pytest.raises(ValueError):
        soldes.regler("cursor", -5)
    with pytest.raises(ValueError):
        soldes.regler("cursor", "beaucoup")
