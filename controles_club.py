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
import localiser as LZ
import power_play



def _n(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return " ".join(s.split()).upper()


def _vid(t):
    """Temps vidéo comme la timeline Nacsport (1:17:17 au-delà d'une heure)."""
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def _mn(b):
    """Minute d'un but de la base (« 14' »)."""
    return str(b.get("minute", "?")).rstrip("'") + "'"


def _instances(xml_path, equipe, categorie):
    cle = _n(categorie + " " + equipe)
    return sorted((i for i in P._instances(xml_path) if _n(i["code"]) == cle), key=lambda i: i["t"])


def coups_francs(xml_path, equipes):
    """Chaque coup franc doit venir d'une faute subie de la même équipe (et inversement).
    Appariement dans l'ordre : une faute subie attend le coup franc suivant de la même équipe,
    tant qu'une autre faute subie de cette équipe n'arrive pas avant."""
    out = []
    for eq in equipes:
        # après une faute : coup franc, ou jet franc / penalty (6e faute et plus, faute dans la surface)
        suites = [c for cat in ("Coup Franc", "Jet Franc", "Penalty")
                  for c in _instances(xml_path, eq, cat)]
        ev = sorted([("F", f) for f in _instances(xml_path, eq, "Faute Subie")] +
                    [("C", c) for c in suites], key=lambda e: (e[1]["t"], e[0] != "F"))
        attente = None
        for k, i in ev:
            if k == "F":
                if attente:
                    qui = ", ".join(l[0] for l in attente["labels"]) or "joueur non tagué"
                    out.append(f"À vérifier : faute subie {eq} à {_vid(attente['t'])} (vidéo, faute de {qui}) sans "
                               f"coup franc, jet franc ou penalty {eq} derrière (avantage ou tag oublié)")
                attente = i
            elif attente:
                attente = None
            else:
                out.append(f"À vérifier : {i['code']} à {_vid(i['t'])} (vidéo) sans faute subie {eq} avant")
        if attente:
            qui = ", ".join(l[0] for l in attente["labels"]) or "joueur non tagué"
            out.append(f"À vérifier : faute subie {eq} à {_vid(attente['t'])} (vidéo, faute de {qui}) sans coup franc, "
                       f"jet franc ou penalty {eq} derrière (avantage ou tag oublié)")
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
                       "(exports pas faits au même moment) : réexporte les deux après la dernière modif dans Nacsport")
    return out


def sommes_feuille(raw_path, equipes, compo_path=None, xml_path=None):
    """Une action a au plus un joueur de chaque équipe : l'auteur, et parfois l'adversaire concerné
    (« Interception LAVAL » + le joueur des Artistes qui a perdu le ballon, « Tir Cadré » + le gardien).
    Pour chaque équipe, la somme de ses colonnes joueurs ne peut pas dépasser le total de la ligne."""
    header, rows = PM.load_raw(raw_path)
    groupes = {}
    if compo_path:
        compo = PM.load_compo(compo_path)
        col_map, _, _ = PM.build_column_map(header, {t: compo[t] for t in equipes if t in compo})
        for k, (team, _) in col_map.items():
            groupes.setdefault(team, []).append(k)
    if not groupes:   # sans compo : toutes les colonnes « 9. NOM » ensemble
        groupes = {None: [k for k, h in enumerate(header) if h and re.fullmatch(r"\d+\.\s*.+", str(h).strip())]}
    out = []
    for label, vals in rows:
        tot = vals[-1]
        if not isinstance(tot, (int, float)):
            continue
        for team, cols in groupes.items():
            n = sum(vals[k] for k in cols if k < len(vals) and isinstance(vals[k], (int, float)))
            if n > tot:
                qui = f" de {team}" if team else ""
                lib = ' '.join(str(label).split())
                ou = LZ.double_coches(xml_path, PM.load_compo(compo_path) if compo_path else {}, equipes, lib, team) \
                    if xml_path else []
                out.append(f"À corriger : « {lib} » total {int(tot)} mais {int(n)} attribué(s) aux joueurs{qui} : "
                           + (" ; ".join(o.lstrip("↳ ") for o in ou) if ou else
                              f"deux joueurs{qui} cochés sur une même action, à retrouver sur la ligne « {lib} »"))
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
        tags_ = LZ.tags(xml_path, "But", nom) if xml_path else []
        if liste is not None and len(liste) != S["buts"]:
            base = ", ".join(f"{_mn(b)} {b.get('joueur', '?')}" for b in liste) or "aucun"
            out.append(f"À corriger : {nom} {S['buts']} buts tagués, {len(liste)} dans la base buteurs. Base : {base}. "
                       f"Tags But : {' ; '.join(tags_) or 'aucun'}. Corrige la base buteurs ou ajoute / retire le tag")
        if xml_path:
            x = len(tags_)
            if x != S["buts"]:
                out.append(f"À corriger : {nom} {x} tags « But » dans le XML, {S['buts']} dans la feuille brute : "
                           f"réexporte la feuille brute et le XML après la dernière modif. Tags : {' ; '.join(tags_) or 'aucun'}")
    return out


def passes(A, B, club, adv, buts_club, buts_adv):
    out = []
    for nom, S, liste in ((club, A, buts_club), (adv, B, buts_adv)):
        if not liste or not any("passeur" in b for b in liste):
            continue
        base = sum(1 for b in liste if b.get("passeur"))
        if base != S["passes_dec"]:
            dans_base = ", ".join(f"{_mn(b)} {b['passeur']}" for b in liste if b.get("passeur"))
            out.append(f"À vérifier : {nom} {S['passes_dec']} passe(s) décisive(s) taguée(s), {base} dans la base "
                       f"passes décisives ({dans_base or 'aucune'}). Ajoute le tag « Passe Décisive {nom} » sur le "
                       "passeur ou corrige la base")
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
    for x in c.get("trous", []):
        out.append(f"À vérifier : Temps de jeu, {x['video']} (vidéo, {x['duree']} s) : aucune phase ni « Sortie de Jeu » "
                   "taguée, compté comme arrêt de jeu (ajoute la phase si le jeu continuait)")
    return out


TIRS = ("Tir Cadre", "Tir Cadré", "Tir HC", "Tir Contre", "Tir Contré", "Poteau")
ACTIONS = ("BUT", "TIR", "POTEAU", "PERTE", "BALLON RENDU", "PASSE", "RECUPERATION", "INTERCEPTION", "DUEL",
           "FAUTE", "RELANCE", "CORNER", "COUP FRANC")


def doubles_comptes(xml_path, equipes):
    """Même tag d'action posé deux fois en moins d'une seconde (double clic).
    Pas d'autre heuristique : la logique de comptage est celle du site (parse_match / controles),
    tags exclusifs, les descripteurs ne changent rien aux stats."""
    inst = P._instances(xml_path)
    out = []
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


def regles_site(raw_path, compo_path, equipes, xml_path=None, csc=None):
    """Les règles de cohérence du site (controles.controler), appliquées aux stats de parse_match.
    csc : {équipe: buts contre son camp de la base} ; comptés chez le gardien adverse, chez aucun joueur."""
    csc = csc or {}
    ps, ts, _, _ = PM.compute(raw_path, compo_path)
    compo = PM.load_compo(compo_path)
    # but pris en power play sans gardien coché : normal, il était sorti
    pp = power_play.buts_encaisses(xml_path, compo, equipes)
    out = []
    for eq in equipes:
        if eq not in compo:
            continue   # adversaire non tagué (rapport d'une seule équipe) ; joueurs hors compo : localiser.absents_compo
        adv = next(e for e in equipes if e != eq)
        J = [s for s in ps.values() if s["equipe"] == eq]
        G = [s for s in J if s["gardien"]]
        Gadv = [s for s in ps.values() if s["equipe"] == adv and s["gardien"]]
        # équipe sans feuille individuelle, ou adversaire non tagué (seuls les joueurs de l'équipe analysée
        # sont cochés : ses tirs et buts ne sont connus que par le gardien qui les subit)
        cles_ = ("tirs", "tirs_cadres", "buts", "duel_gagne", "duel_total", "perte_balle", "recuperation", "interception")
        if not J or not any(p.get(k, 0) for p in J if not p["gardien"] for k in cles_):
            continue
        for g in G:
            if g.get("relance_diff_ko", 0) > g["passe_loupee"]:
                ou = LZ.relances_sans_perte(xml_path, eq, adv, g["nom"]) if xml_path else []
                out.append(f"À corriger : {eq} / {g['nom']} : {g['relance_diff_ko']} relance(s) loupée(s) mais "
                           f"{g['passe_loupee']} passe(s) loupée(s) ou interception(s) adverse(s) avec lui coché. "
                           + (" ; ".join(o.lstrip("↳ ") for o in ou) if ou else
                              "Chaque relance loupée doit avoir un tag Passe Loupée ou Interception adverse avec le gardien"))
        for p in J:
            if p["tirs_cadres"] < p["buts"]:
                out.append(f"À corriger : {eq} / {p['nom']} : {p['buts']} but(s) pour {p['tirs_cadres']} tir(s) cadré(s). "
                           f"Tags But : {' ; '.join(LZ.tags(xml_path, 'But', eq)) if xml_path else '-'}")
        cadres = sum(p["tirs_cadres"] for p in J) + csc.get(eq, 0)
        subis = sum(g["tirs_cadres_subis"] for g in Gadv) + power_play.non_coches(pp[adv])
        if Gadv and cadres != subis:
            ou = LZ.croises(xml_path, compo, equipes, {"tirs", "buts"}, csc) if xml_path else []
            out.append(f"À corriger : {eq} {cadres} tirs cadrés mais {subis} tirs subis par les gardiens adverses. "
                       + (" ; ".join(o.lstrip("↳ ") for o in ou if f" {eq}" in o.split("»")[0]) or
                          "Chaque tir cadré doit avoir le tireur et le gardien adverse cochés"))
        buts = sum(p["buts"] for p in J) + csc.get(eq, 0)
        bs = sum(g["buts_subis"] for g in Gadv) + power_play.non_coches(pp[adv])
        if Gadv and buts != bs:
            ou = LZ.croises(xml_path, compo, equipes, {"buts"}, csc) if xml_path else []
            out.append(f"À corriger : {eq} {buts} buts joueurs mais {bs} buts subis par les gardiens adverses. "
                       + (" ; ".join(o.lstrip("↳ ") for o in ou if f" {eq}" in o.split("»")[0]) or
                          "Chaque but doit avoir le buteur et le gardien adverse cochés"))
        for g in G:
            if g["arrets"] != g["tirs_cadres_subis"] - g["buts_subis"]:
                out.append(f"À corriger : {g['nom']} {g['arrets']} arrêts ≠ {g['tirs_cadres_subis']} subis - {g['buts_subis']} buts")
    return out


def tout(ctx, raw_path, xml_path=None, tdj=None, compo_path=None):
    """Lance tous les contrôles sur le contexte du rapport club. Renvoie la liste triée (À corriger d'abord)."""
    club, adv, A, B = ctx["club"], ctx["adv"], ctx["A"], ctx["B"]
    eqs = [club, adv]
    out = tirs(A, B, club, adv) + buts(A, B, club, adv, ctx.get("buts_club"), ctx.get("buts_adv"), xml_path)
    out += passes(A, B, club, adv, ctx.get("buts_club"), ctx.get("buts_adv"))
    if compo_path:
        out += LZ.absents_compo(raw_path, xml_path, PM.load_compo(compo_path), eqs, club, ctx.get("nom_compo") or "Compo D1 .xlsx")
    out += LZ.une_seule_stat(raw_path, xml_path)
    out += sommes_feuille(raw_path, eqs, compo_path, xml_path)
    if compo_path:
        n_csc = lambda bb: sum(1 for b in bb or [] if str(b.get("joueur", "")).upper() == "CSC")
        out += regles_site(raw_path, compo_path, eqs, xml_path,
                           {club: n_csc(ctx.get("buts_club")), adv: n_csc(ctx.get("buts_adv"))})
    if xml_path:
        out += feuille_vs_xml(raw_path, xml_path, eqs) + coups_francs(xml_path, eqs) + doubles_comptes(xml_path, eqs)
    out += possession(ctx.get("poss")) + temps_de_jeu(tdj) + list(ctx.get("alertes_gardien_buts") or [])
    vus = []
    for o in out:
        if o not in vus:
            vus.append(o)
    return sorted(vus, key=lambda s: not s.startswith("À corriger"))
