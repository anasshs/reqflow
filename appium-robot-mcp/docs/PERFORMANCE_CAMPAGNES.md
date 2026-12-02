# Performance des campagnes (QAFlow › Rapports › Performance des campagnes)

Extension du dashboard existant : deux sections, **Test Plans** (performance des campagnes) et **Test Executions**
(performance d'exécution). Aucun module de pilotage ajouté, aucun workflow Xray modifié.

## Principe
Les durées se calculent sur l'**historique des statuts**, jamais sur le statut actuel.

- Table `status_history` (SQLite du projet de tests, `pilotage/historique_statuts.db`) : `id`, `entity_type`
  (TEST_PLAN / TEST_EXECUTION), `entity_id`, `previous_status`, `new_status`, `transition_date`, `changed_by`, `source`
  (XRAY : lu dans l'historique Jira du ticket ; QAFlow : changement fait par l'atelier). Table `entites` : projet,
  application, version, type de campagne, type d'exécution, responsable, statut actuel.
- Import (`performance_campagnes.importer`, bouton « Lire l'historique dans Jira ») : lecture seule de l'historique de
  chaque Test Plan suivi et de chaque Test Execution de l'application (120 derniers jours), 150 tickets par appel. Une
  entité close et déjà historisée n'est pas relue ; une entité ouverte l'est à chaque import.
- Une transition faite par l'atelier (fin d'une campagne TNR, publication d'un run chatbot) est notée à l'instant
  (`noter_qaflow`) ; l'import la reconnaît (même statut, à deux minutes près) et lui donne sa date réelle.

## Statuts
Classés par leur nom (`CLASSES`), anciens libellés compris. Plan : à cadrer, campagne en cours, clôturé. Execution :
à faire, en cours d'exécution, pause, **stopped** (interruption distincte de la pause), terminé. « Annulé » est à part.

## Règles de calcul
| Indicateur | Calcul |
|---|---|
| Cadrage | premier passage « campagne en cours » − entrée « à cadrer » (la création) |
| Campagne | clôture − début de campagne (plan clos seulement) |
| Cycle complet | clôture − création |
| Avant démarrage | premier passage « en cours » − création |
| Actif / pause / Stopped | somme des périodes **fermées** de l'état |
| Durée totale | entrée « terminé » − création |
| Reprises | retours à « en cours » après une pause ou un Stopped |

Une période encore ouverte n'entre dans aucune moyenne. Sans historique, la durée est absente : l'écran affiche
**N/A**, rien n'est estimé. Chaque moyenne affiche le nombre d'entités mesurées.

## Filtres
Période (date de création), application, projet Jira, version, type de campagne (champ Jira « Type de campagne » s'il
existe), type d'exécution (automatique : exécution écrite par un run de l'atelier ; sinon manuel), responsable. Ils
recalculent cartes et graphiques ensemble. Un clic sur une carte de statut filtre la liste ; « Historique » ouvre les
transitions du ticket.

## Débit de la Testing Factory (troisième onglet)
`performance_campagnes.debit` : par semaine (lundi → dimanche), exécutions créées, démarrées, terminées, plans clôturés ;
moyennes hors semaine en cours ; stock = créées − terminées ; charge par responsable (en cours, interrompues, à faire,
terminées sur la période, temps actif moyen). Démarrage et fin ne viennent que de l'historique des statuts.

## À surveiller (Rapports › À surveiller, `intelligence/surveillance.py`)
| Vigie | Règle (`SEUILS`) |
|---|---|
| Tests instables | au moins 2 bascules réussi ↔ échec sur les 10 derniers résultats |
| Ce qui stagne | à faire > 14 j, en cours > 7 j, pause ou Stopped > 2 j, campagne en cours sans exécution > 30 j |
| Fraîcheur des données | âge de chaque lecture de Xray / Jira contre son seuil ; « jamais lu », « incomplet » dits tels quels |
| US prêtes à tester sans test | statut Jira de test (Ready for QA, Functional Test…), aucun test lié, hors annulées |

Les compteurs remontent dans le gadget « À traiter » de l'accueil. Aucun appel réseau, rien d'écrit.
