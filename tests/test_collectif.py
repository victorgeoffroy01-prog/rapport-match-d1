"""Adversaire suivi en collectif : seuls ses buteurs cochés. Ils doivent être repérés et retirés, et rien d'autre.
Lancer : python3 tests/test_collectif.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import collectif as C

E = ["ARTISTES", "GOAL"]
base = [("relance facile reussi", "ARTISTES", ["1. MARTINS"]), ("tir cadre", "ARTISTES", ["11. BULBUL"]),
        ("tir cadre", "GOAL", ["1. MARTINS"]),                       # gardien des Artistes qui subit
        ("duel gagne off", "GOAL", ["4. PUCH"]),                     # défenseur des Artistes
        ("but", "GOAL", ["1. MARTINS", "11. REZZOUG"]), ("but", "ARTISTES", ["11. BULBUL"])]
ok = C._analyse(base, E) == {"GOAL": {"11. REZZOUG"}}
# adversaire tagué en entier : rien n'est retiré
plein = base + [("tir hc", "GOAL", ["11. REZZOUG"]), ("perte de balle", "GOAL", ["7. SOW"])]
ok &= C._analyse(plein, E) == {}
# adversaire sans aucun bouton : rien n'est retiré
ok &= C._analyse([t for t in base if "REZZOUG" not in str(t)], E) == {}
print("collectif :", "OK" if ok else "ÉCHEC")
sys.exit(0 if ok else 1)
