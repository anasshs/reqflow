# Module Chatbot

Tester le chatbot intégré à une application mobile. Le principe tient en une phrase : **le QA choisit des inputs,
l'atelier prépare les tests, Appium les exécute, Promptfoo et Python qualifient les résultats.**

Le module est isolé du reste de l'atelier : il n'interroge ni Xray ni Jira, et n'alimente ni la carte ni le MBT.
Écran : QAFlow › Chatbot (`#chatbot`). Code : `atelier/chatbot/`. Tests : `tests/test_chatbot.py`.

## Ce que fait chaque outil

| Outil | Rôle | Où |
|---|---|---|
| Référentiel | une seule table, `conversation_inputs` (SQLite du projet) | `referentiel.py` |
| Robot Framework + Appium | ouvrir le chatbot, envoyer un message par cas, relever la réponse | suite générée, `lib_robot.py` |
| Python | contrôles déterministes : widget attendu, `contient`, `regex` | `campagne.py` |
| Promptfoo | variantes de formulations, critères en langage naturel | `promptfoo.py` |

Aucun moteur d'IA maison : la génération et le jugement en langage naturel sont ceux de Promptfoo.

## Le référentiel

Table `conversation_inputs` : `id`, `intent`, `user_input`, `expected_widget`, `expected_result`, `language`,
`source` (manuel / IA), `status` (à valider / validé). Fichier : `chatbot/chatbot.db` du projet de tests.

- Une formulation proposée par l'IA entre toujours « à valider » : seul le QA la valide.
- Une campagne ne prend que les formulations validées, sauf demande explicite.
- Pas de doublon : la même formulation pour la même intention n'est ajoutée qu'une fois.

**Résultat attendu** (`expected_result`), une ligne par contrôle :

| Ligne | Contrôle | Évalué par |
|---|---|---|
| `contient: bénéficiaire` | le texte du bot contient ce mot (sans casse) | Python |
| `contient pas: erreur` | le texte du bot ne le contient pas | Python |
| `regex: \d+ DH` | expression régulière | Python |
| `égal: …` | texte exact | Python |
| toute autre phrase | critère en langage naturel (« le bot propose de choisir un opérateur ») | Promptfoo, avec un modèle juge |

## Ce que l'IA propose, ce que le QA décide (`propositions.py`)

**Nouvelles formulations.** « Proposer des formulations (agent) » confie la demande à l'agent de l'atelier (Claude Code
ou Cursor, selon le réglage du projet) pour les intentions cochées, sinon toutes. L'agent reçoit les formulations déjà
présentes et les axes sans formulation, et écrit un fichier JSON dans `chatbot/propositions/` ; l'atelier l'importe à la
lecture du référentiel, tout entre « à valider ». Aucun outil MCP n'est ajouté, aucune clé n'est nécessaire.

Axes de couverture (colonne `axe`, facultative) : registre, langue, précision, fautes, limite, hors périmètre.

**Attendus tirés de l'observé.** Après une campagne, l'onglet Résultats propose pour chaque formulation sans attendu ce
que le chatbot a réellement affiché : le widget, et un mot présent dans toutes les réponses écrites de l'intention. Une
ligne dit si le widget est le même que pour les autres formulations de l'intention, ou s'il diffère. Rien n'est écrit
sans « Adopter comme attendu » : adopter fige le comportement observé, y compris un défaut — c'est une décision du QA.

## Une campagne, de la sélection au rapport

1. **Choisir** : une intention, plusieurs, ou tout le référentiel ; une demande saisie à l'instant rejoint le référentiel.
2. **Préparer** (`campagne.creer`) : les cas (`cas.json`), la suite Robot (`suite.robot`), les réglages de lecture.
   Rien n'est exécuté.
3. **Exécuter** : le run passe par la file d'exécution de l'atelier (un seul run à la fois sur le téléphone). Pour chaque
   cas : envoyer le message, attendre une réponse stable, relever le texte du bot, le widget, les boutons proposés et une
   capture d'écran (`resultats.jsonl`, `captures/`).
4. **Qualifier** (`campagne.qualifier`) : un statut par cas.

| Statut | Quand |
|---|---|
| PASS | tous les contrôles définis sont satisfaits |
| FAIL | un contrôle échoue (widget différent, texte attendu absent, critère refusé par Promptfoo) |
| BLOCKED | pas de réponse exploitable : chatbot injoignable, délai dépassé, cas non atteint |
| NEEDS_REVIEW | réponse douteuse, critère en langage naturel pas encore jugé, ou aucun attendu et aucun juge |

Le rapport s'exporte en CSV (base d'un futur export Xray).

## Règles de sécurité du run

- **Le run ne clique jamais dans une réponse** : il s'arrête au widget affiché. Aucune opération n'est engagée
  (le bouton « Confirmer » d'un widget est relevé comme texte, jamais touché). `OTP_MODE=arret`.
- **Données du client** : seuls le texte du bot, l'identifiant du widget et le libellé des boutons sont relevés. Le contenu
  des listes (noms, numéros de compte) n'est pas relevé ; une suite de 6 chiffres ou plus dans un texte du bot est
  masquée. Les captures d'écran, elles, montrent l'écran tel quel : elles restent dans le projet de tests.
- **Pas de mise à jour du graphe** pendant un run chatbot : les écrans d'une conversation portent des données du client.

## Réglages par application : `chatbot/config.yaml`

Rien de propre à une application n'est écrit dans l'atelier. Le projet de tests donne :

| Clé | Rôle |
|---|---|
| `ressources`, `prerequis`, `retour` | ressources Robot du dépôt, keyword qui amène à l'écran d'où le chatbot s'ouvre (connexion comprise), keyword de retour |
| `ouvrir`, `champ`, `envoyer` | locators du bouton du chatbot, du champ de saisie, du bouton d'envoi |
| `nouvelle_conversation`, `confirmer_nouvelle_conversation` | facultatifs : bouton « nouvelle conversation » touché avant chaque message (chaque cas part d'un fil vide), et bouton qui confirme si l'application le demande |
| `conteneur` | identifiant du fil des messages |
| `message_utilisateur`, `texte_bot`, `actions`, `fin_reponse` | identifiants des bulles de l'utilisateur, des textes du bot, des libellés de boutons, de la marque de fin de réponse |
| `ignorer` | identifiants d'enfants du fil qui ne sont pas des widgets (les bulles de texte) |
| `widgets` | identifiant de widget → nom lisible |
| `attente_s` | délai d'attente d'une réponse |
| `promptfoo.fournisseur` | modèle juge et générateur (ex. `anthropic:messages:claude-sonnet-5-5`) ; sa clé reste dans l'environnement |

## Onglet Référentiel

Tout se fait sur place, sans quitter la liste :

- **une formulation** : « Valider » sur sa ligne (un second clic la remet « à valider »), ✎ pour modifier la phrase et
  son attendu dans la ligne (Entrée enregistre, Échap annule), ✕ pour la supprimer ;
- **une intention** : case de l'en-tête pour cocher toutes ses formulations, « Tout valider », « Proposer des
  formulations » (agent de l'atelier, pour cette intention), « ✎ Intention » pour la renommer ou donner un attendu à
  toutes ses formulations (`referentiel.modifier_intention` ; le test Xray de l'intention suit le renommage), ✕ pour
  supprimer l'intention et ses formulations, et une ligne d'ajout en bas de son tableau ;
- **plusieurs** : recherche, filtre par statut, « Tout cocher (affichées) », puis Valider / Supprimer / Variantes ;
  « Proposer pour les intentions cochées » ;
- **nouvelle intention** : la puce « + Nouvelle intention ».

**Widget d'une intention** (`widgets_intentions` de `chatbot/config.yaml`, réglé par « ✎ Intention ») : c'est le widget
attendu par défaut de toutes ses formulations, y compris celles ajoutées ensuite. Une formulation ne s'en écarte que si
le QA lui donne le sien, ou « aucun » (elle n'attend pas de widget). Une campagne contrôle le widget effectif
(`referentiel.widget_effectif`, champ `widget_effectif` de `lister`). Les widgets se choisissent toujours dans une
liste : ceux nommés dans la configuration, ceux des intentions et ceux déjà utilisés (`referentiel.widgets_connus`).
Dans la fenêtre des captures, « appliquer ce widget à toute l'intention » en fait le widget par défaut.

Propositions de l'agent : une intention dont tous les axes sont couverts reçoit quand même des formulations nouvelles.
À l'import, une proposition qui ne diffère d'une formulation existante que par la ponctuation, la casse ou les accents
est écartée (`propositions._essentiel`) ; les nouvelles s'affichent filtrées « à valider ».

## Supervision d'un run (onglet Exécution)

Une vue pour suivre un run en cours : à gauche les intentions (une bulle par intention, avec son nombre de
formulations), au centre l'écran du téléphone en direct (capture adb, rien n'est gardé) et le message en cours, à droite
le verdict par intention, mis à jour à chaque réponse. Un clic sur une intention montre ses formulations, chacune avec
son verdict.

| Verdict | Statut | Quand |
|---|---|---|
| Validé | PASS | les contrôles définis sont satisfaits |
| Non validé | FAIL | un contrôle échoue |
| À qualifier | NEEDS_REVIEW | rien à contrôler, réponse douteuse, ou critère en attente de jugement |
| Bloqué | BLOCKED | pas de réponse exploitable |

Pendant le run, seuls les contrôles déterministes jugent (`campagne.suivi`) ; un critère en langage naturel reste « à
qualifier » jusqu'à la qualification finale. **Exporter (PDF)** : le rapport du run (`rapport.py`), imprimé par le
Chrome ou l'Edge du poste sans fenêtre — aucune bibliothèque PDF. Les captures d'écran n'y figurent pas.

**Relire un échec depuis le graphe** : un clic sur une intention (à gauche ou à droite) ouvre la fenêtre de ses
formulations non validées, à qualifier ou bloquées, chacune avec sa capture d'écran, la réponse du chatbot, la raison
et la règle actuelle ; un clic sur une formulation du détail ouvre la sienne. **Accepter ce comportement** enregistre
dans le référentiel la règle proposée d'après l'observé (le widget affiché, sinon « contient: » le début de la
réponse ; modifiable avant d'enregistrer). À la fermeture, le run est requalifié avec les nouvelles règles, sans
rejouer un message : la formulation ne ressort plus en échec, ni aux prochains runs. Une réponse « incertaine » garde
son verdict pour ce run.

## Qui juge les critères en langage naturel (`jugement.py`)

Réglage `juge` de `chatbot/config.yaml`, modifiable depuis l'écran :

| Valeur | Juge |
|---|---|
| vide (automatique) | Promptfoo s'il a un modèle juge et sa clé ; sinon l'agent de l'atelier |
| `promptfoo` | Promptfoo Community seulement (`promptfoo.fournisseur` + clé dans l'environnement) |
| `agent` | l'agent de l'atelier (Claude Code ou Cursor), sans clé |

Promptfoo Community est gratuit, mais son juge appelle un modèle : il lui faut une clé. L'agent de l'atelier n'en
demande pas. Avec l'agent : à la qualification, UNE demande part avec les réponses à juger ; l'agent termine sa réponse
par un bloc JSON que l'atelier lit (il n'a pas besoin du droit d'écrire un fichier) ; la campagne se requalifie à la
lecture suivante. Une réponse sans jugement lisible est redemandée une fois, puis le cas reste « à qualifier ».

### Une réponse est toujours évaluée

- **Formulation sans aucun attendu** (ni widget, ni résultat) : le juge l'évalue quand même, sur un critère de pertinence
  (`jugement.PERTINENCE` : la réponse traite la demande, sans être hors sujet ni un message d'erreur). La ligne porte
  `sans_attendu`. Réglage `pertinence_sans_attendu: false` pour revenir à « aucun attendu défini : à relire ». Sans juge
  sur le poste, rien n'est inventé : la réponse reste à relire.
- **Attendu défini ou adopté après le run** : la qualification relit l'attendu et le statut actuels du référentiel
  (`campagne._attendus_a_jour`) ; pas besoin de rejouer le message. Un jugement de l'agent sur un critère qui n'est plus
  celui du cas est laissé de côté.
- **Formulation encore « à valider »** : sa réponse est jugée comme les autres (la validation porte sur la formulation,
  pas sur la réponse).

## Publier un run dans Xray (`xray.py`)

Le module reste isolé de Xray : rien n'y est lu, et rien n'y est écrit sans le bouton **Publier dans Xray** de l'onglet
Résultats (un aperçu s'affiche avant tout envoi). Le référentiel Xray ne grossit pas avec les formulations :

| Dans l'atelier | Dans Xray |
|---|---|
| une intention | UN test, créé une fois (`Chatbot · <intention>`, rangé dans `xray.dossier`) ou rattaché à un test existant (`xray.lier`) |
| un run (campagne qualifiée) | UNE Test Execution ; republier le même run met à jour la même, rejouer la campagne en crée une nouvelle |
| les formulations | rien de permanent : listées dans le commentaire du résultat, détail complet dans un classeur Excel joint |
| une formulation en échec (non validée, bloquée) | sa capture d'écran, jointe au résultat de son intention (toutes les captures des échecs s'y cumulent) |

**Test Plan** (`xray.plan`) : chaque Test Execution publiée est rattachée au plan réglé, et les tests des intentions y
sont ajoutés (`xray._au_plan`). Le bouton « Plan Xray : … ✎ » du run (onglets Exécution et Résultats) le change : une
clé pour un plan existant (vérifiée dans Xray), un nom pour en créer un, vide pour ne plus rattacher ; l'exécution déjà
publiée de la campagne affichée est rattachée au passage (`xray.regler_plan`, `xray.rattacher`).

Statut du test = pire verdict de ses formulations (non validé, puis bloqué, puis à qualifier, puis validé), traduit par
`xray.statuts` de `chatbot/config.yaml` (défaut : PASSED, FAILED, FAILED pour bloqué, EXECUTING pour « à qualifier ») ;
un statut absent du projet Xray retombe sur le défaut. Les clés des tests sont gardées dans `xray.tests`
(intention -> clé) dès leur création, l'exécution dans `campagne.json` : une publication interrompue se reprend sans
doublon ; les preuves ne sont jointes qu'une fois par qualification, et une requalification remplace les précédentes.
Si Jira est branché sur le poste : la Test Execution passe « En exécution » à l'ouverture de la publication puis
« Terminé » à la fin (`xray.transitions`, noms de transition ou de statut du workflow ; laissée en exécution si un
résultat est en erreur), et le rapport PDF du run lui est joint. Le classeur est écrit sans dépendance
(`classeur.py`, bibliothèque standard). Les réponses du chatbot et les captures d'écran des échecs partent dans Xray :
à ne publier que si c'est acceptable.

## Promptfoo

- **Installation** : faite au démarrage de l'atelier par le lanceur (`lanceur.etape_promptfoo` : `npm install -g
  promptfoo@0.126.0` s'il manque et si npm est là ; jamais bloquant). À la main : même commande, ou `PROMPTFOO_CLI`. L'atelier n'utilise jamais `npx` de
  lui-même : il téléchargerait le paquet sans décision de personne.
- **Qualification** : `promptfoo eval`. Le fournisseur est un script de **rejeu** (`fournisseur_rejeu.py`, écrit dans la
  campagne) qui rend la réponse réellement donnée par le chatbot sur le téléphone. Promptfoo qualifie donc des réponses
  déjà collectées. Télémétrie, partage et mise à jour automatique sont désactivés.
- **Variantes** : `promptfoo generate dataset` à partir des inputs choisis. Demande un modèle et sa clé.
- **Sans Promptfoo** : les contrôles déterministes fonctionnent ; les critères en langage naturel passent en
  NEEDS_REVIEW avec la raison.

**Vérifié avec Promptfoo 0.126.0** : `promptfoo eval` avec le fournisseur de rejeu et la lecture du fichier de résultats
(campagne réelle, contrôles déterministes) ; les options de `eval` et de `generate dataset` existent dans l'aide de
l'outil. `--no-write` évite de copier les réponses dans le dossier personnel de Promptfoo.

**Pas encore exécuté** : la génération de variantes et les critères en langage naturel, qui demandent un modèle et sa
clé (`promptfoo.fournisseur` dans `chatbot/config.yaml`, clé dans l'environnement).

## Hors du MVP

- Scénarios multi-tours (poursuivre le parcours après le widget).
- Export vers Xray.
- iOS.
