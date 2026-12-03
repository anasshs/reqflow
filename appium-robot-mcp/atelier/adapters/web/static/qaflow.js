/* QAFlow — nouvelle interface, phase Q0 (docs/REFONTE_UI_QAFLOW.md) : en-tête (contexte, Centre d'activité IA), menu
   latéral, accueil à bulle, choix Concevoir / Automatiser. Mêmes API et même session que l'interface actuelle (/plateforme) ;
   ce qui n'est pas encore refait renvoie vers l'écran existant. Aucune logique métier ici : lecture et navigation. */
"use strict";
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const S = {accueil: null, demandes: null};

  /* Indicateur de chargement, en bas de l'écran : il n'apparaît que si une demande au serveur dure (graphe, couverture,
     lecture de Xray ou de Jira…), jamais pour les lectures rapides ni les rafraîchissements de fond. */
  const CHARGE = {n: 0, apparait: 0, insiste: 0};
  function chargement(delta) {
    CHARGE.n = Math.max(0, CHARGE.n + delta);
    const z = document.getElementById("qf-chargement");
    if (!z) return;
    if (CHARGE.n && !CHARGE.apparait && z.hidden) {
      CHARGE.apparait = setTimeout(() => { CHARGE.apparait = 0; if (CHARGE.n) { z.querySelector("span").textContent = "Chargement…"; z.hidden = false; } }, 600);
      CHARGE.insiste = setTimeout(() => { if (CHARGE.n) z.querySelector("span").textContent = "Calcul en cours, encore quelques secondes…"; }, 4000);
    }
    if (!CHARGE.n) { clearTimeout(CHARGE.apparait); clearTimeout(CHARGE.insiste); CHARGE.apparait = CHARGE.insiste = 0; z.hidden = true; }
  }

  /* Lectures partagées : plusieurs blocs de la page relisent souvent la même adresse au même moment (bandeau de
     l'agent, Studio en direct, suivi). Une lecture identique en cours, ou rendue il y a moins de 800 ms, sert à tous :
     en hébergé, chaque lecture fait l'aller-retour jusqu'au poste. Une écriture efface ces lectures récentes. */
  const LECTURES = {en_cours: new Map(), recentes: new Map()};
  function api(url, opt = {}) {
    const lecture = !opt.method || opt.method === "GET";
    if (!lecture) { LECTURES.recentes.clear(); return apiReseau(url, opt); }
    const r = LECTURES.recentes.get(url);
    if (r && Date.now() - r.t < 800) return Promise.resolve(structuredClone(r.d));
    if (LECTURES.en_cours.has(url)) return LECTURES.en_cours.get(url).then(d => structuredClone(d));
    const p = apiReseau(url, opt).then(d => { LECTURES.recentes.set(url, {t: Date.now(), d}); return d; })
      .finally(() => { LECTURES.en_cours.delete(url); if (LECTURES.recentes.size > 100) LECTURES.recentes.clear(); });
    LECTURES.en_cours.set(url, p);
    return p.then(d => structuredClone(d));
  }

  async function apiReseau(url, opt = {}) {
    chargement(1);
    let r, t;
    try {
      r = await fetch(url, {method: opt.method || "GET", credentials: "same-origin",
        headers: opt.body ? {"Content-Type": "application/json"} : {}, body: opt.body ? JSON.stringify(opt.body) : undefined});
      t = await r.text();
    } finally { chargement(-1); }
    const d = t ? JSON.parse(t) : {};
    if (r.status === 401) {
      // serveur relancé : le jeton de la page est périmé, recharger la page en pose un neuf ; sinon un compte est exigé
      if (/connexion requise/i.test(d.detail || "")) location.href = "/connexion?suite=" + encodeURIComponent("/qaflow" + location.hash);
      else {
        let deja = true;
        try { deja = !!sessionStorage.getItem("qaflow-recharge"); sessionStorage.setItem("qaflow-recharge", "1"); } catch (e) { /* stockage indisponible : pas de rechargement automatique */ }
        if (!deja) location.reload();
      }
      throw new Error(d.detail || "Session expirée : recharge la page.");
    }
    try { sessionStorage.removeItem("qaflow-recharge"); } catch (e) { /* stockage indisponible */ }
    if (!r.ok) throw new Error(d.detail || `Erreur ${r.status}`);
    return d;
  }

  /* Quatre statuts seulement (docs/REFONTE_UI_QAFLOW.md § 5.3) : En cours, Action requise, Terminé, Échoué. */
  const OK = ["Terminé", "qf-ok"], KO = ["Échoué", "qf-ko"], COURS = ["En cours", "qf-cours"], ACTION = ["Action requise", "qf-attente"];
  const STATUT = {passe: OK, reussi: OK, termine: OK, "échec": KO, echec: KO, erreur: KO, "arrêté": KO,
    en_cours: COURS, en_attente: COURS, a_faire: COURS, attente_ressource: COURS, a_decider: ACTION, attente_decision: ACTION,
    interrompu: ["Interrompue (délai)", "qf-attente"]};
  const statut = s => { const [l, c] = STATUT[s] || [s || "—", ""]; return `<span class="qf-statut ${c}">${esc(l)}</span>`; };
  const date = d => d ? new Date(d).toLocaleString("fr-FR", {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"}) : "";

  /* ------------------------------------------------------------------ en-tête */
  function entete() {
    const a = (S.accueil || {}).application || {};
    // projet de tests actif : même sélecteur que l'application (bascule par l'API des projets, refusée si un run tourne)
    const pr = S.projets || {projets: [], actif: ""};
    $("#qf-projet").innerHTML = (pr.projets.map(x => `<option value="${esc(x.id)}" ${x.id === pr.actif ? "selected" : ""}>${esc(x.nom || x.id)}</option>`).join("")
      || '<option value="">Aucun projet</option>') + '<option value="__nouveau">+ Nouveau projet…</option>';
    $("#qf-app").innerHTML = (((S.accueil || {}).applications || []).map(x => `<option value="${esc(x.slug)}" ${x.slug === a.slug ? "selected" : ""}>${esc(x.nom)}</option>`).join("")
      || '<option value="">Aucune application</option>') + '<option value="__nouvelle">+ Nouvelle application…</option>';
    $("#qf-contexte").innerHTML = [a.version && `Version ${a.version}`, ...(a.plateformes || [])].filter(Boolean)
      .map(x => `<span class="qf-pastille">${esc(x)}</span>`).join("");
    const ag = (S.accueil || {}).agent;
    if (ag) $("#qf-contexte").insertAdjacentHTML("beforeend", ag.pret
      ? `<span class="qf-pastille qf-agent-ok" title="${esc(ag.comment || "")}">● ${esc(ag.nom)} prêt</span>`
      : `<span class="qf-pastille qf-agent-ko" title="${esc(`${ag.raison || ""}${ag.a_faire ? " — à faire : " + ag.a_faire : ""}`)}">● ${esc(ag.nom)} non prêt</span>`);
  }

  /* Liens portés par les tâches (historiquement vers l'ancienne interface) : l'écran QAFlow équivalent, sinon aucun. */
  const EQUIVALENTS = {tests: "#tests/automatises", conception: "#tests/manuels", lots: "#plans", echecs: "#resultats", rapports: "#rapports",
    centre: "#execution", execution: "#execution", releases: "#releases", automatiser: "#automatiser", graphe: "#graphe", travaux: "#execution"};
  function lienQaflow(l) {
    const h = String(l || "").replace(/^\/(plateforme|qaflow)/, "");
    if (!h.startsWith("#")) return "";
    const [nom] = h.slice(1).split("/");
    if (ECRANS[nom]) return h;
    if (nom === "bdd") return "";  // un scénario s'ouvre en fenêtre depuis les écrans QAFlow
    return EQUIVALENTS[nom] || "";
  }

  async function activite() {
    const r = await api("/api/qaflow/activite").catch(() => null);
    if (!r) return;
    S.demandes = r;
    const {a_decider: d, en_cours: c} = r.compteurs, n = $("#qf-activite-n");
    n.hidden = !(d || c);
    n.textContent = d || c;
    $("#qf-activite").classList.toggle("qf-attention", !!d);
    $("#qf-activite").title = `Centre d'activité IA : ${c} en cours${d ? `, ${d} en attente de ton intervention` : ""}`;
    if (!$("#qf-panneau-activite").hidden) panneau();
    toastAgent();
    majCompteurAlertes();
  }

  /* Toast d'avancement de l'agent, en bas de l'écran, sur toutes les pages : ce qu'il fait (titre de la demande, dernière
     action annoncée par le MCP, durée), « attend ta réponse » quand il pose une question, puis « terminé » quelques
     secondes. Rafraîchi toutes les 3 s tant qu'une demande à l'agent est en cours ; « ✕ » le masque pour cette demande. */
  const TOAST = {masques: new Set(), minuteur: null, fini: null};

  /* Zone de la page qui dépend d'une demande à l'agent en cours : affichée « en mise à jour » (bandeau, contenu atténué),
     puis rafraîchie toute seule quand la demande se termine. Dépend : même parcours (écran de la demande), ou la page
     Connaissance pendant une Discovery, une exploration ou une analyse MBT (elles y versent observations et preuves). */
  const ZONE = {dependait: false};
  function dependDe(t) {
    const h = location.hash || "", e = t.ecran || "";
    const pid = (e.match(/#(?:parcours|session)\/([^/]+)/) || [])[1];
    if (pid && h.includes(`/${pid}`)) return true;
    if (h.startsWith("#connaissance") && /^(Analyse MBT|Dérouler le parcours|Explorer ce qui reste)/.test(t.titre || "")) return true;
    return !!e && !pid && h.split("/")[0] === e.split("/")[0] && e.startsWith("#");
  }
  function zoneEnMiseAJour(actives) {
    const main = $("#qf-principal");
    if (!main) return;
    const t = actives.find(dependDe);
    let b = $("#qf-bandeau-maj");
    if (t) {
      if (!b) {
        b = Object.assign(document.createElement("div"), {id: "qf-bandeau-maj", className: "qf-bandeau-maj"});
        b.setAttribute("role", "status");
        main.prepend(b);
      }
      b.innerHTML = `<span class="qf-toast-icone" aria-hidden="true"></span><span>L'agent met à jour cette page — <b>${esc(t.titre)}</b>.
        Les données s'actualiseront toutes seules à la fin. <a class="qf-lien" href="${esc(t.lien || "#")}">Suivre</a></span>`;
      main.classList.add("qf-en-maj");
      ZONE.dependait = true;
    } else {
      if (b) b.remove();
      main.classList.remove("qf-en-maj");
      if (ZONE.dependait) { ZONE.dependait = false; afficher(); }  // la demande est finie : la page reprend les nouvelles données
    }
  }
  window.addEventListener("hashchange", () => { ZONE.dependait = false; setTimeout(() => zoneEnMiseAJour(((S.demandes || {}).taches || [])
    .filter(t => t.source === "agent" && ["en_cours", "a_decider", "en_attente"].includes(t.etat))), 400); });
  function toastAgent() {
    const l = ((S.demandes || {}).taches || []).filter(t => t.source === "agent");
    const actives = l.filter(t => ["en_cours", "a_decider", "en_attente"].includes(t.etat) && !TOAST.masques.has(t.id));
    let z = $("#qf-toast-agent");
    if (!z) {
      z = Object.assign(document.createElement("div"), {id: "qf-toast-agent", className: "qf-toast-agent", hidden: true});
      z.setAttribute("role", "status"); z.setAttribute("aria-live", "polite");
      document.body.appendChild(z);
    }
    if (!actives.length) {
      clearInterval(TOAST.minuteur); TOAST.minuteur = null;
      zoneEnMiseAJour([]);
      if (TOAST.courante) {  // la demande vient de finir : on le dit, puis on s'efface
        const t = l.find(x => x.id === TOAST.courante);
        TOAST.courante = null;
        if (t && !TOAST.masques.has(t.id)) {
          z.className = `qf-toast-agent ${t.etat === "echec" ? "qf-toast-ko" : "qf-toast-ok"}`;
          z.innerHTML = `<span>${t.etat === "echec" ? "✕" : "✓"} <b>${esc(t.titre)}</b> — ${t.etat === "echec" ? "en échec" : "terminé"}</span>
            <a class="qf-lien" href="${esc(t.lien || "#")}">Voir le compte rendu</a><button type="button" class="qf-lien-bouton" data-toast-fermer>✕</button>`;
          z.hidden = false;
          z.querySelector("[data-toast-fermer]").onclick = () => { z.hidden = true; };
          clearTimeout(TOAST.fini); TOAST.fini = setTimeout(() => { z.hidden = true; }, 12000);
          return;
        }
      }
      if (!TOAST.fini) z.hidden = true;
      return;
    }
    const t = actives.find(x => x.etat === "a_decider") || actives[0];
    TOAST.courante = t.id;
    zoneEnMiseAJour(actives);
    clearTimeout(TOAST.fini); TOAST.fini = null;
    const majDetail = async () => {
      const conf = ((await api("/api/discovery/confirmations").catch(() => null)) || [])[0];
      z.classList.toggle("qf-toast-attente", !!conf || t.etat === "a_decider");
      const ic = z.querySelector(".qf-toast-icone"), bt = z.querySelector("[data-toast-aller]");
      if (ic) ic.textContent = conf || t.etat === "a_decider" ? "!" : "";
      if (bt) {
        bt.textContent = conf ? "Confirmer" : t.etat === "a_decider" ? "Répondre" : "Suivre";
        bt.classList.toggle("qf-secondaire", !conf && t.etat !== "a_decider");
        bt.href = conf ? `#agent/${encodeURIComponent(t.id)}` : (t.lien || "#");
      }
      if (conf) { const d = z.querySelector("[data-toast-detail]"); if (d) d.textContent = `L'agent attend ta confirmation : ${conf.quoi}`; return; }
      const m = await api("/api/mcp/activite?depuis=4").catch(() => null);
      const ev = ((m || {}).evenements || []).filter(e => e.phrase || e.intention).slice(-1)[0];
      const d = z.querySelector("[data-toast-detail]");
      if (d && ev) d.textContent = `${ev.heure || ""} · ${ev.intention || ev.phrase}`;
      const s = z.querySelector("[data-toast-duree]");
      if (s && t.debut) { const min = Math.max(0, Math.round((Date.now() - new Date(t.debut).getTime()) / 60000)); s.textContent = min ? `depuis ${min} min` : "à l'instant"; }
    };
    const attend = t.etat === "a_decider";
    z.className = `qf-toast-agent ${attend ? "qf-toast-attente" : ""}`;
    z.innerHTML = `<span class="qf-toast-icone" aria-hidden="true">${attend ? "!" : ""}</span>
      <div class="qf-toast-texte"><b>${esc(t.titre)}</b> <small class="qf-vide" data-toast-duree></small>
        <br><small data-toast-detail>${attend ? "L'agent attend ta réponse." : "L'agent travaille…"}</small></div>
      <a class="qf-bouton qf-petit ${attend ? "" : "qf-secondaire"}" data-toast-aller href="${esc(t.lien || "#")}">${attend ? "Répondre" : "Suivre"}</a>
      ${actives.length > 1 ? `<small class="qf-vide">+${actives.length - 1}</small>` : ""}
      <button type="button" class="qf-lien-bouton" data-toast-fermer title="Masquer pour cette demande">✕</button>`;
    z.hidden = false;
    z.querySelector("[data-toast-fermer]").onclick = () => { TOAST.masques.add(t.id); z.hidden = true; };
    majDetail();
    if (!TOAST.minuteur) TOAST.minuteur = setInterval(() => { if (!document.hidden) { majDetail(); } }, 3000);
  }

  const ETAPE = {fait: ["✓", "qf-fait"], en_cours: ["●", "qf-encours"], attente_decision: ["!", "qf-decision"], attente_ressource: ["…", "qf-encours"],
    echec: ["✕", "qf-echec"], a_faire: ["○", ""]};
  const SOURCE = {travail: "Travail de l'atelier", agent: "Demande à l'agent (MCP)", session: "Session assistée", execution: "File d'exécution"};
  const ACTIVES = ["a_decider", "en_cours", "en_attente"];

  function panneau() {
    const toutes = (S.demandes || {}).taches || [];
    // ce qui tourne ou attend d'abord ; les terminées repliées (la liste de la journée noyait l'essentiel)
    const actives = toutes.filter(t => ACTIVES.includes(t.etat)), finies = toutes.filter(t => !ACTIVES.includes(t.etat));
    const zone = $("#qf-activite-liste");
    const ouvert = !!zone.querySelector("details.qf-taches-finies[open]"), defile = $("#qf-panneau-activite").scrollTop;
    const carteTache = t => `<article class="qf-tache qf-tache-${esc(t.etat)}"><div class="qf-tache-tete"><b>${esc(t.titre)}</b>${statut(t.etat)}</div>
        <p class="qf-vide">${esc(SOURCE[t.source] || "")} · ${esc(date(t.debut))}${t.fin ? ` → ${esc(date(t.fin))}` : ""}</p>
        ${t.etapes.length ? `<ol class="qf-etapes-tache">${t.etapes.map(e => { const [i, c] = ETAPE[e.statut] || ["○", ""];
          return `<li class="${c}" title="${esc(e.erreur || e.resultat || e.statut)}"><span aria-hidden="true">${i}</span> ${esc(e.titre)}${e.erreur ? ` — <span class="qf-erreur">${esc(e.erreur)}</span>` : ""}</li>`; }).join("")}</ol>` : ""}
        ${t.dependance ? `<p>En attente : ${esc(t.dependance)}</p>` : ""}
        ${Object.keys(t.livrables || {}).length ? `<p>Livrables : ${Object.entries(t.livrables).map(([k, v]) => `<span class="qf-mono">${esc(k)} ${esc(v)}</span>`).join(" · ")}</p>` : ""}
        ${t.compte_rendu ? `<p>Compte rendu : ${esc(t.compte_rendu)}</p>` : ""}
        ${t.erreur && !t.etapes.length ? `<p class="qf-erreur">${esc(t.erreur)}</p>` : ""}
        ${t.action && t.action.type === "repondre" ? `<div class="qf-boutons"><span>❓ ${esc(t.action.libelle)}</span><a class="qf-bouton qf-petit" href="#agent/${encodeURIComponent(t.id)}">Répondre</a></div>`
          : t.action ? `<div class="qf-boutons"><span>${esc(t.action.libelle)}</span><button class="qf-bouton qf-petit" data-decider="${esc(t.id)}|${esc(t.action.etape)}|1">Accepter</button>
          <button class="qf-bouton qf-petit qf-secondaire" data-decider="${esc(t.id)}|${esc(t.action.etape)}|0">Refuser</button></div>` : ""}
        <div class="qf-boutons">${t.lien && lienQaflow(t.lien) ? `<a class="qf-lien" href="${esc(lienQaflow(t.lien))}">Ouvrir le détail</a>` : ""}
          ${["en_cours", "en_attente", "a_decider"].includes(t.etat) && ["travail", "agent"].includes(t.source)
            ? `<button class="qf-bouton qf-petit qf-secondaire qf-danger" data-arreter="${esc(t.id)}|${esc(t.source)}">Arrêter</button>` : ""}</div></article>`;
    zone.innerHTML = (actives.length ? actives.map(carteTache).join("")
        : '<p class="qf-vide">Aucun traitement en cours. Les opérations longues (découverte, génération, exécution) apparaîtront ici sans bloquer l\'écran.</p>')
      + (finies.length ? `<details class="qf-taches-finies" ${ouvert ? "open" : ""}><summary>Terminées récemment (${finies.length})</summary>${finies.map(carteTache).join("")}</details>` : "");
    $("#qf-panneau-activite").scrollTop = defile;  // l'actualisation (toutes les 5 à 10 s) ne fait plus remonter la liste
    $("#qf-activite-liste").querySelectorAll("[data-arreter]").forEach(b => b.onclick = async () => {
      const [tid, source] = b.dataset.arreter.split("|");
      if (!confirm(source === "agent" ? "Arrêter cette demande ? Si l'agent la traite, son processus est coupé." :
        "Arrêter ce travail ? Les étapes restantes sont annulées et la demande en cours à l'agent est coupée.")) return;
      b.disabled = true; b.textContent = "Arrêt…";
      try { await api(`/api/qaflow/activite/${encodeURIComponent(tid)}/arreter`, {method: "POST", body: {source}}); activite(); }
      catch (err) { b.disabled = false; b.textContent = "Arrêter"; alert(err.message); }
    });
    $("#qf-activite-liste").querySelectorAll("[data-decider]").forEach(b => b.onclick = async () => {
      const [tid, etape, oui] = b.dataset.decider.split("|");
      const commentaire = oui === "1" ? "" : prompt("Pourquoi refuser ?") || "";
      if (oui !== "1" && !commentaire) return;
      try { await api(`/api/travaux/${encodeURIComponent(tid)}/decider`, {method: "POST", body: {etape, accepter: oui === "1", commentaire}}); activite(); }
      catch (err) { alert(err.message); }
    });
  }

  function ouvrirPanneau(ouvrir) {
    $("#qf-panneau-activite").hidden = $("#qf-voile").hidden = !ouvrir;
    if (ouvrir) { panneau(); $("#qf-activite-fermer").focus(); } else $("#qf-activite").focus();
  }

  /* ------------------------------------------------------------------ écrans */
  function bulle(ouverte) {
    const a = (S.accueil || {}).application || {};
    return `<button class="qf-bulle" id="qf-bulle" aria-expanded="${ouverte}" aria-controls="qf-voies">
        <span class="qf-ico-app" aria-hidden="true">🏛</span><b>${esc(a.nom || "Aucune application")}</b>
        ${a.version ? `<span class="qf-ctx-bulle">Version ${esc(a.version)}</span>` : ""}
        <small>${ouverte ? "Choisissez une voie" : "Cliquez pour commencer"}</small></button>`;
  }

  /* Gadgets de l'accueil : ce qui tourne et la tendance des derniers runs, les dernières exécutions, l'état des plans
     suivis (TNR, chatbot) avec leurs anomalies, la couverture des parcours (calculée après l'affichage), ce qui attend
     une décision, la dernière release. Chaque gadget mène à son écran. */
  const partsBarre = (parts, total, titre) => `<span class="qf-acc-barre" role="img" aria-label="${esc(titre)}">${total ? parts.filter(([n]) => n > 0)
    .map(([n, c, l]) => `<i class="${c}" style="flex:${n}" title="${esc(l)} : ${n}"></i>`).join("") : '<i class="qf-acc-vide" style="flex:1" title="aucune donnée"></i>'}</span>`;
  const runOk = e => !["échec", "erreur", "arrêté"].includes(e.statut) && !(e.echecs > 0);

  function gadgetCouverture(c) {
    if (!c) return `<p class="qf-vide"><span class="qf-cb-roue" aria-hidden="true"></span> Calcul de la couverture…</p>`;
    if (c.erreur) return `<p class="qf-vide">Couverture indisponible.</p>`;
    const i = c.indicateurs || {}, pc = i.parcours_couverts || 0, pt = i.parcours || 0;
    return `<div class="qf-acc-ligne"><span><b>${pc}</b> / ${pt} parcours couverts</span>${partsBarre([[pc, "qf-pl-reussi", "couverts"], [pt - pc, "qf-pl-non_execute", "à couvrir"]], pt, "Parcours couverts")}</div>
      <div class="qf-acc-ligne"><span><b>${i.couvert || 0}</b> / ${i.ecrans || 0} écrans couverts</span>${partsBarre([[i.couvert || 0, "qf-pl-reussi", "couverts"], [i.partiel || 0, "qf-pl-autre", "partiels"],
        [i.echec || 0, "qf-pl-echec", "en échec"], [i.non_couvert || 0, "qf-pl-non_execute", "sans test"]], i.ecrans || 0, "Écrans par couverture")}</div>
      <p class="qf-vide">${i.echec ? `<span class="qf-ko-texte">${i.echec} écran(s) avec un test en échec</span> · ` : ""}${i.non_couvert || 0} écran(s) sans test</p>`;
  }

  function cartesAccueil() {
    const x = S.accueil || {}, k = x.centre || {}, r = x.release, ex = x.executions || [], act = x.activite || {};
    const reels = ex.filter(e => !e.dry_run).slice(0, 10).reverse();  // du plus ancien au plus récent
    const max = Math.max(1, ...reels.map(e => (e.passes || 0) + (e.echecs || 0)));
    const tendance = reels.length ? `<div class="qf-acc-tendance" role="img" aria-label="Tests passés et échoués des ${reels.length} dernières exécutions, de la plus ancienne à la plus récente">${reels.map(e => {
        const p = e.passes || 0, f = e.echecs || 0, h = v => Math.max(v ? 3 : 0, Math.round(46 * v / max));
        return `<span class="qf-acc-col" title="${esc(e.libelle || e.id)} — ${esc(date(e.debut))} : ${p} passé(s), ${f} échoué(s)"><i class="qf-pl-echec" style="height:${h(f)}px"></i><i class="qf-pl-reussi" style="height:${h(p)}px"></i></span>`; }).join("")}</div>
      <p class="qf-vide">${reels.filter(runOk).length} exécution(s) sans échec sur les ${reels.length} dernières · <span class="qf-acc-leg"><i class="qf-pl-reussi"></i>passés <i class="qf-pl-echec"></i>échoués</span></p>` : "";
    return `<section class="qf-cartes qf-acc" aria-label="Où en est l'application">
      <div class="qf-carte"><h3>Exécutions</h3>${x.centre ? `<div class="qf-chiffres"><div><b class="${k.en_cours ? "qf-cours" : ""}">${k.en_cours ?? 0}</b><span>en cours</span></div>
          <div><b>${k.en_file ?? 0}</b><span>en file</span></div><div><b>${k.taux_reussite != null ? k.taux_reussite + " %" : "—"}</b><span>de tests réussis</span></div></div>${tendance}`
        : '<p class="qf-vide">Indisponible.</p>'}<a class="qf-lien" href="${k.en_cours ? "#direct" : "#execution"}">${k.en_cours ? "Suivre l'exécution en direct" : "Ouvrir le centre d'exécution"}</a></div>
      <div class="qf-carte"><h3>Dernières exécutions</h3>${ex.length ? ex.slice(0, 5).map(e => `<a class="qf-ligne qf-lien-ligne" href="${esc(e.lien || (e.echecs ? "#resultats" : "#execution"))}">
          <span>${esc(e.libelle || e.suite || e.id)}<br><small class="qf-vide">${esc(date(e.debut))}${e.dry_run ? " · contrôle" : ""}${e.passes != null || e.echecs != null ? ` · ${e.passes || 0} passé(s), ${e.echecs || 0} échoué(s)` : ""}${e.xray ? ` · ${esc(e.xray)}` : ""}</small></span>
          ${statut(e.statut)}</a>`).join("") : '<p class="qf-vide">Aucune exécution.</p>'}</div>
      <div class="qf-carte"><h3>Plans de test</h3>${(x.plans || []).length ? x.plans.map(p => `<a class="qf-acc-plan" href="#plans" data-acc-plan="${esc(p.cle)}">
          <span class="qf-acc-ligne"><span><b>${esc(p.roles.join(", "))}</b> <small class="qf-mono qf-vide">${esc(p.cle)}</small></span>
            <small class="qf-vide">${p.tests ? `${p.taux_reussite != null ? p.taux_reussite + " % · " : ""}${p.derniere || "jamais exécuté"}` : "à lire dans Xray"}</small></span>
          ${partsBarre([[p.reussi, "qf-pl-reussi", "réussis"], [p.echec, "qf-pl-echec", "en échec"], [p.autre, "qf-pl-autre", "autre statut"], [p.non_execute, "qf-pl-non_execute", "non exécutés"]], p.tests, `Tests du plan ${p.cle} par dernier statut`)}
          <small class="qf-vide">${p.tests ? `${p.reussi} réussi(s) · ${p.echec} en échec · ${p.non_execute} non exécuté(s) sur ${p.tests}` : "Aucun résultat en copie locale"}${p.anomalies_ouvertes ? ` · <span class="qf-ko-texte">${p.anomalies_ouvertes} anomalie(s) ouverte(s)</span>` : ""}</small></a>`).join("")
        : '<p class="qf-vide">Aucun plan suivi : règle le plan TNR de l\'application.</p>'}<a class="qf-lien" href="#plans">Voir les plans et leurs anomalies</a></div>
      <div class="qf-carte"><h3>Couverture des parcours</h3><div id="qf-acc-couverture">${gadgetCouverture(S.couverture && S.couverture.carte)}</div><a class="qf-lien" href="#couverture">Ouvrir la couverture</a></div>
      <div class="qf-carte"><h3>À traiter</h3>
        <a class="qf-ligne qf-lien-ligne" href="#accueil" data-acc-activite><span>Questions de l'agent en attente</span><b class="${act.a_decider ? "qf-acc-alerte" : ""}">${act.a_decider ?? 0}</b></a>
        <a class="qf-ligne qf-lien-ligne" href="#accueil" data-acc-activite><span>Demandes à l'agent en cours</span><b>${act.en_cours ?? 0}</b></a>
        <a class="qf-ligne qf-lien-ligne" href="#accueil" data-acc-activite><span>Demandes en échec</span><b class="${act.echec ? "qf-ko-texte" : ""}">${act.echec ?? 0}</b></a>
        <a class="qf-ligne qf-lien-ligne" href="#resultats"><span>Tests échoués (toutes exécutions)</span><b class="${k.echecs ? "qf-ko-texte" : ""}">${k.echecs ?? 0}</b></a>
        <div id="qf-acc-vigies"><p class="qf-vide"><span class="qf-cb-roue" aria-hidden="true"></span> Ce qu'il faut surveiller…</p></div></div>
      <div class="qf-carte"><h3>Release notes</h3>${r ? `<div class="qf-ligne"><span>Dernière release</span><b>${esc(r.version || r.nom)}</b></div>
        <div class="qf-ligne"><span>Statut</span><span>${esc(r.statut)}</span></div><div class="qf-ligne"><span>Évolutions</span><span>${r.evolutions ?? "—"}</span></div>`
        : '<p class="qf-vide">Aucune release.</p>'}<a class="qf-lien" href="#releases">Voir les releases</a></div>
    </section>`;
  }

  function brancherAccueil() {
    document.querySelectorAll("[data-acc-plan]").forEach(a => a.addEventListener("click", () => { PL.plan = a.dataset.accPlan; }));
    document.querySelectorAll("[data-acc-activite]").forEach(a => a.addEventListener("click", ev => { ev.preventDefault(); ouvrirPanneau(true); }));  // l'Activité IA est un panneau
    const vg = $("#qf-acc-vigies");
    if (vg) api("/api/surveillance").then(v => {
      const c = v.compte, y = $("#qf-acc-vigies"), ligne = (lib, n, cls = "qf-acc-alerte") => `<a class="qf-ligne qf-lien-ligne" href="#rapports/surveillance"><span>${lib}</span><b class="${n ? cls : ""}">${n}</b></a>`;
      if (y) y.innerHTML = ligne("US prêtes à tester, sans test", c.us_pretes, "qf-ko-texte") + ligne("Exécutions et campagnes qui stagnent", c.stagnants) + ligne("Tests instables", c.instables) + ligne("Lectures de Xray / Jira à refaire", c.donnees_perimees);
    }).catch(() => { const y = $("#qf-acc-vigies"); if (y) y.innerHTML = ""; });
    const z = $("#qf-acc-couverture");
    if (!z || (S.couverture && S.couverture.carte)) return;
    api("/api/couverture/carte").then(c => { S.couverture = {carte: c, vue: "parcours", lu: Date.now()}; const y = $("#qf-acc-couverture"); if (y) y.innerHTML = gadgetCouverture(c); })
      .catch(() => { const y = $("#qf-acc-couverture"); if (y) y.innerHTML = gadgetCouverture({erreur: true}); });
  }

  /* Consommation : les tokens mesurés par l'atelier, par jour sur une période, et les soldes déclarés par fournisseur.
     Pour piloter les dépenses. Le solde restant de Claude et de Cursor n'est lu par aucune API : il se déclare. */
  const CONSO = {depuis: "", jusqu: ""};
  function periodeConso(jours) {
    CONSO.jusqu = new Date().toISOString().slice(0, 10);
    CONSO.depuis = new Date(Date.now() - jours * 86400000).toISOString().slice(0, 10);
  }
  periodeConso(30);
  const tokensFr = n => Number(n || 0).toLocaleString("fr-FR");
  /* Claude Code et Cursor côte à côte : les demandes que l'atelier leur a passées en ligne de commande. Appels toujours
     comptés ; tokens seulement quand l'agent les donne (Claude Code oui ; Cursor : « non mesurés » s'il ne les donne pas). */
  function consoAgents(ags) {
    if (!ags.length) return "";
    const maxT = Math.max(1, ...ags.map(a => a.tokens)), maxA = Math.max(1, ...ags.map(a => a.appels));
    const carte = a => {
      const mesure = a.mesures > 0, partiel = mesure && a.non_mesures > 0;
      const etiquette = !a.appels ? `<span class="qf-ca-tag">aucune demande</span>` : !mesure ? `<span class="qf-ca-tag qf-ca-tag-gris">tokens non mesurés</span>`
        : partiel ? `<span class="qf-ca-tag qf-ca-tag-orange">tokens mesurés sur ${a.mesures} / ${a.appels}</span>` : `<span class="qf-ca-tag qf-ca-tag-vert">tokens mesurés</span>`;
      return `<div class="qf-carte qf-ca qf-ca-${a.agent}"><div class="qf-ca-tete"><b>${esc(a.nom)}</b>${etiquette}</div>
        <div class="qf-ca-chiffres"><div><b>${tokensFr(a.appels)}</b><span>appels</span></div><div><b>${tokensFr(a.demandes)}</b><span>demandes</span></div>
          <div><b>${mesure ? tokensFr(a.tokens) : "—"}</b><span>tokens</span></div><div><b>${a.tokens_par_demande != null ? tokensFr(a.tokens_par_demande) : "—"}</b><span>tokens / demande</span></div>
          <div><b>${a.duree_moyenne_s != null ? dureePf(a.duree_moyenne_s) : "—"}</b><span>durée moyenne</span></div></div>
        <div class="qf-ca-jauge" title="Appels"><span>Appels</span><i style="width:${Math.round(100 * a.appels / maxA)}%"></i></div>
        <div class="qf-ca-jauge" title="Tokens mesurés"><span>Tokens</span><i style="width:${mesure ? Math.round(100 * a.tokens / maxT) : 0}%"></i></div>
        ${mesure ? `<small class="qf-vide">entrée ${tokensFr(a.tokens_entree)} · sortie ${tokensFr(a.tokens_sortie)} · lus en cache ${tokensFr(a.tokens_cache)}</small>` : ""}
        ${a.erreurs ? `<small class="qf-ko-texte">${a.erreurs} demande(s) en erreur</small>` : ""}</div>`;
    };
    return `<h3>Claude Code et Cursor</h3>
      <p class="qf-vide">Demandes que l'atelier a lancées en ligne de commande (agent sans fenêtre). À part des appels directs de l'atelier ci-dessus : jamais additionnées.
        Le travail fait directement dans l'IDE Cursor ou dans Claude Code hors atelier n'est pas compté.</p>
      <div class="qf-ca-grille">${ags.map(carte).join("")}</div>`;
  }
  async function ecranConsommation() {
    const q = `depuis=${encodeURIComponent(CONSO.depuis)}&jusqu=${encodeURIComponent(CONSO.jusqu)}`;
    const [t, sd] = await Promise.all([api(`/api/ia-pilotage/consommation?${q}`).catch(e => ({erreur: e.message})),
      api("/api/consommation/soldes").catch(() => [])]);
    if (t.erreur) return `<h1 class="qf-titre">Consommation</h1><p class="qf-erreur">${esc(t.erreur)}</p>`;
    const tot = t.totaux || {}, jours = (t.par_jour || []).slice().sort((a, b) => (a.cle < b.cle ? -1 : 1));
    const maxJ = Math.max(1, ...jours.map(x => x.tokens));
    const fourn = t.par_fournisseur || [];
    const periodes = [7, 30, 90].map(j => `<button type="button" class="qf-bouton qf-petit qf-secondaire" data-conso-jours="${j}">${j} jours</button>`).join(" ");
    return `<h1 class="qf-titre">Consommation</h1>
      <p class="qf-sous">Tokens mesurés par l'atelier, jour par jour. Choisis la période, puis déclare le solde restant de chaque fournisseur.</p>
      <div class="qf-boutons">${periodes}
        <label class="qf-vide">du <input type="date" class="qf-champ" id="qf-conso-depuis" value="${esc(CONSO.depuis)}"></label>
        <label class="qf-vide">au <input type="date" class="qf-champ" id="qf-conso-jusqu" value="${esc(CONSO.jusqu)}"></label></div>
      <div class="qf-chiffres"><div><b>${tokensFr(tot.tokens)}</b><span>tokens</span></div><div><b>${tokensFr(tot.tokens_entree)}</b><span>en entrée</span></div>
        <div><b>${tokensFr(tot.tokens_sortie)}</b><span>en sortie</span></div><div><b>${tokensFr(tot.appels)}</b><span>appels</span></div>
        <div><b>${tokensFr(tot.operations)}</b><span>opérations</span></div></div>
      ${consoAgents(t.agents || [])}
      <h3>Par jour</h3>
      ${jours.length ? `<table class="qf-table"><thead><tr><th>Jour</th><th>Appels</th><th>Tokens</th><th>Part de la période</th></tr></thead><tbody>${jours.map(x => `<tr>
        <td class="qf-mono">${esc(x.cle)}</td><td>${tokensFr(x.appels)}</td><td>${tokensFr(x.tokens)}</td>
        <td><div class="qf-barre-conso" style="width:${Math.round(100 * x.tokens / maxJ)}%"></div></td></tr>`).join("")}</tbody></table>`
        : vide("Aucun appel sur cette période.")}
      <h3>Par fournisseur</h3>
      ${fourn.length ? `<table class="qf-table"><thead><tr><th>Fournisseur</th><th>Appels</th><th>Tokens</th></tr></thead><tbody>${fourn.map(x => `<tr>
        <td>${esc(x.cle)}</td><td>${tokensFr(x.appels)}</td><td>${tokensFr(x.tokens)}</td></tr>`).join("")}</tbody></table>` : vide("Aucun fournisseur sur cette période.")}
      <h3>Soldes déclarés</h3>
      <p class="qf-vide">Le solde restant de Claude et de Cursor ne se lit dans aucune API : déclare le solde affiché dans la console du fournisseur.
        Le reste estimé retranche ce que l'atelier mesure. La consommation de Claude Code en ligne de commande et de Cursor n'y figure pas : le reste est un maximum.</p>
      ${sd.map(x => `<div class="qf-ligne"><span><b>${esc(x.fournisseur)}</b> <small class="qf-vide">déclaré ${tokensFr(x.tokens_restants_declares)} le ${esc(date(x.date_declaree))}
        · mesuré depuis : ${tokensFr(x.consomme_mesure_depuis)} · reste au plus <b>${tokensFr(x.reste_estime)}</b>${x.note ? ` · ${esc(x.note)}` : ""}</small></span></div>`).join("") || vide("Aucun solde déclaré.")}
      <form id="qf-solde-form" class="qf-boutons" style="margin-top:8px">
        <input class="qf-champ" name="fournisseur" placeholder="fournisseur (anthropic, cursor…)" required aria-label="Fournisseur">
        <input class="qf-champ" name="tokens" type="number" min="0" step="1" placeholder="tokens restants" required aria-label="Tokens restants">
        <input class="qf-champ" name="note" placeholder="note (optionnel)" aria-label="Note">
        <button class="qf-bouton qf-petit" type="submit">Déclarer le solde</button></form>`;
  }
  function brancherConsommation() {
    document.querySelectorAll("[data-conso-jours]").forEach(b => b.onclick = () => { periodeConso(+b.dataset.consoJours); afficher(); });
    const d = $("#qf-conso-depuis"), j = $("#qf-conso-jusqu");
    const maj = () => { if (d && j && d.value && j.value) { CONSO.depuis = d.value; CONSO.jusqu = j.value; afficher(); } };
    if (d) d.onchange = maj;
    if (j) j.onchange = maj;
    const f = $("#qf-solde-form");
    if (f) f.onsubmit = async e => {
      e.preventDefault();
      try { await api("/api/consommation/soldes", {method: "POST", body: {fournisseur: f.fournisseur.value.trim(), tokens_restants: Number(f.tokens.value), note: f.note.value.trim()}}); afficher(); }
      catch (err) { alert(err.message); }
    };
  }

  /* Guide : une fois activé, chaque écran montre où l'on en est dans le processus (Découvrir → Concevoir → Automatiser →
     Exécuter), ce qu'on y fait, et le bouton vers l'étape suivante. Activation gardée dans le navigateur. */
  const GUIDE_CLE = "qf-guide";
  const guideActif = () => { try { return localStorage.getItem(GUIDE_CLE) === "1"; } catch { return false; } };
  const GUIDE_ETAPES = [["Découvrir", "#parcours"], ["Concevoir", "#design"], ["Automatiser", "#automatiser"], ["Exécuter", "#execution"]];
  const GUIDE = {
    accueil: {etape: 0, titre: "Commence par un parcours", texte: "Décris ce qu'un utilisateur doit faire dans l'application : c'est le point de départ de tout le reste.", suite: ["Voir les parcours", "#parcours"]},
    parcours: {etape: 0, titre: "Tes parcours", texte: "Ajoute un parcours (cadrage), ouvre-le, puis lance une session assistée : l'agent navigue et capture les écrans.", suite: ["Ajouter un parcours", "#ajouter"]},
    ajouter: {etape: 0, titre: "Cadrer le parcours", texte: "Nom, objectif, point de départ, résultat attendu. Ensuite « Créer le parcours » ; la session de découverte se lance depuis sa page.", suite: ["Voir les parcours", "#parcours"]},
    session: {etape: 0, titre: "Session de découverte", texte: "Navigue jusqu'au résultat attendu : l'agent capture les écrans et les actions. Termine la session quand le résultat est atteint.", suite: ["Revenir au parcours", "#parcours"]},
    design: {etape: 1, titre: "Concevoir le test", texte: "Valide le modèle, les scénarios BDD et les décisions de keywords. Rien n'est validé sans toi.", suite: ["Automatiser", "#automatiser"]},
    automatiser: {etape: 2, titre: "Automatiser", texte: "Choisis les tests, puis lance l'automatisation : l'agent écrit le script et le vérifie par un run réel.", suite: ["Suivre les tests", "#tests"]},
    tests: {etape: 2, titre: "Tests automatisés", texte: "Un test vérifié par un run réel peut être validé. Un échec se rejoue, ou part en maintenance.", suite: ["Exécuter", "#execution"]},
    execution: {etape: 3, titre: "Exécuter", texte: "Lance les tests et suis les résultats.", suite: null},
    connaissance: {etape: 0, titre: "Connaissance", texte: "Décris l'application, ses règles et ses versions : les parcours et l'agent s'en servent.", suite: ["Voir les parcours", "#parcours"]}
  };
  function guideHtml(ecran) {
    const g = guideActif() && GUIDE[ecran];
    if (!g) return "";
    const etapes = GUIDE_ETAPES.map((e, i) => `<li class="${i === g.etape ? "qf-guide-ici" : i < g.etape ? "qf-guide-fait" : ""}" ${i === g.etape ? 'aria-current="step"' : ""}><span aria-hidden="true">${i < g.etape ? "✓" : i + 1}</span> ${esc(e[0])}</li>`).join("");
    return `<section class="qf-carte qf-guide" aria-label="Guide du processus"><ol class="qf-guide-etapes">${etapes}</ol>
      <h3 style="margin:8px 0 4px">${esc(g.titre)}</h3><p class="qf-vide" style="margin:0 0 8px">${esc(g.texte)}</p>
      ${g.suite ? `<a class="qf-bouton qf-petit" href="${esc(g.suite[1])}">${esc(g.suite[0])} →</a>` : ""}</section>`;
  }
  const majGuide = () => { const b = $("#qf-guide-bouton"); if (b) { b.setAttribute("aria-pressed", String(guideActif())); b.classList.toggle("qf-guide-on", guideActif()); } };
  const bGuide = $("#qf-guide-bouton");
  if (bGuide) bGuide.onclick = () => { try { localStorage.setItem(GUIDE_CLE, guideActif() ? "0" : "1"); } catch { /* navigateur sans stockage : le guide reste désactivé */ } majGuide(); afficher(); };
  majGuide();

  const ECRANS = {
    consommation: () => ecranConsommation(),
    chatbot: arg => ecranChatbot(arg),
    accueil: () => `<h1 class="qf-titre">Accueil</h1><p class="qf-sous">Sur quoi travailles-tu ? Clique sur l'application pour démarrer une nouvelle demande.</p>
      <div class="qf-scene">${bulle(false)}</div>${cartesAccueil()}`,
    voies: () => `<a class="qf-retour" href="#accueil">← Retour</a><div class="qf-scene">${bulle(true)}
      <div class="qf-voies" id="qf-voies">
        <a class="qf-voie qf-concevoir" href="#concevoir"><span aria-hidden="true">✎</span><b>Concevoir</b><span>Comprendre l'application et construire les parcours de test.</span></a>
        <a class="qf-voie qf-automatiser" href="#automatiser"><span aria-hidden="true">&lt;/&gt;</span><b>Automatiser</b><span>Transformer une référence en test automatisé.</span></a>
        <a class="qf-voie qf-executer" href="#executer"><span aria-hidden="true">▶</span><b>Exécuter</b><span>Lancer des tests, un Test Plan ou un parcours, avec ses jeux de données.</span></a>
      </div></div>`,
    executer: ecranExecuter,
    agent: ecranAgent,
    concevoir: () => `<a class="qf-retour" href="#voies">← Retour</a><h1 class="qf-titre">Concevoir</h1><p class="qf-sous">Que veux-tu faire ?</p>
      <div class="qf-actions">
        <a class="qf-action" href="#ajouter"><span class="qf-ico-action" aria-hidden="true">⊕</span><div><b>Ajouter un parcours</b>
          <span>Session de test manuel assistée par l'IA : elle capture écrans, actions et transitions, enrichit le Knowledge Graph et propose les scénarios BDD et les jeux de données.</span></div></a>
        <a class="qf-action" href="#us"><span class="qf-ico-action" aria-hidden="true">☰</span><div><b>Concevoir depuis les User Stories</b>
          <span>Les US de tes squads, par sprint ou par recherche (clé, titre) : testabilité, cas de test proposés, validés puis publiés dans Xray.</span></div></a>
        <a class="qf-action" href="#parcours"><span class="qf-ico-action" aria-hidden="true">▢</span><div><b>Consulter les parcours</b>
          <span>Parcours déjà conçus, avec leurs scénarios BDD, jeux de données, écrans et tests associés.</span></div></a>
      </div>`,
    parcours: ecranParcours,
    ajouter: ecranAjouter,
    session: ecranSession,
    automatiser: ecranAutomatiser,
    us: ecranUs,
    automatisation: ecranSuiviAutomatisation,
    execution: ecranExecution,
    releases: ecranReleases,
    graphe: ecranGraphe,
    direct: ecranDirect,
    couverture: ecranCouverture,
    parametres: ecranParametres,
    tests: ecranTests,
    design: ecranDesign,
    connaissance: ecranConnaissance,
    plans: ecranPlans,
    resultats: ecranResultats,
    rapports: ecranRapports,
    alertes: ecranAlertes,
    hypotheses: ecranHypotheses,
  };

  /* ------------------------------------------------------------------ Hypothèses : à trancher, parcours par parcours
     Les hypothèses du modèle MBT de chaque parcours (transitions et règles supposées) : ✓ c'est le comportement attendu,
     ✗ non. Mêmes éléments que l'onglet Modèle (MBT) : une décision prise ici y est déjà, et dans les cas de test proposés. */
  async function majCompteurHypotheses() {
    const r = await api("/api/qaflow/hypotheses").catch(() => null), b = $("#qf-hypotheses-n");
    if (r && b) { b.hidden = !r.total; b.textContent = r.total; }
    return r;
  }
  async function ecranHypotheses() {
    const r = await majCompteurHypotheses() || {parcours: [], total: 0};
    return `<h1 class="qf-titre">Hypothèses à trancher</h1>
      <p class="qf-sous">Ce que le modèle de chaque parcours suppose sans l'avoir vu ni lu dans une exigence. ✓ : c'est le comportement attendu
        (les étapes des cas de test deviennent sûres). ✗ : non (le MBT ne le propose plus). ${r.total ? `<b>${r.total}</b> à trancher sur ${r.parcours.length} parcours.` : ""}</p>
      ${r.parcours.length ? r.parcours.map(p => `<section class="qf-carte" style="margin-bottom:12px">
          <div class="qf-tache-tete"><h3 style="margin:0">${esc(p.nom)} <span class="qf-statut qf-attente">${p.points.length}</span></h3>
            <a class="qf-lien" href="#parcours/${encodeURIComponent(p.id)}/mbt">Modèle du parcours ↗</a></div>
          ${hypothesesCompteRendu(p).replace(/<h4[\s\S]*?<\/h4>/, "")}</section>`).join("")
        : vide("Aucune hypothèse en attente : tout ce que les modèles supposent a été tranché.")}`;
  }

  /* ------------------------------------------------------------------ Alertes : uniquement les bugs possibles */
  async function majCompteurAlertes(force) {
    if (!force && S.alertesT && Date.now() - S.alertesT < 60000) return;  // calcul complet : au plus une fois par minute
    S.alertesT = Date.now();
    const r = await api("/api/qaflow/alertes/compteur").catch(() => null), b = $("#qf-alertes-n");
    if (r && b) { b.hidden = !r.a_traiter; b.textContent = r.a_traiter; }
  }

  async function ecranAlertes() {
    const r = await api(`/api/qaflow/alertes${S.alertesNormales ? "?normales=true" : ""}`);
    const carte = a => {
      const dec = (a.decision || {}).decision || "";
      return `<article class="qf-alerte-carte qf-alerte-${esc(a.source)} ${dec ? "qf-alerte-" + esc(dec) : ""}" data-alerte="${esc(a.id)}">
        <div class="qf-tache-tete"><span class="qf-alerte-source">${esc(a.source_libelle)}</span>
          ${dec ? `<span class="qf-statut ${dec === "bug" ? "qf-ko" : dec === "a_revoir" ? "qf-attente" : ""}">${esc(r.decisions[dec])}</span>` : '<span class="qf-statut qf-ko">à trancher</span>'}</div>
        <h3>${esc(a.titre)}</h3>
        ${a.detail ? `<p class="qf-alerte-detail">${esc(a.detail)}</p>` : ""}
        <p class="qf-vide" style="margin:4px 0">${[a.ecran && "écran : " + esc(a.ecran), a.module && "module : " + esc(a.module), a.date && esc(date(a.date))].filter(Boolean).join(" · ")}
          ${(a.preuves || []).length ? `<br>preuve : ${a.preuves.map(esc).join(" · ")}` : ""}
          ${lienQaflow(a.lien) ? ` · <a class="qf-lien" href="${esc(lienQaflow(a.lien))}">voir</a>` : ""}</p>
        ${dec ? `<p class="qf-vide" style="margin:4px 0">${esc(r.decisions[dec])} par ${esc(a.decision.par)} · ${esc(date(a.decision.date))}${a.decision.commentaire ? " — « " + esc(a.decision.commentaire) + " »" : ""}
            <button type="button" class="qf-lien-bouton" data-alerte-rouvrir="${esc(a.id)}">rouvrir</button></p>` : ""}
        <div class="qf-boutons">
          <button type="button" class="qf-bouton qf-petit qf-alerte-bug" data-alerte-decider="bug" ${dec === "bug" ? "disabled" : ""}>C'est un bug</button>
          <button type="button" class="qf-bouton qf-petit qf-secondaire" data-alerte-decider="normal">Comportement normal</button>
          <button type="button" class="qf-bouton qf-petit qf-secondaire" data-alerte-decider="a_revoir" ${dec === "a_revoir" ? "disabled" : ""}>À revoir</button>
          ${dec === "bug" ? `<button type="button" class="qf-lien-bouton" data-alerte-copier title="Titre, écran, constat et preuve, prêts à coller dans une anomalie Jira">Copier pour une anomalie</button>` : ""}</div>
        <p class="qf-erreur" data-erreur hidden></p></article>`;
    };
    return `<h1 class="qf-titre">Alertes</h1>
      <p class="qf-sous">Uniquement les bugs possibles : règles contredites par l'observation, constats d'anomalie, échecs dus à l'application.
        Tu tranches chacune : bug, comportement normal (elle sort de la liste) ou à revoir.</p>
      <div class="qf-chiffres" style="margin-bottom:12px"><span><b>${r.a_traiter}</b> à trancher</span><span><b>${r.bugs}</b> bug(s) confirmé(s)</span>
        <label class="qf-case" style="margin-left:auto"><input type="checkbox" id="qf-alertes-normales" ${S.alertesNormales ? "checked" : ""}> afficher aussi les comportements normaux</label></div>
      ${r.alertes.length ? `<div class="qf-alertes-liste">${r.alertes.map(carte).join("")}</div>`
        : vide("Aucune alerte : aucune règle contredite, aucun constat d'anomalie, aucun échec dû à l'application.")}`;
  }

  function brancherAlertes() {
    majCompteurAlertes(true);
    const n = $("#qf-alertes-normales");
    if (n) n.onchange = () => { S.alertesNormales = n.checked; afficher(); };
    document.querySelectorAll("[data-alerte]").forEach(c => {
      const id = c.dataset.alerte, err = c.querySelector("[data-erreur]");
      const envoyer = async corps => {
        err.hidden = true;
        try { await api("/api/qaflow/alertes/decider", {method: "POST", body: {id, ...corps}}); afficher(); }
        catch (e) { err.textContent = e.message; err.hidden = false; }
      };
      c.querySelectorAll("[data-alerte-decider]").forEach(b => b.onclick = () => {
        const decision = b.dataset.alerteDecider;
        const commentaire = decision === "normal" ? prompt("Pourquoi est-ce le comportement voulu ? (facultatif)", "") : "";
        if (commentaire === null) return;
        envoyer({decision, commentaire});
      });
      const ro = c.querySelector("[data-alerte-rouvrir]");
      if (ro) ro.onclick = () => envoyer({rouvrir: true});
      const cp = c.querySelector("[data-alerte-copier]");
      if (cp) cp.onclick = async () => {
        const t = [c.querySelector("h3").textContent, c.querySelector(".qf-alerte-detail")?.textContent || "",
          c.querySelector(".qf-vide")?.textContent.replace(/\s+/g, " ").trim() || ""].filter(Boolean).join("\n");
        try { await navigator.clipboard.writeText(t); cp.textContent = "Copié ✓"; } catch { prompt("Copie ce texte :", t); }
      };
    });
  }

  /* ------------------------------------------------------------------ Q1 : parcours */
  const STATUT_METIER = {"À faire": "", "En cours": "qf-cours", "À valider": "qf-attente", "Validé": "qf-ok"};
  const metier = s => `<span class="qf-statut ${STATUT_METIER[s] ?? ""}">${esc(s)}</span>`;
  const notion = (ok, oui, non) => `<span class="qf-notion ${ok ? "qf-notion-ok" : ""}" title="${esc(ok ? oui : non)}">${ok ? "✓" : "○"} ${esc(oui)}</span>`;
  const notions = n => `<span class="qf-notions">${notion(n.genere, "Généré", "Pas encore généré")}${notion(n.execute, "Exécuté", "Jamais exécuté en run réel")}${notion(n.valide_qa, "Validé QA", "Pas encore validé par la QA")}</span>`;
  const vide = (t) => `<p class="qf-vide">${esc(t)}</p>`;

  async function ecranParcours(arg) {
    if (arg) return ecranEspace(arg);
    const l = await api("/api/qaflow/parcours");
    const filtre = S.filtreParcours || "";
    const comptes = Object.fromEntries(Object.keys(STATUT_METIER).map(s => [s, l.filter(p => p.statut === s).length]));
    const vus = l.filter(p => !filtre || p.statut === filtre);
    return `<a class="qf-retour" href="#concevoir">← Retour</a><div class="qf-tete-ecran"><div><h1 class="qf-titre">Parcours</h1>
        <p class="qf-sous">${l.length} parcours conçu(s) pour cette application.</p></div><a class="qf-bouton" href="#ajouter">⊕ Ajouter un parcours</a></div>
      <div class="qf-filtres" role="group" aria-label="Filtrer par statut">
        <button class="qf-filtre" data-filtre="" aria-pressed="${!filtre}">Tous <b>${l.length}</b></button>
        ${Object.keys(STATUT_METIER).map(s => `<button class="qf-filtre" data-filtre="${esc(s)}" aria-pressed="${filtre === s}">${esc(s)} <b>${comptes[s]}</b></button>`).join("")}</div>
      ${vus.length ? `<div class="qf-liste">${vus.map(p => `<div class="qf-parcours-bloc"><a class="qf-parcours" href="#parcours/${encodeURIComponent(p.id)}">
          <div class="qf-tache-tete"><b>${esc(p.nom)}</b>${metier(p.statut)}</div>
          ${p.objectif ? `<p>${esc(p.objectif)}</p>` : ""}
          <div class="qf-faits"><span>${p.ecrans} écran(s)</span><span>BDD : ${p.bdd.valides} validé(s) sur ${p.bdd.total}</span>
            <span class="qf-compte-tests"><b>${p.tests.total ?? p.bdd.total}</b> test(s) · <b>${p.tests.automatises ?? p.tests.generes}</b> automatisé(s)${p.tests.en_echec ? ` · <span class="qf-ko-texte">${p.tests.en_echec} en échec</span>` : ""}</span>
            <span>${p.tests.executes} exécuté(s) · ${p.tests.valides_qa} validé(s) QA</span>
            ${p.plateforme ? `<span>${esc(p.plateforme)}${p.environnement ? " · " + esc(p.environnement) : ""}</span>` : ""}</div></a>
          ${actionParcours(p) ? `<div class="qf-cta">${boutonAction(actionParcours(p))}</div>` : ""}</div>`).join("")}</div>`
        : vide(l.length ? "Aucun parcours avec ce statut." : "Aucun parcours pour l'instant : ajoutes-en un.")}`;
  }

  const ONGLETS = [["apercu", "Aperçu"], ["ecrans", "Écrans"], ["scenarios", "Scénarios et tests"], ["jdd", "Jeux de données"], ["mbt", "Modèle (MBT)"],
    ["sessions", "Sessions"], ["historique", "Historique"]];

  function ongletJdd(p) {
    const j = p.jdd || {}, prof = j.profil;
    const jeux = (j.jeux || []).length ? (j.jeux || []).map(x => `<div class="qf-scenario"><div class="qf-tache-tete"><b class="qf-mono">JDD_${esc(x.jeu)}</b>${metier(x.statut)}</div>
        <p class="qf-vide">${x.statut === "Validé" ? `${x.champs.length} champ(s) : ${esc(x.champs.join(", ") || "—")}` : `absent de ${esc(j.fichier)} : à créer`}${x.variantes.length ? ` · variantes : ${esc(x.variantes.join(", "))}` : ""}</p>
        <p class="qf-vide">Utilisé par : ${esc(x.scenarios.join(", "))}</p></div>`).join("") : vide("Aucun jeu de données référencé par les scénarios du parcours.");
    const sans = (j.sans_jeu || []).length ? `<ul class="qf-alertes">${j.sans_jeu.map(s => `<li>${esc(s.titre || s.cle)} consomme une donnée sans jeu de données.</li>`).join("")}</ul>` : "";
    const prop = (j.proposees || []).length ? (j.proposees || []).map(x => `<div class="qf-ligne"><span><b class="qf-mono">${esc(x.cle)}</b> ${esc(x.nom || "")}<br><small class="qf-vide">${esc(x.description || x.type)}${x.par ? " · proposée par " + esc(x.par) : ""}</small></span>
        <span class="qf-boutons"><span class="qf-mono">${esc(x.valeur ?? "")}</span><button class="qf-bouton qf-petit" data-confirmer="${esc(x.cle)}">Confirmer</button></span></div>`).join("")
      : vide("Aucune donnée proposée en attente.");
    const profil = prof ? `<p class="qf-vide">Profil « ${esc(prof.profil)} » : ${prof.pretes.length} variable(s) prête(s), ${prof.bloquees.length} sans valeur.</p>
        ${prof.bloquees.length ? `<ul class="qf-alertes">${prof.bloquees.map(b => `<li>${esc(b.cle)}${b.raison ? " : " + esc(b.raison) : ""}</li>`).join("")}</ul>` : ""}`
      : vide("Aucun profil de données choisi pour ce parcours.");
    const vars = (j.variables || []).length ? `<table class="qf-table"><thead><tr><th>Donnée</th><th>Valeur${prof ? ` (profil ${esc(prof.profil)})` : ""}</th><th>Statut</th><th></th></tr></thead><tbody>
        ${j.variables.map(v => `<tr><td><b class="qf-mono">${esc(v.cle)}</b><br><small class="qf-vide">${esc(v.nom)}${v.attendu ? " · valeur attendue" : ""}</small></td>
          <td><input class="qf-champ" data-valeur="${esc(v.cle)}" data-profil="${esc(v.profil)}" type="${v.secret ? "password" : "text"}" value="${v.secret ? "" : esc(v.valeur ?? "")}"
            placeholder="${v.secret ? "•••• (secret : saisir pour remplacer)" : "à renseigner"}" autocomplete="off" aria-label="Valeur de ${esc(v.cle)}"></td>
          <td>${metier(v.statut)}</td><td class="qf-boutons"><button class="qf-bouton qf-petit qf-secondaire" data-enregistrer="${esc(v.cle)}">Enregistrer</button>
            <button class="qf-bouton qf-petit qf-secondaire" data-retirer-donnee="${esc(v.cle)}" title="Retirer du parcours (la donnée reste au catalogue)">Retirer</button></td></tr>`).join("")}</tbody></table>`
      : vide("Aucune donnée encore : ajoute-la ci-dessous, ou saisis-la pendant une session (mode « Saisir » sur l'écran).");
    const jp = j.jeu_du_parcours || {};
    const jeuTest = jp.jeu ? `<p class="qf-vide">Jeu de données du test : <b class="qf-mono">JDD_${esc(jp.jeu)}</b> dans ${esc(j.fichier)} —
        ${jp.present ? `${jp.champs.length} champ(s), mis à jour à chaque saisie ou modification` : "pas encore écrit (une donnée sans valeur l'en empêche)"}.</p>` : "";
    const ajout = `<form class="qf-form qf-ajout-donnee" id="qf-ajout-donnee" data-pid="${esc(p.id)}">
        <div class="qf-modes" role="radiogroup" aria-label="Donnée à ajouter">
          <label class="qf-mode-radio"><input type="radio" name="origine" value="nouvelle" checked> Nouvelle donnée</label>
          <label class="qf-mode-radio"><input type="radio" name="origine" value="existante"> Donnée existante du catalogue</label></div>
        <div class="qf-ligne-form" data-origine="nouvelle"><input class="qf-champ qf-mono" name="cle" placeholder="CLE (ex. MONTANT_VIREMENT)" pattern="[A-Za-z0-9_]{1,60}">
          <input class="qf-champ" name="nom" placeholder="Nom lisible"><input class="qf-champ" name="valeur" placeholder="Valeur" autocomplete="off">
          <label class="qf-case"><input type="checkbox" name="secret"> secret</label></div>
        <div class="qf-ligne-form" data-origine="existante" hidden><input class="qf-champ" name="recherche" placeholder="Chercher (donnée, jeu, champ)">
          <select class="qf-champ" name="existante"><option value="">—</option></select></div>
        <button class="qf-bouton qf-petit">Ajouter au parcours</button></form>`;
    const c = j.consignes || {saisies: [], assertions: []};
    const consignes = (c.saisies.length || c.assertions.length) ? `
        ${c.saisies.map(x => `<div class="qf-ligne"><span>Saisie · <b>${esc(x.champ)}</b> ← donnée <span class="qf-mono">${esc(x.variable)}</span><br><small class="qf-vide">${esc(x.session)} · ${esc(date(x.date))}</small></span>
          <button class="qf-bouton qf-petit qf-secondaire" data-retirer="saisies|${esc(x.session)}|${x.index}">Retirer</button></div>`).join("")}
        ${c.assertions.map(x => `<div class="qf-ligne"><span>Vérification · <b>${esc(x.element)}</b> ${x.mode === "texte" ? `affiche la donnée <span class="qf-mono">${esc(x.variable)}</span>` : "est affiché"}<br><small class="qf-vide">${esc(x.session)} · ${esc(date(x.date))}</small></span>
          <span class="qf-boutons"><select class="qf-champ" data-mode-assertion="${esc(x.session)}|${x.index}" aria-label="Type de vérification">
            <option value="texte" ${x.mode === "texte" ? "selected" : ""} ${x.variable ? "" : "disabled"}>affiche le texte</option><option value="visible" ${x.mode === "visible" ? "selected" : ""}>est affiché</option></select>
            <button class="qf-bouton qf-petit qf-secondaire" data-retirer="assertions|${esc(x.session)}|${x.index}">Retirer</button></span></div>`).join("")}`
      : vide("Aucune saisie ni vérification faite depuis l'écran.");
    return `<div class="qf-carte" style="margin-bottom:14px"><h3>Données du parcours</h3>${jeuTest}${vars}${ajout}<p class="qf-erreur" id="qf-erreur" role="alert" hidden></p></div>
      <div class="qf-carte" style="margin-bottom:14px"><h3>Saisies et vérifications des sessions</h3>${consignes}
        <p class="qf-note">Le prochain scénario BDD généré depuis une session reprend ses saisies (« je renseigne … avec la donnée … ») et ses vérifications (« Alors … »), corrigées ou retirées ici.</p></div>
      <div class="qf-grille2"><div class="qf-carte"><h3>Jeux des scénarios · ${esc(j.environnement || "")}</h3>${jeux}${sans}</div>
      <div class="qf-carte"><h3>Données proposées par l'IA</h3>${prop}<h3 style="margin-top:14px">Profil de données de la session</h3>${profil}</div></div>
      <p class="qf-note">Les valeurs secrètes ne sont jamais affichées. Un jeu « À faire » se crée dans ${esc(j.fichier || "data/jdd")} ; une donnée proposée devient utilisable une fois confirmée.</p>`;
  }

  /* ------------------------------------------------------------------ session assistée en direct (étapes 2 à 5) */
  const duree = s => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  const etapesAjout = n => `<ol class="qf-etapes">${ETAPES_AJOUT.map((e, i) => `<li ${i === n ? 'aria-current="step"' : ""} class="${i < n ? "qf-fait" : ""}">${esc(e)}</li>`).join("")}</ol>`;

  async function ecranSession(arg) {
    const [pid, sid] = (arg || "").split("/");
    if (!pid) return `<a class="qf-retour" href="#parcours">← Parcours</a>${vide("Parcours non précisé.")}`;
    const p = await api(`/api/qaflow/parcours/${encodeURIComponent(pid)}`);
    const active = sid || p.session_active;
    const entete = `<a class="qf-retour" href="#parcours/${encodeURIComponent(p.id)}">← ${esc(p.nom)}</a><h1 class="qf-titre">Session assistée · ${esc(p.nom)}</h1>`;
    if (active) {
      const s = await api(`/api/qaflow/session/${encodeURIComponent(active)}`);
      if (s.statut === "Terminée") {
        const b = await api(`/api/qaflow/fin-discovery/${encodeURIComponent(s.id)}`).catch(() => null);
        return entete + (b ? finDiscovery(p, s, b) : sessionTerminee(p, s));
      }
      const predef = await api("/api/discovery/etapes-predefinies").catch(() => []);
      return entete + sessionDirect(p, s, predef);
    }
    const [cfg, devs] = await Promise.all([api("/api/config").catch(() => ({})), p.plateforme === "web" ? null : api("/api/devices").catch(() => null)]);
    const appareils = devs ? (p.plateforme === "ios" ? [...(devs.ios_simulateurs || []).map(d => d.udid), ...(devs.ios_physiques || [])] : (devs.android || []).map(d => d.udid)) : [];
    const cible = p.plateforme === "web"
      ? `<label>Adresse de départ *<input name="url" required value="${esc(((cfg.apps || {}).web || {}).url || "")}" placeholder="https://recette.exemple/"></label>
         <p class="qf-vide">Le navigateur s'ouvre dans sa propre fenêtre : c'est là que tu navigues, en grand. Tes clics et tes saisies sont captés ici.</p>`
      : `<label>Appareil *<select name="udid" required>${appareils.map(u => `<option>${esc(u)}</option>`).join("") || '<option value="">Aucun appareil détecté</option>'}</select></label>`;
    if (p.pilote && p.pilote !== "moi" && p.plateforme !== "web") return entete + etapesAjout(1) + carteDerouleIa(p, appareils);
    return entete + etapesAjout(1) + `<p class="qf-sous">Tu testes l'application normalement ; l'IA capture écrans, actions et transitions et enrichit le Knowledge Graph.</p>
      <form class="qf-form" id="qf-form-session">
        <div class="qf-carte"><h3>Cible</h3><p class="qf-vide">${esc(p.plateforme || "plateforme à choisir dans le cadrage")}${p.environnement ? " · " + esc(p.environnement) : ""}${p.profil_donnees ? " · données : " + esc(p.profil_donnees) : ""}</p>${cible}</div>
        <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p>
        <div class="qf-boutons"><button class="qf-bouton" type="submit" ${p.plateforme ? "" : "disabled"}>Démarrer la session</button></div>
      </form>`;
  }

  /* L'IA navigue : ce qu'elle va faire (rejoindre le point de départ, avancer jusqu'à la condition d'arrêt), puis la demande
     part à l'agent. QAFlow ne prend pas le téléphone (un seul pilote) : il suit la session que l'agent ouvre. */
  function carteDerouleIa(p, appareils) {
    const a = p.acces_depart || {}, ctl = p.controles || {bloquants: [], avertissements: []};
    const agent = ((S.accueil || {}).agent || {}).nom || "l'agent";
    const trajet = a.ecran ? (a.trouve && (a.etapes || []).length
      ? `${esc(a.depuis)} → ${a.etapes.map(x => esc(x.vers)).join(" → ")}` : esc(a.nom)) : esc(p.point_depart || "écran d'ouverture");
    return `<form class="qf-form" id="qf-form-deroule-ia" data-pid="${esc(p.id)}" data-plateforme="${esc(p.plateforme)}" style="max-width:none">
      <div class="qf-carte"><h3>${esc((p.pilotes || {})[p.pilote] || "L'IA navigue")} · ${esc(agent)}</h3>
        <ol class="qf-plan-ia">
          <li><b>Rejoindre le point de départ</b> « ${esc(a.nom || p.point_depart || "—")} » : ${trajet}<br><small class="qf-vide">${esc(a.note || "")}</small>${etapesConnues(a)}</li>
          <li><b>Dérouler le parcours</b> vers le résultat attendu, en restant dans le parcours ; saisies par les données du profil${p.profil_donnees ? " « " + esc(p.profil_donnees) + " »" : ""}.
            ${p.pilote === "ia_confirme" ? "<br><small class=\"qf-vide\">Chaque toucher et chaque saisie t'est proposé ici : Confirmer ou Refuser.</small>" : ""}</li>
          <li><b>S'arrêter</b> dès que : « ${esc(p.resultat_attendu || "—")} » — vérifié à l'écran (assertion du scénario), puis fin de session.</li></ol>
        ${ctl.bloquants.length ? `<ul class="qf-alertes qf-erreur">${ctl.bloquants.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
        ${ctl.avertissements.length ? `<ul class="qf-alertes">${ctl.avertissements.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
        <label>Appareil *<select name="appareil" required>${appareils.map(u => `<option>${esc(u)}</option>`).join("") || '<option value="">Aucun appareil détecté</option>'}</select></label>
        <p class="qf-vide">Changer qui navigue, le point de départ ou le résultat attendu : <a class="qf-lien" href="#parcours/${encodeURIComponent(p.id)}">fiche du parcours</a>.</p></div>
      <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p>
      <div class="qf-boutons"><button class="qf-bouton" type="submit" ${ctl.bloquants.length || !appareils.length ? "disabled" : ""}>Confier le déroulé à ${esc(agent)}</button></div>
      <p class="qf-vide" id="qf-deroule-etat" role="status"></p></form>`;
  }

  function brancherDerouleIa() {
    const f = $("#qf-form-deroule-ia");
    if (!f) return;
    const pid = f.dataset.pid;
    f.onsubmit = async e => {
      e.preventDefault(); erreur("");
      const b = f.querySelector("button[type=submit]"); b.disabled = true;
      try {
        const r = await api(`/api/qaflow/parcours/${encodeURIComponent(pid)}/deroule/ia`, {method: "POST",
          body: {appareil: f.appareil.value, plateforme: f.dataset.plateforme}});
        const etat = $("#qf-deroule-etat");
        etat.textContent = `Demande ${r.demande} envoyée à ${r.agent} (${r.mode === "cli" ? "lancé en ligne de commande" : "dans sa boîte"}). En attente de l'ouverture de la session…`;
        ouvrirPanneau(true);
        clearInterval(S.minuteur);
        S.minuteur = setInterval(async () => {  // la session ouverte par l'agent : on bascule sur le suivi en direct
          const p = await api(`/api/qaflow/parcours/${encodeURIComponent(pid)}`).catch(() => null);
          if (p && p.session_active && location.hash.startsWith("#session/")) {
            clearInterval(S.minuteur);
            location.hash = `#session/${encodeURIComponent(pid)}/${encodeURIComponent(p.session_active)}`;
          }
        }, 3000);
      } catch (err) { erreur(err.message); b.disabled = false; }
    };
  }

  const cartePredefinies = l => (l || []).length ? `<div class="qf-carte"><h3>Étapes prédéfinies · SMS par adb</h3>
      <div class="qf-boutons">${l.map(x => `<button type="button" class="qf-bouton qf-petit qf-secondaire" data-predef="${esc(x.id)}" data-champ="${x.champ ? 1 : ""}"
        title="${esc(x.disponible ? x.aide : x.raison)}" ${x.disponible ? "" : "disabled"}>${esc(x.libelle)}</button>`).join("")}</div>
      <p class="qf-vide" id="qf-predef-etat">${l.some(x => x.disponible) ? "« Préparer la réception » juste avant l'action qui envoie le SMS. Chaque étape est reprise dans le scénario BDD et rejouée par le test automatisé."
        : esc(l[0].raison)}</p></div>` : "";

  function sessionComplete(p, s, predef) {
    return etapesAjout(2) + `<div class="qf-direct">
      <div class="qf-miroir" id="qf-miroir" data-sid="${esc(s.id)}" data-pid="${esc(p.id)}" data-appareil="${esc(s.device || "")}" data-lecture="${s.pilote_ici === false ? 1 : ""}"><span class="qf-vide">Connexion à l'écran…</span></div>
      <div class="qf-panneau-direct">
        <div class="qf-carte"><div class="qf-tache-tete"><b>${s.statut === "En pause" ? "Session en pause" : "Session en cours"}</b><span class="qf-chrono" id="qf-chrono">${duree(s.duree_s)}</span></div>
          ${s.pilote && s.pilote !== "moi" ? `<p class="qf-vide" style="margin:4px 0">${esc((p.pilotes || {})[s.pilote] || "L'IA navigue")}${s.resultat_attendu ? ` · s'arrête sur : « ${esc(s.resultat_attendu)} »` : ""}</p>` : ""}
          <div class="qf-chiffres qf-compteurs" id="qf-compteurs">${compteurs(s.compteurs)}</div></div>
        <div id="qf-attente" aria-live="assertive">${carteAttente(s)}</div>
        <div class="qf-carte"><div class="qf-modes" role="radiogroup" aria-label="Ce que fait un clic sur l'écran">
            ${Object.entries(MODES_MIROIR).map(([k, [l]]) => `<button type="button" role="radio" class="qf-mode" data-mode="${k}" aria-checked="${S.modeMiroir === k}">${l}</button>`).join("")}</div>
          <p class="qf-vide" id="qf-mode-aide">${(MODES_MIROIR[S.modeMiroir] || MODES_MIROIR.naviguer)[1]}</p><div id="qf-element"></div></div>
        <div class="qf-carte qf-compagnon" id="qf-compagnon" aria-live="polite"><h3>Pour compléter le parcours</h3><p class="qf-vide">Lecture de l'écran…</p></div>
        ${s.pilote_ici === false ? "" : `<div id="qf-parallele" data-sid="${esc(s.id)}"></div>`}
        ${cartePredefinies(predef)}
        <div class="qf-boutons">
          <button class="qf-bouton qf-secondaire" data-session="${s.statut === "En pause" ? "demarrer" : "pause"}">${s.statut === "En pause" ? "Reprendre" : "Pause"}</button>
          <button class="qf-bouton" data-session="arreter">Terminer et capturer</button></div>
        <form class="qf-annoter" id="qf-annoter"><input name="texte" maxlength="500" placeholder="Annoter l'étape en cours (ex. message d'erreur attendu)" aria-label="Annotation">
          <label class="qf-case"><input type="checkbox" name="sensible"> étape sensible</label><button class="qf-bouton qf-secondaire qf-petit">Annoter</button></form>
        <div class="qf-carte"><h3>Capturé en direct</h3><div id="qf-evenements">${evenements(s.evenements)}</div></div>
      </div></div>`;
  }

  /* Enregistrement simple (session web, l'automaticien navigue) : il teste dans la fenêtre du navigateur, QAFlow montre
     seulement l'état, ce qui est capté et deux boutons. Le miroir et les outils fins restent disponibles, repliés. */
  function sessionDirect(p, s, predef) {
    const simple = p.plateforme === "web" && (!s.pilote || s.pilote === "moi") && s.pilote_ici !== false;
    if (!simple) return sessionComplete(p, s, predef);
    const pause = s.statut === "En pause";
    return etapesAjout(2) + `<div class="qf-record">
      <div class="qf-carte qf-record-tete">
        <div class="qf-tache-tete"><b><i class="qf-rec-point ${pause ? "qf-rec-pause" : ""}" aria-hidden="true"></i>${pause ? "Enregistrement en pause" : "Enregistrement en cours"}</b><span class="qf-chrono" id="qf-chrono">${duree(s.duree_s)}</span></div>
        <p class="qf-record-aide">Navigue dans la <b>fenêtre du navigateur</b> : chaque clic et chaque saisie s'enregistre ici.
          Pour vérifier qu'un élément est bien affiché : <kbd>Alt</kbd> + clic dessus.</p>
        <div class="qf-chiffres qf-compteurs" id="qf-compteurs">${compteurs(s.compteurs)}</div>
        <div class="qf-boutons" style="margin-top:12px">
          <button class="qf-bouton" data-session="arreter">■ Terminer et capturer</button>
          <button class="qf-bouton qf-secondaire" data-session="${pause ? "demarrer" : "pause"}">${pause ? "▶ Reprendre" : "⏸ Pause"}</button></div></div>
      <div id="qf-attente" aria-live="assertive">${carteAttente(s)}</div>
      <div class="qf-carte"><h3>Capturé en direct</h3><div id="qf-evenements">${evenements(s.evenements)}</div></div>
      <details class="qf-carte qf-record-avance" id="qf-record-avance" ${S.recordAvance ? "open" : ""}><summary>Outils avancés — miroir de l'écran, donnée du catalogue, annotation, étapes prédéfinies</summary>
        <div class="qf-direct qf-direct-large" style="margin-top:12px">
          <div class="qf-miroir" id="qf-miroir" data-sid="${esc(s.id)}" data-pid="${esc(p.id)}" data-appareil="${esc(s.device || "")}" data-lecture=""><span class="qf-vide">Connexion à l'écran…</span></div>
          <div class="qf-panneau-direct">
            <div class="qf-carte"><div class="qf-modes" role="radiogroup" aria-label="Ce que fait un clic sur l'écran">
                ${Object.entries(MODES_MIROIR).map(([k, [l]]) => `<button type="button" role="radio" class="qf-mode" data-mode="${k}" aria-checked="${S.modeMiroir === k}">${l}</button>`).join("")}</div>
              <p class="qf-vide" id="qf-mode-aide">${(MODES_MIROIR[S.modeMiroir] || MODES_MIROIR.naviguer)[1]}</p><div id="qf-element"></div></div>
            <div class="qf-carte qf-compagnon" id="qf-compagnon" aria-live="polite"><h3>Pour compléter le parcours</h3><p class="qf-vide">Lecture de l'écran…</p></div>
            <div id="qf-parallele" data-sid="${esc(s.id)}"></div>
            ${cartePredefinies(predef)}
            <form class="qf-annoter" id="qf-annoter"><input name="texte" maxlength="500" placeholder="Annoter l'étape en cours (ex. message d'erreur attendu)" aria-label="Annotation">
              <label class="qf-case"><input type="checkbox" name="sensible"> étape sensible</label><button class="qf-bouton qf-secondaire qf-petit">Annoter</button></form>
          </div></div></details></div>`;
  }

  const compteurs = c => [["ecrans", "écrans"], ["nouveaux_ecrans", "nouveaux"], ["actions", "actions"], ["transitions", "transitions"], ["annotations", "annotations"]]
    .map(([k, l]) => `<div><b>${c[k] ?? 0}</b><span>${l}</span></div>`).join("");
  const EVENEMENT = {demarrage: "Session démarrée", reprise: "Session reprise", pause: "Session en pause", arret: "Session terminée",
    session_creee: "Session préparée", annotation: "Annotation", sensible: "Étape sensible", assertion: "Vérification", predefinie: "Étape prédéfinie", ecran: "Écran", transition: "Transition", action: "Action",
    a_confirmer: "À confirmer", confirmation: "Confirmé", refus: "Refusé"};
  const lisible = e => {  // « type_text {"locator":…,"text":"{{var:X}}"} » → « Saisie : donnée X »
    const m = /^(\w+) (\{.*\})$/.exec(e.detail || "");
    if (e.type !== "action" || !m) return e;
    try {
      const a = JSON.parse(m[2]), v = /\{\{\s*var\s*:\s*(\w+)\s*\}\}/.exec(a.text || "");
      return {...e, detail: m[1] === "type_text" ? `Saisie : ${v ? "donnée " + v[1] : "valeur"}` : m[1] === "tap" ? `Toucher : ${a.locator}` : e.detail};
    } catch (err) { return e; }
  };
  const evenements = l => (l || []).length ? l.map(lisible).map(e => `<div class="qf-ligne"><span>${esc(e.detail ?`${EVENEMENT[e.type] && !["ecran", "transition", "action"].includes(e.type) ? EVENEMENT[e.type] + " : " : ""}${e.detail}` : EVENEMENT[e.type] || e.type)}</span><small class="qf-vide">${esc(date(e.t))}</small></div>`).join("")
    : vide("Rien encore : navigue dans l'application.");

  /* Fin de Discovery : à l'arrêt, l'atelier enchaîne graphe → MBT du parcours → BDD de la session ; l'automatisation
     démarre ensuite en un clic, dans la technologie de l'application. */
  const PASTILLE = {ok: ["qf-ok", "Fait"], erreur: ["qf-ko", "Erreur"], ignore: ["", "Sans objet"], pret: ["qf-ok", "Prêt"], lance: ["qf-ok", "Lancé"],
    "en attente": ["", "En cours…"]};
  function finDiscovery(p, s, b) {
    const e = b.etapes, r = s.resultats || {};
    const pastille = x => { const [c, l] = PASTILLE[x.statut] || ["", x.statut]; return `<span class="qf-statut ${c}">${esc(l)}</span>`; };
    const bloc = (k, corps) => `<div class="qf-carte qf-fin-bloc"><div class="qf-tache-tete"><h3>${esc(e[k].libelle)}</h3>${pastille(e[k])}</div>
        <p class="qf-vide" style="margin:4px 0">${esc(e[k].detail || "")}</p>${e[k].statut === "erreur" ? "" : corps || ""}</div>`;
    const g = e.graphe, m = e.mbt, d = e.bdd, a = e.automatiser;
    const graphe = `<div class="qf-chiffres qf-compteurs">${compteurs({...s.compteurs, nouveaux_ecrans: r.nouveaux_ecrans ?? s.compteurs.nouveaux_ecrans})}</div>
        ${(g.nouveaux || []).length ? `<p class="qf-vide">Nouveaux écrans : ${esc(g.nouveaux.map(x => x.nom || x.id).join(", "))}</p>` : ""}
        <p class="qf-vide">${g.assertions ?? 0} vérification(s) et ${g.saisies ?? 0} saisie(s) faites pendant la session.</p>
        <div class="qf-boutons"><a class="qf-bouton qf-petit qf-secondaire" href="#parcours/${encodeURIComponent(p.id)}/ecrans">Écrans du parcours</a></div>`;
    const mbt = m.modele ? `${(m.manques_modele || []).length ? `<ul class="qf-alertes">${m.manques_modele.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
        ${(m.propositions || []).length ? `<details><summary>${m.propositions.length} chemin(s) proposé(s) à qualifier</summary><ul>${m.propositions.map(c => `<li>${esc(c.titre)}${c.hypothese ? ' <small class="qf-vide">hypothèse</small>' : ""}</li>`).join("")}</ul></details>` : ""}
        <div class="qf-boutons"><a class="qf-bouton qf-petit qf-secondaire" href="#parcours/${encodeURIComponent(p.id)}">Voir la carte MBT du parcours</a></div>` : "";
    const bdd = d.cle ? `${d.gherkin ? `<details ${d.existant ? "" : "open"}><summary>Scénario ${esc(d.cle)}</summary><pre class="qf-gherkin">${esc(d.gherkin)}</pre></details>` : ""}
        ${(d.avertissements || []).length ? `<ul class="qf-alertes">${d.avertissements.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
        ${(d.donnees || []).length ? `<p class="qf-vide">Données du scénario : <span class="qf-mono">${esc(d.donnees.join(", "))}</span></p>` : ""}
        <div class="qf-boutons"><a class="qf-bouton qf-petit qf-secondaire" href="#parcours/${encodeURIComponent(p.id)}/jdd">Jeux de données</a></div>` : "";
    const auto = a.statut === "pret" || a.statut === "lance" ? `<div class="qf-boutons">
        <label class="qf-vide">Technologie <select class="qf-champ" id="qf-fin-techno">${(a.choix && a.choix.length ? a.choix : [{nom: a.technologie, libelle: a.technologie_libelle}]).map(x => `<option value="${esc(x.nom)}" ${x.nom === a.technologie ? "selected" : ""}>${esc(x.libelle || x.nom)}${x.nom === a.technologie ? " (application)" : ""}</option>`).join("")}</select></label>
        <button class="qf-bouton" id="qf-fin-automatiser" data-sid="${esc(s.id)}" ${a.statut === "lance" ? "disabled" : ""}>${a.statut === "lance" ? "Automatisation lancée" : `Automatiser ${esc((a.tests || []).join(", "))}`}</button>
        ${a.demande ? `<a class="qf-bouton qf-secondaire" href="#automatisation/${encodeURIComponent(a.demande)}">Suivre l'automatisation</a>` : ""}</div>` : "";
    return etapesAjout(4) + `<p class="qf-sous">Session terminée (${duree(s.duree_s)}). ${b.termine ? "Tout est prêt pour automatiser." : "L'atelier met à jour le graphe, le MBT et le BDD…"}</p>
      <div class="qf-fin" id="qf-fin" data-sid="${esc(s.id)}" data-termine="${b.termine ? 1 : ""}">
        ${bloc("graphe", graphe)}${bloc("mbt", mbt)}${bloc("bdd", bdd)}${bloc("automatiser", auto)}</div>
      <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p>
      <div class="qf-boutons" style="margin-top:14px">${Object.values(e).some(x => x.statut === "erreur") ? `<button class="qf-bouton" id="qf-fin-relancer" data-sid="${esc(s.id)}">Relancer graphe, MBT et BDD</button>` : ""}
        <a class="qf-bouton qf-secondaire" href="#session/${encodeURIComponent(p.id)}">Nouvelle session sur ce parcours</a>
        <a class="qf-bouton qf-secondaire" href="#parcours/${encodeURIComponent(p.id)}">Retour à l'espace du parcours</a></div>`;
  }

  function brancherFin() {
    const z = $("#qf-fin");
    if (!z) return;
    if (!z.dataset.termine) S.minuteur = setInterval(() => { if (!document.hidden && location.hash.startsWith("#session/")) afficher(); }, 2000);
    const rl = $("#qf-fin-relancer");
    if (rl) rl.onclick = async () => {
      rl.disabled = true; rl.textContent = "Traitement…"; erreur("");
      try { await api(`/api/qaflow/fin-discovery/${encodeURIComponent(rl.dataset.sid)}/relancer`, {method: "POST", body: {}}); afficher(); }
      catch (err) { rl.disabled = false; rl.textContent = "Relancer graphe, MBT et BDD"; erreur(err.message); }
    };
    const b = $("#qf-fin-automatiser");
    if (b) b.onclick = async () => {
      b.disabled = true; erreur("");
      try {
        const r = await api(`/api/qaflow/fin-discovery/${encodeURIComponent(z.dataset.sid)}/automatiser`, {method: "POST", body: {technologie: $("#qf-fin-techno").value}});
        if (r.demande) location.hash = `#automatisation/${encodeURIComponent(r.demande)}`; else afficher();
      } catch (err) { b.disabled = false; erreur(err.message); }
    };
  }

  function sessionTerminee(p, s) {
    const r = s.resultats || {};
    return etapesAjout(4) + `<div class="qf-grille2"><div class="qf-carte"><h3>Capturé pendant la session (${duree(s.duree_s)})</h3>
        <div class="qf-chiffres qf-compteurs">${compteurs({...s.compteurs, nouveaux_ecrans: r.nouveaux_ecrans ?? s.compteurs.nouveaux_ecrans})}</div>
        ${(r.nouveaux || []).length ? `<p class="qf-vide">Nouveaux écrans : ${esc(r.nouveaux.map(e => e.nom || e.id).join(", "))}</p>` : ""}
        <p class="qf-vide">${r.nouvelles_transitions ?? 0} nouvelle(s) transition(s) · ${r.composants_ajoutes ?? 0} composant(s) ajouté(s) au Knowledge Graph</p></div>
      <div class="qf-carte"><h3>Générer</h3><p class="qf-vide">Le scénario BDD est proposé depuis les écrans traversés ; il reste « À valider » jusqu'à ta relecture.</p>
        ${s.compteurs.ecrans < 2 ? `<p class="qf-alertes">Au moins deux écrans parcourus sont nécessaires : relance une session et navigue dans l'application.</p>` : ""}
        <div class="qf-boutons"><button class="qf-bouton" id="qf-generer-bdd" data-sid="${esc(s.id)}" ${s.compteurs.ecrans < 2 ? "disabled" : ""}>Générer le scénario BDD</button>
          <a class="qf-bouton qf-secondaire" href="#parcours/${encodeURIComponent(p.id)}/jdd">Jeux de données</a></div>
        <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p><div id="qf-genere"></div></div></div>
      <div class="qf-boutons" style="margin-top:14px"><a class="qf-bouton qf-secondaire" href="#parcours/${encodeURIComponent(p.id)}/ecrans">Valider les écrans du parcours</a>
        <a class="qf-bouton qf-secondaire" href="#parcours/${encodeURIComponent(p.id)}">Retour à l'espace du parcours</a></div>`;
  }

  // date du jour dans le fuseau du poste (toISOString donne la date UTC : la veille entre minuit et 1 h du matin)
  const dateLocale = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };

  function erreur(msg) {
    const z = $("#qf-erreur");
    if (!z) { if (msg) alert(msg); return; }
    z.textContent = msg; z.hidden = !msg;
    if (msg) z.scrollIntoView({block: "nearest", behavior: "smooth"});  // jamais une erreur hors de la vue
  }

  function brancherSession(arg) {
    const [pid] = (arg || "").split("/");
    const f = $("#qf-form-session");
    if (f) f.onsubmit = async e => {
      e.preventDefault();
      const b = f.querySelector("button[type=submit]"); b.disabled = true; b.textContent = "Connexion…"; erreur("");
      try {
        const p = await api(`/api/qaflow/parcours/${encodeURIComponent(pid)}`);
        const v = Object.fromEntries(new FormData(f));
        const web = p.plateforme === "web";
        const c = await api("/api/connecter", {method: "POST", body: {platform: p.plateforme, udid: v.udid || "",
          valeurs: web ? {url: (v.url || "").trim(), headless: false} : {}}});
        if (c.besoin) throw new Error("Indique l'adresse de départ.");
        const s = await api("/api/discovery/sessions", {method: "POST", body: {parcours: pid, plateforme: p.plateforme, device: web ? "navigateur" : v.udid,
          environnement: p.environnement || ""}});
        await api(`/api/discovery/sessions/${encodeURIComponent(s.id)}/demarrer`, {method: "POST", body: {}});
        location.hash = `#session/${encodeURIComponent(pid)}/${encodeURIComponent(s.id)}`;
      } catch (err) { erreur(err.message); b.disabled = false; b.textContent = "Démarrer la session"; }
    };
    const avance = $("#qf-record-avance");
    if (avance) avance.addEventListener("toggle", () => { S.recordAvance = avance.open; });
    const sessionId = ($("[data-sid]") || {dataset: {}}).dataset.sid || (arg || "").split("/")[1] || "";
    document.querySelectorAll("[data-session]").forEach(x => x.onclick = async () => {
      const id = sessionId;
      x.disabled = true;
      try { await api(`/api/discovery/sessions/${encodeURIComponent(id)}/${x.dataset.session}`, {method: "POST", body: {}}); }
      catch (err) { alert(err.message); }
      location.hash = `#session/${encodeURIComponent(pid)}/${encodeURIComponent(id)}`;
      afficher();
    });
    document.querySelectorAll("[data-predef]").forEach(x => x.onclick = () => {
      if (x.dataset.champ) {  // l'OTP va dans un champ : le prochain clic sur l'écran le désigne
        S.modeMiroir = "otp";
        document.querySelectorAll("[data-mode]").forEach(y => y.setAttribute("aria-checked", "false"));
        $("#qf-predef-etat").textContent = "Clique maintenant sur le champ du code OTP dans l'écran à gauche.";
        return;
      }
      predefinie(x.dataset.predef);
    });
    document.querySelectorAll("[data-mode]").forEach(x => x.onclick = () => {
      S.modeMiroir = x.dataset.mode;
      document.querySelectorAll("[data-mode]").forEach(y => y.setAttribute("aria-checked", String(y === x)));
      $("#qf-mode-aide").textContent = MODES_MIROIR[S.modeMiroir][1];
      $("#qf-element").innerHTML = "";
    });
    const a = $("#qf-annoter");
    if (a) a.onsubmit = async e => {
      e.preventDefault();
      const id = sessionId;
      const v = new FormData(a);
      try { await api(`/api/discovery/sessions/${encodeURIComponent(id)}/annoter`, {method: "POST", body: {texte: v.get("texte"), sensible: !!v.get("sensible")}}); a.reset(); suivre(id); }
      catch (err) { alert(err.message); }
    };
    const g = $("#qf-generer-bdd");
    if (g) g.onclick = async () => {
      g.disabled = true; g.textContent = "Génération…"; erreur("");
      try {
        const r = await api("/api/discovery/parcours-bdd", {method: "POST", body: {session: g.dataset.sid}});  // relié au parcours par sa session
        $("#qf-genere").innerHTML = `<p>Scénario <b>${esc(r.titre || r.cle)}</b> proposé, à relire. <a class="qf-lien" href="#parcours/${encodeURIComponent(pid)}/scenarios">Voir les scénarios</a></p>`;
        g.textContent = "Scénario généré";
      } catch (err) {
        erreur(err.message); g.disabled = false; g.textContent = "Générer le scénario BDD";
      }
    };
    if ($("#qf-miroir")) {
      const boucle = () => { if (!$("#qf-miroir")) return; miroir(); suivre(sessionId); };
      boucle();
      S.minuteur = setInterval(boucle, 2000);
    }
  }

  function miroir() {
    const z = $("#qf-miroir");
    if (!z || document.hidden) return;
    const img = new Image();
    img.alt = "Écran de l'application testée";
    img.onload = () => { if (!$("#qf-miroir")) return; z.replaceChildren(img); img.onclick = ev => toucher(ev, img); };
    img.onerror = () => { if (!z.querySelector("img")) z.innerHTML = '<span class="qf-vide">Aucun écran : l\'appareil ou le navigateur n\'est plus connecté.</span>'; };
    img.src = "/api/frame.png?t=" + Date.now() + (z.dataset.appareil ? "&appareil=" + encodeURIComponent(z.dataset.appareil) : "");
  }

  /* Un clic sur le miroir, selon le mode choisi :
     - Naviguer : l'élément est classé côté serveur (navigation sûre exécutée tout de suite ; action sensible confirmée ;
       action interdite refusée avec sa raison), exactement comme dans l'interface actuelle ;
     - Saisir : la valeur tapée devient une donnée du jeu de données du parcours, saisie par sa référence ;
     - Vérifier : le texte affiché (ou la présence de l'élément) devient une assertion, sa valeur attendue une donnée. */
  const MODES_MIROIR = {
    naviguer: ["Naviguer", "Clique sur un élément pour le toucher : la navigation sûre s'exécute, une action sensible demande ta confirmation."],
    saisir: ["Saisir", "Clique sur un champ puis tape la valeur : elle est rangée dans le jeu de données du parcours (secret au coffre)."],
    verifier: ["Vérifier", "Clique sur un texte ou un élément : son texte affiché (ou sa présence) devient une assertion du scénario."],
  };
  S.modeMiroir = "naviguer";
  const SECRET = /mot de passe|password|passe|pin|otp|code secret|cvv/i;

  async function toucher(ev, img) {
    const r = img.getBoundingClientRect(), z = $("#qf-element");
    if (($("#qf-miroir") || {dataset: {}}).dataset.lecture) {  // appareil piloté par l'IA en parallèle : on regarde, on ne touche pas
      z.innerHTML = `<p class="qf-vide">Écran de l'appareil que l'IA pilote : lecture seule. Ta propre session reste sur ton appareil.</p>`;
      return;
    }
    const x = (ev.clientX - r.left) / r.width, y = (ev.clientY - r.top) / r.height;
    try {
      const el = await api("/api/ecran/point", {method: "POST", body: {x, y}});
      if (!el?.locators) { z.innerHTML = vide("Aucun élément à cet endroit."); return; }
      if (S.modeMiroir === "otp") return predefinie("otp", el);
      if (S.modeMiroir === "saisir") return formSaisie(el);
      if (S.modeMiroir === "verifier") return formVerification(el);
      const v = await api("/api/discovery/classer", {method: "POST", body: {element: el}}), a = v.autorisation;
      const executer = () => agir({action: "tap", locator: el.locators[0], element: el}, a.confirmation);
      if (a.autorise && v.classe === "safe") { z.innerHTML = vide(`Touché : ${el.libelle || el.key}`); return executer(); }
      z.innerHTML = `<p><b>${esc(el.libelle || el.key)}</b> <span class="qf-statut qf-attente">${esc(v.classe)}</span></p>
        <p class="qf-vide">${esc(a.autorise ? v.raison : a.confirmation ? "Action sensible : confirmation requise." : a.motif)}</p>
        <button class="qf-bouton qf-petit" id="qf-toucher" ${a.autorise || a.confirmation ? "" : "disabled"}>Toucher</button>`;
      $("#qf-toucher").onclick = executer;
    } catch (e) { z.innerHTML = `<p class="qf-erreur">${esc(e.message)}</p>`; }
  }

  const cleDe = (lib, prefixe = "") => {
    const b = (lib || "champ").normalize("NFD").replace(/[̀-ͯ]/g, "").toUpperCase().replace(/[^A-Z0-9]+/g, "_").replace(/^_|_$/g, "") || "CHAMP";
    return (prefixe ? `${prefixe}_${b}` : b).slice(0, 60);
  };

  const optionsDonnees = d => {
    const g = (titre, l) => l.length ? `<optgroup label="${esc(titre)}">${l.join("")}</optgroup>` : "";
    return g("Données du parcours", d.du_parcours.map(v => `<option value="var|${esc(v.cle)}">${esc(v.cle)} · ${esc(v.secret ? "••••" : v.valeur ?? "sans valeur")}</option>`))
      + g("Catalogue (proches du champ)", d.catalogue.map(v => `<option value="var|${esc(v.cle)}">${esc(v.cle)} · ${esc(v.nom)}</option>`))
      + d.jeux.map(j => g(`Jeu des tests JDD_${j.jeu} (${d.env})`, j.champs.map(c =>
        `<option value="jdd|${esc(j.jeu)}|${esc(c.champ)}" ${c.calcule ? "disabled" : ""}>${esc(c.champ)} · ${esc(c.calcule ? "calculée au run" : c.valeur)}</option>`))).join("");
  };

  async function formSaisie(el) {
    const z = $("#qf-element"), lib = el.libelle || el.key || "champ", secret = SECRET.test(`${lib} ${el.key || ""}`) || el.input_type === "password";
    const pid = ($("#qf-miroir") || {dataset: {}}).dataset.pid || "";
    const d = await api(`/api/qaflow/donnees-saisie?parcours=${encodeURIComponent(pid)}&libelle=${encodeURIComponent(lib)}`).catch(() => ({du_parcours: [], catalogue: [], jeux: []}));
    const opts = optionsDonnees(d);
    z.innerHTML = `<form class="qf-form qf-form-mini" id="qf-saisie"><p><b>${esc(lib)}</b> <span class="qf-vide qf-mono">${esc(el.locators[0])}</span></p>
        <div class="qf-modes" role="radiogroup" aria-label="Origine de la valeur">
          <label class="qf-mode-radio"><input type="radio" name="origine" value="taper" checked> Taper une valeur</label>
          <label class="qf-mode-radio"><input type="radio" name="origine" value="existante" ${opts ? "" : "disabled"}> Donnée existante</label></div>
        <div data-origine="taper"><label>Valeur à saisir<input name="valeur" type="${secret ? "password" : "text"}" autocomplete="off"></label>
          <label>Donnée du jeu (clé)<input name="cle" value="${esc(cleDe(lib))}" pattern="[A-Za-z0-9_]{1,60}" class="qf-mono"></label>
          ${secret ? '<p class="qf-vide">Secret : la valeur va au coffre du poste ; le jeu des tests reçoit {{env:…}}, jamais la valeur.</p>' : ""}</div>
        <div data-origine="existante" hidden><label>Donnée<select name="existante" class="qf-champ">${opts}</select></label>
          <p class="qf-vide">Une donnée du parcours ou du catalogue est utilisée telle quelle ; un champ d'un jeu des tests est repris dans le parcours.</p></div>
        <p class="qf-vide">La donnée rejoint le jeu de données du test de ce parcours (${esc(d.env || "")}), modifiable ensuite dans l'onglet Jeux de données.</p>
        <button class="qf-bouton qf-petit">Saisir et enregistrer</button></form>`;
    const f = $("#qf-saisie");
    // présélection : la donnée du parcours qui porte la clé du champ, sinon le champ de même nom d'un jeu des tests
    const cleChamp = cleDe(lib), nomChamp = (el.key || "").toLowerCase();
    const pre = [...f.existante.options].find(o => o.value === `var|${cleChamp}`)
      || [...f.existante.options].find(o => !o.disabled && o.value.startsWith("jdd|") && [nomChamp, cleChamp.toLowerCase()].includes(o.value.split("|")[2]));
    if (pre) pre.selected = true;
    const basculer = () => f.querySelectorAll("[data-origine]").forEach(x => { x.hidden = x.dataset.origine !== f.origine.value; });
    f.querySelectorAll("[name=origine]").forEach(x => x.onchange = basculer);
    f.valeur.focus();
    f.onsubmit = async e => {
      e.preventDefault();
      const b = f.querySelector("button");
      const corps = {locator: el.locators[0], element: el, nom: lib};
      if (f.origine.value === "existante") {
        const [type, a, c] = f.existante.value.split("|");
        corps.depuis = type === "var" ? {variable: a} : {jdd: a, champ: c};
      } else {
        if (!f.valeur.value) { f.valeur.focus(); return; }
        Object.assign(corps, {valeur: f.valeur.value, cle: f.cle.value.trim()});
      }
      b.disabled = true;
      try {
        const r = await api("/api/discovery/saisir", {method: "POST", body: corps});
        f.valeur.value = "";
        const j = r.jdd || {};
        z.innerHTML = `<p class="qf-vide">Saisi dans « ${esc(lib)} » · donnée <b class="qf-mono">${esc(r.variable)}</b> = ${esc(r.secret ? "••••" : r.valeur)}
          ${r.source !== "saisie" ? `(${esc(r.source)})` : ""}<br>${j.a_jour ? `Jeu des tests <b class="qf-mono">JDD_${esc(j.jeu)}</b> mis à jour (${esc(j.env)}).` : `Jeu des tests non mis à jour : ${esc(j.erreur || "—")}`}</p>`;
        miroir(); suivre(($("#qf-miroir") || {dataset: {}}).dataset.sid);
      } catch (err) { b.disabled = false; z.insertAdjacentHTML("beforeend", `<p class="qf-erreur">${esc(err.message)}</p>`); }
    };
  }

  function formVerification(el) {
    // un message long se nomme par son identifiant (« message_erreur » → « Message erreur ») : le texte, lui, est la valeur attendue
    const nomCle = (el.key || "").replace(/[_-]+/g, " ").trim();
    const z = $("#qf-element"), lib = (el.libelle && el.libelle.length <= 30) || !nomCle ? (el.libelle || "élément") : nomCle[0].toUpperCase() + nomCle.slice(1);
    z.innerHTML = `<form class="qf-form qf-form-mini" id="qf-verif"><p><b>${esc(lib)}</b> <span class="qf-vide qf-mono">${esc(el.locators[0])}</span></p>
        <label class="qf-case"><input type="radio" name="mode" value="texte" ${el.libelle ? "checked" : "disabled"}> affiche le texte</label>
        <label>Texte attendu<input name="attendu" value="${esc(el.libelle || "")}" ${el.libelle ? "" : "disabled"}></label>
        <label class="qf-case"><input type="radio" name="mode" value="visible" ${el.libelle ? "" : "checked"}> est affiché</label>
        <label>Nom de l'élément dans le scénario<input name="nom" value="${esc(lib)}" maxlength="120"></label>
        <button class="qf-bouton qf-petit">Ajouter la vérification</button></form>`;
    const f = $("#qf-verif");
    f.onsubmit = async e => {
      e.preventDefault();
      const mode = f.mode.value, b = f.querySelector("button"); b.disabled = true;
      try {
        const r = await api("/api/discovery/verifier", {method: "POST", body: {locator: el.locators[0], element: el, mode, nom: f.nom.value.trim(),
          attendu: mode === "texte" ? f.attendu.value : null, cle: mode === "texte" ? cleDe(f.nom.value.trim(), "ATTENDU") : ""}});
        z.innerHTML = `<p class="qf-vide">Vérification ajoutée : « ${esc(r.element)} » ${r.mode === "texte" ? `affiche la donnée <b class="qf-mono">${esc(r.variable)}</b>${r.conforme === false ? " (différent de l'écran actuel)" : ""}` : "est affiché"}</p>`;
        suivre(($("#qf-miroir") || {dataset: {}}).dataset.sid);
      } catch (err) { b.disabled = false; z.insertAdjacentHTML("beforeend", `<p class="qf-erreur">${esc(err.message)}</p>`); }
    };
  }

  /* Étape prédéfinie (SMS par adb) : jouée sur l'appareil, consignée pour le BDD ; le code OTP n'est jamais affiché. */
  async function predefinie(nom, el) {
    const z = $("#qf-predef-etat"), boutons = document.querySelectorAll("[data-predef]");
    if (S.modeMiroir === "otp") { S.modeMiroir = "naviguer"; document.querySelectorAll("[data-mode]").forEach(y => y.setAttribute("aria-checked", String(y.dataset.mode === "naviguer"))); }
    boutons.forEach(b => b.disabled = true);
    z.textContent = nom === "preparer_sms" ? "Repère posé…" : "Attente du SMS (90 s au plus)…";
    try {
      const r = await api("/api/discovery/etape-predefinie", {method: "POST", body: {etape: nom, locator: el ? el.locators[0] : "", element: el || {}}});
      z.textContent = nom === "preparer_sms" ? "Repère posé : déclenche maintenant l'envoi du SMS dans l'application."
        : nom === "otp" ? "Code OTP reçu et saisi dans le champ (jamais affiché). Touche le bouton de confirmation."
        : r.ouvert ? `Lien reçu et ouvert sur l'appareil : ${r.lien}` : `Lien reçu (gardé dans LIEN_SMS) : ${r.lien}`;
      miroir(); suivre(($("#qf-miroir") || {dataset: {}}).dataset.sid);
    } catch (err) { z.innerHTML = `<span class="qf-erreur">${esc(err.message)}</span>`; }
    finally { boutons.forEach(b => b.disabled = false); }
  }

  async function agir(body, confirmer) {
    if (confirmer && !confirm("Action SENSIBLE sur l'environnement de la session. Confirmer ?")) return;
    const z = $("#qf-element");
    try {
      const r = await api("/api/discovery/agir", {method: "POST", body: {...body, confirme: !!confirmer}});
      if (!r.execute) { z.innerHTML = `<p class="qf-erreur">${esc(r.motif || "Action refusée.")}</p>`; return; }
      z.innerHTML = r.ecran ? `<p class="qf-vide">Écran : <b>${esc(r.ecran.nom || r.ecran.titre || r.ecran.id)}</b>${r.ecran.nouveau ? " · nouveau" : ""}</p>` : "";
      miroir(); suivre(($("#qf-miroir") || {dataset: {}}).dataset.sid);
    } catch (e) { z.innerHTML = `<p class="qf-erreur">${esc(e.message)}</p>`; }
  }

  async function suivre(sid) {
    if (!sid || document.hidden) return;
    const s = await api(`/api/qaflow/session/${encodeURIComponent(sid)}`).catch(() => null);
    if (!s || !$("#qf-compteurs")) return;
    $("#qf-chrono").textContent = duree(s.duree_s);
    $("#qf-compteurs").innerHTML = compteurs(s.compteurs);
    $("#qf-evenements").innerHTML = evenements(s.evenements);
    const z = $("#qf-attente"), id = (s.attente || {}).id || "";
    if (z && z.dataset.id !== id) { z.dataset.id = id; z.innerHTML = carteAttente(s); }  // pas de re-rendu pendant la saisie du motif
    majCompagnon(sid);
    majParallele();
  }

  /* IA en parallèle : pendant ta session, l'agent déroule seul un autre parcours sur un 2e appareil branché (son propre
     serveur Appium : les deux sessions ne se gênent pas). Affiché seulement quand un autre appareil est libre. */
  async function majParallele() {
    const z = $("#qf-parallele");
    if (!z || z.dataset.charge) return;
    z.dataset.charge = 1;
    const r = await api(`/api/qaflow/session/${encodeURIComponent(z.dataset.sid)}/parallele`).catch(() => null);
    if (!r || !r.appareils.length) { z.innerHTML = ""; delete z.dataset.charge; setTimeout(() => { if ($("#qf-parallele")) majParallele(); }, 20000); return; }
    z.innerHTML = `<div class="qf-carte"><h3>IA en parallèle</h3>
      <p class="qf-vide" style="margin:2px 0">Un autre appareil est branché : confie un autre parcours à l'agent, il le déroule seul pendant que tu continues ici.</p>
      <form class="qf-form" id="qf-form-parallele" style="max-width:none">
        <label>Parcours<select class="qf-champ" name="parcours">${r.parcours.map(p => `<option value="${esc(p.id)}" ${p.pret ? "" : "disabled"}>${esc(p.nom)}${p.pret ? "" : " — " + esc(p.raison)}</option>`).join("")}</select></label>
        <label>Appareil<select class="qf-champ" name="appareil">${r.appareils.map(u => `<option>${esc(u)}</option>`).join("")}</select></label>
        <label class="qf-case"><input type="checkbox" name="confirmer"> Chaque action de l'IA attend ma confirmation</label>
        <div class="qf-boutons"><button class="qf-bouton qf-secondaire" ${r.parcours.some(p => p.pret) ? "" : "disabled"}>Confier à l'IA</button></div>
        <p class="qf-vide" id="qf-parallele-etat" role="status"></p></form></div>`;
    const f = $("#qf-form-parallele");
    f.onsubmit = async e => {
      e.preventDefault();
      const b = f.querySelector("button"); b.disabled = true;
      try {
        const d = await api(`/api/qaflow/parcours/${encodeURIComponent(f.parcours.value)}/deroule/ia`, {method: "POST",
          body: {appareil: f.appareil.value, plateforme: "android", pilote: f.confirmer.checked ? "ia_confirme" : "ia"}});
        $("#qf-parallele-etat").innerHTML = `Confié à ${esc(d.agent)} (demande ${esc(d.demande)}). Suivre : <a class="qf-lien" href="#session/${encodeURIComponent(f.parcours.value)}" target="_blank" rel="noopener">sa session</a> · <a class="qf-lien" href="#agent/${encodeURIComponent(d.demande)}" target="_blank" rel="noopener">l'agent et ses questions</a>.`;
      } catch (err) { b.disabled = false; $("#qf-parallele-etat").textContent = err.message; }
    };
  }

  /* Compagnon : ce qu'il reste à faire sur l'écran affiché pour compléter le parcours (sans IA), et les questions de
     l'agent qui travaille en parallèle (répondues dans son fil, la session continue). */
  async function majCompagnon(sid) {
    const z = $("#qf-compagnon");
    if (!z) return;
    const c = await api(`/api/qaflow/session/${encodeURIComponent(sid)}/compagnon`).catch(() => null);
    if (!c) return;
    const cle = JSON.stringify([c.ecran && c.ecran.id, c.a_toucher.length, c.verifications.length, c.deja_verifie.length, c.questions.length, (c.parcours || {}).visites]);
    if (z.dataset.cle === cle) return;  // rien n'a changé : pas de re-rendu (le bouton cliqué reste en place)
    z.dataset.cle = cle;
    const p = c.parcours;
    z.innerHTML = `<h3>Pour compléter le parcours</h3>
      ${c.questions.length ? `<div class="qf-alertes">${c.questions.map(q => `<p style="margin:0">❓ ${esc(q.question)} <a class="qf-lien" href="#agent/${encodeURIComponent(q.demande)}" target="_blank" rel="noopener">Répondre</a></p>`).join("")}</div>` : ""}
      ${p ? `<p class="qf-vide" style="margin:2px 0">Écrans du parcours vus : <b>${p.visites}/${p.total}</b>${p.resultat_attendu ? ` · s'arrêter sur : « ${esc(p.resultat_attendu)} »` : ""}</p>
        ${p.a_visiter.length ? `<details><summary>Écrans du parcours pas encore visités</summary><p class="qf-vide">${esc(p.a_visiter.map(x => x.nom).join(" · "))}</p></details>` : ""}` : ""}
      ${c.ecran ? `<p style="margin:6px 0 2px"><b>${esc(c.ecran.titre || c.ecran.nom)}</b></p>
        ${c.verifications.length ? `<p class="qf-vide" style="margin:2px 0">Vérifications proposées (un clic) :</p><div class="qf-boutons qf-suggestions">${c.verifications.map((v, i) =>
          `<button type="button" class="qf-bouton qf-petit qf-secondaire" data-suggestion="${i}" title="${esc(v.pourquoi)}">✓ ${esc(v.libelle.length > 40 ? v.libelle.slice(0, 40) + "…" : v.libelle)}</button>`).join("")}</div>`
          : `<p class="qf-vide">Toutes les vérifications utiles de cet écran sont faites${c.deja_verifie.length ? ` (${c.deja_verifie.length})` : ""}.</p>`}
        ${c.a_toucher.length ? `<p class="qf-vide" style="margin:6px 0 2px">Jamais touchés depuis cet écran (branches inconnues du graphe) : <b>${esc(c.a_toucher.map(x => x.libelle).join(" · "))}</b></p>` : ""}
        ${c.sensibles.length ? `<p class="qf-vide" style="margin:2px 0">Sensibles, à ne toucher que si le scénario l'autorise : ${esc(c.sensibles.map(x => x.libelle).join(" · "))}</p>` : ""}`
      : '<p class="qf-vide">Navigue : le compagnon lit chaque nouvel écran.</p>'}`;
    z.querySelectorAll("[data-suggestion]").forEach(b => b.onclick = async () => {
      const v = c.verifications[+b.dataset.suggestion];
      b.disabled = true;
      try {
        await api("/api/discovery/verifier", {method: "POST", body: {locator: v.locator, mode: v.mode, element: {libelle: v.libelle, key: v.cle, locators: [v.locator]}, nom: v.libelle}});
        b.textContent = "✓ vérifié"; z.dataset.cle = ""; suivre(sid);
      } catch (err) { b.disabled = false; b.title = err.message; b.textContent = "⚠ " + err.message.slice(0, 60); }
    });
  }

  /* « L'IA navigue, je confirme » : l'action que l'agent attend de faire, à confirmer ou refuser (avec un motif qu'il lira). */
  const carteAttente = s => {
    const a = s.attente;
    if (!a || a.statut !== "en attente") return s.mode === "assistee" ? '<p class="qf-vide">Aucune action en attente : l\'agent observe ou réfléchit.</p>' : "";
    return `<div class="qf-carte qf-a-confirmer" data-action-id="${esc(a.id)}" data-sid="${esc(s.id)}"><h3>L'agent veut : ${esc(a.quoi)}</h3>
      <small class="qf-vide qf-mono">${esc(a.locator)}</small>
      <input class="qf-champ" id="qf-motif-refus" maxlength="300" placeholder="Motif si tu refuses (l'agent le lira)" aria-label="Motif du refus">
      <div class="qf-boutons"><button type="button" class="qf-bouton" data-confirmer-action="1">Confirmer</button>
        <button type="button" class="qf-bouton qf-secondaire qf-danger" data-confirmer-action="">Refuser</button></div></div>`;
  };
  document.addEventListener("click", async e => {
    const b = e.target.closest("[data-confirmer-action]");
    if (!b) return;
    const c = b.closest("[data-action-id]");
    c.querySelectorAll("button").forEach(x => { x.disabled = true; });
    try {
      await api(`/api/discovery/sessions/${encodeURIComponent(c.dataset.sid)}/confirmation`, {method: "POST",
        body: {id: c.dataset.actionId, accepter: !!b.dataset.confirmerAction, motif: (c.querySelector("#qf-motif-refus") || {}).value || ""}});
      c.outerHTML = `<p class="qf-vide">${b.dataset.confirmerAction ? "Confirmé : l'agent agit." : "Refusé : l'agent propose autre chose."}</p>`;
    } catch (err) { c.querySelectorAll("button").forEach(x => { x.disabled = false; }); alert(err.message); }
  });

  /* Actions que le parcours autorise pendant ses sessions Discovery (« checkout », « Ajouter au panier ») : ni liste
     rouge ni confirmation pour elles, que l'automaticien navigue ou l'IA. Les motifs de la liste rouge que l'objectif
     nomme sont proposés d'un clic, pour ne pas bloquer le déroulé en cours de route. */
  function blocActionsAutorisees(p) {
    const l = p.actions_autorisees || [], rouges = p.liste_rouge_sur_le_chemin || [];
    return `<div class="qf-autorisees" id="qf-autorisees" data-pid="${esc(p.id)}">
      <h3 style="margin-top:14px">Actions autorisées pendant le Discovery</h3>
      ${rouges.length ? `<p class="qf-alerte-ligne">L'objectif passe par ${rouges.map(x => `« ${esc(x)} »`).join(", ")}, dans la liste rouge : le déroulé s'y arrêtera.
        ${rouges.map(x => `<button type="button" class="qf-bouton qf-petit" data-autoriser="${esc(x)}">Autoriser « ${esc(x)} »</button>`).join(" ")}</p>` : ""}
      <label class="qf-vide">Une action par ligne ou séparées par des virgules (motif de la liste rouge ou libellé du bouton)
        <textarea id="qf-autorisees-texte" rows="2" maxlength="1300" placeholder="Ex. : checkout">${esc(l.join(", "))}</textarea></label>
      <div class="qf-boutons"><button type="button" class="qf-bouton qf-secondaire qf-petit" id="qf-autorisees-enregistrer">Enregistrer</button>
        <small class="qf-vide">Valable pour ce parcours, quel que soit qui navigue ; l'environnement doit permettre l'action. Journalisé.</small></div>
      ${p.environnement ? `<label class="qf-deconnexion"><input type="checkbox" id="qf-sans-restriction" data-env="${esc(p.environnement)}"${p.sans_restriction ? " checked" : ""}>
        <b>Sans restriction</b> sur « ${esc(p.environnement)} » <small class="qf-vide">(payer, envoyer, ajouter, supprimer, se déconnecter… : tout est permis, à toi comme à l'IA, sans confirmation ; jamais en production ; journalisé)</small></label>` : ""}
      ${p.environnement && !p.sans_restriction ? `<label class="qf-deconnexion"><input type="checkbox" id="qf-deconnexion" data-env="${esc(p.environnement)}"${p.deconnexion_autorisee ? " checked" : ""}>
        Autoriser la déconnexion sur « ${esc(p.environnement)} » <small class="qf-vide">(tous les parcours et les vérifications de tests de cet environnement ; jamais l'exploration autonome ; journalisé)</small></label>` : ""}
      <p class="qf-erreur" id="qf-autorisees-erreur" role="alert" hidden></p></div>`;
  }

  function brancherActionsAutorisees() {
    const z = $("#qf-autorisees");
    if (!z) return;
    const txt = z.querySelector("#qf-autorisees-texte"), err = z.querySelector("#qf-autorisees-erreur");
    const enregistrer = async liste => {
      err.hidden = true;
      try {
        await api("/api/discovery/cadrage", {method: "POST", body: {id: z.dataset.pid, actions_autorisees: liste}});
        afficher();
      } catch (e) { err.textContent = e.message; err.hidden = false; }
    };
    const lire = () => txt.value.split(/[,;\n]/).map(x => x.trim()).filter(Boolean);
    z.querySelector("#qf-autorisees-enregistrer").onclick = () => enregistrer(lire());
    z.querySelectorAll("[data-autoriser]").forEach(b => b.onclick = () => enregistrer([...new Set([...lire(), b.dataset.autoriser])]));
    const dx = z.querySelector("#qf-deconnexion");
    if (dx) dx.onchange = async () => {
      err.hidden = true; dx.disabled = true;
      try { await api("/api/discovery/deconnexion", {method: "POST", body: {environnement: dx.dataset.env, autoriser: dx.checked}}); afficher(); }
      catch (e) { dx.checked = !dx.checked; dx.disabled = false; err.textContent = e.message; err.hidden = false; }
    };
    const sr = z.querySelector("#qf-sans-restriction");
    if (sr) sr.onchange = async () => {
      err.hidden = true; sr.disabled = true;
      try { await api("/api/discovery/sans-restriction", {method: "POST", body: {environnement: sr.dataset.env, autoriser: sr.checked}}); afficher(); }
      catch (e) { sr.checked = !sr.checked; sr.disabled = false; err.textContent = e.message; err.hidden = false; }
    };
  }

  /* Discovery par l'IA, depuis la fiche du parcours : dernier compte rendu de l'agent, ta réponse, et rejouer avec elle
     (l'agent reçoit le compte rendu précédent et ta réponse, prioritaire). « Je navigue » : la session assistée. */
  function carteDiscoveryIa(p, appareils) {
    const d = p.dernier_deroule, ia = p.pilote && p.pilote !== "moi";
    if (!ia && !d) return "";
    const enCours = d && !["terminée", "échouée", "annulée"].includes(d.statut);  // statuts de boite_cursor.STATUTS
    const agent = ((S.accueil || {}).agent || {}).nom || "l'agent";
    const ctl = p.controles || {bloquants: []};
    const rejouer = !ia ? `<p class="qf-vide">Ce parcours se déroule en « Je navigue » : <a class="qf-lien" href="#session/${encodeURIComponent(p.id)}">nouvelle session assistée</a>.</p>`
      : `<form class="qf-form" id="qf-rejouer" data-pid="${esc(p.id)}" data-plateforme="${esc(p.plateforme || "")}" style="max-width:none">
          <label>${d ? "Ta réponse au compte rendu" : "Consignes pour l'IA"} <small class="qf-vide">(facultatif : ce qu'elle doit savoir ou faire autrement)</small>
            <textarea name="retour" maxlength="3000" rows="3" placeholder="Ex. : l'utilisateur est mémorisé seulement après une 2ᵉ connexion ; reconnecte-toi puis déconnecte-toi avant de vérifier l'écran mot de passe seul."></textarea></label>
          ${p.plateforme === "web" ? "" : `<label>Appareil *<select name="appareil" required>${appareils.map(u => `<option>${esc(u)}</option>`).join("") || '<option value="">Aucun appareil détecté</option>'}</select></label>`}
          ${ctl.bloquants.length ? `<ul class="qf-alertes qf-erreur">${ctl.bloquants.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
          <p class="qf-erreur" id="qf-rejouer-erreur" role="alert" hidden></p>
          <div class="qf-boutons"><button class="qf-bouton" type="submit" ${enCours || ctl.bloquants.length || (p.plateforme !== "web" && !appareils.length) ? "disabled" : ""}>${d ? "Rejouer la Discovery" : "Lancer la Discovery"} avec ${esc(agent)}</button>
            ${enCours ? `<span class="qf-vide">Un déroulé est en cours (${esc(d.id)}) : <a class="qf-lien" href="#agent/${encodeURIComponent(d.id)}">suivre</a>.</span>` : ""}</div>
          <p class="qf-vide" id="qf-rejouer-etat" role="status"></p></form>`;
    return `<div class="qf-carte qf-discovery-ia" style="margin-bottom:14px"><div class="qf-tache-tete"><h3>Discovery par l'IA</h3>
        ${d ? `<small class="qf-vide">${esc(d.id)} · ${esc(d.statut)}${d.fini ? " · " + esc(date(d.fini)) : ""}</small>` : ""}</div>
      ${d && d.resultat ? `<details class="qf-cr-dernier" ${enCours ? "" : "open"}><summary>Compte rendu du dernier déroulé</summary>${compteRendu(d.resultat)}</details>`
        : d ? `<p class="qf-vide">${enCours ? "Déroulé en cours : le compte rendu arrivera à la fin." : "Pas de compte rendu."}</p>` : ""}
      ${d && d.retour ? `<p class="qf-vide"><b>Ta réponse pour ce déroulé :</b> ${esc(d.retour)}</p>` : ""}
      ${rejouer}</div>`;
  }

  function brancherFicheParcours() {
    const bm = $("#qf-cadrage-modifier"), fc = $("#qf-cadrage-form"), lec = $("#qf-cadrage-lecture");
    if (bm && fc) {
      const basculer = ouvert => { fc.hidden = !ouvert; if (lec) lec.hidden = ouvert; bm.setAttribute("aria-expanded", String(ouvert)); if (ouvert) fc.objectif.focus(); };
      bm.onclick = () => basculer(fc.hidden);
      $("#qf-cadrage-annuler").onclick = () => basculer(false);
      fc.onsubmit = async e => {
        e.preventDefault();
        const err = $("#qf-cadrage-erreur"); err.hidden = true;
        try {
          await api("/api/discovery/cadrage", {method: "POST", body: {id: fc.dataset.pid, objectif: fc.objectif.value.trim(), resultat_attendu: fc.resultat_attendu.value.trim()}});
          afficher();
        } catch (x) { err.textContent = x.message; err.hidden = false; }
      };
    }
    const f = $("#qf-rejouer");
    if (f) f.onsubmit = async e => {
      e.preventDefault();
      const err = $("#qf-rejouer-erreur"), b = f.querySelector("button[type=submit]");
      err.hidden = true; b.disabled = true;
      try {
        const r = await api(`/api/qaflow/parcours/${encodeURIComponent(f.dataset.pid)}/deroule/ia`, {method: "POST",
          body: {appareil: f.appareil ? f.appareil.value : "", plateforme: f.dataset.plateforme, retour: f.retour.value.trim()}});
        $("#qf-rejouer-etat").innerHTML = `Demande ${esc(r.demande)} envoyée à ${esc(r.agent)}. <a class="qf-lien" href="#session/${encodeURIComponent(f.dataset.pid)}">Suivre la session</a>`;
        ouvrirPanneau(true);
      } catch (x) { err.textContent = x.message; err.hidden = false; b.disabled = false; }
    };
  }

  async function ecranEspace(pid) {
    const [id, onglet = "apercu"] = pid.split("/");
    const p = await api(`/api/qaflow/parcours/${encodeURIComponent(id)}`);
    const base = `#parcours/${encodeURIComponent(p.id)}`;
    // appareils pour rejouer la Discovery depuis la fiche (l'IA navigue sur un appareil mobile)
    let appareils = [];
    if (onglet === "apercu" && p.pilote && p.pilote !== "moi" && p.plateforme !== "web") {
      const devs = await api("/api/devices").catch(() => null);
      appareils = devs ? (p.plateforme === "ios" ? [...(devs.ios_simulateurs || []).map(d => d.udid), ...(devs.ios_physiques || [])] : (devs.android || []).map(d => d.udid)) : [];
    }
    const contenu = {
      apercu: () => `${carteDiscoveryIa(p, appareils)}<div class="qf-grille2"><div class="qf-carte"><div class="qf-tache-tete"><h3>Cadrage</h3>
            <button type="button" class="qf-bouton qf-secondaire qf-petit" id="qf-cadrage-modifier" aria-expanded="false" aria-controls="qf-cadrage-form">Modifier</button></div>
          <form class="qf-form qf-cadrage-form" id="qf-cadrage-form" data-pid="${esc(p.id)}" hidden style="max-width:none">
            <label>Objectif<textarea name="objectif" maxlength="1000" rows="3">${esc(p.objectif || "")}</textarea></label>
            <label>Résultat attendu — condition d'arrêt<textarea name="resultat_attendu" maxlength="1000" rows="3">${esc(p.resultat_attendu || "")}</textarea></label>
            <p class="qf-vide" style="margin:0">La prochaine Discovery suit ce cadrage : l'IA avance vers ce résultat et s'y arrête.</p>
            <p class="qf-erreur" id="qf-cadrage-erreur" role="alert" hidden></p>
            <div class="qf-boutons"><button class="qf-bouton qf-petit" type="submit">Enregistrer</button>
              <button type="button" class="qf-bouton qf-secondaire qf-petit" id="qf-cadrage-annuler">Annuler</button></div></form>
          <dl class="qf-dl" id="qf-cadrage-lecture"><dt>Objectif</dt><dd>${esc(p.objectif || "—")}</dd><dt>Point de départ</dt><dd>${esc(p.point_depart || "—")}${p.ecrans.filter(e => e.connu).length ? `<br>
            <select class="qf-champ" id="qf-pu-depart" data-pid="${esc(p.id)}" data-actuel="${esc(p.point_depart_ecran || "")}" aria-label="Écran de départ du parcours" title="L'écran où le parcours commence : c'est l'état initial du modèle (MBT) et le début des scénarios">
              <option value="">${p.point_depart_ecran ? "— retirer l'écran de départ —" : "Choisir l'écran de départ…"}</option>
              ${p.ecrans.filter(e => e.connu).map(e => `<option value="${esc(e.id)}" ${e.id === p.point_depart_ecran ? "selected" : ""}>${esc(e.nom || e.titre || e.id)}${e.titre && e.titre !== e.nom ? " · " + esc(e.titre) : ""}</option>`).join("")}</select>
            ${p.point_depart_ecran ? `<br><span class="qf-vide">Autres points d'entrée :</span> ${(p.departs || []).filter(d => d.ecran !== p.point_depart_ecran).map(d => `<span class="qf-statut">${esc(d.nom)} <button type="button" class="qf-lien-bouton" data-entree-retirer="${esc(d.ecran)}" data-pid="${esc(p.id)}" aria-label="Retirer ${esc(d.nom)}">✕</button></span>`).join(" ")}
              <select class="qf-champ" id="qf-pu-entree" data-pid="${esc(p.id)}" aria-label="Ajouter un point d'entrée" title="Un autre écran par lequel on entre dans ce parcours (Menu › …, Virement › …)">
                <option value="">+ Ajouter un point d'entrée…</option>
                ${p.ecrans.filter(e => e.connu && e.id !== p.point_depart_ecran && !(p.points_entree || []).includes(e.id)).map(e => `<option value="${esc(e.id)}">${esc(e.nom || e.titre || e.id)}</option>`).join("")}</select>
              <br><small class="qf-vide">Ce qui précède le départ (connexion, accueil, menu…) est l'accès : le Setup du test, grisé dans le modèle MBT, sans cas ni question.</small>`
            : (p.departs || []).length ? `<br><small class="qf-vide">Départ déduit du texte : <b>${esc(p.departs.map(d => d.nom).join(", "))}</b>. Ce qui le précède (connexion, menu…) est l'accès : le Setup du test, hors des cas MBT. Choisis l'écran ci-dessus pour le fixer.</small>`
            : '<br><small class="qf-vide">Sans écran de départ, le modèle (MBT) n’a pas d’état initial : les scénarios partent du premier écran des sessions (souvent la connexion). Choisis l’écran où le parcours commence.</small>'}` : ""}${(p.acces_depart || {}).ecran ? `<br><small class="qf-vide">${(p.acces_depart.trouve && p.acces_depart.etapes.length)
            ? "L'IA y va par : " + esc([p.acces_depart.depuis, ...p.acces_depart.etapes.map(x => x.vers)].join(" → ")) : esc(p.acces_depart.note || "")}</small>
            ${p.acces_depart.ouverture_devinee ? `<br><small class="qf-erreur">Écran d'ouverture de l'application non déclaré : « ${esc(p.acces_depart.depuis || "?")} » est deviné, d'où ce chemin.
              Choisis l'écran affiché au lancement (souvent la connexion) :</small>
              <select class="qf-champ" id="qf-ouverture" aria-label="Écran d'ouverture de l'application"><option value="">Écran d'ouverture…</option>
                ${(S.ecransDepart || []).map(e => `<option value="${esc(e.id)}">${esc(e.libelle || e.nom)}</option>`).join("")}</select>` : ""}` : ""}</dd>
          <dt>Résultat attendu (arrêt)</dt><dd>${esc(p.resultat_attendu || "—")}</dd><dt>Qui navigue</dt><dd>${esc((p.pilotes || {})[p.pilote] || p.pilote || "—")}</dd><dt>Cible</dt><dd>${esc([p.plateforme, p.environnement].filter(Boolean).join(" · ") || "—")}</dd>
          <dt>Profil de données</dt><dd>${esc(p.profil_donnees || "—")}</dd></dl>
          ${blocActionsAutorisees(p)}</div>
        <div class="qf-carte"><h3>Ce qui manque</h3>${p.alertes.length ? `<ul class="qf-alertes">${p.alertes.map(a => `<li>${esc(a)}</li>`).join("")}</ul>` : vide("Rien : le parcours est complet.")}
          <h3 style="margin-top:14px">Exigences (epics, US)</h3><p class="qf-vide" style="margin:0 0 4px">Une epic liée ici : toutes ses US prennent ce parcours, et l'agent reçoit sa connaissance quand il conçoit leurs tests.</p>
          ${p.exigences.length ? p.exigences.map(x => `<div class="qf-ligne"><span><b class="qf-mono">${esc(x.cle)}</b> ${esc(x.resume || "")}${x.type === "epic" ? `<br><small class="qf-vide">${(x.us_filles || []).length
              ? `${x.us_filles.length} US de cette epic prennent ce parcours : ${esc(x.us_filles.slice(0, 12).map(u => u.cle).join(", "))}${x.us_filles.length > 12 ? "…" : ""}`
              : "Aucune US de cette epic lue pour l'instant : elles prendront ce parcours dès qu'elles seront récupérées depuis Jira."}</small>` : ""}</span>
            <span>${esc(x.type || "")} <button type="button" class="qf-lien-bouton qf-danger" data-retirer-exigence="${esc(x.cle)}" title="Retirer cette exigence du parcours">✕</button></span></div>`).join("") : vide("Aucune exigence rattachée.")}
          <form class="qf-boutons" id="qf-pu-exigence" data-pid="${esc(p.id)}" data-exigences="${esc(JSON.stringify(p.exigences.map(x => x.cle)))}" style="margin-top:6px">
            <input class="qf-champ" name="cle" placeholder="Clés Jira d'epics ou d'US, séparées par une virgule (ex. SQ1-1, SQ1-7)" aria-label="Clés Jira à lier" required>
            <button class="qf-bouton qf-petit qf-secondaire">Lier</button></form></div></div>`,
      ecrans: () => {
        if (!p.ecrans.length) return vide("Aucun écran : déroule une session assistée pour les capturer.");
        const aValider = p.ecrans.filter(e => e.connu && e.lien !== "validé");
        return `<div class="qf-carte" id="qf-ecrans" data-pid="${esc(p.id)}">
          ${aValider.length ? `<div class="qf-barre-lot"><label class="qf-case"><input type="checkbox" id="qf-ecrans-tous"> Tout sélectionner</label>
            <span class="qf-vide" id="qf-ecrans-n">${aValider.length} écran(s) à valider</span>
            <button class="qf-bouton qf-petit" id="qf-ecrans-valider" disabled>Valider la sélection</button></div>`
            : `<p class="qf-vide">Tous les écrans du parcours sont validés.</p>`}
          ${p.ecrans.map((e, i) => {
            const libre = e.connu && e.lien !== "validé";
            const img = e.vignette ? `/api/carte/vignette/${encodeURIComponent(e.vignette)}` : "";
            return `<div class="qf-ligne qf-ligne-ecran"><span class="qf-ecran-id">${libre ? `<input type="checkbox" class="qf-ecran-choix" value="${esc(e.id)}" aria-label="Choisir ${esc(e.nom)}">` : '<span class="qf-ecran-choix-vide"></span>'}
              ${img ? `<button type="button" class="qf-vignette" data-apercu="${esc(img)}" data-titre="${esc(e.nom)}" title="Agrandir l'aperçu"><img src="${esc(img)}" alt="Aperçu de ${esc(e.nom)}" loading="lazy"></button>`
                : '<span class="qf-vignette qf-vignette-vide" title="Pas de capture pour cet écran">—</span>'}
              <span>${i + 1}. ${esc(e.nom)}${e.module ? ` <small class="qf-vide">${esc(e.module)}</small>` : ""}${e.titre && e.titre !== e.nom ? `<br><small class="qf-vide">${esc(e.titre)}</small>` : ""}</span></span>
              <span class="qf-boutons"><button type="button" class="qf-bouton qf-secondaire qf-petit" data-renommer-ecran="${esc(e.id)}" data-nom="${esc(e.nom)}" title="Donner un nom métier à cet écran">Renommer</button>
              <button type="button" class="qf-bouton qf-secondaire qf-petit" data-arrivee-ecran="${esc(e.id)}" data-nom="${esc(e.nom)}" title="Le parcours s'arrête à cet écran : les tests proposés n'iront pas plus loin">${p.point_arrivee_ecran === e.id ? "✓ Arrivée" : "Arrivée ici"}</button>
              ${libre ? `<button class="qf-bouton qf-secondaire qf-petit" data-valider-ecran="${esc(e.id)}">Valider</button>` : ""}
              ${p.ecrans.length > 1 ? `<button class="qf-bouton qf-secondaire qf-petit qf-danger" data-retirer-ecran="${esc(e.id)}" data-nom="${esc(e.nom)}" title="Cet écran ne fait pas partie du parcours : son lien quitte le Knowledge Graph, la couverture se recalcule">Retirer</button>` : ""}
              <span class="qf-statut ${e.lien === "validé" ? "qf-ok" : e.lien === "à valider" ? "qf-attente" : ""}">${esc(e.lien === "validé" ? "Validé" : e.lien === "à valider" ? "À valider" : e.lien)}</span></span></div>`;
          }).join("")}
          <p class="qf-erreur" id="qf-ecrans-erreur" role="alert" hidden></p></div>`;
      },
      scenarios: () => p.scenarios.length ? tableScenarios(p)
        : vide("Aucun scénario BDD : ils sont proposés à la fin d'une session assistée."),
      jdd: () => ongletJdd(p),
      sessions: () => p.sessions.length ? `<div class="qf-carte">${p.sessions.map(s => `<div class="qf-ligne"><span>${esc(s.id)}<br><small class="qf-vide">${esc(date(s.debut))}${s.device ? " · " + esc(s.device) : ""}</small></span>
          <span>${s.ecrans_visites ?? "—"} écran(s) · ${esc(s.statut)}</span></div>`).join("")}</div>` : vide("Aucune session déroulée."),
      historique: () => (p.historique.length ? `<div class="qf-carte">${p.historique.map(h => `<div class="qf-ligne"><span>${esc(h.action)}</span><small class="qf-vide">${esc(h.par || "")} · ${esc(date(h.date))}</small></div>`).join("")}</div>` : vide("Aucun historique."))
        + `<div class="qf-carte qf-nettoyage" id="qf-nettoyage" data-pid="${esc(p.id)}" data-nom="${esc(p.nom)}"><h3>Remettre au propre</h3>
          <p class="qf-vide">Rien n'est détruit : ce qui sort du projet est rangé dans son dossier « corbeille ». Impossible pendant une session.</p>
          <label class="qf-case"><input type="checkbox" id="qf-net-ecrans" checked> Retirer aussi de la carte les écrans et les transitions que seul ce parcours utilise (sinon ils restent dans le Knowledge Graph)</label>
          <div class="qf-boutons" style="margin-top:8px"><button type="button" class="qf-bouton qf-secondaire qf-danger" data-nettoyer="zero">Remettre le parcours à zéro</button>
            <button type="button" class="qf-bouton qf-secondaire qf-danger" data-nettoyer="supprimer">Supprimer le parcours</button></div>
          <div id="qf-net-carte" style="margin-top:10px"></div>
          <p class="qf-erreur" id="qf-net-erreur" role="alert" hidden></p></div>`,
    };
    return `<a class="qf-retour" href="#parcours">← Parcours</a>
      <div class="qf-tete-ecran"><div><h1 class="qf-titre-parcours">${esc(p.nom)} ${metier(p.statut)}</h1>
        <p class="qf-sous">${p.ecrans.length} écran(s) · ${p.scenarios.length} test(s), dont ${p.scenarios.filter(x => x.automatise).length} automatisé(s) · ${p.sessions.length} session(s)</p></div>
        <div class="qf-boutons">${(() => {
          const a = actionParcours({id: p.id, sessions: p.sessions.length, statut: p.statut, statut_atelier: p.statut_atelier, bdd: {total: p.scenarios.length},
            tests: {total: p.scenarios.length, en_echec: p.scenarios.filter(x => x.dernier === "FAIL").length},
            a_automatiser: p.scenarios.filter(x => !x.automatise).map(x => x.cle)});
          const session = `<a class="qf-bouton ${a && !p.session_active ? "qf-secondaire" : ""}" href="#session/${encodeURIComponent(p.id)}">${p.session_active ? "Reprendre la session" : "Nouvelle session assistée"}</a>`;
          const executer = p.scenarios.some(x => x.automatise) && !/executer|rejou/i.test((a || {}).href || (a || {}).libelle || "")
            ? `<a class="qf-bouton qf-secondaire" href="#executer/parcours/${encodeURIComponent(p.id)}">▶ Exécuter</a>` : "";
          return (a && !/session/.test(a.href || "") ? boutonAction(a, false) + session : session) + executer;
        })()}</div></div>
      <nav class="qf-onglets" aria-label="Espace du parcours">${ONGLETS.map(([k, l]) => `<a href="${base}/${k}" ${k === onglet ? 'aria-current="page"' : ""}>${l}</a>`).join("")}</nav>
      ${onglet === "mbt" ? await ongletMbt(p) : (contenu[onglet] || contenu.apercu)()}
      ${onglet === "ecrans" ? `<p class="qf-note"><a class="qf-lien" href="#graphe/parcours">Voir le parcours dans le Knowledge Graph, avec sa couverture par les tests</a></p>` : ""}`;
  }

  const ETAPES_AJOUT = ["Cadrer le parcours", "Démarrer la session", "Tester l'application", "Capturer écrans et actions", "Générer BDD et données"];

  async function ecranAjouter() {
    const o = (await api("/api/discovery/cadrage")).options || {};
    const opt = (l, v = x => x, t = x => x) => l.map(x => `<option value="${esc(v(x))}">${esc(t(x))}</option>`).join("");
    return `<a class="qf-retour" href="#concevoir">← Retour</a><h1 class="qf-titre">Ajouter un parcours</h1>
      <p class="qf-sous">Tu cadres le parcours ; pendant la session, l'IA capture écrans, actions et transitions, puis propose les scénarios BDD et les jeux de données.</p>
      <ol class="qf-etapes">${ETAPES_AJOUT.map((e, i) => `<li ${i === 0 ? 'aria-current="step"' : ""}>${esc(e)}</li>`).join("")}</ol>
      <form class="qf-form" id="qf-form-ajout">
        <label>Nom du parcours *<input name="nom" required maxlength="120" placeholder="Virement entre deux comptes"></label>
        <label>Objectif<textarea name="objectif" maxlength="1000" rows="2" placeholder="Ce que l'utilisateur cherche à faire"></textarea></label>
        <div class="qf-grille2"><label>Plateforme *<select name="plateforme" required>${opt(o.plateformes || [])}</select></label>
          <label>Environnement<input name="environnement" maxlength="60" list="qf-envs" placeholder="recette"><datalist id="qf-envs">${opt(o.environnements || [], x => x.nom || x, x => x.nom || x)}</datalist></label></div>
        ${champsDepartArrivee(o, {})}
        ${choixJdd(o)}
        ${choixPilote(o.pilotes || {}, "moi")}
        <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p>
        <div class="qf-boutons"><button class="qf-bouton" type="submit">Créer le parcours</button><a class="qf-bouton qf-secondaire" href="#concevoir">Annuler</a></div>
      </form>`;
  }

  /* Jeu de données du parcours, choisi à la création : un nouveau jeu (rempli pendant la session ou dans l'onglet Jeux de
     données), un profil existant du référentiel (partagé), ou une copie d'un jeu des tests (data/jdd, dépôt Robot : l'original
     n'est pas modifié). Les valeurs restent sur le poste : en hébergé, la création passe par le connecteur. */
  function choixJdd(o) {
    const profils = o.profils || [], jeux = o.jeux_tests || [];
    const groupes = {};
    jeux.forEach(j => (groupes[j.source] = groupes[j.source] || []).push(j));
    const ligne = (v, titre, aide, contenu = "") => `<label class="qf-pilote"><input type="radio" name="jdd_mode" value="${v}" ${v === "nouveau" ? "checked" : ""}>
        <span><b>${titre}</b><small class="qf-vide">${aide}</small>${contenu}</span></label>`;
    return `<fieldset class="qf-pilotes" id="qf-jdd-creation"><legend>Jeu de données</legend>
      ${ligne("nouveau", "Créer un nouveau jeu", "Vide au départ : rempli pendant la session (valeurs saisies ou proposées par l'IA) ou dans l'onglet Jeux de données.",
        `<input name="jdd_nom" maxlength="60" placeholder="Nom (par défaut PARCOURS_&lt;NOM DU PARCOURS&gt;)" style="margin-top:4px" pattern="[A-Za-z][A-Za-z0-9_]*" title="Lettres, chiffres et _">`)}
      ${profils.length ? ligne("profil", "Utiliser un jeu existant du référentiel", "Partagé : une valeur changée ici change aussi pour les autres parcours qui l'utilisent.",
        `<select name="jdd_profil" style="margin-top:4px">${profils.map(x => `<option value="${esc(x.nom)}">${esc(x.nom)} · ${x.variables} donnée(s)${x.description ? " · " + esc(x.description.slice(0, 60)) : ""}</option>`).join("")}</select>`) : ""}
      ${jeux.length ? ligne("jeu", "Reprendre un jeu des tests", "Ses champs sont copiés dans le jeu du parcours ; l'original n'est pas modifié. Un champ calculé au run est à saisir ensuite.",
        `<select name="jdd_jeu" style="margin-top:4px">${Object.entries(groupes).map(([src, l]) => `<optgroup label="${esc(src)}">${l.map(j =>
          `<option value="${esc(j.env + "|" + j.jeu)}">${esc(j.jeu)} · ${j.champs} champ(s)${j.description ? " · " + esc(j.description.slice(0, 60)) : ""}</option>`).join("")}</optgroup>`).join("")}</select>`) : ""}
      ${ligne("aucun", "Plus tard", "Aucun jeu pour l'instant : la première donnée saisie en session crée le jeu du parcours.")}
      <small class="qf-vide">Les valeurs restent sur ce poste, jamais dans la base partagée.</small></fieldset>`;
  }

  // champs du formulaire de création → choix du jeu de données envoyé avec le cadrage
  function jddDuFormulaire(corps) {
    const mode = corps.jdd_mode || "aucun", [env, jeu] = String(corps.jdd_jeu || "").split("|");
    const jdd = {mode, nom: mode === "nouveau" || mode === "jeu" ? corps.jdd_nom || "" : "", profil: mode === "profil" ? corps.jdd_profil : "",
      env: mode === "jeu" ? env : "", jeu: mode === "jeu" ? jeu : ""};
    ["jdd_mode", "jdd_nom", "jdd_profil", "jdd_jeu"].forEach(k => delete corps[k]);
    return jdd;
  }

  /* Point de départ : un écran connu de la carte (l'agent y va directement en rejouant le chemin connu) ou, à défaut,
     un texte. Résultat attendu : la condition d'arrêt du déroulé, et ce que le test devra prouver. */
  function champsDepartArrivee(o, p) {
    const ecrans = o.ecrans_carte || [], modules = {};
    S.ecransDepart = ecrans;
    ecrans.forEach(e => (modules[e.module || "Sans module"] = modules[e.module || "Sans module"] || []).push(e));
    return `<div class="qf-carte qf-depart" style="margin:0">
        <label>Point de départ (écran connu)<select name="point_depart_ecran" id="qf-depart-ecran">
          <option value="">— Autre : décrire en texte —</option>
          ${Object.entries(modules).map(([m, l]) => `<optgroup label="${esc(m)}">${l.map(e => `<option value="${esc(e.id)}" ${e.id === p.point_depart_ecran ? "selected" : ""}>${esc(e.libelle || e.nom)}${(e.doublons || []).length ? ` (+${e.doublons.length} doublon)` : ""}</option>`).join("")}</optgroup>`).join("")}</select></label>
        <div id="qf-depart-apercu"></div>
        <label id="qf-depart-texte" ${p.point_depart_ecran ? "hidden" : ""}>Point de départ (texte)<input name="point_depart" maxlength="150" value="${esc(p.point_depart_ecran ? "" : p.point_depart || "")}" placeholder="Tableau de bord"></label>
        <div id="qf-acces-depart" class="qf-vide" role="status">${ecrans.length ? "Choisis l'écran où le scénario commence : l'IA y va directement par le chemin déjà connu de la carte."
          : "Aucun écran connu pour l'instant : décris le point de départ en texte (une première session remplira la carte)."}</div>
        <label style="margin-top:8px">Résultat attendu — condition d'arrêt<textarea name="resultat_attendu" maxlength="1000" rows="2" placeholder="Ex. : l'écran « Virement effectué » s'affiche avec le montant et le bénéficiaire saisis">${esc(p.resultat_attendu || "")}</textarea></label>
        <p class="qf-vide" style="margin:0">L'IA s'arrête dès qu'elle observe ce résultat, le vérifie à l'écran (assertion du scénario), puis termine. Décris ce qui le prouve : un écran, un message, une valeur.</p></div>`;
  }

  const AIDE_PILOTE = {moi: "Tu navigues sur le miroir ; l'IA capture écrans, actions et transitions.",
    ia_confirme: "L'agent navigue ; chaque toucher et chaque saisie attend ton accord dans QAFlow.",
    ia: "L'agent navigue seul du point de départ au résultat attendu ; les actions sensibles restent bloquées par l'atelier."};
  const choixPilote = (pilotes, actuel) => `<fieldset class="qf-pilotes"><legend>Qui navigue</legend>
      ${Object.entries(pilotes).map(([k, l]) => `<label class="qf-pilote"><input type="radio" name="pilote" value="${esc(k)}" ${k === actuel ? "checked" : ""}>
        <span><b>${esc(l)}</b><small class="qf-vide">${esc(AIDE_PILOTE[k] || "")}</small></span></label>`).join("")}</fieldset>`;

  // étapes déjà automatisées qui mènent au point de départ (préambule des tests du dépôt)
  const etapesConnues = a => {
    const k = (a || {}).etapes_connues || {};
    return (k.etapes || []).length ? `<div class="qf-etapes-connues"><b>Étapes déjà automatisées pour y arriver</b> <small>(${k.tests} test(s) du dépôt, ex. ${esc(String(k.exemple).split("::").pop())})</small>
      <ol>${k.etapes.map(x => `<li>${esc(x)}</li>`).join("")}</ol><small>L'IA les reproduit à l'écran ; elles deviennent les étapes « Étant donné » du scénario.</small></div>` : "";
  };

  /* Aperçu de l'écran de départ choisi : sa miniature, son titre, ses identifiants ; ses doublons (même écran relevé
     plusieurs fois) se fusionnent d'un clic, l'écran gardé étant celui-ci. */
  function apercuDepart(e) {
    if (!e) return "";
    const n = (e.doublons || []).length;
    return `<div class="qf-apercu-depart">${e.vignette ? `<img src="/api/carte/miniature/${encodeURIComponent(e.vignette)}" alt="Aperçu de l'écran ${esc(e.libelle || e.nom)}" loading="lazy">` : '<div class="qf-apercu-vide">pas d’aperçu</div>'}
      <div><b>${esc(e.libelle || e.nom)}</b><br><small class="qf-vide">${esc([e.titre && e.titre !== e.nom ? "titre « " + e.titre + " »" : "", e.module, `${e.elements || 0} élément(s)`, e.id].filter(Boolean).join(" · "))}</small>
        ${n ? `<p class="qf-vide" style="margin:6px 0 0">⚠ Le même écran a été relevé ${n + 1} fois (même titre, même image). <button type="button" class="qf-bouton qf-petit qf-secondaire" data-fusion-garder="${esc(e.id)}" data-fusion-autres="${esc(e.doublons.join(","))}">Fusionner en un seul écran</button></p>` : ""}</div></div>`;
  }
  document.addEventListener("click", async e => {  // fusion des doublons d'un écran de départ : l'écran affiché est gardé
    const b = e.target.closest("[data-fusion-garder]");
    if (!b) return;
    const autres = b.dataset.fusionAutres.split(",").filter(Boolean);
    if (!confirm(`Fusionner ${autres.length} relevé(s) en double dans cet écran ? Leurs éléments, locators, tests et anciens identifiants sont gardés.`)) return;
    b.disabled = true;
    try {
      await api("/api/recalibrage/decision", {method: "POST", body: {decision: "fusionner", garder: b.dataset.fusionGarder, autres, rapport: false}});
      S.ecransDepart = await api("/api/discovery/ecrans-depart");
      b.closest("p").textContent = "✓ Écrans fusionnés.";
    } catch (err) { b.disabled = false; alert(err.message); }
  });
  /* Choix de l'écran de départ en carrousel : recherche (nom, titre, module) et miniatures légères (JPEG réduit, chargé
     à l'affichage) ; un clic choisit. La liste déroulante d'origine reste la source (masquée) : même enregistrement. */
  function carrouselDepart(sel, liste, autreTexte) {
    if (!sel) return;
    sel.closest("label, dd")?.querySelector(".qf-carrousel")?.remove();
    sel.parentElement.querySelector(":scope > .qf-carrousel")?.remove();
    sel.classList.add("qf-masque");
    const carte = e => `<button type="button" role="option" class="qf-ec-carte" data-ec="${esc(e.id)}" aria-selected="${e.id === sel.value}"
        data-q="${esc([e.libelle, e.nom, e.titre, e.module, e.id].filter(Boolean).join(" ").toLowerCase())}" title="${esc((e.titre || e.libelle || "") + " · " + e.id)}">
        ${e.vignette ? `<img loading="lazy" decoding="async" alt="" src="/api/carte/miniature/${encodeURIComponent(e.vignette)}">` : '<span class="qf-ec-vide">pas d’aperçu</span>'}
        <b>${esc(e.libelle || e.nom)}</b><small>${esc(e.module || "")}${(e.doublons || []).length ? ` · +${e.doublons.length} doublon` : ""}</small></button>`;
    const z = document.createElement("div");
    z.className = "qf-carrousel";
    z.innerHTML = `<input type="search" class="qf-champ" placeholder="Rechercher un écran de départ (nom, titre, module)…" aria-label="Rechercher un écran de départ">
      <div class="qf-carrousel-bande" role="listbox" aria-label="Écrans de départ">
        ${autreTexte ? `<button type="button" role="option" class="qf-ec-carte qf-ec-autre" data-ec="" aria-selected="${!sel.value}" data-q="autre texte"><span class="qf-ec-vide">✎</span><b>Autre</b><small>décrire en texte</small></button>` : ""}
        ${[...(liste || [])].sort((x, y) => (y.id === sel.value) - (x.id === sel.value)).map(carte).join("")}</div>`;  // l'écran choisi en tête
    sel.insertAdjacentElement("afterend", z);
    const q = z.querySelector("input"), bande = z.querySelector(".qf-carrousel-bande");
    q.oninput = () => { const t = q.value.trim().toLowerCase(); bande.querySelectorAll("[data-ec]").forEach(b => { b.hidden = !!t && !b.dataset.q.includes(t); }); };
    bande.onclick = e => {
      const b = e.target.closest("[data-ec]");
      if (!b || b.dataset.ec === sel.value) return;
      bande.querySelectorAll("[data-ec]").forEach(x => x.setAttribute("aria-selected", String(x === b)));
      sel.value = b.dataset.ec;
      sel.dispatchEvent(new Event("change", {bubbles: true}));
    };
    const choisi = bande.querySelector('[aria-selected="true"]');
    if (choisi) choisi.scrollIntoView({block: "nearest", inline: "center"});
  }

  async function garnirDepartFiche() {  // fiche du parcours : tous les écrans connus, sans doublons, et l'aperçu du départ
    const sel = $("#qf-pu-depart");
    if (!sel) return;
    if (!S.ecransDepart) {  // première fois : on attend la liste ; ensuite, la liste en mémoire s'affiche tout de suite
      try { S.ecransDepart = await api("/api/discovery/ecrans-depart"); } catch (e) { return; }
    } else {
      api("/api/discovery/ecrans-depart").then(l => { S.ecransDepart = l; }).catch(() => {});  // rafraîchie en arrière-plan
    }
    if (!document.body.contains(sel)) return;
    const v = sel.dataset.actuel ?? sel.value, l = S.ecransDepart;  // l'écran enregistré, même absent des écrans du parcours
    sel.innerHTML = `<option value="">${v ? "— retirer l'écran de départ —" : "Choisir l'écran de départ…"}</option>`
      + l.map(e => `<option value="${esc(e.id)}" ${e.id === v ? "selected" : ""}>${esc(e.libelle)}${e.doublons.length ? ` (+${e.doublons.length} doublon)` : ""}</option>`).join("");
    if (v && !l.some(e => e.id === v)) sel.insertAdjacentHTML("beforeend", `<option value="${esc(v)}" selected>${esc(v)} (fusionné)</option>`);
    carrouselDepart(sel, l, false);
    const ouv = $("#qf-ouverture");  // écran d'ouverture à déclarer : la liste arrive avec les écrans
    if (ouv && ouv.options.length < 2) ouv.insertAdjacentHTML("beforeend", l.map(e => `<option value="${esc(e.id)}">${esc(e.libelle || e.nom)}</option>`).join(""));
    let ap = $("#qf-pu-apercu");
    if (!ap) { ap = document.createElement("div"); ap.id = "qf-pu-apercu"; (sel.parentElement.querySelector(".qf-carrousel") || sel).insertAdjacentElement("afterend", ap); }
    ap.innerHTML = apercuDepart(l.find(e => e.id === v));
  }

  function brancherDepart(f) {
    const sel = f.querySelector("#qf-depart-ecran");
    if (!sel) return;
    carrouselDepart(sel, S.ecransDepart || [], true);
    const z = f.querySelector("#qf-acces-depart"), texte = f.querySelector("#qf-depart-texte");
    const maj = async () => {
      texte.hidden = !!sel.value;
      const ap = f.querySelector("#qf-depart-apercu");
      if (ap) ap.innerHTML = apercuDepart((S.ecransDepart || []).find(e => e.id === sel.value));
      if (!sel.value) return;
      z.textContent = "Calcul du chemin depuis l'ouverture de l'application…";
      try {
        const a = await api(`/api/qaflow/acces-depart?ecran=${encodeURIComponent(sel.value)}&plateforme=${encodeURIComponent((f.plateforme || {}).value || "")}`);
        z.innerHTML = (a.trouve && a.etapes.length
          ? `<b>Pour y arriver, l'IA rejoue :</b> ${[esc(a.depuis), ...a.etapes.map(x => `<span title="${esc(x.action)}">${esc(x.vers)}</span>`)].join(" → ")}<br><small>${esc(a.note)}</small>`
          : esc(a.note)) + etapesConnues(a);
      } catch (e) { z.textContent = e.message; }
    };
    sel.onchange = maj;
    if (f.plateforme) f.plateforme.addEventListener("change", maj);
    if (sel.value) maj();
  }

  function brancherAjout() {
    const f = $("#qf-form-ajout");
    if (!f) return;
    brancherDepart(f);
    f.onsubmit = async e => {
      e.preventDefault();
      const corps = Object.fromEntries([...new FormData(f)].map(([k, v]) => [k, String(v).trim()]));
      if (corps.point_depart_ecran) corps.point_depart = "";  // le nom de l'écran choisi devient le point de départ
      corps.jdd = jddDuFormulaire(corps);
      try {
        const p = await api("/api/discovery/cadrage", {method: "POST", body: corps});
        const j = p.jdd_creation || {};
        if (j.erreur) alert(`Parcours créé, mais le jeu de données n'a pas pu être préparé : ${j.erreur}
Choisis-le dans l'onglet Jeux de données du parcours.`);
        else if ((j.a_saisir || []).length) alert(`Jeu ${j.profil} créé depuis ${j.jeu} : ${j.repris.length} donnée(s) reprise(s). À saisir dans l'onglet Jeux de données (valeurs calculées au run ou secrètes) : ${j.a_saisir.join(", ")}.`);
        location.hash = `#parcours/${encodeURIComponent(p.id)}${j.profil ? "/jdd" : ""}`;
      } catch (err) { const z = $("#qf-erreur"); z.textContent = err.message; z.hidden = false; }
    };
  }

  /* ------------------------------------------------------------------ Concevoir › User Stories */
  const US_VUE = {espace: "", sprint: "", statut: "", q: ""};
  const US_STATUT = s => /^Couverte/.test(s) ? "qf-ok" : s === "Non testable" ? "qf-ko" : s === "Détectée" ? "" : "qf-cours";
  const CAS_STATUT = {"Validé": "qf-ok", "Publié": "qf-ok", "Rejeté": "qf-ko", "Proposé": "qf-cours"};

  function usTable() {
    const u = S.us, t = US_VUE.q.trim().toLowerCase();
    const nomSquad = Object.fromEntries(u.espaces.map(e => [e.projet_jira, e.nom || e.projet_jira]));
    const l = u.file.filter(x => (!US_VUE.espace || x.espace === US_VUE.espace) && (!US_VUE.sprint || (x.sprints || []).includes(US_VUE.sprint))
      && (!US_VUE.statut || x.statut === US_VUE.statut) && (!t || `${x.cle} ${x.resume}`.toLowerCase().includes(t)))
      .sort((a, b) => a.cle.localeCompare(b.cle, "fr", {numeric: true}));
    const chercherJira = t.length >= 2 ? `<div class="qf-boutons" style="margin-top:10px"><button type="button" class="qf-bouton qf-secondaire qf-petit" id="qf-us-chercher">Chercher « ${esc(US_VUE.q.trim())} » dans Jira</button>
        <span class="qf-vide">par clé ou par titre, dans les squads de l'application — lecture seule</span></div><div id="qf-us-trouvees"></div>` : "";
    if (!l.length) return vide(u.file.length ? "Aucune US ne correspond à ces filtres." : "Aucune US suivie : récupère un sprint depuis Jira, ou cherche une US par sa clé.") + chercherJira;
    return `<p class="qf-vide">${l.length} US${l.length !== u.file.length ? ` sur ${u.file.length}` : ""}</p>
      <table class="qf-table qf-us-table"><thead><tr><th>Clé</th><th>Titre</th><th>Squad</th><th>Sprint</th><th>Statut Jira</th><th>Conception</th><th>Cas</th><th>Tests liés</th></tr></thead><tbody>
      ${l.map(x => `<tr data-us="${esc(x.cle)}" tabindex="0" role="link" aria-label="Ouvrir ${esc(x.cle)}"><td class="qf-mono"><a class="qf-lien" href="#us/${encodeURIComponent(x.cle)}">${esc(x.cle)}</a></td><td>${esc(x.resume)}</td>
        <td>${esc(nomSquad[x.espace] || x.espace)}</td><td>${esc((x.sprints || []).join(", ") || "—")}</td><td>${esc(x.statut_jira || "—")}</td>
        <td><span class="qf-statut ${US_STATUT(x.statut)}">${esc(x.statut)}</span>${x.alertes ? ` <span class="qf-statut qf-attente" title="US modifiée dans Jira depuis l'analyse">à revoir</span>` : ""}</td>
        <td>${x.cas || "—"}</td><td>${(x.tests_lies || []).length || "—"}</td></tr>`).join("")}</tbody></table>${chercherJira}`;
  }

  function usOptionsSprint() {
    const sp = S.us.sprints;
    if (!sp) return `<option value="">Lecture des sprints…</option>`;
    const etat = {active: "en cours", future: "à venir", closed: "terminé"};
    const groupes = S.us.espaces.filter(e => !US_VUE.espace || e.projet_jira === US_VUE.espace).map(e => {
      const l = (sp[e.projet_jira] || {}).sprints || [];
      return l.length ? `<optgroup label="${esc(e.nom || e.projet_jira)}">${l.map(s => `<option value="${esc(s.nom)}" data-id="${esc(s.id)}" ${s.nom === US_VUE.sprint ? "selected" : ""}>${esc(s.nom)} · ${etat[s.etat] || esc(s.etat)}</option>`).join("")}</optgroup>` : "";
    }).join("");
    return `<option value="">Tous les sprints</option>${groupes}`;
  }

  async function ecranUs(arg) {
    if (arg) return ecranUsDetail(arg);
    const [esp, file] = await Promise.all([api("/api/testabilite/espaces"), api("/api/testabilite/file")]);
    S.us = {espaces: esp.espaces || [], file, sprints: (S.us || {}).sprints || null};
    const statuts = [...new Set(file.map(x => x.statut))].sort();
    return `<a class="qf-retour" href="#concevoir">← Concevoir</a><h1 class="qf-titre">User Stories</h1>
      <p class="qf-sous">Les US de tes squads : choisis une squad et un sprint, ou cherche une US par sa clé ou son titre, puis conçois ses cas de test.</p>
      ${S.us.espaces.length ? "" : `<p class="qf-erreur">Aucune squad réglée pour cette application : Paramètres › Configuration › Politique des US.</p>`}
      <div class="qf-carte qf-ligne-form" id="qf-us-filtres">
        <label class="qf-us-champ">Squad<select class="qf-champ" id="qf-us-espace"><option value="">Toutes les squads</option>${S.us.espaces.map(e => `<option value="${esc(e.projet_jira)}" ${e.projet_jira === US_VUE.espace ? "selected" : ""}>${esc(e.nom || e.projet_jira)} · ${esc(e.projet_jira)}</option>`).join("")}</select></label>
        <label class="qf-us-champ">Sprint<select class="qf-champ" id="qf-us-sprint">${usOptionsSprint()}</select></label>
        <label class="qf-us-champ">Conception<select class="qf-champ" id="qf-us-statut"><option value="">Tous les états</option>${statuts.map(s => `<option ${s === US_VUE.statut ? "selected" : ""}>${esc(s)}</option>`).join("")}</select></label>
        <label class="qf-us-champ" style="flex:2">Recherche<input class="qf-champ" id="qf-us-q" type="search" placeholder="Clé (ex. DEMO-310) ou mots du titre" value="${esc(US_VUE.q)}"></label>
        <button type="button" class="qf-bouton qf-secondaire" id="qf-us-jira" title="Lit dans Jira (lecture seule) les US du sprint choisi, sinon celles de la politique de chaque squad">Récupérer depuis Jira</button>
        <label class="qf-bouton qf-secondaire" style="cursor:pointer" title="Projet sans Jira : importe des US depuis un fichier JSON (squad, us : clé, résumé, description, critères, epic). Rien ne part vers Jira ni Xray.">Importer un fichier<input type="file" id="qf-us-fichier" accept=".json" hidden></label></div>
      <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p><p class="qf-vide" id="qf-us-bilan" hidden></p>
      <div class="qf-carte" id="qf-us-liste">${usTable()}</div>`;
  }

  function brancherUs(arg) {
    if (arg) return brancherUsDetail(arg);
    const fichierUs = $("#qf-us-fichier");
    if (fichierUs) fichierUs.onchange = async () => {
      const f = fichierUs.files[0];
      if (!f) return;
      erreur("");
      try { const r = await api("/api/testabilite/importer", {method: "POST", body: {contenu: await f.text()}}); alert(`${r.importees} US importée(s) dans la squad ${r.squad}.`); afficher(); }
      catch (err) { erreur(err.message); }
    };
    const liste = $("#qf-us-liste");
    if (!liste) return;
    const redessiner = () => { liste.innerHTML = usTable(); };
    const sel = $("#qf-us-sprint");
    $("#qf-us-espace").onchange = ev => { US_VUE.espace = ev.target.value; US_VUE.sprint = ""; sel.innerHTML = usOptionsSprint(); redessiner(); };
    sel.onchange = () => { US_VUE.sprint = sel.value; redessiner(); };
    $("#qf-us-statut").onchange = ev => { US_VUE.statut = ev.target.value; redessiner(); };
    $("#qf-us-q").oninput = ev => { US_VUE.q = ev.target.value; redessiner(); };
    if (!S.us.sprints) api("/api/testabilite/sprints").then(sp => { S.us.sprints = sp; if ($("#qf-us-sprint")) $("#qf-us-sprint").innerHTML = usOptionsSprint(); })
      .catch(() => { S.us.sprints = {}; if ($("#qf-us-sprint")) $("#qf-us-sprint").innerHTML = usOptionsSprint(); });
    $("#qf-us-jira").onclick = async ev => {
      const b = ev.currentTarget, id = (sel.selectedOptions[0] || {dataset: {}}).dataset.id || "", z = $("#qf-us-bilan");
      b.disabled = true; b.textContent = "Lecture de Jira…"; erreur("");
      try {
        const r = await api("/api/testabilite/detecter", {method: "POST", body: id ? {sprint: id} : {}});
        S.us.file = await api("/api/testabilite/file");
        z.hidden = false; z.textContent = `${r.us} US lue(s) dans Jira (${esc(r.portee)}) : ${r.nouvelles} nouvelle(s), ${r.deja_couvertes} déjà couverte(s).${(r.messages || []).length ? " " + r.messages.join(" ") : ""}`;
        redessiner();
      } catch (err) { erreur(err.message); }
      b.disabled = false; b.textContent = "Récupérer depuis Jira";
    };
    liste.onclick = async ev => {
      const s = ev.target.closest("[data-suivre]");
      if (s) {
        s.disabled = true; erreur("");
        try { await api("/api/testabilite/suivre", {method: "POST", body: {cle: s.dataset.suivre}}); location.hash = `#us/${encodeURIComponent(s.dataset.suivre)}`; }
        catch (err) { s.disabled = false; erreur(err.message); }
        return;
      }
      if (ev.target.closest("#qf-us-chercher")) {
        const z = $("#qf-us-trouvees");
        z.innerHTML = vide("Recherche dans Jira…");
        try {
          const r = await api(`/api/testabilite/chercher?q=${encodeURIComponent(US_VUE.q.trim())}`);
          const neuves = r.resultats.filter(x => !x.suivie);
          z.innerHTML = (r.message ? `<p class="qf-vide">${esc(r.message)}</p>` : "") + (neuves.length ? `<table class="qf-table" style="margin-top:8px"><thead><tr><th>Clé</th><th>Titre</th><th>Statut Jira</th><th></th></tr></thead><tbody>
            ${neuves.map(x => `<tr><td class="qf-mono">${esc(x.cle)}</td><td>${esc(x.resume)}${x.type ? ` <small class="qf-vide">${esc(x.type)}</small>` : ""}</td><td>${esc(x.statut_jira || "—")}</td>
              <td><button type="button" class="qf-bouton qf-petit" data-suivre="${esc(x.cle)}">Concevoir cette US</button></td></tr>`).join("")}</tbody></table>`
            : r.message ? "" : vide("Rien de plus dans Jira : les US trouvées sont déjà dans la liste ci-dessus."));
        } catch (err) { z.innerHTML = `<p class="qf-erreur">${esc(err.message)}</p>`; }
        return;
      }
      const tr = ev.target.closest("tr[data-us]");
      if (tr && !ev.target.closest("a")) location.hash = `#us/${encodeURIComponent(tr.dataset.us)}`;
    };
    liste.onkeydown = ev => { const tr = ev.target.closest && ev.target.closest("tr[data-us]"); if (tr && ev.key === "Enter") location.hash = `#us/${encodeURIComponent(tr.dataset.us)}`; };
  }

  function usCorps(u) {
    const cas = (u.cas || []).filter(c => c.statut !== "Regroupé"), valides = cas.filter(c => c.statut === "Validé").length;
    const gravite = {haute: "qf-ko", moyenne: "qf-attente", basse: ""};
    const acceptes = cas.filter(c => ["Validé", "Publié"].includes(c.statut)).length;
    const ia = u.ia || {}, iaEtat = u.ia_etat || {}, iaPossible = ia.fournisseur && ia.fournisseur !== "aucun";
    // l'IA n'est proposée en premier que si elle a quelque chose de nouveau à lire ; sinon le bouton le dit
    const titreIa = !iaPossible ? `IA non disponible pour ce traitement${ia.detail ? " : " + ia.detail : ""}`
      : iaEtat.en_cours ? "L'agent analyse déjà cette US : ses propositions arriveront ici"
      : iaEtat.a_jour ? `L'US n'a pas changé depuis l'analyse par l'IA du ${date(iaEtat.date)} : aucun appel ne sera fait sans ta confirmation`
        : "Un seul appel à l'IA : elle relève ce qui manque à l'US et propose des cas de test, tous « à valider »";
    const boutonIa = libelle => `<button type="button" class="qf-bouton qf-secondaire qf-petit" data-us-action="analyser-ia" ${iaPossible && !iaEtat.en_cours ? "" : "disabled"} title="${esc(titreIa)}">${iaEtat.en_cours ? `<span class="qf-cb-roue" aria-hidden="true"></span>L'agent analyse…` : libelle}</button>`;
    const bandeauIa = iaEtat.en_cours ? `<p class="qf-carte qf-vide" id="qf-us-attente"><span class="qf-cb-roue" aria-hidden="true"></span> L'agent analyse cette US : ses constats et ses cas de test s'afficheront ici tout seuls.
        ${iaEtat.demande ? `<a class="qf-lien" href="#agent/${encodeURIComponent(iaEtat.demande)}">Suivre la demande ${esc(iaEtat.demande)}</a>` : ""}</p>`
      : iaEtat.echec ? `<p class="qf-carte qf-us-alerte">La dernière analyse par l'IA n'a pas abouti (${esc(iaEtat.echec)})${iaEtat.demande ? ` — demande ${esc(iaEtat.demande)}` : ""}. Tu peux la relancer.</p>` : "";
    const alertes = (u.alertes || []).slice(-1).map(a => `<p class="qf-carte qf-us-alerte">⚠ ${esc(a.message)} <small class="qf-vide">${esc(date(a.date))}</small> — relis les cas ci-dessous ; l'analyse peut être relancée.</p>`).join("");
    return `${alertes}${bandeauIa}<div class="qf-grille2">
        <div class="qf-carte"><div class="qf-tache-tete"><h3 style="margin:0">Description</h3><button type="button" class="qf-bouton qf-secondaire qf-petit" data-us-action="relire" title="Relit cette US dans Jira (lecture seule) : si elle a changé, c'est signalé">Relire dans Jira</button></div>
          <p class="qf-us-texte">${esc(u.description || "—")}</p>
          <h3 style="margin-top:12px">Critères d'acceptation</h3><p class="qf-us-texte">${esc(u.criteres_jira || "Aucun critère identifié dans Jira.")}</p></div>
        <div class="qf-carte"><div class="qf-tache-tete"><h3 style="margin:0">Testabilité</h3><div class="qf-boutons"><button type="button" class="qf-bouton qf-secondaire qf-petit" data-us-action="analyser" title="Analyse par règles, sans IA : critères, cas d'erreur, données, termes vagues">${(u.constats || []).length ? "Réanalyser (règles)" : "Analyser (règles)"}</button>${boutonIa("Analyser avec l'IA")}</div></div>
          ${iaEtat.date && !iaEtat.en_cours && !iaEtat.echec ? `<p class="qf-vide">Analyse par l'IA du ${esc(date(iaEtat.date))} · ${iaEtat.a_jour ? "l'US n'a pas changé depuis" : "<b>l'US a changé depuis</b> : l'IA peut la relire"}.</p>` : ""}
          ${(u.constats || []).length ? u.constats.map(c => `<div class="qf-ligne"><span>${esc(c.message)}${c.extrait ? `<br><small class="qf-vide">« ${esc(c.extrait)} »</small>` : ""}</span><span class="qf-statut ${gravite[c.gravite] || ""}">${esc(c.gravite || "")}${c.source && c.source !== "règles" ? " · IA" : ""}</span></div>`).join("")
            : vide("Pas encore analysée : l'analyse relève ce qui manque à l'US pour être testée (critères, cas d'erreur, données).")}
          ${(u.tests_lies || []).length ? `<p class="qf-vide" style="margin-top:8px">Tests déjà liés dans Jira : ${u.tests_lies.map(esc).join(", ")}</p>` : ""}</div></div>
      <div class="qf-carte" style="margin-top:14px"><div class="qf-tache-tete"><h3 style="margin:0">Cas de test <small class="qf-vide">${cas.length}${valides ? ` · ${valides} validé(s)` : ""}</small></h3>
          <div class="qf-boutons"><button type="button" class="qf-bouton qf-secondaire qf-petit" data-us-action="proposer-cas" title="Sans IA : un squelette par critère d'acceptation, plus un cas d'erreur s'il manque. Ce que les règles ne savent pas est marqué « à préciser »">Proposer des cas (règles)</button>
            ${boutonIa("Proposer avec l'IA")}
            <button type="button" class="qf-bouton qf-secondaire qf-petit" data-us-action="publier" ${valides ? "" : "disabled"} title="Crée dans Xray les cas validés et les lie à l'US">Publier dans Xray (${valides})</button>
            ${acceptes ? `<a class="qf-bouton qf-petit" href="#automatiser/us" data-us-automatiser title="${acceptes} cas accepté(s)">Automatiser →</a>` : ""}</div></div>
        ${cas.length ? cas.map(c => `<details class="qf-us-cas" data-cas="${esc(c.id)}" ${c.statut === "Proposé" ? "open" : ""}><summary><b>${esc(c.titre)}</b> <span class="qf-statut ${CAS_STATUT[c.statut] || ""}">${esc(c.statut)}</span>
            ${c.cle_xray ? `<small class="qf-mono qf-vide">${esc(c.cle_xray)}</small>` : ""}<small class="qf-vide">${esc(c.source || "")}</small></summary>
          ${["Publié", "Regroupé"].includes(c.statut) ? `<pre class="qf-us-gherkin">${esc(c.gherkin_publie || c.gherkin || "")}</pre>`
            : `<textarea class="qf-champ qf-us-gherkin" rows="${Math.min(12, Math.max(4, (c.gherkin || "").split("\n").length + 1))}" aria-label="Scénario Gherkin du cas">${esc(c.gherkin || "")}</textarea>
          ${((c.verification || {}).bdd || []).length ? `<ul class="qf-alertes">${c.verification.bdd.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
          <div class="qf-boutons"><button type="button" class="qf-bouton qf-secondaire qf-petit" data-us-cas="enregistrer">Enregistrer</button>
            <button type="button" class="qf-bouton qf-petit" data-us-cas="valider" ${c.statut === "Validé" ? "disabled" : ""}>${c.statut === "Validé" ? "✓ Validé" : "Valider"}</button>
            <button type="button" class="qf-bouton qf-secondaire qf-petit qf-danger" data-us-cas="rejeter" ${c.statut === "Rejeté" ? "disabled" : ""}>Rejeter</button></div>`}</details>`).join("")
          : vide("Aucun cas de test : propose-les par règles (squelettes à compléter) ou avec l'IA.")}
        ${cas.length && !acceptes ? `<p class="qf-vide" style="margin-top:8px">« Automatiser » apparaît dès qu'un cas est validé.</p>` : ""}</div>`;
  }

  async function ecranUsDetail(cle) {
    const [u, pl] = await Promise.all([api(`/api/testabilite/us/${encodeURIComponent(cle)}`), api("/api/qaflow/parcours").catch(() => [])]);
    S.usDetail = u;
    S.parcoursUs = Array.isArray(pl) ? pl : (pl.parcours || []);
    const sprints = Object.values(u.sprints || {}).map(s => s.nom).join(", ");
    return `<a class="qf-retour" href="#us">← User Stories</a><h1 class="qf-titre"><span class="qf-mono">${esc(u.cle)}</span> ${esc(u.resume)}</h1>
      <p class="qf-sous">${esc((u.politique || {}).nom || u.espace)}${sprints ? ` · ${esc(sprints)}` : ""} · Jira : ${esc(u.statut_jira || "—")}${u.assigne ? ` · ${esc(u.assigne)}` : ""}
        · conception : <span class="qf-statut ${US_STATUT(u.statut)}" id="qf-us-etat">${esc(u.statut)}</span></p>
      ${blocSujetUs(u)}
      <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p><p class="qf-carte qf-vide" id="qf-us-info" role="status" hidden></p><div id="qf-us-corps">${usCorps(u)}</div>`;
  }

  /* Sujet de l'US : le module de l'application qu'elle touche (confirmé, appris par l'epic ou deviné) et ce que l'agent
     reçoit sur ce module. Un clic pour confirmer, une liste pour corriger. */
  // Statut d'un scénario ou d'un test : UN libellé et UNE couleur par statut, quel que soit l'écran.
  const STATUTS = {"validé": ["Validé", "qf-ok"], "valide": ["Validé", "qf-ok"], "approuvé": ["Validé", "qf-ok"], "automatisé": ["Automatisé", "qf-ok"],
    "brouillon": ["À valider", "qf-attente"], "à valider": ["À valider", "qf-attente"], "a valider": ["À valider", "qf-attente"], "à relire": ["À valider", "qf-attente"],
    "périmé": ["Périmé", "qf-perime"], "écarté": ["Écarté", "qf-perime"], "rejeté": ["Écarté", "qf-perime"],
    "échec": ["En échec", "qf-ko"], "échoué": ["En échec", "qf-ko"], "en cours": ["En cours", "qf-cours"]};
  function pastille(statut) {
    const [lib, cl] = STATUTS[String(statut || "brouillon").trim().toLowerCase()] || [String(statut || ""), ""];
    return `<span class="qf-statut ${cl}">${esc(lib)}</span>`;
  }
  const SOURCE_MODULE = {"confirmé": ["Confirmé", "qf-ok"], "lié": ["Lié au parcours", "qf-ok"], epic: ["Appris par l'epic", "qf-ok"], "deviné": ["Deviné", "qf-attente"], aucun: ["Aucun", ""]};
  function blocSujetUs(u) {
    const s = u.sujet || {}, r = s.rattachement || {module: "", source: "aucun", raison: "", candidats: []}, k = s.connaissance || {};
    const [lib, cl] = SOURCE_MODULE[r.source] || [r.source, ""];
    const choix = [...new Set([r.module, ...(r.candidats || []).map(c => c.module)].filter(Boolean))];
    const epic = u.epic && u.epic.cle ? `Epic <span class="qf-mono">${esc(u.epic.cle)}</span>${u.epic.resume ? " · " + esc(u.epic.resume) : ""}` : "Aucun epic lu dans Jira";
    return `<section class="qf-carte" id="qf-us-sujet" aria-label="Sujet de l'US"><div class="qf-tache-tete"><h3 style="margin:0">Sujet</h3><small class="qf-vide">${epic}</small></div>
      <p class="qf-sujet-ligne">Module : <b>${esc(r.module || "—")}</b> <span class="qf-statut ${cl}" title="${esc(r.raison || "")}">${esc(lib)}</span>
        ${r.module ? `<small class="qf-vide">${(k.ecrans || []).length} écran(s) · ${(k.regles || []).length} règle(s) · ${(k.verifications || []).length} vérification(s)</small>` : ""}
        <span class="qf-aide" tabindex="0" title="${r.module ? `L'agent reçoit avec l'US la connaissance de ce module, dont ${(k.a_verifier || []).length} vérification(s) à vérifier. ${esc(r.raison || "")}` : "Sans module, l'agent ne reçoit que l'US."}">?</span></p>
      <div class="qf-boutons">${r.module && r.source !== "confirmé" ? `<button type="button" class="qf-bouton qf-petit" data-us-module="${esc(r.module)}">Confirmer « ${esc(r.module)} »</button>` : ""}
        <select class="qf-champ" id="qf-us-module-choix" aria-label="Choisir le module"><option value="">Changer de module…</option>${choix.map(m => `<option value="${esc(m)}">${esc(m)}</option>`).join("")}<option value="__autre">Autre…</option><option value="__aucun">Aucun module</option></select></div>
      ${blocParcoursUs(s)}${blocScenariosUs(u)}</section>`;
  }
  // Scénarios du parcours (issus du modèle) qui couvrent déjà cette US : à rapprocher de ses cas de test, pour ne pas écrire deux fois le même.
  function blocScenariosUs(u) {
    const l = u.scenarios_parcours || [];
    if (!l.length) return "";
    return `<p style="margin:12px 0 4px">Scénarios du parcours qui couvrent cette US : <b>${l.length}</b>
        <span class="qf-aide" tabindex="0" title="Avant d'écrire un cas pour cette US, vérifie qu'un de ces scénarios ne le fait pas déjà.">?</span></p>
      <ul class="qf-liste-simple" style="margin:0 0 4px">${l.map(x => `<li><a class="qf-lien" href="#design/${encodeURIComponent(x.cle)}">${esc(x.titre || x.cle)}</a> ${pastille(x.statut)}</li>`).join("")}</ul>`;
  }
  function blocParcoursUs(s) {
    const r = s.parcours || {parcours: "", nom: "", source: "aucun", raison: "", candidats: []}, k = s.connaissance_parcours || {};
    const [lib, cl] = SOURCE_MODULE[r.source] || [r.source, ""];
    const mm = k.modele_mbt || {};
    const tous = (S.parcoursUs || []).filter(p => p.id !== r.parcours);
    return `<p class="qf-sujet-ligne" style="margin-top:12px">Parcours : <b>${r.parcours ? `<a class="qf-lien" href="#parcours/${encodeURIComponent(r.parcours)}">${esc(r.nom || r.parcours)}</a>` : "—"}</b>
        <span class="qf-statut ${cl}" title="${esc(r.raison || "")}">${esc(lib)}</span>
        ${r.parcours ? `<small class="qf-vide">${(k.regles || []).length} règle(s) · ${(k.observations || []).length} observation(s) · MBT ${(mm.etats || []).length} état(s) · ${(k.scenarios_existants || []).length} scénario(s)</small>` : ""}
        <span class="qf-aide" tabindex="0" title="${r.parcours ? `L'agent reçoit aussi le parcours : cadrage, règles, observations, modèle MBT et scénarios déjà écrits (à ne pas dupliquer). ${esc(r.raison || "")}` : "Sans parcours, l'agent ne connaît ni le cadrage, ni le modèle MBT, ni les scénarios existants."}">?</span></p>
      <div class="qf-boutons">${r.parcours && !["confirmé", "lié"].includes(r.source) ? `<button type="button" class="qf-bouton qf-petit" data-us-parcours="${esc(r.parcours)}">Confirmer « ${esc(r.nom || r.parcours)} »</button>` : ""}
        ${r.parcours && r.source !== "lié" && S.usDetail && S.usDetail.epic && S.usDetail.epic.cle ? `<button type="button" class="qf-bouton qf-petit qf-secondaire" data-us-lier-epic="${esc(r.parcours)}" title="Toutes les US de cette epic prendront ce parcours">Lier l'epic ${esc(S.usDetail.epic.cle)} à ce parcours</button>` : ""}
        <select class="qf-champ" id="qf-us-parcours-choix" aria-label="Choisir le parcours"><option value="">Changer de parcours…</option>${tous.map(p => `<option value="${esc(p.id)}">${esc(p.nom)}</option>`).join("")}<option value="__aucun">Aucun parcours</option></select></div>`;
  }

  function brancherUsDetail(cle) {
    const zone = $("#qf-us-corps");
    if (!zone) return;
    const confirmerModule = async m => {
      erreur("");
      try { await api(`/api/testabilite/us/${encodeURIComponent(cle)}/module`, {method: "POST", body: {module: m}}); afficher(); }
      catch (err) { erreur(err.message); }
    };
    document.querySelectorAll("[data-us-module]").forEach(b => b.onclick = () => confirmerModule(b.dataset.usModule));
    const confirmerParcours = async pid => {
      erreur("");
      try { await api(`/api/testabilite/us/${encodeURIComponent(cle)}/parcours`, {method: "POST", body: {parcours: pid}}); afficher(); }
      catch (err) { erreur(err.message); }
    };
    document.querySelectorAll("[data-us-parcours]").forEach(b => b.onclick = () => confirmerParcours(b.dataset.usParcours));
    document.querySelectorAll("[data-us-lier-epic]").forEach(b => b.onclick = async () => {
      erreur("");
      try { await api(`/api/testabilite/us/${encodeURIComponent(cle)}/lier-epic`, {method: "POST", body: {parcours: b.dataset.usLierEpic}}); afficher(); }
      catch (err) { erreur(err.message); }
    });
    const choixP = $("#qf-us-parcours-choix");
    if (choixP) choixP.onchange = () => { const v = choixP.value; if (v) confirmerParcours(v === "__aucun" ? "" : v); };
    const choixM = $("#qf-us-module-choix");
    if (choixM) choixM.onchange = () => {
      const v = choixM.value;
      if (!v) return;
      if (v === "__aucun") return confirmerModule("");
      const m = v === "__autre" ? (prompt("Nom du module (tel qu'il est écrit dans la connaissance) :", "") || "").trim() : v;
      if (m) confirmerModule(m); else choixM.value = "";
    };
    const u0 = `/api/testabilite/us/${encodeURIComponent(cle)}`;
    const poser = u => { S.usDetail = u; zone.innerHTML = usCorps(u); const e = $("#qf-us-etat"); if (e) { e.textContent = u.statut; e.className = `qf-statut ${US_STATUT(u.statut)}`; } };
    const agir = async (action, body = {}) => { erreur(""); try { poser(await api(`${u0}/${action}`, {method: "POST", body})); return true; } catch (err) { erreur(err.message); return false; } };
    // tant que l'agent analyse l'US : la fiche se relit toute seule, et se redessine dès que ses propositions sont là (ou qu'il a échoué)
    const suivreIa = () => {
      clearInterval(S.minuteur);
      S.minuteur = setInterval(async () => {
        if (!$("#qf-us-corps") || zone.querySelector("textarea:focus")) return;  // pas pendant la saisie d'un scénario
        try { const u = await api(u0); if (!(u.ia_etat || {}).en_cours) { clearInterval(S.minuteur); poser(u); } } catch (err) { /* nouvel essai au tour suivant */ }
      }, 5000);
    };
    if (((S.usDetail || {}).ia_etat || {}).en_cours) suivreIa();
    zone.onclick = async ev => {
      if (ev.target.closest("[data-us-automatiser]")) { S.refAutomatiser = "us"; S.refUs = cle; return; }
      const b = ev.target.closest("button");
      if (!b) return;
      if (b.dataset.usAction === "analyser-ia") {  // l'IA : jamais appelée si l'US n'a pas changé, sauf décision explicite
        const info = $("#qf-us-info"), libelle = b.innerHTML;
        b.disabled = true; b.innerHTML = '<span class="qf-cb-roue" aria-hidden="true"></span>Envoi à l\'IA…'; erreur(""); info.hidden = true;
        try {
          let r = await api(`${u0}/analyser-ia`, {method: "POST", body: {}});
          if (r.ia_en_cours) { poser(r); suivreIa(); return; }
          if (r.ia_inchangee) {
            if (!confirm(`L'IA a déjà rendu son analyse de ${cle}, et l'US n'a pas changé depuis : la relancer ne devrait rien apporter de nouveau.` + String.fromCharCode(10) + "Appeler l'IA quand même ?")) { poser(r); return; }
            r = await api(`${u0}/analyser-ia`, {method: "POST", body: {forcer: true}});
          }
          if (r.cle) poser(r);                                 // réponse directe : constats et cas sont là
          else {                                              // confié à l'agent, ou IA indisponible : on le dit
            info.hidden = false;
            info.innerHTML = `${esc(r.raison || "Demande envoyée.")}${r.demande ? ` <a class="qf-lien" href="#agent/${encodeURIComponent(r.demande)}">Suivre la demande</a> · <button type="button" class="qf-bouton qf-secondaire qf-petit" id="qf-us-recharger">Actualiser la fiche</button>` : ""}`;
            const rc = $("#qf-us-recharger"); if (rc) rc.onclick = () => afficher();
            if (r.envoye) { poser(await api(u0)); suivreIa(); return; }
          }
        } catch (err) { erreur(err.message); }
        if (document.body.contains(b)) { b.disabled = false; b.innerHTML = libelle; }
        return;
      }
      if (b.dataset.usAction) {
        if (b.dataset.usAction === "publier" && !confirm(`Créer dans Xray les cas validés de ${cle} et les lier à l'US ?`)) return;
        b.disabled = true; b.innerHTML = `<span class="qf-cb-roue" aria-hidden="true"></span>${esc(b.textContent)}`;  // traitement en cours, visible sur le bouton
        const ok = await agir(b.dataset.usAction);
        if (!ok) b.disabled = false;
        else if (b.dataset.usAction === "relire") { const info = $("#qf-us-info"); info.hidden = false; info.textContent = S.usDetail.changee ? "L'US a changé dans Jira : relis les cas et relance l'analyse." : "Relue dans Jira : rien n'a changé."; }
        return;
      }
      const d = b.closest("[data-cas]");
      if (!b.dataset.usCas || !d) return;
      const id = d.dataset.cas, texte = (d.querySelector("textarea") || {}).value;
      const avant = (S.usDetail.cas.find(c => c.id === id) || {}).gherkin || "";
      if (texte !== undefined && texte !== avant && !await agir("cas", {id, gherkin: texte})) return;  // le texte saisi est gardé avant toute décision
      if (b.dataset.usCas === "valider") await agir("decision", {id, decision: "valider"});
      if (b.dataset.usCas === "rejeter") { const motif = prompt("Motif du rejet (obligatoire) :"); if (motif && motif.trim()) await agir("decision", {id, decision: "rejeter", motif}); }
    };
  }

  /* ------------------------------------------------------------------ Q2 : automatiser */
  const REFERENCES = [
    ["us", "User Story", "Clé de l'US (ex. DEMO-310)", "Les tests reliés à l'US (tag, Knowledge Graph)."],
    ["test", "Test existant", "Clé du test (ex. DEMO-301)", "Un test de la copie Xray ou un scénario BDD."],
    ["parcours", "Parcours", "", "Les scénarios BDD du parcours."],
    ["plan", "Plan de test", "Clé du Test Plan Xray (ex. DEMO-350)", "Les tests du plan, lus dans Xray."],
    ["libre", "Expression libre", "Ex. : Automatiser le virement entre deux comptes", "L'IA cherche l'existant, sinon conçoit le scénario."]];

  async function ecranAutomatiser(arg) {
    const type = REFERENCES.find(r => r[0] === arg) ? arg : (S.refAutomatiser || "us");
    S.refAutomatiser = type;
    const [technos, suivis, parcours] = await Promise.all([api("/api/automatisation/technologies").catch(() => []),
      api("/api/automatisation/suivis").catch(() => []), type === "parcours" ? api("/api/qaflow/parcours").catch(() => []) : []]);
    const r = REFERENCES.find(x => x[0] === type);
    const champ = type === "libre" ? `<textarea name="reference" rows="2" required placeholder="${esc(r[2])}"></textarea>`
      : type === "parcours" ? `<select name="reference" required>${parcours.map(p => `<option value="${esc(p.id)}">${esc(p.nom)} · ${esc(p.statut)}</option>`).join("") || '<option value="">Aucun parcours</option>'}</select>`
      : `<input name="reference" required placeholder="${esc(r[2])}" class="qf-mono" value="${type === "us" && S.refUs ? esc(S.refUs) : ""}">`;
    const opts = technos.map(t => `<option value="${esc(t.nom)}" ${t.defaut ? "selected" : ""} ${t.disponible ? "" : "disabled"}>${esc(t.libelle)}${t.disponible ? "" : " — " + esc(t.raison)}</option>`).join("");
    return `<a class="qf-retour" href="#voies">← Retour</a><h1 class="qf-titre">Automatiser un test</h1><p class="qf-sous">À partir de quoi veux-tu automatiser ?</p>
      <nav class="qf-onglets" aria-label="Référence">${REFERENCES.map(([k, l]) => `<a href="#automatiser/${k}" ${k === type ? 'aria-current="page"' : ""}>${l}</a>`).join("")}</nav>
      <form class="qf-form" id="qf-form-auto" data-entree="${esc(type)}">
        <label>${esc(r[1])} *${champ}</label><p class="qf-vide">${esc(r[3])}</p>
        <div class="qf-grille2"><label>Technologie<select name="technologie">${opts}</select></label>
          <div class="qf-options"><label class="qf-case"><input type="checkbox" name="rechercher_existant" checked ${type === "libre" ? "" : "disabled"}> Rechercher l'existant d'abord</label>
            <label class="qf-case"><input type="checkbox" name="executer" checked> Exécuter après génération (run réel)</label></div></div>
        <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p>
        <div class="qf-boutons"><button class="qf-bouton" type="submit">${type === "libre" ? "Chercher l'existant" : "Voir les tests"}</button></div>
      </form>
      <div id="qf-perimetre"></div>
      <div class="qf-carte" style="margin-top:18px"><h3>Automatisations récentes</h3>${suivis.length ? suivis.map(x => `<a class="qf-ligne qf-lien-ligne" href="#automatisation/${esc(x.id)}">
          <span>${esc(x.libelle)} · ${esc(x.reference.length > 60 ? x.reference.slice(0, 60) + "…" : x.reference)}<br><small class="qf-vide">${esc(x.technologie)} · ${esc(date(x.cree))} · ${x.generes} généré(s) sur ${x.tests}</small></span>
          ${statut(x.agent)}</a>`).join("") : vide("Aucune automatisation lancée depuis QAFlow.")}</div>
      <div class="qf-carte" style="margin-top:14px"><h3>iOS natif : convertir le patrimoine Robot en XCUITest</h3>
        <p class="qf-vide">Les keywords et tests Robot (AppiumLibrary) deviennent du Swift XCUITest dans le dépôt iOS de l'application (Paramètres › dépôts) : bien plus rapide qu'Appium. Ce qui ne se traduit pas échoue en le nommant.</p>
        <div class="qf-boutons"><button class="qf-bouton qf-secondaire" data-porter-ios="0">Voir le bilan</button><button class="qf-bouton" data-porter-ios="1">Convertir dans le dépôt iOS</button></div>
        <div id="qf-porter-ios"></div></div>
      <p class="qf-note">Généré, exécuté et validé par la QA restent trois états distincts : rien n'est validé sans toi.</p>`;
  }

  function brancherPortageIos() {
    document.querySelectorAll("[data-porter-ios]").forEach(b => b.onclick = async () => {
      const z = $("#qf-porter-ios");
      document.querySelectorAll("[data-porter-ios]").forEach(x => x.disabled = true);
      z.innerHTML = vide("Conversion…");
      try {
        const r = await api("/api/automatisation/porter-xcuitest", {method: "POST", body: {ecrire: b.dataset.porterIos === "1"}});
        const raisons = {};
        r.detail_tests.forEach(t => [...t.manques, ...t.keywords_incomplets.map(k => "keyword incomplet : " + k)].forEach(m => { const c = m.split(" (")[0].split(" : ")[0]; raisons[c] = (raisons[c] || 0) + 1; }));
        z.innerHTML = `<div class="qf-chiffres" style="margin-top:10px"><div><b>${r.tests_complets} / ${r.tests}</b><span>tests complets</span></div>
            <div><b>${r.keywords_complets} / ${r.keywords}</b><span>keywords complets</span></div></div>
          ${r.depot ? `<p class="qf-vide">Écrit dans ${esc(r.depot)} : ${r.fichiers.length} fichier(s).</p>` : '<p class="qf-vide">Bilan seul : rien n\'est écrit.</p>'}
          <h3 style="margin-top:8px">Ce qui reste, le plus fréquent</h3>${Object.entries(raisons).sort((a, b) => b[1] - a[1]).slice(0, 8)
            .map(([k, n]) => `<div class="qf-ligne"><span>${esc(k)}</span><b>${n}</b></div>`).join("") || vide("Rien : tout est converti.")}`;
      } catch (err) { z.innerHTML = `<p class="qf-erreur">${esc(err.message)}</p>`; }
      document.querySelectorAll("[data-porter-ios]").forEach(x => x.disabled = false);
    });
  }

  function brancherAutomatiser() {
    const f = $("#qf-form-auto");
    if (!f) return;
    f.onsubmit = async e => {
      e.preventDefault(); erreur("");
      const entree = f.dataset.entree, reference = f.reference.value.trim();
      if (!reference) return;
      const z = $("#qf-perimetre");
      z.innerHTML = vide("Recherche des tests…");
      let p;
      try { p = await api(`/api/automatisation/perimetre?entree=${encodeURIComponent(entree)}&reference=${encodeURIComponent(reference)}`); }
      catch (err) { z.innerHTML = ""; erreur(err.message); return; }
      const libre = entree === "libre";
      // état réel de chaque test : déjà automatisé ? dernier run ? (même source que l'écran « Tests automatisés »)
      const auto = await api("/api/tests-automatises").catch(() => ({suites: []}));
      const parBdd = {};
      (auto.suites || []).forEach(su => su.tests.forEach(t => (t.bdd || []).forEach(b => { parBdd[b] = t; })));
      const lignes = p.tests.map(t => {
        const impl = Object.keys(t.implementations || {}), at = parBdd[t.bdd] || parBdd[t.cle] || null, dern = at && at.dernier;
        const auto1 = impl.length > 0 || !!at;  // automatisé : dans une suite du dépôt, ou déclaré par une technologie
        const cle = t.bdd || t.cle;
        const pastille = !auto1 ? (t.a_concevoir ? '<span class="qf-statut qf-attente">À concevoir</span>' : '<span class="qf-statut qf-attente">À automatiser</span>')
          : '<span class="qf-statut qf-ok">Automatisé</span>';
        const resultat = !dern ? (auto1 ? '<span class="qf-statut">Jamais exécuté</span>' : "")
          : `<span class="qf-statut ${(RESULTAT_TEST[dern.statut] || ["", ""])[1]}">${esc((RESULTAT_TEST[dern.statut] || [dern.statut])[0])}</span>`;
        const boutons = [
          at ? `<button type="button" class="qf-bouton qf-petit${dern && dern.statut === "FAIL" ? "" : " qf-secondaire"}" data-rejouer="${esc(JSON.stringify([at.id]))}">${dern ? "Rejouer" : "Exécuter"}</button>` : "",
          dern && dern.statut === "FAIL" && cle ? `<button type="button" class="qf-bouton qf-danger qf-petit" data-maintenir-test="${esc(cle)}" title="Demande de maintenance : l'agent corrige le test en échec">Demande de maintenance</button>` : ""
        ].join("");
        return `<tr class="${auto1 ? "qf-test-auto" : ""}"><td><input type="checkbox" name="test" value="${esc(t.cle)}" ${!libre && !auto1 ? "checked" : ""} aria-label="${esc(t.cle)}"></td>
          <td><b class="qf-mono">${esc(t.cle)}</b><br><small class="qf-vide">${esc(t.titre)}${t.score ? ` · proximité ${Math.round(t.score * 100)} / 100` : ""}</small></td>
          <td>${t.bdd ? `<button type="button" class="qf-statut qf-ok qf-cliquable" data-scenario-bdd="${esc(t.bdd)}" title="Lire le scénario BDD et son jeu de données">BDD</button>` : '<span class="qf-statut">Gherkin Xray</span>'}</td>
          <td><div class="qf-etat-auto">${pastille} ${impl.map(k => `<span class="qf-statut">${esc(k)}</span>`).join(" ")} ${resultat}</div>
            ${boutons ? `<div class="qf-boutons qf-boutons-serres">${boutons}</div>` : ""}</td></tr>`;
      }).join("");
      z.innerHTML = `<div class="qf-carte" style="margin-top:16px"><h3>${libre ? "Tests existants proches de la demande" : `Périmètre : ${p.bilan.tests} test(s)`}</h3>
        ${p.tests.length ? `<table class="qf-table"><thead><tr><th></th><th>Test</th><th>Scénario</th><th>État</th></tr></thead><tbody>${lignes}</tbody></table>`
          : vide(libre ? "Aucun test existant ne ressemble à la demande : l'IA concevra le scénario." : "Aucun test dans ce périmètre.")}
        ${libre ? '<p class="qf-vide">Coche un test existant pour l\'automatiser ; sans rien cocher, l\'IA conçoit le scénario depuis ta demande (Knowledge Graph, parcours, exigences).</p>' : ""}
        <div class="qf-boutons" style="margin-top:10px"><button class="qf-bouton" id="qf-lancer-auto" ${!libre && !p.tests.length ? "disabled" : ""}>Automatiser</button></div></div>`;
      $("#qf-lancer-auto").onclick = async () => {
        const tests = [...z.querySelectorAll("[name=test]:checked")].map(x => x.value);
        if (!libre && !tests.length) { erreur("Coche au moins un test."); return; }
        $("#qf-lancer-auto").disabled = true;
        try {
          const r = await api("/api/automatisation/lancer", {method: "POST", body: {entree, reference, tests, technologie: f.technologie.value,
            rechercher_existant: f.rechercher_existant.checked, executer: f.executer.checked, ecran: "/qaflow#automatiser"}});
          location.hash = `#automatisation/${encodeURIComponent(r.demande)}`;
        } catch (err) { $("#qf-lancer-auto").disabled = false; erreur(err.message); }
      };
    };
  }

  async function ecranSuiviAutomatisation(did) {
    if (!did) { location.hash = "#automatiser"; return ""; }
    const s = await api(`/api/automatisation/suivis/${encodeURIComponent(did)}`);
    const a = s.agent;
    const etatAgent = a.suspendue ? "L'agent attend ta réponse : il reprendra de lui-même dès que tu auras répondu."
      : ({en_attente: "Déposée : l'agent ne l'a pas encore prise.", en_cours: "L'agent y travaille.", termine: "L'agent a terminé.",
      echec: "L'agent n'a pas pu terminer.", annule: "Demande annulée."}[a.etat] || "");
    const m = a.mesure || {};
    const nb = n => Math.round(n || 0).toLocaleString("fr-FR");
    const mesure = m.passages ? `<p class="qf-vide">Travail de l'agent : ${Math.max(1, Math.round((m.duree_s || 0) / 60))} min${m.passages > 1 ? ` en ${m.passages} passages` : ""}`
      + (m.mesure_tokens ? ` · ${nb(m.tours)} tours · ${nb(m.tokens_entree + m.tokens_cache_lus + m.tokens_cache_ecrits)} tokens lus (dont ${nb(m.tokens_cache_lus)} en cache) · ${nb(m.tokens_sortie)} écrits` : "")
      + `</p>` : "";
    const tests = s.tests.length ? s.tests.map(t => `<div class="qf-scenario"><div class="qf-tache-tete"><b>${esc(t.titre || t.cle)}</b><span class="qf-mono qf-vide">${esc(t.cle)}</span></div>
        <ol class="qf-progression">${t.etapes.map(e => `<li class="${e.fait ? "qf-fait" : ""}">${e.fait ? "✓" : "○"} ${esc(e.libelle)}</li>`).join("")}</ol>
        ${notions(t.notions)}
        <p class="qf-vide">${t.en_attente_de ? `Prochaine étape : ${esc(t.en_attente_de)}` : "Automatisé, exécuté et validé par la QA."}${t.suites.length ? ` · ${esc(t.suites.join(", "))}` : ""}</p>
        <div class="qf-boutons">${t.bdd ? `<button type="button" class="qf-bouton qf-petit qf-secondaire" data-scenario-bdd="${esc(t.bdd)}">Scénario BDD</button>` : ""}
          ${t.notions.genere ? `<a class="qf-bouton qf-petit qf-secondaire" href="#tests/automatises">Vérifier / valider le test</a>` : ""}</div></div>`).join("")
      : vide(s.entree === "libre" ? "Aucun scénario encore : l'IA cherche l'existant puis conçoit le scénario depuis ta demande." : "Aucun test.");
    return `<a class="qf-retour" href="#automatiser">← Automatiser</a>
      <div class="qf-tete-ecran"><div><h1 class="qf-titre-parcours">${s.termine ? "Automatisation terminée" : "Automatisation en cours"} ${statut(a.etat)}</h1>
        <p class="qf-sous">${esc(s.libelle)} · ${esc(s.reference)} · ${esc(s.technologie)}${s.executer ? " · exécution après génération" : ""} · ${esc(date(s.cree))}</p></div></div>
      <div class="qf-carte" style="margin-bottom:14px"><h3>Agent (MCP)</h3><p>${esc(etatAgent)}</p>${mesure}
        ${a.compte_rendu ? `<div class="qf-vide">Compte rendu de l'agent :</div>${compteRendu(a.compte_rendu)}` : ""}
        <p class="qf-vide">Les étapes ci-dessous sont lues dans l'atelier (scénario, script, run réel, validation), jamais déduites du compte rendu.</p>
        <div class="qf-boutons"><a class="qf-bouton qf-petit qf-secondaire" href="#agent/${encodeURIComponent(s.id)}">${s.termine ? "Travail de l'agent et ses questions" : "Automation Studio en direct (écran, outils, questions)"}</a></div></div>
      ${s.termine && s.tests.some(t => t.en_attente_de) || a.etat === "echec" ? await carteReprise(s) : ""}
      <div class="qf-carte">${tests}</div>
      <p class="qf-note">Généré ≠ exécuté ≠ validé par la QA : la validation se fait dans Tests automatisés, après un run réel.</p>`;
  }

  /* Une automatisation échouée, interrompue ou incomplète se reprend ICI : même périmètre, technologie au choix, tests restants,
     précisions pour l'agent (les décisions qu'il demandait) ; il reprend à la première étape non faite. */
  async function carteReprise(s) {
    const technos = await api("/api/automatisation/technologies").catch(() => []);
    const restants = s.tests.filter(t => t.en_attente_de);
    return `<form class="qf-carte qf-form qf-reprise" id="qf-form-reprise" data-did="${esc(s.id)}" data-entree="${esc(s.entree)}" data-reference="${esc(s.reference)}" style="max-width:none;margin-bottom:14px">
      <h3>Reprendre l'automatisation</h3>
      <p class="qf-vide">L'agent repart de l'état réel (scénario, script, run déjà faits ne sont pas refaits), avec le compte rendu ci-dessus et les réponses déjà données.</p>
      ${s.tests.length ? `<fieldset class="qf-pilotes"><legend>Tests à reprendre</legend>${s.tests.map(t => `<label class="qf-case"><input type="checkbox" name="test" value="${esc(t.cle)}" ${t.en_attente_de ? "checked" : ""}>
        ${esc(t.titre || t.cle)} <small class="qf-vide">${esc(t.en_attente_de ? "prochaine étape : " + t.en_attente_de : "terminé")}</small></label>`).join("")}</fieldset>` : ""}
      <div class="qf-grille2"><label>Technologie <small class="qf-vide">(demande précédente : ${esc(s.technologie)} ; défaut de l'application présélectionné)</small>
        <select name="technologie">${technos.map(t => `<option value="${esc(t.nom)}" ${t.nom === ((technos.find(x => x.defaut && x.disponible) || {}).nom || s.technologie) ? "selected" : ""} ${t.disponible ? "" : "disabled"}>${esc(t.libelle)}${t.disponible ? "" : " — " + esc(t.raison)}</option>`).join("")}</select></label>
        <label class="qf-case" style="align-self:end"><input type="checkbox" name="executer" ${s.executer !== false ? "checked" : ""}> Exécuter après génération (run réel)</label></div>
      <label>Précisions pour l'agent (facultatif)<textarea name="precisions" rows="3" maxlength="2000"
        placeholder="Ex. : réutiliser « Ouvrir Le Facturier » ; supprimer l'étape « je touche réponse du facturier » ; jeu LIGNE_SANS_FACTURE ; module facture"></textarea></label>
      <p class="qf-vide" style="margin:0">Ce qui manque encore pendant la reprise : l'agent te le demande dans « Travail de l'agent », sans s'arrêter.</p>
      <p class="qf-erreur" id="qf-reprise-erreur" role="alert" hidden></p>
      <div class="qf-boutons"><button class="qf-bouton">Relancer l'automatisation${restants.length ? ` (${restants.length} test${restants.length > 1 ? "s" : ""})` : ""}</button></div></form>`;
  }

  function brancherReprise() {
    const f = $("#qf-form-reprise");
    if (!f) return;
    f.onsubmit = async e => {
      e.preventDefault();
      const err = $("#qf-reprise-erreur"); err.hidden = true;
      const tests = [...f.querySelectorAll("[name=test]:checked")].map(x => x.value);
      if (f.querySelector("[name=test]") && !tests.length) { err.textContent = "Choisis au moins un test à reprendre."; err.hidden = false; return; }
      const b = f.querySelector("button"); b.disabled = true; b.textContent = "Envoi à l'agent…";
      try {
        const r = await api("/api/automatisation/lancer", {method: "POST", body: {entree: f.dataset.entree, reference: f.dataset.reference,
          technologie: f.technologie.value, tests, executer: f.executer.checked, reprise: f.dataset.did, precisions: f.precisions.value.trim(),
          ecran: location.hash}});
        location.hash = `#automatisation/${encodeURIComponent(r.demande)}`;
      } catch (e2) { b.disabled = false; b.textContent = "Relancer l'automatisation"; err.textContent = e2.message; err.hidden = false; }
    };
  }

  /* ------------------------------------------------------------------ Q3 : centre d'exécution */
  const resultat = r => ["en_cours", "en cours"].includes(r.statut) ? `<span class="qf-statut qf-cours">En cours</span>`
    : (r.echecs || ["échec", "erreur", "arrêté", "bloqué données"].includes(r.statut) || (r.passes == null && r.echecs == null))
      ? `<span class="qf-statut qf-ko">Échoué</span>` : `<span class="qf-statut qf-ok">Réussi</span>`;

  /* Ce qu'a donné un run : ses comptes s'il a produit des résultats, sinon pourquoi il n'en a pas (jamais « null »). */
  function detailRun(r) {
    if (r.passes != null || r.echecs != null) return `${r.passes || 0} passé(s), ${r.echecs || 0} échoué(s)`;
    return {"en cours": "en cours d'exécution", "arrêté": "arrêté avant la fin : aucun résultat", "erreur": "n'a pas pu se lancer",
      "bloqué données": "bloqué : données manquantes"}[r.statut] || "aucun résultat";
  }

  async function ecranExecution() {
    const x = await api("/api/qaflow/execution");
    const k = x.compteurs;
    const carte = (n, l, c = "") => `<div class="qf-carte qf-kpi"><b class="${c}">${n}</b><span>${l}</span></div>`;
    const enCours = x.en_cours ? `<div class="qf-carte" style="margin-bottom:14px"><h3>En cours</h3><div class="qf-ligne"><span>${esc(x.en_cours.suite || x.en_cours.campagne || x.en_cours.id || "Exécution")}</span>
        <span class="qf-statut qf-cours">En cours</span></div></div>` : "";
    const file = x.file.length ? `<div class="qf-carte" style="margin-bottom:14px"><h3>En file (${x.file.length})</h3>${x.file.map(f => `<div class="qf-ligne"><span>${esc(f.suite || f.campagne || f.id)}</span><small class="qf-vide">${esc(f.plateforme || "")}</small></div>`).join("")}</div>` : "";
    return `<h1 class="qf-titre">Centre d'exécution</h1><p class="qf-sous">Les exécutions de l'application courante : ce qui tourne, ce qui attend, ce qui a été joué.</p>
      <div class="qf-kpis">${carte(k.en_cours, "en cours", "qf-cours")}${carte(k.en_file, "en file")}${carte(k.reussies, "exécutions réussies", "qf-ok")}
        ${carte(k.en_echec, "exécutions en échec", "qf-ko")}${carte(k.executions, "exécutions au total")}${carte(`${k.tests_passes} / ${k.tests_echoues}`, "tests passés / échoués")}</div>
      <div class="qf-carte" id="qf-direct-run" style="margin-bottom:14px" aria-live="polite">${vide("Lecture de l'exécution en cours…")}</div>
      ${file}
      <div class="qf-carte"><h3>Exécutions récentes</h3>${x.recents.length ? `<table class="qf-table"><thead><tr><th>Nom</th><th>Type</th><th>Environnement</th><th>Résultat</th><th>Date</th></tr></thead><tbody>
        ${x.recents.map(r => `<tr><td>${r.lien ? `<a class="qf-lien" href="${esc(r.lien)}"><b>${esc(r.nom)}</b></a>` : `<b>${esc(r.nom)}</b>`}<br><small class="qf-vide qf-mono">${esc(r.id)}</small></td><td>${esc(r.type)}<br><small class="qf-vide">${esc(r.plateforme)}</small></td>
          <td>${esc(r.environnement || "—")}${r.version ? `<br><small class="qf-vide">version ${esc(r.version)}</small>` : ""}</td>
          <td>${resultat(r)}<br><small class="qf-vide">${detailRun(r)}</small>${r.lien ? `<br><a class="qf-lien" href="${esc(r.lien)}">Verdicts du chatbot</a>` : r.echecs ? `<br><a class="qf-lien" href="#resultats">Analyser les échecs</a>` : ""}</td><td>${esc(date(r.debut))}</td></tr>`).join("")}</tbody></table>`
        : vide("Aucune exécution pour l'instant.")}</div>
      ${await formLancer()}`;
  }

  /* ------------------------------------------------------------------ Q4 : release notes */
  const DECISION = {"": ["Proposé", "qf-cours"], "acceptée": ["Retenu", "qf-ok"], "rejetée": ["Retiré", "qf-ko"], "ajoutée": ["Ajouté", "qf-attente"]};
  const decision = d => { const [l, c] = DECISION[d || ""] || [d, ""]; return `<span class="qf-statut ${c}">${esc(l)}</span>`; };

  async function ecranReleases(arg) {
    if (arg) return ecranRelease(arg);
    const l = await api("/api/releases");
    return `<h1 class="qf-titre">Release notes</h1><p class="qf-sous">Importer une Release Note, voir ce qu'elle impacte et préparer la campagne de non-régression.</p>
      <form class="qf-form qf-carte" id="qf-form-release" style="max-width:none">
        <h3>Nouvelle release</h3>
        <div class="qf-grille2"><label>Nom<input name="nom" maxlength="120" placeholder="Release 4.5"></label>
          <label>Version<input name="version" maxlength="40" placeholder="4.5.0"></label></div>
        <div class="qf-grille2"><label>Date prévue<input name="date_prevue" type="date"></label>
          <label>Release Note (PDF, DOCX, TXT, MD)<input name="fichier" type="file" accept=".pdf,.docx,.txt,.md"></label></div>
        <label>Texte de la Release Note (extrait du fichier, ou collé) — à relire<textarea name="texte" rows="7" placeholder="Une évolution par ligne ou par puce"></textarea></label>
        <p class="qf-vide" id="qf-fichier-etat"></p><p class="qf-erreur" id="qf-erreur" role="alert" hidden></p>
        <div class="qf-boutons"><button class="qf-bouton" type="submit">Analyser et créer la release</button></div>
      </form>
      <div class="qf-carte" style="margin-top:16px"><h3>Releases récentes</h3>${l.length ? l.map(r => `<a class="qf-ligne qf-lien-ligne" href="#releases/${esc(r.id)}">
          <span><b>${esc(r.nom)}</b>${r.version ? ` · ${esc(r.version)}` : ""}<br><small class="qf-vide">${r.evolutions ?? 0} évolution(s) · ${esc(date(r.cree))}</small></span>
          <span class="qf-statut">${esc(r.statut)}</span></a>`).join("") : vide("Aucune release.")}</div>`;
  }

  function brancherReleases() {
    const f = $("#qf-form-release");
    if (!f) return;
    f.fichier.onchange = () => {
      const x = f.fichier.files[0], z = $("#qf-fichier-etat");
      if (!x) return;
      if (x.size > 1_500_000) { erreur("Fichier trop volumineux (1,5 Mo au plus) : coller le texte."); return; }
      z.textContent = `Lecture de ${x.name}…`;
      const lecteur = new FileReader();
      lecteur.onload = async () => {
        try {
          const r = await api("/api/qaflow/document-texte", {method: "POST", body: {nom: x.name, contenu: String(lecteur.result).split(",")[1] || ""}});
          f.texte.value = r.texte;
          z.textContent = `Texte extrait du ${r.format.toUpperCase()} (${r.texte.length} caractères) : relis-le avant de créer la release.${r.avertissement ? " " + r.avertissement : ""}`;
          erreur("");
        } catch (err) { z.textContent = ""; erreur(err.message); }
      };
      lecteur.readAsDataURL(x);
    };
    f.onsubmit = async e => {
      e.preventDefault(); erreur("");
      try {
        const r = await api("/api/releases", {method: "POST", body: {nom: f.nom.value.trim(), version: f.version.value.trim(), date_prevue: f.date_prevue.value, texte: f.texte.value}});
        location.hash = `#releases/${encodeURIComponent(r.id)}`;
      } catch (err) { erreur(err.message); }
    };
  }

  async function ecranRelease(arg) {
    const [rid, bidVoulu] = arg.split("/");
    const r = await api(`/api/releases/${encodeURIComponent(rid)}`);
    const builds = r.builds || [];
    const bid = bidVoulu || (builds.length ? builds[builds.length - 1].id : "");
    const [b, px] = await Promise.all([bid ? api(`/api/releases/${encodeURIComponent(rid)}/builds/${encodeURIComponent(bid)}`) : null,
      api(`/api/qaflow/releases/${encodeURIComponent(rid)}/processus?build=${encodeURIComponent(bid)}`)]);
    px.rid = rid;
    const evol = (r.evolutions || []).map(e => `<div class="qf-ligne"><span>${esc(e.texte || e.titre || e.libelle || e.id)}<br><small class="qf-vide">${esc(e.type || "")}${(e.liens || []).filter(l => l.etat === "confirmé").length
        ? " · " + esc(e.liens.filter(l => l.etat === "confirmé").map(l => l.libelle).join(", ")) : ""}</small></span>
      <span class="qf-boutons">${e.sans_test ? '<span class="qf-statut qf-attente">Aucun test</span>' : `<span class="qf-vide">${e.tests.length} test(s)</span>`}
        <span class="qf-statut ${e.etat === "rattachée" ? "qf-ok" : e.etat === "à trancher" ? "qf-attente" : ""}">${esc(e.etat)}</span></span></div>`).join("");
    const complementaires = (r.evolutions || []).filter(e => e.sans_test || e.etat !== "rattachée");
    const perimetre = b ? Object.entries(b.categories || {}).map(([cat, lib]) => {
      const lignes = b.perimetre.filter(x => x.categorie === cat);
      return `<h3 style="margin-top:12px">${esc(lib)} (${lignes.length})</h3>${lignes.length ? `<table class="qf-table"><tbody>${lignes.map(x => `<tr>
          <td><b class="qf-mono">${esc(x.test)}</b><br><small class="qf-vide">${esc(x.resume || "")}</small></td>
          <td><small>${esc((x.motifs || []).join(" ; "))}${x.decision_motif ? ` — <i>${esc(x.decision_motif)}</i>` : ""}</small></td>
          <td>${decision(x.decision)}<br><small class="qf-vide">${x.automatise ? "automatisé" : "manuel"}${x.resultat ? " · " + esc(x.resultat) : ""}</small></td>
          <td class="qf-boutons">${b.statut === "Reçu" ? (x.decision === "rejetée" || x.decision === "acceptée" || x.decision === "ajoutée"
            ? `<button class="qf-bouton qf-petit qf-secondaire" data-decision="${esc(x.test)}|">Remettre</button>`
            : `<button class="qf-bouton qf-petit qf-secondaire" data-decision="${esc(x.test)}|acceptée">Retenir</button><button class="qf-bouton qf-petit qf-secondaire" data-decision="${esc(x.test)}|rejetée">Retirer</button>`) : ""}</td></tr>`).join("")}</tbody></table>` : vide("Aucun test.")}`;
    }).join("") : "";
    const buildCarte = b ? `<div class="qf-carte" style="margin-top:14px" data-rid="${esc(rid)}" data-bid="${esc(b.id)}" id="qf-build">
        <div class="qf-tache-tete"><h3>Périmètre de non-régression · build ${esc(b.numero)}</h3><span class="qf-statut">${esc(b.statut)}</span></div>
        <p class="qf-vide">Chaque test proposé dit pourquoi (anomalie corrigée, évolution touchée, criticité). Tu retiens, retires (justifié) ou ajoutes ; rien n'est décidé seul.</p>
        ${perimetre}
        ${b.statut === "Reçu" ? `<div class="qf-ligne-form" style="margin-top:12px"><input class="qf-champ qf-mono" id="qf-ajout-test" placeholder="Ajouter un test (clé Xray)">
          <button class="qf-bouton qf-petit qf-secondaire" id="qf-ajouter-test">Ajouter</button></div>` : ""}
        <div class="qf-boutons" style="margin-top:12px">
          ${b.statut === "Reçu" ? '<button class="qf-bouton" data-op="valider">Valider le périmètre</button>' : ""}
          ${b.statut === "Périmètre validé" && !px.executions.length ? '<button class="qf-bouton qf-secondaire" data-op="rouvrir">Rouvrir le périmètre</button>' : ""}</div>
      </div>${panneauXray(px)}` : `<form class="qf-form qf-carte" id="qf-form-build" data-rid="${esc(rid)}" style="max-width:none;margin-top:14px"><h3>Recevoir un build</h3>
        <p class="qf-vide">Le périmètre de non-régression se calcule pour un build livré (évolutions, corrections, anomalies).</p>
        <div class="qf-grille2"><label>Numéro du build<input name="numero" required value="${esc(r.version || "")}"></label>
          <label>Anomalies corrigées (clés Jira)<input name="anomalies" placeholder="DEMO-777, DEMO-778"></label></div>
        <label>Contenu du build (facultatif : sinon la Release Note)<textarea name="texte" rows="3"></textarea></label>
        <div class="qf-boutons"><button class="qf-bouton">Recevoir le build et calculer le périmètre</button></div></form>`;
    return `<a class="qf-retour" href="#releases">← Release notes</a>
      <div class="qf-tete-ecran"><div><h1 class="qf-titre-parcours">${esc(r.nom)} <span class="qf-statut">${esc(r.statut)}</span></h1>
        <p class="qf-sous">${r.version ? `Version ${esc(r.version)} · ` : ""}${r.date_prevue ? `prévue le ${esc(r.date_prevue)} · ` : ""}${(r.evolutions || []).length} évolution(s) · ${(r.tests || []).length} test(s) impacté(s)</p></div>
        <div class="qf-boutons"><button class="qf-bouton qf-secondaire" id="qf-interpreter" data-rid="${esc(rid)}">Analyse IA</button></div></div>
      <ol class="qf-processus" aria-label="Processus de la release">${px.etapes.map((e, i) => `<li class="${e.fait ? "qf-fait" : e.courante ? "qf-courante" : ""}" ${e.courante ? 'aria-current="step"' : ""}>
        <span class="qf-num">${e.fait ? "✓" : i + 1}</span><b>${esc(e.libelle)}</b>${e.detail ? `<small>${esc(e.detail)}</small>` : ""}</li>`).join("")}</ol>
      <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p>
      <div class="qf-grille2"><div class="qf-carte"><h3>Évolutions et impacts</h3>${evol || vide("Aucune évolution : ajouter la Release Note.")}</div>
        <div class="qf-carte"><h3>Tests complémentaires à concevoir</h3>${complementaires.length ? complementaires.map(e => `<div class="qf-ligne"><span>${esc(e.texte || e.titre || e.id)}</span>
          <span class="qf-vide">${e.etat !== "rattachée" ? "à rattacher au Knowledge Graph" : "aucun test ne la couvre"}</span></div>`).join("")
          + `<p class="qf-vide">Une évolution sans test : la concevoir dans Concevoir, ou l'automatiser en expression libre.</p>` : vide("Toutes les évolutions rattachées ont des tests.")}</div></div>
      ${buildCarte}`;
  }

  /* Sortie de la release : la Test Execution Xray, rangée dans le Test Plan de la release, à exécuter. */
  function panneauXray(px) {
    if (!px.build || px.build.statut === "Reçu") return "";
    const remplace = px.build.statut === "Remplacé";
    const execs = px.executions.map(e => {
      const c = e.compte || {};
      return `<div class="qf-ligne"><span><b class="qf-mono">${esc(e.xray.cle)}</b> ${esc(e.nom)}<br><small class="qf-vide">${e.tests.length} test(s)${e.environnement ? ` · ${esc(e.environnement)}` : ""}${(e.absents || []).length ? ` · absents de Xray : ${esc(e.absents.join(", "))}` : ""}</small></span>
        <small>${["PASSED", "FAILED", "BLOCKED", "TO DO"].filter(s => c[s]).map(s => `${c[s]} ${s}`).join(" · ") || "—"}</small></span></div>`;
    }).join("");
    const envs = px.environnements.length ? `<select class="qf-champ" name="environnement">${px.environnements.map(e => `<option>${esc(e)}</option>`).join("")}</select>`
      : `<input class="qf-champ" name="environnement" placeholder="Environnement (facultatif)">`;
    const creer = !px.executions.length ? `<form class="qf-ligne-form" id="qf-form-exec" style="margin-top:8px">
        <label class="qf-vide">Découpage <select class="qf-champ" name="decoupage">${Object.entries(px.decoupages).map(([k, l]) => `<option value="${k}" ${k === "unique" ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
        ${envs}<button class="qf-bouton">${px.plan ? "Créer la Test Execution dans le Test Plan" : "Créer le Test Plan et la Test Execution"}</button></form>
        <div id="qf-groupes" class="qf-vide"></div>` : "";
    const lancer = remplace ? `<p class="qf-vide">Build remplacé : il ne se lance plus, travailler sur le build en cours.</p>`
      : px.executions.length ? (px.campagnes.length
      ? `<div class="qf-boutons">${px.campagnes.map(c => `<button class="qf-bouton" data-lancer="${esc(c.id)}">Lancer ${esc(c.execution)} (${c.tests} test(s) automatisé(s))</button>`).join("")}
         <button class="qf-bouton qf-secondaire" id="qf-relire-xray">Relire les résultats dans Xray</button><a class="qf-bouton qf-secondaire" href="#execution">Centre d'exécution</a></div>`
      : `<div class="qf-boutons"><button class="qf-bouton" data-op-px="campagne">Préparer l'exécution</button></div>
         <p class="qf-vide">Une campagne par Test Execution : le run écrit ses résultats dans cette exécution Xray. Les tests manuels s'exécutent dans Xray.</p>`) : "";
    const verdict = !remplace && ["Périmètre validé", "En exécution"].includes(px.build.statut)  // aussi pour un périmètre tout manuel (sans campagne)
      ? `<div class="qf-boutons" style="margin-top:10px"><input class="qf-champ" id="qf-motif-verdict" placeholder="Motif (obligatoire si des tests échouent ou restent à faire)" style="max-width:420px">
          <button class="qf-bouton" data-op-px="passed">Build Passed</button><button class="qf-bouton qf-secondaire" data-op-px="failed">Build Failed</button></div>` : "";
    return `<div class="qf-carte" style="margin-top:14px" id="qf-xray" data-rid="${esc(px.rid)}" data-bid="${esc(px.build.id)}">
      <div class="qf-tache-tete"><h3>Sortie de la release : exécution Xray</h3>${px.plan ? `<span>Test Plan <b class="qf-mono">${esc(px.plan.cle)}</b></span>` : '<span class="qf-vide">Test Plan à créer</span>'}</div>
      ${px.xray_erreur ? `<p class="qf-erreur">Xray : ${esc(px.xray_erreur)}</p>` : ""}
      ${execs || '<p class="qf-vide">Le périmètre validé devient une Test Execution Xray, rangée dans le Test Plan de la release (créé au besoin) ; elle se lance ensuite d\'ici.</p>'}
      ${creer}${lancer}${verdict}
      ${["Passed", "Failed"].includes(px.build.statut) ? `<p>Build ${esc(px.build.numero)} déclaré <b>${esc(px.build.statut)}</b>.</p>` : ""}</div>`;
  }

  function brancherXray() {
    const z = $("#qf-xray");
    if (!z) return;
    const rid = z.dataset.rid, bid = z.dataset.bid;
    const groupes = async d => api(`/api/releases/${encodeURIComponent(rid)}/builds/${encodeURIComponent(bid)}/executions?decoupage=${encodeURIComponent(d)}`);
    const f = $("#qf-form-exec");
    if (f) {
      const apercu = async () => {
        try { const g = await groupes(f.decoupage.value);
          $("#qf-groupes").innerHTML = g.map(x => `${esc(x.nom)} : ${x.tests.length} test(s)`).join("<br>"); } catch (err) { erreur(err.message); }
      };
      f.decoupage.onchange = apercu; apercu();
      f.onsubmit = async e => {
        e.preventDefault(); erreur("");
        const bouton = f.querySelector("button"); bouton.disabled = true; bouton.textContent = "Création dans Xray…";
        try {
          const g = await groupes(f.decoupage.value);
          await api(`/api/releases/${encodeURIComponent(rid)}/plan`, {method: "POST", body: {op: "executions", build: bid,
            groupes: g.map(x => ({nom: x.nom, groupe: x.groupe, tests: x.tests, environnement: f.environnement.value}))}});
          afficher();
        } catch (err) { erreur(err.message); bouton.disabled = false; bouton.textContent = "Réessayer"; }
      };
    }
    const op = async corps => {
      erreur("");
      try { await api(`/api/releases/${encodeURIComponent(rid)}/builds/${encodeURIComponent(bid)}/operation`, {method: "POST", body: corps}); afficher(); }
      catch (err) { erreur(err.message); }
    };
    z.querySelectorAll("[data-op-px]").forEach(x => x.onclick = () => op(x.dataset.opPx === "campagne" ? {op: "campagne", par_execution: true}
      : {op: x.dataset.opPx, motif: ($("#qf-motif-verdict") || {}).value || ""}));
    // Lancer : d'abord voir ce qui part (tests par catégorie, manuels laissés à Xray, exécution visée, données), puis confirmer
    z.querySelectorAll("[data-lancer]").forEach(x => x.onclick = async () => {
      erreur(""); x.disabled = true;
      const cid = x.dataset.lancer;
      try {
        const p = await api(`/api/releases/${encodeURIComponent(rid)}/builds/${encodeURIComponent(bid)}/campagnes/${encodeURIComponent(cid)}/preparer`);
        ouvrirConfirmationExec(p, {cartographie_defaut: p.cartographie_defaut,
          lancer: corps => api(`/api/centre/campagnes/${encodeURIComponent(cid)}/executer`, {method: "POST", body: corps})});
      } catch (err) { erreur(err.message); }
      x.disabled = false;
    });
    const relire = $("#qf-relire-xray");
    if (relire) relire.onclick = async () => {
      relire.disabled = true;
      try { await api(`/api/releases/${encodeURIComponent(rid)}/builds/${encodeURIComponent(bid)}/actualiser-xray`, {method: "POST", body: {}}); afficher(); }
      catch (err) { relire.disabled = false; erreur(err.message); }
    };
  }

  function brancherRelease() {
    brancherXray();
    const fb = $("#qf-form-build");
    if (fb) fb.onsubmit = async e => {
      e.preventDefault(); erreur("");
      try {
        await api(`/api/releases/${encodeURIComponent(fb.dataset.rid)}/builds`, {method: "POST", body: {numero: fb.numero.value.trim(),
          anomalies: fb.anomalies.value, texte: fb.texte.value, date_reception: dateLocale()}});
        afficher();
      } catch (err) { erreur(err.message); }
    };
    const z = $("#qf-build");
    const op = async corps => {
      erreur("");
      try { await api(`/api/releases/${encodeURIComponent(z.dataset.rid)}/builds/${encodeURIComponent(z.dataset.bid)}/operation`, {method: "POST", body: corps}); afficher(); }
      catch (err) { erreur(err.message); }
    };
    if (z) {
      z.querySelectorAll("[data-decision]").forEach(x => x.onclick = () => {
        const [test, d] = x.dataset.decision.split("|");
        const motif = d === "rejetée" ? prompt(`Pourquoi retirer ${test} du périmètre ?`) : "";
        if (d === "rejetée" && !motif) return;
        op({op: "decider", test, decision: d, motif: motif || ""});
      });
      const aj = $("#qf-ajouter-test");
      if (aj) aj.onclick = () => { const t = $("#qf-ajout-test").value.trim(); if (t) op({op: "decider", test: t, decision: "ajoutée", motif: "ajouté par le QA"}); };
      z.querySelectorAll("[data-op]").forEach(x => x.onclick = () => op(x.dataset.op === "campagne"
        ? {op: "campagne", environnement: ($("#qf-env-campagne") || {}).value || ""} : {op: x.dataset.op}));
    }
    const ia = $("#qf-interpreter");
    if (ia) ia.onclick = async () => {
      ia.disabled = true; ia.textContent = "Analyse en cours…"; erreur("");
      try { await api(`/api/releases/${encodeURIComponent(ia.dataset.rid)}/interpreter`, {method: "POST", body: {}}); afficher(); }
      catch (err) { erreur(err.message); ia.disabled = false; ia.textContent = "Analyse IA"; }
    };
  }

  /* ------------------------------------------------------------------ Knowledge Graph, couverture par les tests */
  const ANGLES = {  // mêmes vues que l'interface actuelle (ecran_graphe.js, TYPES_VUE)
    fonctionnel: ["Fonctionnel", "application,module,fonctionnalite,parcours,regle,role,epic,user_story,bug"],
    parcours: ["Parcours et écrans", "application,module,parcours,ecran,action,variable"],
    tests: ["Tests", "module,parcours,ecran,user_story,test,scenario_bdd,test_robot"],
  };
  const RANGS = {application: 0, epic: 1, module: 1, user_story: 2, fonctionnalite: 2, role: 2, bug: 2, parcours: 3, regle: 3,
    ecran: 4, scenario_bdd: 5, action: 5, test: 6, variable: 6, test_robot: 7};
  const CV = {couvert: "couvert par des tests réussis", partiel: "couvert en partie", echec: "tests en échec", non_couvert: "sans test"};
  let G = null;

  /* Panneau de couverture du graphe (commun aux trois vues) : pour chaque parcours ou écran à couvrir, les tests qui
     passent déjà par lui, son espace de parcours dans un nouvel onglet (écrans, MBT, scénarios), et son nœud. */
  function coteCouverture(carte) {
    if (!carte) return vide("Couverture indisponible.");
    const ind = carte.indicateurs || {};
    const nc = [...(carte.parcours || []).filter(x => x.etat !== "couvert").map(x => ({...x, nom: x.libelle, type: "parcours"})),
      ...(carte.ecrans || []).filter(x => x.etat !== "couvert").map(x => ({...x, type: "écran"}))];
    const tests = Object.fromEntries((carte.tests || []).map(t => [t.id, t]));
    const vus = S.cvTout ? nc : nc.slice(0, 15);
    const ligne = (x, k) => {
      const ts = (x.tests || []).map(t => tests[t]).filter(Boolean), pid = x.parcours_utilisateur;
      return `<div class="qf-cv-ligne"><div class="qf-ligne"><span>${esc(x.nom)} <small class="qf-vide">${esc(x.type)}</small></span>
          <span class="qf-statut ${x.etat === "echec" ? "qf-ko" : x.etat === "partiel" ? "qf-attente" : ""}">${esc(CV[x.etat] || x.etat)}</span></div>
        <div class="qf-cv-actions">${ts.length ? `<button type="button" class="qf-lien-bouton" data-cv-tests="${k}" aria-expanded="false">${ts.length} test(s) qui le couvrent ▾</button>` : `<span class="qf-vide">aucun test</span>`}
          ${pid ? `<a class="qf-lien" href="/qaflow#parcours/${encodeURIComponent(pid)}" target="_blank" rel="noopener" title="Ouvre l'espace du parcours dans un nouvel onglet : écrans, MBT, scénarios">Ouvrir le parcours ↗</a>` : ""}
          <button type="button" class="qf-lien-bouton" data-cv-noeud="${esc(x.id)}" title="Détail de ce nœud du graphe">Détail</button></div>
        <div class="qf-cv-tests" id="qf-cv-tests-${k}" hidden>${ts.map(t => `<div class="qf-ligne"><span>${esc(t.nom)}${t.cle_xray ? ` <small class="qf-mono qf-vide">${esc(t.cle_xray)}</small>` : ""}${t.fichier ? `<br><small class="qf-vide qf-mono">${esc(t.fichier)}</small>` : ""}</span>
          <span class="qf-statut ${/PASS|réussi/i.test(t.statut) ? "qf-ok" : /FAIL|échec/i.test(t.statut) ? "qf-ko" : ""}">${esc(t.statut || "jamais exécuté")}</span></div>`).join("")}
          <a class="qf-lien" href="/qaflow#tests/automatises" target="_blank" rel="noopener">Ouvrir les tests automatisés ↗</a></div></div>`;
    };
    return `<h3>Couverture du graphe par les tests</h3>
      <div class="qf-chiffres">${Object.entries(ind).filter(([, v]) => typeof v === "number").slice(0, 6).map(([k, v]) => `<div><b>${v}</b><span>${esc(k.replace(/_/g, " "))}</span></div>`).join("")}</div>
      <h3 style="margin-top:12px">À couvrir (${nc.length})</h3>${vus.map(ligne).join("") || vide("Tout est couvert.")}
      ${nc.length > 15 ? `<button type="button" class="qf-bouton qf-secondaire qf-petit" data-cv-tout style="margin-top:8px">${S.cvTout ? "Réduire la liste" : `Afficher les ${nc.length}`}</button>` : ""}
      <p class="qf-vide">Clique sur un nœud pour voir ses tests, scénarios et sa traçabilité.</p>`;
  }

  /* Knowledge Graph › Recalibrage : la carte confrontée aux scripts (bloc replié sous le graphe, pas un écran de plus).
     Le parcours observé fait référence ; ce qui vient du dépôt reste « identifié » ; rien n'est supprimé d'office. */
  const RC = {ouvert: false, parcours: "", occupe: false};
  const RC_CLASSE = {observe: "qf-ok", identifie: "", a_verifier: "qf-attente", hors_perimetre: "qf-ko"};

  function recalCorps(r) {
    if (!r || !r.synthese) return `<p class="qf-vide">Aucun recalibrage n'a encore tourné. Il se lance seul après une découverte ou un run cartographié, ou à la demande.</p>
      <button type="button" class="qf-bouton qf-petit" data-rc-lancer ${RC.occupe ? "disabled" : ""}>${RC.occupe ? "Recalibrage en cours…" : "Lancer le recalibrage"}</button>`;
    const s = r.synthese, lib = r.statuts || {};
    const chiffre = (v, l, cls = "") => `<div><b class="${v ? cls : ""}">${v}</b><span>${l}</span></div>`;
    const pc = (r.parcours || []).find(x => x.id === RC.parcours) || null;
    const groupes = (r.doublons || []).map((g, k) => `<div class="qf-cv-ligne"><div class="qf-ligne"><span><b>${esc(g.titre || g.garder)}</b> <small class="qf-vide">${g.fusionner.length + 1} écrans · ressemblance ${Math.round(100 * g.ressemblance)} %</small></span>
        <span class="qf-statut ${g.sur ? "qf-ok" : "qf-attente"}">${g.sur ? "sûr" : "à valider"}</span></div>
      <div class="qf-cv-actions"><small class="qf-vide qf-mono">garder ${esc(g.nom || g.garder)} · fusionner ${esc(g.fusionner.join(", "))}</small>
        <button type="button" class="qf-lien-bouton" data-rc-decision="fusionner" data-rc-k="${k}">Fusionner</button>
        <button type="button" class="qf-lien-bouton" data-rc-decision="distincts" data-rc-k="${k}" title="Ce sont deux écrans différents : ne plus le proposer">Écrans distincts</button></div></div>`).join("");
    const pages = (pc ? (pc.controles.composants.pages || []).map(p => ({nom: p.nom, fichier: p.fichier, couvre: p.couvre.map(l => ({libelle: l})), nb_non_confirmes: p.non_confirmes}))
      : (r.pages || []).slice(0, 12)).map(p => `<tr><td><b class="qf-mono">${esc(p.nom)}</b><br><small class="qf-vide qf-mono">${esc(p.fichier || "")}</small></td>
        <td>${(p.couvre || []).map(c => esc(c.libelle)).join(", ") || `<span class="qf-vide">aucun écran observé</span>`}</td><td class="qf-num">${p.nb_non_confirmes || 0}</td></tr>`).join("");
    const detail = !pc ? "" : `<h4>${esc(pc.nom)} — ${pc.ecrans} écran(s), ${pc.tests_joues_avec_trace} test(s) dont la trace fait foi</h4>
      <div class="qf-rc-statuts">${pc.detail.map(d => `<span class="qf-statut ${RC_CLASSE[d.statut] || ""}" title="${esc(lib[d.statut] || d.statut)}">${esc(d.libelle)}</span>`).join("") || vide("Aucun écran.")}</div>
      <dl class="qf-dl qf-rc-dl">
        <dt>Écrans inconnus</dt><dd>${pc.controles.ecrans_inconnus.map(x => esc(x.libelle)).join(", ") || "aucun"} <small class="qf-vide">traversés par ses tests, absents du parcours</small></dd>
        <dt>Non observés</dt><dd>${pc.controles.ecrans_non_observes.map(x => esc(x.libelle)).join(", ") || "aucun"} <small class="qf-vide">connus des scripts seulement</small></dd>
        <dt>Hors périmètre</dt><dd>${pc.controles.hors_perimetre.marques.map(x => `${esc(x.libelle)}${x.motif ? ` <small class="qf-vide">(${esc(x.motif)})</small>` : ""}`).join(", ") || "aucun"}
          ${pc.controles.hors_perimetre.candidats.length ? `<br><small class="qf-attente-texte">à écarter au prochain run : ${pc.controles.hors_perimetre.candidats.map(x => esc(x.ecran)).join(", ")}</small>` : ""}</dd>
        <dt>Composants</dt><dd>${pc.controles.composants.automatises} identifiant(s) observé(s) et connus des scripts · ${pc.controles.composants.nb_observes_sans_script} observé(s) sans script</dd>
        <dt>Locators</dt><dd>${pc.controles.locators.map(l => `${esc(l.page)} : ${l.nombre} non confirmé(s)`).join(" · ") || "tous confirmés par un écran observé"}</dd>
        <dt>Transitions</dt><dd>${pc.controles.transitions.observees} observée(s)${pc.controles.transitions.a_verifier.length ? ` · <span class="qf-attente-texte">${pc.controles.transitions.a_verifier.length} à vérifier</span>` : ""}</dd>
        <dt>Relations</dt><dd>${pc.controles.relations.sans_depart ? "pas d'écran de départ choisi" : "écran de départ choisi"}${pc.controles.relations.ecrans_isoles.length ? ` · isolés : ${pc.controles.relations.ecrans_isoles.map(esc).join(", ")}` : ""}</dd></dl>`;
    return `<div class="qf-chiffres">${chiffre(s.observes, "écrans observés", "qf-ok")}${chiffre(s.identifies, "identifiés dans les scripts")}${chiffre(s.doublons, "doublons à rapprocher", "qf-ko")}
        ${chiffre(s.ecrans_inconnus, "écrans inconnus des parcours", "qf-ko")}${chiffre(s.hors_perimetre_candidats, "hors périmètre à confirmer", "qf-ko")}${chiffre(s.sans_nom_metier, "observés sans nom métier")}</div>
      <div class="qf-ligne-form" style="margin:10px 0;align-items:center">
        <label class="qf-us-champ" style="max-width:320px">Parcours<select class="qf-champ" id="qf-rc-parcours"><option value="">Vue d'ensemble</option>${(r.parcours || []).map(p => `<option value="${esc(p.id)}" ${p.id === RC.parcours ? "selected" : ""}>${esc(p.nom)}</option>`).join("")}</select></label>
        <button type="button" class="qf-bouton qf-secondaire qf-petit" data-rc-lancer ${RC.occupe ? "disabled" : ""}>${RC.occupe ? "Recalibrage en cours…" : "Relancer le recalibrage"}</button>
        <small class="qf-vide">Dernier : ${esc(new Date(r.date).toLocaleString("fr-FR"))}${r.consolidation && r.consolidation.nombre ? ` · ${r.consolidation.nombre} fusion(s) sûre(s) faite(s)` : ""}</small></div>
      ${detail}
      ${groupes ? `<h4>Écrans à rapprocher</h4>${groupes}` : ""}
      <h4>Pages du dépôt${pc ? " qui couvrent ce parcours" : ""}</h4>
      ${pages ? `<table class="qf-table"><thead><tr><th>Page de locators</th><th>Écrans observés qu'elle couvre</th><th>Identifiants non confirmés</th></tr></thead><tbody>${pages}</tbody></table>` : vide("Aucune page du dépôt reliée.")}
      <p class="qf-note">Observé : rencontré pendant une découverte ou un run. Identifié : trouvé dans les scripts, sans confirmation. À vérifier : rapprochement incertain. Hors périmètre : écarté de ce parcours, jamais supprimé de la carte.
        Un identifiant « non confirmé » n'est pas forcément obsolète : son écran n'a peut-être pas encore été parcouru.</p>`;
  }

  async function brancherRecalibrage() {
    const z = $("#qf-recal");
    if (!z) return;
    const corps = z.querySelector("#qf-recal-corps");
    const dessiner = () => { corps.innerHTML = recalCorps(S.recal); };
    const charger = async () => { S.recal = await api("/api/recalibrage").catch(() => null); dessiner(); };
    z.querySelector("details").addEventListener("toggle", ev => { RC.ouvert = ev.target.open; if (RC.ouvert && !S.recal) charger(); });
    if (RC.ouvert) charger();
    z.addEventListener("change", ev => { if (ev.target.id === "qf-rc-parcours") { RC.parcours = ev.target.value; dessiner(); } });
    z.addEventListener("click", async ev => {
      const b = ev.target.closest("button");
      if (!b) return;
      if (b.dataset.rcLancer !== undefined) {
        RC.occupe = true; dessiner();
        try { S.recal = await api("/api/recalibrage/lancer", {method: "POST", body: {}}); }
        catch (e) { alert("Recalibrage impossible : " + e.message); }
        RC.occupe = false; dessiner();
      } else if (b.dataset.rcDecision) {
        const g = (S.recal.doublons || [])[+b.dataset.rcK];
        if (!g) return;
        if (b.dataset.rcDecision === "fusionner" && !confirm(`Fusionner ${g.fusionner.length} écran(s) dans « ${g.nom || g.titre || g.garder} » ? Leurs locators, tests et anciens identifiants sont gardés.`)) return;
        b.disabled = true;
        try { S.recal = await api("/api/recalibrage/decision", {method: "POST", body: {decision: b.dataset.rcDecision, garder: g.garder, autres: g.fusionner}}); }
        catch (e) { alert("Décision refusée : " + e.message); }
        dessiner();
      }
    });
  }

  async function ecranGraphe(arg) {
    const angle = ANGLES[arg] ? arg : (S.angle || "parcours");
    S.angle = angle;
    S.grapheCentre = ""; S.fusionGraphe = null;  // changer de vue ramène à la vue d'ensemble
    S.grapheEpic = "";
    const [carte, eps] = await Promise.all([api("/api/couverture/carte").catch(() => null),
      api("/api/graphes/connaissance?types=epic&patrimoine=tout").catch(() => ({noeuds: []}))]);
    S.epicsGraphe = (eps.noeuds || []).filter(n => n.type === "epic").sort((a, b) => a.libelle.localeCompare(b.libelle));
    S.carteGraphe = carte;
    return `<div class="qf-tete-ecran"><div><h1 class="qf-titre">Knowledge Graph</h1><p class="qf-sous">La connaissance de l'application, vivante : elle s'enrichit à chaque session, génération et exécution.</p></div>
        <div class="qf-boutons"><label class="qf-case"><input type="checkbox" id="qf-cv" ${S.cv !== false ? "checked" : ""}> Couverture par les tests</label>
          <label class="qf-case"><input type="checkbox" id="qf-direct" ${S.grapheDirect ? "checked" : ""}> En direct</label></div></div>
      <nav class="qf-onglets" aria-label="Vue du graphe">${Object.entries(ANGLES).map(([k, [l]]) => `<a href="#graphe/${k}" ${k === angle ? 'aria-current="page"' : ""}>${l}</a>`).join("")}</nav>
      <div class="qf-legende-cv">${Object.entries(CV).map(([k, l]) => `<span><i style="border-color:var(${k === "couvert" ? "--vert" : k === "partiel" ? "--orange" : k === "echec" ? "--rouge" : "--texte-3"})"></i>${l}</span>`).join("")}
        <span class="qf-vide">trait tireté : à valider</span>
        <span class="qf-vide" title="Clic : détail · Glisser : déplacer · Molette : zoom · Double-clic : développer les voisins · Clic sur un lien : son origine · Clic droit : actions">🖱 double-clic : développer · clic droit : actions · clic sur un lien : son origine</span>
        ${S.epicsGraphe.length ? `<select class="qf-champ" id="qf-graphe-epic" aria-label="Voir une epic : ses US, son parcours et ses écrans" title="Une epic d'un coup d'œil : ses US, le parcours lié et ses écrans">
          <option value="">Voir une epic…</option>${S.epicsGraphe.map(n => `<option value="${esc(n.id)}">${esc(n.libelle.length > 70 ? n.libelle.slice(0, 68) + "…" : n.libelle)}</option>`).join("")}</select>` : ""}
        <button type="button" class="qf-lien-bouton" id="qf-graphe-ensemble" hidden>← Vue d'ensemble</button></div>
      <div class="qf-graphe-zone"><div class="qf-graphe" id="qf-graphe" aria-label="Graphe de connaissance"></div>
        <aside class="qf-carte qf-graphe-cote" id="qf-graphe-cote">${coteCouverture(carte)}</aside></div>
      <section class="qf-carte" id="qf-recal" style="margin-top:12px"><details ${RC.ouvert ? "open" : ""}><summary><b>Recalibrage</b> <span class="qf-vide">— la carte confrontée aux scripts : doublons, écrans non observés, hors périmètre, pages du dépôt</span></summary>
        <div id="qf-recal-corps" style="margin-top:10px">${vide("Lecture…")}</div></details></section>`;
  }

  function brancherGestesGraphe() {
    const r = $("#qf-graphe-ensemble");
    const se = $("#qf-graphe-epic");
    if (se) se.onchange = () => { S.grapheEpic = se.value; S.grapheCentre = ""; dessinerGraphe(); };
    if (r) r.onclick = () => { S.grapheCentre = ""; S.grapheEpic = ""; if (se) se.value = ""; dessinerGraphe().then(() => { const c = $("#qf-graphe-cote"); if (c) c.innerHTML = coteCouverture(S.carteGraphe); }); };
    if (!S.gestesGraphe) {  // une seule fois : fermer le menu, annuler une fusion en cours
      S.gestesGraphe = true;
      document.addEventListener("click", ev => { if (!ev.target.closest("#qf-menu-graphe")) fermerMenuGraphe(); });
      document.addEventListener("keydown", ev => { if (ev.key === "Escape") { fermerMenuGraphe(); if (S.fusionGraphe) { S.fusionGraphe = null; const c = $("#qf-graphe-cote"); if (c) c.innerHTML = coteCouverture(S.carteGraphe); } } });
      window.addEventListener("hashchange", fermerMenuGraphe);
    }
  }

  /* Gestes de la souris sur le graphe : double-clic = développer les voisins d'un nœud ; clic sur une relation = d'où
     vient le lien, le valider ou le retirer ; clic droit sur un nœud = ses actions (départ ici, hors périmètre, fusionner) ;
     survol = statut et tests. Chaque action passe par une route existante et demande confirmation. */
  const noeudDuGraphe = id => ((G && G.data && G.data.noeuds) || []).find(n => n.id === id) || null;
  const pidDuNoeud = id => ((noeudDuGraphe(id) || {}).proprietes || {}).parcours_utilisateur
    || ((((S.carteGraphe || {}).parcours) || []).find(x => x.id === id) || {}).parcours_utilisateur || "";
  const parcoursDeLEcran = id => ((G && G.data && G.data.relations) || []).filter(r => r.type === "contient" && r.vers === id && r.de.startsWith("parcours:"))
    .map(r => ({noeud: r.de, pid: pidDuNoeud(r.de), nom: (noeudDuGraphe(r.de) || {}).libelle || r.de.split(":")[1]})).filter(p => p.pid);

  async function rafraichirGraphe(selection) {
    S.carteGraphe = await api("/api/couverture/carte").catch(() => S.carteGraphe);
    S.recal = null;
    await dessinerGraphe();
    const cote = $("#qf-graphe-cote");
    if (selection && noeudDuGraphe(selection)) detailNoeud(selection);
    else if (cote) cote.innerHTML = coteCouverture(S.carteGraphe);
  }

  async function developperNoeud(id) {
    S.grapheCentre = id;
    await dessinerGraphe();
    detailNoeud(id);
  }

  function fermerMenuGraphe() { const m = $("#qf-menu-graphe"); if (m) m.remove(); }

  function menuDuNoeud(ev, n) {
    ev.preventDefault();
    fermerMenuGraphe();
    const p = n.proprietes || {}, items = [["detail", "Détail"], ["developper", "Développer ses voisins"]];
    if (n.type === "parcours" && pidDuNoeud(n.id)) items.push(["ouvrir", "Ouvrir le parcours ↗"]);
    if (n.type === "ecran" && p.id_carte) {
      parcoursDeLEcran(n.id).forEach((pc, k) => { items.push([`depart:${k}`, `Départ ici — ${pc.nom}`]); items.push([`arrivee:${k}`, `Arrivée ici — ${pc.nom}`]); items.push([`hors:${k}`, `Hors périmètre — ${pc.nom}`]); });
      items.push(["renommer", "Renommer…"]);
      items.push(["fusion", "Fusionner avec…"]);
    }
    const m = document.createElement("div");
    m.id = "qf-menu-graphe"; m.className = "qf-menu-ctx"; m.setAttribute("role", "menu");
    m.innerHTML = `<div class="qf-menu-ctx-titre">${esc(n.libelle || n.id)}</div>` + items.map(([k, l]) => `<button type="button" role="menuitem" data-k="${esc(k)}">${esc(l)}</button>`).join("");
    document.body.appendChild(m);
    m.style.left = Math.min(ev.clientX, innerWidth - m.offsetWidth - 8) + "px";
    m.style.top = Math.min(ev.clientY, innerHeight - m.offsetHeight - 8) + "px";
    m.addEventListener("click", async e => {
      const b = e.target.closest("button");
      if (!b) return;
      const [k, i] = b.dataset.k.split(":"), pc = i !== undefined ? parcoursDeLEcran(n.id)[+i] : null;
      fermerMenuGraphe();
      try {
        if (k === "detail") detailNoeud(n.id);
        else if (k === "developper") developperNoeud(n.id);
        else if (k === "renommer") { if (await renommerEcran(p.id_carte, n.libelle || n.id)) await rafraichirGraphe(""); }
        else if (k === "ouvrir") window.open(`/qaflow#parcours/${encodeURIComponent(pidDuNoeud(n.id))}`, "_blank", "noopener");
        else if (k === "depart" && confirm(`Faire de « ${n.libelle} » l'écran de départ du parcours « ${pc.nom} » ?`)) {
          await api(`/api/qaflow/parcours/${encodeURIComponent(pc.pid)}/ecrans/depart`, {method: "POST", body: {ecran: p.id_carte, en_amont: []}});
          await rafraichirGraphe(n.id);
        } else if (k === "arrivee" && confirm(`Faire de « ${n.libelle} » l'écran d'arrivée du parcours « ${pc.nom} » ? Les tests proposés s'arrêteront là.`)) {
          await api(`/api/qaflow/parcours/${encodeURIComponent(pc.pid)}/ecrans/arrivee`, {method: "POST", body: {ecran: p.id_carte}});
          await rafraichirGraphe(n.id);
        } else if (k === "hors" && confirm(`Sortir « ${n.libelle} » du parcours « ${pc.nom} » ? L'écran reste dans la carte ; il ne sera plus proposé pour ce parcours.`)) {
          await api(`/api/qaflow/parcours/${encodeURIComponent(pc.pid)}/ecrans/retirer`, {method: "POST", body: {ecrans: [p.id_carte]}});
          await rafraichirGraphe("");
        } else if (k === "fusion") {
          S.fusionGraphe = {id: n.id, carte: p.id_carte, libelle: n.libelle || n.id};
          const cote = $("#qf-graphe-cote");
          if (cote) cote.innerHTML = `<button type="button" class="qf-lien-bouton" data-cv-retour>← Annuler la fusion</button>
            <p><b>Fusionner dans « ${esc(S.fusionGraphe.libelle)} »</b></p><p class="qf-vide">Clique maintenant sur l'écran qui est le même que celui-ci. Il y sera absorbé : ses locators, ses tests et ses anciens identifiants sont gardés. Échap pour annuler.</p>`;
        }
      } catch (err) { alert(err.message); }
    });
  }

  async function choisirPourFusion(n) {
    const f = S.fusionGraphe, autre = (n.proprietes || {}).id_carte;
    S.fusionGraphe = null;
    if (n.type !== "ecran" || !autre || autre === f.carte) { alert("Fusion annulée : choisis un autre écran de la carte."); return detailNoeud(n.id); }
    if (!confirm(`Fusionner « ${n.libelle || n.id} » dans « ${f.libelle} » ? C'est le même écran : il n'en restera qu'un.`)) return detailNoeud(f.id);
    try {
      await api("/api/recalibrage/decision", {method: "POST", body: {decision: "fusionner", garder: f.carte, autres: [autre], rapport: false}});
      await rafraichirGraphe("");
    } catch (err) { alert("Fusion refusée : " + err.message); }
  }

  function detailRelation(r) {
    const z = $("#qf-graphe-cote");
    if (!z) return;
    const nom = id => (noeudDuGraphe(id) || {}).libelle || id, de = noeudDuGraphe(r.de) || {}, vers = noeudDuGraphe(r.vers) || {};
    const aValider = r.statut && r.statut !== "validé", pid = r.type === "contient" && de.type === "parcours" && vers.type === "ecran" ? pidDuNoeud(r.de) : "";
    const carte = (vers.proprietes || {}).id_carte || "";
    z.innerHTML = `<button type="button" class="qf-lien-bouton" data-cv-retour>← Couverture du graphe</button>
      <div class="qf-tache-tete"><b>Relation : ${esc(r.libelle || r.type)}</b><span class="qf-statut ${aValider ? "qf-attente" : "qf-ok"}">${aValider ? "À valider" : "Validée"}</span></div>
      <dl class="qf-dl"><dt>De</dt><dd><button type="button" class="qf-lien-bouton" data-cv-noeud="${esc(r.de)}">${esc(nom(r.de))}</button></dd>
        <dt>Vers</dt><dd><button type="button" class="qf-lien-bouton" data-cv-noeud="${esc(r.vers)}">${esc(nom(r.vers))}</button></dd>
        <dt>D'où vient-il</dt><dd>${esc(r.provenance || "—")}${r.source ? ` · ${esc(r.source)}` : ""}</dd></dl>
      <div class="qf-boutons" style="margin-top:10px">
        ${aValider ? `<button type="button" class="qf-bouton qf-petit" data-rel="valider">Valider ce lien</button><button type="button" class="qf-bouton qf-secondaire qf-petit" data-rel="rejeter">Rejeter</button>` : ""}
        ${pid && carte && !aValider ? `<button type="button" class="qf-bouton qf-secondaire qf-petit" data-rel="hors">Hors périmètre de ce parcours</button>` : ""}
        ${!aValider && !pid && r.provenance === "déclaré" ? `<button type="button" class="qf-bouton qf-secondaire qf-petit" data-rel="retirer">Retirer ce lien</button>` : ""}</div>
      <p class="qf-vide" style="margin-top:8px">${r.provenance === "observé" ? "Lien observé pendant une découverte ou un run." : r.provenance === "déduit" ? "Lien déduit (dépôt ou IA) : il ne compte qu'une fois validé." : "Lien déclaré par l'équipe."}</p>`;
    z.querySelectorAll("[data-rel]").forEach(b => b.onclick = async () => {
      const k = b.dataset.rel;
      try {
        if (k === "valider") await api("/api/graphes/valider", {method: "POST", body: {id: r.id}});
        else if (k === "rejeter" && confirm("Rejeter ce lien ? Il ne sera plus proposé.")) await api("/api/graphes/rejeter", {method: "POST", body: {id: r.id, motif: "rejeté depuis le graphe"}});
        else if (k === "hors" && confirm(`Sortir « ${nom(r.vers)} » du parcours « ${nom(r.de)} » ? L'écran reste dans la carte.`)) await api(`/api/qaflow/parcours/${encodeURIComponent(pid)}/ecrans/retirer`, {method: "POST", body: {ecrans: [carte]}});
        else if (k === "retirer" && confirm("Retirer ce lien du graphe ?")) await api("/api/graphes/relations/supprimer", {method: "POST", body: {id: r.id}});
        else return;
        await rafraichirGraphe("");
      } catch (err) { alert(err.message); }
    });
  }

  /* Après chaque dessin : clic droit et infobulle sur chaque nœud, bouton de retour à la vue d'ensemble. */
  function equiperGraphe(d) {
    const STATUT = {observé: "Observé (découverte ou run)", déduit: "Identifié (déduit, à confirmer)", déclaré: "Déclaré par l'équipe"};
    for (const n of d.noeuds) {
      const g = (G.elNoeuds || new Map()).get(n.id);
      if (!g) continue;
      g.addEventListener("contextmenu", ev => menuDuNoeud(ev, n));
      const ct = (n.proprietes || {}).couverture_tests || {}, nb = (ct.tests || []).length;
      g.querySelectorAll(":scope > title").forEach(t => t.remove());
      const t = document.createElementNS("http://www.w3.org/2000/svg", "title");
      t.textContent = `${n.libelle || n.id} — ${n.type}\n${STATUT[n.provenance] || n.provenance || ""} · ${n.statut === "validé" ? "validé" : "à valider"}`
        + (ct.libelle ? `\nCouverture : ${ct.libelle}${nb ? ` · ${nb} test(s)` : ""}` : "") + "\nDouble-clic : développer · Clic droit : actions";
      g.appendChild(t);
    }
    const r = $("#qf-graphe-ensemble");
    if (r) r.hidden = !S.grapheCentre;
  }

  async function dessinerGraphe() {
    const z = $("#qf-graphe");
    if (!z || !window.GrapheVue) return;
    const centre = S.grapheCentre || "";  // double-clic sur un nœud : lui et ses voisins, tous types confondus
    const epic = !centre && S.grapheEpic ? S.grapheEpic : "";
    const d = await api(epic ? `/api/graphes/connaissance?centre=${encodeURIComponent(epic)}&profondeur=2&types=epic,user_story,bug,parcours,ecran`
      : centre ? `/api/graphes/connaissance?centre=${encodeURIComponent(centre)}&profondeur=1`
      : `/api/graphes/connaissance?types=${encodeURIComponent(ANGLES[S.angle][1])}&profondeur=1`).catch(err => { z.innerHTML = vide(err.message); return null; });
    if (!d || !$("#qf-graphe")) return;
    if (!G || G.c !== z) {
      G = new GrapheVue(z, {onSelection: n => { if (!n) return; if (S.fusionGraphe) choisirPourFusion(n); else detailNoeud(n.id); },
        onDevelopper: id => developperNoeud(id), onRelation: r => detailRelation(r)});
      // la zone n'a sa taille définitive qu'après la mise en page : recadrer dès qu'elle change (et une fois au début)
      const g = G, obs = new ResizeObserver(() => { if (!document.body.contains(z)) obs.disconnect(); else if (g.data) g.ajuster(); });
      obs.observe(z);
    }
    if (G.data && G.garderPositions) G.garderPositions();  // en direct : les nœuds connus ne bougent pas
    const premier = !G.data;
    if (centre) G.afficher(d, "grappes", null, centre);  // le nœud développé au centre, ses voisins autour
    else G.afficher(d, "couches", RANGS);  // une couche par type : application → module → parcours → écran → action / test
    equiperGraphe(d);
    const ens = $("#qf-graphe-ensemble");
    if (ens && epic) ens.hidden = false;
    if (epic) {  // résumé de l'epic dans le panneau de côté
      const par = t => d.noeuds.filter(n => n.type === t), cote = $("#qf-graphe-cote"), e = d.noeuds.find(n => n.id === epic);
      const liste = (titre, l) => `<h4 style="margin:10px 0 4px">${titre} <span class="qf-statut">${l.length}</span></h4>${l.length
        ? `<ul class="qf-cn-liste">${l.slice(0, 30).map(n => `<li>${esc(n.libelle)}</li>`).join("")}</ul>` : '<p class="qf-vide">Aucun.</p>'}`;
      if (cote) cote.innerHTML = `<h3 style="margin-top:0">${esc(e ? e.libelle : epic)}</h3>
        <p class="qf-vide">L'epic, ses US, le parcours qui lui est lié et les écrans de ce parcours. Aucun lien direct epic → écran n'est créé.</p>
        ${liste("User Stories", [...par("user_story"), ...par("bug")])}${liste("Parcours", par("parcours"))}${liste("Écrans du parcours", par("ecran"))}
        ${par("parcours").length ? "" : '<p class="qf-vide">Aucun parcours lié : ouvre un parcours et ajoute cette epic dans « Exigences ».</p>'}`;
    }
    if (premier) setTimeout(() => G && G.data === d && G.ajuster(), 250);  // recadrer une fois la zone mise en page
    const cv = $("#qf-cv") && $("#qf-cv").checked;
    for (const n of d.noeuds) {
      const g = (G.elNoeuds || new Map()).get(n.id), etat = ((n.proprietes || {}).couverture_tests || {}).etat;
      if (!g) continue;
      Object.keys(CV).forEach(k => g.classList.remove(`qf-cv-${k}`));
      if (cv && etat) g.classList.add(`qf-cv-${etat}`);
    }
  }

  /* Nœud du graphe : l'étape suivante pour qu'il soit couvert par des tests automatisés, et seulement celle-là. */
  function prochaineDuNoeud(n, d) {
    const pid = (n.proprietes || {}).parcours_utilisateur, bdd = d.scenarios_bdd || [], robot = d.tests_robot || [];
    const enEchec = robot.filter(t => /FAIL|échec/i.test(t.statut || ""));
    let a = null;
    if (n.type === "parcours" && pid && !bdd.length) a = {libelle: "Couvrir ce parcours : démarrer une session", href: `#session/${encodeURIComponent(pid)}`};
    else if (n.type === "parcours" && pid && !(d.tests_xray || []).length && !robot.length) a = {libelle: "Générer les scénarios BDD", href: `#parcours/${encodeURIComponent(pid)}/mbt`};
    else if (bdd.length && !robot.length) a = {libelle: `Automatiser ${bdd.length} scénario(s)`, automatiser: bdd.map(s => s.cle || s).join(",")};
    else if (enEchec.length && pid) a = {libelle: `Traiter ${enEchec.length} échec(s)`, href: `#parcours/${encodeURIComponent(pid)}/scenarios`, ko: true};
    else if (!bdd.length && !robot.length && ["ecran", "fonctionnalite", "user_story", "module"].includes(n.type)) a = null;
    return a ? `<div class="qf-cta qf-cta-noeud"><span class="qf-vide">Étape suivante</span>${boutonAction(a)}</div>` : "";
  }

  /* Les tests qui couvrent un nœud, réunis une fois : ceux de la carte de couverture (tests qui passent par l'écran ou le
     parcours), les tests automatisés et les tests Xray rattachés au nœud dans le graphe. */
  function testsDuNoeud(id, d) {
    const carte = S.carteGraphe || {}, parId = Object.fromEntries((carte.tests || []).map(t => [t.id, t]));
    const el = (carte.ecrans || []).find(x => x.id === id) || (carte.parcours || []).find(x => x.id === id) || {};
    const vus = new Map();
    const poser = t => { const k = t.cle_xray || t.nom; if (!k) return; vus.set(k, {...(vus.get(k) || {}), ...Object.fromEntries(Object.entries(t).filter(([, v]) => v))}); };
    (el.tests || []).map(i => parId[i]).filter(Boolean).forEach(t => poser({nom: t.nom, cle_xray: t.cle_xray, statut: t.statut, fichier: t.fichier, automatise: true}));
    (d.tests_robot || []).forEach(t => poser({nom: t.nom || t.id || String(t), cle_xray: (t.cles_xray || [])[0] || t.cle_xray || "", statut: t.statut || "", fichier: t.fichier || "", automatise: true}));
    (d.tests_xray || []).forEach(t => { const cle = String(t.cle || t.id || t).replace(/^test:/, ""); poser({cle_xray: cle, nom: t.resume || t.libelle || "", statut_xray: t.statut || ""}); });
    return [...vus.values()].sort((a, b) => (a.cle_xray || "~").localeCompare(b.cle_xray || "~", "fr", {numeric: true}) || (a.nom || "").localeCompare(b.nom || "", "fr"));
  }

  function ouvrirTestsNoeud() {
    const x = S.testsNoeud;
    if (!x) return;
    let d = $("#qf-noeud-tests");
    if (!d) { d = document.createElement("dialog"); d.className = "qf-modale-exec"; d.id = "qf-noeud-tests"; d.setAttribute("aria-labelledby", "qf-noeud-tests-titre"); document.body.appendChild(d); }
    const lignes = q => x.tests.filter(t => !q || `${t.nom} ${t.cle_xray} ${t.fichier}`.toLowerCase().includes(q)).map(t => `<tr>
        <td>${t.cle_xray ? lienXray(t.cle_xray) : '<span class="qf-vide">—</span>'}</td><td>${esc(t.nom || "—")}${t.fichier ? `<br><small class="qf-vide qf-mono">${esc(t.fichier)}</small>` : ""}</td>
        <td>${t.automatise ? '<span class="qf-statut qf-ok">automatisé</span>' : '<span class="qf-statut">manuel</span>'}</td>
        <td>${t.automatise ? `<span class="qf-statut ${/PASS|réussi/i.test(t.statut || "") ? "qf-ok" : /FAIL|échec/i.test(t.statut || "") ? "qf-ko" : ""}">${esc(t.statut || "jamais exécuté")}</span>` : esc(t.statut_xray || "—")}</td></tr>`).join("");
    d.innerHTML = `<div class="qf-cb-modale-corps"><div class="qf-tache-tete"><h3 id="qf-noeud-tests-titre" style="margin:0">Tests qui couvrent « ${esc(x.titre)} » <small class="qf-vide">${x.tests.length}</small></h3>
        <button type="button" class="qf-bouton qf-secondaire qf-petit" data-fermer>Fermer</button></div>
      <input class="qf-champ" type="search" id="qf-noeud-tests-q" placeholder="Chercher un test (nom, clé Xray, fichier)" aria-label="Chercher un test">
      <table class="qf-table"><thead><tr><th style="width:110px">Clé Xray</th><th>Test</th><th style="width:110px">Type</th><th style="width:130px">Dernier résultat</th></tr></thead><tbody id="qf-noeud-tests-corps">${lignes("")}</tbody></table>
      <p class="qf-vide">Consultation seule. Source : le Knowledge Graph et la carte de couverture de l'application.</p></div>`;
    d.querySelector("[data-fermer]").onclick = () => d.close();
    d.querySelector("#qf-noeud-tests-q").oninput = ev => { d.querySelector("#qf-noeud-tests-corps").innerHTML = lignes(ev.target.value.trim().toLowerCase()) || `<tr><td colspan="4" class="qf-vide">Aucun test ne correspond.</td></tr>`; };
    d.showModal();
  }

  async function detailNoeud(id) {
    const z = $("#qf-graphe-cote");
    const d = await api(`/api/graphes/noeud?id=${encodeURIComponent(id)}`).catch(err => ({erreur: err.message}));
    if (d.erreur || !z) { if (z) z.innerHTML = `<p class="qf-erreur">${esc(d.erreur || "")}</p>`; return; }
    const n = d.noeud || {}, cvn = (n.proprietes || {}).couverture_tests || {}, tr = d.tracabilite || {};
    const liste = (titre, l, f) => l && l.length ? `<h3 style="margin-top:10px">${titre} (${l.length})</h3>${l.slice(0, 12).map(f).join("")}` : "";
    const pid = (n.proprietes || {}).parcours_utilisateur || (((S.carteGraphe || {}).parcours || []).find(x => x.id === id) || {}).parcours_utilisateur || "";
    // le modèle MBT du parcours, relu à chaque ouverture : ce qui y a été modifié se voit ici
    const mbt = n.type === "parcours" ? await api(`/api/mbt/modele-du-parcours?noeud=${encodeURIComponent(id)}`).catch(() => null) : null;
    z.innerHTML = `<button type="button" class="qf-lien-bouton" data-cv-retour>← Couverture du graphe</button>
      <div class="qf-tache-tete"><b>${esc(n.libelle || id)}</b><span class="qf-statut ${n.statut === "validé" ? "qf-ok" : "qf-attente"}">${esc(n.statut === "validé" ? "Validé" : "À valider")}</span></div>
      <p class="qf-vide">${esc(n.type || "")} · ${esc(n.provenance || "")}${n.source ? " · " + esc(n.source) : ""}</p>
      ${pid ? `<div class="qf-cv-actions"><a class="qf-lien" href="/qaflow#parcours/${encodeURIComponent(pid)}" target="_blank" rel="noopener">Ouvrir le parcours ↗</a>
        <a class="qf-lien" href="/qaflow#parcours/${encodeURIComponent(pid)}/mbt" target="_blank" rel="noopener">Ouvrir le MBT ↗</a></div>` : ""}
      ${n.type === "parcours" ? (mbt ? `<p>Modèle MBT : <b>${mbt.nb_etats}</b> état(s), <b>${mbt.nb_transitions}</b> transition(s), <b>${mbt.nb_conditions}</b> condition(s)
          <small class="qf-vide">· ${esc(mbt.statut || "")}${mbt.version ? ` · version ${esc(mbt.version)}` : ""}</small></p>` : `<p class="qf-vide">Pas encore de modèle MBT pour ce parcours.</p>`) : ""}
      ${cvn.etat ? `<p>Couverture : <b>${esc(CV[cvn.etat] || cvn.etat)}</b>${cvn.niveau ? ` · niveau ${esc(cvn.niveau)}` : ""}</p>` : ""}
      ${(() => { const l = testsDuNoeud(id, d); S.testsNoeud = {titre: n.libelle || id, tests: l};
        return l.length ? `<div class="qf-boutons"><button type="button" class="qf-bouton qf-secondaire qf-petit" data-noeud-tests>Voir les ${l.length} test(s) qui le couvrent</button></div>` : ""; })()}
      ${liste("Tests Xray", d.tests_xray, t => `<div class="qf-ligne"><span class="qf-mono">${esc(t.cle || t.id || t)}</span><small class="qf-vide">${esc(t.statut || t.resume || "")}</small></div>`)}
      ${liste("Tests automatisés", d.tests_robot, t => `<div class="qf-ligne"><span>${esc(t.nom || t.id || t)}</span><small class="qf-vide">${esc(t.statut || "")}</small></div>`)}
      ${liste("Scénarios BDD", d.scenarios_bdd, s => `<div class="qf-ligne"><button type="button" class="qf-lien-bouton" data-scenario-bdd="${esc(s.cle || s)}">${esc(s.titre || s.cle || s)}</button></div>`)}
      ${liste("Exigences", tr.exigences, x => `<div class="qf-ligne"><span>${esc(x.libelle || x.id)}</span></div>`)}
      ${liste("Anomalies", tr.anomalies, x => `<div class="qf-ligne"><span>${esc(x.libelle || x.id)}</span></div>`)}
      ${prochaineDuNoeud(n, d)}
      ${n.statut !== "validé" ? `<div class="qf-boutons" style="margin-top:10px"><button class="qf-bouton qf-petit" data-noeud-valider="${esc(id)}">Valider</button>
        <button class="qf-bouton qf-petit qf-secondaire" data-noeud-rejeter="${esc(id)}">Rejeter</button></div>` : ""}`;
    z.querySelectorAll("[data-noeud-valider]").forEach(b => b.onclick = async () => { try { await api("/api/graphes/valider", {method: "POST", body: {id}}); dessinerGraphe(); detailNoeud(id); } catch (err) { alert(err.message); } });
    z.querySelectorAll("[data-noeud-rejeter]").forEach(b => b.onclick = async () => { const motif = prompt("Pourquoi rejeter ?"); if (!motif) return;
      try { await api("/api/graphes/rejeter", {method: "POST", body: {id, motif}}); dessinerGraphe(); } catch (err) { alert(err.message); } });
  }

  function brancherGraphe() {
    G = null;
    dessinerGraphe();
    const cote = $("#qf-graphe-cote");
    if (cote) cote.addEventListener("click", ev => {
      const b = ev.target.closest("button");
      if (!b) return;
      if (b.dataset.cvTests !== undefined) { const l = $(`#qf-cv-tests-${b.dataset.cvTests}`); l.hidden = !l.hidden; b.setAttribute("aria-expanded", String(!l.hidden)); }
      else if (b.dataset.cvNoeud) detailNoeud(b.dataset.cvNoeud);
      else if (b.dataset.cvTout !== undefined) { S.cvTout = !S.cvTout; cote.innerHTML = coteCouverture(S.carteGraphe); }
      else if (b.dataset.cvRetour !== undefined) { S.fusionGraphe = null; cote.innerHTML = coteCouverture(S.carteGraphe); }
      else if (b.dataset.noeudTests !== undefined) ouvrirTestsNoeud();
    });
    $("#qf-cv").onchange = () => { S.cv = $("#qf-cv").checked; dessinerGraphe(); };
    $("#qf-direct").onchange = () => { S.grapheDirect = $("#qf-direct").checked; afficher(); };
    if (S.grapheDirect) S.minuteur = setInterval(() => { if (!document.hidden && $("#qf-graphe")) dessinerGraphe(); }, 5000);
  }

  /* ------------------------------------------------------------------ MBT dans l'espace du parcours */
  async function ongletMbt(p) {
    const m = p.noeud ? await api(`/api/mbt/modele-du-parcours?noeud=${encodeURIComponent(p.noeud)}`).catch(() => null) : null;
    if (!m) return `<div class="qf-carte"><h3>Modèle comportemental (MBT)</h3>
      <p>Le modèle se construit depuis les écrans, transitions et règles du parcours dans le Knowledge Graph ; il propose les chemins à tester et mesure la couverture comportementale.</p>
      <p class="qf-vide">Dès qu'il est construit, l'atelier propose les cas à tester et lance l'analyse du comportement par l'agent.</p>
      <div class="qf-boutons"><button class="qf-bouton" data-mbt-construire="${esc(p.noeud || "")}" data-mbt-pid="${esc(p.id)}" data-mbt-premiere="1" ${p.noeud ? "" : "disabled"}>Construire le modèle du parcours</button></div></div>`;
    const borne = (p, ms) => Promise.race([p.catch(() => null), new Promise(r => setTimeout(() => r(null), ms))]);  // la couverture ne bloque pas l'onglet
    const [cv, an, ca, rt] = await Promise.all([borne(api(`/api/mbt/couverture?id=${encodeURIComponent(m.id)}`), 4000),
      api(`/api/mbt/analyse?id=${encodeURIComponent(m.id)}&strategie=transitions&inclure_couverts=true`).catch(() => null),
      api(`/api/mbt/carte?id=${encodeURIComponent(m.id)}`).catch(() => null),
      api(`/api/qaflow/parcours/${encodeURIComponent(p.id)}/mbt/retour`).catch(() => null)]);
    S.carteMbt = ca;
    const chemins = (an && an.chemins) || [];
    if (!S.vueMbtChoisie) S.vueMbt = chemins.length ? "cas" : "graphe";  // tant que l'utilisateur n'a pas choisi : les cas d'abord
    const selAvant = S.mbtCas && S.mbtCas.mid === m.id ? S.mbtCas.sel : "";  // le cas sélectionné le reste après un rechargement
    S.mbtCas = {mid: m.id, pid: p.id, nom: p.nom, chemins, sel: chemins.some(c => c.id === selAvant) ? selAvant : (chemins[0] || {}).id || "", tri: "priorite", filtre: "tous", q: "", tout: false, tousCas: false};
    const n = (ca || {}).compteurs || {};
    const points = Object.values(Object.fromEntries(chemins.flatMap(c => c.points || []).map(q => [q.collection + q.id, q])));
    const tuile = (icone, cls, val, lib, sous) => `<div class="qf-tuile ${cls}"><span class="qf-tuile-icone" aria-hidden="true">${icone}</span>
      <div><b>${val ?? 0}</b><span>${lib}</span>${sous ? `<small>${sous}</small>` : ""}</div></div>`;
    const tot = ((cv || {}).modele || {}).transitions || m.nb_transitions || 0;
    const niv = ["conception", "bdd", "automatisation", "execution", "validee"].map(k => [k, ((cv || {})[k] || {}).transitions ?? 0]);
    const LIB = {conception: "conçues", bdd: "en BDD", automatisation: "automatisées", execution: "exécutées", validee: "validées"};
    const brouillons = chemins.filter(c => c.genere && c.bdd_statut !== "validé").length;
    const valides = chemins.filter(c => c.bdd_statut === "validé").length, automatises = chemins.filter(c => c.automatise).length;
    return `<div class="qf-mbt-tete"><div><h2 style="margin:0">Modèle « ${esc(m.nom || m.id)} » <span class="qf-statut">v${esc(m.version || "")}</span></h2>
        <p class="qf-vide" style="margin:2px 0">${rt ? `Analyse MBT par l'agent <a class="qf-lien" href="#agent/${encodeURIComponent(rt.demande)}">${esc(rt.demande)}</a>, ${esc(date(rt.date))}` : "Modèle construit par l'atelier (aucune analyse par l'agent)"}</p></div>
        <div class="qf-boutons"><button class="qf-bouton qf-secondaire qf-petit" data-mbt-construire="${esc(p.noeud)}" data-mbt-pid="${esc(p.id)}" ${rt ? "" : 'data-mbt-premiere="1"'}>Actualiser le modèle</button>
          <button class="qf-bouton qf-petit" data-mbt-ia="${esc(p.id)}">↻ ${rt ? "Relancer" : "Lancer"} l'analyse MBT</button></div></div>
      <p class="qf-vide" id="qf-mbt-ia-res" role="status"></p>
      <p class="qf-mbt-rappr" data-rapprochement="${esc(p.id)}"></p>
      <div class="qf-tuiles">
        ${tuile("⬡", "qf-t-etats", n.etats, "États", n.jamais_atteints ? `● ${n.jamais_atteints} jamais atteints` : "")}
        ${tuile("⇄", "qf-t-trans", n.transitions, "Transitions", n.transitions_sans_test ? `● ${n.transitions_sans_test} sans test` : "")}
        ${tuile("?", "qf-t-hyp", n.hypotheses, "Hypothèses", points.length ? `● ${points.length} à trancher dans les cas` : "")}
        ${tuile("⛔", "qf-t-imp", n.impasses, "Impasses", n.impasses ? "● parcours qui s'arrêtent" : "")}
        ${tuile("⑂", "qf-t-bra", (n.sorties || 0) + (n.branches_manquantes || 0), "Branches non couvertes",
          `● ${n.sorties || 0} bouton(s) jamais touché(s)${n.branches_manquantes ? ` · ${n.branches_manquantes} issue(s) de règle` : ""}`)}</div>
      <div class="qf-vues-mbt" role="tablist" aria-label="Vue du modèle">
        <button type="button" role="tab" data-vue-mbt="graphe" aria-selected="${S.vueMbt !== "cas"}">Graphe du parcours</button>
        <button type="button" role="tab" data-vue-mbt="cas" aria-selected="${S.vueMbt === "cas"}">Cas proposés (${chemins.length})</button></div>
      <div data-vue="graphe" ${S.vueMbt === "cas" ? "hidden" : ""}>${ca ? carteMbt(ca) : vide("Graphe indisponible.")}</div>
      <div data-vue="cas" ${S.vueMbt === "cas" ? "" : "hidden"}>
      ${((an && an.perimes) || []).length ? `<div class="qf-carte qf-perimes" role="status"><div class="qf-tache-tete"><b>${an.perimes.length} scénario(s) périmé(s)</b>
          <span class="qf-aide" tabindex="0" title="Créés avant le choix de l'état initial du modèle : ils ne commencent pas à l'ouverture de l'application. Écarte-les (corbeille), puis garde les cas proposés ci-dessous.">?</span>
          <button type="button" class="qf-bouton qf-petit" id="qf-perimes-tous">Écarter tous</button></div>
        ${an.perimes.map(x => `<div class="qf-ligne"><span><a class="qf-lien" href="#design/${encodeURIComponent(x.cle)}">${esc(x.titre || x.cle)}</a>
          <small class="qf-vide">part de « ${esc(x.depart)} »</small> ${pastille(x.statut)}</span>
          <button type="button" class="qf-bouton qf-petit qf-secondaire" data-perime="${esc(x.cle)}">Écarter</button></div>`).join("")}</div>` : ""}
      <div class="qf-carte qf-propositions"><div class="qf-tache-tete"><h3 style="margin:0">Propositions de scénarios (${chemins.length}) ${brouillons ? `<span class="qf-statut">${brouillons} brouillon(s)</span>` : ""}
            ${valides ? `<span class="qf-statut qf-ok">${valides} validé(s)</span>` : ""} ${automatises ? `<span class="qf-statut qf-ok">${automatises} automatisé(s)</span>` : ""}</h3>
          <div class="qf-ligne-form" style="margin:0">
            <label class="qf-vide">Trier par <select class="qf-champ" id="qf-cas-tri"><option value="priorite">Priorité</option><option value="nouveaux">Nouveaux d'abord</option><option value="confirmer">Moins à confirmer</option></select></label>
            <label class="qf-vide">Filtrer <select class="qf-champ" id="qf-cas-filtre"><option value="tous">Tous</option><option value="nouveau">Nouveaux</option><option value="valider">À valider</option><option value="couvert">Déjà couverts</option></select></label>
            <input class="qf-champ" id="qf-cas-q" placeholder="Rechercher un scénario" aria-label="Rechercher un scénario"></div></div>
        <div id="qf-cas-liste"></div>
        ${((an && an.ecartes) || []).length ? `<p class="qf-vide qf-ecartes">${an.ecartes.length} cas écarté(s), plus proposé(s)
          <span class="qf-aide" tabindex="0" title="${esc(an.ecartes.map(x => `${x.chemin}${x.motif ? " : " + x.motif : ""}`).join(" · "))}">?</span>
          <button type="button" class="qf-bouton qf-petit qf-secondaire" id="qf-cas-retablir" data-mid="${esc(m.id)}">Les proposer de nouveau</button></p>` : ""}
        <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p></div>
      <div class="qf-grille2" style="margin-top:14px">
        <div class="qf-carte"><h3>Couverture comportementale</h3>
          ${cv ? `<p class="qf-vide" style="margin:2px 0 6px">Sur les <b>${tot}</b> transitions établies (observées ou confirmées, entre deux écrans confirmés du parcours)${(n.transitions || 0) > tot ? ` ; ${n.transitions - tot} autre(s) restent des hypothèses à confirmer et ne comptent pas encore` : ""}.</p>
            ${niv.map(([k, v]) => `<div class="qf-ligne"><span>${LIB[k]}</span><b>${v} / ${tot}</b></div>`).join("")}`
            : vide("Calcul de la couverture en cours : recharger dans un instant.")}</div>
        ${carteRetourAgent(rt, n)}</div></div>`;
  }

  /* Retour de l'agent : Fait / À trancher / Bloqué (son compte rendu s'il est écrit ainsi, sinon le résumé par les
     chiffres du modèle) ; le rapport complet reste à un clic. */
  function carteRetourAgent(rt, n = {}) {
    if (rt && !rt.structure) {  // compte rendu en récit : à trancher et bloqué tirés des chiffres du modèle
      rt.a_trancher = [n.hypotheses ? `${n.hypotheses} hypothèses métier et techniques en attente de validation.` : "",
        n.jamais_atteints ? `${n.jamais_atteints} états jamais atteints à confirmer ou à supprimer.` : "",
        n.branches_manquantes ? `${n.branches_manquantes} branches manquantes à valider (règles fonctionnelles).` : ""].filter(Boolean);
      rt.bloque = n.impasses ? [`${n.impasses} impasses empêchent de poursuivre certains parcours.`] : [];
    }
    if (!rt) return `<div class="qf-carte"><h3>Retour de l'agent</h3>${vide("Pas encore d'analyse par l'agent : « Lancer l'analyse MBT ».")}</div>`;
    const bloc = (cls, icone, titre, l) => `<div class="qf-cr ${cls}"><h4>${icone} ${titre}</h4>${l.length ? `<ul>${l.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : '<p class="qf-vide">Rien.</p>'}</div>`;
    return `<div class="qf-carte"><div class="qf-tache-tete"><h3 style="margin:0">Retour de l'agent (${esc(rt.demande)})</h3>
        <a class="qf-lien" href="#agent/${encodeURIComponent(rt.demande)}">Voir le rapport complet ↗</a></div>
      ${rt.structure ? compteRendu(rt.compte_rendu)
        : bloc("qf-cr-fait", "✔", "Fait", rt.fait) + bloc("qf-cr-trancher", "●", "À trancher", rt.a_trancher) + bloc("qf-cr-bloque", "⛔", "Bloqué", rt.bloque)}</div>`;
  }

  /* Propositions : un cas ouvert (frise des étapes, hypothèses à trancher, Gherkin coloré), les autres en cartes. */
  const NATURE_CAS = {principal: ["Cas nominal", "qf-nat-nominal"], alternatif: ["Variante", "qf-nat-variante"], negatif: ["Cas d'erreur", "qf-nat-erreur"]};
  const PRIO_CAS = {haute: ["Haute", "qf-prio-haute", 0], normale: ["Moyenne", "qf-prio-moyenne", 1], basse: ["Basse", "qf-prio-basse", 2]};
  const etatCas = c => c.automatise ? ["AUTOMATISÉ", "qf-cas-couvert-e"] : c.genere && c.bdd_statut === "validé" ? ["VALIDÉ", "qf-cas-couvert-e"]
    : c.genere ? ["À VALIDER", "qf-cas-avalider"] : (c.scenarios_existants || []).length ? ["DÉJÀ COUVERT", "qf-cas-couvert-e"] : ["NOUVEAU CAS", "qf-cas-nouveau"];
  const otpCas = c => (c.pas || []).some(x => /\botp\b/i.test(x.libelle));
  function gherkinColore(c) {
    const MARQUE = {existant: ["✓", "keyword existant"], aligne: ["✓", "réécrite comme le keyword existant"], choisi: ["✓", "keyword choisi"],
      proche: ["≈", "proche d'un keyword existant : à trancher plus bas"], renomme: ["↺", "renommée : même nom qu'un keyword d'un autre écran"],
      nouveau: ["＋", "nouveau keyword (décidé)"], nouveau_agent: ["＋", "nouveau keyword (jugé par l'agent)"]};
    const mots = (c.etapes || []).map(e => `<span class="qf-gk-mot">${esc(e.mot)}</span> ${esc(e.texte)}${MARQUE[e.alignement]
      ? ` <span class="qf-gk-kw qf-gk-kw-${esc(e.alignement)}" title="${esc(MARQUE[e.alignement][1] + (e.keyword ? " : " + e.keyword : ""))}">${MARQUE[e.alignement][0]}</span>` : ""}`);
    return `<span class="qf-gk-cle">Fonctionnalité:</span> ${esc(S.mbtCas.nom)}\n\n<span class="qf-gk-cle">Scénario:</span> <span class="qf-gk-titre">${esc(c.titre)}</span>\n  ${mots.join("\n  ")}`;
  }
  const texteGherkin = c => `Fonctionnalité: ${S.mbtCas.nom}\n\n  Scénario: ${c.titre}\n` + (c.etapes || []).map(e => `    ${e.mot} ${e.texte}`).join("\n");
  function teteCas(c, ouvert) {
    const [lib, cls] = etatCas(c), [plib, pcls] = PRIO_CAS[c.priorite] || PRIO_CAS.normale;
    const sures = (c.etapes || []).filter(e => e.sur).length, conf = (c.etapes || []).length - sures;
    return `<div class="qf-cas-tete"><div class="qf-cas-icone ${cls}" aria-hidden="true">🗎<small>${lib}</small></div>
      <div class="qf-cas-texte"><div>${ouvert ? `<b class="qf-cas-titre">${esc(c.titre)}</b>`
          : `<button type="button" class="qf-lien-bouton qf-cas-titre" data-cas-voir="${esc(c.id)}" title="Voir le détail du cas">${esc(c.titre)}</button>`}
          <span class="qf-prio ${pcls}">Priorité : ${plib}</span></div>
        ${(c.documentation || []).length ? `<p class="qf-cas-doc">${c.documentation.map(esc).join("<br>")}</p>` : ""}
        <p><b>Couvre</b> : ${esc(c.couvre || String(c.valeur_ajoutee || "").replace(/^Couvre /, ""))}</p>
        <p class="qf-cas-compte"><span class="qf-pastille qf-sure-p"></span>${sures} étape(s) sûre(s) <small class="qf-vide">(vues pendant les runs)</small>
          <span class="qf-pastille qf-conf-p" style="margin-left:10px"></span>${conf} à confirmer${(c.points || []).length ? ` <small class="qf-vide">(${c.points.length} question(s) plus haut)</small>` : ""}${c.a_rapprocher ? ` <span class="qf-statut qf-attente" title="Étapes proches d'un keyword existant : Reprendre ou Nouveau, dans le détail du cas">≈ ${c.a_rapprocher} keyword(s) à trancher</span>` : ""}${otpCas(c) ? ' <span style="margin-left:10px">⚠ demande un OTP valide</span>' : ""}</p></div>
      <div class="qf-boutons qf-cas-actions">
        ${c.genere ? `${c.bdd_statut === "validé" ? `<span class="qf-statut qf-ok">${c.automatise ? "Retenu · automatisé" : "Retenu"}</span>`
              + (c.automatise ? "" : `<button type="button" class="qf-bouton qf-petit" data-cas-automatiser="${esc(c.genere)}" title="Lance l'agent : écrit le test Robot de ce scénario, le vérifie par un run réel et le soumet en revue">Automatiser</button>`)
              : `<button type="button" class="qf-bouton qf-petit qf-garder" data-bdd-valider="${esc(c.genere)}" data-a-confirmer="${conf}" title="Valide le scénario BDD : il passe à l'automatisation">Valider</button>`}
            <button type="button" class="qf-lien-bouton" data-scenario-bdd="${esc(c.genere)}">Ouvrir le BDD</button>`
          : `<button type="button" class="qf-bouton qf-petit qf-garder" data-cas-retenir="${esc(c.id)}" title="Crée le scénario BDD et le valide s'il ne reste rien à confirmer">Retenir</button>
            <button type="button" class="qf-bouton qf-petit qf-ecarter" data-cas-ecarter="${esc(c.id)}" title="Ce cas ne sera plus proposé">Écarter</button>`}</div></div>`;
  }
  /* Questions sur le comportement : celles de TOUS les cas, une seule fois (une réponse vaut pour chaque cas concerné). */
  function questionsModele(chemins) {
    const vus = new Map();
    chemins.forEach(c => (c.points || []).forEach(q => { const k = q.collection + "/" + q.id; if (!vus.has(k)) vus.set(k, {...q, cas: 0}); vus.get(k).cas++; }));
    const l = [...vus.values()];
    if (!l.length) return "";
    return `<div class="qf-hypotheses qf-questions-modele" data-modele="${esc(S.mbtCas.mid)}"><h4 style="margin:0">Questions sur le comportement (${l.length})
        <span class="qf-aide" tabindex="0" title="Oui : c'est bien le comportement attendu, les étapes concernées deviennent sûres. Non : le MBT ne le propose plus. Une réponse vaut pour tous les cas concernés.">?</span></h4>
      ${l.map((q, i) => `<div class="qf-hypothese" ${i >= 5 && !S.mbtCas.tout ? "hidden" : ""} data-collection="${esc(q.collection)}" data-element="${esc(q.id)}">
        <span>${esc(q.question)}${q.detail ? `<br><small class="qf-vide">${esc(q.detail)}</small>` : ""}${q.cas > 1 ? ` <small class="qf-vide">· ${q.cas} cas</small>` : ""}</span>
        <span class="qf-boutons"><button type="button" class="qf-bouton qf-petit qf-oui" data-decision="valider">Oui</button>
        <button type="button" class="qf-bouton qf-petit qf-non" data-decision="rejeter">Non</button></span></div>`).join("")}
      ${l.length > 5 && !S.mbtCas.tout ? `<button type="button" class="qf-lien-bouton" data-cas-tout>Voir les ${l.length - 5} autres questions ▾</button>` : ""}</div>`;
  }
  function casOuvert(c) {
    const pas = c.pas || [], pts = c.points || [];
    const n = {sur: pas.filter(x => x.sur).length, conf: pas.filter(x => !x.sur).length};
    return `<article class="qf-cas-grand qf-cas-sel" data-cas="${esc(c.id)}" aria-current="true"><span class="qf-cas-sel-marque">Cas sélectionné</span>${teteCas(c, true)}
      <div class="qf-cas-corps"><div>
        <h4>Parcours proposé (${pas.length} étapes)</h4>
        <ol class="qf-frise">${pas.map((x, i) => `<li class="${x.sur ? "qf-f-sur" : "qf-f-conf"}"><span>${i + 1}</span><small title="${esc(x.libelle)}">${esc(x.libelle.length > 22 ? x.libelle.slice(0, 20) + "…" : x.libelle)}</small></li>`).join("")}</ol>
        <p class="qf-frise-legende"><span class="qf-pastille qf-sure-p"></span>Sûr (${n.sur}) <span class="qf-pastille qf-conf-p" style="margin-left:10px"></span>À confirmer (${n.conf})</p>
        </div>
        <div class="qf-gk"><div class="qf-tache-tete"><h4 style="margin:0">BDD – Scénario (Gherkin)</h4><button type="button" class="qf-lien-bouton" data-cas-copier="${esc(c.id)}">⧉ Copier</button></div>
          <pre class="qf-gherkin qf-gherkin-colore">${gherkinColore(c)}</pre></div></div>
        ${blocKeywordsCas(c)}
        ${pts.length ? `<p class="qf-vide" style="margin:6px 0 0">Ce cas attend ${pts.length} réponse(s) dans « Questions sur le comportement », plus haut.</p>` : ""}</article>`;
  }
  /* Keywords du dépôt, dès la proposition : ce que l'atelier a déjà aligné, et les étapes à trancher (Reprendre / Nouveau).
     Le choix vaut pour tous les cas qui ont la même étape ; le BDD retenu ne changera plus à l'automatisation. */
  function blocKeywordsCas(c) {
    const et = c.etapes || [], proches = et.filter(e => e.alignement === "proche");
    const alignees = et.filter(e => ["aligne", "renomme"].includes(e.alignement));
    if (!proches.length && !alignees.length) return "";
    return `<div class="qf-hypotheses qf-kw-cas"><h4 style="margin:0">Keywords du dépôt${proches.length ? ` · ${proches.length} étape(s) à trancher` : ""}</h4>
      ${alignees.map(e => `<p class="qf-vide" style="margin:4px 0">${e.alignement === "renomme"
        ? `↺ « ${esc(e.texte_origine)} » renommée en « ${esc(e.texte)} » : ce nom est déjà un keyword d'un autre écran (${esc(((e.keyword_conflit || {}).fichier || "").split("/").pop())}).`
        : `✓ « ${esc(e.texte_origine)} » réécrite comme le keyword existant « ${esc(e.keyword)} ».`}</p>`).join("")}
      ${proches.map(e => `<div class="qf-hypothese" data-kw-etape="${esc(e.texte_origine || e.texte)}">
        <span>« ${esc(e.texte)} » ressemble à ${e.proches.map(p => `« <b>${esc(p.keyword)}</b> »${p.agent ? ` <small class="qf-vide">(l'agent : ${esc(p.justification || "même action")})</small>` : ""}`).join(" ou ")}</span>
        <span class="qf-boutons">${e.proches.map(p => `<button type="button" class="qf-bouton qf-petit qf-oui" data-kw-reprendre="${esc(p.keyword)}" title="L'étape prend le libellé de ce keyword">Reprendre « ${esc(p.keyword.length > 28 ? p.keyword.slice(0, 27) + "…" : p.keyword)} »</button>`).join("")}
          <button type="button" class="qf-bouton qf-petit qf-non" data-kw-reprendre="">Nouveau keyword</button></span></div>`).join("")}</div>`;
  }
  function rendreCas() {
    const z = $("#qf-cas-liste");
    if (!z || !S.mbtCas) return;
    const st = S.mbtCas, q = st.q.toLowerCase();
    let l = st.chemins.filter(c => (st.filtre === "tous" || (st.filtre === "nouveau" && etatCas(c)[0] === "NOUVEAU CAS")
      || (st.filtre === "valider" && c.genere && c.bdd_statut !== "validé") || (st.filtre === "couvert" && etatCas(c)[0] === "DÉJÀ COUVERT")) && (!q || c.titre.toLowerCase().includes(q)));
    const conf = c => (c.etapes || []).filter(e => !e.sur).length;
    l = [...l].sort(st.tri === "nouveaux" ? (a, b) => (etatCas(a)[0] !== "NOUVEAU CAS") - (etatCas(b)[0] !== "NOUVEAU CAS")
      : st.tri === "confirmer" ? (a, b) => conf(a) - conf(b) : (a, b) => (PRIO_CAS[a.priorite] || PRIO_CAS.normale)[2] - (PRIO_CAS[b.priorite] || PRIO_CAS.normale)[2]);
    const sel = st.chemins.find(c => c.id === st.sel) || l[0];  // le cas choisi reste en haut, même si le filtre ne le montre plus
    const autres = l.filter(c => c !== sel);
    // les autres cas, groupés par nature (nominal, variantes, erreurs) : trois par groupe, le reste sur demande
    const nature = c => NATURE_CAS[c.type] ? c.type : "alternatif";
    const groupes = Object.keys(NATURE_CAS).map(t => [t, autres.filter(c => nature(c) === t)]).filter(([, g]) => g.length);
    let caches = 0;
    const html = groupes.map(([t, g]) => {
      const vis = st.tousCas ? g : g.slice(0, 3);
      caches += g.length - vis.length;
      return `<h4 class="qf-cas-groupe"><span class="qf-nature ${NATURE_CAS[t][1]}">${NATURE_CAS[t][0]}</span> <small class="qf-vide">${g.length}</small></h4>`
        + vis.map(c => `<article class="qf-cas-petit" data-cas="${esc(c.id)}">${teteCas(c, false)}</article>`).join("");
    }).join("");
    const nouveaux = st.chemins.filter(c => !c.genere && etatCas(c)[0] === "NOUVEAU CAS").length;
    z.innerHTML = questionsModele(st.chemins)
      + (nouveaux > 1 ? `<p style="margin:8px 0"><button type="button" class="qf-bouton qf-petit qf-garder" data-cas-retenir-tous>Retenir les ${nouveaux} nouveaux cas</button>
          <small class="qf-vide"> chacun devient un scénario BDD, validé d'office s'il ne reste rien à confirmer</small></p>` : "")
      + (!sel ? vide("Aucun cas ne correspond.") : casOuvert(sel) + html)
      + (caches ? `<p style="text-align:center;margin:8px 0 0"><button type="button" class="qf-lien-bouton" data-cas-plus>Voir les ${caches} autres scénarios ▾</button></p>` : "");
  }
  /* Retenir un cas : le scénario BDD est créé, puis validé d'office s'il ne reste ni étape à confirmer ni étape à
     rapprocher d'un keyword existant ; sinon il reste « à valider » (bouton Valider sur le cas). */
  async function retenirCas(st, id) {
    const r = await api("/api/mbt/generer", {method: "POST", body: {id: st.mid, chemins: [id], strategie: "transitions", inclure_couverts: true}});
    const cle = ((r.crees || [])[0] || {}).cle || ((r.ignores || [])[0] || {}).scenario || "";
    const c = st.chemins.find(x => x.id === id);
    if (!cle) { await rechargerCas(); throw new Error("Un cas a changé depuis l'affichage : la liste est relue."); }
    if (c) c.genere = cle;
    const aConfirmer = c ? (c.etapes || []).filter(e => !e.sur).length + (c.points || []).length + (c.a_rapprocher || 0) : 1;
    if (aConfirmer) return;
    const kw = await decisionsKeywords([cle]).catch(() => [{etapes: [1]}]);
    if (kw.reduce((t, x) => t + x.etapes.length, 0)) return;
    await api(`/api/bdd/${encodeURIComponent(cle)}/operation`, {method: "POST", body: {op: "valider"}});
    if (c) c.bdd_statut = "validé";
  }
  async function rechargerCas() {
    const st = S.mbtCas;
    if (!st) return;
    const an = await api(`/api/mbt/analyse?id=${encodeURIComponent(st.mid)}&strategie=transitions&inclure_couverts=true`).catch(() => null);
    if (!an || S.mbtCas !== st) return;
    st.chemins = an.chemins || [];
    rendreCas();
  }

  function brancherCas() {
    const ecarterPerimes = async cles => {  // scénarios périmés : à la corbeille (récupérables), jamais supprimés de Xray
      if (!confirm(`Écarter ${cles.length} scénario(s) périmé(s) ? Ils partent à la corbeille.`)) return;
      for (const c of cles) {
        try { await api(`/api/qaflow/scenario/${encodeURIComponent(c)}/supprimer`, {method: "POST", body: {}}); }
        catch (e) { alert(`${c} : ${e.message}`); }
      }
      afficher();
    };
    document.querySelectorAll("[data-perime]").forEach(b => b.onclick = () => ecarterPerimes([b.dataset.perime]));
    const rb = $("#qf-cas-retablir");
    if (rb) rb.onclick = async () => {
      rb.disabled = true;
      try { await api("/api/mbt/chemin/retablir", {method: "POST", body: {id: rb.dataset.mid, chemin: ""}}); afficher(); }
      catch (e) { rb.disabled = false; alert(e.message); }
    };
    const pt = $("#qf-perimes-tous");
    if (pt) pt.onclick = () => ecarterPerimes([...document.querySelectorAll("[data-perime]")].map(b => b.dataset.perime));
    document.querySelectorAll("[data-vue-mbt]").forEach(b => b.onclick = () => {  // Graphe du parcours / Cas proposés
      S.vueMbt = b.dataset.vueMbt; S.vueMbtChoisie = true;
      document.querySelectorAll("[data-vue-mbt]").forEach(x => x.setAttribute("aria-selected", String(x === b)));
      document.querySelectorAll("[data-vue]").forEach(x => { x.hidden = x.dataset.vue !== S.vueMbt; });
    });
    const z = $("#qf-cas-liste");
    if (!z || !S.mbtCas) return;
    rendreCas();
    $("#qf-cas-tri").onchange = e => { S.mbtCas.tri = e.target.value; rendreCas(); };
    $("#qf-cas-filtre").onchange = e => { S.mbtCas.filtre = e.target.value; rendreCas(); };
    $("#qf-cas-q").oninput = e => { S.mbtCas.q = e.target.value.trim(); rendreCas(); };
    z.onclick = async e => {
      const b = e.target.closest("button");
      if (!b) return;
      const st = S.mbtCas;
      const art = b.closest("[data-cas]");
      if (art && !b.dataset.casEcarter && !b.hasAttribute("data-cas-retenir-tous")) st.sel = art.dataset.cas;  // Retenir, Valider, Automatiser…
      if (b.dataset.casVoir) { st.sel = b.dataset.casVoir; st.tout = false; rendreCas(); z.scrollIntoView({block: "start", behavior: "smooth"}); return; }
      if (b.hasAttribute("data-cas-tout")) { st.tout = true; rendreCas(); return; }
      if (b.hasAttribute("data-kw-reprendre")) {  // étape proche d'un keyword : reprendre son libellé, ou nouveau keyword
        const h = b.closest("[data-kw-etape]");
        h.querySelectorAll("button").forEach(x => { x.disabled = true; });
        try {
          await api("/api/mbt/keyword-choix", {method: "POST", body: {id: st.mid, etape: h.dataset.kwEtape, keyword: b.dataset.kwReprendre}});
          await rechargerCas();
        } catch (err) { h.querySelectorAll("button").forEach(x => { x.disabled = false; }); erreur(err.message); }
        return;
      }
      if (b.hasAttribute("data-cas-plus")) { st.tousCas = true; rendreCas(); return; }
      if (b.dataset.casCopier) {
        const c = st.chemins.find(x => x.id === b.dataset.casCopier);
        try { await navigator.clipboard.writeText(texteGherkin(c)); b.textContent = "✓ Copié"; } catch (err) { b.textContent = "Copie impossible"; }
        return;
      }
      if (b.dataset.casAutomatiser) {  // depuis le MBT, sans passer par le Test Design : l'agent automatise ce scénario validé
        const cle = b.dataset.casAutomatiser;
        b.disabled = true; b.textContent = "Lancement…"; erreur("");
        try {
          const r = await api("/api/automatisation/lancer", {method: "POST", body: {entree: "tests", reference: cle, tests: [cle], executer: true, ecran: location.hash}});
          location.hash = `#automatisation/${encodeURIComponent(r.demande)}`;
        } catch (err) { b.disabled = false; b.textContent = "Automatiser"; erreur(err.message); }
        return;
      }
      if (b.dataset.casRetenir || b.hasAttribute("data-cas-retenir-tous")) {
        const ids = b.dataset.casRetenir ? [b.dataset.casRetenir] : st.chemins.filter(c => !c.genere && etatCas(c)[0] === "NOUVEAU CAS").map(c => c.id);
        b.disabled = true; b.textContent = "Création…"; erreur("");
        const echecs = [];
        for (const id of ids) {
          try { await retenirCas(st, id); } catch (err) { echecs.push(err.message); }
        }
        if (echecs.length) erreur(echecs.join(" · "));
        if (S.mbtCas === st) rendreCas();
        return;
      }
      if (b.dataset.casEcarter) {  // un clic : le cas n'est plus proposé (récupérable : « Les proposer de nouveau »)
        const motif = "Écarté par la QA";
        b.disabled = true;
        try {
          await api("/api/mbt/chemin/ecarter", {method: "POST", body: {id: st.mid, chemin: b.dataset.casEcarter, motif}});
          st.chemins = st.chemins.filter(x => x.id !== b.dataset.casEcarter);
          rendreCas();
        } catch (err) { b.disabled = false; erreur(err.message); }
      }
    };
  }

  /* ------------------------------------------------------------------ MBT : carte visuelle du modèle
     États (nœuds) et transitions, colorés par couverture ; ce qui manque saute aux yeux : transition sans test (rouge,
     pointillé), hypothèse à confirmer (tirets), impasse / état jamais atteint (bord rouge), branche de condition absente. */
  const COUV_MBT = {validee: ["Validée (run réussi)", "var(--vert)"], execution: ["Exécutée", "var(--accent)"], automatisation: ["Automatisée", "var(--accent)"],
    bdd: ["En scénario BDD", "var(--violet)"], conception: ["Conçue", "var(--violet)"], "": ["Sans test", "var(--rouge)"]};
  const MBT_L = 176, MBT_H = 48, MBT_DX = 250, MBT_DY = 74, MBT_M = 24;

  function dispositionMbt(c) {
    // colonnes par profondeur depuis les états initiaux (parcours en largeur) ; les états jamais atteints : dernière colonne
    const suiv = {};
    c.transitions.forEach(t => (suiv[t.de] = suiv[t.de] || []).push(t.vers));
    const prof = {}, file = c.etats.filter(e => e.initial).map(e => e.id);
    file.forEach(k => { prof[k] = 0; });
    while (file.length) {
      const k = file.shift();
      (suiv[k] || []).forEach(v => { if (prof[v] == null) { prof[v] = prof[k] + 1; file.push(v); } });
    }
    const maxP = Math.max(0, ...Object.values(prof));
    const cols = {};
    c.etats.forEach(e => { const p = prof[e.id] ?? maxP + 1; (cols[p] = cols[p] || []).push(e.id); });
    const pos = {};
    Object.entries(cols).forEach(([p, l]) => l.forEach((k, i) => { pos[k] = {x: MBT_M + Number(p) * MBT_DX, y: MBT_M + 22 + i * MBT_DY}; }));
    const largeur = MBT_M * 2 + (Math.max(...Object.keys(cols).map(Number)) + 1) * MBT_DX - (MBT_DX - MBT_L);
    const hauteur = MBT_M * 2 + 22 + Math.max(...Object.values(cols).map(l => l.length)) * MBT_DY;
    return {pos, largeur, hauteur, isoles: prof, maxP};
  }

  /* Branches jamais explorées d'un écran : ses boutons et liens qu'aucun test ni session n'a touchés (« Open account » =
     « Deviens client » sur la connexion), en pointillé gris sous l'écran — ce que le parcours ne couvre pas encore. */
  function branchesNonExplorees(e) {
    const l = e.sorties || [];
    if (!l.length || S.sansBranches) return "";
    const vis = l.slice(0, 2), w = (MBT_L - 8) / 2 - 2;
    return `<g class="qf-mbt-branches" transform="translate(4,${MBT_H + 4})"><title>${esc("Jamais touchés par un test : " + l.join(", "))}</title>
      ${vis.map((s, i) => `<g transform="translate(${i * (w + 4)},0)"><rect width="${w}" height="15" rx="7" class="qf-mbt-branche"/>
        <text x="${w / 2}" y="11" text-anchor="middle" class="qf-mbt-branche-txt">${esc(s.length > 13 ? s.slice(0, 12) + "…" : s)}${i === vis.length - 1 && l.length > 2 ? ` +${l.length - 2}` : ""}</text></g>`).join("")}</g>`;
  }

  function carteMbt(c) {
    if (!c.etats.length) return "";
    const {pos, largeur, hauteur, isoles, maxP} = dispositionMbt(c);
    const k = c.compteurs;
    const tronque = (t, n) => t.length > n ? t.slice(0, n - 1) + "…" : t;
    const aretes = c.transitions.map(t => {
      const a = pos[t.de], b = pos[t.vers];
      if (!a || !b) return "";
      const [lib, coul] = COUV_MBT[t.couverture] || COUV_MBT[""];
      const hyp = t.niveau_modele === "Déduit" || t.niveau_modele === "À confirmer";
      let d;
      if (t.de === t.vers) d = `M${a.x + MBT_L - 30},${a.y} C${a.x + MBT_L + 30},${a.y - 50} ${a.x + MBT_L + 40},${a.y + 20} ${a.x + MBT_L},${a.y + MBT_H / 2}`;
      else if (b.x > a.x) { const x1 = a.x + MBT_L, y1 = a.y + MBT_H / 2, x2 = b.x, y2 = b.y + MBT_H / 2, m = (x2 - x1) / 2; d = `M${x1},${y1} C${x1 + m},${y1} ${x2 - m},${y2} ${x2},${y2}`; }
      else { const x1 = a.x + MBT_L / 2, y1 = a.y + MBT_H, x2 = b.x + MBT_L / 2, y2 = b.y + MBT_H, bas = Math.max(y1, y2) + 46; d = `M${x1},${y1} C${x1},${bas} ${x2},${bas} ${x2},${y2}`; }
      const manque = t.manques.length;
      return `<g class="qf-mbt-arete ${manque ? "qf-mbt-manque" : ""} ${t.acces ? "qf-mbt-acces" : ""}" data-mbt-t="${esc(t.id)}" tabindex="0" role="button"
          aria-label="${esc(`Transition ${t.libelle || ""} : ${lib}${manque ? ", " + manque + " manque(s)" : ""}`)}">
        <title>${esc(`${t.libelle || "(sans action)"}${t.condition ? ` [si ${t.condition}${t.issue ? " : " + t.issue : ""}]` : ""}\n${lib}${hyp ? " · hypothèse" : ""}${manque ? "\n— " + t.manques.join("\n— ") : ""}`)}</title>
        <path d="${d}" class="qf-mbt-zone"/><path d="${d}" fill="none" stroke="${coul}" stroke-width="${t.couverture ? 2 : 2.2}"
          ${!t.couverture ? 'stroke-dasharray="7 5"' : hyp ? 'stroke-dasharray="3 4"' : ""} marker-end="url(#qf-mbt-fleche-${t.couverture || "aucune"})"/></g>`;
    }).join("");
    const noeuds = c.etats.map(e => {
      const p = pos[e.id], grave = e.manques.some(x => /^Impasse|^Jamais/.test(x)), hyp = e.niveau_modele === "Déduit" || e.niveau_modele === "À confirmer";
      const bord = grave ? "var(--rouge)" : hyp ? "var(--orange)" : e.couverture ? (COUV_MBT[e.couverture] || [])[1] : "var(--bord-2)";
      return `<g class="qf-mbt-noeud ${e.manques.length ? "qf-mbt-manque" : ""} ${e.acces ? "qf-mbt-acces" : ""}" data-mbt-e="${esc(e.id)}" tabindex="0" role="button" transform="translate(${p.x},${p.y})"
          aria-label="${esc(`État ${e.nom}${e.manques.length ? ", " + e.manques.length + " manque(s)" : ""}`)}">
        <title>${esc(`${e.nom}${e.initial ? " (initial)" : ""}${e.final ? " (final)" : ""}\n${(COUV_MBT[e.couverture] || COUV_MBT[""])[0]} · ${e.niveau_modele}${e.manques.length ? "\n— " + e.manques.join("\n— ") : ""}`)}</title>
        <rect width="${MBT_L}" height="${MBT_H}" rx="10" fill="var(--carte-2)" stroke="${bord}" stroke-width="${grave ? 2.4 : 1.6}" ${hyp ? 'stroke-dasharray="4 3"' : ""}/>
        ${e.final ? `<rect x="3" y="3" width="${MBT_L - 6}" height="${MBT_H - 6}" rx="8" fill="none" stroke="${bord}" stroke-width="1"/>` : ""}
        <text x="12" y="20" class="qf-mbt-nom">${e.initial ? "▶ " : ""}${esc(tronque(e.nom, 22))}</text>
        <text x="12" y="37" class="qf-mbt-sous">${esc((COUV_MBT[e.couverture] || COUV_MBT[""])[0])}</text>
        ${e.manques.length ? `<g transform="translate(${MBT_L - 14},-6)"><circle r="10" fill="${grave ? "var(--rouge)" : "var(--orange)"}"/><text text-anchor="middle" y="4" class="qf-mbt-badge">${e.manques.length}</text></g>` : ""}
        ${branchesNonExplorees(e)}</g>`;
    }).join("");
    const fleches = Object.entries(COUV_MBT).map(([n, [, coul]]) => `<marker id="qf-mbt-fleche-${n || "aucune"}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="${coul}"/></marker>`).join("");
    const titreIsoles = Object.values(isoles).length < c.etats.length
      ? `<text x="${MBT_M + (maxP + 1) * MBT_DX}" y="${MBT_M + 8}" class="qf-mbt-sous">Jamais atteints depuis l'état initial</text>` : "";
    const chip = (n, l, cls = "") => `<span class="qf-mbt-chip ${n ? cls : ""}"><b>${n}</b> ${l}</span>`;
    return `<section class="qf-carte qf-mbt-carte" style="margin-bottom:14px" aria-labelledby="qf-mbt-carte-titre">
      <div class="qf-tache-tete"><h3 id="qf-mbt-carte-titre">Carte du modèle : états et transitions</h3>
        <span class="qf-boutons"><label class="qf-case"><input type="checkbox" id="qf-mbt-manques"> Seulement les manques</label>
          <label class="qf-case"><input type="checkbox" id="qf-mbt-ajuster"> Vue d'ensemble (ajuster)</label></span></div>
      <div class="qf-mbt-chips">${chip(k.transitions_sans_test, "transition(s) sans test", "qf-mbt-chip-ko")}${chip(k.impasses, "impasse(s)", "qf-mbt-chip-ko")}
        ${chip(k.jamais_atteints, "état(s) jamais atteint(s)", "qf-mbt-chip-ko")}${chip(k.branches_manquantes, "branche(s) de condition manquante(s)", "qf-mbt-chip-att")}
        ${chip(k.hypotheses, "hypothèse(s) à confirmer", "qf-mbt-chip-att")}${k.ruptures ? chip(k.ruptures, "point(s) de rupture", "qf-mbt-chip-ko") : ""}</div>
      ${c.manques_modele.map(x => `<p class="qf-erreur" style="margin:4px 0">${esc(x)}</p>`).join("")}
      ${(c.communs_non_touches || []).length ? `<p class="qf-vide" style="margin:4px 0">Composants communs à de nombreux écrans, jamais touchés par un test : <b>${esc(c.communs_non_touches.join(" · "))}</b></p>` : ""}
      <div class="qf-mbt-defile"><svg class="qf-mbt-svg" width="${largeur}" height="${hauteur + 40}" viewBox="0 0 ${largeur} ${hauteur + 40}" role="img" aria-label="Carte des états et transitions du modèle">
        <defs>${fleches}</defs>${titreIsoles}${aretes}${noeuds}</svg></div>
      <div class="qf-mbt-legende">${Object.entries(COUV_MBT).filter(([n]) => n !== "conception" && n !== "execution").map(([n, [l, coul]]) => `<span><i style="border-color:${coul};${n ? "" : "border-top-style:dashed"}"></i>${esc(l)}</span>`).join("")}
        <span><i style="border-color:var(--texte-3);border-top-style:dotted"></i>Hypothèse à confirmer</span><span><b class="qf-mbt-pastille">n</b> manques de l'état</span><span>▶ état initial · double cadre : final</span>${k.acces ? `<span class="qf-mbt-acces-leg">grisé : accès au départ (${k.acces} écran(s), Setup du test, hors cas)</span>` : ""}</div>
      <div id="qf-mbt-detail" class="qf-mbt-detail" aria-live="polite"><p class="qf-vide">Clique sur un état ou une transition pour voir ce qui manque.</p></div>
      ${(c.chemins_observes || []).length ? `<details style="margin-top:8px"><summary>Chemins réellement parcourus par les tests (${c.chemins_observes.length})</summary>
        ${c.chemins_observes.map(x => `<div class="qf-ligne"><span>${esc(x.etats.join(" → "))}<br><small class="qf-vide">${esc(x.test)} · ${esc(x.nom)}</small></span>${statut(x.statut === "PASS" ? "termine" : "echec")}</div>`).join("")}</details>` : ""}</section>`;
  }

  function brancherCarteMbt() {
    const c = S.carteMbt, z = $(".qf-mbt-carte");
    if (!c || !z) return;
    const nomE = id => (c.etats.find(e => e.id === id) || {}).nom || id;
    const detail = html => { $("#qf-mbt-detail").innerHTML = html; };
    const liste = l => l.length ? `<ul class="qf-alertes">${l.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : '<p class="qf-ok-texte">Rien ne manque ici.</p>';
    const montrer = el => {
      z.querySelectorAll(".qf-mbt-actif").forEach(x => x.classList.remove("qf-mbt-actif"));
      el.classList.add("qf-mbt-actif");
      if (el.dataset.mbtE) {
        const e = c.etats.find(x => x.id === el.dataset.mbtE);
        const ent = c.transitions.filter(t => t.vers === e.id), sor = c.transitions.filter(t => t.de === e.id);
        const bloc = (titre, l) => (l || []).length ? `<p class="qf-vide" style="margin:6px 0 2px">${titre}</p><ul class="qf-alertes">${l.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
        detail(`<h4>État « ${esc(e.nom)} » ${e.initial ? "<small>(initial)</small>" : ""}${e.final ? "<small>(final)</small>" : ""}</h4>
          <p class="qf-vide">${esc((COUV_MBT[e.couverture] || COUV_MBT[""])[0])} · ${esc(e.niveau_modele)}${e.ecran ? " · " + esc(e.ecran) : ""}${e.etat_de ? ` · état de l'écran « ${esc(e.etat_de)} »` : ""}</p>${liste(e.manques)}
          ${bloc("Résultats attendus vérifiés ici par les tests", e.attendus)}
          ${bloc("Données saisies ici (références)", e.donnees)}
          ${bloc("Points de rupture (tests qui échouent ici)", (e.ruptures || []).map(x => `${x.test} · ${x.message}`))}
          ${(e.sur_place || []).length ? bloc("Actions faites sur cet écran sans le quitter (couvertes par les tests)",
            e.sur_place.map(x => `${x.nom}${x.etape ? " — " + x.etape : ""} · ${x.tests} test(s)`)) : ""}
          ${(e.sorties || []).length ? bloc(`Branches jamais explorées (${e.sorties.length}) : boutons et liens qu'aucun test ne touche — à couvrir en Discovery`, e.sorties) : ""}
          ${e.nb_non_touches ? bloc(`Éléments jamais touchés par un test (${e.nb_non_touches}), par identifiant`, e.non_touches) : ""}
          <p class="qf-vide">Entrées : ${ent.map(t => esc(nomE(t.de))).join(", ") || "aucune"} · Sorties : ${sor.map(t => esc(nomE(t.vers))).join(", ") || "aucune"}</p>`);
      } else {
        const t = c.transitions.find(x => x.id === el.dataset.mbtT);
        detail(`<h4>${esc(nomE(t.de))} → ${esc(nomE(t.vers))}</h4>
          <p>${esc(t.libelle || "(action non décrite)")}${t.condition ? ` <span class="qf-statut">si ${esc(t.condition)}${t.issue ? " : " + esc(t.issue) : ""}</span>` : ""}</p>
          <p class="qf-vide">${esc((COUV_MBT[t.couverture] || COUV_MBT[""])[0])} · ${esc(t.niveau_modele)}${t.scenarios.length ? " · scénarios : " + t.scenarios.map(x => esc(x)).join(", ") : ""}</p>
          ${liste(t.manques)}${!t.couverture ? '<p class="qf-vide">Pour la couvrir : coche un chemin qui la traverse dans « Chemins à tester » ci-dessous, ou lance « Analyse par l\'IA ».</p>' : ""}`);
      }
    };
    z.querySelectorAll("[data-mbt-e],[data-mbt-t]").forEach(el => {
      el.onclick = () => montrer(el);
      el.onkeydown = ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); montrer(el); } };
    });
    $("#qf-mbt-manques").onchange = ev => z.classList.toggle("qf-mbt-filtre", ev.target.checked);
    $("#qf-mbt-ajuster").onchange = ev => z.classList.toggle("qf-mbt-ajuste", ev.target.checked);
  }

  function brancherMbtIa() {
    document.querySelectorAll("[data-mbt-ia]").forEach(b => b.onclick = async () => {
      const res = $("#qf-mbt-ia-res");
      b.disabled = true;
      try {
        const d = await api(`/api/qaflow/parcours/${encodeURIComponent(b.dataset.mbtIa)}/mbt/ia`, {method: "POST", body: {}});
        res.textContent = `Demande ${d.id} envoyée à l'agent (${d.mode === "cli" ? "lancé en ligne de commande" : "en attente dans la boîte"}) : suivie dans Activité IA.`;
        await activite(); ouvrirPanneau(true);
      } catch (e) { b.disabled = false; res.textContent = e.message; }
    });
  }

  function brancherMbt() {
    brancherMbtIa();
    brancherCas();
    brancherCarteMbt();
    document.querySelectorAll("[data-mbt-construire]").forEach(b => b.onclick = async () => {
      b.disabled = true; b.textContent = "Construction…";
      try {
        await api("/api/mbt/construire", {method: "POST", body: {type: "parcours", id: b.dataset.mbtConstruire}});
        if (b.dataset.mbtPremiere && b.dataset.mbtPid) {  // jamais analysé : l'agent enrichit le modèle sans qu'on ait à le demander
          try { await api(`/api/qaflow/parcours/${encodeURIComponent(b.dataset.mbtPid)}/mbt/ia`, {method: "POST", body: {}}); activite(); }
          catch (e2) { erreur("Analyse MBT par l'agent non lancée : " + e2.message); }
        }
        S.vueMbtChoisie = false;
        afficher();
      }
      catch (err) { b.disabled = false; b.textContent = "Construire le modèle du parcours"; erreur(err.message); }
    });
    document.querySelectorAll("[data-mbt-generer]").forEach(b => b.onclick = async () => {
      const chemins = [...document.querySelectorAll("[name=chemin]:checked")].map(x => x.value);
      if (!chemins.length) { erreur("Coche au moins un chemin."); return; }
      document.querySelectorAll("[data-mbt-generer]").forEach(x => x.disabled = true);
      try {
        // mêmes cas que la liste affichée (déjà couverts compris) : sans cela, un cas coché « déjà couvert » ne crée rien
        const r = await api("/api/mbt/generer", {method: "POST", body: {id: b.dataset.mbtGenerer, chemins, strategie: "transitions", inclure_couverts: true}});
        // scénarios du résultat : ceux créés, et ceux qui existaient déjà pour ces chemins (réutilisés, pas recréés)
        const cles = [...(r.crees || []).map(x => x.cle), ...(r.ignores || []).map(x => x.scenario || x.existant || "").filter(Boolean)];
        if (b.dataset.suite === "automatisation") {
          if (!cles.length) throw new Error("Aucun scénario à automatiser pour ces chemins.");
          const d = await api("/api/automatisation/lancer", {method: "POST", body: {entree: "tests", reference: cles.join(","), tests: cles, ecran: "/qaflow#parcours"}});
          location.hash = `#automatisation/${encodeURIComponent(d.demande)}`;
          return;
        }
        $("#qf-mbt-res").innerHTML = `Scénarios BDD prêts à relire : ${esc(cles.join(", ") || "aucun")}. <a class="qf-lien" href="#parcours/${encodeURIComponent(location.hash.split("/")[1] || "")}/scenarios">Voir les scénarios du parcours</a>`;
      } catch (err) { erreur(err.message); }
      document.querySelectorAll("[data-mbt-generer]").forEach(x => x.disabled = false);
    });
  }

  /* ------------------------------------------------------------------ exécution en direct */
  const ST_TEST = {"réussi": "qf-ok", "échec": "qf-ko", "en cours": "qf-cours", "en attente": "", "ignoré": "qf-attente", "non exécuté": "qf-attente"};

  async function majDirect() {
    const z = $("#qf-direct-run");
    if (!z || document.hidden) return;
    const [d, gr, f] = await Promise.all([api("/api/execution/direct").catch(() => null), api("/api/execution/graphe").catch(() => null),
      api("/api/centre/file").catch(() => null)]);
    if (!$("#qf-direct-run")) return;
    const r = d && d.en_cours;
    const kpi = document.querySelector(".qf-kpis .qf-kpi b");  // compteur « en cours » tenu à jour avec le direct
    if (kpi) kpi.textContent = r ? "1" : kpi.textContent;
    if (!r) {
      if (z.dataset.etaitEnCours) { delete z.dataset.etaitEnCours; afficher(); return; }  // run terminé : compteurs et liste relus
      z.innerHTML = vide("Aucune exécution en cours : elle s'affichera ici en direct (test courant, keyword, écran, chemin).");
      return;
    }
    z.dataset.etaitEnCours = "1";
    // l'écran affiché est celui de l'appareil connecté : seulement pour un run mobile (un run web tourne dans son propre navigateur)
    // plateforme du run, sinon celle de l'application (un run de vérification ne la porte pas : SIMPLE est mobile)
    const app = (S.accueil || {}).application || {};
    const plateforme = (((f || {}).en_cours || {}).contexte || {}).plateforme
      || (app.type !== "web" && ["android", "ios"].find(x => (app.plateformes || []).includes(x))) || "";
    const mobile = ["android", "ios"].includes(plateforme);
    if (mobile) {
      const img = new Image();
      img.onload = () => { const m = $("#qf-direct-ecran"); if (m) m.replaceChildren(img); };
      img.src = "/api/frame.png?leger=1&t=" + Date.now();
    }
    const chemin = (gr && gr.ecrans || []).filter(e => e.etat !== "a_venir");
    z.innerHTML = `<div class="qf-tache-tete"><b>${esc(r.nom || r.suite || r.id)}</b><span class="qf-statut qf-cours">En cours · ${r.termines ?? 0} / ${r.total ?? "?"}</span></div>
      <div class="qf-direct" style="margin-top:10px"><div class="qf-miroir" id="qf-direct-ecran"><span class="qf-vide">${mobile ? "Écran…"
        : `Run ${esc(plateforme || "web")} : le navigateur du run est indépendant ; une capture est jointe à chaque échec.`}</span></div>
        <div><p>Test : <b>${esc(r.courant || "—")}</b>${r.etape ? ` · ${esc(r.etape)}` : ""}</p>${r.keyword ? `<p class="qf-vide qf-mono">${esc(r.keyword)}</p>` : ""}
          ${chemin.length ? `<p class="qf-vide">Chemin : ${chemin.map(e => `<span class="qf-statut ${e.etat === "echec" ? "qf-ko" : e.etat === "en_cours" ? "qf-cours" : e.etat === "reussi" ? "qf-ok" : ""}">${esc(e.nom)}</span>`).join(" → ")}</p>` : ""}
          <div style="max-height:260px;overflow:auto">${(r.tests || []).map(t => `<div class="qf-ligne"><span>${esc(t.nom)}${t.keyword_en_echec ? `<br><small class="qf-erreur">${esc(t.keyword_en_echec)}</small>` : ""}</span>
            <span class="qf-statut ${ST_TEST[t.statut] || ""}">${esc(t.statut)}</span></div>`).join("")}</div>
          <h3 style="margin-top:10px">Étapes${r.etapes_test ? ` · ${esc(r.etapes_test)}` : ""}</h3>${deroulementRun(r)}
          <div class="qf-boutons" style="margin-top:8px"><button class="qf-bouton qf-petit qf-secondaire" id="qf-arreter-run">Arrêter l'exécution</button></div></div></div>`;
    const er = z.querySelector("[data-etapes-run]");
    if (er) er.scrollTop = er.scrollHeight;  // la dernière étape reste visible
    $("#qf-arreter-run").onclick = async () => { if (confirm("Arrêter l'exécution en cours ?")) { await api("/api/run/arreter", {method: "POST", body: {}}).catch(err => alert(err.message)); majDirect(); } };
  }

  /* ------------------------------------------------------------------ déroulé d'un run en direct (commun)
     Étapes du test en cours (Gherkin) et, dessous, les keywords qu'elles appellent : statut et durée, celle de l'étape en
     cours comptée en direct. Même bloc dans Exécution (runs lancés par l'utilisateur) et sur la page d'une demande à
     l'agent (runs de l'automatisation). */
  const MOT_GK = {given: "Étant donné", when: "Quand", then: "Alors", and: "Et", but: "Mais"};
  function nomEtapeRun(nom) {
    const n = String(nom || "").replace(/^[\w]+\.(?=\S)/, "");  // « experiences_lifestyle.Given … » -> « Given … »
    const m = /^(given|when|then|and|but)\s+(.*)$/i.exec(n);
    return m ? {mot: MOT_GK[m[1].toLowerCase()], texte: m[2]} : {mot: "", texte: n.replace(/^(AppiumLibrary|BuiltIn|Collections|Browser|SeleniumLibrary)\./, "")};
  }
  function deroulementRun(r) {
    const et = r.etapes || [];
    if (!et.length) return vide("Les étapes s'afficheront dès que le premier test démarre.");
    const lignes = et.map(e => {
      const ouvert = !e.statut, duree = ouvert ? (Date.now() - new Date(e.t).getTime()) / 1000 : e.duree_s;
      const {mot, texte} = nomEtapeRun(e.nom), n1 = (e.niveau || 1) <= 1;
      const st = ouvert ? ["⏳", "qf-cours", "en cours"] : e.statut === "PASS" ? ["✓", "qf-ok", "réussi"] : e.statut === "FAIL" ? ["✗", "qf-ko", "échec"] : ["–", "", (e.statut || "").toLowerCase()];
      const lent = !ouvert && duree >= 15 ? " qf-run-lent" : "";
      return `<tr class="${n1 ? "qf-run-etape" : "qf-sous-etape"}${ouvert ? " qf-run-ouvert" : ""}"><td class="qf-mono">${esc((e.t || "").slice(11, 19))}</td>
        <td>${n1 ? (mot ? `<b>${esc(mot)}</b> ` : "") + esc(texte) : `<span class="qf-vide">↳ ${esc(texte)}</span>`}</td>
        <td class="qf-mono${lent}">${duree != null && isFinite(duree) ? duree.toFixed(1) + " s" : "—"}</td>
        <td><span class="qf-statut ${st[1]}" title="${esc(st[2])}">${st[0]} ${esc(st[2])}</span></td></tr>`;
    }).join("");
    return `<div class="qf-etapes-run" data-etapes-run><table class="qf-table"><thead><tr><th>Heure</th><th>Étape · keyword</th><th>Durée</th><th>Statut</th></tr></thead><tbody>${lignes}</tbody></table></div>`;
  }
  function blocRunDirect(r) {
    const ST = {"réussi": "qf-ok", "échec": "qf-ko", "en cours": "qf-cours"};
    return `<div class="qf-tache-tete"><b>${esc(r.nom || r.suite || r.id)}</b><span class="qf-statut qf-cours">En cours · ${r.termines ?? 0} / ${r.total ?? "?"} test(s)</span></div>
      ${(r.tests || []).length ? `<div class="qf-run-tests">${r.tests.map(t => `<span class="qf-statut ${ST[t.statut] || ""}" title="${esc(t.statut)}${t.duree_s != null ? " · " + t.duree_s + " s" : ""}">${t.statut === "réussi" ? "✓" : t.statut === "échec" ? "✗" : t.statut === "en cours" ? "⏳" : "·"} ${esc(t.nom.length > 60 ? t.nom.slice(0, 59) + "…" : t.nom)}${t.duree_s != null ? ` <small>${t.duree_s} s</small>` : ""}</span>`).join("")}</div>` : ""}
      <h4 style="margin:10px 0 4px">Test en cours : ${esc(r.etapes_test || r.courant || "—")}</h4>
      ${deroulementRun(r)}`;
  }
  async function majRunAgent() {  // page d'une demande à l'agent : le run qu'il a lancé, en direct
    const z = $("#qf-agent-run");
    if (!z || document.hidden) return;
    const d = await api("/api/execution/direct").catch(() => null), r = d && d.en_cours;
    if (!$("#qf-agent-run")) return;
    z.hidden = !r;
    if (!r) return;
    z.innerHTML = `<h3 style="margin-top:0">Run en direct</h3>${blocRunDirect(r)}`;
    const er = z.querySelector("[data-etapes-run]");
    if (er) er.scrollTop = er.scrollHeight;
  }

  /* ------------------------------------------------------------------ graphe de l'exécution en direct */
  const ETAT_RUN = {en_cours: "En cours", reussi: "Réussi", echec: "Échec", visite: "Visité", a_venir: "À venir"};
  let GR = null;

  function ecranDirect() {
    return `<h1 class="qf-titre">Exécution en direct</h1><p class="qf-sous">Le run qui tourne, projeté sur les écrans de l'application : où il en est, ce qu'il a parcouru, ce qui échoue.</p>
      <div class="qf-legende-cv">${Object.entries(ETAT_RUN).map(([k, l]) => `<span><i class="qf-run-pastille qf-run-${k}"></i>${l}</span>`).join("")}</div>
      <div class="qf-graphe-zone"><div class="qf-graphe" id="qf-graphe-run" aria-label="Graphe du run"></div>
        <aside class="qf-carte qf-graphe-cote" id="qf-run-cote" aria-live="polite">${vide("Lecture du run…")}</aside></div>`;
  }

  async function majGrapheRun() {
    const z = $("#qf-graphe-run");
    if (!z || document.hidden || !window.GrapheVue) return;
    const d = await api("/api/execution/graphe").catch(() => null);
    if (!$("#qf-graphe-run")) return;
    const cote = $("#qf-run-cote");
    if (!d || !d.run) { cote.innerHTML = vide("Aucune exécution suivie pour l'instant : lance un run (centre d'exécution) et il s'affiche ici en direct."); return; }
    const r = d.run;
    const data = {noeuds: d.ecrans.map(e => ({id: e.id, type: "ecran", libelle: e.nom, statut: e.connu ? "validé" : "à valider", proprietes: {}})),
      relations: d.liens.map(l => ({de: l.de, vers: l.vers, type: "mene_a", statut: "validé", id: `${l.de}|mene_a|${l.vers}`, libelle: ""}))};
    if (!GR || GR.c !== z) {
      GR = new GrapheVue(z, {onSelection: () => {}, onDevelopper: () => {}, onRelation: () => {}});
      const g = GR, obs = new ResizeObserver(() => { if (!document.body.contains(z)) obs.disconnect(); else if (g.data) g.ajuster(); });
      obs.observe(z);
    }
    if (GR.data && GR.garderPositions) GR.garderPositions();
    const premier = !GR.data;
    // une couche par étape du chemin parcouru (ordre d'arrivée sur chaque écran), les écrans à venir en dernier
    const ordre = new Map();
    (d.chemin || []).forEach(c => { if (!ordre.has(c.ecran)) ordre.set(c.ecran, ordre.size); });
    GR.afficher(data, "couches", n => ordre.has(n.id) ? ordre.get(n.id) : ordre.size);
    if (premier) setTimeout(() => GR && GR.ajuster(), 250);
    for (const e of d.ecrans) {
      const g = (GR.elNoeuds || new Map()).get(e.id);
      if (g) { Object.keys(ETAT_RUN).forEach(k => g.classList.remove(`qf-run-${k}`)); g.classList.add(`qf-run-${e.etat}`); }
    }
    const c = d.courant;
    cote.innerHTML = `<div class="qf-tache-tete"><b>${esc(r.nom || r.suite || r.id)}</b>${statut(r.statut === "en cours" ? "en_cours" : r.statut === "échec" ? "echec" : "termine")}</div>
      <p class="qf-vide">${r.termines ?? 0} test(s) terminé(s) sur ${r.total ?? "?"}</p>
      ${c ? `<p>Test : <b>${esc(c.test)}</b><br>Écran : <b>${esc((d.ecrans.find(e => e.id === c.ecran) || {}).nom || c.ecran)}</b><br><small class="qf-vide">${esc((c.action_courante || c).libelle || "")}</small></p>` : ""}
      <h3 style="margin-top:10px">Tests</h3>${(d.tests || []).map(t => `<div class="qf-ligne"><span>${esc(t.nom)}${t.cle_xray ? ` <small class="qf-vide qf-mono">${esc(t.cle_xray)}</small>` : ""}</span>
        <span class="qf-statut ${ST_TEST[t.statut] || ""}">${esc(t.statut)}</span></div>`).join("")}
      <h3 style="margin-top:10px">Dernières actions</h3>${(d.pas || []).slice(-8).reverse().map(p => `<div class="qf-ligne"><small>${esc(p.t)} ${esc(p.libelle)}</small>
        ${p.statut === "FAIL" ? '<span class="qf-statut qf-ko">échec</span>' : ""}</div>`).join("") || vide("—")}`;
  }

  /* ------------------------------------------------------------------ couverture des parcours par les tests */
  const ETAT_CV = {couvert: ["Couvert", "qf-ok"], partiel: ["Partiel", "qf-attente"], echec: ["Échec", "qf-ko"], non_couvert: ["Sans test", ""]};
  const etatCv = e => { const [l, c] = ETAT_CV[e] || [e, ""]; return `<span class="qf-statut ${c}">${esc(l)}</span>`; };
  const ORDRE_CV = {echec: 0, non_couvert: 1, partiel: 2, couvert: 3};  // ce qui demande une action d'abord
  const CVV = {q: "", etat: "", module: "", parcours: ""};
  const testOk = t => /PASS|réussi/i.test(t.statut || ""), testKo = t => /FAIL|échec/i.test(t.statut || "");
  const pastilleTest = t => `<span class="qf-statut ${testOk(t) ? "qf-ok" : testKo(t) ? "qf-ko" : ""}">${esc(t.statut || "jamais exécuté")}</span>`;
  // une bande de carrés : un par étape ou écran, coloré par sa couverture (la forme du parcours d'un coup d'œil)
  const bandeCv = l => `<span class="qf-cvb" aria-hidden="true">${l.map(e => `<i class="qf-cvb-${e.etat}" title="${esc(e.nom)} — ${esc((ETAT_CV[e.etat] || [e.etat])[0])}"></i>`).join("")}</span>`;
  const compteCv = l => { const n = l.filter(e => e.etat === "couvert").length; return `${n} / ${l.length} couvert(s)`; };
  function listeTests(ids, tests, max = 4) {
    const l = ids.map(i => tests[i]).filter(Boolean);
    if (!l.length) return `<span class="qf-vide">aucun test</span>`;
    const ligne = t => `<div class="qf-cv-test"><span>${esc(t.nom)}${t.cle_xray ? ` <small class="qf-mono qf-vide">${esc(t.cle_xray)}</small>` : ""}</span>${pastilleTest(t)}</div>`;
    return l.slice(0, max).map(ligne).join("") + (l.length > max ? `<details class="qf-cv-plus"><summary>${l.length - max} autre(s)</summary>${l.slice(max).map(ligne).join("")}</details>` : "");
  }

  function couvertureCorps(c, vue) {
    const tests = Object.fromEntries((c.tests || []).map(t => [t.id, t]));
    const ecrans = Object.fromEntries((c.ecrans || []).map(e => [e.id, e]));
    const q = CVV.q.trim().toLowerCase(), dans = (...x) => !q || x.join(" ").toLowerCase().includes(q);
    if (vue === "parcours") {
      const l = (c.parcours || []).filter(p => (!CVV.etat || p.etat === CVV.etat) && dans(p.libelle, ...(p.etapes || []).map(e => e.nom)))
        .sort((a, b) => (ORDRE_CV[a.etat] ?? 9) - (ORDRE_CV[b.etat] ?? 9) || a.libelle.localeCompare(b.libelle, "fr"));
      if (!l.length) return vide((c.parcours || []).length ? "Aucun parcours ne correspond à ces filtres." : "Aucun parcours : concevoir un parcours d'abord.");
      return l.map(p => {
        const et = (p.etapes || []).map(e => ({...e, tests: (ecrans[e.id] || {}).tests || []}));
        return `<details class="qf-carte qf-cv-parcours" ${q || l.length <= 3 ? "open" : ""}><summary><b>${esc(p.libelle)}</b>${etatCv(p.etat)}${bandeCv(et)}
            <small class="qf-vide">${compteCv(et)} · ${(p.tests || []).length} test(s)</small>
            ${p.parcours_utilisateur ? `<a class="qf-lien qf-cv-ouvrir" href="/qaflow#parcours/${encodeURIComponent(p.parcours_utilisateur)}" target="_blank" rel="noopener" title="Écrans, MBT et scénarios du parcours, dans un nouvel onglet">Ouvrir ↗</a>` : ""}</summary>
          <table class="qf-table qf-cv-table"><thead><tr><th style="width:34px">#</th><th>Étape (écran)</th><th style="width:110px">Couverture</th><th>Tests qui y passent</th><th style="width:150px"></th></tr></thead><tbody>
          ${et.map((e, k) => { const agir = p.parcours_utilisateur && e.id_carte && et.length > 1, d = `data-pid="${esc(p.parcours_utilisateur)}" data-nom="${esc(e.nom)}" data-parcours="${esc(p.libelle)}"`;
            return `<tr class="qf-cvl-${e.etat}"><td>${k + 1}</td><td>${esc(e.nom)}${p.depart && e.id_carte === p.depart ? ` <span class="qf-statut qf-ok" title="Écran de départ du parcours">départ</span>` : ""}</td><td>${etatCv(e.etat)}</td><td>${listeTests(e.tests, tests, 3)}</td>
            <td class="qf-cv-actions">${agir && k > 0 ? `<button type="button" class="qf-lien-bouton" data-cv-depart="${esc(e.id_carte)}" data-amont="${esc(et.slice(0, k).map(x => x.id_carte).filter(Boolean).join(","))}" ${d} title="Le parcours commence ici : les ${k} étape(s) au-dessus en sont retirées">Départ ici</button>` : ""}
              ${agir ? `<button type="button" class="qf-lien-bouton qf-danger" data-cv-retirer="${esc(e.id_carte)}" ${d} title="Cet écran ne fait pas partie du parcours">Retirer</button>` : ""}</td></tr>`; }).join("")}</tbody></table></details>`;
      }).join("");
    }
    if (vue === "ecrans") {
      const passe = {};  // écran -> parcours qui y passent
      (c.parcours || []).forEach(p => (p.etapes || []).forEach(e => (passe[e.id] = passe[e.id] || []).push(p.libelle)));
      const l = (c.ecrans || []).filter(e => (!CVV.etat || e.etat === CVV.etat) && (!CVV.module || (e.module || "Sans module") === CVV.module) && dans(e.nom, e.module, ...(passe[e.id] || [])));
      if (!l.length) return vide("Aucun écran ne correspond à ces filtres.");
      const groupes = {};
      l.forEach(e => (groupes[e.module || "Sans module"] = groupes[e.module || "Sans module"] || []).push(e));
      return Object.entries(groupes).sort((a, b) => a[0].localeCompare(b[0], "fr")).map(([m, es]) => {
        es.sort((a, b) => (ORDRE_CV[a.etat] ?? 9) - (ORDRE_CV[b.etat] ?? 9) || a.nom.localeCompare(b.nom, "fr"));
        return `<details class="qf-carte qf-cv-parcours" ${q || CVV.module || CVV.etat || Object.keys(groupes).length <= 3 ? "open" : ""}><summary><b>${esc(m)}</b>${bandeCv(es)}<small class="qf-vide">${compteCv(es)} · ${es.length} écran(s)</small></summary>
          <table class="qf-table qf-cv-table"><thead><tr><th>Écran</th><th style="width:110px">Couverture</th><th style="width:110px">Niveau</th><th>Parcours qui y passent</th><th>Tests qui y passent</th></tr></thead><tbody>
          ${es.map(e => `<tr class="qf-cvl-${e.etat}"><td>${esc(e.nom)}</td><td>${etatCv(e.etat)}</td><td>${esc(e.niveau || "—")}</td>
            <td>${(passe[e.id] || []).map(esc).join(", ") || `<span class="qf-vide">aucun parcours</span>`}</td><td>${listeTests(e.tests || [], tests, 3)}</td></tr>`).join("")}</tbody></table></details>`;
      }).join("");
    }
    // Tests × écrans : la matrice d'UN parcours (ses étapes dans l'ordre en colonnes), lisible ; l'application entière ne tient pas à l'écran
    const avec = (c.parcours || []).filter(p => (p.tests || []).length);
    const p = (c.parcours || []).find(x => x.id === CVV.parcours) || avec[0] || (c.parcours || [])[0];
    if (!p) return vide("Aucun parcours : concevoir un parcours d'abord.");
    const et = (p.etapes || []).map(e => ({...e, tests: (ecrans[e.id] || {}).tests || []}));
    const lignes = (p.tests || []).map(i => tests[i]).filter(t => t && dans(t.nom, t.cle_xray, t.fichier))
      .sort((a, b) => (testKo(b) - testKo(a)) || a.nom.localeCompare(b.nom, "fr"));
    return `<div class="qf-carte"><div class="qf-tache-tete"><b>${esc(p.libelle)}</b>${etatCv(p.etat)}${bandeCv(et)}<small class="qf-vide">${compteCv(et)} · ${lignes.length} test(s)</small></div>
      ${lignes.length ? `<div class="qf-cv-matrice-zone"><table class="qf-table qf-cv-matrice"><thead><tr><th>Test</th>${et.map((e, k) => `<th class="qf-cvl-${e.etat}" title="${esc(e.nom)} — ${esc((ETAT_CV[e.etat] || [e.etat])[0])}"><span>${k + 1}. ${esc(e.nom)}</span></th>`).join("")}<th>Écrans</th></tr></thead><tbody>
        ${lignes.map(t => { const n = et.filter(e => e.tests.includes(t.id)).length; return `<tr><td><b>${esc(t.nom)}</b><br><small class="qf-vide qf-mono">${esc(t.cle_xray || "sans clé Xray")}</small> ${pastilleTest(t)}</td>
          ${et.map(e => `<td class="qf-cellule">${e.tests.includes(t.id) ? `<span class="qf-point ${testKo(t) ? "qf-point-ko" : "qf-point-ok"}" title="${esc(t.nom)} passe par ${esc(e.nom)}"></span>` : ""}</td>`).join("")}<td>${n} / ${et.length}</td></tr>`; }).join("")}
        <tr class="qf-cv-total"><td>Tests par écran</td>${et.map(e => `<td class="qf-cellule">${e.tests.length || `<span class="qf-ko-texte">0</span>`}</td>`).join("")}<td></td></tr></tbody></table></div>`
        : vide("Aucun test ne passe par les écrans de ce parcours.")}</div>`;
  }

  async function ecranCouverture(arg) {
    const vue = ["parcours", "ecrans", "matrice"].includes(arg) ? arg : "parcours";
    // le calcul prend plusieurs secondes : gardé pendant qu'on passe d'un onglet à l'autre, refait sur demande
    const garde = S.couverture && Date.now() - S.couverture.lu < 300000 ? S.couverture : null;
    const c = garde ? garde.carte : await api("/api/couverture/carte");
    S.couverture = {carte: c, vue, lu: garde ? garde.lu : Date.now()};
    const ind = c.indicateurs || {};
    const onglets = [["parcours", "Parcours × étapes"], ["ecrans", "Écrans"], ["matrice", "Tests × écrans"]];
    const modules = [...new Set((c.ecrans || []).map(e => e.module || "Sans module"))].sort((a, b) => a.localeCompare(b, "fr"));
    const avec = (c.parcours || []).filter(p => (p.tests || []).length);
    if (vue === "matrice" && !(c.parcours || []).some(p => p.id === CVV.parcours)) CVV.parcours = ((avec[0] || (c.parcours || [])[0]) || {}).id || "";
    return `<h1 class="qf-titre">Couverture des parcours par les tests</h1><p class="qf-sous">Chaque parcours, étape par étape : quels tests le vérifient, et ce qui reste sans test.</p>
      <div class="qf-kpis">${[["parcours", "parcours"], ["parcours_couverts", "parcours couverts"], ["ecrans", "écrans"], ["couvert", "écrans couverts"], ["partiel", "partiels"], ["echec", "en échec"], ["non_couvert", "sans test"]]
        .map(([k, l]) => `<div class="qf-carte qf-kpi"><b>${ind[k] ?? 0}</b><span>${l}</span></div>`).join("")}</div>
      <nav class="qf-onglets" aria-label="Vue de la couverture">${onglets.map(([k, l]) => `<a href="#couverture/${k}" ${k === vue ? 'aria-current="page"' : ""}>${l}</a>`).join("")}</nav>
      <div class="qf-carte qf-ligne-form" id="qf-cv-filtres" style="margin-bottom:12px">
        ${vue === "matrice" ? `<label class="qf-us-champ" style="flex:2">Parcours<select class="qf-champ" id="qf-cv-parcours">${(c.parcours || []).slice().sort((a, b) => a.libelle.localeCompare(b.libelle, "fr"))
            .map(p => `<option value="${esc(p.id)}" ${p.id === CVV.parcours ? "selected" : ""}>${esc(p.libelle)} · ${(p.tests || []).length} test(s)</option>`).join("")}</select></label>` : ""}
        <label class="qf-us-champ" style="flex:2">Recherche<input class="qf-champ" id="qf-cv-q" type="search" placeholder="${vue === "matrice" ? "Un test (nom, clé Xray)" : vue === "ecrans" ? "Un écran, un module, un parcours" : "Un parcours ou un écran"}" value="${esc(CVV.q)}"></label>
        ${vue !== "matrice" ? `<label class="qf-us-champ">Couverture<select class="qf-champ" id="qf-cv-etat"><option value="">Tous les états</option>${Object.entries(ETAT_CV).map(([k, [l]]) => `<option value="${k}" ${k === CVV.etat ? "selected" : ""}>${l}</option>`).join("")}</select></label>` : ""}
        ${vue === "ecrans" ? `<label class="qf-us-champ">Module<select class="qf-champ" id="qf-cv-module"><option value="">Tous les modules</option>${modules.map(m => `<option ${m === CVV.module ? "selected" : ""}>${esc(m)}</option>`).join("")}</select></label>` : ""}
        <span class="qf-cv-legende">${Object.entries(ETAT_CV).map(([k, [l]]) => `<span><i class="qf-cvb-${k}"></i>${l}</span>`).join("")}</span></div>
      <div id="qf-cv-corps">${couvertureCorps(c, vue)}</div>
      <p class="qf-note">Une seule source : le Knowledge Graph de l'application (calculé le ${esc(date(c.date))}). Parcours, écrans et tests affichés ici sont ses nœuds, et « passe par » ses relations ;
        le dashboard et le panneau du graphe lisent le même calcul. <a class="qf-lien" href="#graphe/parcours">Voir dans le Knowledge Graph</a>
        · <button type="button" class="qf-lien-bouton" id="qf-cv-recalculer">Recalculer</button></p>`;
  }

  function brancherCouverture() {
    const z = $("#qf-cv-corps");
    if (!z) return;
    z.addEventListener("click", async ev => {
      const dp = ev.target.closest("[data-cv-depart]");
      if (dp) {
        const amont = dp.dataset.amont ? dp.dataset.amont.split(",") : [];
        if (!confirm(`Faire de « ${dp.dataset.nom} » le départ du parcours « ${dp.dataset.parcours} » ?` + String.fromCharCode(10)
          + `Les ${amont.length} écran(s) au-dessus (le chemin pour y arriver) sortent du parcours et ne seront plus reproposés ; le Knowledge Graph et la couverture se recalculent.`)) return;
        dp.disabled = true; dp.textContent = "…";
        try { await api(`/api/qaflow/parcours/${encodeURIComponent(dp.dataset.pid)}/ecrans/depart`, {method: "POST", body: {ecran: dp.dataset.cvDepart, en_amont: amont}}); S.couverture = null; afficher(); }
        catch (err) { dp.disabled = false; dp.textContent = "Départ ici"; alert(err.message); }
        return;
      }
      const b = ev.target.closest("[data-cv-retirer]");
      if (!b) return;
      if (!confirm(`Retirer « ${b.dataset.nom} » du parcours « ${b.dataset.parcours} » ? Il ne sera plus reproposé ; le Knowledge Graph et la couverture se recalculent.`)) return;
      b.disabled = true; b.textContent = "…";
      try { await api(`/api/qaflow/parcours/${encodeURIComponent(b.dataset.pid)}/ecrans/retirer`, {method: "POST", body: {ecrans: [b.dataset.cvRetirer]}}); S.couverture = null; afficher(); }
      catch (err) { b.disabled = false; b.textContent = "Retirer"; alert(err.message); }
    });
    const rc = $("#qf-cv-recalculer");
    if (rc) rc.onclick = () => { S.couverture = null; rc.textContent = "Calcul…"; afficher(); };
    const redessiner = () => { z.innerHTML = couvertureCorps(S.couverture.carte, S.couverture.vue); };
    const lier = (id, cle, ev = "onchange") => { const e = $(id); if (e) e[ev] = () => { CVV[cle] = e.value; redessiner(); }; };
    lier("#qf-cv-q", "q", "oninput"); lier("#qf-cv-etat", "etat"); lier("#qf-cv-module", "module"); lier("#qf-cv-parcours", "parcours");
  }

  /* ------------------------------------------------------------------ paramètres : application et projet */
  const TECHS_DEPOT = [["robot", "Robot (toutes)"], ["uiautomator", "UI Automator"], ["espresso", "Espresso"], ["xcuitest", "XCUITest (iOS)"]];
  /* Un dépôt = une ligne. Le réglage Xcode n'existe qu'une fois : dans la ligne du dépôt qui porte XCUITest (le dépôt iOS),
     affiché seulement quand XCUITest y est coché. */
  const XCODE = [["xcode_projet", "Projet ou workspace", "Simple.xcworkspace"], ["xcode_schema", "Schéma", "SimpleUITests"],
    ["xcode_cible", "Cible UI Tests", "SimpleUITests"], ["xcode_destination", "Destination", "platform=iOS Simulator,name=iPhone 15"],
    ["dossier_xcuitest", "Dossier des tests générés", "AtelierUITests"]];
  const ligneDepot = (d, i, auto = {}) => {
    const ios = (d.technologies || []).includes("xcuitest");
    return `<div class="qf-carte qf-depot" data-depot="${i}" style="margin:8px 0;padding:10px">
      <div class="qf-boutons">${TECHS_DEPOT.map(([k, l]) => `<label class="qf-case"><input type="checkbox" name="tech" value="${k}" ${(d.technologies || []).includes(k) ? "checked" : ""}> ${l}</label>`).join("")}
        ${d.dossier || d.gitlab_url ? `<button type="button" class="qf-lien-bouton qf-danger" data-retirer-depot title="Retirer ce dépôt de l'application (le clone n'est pas touché)">Retirer</button>` : ""}</div>
      <div class="qf-grille2"><label>Dossier local (clone)<input name="dossier" value="${esc(d.dossier || "")}" placeholder="C:\\depots\\mon-depot"></label>
        <label>Branche cible des merge requests<input name="branche" value="${esc(d.branche || "")}" placeholder="develop"></label></div>
      <div class="qf-grille2"><label>GitLab (https)<input name="gitlab_url" value="${esc(d.gitlab_url || "")}" placeholder="https://gitlab.exemple"></label>
        <label>Projet GitLab (groupe/chemin)<input name="gitlab_projet" value="${esc(d.gitlab_projet || "")}" placeholder="groupe/mon-depot"></label></div>
      <div class="qf-xcode" ${ios ? "" : "hidden"}><p class="qf-vide" style="margin:6px 0 0">Projet Xcode de ce dépôt iOS (XCUITest)</p>
        <div class="qf-grille2">${XCODE.map(([k, l, ph]) => `<label>${l}<input name="${k}" value="${esc(auto[k] || "")}" placeholder="${esc(ph)}"></label>`).join("")}</div></div></div>`;
  };

  /* Les dépôts déclarés, sans doublon (même dossier ou même GitLab = un seul dépôt, technologies réunies), plus une ligne vide. */
  function depotsUniques(a) {
    const dep = a.depot || {}, vus = new Map();
    for (const d of [...(a.depots || []), ...(dep.dossier || dep.gitlab_url ? [{...dep, technologies: dep.technologies || ["robot"]}] : [])]) {
      const cle = (d.dossier || "").trim().toLowerCase().replace(/[\\/]+$/, "") || `${(d.gitlab_url || "").trim()}|${(d.gitlab_projet || "").trim()}`;
      const deja = vus.get(cle);
      if (deja) deja.technologies = [...new Set([...(deja.technologies || []), ...(d.technologies || [])])];
      else vus.set(cle, {...d, technologies: [...(d.technologies || [])]});
    }
    return [...vus.values()];
  }

  /* Nouvelle application : nom, type et cibles. Le reste (dépôts, Xcode, Jira) se règle ensuite dans sa fiche. */
  const carteNouvelleApp = (projetXray, ouverte) => `<details class="qf-carte qf-nouvelle-app" id="qf-nouvelle-app" ${ouverte ? "open" : ""} style="margin-bottom:14px">
      <summary><b>+ Nouvelle application</b> <small class="qf-vide">une application mobile, web ou API de ce projet</small></summary>
      <form class="qf-form" id="qf-form-nouvelle-app" style="max-width:none;margin-top:10px">
        <div class="qf-grille2"><label>Nom<input name="nom" required placeholder="Mon application"></label>
          <label>Projet Xray (clé)<input name="projet_xray" value="${esc(projetXray || "")}" placeholder="TAM"></label></div>
        <div class="qf-modes" role="radiogroup" aria-label="Type d'application">
          ${[["mobile", "Mobile"], ["web", "Web"], ["api", "API"]].map(([k, l], i) => `<label class="qf-mode-radio"><input type="radio" name="type" value="${k}" ${i ? "" : "checked"}> ${l}</label>`).join("")}</div>
        <div data-type="mobile"><div class="qf-boutons"><label class="qf-case"><input type="checkbox" name="android" checked> Android</label>
            <label class="qf-case"><input type="checkbox" name="ios"> iOS</label></div>
          <div class="qf-grille2"><label>Android : package<input name="android_package" placeholder="com.exemple.app"></label>
            <label>iOS : bundle id<input name="ios_bundle" placeholder="com.exemple.app"></label></div></div>
        <div data-type="web" hidden><label>URL de l'application<input name="web_url" placeholder="https://recette.exemple/"></label></div>
        <div data-type="api" hidden><div class="qf-grille2"><label>URL de base de l'API<input name="api_url" placeholder="https://api.exemple/v1"></label>
          <label>Contrat OpenAPI (facultatif)<input name="openapi" placeholder="https://api.exemple/openapi.json"></label></div></div>
        <label>Build / version (facultatif)<input name="build" placeholder="4.4 (608)"></label>
        <p class="qf-erreur" id="qf-erreur-app" role="alert" hidden></p>
        <div class="qf-boutons"><button class="qf-bouton">Créer l'application</button>
          <small class="qf-vide">Elle devient l'application courante ; ses dépôts de tests se déclarent ensuite dans sa fiche.</small></div>
      </form></details>`;

  function brancherNouvelleApp() {
    const f = $("#qf-form-nouvelle-app");
    if (!f) return;
    const montrer = () => f.querySelectorAll("[data-type]").forEach(z => { z.hidden = z.dataset.type !== f.type.value; });
    f.querySelectorAll("[name=type]").forEach(x => x.onchange = montrer);
    const err = $("#qf-erreur-app"), dire = t => { err.textContent = t; err.hidden = !t; };
    f.onsubmit = async e => {
      e.preventDefault(); dire("");
      const v = Object.fromEntries(new FormData(f)), t = f.type.value;
      const corps = {nom: v.nom.trim(), type: t, projet_xray: v.projet_xray.trim(), build: v.build.trim(), plateformes: []};
      if (t === "mobile") {
        if (f.android.checked) { corps.plateformes.push("android"); corps.android = v.android_package.trim() ? {app_package: v.android_package.trim()} : {}; }
        if (f.ios.checked) { corps.plateformes.push("ios"); corps.ios = v.ios_bundle.trim() ? {bundle_id: v.ios_bundle.trim()} : {}; }
        if (!corps.plateformes.length) return dire("Application mobile : cocher Android et / ou iOS.");
      } else if (t === "web") {
        corps.plateformes = ["web"];
        if (!/^https?:\/\//.test(v.web_url.trim())) return dire("Application web : URL http(s):// attendue.");
        corps.web = {url: v.web_url.trim()};
      } else {
        corps.plateformes = ["api"]; corps.api = {url: v.api_url.trim(), openapi: v.openapi.trim()};
      }
      const b = f.querySelector("button"); b.disabled = true;
      try {
        const cfg = await api("/api/apps", {method: "POST", body: corps});
        await charger();
        S.appCreee = cfg.nom;
        if (location.hash === "#parametres") afficher(); else location.hash = "#parametres";
      } catch (er) { b.disabled = false; dire(er.message); }
    };
  }

  /* Paramètres › Tests Xray de l'application : quels tests Xray la copie locale lit (JQL, dossiers), les Test Plans et
     Test Executions de l'application, et la synchronisation (lecture seule dans Jira / Xray). */
  function voletSourceXray(cf) {
    const s = cf.source || {}, cle = cf.application.projet_xray || "";
    const dos = (cf.dossiers || []).map(d => typeof d === "string" ? d : d.chemin || d.path || "").filter(Boolean);
    return `<form class="qf-form qf-carte" id="qf-form-xray" style="max-width:none" onsubmit="return false">
      <h3>Tests Xray de l'application « ${esc(cf.application.nom)} »</h3>
      <p class="qf-vide" style="margin-top:-4px">Ce que la copie locale de Xray lit pour cette application : elle alimente Rapports (couverture, performance,
        pilotage), Tests manuels et la couverture des US. ${s.deduite ? `<b>Aujourd'hui : tout le projet ${esc(cle)}</b> (JQL déduite).` : "JQL réglée pour l'application."}</p>
      <label>JQL des tests ${s.deduite ? '<span class="qf-statut qf-attente">déduite : tout le projet</span>' : ""}
        <textarea class="qf-champ qf-mono" name="jql" rows="2" placeholder='project = "${esc(cle)}" AND issuetype = "Test" AND labels = SIMPLE'>${esc(s.jql || "")}</textarea></label>
      <p class="qf-vide" style="margin:-4px 0 6px">Pour ne lire que les tests de l'application : ajouter un critère qui les distingue (label, composant, clés…), puis « Tester ».</p>
      <label>Dossiers Xray de l'application (rangement des tests publiés) <select class="qf-champ" name="dossiers" multiple size="${Math.min(6, Math.max(2, dos.length))}">
        ${dos.map(d => `<option value="${esc(d)}" ${(s.dossiers || []).includes(d) ? "selected" : ""}>${esc(d)}</option>`).join("") || '<option disabled>Dossiers inconnus : importer les définitions Xray (Tests › Tests manuels)</option>'}</select></label>
      <div class="qf-boutons"><button type="button" class="qf-bouton qf-petit qf-secondaire" data-xr="tester">Tester la JQL</button>
        <button type="button" class="qf-bouton qf-petit" data-xr="enregistrer">Enregistrer</button>
        <button type="button" class="qf-bouton qf-petit qf-secondaire" data-xr="synchroniser">Synchroniser maintenant</button></div>
      <p class="qf-vide" id="qf-xr-res" role="status"></p>
      <h3 style="margin-top:10px">Test Plans et Test Executions</h3>
      <label>JQL des Test Plans ${s.plans_deduite ? '<span class="qf-statut">tout le projet</span>' : ""}<textarea class="qf-champ qf-mono" name="jql_plans" rows="2" placeholder='project = "${esc(cle)}" AND issuetype = "Test Plan"'>${esc(s.plans_deduite ? "" : s.jql_plans || "")}</textarea></label>
      <label>JQL des Test Executions ${s.executions_deduite ? '<span class="qf-statut">tout le projet</span>' : ""}<textarea class="qf-champ qf-mono" name="jql_executions" rows="2" placeholder='project = "${esc(cle)}" AND issuetype = "Test Execution"'>${esc(s.executions_deduite ? "" : s.jql_executions || "")}</textarea></label>
      <div class="qf-boutons"><button type="button" class="qf-bouton qf-petit qf-secondaire" data-xr="tester_plans">Tester (plans)</button>
        <button type="button" class="qf-bouton qf-petit" data-xr="conteneurs">Enregistrer</button></div>
      <p class="qf-vide" id="qf-xr-res2" role="status"></p></form>`;
  }
  function brancherSourceXray() {
    const f = $("#qf-form-xray");
    if (!f) return;
    const dire = (id, h) => { $(id).innerHTML = h; };
    const tester = async (jql, id) => {
      if (!jql.trim()) { dire(id, "JQL vide : tout le projet Xray."); return; }
      dire(id, "Interrogation de Jira…");
      try { const r = await api("/api/apps/source/tester", {method: "POST", body: {jql}});
        dire(id, `<b>${r.nombre}${r.plafond ? "+" : ""}</b> ticket(s) : ${r.exemples.map(x => `${esc(x.cle)} ${esc(x.resume)} <small>(${esc(x.type)})</small>`).join(" · ")}`); }
      catch (e) { dire(id, `<span class="qf-erreur">${esc(e.message)}</span>`); }
    };
    f.onclick = async e => {
      const b = e.target.closest("[data-xr]");
      if (!b) return;
      const k = b.dataset.xr, dossiers = [...f.dossiers.selectedOptions].map(o => o.value).filter(Boolean);
      if (k === "tester") return tester(f.jql.value, "#qf-xr-res");
      if (k === "tester_plans") return tester(f.jql_plans.value, "#qf-xr-res2");
      b.disabled = true;
      try {
        if (k === "enregistrer") { await api("/api/apps/source", {method: "POST", body: {jql: f.jql.value, dossiers}}); dire("#qf-xr-res", "✓ Périmètre des tests enregistré."); }
        if (k === "conteneurs") { await api("/api/apps/source/conteneurs", {method: "POST", body: {jql_plans: f.jql_plans.value, jql_executions: f.jql_executions.value}}); dire("#qf-xr-res2", "✓ Enregistré."); }
        if (k === "synchroniser") {
          dire("#qf-xr-res", "Synchronisation : lecture des tests, exigences et liens dans Jira / Xray (une ou deux minutes)…");
          const r = await api("/api/patrimoine/synchroniser", {method: "POST", body: {}});
          dire("#qf-xr-res", `✓ Copie locale synchronisée${r && r.tests_application != null ? ` : ${r.tests_application} test(s)` : ""}. Rapports › Couverture la lit maintenant.`);
        }
      } catch (err) { dire(k === "conteneurs" ? "#qf-xr-res2" : "#qf-xr-res", `<span class="qf-erreur">${esc(err.message)}</span>`); }
      b.disabled = false;
    };
  }

  async function ecranParametres(arg = "") {
    const [apps, cx, ia, technos, cf] = await Promise.all([api("/api/apps"), api("/api/connexions").catch(() => null), carteIa(),
      api("/api/automatisation/technologies").catch(() => []), api("/api/apps/configuration").catch(() => null)]);
    const a = (apps.applications || []).find(x => x.slug === apps.active) || {};
    const pl = a.plateformes || [];
    const champ = (nom, lib, val, ph = "", extra = "") => `<label>${lib}<input name="${nom}" value="${esc(val || "")}" placeholder="${esc(ph)}" ${extra}></label>`;
    const secrets = ((cx || {}).secrets || []).filter(s => /XRAY_CLIENT_ID|XRAY_CLIENT_SECRET|JIRA_API_TOKEN|GITLAB_TOKEN/.test(s.nom));
    const LIB_S = {XRAY_CLIENT_ID: "Xray : client id", XRAY_CLIENT_SECRET: "Xray : client secret", JIRA_API_TOKEN: "Jira : jeton d'API", GITLAB_TOKEN: "GitLab : jeton"};
    const creee = S.appCreee; S.appCreee = "";
    // une carte par réglage, avec son état ; un clic ouvre le formulaire (un seul à la fois, gardé après un enregistrement)
    if (arg === "nouvelle" || !a.slug) S.paramVolet = "nouvelle";
    if (arg === "projet") S.paramVolet = "projet";
    if (arg === "xray") S.paramVolet = "xray";
    if (creee) S.paramVolet = "app";
    const vol = S.paramVolet || "";
    const depots = depotsUniques(a).filter(d => d.dossier || d.gitlab_url);
    const sec = secrets.filter(s => s.present).length;
    const jira = ((cx || {}).general_effectif || {}).jira_url || "";
    const ie = S.iaEtat || {};
    const ligne = (lib, val) => `<li><span>${esc(lib)}</span><b>${esc(val)}</b></li>`;
    const carteP = (id, titre, ok, okLib, koLib, lignes, ico) => `<button type="button" class="qf-param-carte ${vol === id ? "qf-actif" : ""}" data-volet-ouvrir="${id}" aria-expanded="${vol === id}">
        <span class="qf-param-tete"><i aria-hidden="true">${ico}</i><b>${esc(titre)}</b>
          <span class="qf-statut ${ok ? "qf-ok" : "qf-attente"}">${esc(ok ? okLib : koLib)}</span></span>
        <ul>${lignes}</ul><span class="qf-param-action">${vol === id ? "Fermer" : "Paramétrer →"}</span></button>`;
    const volet = (id, html) => `<section class="qf-param-volet" data-volet="${id}" ${vol === id ? "" : "hidden"}>${html}</section>`;
    const grille = `<div class="qf-param-grille">
      ${ia ? carteP("ia", "IA de l'atelier", ie.pret, "Prêt", "À régler",
        ligne("Agent", ie.agent || "—") + ligne("Modèle", ie.modele || "par défaut") + ligne("MCP et règles", ie.mcp && ie.regles ? "À jour" : "À installer"), "✦") : ""}
      ${a.slug ? carteP("app", `Application « ${a.nom || a.slug} »`, !!(pl.length && depots.length), "Configurée", "Dépôt à déclarer",
        ligne("Plateformes", pl.join(", ") || "aucune") + ligne("Projet Xray", a.projet_xray || "—") + ligne("Dépôts de tests", String(depots.length))
        + ligne("Technologie", (a.automatisation || {}).technologie_defaut || "selon le type"), "▣") : ""}
      ${cx ? carteP("acces", "Accès Jira et Xray", !!jira && sec === secrets.length, "Complets", "Incomplets",
        ligne("Jira", jira ? jira.replace(/^https?:\/\//, "") : "URL absente") + ligne("Secrets", `${sec} / ${secrets.length} dans le coffre`), "⚿") : ""}
      ${cf && cf.application ? (src => carteP("xray", "Tests Xray de l'application", !src.deduite, "Périmètre réglé", "Tout le projet " + (cf.application.projet_xray || ""),
        ligne("Tests lus", src.deduite ? "tout le projet " + (cf.application.projet_xray || "") : "JQL de l'application") + ligne("Dossiers Xray", String((src.dossiers || []).length))
        + ligne("Copie locale", cf.copie_marquee ? "synchronisée" : "jamais synchronisée"), "⇅"))(cf.source || {}) : ""}
      ${carteP("projet", "Nouveau projet", true, "Optionnel", "",
        ligne("Projets déclarés", String(((S.projets || {}).projets || []).length)) + ligne("Projet actif", ((S.projets || {}).projets || []).find(x => x.id === (S.projets || {}).actif)?.nom || "—"), "⊕")}
      ${carteP("nouvelle", "Nouvelle application", true, "Optionnel", "",
        ligne("Applications du projet", String((apps.applications || []).length)) + ligne("Application courante", a.nom || "aucune"), "+")}
    </div>`;
    return `<h1 class="qf-titre">Paramètres</h1><p class="qf-sous">Chaque carte montre l'état d'un réglage : clique pour le paramétrer.</p>
      ${creee ? `<p class="qf-succes" role="status">Application « ${esc(creee)} » créée : c'est maintenant l'application courante. Déclare ses dépôts de tests ci-dessous.</p>` : ""}
      ${grille}
      ${volet("nouvelle", carteNouvelleApp(a.projet_xray, true))}
      ${cf && cf.application ? volet("xray", voletSourceXray(cf)) : ""}
      ${volet("projet", `<form class="qf-form qf-carte" id="qf-form-nouveau-projet" style="max-width:none">
        <h3>Nouveau projet de tests</h3>
        <p class="qf-vide" style="margin-top:-4px">Un projet = un dossier de tests sur ce poste (clone du dépôt) : sa connaissance, ses parcours, ses tests et ses réglages y sont rangés. Il apparaît ensuite dans le menu « Projet » en haut.</p>
        <div class="qf-grille2">${champ("nom", "Nom du projet", "", "Ex. SimpleQA", 'required maxlength="80"')}${champ("dossier", "Dossier du dépôt sur ce poste", "", "C:\\Users\\moi\\Documents\\mon-projet", "required")}</div>
        <div class="qf-grille2">${champ("xray_projet", "Projet Xray (clé, facultatif)", "", "TAM")}${champ("jira_projet", "Projet Jira (clé, facultatif)", "", "TAM")}</div>
        ${champ("jira_url", "Jira : URL (facultatif)", "", "https://exemple.atlassian.net")}
        <label class="qf-case"><input type="checkbox" name="ouvrir"> L'ouvrir maintenant (il devient le projet actif ; refusé pendant un run)</label>
        <p class="qf-erreur" id="qf-np-erreur" role="alert" hidden></p>
        <div class="qf-boutons"><button class="qf-bouton">Créer le projet</button></div></form>`)}
      ${volet("ia", ia)}
      ${volet("app", a.slug ? `<form class="qf-form qf-carte" id="qf-form-app" data-slug="${esc(a.slug)}" style="max-width:none">
        <h3>Application « ${esc(a.nom || a.slug)} »</h3>
        <p class="qf-vide" style="margin-top:-4px">Écrans attendus, données de référence, règles : <a class="qf-lien" href="#connaissance">Connaissance de l'application</a>.</p>
        <div class="qf-grille2">${champ("nom", "Nom", a.nom)}${champ("projet_xray", "Projet Xray (clé)", a.projet_xray, "TAM")}</div>
        ${champ("jira_projets", "Projets Jira associés (clés, séparées par des virgules)", (a.jira_projets || []).join(", "), "TAM, SIMPLE")}
        <label>Technologie d'automatisation par défaut<select name="technologie_defaut">
          <option value="">Selon le type de l'application (${esc(a.type === "web" ? "Robot web" : a.type === "api" ? "Robot API" : "Robot Appium")})</option>
          ${technos.filter(t => !(t.plateformes || []).length || (t.plateformes || []).some(x => pl.includes(x)))
            .map(t => `<option value="${esc(t.nom)}" ${t.nom === (a.automatisation || {}).technologie_defaut ? "selected" : ""}>${esc(t.libelle)}${t.disponible ? "" : " — " + esc(t.raison || "indisponible")}</option>`).join("")}</select></label>
        <p class="qf-vide" style="margin-top:-4px">Ce que « Automatiser » produit sans autre choix (modifiable à chaque demande). Le code va dans le dépôt déclaré pour cette technologie ci-dessous.</p>
        <label class="qf-case"><input type="checkbox" id="qf-cartographie-runs" ${(a.automatisation || {}).cartographie_runs === "non" ? "" : "checked"}>
          Mettre à jour le graphe à chaque run (Robot et Kotlin : écrans, transitions, traces, points de rupture ; un peu plus lent)</label>
        <h3 style="margin-top:8px">Cibles</h3>
        <div class="qf-grille2">${champ("web_url", "Web : URL", (a.web || {}).url, "https://recette.exemple/")}
          ${champ("android_package", "Android : package", (a.android || {}).app_package, "com.exemple.app")}</div>
        <div class="qf-grille2">${champ("android_activity", "Android : activité (facultatif)", (a.android || {}).app_activity)}
          ${champ("ios_bundle", "iOS : bundle id", (a.ios || {}).bundle_id, "com.exemple.app")}</div>
        <p class="qf-vide">Plateformes déclarées : ${esc(pl.join(", ") || "aucune")}.</p>
        <h3 style="margin-top:8px">Dépôts des tests, un par technologie</h3>
        <p class="qf-vide">Le code généré de chaque technologie est écrit dans SON dépôt (clone local), commité puis proposé en merge request sur son GitLab : ex. Robot dans le dépôt de tests, UI Automator dans le dépôt Android, XCUITest dans le dépôt iOS de l'application. Sans dépôt : le dossier du projet.</p>
        <div id="qf-depots">${(l => [...l, ...(l.length ? [] : [{}])])(depotsUniques(a)).map((d, i) => ligneDepot(d, i, a.automatisation || {})).join("")}</div>
        <button type="button" class="qf-bouton qf-petit qf-secondaire" id="qf-ajout-depot">+ Ajouter un dépôt</button>
        <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p>
        <div class="qf-boutons"><button class="qf-bouton">Enregistrer l'application</button><span class="qf-vide" id="qf-app-ok"></span></div>
      </form>` : vide("Aucune application : la créer avec « + Nouvelle application » ci-dessus."))}
      ${volet("acces", cx ? `<form class="qf-form qf-carte" id="qf-form-projet" style="max-width:none">
        <h3>Projet : accès Jira et Xray</h3>
        <div class="qf-grille2">${champ("jira_url", "Jira : URL", cx.general.jira_url, "https://exemple.atlassian.net")}${champ("jira_email", "Jira : e-mail du compte", cx.general.jira_email)}</div>
        ${champ("xray_url", "Xray : URL (facultatif)", cx.general.xray_url, "https://xray.cloud.getxray.app")}
        ${(eff => eff.jira_url || eff.xray_url ? `<p class="qf-vide">En usage pour ce projet :
          ${eff.jira_url ? `Jira / Xray <a class="qf-lien" href="${esc(eff.jira_url)}" target="_blank" rel="noopener">${esc(eff.jira_url)} ↗</a>` : ""}
          ${eff.xray_url ? ` · API Xray <span class="qf-mono">${esc(eff.xray_url)}</span>` : ""}
          ${cx.general.jira_url ? "" : " (réglée par le projet ; un champ vide ci-dessus la laisse inchangée)"}</p>`
          : `<p class="qf-erreur">Aucune URL Jira : les clés TAM-… ne peuvent pas s'ouvrir dans Xray. Renseigner « Jira : URL ».</p>`)(cx.general_effectif || {})}
        <div class="qf-boutons"><button class="qf-bouton qf-secondaire">Enregistrer</button></div>
        <table class="qf-table" style="margin-top:10px"><thead><tr><th>Secret</th><th>État</th><th>Nouvelle valeur</th><th></th></tr></thead><tbody>
          ${secrets.map(s => `<tr><td>${esc(LIB_S[s.nom] || s.nom)}<br><small class="qf-vide qf-mono">${esc(s.nom)}</small></td>
            <td><span class="qf-statut ${s.present ? "qf-ok" : "qf-attente"}">${s.present ? (s.source === "coffre" ? "Dans le coffre" : "Présent") : "Absent"}</span></td>
            <td><input class="qf-champ" type="password" autocomplete="new-password" data-secret="${esc(s.nom)}" placeholder="saisir pour remplacer"></td>
            <td><button type="button" class="qf-bouton qf-petit qf-secondaire" data-enregistrer-secret="${esc(s.nom)}">Enregistrer</button></td></tr>`).join("")}</tbody></table>
        <p class="qf-vide">Les secrets vont au coffre du système (${esc((cx.coffre || {}).systeme || "coffre")}) : jamais écrits dans un fichier, jamais renvoyés.</p>
      </form>` : "")}`;
  }

  /* Paramètres › IA de l'atelier : quel agent (Claude Code, Cursor) traite les demandes, comment elles lui parviennent,
     s'il est l'IA de l'atelier (jugements, MBT, releases, testabilité), et l'état de sa liaison MCP. */
  /* Accueil + état de l'agent. En hébergé, l'accueil est calculé par le serveur (base), mais l'agent est celui du PC :
     /api/cursor/pret est relayé au connecteur du poste quand il est en ligne, et c'est lui qui fait foi. */
  async function chargerAccueil() {
    const [a, p] = await Promise.all([api("/api/qaflow/accueil"), api("/api/cursor/pret").catch(() => null)]);
    if (p && a && !a.erreur) a.agent = p;
    return a;
  }

  async function carteIa() {
    const [b, ag] = await Promise.all([api("/api/cursor/boite").catch(() => null), api("/api/agents-ia").catch(() => null)]);
    if (!b) return "";
    const pret = (S.accueil || {}).agent || {};
    const mcp = ((ag || {}).agents || {})[b.agent === "claude_code" ? "claude_code" : "cursor"] || {};
    const regles = b.agent === "claude_code" ? Object.values((ag || {}).regles_claude_code || {}) : Object.values((ag || {}).regles || {}).map(x => x.statut);
    const reglesOk = regles.length && regles.every(x => x === "identique");
    const f = b.ia || {}, cli = b.cli || {};
    const etat = (ok, oui, non) => `<span class="qf-statut ${ok ? "qf-ok" : "qf-attente"}">${esc(ok ? oui : non)}</span>`;
    const modeleLib = b.agent === "claude_code" ? (b.modeles || {})[b.modele || ""] : (b.modeles_cursor || {})[b.modele_cursor || ""];
    S.iaEtat = {agent: b.agent_nom, modele: modeleLib || (b.agent === "claude_code" ? b.modele : b.modele_cursor) || "par défaut",
      pret: !!pret.pret, raison: pret.raison || "", mcp: !!(mcp.installe && mcp.a_jour), regles: !!reglesOk};
    return `<form class="qf-form qf-carte" id="qf-form-ia" style="max-width:none;margin-bottom:14px">
      <h3>IA de l'atelier</h3>
      <p class="qf-vide">L'agent choisi reçoit toutes les demandes de l'atelier (automatisation, analyse MBT, jugements, releases, testabilité) et travaille par le MCP de l'atelier. Chaque demande est suivie dans Activité IA.</p>
      <div class="qf-modes" role="radiogroup" aria-label="Agent">
        ${Object.entries(b.agents || {}).map(([k, l]) => `<label class="qf-mode-radio"><input type="radio" name="agent" value="${esc(k)}" ${k === b.agent ? "checked" : ""}> ${esc(l)}</label>`).join("")}</div>
      <label>Comment les demandes lui parviennent<select name="envoi" class="qf-champ">
        ${Object.entries(b.envois || {}).filter(([k]) => b.agent === "cursor" || !(b.envois_cursor_seul || []).includes(k))
          .map(([k, l]) => `<option value="${esc(k)}" ${k === b.envoi ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
      ${b.agent === "claude_code" ? `<label>Modèle de Claude Code pour les demandes de l'atelier<select name="modele" class="qf-champ">
        ${Object.entries(b.modeles || {}).map(([k, l]) => `<option value="${esc(k)}" ${k === (b.modele || "") ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`
      : `<label>Modèle de Cursor pour les demandes de l'atelier<select name="modele_cursor" class="qf-champ" id="qf-modele-cursor">
        ${Object.entries(b.modeles_cursor || {"": "Celui du compte Cursor (auto)"}).map(([k, l]) => `<option value="${esc(k)}" ${k === (b.modele_cursor || "") ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>
        <small class="qf-vide" id="qf-modele-cursor-info">Liste de ton compte Cursor (agent models)…</small></label>`}
      <label class="qf-case"><input type="checkbox" name="ia_cursor" ${f.fournisseur === "cursor" ? "checked" : ""} ${f.impose ? "disabled" : ""}>
        ${esc(b.agent_nom)} est l'IA de l'atelier, par le MCP (Discovery, MBT, automatisation, jugements, releases, testabilité et
        QA Agent Assistant : sinon règles seules)</label>
      ${f.impose ? `<p class="qf-vide">Fournisseur imposé par l'entreprise (variable IA_FOURNISSEUR) : « ${esc(f.impose)} ». Un LLM interne ou l'API Claude se règlent par variables d'environnement.</p>` : ""}
      <table class="qf-table" style="margin-top:8px"><tbody>
        <tr><td>Agent prêt à prendre une demande</td><td>${etat(pret.pret, "Prêt", "Non prêt")}${pret.pret ? "" : ` <small class="qf-vide">${esc(pret.raison || "")}${pret.a_faire ? " — " + esc(pret.a_faire) : ""}</small>`}</td></tr>
        <tr><td>Ligne de commande <span class="qf-mono">${esc(cli.commande || "")}</span></td><td>${etat(cli.trouvee && cli.valide, cli.connecte === false ? "Installée, non connectée" : "Installée", "Introuvable")}</td></tr>
        <tr><td>Serveur MCP de l'atelier pour ${esc(b.agent_nom)}</td><td>${etat(mcp.installe && mcp.a_jour, "Installé et à jour", mcp.installe ? "À mettre à jour" : "Non installé")}
          <small class="qf-vide qf-mono">${esc(mcp.fichier || "")}</small></td></tr>
        <tr><td>Règles du projet pour ${esc(b.agent_nom)}</td><td>${etat(reglesOk, "À jour", "À installer ou à mettre à jour")}</td></tr></tbody></table>
      <div class="qf-boutons" style="margin-top:10px"><button class="qf-bouton">Enregistrer</button>
        <button type="button" class="qf-bouton qf-secondaire" id="qf-ia-verifier">Vérifier l'agent</button>
        <button type="button" class="qf-bouton qf-secondaire" id="qf-ia-installer" data-agent="${esc(b.agent)}">Installer le MCP et les règles</button>
        ${b.agent === "cursor" ? '<button type="button" class="qf-bouton qf-secondaire" id="qf-ia-autoriser" title="Autorise les seuls outils de l\'atelier et bloque les écritures directes de fichiers par Cursor (.cursor/cli.json) : il écrit par l\'atelier, comme Claude Code">Autoriser l\'atelier, bloquer les écritures directes</button>' : ""}</div>
      <p class="qf-vide" id="qf-ia-res" role="status"></p></form>`;
  }

  function brancherIa() {
    const f = $("#qf-form-ia");
    if (!f) return;
    const res = $("#qf-ia-res");
    const dire = t => { res.textContent = t; };
    f.querySelectorAll("[name=agent]").forEach(x => x.onchange = () => f.requestSubmit());  // la liste des envois dépend de l'agent
    const selC = $("#qf-modele-cursor");
    if (selC) {  // modèles du compte Cursor : lus par la ligne de commande (quelques secondes, puis gardés une heure)
      api("/api/cursor/modeles").then(m => {
        if (!document.body.contains(selC)) return;
        const choisi = selC.value;
        selC.innerHTML = Object.entries(m.modeles || {}).map(([k, l]) => `<option value="${esc(k)}" ${k === choisi ? "selected" : ""}>${esc(l)}</option>`).join("");
        const n = Object.keys(m.modeles || {}).length - 1;
        $("#qf-modele-cursor-info").textContent = n > 0 ? `${n} modèles de ton compte Cursor.` : `Liste du compte indisponible${m.erreur ? " : " + m.erreur : ""} : le modèle par défaut du compte s'applique.`;
      }).catch(e => { const i = $("#qf-modele-cursor-info"); if (i) i.textContent = e.message; });
    }
    f.onsubmit = async e => {
      e.preventDefault();
      try {
        await api("/api/cursor/envoi", {method: "POST", body: {agent: f.agent.value, envoi: f.envoi.value, ...(f.modele ? {modele: f.modele.value} : {}),
          ...(f.modele_cursor ? {modele_cursor: f.modele_cursor.value} : {}), ...(f.ia_cursor.disabled ? {} : {ia_cursor: f.ia_cursor.checked})}});
        await api("/api/agents-ia/installer", {method: "POST", body: {agent: f.agent.value === "claude_code" ? "claude_code" : "cursor"}}).catch(() => null);
        S.accueil = await chargerAccueil().catch(() => S.accueil); entete();
        afficher();
      } catch (err) {  // une partie a pu être enregistrée (l'agent) : la carte est relue, puis l'erreur est dite
        S.accueil = await chargerAccueil().catch(() => S.accueil); entete();
        await afficher(); const r2 = $("#qf-ia-res"); if (r2) r2.textContent = err.message;
      }
    };
    $("#qf-ia-verifier").onclick = async ev => {
      ev.target.disabled = true; dire("Vérification auprès de l'agent…");
      try {
        const v = await api("/api/cursor/cli/verifier", {method: "POST", body: {}});
        dire(`Serveur MCP de l'atelier : ${v.serveur}${v.detail ? " — " + v.detail : ""}${v.a_faire ? " · À faire : " + v.a_faire : ""}`);
      } catch (err) { dire(err.message); }
      ev.target.disabled = false;
    };
    $("#qf-ia-installer").onclick = async ev => {
      const a = ev.target.dataset.agent === "claude_code" ? "claude_code" : "cursor";
      ev.target.disabled = true;
      try {
        await api("/api/agents-ia/installer", {method: "POST", body: {agent: a}});
        await api("/api/agents-ia/installer", {method: "POST", body: {agent: a, regles: true}});
        afficher();
      } catch (err) { ev.target.disabled = false; dire(err.message); }
    };
    const au = $("#qf-ia-autoriser");
    if (au) au.onclick = async () => {
      if (!confirm("Autoriser les outils de l'atelier pour Cursor et bloquer ses écritures directes de fichiers ? (.cursor/cli.json du projet)")) return;
      try { await api("/api/cursor/cli/autoriser", {method: "POST", body: {}}); dire("Outils de l'atelier autorisés ; écritures directes de Cursor bloquées."); }
      catch (err) { dire(err.message); }
    };
  }

  function brancherParametres() {
    document.querySelectorAll("[data-volet-ouvrir]").forEach(c => c.onclick = () => {  // une carte ouvre son volet, la même le referme
      const id = c.dataset.voletOuvrir, ouvrir = S.paramVolet !== id;
      S.paramVolet = ouvrir ? id : "";
      document.querySelectorAll("[data-volet]").forEach(v => { v.hidden = !ouvrir || v.dataset.volet !== id; });
      document.querySelectorAll("[data-volet-ouvrir]").forEach(x => {
        const actif = ouvrir && x === c;
        x.classList.toggle("qf-actif", actif); x.setAttribute("aria-expanded", actif);
        x.querySelector(".qf-param-action").textContent = actif ? "Fermer" : "Paramétrer →";
      });
      if (ouvrir) document.querySelector(`[data-volet="${id}"]`)?.scrollIntoView({behavior: "smooth", block: "start"});
    });
    brancherIa();
    brancherNouvelleApp();
    brancherSourceXray();
    const np = $("#qf-form-nouveau-projet");
    if (np) np.onsubmit = async e => {
      e.preventDefault();
      const v = Object.fromEntries([...new FormData(np)].map(([k, x]) => [k, String(x).trim()]));
      const z = $("#qf-np-erreur"); z.hidden = true;
      try {
        const r = await api("/api/projets", {method: "POST", body: {nom: v.nom, dossier: v.dossier, xray_projet: v.xray_projet, jira_projet: v.jira_projet, jira_url: v.jira_url}});
        const cree = {id: r.enregistre || ((r.projets || []).find(x => x.nom === v.nom) || {}).id};
        if (v.ouvrir && cree.id) await api("/api/projets/activer", {method: "POST", body: {id: cree.id}});
        S.accueil = null; S.paramVolet = ""; await charger();
        location.hash = v.ouvrir ? "#parametres/nouvelle" : "#parametres"; afficher();
      } catch (err) { z.textContent = err.message; z.hidden = false; }
    };
    const fa = $("#qf-form-app");
    const plus = $("#qf-ajout-depot");
    if (plus) plus.onclick = () => $("#qf-depots").insertAdjacentHTML("beforeend", ligneDepot({}, document.querySelectorAll("[data-depot]").length));
    const zd = $("#qf-depots");
    if (zd) {
      zd.onchange = e => {  // XCUITest coché : le réglage Xcode de CE dépôt apparaît
        if (e.target.name !== "tech") return;
        const z = e.target.closest("[data-depot]");
        z.querySelector(".qf-xcode").hidden = !z.querySelector("[name=tech][value=xcuitest]").checked;
      };
      zd.onclick = e => {
        const b = e.target.closest("[data-retirer-depot]");
        if (b && confirm("Retirer ce dépôt de l'application ? Le clone local et le GitLab ne sont pas touchés. (Enregistrer pour confirmer)")) b.closest("[data-depot]").remove();
      };
    }
    if (fa) fa.onsubmit = async e => {
      e.preventDefault(); erreur("");
      const v = Object.fromEntries(new FormData(fa));
      const lignes = [...fa.querySelectorAll("[data-depot]")].map(z => ({z, d: {technologies: [...z.querySelectorAll("[name=tech]:checked")].map(x => x.value),
        ...Object.fromEntries(["dossier", "branche", "gitlab_url", "gitlab_projet"].map(k => [k, z.querySelector(`[name=${k}]`).value.trim()]))}}))
        .filter(x => x.d.dossier || x.d.gitlab_url);
      for (const t of TECHS_DEPOT.map(([k]) => k)) {
        const n = lignes.filter(x => x.d.technologies.includes(t)).length;
        if (n > 1) return erreur(`${TECHS_DEPOT.find(([k]) => k === t)[1]} est cochée sur ${n} dépôts : une technologie n'a qu'un dépôt.`);
      }
      const ios = lignes.find(x => x.d.technologies.includes("xcuitest"));
      const corps = {slug: fa.dataset.slug, nom: v.nom, projet_xray: v.projet_xray, jira_projets: v.jira_projets, depots: lignes.map(x => x.d), depot: {},
        automatisation: {...Object.fromEntries(XCODE.map(([k]) => [k, ios ? ios.z.querySelector(`[name=${k}]`).value.trim() : ""])),
          technologie_defaut: v.technologie_defaut || "", cartographie_runs: $("#qf-cartographie-runs").checked ? "oui" : "non"}};
      if (v.web_url) corps.web = {url: v.web_url.trim()};
      if (v.android_package) corps.android = {app_package: v.android_package.trim(), ...(v.android_activity ? {app_activity: v.android_activity.trim()} : {})};
      if (v.ios_bundle) corps.ios = {bundle_id: v.ios_bundle.trim()};
      try { await api("/api/apps/maj", {method: "POST", body: corps}); $("#qf-app-ok").textContent = "Enregistré."; charger(); }
      catch (err) { erreur(err.message); }
    };
    const fp = $("#qf-form-projet");
    if (fp) {
      fp.onsubmit = async e => {
        e.preventDefault(); erreur("");
        const v = Object.fromEntries(new FormData(fp));
        try { await api("/api/connexions/general", {method: "POST", body: {jira_url: v.jira_url, jira_email: v.jira_email, xray_url: v.xray_url}}); afficher(); }
        catch (err) { erreur(err.message); }
      };
      fp.querySelectorAll("[data-enregistrer-secret]").forEach(b => b.onclick = async () => {
        const ch = fp.querySelector(`[data-secret="${CSS.escape(b.dataset.enregistrerSecret)}"]`);
        if (!ch.value) return;
        try { await api("/api/connexions/secret", {method: "POST", body: {nom: b.dataset.enregistrerSecret, valeur: ch.value, memoriser: true}}); ch.value = ""; afficher(); }
        catch (err) { erreur(err.message); }
      });
    }
  }

  let rendu = 0;
  /* ------------------------------------------------------------------ Chatbot : tests du chatbot de l'application
     (module isolé : ni Xray ni Jira). Le QA choisit des inputs, l'atelier prépare les cas, Appium les déroule sur le
     téléphone, Python et Promptfoo qualifient. Quatre onglets : Référentiel, Campagne, Exécution, Résultats. */
  const CB_ONGLETS = [["referentiel", "Référentiel"], ["campagne", "Campagne"], ["execution", "Exécution"], ["resultats", "Résultats"]];
  const CB_STATUT = {PASS: "qf-ok", FAIL: "qf-ko", BLOCKED: "qf-attente", NEEDS_REVIEW: "qf-cours"};
  const cbPastille = s => `<span class="qf-statut ${CB_STATUT[s] || ""}">${esc(s)}</span>`;

  async function ecranChatbot(arg) {
    const [onglet = "referentiel", cid = ""] = (arg || "").split("/");
    const e = await api("/api/chatbot/etat");
    if (CB_VUE.importVu) { e.importees = {...e.importees, ajoutees: (e.importees.ajoutees || 0) + CB_VUE.importVu.ajoutees, ignorees: (e.importees.ignorees || 0) + CB_VUE.importVu.ignorees}; CB_VUE.importVu = null; }
    if (onglet === "referentiel" && cid) { CB_VUE.ouverts.add(cid); CB_VUE.aller = cid; }
    S.chatbot = {...e, onglet, cid: onglet === "referentiel" ? "" : cid || (e.campagnes[0] || {}).id || ""};
    if (onglet === "referentiel") S.chatbot.cid = (e.campagnes[0] || {}).id || "";
    const pf = e.promptfoo;
    const bandeau = (e.manques.length ? `<p class="qf-erreur">Chatbot pas encore réglé pour cette application : ${esc(e.manques.join(", "))}. Fichier <span class="qf-mono">chatbot/config.yaml</span> du projet.</p>` : "")
      + `<p class="qf-carte qf-ligne-form" style="padding:6px 10px;margin:6px 0;flex-wrap:wrap;gap:10px"><label>Juge des critères en langage naturel
          <select class="qf-champ" id="qf-cb-juge" style="max-width:300px">
            <option value="" ${e.juge === "" ? "selected" : ""}>Automatique</option>
            <option value="promptfoo" ${e.juge === "promptfoo" ? "selected" : ""}>Promptfoo Community (modèle et clé à régler)</option>
            <option value="agent" ${e.juge === "agent" ? "selected" : ""}>Agent de l'atelier (Claude Code ou Cursor)</option></select></label>
        <span class="qf-vide">Juge actif : <b>${e.juge_effectif === "promptfoo" ? `Promptfoo ${esc(pf.version)} · ${esc(pf.fournisseur)}` : e.juge_effectif === "agent" ? "l'agent de l'atelier" : "aucun — ces critères resteront « à qualifier »"}</b>.
          Promptfoo ${pf.installe ? `${esc(pf.version)} installé` : "non installé"}${pf.installe && !pf.pret_juge ? (pf.fournisseur ? `, clé ${esc(pf.variable_cle)} absente` : ", sans modèle juge (promptfoo.fournisseur dans chatbot/config.yaml)") : ""}.
          Agent : ${e.agent_pret ? "prêt" : "non branché"}. Les contrôles déterministes (widget, « contient », « regex ») ne dépendent d'aucun des deux.</span></p>`;
    const corps = onglet === "campagne" ? cbCampagne(e) : onglet === "execution" ? await cbExecution() : onglet === "resultats" ? await cbResultats() : cbReferentiel(e);
    return `<h1 class="qf-titre">Chatbot</h1>
      <p class="qf-sous">Tu choisis des inputs, l'atelier prépare les tests, Appium les exécute sur le téléphone, Promptfoo et Python qualifient les résultats.</p>
      ${bandeau}
      <nav class="qf-vues-mbt" aria-label="Étapes">${CB_ONGLETS.map(([k, l]) => `<a role="tab" class="qf-cb-onglet" href="#chatbot/${k}${S.chatbot.cid && k !== "referentiel" && k !== "campagne" ? "/" + encodeURIComponent(S.chatbot.cid) : ""}" aria-selected="${k === onglet}">${l}</a>`).join("")}</nav>
      <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p>${corps}`;
  }

  // ---- Référentiel : validation, modification et suppression sur la ligne ; sélection par intention ou par filtre
  const CB_VUE = {ouverts: new Set(), texte: "", statut: "", importVu: null, aller: ""};

  // Widgets : toujours choisis dans une liste. Une formulation hérite du widget de son intention, sauf choix propre.
  const cbNomWidget = w => (S.chatbot.widgets || {})[w] ? `${S.chatbot.widgets[w]} · ${w}` : w;
  const cbWidgetIntention = intent => (S.chatbot.widgets_intentions || {})[intent] || "";
  function cbSelectWidget(valeur, intent, style = "") {
    // intent === null : le widget d'une INTENTION (vide = aucun par défaut) ; sinon celui d'une formulation de cette intention
    valeur = valeur || "";
    const liste = [...new Set([...(S.chatbot.widgets_connus || []), valeur].filter(w => w && w !== "aucun"))];
    const herite = intent === null ? "" : cbWidgetIntention(intent);
    const tete = intent === null ? `<option value="">Aucun widget par défaut</option>`
      : herite ? `<option value="">Celui de l'intention : ${esc(cbNomWidget(herite))}</option><option value="aucun" ${valeur === "aucun" ? "selected" : ""}>Aucun widget pour cette formulation</option>`
        : `<option value="">Aucun widget</option>`;
    return `<select class="qf-champ" name="expected_widget" aria-label="Widget attendu" ${style ? `style="${style}"` : ""}>${tete}${liste.map(w => `<option value="${esc(w)}" ${w === valeur ? "selected" : ""}>${esc(cbNomWidget(w))}</option>`).join("")}</select>`;
  }
  const cbCelluleWidget = i => i.expected_widget === "aucun" ? `<span class="qf-vide" title="Cette formulation n'attend pas de widget, quoi que dise l'intention">aucun (choisi)</span>`
    : i.expected_widget ? `<span class="qf-mono">${esc(i.expected_widget)}</span>`
      : cbWidgetIntention(i.intent) ? `<span class="qf-mono qf-cb-herite" title="Hérité de l'intention : modifie la formulation pour lui donner le sien">${esc(cbWidgetIntention(i.intent))} <small>· intention</small></span>` : "—";

  function cbLigne(i) {
    const ok = i.status === "validé";
    const proposee = !ok && i.source === "IA";  // proposée par l'agent, pas encore décidée : mise en avant jusqu'à sa validation
    return `<tr data-id="${i.id}" data-statut="${esc(i.status)}"${proposee ? ' class="qf-cb-proposee"' : ""}>
      <td><input type="checkbox" name="input" value="${i.id}" data-intent="${esc(i.intent)}" aria-label="Sélectionner"></td>
      <td>${proposee ? '<span class="qf-cb-etiquette">proposée</span> ' : ""}${esc(i.user_input)}${i.source === "IA" || i.axe ? ` <small class="qf-vide">${esc([i.source === "IA" ? "IA" : "", i.axe].filter(Boolean).join(" · "))}</small>` : ""}</td>
      <td>${cbCelluleWidget(i)}</td><td>${esc(i.expected_result || "—")}</td>
      <td class="qf-cb-actions"><button type="button" class="qf-bouton qf-petit ${ok ? "qf-secondaire" : ""}" data-cb-l="statut" title="${ok ? "Validée : cliquer pour la remettre « à valider »" : "Valider cette formulation"}">${ok ? "✓ Validée" : "Valider"}</button>
        <button type="button" class="qf-bouton qf-secondaire qf-petit" data-cb-l="modifier" title="Modifier la formulation et son attendu" aria-label="Modifier">✎</button>
        <button type="button" class="qf-bouton qf-secondaire qf-petit qf-danger" data-cb-l="supprimer" title="Supprimer cette formulation" aria-label="Supprimer">✕</button></td></tr>`;
  }

  function cbLigneEdition(i) {
    return `<tr data-id="${i.id}" data-statut="${esc(i.status)}" class="qf-cb-edition"><td></td>
      <td><input class="qf-champ" name="user_input" value="${esc(i.user_input)}" aria-label="Formulation" required></td>
      <td>${cbSelectWidget(i.expected_widget, i.intent)}</td>
      <td><textarea class="qf-champ" name="expected_result" rows="2" placeholder="contient: … / regex: … / phrase à juger (une par ligne)" aria-label="Résultat attendu">${esc(i.expected_result || "")}</textarea></td>
      <td class="qf-cb-actions"><button type="button" class="qf-bouton qf-petit" data-cb-l="enregistrer">Enregistrer</button>
        <button type="button" class="qf-bouton qf-secondaire qf-petit" data-cb-l="annuler">Annuler</button></td></tr>`;
  }

  const cbCompteIntent = l => { const n = l.filter(i => i.status !== "validé").length; return `${l.length} formulation(s)${n ? ` · ${n} à valider` : " · toutes validées"}`; };

  function cbReferentiel(e) {
    const parIntent = {};
    e.inputs.forEach(i => (parIntent[i.intent] = parIntent[i.intent] || []).push(i));
    const widgets = Object.entries(e.widgets || {});
    const manque = Object.fromEntries((e.couverture || []).map(c => [c.intent, c.manquants]));
    const avalider = e.inputs.filter(i => i.status !== "validé").length;
    const attente = new Set((e.importees || {}).intentions_en_cours || []);  // intentions pour lesquelles l'agent prépare des formulations
    attente.forEach(i => CB_VUE.ouverts.add(i));
    return `${(e.importees || {}).ajoutees || (e.importees || {}).ignorees ? `<p class="qf-carte qf-ok">Propositions de l'agent : ${e.importees.ajoutees} formulation(s) nouvelle(s)${e.importees.ignorees ? `, ${e.importees.ignorees} doublon(s) écarté(s)` : ""}.${e.importees.ajoutees ? " Elles sont marquées « proposée » dans leur intention jusqu'à ta décision : valide celles que tu gardes, supprime les autres." : ""}</p>` : ""}${((e.importees || {}).erreurs || []).map(x => `<p class="qf-carte qf-vide">Proposition illisible : ${esc(x)}</p>`).join("")}${((e.importees || {}).en_cours || []).length ? `<p class="qf-carte qf-vide" id="qf-cb-attente" data-demandes="${esc(e.importees.en_cours.join(","))}"><span class="qf-cb-roue" aria-hidden="true"></span> L'agent prépare des formulations pour ${attente.size} intention(s) : elles s'afficheront toutes seules dans leur intention. Suivi : ${e.importees.en_cours.map(x => `<a class="qf-lien" href="#agent/${encodeURIComponent(x)}">${esc(x)}</a>`).join(", ")}</p>` : ""}${((e.importees || {}).sans_suite || []).length ? `<p class="qf-carte qf-erreur">L'agent a répondu sans proposition lisible (${e.importees.sans_suite.map(esc).join(", ")}) : relance « Proposer des formulations ».</p>` : ""}
      <datalist id="qf-cb-intents">${e.intentions.map(i => `<option value="${esc(i.intent)}">`).join("")}</datalist>
      <datalist id="qf-cb-widgets">${widgets.map(([k, l]) => `<option value="${esc(k)}">${esc(l)}</option>`).join("")}</datalist>
      <div id="qf-cb-ref">
      <div class="qf-cb-puces">${e.intentions.map(i => `<button type="button" class="qf-cb-puce" data-cb-aller="${esc(i.intent)}" title="Aller à cette intention"><b>${i.inputs}</b> ${esc(i.intent)}${i.a_valider ? ` <small>· ${i.a_valider} à valider</small>` : ""}</button>`).join("")}
        <button type="button" class="qf-cb-puce qf-cb-puce-plus" data-cb-nouvelle>+ Nouvelle intention</button></div>
      <form class="qf-carte qf-ligne-form" id="qf-cb-ajout" style="margin:10px 0" hidden>
        <b style="flex-basis:100%">Nouvelle intention</b>
        <input class="qf-champ" name="intent" placeholder="Nom de l'intention (ex. Virement)" list="qf-cb-intents" required style="max-width:200px">
        <input class="qf-champ" name="user_input" placeholder="Première formulation : ce que l'utilisateur écrit" required style="flex:2;min-width:240px">
        <label class="qf-vide" style="display:flex;align-items:center;gap:6px;flex:0 0 auto">Widget de l'intention ${cbSelectWidget("", null, "max-width:230px")}</label>
        <input class="qf-champ" name="expected_result" placeholder="Résultat attendu (facultatif)" style="flex:1;min-width:200px">
        <button class="qf-bouton">Créer</button><button type="button" class="qf-bouton qf-secondaire" data-cb-nouvelle>Annuler</button></form>
      <div class="qf-carte qf-ligne-form qf-cb-barre">
        <input class="qf-champ" id="qf-cb-cherche" type="search" placeholder="Chercher une formulation ou une intention" value="${esc(CB_VUE.texte)}" style="max-width:300px">
        <select class="qf-champ" id="qf-cb-statut" style="max-width:150px;flex:0 0 auto" aria-label="Filtrer par statut"><option value="">Toutes</option><option value="à valider" ${CB_VUE.statut === "à valider" ? "selected" : ""}>À valider (${avalider})</option><option value="validé" ${CB_VUE.statut === "validé" ? "selected" : ""}>Validées</option></select>
        <label class="qf-case"><input type="checkbox" id="qf-cb-tout"> Tout cocher (affichées)</label>
        <button type="button" class="qf-bouton qf-secondaire qf-petit" data-cb-plier="1">Tout déplier</button><button type="button" class="qf-bouton qf-secondaire qf-petit" data-cb-plier="0">Tout replier</button>
        <span class="qf-cb-selection" id="qf-cb-selection" hidden><b id="qf-cb-n">0</b> cochée(s) :
          <button type="button" class="qf-bouton qf-petit" data-cb-inputs="valider">Valider</button>
          <button type="button" class="qf-bouton qf-secondaire qf-petit" data-cb-variantes ${e.promptfoo.pret_juge ? "" : "disabled title=\"Promptfoo et un modèle sont nécessaires\""}>Variantes (Promptfoo)</button>
          <button type="button" class="qf-bouton qf-secondaire qf-petit qf-danger" data-cb-inputs="supprimer">Supprimer</button></span>
        <span style="margin-left:auto;display:flex;gap:8px;flex-wrap:wrap"><button type="button" class="qf-bouton qf-secondaire qf-petit" data-cb-proposer title="L'agent de l'atelier propose de nouvelles formulations, sans doublon, pour les intentions des lignes cochées">Proposer pour les intentions cochées</button>
          <a class="qf-bouton qf-petit" href="#chatbot/campagne">Préparer une campagne →</a></span></div>
      ${Object.entries(parIntent).map(([intent, l]) => `<details class="qf-carte qf-suite qf-cb-intent${attente.has(intent) ? " qf-cb-en-attente" : ""}" data-intent="${esc(intent)}" ${CB_VUE.ouverts.has(intent) ? "open" : ""}>
        <summary><input type="checkbox" data-cb-tout-intent aria-label="Cocher toute l'intention" title="Cocher toute l'intention"> <b>${esc(intent)}</b>
          <small class="qf-vide" data-cb-compte>${cbCompteIntent(l)}</small>${cbWidgetIntention(intent) ? `<small class="qf-cb-widget-intent" title="Widget attendu par défaut pour toutes les formulations de l'intention">widget : ${esc(cbWidgetIntention(intent))}</small>` : ""}<small class="qf-vide">${(manque[intent] || []).length ? `axes sans formulation : ${esc(manque[intent].join(", "))}` : "tous les axes couverts"}</small>
          <span class="qf-cb-entete"><button type="button" class="qf-bouton qf-petit" data-cb-i="valider" ${l.some(i => i.status !== "validé") ? "" : "hidden"}>Tout valider</button>
            <button type="button" class="qf-bouton qf-secondaire qf-petit" data-cb-i="proposer" ${attente.has(intent) ? "disabled" : ""} title="L'agent de l'atelier propose de nouvelles formulations pour cette intention, sans doublon ; elles entrent « à valider »">${attente.has(intent) ? "L'agent rédige…" : "Proposer des formulations"}</button>
            <button type="button" class="qf-bouton qf-secondaire qf-petit" data-cb-i="modifier" title="Renommer l'intention, ou donner un attendu à toutes ses formulations">✎ Intention</button>
            <button type="button" class="qf-bouton qf-secondaire qf-petit qf-danger" data-cb-i="supprimer" title="Supprimer l'intention et toutes ses formulations" aria-label="Supprimer l'intention">✕</button></span></summary>
        <form class="qf-ligne-form qf-cb-form-intent" hidden>
          <label>Nom <input class="qf-champ" name="nom" value="${esc(intent)}" required></label>
          <label>Widget de l'intention <small>appliqué à toutes ses formulations, sauf celles qui ont le leur</small>${cbSelectWidget(cbWidgetIntention(intent), null)}</label>
          <label style="flex:2">Résultat attendu pour l'intention <input class="qf-champ" name="expected_result" placeholder="laisser vide pour ne rien changer"></label>
          <label class="qf-case"><input type="checkbox" name="remplacer"> l'imposer aussi aux formulations qui ont déjà leur propre attendu</label>
          <button class="qf-bouton qf-petit">Enregistrer</button><button type="button" class="qf-bouton qf-secondaire qf-petit" data-cb-i="modifier">Annuler</button></form>
        <table class="qf-table qf-cb-table"><thead><tr><th style="width:28px"></th><th>Formulation</th><th style="width:17%">Widget attendu</th><th style="width:26%">Résultat attendu</th><th style="width:190px"></th></tr></thead>
          <tbody>${l.map(cbLigne).join("")}${attente.has(intent) ? `<tr class="qf-cb-chargement"><td></td><td colspan="4"><span class="qf-cb-roue" aria-hidden="true"></span> L'agent rédige de nouvelles formulations pour cette intention…</td></tr>` : ""}</tbody></table>
        <form class="qf-ligne-form qf-cb-ajout-ligne">
          <input class="qf-champ" name="user_input" placeholder="Ajouter une formulation à « ${esc(intent)} »" required style="flex:2;min-width:240px">
          ${cbSelectWidget("", intent, "max-width:230px")}
          <input class="qf-champ" name="expected_result" placeholder="Résultat attendu" style="flex:1;min-width:180px">
          <button class="qf-bouton qf-secondaire qf-petit">Ajouter</button></form></details>`).join("")
        || vide("Référentiel vide : crée une première intention avec « + Nouvelle intention ».")}
      <p class="qf-vide" id="qf-cb-rien" hidden>Aucune formulation ne correspond à ce filtre.</p></div>
      <p class="qf-vide">Une formulation proposée par l'IA reste « à valider » tant que tu ne l'as pas validée : elle n'entre dans une campagne que sur ta demande.</p>`;
  }

  async function cbProposer(intents, bouton) {
    bouton.disabled = true; erreur("");
    try {
      const r = await api("/api/chatbot/propositions", {method: "POST", body: {intents}});
      if (r.restantes.length) alert(`${r.restantes.length} intention(s) non demandée(s) cette fois (trop à la fois) : relance pour elles ensuite.`);
      document.querySelectorAll("details.qf-cb-intent").forEach(d => d.open ? CB_VUE.ouverts.add(d.dataset.intent) : CB_VUE.ouverts.delete(d.dataset.intent));
      const y = window.scrollY, p = $("#qf-principal"), yp = p ? p.scrollTop : 0;
      await afficher(); window.scrollTo(0, y); const q = $("#qf-principal"); if (q) q.scrollTop = yp;
      return;
    } catch (err) { erreur(err.message); }
    bouton.disabled = false;
  }

  function brancherReferentiel() {
    const zone = $("#qf-cb-ref");
    if (!zone) return;
    const E = S.chatbot;
    const parId = id => E.inputs.find(i => i.id === +id);
    const visibles = () => [...zone.querySelectorAll("tbody tr[data-id]")].filter(t => !t.hidden);
    const envoyer = (url, body) => api(url, {method: "POST", body});
    const garder = async f => {  // une action qui redessine l'onglet : la page ne remonte pas en haut
      const y = window.scrollY, p = $("#qf-principal"), yp = p ? p.scrollTop : 0;
      zone.querySelectorAll("details.qf-cb-intent").forEach(d => d.open ? CB_VUE.ouverts.add(d.dataset.intent) : CB_VUE.ouverts.delete(d.dataset.intent));
      erreur("");
      try { await f(); await afficher(); window.scrollTo(0, y); const q = $("#qf-principal"); if (q) q.scrollTop = yp; }
      catch (err) { erreur(err.message); }
    };
    const compter = () => {
      const n = zone.querySelectorAll("[name=input]:checked").length;
      $("#qf-cb-n").textContent = n;
      $("#qf-cb-selection").hidden = !n;
      zone.querySelectorAll("details.qf-cb-intent").forEach(d => {
        const l = E.inputs.filter(i => i.intent === d.dataset.intent), cases = [...d.querySelectorAll("[name=input]")].filter(c => !c.closest("tr").hidden);
        d.querySelector("[data-cb-compte]").textContent = cbCompteIntent(l);
        d.querySelector("[data-cb-i=valider]").hidden = !l.some(i => i.status !== "validé");
        const t = d.querySelector("[data-cb-tout-intent]"), k = cases.filter(c => c.checked).length;
        t.checked = !!k && k === cases.length; t.indeterminate = !!k && k < cases.length;
      });
    };
    const att = $("#qf-cb-attente");
    if (att) {  // l'agent travaille : l'onglet se met à jour tout seul dès que ses propositions sont là
      let occupe = false;
      S.minuteur = setInterval(async () => {
        if (occupe || !$("#qf-cb-attente") || zone.querySelector("tr.qf-cb-edition")) return;  // pas pendant une modification en cours
        occupe = true;
        try {
          const n = await api("/api/chatbot/etat"), im = n.importees || {};
          if ((im.en_cours || []).join(",") !== att.dataset.demandes || im.ajoutees || im.ignorees) {
            CB_VUE.importVu = {ajoutees: im.ajoutees || 0, ignorees: im.ignorees || 0};
            return garder(async () => {});
          }
        } catch (err) { /* atelier momentanément injoignable : nouvel essai au tour suivant */ }
        occupe = false;
      }, 4000);
    }
    if (CB_VUE.aller) {  // arrivée depuis une demande de l'Activité IA : on montre l'intention concernée
      const d = [...zone.querySelectorAll("details.qf-cb-intent")].find(x => x.dataset.intent === CB_VUE.aller);
      CB_VUE.aller = "";
      if (d) setTimeout(() => d.scrollIntoView({behavior: "smooth", block: "start"}), 50);
    }
    const filtrer = () => {
      const t = CB_VUE.texte.trim().toLowerCase(), s = CB_VUE.statut;
      let total = 0;
      zone.querySelectorAll("details.qf-cb-intent").forEach(d => {
        const nomOk = d.dataset.intent.toLowerCase().includes(t);
        let n = 0;
        d.querySelectorAll("tbody tr[data-id]").forEach(tr => {
          const i = parId(tr.dataset.id) || {};
          const ok = (!s || i.status === s) && (!t || nomOk || `${i.user_input} ${i.expected_widget} ${i.expected_result}`.toLowerCase().includes(t));
          tr.hidden = !ok; n += ok;
          if (!ok) { const c = tr.querySelector("[name=input]"); if (c) c.checked = false; }
        });
        d.hidden = !n && !!(t || s); total += n;
        if ((t || s) && n) d.open = true;
      });
      $("#qf-cb-rien").hidden = !!total || !E.inputs.length;
      compter();
    };
    const remplacer = (tr, i) => {  // la ligne est redessinée sur place : ni rechargement, ni perte de la position
      const k = E.inputs.findIndex(x => x.id === i.id);
      if (k >= 0) E.inputs[k] = i;
      const coche = (tr.querySelector("[name=input]") || {}).checked;
      tr.outerHTML = cbLigne(i);
      const n = zone.querySelector(`tr[data-id="${i.id}"] [name=input]`);
      if (n && coche) n.checked = true;
      filtrer();
    };

    zone.addEventListener("change", ev => {
      const c = ev.target;
      if (c.id === "qf-cb-statut") { CB_VUE.statut = c.value; return filtrer(); }
      if (c.id === "qf-cb-tout") { visibles().forEach(tr => { const x = tr.querySelector("[name=input]"); if (x) x.checked = c.checked; }); return compter(); }
      if (c.matches("[data-cb-tout-intent]")) { c.closest("details").querySelectorAll("tbody tr[data-id]").forEach(tr => { const x = tr.querySelector("[name=input]"); if (x && !tr.hidden) x.checked = c.checked; }); return compter(); }
      if (c.name === "input") compter();
    });
    $("#qf-cb-cherche").oninput = ev => { CB_VUE.texte = ev.target.value; filtrer(); };
    zone.addEventListener("toggle", ev => { const d = ev.target; if (d.matches && d.matches("details.qf-cb-intent")) d.open ? CB_VUE.ouverts.add(d.dataset.intent) : CB_VUE.ouverts.delete(d.dataset.intent); }, true);

    zone.addEventListener("click", async ev => {
      const b = ev.target.closest("button");
      if (!b) return;
      if (b.dataset.cbAller) {
        const d = [...zone.querySelectorAll("details.qf-cb-intent")].find(x => x.dataset.intent === b.dataset.cbAller);
        if (d) { d.hidden = false; d.open = true; d.scrollIntoView({behavior: "smooth", block: "start"}); }
        return;
      }
      if (b.dataset.cbNouvelle !== undefined) { const f = $("#qf-cb-ajout"); f.hidden = !f.hidden; if (!f.hidden) f.elements.intent.focus(); return; }
      if (b.dataset.cbPlier) return zone.querySelectorAll("details.qf-cb-intent").forEach(d => { d.open = b.dataset.cbPlier === "1"; });
      const d = b.closest("details.qf-cb-intent");
      if (b.dataset.cbI) {
        ev.preventDefault();  // un bouton de l'en-tête ne replie pas l'intention
        if (b.dataset.cbI === "modifier") { const f = d.querySelector(".qf-cb-form-intent"); f.hidden = !f.hidden; d.open = true; if (!f.hidden) f.elements.nom.focus(); return; }
        const toutes = E.inputs.filter(i => i.intent === d.dataset.intent);
        if (b.dataset.cbI === "proposer") return cbProposer([d.dataset.intent], b);
        if (b.dataset.cbI === "supprimer") {
          if (!confirm(`Supprimer l'intention « ${d.dataset.intent} » et ses ${toutes.length} formulation(s) du référentiel ?` + String.fromCharCode(10) + "Les campagnes déjà exécutées et le test Xray de l'intention ne sont pas touchés.")) return;
          return garder(() => envoyer("/api/chatbot/inputs/supprimer", {ids: toutes.map(i => i.id)}));
        }
        return garder(() => envoyer("/api/chatbot/inputs/valider", {ids: toutes.filter(i => i.status !== "validé").map(i => i.id)}));
      }
      const tr = b.closest("tr[data-id]"), i = tr && parId(tr.dataset.id);
      if (!b.dataset.cbL || !i) return;
      erreur("");
      try {
        if (b.dataset.cbL === "statut") remplacer(tr, await envoyer("/api/chatbot/inputs", {id: i.id, status: i.status === "validé" ? "à valider" : "validé"}));
        else if (b.dataset.cbL === "modifier") { tr.outerHTML = cbLigneEdition(i); zone.querySelector(`tr[data-id="${i.id}"] [name=user_input]`).focus(); }
        else if (b.dataset.cbL === "annuler") remplacer(tr, i);
        else if (b.dataset.cbL === "enregistrer") {
          const v = n => tr.querySelector(`[name=${n}]`).value;
          if (!v("user_input").trim()) return erreur("La formulation ne peut pas être vide.");
          remplacer(tr, await envoyer("/api/chatbot/inputs", {id: i.id, user_input: v("user_input"), expected_widget: v("expected_widget"), expected_result: v("expected_result")}));
        } else if (b.dataset.cbL === "supprimer") {
          if (!confirm(`Supprimer « ${i.user_input} » du référentiel ?`)) return;
          await envoyer("/api/chatbot/inputs/supprimer", {ids: [i.id]});
          E.inputs = E.inputs.filter(x => x.id !== i.id);
          tr.remove();
          if (!E.inputs.some(x => x.intent === i.intent)) return garder(async () => {});
          filtrer();
        }
      } catch (err) { erreur(err.message); }
    });
    zone.addEventListener("keydown", ev => {  // dans une ligne en modification : Entrée enregistre, Échap annule
      const tr = ev.target.closest && ev.target.closest("tr.qf-cb-edition");
      if (!tr) return;
      if (ev.key === "Escape") tr.querySelector("[data-cb-l=annuler]").click();
      if (ev.key === "Enter" && ev.target.tagName !== "TEXTAREA") { ev.preventDefault(); tr.querySelector("[data-cb-l=enregistrer]").click(); }
    });
    zone.addEventListener("submit", ev => {
      const f = ev.target;
      ev.preventDefault();
      const v = Object.fromEntries(new FormData(f));
      if (f.id === "qf-cb-ajout") return garder(async () => {
        const r = await envoyer("/api/chatbot/inputs", {...v, expected_widget: ""});
        if (v.expected_widget) await envoyer("/api/chatbot/intentions", {intent: r.intent, expected_widget: v.expected_widget});
        CB_VUE.ouverts.add(r.intent);
      });
      const d = f.closest("details.qf-cb-intent");
      if (f.matches(".qf-cb-ajout-ligne")) return garder(() => envoyer("/api/chatbot/inputs", {...v, intent: d.dataset.intent}));
      if (f.matches(".qf-cb-form-intent")) return garder(async () => {
        const r = await envoyer("/api/chatbot/intentions", {intent: d.dataset.intent, nom: v.nom, expected_widget: v.expected_widget, expected_result: v.expected_result, remplacer: !!v.remplacer});
        CB_VUE.ouverts.delete(d.dataset.intent); CB_VUE.ouverts.add(r.intent);
      });
    });
    filtrer();
  }

  function cbCampagne(e) {
    return `<form class="qf-carte qf-form" id="qf-cb-campagne" style="max-width:none">
        <h3>Quoi tester</h3>
        <label class="qf-mode-radio"><input type="radio" name="portee" value="intents" checked> Des intentions</label>
        <div class="qf-boutons" id="qf-cb-choix-intents">${e.intentions.map(i => `<label class="qf-case"><input type="checkbox" name="intent" value="${esc(i.intent)}" ${i.valides ? "checked" : ""}> ${esc(i.intent)} <small class="qf-vide">${i.valides} validée(s)${i.a_valider ? `, ${i.a_valider} à valider` : ""}</small></label>`).join("") || vide("Aucune intention : remplis d'abord le référentiel.")}</div>
        <label class="qf-mode-radio"><input type="radio" name="portee" value="tous"> Tous les inputs du référentiel</label>
        <label class="qf-case"><input type="checkbox" name="avec_non_valides"> Inclure aussi les formulations « à valider » (leurs résultats seront à relire)</label>
        <label>Une demande à ajouter pour cette campagne (facultatif : elle rejoint le référentiel)
          <span class="qf-ligne-form"><input class="qf-champ" name="n_intent" placeholder="Intention" list="qf-cb-intents2" style="max-width:170px">
          <datalist id="qf-cb-intents2">${e.intentions.map(i => `<option value="${esc(i.intent)}">`).join("")}</datalist>
          <input class="qf-champ" name="n_input" placeholder="Ce que l'utilisateur écrit" style="flex:1"></span></label>
        <label>Nom de la campagne (facultatif)<input class="qf-champ" name="nom" maxlength="120"></label>
        <div class="qf-boutons"><button class="qf-bouton">Préparer les tests</button></div>
        <p class="qf-vide">Rien n'est exécuté ici : l'atelier prépare les cas, la suite Robot et la configuration Promptfoo. Tu lances ensuite depuis l'onglet Exécution.</p></form>
      <div class="qf-carte" style="margin-top:14px"><h3>Campagnes récentes</h3>
        ${e.campagnes.length ? `<table class="qf-table"><thead><tr><th>Campagne</th><th>Préparée</th><th>Cas</th><th>État</th><th>Résultat</th><th></th></tr></thead><tbody>${e.campagnes.map(c =>
          `<tr><td>${esc(c.nom)}<br><small class="qf-vide qf-mono">${esc(c.id)}</small></td><td>${esc(date(c.cree))}</td><td>${c.cas}</td><td>${esc(c.phase)}</td>
            <td>${c.compte ? Object.entries(c.compte).filter(([, n]) => n).map(([s, n]) => `${cbPastille(s)} ${n}`).join(" ") : "—"}</td>
            <td><a class="qf-lien" href="#chatbot/${c.compte ? "resultats" : "execution"}/${encodeURIComponent(c.id)}">Ouvrir</a></td></tr>`).join("")}</tbody></table>` : vide("Aucune campagne encore.")}</div>`;
  }

  const cbConversation = (c, cid, w) => `<article class="qf-cb-conv">
      <header><b class="qf-mono">${esc(c.cas)}</b> <span class="qf-nature qf-nat-nominal">${esc(c.intent)}</span>${c.statut ? " " + cbPastille(c.statut) : ""}</header>
      <p class="qf-cb-bulle qf-cb-user">${esc(c.user_input)}</p>
      ${(c.textes || []).length ? c.textes.map(t => `<p class="qf-cb-bulle qf-cb-bot">${esc(t)}</p>`).join("")
        : (c.widgets || []).length ? "" : `<p class="qf-vide">${c.trouve === false || c.erreur ? esc(c.erreur || "Aucune réponse relevée.") : "En attente du run…"}</p>`}
      ${(c.widgets || []).length ? `<p class="qf-cb-widget">▣ Widget : <b>${esc(c.widgets.map(k => w[k] || k).join(", "))}</b>${c.expected_widget ? ` <small class="qf-vide">attendu : ${esc(w[c.expected_widget] || c.expected_widget)}</small>` : ""}</p>` : ""}
      ${(c.actions || []).length ? `<p class="qf-vide">Boutons proposés : ${esc(c.actions.join(" · "))}</p>` : ""}
      ${(c.raisons || []).length ? `<ul class="qf-alertes">${c.raisons.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
      ${c.capture ? `<details><summary>Capture d'écran</summary><img class="qf-cb-capture" loading="lazy" alt="Écran du chatbot pour ${esc(c.cas)}" src="/api/chatbot/campagnes/${encodeURIComponent(cid)}/capture/${encodeURIComponent(c.cas)}"></details>` : ""}</article>`;

  // ---- supervision d'un run chatbot : intentions (bulles) → application (miroir) → verdicts, en direct
  const CB_VERDICTS = {PASS: ["✓", "Validé", "ok"], FAIL: ["✕", "Non validé", "ko"], NEEDS_REVIEW: ["!", "À qualifier", "rev"], BLOCKED: ["⦸", "Bloqué", "blo"],
    EN_COURS: ["◌", "En cours", "run"], EN_ATTENTE: ["◷", "En attente", "att"]};
  const cbIcone = (k, petit) => `<span class="qf-cbs-ico qf-cbs-${CB_VERDICTS[k][2]}${petit ? " qf-cbs-petit" : ""}" title="${CB_VERDICTS[k][1]}" aria-label="${CB_VERDICTS[k][1]}">${CB_VERDICTS[k][0]}</span>`;
  const cbDuree = n => [Math.floor(n / 3600), Math.floor(n % 3600 / 60), n % 60].map(x => String(x).padStart(2, "0")).join(":");
  function cbSupChiffres(v) {
    const pc = k => v.total ? Math.round(100 * v.compte[k] / v.total) + " %" : "";
    return `<div><b>${v.total}</b><span>Formulations</span></div>
      <div><b class="qf-cbs-t-ok">${v.compte.PASS}</b><span>${cbIcone("PASS", 1)} Validées · ${pc("PASS")}</span></div>
      <div><b class="qf-cbs-t-ko">${v.compte.FAIL}</b><span>${cbIcone("FAIL", 1)} Non validées · ${pc("FAIL")}</span></div>
      <div><b class="qf-cbs-t-rev">${v.compte.NEEDS_REVIEW}</b><span>${cbIcone("NEEDS_REVIEW", 1)} À qualifier · ${pc("NEEDS_REVIEW")}</span></div>
      ${v.compte.BLOCKED ? `<div><b>${v.compte.BLOCKED}</b><span>${cbIcone("BLOCKED", 1)} Bloquées</span></div>` : ""}
      <div><b class="qf-mono">${cbDuree(v.ecoule_s)}</b><span>Temps écoulé${v.phase === "en cours" ? ` · ${v.compte.EN_ATTENTE + v.compte.EN_COURS} restante(s)` : ""}</span></div>`;
  }
  const cbSupGauche = v => v.intentions.map(i => `<button type="button" class="qf-cbs-intent qf-cbs-b-${CB_VERDICTS[i.statut][2]}${S.chatbot.intent === i.intent ? " qf-cbs-choisi" : ""}" data-intent="${esc(i.intent)}">
      <span class="qf-cbs-bulle">${i.total}</span><span class="qf-cbs-nom">${esc(i.intent)}<small>${i.faits} / ${i.total} envoyée(s)</small></span></button>`).join("");
  const cbSupDroite = v => v.intentions.map(i => `<div class="qf-cbs-sortie qf-cbs-b-${CB_VERDICTS[i.statut][2]}" data-intent="${esc(i.intent)}">
      <span class="qf-cbs-nom">${esc(i.intent)}<small>${i.heure || "—"}</small></span>
      <span class="qf-cbs-comptes">${["PASS", "FAIL", "NEEDS_REVIEW", "BLOCKED"].filter(k => i.compte[k]).map(k => `${cbIcone(k, 1)}<b>${i.compte[k]}</b>`).join(" ") || ""}</span>
      ${cbIcone(i.statut)}<span class="qf-cbs-verdict qf-cbs-t-${CB_VERDICTS[i.statut][2]}">${CB_VERDICTS[i.statut][1]}</span></div>`).join("");
  // Le Test Plan Xray des exécutions du chatbot : affiché et modifiable depuis le run (Exécution) et ses résultats
  const cbBoutonPlan = cid => `<button type="button" class="qf-bouton qf-secondaire qf-petit" data-cb-plan="${esc(cid)}" title="Test Plan Xray auquel les exécutions publiées du chatbot sont rattachées : cliquer pour le changer, en créer un ou l'enlever">Plan Xray : ${S.chatbot.xray_plan ? `<b>${esc(S.chatbot.xray_plan)}</b>` : "aucun"} ✎</button>`;

  // ---- Supervision : captures des formulations en échec ou à qualifier, et « accepter ce comportement »
  const CB_A_RELIRE = ["FAIL", "NEEDS_REVIEW", "BLOCKED"];

  function cbRegleObservee(c) {  // la règle qui accepterait ce qui a été observé : le widget affiché, sinon le début de la réponse
    const herite = cbWidgetIntention(c.intent);
    if (c.widget) return {expected_widget: c.widget === herite ? "" : c.widget, expected_result: ""};
    const sans = herite ? "aucun" : "";  // aucun widget affiché alors que l'intention en attend un : cette formulation n'en attend pas
    const t = (c.reponse || "").trim();
    let debut = t.slice(0, 60);
    if (t.length > 60 && debut.includes(" ")) debut = debut.slice(0, debut.lastIndexOf(" "));
    return {expected_widget: sans, expected_result: debut ? `contient: ${debut}` : ""};
  }

  function cbPreuve(c, cid) {
    const src = `/api/chatbot/campagnes/${encodeURIComponent(cid)}/capture/${encodeURIComponent(c.cas)}`;
    const w = S.chatbot.widgets || {}, regle = cbRegleObservee(c);
    const actuelle = [c.expected_widget ? `widget « ${c.expected_widget} »` : "", c.expected_result ? `résultat « ${c.expected_result} »` : ""].filter(Boolean).join(" · ");
    const incertain = (c.raisons || []).some(r => r.startsWith("Réponse identique à la précédente"));
    return `<article class="qf-cb-preuve qf-cbs-b-${CB_VERDICTS[c.statut][2]}" data-cas="${esc(c.cas)}">
      <div class="qf-cb-preuve-img">${c.capture ? `<a href="${src}" target="_blank" rel="noopener" title="Ouvrir la capture en grand"><img loading="lazy" alt="Écran du chatbot pour ${esc(c.cas)}" src="${src}"></a>` : `<p class="qf-vide">Pas de capture pour ce message.</p>`}</div>
      <div class="qf-cb-preuve-texte">
        <p>${cbIcone(c.statut, 1)} <b>« ${esc(c.user_input)} »</b> <small class="qf-vide qf-mono">${esc(c.cas)} · ${CB_VERDICTS[c.statut][1]}</small></p>
        <p><b>Réponse du chatbot :</b> ${esc(c.reponse || "(aucun texte)")}${c.widget ? ` <span class="qf-statut">${esc(w[c.widget] || c.widget)}</span>` : ""}</p>
        ${(c.raisons || []).length ? `<ul class="qf-alertes">${c.raisons.map(r => `<li>${esc(r)}</li>`).join("")}</ul>` : ""}
        <p class="qf-vide">Règle actuelle : ${actuelle ? esc(actuelle) : "aucun attendu (réponse jugée sur sa pertinence)"}.</p>
        ${c.statut === "BLOCKED" || !c.input ? `<p class="qf-vide">Pas de réponse à accepter pour ce message.</p>` : `<form class="qf-cb-regle" data-input="${c.input}">
          <b>Accepter ce comportement</b><small class="qf-vide">Proposé d'après ce qui a été observé ; modifiable avant d'enregistrer.${incertain ? " Réponse incertaine sur ce run : la règle servira aux prochains, ce verdict-ci ne changera pas." : ""}</small>
          <label>Widget attendu ${cbSelectWidget(regle.expected_widget, c.intent)}</label>
          <label class="qf-case" style="flex-direction:row;align-items:center"><input type="checkbox" name="pour_intention"> appliquer ce widget à toute l'intention « ${esc(c.intent)} » (ses autres formulations l'héritent, sauf celles qui ont le leur)</label>
          <label>Résultat attendu <textarea class="qf-champ" name="expected_result" rows="2" placeholder="contient: … / regex: … / phrase à juger (une par ligne)">${esc(regle.expected_result)}</textarea></label>
          <div class="qf-boutons"><button class="qf-bouton qf-petit">Accepter ce comportement</button><span class="qf-vide" data-etat></span></div></form>`}
      </div></article>`;
  }

  function cbPreuves(intent, cas) {
    const v = S.chatbot.suivi;
    if (!v) return false;
    const l = v.cas.filter(c => cas ? c.cas === cas : c.intent === intent && CB_A_RELIRE.includes(c.statut));
    if (!l.length) return false;
    let d = $("#qf-cb-modale");
    if (!d) { d = document.createElement("dialog"); d.className = "qf-modale-exec qf-cb-modale"; d.id = "qf-cb-modale"; d.setAttribute("aria-labelledby", "qf-cb-modale-titre"); document.body.appendChild(d); }
    d.innerHTML = `<div class="qf-cb-modale-corps">
      <div class="qf-tache-tete"><h3 id="qf-cb-modale-titre" style="margin:0">${esc(cas ? l[0].intent : intent)} <small class="qf-vide">${cas ? esc(l[0].cas) : `${l.length} formulation(s) à relire`}</small></h3>
        <button type="button" class="qf-bouton qf-secondaire qf-petit" data-fermer>Fermer</button></div>
      <datalist id="qf-cb-modale-widgets">${Object.entries(S.chatbot.widgets || {}).map(([k, n]) => `<option value="${esc(k)}">${esc(n)}</option>`).join("")}</datalist>
      <p class="qf-erreur" data-erreur role="alert" hidden></p>
      <div class="qf-cb-preuves">${l.map(c => cbPreuve(c, v.id)).join("")}</div></div>`;
    d.querySelector("[data-fermer]").onclick = () => d.close();
    d.onsubmit = async ev => {
      const f = ev.target.closest("form.qf-cb-regle");
      if (!f) return;
      ev.preventDefault();
      const zone = d.querySelector("[data-erreur]"), etat = f.querySelector("[data-etat]"), b = f.querySelector("button");
      zone.hidden = true; b.disabled = true;
      try {
        const carte = f.closest("article"), u = `/api/chatbot/campagnes/${encodeURIComponent(v.id)}`;
        let w = f.elements.expected_widget.value;
        const intent = (v.cas.find(x => x.cas === carte.dataset.cas) || {}).intent;
        if (f.elements.pour_intention.checked && w && w !== "aucun" && intent) {  // le widget devient celui de l'intention, la formulation l'hérite
          await api("/api/chatbot/intentions", {method: "POST", body: {intent, expected_widget: w}});
          S.chatbot.widgets_intentions = {...(S.chatbot.widgets_intentions || {}), [intent]: w};
          w = "";
        }
        await api("/api/chatbot/inputs", {method: "POST", body: {id: +f.dataset.input, expected_widget: w, expected_result: f.elements.expected_result.value}});
        if (v.phase === "en cours" || v.phase === "préparée") { etat.textContent = "✓ Règle enregistrée : elle s'appliquera à la qualification, en fin de run."; carte.classList.add("qf-cb-preuve-ok"); }
        else {  // le run est requalifié tout de suite avec la nouvelle règle : la carte et le graphe derrière se mettent à jour
          etat.innerHTML = '<span class="qf-cb-roue" aria-hidden="true"></span> Règle enregistrée, requalification…';
          await api(`${u}/qualifier`, {method: "POST", body: {}});
          const n = await api(`${u}/suivi`), c = n.cas.find(x => x.cas === carte.dataset.cas);
          cbSupMaj(n);
          if (c) {
            carte.outerHTML = cbPreuve(c, n.id);
            const neuve = d.querySelector(`article[data-cas="${c.cas}"]`), ok = c.statut === "PASS";
            if (ok) neuve.classList.add("qf-cb-preuve-ok");
            const e2 = neuve.querySelector("[data-etat]");
            if (e2) e2.textContent = ok ? "✓ Comportement accepté : cette formulation est maintenant validée." : `Règle enregistrée, mais le verdict reste « ${CB_VERDICTS[c.statut][1]} » : voir la raison ci-dessus.`;
            const t = d.querySelector("#qf-cb-modale-titre small"), reste = [...d.querySelectorAll("article.qf-cb-preuve")].filter(a => !a.classList.contains("qf-cb-preuve-ok")).length;
            if (t && !cas) t.textContent = reste ? `${reste} formulation(s) à relire` : "tout est accepté";
          }
        }
      } catch (err) { zone.textContent = err.message; zone.hidden = false; etat.textContent = ""; }
      b.disabled = false;
    };
    d.showModal();
    return true;
  }

  function cbSupDetail(v) {
    const intent = S.chatbot.intent || (v.intentions.find(i => i.statut === "EN_COURS") || v.intentions[0] || {}).intent;
    const l = v.cas.filter(c => c.intent === intent);
    return `<h3 style="margin:0 0 8px">Détail — ${esc(intent || "")} <small class="qf-vide">${l.length} formulation(s)</small></h3>
      <div class="qf-cbs-puces">${l.map(c => `<button type="button" class="qf-cbs-puce qf-cbs-b-${CB_VERDICTS[c.statut][2]}" data-cas="${esc(c.cas)}" title="Cliquer : capture d'écran et règle — ${esc([CB_VERDICTS[c.statut][1], c.widget ? "widget : " + c.widget : "", c.texte, ...c.raisons].filter(Boolean).join(" — "))}">${cbIcone(c.statut, 1)} ${esc(c.user_input)}</button>`).join("")}</div>
      <p class="qf-vide">Clic sur une formulation : sa capture d'écran et sa règle. Clic sur une intention du graphe : toutes ses formulations en échec ou à qualifier.</p>`;
  }
  function cbSupCentre(v) {
    const cours = v.cas.find(c => c.cas === v.courant);
    const etat = v.phase === "en cours" ? ["EN COURS", "run"] : v.phase === "préparée" ? ["PRÊTE", "att"] : ["TERMINÉE", "ok"];
    return `<span class="qf-cbs-etat qf-cbs-e-${etat[1]}">${etat[0]}</span>
      <p class="qf-cbs-msg">${cours ? `<small>${esc(cours.intent)} · ${esc(cours.cas)}</small>« ${esc(cours.user_input)} »` : v.phase === "en cours" ? "Ouverture de l'application…" : v.phase === "préparée" ? "Lance le run pour voir l'application ici." : "Run terminé : résultats qualifiés."}</p>`;
  }
  function cbSupLiens() {  // liens intention → application → verdict, tracés d'après la position réelle des blocs
    const zone = $("#qf-cbs"), svg = $("#qf-cbs-liens"), app = $("#qf-cbs-app");
    if (!zone || !svg || !app) return;
    const z = zone.getBoundingClientRect(), a = app.getBoundingClientRect();
    svg.setAttribute("viewBox", `0 0 ${z.width} ${z.height}`);
    const trait = (x1, y1, x2, y2, cls) => `<path class="${cls}" d="M${x1},${y1} C${(x1 + x2) / 2},${y1} ${(x1 + x2) / 2},${y2} ${x2},${y2}"/>`;
    const ya = n => a.top - z.top + a.height * (0.2 + 0.6 * n);
    let h = "";
    const g = [...zone.querySelectorAll(".qf-cbs-intent")], d = [...zone.querySelectorAll(".qf-cbs-sortie")];
    g.forEach((b, k) => { const r = b.getBoundingClientRect(); h += trait(r.right - z.left, r.top - z.top + r.height / 2, a.left - z.left, ya(g.length > 1 ? k / (g.length - 1) : .5), b.className.replace("qf-cbs-intent", "qf-cbs-lien").replace("qf-cbs-choisi", "")); });
    d.forEach((b, k) => { const r = b.getBoundingClientRect(); h += trait(a.right - z.left, ya(d.length > 1 ? k / (d.length - 1) : .5), r.left - z.left, r.top - z.top + r.height / 2, b.className.replace("qf-cbs-sortie", "qf-cbs-lien")); });
    svg.innerHTML = h;
  }
  function cbSupMaj(v) {
    S.chatbot.suivi = v;
    const poser = (id, html) => { const x = $(id); if (x && x.dataset.html !== html) { x.innerHTML = html; x.dataset.html = html; } };
    poser("#qf-cbs-chiffres", cbSupChiffres(v)); poser("#qf-cbs-gauche", cbSupGauche(v)); poser("#qf-cbs-droite", cbSupDroite(v));
    poser("#qf-cbs-centre", cbSupCentre(v)); poser("#qf-cbs-detail", cbSupDetail(v));
    const t = $("#qf-cbs-phase"); if (t) t.textContent = v.phase;
    cbSupLiens();
  }
  async function cbExecution() {
    const cid = S.chatbot.cid;
    if (!cid) return vide("Aucune campagne : prépare-en une dans l'onglet Campagne.");
    const [v, devs] = await Promise.all([api(`/api/chatbot/campagnes/${encodeURIComponent(cid)}/suivi`), api("/api/devices").catch(() => null)]);
    S.chatbot.suivi = v;
    const appareils = ((devs || {}).android || []).map(d => d.udid);
    const u = encodeURIComponent(cid);
    return `<div class="qf-carte"><div class="qf-tache-tete"><h3 style="margin:0">${esc(v.nom)} <small class="qf-vide qf-mono">${esc(v.id)}</small> <span class="qf-statut" id="qf-cbs-phase">${esc(v.phase)}</span></h3>
          <div class="qf-boutons"><label class="qf-vide">Téléphone <select class="qf-champ" id="qf-cb-udid">${appareils.map(x => `<option>${esc(x)}</option>`).join("") || '<option value="">Aucun appareil détecté</option>'}</select></label>
            <button class="qf-bouton" id="qf-cb-lancer" data-cid="${esc(v.id)}" ${S.chatbot.manques.length || !appareils.length || v.phase === "en cours" ? "disabled" : ""}>${v.phase === "préparée" ? "Lancer sur le téléphone" : "Relancer"}</button>
            ${cbBoutonPlan(v.id)}
            <a class="qf-bouton qf-secondaire" href="/api/chatbot/campagnes/${u}/rapport.pdf" download>Exporter (PDF)</a>
            <a class="qf-bouton qf-secondaire" href="#chatbot/resultats/${u}">Résultats détaillés</a></div></div>
        <div class="qf-chiffres qf-chiffres-ligne" id="qf-cbs-chiffres">${cbSupChiffres(v)}</div></div>
      <div class="qf-cbs" id="qf-cbs" data-cid="${esc(v.id)}" data-phase="${esc(v.phase)}"><svg id="qf-cbs-liens" aria-hidden="true"></svg>
        <section><h4>Intentions <small class="qf-vide">${v.intentions.length}</small></h4><div id="qf-cbs-gauche" class="qf-cbs-col">${cbSupGauche(v)}</div></section>
        <section class="qf-cbs-milieu"><h4>Application</h4><div id="qf-cbs-app" class="qf-cbs-app">
          <img id="qf-cbs-miroir" alt="Écran du téléphone pendant le run" hidden><div id="qf-cbs-sans" class="qf-vide">Écran du téléphone</div>
          <div id="qf-cbs-centre">${cbSupCentre(v)}</div></div></section>
        <section><h4>Qualification <small class="qf-vide">en direct</small></h4><div id="qf-cbs-droite" class="qf-cbs-col">${cbSupDroite(v)}</div></section></div>
      <div class="qf-carte" id="qf-cbs-detail" style="margin-top:10px">${cbSupDetail(v)}</div>
      <p class="qf-vide">${cbIcone("PASS", 1)} validé : contrôles satisfaits · ${cbIcone("FAIL", 1)} non validé : un contrôle échoue · ${cbIcone("NEEDS_REVIEW", 1)} à qualifier : à relire ou en attente de jugement · ${cbIcone("BLOCKED", 1)} bloqué : pas de réponse. Le run ne clique jamais dans une réponse : aucune opération n'est engagée.</p>`;
  }

  async function cbResultats() {
    const cid = S.chatbot.cid;
    if (!cid) return vide("Aucune campagne : prépare-en une dans l'onglet Campagne.");
    const c = await api(`/api/chatbot/campagnes/${encodeURIComponent(cid)}`);
    const q = c.qualification;
    if (!q) return `<div class="qf-carte"><h3>${esc(c.nom)}</h3>${vide(c.phase === "préparée" ? "Campagne pas encore exécutée : la lancer depuis l'onglet Exécution." : "Run en cours : les résultats arrivent à la fin.")}</div>`;
    const pf = q.promptfoo || {};
    const att = await api(`/api/chatbot/campagnes/${encodeURIComponent(cid)}/attendus`).catch(() => ({lignes: []}));
    const w = S.chatbot.widgets || {};
    const blocAttendus = att.lignes.length ? `<details class="qf-carte qf-suite" id="qf-cb-attendus" data-cid="${esc(c.id)}"><summary><b>Attendus proposés depuis l'observé</b> <small class="qf-vide">${att.lignes.length} formulation(s) sans attendu</small></summary>
        <p class="qf-vide">Ce que le chatbot a affiché pendant ce run, proposé comme attendu. L'adopter fige le comportement observé : relis chaque ligne, surtout celles marquées « diffère ».</p>
        <table class="qf-table"><thead><tr><th style="width:28px"><input type="checkbox" id="qf-cb-att-tout" aria-label="Tout cocher"></th><th>Intention</th><th>Formulation</th><th>Widget observé</th><th>Texte : contient</th><th>Réponse</th></tr></thead><tbody>
        ${att.lignes.map(l => `<tr><td><input type="checkbox" name="attendu" value="${l.input}" ${l.accord ? "checked" : ""} aria-label="Adopter"></td><td>${esc(l.intent)}</td><td>${esc(l.user_input)}</td>
          <td>${l.widget ? esc(w[l.widget] || l.widget) : "—"} ${l.divergent ? `<span class="qf-statut qf-cours">diffère des autres formulations</span>` : l.accord ? `<span class="qf-statut qf-ok">même widget pour l'intention</span>` : ""}</td>
          <td class="qf-mono">${esc(l.contient || "—")}</td><td class="qf-vide">${esc(l.texte.slice(0, 90))}</td></tr>`).join("")}</tbody></table>
        <div class="qf-boutons" style="margin-top:8px"><button class="qf-bouton" id="qf-cb-adopter">Adopter comme attendu</button></div></details>` : "";
    return `${blocAttendus}<div class="qf-carte"><div class="qf-tache-tete"><h3 style="margin:0">${esc(c.nom)} <small class="qf-vide qf-mono">${esc(c.id)}</small></h3>
          <div class="qf-boutons"><button class="qf-bouton qf-secondaire qf-petit" id="qf-cb-requalifier" data-cid="${esc(c.id)}">Requalifier</button>
            ${cbBoutonPlan(c.id)}
            <button class="qf-bouton qf-secondaire qf-petit" id="qf-cb-xray" data-cid="${esc(c.id)}" title="Une intention = un test Xray, ce run = une Test Execution. Un aperçu s'affiche avant tout envoi.">${c.xray && c.xray.execution && (c.xray.run === undefined || c.xray.run === c.run) ? `Republier dans Xray (${esc(c.xray.execution)})` : "Publier dans Xray"}</button>
            <a class="qf-bouton qf-petit" href="/api/chatbot/campagnes/${encodeURIComponent(c.id)}/export.csv" download>Exporter (CSV)</a></div></div>
        <div class="qf-chiffres qf-chiffres-ligne">${Object.entries(q.compte).map(([s, n]) => `<div><b>${n}</b><span>${cbPastille(s)}</span></div>`).join("")}</div>
        <p class="qf-vide">Qualifié le ${esc(date(q.date))}. Contrôles déterministes par Python (widget, « contient », « regex »). Promptfoo : ${pf.installe ? `${pf.evalues} cas évalué(s) sur ${pf.tests}` : "non installé"}${pf.erreur ? ` — erreur : ${esc(pf.erreur)}` : ""}.</p></div>
      <div class="qf-ligne-form" style="margin:10px 0"><label class="qf-vide">Afficher <select class="qf-champ" id="qf-cb-filtre"><option value="">Tous</option>${Object.keys(q.compte).map(s => `<option>${s}</option>`).join("")}</select></label></div>
      <div class="qf-cb-grille" id="qf-cb-res">${q.lignes.map(l => `<div data-statut="${esc(l.statut)}">${cbConversation(l, c.id, S.chatbot.widgets)}</div>`).join("")}</div>`;
  }

  function brancherChatbot() {
    const cocher = () => [...document.querySelectorAll("[name=input]:checked")].map(x => +x.value);
    brancherReferentiel();
    document.querySelectorAll("[data-cb-inputs]").forEach(b => b.onclick = async () => {
      const ids = cocher();
      if (!ids.length) return erreur("Coche d'abord des formulations.");
      if (b.dataset.cbInputs === "supprimer" && !confirm(`Supprimer ${ids.length} formulation(s) du référentiel ?`)) return;
      try { await api(`/api/chatbot/inputs/${b.dataset.cbInputs}`, {method: "POST", body: {ids}}); afficher(); }
      catch (err) { erreur(err.message); }
    });
    const sj = $("#qf-cb-juge");
    if (sj) sj.onchange = async () => {
      try { await api("/api/chatbot/reglages", {method: "POST", body: {juge: sj.value}}); afficher(); }
      catch (err) { erreur(err.message); }
    };
    const bp = $("[data-cb-proposer]");
    if (bp) bp.onclick = () => {
      const intents = [...new Set([...document.querySelectorAll("[name=input]:checked")].map(x => x.dataset.intent))];
      if (!intents.length) return erreur("Coche d'abord des formulations (ou toute une intention) : les propositions seront faites pour leurs intentions. Pour une seule intention, utilise son bouton « Proposer des formulations ».");
      cbProposer(intents, bp);
    };
    const ba = $("#qf-cb-adopter");
    if (ba) {
      const tout = $("#qf-cb-att-tout");
      if (tout) tout.onchange = () => document.querySelectorAll("[name=attendu]").forEach(x => { x.checked = tout.checked; });
      ba.onclick = async () => {
        const inputs = [...document.querySelectorAll("[name=attendu]:checked")].map(x => +x.value);
        if (!inputs.length) return erreur("Coche les lignes dont l'observé devient l'attendu.");
        try { const r = await api(`/api/chatbot/campagnes/${encodeURIComponent($("#qf-cb-attendus").dataset.cid)}/attendus`, {method: "POST", body: {inputs}}); alert(`${r.adoptes} attendu(s) enregistré(s) dans le référentiel.`); afficher(); }
        catch (err) { erreur(err.message); }
      };
    }
    const bv = $("[data-cb-variantes]");
    if (bv) bv.onclick = async () => {
      const ids = cocher();
      if (!ids.length) return erreur("Coche les formulations dont tu veux des variantes.");
      bv.disabled = true; bv.textContent = "Promptfoo génère…"; erreur("");
      try { const r = await api("/api/chatbot/variantes", {method: "POST", body: {ids}}); alert(`${r.proposees.length} variante(s) proposée(s) : elles sont « à valider » dans le référentiel.`); afficher(); }
      catch (err) { bv.disabled = false; bv.textContent = "Proposer des variantes (Promptfoo)"; erreur(err.message); }
    };
    const fc = $("#qf-cb-campagne");
    if (fc) fc.onsubmit = async ev => {
      ev.preventDefault(); erreur("");
      const v = new FormData(fc), tous = v.get("portee") === "tous";
      const corps = {tous, intents: tous ? [] : v.getAll("intent"), avec_non_valides: !!v.get("avec_non_valides"), nom: v.get("nom") || "",
        nouveaux: (v.get("n_input") || "").trim() ? [{intent: (v.get("n_intent") || "").trim(), user_input: v.get("n_input").trim()}] : []};
      if (!tous && !corps.intents.length && !corps.nouveaux.length) return erreur("Choisis au moins une intention, ou tous les inputs.");
      const b = fc.querySelector("button"); b.disabled = true;
      try { const c = await api("/api/chatbot/campagnes", {method: "POST", body: corps}); location.hash = `#chatbot/execution/${encodeURIComponent(c.id)}`; }
      catch (err) { b.disabled = false; erreur(err.message); }
    };
    const bl = $("#qf-cb-lancer");
    if (bl) bl.onclick = async () => {
      bl.disabled = true; erreur("");
      try { await api(`/api/chatbot/campagnes/${encodeURIComponent(bl.dataset.cid)}/lancer`, {method: "POST", body: {udid: $("#qf-cb-udid").value}}); afficher(); }
      catch (err) { bl.disabled = false; erreur(err.message); }
    };
    const sup = $("#qf-cbs");
    if (sup) {
      const cid = sup.dataset.cid, miroir = $("#qf-cbs-miroir");
      sup.onclick = ev => {  // une intention du graphe : son détail, et ses captures s'il y a des échecs ou des réponses à qualifier
        const b = ev.target.closest("[data-intent]");
        if (b) { S.chatbot.intent = b.dataset.intent; cbSupMaj(S.chatbot.suivi); cbPreuves(b.dataset.intent); }
      };
      const det = $("#qf-cbs-detail");
      if (det) det.onclick = ev => { const b = ev.target.closest("[data-cas]"); if (b) cbPreuves("", b.dataset.cas); };
      cbSupLiens();
      window.onresize = cbSupLiens;
      let enCours = sup.dataset.phase === "en cours", occupe = false;
      const image = () => {  // miroir : une image à la fois, la précédente reste tant que la suivante n'est pas arrivée
        const i = new Image();
        i.onload = () => { miroir.src = i.src; miroir.hidden = false; $("#qf-cbs-sans").hidden = true; cbSupLiens(); };
        i.src = `/api/chatbot/ecran.png?udid=${encodeURIComponent(($("#qf-cb-udid") || {}).value || "")}&t=${Date.now()}`;
      };
      const tic = async () => {
        if (document.hidden || !location.hash.startsWith("#chatbot/execution") || !$("#qf-cbs") || occupe) return;
        occupe = true;
        try {
          const v = await api(`/api/chatbot/campagnes/${encodeURIComponent(cid)}/suivi`);
          if (enCours && v.phase !== "en cours") { await api(`/api/chatbot/campagnes/${encodeURIComponent(cid)}`).catch(() => null); return afficher(); }  // fin du run : qualification finale
          enCours = v.phase === "en cours";
          cbSupMaj(v);
          if (enCours) image();
        } catch (err) { /* le prochain tic réessaie */ } finally { occupe = false; }
      };
      if (enCours) image();
      S.minuteur = setInterval(tic, enCours ? 2000 : 6000);
    }
    document.querySelectorAll("[data-cb-plan]").forEach(bpl => bpl.onclick = async () => {
      const actuel = S.chatbot.xray_plan || "";
      const saisi = prompt("Test Plan Xray des exécutions du chatbot." + String.fromCharCode(10)
        + "• une clé (ex. TAM-1234) : ce plan existant" + String.fromCharCode(10)
        + "• un nom (ex. Chatbot Simple) : un nouveau plan est créé avec ce nom" + String.fromCharCode(10)
        + "• vide : plus de plan pour les prochaines exécutions", actuel);
      if (saisi === null || saisi.trim() === actuel) return;
      const t = saisi.trim(), cle = /^[A-Za-z][A-Za-z0-9_]*-\d+$/.test(t);
      if (t && !cle && !confirm(`Créer dans Xray un nouveau Test Plan nommé « ${t} » ?`)) return;
      erreur(""); bpl.disabled = true;
      try {
        const r = await api("/api/chatbot/xray/plan", {method: "POST", body: {...(cle ? {cle: t} : {creer: t}), campagne: bpl.dataset.cbPlan}});
        alert(r.plan ? `Plan ${r.plan} réglé : les prochaines exécutions publiées y seront rattachées.` + (r.rattachee ? String.fromCharCode(10) + `${r.rattachee.execution} y est rattachée.` : "") : "Plus de plan : les prochaines exécutions ne seront rattachées à aucun plan.");
        afficher();
      } catch (err) { bpl.disabled = false; erreur(err.message); }
    });
    const bx = $("#qf-cb-xray");
    if (bx) bx.onclick = async () => {
      erreur("");
      try {
        const u = `/api/chatbot/campagnes/${encodeURIComponent(bx.dataset.cid)}/xray`;
        const a = await api(u);
        const n = s => a.lignes.filter(l => l.statut === s).length;
        const texte = `Publier ce run dans Xray (projet ${a.projet}) ?\n\n`
          + (a.a_creer.length ? `• ${a.a_creer.length} test(s) à CRÉER dans ${a.dossier}, un par intention : ${a.a_creer.slice(0, 6).join(", ")}${a.a_creer.length > 6 ? "…" : ""}\n` : "• Aucun test à créer.\n")
          + (a.execution ? `• Test Execution ${a.execution} mise à jour.\n` : "• 1 Test Execution créée.\n")
          + (a.plan ? `• Rattachée au Test Plan ${a.plan}.` : "• Aucun Test Plan réglé : l'exécution ne sera rattachée à aucun plan.") + String.fromCharCode(10)
          + `• ${a.lignes.length} résultat(s) : ${n("PASS")} ${a.statuts.PASS}, ${n("FAIL")} ${a.statuts.FAIL}, ${n("NEEDS_REVIEW")} ${a.statuts.NEEDS_REVIEW} (à qualifier), ${n("BLOCKED")} bloqué(s).\n`
          + `• Joints : un classeur Excel par intention, ${a.captures} capture(s) d'écran des échecs, le rapport PDF sur la Test Execution.` + String.fromCharCode(10)
          + `• La Test Execution passe « ${a.transitions.debut} » puis « ${a.transitions.fin} » (Jira).` + String.fromCharCode(10)
          + "• Les réponses du chatbot et ces captures d'écran partent dans Xray.";
        if (!confirm(texte)) return;
        bx.disabled = true; bx.textContent = "Publication…";
        const r = await api(u, {method: "POST", body: {creer_tests: a.a_creer.length > 0}});
        alert(`Publié dans ${r.execution}${r.plan ? ` (plan ${r.plan})` : ""} : ${r.publies.length} résultat(s), ${r.tests_crees.length} test(s) créé(s), ${r.captures} capture(s) jointe(s)`
          + (r.erreurs.length ? `\n${r.erreurs.length} erreur(s) : ${r.erreurs.map(x => x.intent + " — " + x.erreur).join(" ; ").slice(0, 400)}` : "")
          + (r.avertissements.length ? `\n${r.avertissements.join(" ; ").slice(0, 300)}` : ""));
        afficher();
      } catch (err) { erreur(err.message); bx.disabled = false; }
    };
    const br = $("#qf-cb-requalifier");
    if (br) br.onclick = async () => {
      br.disabled = true; br.textContent = "Qualification…";
      try { await api(`/api/chatbot/campagnes/${encodeURIComponent(br.dataset.cid)}/qualifier`, {method: "POST", body: {}}); afficher(); }
      catch (err) { br.disabled = false; br.textContent = "Requalifier"; erreur(err.message); }
    };
    const fl = $("#qf-cb-filtre");
    if (fl) fl.onchange = () => document.querySelectorAll("#qf-cb-res [data-statut]").forEach(x => { x.hidden = !!fl.value && x.dataset.statut !== fl.value; });
  }

  async function afficher() {
    const [nom, ...reste] = (location.hash || "#accueil").slice(1).split("/");
    const ecran = ECRANS[nom] ? nom : "accueil";
    const n = ++rendu, zone = $("#qf-principal"), arg = reste.map(decodeURIComponent).join("/");
    clearInterval(S.minuteur);  // le suivi en direct d'une session ne survit pas à l'écran
    document.querySelectorAll("[data-nav]").forEach(a => a.classList.toggle("qf-ici", a.dataset.nav === ({design: "design", connaissance: "connaissance", voies: "accueil", parcours: "concevoir", ajouter: "concevoir", session: "concevoir", us: "concevoir", automatisation: "automatiser", executer: "execution"}[ecran] || ecran)));
    if (ecran !== "graphe") G = null;
    // changement d'écran lent (ex. Automatisation) : l'écran précédent ne reste pas affiché sous le nouveau menu ;
    // un rafraîchissement du même écran garde son contenu (pas de clignotement)
    const autre = ecran !== S.ecranAffiche;
    const attente = autre ? setTimeout(() => {
      if (n === rendu) zone.innerHTML = `<p class="qf-vide" role="status" aria-live="polite">Chargement…</p>`;
    }, 250) : null;
    let html;
    try { html = await ECRANS[ecran](arg); }
    catch (e) { html = `<a class="qf-retour" href="#accueil">← Accueil</a><p class="qf-erreur">${esc(e.message)}</p>`; }
    clearTimeout(attente);
    if (n !== rendu) return;  // un autre écran a été demandé entre-temps
    S.ecranAffiche = ecran;
    zone.innerHTML = guideHtml(ecran) + html;
    if (zone.classList.contains("qf-en-maj")) {  // toujours en attente de l'agent : le bandeau reste affiché après un rendu
      const encore = ((S.demandes || {}).taches || []).filter(t => t.source === "agent" && ["en_cours", "a_decider", "en_attente"].includes(t.etat));
      ZONE.dependait = false;
      zoneEnMiseAJour(encore);
    }
    const b = $("#qf-bulle");
    if (b) b.onclick = () => { location.hash = ecran === "voies" ? "#accueil" : "#voies"; };
    zone.querySelectorAll("[data-filtre]").forEach(x => x.onclick = () => { S.filtreParcours = x.dataset.filtre; afficher(); });
    brancherAjout();
    if (ecran === "session") { brancherSession(arg); brancherDerouleIa(); brancherFin(); }
    if (ecran === "alertes") brancherAlertes();
    if (ecran === "hypotheses") S.hypoT = Date.now();
    if (ecran === "automatiser") { brancherAutomatiser(); brancherPortageIos(); }
    if (ecran === "releases") { brancherReleases(); brancherRelease(); }
    if (ecran === "graphe") { brancherGraphe(); brancherRecalibrage(); brancherGestesGraphe(); }
    if (ecran === "parametres") brancherParametres();
    if (ecran === "consommation") brancherConsommation();
    if (ecran === "parcours") { brancherMbt(); garnirDepartFiche(); }
    if (ecran === "execution") { majDirect(); S.minuteur = setInterval(majDirect, 2000); brancherLancer(); }
    if (ecran === "tests") brancherTests();
    if (ecran === "design") brancherDesign();
    if (ecran === "connaissance") brancherConnaissance();
    if (ecran === "executer") brancherExecuter();
    if (ecran === "agent") {
      brancherAgent(arg); brancherStudioDirect(); majKeywordsAgent(arg);
      let tic = 0;
      majRunAgent();
      // demande finie : plus rien ne bouge, une relecture toutes les 15 s suffit (en hébergé, chaque relecture va jusqu'au poste)
      S.minuteur = setInterval(() => {
        ++tic;
        if (S.agentFini) { if (tic % 10 === 0) majAgent(arg); return; }
        majStudioDirect(); majRunAgent(); if (tic % 2 === 0) majAgent(arg);
      }, 1500);
    }
    if (ecran === "plans") brancherPlans(arg);
    if (ecran === "chatbot") brancherChatbot();
    if (ecran === "us") brancherUs(arg);
    if (ecran === "rapports" && String(arg || "").startsWith("performance")) brancherPerformance();
    if (ecran === "rapports" && String(arg || "").startsWith("pilotage")) brancherPilotage();
    if (ecran === "rapports" && arg === "surveillance") {
      const zs = $("#qf-sv-corps");
      if (zs) zs.onclick = ev => { const b = ev.target.closest("[data-sv-classe]"); if (b) { SV.classe = b.dataset.svClasse; zs.innerHTML = survCorps(S.surveillance); } };
    }
    if (ecran === "accueil") brancherAccueil();
    if (ecran === "couverture") brancherCouverture();
    if (ecran === "resultats") brancherResultats();
    if (ecran === "direct") { GR = null; majGrapheRun(); S.minuteur = setInterval(majGrapheRun, 2500); }
    if (ecran === "automatisation") brancherReprise();
    if (ecran === "automatisation" && !/Automatisation terminée/.test(html)) {  // suivi : relu toutes les 5 s jusqu'à la fin
      S.minuteur = setInterval(() => { if (!document.hidden && location.hash.startsWith("#automatisation/")) afficher(); }, 5000);
    }
    const pidJdd = ($("#qf-ajout-donnee") || {dataset: {}}).dataset.pid;
    zone.querySelectorAll("[data-enregistrer]").forEach(x => x.onclick = async () => {
      const ch = zone.querySelector(`[data-valeur="${CSS.escape(x.dataset.enregistrer)}"]`);
      if (ch.type === "password" && !ch.value) { erreur("Secret : saisir la nouvelle valeur pour la remplacer."); return; }
      if (!ch.value) { erreur("Valeur vide : rien à enregistrer."); return; }
      x.disabled = true; erreur("");
      try { await api(`/api/qaflow/parcours/${encodeURIComponent(pidJdd)}/donnee`, {method: "POST", body: {cle: x.dataset.enregistrer, valeur: ch.value}}); afficher(); }
      catch (err) { x.disabled = false; erreur(err.message); }
    });
    zone.querySelectorAll("[data-retirer-donnee]").forEach(x => x.onclick = async () => {
      if (!confirm(`Retirer ${x.dataset.retirerDonnee} du parcours ? Elle reste au catalogue ; le jeu des tests est mis à jour.`)) return;
      try { await api(`/api/qaflow/parcours/${encodeURIComponent(pidJdd)}/donnee/retirer`, {method: "POST", body: {cle: x.dataset.retirerDonnee}}); afficher(); }
      catch (err) { erreur(err.message); }
    });
    const fa = $("#qf-ajout-donnee");
    if (fa) {
      const basculer = () => fa.querySelectorAll("[data-origine]").forEach(x => { x.hidden = x.dataset.origine !== fa.origine.value; });
      fa.querySelectorAll("[name=origine]").forEach(x => x.onchange = basculer);
      let minut;
      // catalogue de l'application ET jeux de données des tests (data/jdd, dictionnaires &{JEU} du dépôt Robot) : la
      // liste est remplie dès l'ouverture, la recherche la filtre
      const remplir = async () => {
        const d = await api(`/api/qaflow/donnees-saisie?parcours=${encodeURIComponent(pidJdd)}&libelle=${encodeURIComponent(fa.recherche.value)}`)
          .catch(() => ({du_parcours: [], catalogue: [], jeux: []}));
        const o = optionsDonnees({...d, du_parcours: []});
        fa.existante.innerHTML = o || '<option value="">aucune donnée trouvée</option>';
      };
      fa.recherche.oninput = () => { clearTimeout(minut); minut = setTimeout(remplir, 300); };
      remplir();
      fa.onsubmit = async e => {
        e.preventDefault(); erreur("");
        const existante = fa.origine.value === "existante";
        const [type, a, c] = (fa.existante.value || "").split("|");
        const corps = !existante ? {cle: fa.cle.value.trim().toUpperCase(), nom: fa.nom.value.trim(), valeur: fa.valeur.value, secret: fa.secret.checked}
          : type === "jdd" ? {cle: c.toUpperCase(), jeu: a, champ: c, existante: true} : {cle: a, existante: true};
        if (!corps.cle || (!existante && !corps.valeur)) { erreur(existante ? "Choisir une donnée du catalogue ou d'un jeu." : "Clé et valeur obligatoires."); return; }
        try { await api(`/api/qaflow/parcours/${encodeURIComponent(pidJdd)}/donnee`, {method: "POST", body: corps}); afficher(); }
        catch (err) { erreur(err.message); }
      };
    }
    zone.querySelectorAll("[data-retirer]").forEach(x => x.onclick = async () => {
      const [liste, sid, index] = x.dataset.retirer.split("|");
      if (!confirm("Retirer cette entrée ? La donnée du jeu, elle, est gardée.")) return;
      try { await api(`/api/discovery/consignes/${encodeURIComponent(sid)}`, {method: "POST", body: {liste, index: +index, retirer: true}}); afficher(); }
      catch (err) { alert(err.message); }
    });
    zone.querySelectorAll("[data-mode-assertion]").forEach(x => x.onchange = async () => {
      const [sid, index] = x.dataset.modeAssertion.split("|");
      try { await api(`/api/discovery/consignes/${encodeURIComponent(sid)}`, {method: "POST", body: {liste: "assertions", index: +index, mode: x.value}}); afficher(); }
      catch (err) { alert(err.message); }
    });
    brancherEcrans();
    brancherScenarios();
    zone.querySelectorAll("[data-confirmer]").forEach(x => x.onclick = async () => {
      x.disabled = true;
      try { await api("/api/donnees/propositions/confirmer", {method: "POST", body: {cle: x.dataset.confirmer}}); afficher(); }
      catch (err) { x.disabled = false; alert(err.message); }
    });
  }

  /* ------------------------------------------------------------------ actions qui font avancer un objet (une seule
     proposée à la fois, selon son état) : automatiser, rejouer, maintenir. Branchées une fois pour tous les écrans. */
  // Prochaine action d'un parcours, de la conception au test automatisé : session → écrans → BDD → automatisation → rejeu
  function actionParcours(p) {
    const t = p.tests || {}, n = (p.a_automatiser || []).length;
    if (!p.sessions) return {libelle: "Démarrer une session assistée", href: `#session/${encodeURIComponent(p.id)}`};
    if (p.statut === "À valider" && p.statut_atelier === "Exploré") return {libelle: "Valider les écrans", href: `#parcours/${encodeURIComponent(p.id)}/ecrans`};
    if (!(t.total ?? p.bdd.total)) return {libelle: "Générer les scénarios BDD", href: `#parcours/${encodeURIComponent(p.id)}/mbt`};
    if (n) return {libelle: `Automatiser ${n} test(s)`, automatiser: p.a_automatiser.join(",")};
    if (t.en_echec) return {libelle: `Traiter ${t.en_echec} échec(s)`, href: `#parcours/${encodeURIComponent(p.id)}/scenarios`, ko: true};
    return null;
  }
  const boutonAction = (a, petit = true) => !a ? "" : a.automatiser
    ? `<button type="button" class="qf-bouton ${petit ? "qf-petit" : ""}" data-automatiser="${esc(a.automatiser)}">${esc(a.libelle)}</button>`
    : `<a class="qf-bouton ${petit ? "qf-petit" : ""} ${a.ko ? "qf-danger" : ""}" href="${esc(a.href)}">${esc(a.libelle)}</a>`;

  document.addEventListener("click", async e => {
    const b = e.target.closest("[data-automatiser], [data-rejouer], [data-maintenir-test]");
    if (!b || b.disabled) return;
    e.preventDefault(); e.stopPropagation();
    const avant = b.textContent;
    b.disabled = true;
    try {
      if (b.dataset.automatiser !== undefined) {
        const cles = b.dataset.automatiser.split(",").filter(Boolean);
        b.textContent = "Envoi à l'agent…";
        const d = await api("/api/automatisation/lancer", {method: "POST", body: {entree: "tests", reference: cles.join(","), tests: cles, ecran: "/qaflow" + location.hash}});
        location.hash = `#automatisation/${encodeURIComponent(d.demande)}`;
        return;
      }
      if (b.dataset.rejouer !== undefined) {
        b.textContent = "Rejeu demandé…";
        await api("/api/tests-automatises/verifier", {method: "POST", body: {tests: JSON.parse(b.dataset.rejouer)}});
        b.textContent = "En file d'exécution ✓";
        return;
      }
      const commentaire = prompt("Ce qu'il faut corriger (facultatif) : l'agent reproduit l'échec, corrige le test, puis il est rejoué.", "");
      if (commentaire === null) { b.disabled = false; return; }
      b.textContent = "Maintenance…";
      await api(`/api/kanban/ticket/${encodeURIComponent(b.dataset.maintenirTest)}/maintenir`, {method: "POST", body: {commentaire}});
      b.textContent = "Maintenance lancée ✓";
    } catch (err) { b.disabled = false; b.textContent = avant; alert(err.message); }
  });

  /* ------------------------------------------------------------------ Q5 : écrans de la migration (plus aucun renvoi
     vers /plateforme) : Tests manuels et automatisés, Plans de test, Résultats et anomalies, Rapports, lecture d'un
     scénario BDD en fenêtre. Mêmes API que l'interface historique. */
  const Q5 = {manuels: null, filtreM: {q: "", module: "", sans: false, n: 200}, auto: null, sel: new Set()};

  /* Scénario BDD (Gherkin) et son jeu de données, dans une fenêtre : utilisable depuis tous les écrans. */
  /* Compte rendu d'un agent : blocs colorés (Fait en vert, À trancher en orange, Bloqué en rouge) au lieu d'un pavé de
     texte ; listes, gras et code rendus. Un compte rendu sans ces titres reste lisible (mise en forme légère). */
  const BLOCS_CR = [[/^(fait|ce qui a été fait|réalisé)/i, "qf-cr-fait", "Fait"], [/^(à trancher|ce que vous devez|à décider|à confirmer|décisions?)/i, "qf-cr-trancher", "À trancher"],
    [/^(bloqu|blocage|ce qui manque|limites?)/i, "qf-cr-bloque", "Bloqué"]];
  /* Compte rendu d'un Discovery ou d'une analyse MBT : les hypothèses du modèle du parcours se tranchent ICI, d'une icône
     (✓ c'est le comportement attendu, ✗ non) : elles ne seront plus reposées dans les cas de test proposés. */
  function hypothesesCompteRendu(h) {
    const pts = (h || {}).points || [];
    if (!pts.length) return "";
    return `<div class="qf-hypotheses qf-cr-hypotheses" data-modele="${esc(h.modele)}"><h4 style="margin:0">Hypothèses à trancher (${pts.length})
        <span class="qf-aide" tabindex="0" title="✓ : c'est bien le comportement attendu, les étapes concernées des cas de test deviennent sûres. ✗ : ce n'est pas le cas, le MBT ne le propose plus. Modifiable ensuite dans l'onglet Modèle (MBT) du parcours.">?</span>
        <a class="qf-lien" style="font-weight:normal;font-size:.85em;margin-left:8px" href="#parcours/${encodeURIComponent(h.parcours)}/mbt">voir le modèle</a></h4>
      ${pts.map(q => `<div class="qf-hypothese" data-collection="${esc(q.collection)}" data-element="${esc(q.id)}">
        <span>${esc(q.question)}${q.detail ? `<br><small class="qf-vide">${esc(q.detail)}</small>` : ""}</span>
        <span class="qf-boutons"><button type="button" class="qf-icone-ok" data-decision="valider" title="Oui, c'est le comportement attendu" aria-label="Valider : ${esc(q.question)}">✓</button>
          <button type="button" class="qf-icone-ko" data-decision="rejeter" title="Non, à éliminer" aria-label="Éliminer : ${esc(q.question)}">✗</button></span></div>`).join("")}</div>`;
  }

  function compteRendu(texte) {
    const enLigne = s => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`]+)`/g, "<code>$1</code>");
    const blocs = [];
    let cur = {cls: "", titre: "", lignes: []};
    for (const brut of String(texte || "").split(/\n/)) {
      const l = brut.trim();
      const titre = /^(?:#{1,4}\s*|\*\*)([^*#].*?)(?:\*\*)?\s*:?\s*$/.exec(l);
      const bloc = titre && BLOCS_CR.find(([re]) => re.test(titre[1].trim()));
      if (titre && (bloc || /^#{1,4}\s/.test(l))) {
        if (cur.lignes.length || cur.titre) blocs.push(cur);
        cur = {cls: bloc ? bloc[1] : "", titre: bloc ? bloc[2] : titre[1], lignes: []};
      } else if (l) cur.lignes.push(l);
    }
    blocs.push(cur);
    return blocs.filter(b => b.lignes.length || b.titre).map(b => {
      const items = b.lignes.filter(l => /^([-*•]|\d+[.)])\s/.test(l)), autres = b.lignes.filter(l => !/^([-*•]|\d+[.)])\s/.test(l));
      return `<div class="qf-cr ${b.cls}">${b.titre ? `<h4>${esc(b.titre)}</h4>` : ""}${autres.map(l => `<p>${enLigne(l)}</p>`).join("")}
        ${items.length ? `<ul>${items.map(l => `<li>${enLigne(l.replace(/^([-*•]|\d+[.)])\s+/, ""))}</li>`).join("")}</ul>` : ""}</div>`;
    }).join("");
  }

  /* Étapes du scénario avec une pastille : vert = observé ou validé, orange = à confirmer (au lieu de « (à confirmer) »
     répété dans le texte) ; les hypothèses du MBT se tranchent d'un clic, juste en dessous. */
  const etapesColorees = sc => `<ol class="qf-etapes-bdd">${sc.etapes.map(e => `<li class="${e.a_confirmer ? "qf-a-confirmer-etape" : "qf-sure"}">
      <span class="qf-pastille" title="${e.a_confirmer ? "à confirmer" : "sûr"}"></span><b>${esc(e.mot)}</b> ${esc(e.texte)}</li>`).join("")}</ol>`;
  const hypothesesMbt = (points, modele) => points.length ? `<div class="qf-hypotheses" data-modele="${esc(modele)}">
      <h4>À confirmer (${points.length})</h4>${points.map(q => `<div class="qf-hypothese" data-collection="${esc(q.collection)}" data-element="${esc(q.id)}">
        <span>${esc(q.question)}</span><span class="qf-boutons"><button type="button" class="qf-bouton qf-petit" data-decision="valider">Oui</button>
        <button type="button" class="qf-bouton qf-petit qf-secondaire" data-decision="rejeter">Non</button></span></div>`).join("")}</div>` : "";
  function htmlScenarioBdd(r) {
    const mbt = r.source === "mbt" && (r.scenarios || []).length;
    const corps = mbt ? r.scenarios.map(sc => `<h4>${esc(sc.nom)}</h4>${etapesColorees(sc)}`).join("")
      + `<p class="qf-vide"><span class="qf-pastille qf-sure-p"></span> sûr (vu pendant les runs ou validé) · <span class="qf-pastille qf-conf-p"></span> à confirmer</p>`
      + hypothesesMbt(r.a_confirmer || [], r.modele || "")
      + `<details><summary>Texte Gherkin</summary><pre class="qf-gherkin">${esc(r.gherkin || "—")}</pre></details>`
      : `<h4>Scénario BDD</h4><pre class="qf-gherkin">${esc(r.gherkin || "—")}</pre>`;
    return `${corps}
      <h4>Jeu de données (${esc(r.env)})</h4>${r.jeux.length ? r.jeux.map(j => `<div class="qf-jeu"><b class="qf-mono">${esc(j.jeu)}</b>
        <small class="qf-vide">${j.trouve ? esc(j.source) : "introuvable dans le dépôt et dans data/jdd"}</small>
        ${j.champs.length ? `<table class="qf-table-jdd"><tbody>${j.champs.map(c => `<tr><td class="qf-mono">${esc(c.champ)}</td><td>${esc(c.valeur ?? "")}</td></tr>`).join("")}</tbody></table>` : ""}</div>`).join("")
        : '<p class="qf-vide">Aucun jeu de données référencé par ce scénario.</p>'}`;
  }

  async function ouvrirScenario(cle, parcours = "") {
    let d = $("#qf-fenetre-scenario");
    if (!d) {
      d = document.createElement("dialog");
      d.id = "qf-fenetre-scenario"; d.className = "qf-apercu qf-fenetre";
      d.onclick = ev => { if (ev.target === d) d.close(); };
      document.body.appendChild(d);
    }
    d.innerHTML = `<div class="qf-apercu-tete"><b>${esc(cle)}</b><button type="button" class="qf-bouton qf-secondaire qf-petit">Fermer</button></div>
      <div class="qf-fenetre-corps"><p class="qf-vide">Chargement…</p></div>`;
    d.querySelector("button").onclick = () => d.close();
    if (!d.open) d.showModal();
    try {
      const r = await api(`/api/qaflow/scenario/${encodeURIComponent(cle)}${parcours ? "?parcours=" + encodeURIComponent(parcours) : ""}`);
      d.querySelector(".qf-apercu-tete b").innerHTML = `${lienXray(cle)} ${esc(r.titre || "")}`;
      d.querySelector(".qf-fenetre-corps").innerHTML = htmlScenarioBdd(r) + (r.statut && r.statut !== "validé"
        ? `<div class="qf-boutons" style="margin-top:10px"><button type="button" class="qf-bouton qf-petit" data-bdd-valider="${esc(cle)}">Valider le BDD</button>
           <small class="qf-vide">Statut : ${esc(r.statut)}</small></div>` : r.statut ? `<p class="qf-vide">Statut : ${esc(r.statut)}</p>` : "");
    } catch (e) { d.querySelector(".qf-fenetre-corps").innerHTML = `<p class="qf-erreur">${esc(e.message)}</p>`; }
  }

  /* ------------------------------------------------------------------ Test Design Tool
     L'éditeur BDD de la plateforme, réduit à l'essentiel : le graphe du scénario (principal en colonne, branches à droite),
     les propriétés de l'étape choisie, et les actions qui comptent (valider, automatiser, relancer l'automatisation d'un
     test modifié après son script). Le test se choisit dans la liste du parcours. Adresse : #design, #design/<clé>,
     #design/parcours/<parcours>[/<clé>]. Toutes les modifications passent par /api/bdd/<clé>/operation. */
  const MOTS_TD = {given: "Étant donné", when: "Quand", then: "Alors", and: "Et", but: "Mais"};
  const TD = {sel: null, cle: ""};
  async function ecranDesign(arg) {
    let pid = "", cle = arg || "";
    if (cle.startsWith("parcours/")) [pid, cle = ""] = cle.slice(9).split("/");
    const [cad, kws] = await Promise.all([api("/api/discovery/cadrage"), S.kwsTd ? Promise.resolve(S.kwsTd) : api("/api/studio/keywords").catch(() => [])]);
    S.kwsTd = kws;
    const parcours = cad.parcours || [];
    if (!pid && cle) pid = (parcours.find(p => (p.bdd || []).some(b => b.cle === cle)) || {}).id || "";
    const p = parcours.find(x => x.id === pid);
    const liste = p ? p.bdd || [] : parcours.flatMap(x => x.bdd || []).filter((b, i, l) => l.findIndex(y => y.cle === b.cle) === i);
    if (!cle) cle = (liste[0] || {}).cle || "";
    if (TD.cle !== cle) TD.sel = null;
    TD.cle = cle;
    const base = pid ? `#design/parcours/${encodeURIComponent(pid)}` : "#design";
    const retour = pid ? `<a class="qf-retour" href="#parcours/${encodeURIComponent(pid)}/scenarios">← ${esc(p.nom)}</a>` : `<a class="qf-retour" href="#tests">← Tests</a>`;
    if (!cle) return `${retour}<h1 class="qf-titre">Test Design Tool</h1>` + vide("Aucun test BDD pour l'instant : déroule le parcours ou garde des cas proposés par le MBT.");
    const v = await api(`/api/bdd/${encodeURIComponent(cle)}`);
    TD.vue = v;
    const m = v.scenario, cyc = v.cycle, modifie = !!(cyc && cyc.script && m.statut !== "validé");
    const origine = m.mbt ? "mbt" : String(m.source || "").startsWith("discovery") || m.session ? "discovery" : "manuel";
    const choix = `<select class="qf-champ qf-td-choix" id="qf-td-choix" aria-label="Test du parcours">${liste.map(b => `<option value="${esc(b.cle)}" ${b.cle === cle ? "selected" : ""}>${esc(
      (b.origine === "mbt" ? "MBT · " : b.origine === "discovery" ? "Discovery · " : "") + (b.titre || b.cle) + (b.statut === "validé" ? " ✓" : " (brouillon)"))}</option>`).join("")}</select>`;
    return `${retour}<div class="qf-td-tete"><h1 class="qf-titre" style="margin:0">Test Design Tool</h1>${choix}</div>
      <div class="qf-carte qf-td-bandeau" id="qf-td" data-cle="${esc(cle)}" data-base="${esc(base)}" data-modifie="${modifie ? "1" : ""}">
        <div><b>${tagOrigine(origine)}${esc(m.titre || cle)}</b><br><small class="qf-vide qf-mono">${esc(cle)}${m.jdd ? ` · jeu ${esc(m.jdd)}` : ""}${cyc && cyc.suites ? ` · ${esc(cyc.suites.join(", "))}` : ""}</small></div>
        <span class="qf-boutons">${m.statut === "validé" ? '<span class="qf-statut qf-ok">Validé</span>' : '<span class="qf-statut qf-attente">Brouillon</span>'}
          ${modifie ? '<span class="qf-statut qf-attente" title="Le BDD a changé après l\'écriture de son script">Modifié depuis l\'automatisation</span>' : cyc && cyc.script ? '<span class="qf-statut qf-ok">Automatisé</span>' : ""}
          ${m.statut !== "validé" ? `<button type="button" class="qf-bouton qf-petit" id="qf-td-valider">${modifie ? "Valider et relancer l'automatisation" : "Valider le scénario"}</button>` : ""}
          ${m.statut === "validé" && !(cyc && cyc.script) ? `<button type="button" class="qf-bouton qf-petit" id="qf-td-auto">Automatiser</button>` : ""}</span>
        <p class="qf-erreur" id="qf-td-erreur" hidden style="flex-basis:100%;margin:6px 0 0"></p></div>
      <div id="qf-td-keywords"></div>
      <div class="qf-td-grille">
        <section class="qf-carte qf-td-zone"><div class="qf-td-outils">
            <button type="button" class="qf-bouton qf-petit qf-secondaire" data-td-ajout="etape">＋ Étape</button>
            <button type="button" class="qf-bouton qf-petit qf-secondaire" data-td-ajout="assertion">✓ Assertion</button>
            <button type="button" class="qf-bouton qf-petit qf-secondaire" data-td-ajout="branche">⑂ Branche</button></div>
          <div class="qf-td-graphe" id="qf-td-graphe">${grapheTd()}</div></section>
        <aside class="qf-carte qf-td-props" id="qf-td-props">${proprietesTd()}</aside></div>
      <details class="qf-carte" style="margin-top:12px"><summary>Gherkin</summary><pre class="qf-gherkin">${esc(v.gherkin || "")}</pre></details>
      <datalist id="qf-td-kws">${kws.map(k => `<option value="${esc(k.nom)}">`).join("")}</datalist>
      <datalist id="qf-td-ecrans">${((cad.options || {}).ecrans_carte || []).map(x => `<option value="${esc(x.nom)}">`).join("")}</datalist>`;
  }

  const etapesTd = () => TD.vue.scenario.scenarios.flatMap(sc => sc.etapes.map(e => ({...e, scenario: sc})));
  const principalTd = () => TD.vue.scenario.scenarios.find(x => x.type === "principal") || TD.vue.scenario.scenarios[0];
  function marqueTd(e) {
    const r = (TD.vue.reutilisation || {})[e.id] || {};
    const kw = r.statut === "existant" ? `<span class="qf-td-pas qf-ok" title="Keyword du socle : ${esc(r.keyword || "")}">socle</span>`
      : r.statut === "proche" ? `<span class="qf-td-pas qf-attente" title="Ressemble à « ${esc(((r.proches || [])[0] || {}).keyword || "")} »">doublon ?</span>`
      : `<span class="qf-td-pas" title="${r.confirme ? "Nouveau keyword confirmé" : "Aucun keyword du dépôt : à implémenter"}">à créer</span>`;
    return `<span class="qf-td-marques">${kw}${e.a_confirmer ? '<span class="qf-td-pas qf-attente" title="Hypothèse du MBT, à confirmer">?</span>' : ""}
      ${e.ecran ? `<span class="qf-td-pas" title="Écran : ${esc(e.ecran)}">▢</span>` : ""}${e.jdd || e.variable ? `<span class="qf-td-pas" title="Donnée : ${esc(e.variable || e.jdd)}">◆</span>` : ""}
      ${e.valide ? '<span class="qf-td-ok" title="Étape validée">✓</span>' : '<span class="qf-td-ok qf-td-ko" title="À valider">·</span>'}</span>`;
  }
  function grapheTd() {
    const m = TD.vue.scenario, pr = principalTd();
    if (!pr) return vide("Scénario vide.");
    const branches = m.scenarios.filter(x => x !== pr);
    const textesP = pr.etapes.map(e => e.type + "|" + e.texte);
    const propres = sc => { let i = 0; while (i < sc.etapes.length && sc.etapes[i].type + "|" + sc.etapes[i].texte === textesP[i]) i++; return sc.etapes.slice(i); };
    const mot = e => e.mot || MOTS_TD[e.type] || "";
    return `<div class="qf-td-flux ${branches.length ? "" : "qf-td-flux-seul"}" id="qf-td-flux"><div class="qf-td-col">${pr.etapes.map((e, i) => (i ? '<div class="qf-td-lien"></div>' : "") + `
        <div class="qf-td-ligne ${TD.sel === e.id ? "qf-td-sel" : ""}" data-etape="${esc(e.id)}" tabindex="0" role="button" aria-label="Étape ${i + 1} : ${esc(mot(e))} ${esc(e.texte)}">
          <span class="qf-td-num">${i + 1}</span><div class="qf-td-pas-boite qf-td-${esc(e.type_effectif || e.type)}"><span class="qf-td-mot qf-td-m-${esc(e.type)}">${esc(mot(e))}</span>
          <span class="qf-td-texte">${esc(e.texte)}</span>${marqueTd(e)}</div></div>`).join("")}
        <button type="button" class="qf-td-ajout" data-td-fin="${esc(pr.id)}">＋ Ajouter une étape</button></div>
      <div class="qf-td-col qf-td-branches">${branches.map(sc => `<div class="qf-td-branche" data-depuis="${esc(sc.depuis || "")}">
          <div class="qf-td-titre-b ${esc(sc.type)}">${sc.type === "negatif" ? "BRANCHE NÉGATIVE" : "BRANCHE ALTERNATIVE"}
            <button type="button" class="qf-lien-bouton qf-danger" data-td-suppr-sc="${esc(sc.id)}" title="Supprimer la branche">✕</button></div>
          <small class="qf-vide">${esc(sc.nom || "")}</small>
          ${propres(sc).map((e, i) => (i ? '<div class="qf-td-lien"></div>' : "") + `<div class="qf-td-pas-boite qf-td-b ${esc(sc.type)} ${TD.sel === e.id ? "qf-td-sel" : ""}" data-etape="${esc(e.id)}" tabindex="0" role="button">
            <span class="qf-td-mot qf-td-m-${esc(e.type)}">${esc(mot(e))}</span><span class="qf-td-texte">${esc(e.texte)}</span>${marqueTd(e)}</div>`).join("")}
          <button type="button" class="qf-td-ajout" data-td-fin="${esc(sc.id)}">＋</button></div>`).join("")
        || ""}</div>
      <svg class="qf-td-svg" id="qf-td-svg"></svg></div>`;
  }
  function liensTd() {  // pointillés : étape d'origine (principal) -> première étape de la branche
    const svg = $("#qf-td-svg"), flux = $("#qf-td-flux");
    if (!svg || !flux) return;
    const fr = flux.getBoundingClientRect();
    svg.setAttribute("width", flux.scrollWidth); svg.setAttribute("height", flux.scrollHeight);
    svg.innerHTML = [...flux.querySelectorAll(".qf-td-branche")].map(b => {
      const src = b.dataset.depuis && flux.querySelector(`.qf-td-ligne[data-etape="${CSS.escape(b.dataset.depuis)}"] .qf-td-pas-boite`), dst = b.querySelector(".qf-td-pas-boite");
      if (!src || !dst) return "";
      const a = src.getBoundingClientRect(), c = dst.getBoundingClientRect();
      const x1 = a.right - fr.left, y1 = a.top + a.height / 2 - fr.top, x2 = c.left - fr.left, y2 = c.top + c.height / 2 - fr.top, xm = x1 + (x2 - x1) / 2;
      return `<path d="M${x1},${y1} H${xm} V${y2} H${x2 - 4}"/>`;
    }).join("");
  }
  function proprietesTd() {
    const e = TD.vue && etapesTd().find(x => x.id === TD.sel);
    if (!e) return `<h3 style="margin:0 0 6px">Étape</h3>${vide("Cliquer une étape du graphe pour la modifier.")}`;
    const r = (TD.vue.reutilisation || {})[e.id] || {};
    const kw = r.statut === "existant" ? `<p class="qf-vide" style="margin:4px 0"><span class="qf-statut qf-ok">Keyword réutilisé</span> ${esc(r.keyword || "")}</p>`
      : r.statut === "proche" ? `<div class="qf-td-kw-bloc"><p style="margin:0 0 4px"><span class="qf-statut qf-attente">Doublon possible</span> un keyword existant fait peut-être déjà cette action :</p>
          ${(r.proches || []).slice(0, 2).map(x => `<div class="qf-ligne"><span>${esc(x.keyword)}<br><small class="qf-vide qf-mono">${esc(x.fichier)}</small></span>
            <button type="button" class="qf-bouton qf-petit" data-td-lier="${esc(x.keyword)}">Reprendre</button></div>`).join("")}
          <button type="button" class="qf-lien-bouton" data-td-nouveau>Aucun ne convient : nouveau keyword</button></div>`
      : `<p class="qf-vide" style="margin:4px 0"><span class="qf-statut">Keyword à créer</span> ${r.confirme ? "nouveau keyword confirmé" : "aucun keyword du dépôt ne correspond"}</p>`;
    return `<h3 style="margin:0 0 8px">Étape sélectionnée</h3>
      <label class="qf-td-champ">Mot-clé<select class="qf-champ" id="qf-tdp-mot">${Object.values(MOTS_TD).map(x => `<option ${x === (e.mot || MOTS_TD[e.type]) ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label>
      <label class="qf-td-champ">Action<input class="qf-champ" id="qf-tdp-texte" list="qf-td-kws" value="${esc(e.texte)}"></label>
      ${kw}
      <label class="qf-td-champ">Écran lié<input class="qf-champ" id="qf-tdp-ecran" list="qf-td-ecrans" value="${esc(e.ecran || "")}" placeholder="—"></label>
      <label class="qf-td-champ">Donnée (JDD)<input class="qf-champ" id="qf-tdp-jdd" value="${esc(e.jdd || "")}" placeholder="—"></label>
      <label class="qf-td-champ">Résultat attendu<input class="qf-champ" id="qf-tdp-res" value="${esc(e.resultat_attendu || "")}" placeholder="—"></label>
      <div class="qf-boutons" style="margin:6px 0"><label class="qf-case"><input type="checkbox" id="qf-tdp-ass" ${e.assertion ? "checked" : ""}> Assertion</label>
        <label class="qf-case"><input type="checkbox" id="qf-tdp-val" ${e.valide ? "checked" : ""}> Étape validée</label></div>
      <div class="qf-boutons"><button type="button" class="qf-bouton qf-petit" id="qf-tdp-ok">Enregistrer</button>
        <button type="button" class="qf-bouton qf-petit qf-secondaire" data-tdp="haut" title="Monter">↑</button><button type="button" class="qf-bouton qf-petit qf-secondaire" data-tdp="bas" title="Descendre">↓</button>
        <button type="button" class="qf-bouton qf-petit qf-secondaire qf-danger" data-tdp="supprimer">Supprimer</button></div>`;
  }

  function brancherDesign() {
    const z = $("#qf-td");
    const ch = $("#qf-td-choix");
    if (!z) return;
    const cle = z.dataset.cle, base = z.dataset.base;
    if (ch) ch.onchange = () => { location.hash = `${base}/${encodeURIComponent(ch.value)}`; };
    const err = m => { const e = $("#qf-td-erreur"); e.textContent = m; e.hidden = !m; };
    const redessiner = () => { $("#qf-td-graphe").innerHTML = grapheTd(); $("#qf-td-props").innerHTML = proprietesTd(); brancherGrapheTd(); requestAnimationFrame(liensTd); };
    const op = async corps => {  // l'opération rend la vue à jour du BDD : graphe et propriétés redessinés sans recharger l'écran
      err("");
      try { TD.vue = await api(`/api/bdd/${encodeURIComponent(cle)}/operation`, {method: "POST", body: corps}); redessiner(); }
      catch (e) { err(e.message); }
    };
    const ajouter = (sid, mot, apres = "") => {
      const texte = prompt(`Nouvelle étape « ${mot} » (un keyword du socle quand il existe, sans donnée littérale) :`, "");
      if (texte && texte.trim()) op({op: "ajouter_etape", scenario: sid, mot, texte: texte.trim(), apres});
    };
    function brancherGrapheTd() {
      document.querySelectorAll("#qf-td-graphe [data-etape]").forEach(d => {
        d.onclick = () => { TD.sel = d.dataset.etape; redessiner(); };
        d.onkeydown = ev => { if (ev.key === "Enter") { TD.sel = d.dataset.etape; redessiner(); } };
      });
      document.querySelectorAll("#qf-td-graphe [data-td-fin]").forEach(b => b.onclick = () => ajouter(b.dataset.tdFin, "Et"));
      document.querySelectorAll("#qf-td-graphe [data-td-suppr-sc]").forEach(b => b.onclick = () => confirm("Supprimer cette branche ?") && op({op: "supprimer_scenario", scenario: b.dataset.tdSupprSc}));
      const e = TD.vue && etapesTd().find(x => x.id === TD.sel);
      if (!e) return;
      $("#qf-tdp-ok").onclick = () => op({op: "modifier_etape", etape: e.id, mot: $("#qf-tdp-mot").value, texte: $("#qf-tdp-texte").value.trim(), ecran: $("#qf-tdp-ecran").value.trim(),
        jdd: $("#qf-tdp-jdd").value.trim(), resultat_attendu: $("#qf-tdp-res").value.trim(), assertion: $("#qf-tdp-ass").checked, valide: $("#qf-tdp-val").checked});
      document.querySelectorAll("#qf-td-props [data-tdp]").forEach(b => b.onclick = () => {
        if (b.dataset.tdp === "supprimer") { if (confirm("Supprimer cette étape ?")) { TD.sel = null; op({op: "supprimer_etape", etape: e.id}); } return; }
        op({op: "deplacer_etape", etape: e.id, sens: b.dataset.tdp === "haut" ? -1 : 1});
      });
      document.querySelectorAll("#qf-td-props [data-td-lier]").forEach(b => b.onclick = () => op({op: "modifier_etape", etape: e.id, keyword_lie: b.dataset.tdLier}));
      const nv = document.querySelector("#qf-td-props [data-td-nouveau]");
      if (nv) nv.onclick = () => op({op: "modifier_etape", etape: e.id, keyword_nouveau: true});
    }
    document.querySelectorAll("[data-td-ajout]").forEach(b => b.onclick = () => {
      const e = etapesTd().find(x => x.id === TD.sel), pr = principalTd();
      if (b.dataset.tdAjout === "etape") return ajouter(e ? e.scenario.id : pr.id, "Et", e ? e.id : "");
      if (b.dataset.tdAjout === "assertion") return ajouter(e ? e.scenario.id : pr.id, "Alors", e ? e.id : "");
      if (!e) return err("Choisir d'abord l'étape d'où part la branche.");
      const nom = prompt("Nom de la branche négative (ex. e-mail invalide) :", "");
      if (!nom || !nom.trim()) return;
      const cond = prompt("Situation (« Et … ») :", "") || "", res = prompt("Résultat attendu (« Alors … ») :", "") || "";
      op({op: "ajouter_branche", depuis: e.id, nom: nom.trim(), type: "negatif",
        etapes: [cond.trim() && {mot: "Et", texte: cond.trim()}, res.trim() && {mot: "Alors", texte: res.trim()}].filter(Boolean)});
    });
    brancherGrapheTd();
    requestAnimationFrame(liensTd);
    const kz = $("#qf-td-keywords");
    decisionsKeywords([cle]).then(l => rendreDecisionsKeywords(kz, l, "Tranche ces étapes avant de valider le test.", afficher)).catch(() => {});
    const automatiser = async precisions => {
      const r = await api("/api/automatisation/lancer", {method: "POST", body: {entree: "tests", reference: cle, tests: [cle], executer: true, ecran: location.hash, precisions}});
      location.hash = `#automatisation/${encodeURIComponent(r.demande)}`;
    };
    const val = $("#qf-td-valider");
    if (val) val.onclick = async () => {
      err(""); val.disabled = true;
      try {
        await api(`/api/bdd/${encodeURIComponent(cle)}/operation`, {method: "POST", body: {op: "valider"}});
        if (z.dataset.modifie) await automatiser("Le scénario BDD a été modifié puis revalidé dans le Test Design Tool : mets à jour son test existant "
          + "(même suite, mêmes pages ; ne réécris que ce que le BDD a changé), revérifie par un run réel et soumets la suite en revue. Rien dans Xray.");
        else afficher();
      } catch (e) { val.disabled = false; err(e.message); }
    };
    const auto = $("#qf-td-auto");
    if (auto) auto.onclick = async () => { err(""); auto.disabled = true; try { await automatiser(""); } catch (e) { auto.disabled = false; err(e.message); } };
  }

  /* ------------------------------------------------------------------ Connaissance de l'application
     Un fil conducteur en trois étapes (cahier docs/APPLICATION_KNOWLEDGE_EVIDENCE.md) : 1. Décrire l'application
     (facultatif) ; 2. Confronter ce qui est déclaré à ce que la Discovery a observé ; 3. Fiabiliser les tests. Ce qui vient
     du profil est « déclaré » : l'agent s'en sert, l'observation confirme ou contredit, rien n'est écrasé. */
  /* Tests à fiabiliser, par parcours : case à cocher (sélection multiple), pastilles des derniers runs réels,
     progression, chemin de la suite, aperçu du scénario BDD ; une barre d'actions pour la sélection. */
  function blocAFiabiliser(items) {
    if (!items.length) return "";
    const pastilles = h => (h || []).map(s => `<span class="qf-pastille ${s === "PASS" ? "qf-p-ok" : s === "FAIL" ? "qf-p-ko" : "qf-p-autre"}" title="${esc(s)}"></span>`).join("")
      || '<small class="qf-vide">aucun run</small>';
    const reste = x => [...(x.a_reprouver || []).map(m => `à reprouver : ${m}`), x.reussites === 0 && !(x.a_reprouver || []).length ? "à rejouer : sa suite ou une page a changé depuis son dernier run" : "",
      x.runs ? `encore ${x.runs} run(s) réussi(s)` : "",
      x.valider_bdd ? "scénario à valider" : "", x.valider_suite ? "script à valider" : ""].filter(Boolean).join(" · ");
    const groupes = {};
    items.forEach((x, i) => (groupes[x.parcours] = groupes[x.parcours] || []).push([x, i]));
    return `<div class="qf-fiab">
      <div class="qf-tache-tete"><h4 style="margin:0">À fiabiliser <span class="qf-statut">${items.length}</span></h4>
        <span class="qf-boutons" id="qf-fiab-actions"><small class="qf-vide" id="qf-fiab-sel">0 sélectionné</small>
          <button type="button" class="qf-bouton qf-petit" id="qf-fiab-runs" data-headless="1" disabled title="Runs manquants, navigateur sans écran (plus rapide)">Lancer sans écran</button>
          <button type="button" class="qf-bouton qf-petit qf-secondaire" id="qf-fiab-runs-ecran" data-headless="0" disabled title="Runs manquants, navigateur visible">Avec écran</button>
          <button type="button" class="qf-bouton qf-petit qf-secondaire" id="qf-fiab-valider" disabled>Valider les scripts</button></span></div>
      <p class="qf-erreur" id="qf-fiab-erreur" hidden></p>
      ${Object.entries(groupes).map(([parcours, l]) => `<div class="qf-fiab-groupe">
        <label class="qf-fiab-parcours"><input type="checkbox" data-fiab-groupe> <b>${esc(parcours)}</b> <small class="qf-vide">${l.length} test(s)</small></label>
        ${l.map(([x, i]) => `<div class="qf-fiab-ligne">
          <div class="qf-fiab-tete"><input type="checkbox" data-fiab="${i}" aria-label="Sélectionner">
            <a href="#design/${encodeURIComponent(x.cle)}" class="qf-fiab-titre">${esc(x.titre || x.cle)}</a>
            <span class="qf-fiab-pastilles">${pastilles(x.historique)}</span>
            <span class="qf-statut ${x.runs ? "" : "qf-ok"}">${x.reussites}/${x.runs_requis}</span></div>
          <div class="qf-fiab-info"><small class="qf-vide">${esc(reste(x))}</small>
            ${x.suites.map(s => `<code class="qf-fiab-suite">${esc(s)}</code>`).join(" ")}</div>
          ${x.etapes.length ? `<details class="qf-fiab-bdd"><summary>Aperçu du BDD</summary><pre class="qf-gherkin qf-gherkin-colore"><span class="qf-gk-cle">Scénario:</span> <span class="qf-gk-titre">${esc(x.titre)}</span>\n  ${x.etapes.map(e => `<span class="qf-gk-mot">${esc(e.mot)}</span> ${esc(e.texte)}`).join("\n  ")}</pre></details>` : ""}
        </div>`).join("")}</div>`).join("")}
      <p class="qf-vide">Pastilles : derniers runs réels (vert réussi, rouge échec). Valide un script quand ses runs ont réussi : une validation avant les runs n'est pas une preuve.</p></div>`;
  }

  /* Tableau de la connaissance : une ligne par règle ou fait (profil, US, Discovery), rangée par module et écran, avec
     son type, son statut (attendu / observé / supposé ; prouvé se calcule), ses vérifications et leurs preuves. Le texte
     d'origine est affiché tel quel. Écarts en tête. Une ligne s'ajoute ou s'importe (.csv, .xlsx) au même format. */
  const STATUT_CN = {"prouvé": "qf-ok", "validé": "qf-valide", "observé": "qf-info", "attendu": "", "supposé": "qf-attente"};
  // Encadré « remplir hors de l'atelier » : télécharger le modèle → le remplir → l'importer (profil et règles)
  // replié par défaut : la saisie directe dans QAFlow reste le chemin principal, le fichier est une option
  const encadreFichier = (titre, aide, telecharger, remplir, importer) => `<details class="qf-cn-fichiers">
      <summary class="qf-cn-fichiers-tete"><b>${esc(titre)}</b> <span class="qf-vide">(optionnel)</span></summary>
      <p class="qf-vide" style="margin:8px 0 10px">${esc(aide)}</p>
      <ol class="qf-cn-pas">
        <li><span class="qf-cn-pas-n">1</span><span class="qf-cn-pas-c">${telecharger}</span></li>
        <li><span class="qf-cn-pas-n">2</span><span class="qf-cn-pas-c">${esc(remplir)}</span></li>
        <li><span class="qf-cn-pas-n">3</span><span class="qf-cn-pas-c">${importer}</span></li>
      </ol></details>`;
  const CN_FILTRE = {q: "", module: "", ecran: "", statut: "", type: ""};
  // écrans proposés au filtre : ceux des règles du module choisi (tous sans module) ; « transverse » = règle sans écran
  const ecransRegles = (regles, module) => [...new Set(regles.filter(r => !module || r.module === module)
    .map(r => r.ecran || "transverse"))].sort((a, b) => a === "transverse" ? 1 : b === "transverse" ? -1 : a.localeCompare(b, "fr"));
  // énoncés presque identiques à une règle existante (texte retouché dans un fichier = nouvelle règle) : signalés, jamais fusionnés
  const texteProches = proches => (proches || []).length
    ? `\n⚠ ${proches.length} règle(s) presque identique(s) à une règle existante : garde l'une ou l'autre dans l'onglet 2.\n`
      + proches.slice(0, 5).map(x => `  « ${x.nouvelle} »\n    ressemble à « ${x.existante} »`).join("\n")
    : "";
  function tableRegles(R) {
    const l = R.regles || [];
    const pill = s => `<span class="qf-statut ${STATUT_CN[s] || ""}">${esc(s)}</span>`;
    const resumeV = r => !r.verifications.length ? '<span class="qf-ts-non">à découper</span>'
      : `${r.verifications.filter(v => v.statut_affiche === "prouvé").length}/${r.verifications.length} prouvée(s)`
        + (r.verifications.some(v => (v.proposes || []).length) ? '<br><span class="qf-cn-propose-n">liens à confirmer</span>' : "");
    const opts = (k, lib, vals) => `<select class="qf-ts-filtre" data-cn-filtre="${k}" aria-label="Filtrer : ${lib}"><option value="">${lib}</option>
      ${vals.map(x => `<option ${CN_FILTRE[k] === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>`;
    const scen = R.scenarios || [];
    return `<div class="qf-cn-regles">
      ${encadreFichier("Ajouter les règles d'un parcours depuis Excel", "Un tableau par parcours : l'import ajoute les règles, sans doublon et sans rien effacer.",
        `<a class="qf-bouton qf-petit" href="/api/connaissance/modele/regles" download>Télécharger le modèle Excel</a>
         <a class="qf-lien" href="/api/connaissance/modele/regles-csv" download>ou CSV</a>`,
        "Remplis l'onglet « Règles » (l'onglet « Guide » explique chaque colonne).",
        `<label class="qf-bouton qf-petit qf-secondaire" style="cursor:pointer;white-space:nowrap">Importer le tableau<input type="file" id="qf-cn-tableau" accept=".csv,.xlsx" hidden></label>`)}
      <div class="qf-tache-tete"><p class="qf-vide" style="margin:0">Le texte d'origine reste la référence. L'IA découpe chaque règle en vérifications et les rapproche
        de l'observation (analyse MBT d'un parcours) ; une vérification est <b>prouvée</b> quand un scénario qui lui est lié est fiabilisé.</p>
        <span class="qf-boutons" style="flex-wrap:nowrap"><button type="button" class="qf-bouton qf-petit qf-secondaire" id="qf-cn-liens" style="white-space:nowrap"
            title="Propose, pour chaque scénario, les vérifications qu'il couvre (message vérifié, donnée déclenchante). Tu confirmes ensuite chaque lien : seul un lien confirmé compte pour « prouvé ».">Proposer les liens avec les scénarios</button></span></div>
      ${l.length ? `<div class="qf-cn-valider-barre" id="qf-cn-valider-barre">
          <label class="qf-case"><input type="checkbox" id="qf-cn-tout-a-valider"> Cocher les règles à valider <span class="qf-statut qf-attente">${l.filter(r => r.a_valider).length}</span></label>
          <span class="qf-vide" id="qf-cn-sel-n">0 sélectionnée</span>
          <button type="button" class="qf-bouton qf-petit" id="qf-cn-valider" disabled title="Tu les as vues fonctionner : validées sans attendre un run (« prouvé » reste réservé aux tests fiabilisés)">✓ Valider la sélection</button>
          <button type="button" class="qf-bouton qf-petit qf-secondaire" id="qf-cn-devalider" disabled>Retirer la validation</button>
          <span class="qf-cn-legende"><i class="qf-cn-l-a-valider"></i>à valider <i class="qf-cn-l-valide"></i>validée <i class="qf-cn-l-prouve"></i>prouvée <i class="qf-cn-l-ecart"></i>écart</span></div>
        <div class="qf-ts-defile"><table class="qf-ts qf-cn-table">
        <thead><tr><th class="qf-cn-sel"><span class="qf-sr">Sélection</span></th><th>${opts("module", "Module", R.modules || [])}</th><th>${opts("ecran", "Écran", ecransRegles(l, CN_FILTRE.module))}</th><th>${opts("type", "Type", R.types || [])}</th>
          <th><input type="search" class="qf-champ qf-ts-recherche" data-cn-filtre="q" placeholder="Énoncé… (rechercher)" value="${esc(CN_FILTRE.q)}"></th>
          <th>${opts("statut", "Statut", R.statuts || [])}</th><th>Vérif.</th><th></th></tr></thead>
        ${l.map((r, i) => `<tbody data-cn-regle="${i}" data-q="${esc((r.texte + " " + r.ecran + " " + r.module).toLowerCase())}" data-module="${esc(r.module)}" data-ecran="${esc(r.ecran || "transverse")}"
            data-statut="${esc(r.statut_affiche)}" data-type="${esc(r.type)}" class="qf-cn-r-${r.ecarts.length ? "ecart" : r.statut_affiche === "prouvé" ? "prouve" : r.statut_affiche === "validé" ? "valide" : r.a_valider ? "a-valider" : "autre"}"><tr class="${r.ecarts.length ? "qf-ts-ko" : ""}">
          <td class="qf-cn-sel">${r.statut_affiche === "prouvé" ? "" : `<input type="checkbox" class="qf-cn-cocher-regle" value="${i}" data-a-valider="${r.a_valider ? 1 : ""}" aria-label="Sélectionner cette règle">`}</td>
          <td>${esc(r.module) || '<span class="qf-ts-non">—</span>'}</td><td>${esc(r.ecran) || '<span class="qf-ts-non">transverse</span>'}</td>
          <td><small>${esc(r.type)}</small></td>
          <td class="qf-cn-enonce"><button type="button" class="qf-lien-bouton qf-cn-deplier" data-cn-deplier="${i}" aria-expanded="false">▸</button> ${esc(r.texte)}
            <br><small class="qf-vide">${esc(r.source)}${r.element ? ` · élément : ${esc(r.element)}` : ""}</small>${(r.aussi || []).length
              ? `<br><small class="qf-vide" title="${esc(r.aussi.map(a => `${a.texte} (${a.source})`).join("\n"))}">aussi proposée par ${esc([...new Set(r.aussi.map(a => a.source.split(" ")[0]))].join(", "))} (${r.aussi.length})</small>` : ""}${r.ecarts.length ? `<br><small class="qf-ko-texte">écart : ${esc(r.ecarts.join(" · "))}</small>` : ""}</td>
          <td>${pill(r.statut_affiche)}${r.validation_qa ? `<br><small class="qf-vide">par ${esc(r.validation_qa.par)} · ${esc(date(r.validation_qa.date))}</small>` : ""}${r.a_revalider ? '<br><small class="qf-ko-texte">énoncé modifié : à revalider</small>' : ""}</td><td><small>${resumeV(r)}</small></td>
          <td><button type="button" class="qf-lien-bouton qf-cn-signaler" data-cn-signaler="${i}" title="Ça ressemble à un bug : l'envoyer dans le menu Alertes">⚠</button>
            ${r.origine === "profil" ? `<details class="qf-ts-plus"><summary title="Autres actions">⋯</summary><div class="qf-ts-menu">
            <button type="button" class="qf-lien-bouton" data-cn-modifier="${i}">Modifier</button>
            <button type="button" class="qf-lien-bouton qf-danger" data-cn-supprimer="${i}">Retirer</button></div></details>` : ""}</td></tr>
          <tr class="qf-ts-detail"><td colspan="8"><div class="qf-cn-verifs" hidden>
            ${r.verifications.length ? r.verifications.map(v => `<div class="qf-cn-verif">${pill(v.statut_affiche)} <b>${esc(v.texte)}</b>
              ${v.preuve ? `<br><small class="qf-vide">preuve : ${esc(v.preuve)}</small>` : ""}${(v.donnees || []).length ? `<br><small class="qf-vide">données : ${esc(v.donnees.join(", "))}</small>` : ""}${v.ecart ? `<br><small class="qf-ko-texte">écart : ${esc(v.ecart)}</small>` : ""}
              <div class="qf-cn-scen">${v.scenarios.map(s => `<a class="qf-tag-origine" href="#design/${encodeURIComponent(s.cle)}" title="${esc(s.niveau)}">${esc(s.titre)} · ${esc(s.niveau)}</a>`).join(" ")}
                ${(v.proposes || []).map(s => `<span class="qf-cn-propose" title="Lien proposé par l'agent : il ne compte pour la preuve qu'une fois confirmé">proposé : <a href="#design/${encodeURIComponent(s.cle)}">${esc(s.titre)}</a> · ${esc(s.niveau)}
                  <button type="button" class="qf-lien-bouton" data-cn-confirmer="${i}|${esc(v.id)}|${esc(s.cle)}">✓ confirmer</button>
                  <button type="button" class="qf-lien-bouton qf-danger" data-cn-ecarter="${i}|${esc(v.id)}|${esc(s.cle)}" title="Ce scénario ne vérifie pas ce point">✕</button></span>`).join(" ")}
                <select class="qf-champ" data-cn-lier="${i}|${esc(v.id)}" aria-label="Lier un scénario"><option value="">＋ lier un scénario…</option>
                  ${scen.filter(s => !v.scenarios.some(x => x.cle === s.cle)).map(s => `<option value="${esc(s.cle)}">${esc(s.titre)}</option>`).join("")}</select></div></div>`).join("")
              : '<p class="qf-vide">Pas encore découpée en vérifications : lance l\'analyse MBT d\'un parcours qui passe par cet écran (l\'agent la découpe et la rapproche de l\'observation).</p>'}
          </div></td></tr></tbody>`).join("")}</table><p class="qf-vide" id="qf-cn-aucune" hidden>Aucune règle ne correspond au filtre.</p><div class="qf-pager" data-pager="regles"></div></div>`
        : '<p class="qf-vide">Aucune règle pour l\'instant : ajoute-en une ou importe ton tableau existant.</p>'}
      ${blocCollerRegles()}
      <form class="qf-cn-ajout" id="qf-cn-ajout"><input type="hidden" name="id">
        <input class="qf-champ" name="module" list="qf-cn-modules" placeholder="Module" aria-label="Module">
        <input class="qf-champ" name="ecran" list="qf-cn-ecrans-l" placeholder="Écran (facultatif)" aria-label="Écran">
        <select class="qf-champ" name="type" aria-label="Type">${(R.types || []).map(x => `<option>${esc(x)}</option>`).join("")}</select>
        <input class="qf-champ" name="texte" placeholder="Énoncé, tel qu'il est écrit dans la règle d'origine" aria-label="Énoncé" required>
        <input class="qf-champ" name="element" placeholder="Élément ou repère" aria-label="Élément ou repère">
        <input class="qf-champ" name="source" placeholder="Source (ex. US, spécification)" aria-label="Source">
        <button class="qf-bouton qf-petit">Ajouter</button></form>
      <datalist id="qf-cn-modules">${(R.modules || []).map(m => `<option value="${esc(m)}">`).join("")}</datalist>
      <datalist id="qf-cn-ecrans-l">${(R.ecrans || []).map(m => `<option value="${esc(m)}">`).join("")}</datalist>
      <p class="qf-erreur" id="qf-cn-regles-erreur" hidden></p></div>`;
  }
  function filtrerRegles() {
    const q = CN_FILTRE.q.trim().toLowerCase();
    // la liste des écrans suit le module choisi ; un écran absent du module est oublié
    const selE = document.querySelector('select[data-cn-filtre="ecran"]');
    if (selE) {
      const vals = ecransRegles((S.regles || {}).regles || [], CN_FILTRE.module);
      if (!vals.includes(CN_FILTRE.ecran)) CN_FILTRE.ecran = "";
      selE.innerHTML = `<option value="">Écran</option>` + vals.map(x => `<option ${CN_FILTRE.ecran === x ? "selected" : ""}>${esc(x)}</option>`).join("");
    }
    let n = 0;
    document.querySelectorAll("tbody[data-cn-regle]").forEach(b => {
      const ok = (!q || b.dataset.q.includes(q)) && (!CN_FILTRE.module || b.dataset.module === CN_FILTRE.module)
        && (!CN_FILTRE.ecran || b.dataset.ecran === CN_FILTRE.ecran)
        && (!CN_FILTRE.statut || b.dataset.statut === CN_FILTRE.statut) && (!CN_FILTRE.type || b.dataset.type === CN_FILTRE.type);
      b.dataset.filtre = ok ? "1" : "0"; n += ok;
    });
    const v = $("#qf-cn-aucune"); if (v) v.hidden = n > 0;
    PAGE.regles = 0;
    paginer("regles");
    document.querySelectorAll("[data-cn-filtre]").forEach(c => c.classList.toggle("qf-ts-actif", !!CN_FILTRE[c.dataset.cnFiltre]));
  }
  document.addEventListener("input", e => {
    const c = e.target.closest("[data-cn-filtre]");
    if (!c) return;
    CN_FILTRE[c.dataset.cnFiltre] = c.value;
    filtrerRegles();
  });
  function brancherRegles() {
    const R = S.regles || {regles: []}, errR = m => { const e = $("#qf-cn-regles-erreur"); if (e) { e.textContent = m; e.hidden = !m; } };
    filtrerRegles();
    // validation rapide par la QA : cocher (une à une, ou toutes les règles à valider visibles), puis valider d'un clic
    // une règle filtrée ou sur une autre page n'est ni cochée en masse ni validée : la QA ne valide que ce qu'elle voit
    const visible = c => { const t = c.closest("tbody"); return t.dataset.filtre !== "0" && !t.hidden; };
    const cases = () => [...document.querySelectorAll(".qf-cn-cocher-regle")];
    const choisies = () => cases().filter(c => c.checked && visible(c));
    const majSel = () => {
      const n = choisies().length, ns = $("#qf-cn-sel-n");
      if (ns) ns.textContent = `${n} sélectionnée${n > 1 ? "s" : ""}`;
      ["#qf-cn-valider", "#qf-cn-devalider"].forEach(s => { const b = $(s); if (b) b.disabled = !n; });
    };
    cases().forEach(c => c.onchange = majSel);
    const tout = $("#qf-cn-tout-a-valider");
    if (tout) tout.onchange = () => {
      cases().forEach(c => { if (c.dataset.aValider && visible(c)) c.checked = tout.checked; });
      majSel();
    };
    const decider = valider => async () => {
      const ids = choisies().map(c => R.regles[Number(c.value)].id);
      if (!ids.length) return;
      try { await api("/api/connaissance/regle", {method: "POST", body: {operation: "valider", ids, valider}}); afficher(); }
      catch (e2) { errR(e2.message); }
    };
    document.querySelectorAll("[data-cn-signaler]").forEach(b => b.onclick = async () => {
      const r = R.regles[Number(b.dataset.cnSignaler)];
      const detail = prompt(`Ce qui paraît anormal (valeur vue contre valeur attendue) :\n\n« ${r.texte} »`, "");
      if (detail === null) return;
      try {
        await api("/api/qaflow/alertes/signaler", {method: "POST", body: {titre: r.texte, detail, ecran: r.ecran, regle: r.id}});
        b.textContent = "⚠ signalée"; b.disabled = true; majCompteurAlertes(true);
      } catch (e2) { errR(e2.message); }
    });
    const bv = $("#qf-cn-valider"), bd = $("#qf-cn-devalider");
    if (bv) bv.onclick = decider(true);
    if (bd) bd.onclick = decider(false);
    const bl = $("#qf-cn-liens");
    if (bl) bl.onclick = async () => {
      bl.disabled = true;
      try {
        const r = await api("/api/connaissance/liens/proposer", {method: "POST"});
        alert(r.proposes ? `${r.proposes} lien(s) proposé(s) : ouvre une règle (▸) et confirme ceux qui sont justes.` : "Aucun nouveau lien à proposer.");
        afficher();
      } catch (e) { bl.disabled = false; errR(e.message); }
    };
    document.querySelectorAll("[data-cn-deplier]").forEach(b => b.onclick = () => {
      const z = b.closest("tbody").querySelector(".qf-cn-verifs");
      z.hidden = !z.hidden; b.textContent = z.hidden ? "▸" : "▾"; b.setAttribute("aria-expanded", String(!z.hidden));
    });
    const f = $("#qf-cn-ajout");
    if (f) f.onsubmit = async e => {
      e.preventDefault(); errR("");
      const regle = Object.fromEntries(["id", "module", "ecran", "type", "texte", "element", "source"].map(k => [k, f[k].value.trim()]));
      try { await api("/api/connaissance/regle", {method: "POST", body: {operation: "enregistrer", regle}}); afficher(); }
      catch (e2) { errR(e2.message); }
    };
    document.querySelectorAll("[data-cn-modifier]").forEach(b => b.onclick = () => {
      const r = R.regles[Number(b.dataset.cnModifier)];
      ["id", "module", "ecran", "type", "texte", "element", "source"].forEach(k => { f[k].value = r[k] || ""; });
      f.querySelector("button").textContent = "Enregistrer la modification";
      f.scrollIntoView({block: "center"}); f.texte.focus();
    });
    document.querySelectorAll("[data-cn-supprimer]").forEach(b => b.onclick = async () => {
      const r = R.regles[Number(b.dataset.cnSupprimer)];
      if (!confirm(`Retirer cette règle du profil (et ses vérifications) ?\n\n« ${r.texte} »`)) return;
      try { await api("/api/connaissance/regle", {method: "POST", body: {operation: "supprimer", id: r.id}}); afficher(); }
      catch (e2) { errR(e2.message); }
    });
    document.querySelectorAll("[data-cn-confirmer], [data-cn-ecarter]").forEach(b => b.onclick = async () => {  // le QA tranche le lien proposé
      const [i, vid, cle] = (b.dataset.cnConfirmer || b.dataset.cnEcarter).split("|"), r = R.regles[Number(i)];
      try { await api("/api/connaissance/regle", {method: "POST", body: {operation: "lier", regle_id: r.id, verification: vid, cle, lier: !!b.dataset.cnConfirmer}}); afficher(); }
      catch (e2) { errR(e2.message); }
    });
    document.querySelectorAll("[data-cn-lier]").forEach(s => s.onchange = async () => {
      if (!s.value) return;
      const [i, vid] = s.dataset.cnLier.split("|"), r = R.regles[Number(i)];
      try { await api("/api/connaissance/regle", {method: "POST", body: {operation: "lier", regle_id: r.id, verification: vid, cle: s.value}}); afficher(); }
      catch (e2) { errR(e2.message); }
    });
    const imp = $("#qf-cn-tableau");
    if (imp) imp.onchange = async ev => {
      const fichier = ev.target.files[0];
      if (!fichier) return;
      errR("");
      try {
        const octets = new Uint8Array(await fichier.arrayBuffer());
        let bin = ""; for (let k = 0; k < octets.length; k += 0x8000) bin += String.fromCharCode.apply(null, octets.subarray(k, k + 0x8000));
        const brut = await api("/api/connaissance/importer", {method: "POST", body: {nom: fichier.name, base64: btoa(bin)}});
        const r = brut.classeur ? (brut.classeur.regles || {ajoutees: 0, ignorees: 0}) : brut;  // classeur complet importé ici aussi
        alert(`${r.ajoutees} règle(s) ajoutée(s)${r.ignorees ? `, ${r.ignorees} ignorée(s) (déjà présentes ou vides)` : ""}.`
          + (brut.classeur ? "\nClasseur complet : écrans, données et parcours ont aussi été ajoutés ou complétés." : "")
          + texteProches(r.proches));
        afficher();
      } catch (e2) { errR(e2.message); }
    };
  }

  /* Saisie en masse, côté interface : coller une liste d'écrans ou de règles (depuis un tableur), et reprendre les écrans
     déjà observés. Rien n'est enregistré sans « Enregistrer le profil » (écrans) ou sans l'import (règles). */
  /* Zone « coller depuis un tableur » : les colonnes attendues en en-tête, une zone large en police fixe (les tabulations
     d'Excel restent alignées), et l'aperçu en direct du nombre de lignes reconnues. */
  function zoneColler(id, colonnes, exemple, quoi, libelle) {
    return `<div class="qf-cn-zone-coller">
      <p class="qf-vide">Copie les lignes dans Excel (sans la ligne de titres) et colle-les ici : une ligne par ${quoi}. Colonnes, dans cet ordre
        (séparées par une tabulation, ou par « ; ») :</p>
      <div class="qf-cn-colonnes">${colonnes.map((c, i) => `<span><b>${i + 1}</b> ${esc(c)}</span>`).join("")}</div>
      <textarea id="${id}" class="qf-champ qf-cn-texte-coller" rows="8" spellcheck="false" placeholder="${esc(exemple)}" aria-label="${esc(libelle)}"
        data-apercu-colonnes="${colonnes.length}" data-apercu-quoi="${esc(quoi)}"></textarea>
      <p class="qf-vide qf-cn-apercu" data-apercu-de="${id}" role="status">Rien de collé pour l'instant.</p></div>`;
  }
  // Lignes collées depuis un tableur -> cellules. La ligne n'est PAS rognée avant le découpage : une première cellule vide
  // (ligne qui commence par une tabulation) doit rester vide, sinon toutes les colonnes se décaleraient.
  const decouperCollage = texte => String(texte || "").split(/\r?\n/).filter(l => l.trim())
    .map(l => (l.includes("\t") ? l.split("\t") : l.split(";")).map(x => x.trim()));
  function brancherApercus() {  // « 3 écrans reconnus · 1 ligne sans nom ignorée » pendant la saisie
    document.querySelectorAll("[data-apercu-colonnes]").forEach(t => {
      const sortie = document.querySelector(`[data-apercu-de="${t.id}"]`);
      if (!sortie) return;
      t.oninput = () => {
        const cols = decouperCollage(t.value), lignes = cols;
        if (!lignes.length) { sortie.textContent = "Rien de collé pour l'instant."; return; }
        const quoi = t.dataset.apercuQuoi, max = +t.dataset.apercuColonnes;
        const vides = cols.filter(c => !(quoi === "règle" ? c[3] : c[0])).length;  // sans nom (écran) ou sans énoncé (règle)
        const trop = cols.filter(c => c.length > max).length;
        sortie.textContent = `${lignes.length - vides} ${quoi}(s) ${quoi === "règle" ? "reconnue(s)" : "reconnu(s)"}`
          + (vides ? ` · ${vides} ligne(s) sans ${quoi === "règle" ? "énoncé" : "nom"}, ignorée(s)` : "")
          + (trop ? ` · ${trop} ligne(s) avec plus de ${max} colonnes : vérifie le séparateur` : "");
      };
    });
  }
  function blocCollerEcrans(c) {
    const nv = (c && c.nouveaux) || [];
    S.observesCn = nv;
    return `<details class="qf-cn-coller"><summary>＋ Ajouter en masse : coller une liste d'écrans (depuis un tableur)</summary>
      ${zoneColler("qf-cn-coller-ecrans", ["Nom", "Adresse ou activité", "Repère visible", "Titre attendu", "Module"],
        "Panier\t/cart\tMon panier\tPanier\tAchat\nPaiement\t/checkout\tPayer maintenant\tPaiement\tAchat", "écran", "Liste d'écrans à coller")}
      <div class="qf-boutons"><button type="button" class="qf-bouton qf-petit qf-secondaire" id="qf-cn-coller-go">Ajouter ces écrans</button><span class="qf-vide" id="qf-cn-coller-ok" role="status"></span></div></details>
      ${nv.length ? `<details class="qf-cn-coller"><summary>＋ Écrans déjà observés, pas encore dans le profil <span class="qf-statut">${nv.length}</span></summary>
        <p class="qf-vide">Vus pendant une découverte : coche ceux qui sont des écrans attendus.</p>
        <div class="qf-cn-observes">${nv.map((e, i) => `<label class="qf-ligne qf-case"><span><input type="checkbox" data-observe="${i}" checked> <b>${esc(e.nom || e.titre)}</b> <small class="qf-vide">${esc(e.titre)}${e.module ? " · " + esc(e.module) : ""}</small></span></label>`).join("")}</div>
        <div class="qf-boutons"><button type="button" class="qf-bouton qf-petit qf-secondaire" id="qf-cn-ajouter-observes">Ajouter les écrans cochés</button><span class="qf-vide" id="qf-cn-observes-ok" role="status"></span></div></details>` : ""}`;
  }
  function blocCollerRegles() {
    return `<details class="qf-cn-coller"><summary>＋ Ajouter en masse : coller des règles (depuis un tableur)</summary>
      ${zoneColler("qf-cn-coller-regles", ["Module", "Écran", "Type", "Énoncé", "Élément ou repère", "Source"],
        "Panier\tPanier\trègle\tLe panier affiche le total\ttotal\tUS-12", "règle", "Liste de règles à coller")}
      <div class="qf-boutons"><button type="button" class="qf-bouton qf-petit qf-secondaire" id="qf-cn-coller-regles-go">Importer ces règles</button><span class="qf-vide" id="qf-cn-coller-regles-ok" role="status"></span></div></details>`;
  }
  function brancherColler() {
    const z = document.getElementById("qf-cn-ecrans");
    const dire = (id, msg) => { const o = document.getElementById(id); if (o) o.textContent = msg; };
    const ajouter = lignes => {
      if (!z || !lignes.length) return 0;
      z.querySelectorAll("[data-ecran-profil]").forEach(l => { if (!l.querySelector('[data-k="nom"]').value.trim()) l.remove(); });  // ligne vide de départ
      z.insertAdjacentHTML("beforeend", lignes.map(S.ligneEcranCn).join(""));
      z.querySelectorAll("[data-retirer-ligne]").forEach(b => b.onclick = () => { b.closest(".qf-cn-ligne").remove(); paginer("ecrans"); });
      PAGE.ecrans = 1e9; paginer("ecrans");
      return lignes.length;
    };
    brancherApercus();
    const go = document.getElementById("qf-cn-coller-go");
    if (go) go.onclick = () => {
      const lignes = decouperCollage(document.getElementById("qf-cn-coller-ecrans").value).map(c => {
        const [nom = "", url = "", repere = "", titre = "", module = ""] = c;
        return {nom, url, repere, titre, module};
      }).filter(x => x.nom);
      const n = ajouter(lignes);
      dire("qf-cn-coller-ok", n ? `${n} écran(s) ajouté(s) : enregistre le profil pour les garder.` : "Rien à ajouter : une ligne par écran, avec au moins le nom.");
      if (n) { const t = document.getElementById("qf-cn-coller-ecrans"); t.value = ""; t.dispatchEvent(new Event("input")); }
    };
    const obs = document.getElementById("qf-cn-ajouter-observes");
    if (obs) obs.onclick = () => {
      const choisis = [...document.querySelectorAll("[data-observe]:checked")].map(b => S.observesCn[+b.dataset.observe]).filter(Boolean);
      const n = ajouter(choisis.map(e => ({nom: e.nom || e.titre, url: "", repere: "", titre: e.titre || "", module: e.module || ""})));
      dire("qf-cn-observes-ok", n ? `${n} écran(s) ajouté(s) : enregistre le profil pour les garder.` : "Coche au moins un écran.");
      if (n) document.querySelectorAll("[data-observe]:checked").forEach(b => b.closest("label").remove());
    };
    const filtre = document.getElementById("qf-cn-filtre-ecrans");
    if (filtre) {
      filtre.onkeydown = e => { if (e.key === "Enter") e.preventDefault(); };  // Entrée ne doit pas envoyer le formulaire
      filtre.oninput = () => {
        const q = filtre.value.trim().toLowerCase();
        if (z) z.querySelectorAll("[data-ecran-profil]").forEach(l => { l.dataset.filtre = !q || (l.querySelector('[data-k="nom"]').value || "").toLowerCase().includes(q) ? "1" : "0"; });
        PAGE.ecrans = 0;
        paginer("ecrans");
      };
    }
    if (z) z.onkeydown = e => {  // Entrée sur une ligne : une ligne vide juste en dessous, prête à saisir
      if (e.key !== "Enter" || !e.target.matches("[data-k]")) return;
      const l = e.target.closest("[data-ecran-profil]");
      if (!l) return;
      e.preventDefault();
      const tampon = document.createElement("div");
      tampon.innerHTML = S.ligneEcranCn({}).trim();
      const nouvelle = tampon.firstElementChild;
      nouvelle.classList.remove("qf-compact");
      l.after(nouvelle);
      nouvelle.querySelector('[data-k="nom"]').focus();
      z.querySelectorAll("[data-retirer-ligne]").forEach(b => b.onclick = () => b.closest(".qf-cn-ligne").remove());
    };
    const sup = document.getElementById("qf-cn-supprimer-ecrans");
    if (sup) sup.onclick = () => {
      const n = z ? z.querySelectorAll("[data-ecran-profil] .qf-cn-cocher:checked").length : 0;
      if (!n) return dire("qf-cn-coller-ok", "Coche les écrans à retirer.");
      if (!confirm(`Retirer ${n} écran(s) de la liste ? Rien n'est enregistré avant « Enregistrer le profil ».`)) return;
      z.querySelectorAll("[data-ecran-profil]").forEach(l => { if (l.querySelector(".qf-cn-cocher:checked")) l.remove(); });
      paginer("ecrans");
      dire("qf-cn-coller-ok", `${n} écran(s) retiré(s) de la liste.`);
    };
    const rgo = document.getElementById("qf-cn-coller-regles-go");
    if (rgo) rgo.onclick = async () => {
      const lignes = decouperCollage(document.getElementById("qf-cn-coller-regles").value).filter(c => (c[3] || "").length);
      if (!lignes.length) return dire("qf-cn-coller-regles-ok", "Rien à importer : une ligne par règle, avec l'énoncé.");
      const q = v => `"${String(v || "").replace(/"/g, '""')}"`;
      const csv = ["module;écran;type;énoncé;élément ou repère;source", ...lignes.map(c => [c[0], c[1], c[2], c[3], c[4], c[5]].map(q).join(";"))].join("\n");
      const bin = Array.from(new TextEncoder().encode(csv), b => String.fromCharCode(b)).join("");
      try {
        const r = await api("/api/connaissance/importer", {method: "POST", body: {nom: "regles-collees.csv", base64: btoa(bin)}});
        dire("qf-cn-coller-regles-ok", `${(r && (r.ajoutees ?? r.importees)) ?? lignes.length} règle(s) importée(s).`);
        afficher();
      } catch (err) { dire("qf-cn-coller-regles-ok", err.message); }
    };
  }

  /* Lignes compactes et pagination de la connaissance : les lignes restent toutes dans la page (l'enregistrement les
     lit toutes), seules celles de la page courante s'affichent ; un filtre marque les lignes (data-filtre="0"). */
  const resumeEcran = x => `<b>${esc(x.nom || "(sans nom)")}</b>${x.module ? ` <span class="qf-statut">${esc(x.module)}</span>` : ""}
    <small class="qf-vide">${esc([x.url || x.activite, x.titre, x.repere].filter(Boolean).join(" · "))}</small>`;
  const resumeDonnee = x => `<b class="qf-mono">${esc(x.cle || "(sans nom)")}</b> <small class="qf-vide">${x.secret ? "secret, au coffre" : esc(x.valeur || "")}${x.description ? " · " + esc(x.description) : ""}</small>`;
  const PAGE = {ecrans: 0, donnees: 0, regles: 0}, TAILLE_PAGE = 20;
  const PAGINE = {ecrans: ["#qf-cn-ecrans", ":scope > [data-ecran-profil]"], donnees: ["#qf-cn-donnees", ":scope > [data-donnee-profil]"],
    regles: [".qf-cn-table", ":scope > tbody[data-cn-regle]"]};
  function paginer(cle) {
    const [zs, ls] = PAGINE[cle], z = document.querySelector(zs), nav = document.querySelector(`[data-pager="${cle}"]`);
    if (!z) return;
    const lignes = [...z.querySelectorAll(ls)], vues = lignes.filter(l => l.dataset.filtre !== "0");
    const pages = Math.max(1, Math.ceil(vues.length / TAILLE_PAGE));
    PAGE[cle] = Math.min(Math.max(0, PAGE[cle]), pages - 1);
    const debut = PAGE[cle] * TAILLE_PAGE;
    lignes.forEach(l => { l.hidden = true; });
    vues.slice(debut, debut + TAILLE_PAGE).forEach(l => { l.hidden = false; });
    if (!nav) return;
    nav.innerHTML = vues.length > TAILLE_PAGE ? `<button type="button" class="qf-bouton qf-petit qf-secondaire" data-page="${cle}|-1" ${PAGE[cle] ? "" : "disabled"} aria-label="Page précédente">‹</button>
      <span class="qf-vide">${debut + 1}–${Math.min(debut + TAILLE_PAGE, vues.length)} sur ${vues.length}</span>
      <button type="button" class="qf-bouton qf-petit qf-secondaire" data-page="${cle}|1" ${PAGE[cle] < pages - 1 ? "" : "disabled"} aria-label="Page suivante">›</button>`
      : (vues.length ? `<span class="qf-vide">${vues.length} ligne(s)</span>` : "");
  }
  document.addEventListener("click", e => {
    const b = e.target.closest("[data-page]");
    if (!b) return;
    const [cle, pas] = b.dataset.page.split("|");
    PAGE[cle] += Number(pas);
    paginer(cle);
  });
  function brancherCompact() {
    if (S.compactBranche) return;  // écouteurs posés une seule fois (sur le document)
    S.compactBranche = true;
    const majResume = l => {
      const v = Object.fromEntries([...l.querySelectorAll("[data-k]")].map(i => [i.dataset.k, i.type === "checkbox" ? i.checked : i.value.trim()]));
      const r = l.querySelector(".qf-cn-resume");
      if (r) r.innerHTML = l.matches("[data-donnee-profil]") ? resumeDonnee(v) : resumeEcran(v);
    };
    document.addEventListener("click", e => {  // un clic sur le résumé : la ligne passe en modification
      const r = e.target.closest(".qf-cn-resume");
      if (!r) return;
      const l = r.closest(".qf-cn-ligne");
      l.classList.remove("qf-compact");
      const c = l.querySelector("input.qf-champ:not([disabled])"); if (c) c.focus();
    });
    document.addEventListener("focusout", e => {  // la saisie quitte la ligne : elle redevient compacte (si elle a un nom)
      const l = e.target.closest && e.target.closest(".qf-cn-ligne");
      if (!l || (e.relatedTarget && l.contains(e.relatedTarget))) return;
      majResume(l);
      if ((l.querySelector('[data-k="nom"], [data-k="cle"]') || {}).value) l.classList.add("qf-compact");
    });
  }

  async function ecranConnaissance() {
    const [v, R, VV, RL, PL] = await Promise.all([api("/api/connaissance"), api("/api/connaissance/regles").catch(() => ({regles: [], compte: {}})),
      api("/api/connaissance/versions").catch(() => ({versions: [], a_revoir: []})), api("/api/releases").catch(() => []),
      api("/api/qaflow/parcours").catch(() => null)]);
    S.cnNbParcours = PL == null ? "?" : (Array.isArray(PL) ? PL : (PL.parcours || [])).length;
    S.connaissance = v;
    S.versionsConnaissance = VV;
    S.releasesCn = Array.isArray(RL) ? RL : (RL.releases || []);
    S.regles = R;
    const p = v.profil, c = v.confrontation, t = v.tests, e = v.etapes;
    const etape = (n, titre, fait, sous, corps, ouvert) => `<details class="qf-carte qf-cn-etape" ${ouvert ? "open" : ""}>
        <summary><span class="qf-cn-num ${fait ? "qf-cn-fait" : ""}">${fait ? "✓" : n}</span><b>${titre}</b><small class="qf-vide">${sous}</small></summary>
        <div class="qf-cn-corps">${corps}</div></details>`;
    const ligneEcran = (x = {}) => `<div class="qf-cn-ligne ${x.nom ? "qf-compact" : ""}" data-ecran-profil><input type="checkbox" class="qf-cn-cocher" aria-label="Sélectionner cet écran">
        <button type="button" class="qf-cn-resume" title="Modifier cet écran">${resumeEcran(x)}</button>
        <input class="qf-champ" data-k="nom" value="${esc(x.nom || "")}" placeholder="Nom métier (ex. Panier)" aria-label="Nom métier">
        <input class="qf-champ" data-k="url" value="${esc(x.url || x.activite || "")}" placeholder="Adresse ou chemin (ex. /cart) / activité" aria-label="Adresse">
        <input class="qf-champ" data-k="repere" value="${esc(x.repere || "")}" placeholder="Repère visible (ex. Mon panier, btnCheckout)" aria-label="Repère visible"
          title="Texte ou identifiant toujours visible sur cet écran : reconnaît un écran mobile sans adresse">
        <input class="qf-champ" data-k="titre" value="${esc(x.titre || "")}" placeholder="Titre attendu" aria-label="Titre attendu">
        <input class="qf-champ" data-k="module" value="${esc(x.module || "")}" placeholder="Module" aria-label="Module">
        <button type="button" class="qf-lien-bouton qf-danger" data-retirer-ligne title="Retirer">✕</button></div>`;
    S.ligneEcranCn = ligneEcran;
    const ligneDonnee = (x = {}) => `<div class="qf-cn-ligne qf-cn-donnee ${x.cle ? "qf-compact" : ""}" data-donnee-profil>
        <button type="button" class="qf-cn-resume" title="Modifier cette donnée">${resumeDonnee(x)}</button>
        <input class="qf-champ" data-k="cle" value="${esc(x.cle || "")}" placeholder="Nom (ex. EMAIL)" aria-label="Nom de la donnée">
        <input class="qf-champ" data-k="valeur" value="${esc(x.valeur || "")}" placeholder="${x.secret ? "au coffre (Discovery › Données)" : "Valeur de test"}" ${x.secret ? "disabled" : ""} aria-label="Valeur">
        <input class="qf-champ" data-k="description" value="${esc(x.description || "")}" placeholder="À quoi elle sert" aria-label="Description">
        <label class="qf-case" title="Secret : la valeur se règle au coffre, jamais dans le profil"><input type="checkbox" data-k="secret" ${x.secret ? "checked" : ""}> secret</label>
        <button type="button" class="qf-lien-bouton qf-danger" data-retirer-ligne title="Retirer">✕</button></div>`;
    const decrire = `<p class="qf-vide" style="margin-top:0">Ce que tu sais déjà de l'application. Tout est facultatif : l'agent s'en sert pendant la Discovery
        (écrans nommés d'office, données à saisir, règles à vérifier), et l'observation le confirme ou le contredit.</p>
      <div class="qf-cn-parcours-lien"><span>Parcours à tester : <b>${S.cnNbParcours ?? "…"}</b></span>
        <a class="qf-bouton qf-petit" href="#ajouter">⊕ Préparer un parcours</a><a class="qf-lien" href="#parcours">Voir les parcours</a></div>
      ${encadreFichier("Préparer hors ligne avec un fichier Excel", "Un seul classeur pour toute l'application : onglets Écrans, Données, Parcours et Règles, avec un onglet Guide. L'import ajoute ou complète : rien n'est supprimé, une cellule vide ne vide rien, aucune valeur de secret n'est lue.",
        `<a class="qf-bouton qf-petit" href="/api/connaissance/modele/classeur?actuel=true" download>Télécharger la connaissance actuelle</a>
         <a class="qf-lien" href="/api/connaissance/modele/classeur" download>ou le modèle vide</a>`,
        "Remplis les onglets dans Excel (l'onglet « Guide » explique chaque colonne).",
        `<label class="qf-bouton qf-petit qf-secondaire" style="cursor:pointer">Importer le fichier<input type="file" id="qf-cn-fichier" accept=".xlsx,.yaml,.yml,.json" hidden></label>
         <small class="qf-vide">Avancé : <a class="qf-lien" href="/api/connaissance/modele/profil?actuel=true" download>profil en YAML</a></small>`)}
      <form id="qf-cn-form">
        <h4>Écrans attendus <small class="qf-vide">— un écran observé à cette adresse (web), cette activité ou avec ce repère visible (mobile) prend ce nom et ce module</small></h4>
        ${blocCollerEcrans(c)}
        <div class="qf-boutons" style="margin:6px 0"><input class="qf-champ" id="qf-cn-filtre-ecrans" placeholder="Filtrer les écrans par nom…" aria-label="Filtrer les écrans par nom"><button type="button" class="qf-bouton qf-petit qf-secondaire" id="qf-cn-supprimer-ecrans">Retirer les écrans cochés</button></div>
        <div id="qf-cn-ecrans">${(p.ecrans.length ? p.ecrans : [{}]).map(ligneEcran).join("")}</div><div class="qf-pager" data-pager="ecrans"></div>
        <button type="button" class="qf-lien-bouton" data-ajouter="ecran">＋ Ajouter un écran</button>
        <h4>Données de référence <small class="qf-vide">— ce que l'agent saisit par défaut (rien n'est bloqué)</small></h4>
        <div id="qf-cn-donnees">${(p.donnees.length ? p.donnees : [{}]).map(ligneDonnee).join("")}</div><div class="qf-pager" data-pager="donnees"></div>
        <button type="button" class="qf-lien-bouton" data-ajouter="donnee">＋ Ajouter une donnée</button>
        <p class="qf-vide" style="margin:10px 0 4px">Les règles métier se gèrent à l'étape 2, dans leur tableau (saisie ou import Excel).</p>
        <label>Particularités techniques
          <textarea class="qf-champ" name="technique" rows="3" placeholder="Ex. : application monopage ; paiement dans une iframe ; attributs data-testid">${esc(p.technique)}</textarea></label>
        <div class="qf-boutons"><button class="qf-bouton">Enregistrer le profil</button>
          <small class="qf-vide">${p.maj ? `Mis à jour ${esc(date(p.maj))}` : "Pas encore de profil"}</small></div>
        <p class="qf-erreur" id="qf-cn-erreur" hidden></p></form>`;
    const liste = (titre, items, rendu, vide_) => `<div class="qf-cn-bloc"><h4>${titre} <span class="qf-statut">${items.length}</span></h4>${items.length ? `<ul class="qf-cn-liste">${items.map(rendu).join("")}</ul>` : `<p class="qf-vide">${vide_}</p>`}</div>`;
    const ecransConfrontes = !p.ecrans.length && !c.nouveaux.length ? `<p class="qf-vide">Rien à confronter : décris des écrans attendus, puis déroule un parcours.</p>`
      : `<div class="qf-cn-grille">
        ${liste("Confirmés", c.confirmes, x => `<li><span class="qf-statut qf-ok">confirmé</span> ${esc(x.attendu.nom)} <small class="qf-vide">${esc(x.titre_a_verifier ? "titre à vérifier : " + x.titre_a_verifier : x.ecran.titre || "")}</small></li>`, "Aucun écran attendu observé pour l'instant.")}
        ${liste("Contredits", c.contredits, (x, i) => `<li><span class="qf-statut qf-ko">contredit</span> ${esc(x.attendu.nom)} <small class="qf-vide">${esc(x.motif)}</small>
            <span class="qf-boutons"><button type="button" class="qf-lien-bouton" data-cn-anomalie="${i}" title="Copie une proposition d'anomalie à transmettre (rien n'est créé dans Jira)">Proposer une anomalie</button>
            <button type="button" class="qf-lien-bouton" data-cn-corriger="${i}" title="L'application a raison : le profil reprend le titre observé">Le profil est à corriger</button></span></li>`, "Aucune contradiction.")}
        ${liste("Attendus, pas encore vus", c.non_vus, x => `<li>${esc(x.nom)} <small class="qf-vide">${esc(x.url || x.activite || x.titre || "")}</small></li>`, "Tous les écrans attendus ont été vus.")}
        ${liste("Nouveaux (observés, absents du profil)", c.nouveaux, x => `<li>${esc(x.nom || x.titre || x.id)} <small class="qf-vide">${esc(x.module || "")}</small>
            <button type="button" class="qf-lien-bouton" data-au-profil="${esc(x.nom || x.titre || x.id)}" data-module="${esc(x.module || "")}" data-titre="${esc(x.titre || "")}">＋ au profil</button></li>`, "Rien de nouveau.")}</div>
        <p class="qf-vide">Une contradiction ne supprime rien : la déclaration et l'observation sont gardées. Elle peut révéler une évolution, un environnement mal réglé ou un défaut.</p>`;
    const confronter = `${tableRegles(R)}
      <details class="qf-cn-ecrans-conf" ${c.contredits.length ? "open" : ""}><summary><b>Écrans attendus et observés</b>
        <small class="qf-vide">${c.confirmes.length} confirmé(s) · ${c.contredits.length} contredit(s) · ${c.non_vus.length} à voir · ${c.nouveaux.length} nouveau(x)</small></summary>${ecransConfrontes}</details>`;
    const ms = v.mesure || {};
    const fiabiliser = `<div class="qf-kpis">${[["Tests BDD", t.bdd], ["Générés", t.generes], ["Exécutés en run réel", t.executes], ["Fiabilisés", t.fiabilises]]
        .concat(t.a_reprouver ? [["À reprouver (nouveau build)", t.a_reprouver]] : [])
        .map(([l, n]) => `<div class="qf-kpi"><b>${n}</b><span>${l}</span></div>`).join("")}</div>
      <p class="qf-vide">Un test <b>fiabilisé</b> a réussi en run réel <label style="display:inline">
        <input type="number" id="qf-cn-runs" class="qf-champ" min="1" max="10" value="${esc(String(v.seuils.runs_fiabilisation || 1))}" style="width:56px;display:inline-block;padding:2px 6px"
          title="Réglage du projet (tracé) : nombre de runs réussis d'affilée exigés"></label> fois de suite sans être modifié depuis,
        et tu as validé son scénario et son script. Il le reste tant que le test et ses pages ne changent pas.</p>
      ${blocAFiabiliser(t.a_fiabiliser || [])}
      <h4>Ce que la connaissance épargne</h4>
      <p class="qf-vide" style="margin-top:0">${ms.interventions || 0} intervention(s) humaine(s) (${ms.decisions_mbt || 0} décision(s) MBT, ${ms.questions_agent || 0} réponse(s) à l'agent)
        · <b>${ms.reponses_profil || 0}</b> question(s) MBT tranchée(s) par le profil · ${ms.questions_mbt_en_attente || 0} en attente · ${ms.contradictions || 0} contradiction(s)</p>
      ${(ms.parcours || []).filter(r => r.en_attente).length ? `<ul class="qf-cn-liste">${ms.parcours.filter(r => r.en_attente).map(r =>
        `<li>${esc(r.nom)} <small class="qf-vide">— ${r.en_attente} question(s) MBT à trancher · ${r.par_le_profil} tranchée(s) par le profil</small></li>`).join("")}</ul>` : ""}
      <div class="qf-boutons"><a class="qf-bouton qf-secondaire" href="#design">Test Design</a><a class="qf-bouton qf-secondaire" href="#tests/automatises">Tests automatisés</a><a class="qf-bouton qf-secondaire" href="#parcours">Parcours</a></div>`;
    // quatre sections en onglets, « Versions et releases » en premier et ouvert par défaut
    const secs = [
      {id: "versions", titre: "Versions et releases", fait: !VV.a_revoir.length, corps: blocVersions(VV, S.releasesCn)},
      {id: "decrire", titre: "1 · Décrire l'application", fait: e.decrire > 0, corps: decrire},
      {id: "regles", titre: "2 · Règles, observations et preuves", fait: (R.compte.regles || 0) > 0 && !R.compte.ecarts && !c.contredits.length, corps: confronter},
      {id: "fiabiliser", titre: "3 · Fiabiliser les tests", fait: t.bdd > 0 && t.fiabilises === t.bdd, corps: fiabiliser},
      {id: "decisions", titre: "Décisions retenues", fait: false, corps: `<div id="qf-decisions">${vide("Chargement…")}</div>`},
    ];
    const actif = secs.some(x => x.id === S.cnOnglet) ? S.cnOnglet : "versions";
    return `<h1 class="qf-titre">Connaissance de l'application</h1>
      <p class="qf-sous">« ${esc(v.application.nom || "aucune application")} » — décrire ce qu'on sait, le confronter à ce que l'IA observe, fiabiliser les tests.</p>
      <nav class="qf-onglets qf-cn-onglets" role="tablist" aria-label="Sections de la connaissance">${secs.map(x => `<button type="button" role="tab" class="qf-cn-onglet ${x.id === actif ? "qf-cn-onglet-actif" : ""}" data-cn-onglet="${x.id}" aria-selected="${x.id === actif}">${x.fait ? "✓ " : ""}${esc(x.titre)}</button>`).join("")}</nav>
      ${secs.map(x => `<section class="qf-cn-panneau" role="tabpanel" data-cn-panneau="${x.id}" ${x.id === actif ? "" : "hidden"}>${x.corps}</section>`).join("")}`;
  }

  /* Connaissance par version de l'application : figer la version, proposer les règles à revérifier d'après une release,
     lever une revérification. Une proposition n'est jamais appliquée sans le QA. */
  function blocVersions(VV, rels) {
    const lignes = VV.versions.map(x => `<tr><td><b class="qf-mono">${esc(x.version)}</b></td><td>${esc(date(x.figee))}</td><td>${x.regles}</td><td>${x.verifications}</td></tr>`).join("");
    const revues = VV.a_revoir.map(x => `<div class="qf-ligne"><span><span class="qf-statut qf-attente">à revérifier</span> <b class="qf-mono">${esc(x.regle)}</b>
        <small class="qf-vide">pour ${esc(x.version)} · release ${esc(x.release)}${x.raison ? " · " + esc(x.raison) : ""}</small></span>
        <button type="button" class="qf-bouton qf-secondaire qf-petit" data-lever="${esc(x.regle)}">Lever</button></div>`).join("");
    return `<p class="qf-vide" style="margin-top:0">La connaissance se fige par version de l'application. Une release propose les règles qu'elle peut
        faire changer ; tu confirmes, et elles restent à revérifier jusqu'à un run réel.</p>
      <form id="qf-cv-figer" class="qf-boutons"><label class="qf-vide">Version <input class="qf-champ" name="version" placeholder="ex. 2.4.0" required></label>
        <button class="qf-bouton qf-petit qf-secondaire" type="submit">Figer la connaissance actuelle</button></form>
      ${VV.versions.length ? `<table class="qf-table" style="margin-top:8px"><thead><tr><th>Version</th><th>Figée le</th><th>Règles</th><th>Vérifications</th></tr></thead><tbody>${lignes}</tbody></table>`
        : '<p class="qf-vide">Aucune version figée pour l’instant.</p>'}
      <h4 style="margin-top:14px">Release → règles à revérifier</h4>
      ${rels.length ? `<form id="qf-cv-impact" class="qf-boutons"><select class="qf-champ" name="release">${rels.map(r => `<option value="${esc(r.id)}">${esc(r.nom || r.id)}${r.version ? " · " + esc(r.version) : ""}</option>`).join("")}</select>
          <button class="qf-bouton qf-petit qf-secondaire" type="submit">Proposer</button></form><div id="qf-cv-propositions"></div>`
        : '<p class="qf-vide">Aucune release : colle une Release Note dans Releases.</p>'}
      <h4 style="margin-top:14px">À revérifier</h4>${revues || '<p class="qf-vide">Rien à revérifier.</p>'}`;
  }

  const ecranConnaissanceRafraichir = () => afficher();  // re-rendu de l'écran courant après une action

  function brancherVersions() {
    const figer = $("#qf-cv-figer");
    if (figer) figer.onsubmit = async e => { e.preventDefault();
      try { await api("/api/connaissance/versions", {method: "POST", body: {version: figer.version.value.trim()}}); ecranConnaissanceRafraichir(); }
      catch (err) { alert(err.message); } };
    const impact = $("#qf-cv-impact");
    if (impact) impact.onsubmit = async e => { e.preventDefault();
      const z = $("#qf-cv-propositions"); z.innerHTML = vide("Recherche…");
      try {
        const r = await api(`/api/connaissance/impact/${encodeURIComponent(impact.release.value)}`);
        z.innerHTML = r.propositions.length ? `<p class="qf-vide">Release ${esc(r.version)} : ${r.evolutions} évolution(s). Règles qui recoupent une évolution (à confirmer) :</p>
          ${r.propositions.map(x => `<label class="qf-ligne qf-case"><span><input type="checkbox" name="regle" value="${esc(x.regle)}" checked>
            <b class="qf-mono">${esc(x.regle)}</b> <small class="qf-vide">${esc(x.texte)} · évolution : ${esc(x.evolution_texte)}</small></span></label>`).join("")}
          <div class="qf-boutons"><button type="button" class="qf-bouton qf-petit" id="qf-cv-confirmer" data-version="${esc(r.version)}" data-release="${esc(r.release)}">Confirmer la revérification</button></div>`
          : vide("Aucune règle ne recoupe les évolutions de cette release.");
        const ok = $("#qf-cv-confirmer");
        if (ok) ok.onclick = async () => {
          const regles = [...z.querySelectorAll("[name=regle]:checked")].map(x => x.value);
          if (!regles.length) return;
          try { await api("/api/connaissance/revoir", {method: "POST", body: {regles, version: ok.dataset.version, release: ok.dataset.release, raison: "évolution de la release"}}); ecranConnaissanceRafraichir(); }
          catch (err) { alert(err.message); }
        };
      } catch (err) { z.innerHTML = `<p class="qf-erreur">${esc(err.message)}</p>`; }
    };
    document.querySelectorAll("[data-lever]").forEach(b => b.onclick = async () => {
      try { await api("/api/connaissance/lever", {method: "POST", body: {regle: b.dataset.lever}}); ecranConnaissanceRafraichir(); }
      catch (err) { alert(err.message); }
    });
  }

  /* Décisions retenues : une réponse donnée à l'agent, gardée pour les demandes suivantes (application ou tous les
     projets) ; rattrapage des réponses déjà données. Chaque nouvelle demande à l'agent les reçoit. */
  const choixPortee = (nom, portees, actuelle = "application") => `<span class="qf-modes" role="radiogroup" aria-label="Portée">${Object.entries(portees)
    .map(([k, l]) => `<label class="qf-mode-radio"><input type="radio" name="${nom}" value="${esc(k)}" ${k === actuelle ? "checked" : ""}> ${esc(l)}</label>`).join("")}</span>`;

  async function chargerDecisions() {
    const z = $("#qf-decisions");
    if (!z) return;
    let r;
    try { r = await api("/api/qaflow/decisions"); } catch (e) { z.innerHTML = `<p class="qf-erreur">${esc(e.message)}</p>`; return; }
    const ligne = (x, portee) => `<li class="qf-ligne"><span>${esc(x.texte)}<br><small class="qf-vide">${esc(portee)} · ${esc(date(x.date))}${x.demande ? " · " + esc(x.demande) : ""}</small></span>
      <button type="button" class="qf-lien-bouton qf-danger" data-retirer-decision="${esc(x.id)}" title="Ne plus joindre cette décision aux demandes">Retirer</button></li>`;
    const en = [...r.application.map(x => ligne(x, `Application ${r.app || ""}`)), ...r.tous.map(x => ligne(x, "Tous les projets"))];
    z.innerHTML = `<p class="qf-vide" style="margin-top:0">Une réponse donnée à l'agent ne vaut que pour sa demande. Retenue, elle devient une décision
        jointe à chaque nouvelle demande : l'agent l'applique au lieu de reposer la question.</p>
      <h4>En vigueur <span class="qf-statut">${en.length}</span></h4>
      ${en.length ? `<ul class="qf-cn-liste">${en.join("")}</ul>` : vide("Aucune décision retenue.")}
      <form class="qf-form" id="qf-decision-ajout" style="max-width:none;margin-top:10px">
        <label>Écrire une décision<textarea name="texte" rows="2" maxlength="800" placeholder="Ex. : ne jamais comparer une date ou un prix à une valeur fixe du jeu"></textarea></label>
        <div class="qf-boutons">${choixPortee("portee", r.portees)}<button class="qf-bouton qf-petit">Retenir</button></div></form>
      <h4 style="margin-top:16px">Réponses à rattraper <span class="qf-statut">${r.a_retenir.length}</span></h4>
      ${r.a_retenir.length ? r.a_retenir.map(q => `<form class="qf-carte qf-rattrapage" data-retenir-question="${esc(q.id)}" style="margin:6px 0">
          <small class="qf-vide">${esc(q.titre_demande || q.demande)} · ${esc(date(q.repondu))}</small>
          <textarea class="qf-champ" name="texte" rows="2" maxlength="800" aria-label="Décision à retenir">${esc(q.propose)}</textarea>
          <div class="qf-boutons">${choixPortee("portee-" + q.id, r.portees)}<button class="qf-bouton qf-petit">Retenir</button>
            <button type="button" class="qf-lien-bouton" data-ecarter-question="${esc(q.id)}" title="Réponse propre à sa demande, ou dépassée : ne plus la proposer">Ne pas retenir</button></div>
          <p class="qf-erreur" data-erreur hidden></p></form>`).join("") : vide("Toutes les réponses données sont retenues ou ignorées.")}
      <p class="qf-erreur" id="qf-decisions-erreur" hidden></p>`;
    const err = m => { const e = $("#qf-decisions-erreur"); e.textContent = m; e.hidden = !m; };
    z.querySelectorAll("[data-retirer-decision]").forEach(b => b.onclick = async () => {
      try { await api(`/api/qaflow/decisions/${encodeURIComponent(b.dataset.retirerDecision)}/retirer`, {method: "POST", body: {}}); chargerDecisions(); }
      catch (e) { err(e.message); }
    });
    z.querySelectorAll("[data-ecarter-question]").forEach(b => b.onclick = async () => {
      try { await api(`/api/qaflow/decisions/ecarter/${encodeURIComponent(b.dataset.ecarterQuestion)}`, {method: "POST", body: {}}); chargerDecisions(); }
      catch (e) { err(e.message); }
    });
    const fa = $("#qf-decision-ajout");
    fa.onsubmit = async e => {
      e.preventDefault();
      try { await api("/api/qaflow/decisions", {method: "POST", body: {texte: fa.texte.value.trim(), portee: fa.querySelector("[name=portee]:checked").value}}); chargerDecisions(); }
      catch (x) { err(x.message); }
    };
    z.querySelectorAll("[data-retenir-question]").forEach(f => f.onsubmit = async e => {
      e.preventDefault();
      const qid = f.dataset.retenirQuestion, er = f.querySelector("[data-erreur]");
      try {
        await api(`/api/qaflow/questions/${encodeURIComponent(qid)}/retenir`, {method: "POST",
          body: {texte: f.texte.value.trim(), portee: f.querySelector(`[name="portee-${qid}"]:checked`).value}});
        chargerDecisions();
      } catch (x) { er.textContent = x.message; er.hidden = false; }
    });
  }

  function brancherConnaissance() {
    chargerDecisions();
    brancherRegles();
    brancherCompact();
    ["ecrans", "donnees", "regles"].forEach(paginer);
    brancherVersions();
    brancherColler();
    document.querySelectorAll("[data-cn-onglet]").forEach(o => o.onclick = () => {
      S.cnOnglet = o.dataset.cnOnglet;
      document.querySelectorAll("[data-cn-onglet]").forEach(x => { const on = x === o; x.classList.toggle("qf-cn-onglet-actif", on); x.setAttribute("aria-selected", on); });
      document.querySelectorAll("[data-cn-panneau]").forEach(x => { x.hidden = x.dataset.cnPanneau !== o.dataset.cnOnglet; });
    });
    const f = $("#qf-cn-form");
    if (!f) return;
    const err = m => { const e = $("#qf-cn-erreur"); e.textContent = m; e.hidden = !m; };
    const lire = sel => [...f.querySelectorAll(sel)].map(l => Object.fromEntries([...l.querySelectorAll("[data-k]")].map(i => [i.dataset.k, i.type === "checkbox" ? i.checked : i.value.trim()])));
    const brancherLignes = () => f.querySelectorAll("[data-retirer-ligne]").forEach(b => b.onclick = () => b.closest(".qf-cn-ligne").remove());
    brancherLignes();
    f.querySelectorAll("[data-ajouter]").forEach(b => b.onclick = () => {
      const z = $(b.dataset.ajouter === "ecran" ? "#qf-cn-ecrans" : "#qf-cn-donnees");
      const modele = z.querySelector(".qf-cn-ligne").cloneNode(true);
      modele.querySelectorAll("input").forEach(i => { if (i.type === "checkbox") i.checked = false; else { i.value = ""; i.disabled = false; } });
      modele.classList.remove("qf-compact"); delete modele.dataset.filtre;
      z.appendChild(modele); brancherLignes();
      const cle = b.dataset.ajouter === "ecran" ? "ecrans" : "donnees";
      PAGE[cle] = 1e9; paginer(cle);
      const champ = modele.querySelector("input.qf-champ"); if (champ) champ.focus();
    });
    f.onsubmit = async e => {
      e.preventDefault(); err("");
      const mobile = ["android", "ios", "mobile"].includes((S.connaissance.application || {}).type);  // mobile : l'adresse est une activité
      const ecrans = lire("[data-ecran-profil]").map(x => mobile ? {...x, activite: x.url, url: ""} : x);
      try {
        await api("/api/connaissance/profil", {method: "POST", body: {ecrans, donnees: lire("[data-donnee-profil]"), technique: f.technique.value}});
        afficher();
      } catch (e2) { err(e2.message); }
    };
    $("#qf-cn-fichier").onchange = async ev => {
      const fichier = ev.target.files[0];
      if (!fichier) return;
      err("");
      try {
        let r;
        if (/\.xlsx$/i.test(fichier.name)) {  // classeur Excel : envoyé tel quel (base64), l'atelier lit ses onglets
          const octets = new Uint8Array(await fichier.arrayBuffer());
          let bin = "";
          for (let i = 0; i < octets.length; i += 0x8000) bin += String.fromCharCode(...octets.subarray(i, i + 0x8000));
          r = await api("/api/connaissance/importer", {method: "POST", body: {nom: fichier.name, base64: btoa(bin)}});
        } else {
          r = await api("/api/connaissance/importer", {method: "POST", body: {texte: await fichier.text()}});
        }
        await afficher();
        const cl = r.classeur || {};
        const pi = r.parcours_importes || cl.parcours;  // parcours : créés ou complétés, jamais remplacés — le bilan reste affiché
        const bilan = [`Importé depuis « ${fichier.name} ».`,
          cl.ecrans ? `Écrans : ${cl.ecrans.ajoutes} ajouté(s), ${cl.ecrans.completes} complété(s).` : "",
          cl.donnees ? `Données : ${cl.donnees.ajoutees} ajoutée(s), ${cl.donnees.completees} complétée(s)${(cl.donnees.secrets_ignores || []).length ? ` (valeur de secret ignorée : ${cl.donnees.secrets_ignores.join(", ")})` : ""}.` : "",
          cl.regles ? `Règles : ${cl.regles.ajoutees} ajoutée(s), ${cl.regles.ignorees} déjà présente(s).${texteProches(cl.regles.proches)}` : "",
          pi ? `Parcours : ${pi.crees.length} créé(s), ${pi.completes.length} complété(s), ${pi.inchanges.length} inchangé(s).` : ""].filter(Boolean).join(" ");
        const zone = document.querySelector(".qf-cn-fichiers");
        if (zone) zone.open = true;  // redessiné replié : rouvert pour montrer le bilan
        if (zone) zone.insertAdjacentHTML("beforeend", `<p class="qf-cn-bilan" role="status">${esc(bilan)}
          ${pi && pi.erreurs.length ? `<br><span class="qf-erreur">${pi.erreurs.map(esc).join("<br>")}</span>` : ""}
          ${pi && (pi.crees.length || pi.completes.length) ? ` <a class="qf-lien" href="#parcours">Voir les parcours</a>` : ""}</p>`);
      } catch (e2) { err(e2.message); }
    };
    const contredits = S.connaissance.confrontation.contredits || [];
    const aFiab = S.connaissance.tests.a_fiabiliser || [];
    const runs = $("#qf-cn-runs");
    if (runs) runs.onchange = async () => {  // réglage du projet, tracé (Gouvernance › seuils)
      try { await api("/api/gouvernance/parametres", {method: "POST", body: {seuils: {...S.connaissance.seuils, runs_fiabilisation: Number(runs.value)}}}); afficher(); }
      catch (e2) { err(e2.message); runs.value = S.connaissance.seuils.runs_fiabilisation || 1; }
    };
    // sélection multiple : un parcours coche ses tests ; les actions portent sur la sélection
    const choisis = () => [...document.querySelectorAll("[data-fiab]:checked")].map(c => aFiab[Number(c.dataset.fiab)]);
    const majSelection = () => {
      const l = choisis(), sel = $("#qf-fiab-sel");
      if (!sel) return;
      sel.textContent = `${l.length} sélectionné(s)`;
      $("#qf-fiab-runs").disabled = $("#qf-fiab-runs-ecran").disabled = !l.some(x => x.runs && x.tests.length);
      $("#qf-fiab-valider").disabled = !l.some(x => !x.runs && x.valider_suite && x.tests.length);
    };
    document.querySelectorAll("[data-fiab]").forEach(c => c.onchange = majSelection);
    document.querySelectorAll("[data-fiab-groupe]").forEach(g => g.onchange = () => {
      g.closest(".qf-fiab-groupe").querySelectorAll("[data-fiab]").forEach(c => { c.checked = g.checked; });
      majSelection();
    });
    const errF = m => { const e = $("#qf-fiab-erreur"); if (e) { e.textContent = m; e.hidden = !m; } };
    ["#qf-fiab-runs", "#qf-fiab-runs-ecran"].map(s => $(s)).filter(Boolean).forEach(lancer => lancer.onclick = async () => {
      // runs manquants : un run regroupe les tests qui en ont encore besoin ; navigateur sans écran ou visible
      const l = choisis().filter(x => x.runs && x.tests.length);
      const tours = Math.max(...l.map(x => x.runs));
      lancer.disabled = true;
      try {
        for (let k = 0; k < tours; k++) {
          const tests = l.filter(x => x.runs > k).flatMap(x => x.tests);
          await api("/api/tests-automatises/verifier", {method: "POST", body: {tests, headless: lancer.dataset.headless === "1"}});
        }
        lancer.textContent = `${tours} run(s) en file ✓ (${l.length} test(s))`;
      } catch (e2) { lancer.disabled = false; errF(e2.message); }
    });
    const valider = $("#qf-fiab-valider");
    if (valider) valider.onclick = async () => {  // seulement les tests dont les runs sont faits
      const l = choisis().filter(x => !x.runs && x.valider_suite && x.tests.length);
      valider.disabled = true;
      try {
        const r = await api("/api/tests-automatises/valider", {method: "POST", body: {tests: l.flatMap(x => x.tests)}});
        const refus = (r || []).filter(x => !x.ok);  // une suite refusée dit pourquoi : jamais un échec silencieux
        if (refus.length) {
          valider.disabled = false;
          const rejouer = refus.flatMap(x => x.a_verifier || []);
          errF(rejouer.length ? `Validation refusée : ${rejouer.length} test(s) de la même suite ne sont pas vérifiés depuis sa dernière modification `
            + "(ajout d'un test, page modifiée). Rejoue-les, puis valide." : "Validation refusée — " + refus.map(x => `${x.fichier} : ${x.message}`).join(" — "));
          const e = $("#qf-fiab-erreur");
          if (rejouer.length && e) {
            e.insertAdjacentHTML("beforeend", ` <span class="qf-boutons" style="display:inline-flex"><button type="button" class="qf-bouton qf-petit" data-verifier-suite="1">Rejouer sans écran</button>
              <button type="button" class="qf-bouton qf-petit qf-secondaire" data-verifier-suite="0">Rejouer avec écran</button></span>`);
            e.querySelectorAll("[data-verifier-suite]").forEach(b2 => b2.onclick = async () => {
              e.querySelectorAll("button").forEach(x => { x.disabled = true; });
              try { await api("/api/tests-automatises/verifier", {method: "POST", body: {tests: rejouer, headless: b2.dataset.verifierSuite === "1"}});
                    errF(`${rejouer.length} test(s) en file d'exécution : valide quand ils ont réussi.`); }
              catch (e2) { errF(e2.message); }
            });
          }
          return;
        }
        afficher();
      } catch (e2) { valider.disabled = false; errF(e2.message); }
    };
    document.querySelectorAll("[data-cn-anomalie]").forEach(b => b.onclick = async () => {  // proposée, transmise par l'automaticien
      const x = contredits[Number(b.dataset.cnAnomalie)];
      try { await navigator.clipboard.writeText(x.anomalie.texte); b.textContent = "Copiée ✓ — à transmettre dans Jira"; }
      catch { prompt("Proposition d'anomalie (à copier) :", x.anomalie.texte); }
    });
    document.querySelectorAll("[data-cn-corriger]").forEach(b => b.onclick = async () => {  // la déclaration était périmée
      const x = contredits[Number(b.dataset.cnCorriger)], p = S.connaissance.profil;
      try {
        await api("/api/connaissance/profil", {method: "POST", body: {ecrans: p.ecrans.map(e => e.nom === x.attendu.nom ? {...e, titre: x.ecran.titre} : e)}});
        afficher();
      } catch (e2) { err(e2.message); }
    });
    document.querySelectorAll("[data-au-profil]").forEach(b => b.onclick = async () => {  // un écran observé rejoint le profil (nom métier à ajuster)
      const p = S.connaissance.profil;
      try { await api("/api/connaissance/profil", {method: "POST", body: {ecrans: [...p.ecrans, {nom: b.dataset.auProfil.replace(/_/g, " "), titre: b.dataset.titre, module: b.dataset.module}]}}); afficher(); }
      catch (e2) { err(e2.message); }
    });
  }

  /* Valider un BDD proposé (cas MBT gardé, fenêtre du scénario) : validation humaine du scénario (statut « validé ») ;
     s'il reste des étapes à confirmer, on le dit avant. */
  document.addEventListener("click", async e => {
    const b = e.target.closest("[data-bdd-valider]");
    if (!b) return;
    // étapes qui ressemblent à un keyword existant : tranchées ICI, avant la validation (jamais découvertes au moment du script)
    const zone = b.parentElement.querySelector(".qf-kw-zone") || b.parentElement.appendChild(Object.assign(document.createElement("div"), {className: "qf-kw-zone"}));
    // une question à la fois, sous le bouton : tant qu'une étape attend sa décision, elle est posée ici ; dès la dernière
    // tranchée, la validation reprend d'elle-même (plus besoin de recliquer)
    const consigne = "Tranche ces étapes : la validation reprend ensuite toute seule.";
    const reprendre = async () => {
      const reste = await decisionsKeywords([b.dataset.bddValider]).catch(() => []);
      if (reste.reduce((t, x) => t + x.etapes.length, 0)) { rendreDecisionsKeywords(zone, reste, consigne, reprendre); return; }
      zone.remove();
      b.click();
    };
    const enAttente = await decisionsKeywords([b.dataset.bddValider]).catch(() => []);
    if (rendreDecisionsKeywords(zone, enAttente, consigne, reprendre)) return;
    const n = Number(b.dataset.aConfirmer || 0);
    if (n && !confirm(`${n} étape(s) de ce scénario sont encore à confirmer (hypothèses du MBT).\n\nTranche-les d'abord (Oui, c'est la règle / Non), ou valide quand même si tu as vérifié le scénario.`)) return;
    b.disabled = true;
    try {
      await api(`/api/bdd/${encodeURIComponent(b.dataset.bddValider)}/operation`, {method: "POST", body: {op: "valider"}});
      b.textContent = "✓ Validé"; b.classList.add("qf-ok"); b.title = "BDD validé : il passe à l'automatisation.";
      // cas du MBT : réaffiché aussitôt, avec son bouton « Automatiser »
      const c = S.mbtCas && b.closest("[data-cas]") && S.mbtCas.chemins.find(x => x.genere === b.dataset.bddValider);
      if (c) { c.bdd_statut = "validé"; rendreCas(); }
    } catch (err) { b.disabled = false; alert("Validation refusée : " + err.message); }
  });

  // une hypothèse du MBT tranchée d'un clic : Oui = validée, Non = rejetée (motif demandé : jamais reproposée)
  document.addEventListener("click", async e => {
    const b = e.target.closest(".qf-hypothese [data-decision]");
    if (!b) return;
    const h = b.closest(".qf-hypothese"), mid = b.closest("[data-modele]").dataset.modele;
    const motif = b.dataset.decision === "rejeter" ? "Non, selon la QA" : "";  // un clic : pas de motif à écrire
    h.querySelectorAll("button").forEach(x => { x.disabled = true; });
    try {
      await api("/api/mbt/element", {method: "POST", body: {id: mid, operation: b.dataset.decision, collection: h.dataset.collection, element: h.dataset.element, motif}});
      h.classList.add(b.dataset.decision === "valider" ? "qf-tranchee-oui" : "qf-tranchee-non");
      h.querySelector(".qf-boutons").textContent = b.dataset.decision === "valider" ? "✓ confirmé" : "✗ écarté";
      majCompteurHypotheses();
      if (S.mbtCas && S.mbtCas.mid === mid && $("#qf-cas-liste")) setTimeout(rechargerCas, 600);
    } catch (err) { h.querySelectorAll("button").forEach(x => { x.disabled = false; }); alert(err.message); }
  });

  // tout élément [data-scenario-bdd] ouvre le scénario en fenêtre (graphe, suivi d'automatisation, tests…)
  document.addEventListener("click", e => {
    const b = e.target.closest("[data-scenario-bdd]");
    if (!b || e.ctrlKey || e.metaKey) return;
    e.preventDefault();
    ouvrirScenario(b.dataset.scenarioBdd, b.dataset.parcours || "");
  });

  const ONGLETS_TESTS = [["automatises", "Tests automatisés"], ["manuels", "Tests manuels (Xray)"]];

  async function ecranTests(arg) {
    const onglet = ONGLETS_TESTS.some(([k]) => k === arg) ? arg : "automatises";
    const nav = `<nav class="qf-onglets" aria-label="Tests">${ONGLETS_TESTS.map(([k, l]) => `<a href="#tests/${k}" ${k === onglet ? 'aria-current="page"' : ""}>${l}</a>`).join("")}</nav>`;
    return `<h1 class="qf-titre">Tests</h1><p class="qf-sous">${onglet === "manuels"
      ? "Le patrimoine de tests Xray de l'application : ce qui est automatisé, ce qui a un scénario BDD, ce qui reste à faire."
      : "Les tests automatisés du dépôt de l'application : dernier résultat réel, vérification, validation, maintenance."}</p>
      ${nav}<div id="qf-tests-zone">${onglet === "manuels" ? await tableManuels() : await tableAutomatises()}</div>`;
  }

  async function tableManuels() {
    if (!Q5.manuels) Q5.manuels = await api("/api/conception/cas").catch(e => ({erreur: e.message}));
    if (Q5.manuels.erreur) return `<p class="qf-erreur">${esc(Q5.manuels.erreur)}</p>`;
    const l = Q5.manuels, f = Q5.filtreM, q = f.q.toLowerCase();
    const vus = l.filter(t => (!q || `${t.cle} ${t.resume} ${t.module}`.toLowerCase().includes(q)) && (!f.module || t.module === f.module) && (!f.sans || !t.automatise));
    const modules = [...new Set(l.map(t => t.module).filter(Boolean))].sort();
    return `<div class="qf-chiffres qf-chiffres-ligne"><div><b>${l.length}</b><span>tests Xray</span></div><div><b>${l.filter(t => t.automatise).length}</b><span>automatisés</span></div>
        <div><b>${l.filter(t => t.bdd).length}</b><span>avec scénario BDD</span></div><div><b>${l.filter(t => !t.automatise).length}</b><span>manuels</span></div></div>
      <form class="qf-filtres-form" id="qf-filtre-manuels"><input class="qf-champ" name="q" value="${esc(f.q)}" placeholder="Chercher (clé, titre, module)">
        <select class="qf-champ" name="module"><option value="">Tous les modules</option>${modules.map(m => `<option ${m === f.module ? "selected" : ""}>${esc(m)}</option>`).join("")}</select>
        <label class="qf-case"><input type="checkbox" name="sans" ${f.sans ? "checked" : ""}> Non automatisés seulement</label></form>
      <div class="qf-carte qf-table-defile"><table class="qf-table"><thead><tr><th>Test Xray</th><th>Titre</th><th>Module</th><th>Statut Xray</th><th>Scénario</th><th>Automatisé</th></tr></thead><tbody>
        ${vus.slice(0, f.n).map(t => `<tr><td>${lienXray(t.cle)}</td><td>${esc(t.resume)}</td><td>${esc(t.module || "—")}</td><td>${esc(t.statut_xray || "")}</td>
          <td>${t.bdd ? `<button type="button" class="qf-statut qf-ok qf-cliquable" data-scenario-bdd="${esc(t.bdd)}">BDD</button>` : '<span class="qf-vide">—</span>'}</td>
          <td>${t.automatise ? '<span class="qf-statut qf-ok">Oui</span>' : `<button type="button" class="qf-bouton qf-petit" data-automatiser="${esc(t.cle)}">Automatiser</button>`}</td></tr>`).join("")}</tbody></table>
        ${vus.length > f.n ? `<button type="button" class="qf-bouton qf-secondaire qf-petit" id="qf-manuels-plus">Afficher plus (${vus.length - f.n} de plus)</button>` : ""}
        ${vus.length ? "" : vide("Aucun test avec ces filtres.")}</div>`;
  }

  async function tableAutomatises() {
    Q5.auto = await api("/api/tests-automatises").catch(e => ({erreur: e.message}));
    if (Q5.auto.erreur) return `<p class="qf-erreur">${esc(Q5.auto.erreur)}</p>`;
    const v = Q5.auto, c = v.compte || {}, tous = v.suites.flatMap(s => s.tests);
    const echecs = tous.filter(t => (t.dernier || {}).statut === "FAIL").length;
    const res = t => t.dernier ? `<span class="qf-statut ${(RESULTAT_TEST[t.dernier.statut] || ["", ""])[1]}">${esc((RESULTAT_TEST[t.dernier.statut] || [t.dernier.statut])[0])}</span>` : '<span class="qf-statut">Jamais exécuté</span>';
    return `<div class="qf-chiffres qf-chiffres-ligne"><div><b>${tous.length}</b><span>tests</span></div><div><b>${c["Validé"] || 0}</b><span>validés</span></div>
        <div><b>${c["À valider"] || 0}</b><span>à valider</span></div><div><b>${tous.filter(t => t.verifie).length}</b><span>vérifiés (run réel)</span></div>
        <div><b class="${echecs ? "qf-ko-texte" : ""}">${echecs}</b><span>en échec</span></div></div>
      <div class="qf-barre-lot qf-barre-tests"><span class="qf-vide" id="qf-auto-n">Aucun test choisi</span>
        <button class="qf-bouton qf-petit" data-action-tests="verifier" disabled>Vérifier (run réel)</button>
        <button class="qf-bouton qf-secondaire qf-petit" data-action-tests="valider" disabled>Valider</button>
        <button class="qf-bouton qf-secondaire qf-petit" data-action-tests="maintenance" disabled>Demander une maintenance</button>
        <button class="qf-bouton qf-secondaire qf-petit" data-action-tests="ecarter" disabled>Écarter</button></div>
      <p class="qf-erreur" id="qf-auto-erreur" role="alert" hidden></p><p class="qf-ok-texte" id="qf-auto-ok" hidden></p>
      ${v.suites.map(s => `<details class="qf-carte qf-suite" ${s.tests.some(t => (t.dernier || {}).statut === "FAIL") ? "open" : ""}>
        <summary><label class="qf-case" onclick="event.stopPropagation()"><input type="checkbox" data-suite="${esc(s.fichier)}"></label>
          <b class="qf-mono">${esc(s.fichier)}</b> <span class="qf-statut ${s.etat === "Validé" ? "qf-ok" : s.etat === "À valider" ? "qf-attente" : ""}">${esc(s.etat)}</span>
          <small class="qf-vide">${s.tests.length} test(s)${s.modifie_depuis_validation ? " · modifié depuis la validation" : ""}</small></summary>
        ${s.tests.map(t => `<div class="qf-ligne"><span><label class="qf-case"><input type="checkbox" data-test="${esc(t.id)}" data-de="${esc(s.fichier)}" ${Q5.sel.has(t.id) ? "checked" : ""}>
            ${esc(t.nom)}</label><small class="qf-vide">${t.cles.map(k => lienXray(k)).join(" ")}${t.bdd && t.bdd.length ? ` · <button type="button" class="qf-lien-bouton" data-scenario-bdd="${esc(t.bdd[0])}">BDD</button> · <a class="qf-lien" href="#design/${encodeURIComponent(t.bdd[0])}">Test Design</a>` : ""}${t.consomme ? " · consomme une donnée" : ""}${t.perime ? " · modifié depuis le dernier run" : ""}</small>
            ${(t.dernier || {}).statut === "FAIL" && t.dernier.message ? `<br><small class="qf-ko-texte">${esc(t.dernier.message.slice(0, 220))}</small>` : ""}</span>
          <span class="qf-boutons">${t.dernier && t.dernier.fin ? `<small class="qf-vide">${esc(date(t.dernier.fin))}</small>` : ""}${res(t)}${t.verifie ? '<span class="qf-statut qf-ok" title="Run réel réussi après la dernière modification">Vérifié</span>' : ""}
            ${(t.dernier || {}).statut === "FAIL" ? `<button type="button" class="qf-bouton qf-petit" data-rejouer="${esc(JSON.stringify([t.id]))}">Rejouer</button>${t.bdd && t.bdd.length ? `<button type="button" class="qf-bouton qf-secondaire qf-petit" data-maintenir-test="${esc(t.bdd[0])}">Maintenir</button>` : ""}`
              : !t.dernier || t.perime ? `<button type="button" class="qf-bouton qf-secondaire qf-petit" data-rejouer="${esc(JSON.stringify([t.id]))}">Exécuter</button>` : ""}</span></div>`).join("")}
      </details>`).join("") || vide("Aucun test automatisé dans le dépôt de l'application.")}`;
  }

  function brancherTests() {
    const fm = $("#qf-filtre-manuels");
    if (fm) {
      let minut;
      const appliquer = () => { Q5.filtreM = {q: fm.q.value, module: fm.module.value, sans: fm.sans.checked, n: 200}; rafraichirTests("manuels"); };
      fm.q.oninput = () => { clearTimeout(minut); minut = setTimeout(appliquer, 250); };
      fm.module.onchange = appliquer; fm.sans.onchange = appliquer;
      fm.onsubmit = e => { e.preventDefault(); appliquer(); };
      const plus = $("#qf-manuels-plus");
      if (plus) plus.onclick = () => { Q5.filtreM.n += 300; rafraichirTests("manuels"); };
    }
    const zone = $("#qf-tests-zone");
    if (!zone || !$("[data-action-tests]", zone)) return;
    const maj = () => {
      const n = Q5.sel.size;
      $("#qf-auto-n").textContent = n ? `${n} test(s) choisi(s)` : "Aucun test choisi";
      zone.querySelectorAll("[data-action-tests]").forEach(b => { b.disabled = !n; });
    };
    zone.querySelectorAll("[data-test]").forEach(c => c.onchange = () => { c.checked ? Q5.sel.add(c.dataset.test) : Q5.sel.delete(c.dataset.test); maj(); });
    zone.querySelectorAll("[data-suite]").forEach(c => c.onchange = () => {
      zone.querySelectorAll(`[data-de="${CSS.escape(c.dataset.suite)}"]`).forEach(x => { x.checked = c.checked; c.checked ? Q5.sel.add(x.dataset.test) : Q5.sel.delete(x.dataset.test); });
      maj();
    });
    const err = $("#qf-auto-erreur"), ok = $("#qf-auto-ok");
    zone.querySelectorAll("[data-action-tests]").forEach(b => b.onclick = async () => {
      const action = b.dataset.actionTests, tests = [...Q5.sel], corps = {tests};
      err.hidden = ok.hidden = true;
      if (action === "ecarter") { const m = prompt("Pourquoi écarter ces tests ? (journalisé)"); if (!m) return; corps.motif = m; }
      if (action === "maintenance") { const m = prompt("Ce qu'il faut corriger (facultatif) :", ""); if (m === null) return; corps.consigne = m; }
      if (action === "valider" && !confirm(`Valider ${tests.length} test(s) ? Un test validé entre au référentiel.`)) return;
      b.disabled = true;
      try {
        const r = await api(`/api/tests-automatises/${action}`, {method: "POST", body: corps});
        ok.textContent = action === "verifier" ? `Vérification en file d'exécution${r.run_id ? " : " + r.run_id : ""}. Suivi dans Exécution.`
          : action === "maintenance" ? "Demande de maintenance déposée pour l'agent." : action === "valider" ? "Tests validés." : "Tests écartés.";
        ok.hidden = false;
        if (action !== "verifier") { Q5.sel.clear(); rafraichirTests("automatises"); }
      } catch (e) { err.textContent = e.message; err.hidden = false; }
      finally { b.disabled = !Q5.sel.size; }
    });
    maj();
  }

  async function rafraichirTests(onglet) {
    const z = $("#qf-tests-zone");
    if (!z) return;
    z.innerHTML = onglet === "manuels" ? await tableManuels() : await tableAutomatises();
    brancherTests();
  }

  /* Plans de test : lots TNR, plan Xray de l'application, lancement de la campagne TNR. */
  /* Plans de test : UN plan choisi → derniers statuts de ses tests et évolution, exécution après exécution (copie locale
     de Xray, relue sur demande). La campagne TNR et ses lots restent accessibles en bas d'écran. */
  const PL = {plan: "", q: "", classe: "", bugs: "ouvertes"};
  const PL_CLASSES = {reussi: ["Réussi", "qf-ok"], echec: ["En échec", "qf-ko"], autre: ["Autre statut", "qf-attente"], non_execute: ["Non exécuté", ""]};
  const PL_ORDRE = ["reussi", "echec", "autre", "non_execute"];  // de bas en haut dans une barre

  function graphiquePlan(serie, total) {
    if (!serie.length) return vide("Aucune Test Execution connue pour ce plan : « Actualiser depuis Xray » les relit.");
    const l = serie.slice(-40), W = 960, H = 230, g = {h: 14, d: 10, b: 30, gche: 38};
    const zw = W - g.gche - g.d, zh = H - g.h - g.b, pas = zw / l.length, lb = Math.max(4, Math.min(28, pas - 6));
    const y = v => g.h + zh - (total ? v / total : 0) * zh;
    const grille = [0, .5, 1].map(f => `<line class="qf-pl-grille" x1="${g.gche}" x2="${W - g.d}" y1="${y(total * f)}" y2="${y(total * f)}"/>
      <text class="qf-pl-axe" x="${g.gche - 6}" y="${y(total * f) + 4}" text-anchor="end">${Math.round(total * f)}</text>`).join("");
    const chaque = Math.max(1, Math.ceil(l.length / 8));
    const barres = l.map((e, k) => {
      const x = g.gche + k * pas + (pas - lb) / 2;
      let bas = 0;
      const segs = PL_ORDRE.map(c => { const v = e[c] || 0, y1 = y(bas + v), h = y(bas) - y1; bas += v;
        return v ? `<rect class="qf-pl-${c}" x="${x.toFixed(1)}" y="${(y1 + (h > 4 ? 1 : 0)).toFixed(1)}" width="${lb.toFixed(1)}" height="${Math.max(1, h - (h > 4 ? 2 : 0)).toFixed(1)}" rx="2"/>` : ""; }).join("");
      const info = `${e.cle} · ${e.date}${e.resume ? " · " + e.resume : ""}\n${PL_ORDRE.map(c => `${PL_CLASSES[c][0]} : ${e[c] || 0}`).join(" · ")}\n${e.runs} test(s) joué(s) dans cette exécution`
        + (e.temps ? `\nTemps : ${tempsExec(e.temps) || "N/A"}` : "\nTemps : historique des statuts pas encore lu");
      return `<g class="qf-pl-barre" tabindex="0" data-info="${esc(info)}">${segs}<rect class="qf-pl-cible" x="${(g.gche + k * pas).toFixed(1)}" y="${g.h}" width="${pas.toFixed(1)}" height="${zh}"/>
        ${k % chaque === 0 || k === l.length - 1 ? `<text class="qf-pl-axe" x="${(x + lb / 2).toFixed(1)}" y="${H - 10}" text-anchor="middle">${esc(e.date.slice(5))}</text>` : ""}</g>`;
    }).join("");
    return `<div class="qf-pl-legende">${PL_ORDRE.map(c => `<span><i class="qf-pl-${c}"></i>${PL_CLASSES[c][0]}</span>`).join("")}
        <span class="qf-vide">${serie.length > l.length ? `${l.length} dernières exécutions sur ${serie.length}` : `${l.length} exécution(s)`} · état du plan après chacune</span></div>
      <div class="qf-pl-zone"><svg class="qf-pl-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Évolution des résultats des tests du plan, exécution après exécution">${grille}${barres}</svg>
        <div class="qf-pl-bulle" id="qf-pl-bulle" hidden></div></div>`;
  }

  /* Temps passé dans chaque statut (historique des statuts lu dans Jira) : une frise proportionnelle, puis le total par
     statut. Sans historique : dit, jamais estimé. */
  const PL_STATUT_CLASSE = {a_cadrer: "qf-pl-non_execute", a_faire: "qf-pl-non_execute", en_cours: "qf-pf-b", cloture: "qf-pl-reussi", termine: "qf-pl-reussi",
    pause: "qf-pl-autre", stopped: "qf-pl-echec", annule: "qf-acc-vide", autre: "qf-acc-vide"};
  function tempsStatuts(t, titre, mesures) {
    if (!t) return `<div class="qf-carte" style="margin-bottom:12px"><h3>${esc(titre)}</h3>${vide("Historique des statuts pas encore lu pour ce ticket : « Actualiser depuis Xray » le récupère dans Jira.")}</div>`;
    const total = t.periodes.reduce((a, x) => a + x.duree_s, 0);
    return `<div class="qf-carte" style="margin-bottom:12px"><h3>${esc(titre)}</h3>
      ${t.historique ? "" : `<p class="qf-vide">Aucun changement de statut enregistré : le ticket est resté dans son statut depuis sa création.</p>`}
      <div class="qf-pl-frise" role="img" aria-label="Statuts successifs, largeur proportionnelle au temps passé">${t.periodes.map(x => `<i class="${PL_STATUT_CLASSE[x.classe] || "qf-acc-vide"}" style="flex:${Math.max(x.duree_s, total / 200 || 1)}"
        title="${esc(x.statut)} : ${dureePf(x.duree_s)}${x.ouverte ? " (en cours)" : ""} — du ${esc(new Date(x.debut).toLocaleString("fr-FR"))}${x.fin ? " au " + esc(new Date(x.fin).toLocaleString("fr-FR")) : ""}"></i>`).join("")}</div>
      <div class="qf-pl-temps">${t.par_statut.map(x => `<div><span class="qf-pl-pastille ${PL_STATUT_CLASSE[x.classe] || "qf-acc-vide"}"></span><b>${dureePf(x.duree_s)}</b>
        <span>${esc(x.statut)}${x.en_cours ? " · en cours" : ""}${x.passages > 1 ? ` · ${x.passages} passages` : ""}</span></div>`).join("")}</div>
      ${mesures ? `<p class="qf-vide">${mesures(t.mesures)}</p>` : ""}</div>`;
  }
  const tempsExec = t => !t ? "" : !t.historique ? "Aucun changement de statut enregistré" : [["attente_s", "avant démarrage"], ["actif_s", "actif"], ["pause_s", "en pause"], ["stopped_s", "en Stopped"], ["totale_s", "au total"]]
    .filter(([k]) => t.mesures[k] != null).map(([k, l]) => `${dureePf(t.mesures[k])} ${l}`).join(" · ") + (t.mesures.reprises ? ` · ${t.mesures.reprises} reprise(s)` : "");

  function tablePlan(tests) {
    const q = PL.q.trim().toLowerCase();
    const l = tests.filter(t => (!PL.classe || t.classe === PL.classe) && (!q || `${t.cle} ${t.resume}`.toLowerCase().includes(q)));
    if (!l.length) return vide(tests.length ? "Aucun test ne correspond à ces filtres." : "Ce plan n'a aucun test connu : « Actualiser depuis Xray » le relit.");
    return `<p class="qf-vide">${l.length} test(s)${l.length !== tests.length ? ` sur ${tests.length}` : ""}</p>
      <table class="qf-table"><thead><tr><th>Test</th><th>Dernier statut</th><th>Le</th><th>Dans</th><th title="Les 12 dernières exécutions du plan, de la plus ancienne à la plus récente">Historique</th><th>Anomalies ouvertes</th></tr></thead><tbody>
      ${l.slice(0, 300).map(t => `<tr><td>${lienXray(t.cle)}<br><small class="qf-vide">${esc(t.resume)}</small></td>
        <td><span class="qf-statut ${PL_CLASSES[t.classe][1]}">${esc(t.statut || PL_CLASSES[t.classe][0])}</span></td><td>${esc(t.date || "—")}</td><td>${t.execution ? lienXray(t.execution) : "—"}</td>
        <td><span class="qf-pl-histo">${t.historique.map(c => `<i class="${c ? `qf-pl-${c}` : "qf-pl-absent"}" title="${c ? PL_CLASSES[c][0] : "pas dans cette exécution"}"></i>`).join("")}</span></td>
        <td>${(t.anomalies || []).map(lienXray).join(" ") || '<span class="qf-vide">—</span>'}</td></tr>`).join("")}</tbody></table>
      ${l.length > 300 ? `<p class="qf-vide">300 premiers affichés : affine la recherche.</p>` : ""}`;
  }

  /* Anomalies du plan : déclarées par les QE dans Jira (sur un résultat de test, ou liées au plan / à une exécution / à
     un test). L'atelier les AFFICHE avec leur statut et leur assignation à jour ; il n'en crée aucune. */
  function anomaliesPlan(s) {
    const l = (s.bugs || []).filter(b => PL.bugs === "toutes" || (PL.bugs === "fermees" ? b.ferme : !b.ferme));
    const ouvertes = (s.bugs || []).filter(b => !b.ferme).length;
    return `<div class="qf-tache-tete"><h3 style="margin:0">Anomalies du plan <small class="qf-vide">${ouvertes} ouverte(s) · ${(s.bugs || []).length - ouvertes} fermée(s)</small></h3>
        <div class="qf-ligne-form"><select class="qf-champ" id="qf-pl-bugs" style="max-width:150px" aria-label="Anomalies affichées"><option value="ouvertes" ${PL.bugs === "ouvertes" ? "selected" : ""}>Ouvertes</option>
            <option value="fermees" ${PL.bugs === "fermees" ? "selected" : ""}>Fermées</option><option value="toutes" ${PL.bugs === "toutes" ? "selected" : ""}>Toutes</option></select>
          <button type="button" class="qf-bouton qf-secondaire qf-petit" id="qf-pl-anomalies" title="Relit dans Jira le statut et l'assignation des anomalies du plan (lecture seule)">Actualiser depuis Jira</button></div></div>
      <p class="qf-vide">${s.bugs_lus ? `Relues dans Jira le ${esc(date(s.bugs_lus))}.` : "Pas encore relues dans Jira pour ce plan : ce qui suit vient des résultats de test déjà en copie locale."}
        Les anomalies se déclarent dans Jira ; l'atelier n'en crée aucune.</p>
      ${l.length ? `<table class="qf-table"><thead><tr><th>Anomalie</th><th>Statut</th><th>Priorité</th><th>Assignée à</th><th>Créée</th><th>Tests concernés</th><th>Exécutions</th></tr></thead><tbody>
        ${l.map(b => `<tr><td>${lienXray(b.cle)}<br><small class="qf-vide">${esc(b.resume || "")}</small></td>
          <td><span class="qf-statut ${b.ferme ? "qf-ok" : "qf-attente"}">${esc(b.statut || (b.ferme ? "Fermée" : "Ouverte"))}</span></td><td>${esc(b.priorite || "—")}</td>
          <td>${b.assigne ? esc(b.assigne) : '<span class="qf-ko-texte">non assignée</span>'}</td><td>${esc((b.cree || "").slice(0, 10) || "—")}</td>
          <td>${(b.tests || []).slice(0, 6).map(lienXray).join(" ") || '<span class="qf-vide">—</span>'}${(b.tests || []).length > 6 ? ` <small class="qf-vide">+${b.tests.length - 6}</small>` : ""}</td>
          <td>${(b.executions || []).slice(-3).map(lienXray).join(" ") || '<span class="qf-vide">—</span>'}</td></tr>`).join("")}</tbody></table>`
        : vide((s.bugs || []).length ? "Aucune anomalie dans ce filtre." : "Aucune anomalie connue pour ce plan.")}`;
  }

  /* Plans de test › Couverture des US : pour les squads de l'application et un sprint, chaque US avec son statut Jira,
     ses tests liés et leur dernier résultat. Une US sans test se couvre dans Concevoir › User Stories. */
  const CU = {espace: "", sprint: "", q: "", etat: "", pret: false};
  const CU_ETATS = {sans_test: ["Sans test", ""], echec: ["Test en échec", "qf-ko"], non_execute: ["Tests non exécutés", "qf-attente"], partiel: ["En partie réussie", "qf-attente"], reussi: ["Tests réussis", "qf-ok"]};
  const ONGLETS_PLANS = [["", "Résultats d'un plan"], ["us", "Couverture des US"], ["bugs", "Anomalies"]];
  const navPlans = v => `<nav class="qf-onglets" aria-label="Vue des plans">${ONGLETS_PLANS.map(([k, l]) => `<a href="#plans${k ? "/" + k : ""}" ${k === v ? 'aria-current="page"' : ""}>${l}</a>`).join("")}</nav>`;

  function cuOptionsSprint() {
    const sp = (S.us || {}).sprints;
    if (!sp) return `<option value="">Lecture des sprints…</option>`;
    const etat = {active: "en cours", future: "à venir", closed: "terminé"};
    return `<option value="">Tous les sprints</option>` + ((S.us || {}).espaces || []).filter(e => !CU.espace || e.projet_jira === CU.espace).map(e => {
      const l = (sp[e.projet_jira] || {}).sprints || [];
      return l.length ? `<optgroup label="${esc(e.nom || e.projet_jira)}">${l.map(x => `<option value="${esc(x.id)}" ${String(x.id) === CU.sprint ? "selected" : ""}>${esc(x.nom)} · ${etat[x.etat] || esc(x.etat)}</option>`).join("")}</optgroup>` : "";
    }).join("");
  }

  // barres horizontales : une ligne par groupe, US couvertes (vert) et sans test (gris), nombres écrits en clair
  function cuBarres(groupes, titre) {
    if (!groupes.length) return "";
    const max = Math.max(1, ...groupes.map(g => g.us));
    return `<div class="qf-carte"><h3>${esc(titre)}</h3><div class="qf-cu-leg"><span><i class="qf-pl-reussi"></i>US avec au moins un test</span><span><i class="qf-pl-non_execute"></i>US sans test</span></div>
      ${groupes.slice(0, 12).map(g => `<div class="qf-cu-rang" title="${esc(g.nom)} : ${g.couvertes} couverte(s), ${g.sans_test} sans test, ${g.tests} test(s) lié(s)">
        <span class="qf-cu-nom">${esc(g.nom)}</span>
        <span class="qf-cu-piste"><span class="qf-cu-barre" style="width:${(100 * g.us / max).toFixed(1)}%">${g.couvertes ? `<i class="qf-pl-reussi" style="flex:${g.couvertes}"></i>` : ""}${g.sans_test ? `<i class="qf-pl-non_execute" style="flex:${g.sans_test}"></i>` : ""}</span></span>
        <span class="qf-cu-val"><b>${g.couvertes}</b> / ${g.us}</span></div>`).join("")}</div>`;
  }

  function cuTable(c) {
    const q = CU.q.trim().toLowerCase();
    const l = c.us.filter(u => (!CU.etat || (!u.annulee && (CU.etat === "couverte" ? u.tests > 0 : u.etat === CU.etat))) && (!q || `${u.cle} ${u.resume} ${u.assigne} ${u.statut_jira}`.toLowerCase().includes(q)));
    if (!l.length) return vide(c.us.length ? "Aucune US ne correspond à ces filtres." : "Aucune US connue pour ce sprint : « Récupérer depuis Jira » les lit.");
    return `<p class="qf-vide">${l.length} US${l.length !== c.us.length ? ` sur ${c.us.length}` : ""}</p>
      <table class="qf-table"><thead><tr><th>User Story</th><th>Squad</th><th>Statut Jira</th><th>Assignée à</th><th>Tests liés</th><th>Dernier résultat des tests</th><th>Conception</th><th></th></tr></thead><tbody>
      ${l.map(u => `<tr class="${u.annulee ? "qf-cu-annulee" : ""}"><td>${lienXray(u.cle)}<br><small class="qf-vide">${esc(u.resume)}</small></td><td>${esc(u.squad)}</td><td>${esc(u.statut_jira || "—")}${u.annulee ? ' <small class="qf-vide">· hors du taux</small>' : ""}</td><td>${esc(u.assigne || "—")}</td>
        <td><b class="${u.tests ? "" : "qf-ko-texte"}">${u.tests}</b>${u.tests ? `<br><small class="qf-vide qf-mono">${u.tests_lies.slice(0, 3).map(esc).join(", ")}${u.tests > 3 ? "…" : ""}</small>` : ""}</td>
        <td>${u.tests ? `${partsBarre([[u.resultats.reussi, "qf-pl-reussi", "réussis"], [u.resultats.echec, "qf-pl-echec", "en échec"], [u.resultats.autre, "qf-pl-autre", "autre statut"], [u.resultats.non_execute, "qf-pl-non_execute", "non exécutés"]], u.tests, "Derniers résultats des tests de " + u.cle)}
          <small class="qf-vide">${u.resultats.reussi} réussi(s) · ${u.resultats.echec} en échec · ${u.resultats.non_execute} non exécuté(s)</small>` : `<span class="qf-statut">${CU_ETATS.sans_test[0]}</span>`}</td>
        <td><small>${esc(u.conception || "—")}${u.cas ? ` · ${u.cas} cas` : ""}</small></td>
        <td><a class="qf-bouton qf-petit ${u.tests || u.annulee ? "qf-secondaire" : ""}" href="#us/${encodeURIComponent(u.cle)}" title="${u.tests || u.annulee ? "Ouvrir la fiche de l'US" : "Concevoir ses cas de test dans Concevoir › User Stories"}">${u.tests || u.annulee ? "Ouvrir" : "Couvrir →"}</a></td></tr>`).join("")}</tbody></table>`;
  }

  async function ecranCouvertureUs() {
    if (!S.us) S.us = {espaces: ((await api("/api/testabilite/espaces").catch(() => ({}))).espaces) || [], file: [], sprints: null};
    const c = await api(`/api/testabilite/couverture?espace=${encodeURIComponent(CU.espace)}&sprint=${encodeURIComponent(CU.sprint)}`);
    S.couvertureUs = c;
    const k = c.kpi, tuile = (v, l, cls = "") => `<div class="qf-carte qf-kpi"><b class="${cls}">${v ?? "—"}</b><span>${l}</span></div>`;
    return `<h1 class="qf-titre">Plans de test</h1>
      <p class="qf-sous">Couverture des User Stories par les tests : les US des squads de l'application, sprint par sprint, avec leurs tests liés dans Jira.</p>
      ${navPlans("us")}
      ${S.us.espaces.length ? "" : `<p class="qf-erreur">Aucune squad réglée pour cette application : Paramètres › Configuration › Politique des US.</p>`}
      <div class="qf-carte qf-ligne-form" style="margin-bottom:12px;align-items:flex-end">
        <label class="qf-us-champ">Squad (projet Jira)<select class="qf-champ" id="qf-cu-espace"><option value="">Toutes les squads</option>${S.us.espaces.map(e => `<option value="${esc(e.projet_jira)}" ${e.projet_jira === CU.espace ? "selected" : ""}>${esc(e.nom || e.projet_jira)} · ${esc(e.projet_jira)}</option>`).join("")}</select></label>
        <label class="qf-us-champ">Sprint<select class="qf-champ" id="qf-cu-sprint">${cuOptionsSprint()}</select></label>
        <button type="button" class="qf-bouton qf-secondaire" id="qf-cu-jira" title="Lit dans Jira (lecture seule) les US du sprint choisi, avec leurs tests liés">Récupérer depuis Jira</button></div>
      <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p><p class="qf-vide" id="qf-cu-bilan" hidden></p>
      <div class="qf-kpis">${tuile(k.us, "US")}${tuile(k.couvertes, "avec au moins un test", "qf-ok")}${tuile(k.sans_test, "sans test", k.sans_test ? "qf-ko" : "")}
        ${tuile(k.taux == null ? "—" : k.taux + " %", "de couverture")}${tuile(k.tests, "tests liés")}${tuile(k.en_echec, "US avec un test en échec", k.en_echec ? "qf-ko" : "")}${tuile(k.en_conception, "sans test, en conception")}${k.annulees ? tuile(k.annulees, "annulées, hors du taux") : ""}</div>
      <div class="qf-grille2" style="margin-bottom:12px">${cuBarres(c.par_statut, "Couverture par statut Jira")}${CU.espace ? "" : cuBarres(c.par_squad, "Couverture par squad")}</div>
      <div class="qf-carte"><div class="qf-tache-tete"><h3 style="margin:0">User Stories</h3>
          <div class="qf-ligne-form"><input class="qf-champ" id="qf-cu-q" type="search" placeholder="Clé, titre, statut, responsable" value="${esc(CU.q)}" style="max-width:240px">
            <select class="qf-champ" id="qf-cu-etat" style="max-width:190px" aria-label="Filtrer les US"><option value="">Toutes</option><option value="sans_test" ${CU.etat === "sans_test" ? "selected" : ""}>Sans test (${k.sans_test})</option>
              <option value="couverte" ${CU.etat === "couverte" ? "selected" : ""}>Avec test (${k.couvertes})</option><option value="echec" ${CU.etat === "echec" ? "selected" : ""}>Test en échec (${k.en_echec})</option></select></div></div>
        <div id="qf-cu-table">${cuTable(c)}</div></div>
      <p class="qf-note">« Tests liés » : les tests rattachés à l'US dans Jira (lien de couverture). « Dernier résultat » : le dernier run connu de chaque test dans la copie locale des Test Executions Xray.
        Une US sans test se couvre dans <a class="qf-lien" href="#us">Concevoir › User Stories</a>.</p>`;
  }

  function brancherCouvertureUs() {
    const z = $("#qf-cu-table");
    if (!z) return;
    const sel = $("#qf-cu-sprint"), redessiner = () => { z.innerHTML = cuTable(S.couvertureUs); };
    $("#qf-cu-espace").onchange = ev => { CU.espace = ev.target.value; CU.sprint = ""; afficher(); };
    sel.onchange = () => { CU.sprint = sel.value; afficher(); };
    $("#qf-cu-q").oninput = ev => { CU.q = ev.target.value; redessiner(); };
    $("#qf-cu-etat").onchange = ev => { CU.etat = ev.target.value; redessiner(); };
    if (!S.us.sprints) api("/api/testabilite/sprints").then(sp => {
      S.us.sprints = sp;
      if (!CU.pret) {  // première ouverture : le sprint en cours de la première squad qui en a un
        CU.pret = true;
        const actif = (S.us.espaces || []).map(e => ((sp[e.projet_jira] || {}).sprints || []).find(x => x.etat === "active")).find(Boolean);
        if (actif && !CU.sprint) { CU.sprint = String(actif.id); return afficher(); }
      }
      if ($("#qf-cu-sprint")) $("#qf-cu-sprint").innerHTML = cuOptionsSprint();
    }).catch(() => { S.us.sprints = {}; if ($("#qf-cu-sprint")) $("#qf-cu-sprint").innerHTML = cuOptionsSprint(); });
    $("#qf-cu-jira").onclick = async ev => {
      const b = ev.currentTarget, bilan = $("#qf-cu-bilan");
      b.disabled = true; b.textContent = "Lecture de Jira…"; erreur("");
      try {
        const r = await api("/api/testabilite/detecter", {method: "POST", body: CU.sprint ? {sprint: CU.sprint} : {}});
        CU.bilan = `${r.us} US lue(s) dans Jira (${r.portee}) : ${r.nouvelles} nouvelle(s), ${r.deja_couvertes} déjà couverte(s).`;
        await afficher();
        const y = $("#qf-cu-bilan"); if (y) { y.hidden = false; y.textContent = CU.bilan; }
      } catch (err) { erreur(err.message); b.disabled = false; b.textContent = "Récupérer depuis Jira"; }
    };
  }

  /* Plans de test › Anomalies : les bugs déclarés dans Jira par les QE, vus par squad (ouvertes, fermées, délai de
     résolution, non assignées) et par qualification. Seule écriture : la qualification d'un bug, son étiquette Jira. */
  const AN = {squad: "", etat: "ouvertes", qualif: "", q: ""};
  const jours = v => v == null ? "—" : `${String(v).replace(".", ",")} j`;

  function anBarres(groupes, cle, titre, note) {
    if (!groupes.length) return "";
    const max = Math.max(1, ...groupes.map(g => g.anomalies));
    return `<div class="qf-carte"><h3>${esc(titre)}</h3><div class="qf-cu-leg"><span><i class="qf-pl-echec"></i>Ouvertes</span><span><i class="qf-pl-reussi"></i>Fermées</span></div>
      ${groupes.slice(0, 12).map(g => `<div class="qf-cu-rang" title="${esc(g[cle])} : ${g.ouvertes} ouverte(s), ${g.fermees} fermée(s)${g.delai_moyen_j != null ? `, résolues en ${jours(g.delai_moyen_j)} en moyenne` : ""}">
        <span class="qf-cu-nom">${esc(g[cle])}</span>
        <span class="qf-cu-piste"><span class="qf-cu-barre" style="width:${(100 * g.anomalies / max).toFixed(1)}%">${g.ouvertes ? `<i class="qf-pl-echec" style="flex:${g.ouvertes}"></i>` : ""}${g.fermees ? `<i class="qf-pl-reussi" style="flex:${g.fermees}"></i>` : ""}</span></span>
        <span class="qf-cu-val"><b>${g.ouvertes}</b> / ${g.anomalies}</span></div>`).join("")}${note ? `<p class="qf-vide">${note}</p>` : ""}</div>`;
  }

  function anTable(v) {
    const q = AN.q.trim().toLowerCase();
    const l = v.anomalies.filter(b => (!AN.squad || b.squad === AN.squad) && (AN.etat === "toutes" || (AN.etat === "fermees" ? b.ferme : !b.ferme))
      && (!AN.qualif || (AN.qualif === "aucune" ? !b.qualification : b.qualification === AN.qualif)) && (!q || `${b.cle} ${b.resume} ${b.assigne} ${b.statut}`.toLowerCase().includes(q)));
    if (!l.length) return vide(v.anomalies.length ? "Aucune anomalie ne correspond à ces filtres." : "Aucune anomalie connue : elles viennent des résultats de test et des plans lus dans Xray.");
    const options = b => `<option value="">— à qualifier —</option>${v.qualifications.map(x => `<option value="${esc(x.valeur)}" ${x.valeur === b.qualification ? "selected" : ""}>${esc(x.libelle)}</option>`).join("")}
      ${b.qualification && !v.qualifications.some(x => x.valeur === b.qualification) ? `<option value="${esc(b.qualification)}" selected>${esc(b.qualification_libelle)}</option>` : ""}<option value="__autre">Préciser…</option>`;
    return `<p class="qf-vide">${l.length} anomalie(s)${l.length !== v.anomalies.length ? ` sur ${v.anomalies.length}` : ""}</p>
      <table class="qf-table"><thead><tr><th>Anomalie</th><th>Squad</th><th>Statut</th><th>Priorité</th><th>Assignée à</th><th>Créée</th><th title="Résolue : de la création à la résolution. Ouverte : depuis sa création.">Délai</th><th style="width:200px">Qualification</th></tr></thead><tbody>
      ${l.slice(0, 300).map(b => `<tr><td>${lienXray(b.cle)}<br><small class="qf-vide">${esc(b.resume)}</small></td><td>${esc(b.squad)}</td>
        <td><span class="qf-statut ${b.ferme ? "qf-ok" : "qf-attente"}">${esc(b.statut || (b.ferme ? "Fermée" : "Ouverte"))}</span></td><td>${esc(b.priorite || "—")}</td>
        <td>${b.assigne ? esc(b.assigne) : (b.ferme ? "—" : '<span class="qf-ko-texte">non assignée</span>')}</td><td>${esc(b.cree || "—")}</td>
        <td>${b.ferme ? (b.delai_j != null ? `résolue en ${jours(b.delai_j)}` : "—") : (b.age_j != null ? `ouverte depuis ${jours(b.age_j)}` : "—")}</td>
        <td><select class="qf-champ qf-an-qualif" data-cle="${esc(b.cle)}" data-avant="${esc(b.qualification)}" aria-label="Qualification de ${esc(b.cle)}">${options(b)}</select></td></tr>`).join("")}</tbody></table>
      ${l.length > 300 ? `<p class="qf-vide">300 premières affichées : affine les filtres.</p>` : ""}`;
  }

  async function ecranAnomalies() {
    const v = await api("/api/anomalies");
    S.anomalies = v;
    const k = v.kpi, tuile = (x, l, cls = "") => `<div class="qf-carte qf-kpi"><b class="${cls}">${x ?? "—"}</b><span>${l}</span></div>`;
    const squads = v.par_squad.map(g => g.squad);
    return `<h1 class="qf-titre">Plans de test</h1>
      <p class="qf-sous">Les anomalies déclarées dans Jira pour l'application : où elles en sont, squad par squad, et pourquoi elles sont arrivées.</p>
      ${navPlans("bugs")}
      <div class="qf-carte qf-ligne-form" style="margin-bottom:12px;align-items:center">
        <span class="qf-vide" style="flex:1">${v.lu ? `Relues dans Jira le ${esc(date(v.lu))}.` : "Pas encore relues dans Jira : statuts, délais et étiquettes viennent de la copie locale des exécutions."}
          Les anomalies se déclarent dans Jira ; ici, seule leur qualification s'écrit (une étiquette <span class="qf-mono">qualif-…</span>).</span>
        <button type="button" class="qf-bouton qf-secondaire" id="qf-an-actualiser" title="Relit dans Jira le statut, l'assignation, les dates et les étiquettes (lecture seule)">Actualiser depuis Jira</button></div>
      <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p>
      <div class="qf-kpis">${tuile(k.anomalies, "anomalies")}${tuile(k.ouvertes, "ouvertes", k.ouvertes ? "qf-ko" : "")}${tuile(k.fermees, "fermées", "qf-ok")}
        ${tuile(jours(k.delai_moyen_j), `de résolution en moyenne${k.resolues_mesurees ? ` (${k.resolues_mesurees} mesurée(s))` : ""}`)}${tuile(jours(k.age_moyen_j), "d'âge moyen des ouvertes")}
        ${tuile(k.non_assignees, "ouvertes non assignées", k.non_assignees ? "qf-ko" : "")}${tuile(`${k.qualifiees} / ${k.anomalies}`, "qualifiées")}</div>
      <div class="qf-grille2" style="margin-bottom:12px">${anBarres(v.par_squad, "squad", "Anomalies par squad")}${anBarres(v.par_qualification, "libelle", "Anomalies par qualification", "La qualification dit pourquoi l'anomalie est arrivée : c'est ce qui permet d'agir en amont.")}</div>
      <div class="qf-carte" style="margin-bottom:12px"><h3>Indicateurs par squad</h3>
        <table class="qf-table"><thead><tr><th>Squad</th><th>Anomalies</th><th>Ouvertes</th><th>Fermées</th><th>Ouvertes non assignées</th><th>Délai moyen de résolution</th><th>Âge moyen des ouvertes</th><th>Qualifiées</th></tr></thead><tbody>
        ${v.par_squad.map(g => `<tr><td><button type="button" class="qf-lien-bouton" data-an-squad="${esc(g.squad)}">${esc(g.squad)}</button></td><td>${g.anomalies}</td><td><b class="${g.ouvertes ? "qf-ko-texte" : ""}">${g.ouvertes}</b></td><td>${g.fermees}</td>
          <td>${g.non_assignees || "—"}</td><td>${jours(g.delai_moyen_j)}${g.resolues_mesurees ? ` <small class="qf-vide">sur ${g.resolues_mesurees}</small>` : ""}</td><td>${jours(g.age_moyen_j)}</td><td>${g.qualifiees} / ${g.anomalies}</td></tr>`).join("")}</tbody></table></div>
      <div class="qf-carte"><div class="qf-tache-tete"><h3 style="margin:0">Anomalies</h3>
          <div class="qf-ligne-form"><input class="qf-champ" id="qf-an-q" type="search" placeholder="Clé, titre, responsable" value="${esc(AN.q)}" style="max-width:200px">
            <select class="qf-champ" id="qf-an-squad" style="max-width:190px" aria-label="Squad"><option value="">Toutes les squads</option>${squads.map(x => `<option ${x === AN.squad ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>
            <select class="qf-champ" id="qf-an-etat" style="max-width:130px" aria-label="État"><option value="ouvertes" ${AN.etat === "ouvertes" ? "selected" : ""}>Ouvertes</option><option value="fermees" ${AN.etat === "fermees" ? "selected" : ""}>Fermées</option><option value="toutes" ${AN.etat === "toutes" ? "selected" : ""}>Toutes</option></select>
            <select class="qf-champ" id="qf-an-qualif" style="max-width:190px" aria-label="Qualification"><option value="">Toutes qualifications</option><option value="aucune" ${AN.qualif === "aucune" ? "selected" : ""}>À qualifier</option>
              ${v.qualifications.map(x => `<option value="${esc(x.valeur)}" ${x.valeur === AN.qualif ? "selected" : ""}>${esc(x.libelle)}</option>`).join("")}</select></div></div>
        <div id="qf-an-table">${anTable(v)}</div></div>`;
  }

  function brancherAnomalies() {
    const z = $("#qf-an-table");
    if (!z) return;
    const redessiner = () => { z.innerHTML = anTable(S.anomalies); };
    const lier = (id, cle, ev = "onchange") => { const e = $(id); if (e) e[ev] = () => { AN[cle] = e.value; redessiner(); }; };
    lier("#qf-an-q", "q", "oninput"); lier("#qf-an-squad", "squad"); lier("#qf-an-etat", "etat"); lier("#qf-an-qualif", "qualif");
    document.querySelectorAll("[data-an-squad]").forEach(b => b.onclick = () => { AN.squad = b.dataset.anSquad; $("#qf-an-squad").value = AN.squad; redessiner(); z.scrollIntoView({behavior: "smooth", block: "start"}); });
    const ac = $("#qf-an-actualiser");
    ac.onclick = async () => {
      ac.disabled = true; ac.textContent = "Lecture de Jira…"; erreur("");
      try { await api("/api/anomalies/actualiser", {method: "POST", body: {}}); afficher(); }
      catch (err) { ac.disabled = false; ac.textContent = "Actualiser depuis Jira"; erreur(err.message); }
    };
    z.addEventListener("change", async ev => {
      const sel = ev.target.closest("select.qf-an-qualif");
      if (!sel) return;
      const cle = sel.dataset.cle, avant = sel.dataset.avant;
      let texte = sel.value;
      erreur("");
      try {
        if (texte === "__autre") {  // saisie libre : ramenée à une qualification existante si c'en est un synonyme
          const saisi = prompt(`Qualification de ${cle} : en quelques mots.`);
          if (!saisi || !saisi.trim()) { sel.value = avant; return; }
          const r = await api(`/api/anomalies/resoudre?texte=${encodeURIComponent(saisi.trim())}`);
          const message = r.nouvelle ? `« ${saisi.trim()} » ne correspond à aucune qualification connue.` + String.fromCharCode(10) + `Créer la qualification « ${r.libelle} » (étiquette ${r.etiquette}) et la poser sur ${cle} ?`
            : `« ${saisi.trim()} » correspond à la qualification existante « ${r.libelle} » (étiquette ${r.etiquette}).` + String.fromCharCode(10) + `La poser sur ${cle} ? Aucune nouvelle étiquette n'est créée.`;
          if (!confirm(message)) { sel.value = avant; return; }
          texte = saisi.trim();
        } else if (!confirm(texte ? `Poser l'étiquette qualif-${texte} sur ${cle} dans Jira ?` : `Retirer la qualification de ${cle} dans Jira ?`)) { sel.value = avant; return; }
        sel.disabled = true;
        await api(`/api/anomalies/${encodeURIComponent(cle)}/qualifier`, {method: "POST", body: {texte}});
        const y = window.scrollY, pr = $("#qf-principal"), yp = pr ? pr.scrollTop : 0;
        await afficher(); window.scrollTo(0, y); const q2 = $("#qf-principal"); if (q2) q2.scrollTop = yp;
      } catch (err) { sel.disabled = false; sel.value = avant; erreur(err.message); }
    });
  }

  async function ecranPlans(arg) {
    if (arg === "us") return ecranCouvertureUs();
    if (arg === "bugs") return ecranAnomalies();
    const [liste, d] = await Promise.all([api("/api/centre/plans-suivis").catch(() => []), api("/api/lots").catch(e => ({erreur: e.message}))]);
    if (!liste.some(p => p.cle === PL.plan)) PL.plan = (liste[0] || {}).cle || "";
    const s = PL.plan ? await api(`/api/centre/plan/${encodeURIComponent(PL.plan)}`).catch(e => ({erreur: e.message})) : null;
    S.plans = {liste, suivi: s};
    const k = (s || {}).kpi || {}, c = d.conventions || {}, sc = d.scenarios || [];
    const tuile = (v, l, cls = "") => `<div class="qf-carte qf-kpi"><b class="${cls}">${v ?? "—"}</b><span>${l}</span></div>`;
    const lotsNonVides = (d.lots || []).map(l => [l, sc.filter(x => x.lot === l.id)]).filter(([, sl]) => sl.length);
    const sansLot = sc.filter(x => x.lot === "sans-lot");
    return `<h1 class="qf-titre">Plans de test</h1>
      <p class="qf-sous">Les résultats d'un Test Plan Xray : le dernier statut de chacun de ses tests, et leur évolution exécution après exécution.</p>
      ${navPlans("")}
      <div class="qf-carte qf-ligne-form" style="margin-bottom:12px;align-items:flex-end">
        <label class="qf-us-champ" style="flex:3">Plan<select class="qf-champ" id="qf-pl-plan">${liste.map(p => `<option value="${esc(p.cle)}" ${p.cle === PL.plan ? "selected" : ""}>${esc(p.cle)}${p.roles.length ? " · " + esc(p.roles.join(", ")) : ""}${p.resume ? " · " + esc(p.resume) : ""} (${p.executions} exécution(s))</option>`).join("") || '<option value="">Aucun plan connu</option>'}</select></label>
        <button type="button" class="qf-bouton qf-secondaire" id="qf-pl-actualiser" ${PL.plan ? "" : "disabled"} title="Relit ce plan, ses tests et ses Test Executions dans Xray (lecture seule)">Actualiser depuis Xray</button>
        ${PL.plan ? `<span>${lienXray(PL.plan)}</span>` : ""}</div>
      <p class="qf-erreur" id="qf-plans-erreur" role="alert" hidden></p><p class="qf-ok-texte" id="qf-plans-ok" hidden></p>
      ${!s ? vide("Aucun plan : règle le plan TNR de l'application, ou publie un run chatbot.") : s.erreur ? `<p class="qf-erreur">${esc(s.erreur)}</p>` : `
        ${s.plan.connu ? `<p class="qf-vide">${esc(s.plan.resume || "")}${s.plan.statut ? ` · ${esc(s.plan.statut)}` : ""}${s.plan.lu ? ` · relu dans Xray le ${esc(date(s.plan.lu))}` : ""}</p>`
          : `<p class="qf-carte qf-us-alerte">Ce plan n'a pas encore été lu dans Xray pour cette application${k.executions ? " : ce qui suit vient des exécutions déjà en copie locale" : ""}. « Actualiser depuis Xray » lit ses tests et ses exécutions.</p>`}
        <div class="qf-kpis">${tuile(k.tests, "tests du plan")}${tuile(k.reussi, "réussis", "qf-ok")}${tuile(k.echec, "en échec", "qf-ko")}${tuile(k.non_execute, "non exécutés")}
          ${tuile(k.taux_reussite == null ? "—" : k.taux_reussite + " %", "de réussite (tests exécutés)")}${tuile(k.avancement == null ? "—" : k.avancement + " %", "d'avancement")}${tuile(k.executions, "exécutions")}${tuile(k.derniere || "—", "dernière exécution")}</div>
        ${tempsStatuts(s.temps, "Temps passé par le plan dans chaque statut", m => `Cadrage : <b>${dureePf(m.cadrage_s)}</b> · Campagne : <b>${dureePf(m.campagne_s)}</b> · Cycle complet : <b>${dureePf(m.cycle_s)}</b>
          <span class="qf-vide"> — une durée n'est arrêtée qu'une fois l'étape terminée, sinon N/A.</span>`)}
        <div class="qf-carte" style="margin-bottom:12px"><h3>Évolution des résultats du plan</h3>${graphiquePlan(s.serie, k.tests)}
          <details class="qf-pl-durees"><summary>Temps passé par chaque exécution dans ses statuts (${s.serie.filter(x => x.temps && x.temps.historique).length} sur ${s.serie.length} historisée(s))</summary>
            <table class="qf-table"><thead><tr><th>Exécution</th><th>Créée</th><th>Statut</th><th>Avant démarrage</th><th>Actif</th><th>Pause</th><th>Stopped</th><th>Durée totale</th><th>Reprises</th></tr></thead><tbody>
            ${s.serie.slice().reverse().slice(0, 80).map(x => { const m = (x.temps || {}).mesures || {}; return `<tr><td>${lienXray(x.cle)}<br><small class="qf-vide">${esc(x.resume)}</small></td><td>${esc(x.date)}</td><td>${esc(x.statut || "—")}</td>
              <td>${dureePf(m.attente_s)}</td><td>${dureePf(m.actif_s)}</td><td>${dureePf(m.pause_s)}</td><td>${dureePf(m.stopped_s)}</td><td>${dureePf(m.totale_s)}</td><td>${m.reprises ?? "N/A"}</td></tr>`; }).join("")}</tbody></table>
            <p class="qf-vide">N/A : pas d'historique de statut pour cette exécution, ou étape pas encore terminée. « Actualiser depuis Xray » lit l'historique du plan et de ses 60 exécutions les plus récentes.</p></details></div>
        <div class="qf-carte"><div class="qf-tache-tete"><h3 style="margin:0">Tests du plan</h3>
            <div class="qf-ligne-form"><input class="qf-champ" id="qf-pl-q" type="search" placeholder="Clé ou titre" value="${esc(PL.q)}" style="max-width:220px">
              <select class="qf-champ" id="qf-pl-classe" style="max-width:170px" aria-label="Filtrer par dernier statut"><option value="">Tous les statuts</option>${PL_ORDRE.map(x => `<option value="${x}" ${x === PL.classe ? "selected" : ""}>${PL_CLASSES[x][0]} (${k[x] ?? 0})</option>`).join("")}</select></div></div>
          <div id="qf-pl-tests">${tablePlan(s.tests)}</div></div>
        <div class="qf-carte" style="margin-top:12px" id="qf-pl-zone-bugs">${anomaliesPlan(s)}</div>`}
      ${d.erreur ? "" : `<details class="qf-carte qf-suite" style="margin-top:14px"><summary><b>Campagne TNR de l'application</b> <small class="qf-vide">plan ${c.plan ? esc(c.plan) : "non choisi"}${c.dossier ? ` · dossier Xray ${esc(c.dossier)}` : ""} · ${sc.length} scénario(s)</small></summary>
        <p class="qf-vide">Chaque lancement crée une Test Execution dans le plan TNR.</p>
        <div class="qf-boutons" style="margin:10px 0 14px"><button class="qf-bouton" id="qf-tnr-lancer" ${d.campagne ? "" : "disabled title=\"Aucune campagne TNR : publier d'abord des scénarios au TNR\""}>Lancer la campagne TNR</button>
          <button class="qf-bouton qf-secondaire" id="qf-tnr-controle" ${d.campagne ? "" : "disabled"}>Contrôle (dry-run)</button></div>
        ${lotsNonVides.map(([l, sl]) => `<details class="qf-suite" style="margin:6px 0"><summary><b>${esc(l.nom)}</b> <small class="qf-vide">${sl.length} scénario(s)${l.description ? " · " + esc(l.description) : ""}</small></summary>${tableScenariosLot(sl)}</details>`).join("")}
        ${sansLot.length ? `<details class="qf-suite" style="margin:6px 0"><summary><b>Sans lot</b> <small class="qf-vide">${sansLot.length} scénario(s)</small></summary>${tableScenariosLot(sansLot)}</details>` : ""}</details>`}`;
  }

  function brancherSuiviPlan() {
    const sel = $("#qf-pl-plan");
    if (sel) sel.onchange = () => { PL.plan = sel.value; PL.q = ""; PL.classe = ""; afficher(); };
    const z = $("#qf-pl-tests"), redessiner = () => { if (z) z.innerHTML = tablePlan(S.plans.suivi.tests); };
    const q = $("#qf-pl-q"), cl = $("#qf-pl-classe");
    if (q) q.oninput = () => { PL.q = q.value; redessiner(); };
    if (cl) cl.onchange = () => { PL.classe = cl.value; redessiner(); };
    const ac = $("#qf-pl-actualiser");
    if (ac) ac.onclick = async () => {
      const err = $("#qf-plans-erreur");
      ac.disabled = true; ac.textContent = "Lecture de Xray…"; err.hidden = true;
      try { await api(`/api/centre/plan/${encodeURIComponent(PL.plan)}/actualiser`, {method: "POST", body: {}}); afficher(); }
      catch (e) { ac.disabled = false; ac.textContent = "Actualiser depuis Xray"; err.textContent = e.message; err.hidden = false; }
    };
    const zb = $("#qf-pl-zone-bugs");
    if (zb) {
      zb.onchange = ev => { if (ev.target.id === "qf-pl-bugs") { PL.bugs = ev.target.value; zb.innerHTML = anomaliesPlan(S.plans.suivi); } };
      zb.onclick = async ev => {
        const b = ev.target.closest("#qf-pl-anomalies");
        if (!b) return;
        const err = $("#qf-plans-erreur");
        b.disabled = true; b.textContent = "Lecture de Jira…"; err.hidden = true;
        try { await api(`/api/centre/plan/${encodeURIComponent(PL.plan)}/anomalies`, {method: "POST", body: {}}); afficher(); }
        catch (e) { b.disabled = false; b.textContent = "Actualiser depuis Jira"; err.textContent = e.message; err.hidden = false; }
      };
    }
    const zone = document.querySelector(".qf-pl-zone"), bulle = $("#qf-pl-bulle");
    if (zone && bulle) {  // survol ou focus d'une barre : son détail, près du pointeur
      const montrer = (b, x, y) => { bulle.textContent = b.dataset.info; bulle.hidden = false; const r = zone.getBoundingClientRect();
        bulle.style.left = `${Math.min(Math.max(8, x - r.left + 12), r.width - bulle.offsetWidth - 8)}px`; bulle.style.top = `${Math.max(4, y - r.top - bulle.offsetHeight - 10)}px`; };
      zone.onmousemove = ev => { const b = ev.target.closest(".qf-pl-barre"); if (b) montrer(b, ev.clientX, ev.clientY); else bulle.hidden = true; };
      zone.onmouseleave = () => { bulle.hidden = true; };
      zone.addEventListener("focusin", ev => { const b = ev.target.closest(".qf-pl-barre"); if (b) { const r = b.getBoundingClientRect(); montrer(b, r.left + r.width / 2, r.top + 40); } });
      zone.addEventListener("focusout", () => { bulle.hidden = true; });
    }
  }

  const tableScenariosLot = l => l.length ? `<table class="qf-table"><thead><tr><th>Scénario</th><th>Test Xray</th><th>Statut</th><th>Prochaine action</th></tr></thead><tbody>
    ${l.map(s => `<tr><td><button type="button" class="qf-lien-bouton" data-scenario-bdd="${esc(s.cle)}">${esc(s.titre || s.cle)}</button><br><small class="qf-vide qf-mono">${esc(s.cle)}</small></td>
      <td>${s.xray ? lienXray(s.xray) : '<span class="qf-vide">—</span>'}</td><td><span class="qf-statut ${s.statut === "Au TNR" ? "qf-ok" : ""}">${esc(s.statut)}</span>${s.echec ? ' <span class="qf-statut qf-ko">Échec</span>' : ""}</td>
      <td><small>${esc((s.action || {}).libelle || "")}</small></td></tr>`).join("")}</tbody></table>` : vide("Aucun scénario.");

  function brancherPlans(arg) {
    if (arg === "us") return brancherCouvertureUs();
    if (arg === "bugs") return brancherAnomalies();
    brancherSuiviPlan();
    const err = $("#qf-plans-erreur"), ok = $("#qf-plans-ok");
    // envoi, avec la dérogation demandée si la revue des scripts l'exige ; null = abandon
    const envoyer = async corps => {
      try { return await api("/api/tnr/lancer", {method: "POST", body: corps}); }
      catch (e) {
        if (!/^Revue requise/.test(e.message)) throw e;
        const j = prompt(e.message + "\n\nLancer quand même ? Justification (journalisée) :");
        if (!j || j.trim().length < 10) return null;
        return api("/api/tnr/lancer", {method: "POST", body: {...corps, derogation: j.trim()}});
      }
    };
    const enFile = (r, dry) => { ok.textContent = `${dry ? "Contrôle" : "TNR"} en file : ${(r.jobs || []).map(j => j.run_id).join(", ")}. Suivi dans Exécution.`; ok.hidden = false; };
    const lancer = async (dry) => {
      err.hidden = ok.hidden = true;
      if (!dry) {  // le vrai lancement : voir d'abord ce qui part
        try {
          const p = await api("/api/tnr/preparer");
          ouvrirConfirmationExec(p, {cartographie_defaut: p.cartographie_defaut, lancer: corps => envoyer({...corps, dry_run: false}), apres: r => enFile(r, false)});
        } catch (e) { err.textContent = e.message; err.hidden = false; }
        return;
      }
      if (!confirm("Contrôler la campagne TNR (dry-run, rien n'est exécuté sur le téléphone ni écrit dans Xray) ?")) return;
      try { const r = await envoyer({dry_run: true}); if (r) enFile(r, true); }
      catch (e) { err.textContent = e.message; err.hidden = false; }
    };
    const b1 = $("#qf-tnr-lancer"), b2 = $("#qf-tnr-controle");
    if (b1) b1.onclick = () => lancer(false);
    if (b2) b2.onclick = () => lancer(true);
  }

  /* Résultats et anomalies : échecs des runs réels, qualifiés. */
  async function ecranResultats() {
    const l = await api("/api/echecs").catch(e => ({erreur: e.message}));
    if (l.erreur) return `<h1 class="qf-titre">Résultats et anomalies</h1><p class="qf-erreur">${esc(l.erreur)}</p>`;
    return `<h1 class="qf-titre">Résultats et anomalies</h1>
      <p class="qf-sous">Échecs des exécutions réelles, avec leur cause probable. Un échec récurrent revient d'un run à l'autre avec la même signature.</p>
      <div class="qf-chiffres qf-chiffres-ligne"><div><b>${l.length}</b><span>échecs</span></div><div><b>${l.filter(x => x.recurrent).length}</b><span>récurrents</span></div>
        <div><b>${new Set(l.map(x => x.signature)).size}</b><span>causes distinctes</span></div></div>
      ${l.length ? `<div class="qf-carte qf-table-defile"><table class="qf-table"><thead><tr><th>Test</th><th>Message</th><th>Run</th><th>Statut</th><th></th></tr></thead><tbody>
        ${l.map(x => `<tr><td><b>${esc(x.nom)}</b><br>${x.cle_xray ? lienXray(x.cle_xray) : ""}</td>
          <td><small class="qf-ko-texte">${esc((x.message || "").slice(0, 260))}</small>${x.recurrent ? '<br><span class="qf-statut qf-attente">Récurrent</span>' : ""}</td>
          <td><small class="qf-mono">${esc(x.run)}</small><br><small class="qf-vide">${esc(date(x.date))}${x.plateforme ? " · " + esc(x.plateforme) : ""}</small></td>
          <td><small>${esc(x.statut || "")}</small></td>
          <td>${x.cle_xray ? `<button type="button" class="qf-bouton qf-secondaire qf-petit" data-relancer-cle="${esc(x.test_id)}" data-run="${esc(x.run)}">Relancer</button>` : ""}</td></tr>`).join("")}</tbody></table></div>`
        : vide("Aucun échec : les dernières exécutions réelles sont passées.")}
      <p class="qf-erreur" id="qf-res-erreur" role="alert" hidden></p>`;
  }

  /* Rapports › Performance des campagnes : deux sections (Test Plans, Test Executions), durées calculées sur l'historique
     des statuts. Une durée sans historique s'affiche « N/A » : rien n'est estimé. Un clic sur une carte filtre la liste. */
  const PF = {filtres: {}, unite: "auto", plans: "", execs: "", section: "plans"};
  function dureePf(s) {
    if (s == null) return "N/A";
    if (PF.unite === "jours") return `${(s / 86400).toFixed(1).replace(".", ",")} j`;
    const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60);
    if (PF.unite === "heures" || s < 86400) return h ? `${h} h ${String(m).padStart(2, "0")}` : `${m} min`;
    const j = Math.floor(s / 86400), hr = Math.round((s % 86400) / 3600);
    return hr ? `${j} j ${hr} h` : `${j} j`;
  }
  // barres horizontales à une seule série : la valeur est écrite en clair au bout de chaque barre
  function pfBarres(titre, lignes, classe = "qf-pf-b", note = "") {
    const l = lignes.filter(x => x.valeur != null);
    const max = Math.max(1, ...l.map(x => x.valeur));
    return `<div class="qf-carte"><h3>${esc(titre)}</h3>${l.length ? l.map(x => `<div class="qf-cu-rang" title="${esc(x.nom)} : ${esc(x.texte)}${x.detail ? " — " + esc(x.detail) : ""}">
        <span class="qf-cu-nom">${esc(x.nom)}</span><span class="qf-cu-piste"><span class="qf-cu-barre" style="width:${Math.max(1, 100 * x.valeur / max).toFixed(1)}%"><i class="${x.classe || classe}" style="flex:1"></i></span></span>
        <span class="qf-cu-val qf-pf-val">${esc(x.texte)}</span></div>`).join("") : vide("N/A : aucune durée mesurable avec l'historique disponible.")}${note ? `<p class="qf-vide">${note}</p>` : ""}</div>`;
  }
  const pfCarte = (v, l, groupe, cle, cls = "") => `<button type="button" class="qf-carte qf-kpi qf-pf-carte ${PF[groupe] === cle && cle ? "qf-pf-choisi" : ""}" data-pf-${groupe}="${esc(cle)}" title="Filtrer la liste ci-dessous"><b class="${cls}">${v ?? "—"}</b><span>${l}</span></button>`;
  const pfTuile = (v, l, n) => `<div class="qf-carte qf-kpi"><b>${v}</b><span>${l}${n != null ? ` <small class="qf-vide">· ${n} mesuré(s)</small>` : ""}</span></div>`;
  const PF_COULEURS = {a_cadrer: "qf-pl-non_execute", a_faire: "qf-pl-non_execute", en_cours: "qf-pf-b", cloture: "qf-pl-reussi", termine: "qf-pl-reussi", pause: "qf-pl-autre", stopped: "qf-pl-echec", autre: "qf-acc-vide"};

  function pfListePlans(p) {
    const l = p.lignes.filter(x => !PF.plans || x.classe === PF.plans);
    return l.length ? `<table class="qf-table"><thead><tr><th>Test Plan</th><th>Statut</th><th>Créé</th><th>Cadrage</th><th>Campagne</th><th>Cycle complet</th><th></th></tr></thead><tbody>
      ${l.slice(0, 200).map(x => `<tr><td>${lienXray(x.cle)}<br><small class="qf-vide">${esc(x.resume)}${x.type_campagne ? " · " + esc(x.type_campagne) : ""}</small></td><td>${esc(x.statut)}</td><td>${esc(x.cree)}</td>
        <td>${dureePf(x.cadrage_s)}</td><td>${dureePf(x.campagne_s)}</td><td>${dureePf(x.cycle_s)}</td>
        <td><button type="button" class="qf-lien-bouton" data-pf-histo="${esc(x.cle)}">${x.transitions ? `Historique (${x.transitions})` : "sans historique"}</button> · <a class="qf-lien" href="#plans" data-acc-plan="${esc(x.cle)}">Résultats</a></td></tr>`).join("")}</tbody></table>`
      : vide("Aucun Test Plan dans ce filtre.");
  }
  function pfListeExecs(e) {
    const l = e.lignes.filter(x => !PF.execs || x.classe === PF.execs);
    return l.length ? `<table class="qf-table"><thead><tr><th>Test Execution</th><th>Statut</th><th>Type</th><th>Créée</th><th>Avant démarrage</th><th>Actif</th><th>Pause</th><th>Stopped</th><th>Durée totale</th><th>Reprises</th><th></th></tr></thead><tbody>
      ${l.slice(0, 200).map(x => `<tr><td>${lienXray(x.cle)}<br><small class="qf-vide">${esc(x.resume)}</small></td><td>${esc(x.statut)}</td><td>${esc(x.mode || "—")}</td><td>${esc(x.cree)}</td>
        <td>${dureePf(x.attente_s)}</td><td>${dureePf(x.actif_s)}</td><td>${dureePf(x.pause_s)}</td><td>${dureePf(x.stopped_s)}</td><td>${dureePf(x.totale_s)}</td><td>${x.reprises ?? "N/A"}</td>
        <td><button type="button" class="qf-lien-bouton" data-pf-histo="${esc(x.cle)}">${x.transitions ? `Historique (${x.transitions})` : "sans historique"}</button></td></tr>`).join("")}</tbody></table>
      ${l.length > 200 ? `<p class="qf-vide">200 premières affichées : affine les filtres.</p>` : ""}` : vide("Aucune Test Execution dans ce filtre.");
  }

  function pfCorps(v) {
    const p = v.plans, e = v.executions, L = v.libelles, h = v.historique;
    const mois = (l, champ, texte) => l.map(x => ({nom: x.mois, valeur: x[champ], texte: texte(x)}));
    const tot = e.temps, somme = (tot.attente_s || 0) + (tot.actif_s || 0) + (tot.pause_s || 0) + (tot.stopped_s || 0);
    return `${h.entites ? "" : `<p class="qf-carte qf-us-alerte">Aucun historique de statut pour l'instant : « Lire l'historique dans Jira » le récupère (lecture seule).</p>`}
      ${PF.section === "execs" ? `      <div class="qf-kpis">${pfCarte(e.compte.a_faire, "à faire", "execs", "a_faire")}${pfCarte(e.compte.en_cours, "en cours", "execs", "en_cours", "qf-cours")}${pfCarte(e.compte.pause, "en pause", "execs", "pause")}
        ${pfCarte(e.compte.stopped, "stoppées", "execs", "stopped", e.compte.stopped ? "qf-ko" : "")}${pfCarte(e.compte.termine, "terminées", "execs", "termine", "qf-ok")}
        ${pfTuile(dureePf(e.kpi.actif_s), "de temps actif en moyenne", e.kpi.actif_n)}${pfTuile(dureePf(e.kpi.attente_s), "avant démarrage en moyenne", e.kpi.attente_n)}
        ${pfTuile(dureePf(e.kpi.pause_s), "en pause en moyenne", e.kpi.pause_n)}${pfTuile(dureePf(e.kpi.stopped_s), "en Stopped en moyenne", e.kpi.stopped_n)}${pfTuile(dureePf(e.kpi.totale_s), "de durée totale en moyenne", e.kpi.totale_n)}
        ${pfTuile(e.kpi.reprises == null ? "N/A" : String(e.kpi.reprises).replace(".", ","), "reprise(s) en moyenne")}</div>
      <div class="qf-grille2">${pfBarres("Répartition des exécutions par statut", ["a_faire", "en_cours", "pause", "stopped", "termine", "autre"].filter(k => e.compte[k]).map(k => ({nom: k === "en_cours" ? "En cours d'exécution" : L[k], valeur: e.compte[k], texte: String(e.compte[k]), classe: PF_COULEURS[k]})))}
        ${pfBarres("Temps actif moyen, par mois de fin", mois(e.par_mois, "actif_s", x => dureePf(x.actif_s)))}</div>
      <div class="qf-grille2">${pfBarres("Temps actif et temps d'interruption (cumul)", somme ? [{nom: "Actif", valeur: tot.actif_s, texte: dureePf(tot.actif_s), classe: "qf-pl-reussi"}, {nom: "Pause", valeur: tot.pause_s, texte: dureePf(tot.pause_s), classe: "qf-pl-autre"},
            {nom: "Stopped", valeur: tot.stopped_s, texte: dureePf(tot.stopped_s), classe: "qf-pl-echec"}, {nom: "Attente avant démarrage", valeur: tot.attente_s, texte: dureePf(tot.attente_s), classe: "qf-pl-non_execute"}] : [], "qf-pf-b",
            "Pause et Stopped sont deux interruptions distinctes ; les périodes encore ouvertes ne sont pas comptées.")}
        ${pfBarres("Durée moyenne par type d'exécution", e.par_mode.map(x => ({nom: x.nom === "—" ? "Non précisé" : x.nom[0].toUpperCase() + x.nom.slice(1), valeur: x.totale_s, texte: dureePf(x.totale_s), detail: `actif ${dureePf(x.actif_s)}, ${x.totale_n} mesurée(s) sur ${x.n}`})))}</div>
      <div class="qf-grille2">${pfBarres("Durée moyenne par application", e.par_application.map(x => ({nom: x.nom, valeur: x.totale_s, texte: dureePf(x.totale_s), detail: `actif ${dureePf(x.actif_s)}, ${x.totale_n} mesurée(s) sur ${x.n}`})))}<div></div></div>
      <div class="qf-carte" style="margin-top:12px"><div class="qf-tache-tete"><h3 style="margin:0">Test Executions ${PF.execs ? `<small class="qf-vide">· ${esc(PF.execs === "en_cours" ? "En cours d'exécution" : L[PF.execs] || PF.execs)}</small>` : ""}</h3>${PF.execs ? `<button type="button" class="qf-lien-bouton" data-pf-execs="">Tout afficher</button>` : ""}</div>${pfListeExecs(e)}</div>` : `      <div class="qf-kpis">${pfCarte(p.compte.a_cadrer, "plans à cadrer", "plans", "a_cadrer")}${pfCarte(p.compte.en_cours, "campagnes en cours", "plans", "en_cours", "qf-cours")}${pfCarte(p.compte.cloture, "plans clôturés", "plans", "cloture", "qf-ok")}
        ${pfTuile(dureePf(p.kpi.cadrage_s), "de cadrage en moyenne", p.kpi.cadrage_n)}${pfTuile(dureePf(p.kpi.campagne_s), "de campagne en moyenne", p.kpi.campagne_n)}${pfTuile(dureePf(p.kpi.cycle_s), "de cycle complet en moyenne", p.kpi.cycle_n)}</div>
      <div class="qf-grille2">${pfBarres("Répartition des plans par statut", ["a_cadrer", "en_cours", "cloture", "autre"].filter(k => p.compte[k]).map(k => ({nom: L[k] === "En cours" ? "Campagne en cours" : L[k], valeur: p.compte[k], texte: String(p.compte[k]), classe: PF_COULEURS[k]})))}
        ${pfBarres("Campagnes clôturées par mois", mois(p.clotures_par_mois, "n", x => String(x.n)), "qf-pl-reussi")}</div>
      <div class="qf-grille2">${pfBarres("Durée moyenne des campagnes, par mois de clôture", mois(p.clotures_par_mois, "campagne_s", x => dureePf(x.campagne_s)))}
        ${pfBarres("Durée moyenne du cycle complet, par projet", p.par_projet.map(x => ({nom: x.nom, valeur: x.cycle_s, texte: dureePf(x.cycle_s), detail: `cadrage ${dureePf(x.cadrage_s)}, campagne ${dureePf(x.campagne_s)}, ${x.cycle_n} plan(s) mesuré(s)`})), "qf-pf-b", "Survole une barre : cadrage et campagne du projet.")}</div>
      <div class="qf-carte" style="margin:12px 0 22px"><div class="qf-tache-tete"><h3 style="margin:0">Test Plans ${PF.plans ? `<small class="qf-vide">· ${esc(L[PF.plans] || PF.plans)}</small>` : ""}</h3>${PF.plans ? `<button type="button" class="qf-lien-bouton" data-pf-plans="">Tout afficher</button>` : ""}</div>${pfListePlans(p)}</div>`}
      <p class="qf-note">${h.transitions} transition(s) de statut historisée(s) pour ${h.entites} plan(s) et exécution(s)${h.dernier_import ? `, lues dans Jira le ${esc(date(h.dernier_import))}` : ""}.
        ${h.sans_historique.length ? `${h.sans_historique.length} sans aucun changement de statut enregistré : comptées par statut, absentes des durées (N/A).` : ""}
        Aucune durée n'est estimée ; le workflow Xray n'est pas modifié.</p>`;
  }

  async function ecranPerformance() {
    const debitVue = PF.section === "debit";
    const v = await api((debitVue ? "/api/performance/debit?" : "/api/performance?") + new URLSearchParams(PF.filtres).toString());
    S.performance = v;
    const o = v.possibles, f = PF.filtres, sel = (id, nom, vals, lib) => `<label class="qf-us-champ">${lib}<select class="qf-champ" data-pf-filtre="${nom}"><option value="">Tous</option>${vals.map(x => `<option ${f[nom] === x ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label>`;
    return `<div class="qf-carte qf-ligne-form" id="qf-pf-filtres" style="margin-bottom:12px;align-items:flex-end">
        <label class="qf-us-champ">Créés depuis<input class="qf-champ" type="date" data-pf-filtre="depuis" value="${esc(f.depuis || "")}"></label>
        <label class="qf-us-champ">jusqu'au<input class="qf-champ" type="date" data-pf-filtre="jusqu" value="${esc(f.jusqu || "")}"></label>
        ${sel("app", "application", o.applications, "Application")}${sel("pj", "projet", o.projets, "Projet Jira")}${sel("ver", "version", o.versions, "Version")}
        ${sel("tc", "type_campagne", o.types_campagne, "Type de campagne")}${sel("md", "mode", o.modes, "Type d'exécution")}${sel("resp", "responsable", o.responsables, "Responsable")}
        <label class="qf-us-champ" style="max-width:130px">Durées en<select class="qf-champ" id="qf-pf-unite"><option value="auto" ${PF.unite === "auto" ? "selected" : ""}>jours et heures</option><option value="heures" ${PF.unite === "heures" ? "selected" : ""}>heures</option><option value="jours" ${PF.unite === "jours" ? "selected" : ""}>jours</option></select></label>
        <button type="button" class="qf-bouton qf-secondaire" id="qf-pf-importer" title="Lit dans Jira l'historique des statuts des plans et des exécutions (lecture seule)">Lire l'historique dans Jira</button></div>
      <p class="qf-erreur" id="qf-erreur" role="alert" hidden></p><p class="qf-vide" id="qf-pf-bilan" hidden></p>
      <nav class="qf-onglets qf-pf-sections" aria-label="Section">
        <a href="#rapports/performance/plans" ${PF.section === "plans" ? 'aria-current="page"' : ""}>Test Plans — performance des campagnes</a>
        <a href="#rapports/performance/executions" ${PF.section === "execs" ? 'aria-current="page"' : ""}>Test Executions — performance d'exécution</a>
        <a href="#rapports/performance/debit" ${debitVue ? 'aria-current="page"' : ""}>Débit de la Testing Factory</a></nav>
      <div id="qf-pf-corps">${debitVue ? debitCorps(v) : pfCorps(v)}</div>`;
  }

  function brancherPerformance() {
    const z = $("#qf-pf-corps");
    if (!z) return;
    const redessiner = () => { z.innerHTML = PF.section === "debit" ? debitCorps(S.performance) : pfCorps(S.performance); };
    document.querySelectorAll("[data-pf-filtre]").forEach(c => c.onchange = () => { const k = c.dataset.pfFiltre; if (c.value) PF.filtres[k] = c.value; else delete PF.filtres[k]; afficher(); });
    $("#qf-pf-unite").onchange = ev => { PF.unite = ev.target.value; redessiner(); };
    $("#qf-pf-importer").onclick = async ev => {
      const b = ev.currentTarget;
      b.disabled = true; b.textContent = "Lecture de Jira…"; erreur("");
      try {
        const r = await api("/api/performance/importer", {method: "POST", body: {}});
        PF.bilan = `${r.entites} plan(s) et exécution(s) relus, ${r.transitions_nouvelles} transition(s) nouvelle(s).` + (r.restantes ? ` Il en reste ${r.restantes} à lire : relance la lecture.` : "") + (r.erreurs.length ? ` ${r.erreurs.length} illisible(s).` : "");
        await afficher();
        const y = $("#qf-pf-bilan"); if (y) { y.hidden = false; y.textContent = PF.bilan; }
      } catch (err) { b.disabled = false; b.textContent = "Lire l'historique dans Jira"; erreur(err.message); }
    };
    z.addEventListener("click", async ev => {
      const b = ev.target.closest("button");
      const lien = ev.target.closest("[data-acc-plan]");
      if (lien) { PL.plan = lien.dataset.accPlan; return; }
      if (!b) return;
      if (b.dataset.pfPlans !== undefined) { PF.plans = PF.plans === b.dataset.pfPlans ? "" : b.dataset.pfPlans; return redessiner(); }
      if (b.dataset.pfExecs !== undefined) { PF.execs = PF.execs === b.dataset.pfExecs ? "" : b.dataset.pfExecs; return redessiner(); }
      if (b.dataset.pfHisto) {
        const cle = b.dataset.pfHisto, h = await api(`/api/performance/historique/${encodeURIComponent(cle)}`).catch(() => []);
        let d = $("#qf-pf-histo");
        if (!d) { d = document.createElement("dialog"); d.className = "qf-modale-exec"; d.id = "qf-pf-histo"; document.body.appendChild(d); }
        d.innerHTML = `<div class="qf-cb-modale-corps"><div class="qf-tache-tete"><h3 style="margin:0">Historique des statuts — ${esc(cle)}</h3><button type="button" class="qf-bouton qf-secondaire qf-petit" data-fermer>Fermer</button></div>
          ${h.length ? `<table class="qf-table"><thead><tr><th>Date et heure</th><th>Ancien statut</th><th>Nouveau statut</th><th>Durée dans ce statut</th><th>Par</th><th>Source</th></tr></thead><tbody>
            ${h.map((t, k) => `<tr><td>${esc(new Date(t.transition_date).toLocaleString("fr-FR"))}</td><td>${esc(t.previous_status || "—")}</td><td><b>${esc(t.new_status)}</b></td>
              <td>${k + 1 < h.length ? dureePf(Math.round((new Date(h[k + 1].transition_date) - new Date(t.transition_date)) / 1000)) : "en cours"}</td><td>${esc(t.changed_by || "—")}</td><td>${esc(t.source)}</td></tr>`).join("")}</tbody></table>`
            : vide("Aucun changement de statut enregistré pour ce ticket : ses durées sont N/A.")}</div>`;
        d.querySelector("[data-fermer]").onclick = () => d.close();
        d.showModal();
      }
    });
  }

  /* Rapports › Performance › Débit de la Testing Factory : ce qui entre (créées), ce qui démarre et ce qui sort (terminées),
     semaine par semaine, puis la charge par responsable. */
  function debitCorps(d) {
    const k = d.kpi, l = d.semaines, max = Math.max(1, ...l.flatMap(x => [x.creees, x.demarrees, x.terminees]));
    const tuile = (v, lib, cls = "") => `<div class="qf-carte qf-kpi"><b class="${cls}">${v ?? "N/A"}</b><span>${lib}</span></div>`;
    const dec = v => v == null ? "N/A" : String(v).replace(".", ",");
    const col = (v, cls, lib, sem) => `<i class="${cls}" style="height:${v ? Math.max(3, Math.round(120 * v / max)) : 0}px" title="Semaine du ${esc(sem)} — ${lib} : ${v}"></i>`;
    return `<div class="qf-kpis">${tuile(dec(k.terminees_par_semaine), "exécution(s) terminée(s) par semaine", "qf-ok")}${tuile(dec(k.demarrees_par_semaine), "démarrée(s) par semaine")}${tuile(dec(k.creees_par_semaine), "créée(s) par semaine")}
        ${tuile(k.terminees_semaine_en_cours, "terminée(s) cette semaine")}${tuile(k.en_cours, "en cours", "qf-cours")}${tuile(k.interrompues, "en pause ou Stopped", k.interrompues ? "qf-ko" : "")}${tuile(k.en_attente, "en attente (à faire)")}
        ${tuile((k.solde > 0 ? "+" : "") + k.solde, `de stock sur ${k.semaines} semaine(s) : créées − terminées`, k.solde > 0 ? "qf-ko" : "qf-ok")}</div>
      <div class="qf-carte" style="margin-bottom:12px"><h3>Exécutions par semaine</h3>
        <div class="qf-cu-leg"><span><i class="qf-pl-non_execute"></i>Créées</span><span><i class="qf-pf-b"></i>Démarrées</span><span><i class="qf-pl-reussi"></i>Terminées</span>
          <span class="qf-vide">semaines du lundi au dimanche · la dernière est en cours</span></div>
        <div class="qf-db-graphe" role="img" aria-label="Exécutions créées, démarrées et terminées par semaine">${l.map(x => `<div class="qf-db-sem"><div class="qf-db-cols">${col(x.creees, "qf-pl-non_execute", "créées", x.semaine)}${col(x.demarrees, "qf-pf-b", "démarrées", x.semaine)}${col(x.terminees, "qf-pl-reussi", "terminées", x.semaine)}</div>
          <small>${esc(x.semaine.slice(8))}/${esc(x.semaine.slice(5, 7))}</small><small class="qf-vide">${x.terminees} / ${x.creees}</small></div>`).join("")}</div>
        <p class="qf-vide">Sous chaque semaine : terminées / créées. Une exécution n'est comptée « démarrée » ou « terminée » que si son historique de statut est lu (${k.terminees_datees} terminée(s) datée(s)).</p></div>
      <div class="qf-carte"><h3>Charge par responsable</h3>
        <table class="qf-table"><thead><tr><th>Responsable</th><th>En cours</th><th>En pause ou Stopped</th><th>À faire</th><th>Terminées sur la période</th><th>Temps actif moyen</th></tr></thead><tbody>
        ${d.personnes.map(r => `<tr><td>${r.nom === "Non assignée" ? '<span class="qf-ko-texte">Non assignée</span>' : esc(r.nom)}</td><td><b>${r.en_cours || "—"}</b></td><td>${r.interrompues ? `<span class="qf-ko-texte">${r.interrompues}</span>` : "—"}</td>
          <td>${r.a_faire || "—"}</td><td>${r.terminees || "—"}</td><td>${dureePf(r.actif_s)}</td></tr>`).join("")}</tbody></table></div>`;
  }

  /* Rapports › À surveiller : fraîcheur des données, tests instables, ce qui stagne, US prêtes à tester sans test. */
  const SV = {classe: ""};
  function survCorps(v) {
    const sq = c => `<i class="${c === "reussi" ? "qf-pl-reussi" : "qf-pl-echec"}" title="${c === "reussi" ? "réussi" : "en échec"}"></i>`;
    const FR = {ok: ["À jour", "qf-ok"], perime: ["Périmé", "qf-attente"], jamais: ["Jamais lu", "qf-ko"], incomplet: ["Incomplet", "qf-attente"]};
    const stag = v.stagnants.filter(x => !SV.classe || (SV.classe === "plan" ? x.type === "plan" : x.type === "execution" && x.classe === SV.classe));
    const n = c => v.stagnants.filter(x => c === "plan" ? x.type === "plan" : x.type === "execution" && x.classe === c).length;
    const se = v.seuils;
    return `<div class="qf-carte" style="margin-bottom:12px"><h3>Fraîcheur des données</h3>
        <div class="qf-sv-fraicheur">${v.fraicheur.map(f => `<a class="qf-sv-source" href="${esc(f.ou)}"><span class="qf-statut ${FR[f.etat][1]}">${FR[f.etat][0]}</span><b>${esc(f.libelle)}</b>
          <span>${f.date ? `lu le ${esc(date(f.date))}${f.age_j >= 1 ? ` · il y a ${Math.round(f.age_j)} j` : ""}` : "jamais lu"}</span>${f.detail ? `<small class="qf-vide">${esc(f.detail)}</small>` : ""}</a>`).join("")}</div>
        <p class="qf-vide">Un chiffre de l'atelier vaut ce que vaut sa dernière lecture de Xray ou de Jira. Clique une source pour aller la relire.</p></div>
      <div class="qf-carte" style="margin-bottom:12px"><h3>Tests instables <small class="qf-vide">${v.instables.length}</small></h3>
        <p class="qf-vide">Tests dont le résultat a basculé au moins ${se.bascules} fois entre réussi et échec sur leurs ${se.fenetre} derniers résultats. Un test toujours en échec n'est pas instable.</p>
        ${v.instables.length ? `<table class="qf-table"><thead><tr><th>Test</th><th>Derniers résultats</th><th>Bascules</th><th>Dernier</th><th>Dans</th></tr></thead><tbody>
          ${v.instables.slice(0, 60).map(x => `<tr><td>${lienXray(x.cle)}<br><small class="qf-vide">${esc(x.resume)}</small></td><td><span class="qf-pl-histo">${x.sequence.map(sq).join("")}</span></td><td><b>${x.bascules}</b></td>
            <td><span class="qf-statut ${x.dernier === "reussi" ? "qf-ok" : "qf-ko"}">${x.dernier === "reussi" ? "réussi" : "en échec"}</span> <small class="qf-vide">${esc(x.date)}</small></td><td>${lienXray(x.derniere_execution)}</td></tr>`).join("")}</tbody></table>
          ${v.instables.length > 60 ? `<p class="qf-vide">60 premiers affichés, les plus instables d'abord.</p>` : ""}` : vide("Aucun test instable.")}</div>
      <div class="qf-carte" style="margin-bottom:12px"><div class="qf-tache-tete"><h3 style="margin:0">Ce qui stagne <small class="qf-vide">${v.stagnants.length}</small></h3>
          <div class="qf-boutons">${[["", "Tout", v.stagnants.length], ["stopped", "Stopped", n("stopped")], ["pause", "En pause", n("pause")], ["en_cours", "En cours", n("en_cours")], ["a_faire", "À faire", n("a_faire")], ["plan", "Campagnes", n("plan")]]
            .map(([k, l, c]) => `<button type="button" class="qf-bouton qf-petit ${SV.classe === k ? "" : "qf-secondaire"}" data-sv-classe="${k}">${l} (${c})</button>`).join("")}</div></div>
        <p class="qf-vide">Seuils : à faire depuis plus de ${se.a_faire_j} j, en cours depuis plus de ${se.en_cours_j} j, en pause ou Stopped depuis plus de ${se.stopped_j} j, campagne en cours sans exécution depuis ${se.campagne_sans_execution_j} j.</p>
        ${stag.length ? `<table class="qf-table"><thead><tr><th>Ticket</th><th>Statut</th><th>Depuis</th><th>Responsable</th><th>Constat</th></tr></thead><tbody>
          ${stag.slice(0, 80).map(x => `<tr><td>${lienXray(x.cle)}<br><small class="qf-vide">${esc(x.resume)}</small></td><td>${esc(x.statut)}</td><td><b>${x.jours != null ? Math.round(x.jours) + " j" : "—"}</b><br><small class="qf-vide">${esc(x.depuis || "")}</small></td>
            <td>${x.type === "plan" ? "—" : x.responsable ? esc(x.responsable) : '<span class="qf-ko-texte">non assignée</span>'}</td><td>${esc(x.motif)}</td></tr>`).join("")}</tbody></table>
          ${stag.length > 80 ? `<p class="qf-vide">80 premiers affichés, les plus anciens d'abord.</p>` : ""}` : vide("Rien ne stagne dans ce filtre.")}</div>
      <div class="qf-carte"><h3>US prêtes à tester, sans test <small class="qf-vide">${v.us_pretes.length}</small></h3>
        <p class="qf-vide">US dont le statut Jira dit qu'elles sont à tester ou en test, sans aucun test lié. Celles d'un sprint en cours d'abord.</p>
        ${v.us_pretes.length ? `<table class="qf-table"><thead><tr><th>User Story</th><th>Squad</th><th>Statut Jira</th><th>Sprint</th><th>Responsable</th><th>Conception</th><th></th></tr></thead><tbody>
          ${v.us_pretes.map(u => `<tr><td>${lienXray(u.cle)}<br><small class="qf-vide">${esc(u.resume)}</small></td><td>${esc(u.squad)}</td><td>${esc(u.statut_jira)}</td>
            <td>${esc(u.sprints.join(", ") || "—")}${u.sprint_en_cours ? ' <span class="qf-statut qf-cours">en cours</span>' : ""}</td><td>${esc(u.assigne || "—")}</td>
            <td><small>${esc(u.conception || "—")}${u.cas ? ` · ${u.cas} cas` : ""}</small></td><td><a class="qf-bouton qf-petit" href="#us/${encodeURIComponent(u.cle)}">Couvrir →</a></td></tr>`).join("")}</tbody></table>`
          : vide("Aucune US prête à tester sans test.")}</div>`;
  }

  /* Rapports › Digital Center QA — Pilotage : les plans et leurs exécutions dans le temps (frise de type Gantt).
     Lecture en trois temps : le résumé cliquable en haut (ce qui est en cours, interrompu, qui stagne), la frise (une
     ligne par plan, ses exécutions dessous, barres découpées en périodes de statut, résultats des tests en bande fine,
     pictogrammes sur les événements, contour rouge sur ce qui stagne), et la fiche d'un ticket au clic. */
  const GT = {jours: 90, ouverts: null, tout: new Set(), filtre: "", actifs: false, zoom: 1, choisi: "", cherche: "", auto: true, plein: false, maj: null, minuteur: 0};
  const GT_AUTO_S = 60;  // la frise relit la copie locale de l'atelier (jamais Jira ni Xray) toutes les minutes
  const GT_CLASSE = {a_cadrer: "qf-pl-non_execute", a_faire: "qf-pl-non_execute", en_cours: "qf-pf-b", cloture: "qf-pl-reussi", termine: "qf-pl-reussi",
    pause: "qf-pl-autre", stopped: "qf-pl-echec", annule: "qf-gt-annule", autre: "qf-gt-autre"};
  const GT_PICTO = {en_cours: ["▶", "démarrage ou reprise"], pause: ["⏸", "mise en pause"], stopped: ["■", "arrêt (Stopped)"], termine: ["✓", "fin"], cloture: ["✓", "clôture"]};
  const gtQuand = iso => new Date(iso).toLocaleString("fr-FR", {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"});
  const gtFiltres = {  // ce que garde chaque chiffre du résumé : (exécution) → vrai / faux
    en_cours: x => x.classe === "en_cours", interrompues: x => ["pause", "stopped"].includes(x.classe), stagnent: x => x.stagne,
    a_faire: x => x.classe === "a_faire", terminees: x => x.classe === "termine", anomalies: x => (x.anomalies || []).length > 0};


  function gtCorps(c) {
    const maintenant = new Date(c.fin).getTime(), t0 = new Date(c.debut).getTime();
    const etendue = Math.max(1, (maintenant - t0) * 1.04), t1 = t0 + etendue;  // un peu d'air à droite d'aujourd'hui
    const pos = iso => Math.min(100, Math.max(0, 100 * (new Date(iso).getTime() - t0) / etendue));
    const jour = t => new Date(t).toLocaleDateString("fr-FR", {day: "2-digit", month: "2-digit"});
    const nbJours = (maintenant - t0) / 86400000;
    if (GT.ouverts === null) GT.ouverts = new Set(c.plans.filter(p => p.roles.length || p.executions.length <= 6).map(p => p.cle));
    const toutes = c.plans.flatMap(p => p.executions);
    const compte = Object.fromEntries(Object.entries(gtFiltres).map(([k, f]) => [k, toutes.filter(f).length]));
    const plansEnCours = c.plans.filter(p => p.classe === "en_cours").length, plansStagnent = c.plans.filter(p => p.stagne).length;
    // graduations : une par semaine sur une fenêtre courte, toutes les deux semaines ou par mois au-delà
    const pasJ = nbJours > 100 ? 30 : nbJours > 40 ? 14 : 7, ticks = [];
    for (let t = maintenant; t >= t0; t -= pasJ * 86400000) ticks.unshift(t);
    const axe = ticks.slice(0, -1).map(t => `<span class="qf-gt-tick" style="left:${(100 * (t - t0) / etendue).toFixed(2)}%">${jour(t)}</span>`).join("")
      + `<span class="qf-gt-tick qf-gt-tick-auj" style="left:${(100 * (maintenant - t0) / etendue).toFixed(2)}%">Aujourd'hui</span>`;
    const grille = ticks.slice(0, -1).map(t => `<i class="qf-gt-trait" style="left:${(100 * (t - t0) / etendue).toFixed(2)}%"></i>`).join("")
      + `<i class="qf-gt-auj" style="left:${(100 * (maintenant - t0) / etendue).toFixed(2)}%"></i>`;
    // week-ends grisés (fenêtre de trois mois au plus) : un seul dégradé, posé en fond de chaque piste
    let fondWe = "none";
    if (nbJours <= 100) {
      const arrets = [];
      const d = new Date(t0); d.setHours(0, 0, 0, 0);
      for (; d.getTime() < t1; d.setDate(d.getDate() + 1)) if (d.getDay() === 6) {
        const a = Math.max(0, 100 * (d.getTime() - t0) / etendue), b = Math.min(100, 100 * (d.getTime() + 2 * 86400000 - t0) / etendue);
        arrets.push(`transparent ${a.toFixed(2)}%, var(--gt-we) ${a.toFixed(2)}%, var(--gt-we) ${b.toFixed(2)}%, transparent ${b.toFixed(2)}%`);
      }
      if (arrets.length) fondWe = `linear-gradient(to right, ${arrets.join(", ")})`;
    }
    const barre = (x, exec) => {
      if (x.orphelin) return `<span class="qf-kp-orph-piste">Exécutions sans plan de test${(x.plans_suggeres || []).length ? " · plan probable : " + esc(x.plans_suggeres.map(p => p.cle).join(", ")) : ""}</span>`;
      if (!x.periodes.length) return `<span class="qf-vide" style="position:absolute;left:4px;top:6px">date inconnue</span>`;
      const dernier = x.periodes.length - 1;
      const segs = x.periodes.map((pd, k) => {
        if (new Date(pd.fin).getTime() < t0 && !pd.ouverte) return "";
        const g = pos(pd.debut), d = pos(pd.fin), fini = ["cloture", "termine", "annule"].includes(pd.classe), l = Math.max(d - g, fini ? 0.7 : 0.35);
        return `<i class="qf-gt-seg ${GT_CLASSE[pd.classe] || "qf-gt-autre"} ${x.historique ? "" : "qf-gt-sans"} ${exec ? "qf-gt-fin" : ""} ${k === dernier && x.stagne ? "qf-gt-stagne" : ""}" style="left:${g.toFixed(2)}%;width:${l.toFixed(2)}%"
          title="${esc(pd.statut)}${x.historique ? "" : " — historique des statuts non lu"}&#10;du ${esc(gtQuand(pd.debut))}${pd.ouverte ? " à maintenant" : " au " + esc(gtQuand(pd.fin))} · ${dureePf(pd.duree_s)}${pd.ouverte && !fini ? " (en cours)" : ""}&#10;Clic : la fiche du ticket"></i>`;
      }).join("");
      const pictos = exec && x.historique ? x.periodes.slice(1).filter(pd => GT_PICTO[pd.classe] && new Date(pd.debut).getTime() >= t0)
        .map(pd => `<b class="qf-gt-picto qf-gt-p-${pd.classe}" style="left:${pos(pd.debut).toFixed(2)}%" title="${GT_PICTO[pd.classe][1]} le ${esc(gtQuand(pd.debut))}">${GT_PICTO[pd.classe][0]}</b>`).join("") : "";
      const g0 = pos(x.debut), g1 = Math.max(pos(x.fin), g0 + 1.2);
      const resultats = exec && x.tests ? `<span class="qf-gt-res" style="left:${g0.toFixed(2)}%;width:${(g1 - g0).toFixed(2)}%" title="${x.reussi} test(s) réussi(s), ${x.echec} en échec, ${x.non_execute} non exécuté(s) sur ${x.tests}">
          ${[[x.reussi, "qf-pl-reussi"], [x.echec, "qf-pl-echec"], [x.autre, "qf-pl-autre"], [x.non_execute, "qf-gt-res-vide"]].filter(([v]) => v).map(([v, cl]) => `<i class="${cl}" style="flex:${v}"></i>`).join("")}</span>` : "";
      const alerte = x.stagne ? `<b class="qf-gt-alerte" style="left:${Math.min(98, pos(x.fin) + 0.4).toFixed(2)}%" title="Stagne : au-delà du seuil">!</b>` : "";
      return segs + pictos + resultats + alerte;
    };
    const f = gtFiltres[GT.filtre];
    // recherche par clé (ou titre) d'un plan ou d'une exécution : une exécution trouvée s'affiche dans son plan, avec les autres exécutions du plan
    const q = GT.inconnu ? "" : GT.cherche.trim().toLowerCase(),  // clé hors pilotage : la frise reste entière
      corr = x => !!q && (x.cle.toLowerCase().includes(q) || (x.resume || "").toLowerCase().includes(q));
    const plans = c.plans.filter(p => (!q || corr(p) || p.executions.some(corr)) && (!GT.actifs || !p.final) && (!GT.filtre || (GT.filtre === "plans_en_cours" ? p.classe === "en_cours" : GT.filtre === "plans_stagnent" ? p.stagne : p.executions.some(f))));
    const puce = (cle, n, lib, cls = "") => `<button type="button" class="qf-gt-chiffre ${GT.filtre === cle ? "qf-gt-chiffre-on" : ""}" data-gt-filtre="${cle}" ${n ? "" : "disabled"} title="${GT.filtre === cle ? "Retirer ce filtre" : "Ne garder que ces lignes"}"><b class="${n ? cls : ""}">${n}</b>${lib}</button>`;
    const legende = [["a_faire", "À faire"], ["en_cours", "En cours"], ["pause", "Pause"], ["stopped", "Stopped"], ["termine", "Terminé"]]
      .map(([k, l]) => `<span><i class="${GT_CLASSE[k]}"></i>${l}</span>`).join("") + `<span><b class="qf-gt-alerte qf-gt-alerte-leg">!</b>Stagne</span>`;
    // plan (ou exécution) choisi : ses indicateurs au-dessus de la frise, qui reste en dessous
    const choisi = c.plans.find(p => p.cle === GT.choisi || p.executions.some(x => x.cle === GT.choisi));
    KP.choisi = GT.choisi;
    const fiche = "", kpi = choisi ? kpPanneau(c, choisi) : GT.inconnu ? kpInconnu(GT.inconnu) : "";
    const suggestions = c.plans.flatMap(p => [`<option value="${esc(p.cle)}">Plan · ${esc(p.resume || "")}${(p.versions || []).length ? " · " + esc(p.versions.join(", ")) : ""}</option>`,
      ...p.executions.map(x => `<option value="${esc(x.cle)}">Exécution · ${esc(x.resume || "")} (plan ${esc(p.cle)})</option>`)]).join("");
    void plansEnCours; void plansStagnent;  // 4 chiffres seulement : ce qui avance, ce qui est interrompu, ce qui stagne, les anomalies
    return `<div class="qf-gt-resume">${puce("en_cours", compte.en_cours, "exécution(s) en cours", "qf-cours")}${puce("interrompues", compte.interrompues, "en pause ou Stopped", "qf-ko")}
        ${puce("stagnent", compte.stagnent, "qui stagnent", "qf-ko")}${puce("anomalies", compte.anomalies, "avec anomalie ouverte", "qf-ko")}</div>
      <div class="qf-carte qf-ligne-form" style="margin-bottom:12px;align-items:center">
        <label class="qf-us-champ" style="max-width:190px;flex:0 0 auto">Période<select class="qf-champ" id="qf-gt-jours">${[[30, "30 derniers jours"], [90, "3 derniers mois"], [180, "6 derniers mois"], [0, "Tout l'historique"]]
          .map(([v, l]) => `<option value="${v}" ${GT.jours === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="qf-us-champ" style="max-width:340px;flex:1 1 260px">Plan ou exécution<input class="qf-champ" id="qf-gt-cherche" type="search" list="qf-gt-suggestions" placeholder="Clé, titre ou version Jira…" value="${esc(GT.cherche)}" autocomplete="off"><datalist id="qf-gt-suggestions">${suggestions}</datalist></label>
        <label class="qf-us-champ" style="max-width:130px;flex:0 0 auto">Zoom<select class="qf-champ" id="qf-gt-zoom">${[[1, "Vue d'ensemble"], [2, "× 2"], [4, "× 4"]].map(([v, l]) => `<option value="${v}" ${GT.zoom === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="qf-case"><input type="checkbox" id="qf-gt-actifs" ${GT.actifs ? "checked" : ""}> Plans actifs seulement</label>
        <label class="qf-case" title="Relit toutes les minutes ce que l'atelier connaît déjà. Pour relire Jira et Xray : « Actualiser » dans Plans de test, « Lire l'historique dans Jira » dans Performance."><input type="checkbox" id="qf-gt-auto" ${GT.auto ? "checked" : ""}> Actualisation auto</label>
        <small class="qf-vide" id="qf-gt-maj" aria-live="off">${GT.maj ? "à jour à " + GT.maj.toLocaleTimeString("fr-FR", {hour: "2-digit", minute: "2-digit", second: "2-digit"}) : ""}</small>
        <button type="button" class="qf-bouton qf-petit" data-gt-plein title="${GT.plein ? "Revenir à l'affichage avec les menus (Échap)" : "Afficher la frise seule, sans les menus"}">${GT.plein ? "✕ Quitter le plein écran" : "⛶ Plein écran"}</button>
        <button type="button" class="qf-bouton qf-secondaire qf-petit" data-gt-plier="1">Tout déplier</button><button type="button" class="qf-bouton qf-secondaire qf-petit" data-gt-plier="0">Tout replier</button>
        <span class="qf-gt-legende">${legende}</span></div>
      ${kpi}
      <div class="qf-gt-zone ${fiche ? "qf-gt-avec-fiche" : ""}"><div class="qf-carte qf-gt" role="group" aria-label="Plans de test et exécutions dans le temps" style="--gt-fond:${fondWe};--gt-largeur:${520 * GT.zoom}px">
        <div class="qf-gt-rang qf-gt-tete"><div class="qf-gt-nom"><b>${plans.length} plan(s)${plans.length !== c.plans.length ? ` sur ${c.plans.length}` : ""}</b><small class="qf-vide">du ${esc(jour(t0))} à aujourd'hui</small></div><div class="qf-gt-piste qf-gt-axe">${axe}</div></div>
        ${plans.map(pl => {
          const filtrees = f ? pl.executions.filter(f) : pl.executions;
          const parExec = pl.executions.some(corr);
          // la boîte de temps du plan, en fond de chacune de ses exécutions : on voit ce qui tient dans la campagne et ce qui en sort
          const boite = pl.periodes.length ? `<i class="qf-gt-boite" style="left:${pos(pl.debut).toFixed(2)}%;width:${Math.max(0.4, pos(pl.fin) - pos(pl.debut)).toFixed(2)}%" title="Durée du plan ${esc(pl.cle)} : du ${esc(gtQuand(pl.debut))} ${pl.final ? "au " + esc(gtQuand(pl.fin)) : "à aujourd'hui"}"></i>` : "";
          const ouvert = GT.ouverts.has(pl.cle) || !!f || parExec, tout = GT.tout.has(pl.cle) || !!f || parExec, ex = tout ? filtrees : filtrees.slice(-25), k = pl.compte;
          return `<div class="qf-gt-rang qf-gt-plan ${GT.choisi === pl.cle ? "qf-gt-choisi" : ""} ${corr(pl) ? "qf-gt-trouve" : ""}" data-gt-ticket="${esc(pl.cle)}"><div class="qf-gt-nom"><button type="button" class="qf-gt-bascule" data-gt-plan="${esc(pl.cle)}" aria-expanded="${ouvert}" title="${ouvert ? "Replier" : "Voir"} ses exécutions">${ouvert ? "▾" : "▸"}</button>
              <span><span class="qf-gt-titre">${pl.orphelin ? `<span class="qf-kp-pastille qf-kp-p-orange">Sans plan de test</span>` : `<b class="qf-mono">${esc(pl.cle)}</b>`}${(pl.versions || []).map(v => `<span class="qf-kp-version" title="Version Jira affectée">${esc(v)}</span>`).join("")}${pl.roles.length ? `<span class="qf-statut qf-cours">${esc(pl.roles.join(", "))}</span>` : ""}${pl.stagne ? `<span class="qf-statut qf-ko" title="Campagne en cours sans exécution récente">stagne</span>` : ""}</span>
                <small class="qf-vide" title="${esc(pl.resume)}">${esc(pl.resume || "—")}</small>
                <small class="qf-vide">${esc(pl.statut || "—")} · ${pl.executions.length} exéc.${k.en_cours ? ` · ${k.en_cours} en cours` : ""}${k.stopped + k.pause ? ` · <span class="qf-ko-texte">${k.stopped + k.pause} interrompue(s)</span>` : ""}${k.termine ? ` · ${k.termine} terminée(s)` : ""}${(() => { const t = pl.executions.reduce((n, x) => n + (x.tests || 0), 0), f = pl.executions.reduce((n, x) => n + (x.tests || 0) - (x.non_execute || 0), 0);
                  return t ? ` · <b title="Tests ayant un résultat, sur l'ensemble des exécutions du plan dans la période">${Math.round(100 * f / t)} % exécuté</b>` : ""; })()}</small></span></div>
            <div class="qf-gt-piste">${grille}${barre(pl, false)}</div></div>
          ${ouvert ? ex.map(x => `<div class="qf-gt-rang qf-gt-exec ${GT.choisi === x.cle ? "qf-gt-choisi" : ""} ${corr(x) ? "qf-gt-trouve" : ""}" data-gt-ticket="${esc(x.cle)}"><div class="qf-gt-nom"><span><span class="qf-gt-titre"><b class="qf-mono">${esc(x.cle)}</b>${x.stagne ? `<span class="qf-statut qf-ko">stagne</span>` : ""}${(x.anomalies || []).length ? `<span class="qf-statut qf-attente" title="${esc(x.anomalies.join(", "))}">${x.anomalies.length} anomalie(s)</span>` : ""}</span>
                <small class="qf-vide" title="${esc(x.resume)}">${esc(x.resume || "")}</small>
                <small class="qf-vide">${esc(x.statut || "—")}${x.responsable ? " · " + esc(x.responsable) : ""}${x.tests ? ` · <span class="qf-ok-texte">${x.reussi} ✓</span> <span class="${x.echec ? "qf-ko-texte" : ""}">${x.echec} ✕</span> sur ${x.tests} · <b title="Part des tests de cette exécution qui ont un résultat">${Math.round(100 * (x.tests - x.non_execute) / x.tests)} % exécuté</b>` : " · aucun test"}</small></span></div>
              <div class="qf-gt-piste">${boite}${grille}${barre(x, true)}</div></div>`).join("")
            + (!f && pl.executions.length > 25 ? `<div class="qf-gt-rang qf-gt-exec"><div class="qf-gt-nom"><button type="button" class="qf-lien-bouton" data-gt-tout="${esc(pl.cle)}">${GT.tout.has(pl.cle) ? "N'afficher que les 25 plus récentes" : `Afficher les ${pl.executions.length} exécutions`}</button></div><div class="qf-gt-piste"></div></div>` : "")
            + (ex.length ? "" : `<div class="qf-gt-rang qf-gt-exec"><div class="qf-gt-nom"><small class="qf-vide">Aucune exécution dans cette période.</small></div><div class="qf-gt-piste"></div></div>`) : ""}`;
        }).join("") || `<div style="padding:14px">${vide("Aucun plan ne correspond à ces filtres.")}</div>`}</div>${fiche}</div>
      <p class="qf-note">Lecture : chaque barre est la vie d'un ticket, découpée en périodes de statut ; la bande fine sous une exécution donne les résultats de ses tests ; ▶ ⏸ ■ ✓ marquent démarrage, pause, arrêt et fin ; « ! » et le contour rouge signalent ce qui dépasse un seuil
        (à faire ${c.seuils.a_faire_j} j, en cours ${c.seuils.en_cours_j} j, pause ou Stopped ${c.seuils.stopped_j} j, campagne sans exécution ${c.seuils.campagne_sans_execution_j} j). Clique une ligne pour la fiche du ticket.
        ${c.sans_historique ? `${c.sans_historique} ticket(s) sans historique de statut lu : barre hachurée, de leur création à aujourd'hui.` : ""}</p>`;
  }

  function brancherPilotage() {
    const zg = $("#qf-gt-corps");
    if (!zg) return;
    const redessiner = () => { const y = window.scrollY, pr = $("#qf-principal"), yp = pr ? pr.scrollTop : 0, g = zg.querySelector(".qf-gt"), xg = g ? g.scrollLeft : 0;
      const ch = document.activeElement && document.activeElement.id === "qf-gt-cherche" ? document.activeElement.selectionStart : null;
      zg.innerHTML = gtCorps(S.chronologie); if (ch !== null) { const c2 = $("#qf-gt-cherche"); c2.focus(); try { c2.setSelectionRange(ch, ch); } catch (e) { /* champ sans sélection */ } }
      window.scrollTo(0, y); if (pr) pr.scrollTop = yp; const g2 = zg.querySelector(".qf-gt"); if (g2) g2.scrollLeft = xg; };
    const plein = oui => {
      GT.plein = oui; document.body.classList.toggle("qf-plein", oui);
      const d = document.documentElement;
      try { if (oui && !document.fullscreenElement && d.requestFullscreen) d.requestFullscreen().catch(() => {}); else if (!oui && document.fullscreenElement) document.exitFullscreen().catch(() => {}); } catch (e) { /* le plein écran du navigateur est un plus */ }
    };
    document.body.classList.toggle("qf-plein", GT.plein);
    if (!GT.maj) GT.maj = new Date();
    if (!GT.branche) {  // une seule fois pour la page : quitter le plein écran en changeant d'écran, par Échap, ou en sortant du plein écran du navigateur
      GT.branche = true;
      const sortir = () => { GT.plein = false; document.body.classList.remove("qf-plein"); const z = $("#qf-gt-corps"); if (z && S.chronologie) z.innerHTML = gtCorps(S.chronologie); };
      window.addEventListener("hashchange", () => { if (!location.hash.startsWith("#rapports/pilotage") && GT.plein) { sortir(); if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); } });
      document.addEventListener("keydown", ev => { if (ev.key === "Escape" && GT.plein) sortir(); });
      document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && GT.plein) sortir(); });
    }
    clearInterval(GT.minuteur);
    GT.minuteur = setInterval(async () => {
      if (!document.body.contains(zg)) return clearInterval(GT.minuteur);
      if (!GT.auto || document.hidden) return;
      try {
        const r = await fetch(`/api/performance/chronologie?jours=${GT.jours}`, {credentials: "same-origin"});
        if (!r.ok) return;
        S.chronologie = await r.json(); GT.maj = new Date(); redessiner();
      } catch (e) { /* atelier injoignable : on garde l'affichage, on réessaie à la minute suivante */ }
    }, GT_AUTO_S * 1000);
    zg.addEventListener("input", ev => {
      if (ev.target.id !== "qf-gt-cherche") return;
      GT.cherche = ev.target.value;
      // une suggestion choisie (clé exacte d'un plan ou d'une exécution) ouvre ses indicateurs au-dessus de la frise
      const cle = GT.cherche.trim().toUpperCase();
      GT.inconnu = null;
      if (cle && S.chronologie.plans.some(p => p.cle === cle || p.executions.some(x => x.cle === cle))) {
        GT.choisi = cle; const pl = S.chronologie.plans.find(p => p.cle === cle || p.executions.some(x => x.cle === cle)); GT.ouverts.add(pl.cle);
      } else if (/^[A-Z][A-Z0-9_]+-\d+$/.test(cle)) {  // clé complète mais absente du pilotage : on dit ce que c'est
        GT.choisi = "";
        clearTimeout(GT.identifie);
        GT.identifie = setTimeout(async () => {
          const i = await api(`/api/performance/identifier?cle=${encodeURIComponent(cle)}`).catch(() => ({cle, type: "INCONNU"}));
          if (GT.cherche.trim().toUpperCase() === cle) { GT.inconnu = i; redessiner(); }
        }, 350);
      }
      redessiner();
    });
    zg.addEventListener("change", ev => {
      if (ev.target.id === "qf-gt-auto") { GT.auto = ev.target.checked; return; }
      if (ev.target.id === "qf-gt-jours") { GT.jours = +ev.target.value; GT.ouverts = null; GT.choisi = ""; afficher(); }
      else if (ev.target.id === "qf-gt-zoom") { GT.zoom = +ev.target.value; redessiner(); }
      else if (ev.target.id === "qf-gt-actifs") { GT.actifs = ev.target.checked; redessiner(); }
    });
    zg.addEventListener("click", ev => {
      const lien = ev.target.closest("[data-acc-plan]");
      if (lien) { PL.plan = lien.dataset.accPlan; return; }
      if (ev.target.closest("a")) return;
      const b = ev.target.closest("button");
      if (b) {
        if (b.dataset.gtPlan) GT.ouverts.has(b.dataset.gtPlan) ? GT.ouverts.delete(b.dataset.gtPlan) : GT.ouverts.add(b.dataset.gtPlan);
        else if (b.dataset.gtTout) GT.tout.has(b.dataset.gtTout) ? GT.tout.delete(b.dataset.gtTout) : GT.tout.add(b.dataset.gtTout);
        else if (b.dataset.gtPlier) GT.ouverts = new Set(b.dataset.gtPlier === "1" ? S.chronologie.plans.map(p => p.cle) : []);
        else if (b.dataset.gtFiltre !== undefined) GT.filtre = GT.filtre === b.dataset.gtFiltre ? "" : b.dataset.gtFiltre;
        else if (b.dataset.gtFermer !== undefined) { GT.choisi = ""; GT.inconnu = null; }
        else if (b.dataset.kpRattacher) {  // écriture dans Xray : seulement sur ce clic, après confirmation
          const execs = b.dataset.kpExecs.split(","), plan = b.dataset.kpRattacher;
          if (!confirm(`Rattacher ${execs.join(", ")} au plan ${plan} dans Xray ?`)) return;
          b.disabled = true; b.textContent = "Rattachement…";
          api("/api/performance/rattacher", {method: "POST", body: {plan, executions: execs}}).then(async r => {
            S.chronologie = await api(`/api/performance/chronologie?jours=${GT.jours}`); GT.choisi = plan; GT.ouverts.add(plan); redessiner();
            if (r.refusees.length) alert(`Non rattachées : ${r.refusees.map(x => x.cle + " (" + x.raison + ")").join(", ")}`);
          }).catch(e => { alert(e.message); b.disabled = false; b.textContent = `Rattacher au plan ${plan}`; });
          return;
        }
        else if (b.dataset.gtPlein !== undefined) plein(!GT.plein);
        else return;
        return redessiner();
      }
      const rang = ev.target.closest("[data-gt-ticket]");
      if (rang) {  // un plan choisi montre aussi ses exécutions
        GT.choisi = GT.choisi === rang.dataset.gtTicket ? "" : rang.dataset.gtTicket;
        if (GT.choisi && rang.classList.contains("qf-gt-plan")) GT.ouverts.add(GT.choisi);
        redessiner();
      }
    });
  }

  /* Rapports › KPI d'un plan : un plan (ou une exécution, qui ouvre son plan) choisi dans une liste à auto-suggestion,
     lu d'un coup d'œil : version Jira affectée, responsable, cadrage vs campagne, et pour chaque exécution son
     environnement, son statut, son temps actif / en pause / arrêté, l'état de ses tests et la date de la dernière lecture.
     Mêmes données que la frise (copie locale, /api/performance/chronologie) : rien n'est recalculé ni estimé ici. */
  const KP = {choisi: ""};
  const KP_STATUT = {a_cadrer: "gris", a_faire: "gris", en_cours: "bleu", pause: "orange", stopped: "rouge", cloture: "vert", termine: "vert", annule: "gris", autre: "gris"};
  const kpDuree = s => s == null ? "—" : dureePf(s);
  const kpJour = iso => iso ? new Date(iso).toLocaleDateString("fr-FR", {day: "2-digit", month: "short", year: "numeric"}) : "—";
  function kpTemps(x) {  // temps passé par classe de statut, d'après les périodes (période en cours comprise)
    const t = {};
    for (const p of x.periodes || []) t[p.classe] = (t[p.classe] || 0) + (p.duree_s || 0);
    return t;
  }
  function kpBarre(segs, total) {  // barre empilée : [{cls, val, titre}]
    const t = total || segs.reduce((a, s) => a + (s.val || 0), 0);
    if (!t) return `<div class="qf-kp-barre qf-kp-barre-vide">pas de durée mesurée</div>`;
    return `<div class="qf-kp-barre">${segs.filter(s => s.val).map(s => `<span class="qf-kp-${s.cls}" style="flex:${s.val}" title="${esc(s.titre)}">${s.val / t >= .12 ? esc(s.court || "") : ""}</span>`).join("")}</div>`;
  }
  function kpPastille(classe, statut) { return `<span class="qf-kp-pastille qf-kp-p-${KP_STATUT[classe] || "gris"}">${esc(statut || "—")}</span>`; }
  function kpPanneau(c, plan) {  // le bloc KPI d'un plan, au-dessus de la frise du Pilotage
    const m = plan.mesures || {}, tp = kpTemps(plan);
    const cadrage = m.cadrage_s ?? (plan.classe === "a_cadrer" ? plan.depuis_s : null);
    const campagne = m.campagne_s ?? (tp.en_cours || null);
    const ex = plan.executions;
    const tests = ex.reduce((a, x) => ({n: a.n + (x.tests || 0), ok: a.ok + x.reussi, ko: a.ko + x.echec, ne: a.ne + x.non_execute, au: a.au + x.autre}), {n: 0, ok: 0, ko: 0, ne: 0, au: 0});
    const pct = v => tests.n ? Math.round(100 * v / tests.n) : 0;
    const arret = ex.reduce((a, x) => { const t = kpTemps(x); return a + (t.pause || 0) + (t.stopped || 0); }, 0);
    const actif = ex.reduce((a, x) => a + (kpTemps(x).en_cours || 0), 0);
    const tete = `<div class="qf-carte qf-kp-tete"><div><div class="qf-kp-cle">${lienXray(plan.cle)} ${kpPastille(plan.classe, plan.statut)}${plan.stagne ? ' <span class="qf-kp-pastille qf-kp-p-rouge">stagne</span>' : ""}</div>
        <h2>${esc(plan.resume || plan.cle)}</h2></div>
      <dl class="qf-kp-meta"><div><dt>Version Jira</dt><dd>${(plan.versions || []).map(v => `<span class="qf-kp-version">${esc(v)}</span>`).join(" ") || "—"}</dd></div>
        <div><dt>Responsable</dt><dd>${esc(plan.responsable || "—")}</dd></div>
        <div><dt>Créé le</dt><dd>${kpJour(plan.debut)}</dd></div>
        <div><dt>À jour au</dt><dd>${kpJour(plan.lu || c.fin)}</dd></div></dl>
      <button type="button" class="qf-icone qf-kp-fermer" data-gt-fermer aria-label="Fermer les indicateurs du plan" title="Fermer">✕</button></div>`;
    const tuiles = `<div class="qf-kp-tuiles">
      <div class="qf-kp-tuile"><span>Cadrage</span><b>${kpDuree(cadrage)}</b><small>${m.cadrage_s == null && cadrage != null ? "en cours" : "avant la campagne"}</small></div>
      <div class="qf-kp-tuile"><span>Campagne</span><b>${kpDuree(campagne)}</b><small>${m.campagne_s != null ? "clôturée" : campagne != null ? "en cours" : "pas commencée"}</small></div>
      <div class="qf-kp-tuile"><span>Exécution active</span><b>${kpDuree(actif || null)}</b><small>somme des exécutions</small></div>
      <div class="qf-kp-tuile ${arret ? "qf-kp-alerte" : ""}"><span>Arrêt / pause</span><b>${kpDuree(arret || null)}</b><small>${ex.filter(x => ["pause", "stopped"].includes(x.classe)).length} exécution(s) interrompue(s)</small></div>
      <div class="qf-kp-tuile"><span>Tests réussis</span><b>${pct(tests.ok)} %</b><small>${tests.ok} / ${tests.n} · ${tests.ko} en échec</small></div></div>`;
    const cycle = `<div class="qf-carte"><h3>Cadrage vs campagne</h3>
      ${kpBarre([{cls: "cadrage", val: cadrage, court: "Cadrage " + kpDuree(cadrage), titre: "Cadrage"}, {cls: "campagne", val: campagne, court: "Campagne " + kpDuree(campagne), titre: "Campagne"}])}
      <div class="qf-kp-legende"><i class="qf-kp-cadrage"></i>Cadrage<i class="qf-kp-campagne"></i>Campagne</div>
      <h3 style="margin-top:14px">Tests du plan</h3>
      ${kpBarre([{cls: "ok", val: tests.ok, court: tests.ok + " réussis", titre: "Réussis"}, {cls: "ko", val: tests.ko, court: tests.ko + " échecs", titre: "En échec"},
                 {cls: "au", val: tests.au, court: String(tests.au), titre: "Autre statut"}, {cls: "ne", val: tests.ne, court: tests.ne + " à exécuter", titre: "Non exécutés"}])}
      <div class="qf-kp-legende"><i class="qf-kp-ok"></i>Réussi<i class="qf-kp-ko"></i>Échec<i class="qf-kp-au"></i>Autre<i class="qf-kp-ne"></i>Non exécuté</div></div>`;
    const lignes = ex.map(x => {
      const t = kpTemps(x);
      return `<tr class="${x.cle === KP.choisi ? "qf-kp-choisie" : ""}"><td>${lienXray(x.cle)}<div class="qf-kp-resume">${esc(x.resume || "")}</div></td>
        <td>${(x.environnements || []).map(e => `<span class="qf-kp-env">${esc(e)}</span>`).join(" ") || "—"}</td>
        <td>${esc(x.responsable || "—")}</td>
        <td>${kpPastille(x.classe, x.statut)}${x.stagne ? '<div class="qf-kp-stagne">stagne</div>' : ""}</td>
        <td>${kpBarre([{cls: "attente", val: t.a_faire, titre: "À faire " + kpDuree(t.a_faire)}, {cls: "actif", val: t.en_cours, court: kpDuree(t.en_cours), titre: "Actif " + kpDuree(t.en_cours)},
                       {cls: "pause", val: t.pause, court: kpDuree(t.pause), titre: "Pause " + kpDuree(t.pause)}, {cls: "stop", val: t.stopped, court: kpDuree(t.stopped), titre: "Stopped " + kpDuree(t.stopped)}])}</td>
        <td>${kpBarre([{cls: "ok", val: x.reussi, court: String(x.reussi), titre: "Réussis"}, {cls: "ko", val: x.echec, court: String(x.echec), titre: "Échecs"},
                       {cls: "au", val: x.autre, titre: "Autre"}, {cls: "ne", val: x.non_execute, court: String(x.non_execute), titre: "Non exécutés"}])}<small>${x.tests} tests</small></td>
        <td>${kpJour(x.lu || c.fin)}</td></tr>`;
    }).join("");
    const table = `<div class="qf-carte qf-table-defile"><h3>${plan.orphelin ? "Exécutions sans plan" : "Exécutions du plan"} <small class="qf-vide">${ex.length}</small></h3>
      <table class="qf-table qf-kp-table"><thead><tr><th>Exécution</th><th>Environnement</th><th>Assignée à</th><th>Statut</th><th>Temps : attente · actif · pause · arrêt</th><th>Tests</th><th>À jour au</th></tr></thead>
      <tbody>${lignes || `<tr><td colspan="7">${vide("Aucune exécution rattachée.")}</td></tr>`}</tbody></table>
      <div class="qf-kp-legende"><i class="qf-kp-attente"></i>À faire<i class="qf-kp-actif"></i>Actif<i class="qf-kp-pause"></i>Pause<i class="qf-kp-stop"></i>Stopped</div></div>`;
    const exChoisie = ex.find(x => x.cle === KP.choisi);
    if (plan.orphelin) return `<section class="qf-kp" aria-label="Exécutions sans plan de test">${kpOrphelin(plan)}${exChoisie ? kpExecution(exChoisie) : ""}<div class="qf-kp-grille qf-kp-grille-seule">${table}</div></section>`;
    return `<section class="qf-kp" aria-label="Indicateurs du plan ${esc(plan.cle)}">${tete}${tuiles}${exChoisie ? kpExecution(exChoisie) : ""}<div class="qf-kp-grille">${cycle}${table}</div></section>`;
  }
  function kpInconnu(i) {  // la clé cherchée n'est ni un plan ni une exécution du pilotage
    const quoi = i.type === "INCONNU" ? "Ce ticket n'est pas connu de l'atelier (ni plan de test, ni exécution, ni test lu dans Xray)."
      : i.type === "TEST_PLAN" ? "C'est un plan de test, mais il n'est pas suivi par le pilotage de cette application, ou n'a aucune exécution dans la période."
      : i.type === "TEST_EXECUTION" ? "C'est une exécution de test, mais elle n'est pas dans la période choisie, ou appartient à une autre application."
      : `C'est un${i.libelle === "user story" ? "e" : ""} ${esc(i.libelle)}, pas un plan de test ni une exécution.`;
    return `<div class="qf-carte qf-kp-inconnu" role="status"><b>${esc(i.cle)}</b>${i.resume ? ` · ${esc(i.resume)}` : ""}<p>${quoi}</p>
      <small>Saisis la clé d'un <b>plan de test</b> ou d'une <b>exécution</b> : la liste propose ceux que suit le pilotage.</small>
      <button type="button" class="qf-icone qf-kp-fermer" data-gt-fermer aria-label="Fermer" title="Fermer">✕</button></div>`;
  }
  function kpExecution(x) {  // l'exécution cherchée : ses propres chiffres, entre ceux du plan et le tableau
    const t = kpTemps(x), m = x.mesures || {}, pct = x.tests ? Math.round(100 * x.reussi / x.tests) : null;
    const tuile = (lib, val, sous, cls = "") => `<div class="qf-kp-tuile ${cls}"><span>${lib}</span><b>${val}</b><small>${sous}</small></div>`;
    return `<div class="qf-carte qf-kp-exec"><div class="qf-kp-exec-tete"><span class="qf-kp-exec-marque">Exécution choisie</span> ${lienXray(x.cle)} ${kpPastille(x.classe, x.statut)}
        <span class="qf-kp-resume">${esc(x.resume || "")}</span><span class="qf-kp-exec-qui">${(x.environnements || []).map(e => `<span class="qf-kp-env">${esc(e)}</span>`).join(" ")} · ${esc(x.responsable || "non assignée")}</span></div>
      <div class="qf-kp-tuiles qf-kp-tuiles-6">
        ${tuile("Attente avant démarrage", kpDuree(m.attente_s ?? t.a_faire ?? null), "de la création au 1er démarrage")}
        ${tuile("Temps actif", kpDuree(t.en_cours ?? null), "en exécution")}
        ${tuile("En pause", kpDuree(t.pause ?? null), `${(x.periodes || []).filter(p => p.classe === "pause").length} pause(s)`, t.pause ? "qf-kp-alerte" : "")}
        ${tuile("Arrêtée (Stopped)", kpDuree(t.stopped ?? null), `${(x.periodes || []).filter(p => p.classe === "stopped").length} arrêt(s)`, t.stopped ? "qf-kp-alerte-rouge" : "")}
        ${tuile("Reprises", m.reprises ?? (x.periodes || []).filter((p, k, a) => k && p.classe === "en_cours" && ["pause", "stopped"].includes(a[k - 1].classe)).length, "après pause ou arrêt")}
        ${tuile("Tests réussis", pct == null ? "—" : pct + " %", `${x.reussi} / ${x.tests} · ${x.echec} en échec · ${x.non_execute} à exécuter`)}</div></div>`;
  }
  function kpOrphelin(g) {  // groupe d'exécutions qu'aucun plan suivi ne contient
    const sug = g.plans_suggeres || [];
    return `<div class="qf-carte qf-kp-tete qf-kp-orphelin"><div><div class="qf-kp-cle"><span class="qf-kp-pastille qf-kp-p-orange">Sans plan de test</span>${(g.versions || []).map(v => `<span class="qf-kp-version">${esc(v)}</span>`).join("")}</div>
        <h2>${g.executions.length} exécution(s) rattachée(s) à aucun plan suivi</h2>
        <p class="qf-kp-aide">${sug.length ? `Plan probable, car il porte la même version Jira : ${sug.map(p => `<b>${lienXray(p.cle)}</b> ${esc(p.resume || "")}`).join(", ")}. Rattache-les à ce plan : elles entreront dans ses indicateurs.</p>
          <div class="qf-kp-actions">${sug.map(p => `<button type="button" class="qf-bouton qf-petit" data-kp-rattacher="${esc(p.cle)}" data-kp-execs="${esc(g.executions.map(x => x.cle).join(","))}">Rattacher les ${g.executions.length} exécution(s) au plan ${esc(p.cle)}</button>`).join("")}
          <small class="qf-vide">Écrit dans Xray, seulement sur ton clic.</small></div><p class="qf-kp-aide" hidden>`
          : (g.versions || []).length ? "Aucun plan suivi ne porte cette version Jira : crée le plan de la version dans Xray, ou ajoute-lui la version, puis rattache-y ces exécutions."
          : "Ces exécutions n'ont pas de version Jira : renseigne leur fixVersion pour que l'atelier propose le plan de la version."}</p></div>
      <button type="button" class="qf-icone qf-kp-fermer" data-gt-fermer aria-label="Fermer" title="Fermer">✕</button></div>`;
  }

  /* Rapports : couverture, exécutions, performance, ce qu'il faut surveiller, pilotage dans le temps. */
  /* Couverture sans instantané Xray (copie locale jamais synchronisée) : la couverture des tests de l'atelier, et la
     synchronisation à lancer d'un clic (lecture seule dans Jira / Xray, selon la JQL de Paramètres › Configuration). */
  function couvertureSansXray(i) {
    const a = i.atelier || {}, t = a.tests_bdd || {}, p = a.parcours || {}, e = a.ecrans || {};
    const pct = x => x == null ? "—" : Math.round(100 * x) + " %";
    return `<div class="qf-carte qf-alerte"><b>Aucune copie locale de Xray pour cette application</b>
        <p class="qf-vide" style="margin:4px 0 8px">La couverture Xray (tests, exigences, modules), la performance des campagnes et le pilotage lisent une copie
          locale de Xray, faite à la demande. Elle n'a jamais été faite ici : la configuration Jira / Xray est bonne, il suffit de synchroniser
          (lecture seule, rien n'est écrit dans Xray). Périmètre lu : Paramètres › Tests Xray de l'application.</p>
        <div class="qf-boutons"><button type="button" class="qf-bouton qf-petit" id="qf-sync-xray">Synchroniser depuis Xray</button>
          <a class="qf-lien" href="#parametres/xray">Régler le périmètre lu (JQL, dossiers)</a></div>
        <p class="qf-vide" id="qf-sync-xray-res" role="status" style="margin:6px 0 0"></p></div>
      <h3>En attendant : la couverture des tests de l'atelier</h3>
      <div class="qf-chiffres qf-chiffres-ligne"><div><b>${t.total ?? 0}</b><span>scénarios BDD</span></div><div><b>${t.automatises ?? 0}</b><span>automatisés (${pct(t.taux_automatisation)})</span></div>
        <div><b>${t.reussis ?? 0}</b><span>réussis au dernier run</span></div><div><b>${p.couverts ?? 0} / ${p.total ?? 0}</b><span>parcours couverts</span></div>
        <div><b>${e.couverts ?? 0} / ${e.total ?? 0}</b><span>écrans couverts</span></div></div>
      ${(p.non_couverts || []).length ? `<div class="qf-carte"><h3>Parcours sans test</h3>${p.non_couverts.map(x => `<div class="qf-ligne"><span>${esc(x.libelle)}</span><small class="qf-vide">${esc(x.completude || "")}</small></div>`).join("")}</div>` : ""}`;
  }
  document.addEventListener("click", async e => {  // Rapports › Couverture : synchronisation Xray à la demande
    const b = e.target.closest("#qf-sync-xray");
    if (!b) return;
    const z = $("#qf-sync-xray-res");
    b.disabled = true; b.textContent = "Synchronisation en cours…"; z.textContent = "Lecture des tests, exigences et liens dans Jira / Xray : cela peut prendre une ou deux minutes.";
    try {
      const r = await api("/api/patrimoine/synchroniser", {method: "POST", body: {}});
      z.textContent = `Synchronisé : ${(r && r.tests_application) ?? "?"} test(s).`;
      afficher();
    } catch (err) { b.disabled = false; b.textContent = "Synchroniser depuis Xray"; z.textContent = "Synchronisation impossible : " + err.message; }
  });

  async function ecranRapports(arg) {
    const perf = String(arg || "").startsWith("performance");
    if (perf) PF.section = arg.endsWith("/executions") ? "execs" : arg.endsWith("/plans") ? "plans" : arg.endsWith("/debit") ? "debit" : PF.section;
    if (String(arg || "").startsWith("pilotage/")) GT.choisi = decodeURIComponent(arg.slice(9)).toUpperCase();  // lien direct vers un plan ou une exécution
    const onglet = perf ? "performance" : String(arg || "").startsWith("pilotage") ? "pilotage" : ["executions", "surveillance"].includes(arg) ? arg : "couverture";
    const nav = `<nav class="qf-onglets" aria-label="Rapports"><a href="#rapports/couverture" ${onglet === "couverture" ? 'aria-current="page"' : ""}>Couverture</a>
      <a href="#rapports/executions" ${onglet === "executions" ? 'aria-current="page"' : ""}>Exécutions</a>
      <a href="#rapports/performance" ${onglet === "performance" ? 'aria-current="page"' : ""}>Performance des campagnes</a>
      <a href="#rapports/surveillance" ${onglet === "surveillance" ? 'aria-current="page"' : ""}>À surveiller</a>
      <a href="#rapports/pilotage" ${onglet === "pilotage" ? 'aria-current="page"' : ""}>Digital Center QA — Pilotage</a></nav>`;
    let corps;

    if (onglet === "pilotage") { S.chronologie = await api(`/api/performance/chronologie?jours=${GT.jours}`); GT.maj = new Date(); corps = `<div id="qf-gt-corps">${gtCorps(S.chronologie)}</div>`; }
    else
    if (onglet === "surveillance") { S.surveillance = await api("/api/surveillance"); corps = `<div id="qf-sv-corps">${survCorps(S.surveillance)}</div>`; }
    else if (onglet === "performance") corps = await ecranPerformance();
    else if (onglet === "couverture") {
      const d = await api("/api/graphes/couverture/indicateurs").catch(e => ({erreur: e.message}));  // les chiffres seuls : pas le graphe ni le MBT
      const i = (d || {}).indicateurs;
      corps = d.erreur ? `<p class="qf-erreur">${esc(d.erreur)}</p>` : !(i && i.disponible) ? couvertureSansXray(i || {})
        : `<div class="qf-chiffres qf-chiffres-ligne"><div><b>${i.global.tests}</b><span>tests Xray</span></div><div><b>${i.global.automatises}</b><span>automatisés</span></div>
            <div><b>${i.global.manuels}</b><span>manuels</span></div><div><b>${i.exigences_non_couvertes.length}</b><span>exigences non couvertes</span></div></div>
          <div class="qf-carte qf-table-defile"><table class="qf-table"><thead><tr><th>Module</th><th>Tests</th><th>Automatisés</th><th>Manuels</th></tr></thead><tbody>
            ${i.modules.map(m => `<tr><td>${esc(m.module)}</td><td>${m.tests}</td><td>${m.automatises}</td><td>${m.manuels}</td></tr>`).join("")}</tbody></table></div>
          <div class="qf-grille2"><div class="qf-carte"><h3>Exigences non couvertes</h3>${i.exigences_non_couvertes.map(e => `<div class="qf-ligne"><span>${lienXray(e.cle)} ${esc(e.resume || "")}</span></div>`).join("") || vide("Aucune.")}</div>
            <div class="qf-carte"><h3>Couvertes sans automatisation</h3>${i.exigences_sans_automatisation.map(e => `<div class="qf-ligne"><span>${lienXray(e.cle)} ${esc(e.resume || "")}<br><small class="qf-vide">${e.tests.map(t => esc(t)).join(", ")}</small></span></div>`).join("") || vide("Aucune.")}</div></div>
          <p class="qf-note">Instantané du ${esc(date(d.instantane && d.instantane.date))}${d.instantane && d.instantane.source ? " · " + esc(d.instantane.source) : ""}.</p>`;
    } else {
      const x = await api("/api/qaflow/execution").catch(e => ({erreur: e.message}));
      const k = x.compteurs || {};
      corps = x.erreur ? `<p class="qf-erreur">${esc(x.erreur)}</p>` : `<div class="qf-chiffres qf-chiffres-ligne"><div><b>${k.executions ?? 0}</b><span>exécutions</span></div>
          <div><b>${k.reussies ?? 0}</b><span>réussies</span></div><div><b>${k.en_echec ?? 0}</b><span>en échec</span></div>
          <div><b>${k.tests_passes ?? 0}</b><span>tests passés</span></div><div><b>${k.tests_echoues ?? 0}</b><span>tests échoués</span></div></div>
        <div class="qf-carte qf-table-defile"><table class="qf-table"><thead><tr><th>Exécution</th><th>Date</th><th>Plateforme</th><th>Passés</th><th>Échoués</th><th>Xray</th></tr></thead><tbody>
          ${(x.recents || []).map(r => `<tr><td><b>${esc(r.nom)}</b><br><small class="qf-vide qf-mono">${esc(r.id)}</small></td><td>${esc(date(r.debut))}</td><td>${esc(r.plateforme || "—")}</td>
            <td>${r.passes ?? "—"}</td><td class="${r.echecs ? "qf-ko-texte" : ""}">${r.echecs ?? "—"}</td><td>${r.xray ? lienXray(r.xray) : "—"}</td></tr>`).join("")}</tbody></table></div>`;
    }
    return `<h1 class="qf-titre">Rapports</h1><p class="qf-sous">Couverture du patrimoine de tests et historique des exécutions de l'application.</p>${nav}${corps}`;
  }

  /* ------------------------------------------------------------------ Travail de l'agent en direct
     Ce que l'agent fait pour une demande (annonces, outils appelés) et ce qu'il demande : on lui répond ici, le travail
     continue sans être relancé (jeu de données, question métier, choix, validation). */
  const ETAT_DEMANDE = {en_attente: "En attente de l'agent", en_cours: "En cours", termine: "Terminée", echec: "Échouée", annule: "Arrêtée"};
  const QF_NATURES = {jdd: "Jeu de données", metier: "Question métier", choix: "Choix", validation: "Validation", autre: "Question"};
  const AIDE_NATURE = {jdd: "Donne le jeu de données (un jeu existant ou les valeurs). Jamais de mot de passe ni de code : sa référence, ex. {{env:MOT_DE_PASSE_VALIDE}}.",
    metier: "Réponds comme à un collègue : la règle, le comportement attendu, le libellé exact.",
    choix: "Choisis une option (et précise si besoin).", validation: "Confirme ou corrige l'hypothèse de l'agent.", autre: ""};

  const agentFini = r => ["terminée", "échouée", "annulée"].includes(((r || {}).demande || {}).statut);
  async function ecranAgent(did) {
    if (!did) return `<a class="qf-retour" href="#accueil">← Accueil</a>${vide("Demande non précisée.")}`;
    const r = await api(`/api/qaflow/agent/${encodeURIComponent(did)}`);
    S.agentFini = agentFini(r);
    if (!S.jeuxConnus) S.jeuxConnus = await api("/api/qaflow/jeux-robot").catch(() => []);
    return `<a class="qf-retour" href="#accueil">← Accueil</a>
      <h1 class="qf-titre">Travail de l'agent en direct</h1>
      <p class="qf-sous">${esc(r.demande.titre)}</p>
      ${blocStudioDirect()}
      <div id="qf-agent-keywords"></div>
      <div id="qf-agent-zone">${corpsAgent(r)}</div>`;
  }

  /* Automation Studio en direct (repris de /plateforme) : l'écran que l'agent pilote, l'élément qu'il va toucher,
     chacun de ses appels d'outils au moment où il a lieu, Pause / Reprendre / Arrêter, et l'étape qu'il propose
     (propose_step) à valider, corriger ou refuser. Les décisions restent à la QA. */
  const FAM_AD = {ecran: ["écran", "var(--accent)"], ecriture: ["écrit", "#7c3aed"], revue: ["revue", "var(--orange)"],
    execution: ["exécute", "var(--vert)"], lecture: ["lit", "var(--texte-2, #888)"]};
  const blocStudioDirect = () => `<section class="qf-carte qf-studio-direct" id="qf-studio-direct" aria-label="Automation Studio en direct">
      <div class="qf-tache-tete"><h3 style="margin:0">Automation Studio en direct <small class="qf-vide" id="qf-ad-cible"></small></h3>
        <span class="qf-boutons"><span id="qf-ad-etat" class="qf-vide"></span>
          <button type="button" class="qf-bouton qf-petit qf-secondaire" data-pilote="pause" title="L'agent attend avant son prochain outil">⏸ Pause</button>
          <button type="button" class="qf-bouton qf-petit qf-secondaire" data-pilote="actif" title="L'agent reprend">▶ Reprendre</button>
          <button type="button" class="qf-bouton qf-petit qf-secondaire qf-danger" data-pilote="arret" title="Le prochain outil de l'agent échoue avec « arrêté par l'automaticien »">■ Arrêter</button></span></div>
      <div id="qf-ad-attente"></div>
      <div class="qf-ad-zones">
        <div class="qf-ad-ecran-z"><div class="qf-ad-cadre-z"><div id="qf-ad-ecran" class="qf-ad-ecran"><span class="qf-vide">En attente de l'écran piloté par l'agent (device, émulateur ou navigateur).</span></div>
          <div id="qf-ad-cadre" class="qf-ad-cadre" hidden><span id="qf-ad-cadre-l"></span></div></div>
          <small class="qf-vide">Mobile : écran lu en direct. Navigateur : image envoyée après chaque action de l'agent.</small></div>
        <div><div class="qf-tache-tete"><b>Ce que fait l'agent, outil par outil</b><label class="qf-case qf-vide"><input type="checkbox" id="qf-ad-lect"> masquer les lectures</label></div>
          <ol class="qf-ad-fil" id="qf-ad-fil"><li class="qf-vide">Aucun appel pour l'instant.</li></ol></div></div></section>`;

  const AD = {vus: -1, image: 0, attente: "", charge: false};
  async function majStudioDirect() {
    const z = $("#qf-studio-direct");
    if (!z || document.hidden) return;
    const a = await api("/api/mcp/activite").catch(() => null);
    if (!a || !$("#qf-studio-direct")) return;
    z.querySelectorAll("[data-pilote]").forEach(b => { b.disabled = b.dataset.pilote === a.controle; });
    const depuis = a.dernier ? Math.round(Date.now() / 1000 - a.dernier) : null;
    $("#qf-ad-etat").innerHTML = a.controle === "pause" ? '<span class="qf-statut qf-attente">en pause</span>'
      : a.controle === "arret" ? '<span class="qf-statut qf-ko">arrêté</span>'
      : a.actif ? `<span class="qf-statut qf-ok">actif</span> dernier appel il y a ${depuis} s` : '<span class="qf-statut">inactif</span>';
    $("#qf-ad-cible").textContent = a.flux && a.flux.platform ? `· ${a.flux.platform}${a.flux.udid ? " " + a.flux.udid : ""}` : "";
    // étape proposée par l'agent (propose_step) : réponse ici, il attend
    const at = a.attente;
    if (((at && at.id) || "") !== AD.attente) {
      AD.attente = (at && at.id) || "";
      $("#qf-ad-attente").innerHTML = at && at.step ? `<div class="qf-ad-question"><b>L'agent attend ta réponse sur cette étape</b>
          <p><span class="qf-mono">${esc(at.step.gherkin || "")}</span>${at.step.keyword ? ` · keyword <span class="qf-mono">${esc(at.step.keyword)}</span>` : ""}${(at.step.locators || []).length ? ` · locators <span class="qf-mono">${esc(at.step.locators.join(", "))}</span>` : ""}</p>
          ${at.step.commentaire ? `<p class="qf-vide">${esc(at.step.commentaire)}</p>` : ""}
          <label>Correction (pour « Corriger »)<input class="qf-champ" id="qf-ad-cor" value="${esc(at.step.gherkin || "")}"></label>
          <div class="qf-boutons"><button type="button" class="qf-bouton qf-petit" data-rep="valider">Valider</button>
            <button type="button" class="qf-bouton qf-petit qf-secondaire" data-rep="corriger">Corriger</button>
            <button type="button" class="qf-bouton qf-petit qf-secondaire qf-danger" data-rep="refuser">Refuser</button></div></div>` : "";
      z.querySelectorAll("[data-rep]").forEach(b => b.onclick = async () => {
        b.disabled = true;
        try { await api("/api/agent/reponse", {method: "POST", body: {id: at.id, decision: b.dataset.rep, texte: b.dataset.rep === "corriger" ? $("#qf-ad-cor").value : ""}}); AD.attente = ""; majStudioDirect(); }
        catch (e) { b.disabled = false; alert(e.message); }
      });
    }
    // une ligne par appel : l'état de fin remplace celui du début
    const parAppel = [];
    for (const e of a.evenements || []) {
      if (e.type === "mcp_annonce") { parAppel.push({...e, annonce: true}); continue; }
      if (e.etat !== "debut") { const i = parAppel.map(x => x.nom).lastIndexOf(e.nom); if (i >= 0 && parAppel[i].etat === "debut") { parAppel[i] = {...parAppel[i], ...e, args: parAppel[i].args}; continue; } }
      parAppel.push(e);
    }
    const masquer = $("#qf-ad-lect").checked;
    const l = parAppel.filter(e => !masquer || e.annonce || e.famille !== "lecture").reverse().slice(0, 80);
    $("#qf-ad-fil").innerHTML = l.map(e => {
      if (e.annonce) return `<li class="qf-ad-annonce"><small class="qf-mono">${esc(e.heure || "")}</small> <b>${esc(e.intention || e.texte || "")}</b></li>`;
      const [fam, coul] = FAM_AD[e.famille] || FAM_AD.lecture;
      return `<li style="border-left:3px solid ${coul}" title="${esc(JSON.stringify(e.args || {}))}"><small class="qf-mono">${esc(e.heure || "")}</small>
        <span class="qf-statut" style="color:${coul}">${esc(fam)}</span> <b class="qf-mono">${esc(e.nom || "")}</b>
        ${e.etat === "debut" ? '<span class="qf-statut qf-cours">en cours…</span>' : e.etat === "erreur" ? `<span class="qf-statut qf-ko">erreur</span> <small class="qf-erreur">${esc(e.message || "")}</small>`
          : `<small class="qf-vide">${esc(e.duree ?? "")} s · ${esc(e.resultat || "")}</small>`}</li>`;
    }).join("") || '<li class="qf-vide">Aucun appel pour l\'instant.</li>';
    // l'écran : relu quand l'agent agit ou envoie une nouvelle image
    const n = (a.evenements || []).length, t = (a.image_agent || {}).t || 0;
    // miroir : à chaque tour tant que l'agent travaille (ou dès qu'il agit), une image à la fois, en JPEG léger
    if (a.flux && a.flux.platform && !AD.charge && (n !== AD.vus || t !== AD.image || a.actif)) {
      AD.vus = n; AD.image = t; AD.charge = true;
      const img = new Image();
      img.alt = "Écran piloté par l'agent";
      img.onload = () => { AD.charge = false; const m = $("#qf-ad-ecran"); if (m) m.replaceChildren(img); cadrer(a.surlignage); };
      img.onerror = () => { AD.charge = false; };
      img.src = "/api/frame.png?leger=1&t=" + Date.now();
    } else if (!(a.flux && a.flux.platform)) dernierEcranAgent();
    else cadrer(a.surlignage);
  }

  /* Plus rien n'est piloté en direct (travail fini, atelier redémarré) : le dernier écran que l'agent a vu, tel qu'il a
     été gardé dans sa dernière session (studio/sessions_agent), au lieu d'un cadre vide. */
  async function dernierEcranAgent() {
    if (AD.dernier !== undefined) return;
    AD.dernier = null;
    try {
      const l = await api("/api/agent/sessions");
      const s = (l || []).find(x => x.images > 0);
      if (!s) return;
      const d = await api(`/api/agent/sessions/${encodeURIComponent(s.id)}`);
      const e = (d.etapes || []).filter(x => x.image).pop();
      if (!e) return;
      AD.dernier = {session: s.id, image: e.image, heure: (e.date || "").slice(11, 16), outil: e.nom || ""};
      const m = $("#qf-ad-ecran");
      if (!m || m.querySelector("img")) return;
      m.innerHTML = `<figure style="margin:0"><img src="/api/agent/sessions/${encodeURIComponent(s.id)}/${encodeURIComponent(e.image)}" alt="Dernier écran vu par l'agent">
        <figcaption class="qf-vide" style="padding:6px">Plus d'écran piloté en direct : dernier écran vu par l'agent${AD.dernier.heure ? ` à ${esc(AD.dernier.heure)}` : ""}${AD.dernier.outil ? ` (après ${esc(AD.dernier.outil)})` : ""}.</figcaption></figure>`;
    } catch (err) { /* pas de session gardée : le message d'attente reste */ }
  }

  function cadrer(s) {  // élément que l'agent s'apprête à toucher, encadré sur l'écran
    const img = $("#qf-ad-ecran img"), c = $("#qf-ad-cadre");
    if (!c) return;
    if (!s || !img) { c.hidden = true; return; }
    const ri = img.getBoundingClientRect(), rp = c.parentElement.getBoundingClientRect();
    Object.assign(c.style, {left: `${ri.left - rp.left + s.x * ri.width}px`, top: `${ri.top - rp.top + s.y * ri.height}px`,
      width: `${Math.max(8, s.w * ri.width)}px`, height: `${Math.max(8, s.h * ri.height)}px`});
    $("#qf-ad-cadre-l").textContent = s.label || "";
    c.hidden = false;
  }

  function brancherStudioDirect() {
    const z = $("#qf-studio-direct");
    if (!z) return;
    AD.vus = -1; AD.image = 0; AD.attente = ""; delete AD.dernier;
    z.querySelectorAll("[data-pilote]").forEach(b => b.onclick = async () => {
      if (b.dataset.pilote === "arret" && !confirm("Arrêter l'agent ? Son prochain outil échouera ; il attendra tes instructions.")) return;
      try { await api("/api/agent/pilotage", {method: "POST", body: {etat: b.dataset.pilote}}); majStudioDirect(); } catch (e) { alert(e.message); }
    });
    $("#qf-ad-lect").onchange = majStudioDirect;
    majStudioDirect();
  }

  /* Décisions de keywords demandées par l'agent (étape proche d'un keyword existant) : prises ici, sans passer par Test
     Design. « Reprendre » : l'étape appelle le keyword existant ; « Nouveau » : un nouveau keyword est bien nécessaire. */
  /* Étapes proches d'un keyword existant, sans décision, pour ces scénarios BDD : [{cle, titre, etapes}]. */
  async function decisionsKeywords(cles) {
    const out = [];
    for (const cle of cles) {
      const v = await api(`/api/bdd/${encodeURIComponent(cle)}`).catch(() => null);
      if (!v) continue;
      const vus = new Set(), etapes = [];
      for (const e of [...(v.scenario.contexte || []), ...(v.scenario.scenarios || []).flatMap(x => x.etapes)]) {
        const x = (v.reutilisation || {})[e.id];
        if (!x || x.statut !== "proche" || vus.has(e.texte) || !(x.proches || []).length) continue;
        vus.add(e.texte);
        etapes.push({etape: e.id, texte: e.texte, keyword: x.proches[0].keyword, fichier: x.proches[0].fichier,
          jugement: x.proches[0].juge && x.jugement ? x.jugement.justification || "" : ""});
      }
      if (etapes.length) out.push({cle, titre: v.scenario.titre || "", etapes});
    }
    return out;
  }

  async function keywordsATrancher(did) {
    // scénarios BDD cités dans la demande ou ses questions (clé entière, ou suffixe d'un scénario MBT)
    const [r, liste] = await Promise.all([api(`/api/qaflow/agent/${encodeURIComponent(did)}`), api("/api/bdd")]);
    const texte = [r.demande.texte, r.demande.titre, ...r.questions.filter(q => q.statut === "ouverte").map(q => `${q.question} ${q.contexte || ""}`)].join(" ");
    return decisionsKeywords((liste || []).map(b => b.cle).filter(c => texte.includes(c) || (c.includes("_") && c.split("_").pop().length >= 8 && texte.includes(c.split("_").pop()))));
  }

  /* Le bloc des décisions, dans z : « Reprendre » le keyword existant ou « Nouveau keyword » ; apres() une fois décidé. */
  function rendreDecisionsKeywords(z, l, consigne, apres) {
    const n = l.reduce((t, x) => t + x.etapes.length, 0);
    z.innerHTML = !n ? "" : `<section class="qf-carte qf-kw-trancher" aria-label="Décisions de keywords">
      <div class="qf-tache-tete"><h3 style="margin:0">Décisions de keywords à prendre (${n})</h3>
        ${n > 1 ? `<button type="button" class="qf-bouton qf-petit qf-secondaire" data-kw-tout="reprendre" title="Reprendre le keyword existant pour toutes les étapes ci-dessous">Tout reprendre</button>` : ""}</div>
      <p class="qf-vide">Chacune de ces étapes ressemble à un keyword déjà dans le dépôt : le reprendre évite un doublon ; « Nouveau keyword » si l'action ou la vérification diffère.</p>
      ${l.map(x => `<div class="qf-kw-bdd"><b>${esc(x.titre || x.cle)}</b> <small class="qf-vide qf-mono">${esc(x.cle)}</small>
        ${x.etapes.map(e => `<div class="qf-ligne" data-kw-cle="${esc(x.cle)}" data-kw-etape="${esc(e.etape)}" data-kw-keyword="${esc(e.keyword)}">
          <span>« ${esc(e.texte)} »<br><small class="qf-vide">ressemble à « ${esc(e.keyword)} » <span class="qf-mono">${esc(e.fichier)}</span>${e.jugement ? ` · ${esc(e.jugement)}` : ""}</small></span>
          <span class="qf-boutons"><button type="button" class="qf-bouton qf-petit" data-kw="reprendre">Reprendre « ${esc(e.keyword.length > 40 ? e.keyword.slice(0, 38) + "…" : e.keyword)} »</button>
            <button type="button" class="qf-bouton qf-petit qf-secondaire" data-kw="nouveau">Nouveau keyword</button></span></div>`).join("")}</div>`).join("")}
      <p class="qf-vide">${esc(consigne)}</p>
      <p class="qf-erreur" data-kw-erreur hidden></p></section>`;
    const err = m => { const e = z.querySelector("[data-kw-erreur]"); if (e) { e.textContent = m; e.hidden = !m; } };
    const trancher = async (lignes, decision) => {
      err("");
      try {
        for (const li of lignes) await api(`/api/bdd/${encodeURIComponent(li.dataset.kwCle)}/operation`, {method: "POST",
          body: {op: "modifier_etape", etape: li.dataset.kwEtape, ...(decision === "reprendre" ? {keyword_lie: li.dataset.kwKeyword} : {keyword_nouveau: true})}});
      } catch (e) { err(e.message); }
      apres();
    };
    z.querySelectorAll("[data-kw]").forEach(b => b.onclick = () => { b.disabled = true; trancher([b.closest("[data-kw-cle]")], b.dataset.kw); });
    const tout = z.querySelector("[data-kw-tout]");
    if (tout) tout.onclick = () => { if (confirm(`Reprendre le keyword existant pour les ${n} étape(s) ?`)) { tout.disabled = true; trancher([...z.querySelectorAll("[data-kw-cle]")], "reprendre"); } };
    return n;
  }

  async function majKeywordsAgent(did) {
    const z = $("#qf-agent-keywords");
    if (!z) return;
    const l = await keywordsATrancher(did).catch(() => []);
    if (!$("#qf-agent-keywords")) return;
    rendreDecisionsKeywords(z, l, "Une fois tranchées, réponds « Fait » à la question de l'agent ci-dessous : il relance l'écriture.", () => majKeywordsAgent(did));
  }

  /* Frise de la demande : où en est l'agent, d'un coup d'œil (étapes déduites des outils qu'il a appelés). */
  const ETAPES_AGENT = {
    automatisation: [["Scénario et jeu", /studio_plan_automatisation|check_jdd|studio_socle|test_design|bdd/i], ["Génération", /studio_generer_depuis_bdd|write_file|ecrire/i],
      ["Contrôle", /dry/i], ["Run réel", /run_tests|lancer_run/i]],
    discovery: [["Session", /discovery_(demarrer|session|parcours_cadre)|open_web|ouvrir/i], ["Actions", /discovery_(agir|action|saisir|toucher)|goto_screen|tap|click|fill/i],
      ["Vérification", /discovery_verifier|verifier/i], ["Propositions", /proposer|propose/i]],
    mbt: [["Lecture", /knowledge|connaissance|mbt_(lire|modele)/i], ["Modèle", /mbt_/i], ["Propositions", /proposer|propose/i]]};
  function friseAgent(r) {
    const t = (r.demande.titre || "").toLowerCase();
    const genre = /automatis/.test(t) ? "automatisation" : /discovery|déroul|parcours/.test(t) && !/mbt/.test(t) ? "discovery" : /mbt|modèle/.test(t) ? "mbt" : "";
    if (!genre) return "";
    const outils = (r.fil || []).map(e => e.outil || "").join(" ");
    const etapes = [...ETAPES_AGENT[genre].map(([lib, re]) => [lib, re.test(outils)]), ["Terminé", r.demande.etat === "termine"]];
    const dernier = etapes.map(x => x[1]).lastIndexOf(true);
    const attend = (r.questions || []).some(q => q.statut === "ouverte") || (r.confirmations || []).length;
    const echec = ["echec", "annule"].includes(r.demande.etat);
    return `<ol class="qf-frise-agent" aria-label="Avancement de la demande">${etapes.map(([lib, fait], i) => {
      const cl = i <= dernier ? "qf-fa-fait" : i === dernier + 1 ? (echec ? "qf-fa-ko" : attend ? "qf-fa-attente" : r.demande.etat === "termine" ? "" : "qf-fa-cours") : "";
      const note = cl === "qf-fa-attente" ? "attend ta réponse" : cl === "qf-fa-ko" ? ETAT_DEMANDE[r.demande.etat] : cl === "qf-fa-cours" ? "en cours" : "";
      return `<li class="${cl}"><span>${i <= dernier ? "✓" : i + 1}</span><b>${esc(lib)}</b>${note ? `<small>${esc(note)}</small>` : ""}</li>`;
    }).join("")}</ol>`;
  }

  function corpsAgent(r) {
    S.agentTests = r.tests || [];
    S.agentImpactes = r.impactes || [];
    const d = r.demande, ouvertes = r.questions.filter(q => q.statut === "ouverte"), autres = r.questions.filter(q => q.statut !== "ouverte");
    const enCours = ["en_cours", "en_attente"].includes(d.etat);
    const fil = (r.fil || []).slice().reverse().map(e => `<li><small class="qf-mono">${esc(e.heure)}</small> ${e.type === "mcp_annonce" ? `<b>${esc(e.texte)}</b>`
      : `${esc(e.texte || e.outil)}${e.outil && e.texte ? ` <small class="qf-vide qf-mono">${esc(e.outil)}</small>` : ""}`}</li>`).join("");
    const confirmations = (r.confirmations || []).map(a => carteAttente({attente: a, id: a.sid, mode: ""})
      .replace("<h3>", `<p class="qf-vide" style="margin:0 0 4px">L'agent est bloqué tant que tu n'as pas répondu (abandon après 3 min)${a.parcours
        ? ` · <a class="qf-lien" href="#session/${encodeURIComponent(a.parcours)}">voir la session</a>` : ""}</p><h3>`)).join("");
    const proposes = (r.bdd_proposes || []).map(b => `<section class="qf-carte qf-bdd-propose" aria-label="Scénario corrigé proposé par l'agent">
        <div class="qf-tache-tete"><h3 style="margin:0">Scénario corrigé proposé par l'agent</h3>
          ${b.applique ? '<span class="qf-statut qf-ok">Appliqué</span>' : `<button type="button" class="qf-bouton qf-petit" data-appliquer-bdd="${esc(b.cle)}" ${b.applicable ? "" : "disabled"}>Appliquer ce BDD</button>`}</div>
        <p class="qf-vide" style="margin:4px 0"><a class="qf-lien" href="#design/${encodeURIComponent(b.cle)}">${esc(b.titre || b.cle)}</a> · ${b.etapes} étape(s).
          ${b.applique ? "Le scénario porte ces étapes : tu peux reprendre la demande." : "L'agent ne modifie jamais un scénario validé : relis sa version, applique-la, puis reprends la demande."}</p>
        <details ${b.applique ? "" : "open"}><summary>Voir le scénario proposé</summary><pre class="qf-gherkin">${esc(b.gherkin)}</pre></details></section>`).join("");
    const kj = r.keywords_juges || [];
    const juges = kj.length ? `<section class="qf-carte qf-bdd-propose" aria-label="Keywords jugés par l'agent">
        <div class="qf-tache-tete"><h3 style="margin:0">Keywords jugés par l'agent <span class="qf-statut qf-attente">${kj.length} à trancher</span></h3>
          <button type="button" class="qf-bouton qf-petit" id="qf-agent-keywords">Accepter ses jugements</button></div>
        <details><summary>Voir les ${kj.length} jugement(s)</summary>
          ${kj.map(x => `<div class="qf-ligne"><span>« ${esc(x.texte)} » <small class="qf-vide">${esc(x.cle)}</small></span>
            <span>${x.verdict === "réutiliser" ? `→ reprend <b>${esc(x.keyword)}</b>` : "→ nouveau keyword"}</span></div>`).join("")}</details></section>` : "";
    return `${friseAgent(r)}${confirmations}${proposes}${juges}<div class="qf-grille-agent">
      <div>
        <div class="qf-carte"><div class="qf-tache-tete"><b>${esc(r.agent)} · ${esc(ETAT_DEMANDE[d.etat] || d.etat)}</b>${statut(ouvertes.length || confirmations ? "a_decider" : d.etat)}</div>
          <p class="qf-vide">${esc(d.id)} · déposée ${esc(date(d.cree))}${d.pris ? ` · prise ${esc(date(d.pris))}` : ""}${d.fini ? ` · finie ${esc(date(d.fini))}` : ""} · ${d.mode === "cli" ? "ligne de commande" : "boîte de demandes"}</p>
          <div class="qf-boutons">${lienQaflow(d.ecran) ? `<a class="qf-bouton qf-petit qf-secondaire" href="${esc(lienQaflow(d.ecran))}">← Revenir à l'écran de la demande</a>` : ""}
            ${enCours ? `<button class="qf-bouton qf-petit qf-secondaire qf-danger" id="qf-agent-arreter">Arrêter la demande</button>` : ""}
            ${d.etat === "echec" || (d.etat === "termine" && (r.bdd_proposes || []).length) ? `<button class="qf-bouton qf-petit" id="qf-agent-reprendre" title="Relance l'automatisation : l'agent reprend où elle s'est arrêtée, avec tes réponses déjà données">Reprendre</button>` : ""}</div></div>
        ${blocTestsDemande(r.tests || [], enCours)}
        <div class="qf-carte" id="qf-agent-run" ${enCours ? "" : "hidden"}></div>
        ${(r.impactes || []).length ? blocNonRegression(r, enCours) : ""}
        <section class="qf-carte" aria-labelledby="qf-q-titre"><h3 id="qf-q-titre">${ouvertes.length ? `L'agent attend ta réponse (${ouvertes.length})` : "Questions de l'agent"}</h3>
          ${ouvertes.map(formQuestion).join("") || vide(enCours ? "Aucune question pour l'instant : s'il lui manque une donnée, une règle ou un choix, la question apparaît ici et le travail attend ta réponse sans s'arrêter." : "Aucune question ouverte.")}
          ${autres.length ? `<details style="margin-top:8px"><summary>Questions précédentes (${autres.length})</summary>${autres.map(q => `<div class="qf-ligne"><span><b>${esc(q.question)}</b><br>
            <small class="qf-vide">${esc(q.statut)}${q.choix ? " · choix : " + esc(q.choix) : ""}${q.reponse ? " · " + esc(q.reponse) : ""}${q.par ? " · " + esc(q.par) : ""}</small></span>
            ${q.statut === "répondue" ? `<span class="qf-boutons"><button type="button" class="qf-bouton qf-petit qf-secondaire" data-retenir-rapide="${esc(q.id)}" data-portee="application" title="L'agent appliquera cette réponse dans les prochaines demandes de cette application">Retenir (application)</button>
              <button type="button" class="qf-lien-bouton" data-retenir-rapide="${esc(q.id)}" data-portee="tous" title="Pour toutes les applications et tous les projets">tous les projets</button></span>` : ""}</div>`).join("")}</details>` : ""}</section>
        ${d.compte_rendu || d.erreur ? `<div class="qf-carte"><h3>Compte rendu</h3>${d.erreur ? `<p class="qf-erreur" style="white-space:pre-wrap">${esc(d.erreur)}</p>` : compteRendu(d.compte_rendu)}
          ${hypothesesCompteRendu(r.hypotheses)}
          ${["echec", "termine"].includes(d.etat) ? `<p class="qf-vide">Une demande close ne reprend pas : relance-la depuis son écran d'origine${lienQaflow(d.ecran) ? ` (<a class="qf-lien" href="${esc(lienQaflow(d.ecran))}">ouvrir</a>)` : ""} ; l'agent posera désormais ses questions ici au lieu de s'arrêter.</p>` : ""}</div>` : ""}
      </div>
      <div class="qf-carte"><div class="qf-tache-tete"><h3 style="margin:0">Ce que fait l'agent</h3><span class="qf-statut ${r.actif ? "qf-ok" : ""}">${r.actif ? "actif" : "silencieux"}</span></div>
        <ol class="qf-fil-agent">${fil || `<li class="qf-vide">${enCours ? "Rien de reçu depuis que l'agent a pris la demande." : "Demande close."}</li>`}</ol>
        <details><summary>Demande envoyée</summary><p class="qf-vide" style="white-space:pre-wrap">${esc(d.texte)}</p></details></div></div>`;
  }

  /* Tests de la demande : titre, état à jour (niveau), derniers runs, et « Rejouer » dès qu'un script existe. */
  const NIVEAU_TEST = {"conçu": ["À automatiser", ""], "généré": ["Automatisé · à vérifier", "qf-attente"], "exécuté": ["Automatisé · vérifié", "qf-ok"],
                       "fiabilisé": ["Fiabilisé", "qf-ok"], "à reprouver": ["À reprouver", "qf-ko"]};
  /* Non-régression : les autres tests qui partagent un fichier modifié par la demande. Pendant la demande, si l'agent
     les rejoue (réglage par défaut), on le dit sans bouton ; sinon (ou une fois la demande finie) : un seul bouton
     « Rejouer ». Le choix « sans / avec écran » ne concerne qu'un navigateur web : absent pour une application mobile. */
  function blocNonRegression(r, enCours) {
    const n = r.impactes.length, rj = r.rejeu || {mode: "agent", modes: {}}, parAgent = rj.mode === "agent";
    const liste = `<details><summary>${n} test(s) concerné(s)</summary><ul class="qf-cn-liste">${r.impactes.map(x => `<li>${esc(x.nom)} <small class="qf-vide">${esc(x.suite)}</small></li>`).join("")}</ul></details>`;
    const reglage = `<label class="qf-vide" style="display:inline-flex;gap:6px;align-items:center">Pour les prochaines demandes, qui rejoue les tests touchés ?
        <select class="qf-champ" id="qf-rejeu-mode">${Object.entries(rj.modes || {}).map(([k, l]) => `<option value="${esc(k)}" ${k === rj.mode ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
    const boutons = r.mobile
      ? `<button type="button" class="qf-bouton qf-petit" data-rejouer-impactes="1">Rejouer les ${n} test(s)</button>`
      : `<button type="button" class="qf-bouton qf-petit" data-rejouer-impactes="1">Rejouer les ${n} test(s)</button>
         <button type="button" class="qf-lien-bouton" data-rejouer-impactes="0" title="Le navigateur s'ouvre : tu vois les tests se dérouler">avec le navigateur visible</button>`;
    if (enCours && parAgent) return `<div class="qf-carte"><h3 style="margin-top:0">Non-régression</h3>
        <p style="margin-top:0">La demande a modifié un fichier partagé avec ${n} autre(s) test(s) : <b>l'agent les rejoue avant de terminer</b>
          (tu n'as rien à faire ; son compte rendu donnera le résultat).</p>${liste}<div style="margin-top:6px">${reglage}</div></div>`;
    return `<div class="qf-carte qf-alerte"><h3 style="margin-top:0">⚠ Non-régression : ${n} test(s) à rejouer</h3>
        <p class="qf-vide" style="margin-top:0">Ils partagent une suite, une page ou des locators modifiés par cette demande, et leur dernier run date d'avant${enCours ? " (l'agent ne les rejoue pas : réglage « moi »)" : ""}.</p>
        ${liste}<div class="qf-boutons" id="qf-impactes-zone" style="margin-top:6px">${boutons}</div><div style="margin-top:6px">${reglage}</div></div>`;
  }

  function blocTestsDemande(tests, enCours) {
    if (!tests.length) return "";
    const pastilles = h => (h || []).map(s => `<span class="qf-pastille ${s === "PASS" ? "qf-p-ok" : s === "FAIL" ? "qf-p-ko" : "qf-p-autre"}" title="${esc(s)}"></span>`).join("");
    // progression : script écrit = 1 point, vérifié en run réel (ou plus) = 2 points, sur 2 par test
    const points = t => ({"conçu": 0, "généré": 1, "exécuté": 2, "fiabilisé": 2, "à reprouver": 1})[t.niveau] ?? 0;
    const fait = tests.reduce((s, t) => s + points(t), 0), total = 2 * tests.length, pct = Math.round(100 * fait / Math.max(1, total));
    const encours = tests.find(t => t.en_cours);
    return `<div class="qf-carte"><h3 style="margin-top:0">${tests.length > 1 ? `Tests de la demande (${tests.length})` : "Test de la demande"}</h3>
      <div class="qf-progres" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}" aria-label="Avancement de l'automatisation">
        <div class="qf-progres-barre ${enCours ? "qf-progres-actif" : ""}" style="width:${pct}%"></div></div>
      <p class="qf-vide" style="margin:4px 0 8px">${tests.filter(t => points(t) === 2).length}/${tests.length} automatisé(s) et vérifié(s) ·
        ${tests.filter(t => points(t) === 1).length} script(s) écrit(s) à vérifier${encours ? ` · en cours : <b>${esc(encours.titre)}</b>` : ""}</p>
      ${tests.map((t, i) => { const [lib, cl] = NIVEAU_TEST[t.niveau] || [t.niveau, ""]; return `<div class="qf-fiab-ligne ${t.en_cours && enCours ? "qf-test-en-cours" : ""}" style="padding-left:0">
        <div class="qf-fiab-tete" style="margin-left:0"><a href="#design/${encodeURIComponent(t.cle)}" class="qf-fiab-titre">${esc(t.titre)}</a>
          <span class="qf-fiab-pastilles">${pastilles(t.historique)}</span>
          ${t.en_cours && enCours ? `<span class="qf-statut qf-en-auto"><span class="qf-toast-icone" aria-hidden="true"></span> en cours d'automatisation</span>` : `<span class="qf-statut ${cl}">${esc(lib)}</span>`}
          ${t.tests.length ? `<span class="qf-boutons" data-rejouer-zone="${i}"><button type="button" class="qf-bouton qf-petit ${enCours ? "qf-secondaire" : ""}" data-rejouer="${i}" title="Run réel de ce test, à la file d'exécution">Rejouer</button></span>` : ""}</div>
        <div class="qf-fiab-info"><small class="qf-vide">${t.en_cours && enCours && t.action_en_cours ? esc(t.action_en_cours) : t.niveau === "conçu" && enCours ? "en attente de l'agent" : esc(t.etape)}${t.dernier && t.dernier.statut ? ` · dernier run : ${esc(t.dernier.statut === "PASS" ? "réussi" : t.dernier.statut === "FAIL" ? "en échec" : t.dernier.statut)}${t.dernier.fin ? " le " + esc(date(t.dernier.fin)) : ""}` : ""}</small>
          ${t.suites.map(s => `<code class="qf-fiab-suite">${esc(s)}</code>`).join(" ")}</div></div>`; }).join("")}
      <p class="qf-erreur" id="qf-rejouer-erreur" hidden></p></div>`;
  }

  function formQuestion(q) {
    const jeux = (S.jeuxConnus || []).map(j => j.jeu || j).filter(Boolean);
    // lisible pour trancher : la question, ce que l'agent fera (Oui / Non), puis les détails techniques repliés
    return `<form class="qf-form qf-question" data-question="${esc(q.id)}" style="max-width:none">
      <p class="qf-question-tete"><span class="qf-statut qf-attente">${esc(QF_NATURES[q.nature] || q.nature)}</span> <b>${esc(q.question)}</b></p>
      ${q.proposition ? `<div class="qf-q-proposition"><small class="qf-vide">Si tu dis oui, l'agent :</small><div>${esc(q.proposition)}</div>
        <div class="qf-boutons"><button type="button" class="qf-bouton qf-petit" data-accepter-proposition>Oui, fais-le</button>
          <button type="button" class="qf-bouton qf-petit qf-secondaire" data-refuser-proposition>Non, je précise</button></div></div>` : ""}
      ${q.options.length ? `<div class="qf-modes" role="radiogroup">${q.options.map(o => `<label class="qf-mode-radio"><input type="radio" name="choix" value="${esc(o)}"> ${esc(o)}</label>`).join("")}</div>` : ""}
      ${q.contexte ? `<details class="qf-q-details"><summary>Détails techniques</summary><p class="qf-vide" style="white-space:pre-wrap;margin:4px 0 0">${esc(q.contexte)}</p></details>` : ""}
      ${q.nature === "validation" ? `<div class="qf-boutons"><button type="button" class="qf-bouton qf-petit qf-secondaire" data-valider="Oui, c'est correct.">Oui</button>
        <button type="button" class="qf-bouton qf-petit qf-secondaire" data-valider="Non : ">Non, je précise</button></div>` : ""}
      ${q.nature === "jdd" && jeux.length ? `<label>Un jeu du dépôt<select name="jeu"><option value="">—</option>${jeux.map(j => `<option>${esc(j)}</option>`).join("")}</select></label>` : ""}
      <label>${q.options.length ? "Précision (facultatif)" : q.nature === "jdd" ? "Ou les valeurs / la précision" : "Ta réponse"}<textarea name="reponse" rows="3"
        placeholder="${esc(q.nature === "jdd" ? "Ex. : numero_ligne=0600000000 (ligne sans facture ouverte, recette)" : "")}"></textarea></label>
      <small class="qf-vide">${esc(AIDE_NATURE[q.nature] || "")}</small>
      <p class="qf-erreur" data-erreur hidden></p>
      <div class="qf-boutons"><button class="qf-bouton">Envoyer la réponse</button>
        <button type="button" class="qf-bouton qf-secondaire" data-sans-reponse>Fais sans / arrête-toi là</button></div></form>`;
  }

  async function majAgent(did) {
    if (location.hash.split("/")[0] !== "#agent" || document.hidden) return;
    const z = $("#qf-agent-zone");
    if (!z) return;
    const saisie = document.activeElement && z.contains(document.activeElement) && document.activeElement.closest("form");
    const remplie = [...z.querySelectorAll("[data-question] textarea")].some(t => t.value.trim())
      || z.querySelector("[data-question] [name=choix]:checked");
    const motif = document.activeElement && document.activeElement.closest(".qf-a-confirmer");
    if (saisie || remplie || motif) return;  // jamais pendant une réponse en cours d'écriture
    const r = await api(`/api/qaflow/agent/${encodeURIComponent(did)}`).catch(() => null);
    if (!r || !$("#qf-agent-zone")) return;
    S.agentFini = agentFini(r);
    // ce que l'utilisateur a déplié (questions précédentes, demande envoyée, aperçus) reste déplié après l'actualisation
    const ouverts = new Set([...z.querySelectorAll("details[open] > summary")].map(s => s.textContent.trim().replace(/\s*\(\d+\)\s*$/, "")));
    const defile = window.scrollY;
    z.innerHTML = corpsAgent(r);
    z.querySelectorAll("details > summary").forEach(s => { if (ouverts.has(s.textContent.trim().replace(/\s*\(\d+\)\s*$/, ""))) s.parentElement.open = true; });
    window.scrollTo(0, defile);
    brancherAgent(did);
  }

  function brancherAgent(did) {
    const z = $("#qf-agent-zone");
    if (!z) return;
    const rm = z.querySelector("#qf-rejeu-mode");  // qui rejoue les tests impactés : réglage du projet, vaut pour les demandes suivantes
    if (rm) rm.onchange = async () => {
      try { await api("/api/qaflow/rejeu-impactes", {method: "POST", body: {mode: rm.value}}); majAgent(did); }
      catch (e) { alert(e.message); }
    };
    z.querySelectorAll("[data-rejouer-impactes]").forEach(b => b.onclick = async () => {  // non-régression des tests impactés
      const zone = $("#qf-impactes-zone"), ids = (S.agentImpactes || []).map(x => x.id);
      zone.querySelectorAll("button").forEach(x => { x.disabled = true; });
      try {
        const r = await api("/api/tests-automatises/verifier", {method: "POST", body: {tests: ids, headless: b.dataset.rejouerImpactes === "1"}});
        zone.innerHTML = `<span class="qf-statut qf-ok">${ids.length} test(s) en file ✓</span>${r && r.run_id ? ` <a class="qf-lien" href="#execution/${encodeURIComponent(r.run_id)}">suivre</a>` : ""}`;
      } catch (e) { zone.querySelectorAll("button").forEach(x => { x.disabled = false; }); alert(e.message); }
    });
    // Rejouer : d'abord le choix du navigateur (sans écran ou visible), puis le run réel, suivi dans Exécution
    z.querySelectorAll("[data-rejouer]").forEach(b => b.onclick = () => {
      const i = b.dataset.rejouer, zone = z.querySelector(`[data-rejouer-zone="${i}"]`);
      zone.innerHTML = `<small class="qf-vide">Navigateur :</small>
        <button type="button" class="qf-bouton qf-petit" data-lancer="${i}" data-headless="1" title="Plus rapide, rien ne s'affiche">Sans écran</button>
        <button type="button" class="qf-bouton qf-petit qf-secondaire" data-lancer="${i}" data-headless="0" title="Le navigateur s'ouvre : tu vois le test se dérouler">Avec écran</button>
        <button type="button" class="qf-lien-bouton" data-annuler-rejouer>Annuler</button>`;
      zone.querySelector("[data-annuler-rejouer]").onclick = () => majAgent(did);
      zone.querySelectorAll("[data-lancer]").forEach(l => l.onclick = async () => {
        const t = (S.agentTests || [])[Number(i)] || {};
        zone.querySelectorAll("button").forEach(x => { x.disabled = true; });
        try {
          const r = await api("/api/tests-automatises/verifier", {method: "POST", body: {tests: t.tests, headless: l.dataset.headless === "1"}});
          zone.innerHTML = `<span class="qf-statut qf-ok">Run en file ✓</span>${r && r.run_id ? ` <a class="qf-lien" href="#execution/${encodeURIComponent(r.run_id)}">suivre</a>` : ""}`;
        } catch (e) {
          zone.querySelectorAll("button").forEach(x => { x.disabled = false; });
          const er = $("#qf-rejouer-erreur"); er.textContent = e.message; er.hidden = false;
        }
      });
    });
    const bk = $("#qf-agent-keywords");
    if (bk) bk.onclick = async () => {
      bk.disabled = true;
      try { await api(`/api/automatisation/keywords-juges/${encodeURIComponent(did)}`, {method: "POST", body: {}}); majAgent(did); }
      catch (e) { bk.disabled = false; alert(e.message); }
    };
    document.querySelectorAll("[data-appliquer-bdd]").forEach(b => b.onclick = async () => {
      if (!confirm("Remplacer les étapes du scénario par la version proposée par l'agent ?")) return;
      b.disabled = true;
      try { await api(`/api/automatisation/bdd-propose/${encodeURIComponent(did)}`, {method: "POST", body: {cle: b.dataset.appliquerBdd}}); majAgent(did); }
      catch (e) { b.disabled = false; alert(e.message); }
    });
    const rp = $("#qf-agent-reprendre");
    if (rp) rp.onclick = async () => {
      rp.disabled = true;
      try { const r = await api(`/api/automatisation/reprendre/${encodeURIComponent(did)}`, {method: "POST"}); location.hash = `#agent/${encodeURIComponent(r.demande)}`; }
      catch (e) { rp.disabled = false; alert(e.message); }
    };
    const ar = $("#qf-agent-arreter");
    if (ar) ar.onclick = async () => {
      if (!confirm("Arrêter cette demande ? Si l'agent la traite, son processus est coupé.")) return;
      ar.disabled = true;
      try { await api(`/api/qaflow/activite/${encodeURIComponent(did)}/arreter`, {method: "POST", body: {source: "agent"}}); majAgent(did); }
      catch (e) { ar.disabled = false; alert(e.message); }
    };
    z.querySelectorAll("[data-retenir-rapide]").forEach(b => b.onclick = async () => {
      b.disabled = true;
      try {
        const d = await api(`/api/qaflow/questions/${encodeURIComponent(b.dataset.retenirRapide)}/retenir`, {method: "POST", body: {portee: b.dataset.portee}});
        b.closest(".qf-boutons").innerHTML = `<small class="qf-succes" title="${esc(d.texte)}">Retenue (${b.dataset.portee === "tous" ? "tous les projets" : "application"}) · modifiable dans Connaissance › Décisions retenues</small>`;
      } catch (e) { b.disabled = false; alert(e.message); }
    });
    z.querySelectorAll("[data-question]").forEach(f => {
      const qid = f.dataset.question, err = f.querySelector("[data-erreur]");
      const envoyer = async (corps, action = "repondre") => {
        err.hidden = true;
        f.querySelectorAll("button").forEach(b => { b.disabled = true; });
        try {
          await api(`/api/qaflow/questions/${encodeURIComponent(qid)}/${action}`, {method: "POST", body: corps});
          f.outerHTML = `<p class="qf-succes">${action === "annuler" ? "L'agent ne t'attend plus sur cette question." : "Réponse envoyée : l'agent reprend le travail."}</p>`;
          activite();
        } catch (e) { f.querySelectorAll("button").forEach(b => { b.disabled = false; }); err.textContent = e.message; err.hidden = false; }
      };
      f.onsubmit = e => {
        e.preventDefault();
        const choix = (f.querySelector("[name=choix]:checked") || {}).value || "";
        const jeu = (f.jeu || {}).value || "";
        const rep = [jeu ? `Jeu de données : ${jeu}` : "", f.reponse.value.trim()].filter(Boolean).join("\n");
        if (!choix && !rep) { err.textContent = "Écris une réponse ou choisis une option."; err.hidden = false; return; }
        envoyer({reponse: rep, choix});
      };
      const pr = f.querySelector("[data-accepter-proposition]");
      if (pr) pr.onclick = () => envoyer({reponse: "D'accord avec ta proposition."});
      const nonP = f.querySelector("[data-refuser-proposition]");
      if (nonP) nonP.onclick = () => { f.reponse.value = "Non : "; f.reponse.focus(); };
      f.querySelectorAll("[data-valider]").forEach(b => b.onclick = () => {
        if (b.dataset.valider.startsWith("Oui")) return envoyer({reponse: b.dataset.valider});
        f.reponse.value = b.dataset.valider; f.reponse.focus();
      });
      f.querySelector("[data-sans-reponse]").onclick = () => {
        const motif = prompt("Ce que l'agent doit faire sans cette réponse (facultatif) :", "Fais sans si c'est sûr, sinon arrête-toi et liste ce qui manque.");
        if (motif !== null) envoyer({motif}, "annuler");
      };
    });
  }

  /* ------------------------------------------------------------------ Exécuter : quoi lancer, avec quelles données */
  const ONGLETS_EXEC = [["selection", "Sélection de tests"], ["plan", "Test Plan Xray"], ["parcours", "Parcours"]];
  async function ecranExecuter(arg = "") {
    const [m, ...r] = (arg || "").split("/");
    const mode = ONGLETS_EXEC.some(([k]) => k === m) ? m : "selection", ref = r.join("/");
    const c = await api("/api/qaflow/executer/choix");
    S.choixExec = c;
    const tete = `<a class="qf-retour" href="#voies">← Retour</a><h1 class="qf-titre">Exécuter</h1>
      <p class="qf-sous">Choisis quoi lancer. Avant le run, QAFlow montre les jeux de données que ces tests vont utiliser : tu peux les changer pour ce run, ou les garder dans le code.</p>
      <nav class="qf-onglets-exec" aria-label="Quoi lancer">${ONGLETS_EXEC.map(([k, l]) => `<a class="qf-bouton qf-petit ${k === mode ? "" : "qf-secondaire"}" href="#executer/${k}" ${k === mode ? 'aria-current="page"' : ""}>${l}</a>`).join("")}</nav>`;
    let corps;
    if (mode === "selection") {
      const suites = {};
      c.tests.forEach(t => (suites[t.suite] = suites[t.suite] || []).push(t));
      corps = `<div class="qf-carte"><div class="qf-ligne-form"><input class="qf-champ" id="qf-exec-filtre" placeholder="Filtrer : nom, suite ou clé TAM-…" aria-label="Filtrer les tests">
          <span class="qf-vide" id="qf-exec-compte">0 test choisi</span></div>
        <div class="qf-liste-tests" id="qf-exec-liste" style="margin-top:8px">${Object.entries(suites).map(([s, l]) => `<div data-suite-bloc>
          <label class="qf-suite-tete"><input type="checkbox" data-suite="${esc(s)}"> ${esc(s)} <small class="qf-vide">${l.length} test(s)</small></label>
          ${l.map(t => `<label data-texte="${esc((t.nom + " " + s + " " + t.cles.join(" ")).toLowerCase())}"><input type="checkbox" name="test" value="${esc(t.id)}">
            <span>${esc(t.nom)}<br><small class="qf-vide">${t.cles.map(k => lienXray(k)).join(" ")}</small></span></label>`).join("")}</div>`).join("")
          || vide("Aucun test Robot dans le dépôt de l'application.")}</div></div>`;
    } else if (mode === "plan") {
      corps = `<div class="qf-carte qf-form" style="max-width:none"><label>Clé du Test Plan Xray<input class="qf-champ qf-mono" id="qf-exec-plan" value="${esc(ref)}" placeholder="TAM-1234"></label>
        <label class="qf-case"><input type="checkbox" id="qf-exec-xray"> Remonter les résultats dans ce Test Plan (une Test Execution Xray est créée au démarrage du run)</label>
        <p class="qf-vide">Les tests du plan sont lus dans Xray ; seuls ceux qui ont un test Robot dans le dépôt sont lancés, les autres sont listés.</p></div>`;
    } else {
      corps = c.parcours.length ? `<div class="qf-carte qf-form" style="max-width:none"><label>Parcours<select class="qf-champ" id="qf-exec-parcours">
          ${c.parcours.map(p => `<option value="${esc(p.id)}" ${p.id === ref ? "selected" : ""}>${esc(p.nom)} · ${p.automatises}/${p.total} test(s) automatisé(s)</option>`).join("")}</select></label></div>`
        : vide("Aucun parcours n'a encore de test automatisé : automatise d'abord ses scénarios (voie Automatiser).");
    }
    return `${tete}${corps}<p class="qf-erreur" id="qf-exec-erreur" role="alert" hidden></p>
      <div class="qf-boutons" style="margin-top:12px"><button class="qf-bouton" id="qf-exec-preparer" data-mode="${mode}">Préparer l'exécution</button>
        <a class="qf-bouton qf-secondaire" href="#execution">Centre d'exécution</a></div>
      <dialog class="qf-modale-exec" id="qf-exec-modale" aria-labelledby="qf-exec-titre"></dialog>`;
  }

  function brancherExecuter() {
    const bouton = $("#qf-exec-preparer");
    if (!bouton) return;
    const err = $("#qf-exec-erreur"), dire = t => { err.textContent = t; err.hidden = !t; };
    const liste = $("#qf-exec-liste");
    if (liste) {
      const compter = () => { const n = liste.querySelectorAll("[name=test]:checked").length; $("#qf-exec-compte").textContent = `${n} test${n > 1 ? "s" : ""} choisi${n > 1 ? "s" : ""}`; };
      liste.onchange = e => {
        if (e.target.dataset.suite != null) e.target.closest("[data-suite-bloc]").querySelectorAll("label:not([hidden]) [name=test]").forEach(x => { x.checked = e.target.checked; });
        compter();
      };
      $("#qf-exec-filtre").oninput = e => {
        const q = e.target.value.trim().toLowerCase();
        liste.querySelectorAll("[data-suite-bloc]").forEach(b => {
          let n = 0;
          b.querySelectorAll("[data-texte]").forEach(l => { l.hidden = !!q && !l.dataset.texte.includes(q); n += !l.hidden; });
          b.hidden = !n;
        });
      };
    }
    bouton.onclick = async () => {
      dire("");
      const mode = bouton.dataset.mode, corps = {mode};
      if (mode === "selection") corps.tests = [...document.querySelectorAll("#qf-exec-liste [name=test]:checked")].map(x => x.value);
      if (mode === "plan") corps.reference = $("#qf-exec-plan").value.trim();
      if (mode === "parcours") corps.reference = ($("#qf-exec-parcours") || {}).value || "";
      if (mode === "selection" && !corps.tests.length) return dire("Choisir au moins un test.");
      bouton.disabled = true; bouton.textContent = mode === "plan" ? "Lecture du plan dans Xray…" : "Préparation…";
      try { ouvrirConfirmationExec(await api("/api/qaflow/executer/preparer", {method: "POST", body: corps})); }
      catch (e) { dire(e.message); }
      bouton.disabled = false; bouton.textContent = "Préparer l'exécution";
    };
  }

  /* Confirmation avant le run : les tests, et les jeux de données qu'ils utilisent. Une valeur écrite en clair se change ;
     une valeur sensible ou lue dans l'environnement du poste ne s'affiche ni ne se change. */
  /* opts (campagne d'une release ou TNR) : lancer(corps) → promesse ; cartographie_defaut ; apres(r). */
  function ouvrirConfirmationExec(p, opts = {}) {
    let d = $("#qf-exec-modale");
    if (!d) { d = document.createElement("dialog"); d.className = "qf-modale-exec"; d.id = "qf-exec-modale"; d.setAttribute("aria-labelledby", "qf-exec-titre"); document.body.appendChild(d); }
    const camp = p.mode === "campagne" ? p.campagne : null;
    const plan = p.mode === "plan" ? p.reference.toUpperCase() : "", xray = plan && $("#qf-exec-xray") && $("#qf-exec-xray").checked;
    const libelle = camp ? p.libelle : p.mode === "selection" ? (p.tests.length === 1 ? p.tests[0].nom : `Sélection de ${p.tests.length} tests`)
      : p.mode === "plan" ? `Test Plan ${plan}` : `Parcours ${((S.choixExec || {}).parcours || []).find(x => x.id === p.reference)?.nom || p.reference}`;
    const carto = opts.cartographie_defaut != null ? opts.cartographie_defaut : (S.choixExec || {}).cartographie_defaut;
    const ligneTest = t => `<li>${esc(t.nom)} <small class="qf-vide">${esc(t.suite)}${t.cles.length ? " · " + t.cles.map(k => lienXray(k)).join(" ") : ""}</small></li>`;
    const cats = Object.entries(p.categories || {});
    const listeTests = cats.length
      ? cats.map(([k, c]) => `<p style="margin:6px 0 0"><b>${esc(c.libelle)}</b> <small class="qf-vide">${c.tests} test(s)</small></p>
          <ul style="margin:2px 0">${p.tests.filter(t => t.categorie === k).map(ligneTest).join("")}</ul>`).join("")
        + (p.tests.some(t => !t.categorie) ? `<p style="margin:6px 0 0"><b>Hors catégorie</b></p><ul style="margin:2px 0">${p.tests.filter(t => !t.categorie).map(ligneTest).join("")}</ul>` : "")
      : `<ul style="margin:6px 0">${p.tests.map(ligneTest).join("")}</ul>`;
    const cible = camp ? (camp.execution_xray ? `résultats écrits dans ${lienXray(camp.execution_xray)}`
      : camp.plan_xray ? `nouvelle Test Execution dans ${lienXray(camp.plan_xray)}` : camp.xray_ticket ? `résultats dans ${lienXray(camp.xray_ticket)}` : "pas de remontée Xray") : "";
    const rel = p.release;
    const entete = camp ? `<div class="qf-camp-entete">
        ${rel ? `<p style="margin:0">${esc(rel.nom)} · build <b>${esc(rel.build)}</b> · périmètre validé${rel.valide_le ? ` le ${esc(String(rel.valide_le).slice(0, 16).replace("T", " "))}` : ""}${rel.valide_par ? ` par ${esc(rel.valide_par)}` : ""}</p>` : ""}
        <p style="margin:0"><b>${p.tests.length}</b> test(s) automatisé(s) · plateforme(s) <b>${esc(camp.plateformes.join(", "))}</b>${camp.environnement ? ` · environnement <b>${esc(camp.environnement)}</b>` : ""} · ${cible}</p>
        ${camp.exclus.length ? `<p class="qf-vide" style="margin:0">Exclus temporairement : ${camp.exclus.map(k => lienXray(k)).join(" ")}</p>` : ""}</div>` : "";
    const manuels = (p.manuels || []).length ? `<details><summary>${p.manuels.length} test(s) manuel(s) à exécuter dans Xray (non lancés ici)</summary>
        <ul style="margin:6px 0">${p.manuels.map(m => `<li>${lienXray(m.cle)} ${esc(m.resume)}${m.categorie && (p.categories || {})[m.categorie] ? ` <small class="qf-vide">${esc(p.categories[m.categorie].libelle)}</small>` : ""}</li>`).join("")}</ul></details>` : "";
    const valeur = (j, c) => c.modifiable
      ? `<input class="qf-champ" data-jeu="${esc(j.jeu)}" data-champ="${esc(c.champ)}" data-orig="${esc(c.valeur)}" value="${esc(c.valeur)}" aria-label="${esc(j.jeu + "." + c.champ)}">`
      : c.secret ? `<span class="qf-vide">•••• sensible : lu dans l'environnement du poste${c.reference ? ` (<span class="qf-mono">${esc(c.reference)}</span>)` : ""}</span>`
      : `<span class="qf-vide">lu depuis <span class="qf-mono">${esc(c.reference)}</span></span>`;
    d.innerHTML = `<form method="dialog" id="qf-exec-form">
      <h2 id="qf-exec-titre" style="margin:0">Confirmer l'exécution</h2>
      <p class="qf-vide" style="margin:0">${esc(libelle)}${camp ? "" : ` · <b>${p.tests.length}</b> test(s) Robot`}${xray ? ` · résultats remontés dans ${lienXray(plan)}` : ""}</p>
      ${entete}
      ${p.absents.length ? `<p class="qf-erreur" style="margin:0">${p.absents.length} test(s) sans automatisation Robot, non lancé(s) : ${p.absents.slice(0, 12).map(k => lienXray(k)).join(" ")}${p.absents.length > 12 ? " …" : ""}</p>` : ""}
      <details ${camp ? "open" : ""}><summary>${camp ? `Les ${p.tests.length} tests qui vont s'exécuter` : "Voir les tests"}</summary>${listeTests}</details>
      ${(p.hors_cible || []).length ? `<p class="qf-erreur" style="margin:0">${p.hors_cible.length} test(s) portent une clé de la campagne mais sont rangés hors de sa cible <span class="qf-mono">${esc(p.cible || "")}</span> : ils ne partiront pas (${esc(p.hors_cible.slice(0, 5).map(x => x.nom).join(", "))}).</p>` : ""}
      ${(p.non_lances || []).length ? `<p class="qf-erreur" style="margin:0">${p.non_lances.length} test(s) de la campagne sont désignés par leur nom, pas par un tag : Robot ne les sélectionnera pas.</p>` : ""}
      ${(p.hors_campagne || []).length ? `<p class="qf-erreur" style="margin:0">${p.hors_campagne.length} test(s) du périmètre, automatisé(s) après la création de cette campagne, ne partiront pas : ${p.hors_campagne.slice(0, 10).map(x => lienXray(x.cle)).join(" ")}. Rouvrir puis revalider le périmètre pour les inclure.</p>` : ""}
      ${(p.hors_perimetre || []).length ? `<p class="qf-erreur" style="margin:0">${p.hors_perimetre.length} test(s) de cette campagne ne sont plus dans le périmètre validé : ${p.hors_perimetre.slice(0, 10).map(k => lienXray(k)).join(" ")}.</p>` : ""}
      ${manuels}
      <h3 style="margin:6px 0 0">Jeux de données utilisés</h3>
      ${p.jeux.length ? p.jeux.map(j => `<div class="qf-jeu"><div class="qf-tache-tete"><b class="qf-mono">${esc(j.jeu)}</b>
          <small class="qf-vide">${esc(j.fichier)} · utilisé par ${j.tests.length} test(s)</small></div>
          <table class="qf-table"><tbody>${j.champs.map(c => `<tr><td class="qf-mono">${esc(c.champ)}</td><td>${valeur(j, c)}</td></tr>`).join("")}</tbody></table></div>`).join("")
        : vide("Ces tests n'utilisent aucun jeu de données du dépôt (&{NOM} des fichiers de variables).")}
      ${p.jeux.length ? `<fieldset class="qf-modes" style="border:0;padding:0;margin:0"><legend class="qf-vide">Si tu changes des valeurs</legend>
        <label class="qf-mode-radio"><input type="radio" name="garder" value="" checked> Pour ce run seulement (le code ne change pas)</label>
        <label class="qf-mode-radio"><input type="radio" name="garder" value="1"> Les garder dans le code (met à jour le fichier du jeu)</label></fieldset>
        <p class="qf-vide" id="qf-exec-changes" style="margin:0">Aucune valeur changée.</p>` : ""}
      <label class="qf-case"><input type="checkbox" name="cartographie" ${carto ? "checked" : ""}>
        Mettre à jour le graphe pendant ce run (écrans, transitions, traces)</label>
      <p class="qf-erreur" id="qf-exec-erreur-modale" role="alert" hidden></p>
      <div class="qf-boutons"><button class="qf-bouton" value="lancer" id="qf-exec-lancer">Lancer ${p.tests.length} test(s)</button>
        <button class="qf-bouton qf-secondaire" value="annuler" formnovalidate>Annuler</button></div></form>`;
    const f = d.querySelector("form");
    const changes = () => [...f.querySelectorAll("[data-jeu]")].filter(x => x.value.trim() !== x.dataset.orig);
    f.oninput = () => {
      f.querySelectorAll("[data-jeu]").forEach(x => x.classList.toggle("qf-change", x.value.trim() !== x.dataset.orig));
      const n = changes().length, z = $("#qf-exec-changes");
      if (z) z.textContent = n ? `${n} valeur(s) changée(s).` : "Aucune valeur changée.";
    };
    f.onsubmit = async e => {
      if (e.submitter && e.submitter.value === "annuler") return;  // ferme la fenêtre
      e.preventDefault();
      const garder = !!(f.querySelector("[name=garder]:checked") || {}).value, ch = changes();
      const surcharges = {};
      ch.forEach(x => { (surcharges[x.dataset.jeu] = surcharges[x.dataset.jeu] || {})[x.dataset.champ] = x.value.trim(); });
      if (garder && ch.length && !confirm(`Écrire ${ch.length} valeur(s) dans le code du dépôt ?\n${ch.map(x => `${x.dataset.jeu}.${x.dataset.champ} = ${x.value.trim()}`).join("\n")}\n\nLe fichier du jeu est modifié (à commiter ensuite).`)) return;
      const b = $("#qf-exec-lancer"), er = $("#qf-exec-erreur-modale");
      b.disabled = true; er.hidden = true;
      try {
        if (opts.lancer) {
          const r = await opts.lancer({surcharges, garder, cartographie: f.cartographie.checked});
          if (r === null) { b.disabled = false; return; }  // abandon (justification refusée)
          d.close();
          return opts.apres ? opts.apres(r) : (location.hash = "#execution");
        }
        await api("/api/qaflow/executer/lancer", {method: "POST", body: {tests: p.tests.map(t => t.id), surcharges, garder, libelle,
          cartographie: f.cartographie.checked, ...(xray ? {xray_plan: plan} : {})}});
        d.close();
        location.hash = "#execution";
      } catch (e2) { b.disabled = false; er.textContent = e2.message; er.hidden = false; }
    };
    d.showModal();
  }

  /* Lancer une exécution depuis le centre d'exécution : choisir des suites du dépôt, run réel en file. */
  async function formLancer() {  // un seul chemin pour lancer : la voie Exécuter (sélection, Test Plan, parcours + données)
    return `<div class="qf-carte" style="margin-top:14px"><h3>Lancer une exécution</h3>
      <p class="qf-vide">Des tests choisis, un Test Plan Xray ou un parcours ; les jeux de données sont confirmés (et modifiables) avant le run.</p>
      <div class="qf-boutons"><a class="qf-bouton" href="#executer">Exécuter…</a><a class="qf-bouton qf-secondaire" href="#resultats">Analyser les échecs</a></div></div>`;
  }

  function brancherLancer() {
    const f = $("#qf-lancer");
    if (!f) return;
    f.onsubmit = async e => {
      e.preventDefault();
      const err = $("#qf-lancer-erreur"), ok = $("#qf-lancer-ok");
      err.hidden = ok.hidden = true;
      const tests = [...f.suites.selectedOptions].flatMap(o => JSON.parse(o.dataset.tests));
      if (!tests.length) { err.textContent = "Choisir au moins une suite."; err.hidden = false; return; }
      try {
        const r = await api("/api/tests-automatises/verifier", {method: "POST", body: {tests}});
        ok.textContent = `Exécution en file${r.run_id ? " : " + r.run_id : ""} (${tests.length} test(s)).`; ok.hidden = false;
      } catch (e2) { err.textContent = e2.message; err.hidden = false; }
    };
  }

  function brancherResultats() {
    document.querySelectorAll("[data-relancer-cle]").forEach(b => b.onclick = async () => {
      const err = $("#qf-res-erreur"); err.hidden = true;
      b.disabled = true; b.textContent = "Relance demandée…";
      try {
        const v = Q5.auto && !Q5.auto.erreur ? Q5.auto : await api("/api/tests-automatises");
        const nom = b.closest("tr").querySelector("b").textContent;
        const ids = v.suites.flatMap(s => s.tests).filter(t => t.nom === nom).map(t => t.id);
        if (!ids.length) throw new Error("Test introuvable dans le dépôt de l'application.");
        await api("/api/tests-automatises/verifier", {method: "POST", body: {tests: ids}});
        b.textContent = "En file ✓";
      } catch (e) { b.disabled = false; b.textContent = "Relancer"; err.textContent = e.message; err.hidden = false; }
    });
  }

  /* Clé Xray (TAM-…) : lien vers le ticket dans Jira / Xray quand l'URL du projet est connue. */
  const baseJira = () => ((S.accueil || {}).jira_url || "").replace(/\/$/, "");
  const lienXray = cle => {
    const base = baseJira(), ok = /^[A-Z][A-Z0-9_]+-\d+$/.test(cle || "");
    return ok && base
      ? `<a class="qf-cle-xray" href="${esc(base)}/browse/${encodeURIComponent(cle)}" target="_blank" rel="noopener" title="Ouvrir ${esc(cle)} dans Xray">${esc(cle)} ↗</a>`
      : `<span class="qf-mono" ${ok ? `data-cle-xray="${esc(cle)}"` : ""}>${esc(cle || "")}</span>`;  // relié dès que l'URL Jira est connue
  };
  /* Un écran ouvert directement s'affiche avant l'accueil (qui porte l'URL Jira) : ses clés deviennent des liens à son arrivée. */
  function relierClesXray(racine = document) {
    const base = baseJira();
    if (!base) return;
    racine.querySelectorAll("[data-cle-xray]").forEach(s => { s.outerHTML = lienXray(s.dataset.cleXray); });
  }
  const RESULTAT_TEST = {PASS: ["Réussi", "qf-ok"], FAIL: ["En échec", "qf-ko"], SKIP: ["Ignoré", ""]};

  // d'où vient le scénario : généré par le MBT, issu d'une session Discovery, repris de Xray, ou écrit à la main
  const ORIGINE_SC = {mbt: ["MBT", "Généré par le Model-Based Testing (chemin du modèle comportemental)"],
    discovery: ["Discovery", "Issu d'une session Discovery (déroulé du parcours)"], xray: ["Xray", "Repris d'un test Xray"], manuel: ["Manuel", "Écrit dans l'atelier"]};
  const tagOrigine = o => ORIGINE_SC[o] ? `<span class="qf-tag-origine qf-tag-${esc(o)}" title="${esc(ORIGINE_SC[o][1])}">${esc(ORIGINE_SC[o][0])}</span>` : "";

  /* Scénarios et tests d'un parcours, en tableau : une ligne par test, les étapes en colonnes (Scénario, Automatisé,
     Dernier run, Validé QA), UNE action — la prochaine utile — et le reste dans « ⋯ ». Le BDD se déplie sous sa ligne. */
  function tableScenarios(p) {
    const l = p.scenarios, pid = p.id;
    const marque = (ok, oui, non, cl = "qf-ok") => ok ? `<span class="qf-statut ${cl}">${oui}</span>` : `<span class="qf-ts-non">${non}</span>`;
    const action = s => {  // la prochaine étape utile, et elle seule
      const ids = esc(JSON.stringify(s.tests.map(t => t.id)));
      if (s.statut === "À valider") return `<button type="button" class="qf-bouton qf-petit" data-bdd-valider="${esc(s.cle)}">Valider le scénario</button>`;
      if (!s.automatise) return `<button type="button" class="qf-bouton qf-petit" data-automatiser="${esc(s.cle_xray || s.cle)}">Automatiser</button>`;
      if (s.dernier === "FAIL") return `<button type="button" class="qf-bouton qf-petit qf-danger" data-maintenir-test="${esc(s.cle)}">Maintenir</button>`;
      if (!s.dernier) return `<button type="button" class="qf-bouton qf-petit" data-rejouer="${ids}">Exécuter</button>`;
      return `<button type="button" class="qf-bouton qf-petit qf-secondaire" data-rejouer="${ids}">Rejouer</button>`;
    };
    const run = s => {
      if (!s.automatise) return '<span class="qf-ts-non">—</span>';
      const t = s.tests.slice().sort((a, b) => String(b.fin || "").localeCompare(String(a.fin || "")))[0] || {};
      if (!s.dernier) return '<span class="qf-ts-non">jamais</span>';
      const [lib, cl] = RESULTAT_TEST[s.dernier] || [s.dernier, ""];
      return `<span class="qf-statut ${cl}" title="${esc(t.statut === "FAIL" && t.message ? t.message.slice(0, 300) : "")}">${esc(lib)}</span>${t.fin ? `<br><small class="qf-vide">${esc(date(t.fin))}</small>` : ""}`;
    };
    const n = {auto: l.filter(x => x.automatise).length, ko: l.filter(x => x.dernier === "FAIL").length, qa: l.filter(x => (x.notions || {}).valide_qa).length};
    return `<div class="qf-carte" id="qf-scenarios" data-pid="${esc(pid)}">
      <div class="qf-tache-tete"><p class="qf-sous" style="margin:0">${l.length} test(s) · ${n.auto} automatisé(s) · ${n.qa} validé(s) QA${n.ko ? ` · <span class="qf-ko-texte">${n.ko} en échec</span>` : ""}</p>
        <a class="qf-bouton qf-petit qf-secondaire" href="#design/parcours/${encodeURIComponent(pid)}">Test Design du parcours</a></div>
      <div class="qf-ts-defile"><table class="qf-ts">
        <thead><tr><th><input type="search" class="qf-champ qf-ts-recherche" data-ts-filtre="q" placeholder="Test… (rechercher)" aria-label="Rechercher un test" value="${esc(TS_FILTRE.q)}"></th>
          ${[["scenario", "Scénario", [["Validé", "Validé"], ["À valider", "À valider"]]], ["auto", "Automatisé", [["oui", "Oui"], ["non", "Non"]]],
             ["run", "Dernier run", [["PASS", "Réussi"], ["FAIL", "En échec"], ["jamais", "Jamais"], ["aucun", "—"]]], ["qa", "Validé QA", [["oui", "Oui"], ["non", "Non"]]]]
            .map(([k, lib, opts]) => `<th><select class="qf-ts-filtre" data-ts-filtre="${k}" aria-label="Filtrer : ${lib}"><option value="">${lib}</option>
              ${opts.map(([v, o]) => `<option value="${esc(v)}" ${TS_FILTRE[k] === v ? "selected" : ""}>${o}</option>`).join("")}</select></th>`).join("")}
          <th>Action</th><th></th></tr></thead>
        ${l.map(s => `<tbody data-scenario="${esc(s.cle)}" data-q="${esc(((s.titre || "") + " " + s.cle).toLowerCase())}" data-scenario-statut="${esc(s.statut)}"
            data-auto="${s.automatise ? "oui" : "non"}" data-run="${!s.automatise ? "aucun" : s.dernier || "jamais"}" data-qa="${(s.notions || {}).valide_qa ? "oui" : "non"}">
          <tr class="${s.dernier === "FAIL" ? "qf-ts-ko" : ""}">
          <td class="qf-ts-test">${tagOrigine(s.origine)} <a href="#design/parcours/${encodeURIComponent(pid)}/${encodeURIComponent(s.cle)}">${esc(s.titre || s.cle)}</a></td>
          <td>${marque(s.statut === "Validé", "Validé", "À valider", "qf-ok")}</td>
          <td>${marque(s.automatise, "Oui", "Non")}</td>
          <td>${run(s)}</td>
          <td>${marque((s.notions || {}).valide_qa, "Oui", "Non")}</td>
          <td>${action(s)}</td>
          <td><details class="qf-ts-plus"><summary title="Autres actions">⋯</summary><div class="qf-ts-menu">
            <a class="qf-lien-bouton" href="#design/parcours/${encodeURIComponent(pid)}/${encodeURIComponent(s.cle)}">Ouvrir dans Test Design</a>
            <button type="button" class="qf-lien-bouton" data-voir-bdd="${esc(s.cle)}" aria-expanded="false">Voir le BDD et le JDD</button>
            ${s.automatise ? `<button type="button" class="qf-lien-bouton" data-rejouer="${esc(JSON.stringify(s.tests.map(t => t.id)))}">Rejouer</button>` : ""}
            ${s.tests.length ? `<small class="qf-vide qf-mono">${esc([...new Set(s.tests.map(t => t.suite))].join(", "))}</small>` : ""}
            <button type="button" class="qf-lien-bouton qf-danger" data-supprimer-test="${esc(s.cle)}" data-xray="${esc(s.cle_xray || "")}">Supprimer</button></div></details></td></tr>
          <tr class="qf-ts-detail"><td colspan="7"><div class="qf-detail-bdd" hidden></div><p class="qf-erreur" role="alert" hidden></p></td></tr></tbody>`).join("")}
      </table><p class="qf-vide" id="qf-ts-aucun" hidden>Aucun test ne correspond au filtre.</p></div>
      <p class="qf-note">Scénario validé → automatisé → run réel réussi → validé par la QA : quatre preuves distinctes, une action à la fois.</p></div>`;
  }
  const TS_FILTRE = {q: "", scenario: "", auto: "", run: "", qa: ""};  // gardé d'un affichage à l'autre
  function filtrerScenarios() {
    const t = document.querySelector(".qf-ts");
    if (!t) return;
    const q = TS_FILTRE.q.trim().toLowerCase();
    let n = 0;
    t.querySelectorAll("tbody[data-scenario]").forEach(b => {
      const ok = (!q || b.dataset.q.includes(q)) && (!TS_FILTRE.scenario || b.dataset.scenarioStatut === TS_FILTRE.scenario)
        && (!TS_FILTRE.auto || b.dataset.auto === TS_FILTRE.auto) && (!TS_FILTRE.run || b.dataset.run === TS_FILTRE.run)
        && (!TS_FILTRE.qa || b.dataset.qa === TS_FILTRE.qa);
      b.hidden = !ok; n += ok;
    });
    const v = $("#qf-ts-aucun"); if (v) v.hidden = n > 0;
    t.querySelectorAll("[data-ts-filtre]").forEach(c => c.classList.toggle("qf-ts-actif", !!TS_FILTRE[c.dataset.tsFiltre]));
  }
  document.addEventListener("input", e => {
    const c = e.target.closest("[data-ts-filtre]");
    if (!c) return;
    TS_FILTRE[c.dataset.tsFiltre] = c.value;
    filtrerScenarios();
  });

  // onglet MBT : une seule ligne de rapprochement règles ↔ observation ↔ tests, le détail est dans Connaissance
  new MutationObserver(() => document.querySelectorAll("[data-rapprochement]:not([data-fait])").forEach(async el => {
    el.dataset.fait = "1";
    const r = await api(`/api/qaflow/parcours/${encodeURIComponent(el.dataset.rapprochement)}/rapprochement`).catch(() => null);
    if (!r || !r.regles) return;
    el.innerHTML = `Rapprochement des ${r.regles} règle(s) du parcours : ${r.ecarts ? `<b class="qf-ko-texte">${r.ecarts} écart(s)</b> · ` : ""}`
      + [r.a_verifier ? `${r.a_verifier} vérification(s) à faire` : "", r.a_decouper ? `${r.a_decouper} règle(s) à découper (lance l'analyse MBT)` : "",
         r.prouve ? `${r.prouve} prouvée(s)` : ""].filter(Boolean).join(" · ")
      + ` → <a class="qf-lien" href="#connaissance">voir dans Connaissance</a>`
      + (r.a_verifier || r.a_decouper ? ` · <button type="button" class="qf-lien-bouton" data-explorer="${esc(el.dataset.rapprochement)}"
          title="Session de Discovery sur ce parcours, pour observer ce qui reste à vérifier (aucun nouveau parcours)">Explorer ce qui reste à vérifier</button>` : "");
  })).observe(document.body, {childList: true, subtree: true});

  document.addEventListener("click", async e => {  // Explorer ce qui reste à vérifier : session IA sur ce parcours
    const b = e.target.closest("[data-explorer]");
    if (!b) return;
    b.disabled = true; b.textContent = "Envoi à l'agent…";
    try { const r = await api(`/api/qaflow/parcours/${encodeURIComponent(b.dataset.explorer)}/explorer`, {method: "POST", body: {}}); location.hash = `#agent/${encodeURIComponent(r.demande)}`; }
    catch (err) { b.disabled = false; b.textContent = "Explorer ce qui reste à vérifier"; alert(err.message); }
  });

  document.addEventListener("click", e => {  // menu « ⋯ » d'une ligne : refermé après un choix ou un clic ailleurs
    const dans = e.target.closest(".qf-ts-plus");
    document.querySelectorAll(".qf-ts-plus[open]").forEach(d => { if (d !== dans || e.target.closest(".qf-ts-menu")) d.open = false; });
  });

  function carteScenario(s, pid = "") {
    const cle = s.cle_xray || s.cle, ids = s.tests.map(t => t.id);
    const etat = !s.automatise ? `<span class="qf-statut">Pas encore automatisé</span>`
      : s.dernier ? `<span class="qf-statut ${RESULTAT_TEST[s.dernier][1]}">${RESULTAT_TEST[s.dernier][0]}</span>` : `<span class="qf-statut qf-attente">Automatisé · jamais exécuté</span>`;
    return `<div class="qf-scenario" data-scenario="${esc(s.cle)}">
      <div class="qf-tache-tete"><b>${tagOrigine(s.origine)} ${esc(s.titre || s.cle)}</b><span class="qf-boutons">${etat}${metier(s.statut)}</span></div>
      <p class="qf-vide">${lienXray(cle)}${cle !== s.cle ? ` · BDD ${esc(s.cle)}` : ""} · ${s.scenarios} scénario(s)${s.technologies.length ? " · " + esc(s.technologies.join(", ")) : ""}</p>
      ${notions(s.notions)}
      ${s.tests.length ? `<div class="qf-tests-auto">${s.tests.map(t => `<div class="qf-ligne"><span>${esc(t.nom)}<br><small class="qf-vide qf-mono">${esc(t.suite)}</small>
          ${t.statut === "FAIL" && t.message ? `<br><small class="qf-ko-texte">${esc(t.message.slice(0, 220))}</small>` : ""}</span>
          <span class="qf-boutons">${t.fin ? `<small class="qf-vide">${esc(date(t.fin))}</small>` : ""}${t.statut ? `<span class="qf-statut ${(RESULTAT_TEST[t.statut] || ["", ""])[1]}">${esc((RESULTAT_TEST[t.statut] || [t.statut])[0])}</span>` : '<span class="qf-statut">Jamais exécuté</span>'}</span></div>`).join("")}</div>` : ""}
      <div class="qf-boutons qf-actions-scenario">
        <a class="qf-bouton qf-secondaire qf-petit" href="#design/${pid ? `parcours/${encodeURIComponent(pid)}/` : ""}${encodeURIComponent(s.cle)}" title="Relire et modifier les étapes, valider, automatiser">Test Design</a>
        <button type="button" class="qf-bouton qf-secondaire qf-petit" data-voir-bdd="${esc(s.cle)}" aria-expanded="false">Voir le BDD et le JDD</button>
        ${s.statut === "À valider" ? `<button type="button" class="qf-bouton qf-petit" data-bdd-valider="${esc(s.cle)}">Valider le BDD</button>` : ""}
        <button type="button" class="qf-bouton qf-secondaire qf-petit qf-danger" data-supprimer-test="${esc(s.cle)}" data-xray="${esc(s.cle_xray || "")}" title="Ce test proposé part à la corbeille du projet">Supprimer</button>
        ${s.dernier === "FAIL" ? `<button type="button" class="qf-bouton qf-petit" data-rejouer="${esc(JSON.stringify(ids))}">Rejouer</button>
          <button type="button" class="qf-bouton qf-secondaire qf-petit" data-maintenir-test="${esc(s.cle)}">Maintenir</button>`
          : s.automatise ? `<button type="button" class="qf-bouton qf-secondaire qf-petit" data-rejouer="${esc(JSON.stringify(ids))}">${s.dernier ? "Rejouer" : "Exécuter"}</button>` : ""}
        ${!s.automatise ? `<button type="button" class="qf-bouton qf-petit" data-automatiser="${esc(s.cle_xray || s.cle)}">Automatiser</button>` : ""}</div>
      <div class="qf-detail-bdd" hidden></div>
      <p class="qf-erreur" role="alert" hidden></p></div>`;
  }

  /* Renommer un écran : un nom métier à la place de son titre ou de son identifiant. Le nom est normalisé (minuscules,
     tirets bas) ; s'il est déjà porté par un autre écran, les deux sont fusionnés — la carte le veut ainsi. */
  async function renommerEcran(id, actuel) {
    const nom = prompt(`Nom métier de l'écran « ${actuel} » (ex. fiche_produit, panier) :\n\nSi ce nom existe déjà, les deux écrans seront fusionnés.`, /^e_[0-9a-f]{8}$/.test(actuel) ? "" : actuel);
    if (!nom || !nom.trim() || nom.trim() === actuel) return false;
    // la page du code suit le nom : fichiers, variable des locators, imports (dry-run avant / après, retour arrière si échec)
    const code = confirm(`Renommer aussi la page de cet écran dans le code des tests ?\n\nOK : fichiers de la page et des locators, variable \${LOC_…} et imports renommés, vérifiés par un dry-run (tout est remis comme avant s'il échoue). Les keywords, les scénarios et Xray ne changent pas.\nAnnuler : seul l'écran est renommé (le code garde l'ancien nom et sera réutilisé tel quel).`);
    try {
      const r = await api("/api/carte/renommer", {method: "POST", body: {id, nom: nom.trim(), code}});
      if (code && r.code) alert(r.code.fait
        ? `Écran renommé, et sa page dans le code : ${r.code.fichiers.join(", ")} (${r.code.modifies.length} fichier(s) mis à jour${r.code.verifie ? ", dry-run vérifié" : ""}).`
        : `Écran renommé. Code inchangé : ${r.code.motif}`);
      return true;
    } catch (e) { alert("Renommage refusé : " + e.message); return false; }
  }

  /* Parcours › Historique › Remettre au propre : l'aperçu de ce qui part, une confirmation, puis la corbeille. */
  function brancherNettoyage() {
    const z = $("#qf-nettoyage");
    if (!z) return;
    const pid = z.dataset.pid, nom = z.dataset.nom, err = m => { const e = $("#qf-net-erreur"); e.textContent = m; e.hidden = !m; };
    // la carte appartient à l'application : les écrans d'un parcours remis à zéro sans eux y restent, avec leurs transitions
    api(`/api/qaflow/parcours/${encodeURIComponent(pid)}/nettoyer`, {method: "POST", body: {action: "apercu"}}).then(a => {
      const l = a.sans_parcours || [], zc = $("#qf-net-carte");
      if (!zc || !l.length) return;
      zc.innerHTML = `<p class="qf-vide">La carte garde ${l.length} écran(s) que plus aucun parcours n'utilise (${esc(l.map(x => x.libelle).join(", "))}) et les transitions entre eux : ils restent visibles dans le Knowledge Graph.</p>
        <button type="button" class="qf-bouton qf-secondaire qf-danger" id="qf-net-carte-b">Nettoyer la carte (${l.length} écran(s) sans parcours)</button>`;
      $("#qf-net-carte-b").onclick = async () => {
        if (!confirm(`Retirer de la carte ${l.length} écran(s) sans parcours et leurs transitions ?\n\n• ${l.map(x => x.libelle).join("\n• ")}\n\nIls partent à la corbeille du projet.`)) return;
        try { await api(`/api/qaflow/parcours/${encodeURIComponent(pid)}/nettoyer`, {method: "POST", body: {action: "carte"}}); afficher(); }
        catch (e) { err(e.message); }
      };
    }).catch(() => {});
    z.querySelectorAll("[data-nettoyer]").forEach(b => b.onclick = async () => {
      err("");
      const action = b.dataset.nettoyer, ecrans = $("#qf-net-ecrans").checked;
      try {
        const a = await api(`/api/qaflow/parcours/${encodeURIComponent(pid)}/nettoyer`, {method: "POST", body: {action: "apercu"}});
        if (a.session_en_cours) return err("Une session de ce parcours est en cours : la terminer d'abord.");
        const lies = a.tests_publies || [];
        const quoi = [`${a.ecrans} écran(s) détaché(s) du parcours`, `${a.sessions} session(s)`, `${a.tests.length} test(s) proposé(s)`, a.modele_mbt ? "son modèle MBT" : null,
          ecrans && a.ecrans_propres.length ? `${a.ecrans_propres.length} écran(s) supprimé(s) de la carte (${a.ecrans_propres.map(e => e.libelle).join(", ")})` : null].filter(Boolean).join("\n• ");
        if (!confirm(`${action === "zero" ? "Remettre à zéro" : "Supprimer"} « ${nom} » ?\n\n• ${quoi}\n\n${action === "zero" ? "Le cadrage (nom, objectif, résultat attendu) est gardé." : "Le parcours lui-même est supprimé."} Tout part à la corbeille du projet.`)) return;
        let publies = false;
        if (lies.length) publies = confirm(`${lies.length} test(s) lié(s) à Xray : ${lies.join(", ")}.\n\nOK : les supprimer aussi ici (le test Xray n'est pas touché).\nAnnuler : ${action === "zero" ? "les garder." : "ne pas supprimer le parcours."}`);
        if (lies.length && !publies && action === "supprimer") return;
        await api(`/api/qaflow/parcours/${encodeURIComponent(pid)}/nettoyer`, {method: "POST", body: {action, ecrans, tests_publies: publies}});
        if (action === "supprimer") location.hash = "#parcours"; else afficher();
      } catch (e) { err(e.message); }
    });
  }

  function brancherScenarios() {
    brancherNettoyage();
    brancherActionsAutorisees();
    brancherFicheParcours();
    document.querySelectorAll("[data-renommer-ecran]").forEach(b => b.onclick = async () => { if (await renommerEcran(b.dataset.renommerEcran, b.dataset.nom)) afficher(); });
    const zoneEcrans = $("#qf-ecrans");
    document.querySelectorAll("[data-arrivee-ecran]").forEach(b => b.onclick = async () => {
      const deja = b.textContent.trim().startsWith("✓");
      if (!confirm(deja ? `« ${b.dataset.nom} » n'est plus l'écran d'arrivée imposé ?` : `Faire de « ${b.dataset.nom} » l'écran d'arrivée ? Les tests proposés s'arrêteront là.`)) return;
      try { await api(`/api/qaflow/parcours/${encodeURIComponent(zoneEcrans.dataset.pid)}/ecrans/arrivee`, {method: "POST", body: {ecran: deja ? "" : b.dataset.arriveeEcran}}); afficher(); }
      catch (e) { alert(e.message); }
    });
    const bloc = $("#qf-scenarios");
    if (!bloc) return;
    filtrerScenarios();  // le filtre choisi reste appliqué après un rafraîchissement
    bloc.querySelectorAll("[data-supprimer-test]").forEach(b => b.onclick = async () => {
      const cle = b.dataset.supprimerTest, xray = b.dataset.xray;
      if (!confirm(`Supprimer le test « ${cle} » ?${xray ? `\n\nIl est lié au test Xray ${xray} : celui-ci n'est pas touché, seul le scénario de l'atelier part.` : ""}\n\nIl est rangé dans la corbeille du projet.`)) return;
      try { await api(`/api/qaflow/scenario/${encodeURIComponent(cle)}/supprimer`, {method: "POST", body: {forcer: !!xray}}); afficher(); }
      catch (e) { alert("Suppression refusée : " + e.message); }
    });
    const erreurDe = el => { const e = el.closest("[data-scenario]").querySelector(".qf-erreur"); return m => { e.textContent = m; e.hidden = !m; }; };
    bloc.querySelectorAll("[data-voir-bdd]").forEach(b => b.onclick = async () => {
      const zone = b.closest("[data-scenario]").querySelector(".qf-detail-bdd");
      if (!zone.hidden) { zone.hidden = true; b.setAttribute("aria-expanded", "false"); return; }
      zone.hidden = false; b.setAttribute("aria-expanded", "true");
      zone.innerHTML = '<p class="qf-vide">Chargement…</p>';
      try {
        const r = await api(`/api/qaflow/scenario/${encodeURIComponent(b.dataset.voirBdd)}?parcours=${encodeURIComponent(bloc.dataset.pid)}`);
        zone.innerHTML = `<h4>Scénario BDD</h4><pre class="qf-gherkin">${esc(r.gherkin || "—")}</pre>
          <h4>Jeu de données (${esc(r.env)})</h4>${r.jeux.length ? r.jeux.map(j => `<div class="qf-jeu"><b class="qf-mono">${esc(j.jeu)}</b>
            <small class="qf-vide">${j.trouve ? esc(j.source) : "introuvable dans le dépôt et dans data/jdd"}</small>
            ${j.champs.length ? `<table class="qf-table-jdd"><tbody>${j.champs.map(c => `<tr><td class="qf-mono">${esc(c.champ)}</td><td>${esc(c.valeur ?? "")}</td></tr>`).join("")}</tbody></table>` : ""}</div>`).join("")
            : '<p class="qf-vide">Aucun jeu de données référencé par ce scénario.</p>'}`;
      } catch (e) { zone.innerHTML = `<p class="qf-erreur">${esc(e.message)}</p>`; }
    });
    bloc.querySelectorAll("[data-relancer]").forEach(b => b.onclick = async () => {
      const err = erreurDe(b); err("");
      b.disabled = true; b.textContent = "Relance demandée…";
      try {
        await api("/api/tests-automatises/verifier", {method: "POST", body: {tests: JSON.parse(b.dataset.relancer)}});
        b.textContent = "En file d'exécution ✓";
      } catch (e) { b.disabled = false; b.textContent = "Relancer"; err(e.message); }
    });
    bloc.querySelectorAll("[data-maintenir]").forEach(b => b.onclick = async () => {
      const err = erreurDe(b); err("");
      const commentaire = prompt("Ce qu'il faut corriger (facultatif) : l'agent reproduit l'échec, corrige le test, puis il est rejoué.", "");
      if (commentaire === null) return;
      b.disabled = true;
      try {
        await api(`/api/kanban/ticket/${encodeURIComponent(b.dataset.maintenir)}/maintenir`, {method: "POST", body: {commentaire}});
        b.textContent = "Maintenance lancée ✓";
      } catch (e) { b.disabled = false; err(e.message); }
    });
  }

  /* Onglet Écrans du parcours : valider un écran depuis sa ligne, ou plusieurs cochés en un clic. */
  function brancherEcrans() {
    const bloc = $("#qf-ecrans");
    if (!bloc) return;
    const cases = [...bloc.querySelectorAll(".qf-ecran-choix")], tous = $("#qf-ecrans-tous"), lot = $("#qf-ecrans-valider");
    const err = $("#qf-ecrans-erreur");
    const maj = () => {
      const n = cases.filter(c => c.checked).length;
      if (lot) { lot.disabled = !n; lot.textContent = n ? `Valider la sélection (${n})` : "Valider la sélection"; }
      if (tous) { tous.checked = n > 0 && n === cases.length; tous.indeterminate = n > 0 && n < cases.length; }
    };
    const valider = async (ids, bouton) => {
      if (!ids.length) return;
      bouton.disabled = true; err.hidden = true;
      try {
        await api(`/api/qaflow/parcours/${encodeURIComponent(bloc.dataset.pid)}/ecrans/valider`, {method: "POST", body: {ecrans: ids}});
        afficher();
      } catch (e) { bouton.disabled = false; err.textContent = e.message; err.hidden = false; }
    };
    cases.forEach(c => c.onchange = maj);
    if (tous) tous.onchange = () => { cases.forEach(c => { c.checked = tous.checked; }); maj(); };
    if (lot) lot.onclick = () => valider(cases.filter(c => c.checked).map(c => c.value), lot);
    bloc.querySelectorAll("[data-valider-ecran]").forEach(b => b.onclick = () => valider([b.dataset.validerEcran], b));
    bloc.querySelectorAll("[data-retirer-ecran]").forEach(b => b.onclick = async () => {
      if (!confirm(`Retirer « ${b.dataset.nom} » de ce parcours ? Il ne sera plus reproposé ; le Knowledge Graph et la couverture se mettent à jour.`)) return;
      b.disabled = true; err.hidden = true;
      try { await api(`/api/qaflow/parcours/${encodeURIComponent(bloc.dataset.pid)}/ecrans/retirer`, {method: "POST", body: {ecrans: [b.dataset.retirerEcran]}}); S.couverture = null; afficher(); }
      catch (e) { b.disabled = false; err.textContent = e.message; err.hidden = false; }
    });
    // aperçu agrandi d'un écran : fenêtre modale native (Échap ou clic hors de l'image pour fermer)
    bloc.querySelectorAll("[data-apercu]").forEach(b => b.onclick = () => {
      let d = $("#qf-apercu-ecran");
      if (!d) {
        d = document.createElement("dialog");
        d.id = "qf-apercu-ecran"; d.className = "qf-apercu";
        d.onclick = ev => { if (ev.target === d) d.close(); };
        document.body.appendChild(d);
      }
      d.innerHTML = `<div class="qf-apercu-tete"><b>${esc(b.dataset.titre)}</b><button type="button" class="qf-bouton qf-secondaire qf-petit" aria-label="Fermer">Fermer</button></div>
        <img src="${esc(b.dataset.apercu)}" alt="Aperçu de ${esc(b.dataset.titre)}">`;
      d.querySelector("button").onclick = () => d.close();
      d.showModal();
    });
  }

  /* ------------------------------------------------------------------ démarrage */
  async function charger() {
    try { S.accueil = await chargerAccueil(); } catch (e) { S.accueil = {erreur: e.message}; }
    S.projets = await api("/api/projets").catch(() => S.projets || {projets: [], actif: ""});
    entete();
    majCompteurHypotheses();
    if (!location.hash || location.hash === "#accueil") afficher();  // l'accueil montre l'application : il l'attend
    else relierClesXray();
  }

  $("#qf-app").onchange = e => e.target.value === "__nouvelle"
    ? (entete(), location.hash = "#parametres/nouvelle")  // le sélecteur revient sur l'application courante
    : api("/api/apps/choisir", {method: "POST", body: {slug: e.target.value}})
    .then(async () => { await charger(); if (location.hash && location.hash !== "#accueil") afficher(); }).catch(err => alert(err.message));
  $("#qf-projet").onchange = e => {
    const v = e.target.value;
    if (v === "__nouveau") { entete(); location.hash = "#parametres/projet"; return; }  // le sélecteur revient sur le projet actif
    if (!v) { entete(); return; }
    // bascule : les applications du nouveau projet s'affichent dès sa réponse ; l'écran ouvert revient à sa racine (ses
    // identifiants appartenaient à l'ancien projet : un parcours, un test, une demande n'y existent pas)
    S.projetChoisiIci = v;
    $("#qf-app").innerHTML = '<option value="">Chargement…</option>';
    api("/api/projets/activer", {method: "POST", body: {id: v}})
      .then(async () => {
        S.accueil = null; S.ecransDepart = null;  // écrans de départ : ceux du nouveau projet
        const racine = (location.hash || "#accueil").split("/")[0];
        await charger();
        if (location.hash !== racine) location.hash = racine; else afficher();
      }).catch(err => { alert(err.message); entete(); });
  };
  $("#qf-activite").onclick = () => ouvrirPanneau(true);
  $("#qf-activite-fermer").onclick = () => ouvrirPanneau(false);
  $("#qf-voile").onclick = () => ouvrirPanneau(false);
  document.addEventListener("keydown", e => { if (e.key === "Escape" && !$("#qf-panneau-activite").hidden) ouvrirPanneau(false); });
  $("#qf-theme").onclick = () => {
    const t = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", t);
    try { localStorage.setItem("qaflow-theme", t); } catch (e) { /* stockage indisponible */ }
  };
  window.addEventListener("hashchange", afficher);
  api("/api/moi").then(m => { $("#qf-utilisateur").textContent = m.nom || m.identifiant || ""; }).catch(() => {});
  if (location.hash && location.hash !== "#accueil") afficher();  // un autre écran n'attend pas l'accueil
  charger();
  activite();
  setInterval(() => { if (!document.hidden) activite(); }, TOAST.minuteur ? 5000 : 10000);
  brancherChat();

  /* ------------------------------------------------------------------ QA Agent Assistant (chat, coin bas droit)
     Voie rapide (réponse immédiate), action proposée puis confirmée, ou demande confiée à l'agent dont la réponse
     revient dans le fil quand elle est prête. L'historique est celui du projet (studio/assistant.jsonl). */
  function brancherChat() {
    const bouton = $("#qf-chat-bouton"), boite = $("#qf-chat"), fil = $("#qf-chat-fil"), f = $("#qf-chat-form");
    if (!bouton || !boite) return;
    const IDEES = ["Affiche les alertes", "Statut du test Réserver", "Que sait-on de l'écran OTP ?", "Exécute la suite eSIM"];
    const bulle = (role, texte, extra = "") => {
      const d = document.createElement("div");
      d.className = `qf-chat-msg qf-chat-${role}`;
      // gras et code de la réponse de l'agent rendus (texte échappé d'abord : rien d'autre n'est interprété)
      const rendu = esc(texte).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/`([^`\n]+)`/g, "<code>$1</code>");
      d.innerHTML = `<div class="qf-chat-texte">${rendu}</div>${extra}`;
      fil.appendChild(d); fil.scrollTop = fil.scrollHeight;
      return d;
    };
    const suivre = (did, d) => {  // réponse de l'agent : vérifiée toutes les 5 s jusqu'à la fin de la demande
      const t = setInterval(async () => {
        const r = await api(`/api/qaflow/chat/demande/${encodeURIComponent(did)}`).catch(() => null);
        if (!r || !r.fini) return;
        clearInterval(t);
        d.querySelector(".qf-chat-attente")?.remove();
        bulle("assistant", r.reponse || `Demande ${did} ${r.statut} sans compte rendu.`, `<a class="qf-lien" href="#agent/${encodeURIComponent(did)}">détail de la demande</a>`);
      }, 5000);
    };
    const repondre = r => {
      const lien = r.lien ? `<a class="qf-lien" href="${esc(r.lien)}">ouvrir</a>` : "";
      const act = r.action ? `<div class="qf-boutons qf-chat-action"><button type="button" class="qf-bouton qf-petit" data-chat-oui>✓ ${esc(r.action.libelle || "Confirmer")}</button>
        <button type="button" class="qf-bouton qf-petit qf-secondaire" data-chat-non>Annuler</button></div>` : "";
      const attente = r.demande && r.voie === "agent" ? '<small class="qf-vide qf-chat-attente">⏳ l\'agent travaille…</small>' : "";
      const d = bulle("assistant", (r.reponse || "") + (r.suite_agent ? "\n\n" + r.suite_agent : ""), lien + act + attente);
      if (r.demande && r.voie === "agent") suivre(r.demande, d);
      if (r.action) {
        d.querySelector("[data-chat-oui]").onclick = async e => {
          e.target.closest(".qf-chat-action").remove();
          try { const x = await api("/api/qaflow/chat/agir", {method: "POST", body: {action: r.action}}); repondre({...x, voie: "action"}); activite(); }
          catch (err) { bulle("erreur", err.message); }
        };
        d.querySelector("[data-chat-non]").onclick = e => { e.target.closest(".qf-chat-action").remove(); bulle("assistant", "Annulé : rien n'a été lancé."); };
      }
    };
    let charge = false;
    const ouvrir = async o => {
      boite.hidden = !o; bouton.setAttribute("aria-expanded", String(o)); bouton.hidden = o;
      if (o && !charge) {
        charge = true;
        const h = await api("/api/qaflow/chat/historique").catch(() => []);
        h.slice(-20).forEach(m => bulle(m.role === "utilisateur" ? "moi" : "assistant", m.texte));
        if (!h.length) bulle("assistant", "Bonjour ! Demande-moi les bugs d'un plan, l'état d'un test, ce qu'on sait de l'application, ou une action (exécuter, automatiser, couvrir une US).");
        $("#qf-chat-idees").innerHTML = IDEES.map(i => `<button type="button" class="qf-chat-idee">${esc(i)}</button>`).join("");
        $("#qf-chat-idees").querySelectorAll("button").forEach(b => b.onclick = () => { $("#qf-chat-texte").value = b.textContent; f.requestSubmit(); });
      }
      if (o) $("#qf-chat-texte").focus();
    };
    // plein écran : bascule mémorisée sur ce poste ; Échap revient à la fenêtre
    const plein = p => {
      boite.classList.toggle("qf-chat-plein", p);
      const b = $("#qf-chat-plein");
      if (b) { b.setAttribute("aria-pressed", String(p)); b.textContent = p ? "⤡" : "⤢"; b.title = p ? "Réduire la fenêtre" : "Plein écran (Échap pour revenir)"; b.setAttribute("aria-label", p ? "Réduire la fenêtre" : "Plein écran"); }
      try { localStorage.setItem("qf-chat-plein", p ? "1" : ""); } catch { /* stockage indisponible : bascule non mémorisée */ }
      fil.scrollTop = fil.scrollHeight;
    };
    try { if (localStorage.getItem("qf-chat-plein")) plein(true); } catch { /* idem */ }
    if ($("#qf-chat-plein")) $("#qf-chat-plein").onclick = () => plein(!boite.classList.contains("qf-chat-plein"));
    boite.addEventListener("keydown", e => { if (e.key === "Escape" && boite.classList.contains("qf-chat-plein")) { e.stopPropagation(); plein(false); } });
    bouton.onclick = () => ouvrir(true);
    $("#qf-chat-fermer").onclick = () => ouvrir(false);
    $("#qf-chat-texte").onkeydown = e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); f.requestSubmit(); } };
    f.onsubmit = async e => {
      e.preventDefault();
      const t = $("#qf-chat-texte"), texte = t.value.trim();
      if (!texte) return;
      t.value = ""; bulle("moi", texte);
      const z = bulle("assistant", "…");
      try { const r = await api("/api/qaflow/chat", {method: "POST", body: {texte}}); z.remove(); repondre(r); if (r.voie === "agent") activite(); }
      catch (err) { z.remove(); bulle("erreur", err.message); }
    };
  }
  /* Temps réel : l'atelier pousse ses événements sur /ws. Quand un événement touche l'écran affiché, l'écran est redessiné
     (avec un court délai pour regrouper les rafales) ; jamais pendant une saisie ; et au retour sur l'onglet. */
  const EVENEMENTS_TEMPS_REEL = new Set(["kanban", "carte_change", "app_change", "discovery", "outil", "file_execution", "activite_ia",
    "tnr_publie", "session", "graphe_change", "xray_change", "synchro", "step", "run_lance", "run_bilan", "run_image", "projet_change",
    "patrimoine_change", "mcp_image", "consigne"]);
  /* Le projet actif est commun à tout l'atelier : changé ailleurs (autre onglet, script, agent), l'en-tête est rechargé
     et un bandeau le dit, avec « Revenir » au projet d'avant. Un changement fait depuis cet onglet n'affiche rien. */
  async function projetChange(nouveau) {
    const avant = (S.projets || {}).actif || "";
    const ici = S.projetChoisiIci === nouveau;
    S.projetChoisiIci = null;
    S.accueil = null;
    await charger();
    document.getElementById("qf-bandeau-projet")?.remove();
    if (ici || !avant || !nouveau || avant === nouveau) return;
    const nom = id => esc(((S.projets.projets || []).find(x => x.id === id) || {}).nom || id);
    const b = document.createElement("div");
    b.id = "qf-bandeau-projet";
    b.className = "qf-bandeau-projet";
    b.setAttribute("role", "alert");
    b.innerHTML = `<span>Le projet actif est passé de <b>${nom(avant)}</b> à <b>${nom(nouveau)}</b> (changé depuis un autre onglet, un script ou un agent) :
        l'écran montre maintenant ce projet.</span>
      <button type="button" class="qf-bouton qf-petit" data-revenir>Revenir à ${nom(avant)}</button>
      <button type="button" class="qf-lien-bouton" data-fermer aria-label="Fermer">✕</button>`;
    document.body.appendChild(b);
    b.querySelector("[data-fermer]").onclick = () => b.remove();
    b.querySelector("[data-revenir]").onclick = async () => {
      b.remove();
      S.projetChoisiIci = avant;
      try { await api("/api/projets/activer", {method: "POST", body: {id: avant}}); S.accueil = null; await charger(); afficher(); }
      catch (err) { alert(err.message); }
    };
  }
  function connecterTempsReel() {
    let retard = null;
    const saisie = () => { const a = document.activeElement; return !!a && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName); };
    const redessiner = () => {
      clearTimeout(retard);
      retard = setTimeout(() => {
        if (document.hidden) return;
        if (saisie()) { redessiner(); return; }  // on attend la fin de la saisie
        afficher();
      }, 1200);
    };
    const ouvrir = () => {
      const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
      ws.onmessage = m => {
        let ev; try { ev = JSON.parse(m.data); } catch { return; }
        if (!ev.rejeu && ev.type === "projet_change") projetChange(ev.projet);
        if (!ev.rejeu && EVENEMENTS_TEMPS_REEL.has(ev.type)) redessiner();
      };
      ws.onclose = () => setTimeout(ouvrir, 3000);
    };
    ouvrir();
    document.addEventListener("visibilitychange", () => { if (!document.hidden) redessiner(); });
  }
  connecterTempsReel();

  /* Page du parcours : lier ou retirer une exigence Jira (epic, US). Une epic liée fait hériter le parcours à ses US. */
  const majExigences = async (pid, cles) => {
    try { await api("/api/discovery/cadrage", {method: "POST", body: {id: pid, exigences: cles}}); afficher(); }
    catch (err) { alert(err.message); }
  };
  // écran d'ouverture de l'application (le chemin vers le point de départ part de lui) : déclaré d'un choix
  document.addEventListener("change", async e => {
    const sel = e.target.closest("#qf-ouverture");
    if (!sel || !sel.value) return;
    try { await api("/api/carte/depart", {method: "POST", body: {id: sel.value}}); afficher(); }
    catch (err) { alert(err.message); }
  });
  // autres points d'entrée du parcours : ajout (liste) et retrait (✕)
  const majEntrees = async (pid, ids) => {
    try { await api("/api/discovery/cadrage", {method: "POST", body: {id: pid, points_entree: ids}}); afficher(); }
    catch (err) { alert(err.message); afficher(); }
  };
  document.addEventListener("change", e => {
    const sel = e.target.closest("#qf-pu-entree");
    if (!sel || !sel.value) return;
    const actuels = [...document.querySelectorAll("[data-entree-retirer]")].map(b => b.dataset.entreeRetirer);
    majEntrees(sel.dataset.pid, [...actuels, sel.value]);
  });
  document.addEventListener("click", e => {
    const b = e.target.closest("[data-entree-retirer]");
    if (!b) return;
    majEntrees(b.dataset.pid, [...document.querySelectorAll("[data-entree-retirer]")].map(x => x.dataset.entreeRetirer).filter(x => x !== b.dataset.entreeRetirer));
  });
  document.addEventListener("change", async e => {
    const sel = e.target.closest("#qf-pu-depart");
    if (!sel) return;
    try {
      await api("/api/discovery/cadrage", {method: "POST", body: {id: sel.dataset.pid, point_depart_ecran: sel.value}});
      afficher();
    } catch (err) { alert(err.message); afficher(); }
  });
  document.addEventListener("submit", e => {
    const f = e.target.closest("#qf-pu-exigence");
    if (!f) return;
    e.preventDefault();
    // plusieurs clés d'un coup : séparées par une virgule, un point-virgule, un espace ou un retour à la ligne
    const cles = JSON.parse(f.dataset.exigences || "[]");
    const nouvelles = [...new Set(f.cle.value.toUpperCase().split(/[\s,;]+/).filter(Boolean))].filter(k => !cles.includes(k));
    if (nouvelles.length) majExigences(f.dataset.pid, [...cles, ...nouvelles]);
  });
  document.addEventListener("click", e => {
    const b = e.target.closest("[data-retirer-exigence]");
    if (!b) return;
    const f = $("#qf-pu-exigence");
    if (!f || !confirm(`Retirer ${b.dataset.retirerExigence} de ce parcours ?`)) return;
    majExigences(f.dataset.pid, JSON.parse(f.dataset.exigences || "[]").filter(k => k !== b.dataset.retirerExigence));
  });

})();
