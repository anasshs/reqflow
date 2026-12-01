# Moteur de connaissance applicative et d'apprentissage contrôlé

Cahier des charges — évolution de QA Flow. Version 1.0 du 2026-11-28, ajustée le même jour ; développement démarré
(incrément 1, § 14 ; incrément 2, § 15 ; incrément 3, § 16 ; incrément 4, § 17 ; incrément 5, § 18 ; incrément 6, § 19).

## 1. Objectif

L'IA comprend progressivement chaque application, exploite les connaissances déjà disponibles et réduit les
interventions humaines en Discovery, MBT, génération BDD et automatisation Robot Framework. Sans nouvel agent ni
nouveau module métier : on fait mieux circuler l'information entre les composants existants.

**Principe directeur : l'IA propose, l'automaticien valide.** Chaque connaissance a une origine, un statut, une preuve
lorsqu'elle existe et un contexte de validité. Aucune hypothèse n'est présentée comme un comportement vérifié.

**Utilisé par des personnes : simple, orienté objectif.** Un seul fil conducteur par application :

1. **Décrire** l'application (facultatif, à tout moment) : écrans attendus, données de référence, règles, technique.
2. **Confronter** après chaque Discovery ou run : confirmé, nouveau, contredit.
3. **Fiabiliser** les tests : généré, exécuté, fiabilisé.

## 2. Qualification des connaissances

Quatre champs indépendants (ajustement de la v1.0 : « Attendu » dit d'où vient une connaissance, pas quelle preuve
on en a ; une connaissance attendue puis prouvée garde son origine) :

| Champ | Valeurs |
|---|---|
| Provenance | déclarée (profil, US, règle) · observée (Discovery, run) · déduite (IA, MBT) |
| Niveau de preuve | aucune · observée · prouvée (rejouée avec succès dans un contexte défini) |
| Confrontation | non évaluée · confirmée · contredite |
| Validité | actuelle · à reprouver · obsolète |

Preuve technique et conformité fonctionnelle ne se confondent pas : un comportement peut être prouvé et contredire
une règle attendue.

**Preuve** : application, module, version et build, plateforme et environnement, parcours et action, état initial,
résultat attendu et observé, capture, DOM ou hiérarchie, locator, identifiant de session ou de run, nombre de
répétitions réussies.

**Fiabilisé** : scénario cohérent, préconditions, actions et assertions validées, aucune dépendance à du seulement
déduit, stabilité (N runs réels réussis d'affilée depuis la dernière modification — réglage du projet
`runs_fiabilisation`, 1 par défaut, décision de l'utilisateur du 2026-11-29) et validation humaine. L'invariant 5
(3 exécutions stables) reste celui des corrections de test. Un test qui dépend
encore d'une connaissance déduite reste « à confirmer ».

## 3. Profil applicatif

Extension de la fiche application (`app.yaml`, clé `profil`) — pas de dépôt indépendant. Accessible depuis la page
« Connaissance de l'application » ; proposé à la création d'une application, jamais obligatoire. L'utilisateur ne
manipule pas de YAML : formulaire, et import d'un fichier (YAML aujourd'hui, Excel ensuite).

- **Fonctionnel** : glossaire, modules, écrans attendus (nom métier, URL ou activité, titre), parcours, règles
  métier, messages d'erreur, textes attendus.
- **Données de référence** : comptes et valeurs de test à utiliser, références au coffre pour les secrets. Elles
  disent **quoi utiliser**, elles ne bloquent rien (ajustement : en recette on qualifie, paiements et transactions
  compris).
- **Garde-fous par environnement** : en recette, aucune restriction par défaut ; la protection reste là où elle a un
  sens (production, site réel qui n'est pas une recette). Une action n'est jamais bloquée sur un simple mot de son
  libellé.
- **Technique** : technologie du front, conventions de locators, application monopage, iframes, chargements
  asynchrones, endpoints utiles.
- **Documents** : spécifications, US, PDF, captures — lus par l'agent, jamais recopiés.

Destinations (aucun référentiel dupliqué) : écrans → `app_map/` ; données → référentiel Discovery (secrets au coffre) ;
garde-fous → liste rouge et cadrage des parcours ; règles et messages → MBT et exigences ; relations → Knowledge
Graph ; technique → fiche application et contexte des agents. Ce qui vient du profil porte la provenance « déclarée ».

## 4. Knowledge Graph et confrontation

Le Knowledge Graph existant reste le référentiel central (pas de second graphe). À chaque Discovery ou exécution :

- **attendu et observé** → confirmé ; les deux sont gardés (déclaration et preuve) ;
- **observé, inconnu du profil** → nouveau : nom métier proposé, rapprochement suggéré, validation si besoin ;
- **contradiction** → les deux sont gardés, confrontation « contredite », alerte à examiner. Jamais d'écrasement.
  Une contradiction métier produit une **proposition** d'anomalie que l'automaticien transmet ou non (aucune création
  automatique dans Jira).

Le recalibrage continue de classer les écrans (Observé / Identifié / À vérifier / Hors périmètre) sans suppression.

**Versions** : version fonctionnelle et build. Une connaissance prouvée sur une version n'est pas prouvée sur la
suivante, mais seules les connaissances **impactées** (release notes, modules, écrans, locators, parcours) passent
« à reprouver ».

## 5. Contexte applicatif dynamique (RAG)

Les outils MCP existants fournissent, au début de chaque tâche, l'extrait utile, avec son statut — jamais toute la
connaissance, jamais un nouvel outil.

| Activité | Extrait |
|---|---|
| Discovery | écrans attendus, parcours, garde-fous, données de référence, textes attendus |
| MBT | règles métier, conditions, comportements prouvés, hypothèses, contradictions |
| Test Design | US, exigences, parcours existants, couverture |
| Automatisation | conventions techniques, locators prouvés, keywords existants, données |
| Maintenance | changements récents, connaissances à reprouver, contradictions |
| Analyse des échecs | historique, erreurs connues |

Deux hiérarchies de confiance (ajustement) :

- **fonctionnel** : règle validée > observé et prouvé récent > observé ancien > déclaré > déduit ; contredit jamais
  utilisé comme vérité actuelle ;
- **technique** (locators, comportement de la page, attentes) : prouvé récent > observé > déclaré > déduit.

## 6. Apprentissage contrôlé

Chaque activité propose ses mises à jour (écran observé, donnée, relation, locator, transition, particularité
technique) avec provenance et statut ; rien ne modifie silencieusement une règle ou une connaissance validée.

- **Connaissance applicative** (propre à une application) : apprise progressivement, tracée, réversible.
- **Règles du moteur** (reconnaissance d'écran, parcours, BDD, locators, Robot) : une anomalie suggère une
  amélioration, qui est proposée, testée et validée avant intégration. Jamais de modification automatique.

## 7. Vérification des hypothèses MBT

Une hypothèse (« le retour arrière conserve le panier ») se vérifie par une exploration contrôlée intégrée aux
workflows Discovery et exécution existants : observée → elle devient observée ; répétée avec succès → prouvée.
Opérations sensibles : selon les garde-fous de l'environnement.

## 8. Mesure

| KPI | Objectif |
|---|---|
| Interventions humaines par parcours | dépendance à l'automaticien |
| Questions de clarification | manque de contexte |
| Hypothèses utilisées | dépendance au non vérifié |
| Contradictions détectées | écarts attendu / observé |
| Tests fiabilisés dès la première génération | qualité de génération |
| Corrections Robot | qualité de l'automatisation |
| Réutilisation des locators prouvés | capitalisation |
| Temps de validation humaine | effort réel |
| Réussite stable sur plusieurs runs | fiabilité |

**Intervention humaine** (définition pour la mesure) : réponse à une question de l'agent, décision de keyword,
renommage d'écran, autorisation, correction de donnée. Une correction du moteur se compte à part.

**Benchmark** : avec et sans profil, mêmes application, version, environnement, parcours, données. Références :
« Ajout d'un produit au panier » et « website_Link_footer » (Factorify, référence ≈ 10 interventions par parcours le
2026-11-28). Applications de démonstration maîtrisées et applications fictives versionnées en priorité.

## 9. Architecture cible

| Existant | Évolution |
|---|---|
| Fiche application (`app.yaml`) | profil applicatif |
| Discovery | exploite le profil, enrichit la connaissance |
| `app_map` | statuts, preuves, versions des écrans et locators |
| Données Discovery | données de référence |
| Liste rouge | garde-fous par environnement |
| MBT | hypothèses et vérification des transitions |
| BDD | traçabilité des connaissances utilisées |
| Knowledge Graph | confrontation attendu / observé / déduit |
| MCP existants | contexte applicatif pertinent |
| Robot Framework | réutilisation des connaissances prouvées |
| Analyse des échecs | historique et contradictions |

## 10. Règles de conception (obligatoires)

1. Pas de nouveau Knowledge Graph. 2. Pas de dépôt applicatif indépendant. 3. Pas d'agent par application. 4. Pas de
multiplication des MCP. 5. Pas de duplication des documents et connaissances. 6. Une hypothèse n'est jamais un
comportement observé. 7. Une première exécution réussie n'est pas une preuve de fiabilité. 8. Une observation
contradictoire n'écrase jamais une connaissance attendue. 9. Une nouvelle version n'invalide pas tout. 10. Le moteur ne
se modifie jamais automatiquement. 11. Aucun secret dans le profil ni dans un dépôt. 12. Aucun YAML à manipuler par
l'utilisateur. 13. Pas de nouvel écran si une interface existante suffit. 14. En recette, aucun blocage d'action :
les garde-fous sont réglés par environnement.

## 11. Décisions retenues

| Sujet | Décision |
|---|---|
| Format du profil | YAML interne ; formulaire et import (YAML, puis Excel) |
| Stockage | clé `profil` de la fiche application |
| Référentiel central | Knowledge Graph existant |
| Versions | build technique et version fonctionnelle |
| Contradictions | automaticien (technique), PO (métier) via une proposition d'anomalie |
| Hypothèses MBT | vérifiées dans les workflows Discovery et exécution existants |
| RAG | enrichissement des MCP existants |
| Apprentissage | progressif, traçable, contrôlé |
| Moteur | validation et tests obligatoires avant intégration |

## 12. Audit de l'existant (phase 0)

| Besoin | Existant | Partiel | Manquant | Évolution |
|---|---|---|---|---|
| Fiche application | `app.yaml` (cibles, dépôts, liste rouge, build) | | profil | clé `profil` |
| Écrans attendus et noms métier | nom, module, alias des écrans de la carte | renommage à la main | écrans déclarés | nommage d'après le profil à l'observation |
| Provenance / statut | MBT (observé, déduit, à valider), relations déclarées / validées du Knowledge Graph, recalibrage | carte (source des transitions) | statut sur les écrans observés vs attendus | confrontation attendu / observé |
| Preuve | fil de session, traces, captures, sessions de l'agent, résultats de runs | | preuve structurée par connaissance | incrément 2 |
| Versions | build enregistré à chaque observation, builds successifs d'une release, analyse d'impact | | « à reprouver » | incrément 3 |
| Données de test | référentiel Discovery, profils, coffre, jeux `data/jdd` | priorité des valeurs (incident de l'e-mail) | données de référence déclarées | profil → référentiel |
| Garde-fous | liste rouge, actions autorisées par parcours et application, agent sensible par environnement | | « recette sans restriction » simple | incrément 2 |
| Règles métier | conditions MBT, exigences Jira | | règles déclarées hors US | profil → contexte MBT |
| RAG | cadrage du parcours (`discovery_parcours_cadre`), consigne MBT, plan d'automatisation | | extraits du profil | extraits par tâche |
| Niveaux de test | généré / exécuté / validé QA, invariant 5 | | « fiabilisé » calculé | incrément 2 |
| Hypothèses MBT | points à confirmer, décision Oui / Non | | rejeu contrôlé | incrément 3 |
| KPI | questions de l'agent, demandes, runs | | indicateurs consolidés | incrément 3 |

## 13. Plan de réalisation

0. Audit (§ 12) — fait.
1. Statuts et traçabilité.
2. Profil applicatif.
3. Confrontation et versions.
4. Contexte dynamique.
5. Apprentissage et mesure.

Réalisé par incréments utilisables, chacun dans le fil conducteur.

## 14. Incrément 1 (fait)

Objectif : que l'agent ne parte plus de zéro, et que l'utilisateur voie ce qui est confirmé, nouveau ou contredit.

- **Profil** (clé `profil` de la fiche) : écrans attendus (nom métier, URL ou activité, titre, module), données de
  référence, règles métier, notes techniques ; formulaire et import YAML.
- **Nommage à l'observation** : un écran observé dont l'URL (ou l'activité) correspond à un écran attendu prend son nom
  métier et son module, provenance « profil » — plus de renommage à la main.
- **Données de référence** → valeurs du référentiel Discovery (ce que l'agent saisit par défaut).
- **Confrontation des écrans** : confirmé / attendu non vu / nouveau / contredit (même adresse, titre différent).
- **RAG** : extrait du profil dans le cadrage du parcours lu par l'agent et dans la consigne de l'analyse MBT.
- **Page « Connaissance de l'application »** dans QAFlow : Décrire → Confronter → Fiabiliser (le troisième volet
  reprend l'état des tests existant).

## 15. Incrément 2 (fait)

Objectif : que la connaissance déclarée serve au graphe et au MBT, et que l'agent n'en reçoive que ce qui concerne son
parcours.

- **Règles rattachées** : une règle est `{texte, cible}`, la cible étant un écran ou un module du profil (vide : toute
  l'application). Dans le formulaire, « Panier : l'e-mail est obligatoire » rattache la règle ; un « : » ordinaire
  garde la phrase entière.
- **Knowledge Graph** (`connaissance._depuis_profil`, juste après la carte) : un écran attendu observé reçoit sa
  déclaration et le résultat de la confrontation, sans rien écraser ; un écran attendu non vu devient un nœud
  « déclaré », « à valider » ; chaque règle devient un nœud `regle` (déclaré, à valider) qui « concerne » son écran,
  son module ou l'application.
- **MBT** : les règles qui concernent un écran du modèle (ou son module) deviennent des conditions attendues,
  provenance « déclaré », validation « à valider », source « profil de l'application ».
- **RAG filtré** (`profil.extrait(tache, parcours=…)`, appelé par `cadre_agent`) : seulement les écrans du parcours
  (observés ou cités dans son cadre), leurs modules, leurs règles et les règles générales. Ce qui reste à vérifier vient
  en tête (contradictions, écrans non vus). Un module maîtrisé, dont tous les écrans attendus sont confirmés, n'est
  donné que par ses noms.
- **Réponses par le profil** : une question du MBT dont la réponse est écrite dans le profil est tranchée d'office
  (« validé par profil de l'application ») ; « Oui, c'est la règle » ajoute la réponse aux règles du profil, rattachée à
  l'écran de départ. Une règle ne sait dire que « oui » : un « Non » se clique dans le MBT et reste gardé.

## 16. Incrément 3 (fait)

Objectif : savoir quels tests sont fiables, et mesurer ce que la connaissance épargne.

- **Niveau d'un test** (`maintenance.niveau`) : conçu → généré → exécuté → **fiabilisé** = 3 runs réels réussis
  d'affilée depuis la dernière modification du test et de ses pages (`robot.historique_resultats`,
  `maintenance.reussites_stables`), scénario BDD et suite validés par un humain. Ce qui manque est dit en clair.
- **Indicateurs** (`qaflow.mesure_connaissance`, rien d'estimé) : interventions humaines (décisions MBT, réponses à
  l'agent), questions MBT tranchées par le profil, questions en attente par parcours, contradictions.
- **L'agent cite, la règle valide** : une proposition MBT qui découle d'une règle du profil porte `regle_profil` (texte
  exact) ; elle est validée par cette règle, sans question. Une citation inventée reste à valider. La consigne de
  l'analyse MBT ne reçoit que les règles du parcours et interdit de redemander ce qu'une règle affirme.
- **Page Connaissance › Fiabiliser** : Générés / Exécutés / Fiabilisés, tests à fiabiliser avec leur manque, et ce que
  la connaissance épargne.

## 17. Incrément 4 (fait)

Objectif : qu'une réponse donnée une fois ne soit plus jamais redemandée, et qu'une contradiction débouche sur une
décision.

- **« Non » retenu** : « Non » sur une question du MBT rejette l'élément ET ajoute « Non : … » aux règles du profil,
  rattachée à l'écran. La même question est rejetée d'office ailleurs, avec la règle pour motif. Un rejet n'est plus
  compté comme une question en attente.
- **L'agent cite sur l'existant** : `citations` [{element, regle_profil, sens: confirme | contredit}] ; la règle citée
  (texte exact) valide ou rejette un élément déjà au modèle. Une décision du QA n'est jamais changée ; une citation
  inventée ne fait rien. Après chaque dépôt, les questions que le profil tranche déjà sont tranchées.
- **Contradiction → décision** (page Connaissance › Confronter) : « Proposer une anomalie » copie une anomalie rédigée
  (où, attendu, observé, à qualifier), jamais créée dans Jira ; « Le profil est à corriger » reprend l'observation.

## 18. Incrément 5 (fait)

Objectif : une nouvelle version n'invalide que ce qu'elle touche.

- **À reprouver** (`maintenance.a_reprouver`) : un écran dont la carte a relevé un changement de build (structure ou
  identifiants) rend « à reprouver » les seuls tests qui passent par lui (analyse d'impact du Knowledge Graph, liens
  fiables). Le changement compte comme une modification du test : il faut de nouveau un run réel réussi (exécuté), puis
  3 d'affilée (fiabilisé). Les autres tests gardent leur niveau. Aucun graphe n'est construit tant qu'aucun écran n'a
  changé de build.
- **Page Connaissance › Fiabiliser** : compteur « À reprouver (nouveau build) » et, en tête des tests à fiabiliser,
  l'écran et le build qui demandent la nouvelle preuve.
- **Runs pour fiabiliser réglables** (Gouvernance › seuils › `runs_fiabilisation`, 1 à 10, 1 par défaut, changement
  tracé) : réglé depuis la page Connaissance. Un succès suffit tant que le test et ses pages ne changent pas ; chaque
  test à fiabiliser montre sa progression (« réussi 1/N ») et le bouton qui lance les runs manquants.

## 19. Incrément 6 (fait) : ce que la fiabilisation rapporte

- **Analyse des échecs** (`echecs._prouve_avant`, `hypotheses(…, {"prouve"})`) : l'échec d'un test qui était fiabilisé
  (N réussites réelles d'affilée, test et pages inchangés depuis) est classé d'office « défaut probable de
  l'application », même si son élément est introuvable ; une panne de réseau ou d'environnement reste en tête. La
  proposition d'anomalie suit (sévérité suggérée « Majeure »).
- **Automatisation** (`maintenance.prouves`, outil MCP `studio_socle`) : keywords et locators utilisés par des tests
  fiabilisés portent « prouve » et viennent en tête ; la convention demande à l'agent de les réutiliser en priorité.
- **Clé Xray** : des identifiants Xray présents sur le poste ne rendent Xray « utilisé » que si le projet actif y est
  lié (`xray_projet` ou `xray_url`) ; sinon la clé absente ne bloque pas la validation d'un script.
- **Ne jamais casser un autre test** (règle de l'agent `automatisation.mdc`, consigne d'automatisation) : un fichier
  partagé (suite, page, locators, socle) se modifie en connaissant ses autres utilisateurs ; après l'écriture,
  `studio_generer_depuis_bdd` rend « tests_impactes » (`maintenance.tests_impactes` : autres tests qui partagent un
  fichier et dont le dernier run précède la modification) ; l'agent les rejoue. Notification : la fin de demande les
  signale dans le compte rendu (jamais bloquant) et l'écran de l'agent les affiche avec « Rejouer sans écran / avec
  écran ». Aucun nouvel outil MCP.
- **Écran de l'agent** : chaque test de la demande avec son état à jour (à automatiser, automatisé · vérifié,
  fiabilisé…), ses derniers runs et « Rejouer » (choix sans écran / avec écran, variable `${HEADLESS}` des suites web).
- **Questions de l'agent** : une phrase courte en termes métier ; la proposition mise en avant (« Oui, fais-le » /
  « Non, je précise ») ; les détails techniques repliés. Une question trop longue garde sa première phrase, le reste
  passe au contexte.

## 20. Proposition à arrêter : format de la connaissance et contexte de l'agent

### 20.1 Une unité de saisie : le fait, rattaché à un écran, rangé par module

| Notion | Rôle | Pourquoi |
|---|---|---|
| **Module** | unité de propriété : une équipe connaît un module, la maîtrise se mesure par module | c'est là qu'on saisit et qu'on relit |
| **Écran** | ancre de chaque fait : là où l'agent se trouve quand il en a besoin | c'est là qu'on le sert |
| **Parcours** | unité de travail : il **sélectionne** les faits de ses écrans, il n'en possède aucun | une règle du panier sert à tous les parcours qui y passent |

Format unique, une ligne par fait (formulaire, import Excel ou CSV, et réponses captées pendant le travail) :

| Module | Écran | Type | Énoncé | Repère / adresse | Source |
|---|---|---|---|---|---|
| Panier | Panier | règle | Checkout n'est proposé que si le panier contient au moins un produit. | | PO |
| Panier | Panier | écran | Panier | /cart · « Shopping cart » | profil |
| Panier | Panier vide | réponse | Non : je touche « Checkout » | | MBT (QA) |
| Panier | | donnée | EMAIL = client.test@example.com | | profil |
| Panier | Paiement carte | technique | Paiement dans une iframe Stripe | | automaticien |

Types : écran attendu, règle, réponse (oui / non à une question), message attendu, donnée de référence, technique.

### 20.2 Les moyens d'alimenter, du plus productif au moins productif

1. **Capter pendant le travail** (zéro saisie) : les réponses du QA deviennent des faits de l'écran. Fait pour le MBT
   (Oui / Non) ; **à faire** pour les questions de l'agent (« retenir comme règle de cet écran », coché par défaut).
2. **Extraire l'existant** : US, spécifications, tests Xray → l'agent propose des lignes « proposé » ; le QA valide par
   module, en lot.
3. **Saisir ou importer par module** : le tableau ci-dessus (Excel), une vue par module dans la page Connaissance au
   lieu de quatre sections séparées.

### 20.3 Quoi donner à l'agent, et quand

Principe : **ce qui change sa prochaine décision, au moment où il la prend, avec son statut** ; ce qui reste à
vérifier d'abord ; d'un module maîtrisé, les noms seulement ; jamais un secret.

| Moment | L'agent reçoit | Aujourd'hui |
|---|---|---|
| Cadrage d'un parcours | écrans du parcours (nom, repère), données de référence, garde-fous, technique des modules traversés | fait (filtré par parcours) |
| **Arrivée sur un écran** | les faits de CET écran : règles, messages attendus, réponses, ce qui reste à vérifier | **à faire** : le levier principal (petit, juste à temps) |
| Analyse MBT | règles et réponses des écrans du modèle, contradictions | fait |
| Automatisation | technique, keywords et locators prouvés, données, messages attendus (assertions) | en partie : prouvés faits, technique et messages **non branchés** |
| Analyse d'un échec | changements depuis la dernière réussite, contradictions, preuve | en partie (test fiabilisé) |

Mesure pour régler : nombre de questions par parcours, et part des questions **dont la réponse était déjà dans la
connaissance** (cible : zéro).

## 21. Règles → vérifications → scénarios → preuves (fait)

Décisions du 2026-11-29 : type et statut séparés ; écart indépendant des statuts ; découpe des règles en vérifications
élémentaires ; PROUVÉ calculé. Aucune nouvelle interface de gestion des règles, aucun nouvel outil MCP.

- **Format** (profil, `app.yaml`) : une règle = {id, texte d'origine (jamais réécrit), module, écran (facultatif : une règle
  transversale reste au module), type (règle, comportement, message, donnée, technique), statut (attendu, observé,
  supposé), source, élément}. Les règles de l'ancien format sont reprises sans perte.
- **Règles déjà là** : les règles textuelles du Knowledge Graph (critères d'US = attendu, messages vus en Discovery =
  observé, propositions d'agent = supposé) sont affichées telles quelles, jamais copiées.
- **Vérifications** : rangées une seule fois, sous leur règle (`profil.verifications`), jamais dans chaque modèle MBT.
  « Observé » exige une preuve citée ; sinon « supposé ». Liens vers les scénarios BDD.
- **PROUVÉ** : une vérification est prouvée quand un scénario qui lui est lié est fiabilisé ; une règle, quand toutes
  ses vérifications le sont.
- **Page Connaissance › Règles, observations et preuves** : le tableau (Module, Écran, Type, Énoncé, Statut,
  Vérifications), filtres et recherche, vérifications dépliables avec leurs preuves et scénarios (lier un scénario),
  ajout d'une ligne, import .csv / .xlsx au même format. Écarts en tête.
- **Rapprochement** : la demande MBT existante reçoit les règles du parcours avec leur identifiant ; l'agent les découpe
  et les rapproche (`mbt_deposer_propositions` › « verifications »), son compte rendu a un bloc **Rapprochement**.
  L'onglet MBT n'a qu'une ligne de plus (écarts, à vérifier, à découper → voir dans Connaissance).

## 22. Retour d'expérience (2026-11-29) : SauceDemo et ParaBank

Deux applications de démonstration, règles d'un cahier importées « attendu », un parcours métier chacune.
ParaBank : de 0 à 56 vérifications observées sur 57 (preuve citée), 0 écart, en 4 demandes à l'agent et 2 réponses du
QA ; la découverte a corrigé le cahier (SSN obligatoire). Rien de prouvé sans test exécuté : la frontière a tenu.

| Leçon | Conséquence |
|---|---|
| La découpe n'est bonne que si la consigne dit comment (une vérification = une chose constatable, exemple, données) | consigne de rapprochement resserrée ; la nouvelle découpe remplace l'ancienne |
| L'observation reste dans les comptes rendus au lieu d'être une donnée | fait (chantier n° 1) : l'exploration reçoit les identifiants [règle | vérification] et dépose chaque constat sur sa vérification (`mbt_deposer_propositions`, statut, preuve, écart — `profil.observer_verification`), sans toucher à la découpe ; l'analyse MBT reçoit aussi les comptes rendus des sessions |
| Un parcours = un objectif métier ; les cas d'erreur sont des variantes | « Explorer ce qui reste à vérifier » sur le même parcours, objectif construit depuis la connaissance |
| Une capture douteuse (titre deviné, message collé à son voisin) ne vaut pas contradiction | titre non capté = « à vérifier » ; message nettoyé de ses voisins |
| Les sources se répètent (cahier, Discovery, agent) | règle proposée rattachée à la règle du cahier (équivalence évidente ou posée par l'agent) |
| L'agent ne peut pas poser l'état initial du modèle | à corriger : un point de départ confirmé par le QA le pose |
| Le masquage des secrets masque aussi des messages de l'application (« Password is required. ») | à revoir avec l'automaticien : masquer les valeurs, pas le mot |
| Limites d'outil de session web : liste déroulante, lecture de texte | à ajouter aux outils de session existants |
| Questions courtes, toast d'avancement, zone en mise à jour | adoptés |

## 23. Suite de l'exercice (2026-11-29) : leçons et limites

Ce qui a été appris en faisant tourner SauceDemo et ParaBank jusqu'au bout, au-delà de la section 22.

### 23.1 Leçons mises en pratique

| Leçon | Mise en pratique |
|---|---|
| Une donnée générée n'est pas une constante : un identifiant figé fait échouer le 2e compte créé | `{{gen:CLE}}` dans le jeu ; `Valeurs Fraiches` renouvelle la valeur avant chaque test (`generation/jeux_robot.py`) |
| Une suite qui dépend du `--variablefile` de l'atelier ne tourne ni dans Visual Studio ni sur GitLab | le loader `resources/variables/jeux_de_donnees.py`, écrit dans chaque projet généré ; secrets et `JDD_ENV` en variables d'environnement |
| Une attente humaine ne doit pas consommer le délai de l'agent (arrêt à 900 s pendant une confirmation) | l'attente de confirmation ne compte pas dans le délai ; une attente périmée s'efface (`discovery/sessions_discovery.py`) |
| Un parcours a une seule identité : MBT rattaché à `parcours:…`, page à `PU-…` | le périmètre suit le nœud du graphe en plus de l'identifiant (`generation/perimetre.py`) |
| L'état d'un test vient des suites présentes dans le dépôt, pas d'une déclaration de technologie | tableau d'automatisation : état, dernier run, Rejouer, Demande de maintenance |
| Un changement de code Python demande un redémarrage de l'atelier ; un rechargement de page ne suffit pas | à vérifier avant chaque constat de session |
| Un projet généré doit s'installer seul | `requirements.txt` (versions épinglées) et `.gitlab-ci.yml` générés avec la suite (`generation/projet_robot.py`) |

### 23.2 Limites actuelles

- **Hors atelier, `{{requete:…}}` et `{{api:…}}` ne se résolvent pas.** Un jeu qui dépend d'une base ou d'une API ne tourne pas depuis Visual Studio ou GitLab.
- **`{{requete}}` et `{{api}}` hors atelier : avertissement explicite** (valeur vide, « à lancer depuis l'atelier »), plus de texte brut.
- **Les valeurs `{{gen}}` hors atelier n'ont pas le motif du référentiel.** Le loader produit `qa_xxxxxxxx`, sans lire la règle de la variable.
- **Régénérer une suite existante ne réécrit pas son en-tête.** La génération ajoute les tests mais ne met pas à jour les `Library` / `Variables` d'une suite déjà présente : il faut la remplacer.
- **Reprise d'une demande échouée : fait** (bouton « Reprendre » sur l'écran de l'agent, route `/api/automatisation/reprendre/{id}`) : la nouvelle demande reçoit où la précédente s'est arrêtée et les réponses déjà données. Non vérifiée en vrai sur une demande échouée.
- **Changer d'agent pendant une demande en cours n'est pas testé.** Les tests couvrent les libellés et le mode d'envoi.
- **« IA interne » ne peut pas être un agent** : le fournisseur interne ne fait qu'un appel de modèle, sans boucle d'outils MCP.
- **Un run GitLab n'est pas vérifié** : pas d'accès à l'instance.
- **Le masquage des secrets efface aussi des messages de l'application** (« Password is required. »). Décision à prendre avec l'automaticien : masquer la valeur, pas le message.

### 23.3 Versionnement de la connaissance (2026-11-29)

- Une connaissance se fige par version de l'application (`connaissance/versions/<application>.json`, versionné avec le projet) : `intelligence/connaissance_version.py`.
- Une release (version et Release Note) propose les règles à revérifier : celles dont le texte recoupe une de ses évolutions (Jaccard ≥ 0,34). C'est une proposition ; seul le QA la confirme. Une règle confirmée reste « à revérifier » pour la version concernée jusqu'à ce qu'elle soit levée.
- Écran Connaissance, étape 4 « Versions et releases » : figer, proposer depuis une release, confirmer, lever.
- Limite : le rapprochement release ↔ règles repose sur les mots communs, pas sur le graphe ; une évolution sans mots communs avec une règle n'est pas proposée. À confirmer sur une vraie release.

### 23.4 Validation d'un BDD : question de keyword (2026-11-29)

- La question « Reprendre le keyword existant / Nouveau keyword » s'affichait dans une carte imbriquée, avec une mise en page qui changeait, et une validation qui ne reprenait pas après la dernière décision.
- Corrigé : la question reste sous le bouton, pleine largeur, et la validation reprend d'elle-même après la dernière décision. Non reproduit en navigateur (il faut cliquer « Garder » sur un cas, ce qui modifie les données) : à vérifier par l'automaticien.

### 23.5 Ce qui reste ouvert

- Décision du QA : le masquage des secrets qui efface des messages de l'application.
- Run réel de la suite régénérée (DC-d840c077) : le dry-run passe (5 tests), le run réel n'est pas vérifié.
- Run GitLab : non vérifié, pas d'accès à l'instance.
- « IA interne » comme agent : non construit (pas de boucle d'outils MCP sur le fournisseur interne).

### 23.6 Trois chantiers faits à la suite (2026-11-29)

1. **Versionnement de la connaissance dans la base de l'atelier.** Les versions figées et les règles à revérifier sont
   dans la collection `connaissance_versions` du magasin (SQLite, contrôle de version), et non plus dans un fichier JSON.
2. **Mises à jour en direct de QAFlow.** QAFlow s'abonne aux événements `/ws` de l'atelier : l'écran affiché est redessiné
   quand un événement le concerne (délai de 1,2 s pour regrouper les rafales), jamais pendant une saisie, et au retour sur
   l'onglet. Non vérifié sous charge réelle ; des requêtes `activite` fréquentes subsistent (polling existant).
3. **Secrets déclarés par projet.** `data/secrets.yaml` liste, par environnement, le rôle de chaque secret et où le régler,
   sans aucune valeur. Le loader signale un secret absent avec son rôle. Les valeurs restent dans les variables
   d'environnement (poste, GitLab masquée) ou au coffre QAFlow : rien de sensible n'est committé.

### 23.7 Secrets : fichier généré (2026-11-29)

- `data/secrets.yaml` n'est plus écrit à la main : l'atelier le génère avec les suites, depuis les `{{env:…}}` des jeux de
  données et le libellé du référentiel. Il ne contient que des noms et des rôles, jamais de valeurs. Un fichier modifié à
  la main est gardé.
- Le masquage des secrets dans les messages de l'application reste une décision de l'automaticien, séparée de ce fichier.

### 23.8 Keywords génériques, onglets, masquage (2026-11-29)

- **Keyword générique** (« je touche « l'élément » ») : jamais proposé comme rapprochement (`generation/reutilisation.py`,
  `generique()`). Un lien existant reste à décider : « soumettre l'inscription » doit avoir son propre keyword.
- **Connaissance** : quatre onglets, « Versions et releases » en premier et ouvert par défaut.
- **Masquage** : seule la valeur écrite après un signe (`password: …`, `token=…`) et le jeton `Bearer …` sont masqués. Les
  phrases de l'application (« Password is required. ») restent intactes. Décision de l'automaticien appliquée.

### 23.3 Lancer les tests hors atelier : ce que l'automaticien trouve dans le dépôt (2026-12-01)

L'atelier écrit, avec chaque suite, `LANCER_LES_TESTS.md` (installer, fournir les secrets, lancer depuis Visual Studio
Code / RobotCode, la ligne de commande ou GitLab), `.env.exemple` (nom de chaque secret et `JDD_ENV`, jamais une
valeur) et ajoute `.env` et `results/` au `.gitignore`. Le loader `resources/variables/jeux_de_donnees.py` lit le `.env`
local (copie de `.env.exemple` remplie par l'automaticien) ; une variable déjà définie sur le poste ou dans GitLab prime.
Fichiers marqués « généré par l'atelier » : mis à jour par l'atelier ; modifiés à la main, ils ne sont jamais écrasés.
