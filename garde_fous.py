"""
Garde-fous du rapport : tout ce qui peut rendre un chiffre faux est signalé avant l'envoi.

Complète controles_club (totaux, XML, coups francs...) avec les croisements qui manquaient :
  - buteur affiché (base buteurs) = joueur coché sur le clip But, but par but ;
  - somme des joueurs = total de l'équipe, ligne par ligne : un tag sans joueur coché est retrouvé au temps vidéo ;
  - joueur coché sur une action alors qu'il n'est pas sur le terrain (boutons joueurs) = mauvais clic probable ;
  - buteur, passeur, gardien et nombre de joueurs sur le terrain à chaque but ;
  - base buteurs et base passes : score qui s'enchaîne, minutes, mi-temps, buteur différent du passeur ;
  - possession, zones, temps de jeu, noms des fiches, textes du bilan ;
  - relecture du PDF club : chaque chiffre imprimé = chiffre calculé.

Niveaux : « À corriger » (deux chiffres se contredisent), « À vérifier » (possible, à regarder à la vidéo),
« Non contrôlé » (source absente : le contrôle n'a pas pu tourner). Un contrôle qui plante est « À corriger » :
jamais un silence. Limite : un tag faux mais cohérent partout ne peut se voir qu'à la vidéo.
"""
import re
import unicodedata
from collections import Counter

import controles_tags as CT
import controles_momentum as CM
import controles_chiffres as CC
import localiser as LZ
import pages_match as P
import parse_match as PM

COR, VER, NON = "À corriger : ", "À vérifier : ", "Non contrôlé : "

# lignes où un joueur de l'équipe nommée doit être coché
AUTEUR = ["But", "Tir Cadré", "Tir HC", "Tir Contré", "Poteau", "Duel Gagné OFF", "Duel Perdu OFF", "Perte de balle",
          "Ballon Rendu", "Récupération", "Interception", "Passe Loupée", "Faute Subie", "Passe Désicive",
          "Passe Décisive", "Relance Facile Réussi", "Relance Difficile Réussi", "Relance Difficile Loupée"]
# lignes de l'adversaire où un joueur de l'équipe doit aussi être coché : (ligne, rôle)
VISAVIS = [("Duel Gagné OFF", "le défenseur"), ("Duel Perdu OFF", "le défenseur"),
           ("Récupération", "le joueur qui perd le ballon"), ("Interception", "le joueur qui fait la passe"),
           ("Faute Subie", "le joueur qui fait la faute"), ("Tir Cadré", "le gardien"), ("But", "le gardien")]


def _n(s):
    return LZ._n(s)


def _mn(b):
    return str(b.get("minute", "?")).rstrip("'") + "'"


class _Match:
    """Tout ce qui est relu une seule fois : feuille brute, compo, stats, XML."""

    def __init__(self, raw_path, compo_path, xml_path):
        self.compo = PM.load_compo(compo_path)
        header, rows = PM.load_raw(raw_path)
        self.ps, ts, _, _ = PM.compute(raw_path, compo_path)
        self.equipes = list(ts)
        self.ri = PM.build_row_index(rows, self.equipes)
        self.col, _, _ = PM.build_column_map(header, {e: self.compo.get(e, []) for e in self.equipes})
        self.inst = sorted(P._instances(xml_path), key=lambda i: i["t"]) if xml_path else []
        self.qui = {(int(p["numero"]), _n(nm)): (e, p["nom"]) for e in self.equipes for p in self.compo.get(e, [])
                    for nm in filter(None, (p["nom"], p.get("alias")))}

    def adv(self, eq):
        return next(e for e in self.equipes if e != eq)

    def coches(self, i, eq):
        """Joueurs de l'équipe cochés sur un tag (sans les cases terrain T_)."""
        out = []
        for lab, _ in i["labels"]:
            j = LZ._joueur(lab)
            if j:
                e, nom = self.qui.get(LZ._rattacher(j, self.qui), (None, None))
                if e == eq:
                    out.append(nom)
        return out

    def clips(self, cat, eq):
        return [i for i in self.inst if _n(i["code"]) == _n(f"{cat} {eq}")]

    def somme(self, cat, ligne, eq):
        return sum(PM.get_val(self.ri, cat, ligne, k) for k, (e, _) in self.col.items() if e == eq)

    def taguee(self, eq):
        """L'équipe a-t-elle ses joueurs cochés (feuille individuelle) ? Moins de la moitié des actions = non."""
        cats = ("Tir Cadré", "Tir HC", "Tir Contré", "Perte de balle", "Passe Loupée", "Récupération", "Interception")
        tot = sum(PM.get_total(self.ri, c, eq) for c in cats)
        return bool(tot) and sum(self.somme(c, eq, eq) for c in cats) * 2 >= tot


# ------------------------------------------------------------------ feuille brute et XML
def sans_joueur(m, eq, n_csc=0, n_pp=0):
    """Action comptée au total de l'équipe mais à aucun joueur : la somme des joueurs ne fait plus le total."""
    out, adv = [], m.adv(eq)
    lignes = [(c, eq, f"le joueur {eq}") for c in AUTEUR] + [(c, adv, f"{r} ({eq})") for c, r in VISAVIS]
    for cat, ligne, role in lignes:
        tot, n = PM.get_total(m.ri, cat, ligne), m.somme(cat, ligne, eq)
        if cat == "But":
            tot -= n_csc if ligne == eq else n_pp      # contre son camp : aucun buteur ; power play : gardien sorti
        if n >= tot:
            continue
        ou = [LZ._tag(i) for i in m.clips(cat, ligne) if not m.coches(i, eq)]
        k = int(tot - n)
        out.append(f"{COR}« {cat} {ligne} » : {k} action{'s' if k > 1 else ''} sans {role} coché, donc au total de l'équipe "
                   f"mais chez aucun joueur ({int(n)} sur {int(tot)}). "
                   + (("Coche-le ici : " + " ; ".join(ou[:8])) if ou else "Ligne à reprendre dans Nacsport"))
    return out


def buteurs(m, eq, base):
    """Buteur de la base (affiché en couverture) = joueur coché sur le but (tableau des joueurs), but par but."""
    if not base:
        return []
    out = []
    csc = lambda b: str(b.get("joueur", "")).upper() == "CSC"
    clips = m.clips("But", eq)
    if clips and len(clips) == len(base):
        for b, c in zip(sorted(base, key=lambda b: int(_mn(b)[:-1])), clips):
            vus = m.coches(c, eq)
            if csc(b):
                if vus:
                    out.append(f"{COR}{eq}, but contre son camp à la {_mn(b)} : {', '.join(vus)} est coché sur le clip But "
                               f"({LZ._tag(c)}), décoche-le")
            elif vus != [b["joueur"]]:
                out.append(f"{COR}{eq}, but de la {_mn(b)} : {b['joueur']} dans la base buteurs, "
                           f"{', '.join(vus) or 'personne'} coché sur le clip But ({LZ._tag(c)}). "
                           "Ses buts, tirs et tirs cadrés sont faux tant que ce n'est pas le même joueur")
    tags = Counter({s["nom"]: s["buts"] for s in m.ps.values() if s["equipe"] == eq and s["buts"]})
    attendu = Counter(b["joueur"] for b in base if not csc(b))
    if tags != attendu:
        diff = [f"{x} {attendu.get(x, 0)} dans la base, {tags.get(x, 0)} dans le tableau des joueurs"
                for x in sorted(set(tags) | set(attendu)) if tags.get(x, 0) != attendu.get(x, 0)]
        if not out:
            out.append(f"{COR}{eq}, buts par joueur : " + " ; ".join(diff))
    return out


def passeurs(m, eq, base):
    """Même nombre de passes décisives, mais pas les mêmes passeurs."""
    if not base or not any("passeur" in b for b in base):
        return []
    att = Counter(b["passeur"] for b in base if b.get("passeur"))
    tag = Counter()
    for k, (e, nom) in m.col.items():
        if e == eq:
            v = PM.get_val(m.ri, "Passe Désicive", eq, k) + PM.get_val(m.ri, "Passe Décisive", eq, k)
            if v:
                tag[nom] += v
    out = []
    if tag and sum(att.values()) == sum(tag.values()) and att != tag:
        txt = lambda c: ", ".join(f"{x} {int(n)}" for x, n in sorted(c.items())) or "aucun"
        out.append(f"{COR}{eq}, passeurs différents : base passes décisives {txt(att)} ; tags Nacsport {txt(tag)}")
    for b in base:
        if b.get("passeur") and b["passeur"] == b.get("joueur"):
            out.append(f"{COR}{eq}, but de la {_mn(b)} : {b['passeur']} est à la fois buteur et passeur")
        if (b.get("origine") or "") in ("", "Non renseignée"):
            out.append(f"{VER}{eq}, but de la {_mn(b)} : origine du but vide dans la base buteurs")
    return out


def tir_double(m, eq):
    """Un but n'est jamais tagué aussi « Tir Cadré » : sinon le tir compte deux fois."""
    out = []
    tirs = m.clips("Tir Cadré", eq)
    for b in m.clips("But", eq):
        for t in tirs:
            if abs(t["t"] - b["t"]) < 1.5 and set(m.coches(t, eq)) == set(m.coches(b, eq)):
                out.append(f"{VER}« Tir Cadré » et « But » du même joueur au même moment, le tir compte deux fois : "
                           f"{LZ._tag(t)} et {LZ._tag(b)}. Retire le Tir Cadré si c'est la même frappe")
    return out


def hors_terrain(m, eq, tdj, marge=3):
    """Joueur coché sur une action alors que son bouton le donne sur le banc : mauvais clic ou bouton mal fermé.
    C'est le seul moyen automatique de voir une erreur de joueur qui reste cohérente partout ailleurs."""
    pres = (tdj or {}).get("presences") or {}
    if not pres or not m.inst:
        return []
    cats = {_n(f"{c} {eq}") for c in AUTEUR} | {_n(f"{c} {m.adv(eq)}") for c, _ in VISAVIS}
    out = []
    for i in m.inst:
        if _n(i["code"]) not in cats:
            continue
        for nom in m.coches(i, eq):
            p = pres.get(nom)
            if p is None:
                out.append(f"{VER}{nom} est coché à {LZ._tag(i)} mais n'a aucun bouton de temps de jeu")
            elif not p["gardien"] and p["iv"] and not any(a - marge <= i["fin"] and i["t"] <= z + marge for a, z in p["iv"]):
                sur = [n for n, q in pres.items() if not q["gardien"] and any(a <= i["t"] <= z for a, z in q["iv"])]
                out.append(f"{VER}{nom} est coché à {LZ._tag(i)} mais il n'est pas sur le terrain à ce moment "
                           f"(sur le terrain : {', '.join(sur) or '?'}). Mauvais joueur coché, ou bouton de temps de jeu à revoir")
    return out


def gardien_sorti(buts, eq):
    """But pris en power play alors que la case terrain T_ du gardien est cochée : l'un des deux est faux."""
    return [f"{VER}{eq}, but encaissé à {LZ.vid(b['t'])} (vidéo, ID {b['id']}) : power play, mais T_{b['coches_T'][0]} est coché sur le "
            "terrain. Le but n'est pas compté au gardien : décoche-le, ou retire le descripteur Power Play" for b in buts if b["coches_T"]]


# ------------------------------------------------------------------ bases buteurs et passes
def _lignes_match(path, club, adv, journee, prefixe):
    wb = PM.charger_classeur(path)
    s = next((x for x in wb.sheetnames if x.strip().upper().startswith(prefixe) or x.strip().upper() == prefixe), None)
    if s is None:
        return []
    rows = list(wb[s].iter_rows(values_only=True))
    tete = [str(h).strip() if h else "" for h in rows[0]]
    off = {PM._eq(PM.official(club)), PM._eq(PM.official(adv))}
    out = []
    for k, r in enumerate(rows[1:], 2):
        d = {h: r[i] for i, h in enumerate(tete) if h and i < len(r)}
        if d.get("journee") is not None and PM._same_journee(d["journee"], journee) and d.get("minute") not in (None, "") \
                and {PM._eq(d.get("equipe_domicile")), PM._eq(d.get("equipe_exterieure"))} == off:
            out.append((k, d))
    return out


def bases(goals_path, passes_path, club, adv, journee):
    """La base buteurs raconte un match possible : le score s'enchaîne, les minutes montent, la mi-temps est la bonne."""
    out, sa, sb, prec = [], 0, 0, 0
    L = _lignes_match(goals_path, club, adv, journee, "BUT D1")
    ent = lambda v: int(v) if isinstance(v, (int, float)) else None
    for k, d in L:
        ou = f"base buteurs ligne {k} ({d['minute']}', {d.get('joueur')})"
        mn = ent(d["minute"])
        if mn is None or not 1 <= mn <= 50:
            out.append(f"{COR}{ou} : minute « {d['minute']} » impossible")
            continue
        if mn < prec:
            out.append(f"{COR}{ou} : but placé après celui de la {prec}'")
        prec = mn
        per = ent(d.get("periode"))
        if per in (1, 2) and ((per == 1 and mn > 20) or (per == 2 and mn <= 20)):
            out.append(f"{COR}{ou} : période {per} pour une {mn}e minute")
        avant = (ent(d.get("score_dom_avant")), ent(d.get("score_ext_avant")))
        apres = (ent(d.get("score_dom_apres")), ent(d.get("score_ext_apres")))
        if None not in avant and avant != (sa, sb):
            out.append(f"{COR}{ou} : score avant le but {avant[0]}-{avant[1]}, il devrait être {sa}-{sb}")
        dom = PM._eq(d.get("equipe_marque")) == PM._eq(d.get("equipe_domicile"))
        sa, sb = sa + dom, sb + (not dom)
        if None not in apres and apres != (sa, sb):
            out.append(f"{COR}{ou} : score après le but {apres[0]}-{apres[1]}, il devrait être {sa}-{sb}")
        if d.get("equipe_encaisse") and PM._eq(d["equipe_encaisse"]) == PM._eq(d.get("equipe_marque")):
            out.append(f"{COR}{ou} : la même équipe marque et encaisse")
    if passes_path:
        for eq in (club, adv):
            buts = sorted(ent(d["minute"]) or 0 for _, d in L if PM._eq(d.get("equipe_marque")) == PM._eq(PM.official(eq)))
            pas = sorted(ent(d["minute"]) or 0 for _, d in _lignes_match(passes_path, club, adv, journee, eq.upper()))
            if buts != pas and (pas or eq == club):
                t = lambda x: ", ".join(f"{v}'" for v in x) or "aucune"
                out.append(f"{COR}{eq}, minutes différentes entre les deux bases : buts {t(buts)} ; passes décisives {t(pas)} "
                           "(« x » pour un but sans passeur)")
    return out


# ------------------------------------------------------------------ contexte du rapport club
def terrain(ctx, buts_chrono, compo_club):
    """À chaque but : 4 joueurs du club (5 en power play), le buteur et le passeur dedans, un gardien connu."""
    out, noms = [], {p["nom"] for p in compo_club}
    for b in buts_chrono:
        quand = f"but {'marqué' if b['pour'] else 'encaissé'} à la {_mn(b)}"
        if not b.get("champ"):
            out.append(f"{NON}{quand} : joueurs sur le terrain inconnus (boutons joueurs ou cases T_ du clip But)")
            continue
        etr = [x for x in b["champ"] if x not in noms]
        if etr:
            out.append(f"{COR}{quand} : {', '.join(etr)} sur le terrain mais absent de la compo {ctx['club']}")
        att = 5 if b.get("gardien") == "Power play" else 4
        if len(b["champ"]) != att:
            out.append(f"{VER}{quand} : {len(b['champ'])} joueurs de champ sur le terrain ({', '.join(b['champ'])}), {att} attendus"
                       + (" en power play" if att == 5 else "") + ", sauf expulsion")
        if b["pour"]:
            gks = {g["nom"] for g in ctx["gardiens"]}
            for role, x in (("buteur", b.get("joueur")), ("passeur", b.get("passeur"))):
                if x and x != "CSC" and x not in gks and x not in b["champ"]:
                    out.append(f"{COR}{quand} : le {role} {x} n'est pas sur le terrain ({', '.join(b['champ'])})")
        if not b.get("gardien"):
            out.append(f"{VER}{quand} : gardien inconnu")
    return out


def gardiens(ctx, buts_chrono):
    """Buts encaissés : tableau du gardien, page des buts et score disent la même chose."""
    out, G, B = [], ctx["gardiens"], ctx["B"]
    if not G:
        return [f"{COR}aucun gardien {ctx['club']} dans le rapport"]
    pp = sum(g.get("buts_pp", 0) for g in G)
    pp_page = sum(1 for b in buts_chrono if not b["pour"] and b.get("gardien") == "Power play")
    if sum(g["buts"] for g in G) + pp_page != B["buts"]:
        out.append(f"{COR}buts encaissés : {sum(g['buts'] for g in G)} par les gardiens + {pp_page} en power play, {B['buts']} au score")
    if sum(g["subis"] for g in G) + pp != B["cadres"]:
        out.append(f"{COR}tirs cadrés subis : {sum(g['subis'] for g in G)} par les gardiens + {pp} but(s) en power play, "
                   f"{B['cadres']} tirs cadrés {ctx['adv']}")
    if buts_chrono and all(b.get("gardien") for b in buts_chrono):
        for g in G:
            c = sum(1 for b in buts_chrono if not b["pour"] and b["gardien"] == g["nom"])
            if c != g["buts"]:
                out.append(f"{COR}{g['nom']} : {g['buts']} but(s) encaissé(s) sur sa fiche, {c} quand il est dans le but (page des buts)")
    for g in G:
        if g["arrets"] + g["buts"] != g["subis"]:
            out.append(f"{COR}{g['nom']} : {g['arrets']} arrêts + {g['buts']} buts ≠ {g['subis']} tirs cadrés subis")
    return out


def sommes(ctx):
    """Tableau des joueurs + gardiens = face-à-face, pour chaque colonne."""
    out, A, J, G = [], ctx["A"], ctx["joueurs"], ctx["gardiens"]
    csc = sum(1 for b in ctx.get("buts_club") or [] if b.get("joueur") == "CSC")
    s = lambda k, i=None: sum(j[k] if i is None else j[k][i] for j in J + G)
    rel_ko = sum(g["rel_dtot"] - g["rel_dok"] for g in G)
    lignes = [("Buts", s("buts_m") + csc, A["buts"]), ("Tirs", s("tirs") + csc, A["tirs"]), ("Tirs cadrés", s("cadres") + csc, A["cadres"]),
              ("Tirs hors cadre", s("hc"), A["hc"]), ("Tirs contrés", s("contres"), A["contres"]),
              ("Pertes de balle", s("pertes"), A["pertes"]), ("Récupérations", s("recup"), A["recup"]),
              ("Interceptions", s("inter"), A["inter"]),
              ("Passes loupées", sum(j["pl"] for j in J) + sum(g["pl_jeu"] for g in G) + rel_ko, A["passes_loupees"]),
              ("Duels offensifs gagnés", s("doff", 0), A["duels_off"][0]), ("Duels offensifs joués", s("doff", 1), A["duels_off"][1]),
              ("Duels défensifs gagnés", s("ddef", 0), A["duels_def"][0]), ("Duels défensifs joués", s("ddef", 1), A["duels_def"][1]),
              ("Fautes subies", s("fs"), A["fautes_subies"]), ("Fautes commises", s("fc"), A["fautes_commises"])]
    for lib, n, tot in lignes:
        if n != tot:
            out.append(f"{COR}{lib} : {n} en additionnant joueurs et gardien, {tot} dans le face-à-face")
    for j in J:
        if j["cadres"] + j["hc"] + j["contres"] != j["tirs"]:
            out.append(f"{COR}{j['nom']} : cadrés + hors cadre + contrés ≠ {j['tirs']} tirs")
        if j["doff"][0] > j["doff"][1] or j["ddef"][0] > j["ddef"][1]:
            out.append(f"{COR}{j['nom']} : plus de duels gagnés que joués")
    B = ctx["B"]
    if A["duels_t"] != B["duels_t"] or A["duels_g"] + B["duels_g"] != A["duels_t"]:
        out.append(f"{COR}duels : {A['duels_g']} + {B['duels_g']} gagnés pour {A['duels_t']} et {B['duels_t']} joués")
    return out


def temps(ctx, tdj, compo_club):
    if not tdj:
        return []
    out, noms = [], {p["nom"] for p in compo_club}
    par = {j["nom"]: j for j in tdj["joueurs"] if j["total"] > 0}
    for nom, j in par.items():
        if nom not in noms:
            out.append(f"{COR}temps de jeu : {nom} n'est pas dans la compo {ctx['club']}")
        if j["mt1"] > 1201 or j["mt2"] > 1201:
            out.append(f"{COR}temps de jeu : {nom} a plus de 20:00 sur une mi-temps")
        if abs(j["mt1"] + j["mt2"] - j["total"]) > 1:
            out.append(f"{COR}temps de jeu : {nom}, 1re + 2e mi-temps ≠ total")
    for mt in ("mt1", "mt2"):
        t = sum(j[mt] for j in par.values())
        if abs(t - 6000) > 30:
            out.append(f"{VER}temps de jeu : {int(t // 60)}:{int(t % 60):02d} au total en {'1re' if mt == 'mt1' else '2e'} mi-temps, "
                       "100:00 attendu (5 joueurs, 20 min), sauf expulsion")
    for j in ctx["joueurs"] + ctx["gardiens"]:
        if j["nom"] not in par:
            out.append(f"{COR}{j['nom']} a des actions dans le match mais aucun temps de jeu")
    return out


def possession(ctx):
    p = ctx.get("poss")
    if not p:
        return []
    out, a, b = [], p["A"], p["B"]
    if round(a["sec"] + b["sec"]) != 2400:
        out.append(f"{COR}possession : {a['mmss']} + {b['mmss']} ne font pas 40:00")
    for k, lib in (("pct", "match"), ("pct_mt1", "1re mi-temps"), ("pct_mt2", "2e mi-temps")):
        if (k == "pct" or p.get("mt")) and a[k] + b[k] != 100:
            out.append(f"{COR}possession, {lib} : {a[k]} % + {b[k]} % ≠ 100 %")
    if p.get("mt") and not min(a["pct_mt1"], a["pct_mt2"]) - 1 <= a["pct"] <= max(a["pct_mt1"], a["pct_mt2"]) + 1:
        out.append(f"{COR}possession : {a['pct']} % sur le match, mais {a['pct_mt1']} % et {a['pct_mt2']} % par mi-temps")
    for nom, x, S in ((ctx["club"], a, ctx["A"]), (ctx["adv"], b, ctx["B"])):
        if x["n"] != S["possessions"]:
            out.append(f"{COR}{nom} : {x['n']} possessions sur la page Temps avec le ballon, {S['possessions']} dans le face-à-face "
                       "(tag resté ouvert plus de 2 min, ou exports pas faits au même moment)")
    return out


def zones(ctx):
    z = ctx.get("zones")
    if not z or z.get("sans_zone") or z.get("sans_joueur"):
        return []          # déjà signalé, ballon par ballon
    out = []
    if sum(z["zones"].values()) != z["total"]:
        out.append(f"{COR}zones : {sum(z['zones'].values())} ballons placés pour {z['total']} perdus")
    att = {_n(j["nom"]): j["pertes"] + j["pl"] for j in ctx["joueurs"]}
    att.update({_n(g["nom"]): g["pertes"] + g["pl_jeu"] + g["rel_dtot"] - g["rel_dok"] for g in ctx["gardiens"]})
    vus = {_n(j["nom"]): j["total"] for j in z["joueurs"]}
    for nom in sorted(set(att) | set(vus)):
        if att.get(nom, 0) != vus.get(nom, 0):
            out.append(f"{COR}{nom} : {vus.get(nom, 0)} ballons perdus sur la page des zones, {att.get(nom, 0)} dans le tableau "
                       "(pertes + passes loupées)")
    return out


def noms(ctx, compo_club):
    """Le nom affiché sur la fiche contient le nom de la compo, lettre pour lettre (SACKO / SAKO)."""
    out = []
    alias = {p["nom"]: p.get("alias") for p in compo_club}
    for nom, p in (ctx.get("profils") or {}).items():
        aff = PM._mots(p.get("nom_complet"))
        if not any(PM._mots(x) and PM._mots(x) <= aff for x in (nom, alias.get(nom)) if x):
            out.append(f"{COR}{nom} s'écrit « {p.get('nom_complet')} » sur sa fiche : corrige la colonne nom du fichier des fiches joueurs, "
                       "ou la compo")
    nums = Counter(str(p["numero"]) for p in compo_club)
    for j in ctx["joueurs"] + ctx["gardiens"]:
        if nums.get(str(j.get("num")), 0) > 1:
            out.append(f"{COR}le n°{j['num']} est porté par plusieurs joueurs dans la compo")
    return list(dict.fromkeys(out))


STATS = [("tirs", "tirs?", True), ("cadres", "tirs? cadrés?", True), ("hc", "tirs? hors cadre", False), ("contres", "tirs? contrés?", False),
         ("duels_g", "duels? gagnés?", True), ("recup", "récupérations?", True), ("inter", "interceptions?", True),
         ("possessions", "possessions?", True), ("touche_off", "touches? offensives?", True), ("touche_def", "touches? défensives?", None),
         ("corners", "corners?", True), ("trans", "transitions? offensives?", True), ("coups_francs", "coups? francs?", None),
         ("pertes", "pertes? de balle", False), ("passes_loupees", "passes? loupées?", False),
         ("fautes_commises", "fautes? commises?", False), ("buts", "buts?", True)]
# mots dont la forme sans accent n'existe pas en français (« contre », « marque », « cadres » restent donc permis)
ACCENTS = ("efficacité récupération récupérations récupéré défense défensif défensive défensifs défensives décisif décisive décisives "
           "arrêt arrêts pénalité égalité réussite réussi réussis réussie réussies élevé élevée début créer équipe équipes intensité "
           "qualité sécurité maîtrise fébrilité générosité première deuxième période très après même").split()


def textes(ctx, plus, moins):
    """Bilan de la page 2 (souvent écrit à la main) : chiffres exacts, dans la bonne colonne, mots accentués."""
    out, A, B = [], ctx["A"], ctx["B"]
    connus = {v for S in (A, B) for v in S.values() if isinstance(v, int)} | {A["pct_cadres"], B["pct_cadres"], A["pct_duels"], B["pct_duels"]}
    connus |= {x for S in (A, B) for v in S.values() if isinstance(v, tuple) for x in v}
    for p in (ctx.get("poss") or {}).values():
        if isinstance(p, dict):
            connus |= {p.get(k) for k in ("pct", "pct_mt1", "pct_mt2", "moy")}
    for j in ctx["joueurs"] + ctx["gardiens"]:
        connus |= {v for v in j.values() if isinstance(v, int)}
    sans = {_n(w): w for w in ACCENTS}
    for col, liste in (("Ce qui a marché", plus), ("Là où ça a péché", moins)):
        for x in liste or []:
            t = f"{x.get('n', '')} {x.get('texte', '')}".strip()
            trouve = False
            for k, lib, haut in STATS:
                r = re.match(rf"(\d+)\s+{lib}\s+contre\s+(\d+)\b", t, re.I)
                if not r:
                    continue
                trouve = True
                a, b = int(r.group(1)), int(r.group(2))
                if (a, b) != (A[k], B[k]):
                    out.append(f"{COR}bilan page 2, « {t} » : les chiffres du match sont {A[k]} contre {B[k]}")
                elif haut is not None and a != b and ((a > b) == haut) != (col == "Ce qui a marché"):
                    out.append(f"{VER}bilan page 2, « {t} » est dans la colonne « {col} »")
            if not trouve:
                inc = [v for v in re.findall(r"\d+", t) if int(v) not in connus and int(v) > 2]
                if inc:
                    out.append(f"{VER}bilan page 2, « {t} » : {', '.join(inc)} ne correspond à aucun chiffre du rapport")
            fautes = [f"{w} (écrire {sans[_n(w)]})" for w in re.findall(r"[A-Za-zÀ-ÿ]+", t)
                      if _n(w) in sans and w.lower() != sans[_n(w)] and w.lower() == _n(w).lower()]
            if fautes:
                out.append(f"{COR}bilan page 2, accent oublié : {', '.join(fautes)}")
            if re.search(r"\s{2,}|\s[,.]|\b(\w{2,}) \1\b|·|—", t, re.I):
                out.append(f"{VER}bilan page 2, « {t} » : espace en trop, mot répété ou signe à retirer")
    return out


# ------------------------------------------------------------------ relecture du PDF club
INTERDITS = re.compile(r"^(nan|none|inf|-inf|null|undefined)$|\?\?|\{\{|\}\}", re.I)


def _lignes(page, tol=5):
    """Lignes de la page : [(y, [(x0, mot)])], de haut en bas."""
    out = []
    for m in sorted(page.get_text("words"), key=lambda m: ((m[1] + m[3]) / 2, m[0])):
        y = (m[1] + m[3]) / 2
        if out and abs(out[-1][0] - y) <= tol:
            out[-1][1].append((m[0], m[4]))
        else:
            out.append((y, [(m[0], m[4])]))
    return [(y, [t for _, t in sorted(l)]) for y, l in out]


def relire_pdf(pdf_path, ctx, fiches, sections=None, nb_cartes=0):
    """Relit le PDF comme l'entraîneur : numérotation, valeurs anormales, et chaque chiffre imprimé = chiffre calculé."""
    import pymupdf
    out, doc = [], pymupdf.open(pdf_path)
    vois = lambda k: sections is None or k in sections
    pages = []
    for i, page in enumerate(doc, 1):
        w, h = page.rect.width, page.rect.height
        mots = page.get_text("words")
        pages.append((_n(page.get_text()), _lignes(page)))
        if len(mots) < 5:
            out.append(f"{COR}PDF page {i} : page vide")
            continue
        pied = [m[4] for m in mots if m[1] > 0.93 * h and re.fullmatch(r"\d{2}", m[4])]
        if (i > 1 or pied) and (not pied or pied[-1] != f"{i:02d}") and not (i == 1 and vois("couverture")):
            out.append(f"{COR}PDF page {i} : numéro « {pied[-1] if pied else 'absent'} » au lieu de {i:02d}")
        mauvais = sorted({m[4] for m in mots if INTERDITS.search(m[4])})
        if mauvais:
            out.append(f"{COR}PDF page {i} : valeur anormale affichée ({', '.join(mauvais)})")
        dehors = [m[4] for m in mots if m[0] < 0 or m[2] > w or m[1] < 0 or m[3] > h]
        if dehors:
            out.append(f"{COR}PDF page {i} : texte coupé au bord ({' '.join(dehors[:5])})")

    def page_de(*cles):
        return next((l for t, l in pages if all(c in t for c in cles)), None)

    def absente(lib):
        out.append(f"{COR}PDF : page « {lib} » cochée mais absente ou illisible")

    A, B = ctx["A"], ctx["B"]
    if vois("couverture"):
        t = pages[0][0]
        if f"{A['buts']} {B['buts']}" not in t.replace("-", " ").replace("  ", " "):
            out.append(f"{COR}PDF couverture : score {A['buts']}-{B['buts']} introuvable")
        for b in (ctx.get("buts_club") or []) + (ctx.get("buts_adv") or []):
            if _n(b["joueur"]) not in t or _mn(b) not in t:
                out.append(f"{COR}PDF couverture : but {_mn(b)} {b['joueur']} absent")
    if vois("essentiel"):
        L = page_de("FACE-A-FACE")
        if L is None:
            absente("L'essentiel du match")
        else:
            txt = [_n(" ".join(l)) for _, l in L]
            for lib, k in (("BUTS", "buts"), ("TIRS", "tirs"), ("TIRS CADRES", "cadres"), ("TIRS HORS CADRE", "hc"), ("TIRS CONTRES", "contres"),
                           ("POSSESSIONS", "possessions"), ("DUELS GAGNES", "duels_g"), ("PERTES DE BALLE", "pertes"), ("RECUPERATIONS", "recup"),
                           ("PASSES LOUPEES", "passes_loupees"), ("INTERCEPTIONS", "inter"), ("FAUTES COMMISES", "fautes_commises"),
                           ("COUPS FRANCS", "coups_francs"), ("CORNERS", "corners")):
                if f"{A[k]} {lib} {B[k]}" not in txt:
                    out.append(f"{COR}PDF face-à-face : « {A[k]} {lib.lower()} {B[k]} » introuvable")
    if vois("joueurs"):
        L = page_de("PERTES", "RECUP.", "INTER.", "DUELS", "FAUTES", "JOUEUR")
        if L is None:
            absente("Les joueurs")
        else:
            txt = [" ".join(l).replace(" / ", "/").replace(" %", "%") for _, l in L]
            for j in ctx["joueurs"]:
                pct = f"{j['pct']}%" if j["pct"] is not None else "-"
                att = (f"{j['num']} {j['nom']} {j['buts']} {j['tirs']} {j['cadres']} {pct} {j['pertes']} {j['pl']} {j['recup']} {j['inter']} "
                       f"{j['doff'][0]}/{j['doff'][1]} {j['ddef'][0]}/{j['ddef'][1]} {j['fs']}/{j['fc']}")
                if att not in txt:
                    lu = next((t for t in txt if f" {j['nom']} " in f" {t} "), "ligne absente")
                    out.append(f"{COR}PDF tableau des joueurs : lu « {lu} », calculé « {att} »")
    if vois("temps_jeu") and ctx.get("tdj"):
        L = page_de("TEMPS DE JEU", "1RE MT", "REPARTITION")
        if L is None:
            absente("Temps de jeu")
        else:
            txt = [" ".join(l).replace(" GB", "") for _, l in L]
            for j in ctx["tdj"]["joueurs"]:
                if not any(t.startswith(f"{j['num']} {j['nom']}") and t.endswith(f"{j['t1']} {j['t2']} {j['tt']}") for t in txt):
                    out.append(f"{COR}PDF temps de jeu : ligne de {j['nom']} différente du calcul ({j['t1']} {j['t2']} {j['tt']})")
    if vois("fiches_joueurs"):
        for f in fiches or []:
            cle = "DANS LE BUT" if f["gardien"] else "DEFENSE ET BALLON"
            L = next((l for t, l in pages if cle in t and _n(f["nom_famille"]) in t
                      and _n(f["prenom"]) in t and any(l_[:1] == [str(f["num"])] for _, l_ in l)), None)
            if L is None:
                absente(f"fiche de {f['nom']}")
                continue
            txt = [" ".join(l) for _, l in L]
            lignes = [x for _, bloc in f["blocs"] for x in bloc] if f["gardien"] else f["attaque"] + f["defense"]
            for x in lignes:
                if not any(t.startswith(f"{x['lib']} {x['val']}") for t in txt):
                    out.append(f"{COR}PDF fiche {f['nom']} : « {x['lib']} {x['val']} » introuvable")
            tuiles = " ".join(txt)
            for x in f["tuiles"]:
                if x["v"] not in tuiles:
                    out.append(f"{COR}PDF fiche {f['nom']} : {x['l']} « {x['v']} » introuvable")
    return out


# ------------------------------------------------------------------ lancement
def _lancer(controles):
    """Un contrôle qui plante est une erreur affichée, jamais un silence."""
    out = []
    for lib, fn in controles:
        try:
            out += fn()
        except Exception as e:
            out.append(f"{COR}contrôle « {lib} » non terminé ({type(e).__name__} : {e}), ce point n'est pas vérifié")
    return list(dict.fromkeys(out))


def club(ctx, raw_path, compo_path, xml_path=None, tdj=None, goals_path=None, passes_path=None, pdf_path=None,
         sections=None, bilan=None):
    """Tous les garde-fous du rapport club, « À corriger » d'abord."""
    m = _Match(raw_path, compo_path, xml_path)
    c, adv = ctx["club"], ctx["adv"]
    compo = m.compo.get(c, [])
    bc = ctx.get("buts_chrono") or []
    n_csc = lambda bb: sum(1 for b in bb or [] if b.get("joueur") == "CSC")
    n_pp = sum(1 for b in bc if not b["pour"] and b.get("gardien") == "Power play")
    L = [("actions sans joueur", lambda: sans_joueur(m, c, n_csc(ctx.get("buts_club")), n_pp)),
         ("buteurs", lambda: buteurs(m, c, ctx.get("buts_club"))),
         ("passeurs", lambda: passeurs(m, c, ctx.get("buts_club"))),
         ("joueur coché hors du terrain", lambda: hors_terrain(m, c, tdj)),
         ("sommes", lambda: sommes(ctx)), ("gardiens", lambda: gardiens(ctx, bc)),
         ("terrain aux buts", lambda: terrain(ctx, bc, compo)), ("temps de jeu", lambda: temps(ctx, tdj, compo)),
         ("possession", lambda: possession(ctx)), ("zones", lambda: zones(ctx)), ("noms", lambda: noms(ctx, compo)),
         ("textes", lambda: textes(ctx, *(bilan or ctx.get("bilan_auto") or ((), ()))))]
    if xml_path:
        L.append(("tags du XML", lambda: CT.tout(m.inst, [c, adv], {c: ctx.get("buts_club") or [], adv: ctx.get("buts_adv") or []})))
        L.append(("occasions", lambda: CM.occasions(ctx.get("occ"), ctx["A"]["buts"])))
        L.append(("pages communes", lambda: list(ctx.get("controles_pc") or [])))
    if m.taguee(adv):
        L += [(f"actions sans joueur {adv}", lambda: sans_joueur(m, adv, n_csc(ctx.get("buts_adv")))),
              (f"buteurs {adv}", lambda: buteurs(m, adv, ctx.get("buts_adv")))]
    if goals_path:
        L.append(("bases buteurs et passes", lambda: bases(goals_path, passes_path, c, adv, ctx.get("journee_num"))))
    if pdf_path:
        L.append(("relecture du PDF", lambda: relire_pdf(pdf_path, ctx, ctx.get("fiches_joueurs"), sections)))
        L.append(("aucun chiffre inventé", lambda: CC.inventes(pdf_path, ctx, bilan, ignorer=ctx.get("pages_cartes") or ())))
    out = _lancer(L)
    if not xml_path:
        out.append(f"{NON}pas de XML : aucune erreur ne peut être située à la vidéo, ni joueurs sur le terrain, ni possession, ni zones")
    if not passes_path:
        out.append(f"{NON}pas de base passes décisives : passeurs non vérifiés")
    if not (tdj or {}).get("presences"):
        out.append(f"{NON}pas de boutons joueurs : impossible de voir un joueur coché alors qu'il est sur le banc")
    if xml_path and not ctx.get("zones") and (sections is None or "zones" in sections):
        out.append(f"{NON}aucune zone 1, 2 ou 3 dans le XML : pas de page des ballons perdus")
    return trier(out)


def basic(ctx, raw_path, compo_path, xml_path=None, goals_path=None, seule=None):
    """Garde-fous du rapport Basic : ce rapport additionne les joueurs, une action sans joueur y disparaît sans bruit."""
    m = _Match(raw_path, compo_path, xml_path)
    L = []
    for cote in ("a", "b"):
        eq = ctx[f"team_{cote}"]
        base = ctx.get(f"buteurs_{cote}")
        if (seule and cote != seule) or not m.compo.get(eq):
            continue
        L += [(f"actions sans joueur {eq}", lambda eq=eq, base=base: sans_joueur(
                  m, eq, sum(1 for b in base or [] if b.get("joueur") == "CSC"), len((ctx.get("buts_pp") or {}).get(eq, [])))),
              (f"buteurs {eq}", lambda eq=eq, base=base: buteurs(m, eq, base))]
        L.append((f"power play {eq}", lambda eq=eq: gardien_sorti((ctx.get("buts_pp") or {}).get(eq, []), eq)))
    if xml_path:
        L.append(("momentum", lambda: CM.momentum(xml_path, [ctx["team_a"], ctx["team_b"]],
                                                   {ctx["team_a"]: ctx.get("buteurs_a") or [], ctx["team_b"]: ctx.get("buteurs_b") or []})))
        L.append(("tags du XML", lambda: CT.tout(m.inst, [ctx["team_a"], ctx["team_b"]],
                                                {ctx["team_a"]: ctx.get("buteurs_a") or [], ctx["team_b"]: ctx.get("buteurs_b") or []})))
    if goals_path:
        L.append(("base buteurs", lambda: bases(goals_path, None, ctx["team_a"], ctx["team_b"], ctx.get("journee_resolue"))))
    return trier(_lancer(L))


def trier(L):
    rang = lambda s: 0 if s.startswith(COR) else (1 if s.startswith(VER) else 2)
    return sorted(dict.fromkeys(L), key=rang)
