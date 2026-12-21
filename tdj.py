"""
Temps de jeu effectif (TDJ) par joueur, deux sources ramenées au même format.

SOURCE A « EDF » (précise) : export de l'appli temps de jeu, ou le même tableau rempli à la main
  (onglet « Temps de jeu » : Numéro, Nom, Gardien, Temps 1re MT, Temps 2e MT, Entrées). Pas de recalage.
SOURCE B « Nacsport » (estimée) : export XML Nacsport, boutons joueurs « 13. MARIE SAINTE ».
  Par mi-temps : temps de jeu brut = union des phases (ATT, Trans OFF, Touche, Coup Franc, Corner,
  Penalty, Jet Franc, les deux équipes) ; TDJ brut joueur = sa présence ∩ jeu brut ;
  recalage k = 1200 / jeu brut de la mi-temps. Gardien sans bouton : jeu brut moins le power play, × k.
  Power play = 5 joueurs de champ codés près d'un tag « Power Play » du club (le gardien est sorti) ;
  5 joueurs ailleurs = chevauchement de boutons, le sortant est retiré, le gardien garde 20:00. Gardien volant = le gardien monte et reste
  sur le terrain : rien n'est retiré au gardien. Un gardien par mi-temps : voir gardiens_detectes.
  Gardien = exactement 20:00 par MT (moins le power play) ; joueurs de champ affinés par k_champ pour que
  gardien + champ = 100:00 par MT (somme du match = 200:00).

Format commun (dict) :
  equipe, source ("EDF" / "Nacsport"), precision (texte du pied de tableau),
  joueurs = [dict(num, nom, gardien, mt1, mt2, total, entrees, es=[(minute entrée, minute sortie)] ou None)]
  alertes = [...], controles = dict(...) (source B seulement)
Temps en secondes. Les clés num/nom/gardien/mt1/mt2/total/entrees sont celles de temps_jeu.page.
"""
import re
import unicodedata
import xml.etree.ElementTree as ET

import temps_jeu

PRECISION = {"EDF": "temps réel, chrono officiel, à la seconde",
             "Nacsport": "temps effectif estimé, ±30 s"}
PHASES = ("att", "trans off", "touche", "coup franc", "corner", "penalty", "jet franc")
MT_SEC = 1200
TROU_MAX = 5          # s : trou sans phase ni Sortie de Jeu signalé au-delà
ECART_MIN = 1         # s : moments à ≠ 4 joueurs de champ plus courts ignorés (clics décalés)
CLIC_MIN = 10         # s : présence plus courte = clic parasite, pas une entrée
PP_MARGE = 60         # s : un moment à 5 joueurs à moins de 60 s d'un tag « Power Play » = power play
AUTO_MAX = 5          # s : écart de rotation plus court = départagé automatiquement, sans alerte
PP_MIN = 2            # s : 5 joueurs de champ moins longtemps = chevauchement de clics, pas un power play


class TdjError(Exception):
    """Source de temps de jeu inutilisable."""


def vid(t):
    """Temps vidéo comme la timeline Nacsport : 12:05, ou 1:17:17 au-delà d'une heure."""
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def mmss(s):
    """Format 00:00 (minutes et secondes sur 2 chiffres), secondes tronquées, jamais arrondies."""
    s = int(s)
    return f"{s // 60:02d}:{s % 60:02d}"


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip()


# ------------------------------------------------------------------ intervalles
def union(iv):
    out = []
    for a, b in sorted(iv):
        if b <= a:
            continue
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [tuple(x) for x in out]


def inter(A, B):
    """Intersection de deux listes d'intervalles déjà unies."""
    out, i, j = [], 0, 0
    while i < len(A) and j < len(B):
        a, b = max(A[i][0], B[j][0]), min(A[i][1], B[j][1])
        if a < b:
            out.append((a, b))
        if A[i][1] < B[j][1]:
            i += 1
        else:
            j += 1
    return out


def duree(iv):
    return sum(b - a for a, b in iv)


def borner(iv, a, b):
    return inter(union(iv), [(a, b)])


# ------------------------------------------------------------------ source A
def depuis_appli(path):
    tj = temps_jeu.lire(path)   # TempsJeuError si illisible
    for j in tj["joueurs"]:
        j["es"] = None
    return dict(equipe=tj["equipe"], source="EDF", precision=PRECISION["EDF"], joueurs=tj["joueurs"],
                alertes=tj["alertes"], controles=None)


# ------------------------------------------------------------------ source B
def boutons_du_club(pres, compo):
    """Garde les boutons « N. NOM » des joueurs du club, au nom de la compo. compo : [dict(nom, numero, alias)].
    Sans ce tri, le rapport d'un club affichait le temps de jeu de son adversaire quand lui seul a des boutons."""
    import difflib
    garde, intrus = {}, []
    for (num, nom), iv in pres.items():
        cand = [p for p in compo if any(_norm(x).upper() == nom for x in (p["nom"], p.get("alias")) if x)
                and str(p["numero"]) == num]
        cand = cand or [p for p in compo if str(p["numero"]) == num
                        and difflib.SequenceMatcher(None, _norm(p["nom"]).upper(), nom).ratio() >= 0.75]
        if cand:
            garde.setdefault((num, cand[0]["nom"]), []).extend(iv)
        else:
            intrus.append(f"{num}. {nom}")
    return garde, intrus


def _lire_instances(xml_path):
    try:
        root = ET.parse(xml_path).getroot()
    except ET.ParseError as e:
        raise TdjError(f"XML illisible : {e}")
    inst = root.find("ALL_INSTANCES")
    if inst is None:
        raise TdjError("ce n'est pas un export XML Nacsport (balise ALL_INSTANCES absente)")
    out = []
    for i in inst:
        out.append(dict(id=i.findtext("ID"), t=float(i.findtext("start") or 0), fin=float(i.findtext("end") or 0),
                        code=_norm(i.findtext("code")), labels=[_norm(l.findtext("text")).lower() for l in i.findall("label")]))
    return out


def depuis_nacsport(xml_path, equipe, gardiens_compo=None, gardien=None, compo=None):
    """equipe : nom du club tagué (affichage). gardiens_compo : {nom: numéro} des gardiens de la compo.
    gardien : gardien qui a joué s'il n'a pas de bouton (sinon le 1er gardien de la compo, avec alerte),
    ou liste [(nom, minute_debut, minute_fin)] en minutes de match (0-40) s'il y a eu changement de gardien."""
    inst = _lire_instances(xml_path)
    alertes = []
    d1 = next((i for i in inst if i["code"].lower().startswith("debut 1")), None)
    d2 = next((i for i in inst if i["code"].lower().startswith("debut 2")), None)
    if d2 is None:
        raise TdjError("catégorie « Debut 2eme MT » introuvable dans le XML")

    # joueurs : codes « N. NOM », doublons d'un même joueur fusionnés (même numéro + même nom)
    pres = {}
    for i in inst:
        m = re.fullmatch(r"(\d+)\s*\.\s*(.+)", i["code"])
        if m:
            cle = (m.group(1), m.group(2).upper())
            pres.setdefault(cle, []).append((i["t"], i["fin"]))
    if not pres:
        raise TdjError("aucun bouton joueur (« 13. NOM ») dans le XML : temps de jeu Nacsport impossible")
    if compo:
        pres, intrus = boutons_du_club(pres, compo)
        if len(pres) < 4:
            raise TdjError(f"les boutons joueurs du XML ne sont pas ceux de {equipe} ({', '.join(sorted(intrus)[:6])}...) : "
                           "pas de temps de jeu pour ce club")
        for x in sorted(intrus):
            alertes.append(f"Temps de jeu : bouton « {x} » ignoré, il n'est pas dans la compo {equipe} "
                           "(nom ou numéro à corriger s'il joue bien dans ce club)")
    gardiens_compo = {str(g).upper(): str(n) for g, n in (gardiens_compo or {}).items()}
    gk_set = set(gardiens_compo)
    est_gk = {k: k[1] in gk_set for k in pres}

    phases = [(i["t"], i["fin"]) for i in inst if i["code"].lower().startswith(PHASES)]
    arrets = [(i["t"], i["fin"]) for i in inst if i["code"].lower() == "sortie de jeu"]
    if not phases:
        raise TdjError("aucune phase de jeu (ATT, Trans OFF, Touche...) dans le XML")

    # bornes des mi-temps
    t1 = min((i["t"] for i in inst if i is not d1 and (d1 is None or i["t"] >= d1["t"])
              and not i["code"].lower().startswith("debut")), default=None)
    fin1 = max((b for iv in pres.values() for a, b in iv if a < d2["t"]), default=None)
    fin2 = max((b for iv in pres.values() for a, b in iv if a >= d2["t"]), default=None)
    if t1 is None or fin1 is None or fin2 is None:
        raise TdjError("bornes des mi-temps introuvables (boutons joueurs absents d'une mi-temps ?)")
    bornes = {1: (t1, min(fin1, d2["t"])), 2: (d2["t"], fin2)}

    res = {k: {} for k in pres}
    ctrl = dict(auto=[], k={}, k_champ={}, brut={}, power_play={}, pp_moments=[], changements=[], ecarts=[], trous=[], somme=0)
    gk_bouton = any(est_gk[k] for k in pres)
    gk_plages = []   # [(clé, minute début, minute fin)] quand le gardien n'a pas de bouton
    if not gk_bouton:
        if gardien is None:
            if not gardiens_compo:
                raise TdjError("pas de bouton gardien et aucun gardien dans la compo : choisis le gardien")
            gardien = list(gardiens_compo)[0]
            if len(gardiens_compo) > 1:
                alertes.append(f"Temps de jeu : pas de bouton gardien, {gardien} compté gardien tout le match (1er gardien de la compo), à changer si besoin")
        plages = [(gardien, 0, 40)] if isinstance(gardien, str) else list(gardien)
        for nom_g, m0, m1 in plages:
            cle = (gardiens_compo.get(str(nom_g).upper(), ""), str(nom_g).upper())
            res.setdefault(cle, {})
            est_gk[cle] = True
            gk_plages.append((cle, float(m0), float(m1)))
    champ = [k for k in pres if not est_gk[k]]

    # power play du club tagué : ses tags portant le descripteur « Power Play ». S'il y en a, un moment à
    # 5 joueurs de champ hors de ces tags est un chevauchement au changement (bouton fermé en retard) :
    # le joueur qui sort (celui dont la présence s'arrête le plus tôt) perd ce temps.
    suffixe = " " + _norm(equipe).upper()
    pp_tags = union([(i["t"], i["fin"]) for i in inst if i["code"].upper().endswith(suffixe) and "power play" in i["labels"]])
    pp_etiquete = any("power play" in i["labels"] for i in inst)
    # zone de power play : tags « Power Play » du club élargis de PP_MARGE s (les phases adverses ne portent pas
    # le descripteur). Sans descripteur Power Play : aucun power play, le gardien garde 20:00 par mi-temps.
    pp_zone = union([(a_ - PP_MARGE, b_ + PP_MARGE) for a_, b_ in pp_tags])

    def est_pp(p, q):
        return bool(inter([(p, q)], pp_zone))
    # gardien volant ≠ power play : le gardien monte mais reste sur le terrain, rien n'est retiré à son temps.
    # 5 joueurs de champ codés pendant une phase « Gardien Volant » (sans « Power Play ») = erreur de bouton.
    gv_tags = union([(i["t"], i["fin"]) for i in inst if i["code"].upper().endswith(suffixe)
                     and "gardien volant" in i["labels"] and "power play" not in i["labels"]])

    def segments(p_mt, a, b):
        pts = sorted({a, b} | {x for c in pres for iv in p_mt[c] for x in iv if a <= x <= b})
        out = []
        for x, y in zip(pts, pts[1:]):
            m_ = (x + y) / 2
            n = [c for c in champ if any(p <= m_ < q for p, q in p_mt[c])]
            g = sum(1 for c in pres if est_gk[c] and any(p <= m_ < q for p, q in p_mt[c]))
            out.append((x, y, n, g))
        return out

    def t_video(m, mt, jeu, k):
        """Temps vidéo où l'horloge de match atteint la minute m (dans la mi-temps mt)."""
        a, b = bornes[mt]
        reste = (m - (0 if mt == 1 else 20)) * 60 / k
        if reste <= 0:
            return a
        for p, q in jeu:
            if q - p >= reste:
                return p + reste
            reste -= q - p
        return b

    for mt, (a, b) in bornes.items():
        jeu = borner(phases, a, b)
        brut = duree(jeu)
        if brut <= 0:
            raise TdjError(f"aucun temps de jeu en {mt}{'re' if mt == 1 else 'e'} MT")
        k = MT_SEC / brut
        ctrl["k"][mt], ctrl["brut"][mt] = k, brut
        p_mt = {c: borner(pres[c], a, b) for c in pres}

        # trous de rotation de quelques secondes (< 4 joueurs de champ, ≤ AUTO_MAX s) : départagés tout seuls.
        # L'entrant qui arrive juste après est avancé, sinon le sortant qui vient de partir est prolongé.
        if not gk_bouton:
            for x, y, n, g in segments(p_mt, a, b):
                if len(n) >= 4 or y - x > AUTO_MAX or not inter([(x, y)], jeu):
                    continue
                manque = 4 - len(n)
                entrants = sorted((s_, c) for c in champ if c not in n for s_, e in p_mt[c] if y - 0.01 <= s_ <= y + AUTO_MAX)
                sortants = sorted(((x - e, c) for c in champ if c not in n for s_, e in p_mt[c] if x - AUTO_MAX <= e <= x + 0.01))
                choix = [c for _, c in entrants][:manque]
                choix += [c for _, c in sortants if c not in choix][:manque - len(choix)]
                for c in choix:
                    p_mt[c] = union(p_mt[c] + [(x, y)])
                if choix:
                    ctrl["auto"].append(dict(mt=mt, debut=x, fin=y, video=f"{mmss(x)} → {mmss(y)}", duree=round(y - x, 1),
                                             detail=f"{len(n)} joueurs de champ : temps donné à {', '.join(c[1] for c in choix)}"))

        # chevauchements aux changements (5 joueurs de champ hors power play étiqueté) : corrigés
        if not gk_bouton:   # power play uniquement sur les tags « Power Play » du club : sinon chevauchement
            cinq = union([(x, y) for x, y, n, g in segments(p_mt, a, b) if len(n) == 5])
            for p, q in cinq:
                if est_pp(p, q):
                    continue
                m_ = (p + q) / 2
                fin_iv = {c: next(e for s_, e in p_mt[c] if s_ <= m_ < e) for c in champ
                          if any(s_ <= m_ < e for s_, e in p_mt[c])}
                sortant = min(fin_iv, key=fin_iv.get)
                p_mt[sortant] = [(s_, e) for x, y in p_mt[sortant] for s_, e in
                                 ([(x, min(y, p)), (max(x, q), y)]) if e > s_]
                if duree(inter([(p, q)], jeu)) > 0 and q - p >= ECART_MIN:
                    ctrl["changements" if q - p > AUTO_MAX else "auto"].append(dict(mt=mt, debut=p, fin=q, video=f"{vid(p)} → {vid(q)}",
                                                    duree=round(q - p),
                                                    detail=f"5 joueurs de champ hors power play ({', '.join(c_[1] for c_ in fin_iv)}) : "
                                                           f"un bouton de trop, {sortant[1]} compté sorti à {vid(p)}"))
        cinq_pp = [(p, q) for p, q in union([(x, y) for x, y, n, g in segments(p_mt, a, b) if len(n) == 5])
                   if est_pp(p, q)] if not gk_bouton else []
        for c in pres:
            res[c][mt] = duree(inter(p_mt[c], jeu)) * k
            res[c][f"iv{mt}"] = p_mt[c]

        # nombre de joueurs de champ (et gardien s'il a un bouton) sur le terrain, segment par segment
        pp, ecarts = [], []
        for x, y, n, g in segments(p_mt, a, b):
            noms_ = tuple(f"{c_[0]}. {c_[1]}" for c_ in n)
            n = len(n)
            if (n == 5 and (not gk_bouton or g == 0) and not any(p <= (x + y) / 2 < q for p, q in gv_tags)
                    and (gk_bouton or any(p <= (x + y) / 2 < q for p, q in cinq_pp))):
                pp.append((x, y))
            elif n != 4 or (gk_bouton and g != 1):
                ecarts.append((x, y, n, g, noms_))
        pp_jeu = inter([(p, q) for p, q in union(pp) if q - p >= PP_MIN], jeu)
        ctrl["power_play"][mt] = duree(pp_jeu) * k
        # 5 joueurs de champ = power play ou bouton oublié ouvert : listés pour vérification
        for p, q in union(pp):
            if q - p >= ECART_MIN and duree(inter([(p, q)], jeu)) > 0:
                ctrl["pp_moments"].append(dict(mt=mt, debut=p, fin=q, video=f"{vid(p)} → {vid(q)}",
                                               duree=round(q - p), detail="5 joueurs de champ, power play" +
                                               ("" if pp_etiquete else " ?")))
        if not gk_bouton:
            for cle, m0, m1 in gk_plages:
                lo, hi = max(m0, 0 if mt == 1 else 20), min(m1, 20 if mt == 1 else 40)
                if hi <= lo:
                    res[cle][mt], res[cle][f"iv{mt}"] = 0, []
                    continue
                iv = [(t_video(lo, mt, jeu, k), t_video(hi, mt, jeu, k) if hi < (20 if mt == 1 else 40) else b)]
                res[cle][mt] = round((duree(inter(jeu, iv)) - duree(inter(pp_jeu, iv))) * k, 6)
                res[cle][f"iv{mt}"] = iv if len(gk_plages) > 1 else []
        # gardien(s) fixés (20:00 moins le power play) ; joueurs de champ affinés par un 2e coefficient pour que
        # gardien + champ = 5 × 20:00 : les trous de rotation (3 joueurs codés) sont répartis au prorata
        gk_mt = sum(res[c].get(mt, 0) for c in res if est_gk[c])
        champ_mt = sum(res[c].get(mt, 0) for c in champ)
        kc = (5 * MT_SEC - gk_mt) / champ_mt if champ_mt > 0 else 1
        ctrl["k_champ"][mt] = kc
        for c in champ:
            res[c][mt] = res[c].get(mt, 0) * kc
        # écarts regroupés, seulement pendant le jeu
        fus = []
        for x, y, n, g, noms_ in ecarts:
            for p, q in inter([(x, y)], jeu):
                if fus and abs(fus[-1][1] - p) < 0.01 and tuple(fus[-1][2:]) == (n, g, noms_):
                    fus[-1][1] = q
                else:
                    fus.append([p, q, n, g, noms_])
        for p, q, n, g, noms_ in fus:
            if q - p >= ECART_MIN:
                txt = f"{n} joueurs de champ" + (f", {g} gardien" if gk_bouton and g != 1 else "")
                txt += f" ({', '.join(noms_) or 'aucun'})"
                if n < 4:
                    txt += " : il manque un bouton joueur (bouton fermé trop tôt ou ouvert trop tard)"
                elif n > 4:
                    txt += " : un bouton de trop (bouton resté ouvert après la sortie)"
                if n == 5 and inter([(p, q)], gv_tags):
                    txt += " pendant un gardien volant (le gardien reste sur le terrain : bouton à vérifier)"
                if q - p <= AUTO_MAX:   # quelques secondes : réparti par le coefficient, pas d'alerte
                    ctrl["auto"].append(dict(mt=mt, debut=p, fin=q, video=f"{vid(p)} → {vid(q)}", duree=round(q - p, 1),
                                             detail=txt + " : réparti entre les joueurs par le coefficient"))
                else:
                    ctrl["ecarts"].append(dict(mt=mt, debut=p, fin=q, video=f"{vid(p)} → {vid(q)}",
                                               duree=round(q - p), detail=txt))
        # trous sans phase ni Sortie de Jeu
        couvert = borner(phases + arrets, a, b)
        prec = a
        for p, q in couvert + [(b, b)]:
            if p - prec > TROU_MAX:
                ctrl["trous"].append(dict(mt=mt, debut=prec, fin=p, video=f"{vid(prec)} → {vid(p)}",
                                          duree=round(p - prec)))
            prec = max(prec, q)

    # minutes de jeu des entrées / sorties : temps de jeu écoulé depuis le début de la mi-temps, recalé
    def minute(t, mt):
        a, _ = bornes[mt]
        jeu_av = duree(borner(phases, a, t)) if t > a else 0
        return (0 if mt == 1 else 20) + min(20, jeu_av * ctrl["k"][mt] / 60)

    joueurs = []
    for c, r in res.items():
        mt1, mt2 = r.get(1, 0), r.get(2, 0)   # secondes exactes, sans arrondi
        tot = mt1 + mt2
        # entrées : clics de moins de CLIC_MIN s (vidéo) ignorés ; deux passages sans temps de jeu entre eux
        # (sortie et retour pendant le même arrêt, ou reprise de la 2e MT) = une seule entrée
        es = []
        for mt in (1, 2):
            for p, q in r.get(f"iv{mt}", []):
                if q - p < CLIC_MIN and not est_gk[c]:
                    continue
                es.append((minute(p, mt), minute(q, mt)))
        if es:
            fus_ = [list(es[0])]
            for e0, e1 in es[1:]:
                mi_temps = fus_[-1][1] >= 19.5 and 20 <= e0 <= 20.5   # sur le terrain à la fin de MT1 et à la reprise
                if e0 - fus_[-1][1] < 1 / 60 or mi_temps:
                    fus_[-1][1] = max(fus_[-1][1], e1)
                else:
                    fus_.append([e0, e1])
            es = [tuple(x) for x in fus_]
        joueurs.append(dict(num=c[0], nom=c[1], gardien=est_gk[c], mt1=mt1, mt2=mt2, total=tot,
                            entrees=len(es) if es else (1 if est_gk[c] else 0), es=es or None))
    joueurs.sort(key=lambda j: -j["total"])
    ctrl["somme"] = sum(j["mt1"] + j["mt2"] for j in joueurs)

    if abs(ctrl["somme"] - 12000) > 60:
        alertes.append(f"Temps de jeu : somme des joueurs = {mmss(ctrl['somme'])} (200:00 attendu)")
    if ctrl["ecarts"]:
        for e in ctrl["ecarts"]:
            alertes.append(f"Temps de jeu, {e['video']} (vidéo, {e['duree']} s) : {e['detail']}")
    if ctrl["changements"]:
        for e in ctrl["changements"]:
            alertes.append(f"Temps de jeu, {e['video']} (vidéo, {e['duree']} s) : {e['detail']} "
                           "(corrigé automatiquement, à fermer dans Nacsport si c'est faux)")
    if ctrl["pp_moments"] and not pp_etiquete:
        for e in ctrl["pp_moments"]:
            alertes.append(f"Temps de jeu, {e['video']} (vidéo, {e['duree']} s) : 5 joueurs de champ comptés en power play "
                           "(si ce n'est pas un power play, un bouton est resté ouvert)")
    # trous sans phase ni Sortie de Jeu : rien ne se passe = arrêt de jeu, aucune alerte (gardés dans ctrl["trous"])
    # présences en temps vidéo (qui est sur le terrain à un instant donné, ex. au moment d'un but)
    presences = {c[1]: dict(gardien=est_gk[c], iv=list(r.get("iv1", [])) + list(r.get("iv2", []))) for c, r in res.items()}
    return dict(equipe=equipe, source="Nacsport", precision=PRECISION["Nacsport"], joueurs=joueurs,
                alertes=alertes, controles=ctrl, presences=presences)


def gardiens_detectes(xml_path, gardiens_compo):
    """Gardien de chaque mi-temps d'après les descripteurs du XML (relances, arrêts...) : {1: nom, 2: nom}.
    Seuls les gardiens de la compo sont cherchés ; mi-temps sans gardien reconnu = absente du dict."""
    try:
        inst = _lire_instances(xml_path)
    except TdjError:
        return {}
    d2 = next((i for i in inst if i["code"].lower().startswith("debut 2")), None)
    noms = {str(g).upper() for g in (gardiens_compo or {})}
    if d2 is None or not noms:
        return {}
    compte = {1: {}, 2: {}}
    for i in inst:
        mt = 1 if i["t"] < d2["t"] else 2
        for lab in i["labels"]:
            m = re.fullmatch(r"(?:t_)?\d+\s*\.\s*(.+)", lab)
            if m and m.group(1).upper() in noms:
                compte[mt][m.group(1).upper()] = compte[mt].get(m.group(1).upper(), 0) + 1
    return {mt: max(c, key=c.get) for mt, c in compte.items() if c}


# ------------------------------------------------------------------ sortie commune
def tableau(tdj):
    """Lignes du format commun : joueur | numéro | TDJ MT1 | TDJ MT2 | TDJ total | source | précision."""
    return [dict(joueur=j["nom"], numero=j["num"], mt1=mmss(j["mt1"]), mt2=mmss(j["mt2"]), total=mmss(j["total"]),
                 source=tdj["source"], precision=tdj["precision"],
                 entrees_sorties=" ; ".join(f"{mmss(a * 60)}-{mmss(b * 60)}" for a, b in j["es"]) if j.get("es") else "")
            for j in sorted(tdj["joueurs"], key=lambda j: -j["total"]) if j["total"] > 0]


def csv(tdj):
    tete = ["Joueur", "Numéro", "TDJ MT1", "TDJ MT2", "TDJ total", "MT1 (s)", "MT2 (s)", "Total (s)", "Source",
            "Précision", "Entrées-sorties (min)"]
    lignes = [";".join(tete)]
    exact = {j["nom"]: j for j in tdj["joueurs"]}
    for r in tableau(tdj):
        j = exact[r["joueur"]]
        sec = [f"{j[k]:.2f}".replace(".", ",") for k in ("mt1", "mt2", "total")]   # virgule : LibreOffice FR
        lignes.append(";".join([str(r[k]) for k in ("joueur", "numero", "mt1", "mt2", "total")] + sec +
                               [str(r[k]) for k in ("source", "precision", "entrees_sorties")]))
    return "﻿" + "\n".join(lignes)   # BOM : accents lisibles dans LibreOffice / Excel
