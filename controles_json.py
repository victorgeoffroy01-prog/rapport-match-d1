"""
Contrôle du fichier .json exporté pour le site (pages EDF et D1) : il doit dire exactement ce que dit le PDF.

Le JSON est relu tout seul (bornes, sommes, formats), puis croisé avec le rapport :
score, buteurs, compo, chaque point des cartes, momentum, joueurs sur le terrain aux buts, temps de jeu, possession.
"""
import json
from collections import Counter

COR, VER = "À corriger : ", "À vérifier : "


def controler(texte, score, buteurs, compo, comptes_cartes=None, mt_secondes=1200):
    """texte : JSON exporté ; score : (A, B) ; buteurs : {équipe: [...]} ; compo : load_compo() ;
    comptes_cartes : {(équipe, action): n} des cartes du PDF (après doublons retirés), si cartes."""
    out = []
    if not texte:
        return [f"{COR}export du site : JSON vide"]
    d = json.loads(texte)
    A, B = d["domicile"], d["exterieur"]
    # 1. score, buteurs, compo
    if d["score"] != [int(score[0]), int(score[1])]:
        out.append(f"{COR}JSON site : score {d['score']} au lieu de {list(score)}")
    for e, s in ((A, score[0]), (B, score[1])):
        bj = d["buteurs"].get(e, [])
        if len(bj) != int(s):
            out.append(f"{COR}JSON site : {len(bj)} buteur(s) {e} pour {s} but(s)")
        att = [(str(b.get("minute", "")), str(b.get("joueur", ""))) for b in buteurs.get(e, [])]
        if [(b["minute"], b["joueur"]) for b in bj] != att:
            out.append(f"{COR}JSON site : buteurs {e} différents de la base")
        noms = [p["nom"] for p in compo.get(e, [])]
        if [p["nom"] for p in d["compo"].get(e, [])] != noms:
            out.append(f"{COR}JSON site : compo {e} différente de la compo du rapport")
    # 2. points des cartes : bornes, et même nombre que les cartes du PDF
    for k, a in enumerate(d.get("actions") or []):
        if a["e"] not in (A, B):
            out.append(f"{COR}JSON site : point {k} d'une équipe inconnue ({a['e']})")
        if not (0 <= a["x"] <= 20 and 0 <= a["y"] <= 40):
            out.append(f"{COR}JSON site : point {a['a']} {a['e']} hors du terrain (x {a['x']}, y {a['y']})")
        if a["mt"] not in (1, 2) or (a.get("min") is not None and not 0 <= a["min"] <= 40):
            out.append(f"{COR}JSON site : point {a['a']} {a['e']} à une minute impossible ({a['mt']}e MT, {a.get('min')}')")
    if comptes_cartes is not None and d.get("actions"):
        cj = Counter((a["e"], a["a"]) for a in d["actions"])
        for cle in sorted(set(cj) | set(comptes_cartes)):
            if cj.get(cle, 0) != comptes_cartes.get(cle, 0):
                out.append(f"{COR}JSON site : {cj.get(cle, 0)} « {cle[1]} » {cle[0]} sur la carte du site, "
                           f"{comptes_cartes.get(cle, 0)} sur la carte du PDF")
    # 3. momentum
    mo = d.get("momentum")
    if mo:
        v = mo["valeurs"]
        if len(v) != 2 or any(len(l) != 40 for l in v) or any(x < 0 for l in v for x in l):
            out.append(f"{COR}JSON site : momentum mal formé (2 lignes de 40 minutes positives attendues)")
        for e, s in zip(mo["equipes"], (score[0] if mo["equipes"][0] == A else score[1],
                                         score[1] if mo["equipes"][1] == B else score[0])):
            n = sum(1 for b in mo["buts"] if b[0] == e)
            if n != int(s):
                out.append(f"{COR}JSON site : momentum, {n} but(s) {e} pour {s} au score")
    # 4. sur le terrain aux buts
    te = d.get("terrain")
    if te:
        if len(te["buts"]) != int(score[0]) + int(score[1]):
            out.append(f"{COR}JSON site : {len(te['buts'])} buts dans « sur le terrain », {score[0] + score[1]} au score")
        for b in te["buts"]:
            for e, pres in b["presents"].items():
                if len(pres) > 5 or len(set(pres)) != len(pres):
                    out.append(f"{COR}JSON site : but {b['buteur']} {b['minute']}', {len(pres)} joueurs {e} sur le terrain")
            if b["buteur"] and b["buteur"] != "CSC" and b["presents"].get(b["equipe"]) and b["buteur"] not in b["presents"][b["equipe"]]:
                out.append(f"{COR}JSON site : {b['buteur']} marque à la {b['minute']}' sans être sur le terrain")
        for e in (A, B):
            pour = sum(s["pour"] for s in te["plusminus"] if s["equipe"] == e)
            att = sum(len(b["presents"].get(e, [])) for b in te["buts"] if b["equipe"] == e)
            if pour != att:
                out.append(f"{COR}JSON site : +/- {e}, {pour} « pour » au total, {att} présences sur les buts marqués")
    # 5. temps de jeu
    tj = d.get("temps_jeu")
    if tj:
        for j in tj["joueurs"]:
            if j["mt1"] + j["mt2"] != j["total"] or not 0 <= j["mt1"] <= mt_secondes + 60 or not 0 <= j["mt2"] <= mt_secondes + 60:
                out.append(f"{COR}JSON site : temps de jeu de {j['nom']} incohérent ({j['mt1']} + {j['mt2']} ≠ {j['total']} s)")
        champ = sum(j["total"] for j in tj["joueurs"] if not j["gardien"])
        if champ > 4 * 2 * (mt_secondes + 60):
            out.append(f"{COR}JSON site : {champ} s de joueurs de champ, plus que 4 joueurs sur 40 minutes")
    # 6. possession
    po = d.get("possession")
    if po:
        t = sum(po[e]["pct"] for e in po)
        if abs(t - 100) > 1:
            out.append(f"{COR}JSON site : possession {t} % au total au lieu de 100 %")
    return out
