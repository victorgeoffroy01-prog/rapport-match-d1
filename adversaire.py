"""
Dossier adversaire (6 pages A4, modèle AVION de déc. 2026) et état des lieux d'un club (même trame, sans clés du match),
générés pour n'importe quel club à partir de la base des buts, des passes décisives et des fiches.

    s = saison.Saison(buts, passes, fiches, jusqua=11)
    ctx = adversaire.calculer(s, "AVION", pour="ARTISTES", journee=12, lieu="DOM", youtube="https://youtu.be/...")
    adversaire.generer(ctx, "dossier.pdf", photo=lambda nom: octets_ou_None, textes=None)

Les phrases (30 secondes, scénarios, clés) sont proposées par des règles à partir des chiffres ; `textes` permet de
les remplacer par celles de Victor. Aucun chiffre n'est écrit à la main ici.
"""
import base64
import io
import os
import tempfile
from collections import Counter, defaultdict

import jinja2
from markupsafe import Markup
from PIL import Image

import logos
from saison import CPA, DUREE, FIN, ORDRE_TYPES, SaisonError, slug

ICI = os.path.dirname(os.path.abspath(__file__))
VERT, ORANGE, ROUGE, ENCRE = "#2E8B57", "#E07B00", "#D23F3F", "#151515"
COUL = {"V": VERT, "N": ORANGE, "D": ROUGE}
NOMS = {"ACASA": "Paris Acasa", "ARTISTES": "Artistes", "AVION": "Avion", "GARGES": "Garges", "GOAL": "Goal FC", "LAVAL": "Laval",
        "MTP": "Montpellier", "NANTES": "Nantes", "NICE": "Nice", "SPORTING": "Sporting", "TOULON": "Toulon", "TOULOUSE": "Toulouse"}
NOMS_COMPLETS = {"ACASA": "Paris Acasa Futsal", "ARTISTES": "Artistes Futsal", "AVION": "AS Avion Futsal", "GARGES": "Garges Djibson",
                 "GOAL": "Goal Futsal Club", "LAVAL": "Étoile Lavalloise", "MTP": "Montpellier Méditerranée", "NANTES": "Nantes Métropole Futsal",
                 "NICE": "Nice Futsal Club", "SPORTING": "Sporting Club de Paris", "TOULON": "Toulon Métropole Futsal", "TOULOUSE": "UJS Toulouse"}
TRANCHES = [(a + 1, a + 5) for a in range(0, DUREE, 5)]
LIB_CPA = {"corner": ("corner", "corners"), "touche off": ("touche offensive", "touches offensives"),
           "touche def": ("touche défensive", "touches défensives"), "coup franc": ("coup franc", "coups francs"), "jet franc": ("jet franc", "jets francs")}
LIB_ACTION = {**LIB_CPA, "transition off": ("transition", "transitions"), "attaque placée": ("attaque placée", "attaques placées"),
              "attaque rapide": ("attaque rapide", "attaques rapides"), "power play": ("power play", "power play"), "penalty": ("penalty", "penaltys")}
COURT_ACTION = {"attaque placée": "att. placée", "attaque rapide": "att. rapide", "transition off": "transition", "touche off": "touche", "touche def": "touche déf."}
NOMBRES = {1: "Un", 2: "Deux", 3: "Trois"}


# ------------------------------------------------------------------ outils
def arr(x):
    return int(x + 0.5 + 1e-9) if x >= 0 else -int(-x + 0.5 + 1e-9)


def pct(a, b):
    return arr(100 * a / b) if b else 0


def dec(x):
    v = arr(x * 10)
    return f"{v // 10},{v % 10}"


def pl(n, mot, mots=None):
    return f"{n} {mot if abs(n) < 2 else (mots or mot + 's')}"


def rg(n):
    return "1er" if n == 1 else f"{n}e"


def liste(L):
    L = [str(x) for x in L]
    return L[0] if len(L) == 1 else ", ".join(L[:-1]) + " et " + L[-1] if L else ""


class Nom:
    """Nom d'un club dans une phrase : « d'Avion », « les Artistes marquent », « du Sporting »."""
    def __init__(self, club):
        self.club, self.nu, self.pluriel = club, NOMS.get(club, club.title()), club == "ARTISTES"
        self.s = {"ARTISTES": "les Artistes", "SPORTING": "le Sporting"}.get(club, self.nu)
        self.S = self.s[0].upper() + self.s[1:]
        self.de = {"ARTISTES": "des Artistes", "SPORTING": "du Sporting"}.get(
            club, ("d'" if self.nu[0] in "AEIOUYÉ" else "de ") + self.nu)
        self.a = {"ARTISTES": "aux Artistes", "SPORTING": "au Sporting"}.get(club, "à " + self.nu)

    def v(self, sing, plur):
        return plur if self.pluriel else sing


def _rvb(h):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def _hex(c):
    return "#" + "".join(f"{max(0, min(255, arr(x))):02X}" for x in c)


def teinte(h, t):
    """Couleur mélangée au blanc (t = part de blanc)."""
    return _hex([x + (255 - x) * t for x in _rvb(h)])


def accent(couleur):
    """Couleur des chiffres et des barres : celle du club, foncée pour rester lisible sur blanc. Rouge, orange, rose, noir et
    gris sont écartés (confusion avec les défaites et les buts encaissés) : bleu du modèle à la place."""
    import colorsys
    r, g, b = (x / 255 for x in _rvb(couleur))
    t, l, s = colorsys.rgb_to_hls(r, g, b)
    t *= 360
    if s < 0.2 or l < 0.12 or t < 30 or t > 320 or 90 < t < 170:
        return "#1F6FA8"
    lum = lambda c: sum(k * ((x / 12.92) if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4) for k, x in zip((0.2126, 0.7152, 0.0722), c))
    while 1.05 / (lum(colorsys.hls_to_rgb(t / 360, l, s)) + 0.05) < 5.2:
        l -= 0.01
    return _hex([255 * x for x in colorsys.hls_to_rgb(t / 360, l, s)])


# ------------------------------------------------------------------ calcul
def _bilan(L):
    n = len(L)
    r = Counter(d["res"] for d in L)
    return dict(n=n, pts=sum(d["pts"] for d in L), V=r["V"], N=r["N"], D=r["D"], bp=sum(d["bp"] for d in L), bc=sum(d["bc"] for d in L),
                pv=pct(r["V"], n), vnd=f"{r['V']}-{r['N']}-{r['D']}")


def _vnd(b, zeros=False):
    """« 2 victoires, 1 défaite »"""
    x = [pl(b["V"], "victoire")] if b["V"] or zeros else []
    x += [pl(b["N"], "nul")] if b["N"] else []
    x += [pl(b["D"], "défaite")] if b["D"] else []
    return ", ".join(x)


def _types(L, L_d1):
    c, d = Counter(b["type"] for b in L), Counter(b["type"] for b in L_d1)
    out = [dict(nom=t, n=c[t], p=pct(c[t], len(L)), d1=pct(d[t], len(L_d1)), part=c[t] / len(L) if L else 0, part_d1=d[t] / len(L_d1)) for t in ORDRE_TYPES]
    out.sort(key=lambda t: (-t["n"], ORDRE_TYPES.index(t["nom"])))
    # échelle commune aux barres : 50 % = pleine largeur, plus large si besoin
    m = max([0.5] + [max(t["part"], t["part_d1"]) for t in out])
    for t in out:
        t["w"], t["wd"] = round(100 * t["part"] / m, 1), round(100 * t["part_d1"] / m, 1)
    return out


def _detail_cpa(L):
    c = Counter(b["origine"] for b in L if b["type"] == "CPA")
    return [(k, n) for k, n in sorted(c.items(), key=lambda t: (-t[1], CPA.index(t[0])))]


def _tranches(L):
    v = [sum(a <= b["min"] <= z for b in L) for a, z in TRANCHES]
    moy = sum(v) / 8
    hauts = sorted({x for x in v if x > moy}, reverse=True)[:2]
    m = max(v + [1])
    return [dict(lib=f"{a}-{z}", n=n, h=round(70 * n / m), fort=n in hauts) for (a, z), n in zip(TRANCHES, v)]


def _score(d, t):
    """Score (pour, contre) à la fin de la minute t, vu par le club de la ligne d."""
    s = (0, 0)
    for b in d["buts"]:
        if b["min"] <= t:
            s = b["apres"]
    return s[d["i"]], s[1 - d["i"]]


def _etat(p, c):
    return "V" if p > c else ("N" if p == c else "D")


def _joueur_texte(buts, passes):
    """Les deux lignes sous un joueur à surveiller : ce qu'il fait, puis quand / avec qui."""
    if not buts:
        c = Counter(b["buteur"]["court"] for b in passes if b["buteur"])
        a = Counter(b["origine"] for b in passes)
        top = c.most_common(1)
        l1 = f"{top[0][1]} passes pour {top[0][0].title()}" if top and top[0][1] > 1 else "Passeur"
        o, n = a.most_common(1)[0]
        return l1, f"{n} sur {COURT_ACTION.get(o, o)}" if n > 1 else "Passes " + liste([f"{b['min']}e" for b in passes[:3]])
    o = Counter(b["origine"] for b in buts).most_common()
    if o[0][1] > 1 or len(o) == 1:
        sing, plur = LIB_ACTION[o[0][0]]
        l1 = f"{o[0][1]} {sing if o[0][1] == 1 else plur.replace('attaques', 'att.')}"
    else:
        l1 = ", ".join(COURT_ACTION.get(k, k) for k, _ in o[:3])
    l1 = l1[0].upper() + l1[1:]
    m2, fin = sum(b["mt"] == 2 for b in buts), sum(b["min"] >= FIN for b in buts)
    if fin >= 2 and fin / len(buts) >= 0.4:
        l2 = f"{fin} buts après la 35e"
    elif len(buts) <= 3:
        l2 = pl(len(buts), "But", "Buts").split(" ", 1)[1] + " " + ", ".join(f"{m}e" for m in sorted(b['min'] for b in buts))
    elif m2 / len(buts) >= 0.65:
        l2 = f"{m2} buts en 2e MT"
    elif m2 / len(buts) <= 0.35:
        l2 = f"{len(buts) - m2} buts en 1re MT"
    else:
        jj = len({b["j"] for b in buts})
        l2 = f"A marqué dans {jj} matchs"
    return l1, l2


def calculer(s, club, pour=None, journee=None, lieu="DOM", youtube=None):
    """Tout le contenu du rapport. pour : club qui reçoit le dossier (None = état des lieux du club).
    lieu : « DOM » si ce club reçoit, « EXT » s'il se déplace."""
    if club not in s.clubs or (pour and pour not in s.clubs) or pour == club:
        raise SaisonError("clubs à vérifier : l'adversaire et le club qui reçoit le dossier doivent être deux clubs de D1")
    N, A = Nom(club), Nom(pour) if pour else None
    J, rang = s.jusqua, s.rangs()
    M = s.de(club)
    if not M:
        raise SaisonError(f"aucun match de {club} dans la base")
    D1, BP, BC = s.buts, [b for b in s.buts if b["club"] == club], [b for b in s.buts if b["contre"] == club]
    nm, nd = len(M), len(s.der)
    # résultats et points officiels (match perdu par pénalité), buts du terrain
    MO = [dict(d, res=o["res"], pts=o["pts"], malus=o["malus"], penalite=o["penalite"]) for d in M for o in (s.officiel(d),)]
    malus = lambda L: sum(d["malus"] for d in L)
    tot = _bilan(MO)
    tot["pts"] += malus(MO)
    x = dict(club=club, pour=pour, N=N, A=A, dossier=bool(pour), J=J, nm=nm, tot=tot, rang=rang[club], rg=rg(rang[club]), rangs=rang,
             nom_complet=NOMS_COMPLETS.get(club, N.nu), youtube=(youtube or "").strip() or None, buts=BP, encaisses=BC,
             journee=journee or (J + 1 if pour else None), lieu=lieu, alertes=list(s.alertes))
    if pour:
        dom, ext = (pour, club) if lieu == "DOM" else (club, pour)
        info = s.clubs[dom]
        salle, ville = info.get("salle"), info.get("ville")
        propre = lambda t: " ".join(m.capitalize() if m.isupper() and len(m) > 2 else m for m in t.replace("–", "-").split()) if t else t
        x["affiche"] = f"{NOMS[dom]} - {NOMS[ext]}" + (f", {propre(salle)}" if salle else "") + (f" ({propre(ville)})" if ville else "")
        x["affiche_court"] = f"J{x['journee']}, {NOMS[dom].upper()} - {NOMS[ext].upper()}"
    else:
        x["affiche"] = f"Saison 2026-2027, J1 à J{J}"
        x["affiche_court"] = f"J1 À J{J}"
    x["titre_doc"] = "Dossier adversaire" if pour else "État des lieux"
    coul = s.clubs[pour or club].get("couleur_1") or "#3A9AD9"
    x["bande"] = coul
    x["ac"] = accent(coul)
    x["fond"], x["pale"] = teinte(x["ac"], .89), teinte(x["ac"], .70)

    # ---------- page 1
    mm = []
    for d in MO:
        mm.append(dict(d, nom=NOMS[d["adv"]], rg=rg(rang[d["adv"]]), top4=rang[d["adv"]] <= 4, coul=COUL[d["res"]], aller=d["adv"] == pour))
    x["matchs"] = mm
    x["matchs_p1"] = mm[-11:]
    x["notes_penalite"] = [f"* J{d['j']} {'à domicile' if d['lieu'] == 'DOM' else chr(224) + chr(32) + 'l' + chr(39) + 'extérieur'} contre {d['nom']} : {d['bp']}-{d['bc']} sur le terrain, "
                           + (f"match perdu par pénalité (0-3, {d['malus']} point)" if d["malus"] else "gagné 3-0 par pénalité")
                           + ". Les buts comptés sont ceux du terrain." for d in mm if d["penalite"]]
    x["forme"] = mm[-5:]
    x["top4"] = _bilan([d for d in MO if rang[d["adv"]] <= 4])
    x["top6"] = _bilan([d for d in MO if rang[d["adv"]] <= 6])
    x["liste_top4"] = ", ".join(NOMS[r[0]] for r in s.classement()[:4])
    for k in ("DOM", "EXT"):
        b = _bilan([d for d in MO if d["lieu"] == k])
        b["pts"] += malus([d for d in MO if d["lieu"] == k])
        b["rg"] = rg(s.rangs(lieu=k)[club])
        b["matchs"] = [d for d in mm if d["lieu"] == k]
        b["actif"] = bool(pour) and k != lieu            # le club joue à l'extérieur si le demandeur reçoit
        x[k.lower()] = b
    evol = []
    par_j = {d["j"]: d for d in mm}
    for j in range(1, J + 1):
        if j in par_j:
            evol.append(dict(j=j, rang=s.rangs(jusqua=j)[club], score=f"{par_j[j]['bp']}-{par_j[j]['bc']}", coul=par_j[j]["coul"]))
    x["evol"] = evol

    # ---------- pages 2 et 3
    moy = len(D1) / nd
    x["moy_d1"] = dec(moy)
    buteurs, passeurs, duos = Counter(), Counter(), Counter()
    fj = {}
    for b in BP:
        if b["buteur"]:
            buteurs[b["buteur"]["id"]] += 1
            fj[b["buteur"]["id"]] = b["buteur"]
        if b["passeur"]:
            passeurs[b["passeur"]["id"]] += 1
            fj[b["passeur"]["id"]] = b["passeur"]
        if b["passeur"] and b["buteur"]:
            duos[(b["passeur"]["id"], b["buteur"]["id"])] += 1
    nb_but = []          # buteurs et part du 1er buteur de chaque club
    for c in s.clubs:
        k = Counter(b["buteur"]["id"] for b in D1 if b["club"] == c and b["buteur"])
        t = sum(b["club"] == c for b in D1)
        if k:
            nb_but.append((len(k), 100 * max(k.values()) / t))
    avec_pd = sum(bool(b["passeur"]) for b in BP)
    tri = lambda c, c2: sorted(c, key=lambda i: (-c[i], -c2[i], fj[i]["complet"]))
    ordre_b, ordre_p = tri(buteurs, passeurs), tri(passeurs, buteurs)
    prem = [i for i in ordre_b if buteurs[i] == buteurs[ordre_b[0]]] if ordre_b else []

    def barres(ordre, c, nmax):
        """Lignes du tableau puis phrase pour ceux qui n'y sont pas, sans couper un groupe à égalité."""
        garde = [i for i in ordre if c[i] >= 2][:nmax]
        if len([i for i in ordre if c[i] >= 2]) > nmax:        # trop de joueurs : on s'arrête avant l'égalité coupée
            seuil = c[ordre[nmax]]
            g2 = [i for i in garde if c[i] > seuil]
            garde = g2 if len(g2) >= 3 else garde
        reste = defaultdict(list)
        for i in ordre:
            if i not in garde:
                reste[c[i]].append(fj[i]["unique"])
        m = c[ordre[0]] if ordre else 1
        L = [dict(nom=fj[i]["complet"], n=c[i], w=round(100 * c[i] / m), p=pct(c[i], len(BP))) for i in garde]
        return L, [(n, v) for n, v in sorted(reste.items(), reverse=True)]
    bb, rb = barres(ordre_b, buteurs, 6)
    pp, rp = barres(ordre_p, passeurs, 5)
    ncsc = sum(b["csc"] for b in BP)
    phrase = lambda R, m: " ".join(f"{pl(n, m)} : {', '.join(v)}." for n, v in R)
    sd = [k for k, n in duos.most_common() if n == max(duos.values())] if duos else []
    if sd and duos[sd[0]] >= 2:
        n = duos[sd[0]]
        noms = liste([f"{fj[a]['unique']} pour {fj[b]['unique']}" for a, b in sd[:2]])
        duo = (f"Duo{'s' if len(sd[:2]) > 1 else ''} qui revien{'nent' if len(sd[:2]) > 1 else 't'} :", f"{noms}, {n} buts{' chacun' if len(sd[:2]) > 1 else ''}.",
               "Les autres duos ne se sont associés qu'une fois." if sum(v > 1 for v in duos.values()) == len(sd[:2]) else
               f"{pl(sum(v > 1 for v in duos.values()), 'duo')} ont fait au moins 2 buts ensemble.")
    else:
        duo = ("Pas de duo qui revient :", "aucun passeur et buteur", "ne se sont associés plus d'une fois.")
    f5, f5d = sum(b["min"] >= FIN for b in BP), sum(b["min"] >= FIN for b in D1)
    c5 = sum(b["min"] >= FIN for b in BC)
    mt = lambda L: (sum(b["mt"] == 1 for b in L), sum(b["mt"] == 2 for b in L))
    tp, tc = _types(BP, D1), _types(BC, D1)
    cpa_p, cpa_c = _detail_cpa(BP), _detail_cpa(BC)
    lib = lambda L: ", ".join(pl(n, *LIB_CPA[k]) for k, n in L)
    d1_cpa = Counter(b["origine"] for b in D1)
    special = next(((k, n, d1_cpa[k]) for k, n in cpa_p if n >= 3 and n / d1_cpa[k] >= .4), None)
    n_cpa, n_cpc = sum(n for _, n in cpa_p), sum(n for _, n in cpa_c)
    p_cpa_d1 = next(t["d1"] for t in tp if t["nom"] == "CPA")
    if special:
        k, n, d = special
        qui = Counter(b["buteur"]["unique"] if b["buteur"] else "CSC" for b in BP if b["origine"] == k).most_common()
        rem = f"{N.S} {N.v('a', 'ont')} marqué {n} des {d} buts sur {LIB_CPA[k][0]} de toute la D1 ({', '.join(f'{q} {c}' for q, c in qui)})" + \
              (" : éviter la 6e faute." if pour and k == "jet franc" else ".")
    else:
        qui = Counter(b["buteur"]["unique"] for b in BP if b["type"] == "CPA" and b["buteur"]).most_common(1)
        rem = (f"{pct(n_cpa, len(BP))} % de leurs buts, {p_cpa_d1} % en moyenne en D1." +
               (f" Premier buteur sur CPA : {qui[0][0]} ({qui[0][1]})." if qui and qui[0][1] >= 2 and
                sum(v == qui[0][1] for v in Counter(b['buteur']['unique'] for b in BP if b['type'] == 'CPA' and b['buteur']).values()) == 1 else "")) if n_cpa else ""
    ct = sum(n for k, n in cpa_c if k in ("corner", "touche off"))
    rem_c = (f"{ct} buts sur corner ou touche : à exploiter sur nos ballons arrêtés offensifs." if pour and ct >= 4 and n_cpc / max(len(BC), 1) >= p_cpa_d1 / 100
             else (f"{pct(n_cpc, len(BC))} % des buts encaissés, {p_cpa_d1} % en moyenne en D1." if n_cpc else ""))
    x.update(
        types_p=tp, types_c=tc, tr_p=_tranches(BP), tr_c=_tranches(BC), f5=f5, c5=c5, n_cpa=n_cpa, n_cpc=n_cpc,
        cpa_p=lib(cpa_p), cpa_c=lib(cpa_c), rem_cpa_p=rem, rem_cpa_c=rem_c,
        bpm=dec(len(BP) / nm), bcm=dec(len(BC) / nm), p_pd=pct(avec_pd, len(BP)), p_pd_d1=pct(sum(bool(b["passeur"]) for b in D1), len(D1)),
        nb_buteurs=len(buteurs), nb_buteurs_d1=dec(sum(n for n, _ in nb_but) / len(nb_but)),
        part1=pct(buteurs[ordre_b[0]], len(BP)) if ordre_b else 0, part1_d1=arr(sum(p for _, p in nb_but) / len(nb_but)),
        nom1=fj[prem[0]]["unique"] if len(prem) == 1 else f"{len(prem)} à égalité",
        buteurs=bb, reste_b=phrase(rb, "but"), passeurs=pp, reste_p=phrase(rp, "passe"), duo=duo,
        csc=f"+ {pl(ncsc, 'but')} contre son camp {'adverse' if ncsc == 1 else 'adverses'}." if ncsc else "",
        mt_p=mt(BP), mt_c=mt(BC), f5_p=pct(f5, len(BP)), f5_d1=pct(f5d, len(D1)), c5_p=pct(c5, len(BC)), p2_c=pct(mt(BC)[1], len(BC)),
        cs=sum(d["bc"] == 0 for d in M), cs_d1=sum(d["bc"] == 0 for d in s.der), nd=nd)
    m = max(t["n"] for t in x["tr_c"])
    faibles = [t for t in x["tr_c"] if t["n"] == m]
    e = lambda t: t["lib"].replace("-", "e-") + "e"
    x["phrase_c"] = (f"{'Moment le plus fragile' if len(faibles) == 1 else 'Moments les plus fragiles'} : "
                     f"{liste([e(t) for t in faibles])} ({pl(m, 'but')}{'' if len(faibles) == 1 else ' à chaque fois'}).") if BC and len(faibles) <= 3 else ""
    # gestion du score
    g = []
    o, c = _bilan([d for d in M if d["premier"]]), _bilan([d for d in M if d["premier"] is False])
    fois = lambda n: f"{n} fois"
    g.append(("Quand ils ouvrent le score", fois(o["n"]), _vnd(o, True) if o["n"] else ""))
    g.append(("Quand ils encaissent le 1er but", fois(c["n"]), _vnd(c, True) if c["n"] else ""))
    mn = _bilan([d for d in M if d["mt"] == "derriere"])
    g.append(("Menés à la mi-temps", fois(mn["n"]), f"{pl(mn['pts'], 'point')} {'pris' } sur {3 * mn['n']}" if mn["n"] else ""))
    der = 100 * sum(d["temps"]["derriere"] for d in M) / (DUREE * nm)
    der_d1 = 100 * sum(d["temps"]["derriere"] for d in s.der) / (DUREE * nd)
    g.append(("Temps passé derrière au score", f"{arr(der)} %", f"(D1 {arr(der_d1)} %)"))
    pr = [d for d in M if d["a_mene"] and d["res"] != "V"]
    perdus = sum(3 - d["pts"] for d in pr)
    dl = ", ".join(f"{NOMS[d['adv']]} {d['bp']}-{d['bc']}" for d in pr)
    g.append(("Points perdus après avoir mené", str(perdus), (dl if len(pr) <= 2 else f"en {len(pr)} matchs") if pr else ""))
    rv = sum(d["a_ete_mene"] and d["res"] == "V" for d in M)
    g.append((f"Victoire{'s' if rv > 1 else ''} après avoir été menés", str(rv),
              f"(D1 {dec(sum(d['a_ete_mene'] and d['res'] == 'V' for d in s.der) / len(s.clubs))} par club)"))
    x["gestion"] = g
    x["premier_o"], x["premier_c"], x["perdus"], x["der"], x["der_d1"] = o, c, perdus, arr(der), arr(der_d1)

    # ---------- page 4 : selon le niveau de l'adversaire
    ref = rang[pour or club]
    nv = []
    for lib_, a, z in (("Top 4", 1, 4), ("5e et 6e", 5, 6), ("7e au 12e", 7, 12)):
        b = _bilan([d for d in MO if a <= rang[d["adv"]] <= z])
        ici = a <= ref <= z
        nv.append(dict(b, lib=lib_, ici=ici, a=a, z=z, badge=f"{NOMS[pour or club].upper()} {rg(ref)}" if ici else None,
                       coul=VERT if b["pv"] >= 50 else (ROUGE if b["V"] == 0 else ENCRE)))
    x["niveaux"] = nv
    zone = next(b for b in nv if b["ici"])
    x["zone"] = zone
    contre = {"Top 4": "le top 4", "5e et 6e": "le 5e et le 6e", "7e au 12e": "le 7e au 12e"}
    x["zone_txt"] = contre[zone["lib"]]
    fm = [d for d in mm if zone["a"] <= rang[d["adv"]] <= zone["z"]]
    x["frise_total"] = len(fm)
    x["frise"] = [dict(d, pts_=_points_frise(d, club)) for d in fm[-6:]]
    tf = f"{NOMBRES.get(len(fm), len(fm))} match{'s' if len(fm) > 1 else ''} contre {x['zone_txt']}" if len(fm) != 1 else f"Leur match contre {x['zone_txt']}"
    if len(fm) > 1:
        tf = f"Leurs {len(fm)} matchs contre {x['zone_txt']}" if len(fm) <= 6 else f"Leurs 6 derniers matchs contre {x['zone_txt']}"
        lx = {d["lieu"] for d in x["frise"]}
        if len(lx) == 1:
            tf += ", tous à domicile" if lx == {"DOM"} else ", tous à l'extérieur"
    x["titre_frise"] = tf if fm else None
    x["phrase_niveau"] = _phrase_niveau(x)
    if fm:
        dans = lambda n, zero="aucun": (f"dans {zero} de ces {len(fm)} matchs" if not n else
                                        (f"dans ces {len(fm)} matchs" if n == len(fm) else f"dans {n} de ces {len(fm)} matchs"))
        n3, ngagne = sum(d["bp"] >= 3 for d in fm), sum(d["bc"] >= 3 for d in fm)
        x["phrase_frise"] = f"{N.S} {'n' + chr(39) if not n3 else ''}{N.v('a', 'ont')} marqué au moins 3 buts {dans(n3)}. Au moins 3 buts encaissés {dans(ngagne, 'aucun')}." if len(fm) > 1 else ""

    # ---------- page 5 : fins de match et power play
    lf = [b for b in BP if b["min"] >= FIN]
    cf = [b for b in BC if b["min"] >= FIN]
    x["fin_p"] = [dict(j=b["j"], min=b["min"], nom=b["buteur"]["unique"] if b["buteur"] else "CSC", act=COURT_ACTION.get(b["origine"], b["origine"])) for b in lf]

    def par_action(L):
        c = Counter(b["origine"] for b in L).most_common()
        c.sort(key=lambda t: (-t[1], t[0]))
        return [dict(nom=LIB_ACTION[k][0].capitalize(), n=n, w=round(100 * n / c[0][1])) for k, n in c]
    x["fin_p_types"], x["fin_c_types"] = par_action(lf), par_action(cf)
    x["fin_c_matchs"] = len({b["j"] for b in cf})
    x["scenarios"] = _scenarios(x, M)
    pp_, pc_ = [b for b in BP if b["origine"] == "power play"], [b for b in BC if b["origine"] == "power play"]

    def dpp(L, marque):
        g = defaultdict(list)
        for b in L:
            g[(b["j"], b["contre"] if marque else b["club"])].append(b)
        out = []
        for (j, adv), bs in g.items():
            ms = liste([f"{b['min']}e" for b in bs])
            if marque:
                q = defaultdict(list)
                for b in bs:
                    q[b["buteur"]["unique"] if b["buteur"] else "CSC"].append(f"{b['min']}e")
                out.append(", ".join(f"{k} {liste(v)}" for k, v in q.items()) + f" contre {Nom(adv).s}")
            else:
                out.append(f"{NOMS[adv]} {ms}")
        if len(out) > 5:
            return f"dans {len(g)} matchs, dont {sum(b['min'] >= FIN for b in L)} après la 35e"
        return (" ; " if marque else ", ").join(out)
    d1pp = sum(b["origine"] == "power play" for b in D1) / len(s.clubs)
    x["pp"] = dict(n=len(pp_), det=dpp(pp_, True), c=len(pc_), det_c=dpp(pc_, False), d1=dec(d1pp))

    # ---------- page 6 : effectif
    js = s.joueurs[club]
    fiche = lambda i: s.ids[(club, i)]
    cpt = s.compos[club]
    POS = [("GB", 70, 46, "Gardien"), ("Meneur", 220, 46, "Meneur"), ("Ailier G", 400, 0, "Ailier G"), ("Ailier D", 400, 94, "Ailier D"), ("Pivot", 590, 46, "Pivot")]
    x["compo"] = [dict(x=px, y=py, poste=lib_, j=fiche(cpt[k])) for k, px, py, lib_ in POS if cpt.get(k) and (club, cpt[k]) in s.ids]
    if len(x["compo"]) < 5:
        x["alertes"].append(f"compo type {N.de} incomplète dans les fiches ({len(x['compo'])} postes sur 5)")
    ids = sorted(set(buteurs) | set(passeurs), key=lambda i: (-(buteurs[i] + passeurs[i]), -buteurs[i], fj[i]["complet"]))
    surv = []
    for i in ids[:5 if pour else 10]:
        l1, l2 = _joueur_texte([b for b in BP if b["buteur"] and b["buteur"]["id"] == i], [b for b in BP if b["passeur"] and b["passeur"]["id"] == i])
        surv.append(dict(j=fj[i], b=buteurs[i], p=passeurs[i], l1=l1, l2=l2))
    x["surveiller"] = surv
    grp = defaultdict(list)
    for j in sorted(js, key=lambda j: (j["numero"] is None, j["numero"] or 0)):
        grp[j["role"]].append(j)
    cols = []
    for r, t in (("Gardien", "Gardiens"), ("Meneur", "Meneurs"), ("Pivot", "Pivots"), ("Ailier", "Ailiers"), (None, "Autres joueurs")):
        L = grp.get(r, [])
        haut = max(4, -(-len(L) // 2) if len(L) > 8 else 4)
        for k in range(0, len(L), haut):
            cols.append(dict(titre=t if k == 0 else "", js=L[k:k + haut]))
    x["groupe"] = cols
    sp = [j["unique"] for j in grp.get(None, [])]
    if sp:
        x["alertes"].append(f"poste vide dans les fiches {N.de} : {', '.join(sp)} (rangés dans « Autres joueurs »)")
    x["_stats"] = dict(buteurs=buteurs, passeurs=passeurs, fj=fj, ordre_b=ordre_b, special=special, der=der, der_d1=der_d1, moy=moy, p_mt2_d1=pct(mt(D1)[1], len(D1)))
    x["trente"] = _trente(x)
    x["cles"] = _cles(x) if pour else []
    return x


def _points_frise(d, club):
    """Ronds de la frise : position, étage (pas de chevauchement) et couleur."""
    out, etages = [], {True: [], False: []}
    for b in d["buts"]:
        pour = b["club"] == club
        E = etages[pour]
        cx = b["min"] * 10
        k = next((k for k, dernier in enumerate(E) if cx - dernier >= 20), len(E))
        if k == len(E):
            E.append(cx)
        else:
            E[k] = cx
        out.append(dict(x=cx, k=k, pour=pour, m=b["min"]))
    return dict(L=out, haut=max(len(etages[True]), 1), bas=max(len(etages[False]), 1))


# ------------------------------------------------------------------ phrases proposées
def _phrase_niveau(x):
    z, N = x["zone"], x["N"]
    if not z["n"]:
        return ""
    mx, d = 3 * z["n"], z["bp"] - z["bc"]
    buts = "autant de buts marqués qu'encaissés" if d == 0 else f"{pl(abs(d), 'but')} de {'plus' if d > 0 else 'moins'} que leurs adversaires"
    part = z["pts"] / mx
    qui = "les équipes du même niveau que " + x["A"].s if x["A"] else "les équipes de " + N.v("son", "leur") + " niveau"
    t = "à prendre très au sérieux" if part >= .55 else ("ils prennent des points" if part >= .3 else "ils sont en difficulté")
    return f"Contre {qui}, {t} :|{z['pts']} {'point' if z['pts'] < 2 else 'points'} sur {mx}|, {buts}."


def _scenarios(x, M):
    """Les 2 matchs qui ont le plus basculé en fin de match (35e, sinon 30e, sinon mi-temps)."""
    val = {"V": 3, "N": 1, "D": 0}
    cand = []
    for d in M:
        for t, poids in ((35, 3), (30, 2), (20, 1)):
            p, c = _score(d, t)
            bouge = abs(d["pts"] - val[_etat(p, c)])
            if bouge:
                cand.append((bouge * 10 + poids, d["j"], d, t, p, c))
                break
    if len(cand) < 2:                              # peu de bascules : les matchs serrés les plus récents
        deja = {k[1] for k in cand}
        for d in sorted(M, key=lambda d: (abs(d["bp"] - d["bc"]), -d["j"])):
            if d["j"] not in deja and len(cand) < 2:
                cand.append((0, d["j"], d, 20, *_score(d, 20)))
    cand.sort(key=lambda t: (-t[0], -t[1]))
    out = []
    for _, j, d, t, p, c in sorted(cand[:2], key=lambda t: t[1]):
        apres = [b for b in d["buts"] if b["min"] > t]
        m, e = [b for b in apres if b["club"] == d["club"]], [b for b in apres if b["club"] != d["club"]]
        quand = "à la mi-temps" if t == 20 else f"à la {t}e"
        deb = {"V": "Devant", "N": "À égalité", "D": "Menés"}[_etat(p, c)] + f" {p}-{c} {quand}"
        pp = lambda L: " en power play" if L and all(b["origine"] == "power play" for b in L) else ""
        mins = lambda L: " (" + ", ".join(f"{b['min']}e" for b in L) + ")" if len(L) <= 5 else ""
        suite = []
        if m:
            suite.append(f"{pl(len(m), 'but')} {'marqué' if len(m) == 1 else 'marqués'}{pp(m)}{mins(m)}")
        if e:
            suite.append(f"{pl(len(e), 'but')} {'encaissé' if len(e) == 1 else 'encaissés'}{' face au power play' if pp(e) else ''}{mins(e)}")
        fin = {"V": "Victoire", "N": "Nul", "D": "Défaite"}[d["res"]]
        lieu = "à domicile" if d["lieu"] == "DOM" else "à l'extérieur"
        out.append(dict(titre=f"J{j} {'contre'} {Nom(d['adv']).s} ({d['bp']}-{d['bc']})",
                        texte=f"{deb}, puis {' et '.join(suite)}. {fin} {lieu}." if suite else f"{deb}, plus aucun but ensuite. {fin} {lieu}."))
    return out


ARTICLE_TYPE = {"Transition": "la transition", "CPA": "les CPA", "Attaque placée": "l'attaque placée", "Attaque rapide": "l'attaque rapide",
                "Power play": "le power play", "Penalty": "le penalty"}


def _arme(x, types, total):
    """Type d'action qui ressort : plus gros écart avec la D1 (au moins 3 buts), sinon le plus fréquent."""
    c = [t for t in types if t["n"] >= 3 and t["nom"] != "Penalty"]
    c.sort(key=lambda t: -(t["part"] - t["part_d1"]))
    return c[0] if c and c[0]["part"] - c[0]["part_d1"] >= .03 else types[0]


def _trente(x):
    S, N, BP, BC = x["_stats"], x["N"], x["tot"]["bp"], x["tot"]["bc"]
    t6, bas = x["top6"], x["niveaux"][2]
    r = []
    if t6["n"] and bas["n"]:
        r.append(f"{t6['pts']} {'point' if t6['pts'] < 2 else 'points'} sur {3 * t6['n']} contre le top 6, {bas['pts']} sur {3 * bas['n']} contre le 7e au 12e (p. 4).")
    else:
        r.append(f"{x['rg']} avec {pl(x['tot']['pts'], 'point')} en {x['nm']} matchs.")
    a = _arme(x, x["types_p"], BP)
    arme = f"{ARTICLE_TYPE[a['nom']]} ({pl(a['n'], 'but')} sur {BP}, {a['p']} % contre {a['d1']} % en D1)"
    if S["special"] and a["nom"] != "CPA":
        k, n, d = S["special"]
        arme += f" et le {LIB_CPA[k][0]} ({n} des {d} de la D1)" if k in ("corner", "coup franc", "jet franc") else f" et la {LIB_CPA[k][0]} ({n} des {d} de la D1)"
    elif S["ordre_b"]:
        i = S["ordre_b"][0]
        ex = [k for k in S["ordre_b"] if S["buteurs"][k] == S["buteurs"][i]]
        if len(ex) <= 2 and S["buteurs"][i] >= 3:
            arme += f"{' et ' if len(ex) == 1 else ', '}{liste([S['fj'][k]['unique'] for k in ex])} ({pl(S['buteurs'][i], 'but')}{' chacun' if len(ex) > 1 else ''})"
    r.append(arme + " (p. 2).")
    f = []
    if BC / x["nm"] > S["moy"]:
        f.append((BC / x["nm"] / S["moy"] - 1, f"{x['bcm']} buts encaissés par match (D1 {x['moy_d1']})"))
    e = x["mt_c"]
    if x["p2_c"] >= 58:
        f.append(((x["p2_c"] - S["p_mt2_d1"]) / 60, f"{x['p2_c']} % des buts encaissés en 2e mi-temps"))
    elif e[0] > e[1]:
        f.append(((100 - x["p2_c"] - 40) / 60, f"{e[0]} buts encaissés sur {BC} en 1re mi-temps"))
    w = _arme(x, x["types_c"], BC)
    f.append((w["part"] - w["part_d1"] + .05, f"{w['n']} des {BC} buts encaissés sur {LIB_TYPE[w['nom']]} (D1 {w['d1']} %, eux {w['p']} %)"))
    if x["perdus"] >= 5:
        f.append((x["perdus"] / 25, f"{x['perdus']} points perdus après avoir mené"))
    if S["der"] - S["der_d1"] >= 10:
        f.append(((S["der"] - S["der_d1"]) / 80, f"derrière au score {x['der']} % du temps"))
    f.sort(key=lambda t: -t[0])
    deux = [t for _, t in f[:2]]
    if len(deux) == 2 and deux[1].startswith("derrière"):
        pass
    r.append(" et ".join(deux) + " (p. 3).")
    return r


LIB_TYPE = {"Transition": "transition", "CPA": "CPA", "Attaque placée": "attaque placée", "Attaque rapide": "attaque rapide",
            "Power play": "power play adverse", "Penalty": "penalty"}


def _cles(x):
    """6 clés du match : [(titre, texte)], les plus fortes d'après les chiffres, dans l'ordre du match."""
    S, N, A, tot = x["_stats"], x["N"], x["A"], x["tot"]
    BP, BC, z = tot["bp"], tot["bc"], x["zone"]
    K = []          # (force, ordre, titre, texte)
    part = z["pts"] / (3 * z["n"]) if z["n"] else 0
    ra, rc = x["rangs"][x["pour"]], x["rang"]
    if z["n"]:
        tz = f"Contre {x['zone_txt']} : {z['pts']} {'point' if z['pts'] < 2 else 'points'} sur {3 * z['n']} ({_vnd(z, True)})."
        if rc <= ra - 4 and part >= .5:
            K.append((9, 1, "Rester dans le match.", tz + f" Ils sont menés {x['der']} % du temps."))
        elif part >= .4:
            K.append((9, 1, "Ne pas les sous-estimer.", tz))
        else:
            K.append((8, 1, "Jouer ce match pour gagner.", tz))
    o, c = x["premier_o"], x["premier_c"]
    if c["n"] and o["n"]:
        po, pc = o["pts"] / (3 * o["n"]), c["pts"] / (3 * c["n"])
        if po > pc:
            K.append((8.5, 2, "Marquer en premier.", f"Quand {N.s} {N.v('encaisse', 'encaissent')} le 1er but : {c['pts']} {'point' if c['pts'] < 2 else 'points'} sur {3 * c['n']} possibles."))
        elif pc >= .3:
            K.append((7, 2, "Ne pas se relâcher à 1-0.", f"Même quand ils encaissent le 1er but, ils prennent {pl(c['pts'], 'point')} sur {3 * c['n']}."))
    a = _arme(x, x["types_p"], BP)
    ta = {"Transition": "Soigner nos pertes de balle.", "CPA": "Défendre fort les ballons arrêtés.", "Attaque placée": "Tenir le bloc défensif.",
          "Attaque rapide": "Se replacer vite.", "Power play": "Préparer la défense du Power Play.", "Penalty": "Pas de faute dans la surface."}
    K.append((8, 3, ta[a["nom"]], f"{ARTICLE_TYPE[a['nom']].capitalize()} : {a['n']} de leurs {BP} buts ({a['p']} %, D1 {a['d1']} %)."))
    w = _arme(x, x["types_c"], BC)
    tw = {"Transition": "Attaquer dès la récupération.", "CPA": "Travailler nos CPA offensifs.", "Attaque placée": "Faire circuler en attaque placée.",
          "Attaque rapide": "Jouer vite vers l'avant.", "Power play": "Garder le Power Play en réserve.", "Penalty": "Provoquer dans la surface."}
    K.append((6 + 10 * (w["part"] - w["part_d1"]), 4, tw[w["nom"]], f"{w['n']} des {BC} buts encaissés sur {LIB_TYPE[w['nom']]} ({w['p']} %, D1 {w['d1']} %)."))
    e = x["mt_c"]
    if x["p2_c"] >= 58:
        K.append((6 + (x["p2_c"] - 50) / 10, 5, "Mettre l'intensité en 2e mi-temps.", f"Ils encaissent {e[1]} buts sur {BC} après la pause."))
    elif x["p2_c"] <= 48:
        K.append((6.5, 5, "Démarrer fort.", f"Ils encaissent {e[0]} buts sur {BC} en 1re mi-temps."))
    sp = S["special"]
    if sp and sp[0] == "jet franc":
        K.append((7.5, 6, "Rester sous les 5 fautes.", f"{N.S} {N.v('a', 'ont')} marqué {sp[1]} des {sp[2]} buts sur jet franc de la D1."))
    if S["ordre_b"]:
        i = S["ordre_b"][0]
        n, p = S["buteurs"][i], S["passeurs"][i]
        seul = sum(v == n for v in S["buteurs"].values()) == 1
        if seul and n >= 3:
            K.append((5 + n / BP * 8, 3.5, f"Surveiller {S['fj'][i]['unique']}.", f"1er buteur : {pl(n, 'but')} ({pct(n, BP)} % du total)" + (f" et {pl(p, 'passe décisive', 'passes décisives')}." if p else ".")))
    if x["f5"] + x["c5"] >= 4:
        K.append((6.4, 7, "Jouer jusqu'à la 40e.", f"{pl(x['f5'], 'but marqué', 'buts marqués')} et {x['c5']} {'encaissé' if x['c5'] < 2 else 'encaissés'} après la 35e."))
    if x["perdus"] >= 5:
        K.append((6.3, 6.5, "Y croire même menés.", f"Ils ont perdu {x['perdus']} points après avoir mené au score."))
    K.append((5, 6.8, "Anticiper le Power Play.", f"Power play : {pl(x['pp']['n'], 'but marqué', 'buts marqués')}, {x['pp']['c']} {'encaissé' if x['pp']['c'] < 2 else 'encaissés'}."))
    K = sorted(sorted(K, key=lambda t: -t[0])[:6], key=lambda t: t[1])
    return [(t, d) for _, _, t, d in K]


# ------------------------------------------------------------------ rendu
def _img_carree(octets, px=190):
    im = Image.open(io.BytesIO(octets)).convert("RGBA")
    c = min(im.size)
    im = im.crop(((im.width - c) // 2, 0, (im.width + c) // 2, c)).resize((px, px), Image.LANCZOS)
    fond = Image.new("RGB", im.size, "#FFFFFF")
    fond.paste(im, mask=im.split()[3])
    b = io.BytesIO()
    fond.save(b, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def rendre_html(ctx, photo=None, textes=None):
    x = dict(ctx)
    T = textes or {}
    x["trente"] = T.get("trente") or ctx["trente"]
    x["cles"] = T.get("cles") or ctx["cles"]
    x["scenarios"] = T.get("scenarios") or ctx["scenarios"]
    uris = {}
    for j in [c["j"] for c in ctx["compo"]] + [p["j"] for p in ctx["surveiller"]]:
        if j["id"] not in uris:
            o = photo(j) if photo else None
            try:
                uris[j["id"]] = _img_carree(o) if o else None
            except Exception:
                uris[j["id"]] = None
    x["photos"] = uris
    x["logo"], x["logo_pour"] = logos.uri(ctx["club"]), logos.uri(ctx["pour"]) if ctx["pour"] else None
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(ICI), autoescape=True, trim_blocks=True, lstrip_blocks=True)
    env.globals.update(pl=pl, COUL=COUL, VERT=VERT, ROUGE=ROUGE, br=Markup("<br>"), max=max, len=len)
    return env.get_template("adversaire_template.html.j2").render(**x), [i for i, u in uris.items() if not u]


def generer(ctx, sortie, photo=None, textes=None, sortie_html=None):
    """Écrit le PDF. Renvoie la liste des points à corriger ou à vérifier (débordements, photos, données)."""
    from weasyprint import HTML
    html, sans_photo = rendre_html(ctx, photo, textes)
    doc = HTML(string=html, base_url=ICI).render()
    al = list(ctx["alertes"])
    b = ctx.get("bc") or {}
    n = 6 + (bool(b.get("eff")) + 2 * bool(b.get("rap")) + 1 if b else 0)
    if len(doc.pages) != n:
        al.insert(0, f"À corriger : {len(doc.pages)} pages au lieu de {n}")
    al = [f"À corriger : le texte touche le pied de page, page {p}" for p in debordements(doc)] + al
    if sans_photo and photo:
        noms = {p["j"]["id"]: p["j"]["unique"] for p in ctx["surveiller"] + ctx["compo"]}
        al.append("photo introuvable : " + ", ".join(noms[i] for i in sans_photo))
    doc.write_pdf(sortie)
    # relecture : aucun chiffre imprimé hors du calcul, puis empreinte pour « Vérifier un PDF final »
    try:
        import controles_chiffres, empreinte
        al = controles_chiffres.inventes(sortie, ctx, textes) + al
        empreinte.ranger(sortie, {})
    except Exception as e_:
        al.insert(0, f"À corriger : relecture des chiffres non terminée ({type(e_).__name__} : {e_})")
    if sortie_html:
        with open(sortie_html, "w", encoding="utf-8") as f:
            f.write(html.replace("url('Poppins", f"url('file://{ICI}/Poppins"))
    return al


def debordements(doc):
    """Pages où un contenu passe sous la ligne du pied de page ou sort du cadre à droite."""
    from weasyprint.formatting_structure import boxes as BX
    out = []
    for i, p in enumerate(doc.pages, 1):
        pied, serre = [], []

        def walk(b, dans_pied=False):
            el = getattr(b, "element", None)
            if el is not None and hasattr(el, "get") and el.get("class") == "pied":
                pied.append(b.position_y)
                dans_pied = True
            if el is not None and hasattr(el, "get") and el.get("class") == "corps":      # blocs répartis : ils ne doivent pas se chevaucher
                f = [k for k in b.children if getattr(k, "element", None) is not None]
                if any(h.position_y + h.margin_height() > k.position_y + 1 for h, k in zip(f, f[1:])):
                    serre.append(i)
            if isinstance(b, BX.TextBox) and b.text.strip() and not dans_pied:
                yield b.position_y + b.height, b.position_x + b.width
            for c in getattr(b, "children", None) or []:
                yield from walk(c, dans_pied)
        z = list(walk(p._page_box))
        lim = pied[0] if pied else p.height - 50
        if serre or any(y > lim + 1 or xx > p.width - 38 for y, xx in z):
            out.append(i)
    return out
