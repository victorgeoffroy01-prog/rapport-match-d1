"""
Contrôles du rapport club : aucune erreur ne doit partir chez l'entraîneur.
Chaque contrôle renvoie des lignes « À corriger » (erreur sûre) ou « À vérifier » (écart possible),
avec le temps vidéo Nacsport quand on l'a, pour aller voir la séquence.

Sources croisées : feuille brute Nacsport, XML Nacsport, base buteurs, base passes décisives, temps de jeu.
"""
import re
import unicodedata

import parse_match as PM
import pages_match as P



def _n(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return " ".join(s.split()).upper()


def _vid(t):
    return f"{int(t // 60)}:{int(t % 60):02d}"


def _instances(xml_path, equipe, categorie):
    cle = _n(categorie + " " + equipe)
    return sorted((i for i in P._instances(xml_path) if _n(i["code"]) == cle), key=lambda i: i["t"])


def coups_francs(xml_path, equipes):
    """Chaque coup franc doit venir d'une faute subie de la même équipe (et inversement).
    Appariement dans l'ordre : une faute subie attend le coup franc suivant de la même équipe,
    tant qu'une autre faute subie de cette équipe n'arrive pas avant."""
    out = []
    for eq in equipes:
        ev = sorted([("F", f) for f in _instances(xml_path, eq, "Faute Subie")] +
                    [("C", c) for c in _instances(xml_path, eq, "Coup Franc")], key=lambda e: (e[1]["t"], e[0] != "F"))
        attente = None
        for k, i in ev:
            if k == "F":
                if attente:
                    qui = ", ".join(l[0] for l in attente["labels"]) or "joueur non tagué"
                    out.append(f"À vérifier : faute subie {eq} à {_vid(attente['t'])} (vidéo, faute de {qui}) sans "
                               f"coup franc {eq} derrière (avantage, 6e faute ou tag oublié)")
                attente = i
            elif attente:
                attente = None
            else:
                out.append(f"À vérifier : coup franc {eq} à {_vid(i['t'])} (vidéo) sans faute subie {eq} avant")
        if attente:
            qui = ", ".join(l[0] for l in attente["labels"]) or "joueur non tagué"
            out.append(f"À vérifier : faute subie {eq} à {_vid(attente['t'])} (vidéo, faute de {qui}) sans coup franc "
                       f"{eq} derrière (avantage, 6e faute ou tag oublié)")
    return out


def feuille_vs_xml(raw_path, xml_path, equipes):
    """Chaque ligne « Catégorie ÉQUIPE » de la feuille brute = nombre de tags dans le XML."""
    _, rows = PM.load_raw(raw_path)
    ri = PM.build_row_index(rows, equipes)
    inst = P._instances(xml_path)
    compte = {}
    for i in inst:
        compte[_n(i["code"])] = compte.get(_n(i["code"]), 0) + 1
    out = []
    for (cat, eq), vals in ri.items():
        if eq is None:
            continue
        tot = vals[-1] if isinstance(vals[-1], (int, float)) else 0
        x = compte.get(_n(cat + " " + eq), 0)
        if x and tot != x:
            out.append(f"À corriger : « {cat} {eq} » {int(tot)} dans la feuille brute, {x} dans le XML "
                       "(exports pas faits au même moment ?)")
    return out


def sommes_feuille(raw_path, equipes):
    """Une action taguée a au plus un joueur : la somme des colonnes joueurs (« 9. NOM ») ne peut pas
    dépasser le total de la ligne."""
    header, rows = PM.load_raw(raw_path)
    cols = [k for k, h in enumerate(header) if h and re.fullmatch(r"\d+\.\s*.+", str(h).strip())]
    out = []
    for label, vals in rows:
        tot = vals[-1]
        if not isinstance(tot, (int, float)):
            continue
        n = sum(vals[k] for k in cols if k < len(vals) and isinstance(vals[k], (int, float)))
        if n > tot:
            out.append(f"À corriger : « {' '.join(str(label).split())} » total {int(tot)} mais {int(n)} attribué(s) "
                       "aux joueurs (une action avec deux joueurs ?)")
    return out


def tirs(A, B, club, adv):
    out = []
    for nom, S in ((club, A), (adv, B)):
        if S["tirs"] != S["cadres"] + S["hc"] + S["contres"]:
            out.append(f"À corriger : {nom} {S['tirs']} tirs mais cadrés + hors cadre + contrés = "
                       f"{S['cadres'] + S['hc'] + S['contres']}")
        if S["buts"] > S["cadres"]:
            out.append(f"À corriger : {nom} {S['buts']} buts pour {S['cadres']} tirs cadrés")
    return out


def buts(A, B, club, adv, buts_club, buts_adv, xml_path):
    out = []
    for nom, S, liste in ((club, A, buts_club), (adv, B, buts_adv)):
        if liste is not None and len(liste) != S["buts"]:
            out.append(f"À corriger : {nom} {S['buts']} buts tagués, {len(liste)} dans la base buteurs")
        if xml_path:
            x = len(_instances(xml_path, nom, "But"))
            if x != S["buts"]:
                out.append(f"À corriger : {nom} {x} tags « But » dans le XML, {S['buts']} dans la feuille brute")
    return out


def passes(A, B, club, adv, buts_club, buts_adv):
    out = []
    for nom, S, liste in ((club, A, buts_club), (adv, B, buts_adv)):
        if not liste or not any("passeur" in b for b in liste):
            continue
        base = sum(1 for b in liste if b.get("passeur"))
        if base != S["passes_dec"]:
            out.append(f"À vérifier : {nom} {S['passes_dec']} passe(s) décisive(s) taguée(s), {base} dans la base "
                       "passes décisives")
    return out


def possession(poss):
    if not poss:
        return []
    out = []
    if poss["A"]["pct"] + poss["B"]["pct"] != 100:
        out.append(f"À vérifier : possession {poss['A']['pct']} % + {poss['B']['pct']} % ≠ 100 % (arrondis)")
    return out + [f"À vérifier : {a}" for a in poss.get("alertes", [])]


def temps_de_jeu(tdj):
    if not tdj:
        return []
    out = [f"À vérifier : {a}" for a in tdj.get("alertes", [])]
    c = tdj.get("controles") or {}
    for x in c.get("ecarts", []):
        out.append(f"À vérifier : {x['detail']} à {x['video']} (vidéo, {x['mt']}e MT)".replace("1e MT", "1re MT"))
    for x in c.get("trous", []):
        out.append(f"À vérifier : trou de {x['duree']} s sans phase ni Sortie de Jeu à {x['video']} (vidéo)")
    return out


TIRS = ("Tir Cadre", "Tir Cadré", "Tir HC", "Tir Contre", "Tir Contré", "Poteau")
# paires comptées deux fois si taguées sur la même action :
# pertes = Perte + Ballon rendu + Récup adverse ; passes loupées = PL + Interception adverse
DOUBLES = [("Perte de balle", "Recuperation", "pertes de balle"), ("Ballon Rendu", "Recuperation", "pertes de balle"),
           ("Passe Loupee", "Interception", "passes loupées")]
ACTIONS = ("BUT", "TIR", "POTEAU", "PERTE", "BALLON RENDU", "PASSE", "RECUPERATION", "INTERCEPTION", "DUEL",
           "FAUTE", "RELANCE", "CORNER", "COUP FRANC")


def doubles_comptes(xml_path, equipes):
    """Une même action taguée deux fois, ou dans deux catégories qui s'additionnent dans la même stat."""
    inst = P._instances(xml_path)
    out = []
    par = lambda cat, eq: [i for i in inst if _n(i["code"]) == _n(cat + " " + eq)]
    for eq in equipes:
        adv = next(e for e in equipes if e != eq)
        # tir tagué « But » + tag But : le but est compté deux fois dans les tirs cadrés
        buts = par("But", eq)
        for i in inst:
            c = _n(i["code"])
            if any(c == _n(t + " " + eq) for t in TIRS) and any(_n(l[0]) == _n("But " + eq) for l in i["labels"]):
                if any(abs(b["t"] - i["t"]) < 15 for b in buts):
                    out.append(f"À corriger : {i['code'].strip()} à {_vid(i['t'])} (vidéo) porte le descripteur « But {eq} » "
                               f"et un tag But {eq} existe : ce but est compté deux fois dans les tirs ({eq} a un tir "
                               "cadré de trop, et le gardien adverse un arrêt de trop)")
        for a, b, stat in DOUBLES:
            for x in par(a, eq):
                y = next((y for y in par(b, adv) if abs(y["t"] - x["t"]) <= 2), None)
                if y:
                    out.append(f"À vérifier : {a} {eq} et {b} {adv} à {_vid(x['t'])} (vidéo) : si c'est la même action, "
                               f"elle compte deux fois dans les {stat} de {eq}")
    # même tag d'action deux fois en moins d'une seconde (double clic)
    vus = {}
    for i in sorted(inst, key=lambda i: i["t"]):
        c = _n(i["code"])
        if not c.startswith(ACTIONS):
            continue
        k = (c, tuple(sorted(_n(l[0]) for l in i["labels"])))
        if k in vus and i["t"] - vus[k] < 1:
            out.append(f"À corriger : « {i['code'].strip()} » tagué deux fois à {_vid(i['t'])} (vidéo, double clic ?)")
        vus[k] = i["t"]
    return out


def gardiens(ps, club):
    """Arrêts = tirs cadrés subis - buts subis, pour chaque gardien du club."""
    out = []
    for s in ps.values():
        if s["equipe"] == club and s["gardien"] and s["arrets"] != s["tirs_cadres_subis"] - s["buts_subis"]:
            out.append(f"À corriger : {s['nom']} {s['arrets']} arrêts mais {s['tirs_cadres_subis']} tirs subis "
                       f"et {s['buts_subis']} buts")
    return out


def tout(ctx, raw_path, xml_path=None, tdj=None):
    """Lance tous les contrôles sur le contexte du rapport club. Renvoie la liste triée (À corriger d'abord)."""
    club, adv, A, B = ctx["club"], ctx["adv"], ctx["A"], ctx["B"]
    eqs = [club, adv]
    out = tirs(A, B, club, adv) + buts(A, B, club, adv, ctx.get("buts_club"), ctx.get("buts_adv"), xml_path)
    out += passes(A, B, club, adv, ctx.get("buts_club"), ctx.get("buts_adv"))
    out += sommes_feuille(raw_path, eqs)
    if xml_path:
        out += feuille_vs_xml(raw_path, xml_path, eqs) + coups_francs(xml_path, eqs) + doubles_comptes(xml_path, eqs)
    out += possession(ctx.get("poss")) + temps_de_jeu(tdj)
    vus = []
    for o in out:
        if o not in vus:
            vus.append(o)
    return sorted(vus, key=lambda s: not s.startswith("À corriger"))
