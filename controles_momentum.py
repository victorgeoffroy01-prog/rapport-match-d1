"""
Contrôles des pages momentum et occasions (rapport club, rapport Basic, site).

Momentum : la page est recalculée ici par un second chemin, indépendant de pages_match.momentum,
puis comparée minute par minute. On vérifie aussi que chaque action tombe dans une vraie minute de jeu
(pas avant le coup d'envoi ni après la fin, sinon elle est collée en 0' ou 39') et que les buts du
momentum sont ceux de la base buteurs, à la même minute.

Occasions : chaque occasion a son tir, ses deux joueurs, et les totaux par joueur collent au nombre
d'occasions.
"""
import numpy as np

import pages_match as PM

COR, VER = "À corriger : ", "À vérifier : "

# Poids de la pression offensive, recopiés de la règle écrite (pas du code de la page)
POIDS_POS = [("Tir cadré", None, 3), ("Tir cadré", 30, 1), ("But", None, 3), ("But", 30, 1), ("Tir contré", None, 1.5), ("Tir hors cadre", None, 1.5),
             ("Poteau", None, 1.5), ("Récupération", 20, 1), ("Interception", 20, 1), ("Duel gagné", 20, .5),
             ("Faute subie", 20, .5)]
POIDS_PHASE = {"corner": 1, "coup franc": 1, "touche off": .5, "trans off": .5}


def _v(t):
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def momentum(xml_path, equipes, buts_base=None):
    """buts_base : {équipe: [dict(minute=...)]} de la base buteurs."""
    out = []
    inst = PM._instances(xml_path)
    reperes, _ = PM.chrono(inst)
    if not reperes:
        return []                  # pas de repères : pas de page momentum dans le rapport
    try:
        df = PM.lire_xml(xml_path, equipes)
    except Exception:              # XML sans positions : pas de cartes, donc pas de page momentum
        return []
    val, buts = PM.momentum(df, equipes, reperes, inst)
    t0, t1 = reperes[0][0], reperes[-1][0]
    # 1. second calcul, action par action
    ref = np.zeros((2, 40))
    for r in df[df.equipe.isin(equipes)].itertuples():
        j = equipes.index(r.equipe)
        for act, seuil, p in POIDS_POS:
            if r.action == act and (seuil is None or (r.Y == r.Y and r.Y >= seuil)):
                ref[j, min(39, int(PM.minute_jeu(r.t, reperes)))] += p
    for i in inst:
        e = PM._equipe(i["code"], equipes)
        if e and PM._base(i["code"], e) in POIDS_PHASE:
            ref[equipes.index(e), min(39, int(PM.minute_jeu(i["t"], reperes)))] += POIDS_PHASE[PM._base(i["code"], e)]
    for j, e in enumerate(equipes):
        diff = [m + 1 for m in range(40) if abs(val[j, m] - ref[j, m]) > 1e-9]
        if diff:
            out.append(f"{COR}momentum {e} : minute(s) {', '.join(map(str, diff[:6]))} différente(s) du second calcul")
        if abs(val[j].sum() - ref[j].sum()) > 1e-9:
            out.append(f"{COR}momentum {e} : total {val[j].sum():g} au lieu de {ref[j].sum():g}")
    # 2. actions hors du temps de jeu : collées en 0' ou 39' sans le dire
    comptees = {a for a, _, _ in POIDS_POS} | {"But"}
    for r in df[df.equipe.isin(equipes)].itertuples():
        if r.action in comptees and (r.t < t0 - 1 or r.t > t1 + 1):
            out.append(f"{VER}momentum : « {r.code} » à {_v(r.t)} (vidéo, ID {r.id}) est hors du chrono du match, "
                       f"elle est comptée en {'1re' if r.t < t0 else '40e'} minute")
    # 3. buts du momentum = base buteurs, même minute à 1' près
    if buts_base:
        for e in equipes:
            bm = sorted(m for eq, m in buts if eq == e)
            bb = sorted(int(b["minute"]) for b in buts_base.get(e) or [] if str(b.get("minute", "")).isdigit())
            if len(bm) != len(buts_base.get(e) or []):
                out.append(f"{COR}momentum {e} : {len(bm)} but(s) dessiné(s), {len(buts_base.get(e) or [])} dans la base buteurs")
            for x, y in zip(bm, bb):
                if abs(int(x) + 1 - y) > 1:
                    out.append(f"{VER}momentum {e} : but au chrono {int(x) + 1}', {y}' dans la base buteurs")
    return out


def occasions(occ, buts_equipe=None):
    """occ : résultat de occasions.lire (ctx['occ'])."""
    if not occ or not occ.get("n"):
        return []
    out = []                       # les « à vérifier » de la lecture sont déjà affichés par l'appli
    n = occ["n"]
    for o in occ["occasions"]:
        if not o["issue"]:
            out.append(f"{VER}occasion à {o['video']} : aucun tir de {o['conclusion']} dans les 12 s, action oubliée ou occasion en trop")
    org = sum(j["origine"] for j in occ["joueurs"])
    con = sum(j["conclusion"] for j in occ["joueurs"])
    if org != n or con != n:
        out.append(f"{COR}occasions : {n} occasions mais {org} origines et {con} conclusions chez les joueurs")
    for j in occ["joueurs"]:
        if j["total"] != j["origine"] + j["conclusion"] or j["implique"] > n or j["implique"] > j["total"]:
            out.append(f"{COR}occasions {j['nom']} : total {j['total']}, impliqué {j['implique']}, incohérent")
    if sum(d["n"] for d in occ.get("duos") or []) > n:
        out.append(f"{COR}occasions : les duos comptent plus d'occasions qu'il n'y en a")
    if buts_equipe is not None:
        nb = sum(1 for o in occ["occasions"] if o["issue"] == "but")
        if nb > buts_equipe:
            out.append(f"{COR}occasions : {nb} occasions finies en but pour {buts_equipe} but(s) au score")
    return out
