"""Rapport d'un run chatbot : une page HTML autonome (imprimable), convertie en PDF par le Chrome ou l'Edge du poste
en mode sans fenêtre. Aucune bibliothèque PDF à installer. Les captures d'écran n'y figurent pas : elles montrent des
données du client et restent dans le projet de tests."""
from __future__ import annotations

import html
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from atelier.chatbot import campagne

LIBELLES = {"PASS": "Validé", "FAIL": "Non validé", "NEEDS_REVIEW": "À qualifier", "BLOCKED": "Bloqué", "EN_COURS": "En cours",
            "EN_ATTENTE": "En attente"}
COULEURS = {"PASS": "#15803d", "FAIL": "#b91c1c", "NEEDS_REVIEW": "#b45309", "BLOCKED": "#475569", "EN_COURS": "#1d4ed8", "EN_ATTENTE": "#64748b"}
NAVIGATEURS = [r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
               r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
               "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
               "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"]


def _duree(s: int) -> str:
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def page(cid: str) -> str:
    """Le rapport du run en HTML autonome (ni script, ni ressource externe)."""
    s = campagne.suivi(cid)
    e = html.escape
    pastille = lambda k: f'<span class="p" style="color:{COULEURS[k]};border-color:{COULEURS[k]}">{LIBELLES[k]}</span>'  # noqa: E731
    total = max(1, s["total"])
    chiffres = "".join(f'<div><b style="color:{COULEURS[k]}">{s["compte"][k]}</b><span>{LIBELLES[k]} · {round(100 * s["compte"][k] / total)} %</span></div>'
                       for k in ("PASS", "FAIL", "NEEDS_REVIEW", "BLOCKED") if s["compte"][k] or k != "BLOCKED")
    intentions = "".join(f"<tr><td>{e(i['intent'])}</td><td>{i['total']}</td><td>{i['compte']['PASS']}</td><td>{i['compte']['FAIL']}</td>"
                         f"<td>{i['compte']['NEEDS_REVIEW']}</td><td>{i['compte']['BLOCKED']}</td><td>{pastille(i['statut'])}</td></tr>" for i in s["intentions"])
    cas = "".join(f"<tr><td>{e(c['cas'])}</td><td>{e(c['intent'])}</td><td>{e(c['user_input'])}</td><td>{pastille(c['statut'])}</td>"
                  f"<td>{e(c['widget'] or '—')}</td><td>{e(c['texte'] or '—')}</td><td>{e(' ; '.join(c['raisons']) or '—')}</td></tr>" for c in s["cas"])
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Rapport chatbot {e(s['id'])}</title><style>
@page {{ size: A4 landscape; margin: 12mm; }}
body {{ font: 11px/1.4 Arial, Helvetica, sans-serif; color: #0f172a; }}
h1 {{ font-size: 18px; margin: 0 0 2px; }} h2 {{ font-size: 13px; margin: 16px 0 6px; }}
.sous {{ color: #475569; margin: 0 0 10px; }}
.chiffres {{ display: flex; gap: 10px; }} .chiffres div {{ border: 1px solid #cbd5e1; border-radius: 8px; padding: 6px 12px; }}
.chiffres b {{ font-size: 20px; display: block; }} .chiffres span {{ color: #475569; }}
table {{ border-collapse: collapse; width: 100%; }} th, td {{ border: 1px solid #cbd5e1; padding: 4px 6px; text-align: left; vertical-align: top; }}
th {{ background: #f1f5f9; }} tr {{ page-break-inside: avoid; }}
.p {{ border: 1px solid; border-radius: 10px; padding: 1px 7px; font-weight: bold; white-space: nowrap; }}
</style></head><body>
<h1>Rapport d'exécution chatbot — {e(s['nom'])}</h1>
<p class="sous">Campagne {e(s['id'])} · état : {e(s['phase'])} · {s['total']} formulation(s) · durée {_duree(s['ecoule_s'])}{' · run ' + e(s['run']) if s['run'] else ''}</p>
<div class="chiffres"><div><b>{s['total']}</b><span>Formulations</span></div>{chiffres}</div>
<h2>Par intention</h2>
<table><thead><tr><th>Intention</th><th>Formulations</th><th>Validées</th><th>Non validées</th><th>À qualifier</th><th>Bloquées</th><th>Verdict</th></tr></thead><tbody>{intentions}</tbody></table>
<h2>Détail des formulations</h2>
<table><thead><tr><th>Cas</th><th>Intention</th><th>Formulation</th><th>Verdict</th><th>Widget affiché</th><th>Réponse du chatbot</th><th>Raison</th></tr></thead><tbody>{cas}</tbody></table>
<p class="sous" style="margin-top:10px">Validé : tous les contrôles définis sont satisfaits. Non validé : un contrôle échoue. À qualifier : rien à contrôler,
réponse douteuse ou critère en attente de jugement. Bloqué : pas de réponse exploitable. Les captures d'écran restent dans le projet de tests.</p>
</body></html>"""


def navigateur() -> str:
    """Chrome ou Edge du poste (WEB_BROWSER_EXECUTABLE d'abord) ; « » s'il n'y en a pas."""
    perso = os.environ.get("WEB_BROWSER_EXECUTABLE", "").strip()
    candidats = [perso, *NAVIGATEURS, *(shutil.which(n) or "" for n in ("chrome", "msedge", "google-chrome", "chromium"))]
    return next((c for c in candidats if c and Path(c).is_file()), "")


def pdf(cid: str, lanceur=None) -> bytes:
    """Le rapport en PDF. ValueError si aucun navigateur du poste ne peut l'imprimer (la page HTML reste disponible)."""
    exe = navigateur()
    if not exe and not lanceur:
        raise ValueError("Aucun Chrome ni Edge sur ce poste pour produire le PDF : ouvrir le rapport HTML et l'imprimer en PDF.")
    with tempfile.TemporaryDirectory() as d:
        source, sortie = Path(d) / "rapport.html", Path(d) / "rapport.pdf"
        source.write_text(page(cid), "utf-8")
        ligne = [exe, "--headless", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={Path(d) / 'profil'}",
                 f"--print-to-pdf={sortie}", source.as_uri()]
        try:
            (lanceur or subprocess.run)(ligne, capture_output=True, timeout=90)
        except (OSError, subprocess.SubprocessError) as e:
            raise ValueError(f"Impression du rapport en PDF impossible : {e}") from e
        if not sortie.is_file() or sortie.stat().st_size < 500:
            raise ValueError("Le navigateur n'a pas produit le PDF : ouvrir le rapport HTML et l'imprimer en PDF.")
        return sortie.read_bytes()
