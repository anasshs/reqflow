# QA Intelligent hébergé (Vercel + Supabase) et connecteur sur le poste

Cadrage du 2026-12-03, décision de l'utilisateur : QA Intelligent devient un service hébergé, pour plusieurs clients
(pas seulement la banque). L'authentification et la séparation des clients viennent ensuite, mais le modèle de données
les prévoit dès le départ. **Rien n'est déployé** à la date de cette note.

## 1. Le principe : le nuage pour l'interface et la connaissance, le poste pour le téléphone et l'agent

```
 Navigateur (QAFlow)                 Vercel (qa-intelligent)                     Supabase (région UE)
 ───────────────────                ───────────────────────                     ────────────────────
 pages statiques   ── HTTPS ──▶     API Python (FastAPI, fonctions)   ──▶       Postgres : organisations, projets,
                                     MCP « connaissance » (/api/mcp)             applications, carte, parcours, MBT,
                                                                                 BDD, décisions, runs, demandes
                                            ▲                                    Storage : captures, vignettes, logs
                                            │ appels SORTANTS seulement          Realtime : canal poste ↔ nuage
                                            │ (HTTPS + Realtime, jeton appairé)
 Poste de l'utilisateur ────────────────────┴───────────────────────────────────────────────────────────
 Connecteur QA Intelligent (Python, zone de notification, installé par lanceur-atelier.cmd)
   - détecte les téléphones (adb devices ; iOS : Mac relié) et les publie au nuage
   - Appium, sessions Discovery, miroir (JPEG léger envoyé à la demande), runs Robot / Kotlin
   - dépôt Git des tests (code Robot généré, commit / merge request)
   - exécute les outils MCP de l'appareil relayés par le MCP hébergé
   - lance les demandes à l'agent (claude -p) déposées depuis QAFlow
```

Pourquoi ce partage :
- **Vercel ne peut pas** toucher l'USB du poste, garder un processus ouvert (session Appium, run de 5 min), ni garder
  des fichiers (pas de disque persistant). Le téléphone, les runs et l'agent restent donc sur le poste, dans un
  connecteur — même modèle que le Klindoc Connector (appairage par code, appels sortants seulement, jeton chiffré
  DPAPI), ce qui passe les proxys d'entreprise sans ouvrir de port.
- **Le navigateur ne détecte pas le téléphone lui-même** : WebUSB (Chrome) sait parler ADB, mais pas faire tourner
  Appium, UiAutomator2 ni Robot ; et il entre en conflit avec le serveur adb du poste. La page QAFlow affiche les
  téléphones que le connecteur publie (Supabase Realtime), avec leur état.

## 2. Le MCP

Décision de l'utilisateur (2026-12-03) : **le MCP est hébergé, les règles sont côté serveur.** Cursor et Claude Code de
la machine de l'utilisateur se connectent à `https://<domaine>/api/mcp` (Streamable HTTP, jeton personnel), plus à
`127.0.0.1`. Les règles (regles_cursor, règles du projet, leçons apprises) sont servies par le serveur, une seule
version pour tous les postes.
- outils de connaissance (discovery_proposer, mbt_*, parcours, BDD, Xray…) : exécutés par l'API hébergée ;
- outils de l'appareil (start_session, tap, type_text, swipe, discovery_ecran_courant, run_tests…) : le serveur les
  relaie au connecteur du poste où est branché le téléphone (canal Realtime), qui les exécute et rend le résultat.
  Coût : un aller-retour réseau par geste (quelques centaines de ms, à mesurer), à garder faible en n'envoyant que
  le résumé de l'écran, jamais la source XML complète.
Noms et signatures des 136 outils inchangés (rétrocompatibilité MCP).

## 3. Ce qu'il faut construire

État mesuré du code (2026-12-03) : 212 modules, 74 000 lignes ; 120 modules lisent ou écrivent directement les
fichiers du projet de tests (412 accès) ; 655 routes web ; 34 threads de fond ; 21 modules lancent des processus.

| Phase | Contenu | Fin de phase |
|---|---|---|
| **0. Socle** | Projet Vercel `qa-intelligent` (séparé de klindoc), projet Supabase en UE ; schéma : organisation → projet → application, `documents(collection, cle, doc, version)` + historique, Storage ; QAFlow statique servi par Vercel ; API Python minimale (santé, projets) | l'URL Vercel affiche QAFlow et lit les projets dans Supabase |
| **1. Stockage** | Une interface de stockage unique (`atelier/domain/stockage.py` : lire, écrire avec version, lister, fichiers) avec deux moteurs, *fichiers* (actuel, inchangé pour le poste) et *Supabase* ; migration module par module, en commençant par les écrans en lecture (Rapports, Connaissance, carte, parcours) ; outil d'import d'un projet existant vers Supabase | un projet importé s'affiche en entier depuis Vercel |
| **2. Connecteur** | Atelier en mode « connecteur » (sans interface) : appairage par code, canal Realtime, publication des téléphones, sessions et runs pilotés depuis QAFlow, miroir à la demande, résultats et captures envoyés au Storage | depuis l'URL Vercel : voir le téléphone, lancer un run, voir le résultat |
| **3. Agent et MCP** | MCP hébergé avec les règles côté serveur (connaissance exécutée par l'API, outils appareil relayés au connecteur) ; demandes à l'agent déposées dans Supabase, exécutées par le connecteur (claude -p / Cursor) | un Discovery complet lancé depuis l'URL Vercel |
| **4. Comptes et clients** | Supabase Auth, rôles existants (lecteur, automaticien, responsable), séparation par organisation (Row Level Security), secrets Jira / Xray par organisation (chiffrés, jamais rendus) | deux clients isolés sur la même instance |

## 4. Points d'attention

- **Taille des fonctions Vercel** (250 Mo décompressés) : l'API hébergée n'importe pas Robot, Appium, Playwright ni
  Promptfoo ; ces dépendances ne servent qu'au connecteur. `requirements.txt` est séparé en deux (nuage / poste).
- **Durée d'un appel** (300 s par défaut) : les calculs longs (graphe ~10 s, MBT) tiennent ; les 34 threads de fond
  deviennent des tâches du connecteur, des tâches planifiées Vercel, ou un calcul à la demande mis en cache.
- **4,5 Mo par requête** : captures et rapports passent par des URL signées du Storage Supabase.
- **Données des clients** : chaque client accepte que sa connaissance soit hébergée (Vercel + Supabase, région UE) ;
  le code des tests reste dans son dépôt Git, cloné sur le poste.
- **Règles du dépôt à mettre à jour** : « Interface locale, 127.0.0.1 uniquement » (CLAUDE.md) devient vraie pour le
  connecteur seulement ; « Aucune donnée client dans le dépôt » reste vraie (les données vont dans Supabase, pas dans
  le dépôt).

## 5. Phase 2 : premier incrément livré (2026-12-03)

- **Appairage** : page `/connecteur` (code de 6 caractères, 10 min) → `python -m connecteur appairer CODE` ; le jeton
  va dans le Gestionnaire d'identifiants Windows (keyring), la base ne garde que son empreinte SHA-256.
- **Connecteur** (`connecteur/__main__.py`, `python -m connecteur`) : appels sortants seulement (appel long de 20 s
  sur `/api/connecteur/commandes`), téléphones publiés toutes les 10 s (y compris « à autoriser »), copie de
  l'atelier lancée dans le processus sur 127.0.0.1:8775 avec son propre dossier (`~/.qa-intelligent-connecteur`) et
  son propre projet (copie du projet de démonstration par défaut, `--projet` sinon).
- **Relais** (`atelier/domain/postes_heberges.py`, tables `appairages` et `commandes` :
  `cloud/supabase/phase2_connecteur.sql`) : quand un poste est en ligne, les chemins de `RELAIS` (téléphones, miroir,
  runs, exécutions, tests automatisés) sont déposés pour le connecteur, rejoués sur son atelier, et la réponse est
  renvoyée telle quelle (25 s au plus, 504 sinon) ; la réponse est effacée de la base dès qu'elle a servi. Le
  connecteur refuse tout chemin hors de sa propre liste.
- **Mesuré** : aller-retour page → poste → page de 2 à 3 s ; run réel du projet démo lancé depuis l'URL Vercel
  (7 tests, 6 réussis, 1 échec attendu DEMO-304) et résultat lu depuis l'URL Vercel.
- **Limite connue** : sans comptes (phase 4), quiconque connaît l'URL peut agir sur le poste en ligne : ne lancer le
  connecteur que pendant les essais, sur le projet de démonstration.

### Incrément 2 : miroir et Discovery depuis l'URL hébergée (2026-12-03)

- **Relais étendu** : session et Discovery (`/api/connecter`, `/api/discovery/*`, `/api/qaflow/session/*`,
  `/api/qaflow/fin-discovery/*`, `/api/ecran/*`, vignettes de la carte) vont au poste quand il est en ligne : le driver,
  l'écran courant et les gestes vivent dans le processus du connecteur. Le miroir hébergé est toujours demandé en
  version légère (`leger=1`). Attente du relais portée à 55 s (ouverture d'une session Appium).
- **Connaissance synchronisée** (`connecteur/synchro.py`, route `/api/connecteur/base`) : au démarrage le projet du
  poste reçoit la connaissance de la base ; ce que l'atelier du poste écrit part à la base après chaque écriture
  relayée puis toutes les 5 s ; ce qui change dans la base est recopié toutes les 15 s si le fichier du poste n'a pas
  bougé. Changé des deux côtés : conflit signalé, rien d'écrasé. La base impose le projet (projet actif) et l'auteur
  (« connecteur:<poste> ») ; hors périmètre de la connaissance (données de test, code, secrets) : refusé.
- **Essai réel** (application web fictive, navigateur du poste) : depuis l'URL Vercel, ouverture du navigateur, session
  créée et démarrée, miroir affiché dans QAFlow hébergé, geste fait sur le miroir exécuté sur le poste et enregistré
  dans les captures de la session, session terminée ; 2 s par aller-retour environ, connaissance de la session
  retrouvée dans la base (11 → 30 fichiers). Essai sur téléphone : à refaire quand adb le verra autorisé.
- **Reste** : le temps réel de QAFlow (WebSocket `/ws`) n'existe pas sur Vercel ; les écrans se rafraîchissent par
  leurs propres relectures (miroir toutes les 2 s). À remplacer par Supabase Realtime ou une relecture périodique.
- **Essai sur téléphone réel** (2026-12-03, application neutre « Paramètres Android (essai) », jamais l'application
  bancaire) : téléphone publié « prêt » sur `/connecteur`, session Appium ouverte depuis l'URL Vercel (13 s), session
  Discovery créée, démarrée et terminée, miroir du téléphone reçu en JPEG léger (30 Ko, 3,8 s). À reprendre : l'activité
  demandée (`.Settings`) ne s'est pas ouverte, le téléphone est resté sur l'écran d'accueil (aucun geste fait dessus).

## 6. Phase 3 : MCP hébergé (premier incrément, 2026-12-03)

- **Adresse** : `https://qa-intelligent.vercel.app/api/mcp` (HTTP streamable, sans état : un gestionnaire par requête,
  rien ne survit entre deux appels d'une fonction Vercel ; fonction réglée à 300 s). Accès par le jeton du poste
  (`Authorization: Bearer`), 401 sinon ; les comptes personnels arrivent avec la phase 4.
- **Mêmes 136 outils**, mêmes noms et signatures que le MCP local (`atelier/adapters/mcp/heberge.py`). Exécutés par
  le serveur sur le miroir : la liste `EXECUTES_ICI` (connaissance en lecture, règles du projet). Tous les autres
  (téléphone, navigateur, session Discovery, runs, code, données de test, Xray / Jira, propositions, écritures) sont
  relayés au connecteur du poste du jeton (`methode = MCP` dans la table commandes) et exécutés dans son atelier ;
  poste hors ligne : erreur lisible. Un outil absent de la liste va au poste, jamais au serveur par défaut.
- **Règles côté serveur** : `regles_cursor/` copié au déploiement, servi par l'outil `cursor_regles`.
- **Claude Code du poste** : `python -m connecteur brancher-claude` (dans le dossier où l'on lance Claude) déclare le
  serveur avec un `headersHelper` qui lit le jeton dans le coffre à chaque connexion : le jeton n'est écrit dans
  aucune configuration. Claude Code n'exécute ce helper que dans un dossier approuvé (dialogue de confiance accepté
  une fois par l'utilisateur).
- **Mesuré** : liste des outils 0,8 s ; outil exécuté par le serveur 0,3 à 2 s ; outil relayé au poste
  (`list_devices`, téléphone réel) 1,7 s.
- **Reste** : Cursor (en-tête par variable d'environnement), demandes à l'agent déposées depuis QAFlow et exécutées
  par le connecteur (`claude -p`).

## 7. Ce que la base reçoit : réglage par projet (2026-12-03)

- **Images** (`atelier/domain/hebergement.py`, documents `reglage/hebergement`, page `/connecteur` section 3) :
  « vignettes » (défaut) — seules les vignettes des écrans de la carte vont au Storage privé, aperçus servis même sans
  poste en ligne ; « aucune » — rien dans le Storage (déjà envoyées : effacées), aperçus servis par le connecteur.
  Captures des sessions de l'agent et miniatures : jamais. Contrôlé côté serveur au dépôt.
- **Xray / Jira** : la source est Xray / Jira eux-mêmes ; la copie `patrimoine/` n'est qu'un cache. Pour un client en
  Cloud (Jira *.atlassian.net, Xray Cloud), le serveur peut les interroger directement : à faire avec les comptes
  (phase 4), qui permettront de garder les secrets Xray / Jira du client chiffrés côté serveur. Jira / Xray Data Center
  du réseau interne : par le connecteur du poste.
- **Fuites corrigées** : corps des demandes relayées effacé dès la prise, ligne supprimée à la lecture ou à l'abandon,
  purge à 10 min ; historique effacé à la suppression d'un fichier, versions gardées 30 jours.
