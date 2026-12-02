# Recalibrage du Knowledge Graph par les parcours fonctionnels

Principe directeur : le parcours apprend au système comment l'application fonctionne ; les scripts lui apprennent comment
elle est automatisée ; le recalibrage assure la cohérence entre les deux.

## Deux sources, une référence

| Source | Ce qu'elle apporte | Valeur |
|---|---|---|
| Parcours observé (Discovery, run cartographié) | écrans réellement rencontrés, composants, transitions | **référence** |
| Dépôt Robot (adoption : pages de locators, keywords, tests) | connaissance technique : comment c'est automatisé | candidate, à confirmer |

Une page de locators du dépôt couvre souvent **plusieurs** écrans réels (recherche, calendrier, fenêtre de confirmation).
Elle n'est donc jamais fusionnée d'office avec un écran : elle est reliée aux écrans observés qu'elle couvre, par leurs
identifiants de test communs (ceux présents sur beaucoup d'écrans, « btnContinue », ne comptent pas).

## Les quatre statuts (calculés, jamais saisis)

| Statut | Signification | D'où il vient |
|---|---|---|
| Observé | rencontré pendant une découverte ou un run | l'écran a une empreinte réelle |
| Identifié | trouvé dans les scripts, sans confirmation fonctionnelle | page importée jamais vue, ou lien déduit non validé |
| À vérifier | incohérence ou rapprochement incertain | doublon proposé, écran « à revoir », écran cité mais absent de la carte |
| Hors périmètre | sans rapport avec le parcours étudié | écarté par un run qui fait foi, ou retiré par l'automaticien |

« Hors périmètre » est toujours relatif à **un** parcours (le tableau de bord est hors périmètre de « Nuitée », dans celui
de « Login ») : il est porté par le parcours (`ecrans_hors_perimetre`, avec le motif et la date), pas par l'écran.

## Ce qui garantit une carte propre dès le départ

1. **Reconnaissance par la structure** (`carte.reconnaitre`) : même titre et mêmes identifiants de test = le même écran,
   quelles que soient les données affichées (résultats d'une recherche, liste vide). Deux étapes d'un formulaire au même
   titre mais aux champs différents restent deux écrans.
2. **Phases d'un test** (`cartographie_listener.phase_suivante`) : Test Setup et « Given » = préambule, Test Teardown =
   clôture, le reste = corps. Seuls les écrans du **corps** appartiennent au parcours.
3. **Écran de départ** : s'il est choisi (« Départ ici »), ce que le test traverse avant d'y arriver ne compte pas.
4. **Fin de run ou de découverte** : les parcours sont mis à jour (`adoption.ecrans_des_parcours`), puis le recalibrage
   tourne à part (`recalibrage.lancer_en_fond`), sans jamais bloquer ni faire échouer ce qui l'a lancé.

## Le Run de recalibrage (`atelier/discovery/recalibrage.py`)

`analyser()` est en lecture seule ; `lancer()` analyse, consolide ce qui est sûr, garde le rapport (`dernier()`).

| Contrôle | Ce que rend le rapport |
|---|---|
| Doublons d'écrans | groupes à rapprocher, « sûr » si titre et identifiants sont identiques |
| Écrans inconnus | traversés par le corps des tests du parcours, absents du parcours |
| Écrans non observés | connus des scripts seulement (statut Identifié) |
| Écrans hors périmètre | déjà marqués, et candidats à écarter au prochain run |
| Composants | identifiants observés et connus des scripts ; observés sans script |
| Locators | identifiants d'une page jamais vus sur un écran observé (« non confirmés », pas « obsolètes ») |
| Transitions | transitions observées entre les écrans du parcours ; celles jamais réussies |
| Relations | parcours sans écran de départ, écrans isolés, liens vers un écran absent |

## Règles de gestion

- Rien n'est supprimé d'office : un écran non rencontré appartient peut-être à un autre parcours. Un écran écarté d'un
  parcours reste dans la carte et le parcours garde la trace du motif ; il y revient si le corps d'un test y passe.
- Une fusion ne se fait seule que si elle est sûre (même titre, identifiants quasi identiques). Sinon elle est proposée :
  « Fusionner » ou « Écrans distincts » (un rapprochement refusé n'est plus proposé).
- Une fusion garde éléments, locators, tests, alias et anciens identifiants : un scénario ou un script qui cite l'ancien
  écran le retrouve.
- Chaque consolidation et chaque décision est journalisée (`discovery/recalibrage/journal.jsonl`).
- Aucun nouvel écran ni nouvel outil MCP : le rapport s'affiche dans QAFlow › Knowledge Graph, bloc « Recalibrage ».

## Limites connues

- Les écrans sans titre (fenêtres « OK ») gardent l'ancienne reconnaissance, sans la règle de structure.
- L'atelier ne déduit pas de transitions des scripts : le contrôle « Transitions » porte sur les transitions observées.
- Tant qu'aucun run ne fait foi pour un parcours (traces d'avant la distinction des phases), ses écrans de service sont
  écartés par une règle de secours : ceux que traversent les tests d'au moins la moitié des parcours.
