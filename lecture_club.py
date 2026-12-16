"""
Lecture d'un rapport de match « version club » (PDF A4 d'une seule équipe, pages L'essentiel / Temps de jeu / Les joueurs).
Même format de sortie que lecture_site.lire, avec en plus r["tdj"] = {nom: secondes jouées}.
L'équipe du rapport est toujours à gauche ; l'adversaire n'a pas de feuille individuelle.
"""
import re

from lecture_site import _entier, _fraction, _lignes, _mots, _sa

FACE = [("BUTS", "buts"), ("TIRS CADRES", "cadres"), ("TIRS HORS CADRE", "hors_cadre"), ("TIRS CONTRES", "contres"), ("TIRS", "tirs"),
        ("POSSESSIONS", "attaques"), ("DUELS GAGNES", "duels"), ("PERTES DE BALLE", "pertes"), ("RECUPERATIONS", "recup"),
        ("PASSES LOUPEES", "passes_loupees"), ("INTERCEPTIONS", "inter"), ("FAUTES COMMISES", "fautes"), ("COUPS FRANCS", "coups_francs"), ("CORNERS", "corners")]
# colonnes du tableau des joueurs, de gauche à droite (le % et le « / » des fautes sont retirés avant)
COLS = ["buts", "tirs", "cadres", "pertes", "passes_loupees", "recup", "inter", "duels_off", "duels_def", "fautes_subies", "fautes_commises"]


def _page(doc, *cles):
    for p in doc:
        m = _mots(p)
        t = _sa(" ".join(w[2] for w in m))
        if all(c in t for c in cles):
            return [w for w in m if w[1] < 945]
    raise ValueError("page introuvable dans le rapport club : " + ", ".join(cles))


def _apres(mots, rep, motif=r"[\d/]+"):
    """Textes de la 1re ligne de nombres sous le mot repère, de gauche à droite."""
    y = next(m[1] for m in mots if _sa(m[2]).startswith(rep))
    for lg in _lignes([m for m in mots if m[1] > y + 8], 6):
        v = [(x, t) for x, _, t in sorted(lg) if re.fullmatch(motif, t)]
        if v:
            return v
    raise ValueError("nombres introuvables sous " + rep)


def lire(chemin):
    import pymupdf
    doc = pymupdf.open(chemin)
    ess = _page(doc, "FACE-A-FACE")
    tete = " ".join(t for _, _, t in sorted(m for m in ess if m[1] < 60))
    eq = re.search(r"MATCH\s+(.+?)\s+\d+-\d+\s+(.+?)\s+JOURN", tete)
    c = {}
    for lg in _lignes([m for m in ess if 130 < m[1] < 800], 6):
        lib = _sa(" ".join(t for x, _, t in sorted(lg) if 400 < x < 600 and not t.isdigit()))
        g, d = ([_entier(t) for x, _, t in lg if a < x < b and t.isdigit()] for a, b in ((300, 400), (600, 700)))
        cle = dict(FACE).get(lib)
        if cle and g and d:
            c[cle] = (g[0], d[0])
    duels = _page(doc, "DUELS OFFENSIFS GAGNES", "TRANSITION OFFENSIVE")
    off, de = None, None
    for lg in _lignes(duels, 6):
        mots = [t for _, _, t in sorted(lg)]
        lib = _sa(" ".join(mots))
        f = [_fraction(t) for t in mots if _fraction(t)]
        n = [int(t) for t in mots if t.isdigit()]
        if lib.startswith("DUELS OFFENSIFS") and len(f) == 2:
            off = f
        elif lib.startswith("DUELS DEFENSIFS") and len(f) == 2:
            de = f
        elif lib.startswith("TRANSITION OFFENSIVE") and len(n) == 2:
            c["transitions"] = tuple(n)
    manque = [k for _, k in FACE if k not in c] + [k for k in ("transitions",) if k not in c]
    if manque or not off or not de:
        raise ValueError("chiffres non lus dans le rapport club : " + ", ".join(manque or ["duels"]))
    dd = tuple((off[k][0] + de[k][0], off[k][1] + de[k][1]) for k in (0, 1))
    if (dd[0][0], dd[1][0]) != c["duels"]:
        raise ValueError("duels : le total ne correspond pas au détail")
    c["duels"] = dd
    fa, fb = c["fautes"]
    c["fautes"] = ((fb, fa), (fa, fb))                 # (subies, commises)

    jou = _page(doc, "JOUEUR", "LE GARDIEN", "DUELS", "LOUPEES")
    y0 = next(m[1] for m in jou if _sa(m[2]) == "JOUEUR")
    y1 = next(m[1] for m in jou if _sa(m[2]) == "GARDIEN")
    L = []
    for lg in _lignes([m for m in jou if y0 + 10 < m[1] < y1 - 60], 8):
        lg = sorted(lg)
        nom = " ".join(t for x, _, t in lg if 100 < x < 270)
        pct = [x for x, _, t in lg if t == "%"]
        v = [t for x, _, t in lg if x > 270 and t not in ("%", "/") and not (430 < x < 490)]
        if not nom or not lg[0][2].isdigit():
            continue
        if len(v) != len(COLS):
            raise ValueError(f"ligne illisible pour {nom}")
        L.append(dict(nom=nom, **{k: _fraction(t) if k.startswith("duels") else int(t) for k, t in zip(COLS, v)}))
    bas = [m for m in jou if m[1] > y1 + 20]
    nom_g = " ".join(t for x, _, t in sorted(m for m in bas if abs(m[1] - bas[0][1]) < 90 and 100 < m[0] < 500 and m[1] < y1 + 60))
    ar = _apres(bas, "ARRETS")
    (a, ts), pj = _fraction(ar[0][1]), int(ar[-1][1])
    rel = next(" ".join(t for _, _, t in sorted(lg)) for lg in _lignes(bas, 6) if "FACILES" in _sa(" ".join(m[2] for m in lg)))
    fac, ok, tent = map(int, re.search(r"(\d+)\s+FACILES?,?\s+(\d+)/(\d+)", _sa(rel)).groups())
    hc = [int(t) for _, t in _apres(bas, "CAGE")]
    g = dict(nom=nom_g, arrets=a, tirs_subis=ts, buts_subis=ts - a, rel_faciles=fac, rel_diff_ok=ok, rel_diff_ko=tent - ok, hc_passes_loupees=pj, pl_jeu=True,
             hc_inter=hc[0], hc_recup=hc[1], hc_pertes=hc[2])
    tdj = {}
    for lg in _lignes([m for m in _page(doc, "TEMPS DE JEU", "REPARTITION") if m[1] > 180], 8):
        t = [x for x in sorted(lg) if re.fullmatch(r"\d+:\d\d", x[2])]
        if len(t) == 3:
            nom = " ".join(w for x, _, w in sorted(lg) if 110 < x < 400 and w != "GB")
            m_, s_ = t[-1][2].split(":")
            tdj[nom] = int(m_) * 60 + int(s_)
    return dict(equipes=[eq[1], eq[2]], collectif=c, joueurs=[L, []], gardiens=[[g], []], csc=(0, 0), tdj=tdj)


def lire_tout(chemin):
    """Rapport carré (site) ou rapport club, selon le PDF."""
    import lecture_site
    try:
        return lecture_site.lire(chemin)
    except ValueError:
        return lire(chemin)
