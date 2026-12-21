"""
Lecture des chiffres d'un rapport de match PDF (pour l'onglet Analyse du site).

Le site ne recopie pas les pages : il lit les nombres dans le PDF, d'après la position
des mots, puis les affiche à sa façon. Trois pages sont lues :
  - « Statistiques collectives »  (valeurs à gauche et à droite de chaque libellé)
  - « Feuille de stats <ÉQUIPE> » (ou « La feuille de stats de <ÉQUIPE> » sur les anciens PDF)  (un tableau par équipe)
  - « Les gardiens »  (une carte par gardien, colonne gauche / colonne droite)

Tout est ensuite contrôlé (score = fichier buts, somme des joueurs = total collectif).
Si la lecture échoue, le site affiche simplement les pages du PDF à la place.
"""
from __future__ import annotations
import re
import unicodedata

TOL = 12          # tolérance verticale, en millièmes de la hauteur de page
BAS = 930         # au-delà : pied de page

LIGNES = [  # (clé, libellé affiché, mots à trouver dans le libellé du PDF)
    ("buts", "Buts", ["BUTS"]),
    ("tirs", "Tirs", ["TIRS", "TOTAUX"]),
    ("cadres", "Tirs cadrés", ["TIRS", "CADRES"]),
    ("hors_cadre", "Tirs hors cadre", ["HORS", "CADRE"]),
    ("contres", "Tirs contrés", ["CONTRES"]),
    ("duels", "Duels gagnés", ["DUELS"]),
    ("pertes", "Pertes de balle", ["PERTES", "BALLE"]),
    ("recup", "Récupérations", ["RECUPERATIONS"]),
    ("passes_loupees", "Passes loupées", ["PASSES"]),
    ("inter", "Interceptions", ["INTERCEPTIONS"]),
    ("fautes", "Fautes subies / commises", ["FAUTE"]),
    ("coups_francs", "Coups francs", ["COUP"]),
    ("attaques", "Possessions", ["ATTAQUE|POSSESSIONS"]),   # « ATTAQUE » dans les anciens rapports
    ("transitions", "Transitions off.", ["TRANSITION"]),
    ("corners", "Corners", ["CORNER"]),
]
COLS_JOUEUR = [("tirs", "TO."), ("cadres", "CAD."), ("buts", "BUT"), ("duels_off", "OFF"), ("duels_def", "DEF"),
               ("pertes", "PERTE"), ("recup", "RECUP"), ("inter", "INTER"), ("passes_loupees", "P.LOUPE")]


def _sa(t: str) -> str:
    """Majuscules sans accents."""
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().upper()


def _mots(page):
    """[(x, y, texte)] en millièmes de page (centre du mot)."""
    w, h = page.rect.width, page.rect.height
    return [((x0 + x1) / 2 * 1000 / w, (y0 + y1) / 2 * 1000 / h, t) for x0, y0, x1, y1, t, *_ in page.get_text("words")]


def _entier(t):
    return int(t) if re.fullmatch(r"\d+", t) else None


def _fraction(t):
    """'3/5' -> (3, 5) ; '-' -> None."""
    m = re.fullmatch(r"(\d+)\s*/\s*(\d+)", t)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _lignes(mots, tol=TOL):
    """Regroupe des mots en lignes (écart vertical <= tol entre voisins)."""
    out, cur = [], []
    for m in sorted(mots, key=lambda m: m[1]):
        if cur and m[1] - cur[-1][1] > tol:
            out.append(cur); cur = []
        cur.append(m)
    if cur:
        out.append(cur)
    return out


# ------------------------------------------------------------------ page collective
def _collectif(mots):
    centre = [m for m in mots if 250 <= m[0] <= 750 and m[1] < BAS]
    cotes = [m for m in mots if (m[0] < 250 or m[0] > 750) and m[1] < BAS and re.fullmatch(r"[\d/]+", m[2])]
    out = {}
    for lg in _lignes(centre, 8):
        texte = _sa(" ".join(t for _, _, t in sorted(lg)))
        y = sum(m[1] for m in lg) / len(lg)
        g = "".join(t for _, _, t in sorted(m for m in cotes if m[0] < 250 and abs(m[1] - y) <= TOL))
        d = "".join(t for _, _, t in sorted(m for m in cotes if m[0] > 750 and abs(m[1] - y) <= TOL))
        if not g or not d:
            continue                      # titre de rubrique (TIRS, DUELS / PERTES...)
        for cle, _, cles in LIGNES:
            if cle in out:
                continue
            # « A|B » : l'un ou l'autre mot suffit
            if all(any(a in texte for a in k.split("|")) for k in cles) and not (cle == "duels" and "PERTES" in texte) and not (cle == "buts" and "TIRS" in texte):
                out[cle] = (g, d)
                break
    return out


# ------------------------------------------------------------------ page joueurs
def _joueurs(mots):
    """Renvoie (nom d'équipe, [lignes joueurs])."""
    titre = [m for m in mots if "FEUILLE" in _sa(m[2])]
    if not titre:
        return None, []
    yt = titre[0][1]
    ligne_titre = [t for _, _, t in sorted(m for m in mots if abs(m[1] - yt) <= TOL)]
    # « Feuille de stats FRANCE » (ou ancien titre « La feuille de stats de FRANCE ») : nom après « stats [de] »
    i_stats = max(i for i, t in enumerate(ligne_titre) if _sa(t) == "STATS")
    reste = ligne_titre[i_stats + 1:]
    if reste and reste[0].lower() == "de":
        reste = reste[1:]
    equipe = " ".join(reste)
    # colonnes : position horizontale des en-têtes
    cols = {}
    for cle, lib in COLS_JOUEUR:
        c = [m for m in mots if _sa(m[2]) == lib and m[1] > yt and m[1] < 400]
        if not c:
            return equipe, []
        cols[cle] = min(c, key=lambda m: m[1])[0]
    y_entete = max(m[1] for m in mots if _sa(m[2]) in ("TO.", "CAD.") and m[1] > yt and m[1] < 400)
    com = [m for m in mots if _sa(m[2]) == "COM." and abs(m[1] - y_entete) <= TOL]
    x_disc = (cols["passes_loupees"] + (com[0][0] if com else 900)) / 2
    x_noms = cols["tirs"] - 25
    corps = [m for m in mots if y_entete + TOL < m[1] < BAS]
    valeurs = [m for m in corps if m[0] >= x_noms]
    noms = [m for m in corps if m[0] < x_noms]
    out = []
    lignes = _lignes(valeurs, 20)
    centres = [sum(m[1] for m in lg) / len(lg) for lg in lignes]
    for i, lg in enumerate(lignes):
        mes_noms = [m for m in noms if min(range(len(centres)), key=lambda k: abs(centres[k] - m[1])) == i and abs(centres[i] - m[1]) <= 35]
        nom = " ".join(t for _, _, t in sorted(mes_noms, key=lambda m: (round(m[1] / 8), m[0])))
        r = {"nom": nom.strip()}
        disc = "".join(t for _, _, t in sorted(m for m in lg if m[0] > x_disc))
        for m in (m for m in lg if m[0] <= x_disc):
            cle = min(cols, key=lambda c: abs(cols[c] - m[0]))
            r[cle] = m[2]
        ligne = {"nom": r["nom"]}
        for cle, _ in COLS_JOUEUR:
            v = r.get(cle, "")
            ligne[cle] = _fraction(v) if cle.startswith("duels") else _entier(v)
        f = _fraction(disc)
        ligne["fautes_subies"], ligne["fautes_commises"] = f if f else (None, None)
        if ligne["nom"] and ligne["tirs"] is not None:
            out.append(ligne)
    return equipe, out


# ------------------------------------------------------------------ page gardiens
def _a_droite(carte, x, y, motif, dx_max=260):
    """Premier mot correspondant au motif, à droite de (x, y) sur la même ligne."""
    c = [m for m in carte if 0 < m[0] - x <= dx_max and abs(m[1] - y) <= TOL and re.fullmatch(motif, m[2])]
    return min(c, key=lambda m: m[0] - x)[2] if c else None


def _a_gauche(carte, x, y, dx_max=60):
    c = [m for m in carte if 0 < x - m[0] <= dx_max and abs(m[1] - y) <= TOL and re.fullmatch(r"\d+", m[2])]
    return int(min(c, key=lambda m: x - m[0])[2]) if c else None


def _voisin(carte, m, texte, dx_max=90):
    return any(0 < o[0] - m[0] <= dx_max and abs(o[1] - m[1]) <= TOL and _sa(o[2]).startswith(texte) for o in carte)


def _carte_gardien(nom, carte):
    g = {"nom": nom}
    ent, frac = r"\d+", r"\d+/\d+"
    for m in carte:
        x, y, t = m
        s = _sa(t)
        pct_avant = any(0 < x - o[0] <= 70 and abs(o[1] - y) <= TOL and o[2] == "%" for o in carte)
        if s == "ARRETS" and pct_avant:
            v = _a_droite(carte, x, y, r"\d+%")
            g["pct_arrets"] = int(v[:-1]) if v else None
        elif s == "ARRETS":
            g["arrets"] = _entier(_a_droite(carte, x, y, ent) or "")
        elif s == "SUBIS":
            avant = [o for o in carte if 0 < x - o[0] <= 90 and abs(o[1] - y) <= TOL]
            quoi = _sa(max(avant, key=lambda o: o[0])[2]) if avant else ""
            cle = "tirs_subis" if quoi == "TIRS" else ("buts_subis" if quoi == "BUTS" else None)
            if cle:
                g[cle] = _entier(_a_droite(carte, x, y, ent) or "")
        elif s.startswith("PLAY"):   # « Encaissé en power play 1 » : gardien sorti, but et tir cadré pas pour lui
            g["buts_pp"] = _entier(_a_droite(carte, x, y, ent, 600) or "")
        elif s == "BUT":
            g["hc_buts"] = _entier(_a_droite(carte, x, y, ent) or "")
        elif s == "TIRS" and not _voisin(carte, m, "SUBIS"):
            f = _fraction(_a_droite(carte, x, y, frac) or "")
            if f and _voisin(carte, m, "CADRE"):     # nouveau modèle : « Tirs cadrés 1/4 »
                g["hc_cadres"], g["hc_tirs"] = f
            else:
                g["hc_tirs"] = _entier(_a_droite(carte, x, y, ent) or "")
        elif s == "DUELS":
            g["hc_duels"] = _fraction(_a_droite(carte, x, y, frac) or "")
        elif s.startswith("PERTE"):
            g["hc_pertes"] = _entier(_a_droite(carte, x, y, ent) or "")
        elif s.startswith("RECUP"):
            g["hc_recup"] = _entier(_a_droite(carte, x, y, ent) or "")
        elif s.startswith("INTER"):
            g["hc_inter"] = _entier(_a_droite(carte, x, y, ent) or "")
        elif s.startswith("P.LOUPE"):
            g["hc_passes_loupees"] = _entier(_a_droite(carte, x, y, ent) or "")
            # nouveau modèle : « P.Loupé jeu » = passes loupées hors relances loupées
            g["pl_jeu"] = _voisin(carte, m, "JEU")
        elif s == "S/C":
            f = _fraction(_a_droite(carte, x, y, frac) or "")
            g["hc_fautes_subies"], g["hc_fautes_commises"] = f if f else (None, None)
        elif s.startswith("FACILE"):
            g["rel_faciles"] = _a_gauche(carte, x, y)
        elif s.startswith("DIFFICILE"):
            suite = [o for o in carte if 0 < o[0] - x <= 110 and abs(o[1] - y) <= TOL]
            apres = _sa(min(suite, key=lambda o: o[0])[2]) if suite else ""
            if apres.startswith("REUSSI"):
                g["rel_diff_ok"] = _a_gauche(carte, x, y)
            elif apres.startswith("LOUPE"):
                g["rel_diff_ko"] = _a_gauche(carte, x, y)
            else:
                # nouveau modèle : « 6/8 difficiles » (réussies / tentées)
                # 110 : la carte du gardien seul (rapport « une équipe ») est en plus gros caractères
                c = [o for o in carte if 0 < x - o[0] <= 110 and abs(o[1] - y) <= TOL and re.fullmatch(frac, o[2])]
                f = _fraction(min(c, key=lambda o: x - o[0])[2]) if c else None
                if f:
                    g["rel_diff_ok"], g["rel_diff_ko"] = f[0], f[1] - f[0]
    return g


def _gardiens(mots, equipes, seul=None):
    """{0: [gardiens équipe de gauche], 1: [gardiens équipe de droite]}.
    seul = 0 ou 1 : rapport « une équipe », un seul bloc gardien centré, rangé de ce côté."""
    interdits = {"STATISTIQUES", "INDIVIDUELLES", "TOULOUSE"} | {w for e in equipes for w in _sa(e).split()}
    y_min = min((m[1] for m in mots if _sa(m[2]) == "ARRETS"), default=0) - 80
    out = {0: [], 1: []}
    zones = []
    for cote in ((seul,) if seul is not None else (0, 1)):
        zone = [m for m in mots if (seul is not None or (m[0] >= 500) == bool(cote)) and y_min <= m[1] < BAS]
        # rapport « une équipe » avec 2 gardiens côte à côte : deux colonnes, coupées au milieu de la page
        if seul is not None:
            ar = sorted(m[0] for m in zone if _sa(m[2]) == "ARRETS"
                        and not any(0 < m[0] - o[0] <= 70 and abs(o[1] - m[1]) <= TOL and o[2] == "%" for o in zone))
            if ar and ar[-1] - ar[0] > 250:
                xs = sorted(m[0] for m in zone)
                coupe = (xs[0] + xs[-1]) / 2
                zones += [(cote, [m for m in zone if m[0] < coupe]), (cote, [m for m in zone if m[0] >= coupe])]
                continue
        zones.append((cote, zone))
    for cote, zone in zones:
        noms = [m for m in zone if re.fullmatch(r"[A-ZÀ-Ý][A-ZÀ-Ý.'\-]{1,}", m[2]) and _sa(m[2]) not in interdits]
        lignes_noms = _lignes(noms, 8)
        for i, lg in enumerate(lignes_noms):
            y0 = sum(m[1] for m in lg) / len(lg)
            y1 = (sum(m[1] for m in lignes_noms[i + 1]) / len(lignes_noms[i + 1])) if i + 1 < len(lignes_noms) else BAS
            carte = [m for m in zone if y0 + 8 < m[1] < y1 - 8]
            g = _carte_gardien(" ".join(t for _, _, t in sorted(lg)), carte)
            if g.get("tirs_subis") is not None:
                out[cote].append(g)
    return out


# ------------------------------------------------------------------ assemblage
def _csc(page) -> tuple[int, int]:
    """Buts contre son camp de la couverture : « 14' CSC » sous « BUTEURS », à gauche (équipe A) ou à droite."""
    mots = _mots(page)
    y_but = min((m[1] for m in mots if _sa(m[2]).startswith("BUTEUR")), default=None)
    if y_but is None:
        return (0, 0)
    milieu = 500                  # _mots : millièmes de page
    cs = [m for m in mots if m[1] > y_but and re.sub(r"[^A-Z]", "", _sa(m[2])) == "CSC"]
    return (sum(m[0] < milieu for m in cs), sum(m[0] >= milieu for m in cs))


def lire(chemin: str) -> dict:
    """Lit un rapport. Lève ValueError si une page attendue manque."""
    import pymupdf
    doc = pymupdf.open(chemin)
    collectif, feuilles, mots_gk, mots_collectif = None, [], None, None
    for page in doc:
        mots = _mots(page)
        texte = _sa(" ".join(m[2] for m in mots))
        if "COMMENT SONT CONSTRUITES" in texte or "METHODOLOGIE" in texte:
            continue
        if "COLLECTIVES" in texte and collectif is None:
            collectif = _collectif(mots)
            mots_collectif = mots
        elif "FEUILLE DE STATS" in texte:
            feuilles.append(_joueurs(mots))
        elif "ARRETS" in texte and "TIRS SUBIS" in texte and mots_gk is None:
            mots_gk = mots
    if not collectif or len(feuilles) not in (1, 2):
        raise ValueError("pages « statistiques collectives » ou « feuille de stats » introuvables")
    if len(feuilles) == 1:
        # rapport « une équipe » : une seule feuille ; les deux noms sont lus dans l'en-tête de la page 02
        y_tirs = min((m[1] for m in mots_collectif if _sa(m[2]) == "TIRS"), default=0)
        noms = [m for m in mots_collectif if m[1] < y_tirs and re.fullmatch(r"[A-Z][A-Z' .-]{1,}", m[2])
                and _sa(m[2]) not in ("LE", "MATCH", "STATISTIQUES", "COLLECTIVES")]
        gauche = [m for m in noms if m[0] < 400]
        droite = [m for m in noms if m[0] > 600]
        if not gauche or not droite:
            raise ValueError("noms des équipes introuvables sur la page des stats collectives")
        eq_g, eq_d = max(gauche, key=lambda m: m[1])[2], max(droite, key=lambda m: m[1])[2]
        nom, joueurs = feuilles[0]
        feuilles = [(eq_g, joueurs if _sa(nom) == _sa(eq_g) else []), (eq_d, joueurs if _sa(nom) == _sa(eq_d) else [])]
    manquantes = [lib for cle, lib, _ in LIGNES if cle not in collectif]
    if manquantes:
        raise ValueError("lignes collectives non lues : " + ", ".join(manquantes))
    equipes = [feuilles[0][0], feuilles[1][0]]
    seul = None if (feuilles[0][1] and feuilles[1][1]) else (0 if feuilles[0][1] else 1)
    gk = _gardiens(mots_gk, equipes, seul) if mots_gk else {0: [], 1: []}
    out = {"equipes": equipes, "collectif": {}, "joueurs": [feuilles[0][1], feuilles[1][1]], "gardiens": [gk[0], gk[1]],
           "csc": _csc(doc[0])}
    for cle, _, _ in LIGNES:
        g, d = collectif[cle]
        conv = _fraction if cle in ("duels", "fautes") else _entier
        out["collectif"][cle] = (conv(g), conv(d))
        if None in out["collectif"][cle]:
            raise ValueError(f"valeur illisible pour « {cle} » : {g} / {d}")
    if not out["joueurs"][0] and not out["joueurs"][1]:
        raise ValueError("tableau des joueurs vide")
    return out


def controler(r: dict, buts_fichier: tuple[int, int], csc: tuple[int, int] | None = None) -> tuple[list[str], list[str]]:
    """(erreurs bloquantes, alertes). Règle : aucune erreur publiée, donc toute incohérence bloque.
    csc : buts contre son camp de chaque équipe (fichier buts) ; comptés dans le collectif (but, tir cadré, tir)
    et dans les buts subis du gardien adverse, mais par aucun joueur.
    Score contre le fichier buts, sommes joueurs = totaux, tirs, cadrés = tirs subis par les gardiens adverses,
    arrêts, duels qui s'équilibrent entre les deux équipes, fautes commises = fautes subies adverses."""
    bloquant, alertes = [], []
    csc = csc or r.get("csc") or (0, 0)
    c = r["collectif"]
    if c["buts"] != buts_fichier:
        bloquant.append(f"score du rapport {c['buts'][0]}-{c['buts'][1]}, fichier buts {buts_fichier[0]}-{buts_fichier[1]}")
    # duels : chaque duel a un gagnant et un perdant, donc mêmes duels joués des deux côtés
    # et gagnés équipe A + gagnés équipe B = duels joués
    (ga, ja), (gb, jb) = c["duels"]
    if ja != jb or ga + gb != ja:
        bloquant.append(f"duels : {ga}/{ja} et {gb}/{jb}, les deux équipes doivent avoir les mêmes duels joués "
                        "et les gagnés doivent faire le total")
    # fautes (subies / commises) : les fautes commises par l'un sont les fautes subies par l'autre
    (sa, ca), (sb, cb) = c["fautes"]
    if sa != cb or sb != ca:
        bloquant.append(f"fautes : {sa}/{ca} et {sb}/{cb}, fautes commises d'une équipe ≠ fautes subies de l'autre")
    # coups francs = fautes subies, sauf exception : penalty ou jet franc (6e faute et +), avantage laissé,
    # coup franc indirect sans faute (4 secondes, retour au gardien...). Écart = à vérifier, pas bloquant.
    if "coups_francs" in c:
        for k in (0, 1):
            cf, fs = c["coups_francs"][k], c["fautes"][k][0]
            if cf != fs:
                alertes.append(f"{r['equipes'][k]} : {cf} coups francs pour {fs} fautes subies, vérifier l'exception "
                               "(penalty, jet franc, avantage, coup franc indirect sans faute)")
    for k in (0, 1):
        eq = r["equipes"][k]
        if c["cadres"][k] + c["hors_cadre"][k] + c["contres"][k] != c["tirs"][k]:
            bloquant.append(f"{eq} : cadrés + hors cadre + contrés ≠ tirs totaux ({c['tirs'][k]})")
        if c["buts"][k] > c["cadres"][k]:
            bloquant.append(f"{eq} : {c['buts'][k]} buts pour {c['cadres'][k]} tirs cadrés")
        for cle, hc, lib in [("tirs", "hc_tirs", "tirs"), ("cadres", "hc_cadres", "tirs cadrés"), ("buts", "hc_buts", "buts"), ("pertes", "hc_pertes", "pertes"), ("recup", "hc_recup", "récupérations"),
                             ("inter", "hc_inter", "interceptions"), ("passes_loupees", "hc_passes_loupees", "passes loupées")]:
            if any(hc not in g for g in r["gardiens"][k]):
                continue                  # ancien modèle de rapport : cette ligne « hors cage » n'existe pas
            if not r["joueurs"][k] and not r["gardiens"][k]:
                continue                  # rapport « une équipe » : pas de feuille individuelle pour l'adversaire
            somme = sum(j[cle] or 0 for j in r["joueurs"][k]) + sum(g.get(hc) or 0 for g in r["gardiens"][k])
            if cle == "passes_loupees":   # « P.Loupé jeu » des gardiens : on rajoute leurs relances loupées
                somme += sum(g.get("rel_diff_ko") or 0 for g in r["gardiens"][k] if g.get("pl_jeu"))
            n_csc = csc[k] if cle in ("tirs", "cadres", "buts") else 0   # contre son camp : chez aucun joueur
            if somme + n_csc != c[cle][k]:
                bloquant.append(f"{eq} : {lib}, somme des joueurs {somme}" + (f" + {n_csc} CSC" if n_csc else "")
                                + f", total collectif {c[cle][k]}")
        for j in r["joueurs"][k]:
            if (j.get("buts") or 0) > (j.get("cadres") or 0):
                bloquant.append(f"{eq} / {j['nom']} : {j['buts']} but(s) pour {j['cadres']} tir(s) cadré(s)")
        # but encaissé en power play : le gardien était sorti, il s'ajoute à ses tirs et buts subis pour faire le total
        pp = sum(g.get("buts_pp") or 0 for g in r["gardiens"][1 - k])
        txt_pp = f" + {pp} en power play" if pp else ""
        adverse = sum(g.get("tirs_subis") or 0 for g in r["gardiens"][1 - k])
        if r["gardiens"][1 - k] and adverse + pp != c["cadres"][k]:
            bloquant.append(f"{eq} : {c['cadres'][k]} tirs cadrés, mais {adverse} tirs subis par les gardiens adverses{txt_pp}")
        bs = sum(g.get("buts_subis") or 0 for g in r["gardiens"][1 - k])
        if r["gardiens"][1 - k] and bs + pp != c["buts"][k]:
            bloquant.append(f"{eq} : {c['buts'][k]} buts, mais {bs} buts subis par les gardiens adverses{txt_pp}")
        for g in r["gardiens"][k]:
            if None not in (g.get("arrets"), g.get("tirs_subis"), g.get("buts_subis")) and g["arrets"] + g["buts_subis"] != g["tirs_subis"]:
                bloquant.append(f"{g['nom']} : arrêts + buts subis ≠ tirs subis")
    return bloquant, alertes


def controler_buteurs(r: dict, buts_match, ids=None) -> list[str]:
    """Buts de chaque joueur de champ dans le rapport = ses buts dans le fichier buts (hors CSC).
    Les gardiens n'ont pas de ligne « buts » lisible dans leur carte : leurs buts sont couverts par le score."""
    from collections import Counter
    import data
    out = []
    for k, club in enumerate(r.get("clubs", [])):
        if not r["joueurs"][k]:
            continue                      # rapport « une équipe » : pas de feuille pour l'adversaire
        gk = [data.slug(g["nom"]) for g in r["gardiens"][k] if g.get("nom")]
        est_gk = lambda x: any(s and (x == s or str(x).endswith("-" + s)) for s in gk)
        rap = Counter()
        for j in r["joueurs"][k]:
            if j.get("buts"):
                rap[j.get("id") or j["nom"]] += j["buts"]
        fich = Counter(b.id_buteur or b.joueur for b in buts_match.itertuples()
                       if b.club_marque == club and not b.est_csc and not est_gk(b.id_buteur or ""))
        if rap != fich:
            diff = [f"{x} : rapport {rap.get(x, 0)}, fichier buts {fich.get(x, 0)}" for x in sorted(set(rap) | set(fich), key=str)
                    if rap.get(x, 0) != fich.get(x, 0)]
            out.append(f"{club}, buteurs différents du fichier buts ({' ; '.join(diff)})")
    return out
