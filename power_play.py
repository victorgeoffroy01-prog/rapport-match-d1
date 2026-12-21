"""
Buts encaissés pendant son propre power play : le gardien est sorti, le but et le tir cadré ne sont pas pour lui.
Une seule détection pour tous les rapports (Basic, club, site) : ils donnent donc toujours le même chiffre.

Une équipe est en power play sur un but encaissé si :
  - un de ses tags avec le descripteur « Power Play » couvre le but (3 s de marge), ou
  - 5 de ses joueurs de champ sont sur le terrain : cases T_ du clip But, ou boutons joueurs du XML
    (retenus seulement près d'un tag « Power Play » et si le bouton du gardien est fermé, voir tdj).
Gardien volant : le gardien reste sur le terrain, le but compte pour lui.
"""
import re

import localiser as LZ
import pages_match as P


def _boutons(xml_path, equipe, joueurs):
    """Présences des joueurs de champ (boutons Nacsport), ou {} si l'équipe n'en a pas."""
    import tdj
    gks = {p["nom"]: p["numero"] for p in joueurs if p.get("gardien")}
    try:
        return tdj.depuis_nacsport(xml_path, equipe, gks, None, joueurs)["presences"]
    except tdj.TdjError:
        return {}


def buts_encaisses(xml_path, compo, equipes):
    """{équipe: [dict(t, id, coches=[gardiens cochés sans T_], coches_T=[...], gardien=nom)]} des buts pris gardien sorti."""
    out = {e: [] for e in equipes}
    if not xml_path:
        return out
    inst = sorted(P._instances(xml_path), key=lambda i: i["t"])
    roster = {e: compo.get(e, []) for e in equipes}
    for eq in equipes:
        joueurs = roster[eq]
        gks = [p["nom"] for p in joueurs if p.get("gardien")]
        if not gks:
            continue
        adv = next(e for e in equipes if e != eq)
        pp = [(i["t"], i["fin"]) for i in inst if LZ._equipe(i["code"], equipes) == eq
              and any(l[0].strip().lower() == "power play" for l in i["labels"])]
        clips = [i for i in inst if LZ._n(i["code"]) == LZ._n(f"But {adv}")]
        pres = _boutons(xml_path, eq, joueurs) if pp and clips else {}
        cles = {(int(p["numero"]), LZ._n(nm)): p["nom"] for p in joueurs for nm in filter(None, (p["nom"], p.get("alias")))}

        def qui(i):
            return [cles.get(LZ._rattacher(j, cles)) for j in (LZ._joueur(l[0]) for l in i["labels"]) if j]

        def bouton_gk(t):
            return any(i["t"] <= t - .5 <= i["fin"] for i in inst
                       if re.fullmatch(r"\d+\s*\.\s*.+", i["code"]) and cles.get(LZ._rattacher(LZ._joueur(i["code"]), cles)) in gks)
        for c in clips:
            t = c["t"]
            surT = [P._joueur_T(l[0], roster) for l in c["labels"] if l[0].strip().upper().startswith("T_")]
            surT = [n for e, n in surT if e == eq]
            champ = [n for n, p in pres.items() if not p["gardien"] and any(a <= t - .5 <= z for a, z in p["iv"])]
            if not (any(a - 3 <= t <= z + 3 for a, z in pp) or len([n for n in surT if n not in gks]) >= 5
                    or (len(champ) >= 5 and not bouton_gk(t))):
                continue
            coches = [n for n in qui(c) if n in gks]
            avant = [n for i in inst if i["t"] <= t and i is not c for n in qui(i) if n in gks]
            out[eq].append(dict(t=t, id=c["id"], coches=coches, coches_T=[n for n in surT if n in gks],
                                gardien=(coches or avant[-1:] or gks)[0]))
    return out


def corriger(gardiens, buts, subis="tirs_cadres_subis", encaisses="buts_subis", pct="pct_arrets"):
    """Retire ces buts des chiffres du gardien (s'il était coché) et les compte à part dans buts_pp."""
    for g in gardiens:
        g.setdefault("buts_pp", 0)
    par = {g["nom"]: g for g in gardiens}
    for b in buts:
        g = par.get(b["gardien"]) or (gardiens[0] if gardiens else None)
        if g is None:
            continue
        g["buts_pp"] += 1
        if g["nom"] in b["coches"] and g[encaisses]:
            g[encaisses] -= 1
            g[subis] -= 1
            g[pct] = round(g["arrets"] / g[subis] * 100) if g[subis] else 0


def non_coches(buts):
    """Nombre de ces buts où aucun gardien n'est coché : l'écart « buts subis » de la feuille brute est alors normal."""
    return sum(1 for b in buts if not b["coches"])
