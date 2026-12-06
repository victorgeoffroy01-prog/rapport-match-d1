"""
Pertes de balle par zone (rapport club).

Ballons perdus = tout ce que le rapport compte comme ballon perdu par l'équipe : Perte de balle, Ballon Rendu,
Passe Loupée de l'équipe + Interception et Récupération de l'adversaire. Le total = pertes de balle + passes
loupées du collectif.
Source : XML Nacsport, chacun de ces boutons avec un descripteur de zone :
  « Zone 1 » / « 1 » = tiers défensif, « Zone 2 » / « 2 » = milieu, « Zone 3 » / « 3 » = tiers offensif
(dans le sens du jeu de l'équipe qui perd le ballon). Le descripteur joueur « N. NOM » donne le joueur.
Une perte sans zone est comptée à part (« zone non renseignée ») et signalée à vérifier.
"""
import re

import pages_match
from occasions import _sa, _joueurs, _mmss

ZONE = re.compile(r"^\s*(?:Z(?:ONE)?\s*)?([123])\s*$", re.I)
NOMS_ZONES = {1: "Défense", 2: "Milieu", 3: "Attaque"}


def codes(equipe, adv):
    e, a = _sa(equipe), _sa(adv)
    return {f"PERTE DE BALLE {e}", f"BALLON RENDU {e}", f"PASSE LOUPEE {e}", f"INTERCEPTION {a}", f"RECUPERATION {a}"}


def lire(xml_path, equipe, adv, noms_equipe=None, numeros=None):
    """dict(zones={1: n, 2: n, 3: n}, n=total avec zone, total=ballons perdus tagués, sans_zone=[...],
    joueurs=[...]) ou None si le XML n'a aucun descripteur de zone."""
    eq = _sa(equipe)
    noms = {_sa(n) for n in noms_equipe} if noms_equipe else None
    nums = {_sa(k): str(v) for k, v in (numeros or {}).items()}
    cs = codes(equipe, adv)
    pertes = [i for i in pages_match._instances(xml_path) if _sa(i["code"]) in cs]
    zones, sans_zone, par_joueur, sans_joueur = {1: 0, 2: 0, 3: 0}, [], {}, 0
    for p in sorted(pertes, key=lambda i: i["t"]):
        z = [int(m.group(1)) for txt, _ in p["labels"] for m in [ZONE.match(str(txt))] if m]
        if len(set(z)) != 1:
            sans_zone.append(f"{_mmss(p['t'])} ({' '.join(str(p['code']).split())})")
            continue
        z = z[0]
        zones[z] += 1
        js = _joueurs(p["labels"], noms)
        if not js and noms:
            # descripteur joueur sans numéro (« DHEE ») ou écrit autrement : on compare au nom de la compo
            for txt, _ in p["labels"]:
                nom = _sa(re.sub(r"^\s*\d+\s*[.\-]?\s*", "", str(txt)))
                if nom in noms:
                    js.append((nums.get(nom, ""), nom, 0))
        if not js:
            sans_joueur += 1
        for num, nom, _ in js:
            j = par_joueur.setdefault(nom, {"nom": nom, "num": num, 1: 0, 2: 0, 3: 0})
            j[z] += 1
    n = sum(zones.values())
    if not any(ZONE.match(str(t)) for i in pages_match._instances(xml_path) for t, _ in i["labels"]):
        return None
    joueurs = sorted(par_joueur.values(), key=lambda j: (-(j[1] + j[2] + j[3]), j["nom"]))
    for j in joueurs:
        j["total"] = j[1] + j[2] + j[3]
    pct = {z: round(100 * v / n) if n else 0 for z, v in zones.items()}
    return dict(zones=zones, pct=pct, n=n, total=len(pertes), sans_joueur=sans_joueur, sans_zone=sans_zone, joueurs=joueurs,
                noms=NOMS_ZONES, max=max(zones.values()))
