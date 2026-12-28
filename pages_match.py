"""
Pages d'analyse tirées du XML Nacsport (en plus des cartes de terrain) :
  1. Sur le terrain au moment des buts  : descripteurs « T_<n°>.<NOM> » cochés sur les tags But
  2. Par où on attaque                  : descripteurs Entree_gauche / Entree_axe / Entree_droite / Sans_entree
                                          cochés sur les catégories d'attaque de l'équipe (ATT, Trans OFF, Touche...)
  3. Les temps forts (momentum)         : repères de chrono (descripteurs 02, 04 ... 40) cochés sur
                                          « Debut 1ere MT » et « Debut 2eme MT », au moment où le chrono les affiche
Chaque page n'est produite que si les tags correspondants existent dans le XML.
"""
import re
import difflib
import xml.etree.ElementTree as ET
import numpy as np
import matplotlib
import matplotlib.patches
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrow, FancyBboxPatch

import cartes as C
import possession
from nacsport_xml import lire_xml, norm, TIRS

ENTREES = {"entree_gauche": "Gauche", "entree_axe": "Axe", "entree_droite": "Droite", "sans_entree": "Sans entrée"}
COULOIRS = ["Gauche", "Axe", "Droite"]
# Catégories qui ouvrent une possession (même définition que la ligne POSSESSIONS de la page 02 :
# penalty et jet franc n'en sont pas)
POSSESSIONS = ["att 4-0", "att 1-2-1", "att", "trans off", "touche off", "touche def", "coup franc", "corner"]
# Possessions qui partent forcément de sa moitié : un descripteur d'entrée est attendu
ENTREE_OBLIGATOIRE = ["att 4-0", "att 1-2-1", "att", "touche def"]
# Temps forts : poids de chaque action dans la pression offensive d'une minute (le but est affiché à part)
POIDS = [
    ("Tir cadré (but compris)", 3), ("Tir cadré dans les 10 m (bonus)", 1), ("Tir non cadré ou contré", 1.5),
    ("Corner", 1), ("Coup franc", 1), ("Touche offensive", 0.5), ("Ballon gagné dans le camp adverse", 1),
    ("Duel offensif gagné dans le camp adverse", 0.5), ("Faute subie dans le camp adverse", 0.5),
    ("Transition offensive", 0.5),
]


# ------------------------------------------------------------------ lecture

def _vid_(t):
    """Temps vidéo comme la timeline Nacsport (1:17:17 au-delà d'une heure)."""
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"

def _instances(xml_path):
    out = []
    for i in ET.parse(xml_path).getroot().find("ALL_INSTANCES"):
        out.append(dict(id=int(i.findtext("ID")), t=float(i.findtext("start") or 0),
                        fin=float(i.findtext("end") or 0), code=norm(i.findtext("code")),
                        labels=[(norm(l.findtext("text")), float(l.findtext("click_time") or 0))
                                for l in i.findall("label")]))
    return out


def _equipe(code, equipes):
    return next((e for e in equipes if code.upper().endswith(" " + norm(e).upper())), None)


def chrono(inst):
    """Repères (temps vidéo, minute de jeu) : début de période + descripteurs 02..20 / 22..40."""
    reperes, infos = [], []
    t2 = next((i["t"] for i in inst if i["code"].lower().startswith("debut 2")), None)
    for i in inst:
        low = i["code"].lower()
        # repère posé comme catégorie à part (bouton « 02 », « 04 »... dans Nacsport)
        if low.strip().isdigit():
            m = int(low)
            if t2 is not None and i["t"] >= t2 and m <= 20:
                m += 20
            reperes.append((i["t"], m))
            continue
        if not low.startswith("debut"):
            continue
        mt2 = low.startswith("debut 2")
        base = 20 if mt2 else 0
        reperes.append((i["t"], base))
        for txt, ct in i["labels"]:
            if txt.isdigit():
                m = int(txt)
                if mt2 and m <= 20:   # 2e MT notée 02..20 au lieu de 22..40
                    m += 20
                reperes.append((ct, m))
    reperes.sort()
    if len(reperes) < 3:
        return None, ["Momentum : aucun repère de chrono (02, 04...) dans le XML."]
    for (t0, m0), (t1, m1) in zip(reperes, reperes[1:]):
        if m1 <= m0 and not (m0 == 20 and m1 == 20):
            infos.append(f"Momentum : repère {m1:02d}' placé avant ou au même moment que {m0:02d}' : à vérifier.")
    attendus = set(range(2, 41, 2))
    manquants = sorted(attendus - {m for _, m in reperes})
    if manquants:
        infos.append("Momentum : repères absents " + ", ".join(f"{m:02d}" for m in manquants)
                     + " (minutes interpolées entre les repères voisins).")
    return reperes, infos


def minute_jeu(t, reperes):
    """Temps vidéo -> minute de jeu (interpolation entre repères, mi-temps bloquée à 20')."""
    ts = [r[0] for r in reperes]
    ms = [r[1] for r in reperes]
    if t <= ts[0]:
        return 0.0
    for (t0, m0), (t1, m1) in zip(reperes, reperes[1:]):
        if t0 <= t <= t1:
            if m1 <= m0:
                return float(m0)
            return m0 + (m1 - m0) * (t - t0) / (t1 - t0)
    return float(ms[-1])


# ------------------------------------------------------------------ 1. sur le terrain
def _joueur_T(label, roster):
    """'T_8.SAADOUI' -> (équipe, nom compo) ; numéro d'abord, puis nom le plus proche."""
    m = re.match(r"T_\s*(\d+)\s*\.?\s*(.*)$", label, re.I)
    if not m:
        return None, None
    num, nom = int(m.group(1)), m.group(2).strip().upper()
    cands = [(e, p["nom"]) for e, ps in roster.items() for p in ps if p["numero"] == num]
    if not cands:
        return None, None
    best = max(cands, key=lambda c: difflib.SequenceMatcher(None, c[1], nom).ratio())
    if difflib.SequenceMatcher(None, best[1], nom).ratio() < 0.6:
        return None, None
    return best


def sur_le_terrain(inst, equipes, roster, reperes, buteurs_base=None):
    buts, alertes = [], []
    for i in inst:
        if not i["code"].lower().startswith("but "):
            continue
        eq = _equipe(i["code"], equipes)
        if not eq:
            continue
        presents = {e: [] for e in equipes}
        for txt, _ in i["labels"]:
            if txt.upper().startswith("T_"):
                e, nom = _joueur_T(txt, roster)
                if e:
                    presents[e].append(nom)
                else:
                    alertes.append(f"But ID {i['id']} ({_vid_(i['t'])} vidéo) : « {txt} » coché sur le terrain ne correspond à "
                                   "aucun joueur de la compo (nom ou numéro à corriger dans Nacsport ou dans la compo)")
        for txt, _ in i["labels"]:
            if txt and not txt.upper().startswith("T_"):
                e, nom = _joueur_T("T_" + txt, roster)
                gk = e and any(p["nom"] == nom and p.get("gardien") for p in roster.get(e, []))
                if gk and presents[e] and nom not in presents[e] and len(presents[e]) < 5:
                    presents[e].append(nom)   # gardien coché sans T_ (« 1.LOKOKA ») : compté sur le terrain, sauf si
                                              # 5 joueurs sont déjà cochés (power play : le gardien est sorti)
        buteur = next((re.sub(r"^\d+\s*\.?\s*", "", t).upper() for t, _ in i["labels"]
                       if not t.upper().startswith("T_") and
                       any(p["nom"] == re.sub(r"^\d+\s*\.?\s*", "", t).upper() and not p.get("gardien")
                           for p in roster.get(eq, []))), None)
        mn = minute_jeu(i["t"], reperes) if reperes else None
        buts.append(dict(id=i["id"], t=i["t"], equipe=eq, buteur=buteur, minute=mn, presents=presents))
        n = len(presents[eq])
        if n and n != 5:
            alertes.append(f"But {eq} ID {i['id']} ({_vid_(i['t'])} vidéo) : {n} joueurs {eq} cochés sur le terrain "
                           f"({', '.join(presents[eq])}), 5 attendus gardien compris : "
                           + ("il en manque" if n < 5 else "un de trop"))
        if n and buteur and buteur not in presents[eq]:
            alertes.append(f"But {eq} ID {i['id']} ({_vid_(i['t'])} vidéo) : le buteur {buteur} n'est pas coché "
                           f"sur le terrain (coche T_{buteur})")
    # Buteur non coché sur le clip « But » du XML : on le prend dans la base des buteurs,
    # dans l'ordre des buts de l'équipe (même nombre de buts des deux côtés requis).
    for e in equipes:
        bx = sorted([b for b in buts if b["equipe"] == e], key=lambda b: b["t"])
        bb = (buteurs_base or {}).get(e) or []
        if not bb or len(bb) != len(bx):
            continue
        for b, (mn_b, nom_b) in zip(bx, bb):
            if not b["buteur"] or str(nom_b).upper() == "CSC":   # contre son camp : la base fait foi
                b["buteur"] = nom_b
            if b["minute"] is not None and mn_b is not None:
                _PAIRES.setdefault(e, []).append((b["minute"], mn_b))
    if not any(any(b["presents"].values()) for b in buts):
        return None, alertes
    # +/- par joueur, seulement pour les équipes cochées
    stats = {}
    for e in equipes:
        coche = [b for b in buts if b["presents"][e]]
        if not coche:
            continue
        contre_connu = all(b["presents"][e] for b in buts if b["equipe"] != e)
        for b in coche:
            for nom in b["presents"][e]:
                num = next((p["numero"] for p in roster.get(e, []) if p["nom"] == nom), "")
                s = stats.setdefault((e, nom), dict(equipe=e, nom=nom, num=num, pour=0, contre=0,
                                                    contre_connu=contre_connu))
                if b["equipe"] == e:
                    s["pour"] += 1
                else:
                    s["contre"] += 1
    gardiens = {p["nom"] for ps in roster.values() for p in ps if p.get("gardien")}
    return dict(buts=sorted(buts, key=lambda b: b["t"]), stats=list(stats.values()), gardiens=gardiens), alertes


# ------------------------------------------------------------------ 2. entrées
def _base(code, e):
    return code[: -len(e)].strip().lower()


def entrees(inst, equipes, df):
    res, alertes = {}, []
    for e in equipes:
        poss, total = [], 0
        for i in inst:
            if _equipe(i["code"], equipes) != e:
                continue
            base = _base(i["code"], e)
            if base in POSSESSIONS:
                total += 1
            labs = [ENTREES[t.lower()] for t, _ in i["labels"] if t.lower() in ENTREES]
            if labs:
                poss.append((i["t"], i["fin"], labs[0]))
            elif base in ENTREE_OBLIGATOIRE:
                mn, sec = divmod(int(i["t"]), 60)
                alertes.append(f"ID {i['id']} « {i['code']} » ({_vid_(i['t'])} vidéo) : pas de descripteur "
                               f"d'entrée (Entree_gauche / axe / droite ou Sans_entree)")
        if not poss:
            continue
        tirs = df[(df.equipe == e) & df.action.isin(TIRS)]
        lignes = {}
        for s_, f, lab in poss:
            w = tirs[(tirs.t >= s_ - 1) & (tirs.t <= f + 2)]
            d = lignes.setdefault(lab, dict(n=0, tir=0, but=0))
            d["n"] += 1
            d["tir"] += int(len(w) > 0)
            d["but"] += int((w.action == "But").any())
        res[e] = dict(total=len(poss), possessions=total, lignes=lignes)
    # les oublis ne comptent que pour une équipe dont les entrées sont taguées
    alertes = [a for a in alertes if any(f" {e}»" in a.replace(" »", "»") for e in res)]
    return res, alertes


# ------------------------------------------------------------------ 3. momentum
def momentum(df, equipes, reperes, inst):
    """Pression offensive par minute de jeu (0..39) pour chaque équipe, et buts (équipe, minute)."""
    val = np.zeros((2, 40))
    d = df[df.equipe.isin(equipes)].copy()
    d["min"] = [minute_jeu(t, reperes) for t in d.t]
    haut = d.Y >= 20
    regles = [  # (masque, poids)
        # tir cadré = but compris (même définition que les stats et la version sans positions)
        (d.action.isin(["Tir cadré", "But"]), 3), (d.action.isin(["Tir cadré", "But"]) & (d.Y >= 30), 1),
        (d.action.isin(["Tir contré", "Tir hors cadre", "Poteau"]), 1.5),
        (d.action.isin(["Récupération", "Interception"]) & haut, 1),
        ((d.action == "Duel gagné") & haut, 0.5), ((d.action == "Faute subie") & haut, 0.5),
    ]
    for j, e in enumerate(equipes):
        for masque, p in regles:
            for m in d[masque & (d.equipe == e)]["min"]:
                val[j, min(39, int(m))] += p
    # phases de jeu (catégories sans position)
    phases = {"corner": 1, "coup franc": 1, "touche off": 0.5, "trans off": 0.5}
    for i in inst:
        e = _equipe(i["code"], equipes)
        if e and _base(i["code"], e) in phases:
            val[equipes.index(e), min(39, int(minute_jeu(i["t"], reperes)))] += phases[_base(i["code"], e)]
    b = d[d.action == "But"]
    buts = [(e, minute_jeu(t, reperes)) for e, t in zip(b.equipe, b.t)]
    return val, buts


# ------------------------------------------------------------------ dessin
def _fig(num, kicker, titre):
    fig = C.nouvelle_fig()
    C.cadre_page(fig, kicker, titre, num)
    return fig


_BASE = {}   # minutes de la base buteurs par équipe, pour afficher la même minute qu'en couverture
_PAIRES = {}  # {équipe: [(minute chrono XML, minute de la base)]} : buts appariés dans l'ordre


def _min_txt(m, e=None):
    """Minute affichée : celle de la base buteurs si elle est à 1' près du chrono, sinon le chrono."""
    if m is None:
        return ""
    for mx, mb in _PAIRES.get(e, []):
        if abs(mx - m) < 0.02:
            return f"{mb}'"          # la base buteurs fait foi (le XML est en temps vidéo continu)
    mc = int(m) + 1
    proches = [mb for mb in _BASE.get(e, []) if abs(mb - mc) <= 1]
    return f"{min(proches, key=lambda mb: abs(mb - mc)) if proches else mc}'"


def _presents_txt(b, data, equipes):
    eq_pres = b["equipe"] if b["presents"][b["equipe"]] else \
        next((e for e in equipes if b["presents"][e]), b["equipe"])
    pres = b["presents"][eq_pres]
    champ = [p for p in pres if p not in data["gardiens"]]
    gk = [p for p in pres if p in data["gardiens"]]
    prefixe = f"{eq_pres} : " if eq_pres != b["equipe"] else ""   # but encaissé : nos joueurs présents
    if not pres:
        return "joueurs non cochés"
    return prefixe + "  ".join(champ) + (f", GB {gk[0]}" if gk else "")


def page_terrain_story(pdf, num, data, equipes):
    """Story 9:16 : les buts en haut sur toute la largeur, le bilan par joueur dessous."""
    fig = _fig(num, "Sur le terrain", "Qui était là sur les buts")
    col = {e: C.COUL_EQ[k] for k, e in enumerate(equipes)}
    lignes = sorted(data["stats"], key=lambda s: (equipes.index(s["equipe"]), -(s["pour"] - s["contre"]), s["nom"]))
    dispo = 13.25 - 2.15 - 0.7                                   # pouces utiles (titre et note de bas exclus)
    pas_b = min(0.82, 0.5 * dispo / max(1, len(data["buts"])))
    pas_j = min(0.42, (dispo - pas_b * len(data["buts"]) - 0.8) / max(1, len(lignes)))
    t = 2.15
    fig.text(0.07, C.yt(t), "LES BUTS", fontproperties=C.POPB, fontsize=11.5, color=C.GRIS)
    t += 0.5
    for b in data["buts"]:
        c = col[b["equipe"]]
        mn = _min_txt(b["minute"], b["equipe"])
        xt = 0.2 if mn else 0.07          # sans chrono : pas de minute, le texte part du bord
        fig.text(0.07, C.yt(t + 0.08), mn, fontproperties=C.PLAY, fontsize=27, color=c, va="center")
        fig.text(xt, C.yt(t - 0.06), (b["buteur"] or "?") + f"  ({b['equipe']})", fontproperties=C.POPB,
                 fontsize=13.5, color=c if not mn else C.ENCRE, va="center")
        fig.text(xt, C.yt(t + 0.2), _presents_txt(b, data, equipes), fontproperties=C.POPS, fontsize=10.5,
                 color="#3A3936", va="center")
        t += pas_b
    t += 0.15
    fig.add_artist(Line2D([0.07, 0.93], [C.yt(t), C.yt(t)], transform=fig.transFigure, c="#E2DECF", lw=1.2))
    t += 0.4
    fig.text(0.07, C.yt(t), "JOUEUR", fontproperties=C.POPB, fontsize=11.5, color=C.GRIS)
    for lab, xx in (("POUR", 0.71), ("CONTRE", 0.83), ("+/-", 0.93)):
        fig.text(xx, C.yt(t), lab, fontproperties=C.POPB, fontsize=11.5, color=C.GRIS, ha="right")
    t += 0.45
    for k, s_ in enumerate(lignes):
        c = col[s_["equipe"]]
        y = C.yt(t)
        if k % 2 == 0:
            fig.add_artist(matplotlib.patches.Rectangle((0.065, y - pas_j / 2 / C.haut_in()), 0.875,
                                                        pas_j / C.haut_in(), transform=fig.transFigure,
                                                        fc="#EAE6D9", ec="none", zorder=-5))
        nom = s_["nom"] + (" (GB)" if s_["nom"] in data["gardiens"] else "")
        fig.text(0.075, y, str(s_["num"]), fontproperties=C.POPB, fontsize=12, color=c, va="center")
        fig.text(0.13, y, nom, fontproperties=C.POPS, fontsize=12, color=C.ENCRE, va="center")
        fig.text(0.71, y, str(s_["pour"]), fontproperties=C.PLAY, fontsize=17, color=c, ha="right", va="center")
        contre = str(s_["contre"]) if s_["contre_connu"] else "–"
        fig.text(0.83, y, contre, fontproperties=C.PLAY, fontsize=17, color=C.ENCRE, ha="right", va="center")
        pm = s_["pour"] - s_["contre"] if s_["contre_connu"] else s_["pour"]
        fig.text(0.93, y, (f"{'+' if pm > 0 else ''}{pm}") if s_["contre_connu"] else "–", fontproperties=C.PLAY,
                 fontsize=17, color=c, ha="right", va="center")
        t += pas_j
    fig.text(0.07, C.yb(0.85), "Pour : buts de l'équipe avec le joueur sur le terrain. Contre : buts encaissés\n"
             "avec lui sur le terrain. GB : gardien", fontproperties=C.POP, fontsize=9, color=C.GRIS,
             linespacing=1.4)
    pdf.savefig(fig, facecolor=C.CREME)
    plt.close(fig)


def page_terrain(pdf, num, data, equipes):
    if C.STORY:
        return page_terrain_story(pdf, num, data, equipes)
    fig = _fig(num, "Sur le terrain", "Qui était là sur les buts")
    col = {e: C.COUL_EQ[k] for k, e in enumerate(equipes)}
    # gauche : chaque but avec les 5 présents
    fig.text(0.07, 0.805, "LES BUTS", fontproperties=C.POPB, fontsize=8, color=C.GRIS)
    y = 0.765
    pas = min(0.105, 0.66 / max(1, len(data["buts"])))
    for b in data["buts"]:
        c = col[b["equipe"]]
        fig.text(0.07, y, _min_txt(b["minute"], b["equipe"]), fontproperties=C.PLAY, fontsize=20, color=c, va="center")
        fig.text(0.155, y + 0.019, (b["buteur"] or "?") + f"  ({b['equipe']})", fontproperties=C.POPB,
                 fontsize=10, color=C.ENCRE, va="center")
        eq_pres = b["equipe"] if b["presents"][b["equipe"]] else \
            next((e for e in equipes if b["presents"][e]), b["equipe"])
        pres = b["presents"][eq_pres]
        champ = [p for p in pres if p not in data["gardiens"]]
        gk = [p for p in pres if p in data["gardiens"]]
        prefixe = f"{eq_pres} : " if eq_pres != b["equipe"] else ""   # but encaissé : nos joueurs présents
        l1 = prefixe + "  ".join(champ[:2]) if pres else "joueurs non cochés"
        l2 = "  ".join(champ[2:]) + (f", GB {gk[0]}" if gk else "")
        fig.text(0.155, y - 0.004, l1, fontproperties=C.POPS, fontsize=8.5, color="#3A3936", va="center")
        fig.text(0.155, y - 0.026, l2, fontproperties=C.POPS, fontsize=8.5, color="#3A3936", va="center")
        y -= pas
    # droite : bilan par joueur
    x0 = 0.60
    fig.add_artist(Line2D([0.565, 0.565], [0.12, 0.81], transform=fig.transFigure, c="#E2DECF", lw=1))
    fig.text(x0, 0.805, "JOUEUR", fontproperties=C.POPB, fontsize=8, color=C.GRIS)
    for lab, xx in (("POUR", 0.79), ("CONTRE", 0.855), ("+/-", 0.93)):
        fig.text(xx, 0.805, lab, fontproperties=C.POPB, fontsize=8, color=C.GRIS, ha="right")
    lignes = sorted(data["stats"], key=lambda s: (equipes.index(s["equipe"]), -(s["pour"] - s["contre"]), s["nom"]))
    pas = min(0.045, 0.66 / max(1, len(lignes)))
    y = 0.77
    for s in lignes:
        c = col[s["equipe"]]
        nom = s["nom"] + (" (GB)" if s["nom"] in data["gardiens"] else "")
        fig.text(x0, y, str(s["num"]), fontproperties=C.POPB, fontsize=8.5, color=c, va="center")
        fig.text(x0 + 0.032, y, nom, fontproperties=C.POPS, fontsize=8.5, color=C.ENCRE, va="center")
        fig.text(0.79, y, str(s["pour"]), fontproperties=C.PLAY, fontsize=13, color=c, ha="right", va="center")
        contre = str(s["contre"]) if s["contre_connu"] else "–"
        fig.text(0.855, y, contre, fontproperties=C.PLAY, fontsize=13, color=C.ENCRE, ha="right", va="center")
        pm = s["pour"] - s["contre"] if s["contre_connu"] else s["pour"]
        sg = "+" if pm > 0 else ""
        fig.text(0.93, y, f"{sg}{pm}" if s["contre_connu"] else "–", fontproperties=C.PLAY, fontsize=13,
                 color=c, ha="right", va="center")
        y -= pas
    fig.text(0.07, 0.09, "Pour : buts de l'équipe avec le joueur sur le terrain. Contre : buts encaissés "
             "avec lui sur le terrain. GB : gardien", fontproperties=C.POP, fontsize=6, color=C.GRIS)
    pdf.savefig(fig, facecolor=C.CREME)
    plt.close(fig)


def page_entrees(pdf, num, data, equipes):
    fig = _fig(num, "Progression", "Par où on attaque")
    eqs = [e for e in equipes if e in data]
    S = C.STORY
    bloc = 0.72 / len(eqs)
    for j, e in enumerate(eqs):
        col = C.COUL_EQ[equipes.index(e)]
        d = data[e]
        haut = C.yt(2.45 + j * 5.35) if S else 0.815 - j * bloc
        C.nom_equipe(fig, 0.07, haut, e, col, fontsize=24 if S else 17)
        autres = d["possessions"] - d["total"]
        tp = d["total"]
        debut = (f"{tp} possession{'s' if tp > 1 else ''} partie{'s' if tp > 1 else ''} de notre moitié. "
                 + (f"Les {autres} autres démarrent" if autres > 1 else ("L'autre démarre" if autres == 1 else "Aucune ne démarre")))
        fig.text(0.07, haut - (0.25 / C.haut_in() if S else 0.022),
                 debut + " déjà\ndans le camp adverse (touches, corners, coups francs, récupérations hautes)."
                 if S else
                 debut + " déjà dans le camp adverse\n(touches, corners, coups francs, récupérations hautes).",
                 fontproperties=C.POP, fontsize=10.5 if S else 7.5, color="#55534F", va="top", linespacing=1.4)
        h_terrain = 3.45 / C.haut_in() if S else bloc - 0.19
        ax = fig.add_axes([0.07, haut - (0.95 / C.haut_in() if S else 0.06) - h_terrain, 0.86, h_terrain])
        ax.set_anchor("C")
        C.terrain(ax)
        ax.annotate("", xy=(C.L + 1.3, -0.6), xytext=(C.L - 5, -0.6),
                    arrowprops=dict(arrowstyle="-|>", color=C.ENCRE, lw=1))
        entres = sum(d["lignes"].get(c, {}).get("n", 0) for c in COULOIRS) or 1
        for c, ycen in zip(COULOIRS, (C.W * 5 / 6, C.W / 2, C.W / 6)):   # gauche en haut (équipe vers la droite)
            v = d["lignes"].get(c, dict(n=0, tir=0, but=0))
            larg = 0.6 + 4.2 * v["n"] / entres
            ax.add_patch(FancyArrow(12, ycen, 14, 0, width=larg, head_width=larg * 1.6 + 0.6, head_length=2.6,
                                    length_includes_head=True, fc=col, ec="none",
                                    alpha=0.35 + 0.65 * v["n"] / entres, zorder=5))
            ax.text(27.3, ycen + 1.1, c, fontproperties=C.PLAY, fontsize=15, color=col, va="center", zorder=6,
                    bbox=dict(fc=C.CREME, ec="none", pad=1.5, alpha=0.9))
            ax.text(27.3, ycen - 1.4, f"{v['n']} ({round(100 * v['n'] / d['total'])} %)",
                    fontproperties=C.POPS, fontsize=11, color=C.ENCRE, va="center", zorder=6,
                    bbox=dict(fc=C.CREME, ec="none", pad=1.5, alpha=0.9))
        s_ = d["lignes"].get("Sans entrée", dict(n=0, tir=0, but=0))
        ax.text(4.2, C.W / 2, f"{s_['n']}\nsans\nentrée", fontproperties=C.POPB, fontsize=9, color=C.GRIS,
                ha="center", va="center", zorder=6, linespacing=1.1)
        # chiffres clés sous le terrain
        fav = max(COULOIRS, key=lambda c: d["lignes"].get(c, {}).get("n", 0))
        items = [("Entrées camp adverse", f"{d['total'] - s_['n']}/{d['total']}"), ("Couloir favori", fav)]
        ax.apply_aspect()
        pos = ax.get_position()
        yk = pos.y0 - (0.62 / C.haut_in() if S else 0.06)
        for i, (lab, val) in enumerate(items):
            xx = pos.x0 + pos.width * (0.30 if i == 0 else 0.70)
            fig.text(xx, yk, str(val), fontproperties=C.PLAY, fontsize=29 if S else 21, color=col, ha="center")
            fig.text(xx, yk - (0.3 / C.haut_in() if S else 0.022), lab.upper(), fontproperties=C.POPS,
                     fontsize=10 if S else 7, color="#55534F", ha="center")
    fig.text(0.07, C.yb(0.85) if S else 0.09, "Couloir où le ballon franchit la ligne médiane, une fois par possession",
             fontproperties=C.POP, fontsize=9 if S else 6.5, color=C.GRIS)
    pdf.savefig(fig, facecolor=C.CREME)
    plt.close(fig)


def page_momentum(pdf, num, val, buts, equipes):
    """Une barre par tranche de 2 min, d'un seul côté : celui de l'équipe qui domine la tranche."""
    fig = _fig(num, "Momentum", "Les temps forts")
    tr = val.reshape(2, 20, 2).sum(axis=2)          # (équipe, tranche de 2 min)
    net = tr[0] - tr[1]
    mx = max(1e-6, np.abs(net).max())
    S = C.STORY
    ax = fig.add_axes([0.07, C.yb(1.2), 0.86, C.yt(2.2) - C.yb(1.2)] if S else [0.07, 0.12, 0.86, 0.68])
    x = np.arange(20) * 2 + 1
    ax.bar(x, net, width=1.7, color=[C.COUL_EQ[0] if v >= 0 else C.COUL_EQ[1] for v in net], zorder=3)
    ax.axhline(0, color=C.ENCRE, lw=1.2, zorder=4)
    ax.axvline(20, color=C.GRIS, lw=1, ls=(0, (3, 3)), zorder=2)
    ax.text(20, mx * 1.42, "MI-TEMPS", fontproperties=C.POPB, fontsize=10 if S else 6.5, color=C.GRIS,
            ha="center")
    ax.set_xlim(0, 40)
    ax.set_ylim(-mx * 1.5, mx * 1.5)
    # buts : ballon au-dessus de la tranche, du côté de l'équipe qui marque
    deja = {}
    for e, m in sorted(buts, key=lambda b: b[1]):
        j = equipes.index(e)
        sg = 1 if j == 0 else -1
        k = min(19, int(m // 2))
        h = max(sg * net[k], 0) + mx * 0.2
        dx = deja.get(k, 0)
        deja[k] = dx + 1
        xb = 2 * k + 1 + (dx - 0.5) * 0.9 if dx or any(min(19, int(mm // 2)) == k and ee == e and mm != m
                                                       for ee, mm in buts) else 2 * k + 1
        yb = sg * h
        ax.scatter([xb], [yb], s=230 if S else 120, c="white", edgecolors=C.ENCRE, linewidths=0.9, zorder=6)
        ax.scatter([xb], [yb], marker="p", s=55 if S else 28, c=C.ENCRE, zorder=7)
        ax.text(xb, yb + sg * mx * (0.09 if S else 0.11), _min_txt(m, e), fontproperties=C.POPB,
                fontsize=10.5 if S else 7, color=C.COUL_EQ[j],
                ha="center", va="center")
    ax.set_xticks(range(0, 41, 4))
    ax.set_xticklabels([f"{m}'" for m in range(0, 41, 4)], fontproperties=C.POP, fontsize=10.5 if S else 7.5)
    ax.set_yticks([])
    for sp in ("top", "right", "left"):
        ax.spines[sp].set_visible(False)
    ax.spines["bottom"].set_color(C.GRIS)
    ax.patch.set_alpha(0)
    for j, yy in ((0, mx * 1.38), (1, -mx * 1.18)):
        xf, yf = fig.transFigure.inverted().transform(ax.transData.transform((0.3, yy)))
        C.nom_equipe(fig, xf, yf, equipes[j], C.COUL_EQ[j], fontsize=22 if S else 16, va="center")
    pdf.savefig(fig, facecolor=C.CREME)
    plt.close(fig)


# ------------------------------------------------------------------ point d'entrée
def page_possession(pdf, num, res, equipes):
    """Temps passé avec le ballon (temps de jeu effectif, arrêts retirés) : barre du match, chiffres
    de chaque équipe, puis une barre par mi-temps."""
    S, P_ = C.STORY, C.POST
    k = 1.3 if S else (1.12 if P_ else 1)                       # taille des textes
    H = C.haut_in()
    titre = 1.9 if S else 1.45
    f = (H - titre - 0.9) / (7.874 - 1.45 - 0.9)                 # étirement vertical selon le format
    Y = lambda pouces: C.yt(titre + pouces * f)                  # position sous le titre
    fig = _fig(num, "Possession", "Qui a eu le ballon")
    r = res["equipes"]
    a, b = equipes
    cols = {a: C.COUL_EQ[0], b: C.COUL_EQ[1]}

    def barre(y, pa, h):
        hh = h / H
        fig.add_artist(matplotlib.patches.Rectangle((0.07, y - hh), 0.86 * pa, hh, transform=fig.transFigure,
                                                    fc=cols[a], ec="none"))
        fig.add_artist(matplotlib.patches.Rectangle((0.07 + 0.86 * pa, y - hh), 0.86 * (1 - pa), hh,
                                                    transform=fig.transFigure, fc=cols[b], ec="none"))

    for e, x in ((a, 0.07), (b, 0.55)):
        C.nom_equipe(fig, x, Y(0.45), e, cols[e], fontsize=17 * k)
    barre(Y(0.75), r[a]["pct"] / 100, 0.45 * k)
    for e, x in ((a, 0.07), (b, 0.55)):
        d = r[e]
        fig.text(x, Y(1.95), f"{d['pct']} %", fontproperties=C.PLAY, fontsize=40 * k, color=cols[e])
        fig.text(x, Y(2.35), f"{d['mmss']} avec le ballon", fontproperties=C.POPB, fontsize=11 * k, color=C.ENCRE)
        fig.text(x, Y(2.65), f"{d['n']} possession{'s' if d['n'] > 1 else ''}", fontproperties=C.POPS, fontsize=10 * k, color=C.ENCRE)
        fig.text(x, Y(2.92), f"{d['moy']} s en moyenne", fontproperties=C.POPS, fontsize=10 * k, color=C.ENCRE)
    for j, (lab, cle) in enumerate((("1re mi-temps", "pct_mt1"), ("2e mi-temps", "pct_mt2"))):
        y0 = 3.55 + j * 0.85
        fig.text(0.07, Y(y0), lab.upper(), fontproperties=C.POPB, fontsize=8.5 * k, color=C.GRIS)
        barre(Y(y0 + 0.12), r[a][cle] / 100, 0.28 * k)
        fig.text(0.07, Y(y0 + 0.62), f"{r[a][cle]} %", fontproperties=C.POPB, fontsize=10 * k, color=cols[a])
        fig.text(0.93, Y(y0 + 0.62), f"{r[b][cle]} %", fontproperties=C.POPB, fontsize=10 * k, color=cols[b],
                 ha="right")
    fig.text(0.07, C.yb(0.85 if S else 0.8), f"Temps de jeu effectif : {res['effectif'] / 60:.0f} min. Le temps où "
             "le chrono est arrêté\n(ballon sorti) n'est pas compté.", fontproperties=C.POP, fontsize=7.5 * k,
             color=C.GRIS, linespacing=1.4)
    pdf.savefig(fig, facecolor=C.CREME)
    plt.close(fig)


def page_rendement(pdf, num, pc, equipes):
    """Ce que donne chaque possession (base commune avec le rapport club et la NC), charte des rapports Basic."""
    from pages_communes import HORS_POSS as PC_HORS, de_ as PC_de     # import ici : pages_communes importe ce module
    S = C.STORY
    k = 1.3 if S else (1.12 if C.POST else 1)
    H = C.haut_in()
    titre = 1.9 if S else 1.45
    f = (H - titre - 0.9) / (7.874 - 1.45 - 0.9)
    Y = lambda p: C.yt(titre + p * f)
    fig = _fig(num, "Possessions", "Ce que donne chaque possession")
    a, b = equipes
    cols = [C.COUL_EQ[0], C.COUL_EQ[1]]
    xs = [0.07, 0.50, 0.58, 0.66, 0.77, 0.85, 0.93]
    for e, x0, col in ((a, 0.50, cols[0]), (b, 0.77, cols[1])):
        fig.text(x0 + 0.08, Y(0.35), e, fontproperties=C.POPB, fontsize=9 * k, color=col, ha="center")
    for j, lab in enumerate(("", "Poss.", "Tirs", "Buts", "Poss.", "Tirs", "Buts")):
        fig.text(xs[j], Y(0.6), lab.upper(), fontproperties=C.POPB, fontsize=6.5 * k, color=C.GRIS,
                 ha="left" if j == 0 else "right")
    hors = lambda r, i: i == 0 and r["lib"] in PC_HORS      # penalty et jet franc : pas des possessions
    lignes = pc["rendement"] + [dict(lib="Total", a=[sum(r["a"][i] for r in pc["rendement"] if not hors(r, i)) for i in range(3)],
                                     b=[sum(r["b"][i] for r in pc["rendement"] if not hors(r, i)) for i in range(3)])]
    pas = min(0.30, 2.6 / max(len(lignes), 1))
    for i, r in enumerate(lignes):
        y = Y(0.95 + i * pas)
        fig.text(xs[0], y, r["lib"], fontproperties=C.POPB if r["lib"] == "Total" else C.POPS, fontsize=8.5 * k, color=C.ENCRE)
        for j, v in enumerate(list(r["a"]) + list(r["b"])):
            fig.text(xs[j + 1], y, str(v), fontproperties=C.POPB, fontsize=9 * k, color=cols[0] if j < 3 else cols[1], ha="right")
    yb = 0.95 + len(lignes) * pas + 0.35
    e_ = pc["ench"]
    for x0, val, lib, sous, col in ((0.07, e_["gain_tirs"], f"tirs {PC_de(a)} moins de 10 s\naprès un ballon gagné",
                                     f"sur {e_['gains']} récupérations et interceptions", cols[0]),
                                    (0.55, e_["perte_tirs"], f"tirs {PC_de(b)} moins de 10 s\naprès un ballon perdu par {a}",
                                     f"sur {e_['pertes']} pertes et passes loupées", cols[1])):
        fig.text(x0, Y(yb + 0.6), str(val), fontproperties=C.PLAY, fontsize=34 * k, color=col)
        fig.text(x0, Y(yb + 0.85), lib, fontproperties=C.POPB, fontsize=8.5 * k, color=C.ENCRE, va="top", linespacing=1.3)
        fig.text(x0, Y(yb + 1.3), sous, fontproperties=C.POP, fontsize=7.5 * k, color="#55534F", va="top")
    fig.text(0.07, C.yb(1.0 if S else 0.9), "Possession = une phase de jeu taguée. Tir compté dans la phase où il part.",
             fontproperties=C.POP, fontsize=7 * k, color=C.GRIS)
    pdf.savefig(fig, facecolor=C.CREME)
    plt.close(fig)


def page_tranches(pdf, num, pc, equipes):
    """Tirs, buts et pertes par tranche de 5 minutes (base commune), charte des rapports Basic."""
    S = C.STORY
    k = 1.3 if S else (1.12 if C.POST else 1)
    fig = _fig(num, "Le match", "Tranche par tranche")
    cols = [C.COUL_EQ[0], C.COUL_EQ[1]]
    H = C.haut_in()
    for j, (cle, lib) in enumerate((("tirs", "Tirs"), ("buts", "Buts"), ("pertes", "Pertes de balle"))):
        T = pc["tranches"][cle]
        haut = (C.yt(2.3 + j * 3.4) if S else 0.80 - j * 0.235)
        h = (2.2 / H) if S else 0.16
        fig.text(0.07, haut + 0.012, f"{lib.upper()} PAR TRANCHE DE 5 MINUTES", fontproperties=C.POPB, fontsize=8 * k, color=C.ENCRE)
        ax = fig.add_axes([0.07, haut - h, 0.86, h - 0.01])
        x = list(range(len(T)))
        m = max([c["a"] for c in T] + [c["b"] for c in T] + [1])
        ax.bar([i - 0.19 for i in x], [c["a"] for c in T], width=0.36, color=cols[0], zorder=3)
        ax.bar([i + 0.19 for i in x], [c["b"] for c in T], width=0.36, color=cols[1], zorder=3)
        for i, c in enumerate(T):
            ax.text(i - 0.19, c["a"] + m * 0.04, str(c["a"]), fontproperties=C.POPB, fontsize=7 * k, color=cols[0], ha="center")
            ax.text(i + 0.19, c["b"] + m * 0.04, str(c["b"]), fontproperties=C.POPB, fontsize=7 * k, color=cols[1], ha="center")
        ax.set_xticks(x)
        ax.set_xticklabels([c["lib"] for c in T], fontproperties=C.POP, fontsize=7 * k)
        ax.set_yticks([])
        ax.set_ylim(0, m * 1.3)
        for sp in ("top", "right", "left"):
            ax.spines[sp].set_visible(False)
        ax.patch.set_alpha(0)
    for e, x0, col in ((equipes[0], 0.07, cols[0]), (equipes[1], 0.40, cols[1])):
        yy = C.yb(1.0 if S else 0.9)
        fig.add_artist(matplotlib.patches.Rectangle((x0, yy), 0.012, 0.009, transform=fig.transFigure, fc=col, ec="none"))
        fig.text(x0 + 0.018, yy, e, fontproperties=C.POPB, fontsize=8 * k, color=col)
    fig.text(0.70, C.yb(1.0 if S else 0.9), "Minutes du chrono du match" if pc.get("chrono", True) else "Minutes de jeu effectif",
             fontproperties=C.POP, fontsize=7 * k, color=C.GRIS)
    pdf.savefig(fig, facecolor=C.CREME)
    plt.close(fig)


def generer(xml_path, equipes, pdf, num_depart, roster, minutes_base=None, buteurs_base=None, avec_possession=False):
    """Ajoute à `pdf` (PdfPages ouvert) les pages disponibles. Renvoie (nb pages, alertes, infos, plusminus, buts_chrono)."""
    equipes = sorted(equipes, key=lambda e: e.upper() != "FRANCE")
    _BASE.clear()
    _BASE.update(minutes_base or {})
    _PAIRES.clear()
    inst = _instances(xml_path)
    df = lire_xml(xml_path, equipes)
    reperes, infos = chrono(inst)
    alertes, n = [], 0
    terrain, al = sur_le_terrain(inst, equipes, roster, reperes, buteurs_base)
    alertes += al
    if terrain:
        page_terrain(pdf, num_depart + n, terrain, equipes)
        n += 1
    else:
        infos.append("Sur le terrain : aucun descripteur T_ coché sur les buts, page non ajoutée.")
    ent, al = entrees(inst, equipes, df)
    alertes += al
    if ent:
        page_entrees(pdf, num_depart + n, ent, equipes)
        n += 1
    else:
        infos.append("Entrées : aucun descripteur Entree_ / Sans_entree, page non ajoutée.")
    if reperes:
        val, buts = momentum(df, equipes, reperes, inst)
        # buts placés à la minute de la base buteurs (même minute qu'en couverture)
        def _mb(e, m):
            for mx, mb in _PAIRES.get(e, []):
                if m is not None and abs(mx - m) < 0.02:
                    return mb - 0.5
            return m
        buts = [(e, _mb(e, m)) for e, m in buts]
        page_momentum(pdf, num_depart + n, val, buts, equipes)
        n += 1
    # pages communes avec le rapport club et la NC : ce que donne chaque possession, tranches de 5 minutes
    try:
        import pages_communes as PC
        stats = lambda e: {}
        buts_pc = [dict(pour=e == equipes[0], minute=f"{m}'") for e, L in (minutes_base or {}).items() for m in L]
        mc = PC.minute_chrono(xml_path)
        pc = PC.contexte(xml_path, equipes[0], equipes[1], {}, {}, buts_pc, minute=mc)
        pc["chrono"] = mc is not None          # sans repère du chrono : minutes de jeu effectif
        alertes += PC.controler(dict(pc, A={k: pc["R"]["S"][equipes[0]][k] for k in ("tirs", "buts")} | {"possessions": pc["R"]["S"][equipes[0]]["poss"]},
                                     B={k: pc["R"]["S"][equipes[1]][k] for k in ("tirs", "buts")} | {"possessions": pc["R"]["S"][equipes[1]]["poss"]}))
        if pc["rendement"]:
            page_rendement(pdf, num_depart + n, pc, equipes)
            n += 1
        page_tranches(pdf, num_depart + n, pc, equipes)
        n += 1
    except Exception as e_:
        alertes.append(f"À corriger : pages communes non ajoutées ({type(e_).__name__} : {e_})")
    pos = possession.calculer(xml_path, equipes) if avec_possession else None
    if pos:
        page_possession(pdf, num_depart + n, pos, equipes)
        n += 1
        alertes += pos["alertes"]
    elif avec_possession:
        infos.append("Possession : pas de tags « Sortie de Jeu » ou de possession dans le XML, page non ajoutée.")
    # +/- par joueur, réutilisé par la page temps de jeu : {(équipe, NOM): (pour, contre, contre_connu)}
    plusminus = {(s["equipe"], s["nom"]): (s["pour"], s["contre"], s["contre_connu"])
                 for s in (terrain["stats"] if terrain else [])}
    buts_chrono = [(b["equipe"], b["minute"]) for b in (terrain["buts"] if terrain else []) if b["minute"] is not None]
    if not buts_chrono and reperes:
        buts_chrono = [(e, minute_jeu(t, reperes)) for e, t in zip(df[df.action == "But"].equipe, df[df.action == "But"].t)]
    return n, alertes, infos, plusminus, buts_chrono
