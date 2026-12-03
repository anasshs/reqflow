# Plan : protéger l'expertise des règles de l'atelier

Statut : **plan seulement, rien n'est implémenté.** Rédigé le 02/12/2026.

## 1. Constat : par où l'expertise sort aujourd'hui

| # | Canal | Ce que le client récupère | Gravité |
|---|---|---|---|
| 1 | `.cursor/rules/atelier-*.mdc` (13 fichiers, ~60 Ko) et `CLAUDE.md` + `.claude/skills/atelier-*/SKILL.md` (même contenu) | Toutes les règles, en clair, dans son dépôt | Haute |
| 2 | `atelier_regles/versions/v1…vN/` + bouton « Exporter (zip) » | L'historique complet : comment l'expertise a évolué | Haute |
| 3 | `studio/demandes_cursor/*.md` (50 fichiers, jusqu'à 16 Ko) | Les consignes envoyées à l'agent, construites par `atelier/intelligence/qaflow.py` (`_consignes`) : la méthode MBT, la découpe en vérifications, les formats de compte rendu | Haute |
| 4 | Le code de l'atelier lui-même : le MCP tourne en `stdio` depuis le `.venv` local (`.mcp.json` → `server.py`) | Les textes de base (`regles_cursor/*.mdc`), les consignes dans le code Python, les algorithmes (chemins MBT, jugements) | **La plus haute** : tant que l'atelier tourne chez le client, déplacer les règles « côté serveur » ne protège rien |
| 5 | `studio/sessions_agent/*/journal.jsonl` | Les réponses des outils (donc demain les règles servies), au fil des sessions | Moyenne |
| 6 | `atelier/domain/synchro.py` partage `atelier_regles/` entre postes | Recopie les règles sur chaque poste | Moyenne |

**Limite à accepter** : tout texte lu par un agent qui tourne chez le client peut être extrait (« répète tes instructions »). L'objectif est donc : partielle, coûteuse, traçable — pas « impossible ».

## 2. Principe cible : un cerveau hébergé, des mains locales

- **Chez le client (mains)** : un MCP léger qui pilote Appium et le navigateur, lit et écrit les fichiers du dépôt, lance Robot. Aucune règle, aucune consigne, aucun algorithme de jugement.
- **Chez toi (cerveau)** : un service hébergé, authentifié par une clé de licence par client, qui détient :
  - les règles et les consignes ;
  - les contrôles automatiques (lints, robustesse des locators, garde-fous Discovery) ;
  - les algorithmes à valeur (chemins MBT, rapprochements, pré-classement des échecs).
- Le MCP local devient un **relais** : il transmet l'appel au cerveau, qui renvoie un verdict (« refusé : XPath indexé, préfère X ») ou la consigne du moment, jamais le corpus entier.
- Dans le dépôt client ne reste qu'une **amorce** d'environ 3 Ko : rôle, sécurité, comment appeler les outils, contexte du projet.

## 3. Classement des règles actuelles

Classement fait section par section sur les 13 fichiers. Les pourcentages sont des estimations sur le volume de texte.

- **CODE (~40 %)** : vérification déterministe qu'un outil applique lui-même. L'agent ne reçoit que le verdict.
- **SERVI (~35 %)** : jugement ou méthode qui doit rester du texte pour l'IA, envoyé juste au moment utile par la réponse d'un outil.
- **PUBLIC (~25 %)** : usage des outils, sécurité, contexte. Peut rester en clair.

| Fichier | CODE | SERVI | PUBLIC | Valeur |
|---|---|---|---|---|
| robot-expert | 40 % | 55 % | 5 % | **Très haute** (pièges de terrain) |
| discovery | 35 % | 45 % | 20 % | Haute |
| model-based-testing | 45 % | 45 % | 10 % | Haute |
| test-design | 35 % | 50 % | 15 % | Haute |
| automatisation | 55 % | 10 % | 35 % | Haute (locators) |
| coverage | 15 % | 55 % | 30 % | Moyenne |
| failure-analysis | 40 % | 35 % | 25 % | Moyenne |
| knowledge-graph | 50 % | 25 % | 25 % | Faible |
| execution | 70 % | 0 % | 30 % | Faible |
| security | 70 % | 0 % | 30 % | Faible (garder un rappel en clair) |
| global | 15 % | 10 % | 75 % | Faible |
| project-context | 20 % | 0 % | 80 % | Faible |
| mcp-usage | 10 % | 0 % | 90 % | Faible |

### Les 5 groupes les plus précieux

1. **Pièges d'assertion et de données vivantes** (robot-expert) — SERVI pendant l'automatisation et l'analyse d'échec :
   - l'assertion doit pouvoir échouer ;
   - les attentes Browser ;
   - la donnée consommée et la valeur qui dépend du jour ;
   - noReset et l'état de départ connu ;
   - le champ required natif et le bouton Compose déclaré actif mais grisé.
2. **Robustesse des locators** (automatisation, robot-expert) — CODE dans `locator_robustesse` et dans un lint à l'écriture :
   - l'ordre de préférence par plateforme et les interdits ;
   - le bornage aux modales et l'unicité ;
   - « Initialiser Le Test » placé dans chaque test, jamais en Suite Setup.
3. **Jugements de conception** (test-design) — SERVI dans les réponses des outils `…_a_juger` :
   - un test = un objectif ;
   - doublons, synonymes et regroupements.
4. **Méthode MBT** — SERVI pendant le MBT, CODE pour l'algorithme des chemins (`mbt_chemins`) :
   - un écran n'est pas un état métier ;
   - l'issue contraire est toujours étudiée ;
   - les comportements exceptionnels restent des hypothèses ;
   - les signes d'un bug.
5. **Heuristique Discovery** :
   - CODE dans `tap` et `ecran_courant` : priorités d'exploration, navigation ou action sensible, envoi de formulaire en production ;
   - SERVI : cohérence des données, OTP, corrélation écran ↔ exigence.

Le détail section par section sert d'entrée au lot 2 ; il sera recopié dans le ticket de ce lot.

## 4. Lots proposés (dans l'ordre)

### Lot 0 — Mesures rapides, sans changer l'architecture (1 à 2 jours)
- Ne plus copier `atelier_regles/versions/` chez le client : seule la version active, et pas son historique.
- Retirer l'« Exporter (zip) » des règles hors rôle administrateur.
- Ne plus archiver le texte complet des consignes dans `studio/demandes_cursor/*.md` : garder l'identifiant, l'objectif et le compte rendu.
- Exclure `atelier_regles/` de `synchro.py`.
- Filigrane par client dans les textes servis : une variante de formulation, un identifiant discret. Une fuite désigne alors son origine.
- Volet contractuel : licence d'usage non cessible, règles = propriété de l'éditeur.

### Lot 1 — Passer en CODE ce qui est vérifiable (le plus gros gain)
- **Lint Robot à l'écriture** (`write_project_file`, `studio_soumettre_revue`) :
  - Sleep, IF/FOR dans un keyword, `*** Variables ***` ;
  - littéraux de données, `Initialiser Le Test` en Suite Setup ;
  - coordonnées, mélange de bibliothèques ;
  - données bancaires, `#` non échappé, `validationMessage`.
- **Robustesse des locators** : verdict et alternative proposée, sans exposer la grille de préférence.
- **Lint BDD à la validation** : titre métier, Gherkin sans littéral, tags, marqueurs « (à confirmer) », règle du « prêt ».
- **Garde-fous Discovery dans `tap` / `type_text`** : périmètre, envoi en production, saisie hors JDD, ordre `preparer_sms` → `otp`.
- **Pré-classement « environnement »** des échecs dans `parse_robot_output`.
- Chaque règle passée en code est **retirée du texte** : environ 40 % du corpus disparaît des fichiers.

### Lot 2 — Servir le reste au bon moment
- Découper chaque fichier en **fragments** rattachés à un outil ou une étape. La base existe déjà : `regles_par_outil()` dans `atelier/integrations/regles_cursor.py` relie les outils aux règles.
- La réponse d'un outil porte un bloc « consignes pour cette étape » avec seulement les fragments utiles. Exemples :
  - `studio_keywords_a_juger` porte les critères de jugement des synonymes ;
  - l'ouverture d'un brouillon BDD porte la consigne « compléter jusqu'au résultat attendu ».
- Les consignes de `qaflow._consignes` suivent le même chemin.
- Le dépôt client ne garde que l'amorce : global, mcp-usage, security, project-context, au format Cursor et Claude Code.

### Lot 3 — Héberger le cerveau
- Séparer l'atelier en deux paquets :
  - **local** : MCP relais, pilotes Appium et navigateur, fichiers, exécution ;
  - **hébergé** : règles, consignes, lints, algorithmes MBT et de jugement.
- Le MCP local passe de `stdio` à un relais vers une API HTTPS authentifiée, avec une clé par client, révocable.
- Côté hébergé :
  - journal des fragments servis par client ;
  - alerte si le volume est anormal (signe d'une extraction) ;
  - limite de débit.
- Si un client exige une installation chez lui : livrer le cerveau **compilé** (Nuitka ou PyArmor) avec une licence à durée limitée. Protection faible, à réserver à ce cas.

### Lot 4 — Vérifier qu'on n'a rien perdu en qualité
- Parcours de référence : **Accès sans connexion**. On compare les résultats avant et après chaque lot :
  - mêmes questions de l'agent ;
  - mêmes tests générés ;
  - mêmes refus ;
  - mêmes résultats de run.
- Tests unitaires de chaque lint (cas qui passe, cas refusé) et d'un fragment servi par outil.
- Tout pytest vert avant chaque livraison.

## 5. Ce que ça change pour l'utilisateur

- Rien de visible dans QAFlow : mêmes écrans, mêmes demandes à l'agent.
- L'agent reçoit des refus plus précis : le contrôle est fait par l'outil au lieu d'être laissé à sa bonne volonté. **La qualité devrait monter.**
- Il faut une connexion au service hébergé. Le mode hors ligne n'existe qu'avec la version compilée.
- Les **règles propres au client** (ajoutées par sa QA, décisions retenues) restent les siennes : elles forment une couche séparée, stockée dans son projet, que le cerveau ajoute aux tiennes.

## 6. Décisions à prendre avant de lancer

1. **Hébergement** : ton cloud (recommandé), ou installation chez le client avec une version compilée.
2. **Ordre** : Lot 0 tout de suite, puis Lot 1, qui protège le plus tout en améliorant la qualité, puis Lots 2 et 3.
3. **Édition des règles par le client** : aujourd'hui, une règle modifiée dans le projet est gardée (`_personnalisees`). Demain, le client édite seulement sa couche, pas tes règles.
4. **Démo et prospects** : une amorce et un cerveau à droits réduits (lecture seule, quotas).
5. **Contraintes de CLAUDE.md à faire évoluer** :
   - « l'interface écoute 127.0.0.1 uniquement » : le cerveau hébergé serait une deuxième exception, comme le serveur de données (HTTPS, chaque appel authentifié) ;
   - « rétrocompatibilité MCP » : les noms d'outils restent les mêmes, seul leur contenu change ;
   - « réseau d'entreprise » : le proxy du client doit laisser passer l'appel au cerveau.
