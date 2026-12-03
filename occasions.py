"""
Occasions : qui crée, qui finit (rapport club).

Source : bouton Nacsport « Occasions » (code « Occasions » ou « Occasions EQUIPE »), avec 2 descripteurs
joueurs « N. NOM » : 1er = origine (le joueur qui crée), 2e = conclusion (le joueur qui tire).
L'export XML mélange l'ordre des descripteurs, donc on le retrouve ainsi, dans cet ordre :
  1. le joueur qui figure aussi sur le tir le plus proche (Tir Cadre / Tir HC / Tir Contre / But / Poteau
     de l'équipe, à 12 s au plus de l'occasion) = conclusion, l'autre = origine ;
  2. sinon, l'heure de clic des descripteurs (click_time) si elle les départage : 1er cliqué = origine ;
  3. sinon, l'ordre du XML, et l'occasion est signalée « à vérifier ».
Un seul descripteur = le même joueur crée et finit (ex. MARQUET -> MARQUET).
"""
import re
import unicodedata
from collections import Counter

import pages_match

FENETRE = 12.0
TIRS = ("tir cadre", "tir hc", "tir contre", "but", "poteau")
JOUEUR = re.compile(r"^\s*(\d+)\s*\.\s*(.+?)\s*$")


def _sa(t):
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().upper()
    return " ".join(t.split())


def _joueurs(labels, noms=None):
    """[(num, NOM, click_time)] des descripteurs joueurs, limités aux noms de l'équipe si fournis."""
    out = []
    for txt, clic in labels:
        m = JOUEUR.match(txt)
        if m and (noms is None or _sa(m.group(2)) in noms):
            out.append((m.group(1), _sa(m.group(2)), clic))
    return out


def _mmss(s):
    s = int(s)
    return f"{s // 60}:{s % 60:02d}"


def lire(xml_path, equipe, noms_equipe=None):
    """Occasions de `equipe`. noms_equipe : noms de la compo (pour ne garder que ses joueurs).
    Renvoie dict(occasions=[...], joueurs=[...], duos=[...], a_verifier=[...], n=...)."""
    inst = pages_match._instances(xml_path)
    eq = _sa(equipe)
    noms = {_sa(n) for n in noms_equipe} if noms_equipe else None
    occ_inst = [i for i in inst if _sa(i["code"]).startswith("OCCASION")
                and (_sa(i["code"]) in ("OCCASION", "OCCASIONS") or _sa(i["code"]).endswith(" " + eq))]
    tirs = []
    for i in inst:
        c = _sa(i["code"]).lower()
        if c.endswith(" " + eq.lower()) and any(c.startswith(t) for t in TIRS):
            tirs.append(dict(t=i["t"], fin=i["fin"], type=c[: -len(eq) - 1].strip(),
                             joueurs={n for _, n, _ in _joueurs(i["labels"])}))
    occasions, a_verifier = [], []
    for o in sorted(occ_inst, key=lambda i: i["t"]):
        js = _joueurs(o["labels"], noms)
        video = _mmss(o["t"])
        if not js:
            if noms is None or not occ_inst or _sa(o["code"]).endswith(" " + eq):
                a_verifier.append(f"{video} : occasion sans joueur de {equipe}")
            continue
        if len(js) > 2:
            a_verifier.append(f"{video} : {len(js)} joueurs sur l'occasion, 2 attendus")
            continue
        tir, methode = None, None
        if len(js) == 2 and js[0][1] == js[1][1]:   # même joueur posé deux fois : il crée et il finit
            js = js[:1]
        if len(js) == 1:
            ori = fin = js[0]
            methode = "un seul joueur"
        else:
            a, b = js
            proches = []
            for t in tirs:
                d = 0.0 if o["t"] <= t["t"] <= max(o["fin"], o["t"]) else min(abs(t["t"] - o["t"]), abs(t["t"] - o["fin"]))
                if d <= FENETRE and ((a[1] in t["joueurs"]) != (b[1] in t["joueurs"])):
                    proches.append((d, t))
            if proches:
                tir = min(proches, key=lambda x: x[0])[1]
                fin, ori = (a, b) if a[1] in tir["joueurs"] else (b, a)
                methode = "tir"
            elif a[2] and b[2] and a[2] != b[2]:
                ori, fin = sorted(js, key=lambda j: j[2])
                methode = "clic"
            else:
                ori, fin = a, b
                methode = "ordre XML"
                a_verifier.append(f"{video} : pas de tir codé à côté, {a[1]} -> {b[1]} pris dans l'ordre du XML")
        if tir is None:            # tir le plus proche du finisseur, pour l'issue (but, poteau...)
            cand = [t for t in tirs if fin[1] in t["joueurs"] and abs(t["t"] - o["t"]) <= FENETRE]
            tir = min(cand, key=lambda t: abs(t["t"] - o["t"])) if cand else None
        occasions.append(dict(video=video, t=o["t"], origine=ori[1], num_o=ori[0], conclusion=fin[1], num_c=fin[0],
                              issue=tir["type"] if tir else None, methode=methode))
    n = len(occasions)
    cpt = {}
    for o in occasions:
        for role, nom, num in (("origine", o["origine"], o["num_o"]), ("conclusion", o["conclusion"], o["num_c"])):
            j = cpt.setdefault(nom, dict(nom=nom, num=num, origine=0, conclusion=0, implique=0))
            j[role] += 1
        for nom in {o["origine"], o["conclusion"]}:
            cpt[nom]["implique"] += 1
    joueurs = sorted(cpt.values(), key=lambda j: (-(j["origine"] + j["conclusion"]), -j["origine"], j["nom"]))
    for j in joueurs:
        j["total"] = j["origine"] + j["conclusion"]
    duos = [dict(origine=a, conclusion=b, n=k) for (a, b), k in
            sorted(Counter((o["origine"], o["conclusion"]) for o in occasions if o["origine"] != o["conclusion"]).items(),
                   key=lambda x: (-x[1], x[0]))]
    return dict(equipe=equipe, n=n, occasions=occasions, joueurs=joueurs, duos=duos, a_verifier=a_verifier)


def _fraction(k, n):
    """« 1 occasion sur 2 », « 1 sur 3 »... quand c'est rond, sinon « k occasions sur n »."""
    for d in (2, 3, 4, 5):
        if n and abs(k / n - 1 / d) < 0.02:
            return f"1 occasion sur {d}"
    return f"{k} occasions sur {n}"


def lecture(res):
    """Phrase de lecture : qui crée, qui finit, qui est le plus impliqué."""
    J, n = res["joueurs"], res["n"]
    if not J or not n:
        return ""
    createurs = [j for j in sorted(J, key=lambda j: -(j["origine"] - j["conclusion"])) if j["origine"] - j["conclusion"] >= 3][:1]
    finisseurs = [j for j in sorted(J, key=lambda j: -(j["conclusion"] - j["origine"])) if j["conclusion"] - j["origine"] >= 3][:2]
    imp = max(J, key=lambda j: (j["implique"], j["total"]))
    morceaux = []
    if createurs:
        c = createurs[0]
        morceaux.append(f"{c['nom']} crée ({c['origine']} origine{'s' if c['origine'] > 1 else ''}, "
                        f"{c['conclusion']} conclusion{'s' if c['conclusion'] > 1 else ''})")
    if finisseurs:
        noms = " et ".join(f["nom"] for f in finisseurs)
        morceaux.append(f"{noms} fini{'ssent' if len(finisseurs) > 1 else 't'}")
    morceaux.append(f"{imp['nom']} est impliqué dans {_fraction(imp['implique'], n)}")
    txt = ", ".join(morceaux)
    return txt[0].upper() + txt[1:] + "."


def par_10_min(res, tdj):
    """Occasions où le joueur est impliqué pour 10 min de jeu effectif (temps de jeu du rapport)."""
    if not tdj:
        return
    temps = {_sa(p["nom"]): p["total"] for p in tdj["joueurs"]}
    for j in res["joueurs"]:
        t = temps.get(j["nom"])
        j["p10"] = round(j["implique"] / t * 600, 1) if t and t >= 60 else None
