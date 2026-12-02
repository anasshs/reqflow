"""Soldes de tokens déclarés par fournisseur (saisis par l'automaticien, lus dans la console du fournisseur) et ce qui
reste après la consommation mesurée par l'atelier depuis la date de la déclaration.

Pourquoi à la main : aucune API connue de l'atelier ne donne le solde restant de Claude ou de Cursor. Le solde saisi
est une déclaration datée ; la consommation est celle que l'atelier MESURE (journal des appels). La consommation de
Claude Code en ligne de commande et de Cursor ne figure pas dans cette mesure : le reste estimé est donc un
majorant du solde réel, jamais une certitude.

Stockage : base de l'atelier (collection soldes_ia), avec contrôle de version."""
from __future__ import annotations

from datetime import datetime

COLLECTION = "soldes_ia"
CLE = "poste"


def _lire() -> tuple[dict, int | None]:
    from atelier.domain import magasin

    doc = magasin.lire(COLLECTION, CLE)
    if not doc:
        return {}, None
    return dict(doc.get("soldes") or {}), doc.get("_version")


def regler(fournisseur: str, tokens_restants: int, note: str = "") -> dict:
    """Déclare le solde restant d'un fournisseur à cette date (la déclaration précédente est remplacée)."""
    from atelier.domain import magasin

    f = str(fournisseur or "").strip().lower()[:40]
    if not f:
        raise ValueError("Fournisseur obligatoire (ex. anthropic, cursor).")
    try:
        n = int(tokens_restants)
    except (TypeError, ValueError):
        raise ValueError("Solde en tokens : un nombre entier.") from None
    if n < 0:
        raise ValueError("Solde négatif refusé.")
    soldes, ver = _lire()
    soldes[f] = {"tokens_restants": n, "date": datetime.now().astimezone().isoformat(timespec="seconds"), "note": str(note or "")[:200]}
    magasin.ecrire(COLLECTION, CLE, {"soldes": soldes}, version=ver, par="atelier")
    return etat()


def etat() -> list[dict]:
    """Par fournisseur déclaré : solde, date, consommation mesurée depuis cette date, reste estimé (jamais négatif)."""
    from atelier.intelligence.ia import consommation

    soldes, _ = _lire()
    out = []
    for f, s in sorted(soldes.items()):
        mesure = consommation.tableau(depuis=s["date"][:10])
        conso = next((x["tokens"] for x in mesure.get("par_fournisseur", []) if str(x.get("cle", "")).lower() == f), 0)
        out.append({"fournisseur": f, "tokens_restants_declares": s["tokens_restants"], "date_declaree": s["date"],
                    "note": s.get("note", ""), "consomme_mesure_depuis": conso,
                    "reste_estime": max(0, s["tokens_restants"] - conso)})
    return out
