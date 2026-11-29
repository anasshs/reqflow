"""Tests d'un chatbot intégré à une application mobile (docs/CHATBOT.md). Module isolé du reste de l'atelier : il
n'interroge ni Xray ni Jira, et ne touche ni à la carte ni au MBT.

Principe : le QA choisit des inputs du référentiel, l'atelier prépare les cas, Robot Framework + Appium les déroulent sur
le téléphone, puis les résultats sont qualifiés (Python pour le déterministe, Promptfoo pour le conversationnel).

- referentiel : la table `conversation_inputs` (SQLite du projet) — intentions, formulations, attendus, validation QA ;
- campagne    : cas d'une campagne, suite Robot générée, collecte, qualification (PASS / FAIL / BLOCKED / NEEDS_REVIEW) ;
- promptfoo   : configuration, génération de variantes et évaluation par Promptfoo (outil existant, aucun moteur maison) ;
- lib_robot   : bibliothèque Robot qui lit la réponse du chatbot dans la hiérarchie de l'écran.

Rien de propre à une application n'est écrit ici : locators du chatbot, prérequis de connexion et noms des widgets
viennent de `chatbot/config.yaml` du projet de tests."""
