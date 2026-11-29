"""Listener Robot : une donnée produite par un générateur ({{gen:CLE}} dans le jeu, ex. un identifiant d'inscription
unique) prend une valeur NEUVE au début de chaque test, pour qu'un test qui crée un compte ne bute pas sur celui créé
par le test précédent (« This username already exists. »). Le fichier JSON donne, par jeu, les valeurs déjà produites
par le générateur de l'atelier : {"JDD_NOM": {"champ": [v1, v2, …]}}. Le code du dépôt n'est pas modifié. Usage :
    robot --listener jdd_genere_listener.py:/chemin/.jdd_generes.json …"""
import json
from pathlib import Path

ROBOT_LISTENER_API_VERSION = 3


class jdd_genere_listener:  # noqa: N801 — Robot charge la classe du même nom que le module
    ROBOT_LISTENER_API_VERSION = 3

    def __init__(self, fichier: str):
        self.valeurs = json.loads(Path(fichier).read_text("utf-8"))
        self.rang = 0

    def start_test(self, data, result):
        from robot.libraries.BuiltIn import BuiltIn
        from robot.utils import DotDict

        b = BuiltIn()
        for jeu, champs in self.valeurs.items():
            d = b.get_variable_value("${" + jeu + "}")
            if not isinstance(d, dict):  # jeu absent de cette suite : rien à faire
                continue
            neuves = {c: l[self.rang % len(l)] for c, l in champs.items() if l}
            b.set_test_variable("${" + jeu + "}", DotDict({**d, **neuves}))
        self.rang += 1
