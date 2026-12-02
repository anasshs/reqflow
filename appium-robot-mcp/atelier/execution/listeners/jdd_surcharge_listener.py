"""Listener Robot : applique, pour CE run seulement, les valeurs de jeux de données changées dans QAFlow avant
l'exécution (fichier JSON {jeu: {champ: valeur}}). Le code du dépôt n'est pas modifié.

Les jeux sont des dictionnaires &{NOM} de la section Variables (fichier de ressources) : au début de chaque suite et de
chaque test, le dictionnaire visible est mis à jour en place, puis reposé dans la portée courante (une suite enfant qui
réimporte la ressource retrouve ainsi les valeurs du run). Usage :
    robot --listener jdd_surcharge_listener.py:/chemin/.jdd_surcharges.json …"""
import json
from pathlib import Path

ROBOT_LISTENER_API_VERSION = 3


class jdd_surcharge_listener:  # noqa: N801 — Robot charge la classe du même nom que le module
    ROBOT_LISTENER_API_VERSION = 3

    def __init__(self, fichier: str):
        self.surcharges = json.loads(Path(fichier).read_text("utf-8"))

    def _appliquer(self, portee: str):
        from robot.libraries.BuiltIn import BuiltIn
        from robot.utils import DotDict

        b = BuiltIn()
        for jeu, champs in self.surcharges.items():
            d = b.get_variable_value("${" + jeu + "}")
            if not isinstance(d, dict):  # jeu absent de cette suite (ressource non importée) : rien à faire
                continue
            d.update(champs)  # en place : les copies déjà faites du même objet suivent
            (b.set_suite_variable if portee == "suite" else b.set_test_variable)("${" + jeu + "}", DotDict({**d, **champs}))

    def start_suite(self, data, result):
        self._appliquer("suite")

    def start_test(self, data, result):
        self._appliquer("test")
