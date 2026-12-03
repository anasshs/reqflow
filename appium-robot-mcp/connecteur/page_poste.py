"""Page « Préparer le poste » : servie en local (127.0.0.1) le temps de la préparation, ouverte dans le navigateur.

Protection : écoute sur 127.0.0.1 seulement ; un jeton tiré au lancement est dans l'adresse ouverte et doit
accompagner chaque appel (en-tête X-Jeton) ; l'en-tête Host doit être 127.0.0.1 / localhost (pas de rebinding DNS).
Un autre site ouvert dans le navigateur ne peut donc pas lancer d'installation.
"""
# pas de « from __future__ import annotations » : FastAPI doit voir le type Request des routes définies plus bas

import secrets
import threading
import webbrowser

from connecteur import poste


def application(jeton: str, lire_profils, ecrire_profils):
    from fastapi import FastAPI, HTTPException, Request
    from fastapi.responses import HTMLResponse, JSONResponse

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def garde(req: Request, suite):
        hote = (req.headers.get("host") or "").split(":")[0]
        if hote not in ("127.0.0.1", "localhost"):
            return JSONResponse({"detail": "Hôte refusé."}, status_code=403)
        if req.url.path.startswith("/api/") and not secrets.compare_digest(req.headers.get("x-jeton", ""), jeton):
            return JSONResponse({"detail": "Jeton de session manquant."}, status_code=403)
        return await suite(req)

    @app.get("/")
    def page():
        return HTMLResponse(PAGE, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

    @app.get("/api/etat")
    def etat():
        p = lire_profils()
        return {"profils": p, "choix": poste.PROFILS, "etapes": poste.etat(p)}

    @app.post("/api/profils")
    async def profils(req: Request):
        p = [x for x in (await req.json()).get("profils") or [] if x in poste.PROFILS]
        ecrire_profils(p)
        return {"profils": p}

    @app.post("/api/installer/{ident}")
    def installer(ident: str):
        try:
            return poste.installer(ident)
        except KeyError:
            raise HTTPException(404, "Étape inconnue.") from None
        except (RuntimeError, ValueError) as e:
            raise HTTPException(400, str(e)) from None

    return app


def servir(lire_profils, ecrire_profils, port: int = 8776, ouvrir: bool = True) -> None:
    import uvicorn

    jeton = secrets.token_urlsafe(24)
    url = f"http://127.0.0.1:{port}/#{jeton}"  # le jeton dans le fragment : jamais envoyé au serveur ni journalisé
    if ouvrir:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    print(f"Préparer le poste : {url}\n(Ctrl+C pour fermer quand c'est fini)", flush=True)
    uvicorn.run(application(jeton, lire_profils, ecrire_profils), host="127.0.0.1", port=port, log_level="warning")


PAGE = r"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>QA Intelligent · Préparer le poste</title>
<style>
 :root{--fond:#f6f7f9;--carte:#fff;--texte:#1d2330;--doux:#5b6475;--bord:#e1e4ea;--accent:#2f5bd3;--ok:#1d7a46;--att:#a15c00;--ko:#b42318}
 *{box-sizing:border-box} body{margin:0;font:15px/1.5 system-ui,"Segoe UI",sans-serif;background:var(--fond);color:var(--texte)}
 main{max-width:820px;margin:28px auto;padding:0 16px} h1{font-size:22px;margin:0 0 4px} .sous{color:var(--doux);margin:0 0 20px}
 section{background:var(--carte);border:1px solid var(--bord);border-radius:10px;padding:16px 20px;margin-bottom:14px}
 h2{font-size:16px;margin:0 0 10px} label.p{margin-right:18px;white-space:nowrap}
 .etape{border-top:1px solid var(--bord);padding:12px 0;display:grid;grid-template-columns:1fr auto;gap:4px 12px}
 .etape:first-child{border-top:0} .nom{font-weight:600} .doux{color:var(--doux);font-size:13px}
 .pastille{font-size:12px;border-radius:10px;padding:1px 8px;border:1px solid currentColor;margin-left:6px}
 .ok{color:var(--ok)} .att{color:var(--att)} .ko{color:var(--ko)}
 button{font:inherit;background:var(--accent);color:#fff;border:0;border-radius:6px;padding:6px 12px;cursor:pointer}
 button[disabled]{opacity:.5;cursor:default} code{font-family:Consolas,monospace;font-size:13px;background:#f0f2f5;padding:1px 4px;border-radius:4px}
 pre{grid-column:1/-1;background:#111827;color:#e5e7eb;border-radius:6px;padding:8px 10px;max-height:180px;overflow:auto;font-size:12px;margin:6px 0 0}
 .large{grid-column:1/-1}
</style></head><body><main>
<h1>Préparer le poste</h1>
<p class="sous">Ce qu'il faut à côté de QA Intelligent sur ce PC. Rien ne s'installe sans ton clic ; quand Windows demande
l'administrateur, c'est toi qui acceptes. Chaque étape donne aussi la commande, à passer au service informatique si le poste est verrouillé.</p>
<section><h2>1. Ce que tu vas utiliser</h2><div id="profils"></div></section>
<section><h2>2. Ce qu'il faut sur le poste</h2><div id="etapes" class="doux">Vérification…</div></section>
<section><h2>3. Ensuite</h2><div class="doux">Appairer le poste (raccourci « Appairer »), démarrer le connecteur, puis ouvrir Claude dans
Workspace-QA (raccourci « Claude dans Workspace-QA ») et accepter le serveur MCP « qa-intelligent » à la première ouverture.</div></section>
</main><script>
const JETON = location.hash.slice(1);
const $ = s => document.querySelector(s);
const esc = t => String(t ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
async function api(u, o = {}) {
  const r = await fetch(u, {...o, headers: {"X-Jeton": JETON, "Content-Type": "application/json"}, cache: "no-store"});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.detail || r.status);
  return j;
}
let enCours = false;
async function rafraichir() {
  let e;
  try { e = await api("/api/etat"); } catch (x) { $("#etapes").textContent = "Lecture impossible : " + x.message; return; }
  if (!$("#profils").dataset.fait) {
    const cases = ks => ks.filter(k => k in e.choix).map(k =>
      `<label class="p"><input type="checkbox" value="${esc(k)}" ${e.profils.includes(k) ? "checked" : ""}> ${esc(e.choix[k])}</label>`).join("");
    // ce qu'on teste (applications) d'un côté, l'agent IA qui travaille pour toi de l'autre
    $("#profils").innerHTML = `<div>Applications à tester : ${cases(["android", "web"])}</div>
      <div style="margin-top:6px">Ton agent IA (il travaille par le MCP de QA Intelligent) : ${cases(["claude", "cursor"])}</div>`;
    $("#profils").dataset.fait = 1;
    $("#profils").onchange = async () => {
      await api("/api/profils", {method: "POST", body: JSON.stringify({profils: [...document.querySelectorAll("#profils input:checked")].map(x => x.value)})});
      rafraichir();
    };
  }
  enCours = e.etapes.some(x => x.travail.etat === "en_cours");
  $("#etapes").innerHTML = e.etapes.length ? e.etapes.map(x => {
    const t = x.travail || {};
    const pas = x.ok ? `<span class="pastille ok">prêt</span>` : t.etat === "en_cours" ? `<span class="pastille att">installation…</span>`
      : t.etat === "echec" ? `<span class="pastille ko">échec</span>` : `<span class="pastille att">à faire</span>`;
    const bouton = !x.ok && x.installable ? `<button data-installer="${esc(x.id)}" ${enCours ? "disabled" : ""}>Installer</button>` : "";
    const aide = x.ok ? "" : [
      x.besoin.length ? `D'abord : ${esc(x.besoin.join(", "))}.` : "",
      x.connexion ? esc(x.connexion) : "",
      x.commandes.length ? `Commande : ${x.commandes.map(c => `<code>${esc(c)}</code>`).join(" puis ")}${x.admin ? " (Windows peut demander l'administrateur)" : ""}` : "",
      !x.installable && !x.connexion && x.manuel ? esc(x.manuel) : ""].filter(Boolean).join("<br>");
    return `<div class="etape"><div><span class="nom">${esc(x.nom)}</span>${pas}<div class="doux">${esc(x.detail)}</div></div><div>${bouton}</div>
      ${aide ? `<div class="large doux">${aide}</div>` : ""}${t.journal && !x.ok ? `<pre>${esc(t.journal)}</pre>` : ""}</div>`;
  }).join("") : "Choisir au moins un usage ci-dessus.";
  document.querySelectorAll("[data-installer]").forEach(b => b.onclick = async () => {
    b.disabled = true;
    try { await api("/api/installer/" + b.dataset.installer, {method: "POST"}); } catch (x) { alert(x.message); }
    rafraichir();
  });
}
rafraichir();
setInterval(() => { if (enCours) rafraichir(); }, 2000);
</script></body></html>"""
