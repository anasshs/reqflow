"""Demandes relayées par QA Intelligent hébergé, rejouées sur l'atelier du poste : le chemin le plus court possible.

Les pages ouvertes relisent sans cesse les mêmes adresses (activité de l'agent, exécution en direct, miroir de l'écran),
souvent plusieurs fois en même temps (bandeau, Studio en direct, suivi). Sans précaution, chaque relecture occupe un
ouvrier du poste et un aller-retour vers l'API hébergée, et les vraies actions (lancer, répondre à l'agent) attendent
derrière elles jusqu'à expirer. D'où :
- deux files séparées : les écritures (et les outils MCP) ne partagent jamais leurs ouvriers avec les lectures ;
- lectures fusionnées : une lecture identique déjà en cours, ou rendue il y a moins de FRAIS_S, sert à toutes les
  demandes qui la répètent (aucune n'est rejouée) ; une écriture réussie efface ces réponses récentes ;
- réponses regroupées : un seul envoi pour toutes les réponses prêtes (au lieu d'un appel par demande) ;
- demande périmée ignorée : la page a déjà abandonné (504), la rejouer n'aurait servi à rien.
Rien n'est écrit sur le disque : les réponses récentes ne vivent que quelques instants en mémoire.
"""
from __future__ import annotations

import base64
import json
import queue
import threading
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

FRAIS_S = 1.0            # une lecture rendue il y a moins d'1 s sert telle quelle aux demandes identiques
PERIMEE_S = 50.0         # au-delà, la page a abandonné (l'API hébergée attend 55 s)
LOT_OCTETS = 3_000_000   # un envoi de réponses reste sous la limite d'une requête hébergée (4,5 Mo)
LECTURES = ("GET", "HEAD")


def _age_s(cree_le: str | None) -> float:
    if not cree_le:
        return 0.0
    try:
        d = datetime.fromisoformat(str(cree_le).replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - d).total_seconds())


class Relais:
    def __init__(self, nuage, rejouer, outil_mcp=None, apres_ecriture=None, journal=print,
                 ouvriers_lecture: int = 8, ouvriers_ecriture: int = 4, envoyeurs: int = 3):
        self.nuage, self.rejouer, self.outil_mcp = nuage, rejouer, outil_mcp
        self.apres_ecriture, self.journal = apres_ecriture, journal
        self.lectures = ThreadPoolExecutor(ouvriers_lecture, thread_name_prefix="lecture")
        self.ecritures = ThreadPoolExecutor(ouvriers_ecriture, thread_name_prefix="ecriture")
        self.verrou = threading.Lock()
        self.en_vol: dict[str, list[str]] = {}
        self.recentes: dict[str, tuple[float, int, str, bytes]] = {}
        self.sortie: queue.Queue = queue.Queue()
        self.lot_possible = True
        self.stats = {"demandes": 0, "rejouees": 0, "fusionnees": 0, "recentes": 0, "perimees": 0, "duree": 0.0, "lots": 0, "envoi": 0.0}
        for i in range(envoyeurs):
            threading.Thread(target=self._envoyer, daemon=True, name=f"reponses-{i}").start()

    # ------------------------------------------------------------------ arrivée des demandes
    def recevoir(self, c: dict) -> None:
        self.stats["demandes"] += 1
        if _age_s(c.get("cree_le")) > PERIMEE_S:
            self.stats["perimees"] += 1
            return
        if c["methode"] == "MCP":
            self.ecritures.submit(self._mcp, c)
            return
        if c["methode"] not in LECTURES:
            self.ecritures.submit(self._ecriture, c)
            return
        cle = c["chemin"]
        with self.verrou:
            r = self.recentes.get(cle)
            if r and time.monotonic() - r[0] < FRAIS_S:
                self.stats["recentes"] += 1
                self.sortie.put((c["id"], r[1], r[2], r[3]))
                return
            if cle in self.en_vol:
                self.stats["fusionnees"] += 1
                self.en_vol[cle].append(c["id"])
                return
            self.en_vol[cle] = [c["id"]]
        self.lectures.submit(self._lecture, c)

    # ------------------------------------------------------------------ exécution
    def _rejouer(self, c: dict) -> tuple[int, str, bytes]:
        debut = time.monotonic()
        try:
            r = self.rejouer(c["methode"], c["chemin"], base64.b64decode(c.get("corps") or ""), c.get("type_contenu") or "")
        except Exception as e:  # noqa: BLE001
            r = 502, "application/json", json.dumps({"detail": f"Poste : {e}"}).encode()
        d = time.monotonic() - debut
        self.stats["rejouees"] += 1
        self.stats["duree"] += d
        if c["methode"] not in LECTURES or d > 3 or r[0] >= 400 and not c["chemin"].startswith("/api/frame.png"):
            self.journal(f"{c['methode']} {c['chemin']} → {r[0]} ({d:.1f} s)")
        return r

    def _lecture(self, c: dict) -> None:
        cle = c["chemin"]
        statut, typ, corps = (500, "application/json", b"{}")
        try:
            statut, typ, corps = self._rejouer(c)
        finally:
            with self.verrou:
                ids = self.en_vol.pop(cle, [c["id"]])
                if statut < 400:
                    self.recentes[cle] = (time.monotonic(), statut, typ, corps)
                if len(self.recentes) > 200:  # quelques instants seulement : on ne garde que les plus fraîches
                    for k in sorted(self.recentes, key=lambda k: self.recentes[k][0])[:100]:
                        self.recentes.pop(k, None)
            for i in ids:
                self.sortie.put((i, statut, typ, corps))

    def _ecriture(self, c: dict) -> None:
        statut, typ, corps = self._rejouer(c)
        if statut < 400:
            with self.verrou:
                self.recentes.clear()  # ce qu'on relira ensuite doit voir l'écriture
        self.sortie.put((c["id"], statut, typ, corps))
        if statut < 400 and self.apres_ecriture:
            self.apres_ecriture()

    def _mcp(self, c: dict) -> None:
        debut = time.monotonic()
        d = json.loads(base64.b64decode(c.get("corps") or "") or b"{}")
        try:
            r = self.outil_mcp(c["chemin"], d.get("args") or {}, d.get("client") or "")
        except Exception as e:  # noqa: BLE001
            r = {"ok": False, "erreur": str(e)}
        self.journal(f"Outil MCP {c['chemin']} → {'ok' if r.get('ok') else 'erreur'} ({time.monotonic() - debut:.1f} s)")
        with self.verrou:
            self.recentes.clear()
        self.sortie.put((c["id"], 200, "application/json", json.dumps(r, ensure_ascii=False, default=str).encode("utf-8")))
        if self.apres_ecriture:
            self.apres_ecriture()

    # ------------------------------------------------------------------ retour des réponses
    def _envoyer(self) -> None:
        while True:
            lot = [self.sortie.get()]
            taille = len(lot[0][3])
            fin = time.monotonic() + 0.03  # quelques millisecondes pour regrouper les réponses prêtes en même temps
            while taille < LOT_OCTETS:
                try:
                    x = self.sortie.get(timeout=max(0.0, fin - time.monotonic()))
                except queue.Empty:
                    break
                lot.append(x)
                taille += len(x[3])
            self._rendre(lot)

    def _rendre(self, lot: list[tuple]) -> None:
        reponses = [{"id": i, "statut": s, "type": t, "corps": base64.b64encode(c).decode("ascii")} for i, s, t, c in lot]
        if self.lot_possible:
            try:
                debut = time.monotonic()
                self.nuage.appel("POST", "/api/connecteur/reponses", {"reponses": reponses}, delai=30)
                self.stats["envoi"] += time.monotonic() - debut
                self.stats["lots"] += 1
                return
            except urllib.error.HTTPError as e:
                if e.code not in (404, 405):
                    self.journal(f"Réponses non rendues ({len(lot)}) : {e}")
                    return
                self.lot_possible = False  # API hébergée plus ancienne : une réponse par appel
            except Exception as e:  # noqa: BLE001
                self.journal(f"Réponses non rendues ({len(lot)}) : {e}")
                return
        for r in reponses:
            try:
                self.nuage.appel("POST", f"/api/connecteur/commandes/{r['id']}", {k: r[k] for k in ("statut", "type", "corps")}, delai=30)
            except Exception as e:  # noqa: BLE001
                self.journal(f"Réponse non rendue : {e}")

    def bilan(self) -> str:
        s = self.stats
        moy = s["duree"] / s["rejouees"] if s["rejouees"] else 0
        return (f"Relais : {s['demandes']} demandes, {s['rejouees']} rejouées (moy. {moy:.2f} s), {s['fusionnees']} fusionnées, "
                f"{s['recentes']} servies depuis une réponse récente, {s['perimees']} périmées, {s['lots']} envois groupés"
                f" (moy. {s['envoi'] / s['lots'] if s['lots'] else 0:.2f} s)")
