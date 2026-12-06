"""
Pertes de balle par zone (rapport club).

Source : XML Nacsport, bouton « Perte de balle EQUIPE » avec un descripteur de zone :
  « Zone 1 » / « 1 » = tiers défensif, « Zone 2 » / « 2 » = milieu, « Zone 3 » / « 3 » = tiers offensif
(dans le sens du jeu de l'équipe qui perd le ballon). Le descripteur joueur « N. NOM » donne le joueur.
Une perte sans zone est comptée à part (« zone non renseignée ») et signalée à vérifier.
"""
import re

import pages_match
from occasions import _sa, _joueurs, _mmss

ZONE = re.compile(r"^\s*(?:Z(?:ONE)?\s*)?([123])\s*$", re.I)
NOMS_ZONES = {1: "Défense", 2: "Milieu", 3: "Attaque"}


def lire(xml_path, equipe, noms_equipe=None):
    """dict(zones={1: n, 2: n, 3: n}, n=total avec zone, sans_zone=[mm:ss], joueurs=[...]) ou None
    si aucune perte de l'équipe n'a de zone dans ce XML."""
    eq = _sa(equipe)
    noms = {_sa(n) for n in noms_equipe} if noms_equipe else None
    pertes = [i for i in pages_match._instances(xml_path)
              if _sa(i["code"]) == f"PERTE DE BALLE {eq}"]
    zones, sans_zone, par_joueur = {1: 0, 2: 0, 3: 0}, [], {}
    for p in sorted(pertes, key=lambda i: i["t"]):
        z = [int(m.group(1)) for txt, _ in p["labels"] for m in [ZONE.match(str(txt))] if m]
        if len(set(z)) != 1:
            sans_zone.append(_mmss(p["t"]))
            continue
        z = z[0]
        zones[z] += 1
        for num, nom, _ in _joueurs(p["labels"], noms):
            j = par_joueur.setdefault(nom, {"nom": nom, "num": num, 1: 0, 2: 0, 3: 0})
            j[z] += 1
    n = sum(zones.values())
    if not n:
        return None
    joueurs = sorted(par_joueur.values(), key=lambda j: (-(j[1] + j[2] + j[3]), j["nom"]))
    for j in joueurs:
        j["total"] = j[1] + j[2] + j[3]
    pct = {z: round(100 * v / n) for z, v in zones.items()}
    return dict(zones=zones, pct=pct, n=n, sans_zone=sans_zone, joueurs=joueurs,
                noms=NOMS_ZONES, max=max(zones.values()))
