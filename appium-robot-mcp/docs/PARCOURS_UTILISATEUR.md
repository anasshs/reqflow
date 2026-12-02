# Parcours utilisateur — initiation de Discovery

État au 2026-11-19. Moteur : `atelier/discovery/parcours_utilisateur.py`. Écran : Discovery › Préparer un parcours
(`ecran_discovery_parcours.js`). Tests : `tests/test_parcours_utilisateur.py`.

## Pourquoi
Avant, une exploration démarrait sans cadre : ni nom de parcours, ni exigence, ni jeu de données choisi dans l'atelier.
Avec Cursor, ces questions étaient posées dans son chat et rien n'était gardé. Le parcours n'apparaissait qu'après coup,
comme une proposition. Demande de l'utilisateur (2026-11-19) : assister l'automaticien avant le déroulé, et pouvoir
rouvrir et modifier un parcours.

## Ce que l'automaticien prépare
| Étape | Contenu | Obligatoire |
|---|---|---|
| 1 · Parcours | nom, objectif, point de départ, résultat attendu | le nom |
| 2 · Exigences | epics, US ou bugs de la copie locale Jira, avec leurs critères d'acceptation | non (averti) |
| 3 · Données | profil du référentiel Discovery › Données, environnement ; variables prêtes ou sans valeur | non (averti) |
| 4 · Cible et lancement | plateforme déclarée pour l'application, qui navigue (l'automaticien ou Cursor), récapitulatif | la plateforme |
| 5 · Déroulés et validation | sessions rattachées, écrans traversés à garder ou retirer, journal | — |

Le parcours est enregistré dès l'étape 1 (`<projet>/discovery/parcours/PU-<nom>.json`). Il se rouvre, se modifie, se
duplique (variante) et s'archive ; rien n'est supprimé. Chaque modification est journalisée (champ, avant, après, par qui).
Statuts calculés : Brouillon → Prêt → En cours → Exploré → Validé ; Archivé.

Une exploration libre, sans parcours, reste possible (Discovery › Explorer le reste).

## Explorer le reste
Une exploration ne rejoue pas les parcours : elle travaille sur la carte et n'essaie que ce qui n'a jamais été essayé. Pour
mesurer son utilité quand des parcours existent, l'écran affiche le « reste à explorer » (`atelier/discovery/reste.py`) :
écrans hors de tout parcours validé, actions sûres jamais essayées par écran, actions à faire à la main (saisies, actions
sensibles ou interdites : jamais faites en autonome), impasses et écrans sans entrée connue. Un écran seulement proposé à un
parcours reste « hors parcours ». Zéro partout : il n'y a plus rien à explorer. Rien n'est estimé.

### Périmètre d'exploration
Le reste à explorer et l'exploration elle-même se bornent à un périmètre : un module de la carte (« module:eSim ») ou un
parcours validé (« parcours:… »). Cas visé : des parcours eSIM viennent d'être ajoutés, on explore le delta dans eSIM
seulement.

| Écran rencontré | Ce que fait l'exploration |
|---|---|
| Dans le périmètre | essaie ses actions sûres jamais essayées |
| Découvert pendant la session | fait partie du périmètre (c'est le delta) : exploré, dans la limite de profondeur |
| Déjà connu, hors du périmètre | frontière : la transition qui y mène est enregistrée, rien n'est essayé depuis cet écran |

- La session porte le périmètre (`perimetre_noeud`) ; un périmètre inconnu est refusé, jamais ignoré.
- Exploration automatique, suggestions de la fenêtre Discovery et `discovery_ecran_courant` (pour Cursor) l'appliquent.
- Cursor le reçoit par `discovery_demarrer(perimetre="module:…")` : aucun outil ni paramètre ajouté.
- Un écran sans module n'entre dans aucun périmètre « module » : il faut le ranger (le nommer avec son module).
- En navigation à la main, rien n'est interdit : la fenêtre signale seulement « hors périmètre ».

## Le déroulé
Qui navigue fixe le mode de la session (imposé par le parcours, l'agent ne le choisit pas) :
- « Je navigue » (session guidée) : l'automaticien navigue sur le miroir de QAFlow ; la session créée porte le parcours.
- « L'IA navigue, je confirme » (session assistée) : l'agent navigue ; chaque `tap` et chaque `type_text` attend la
  décision de l'automaticien dans QAFlow (Confirmer / Refuser avec un motif que l'agent lit ; sans réponse en 3 minutes,
  l'action n'est pas faite). L'agent (processus MCP) et QAFlow se parlent par le fichier `discovery/sessions/<id>.attente`.
- « L'IA navigue seule » (session autonome) : l'agent va du point de départ au résultat attendu ; les actions sensibles
  restent classées par l'atelier. L'ancien « Cursor navigue » vaut ce mode.

Quand l'IA navigue, « Confier le déroulé » envoie la demande à l'agent choisi (Paramètres › IA de l'atelier). QAFlow ne
prend pas le téléphone (un seul pilote) : l'agent ouvre la session, le miroir suit l'appareil. La demande dit :
1. rejoindre le point de départ : écran connu de la carte (`goto_screen`, chemin le plus fiable depuis l'écran
   d'ouverture) et, si la carte n'a pas de chemin complet (connexion à saisir), les étapes déjà automatisées du dépôt qui
   y mènent (préambule « Given / And » des tests Robot qui arrivent sur cet écran), reprises en « Étant donné » ;
2. avancer vers le résultat attendu, qui est la condition d'arrêt : dès qu'il est à l'écran, `discovery_verifier` le
   prouve (assertion du scénario), puis `discovery_terminer`. Sans résultat attendu, l'IA ne peut pas naviguer.
- À la fin de la session, les écrans traversés sont proposés au parcours, dans l'ordre et sans répétition.

## Ce qui entre dans le Knowledge Graph
| Quoi | Relation | Statut | Qui décide |
|---|---|---|---|
| Le parcours | nœud `parcours:<nom>` déclaré | validé | l'automaticien, en l'enregistrant |
| Exigence → parcours | `associe_a`, lu « a le parcours » (`HAS_JOURNEY`) | validé | l'automaticien, en la rattachant |
| Parcours → écran | `contient` (`PART_OF_JOURNEY`) | à valider, puis validé | l'automaticien, à l'étape 5 |
| Exigence → écran | aucune relation créée ici | — | Corrélation (« réalisé par », décision humaine) |

Règles :
- Le lien exigence → parcours n'entre dans aucun calcul de couverture ni de périmètre (`associe_a` n'est pas suivi).
- Un écran retiré à la validation est mémorisé comme rejeté : un nouveau déroulé ne le repropose pas.
- Les exigences d'un parcours sont proposées EN PREMIER pour ses écrans dans Corrélation, avec la mention du parcours ;
  elles y restent des propositions tant que l'automaticien ne les confirme pas (décision du 2026-11-18).
- Un parcours déjà proposé par un agent sous le même nom est repris et validé par le cadrage (même nœud).

## Pour Cursor
| Outil | Rôle |
|---|---|
| `discovery_parcours_cadre` (lecture) | sans argument : parcours préparés ; avec « PU-… » : cadrage complet, sans aucune valeur de donnée |
| `discovery_demarrer(parcours=…)` | la session déroule le parcours (paramètre ajouté, facultatif) |

L'agent ne crée ni ne modifie un cadrage.

## Pendant la session : le compagnon (2026-11-26)
À droite du miroir, « Pour compléter le parcours » relit chaque nouvel écran (atelier/discovery/compagnon.py, sans IA) :
vérifications proposées d'un clic (titre de l'écran, libellés fixes ; une valeur qui change est vérifiée comme donnée du
jeu, jamais en littéral), boutons jamais touchés depuis cet écran (branches que le graphe et le MBT ignorent encore),
actions sensibles signalées sans être proposées, écrans du parcours pas encore visités et résultat attendu. Une ligne de
données (opération, bénéficiaire : parsing.donnee_probable) n'est jamais proposée. Les questions de l'agent qui
travaille en parallèle remontent ici (réponse dans son fil, la session continue).

## Arrêter : fin de Discovery (2026-11-26)
« Terminer et capturer » enchaîne sans autre clic (atelier/discovery/fin_discovery.py, bilan studio/fin_discovery/) :
graphe (écrans et transitions de la session, écrans traversés rattachés au parcours) → modèle MBT du parcours reconstruit
et analysé (chemins non couverts proposés à qualifier) → scénario BDD brouillon tiré du déroulé réel (actions, données,
vérifications), rattaché au parcours ; un déroulé déjà couvert cite le test existant → « Automatiser » prêt dans la
technologie par défaut de l'application (autre technologie au choix) : le lancement reste un clic. Une étape en erreur
n'empêche ni les suivantes ni l'arrêt.

## IA en parallèle sur un 2e appareil (2026-11-26)
Une session par appareil (sessions_discovery.actives) : pendant que l'automaticien teste un parcours sur son téléphone,
l'encadré « IA en parallèle » (visible quand un autre appareil Android est branché et libre) confie un autre parcours à
l'agent, pour ce déroulé seulement (la fiche garde son pilote). Le 2e appareil passe par son propre serveur Appium
(APPIUM_URL_PARALLELE, port 4725 par défaut, démarré au besoin, sans « session override » qui fermerait toutes les
sessions) et son propre port UiAutomator2 (8250). Chaque processus retrouve sa session par l'appareil qu'il pilote ;
le miroir d'une session suit son appareil ; celui de l'appareil de l'IA est en lecture seule. Prérequis : résultat
attendu et écran de départ écrits dans la fiche du parcours. Limite : un run Robot lancé sur le serveur Appium habituel
avec « session override » ferme la session Discovery ouverte sur ce même serveur.

## Limites connues
- Le parcours utilisateur (ce document) et le « parcours de fonctionnalité » du menu Parcours (cycle de vie en dix
  étapes) sont deux objets distincts ; ils ne sont pas encore reliés l'un à l'autre.
- Le jeu de données est le profil Discovery, pas les jeux `data/jdd` des tests Robot.
- Rôles : enregistrer, valider et archiver demandent le droit « construire » quand les rôles sont activés.
- Vérifié sur une application fictive et sur un projet de simulation, avec un déroulé simulé (aucun device réel, aucune
  demande réelle à Cursor).

## Même rendu quel que soit qui navigue, et actions autorisées par le parcours (2026-11-28)

Leçons du déroulé IA Factorify (accueil → fiche produit → panier → paiement par carte) :

- **Actions autorisées pendant le Discovery** (champ `actions_autorisees` du cadrage, fiche du parcours dans QAFlow) :
  motif de la liste rouge (« checkout ») ou libellé d'action (« Ajouter au panier »). Pendant les sessions du parcours,
  automaticien (miroir) ou agent (MCP) : ni liste rouge ni confirmation pour elles ; l'environnement doit toujours
  permettre leur classe (invariant 6) ; jamais en exploration autonome. Décision humaine, journalisée.
- **Contrôles avant de confier le parcours à l'IA** : les motifs de la liste rouge que l'objectif nomme (hors phrases
  négatives) sont signalés, et repris dans `discovery_parcours_cadre` (`liste_rouge_sur_le_chemin`) pour que l'agent
  pose sa question avant de naviguer.
- **Page qui change après sa relecture** (paiement chargé dans la même page, écran mobile lent) : le geste est gardé
  (20 s, même application, aucun autre geste entre-temps) et la prochaine observation enregistre la transition avec lui ;
  en fin de session, le fil rattrape une transition manquante (geste puis écran) et la clé d'un locator « … >> nth=0 ».
- **Écran d'arrivée** : un écran atteint après la dernière transition reste dans le chemin du parcours.
- **Saisie de l'agent** (`type_text` avec `{{var:CLE}}`) consignée dans la session comme celles du miroir et du
  navigateur : le BDD dit « je renseigne … avec la donnée … ».
- **Remise à zéro** : la validation, les déroulés et l'écran d'arrivée partent aussi.
