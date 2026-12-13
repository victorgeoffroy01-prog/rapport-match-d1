"""
Temps passé avec le ballon, à partir du XML Nacsport.

Une possession = un tag ATT (1-2-1, 4-0...), Trans OFF, Touche OFF/DEF, Corner ou Coup Franc d'une équipe,
de son début à sa fin. Le temps où le chrono est arrêté (tags « Sortie de Jeu ») est retiré : on mesure
du temps de jeu effectif, comme le chrono du futsal. Un tag de plus de 2 minutes est écarté (tag resté ouvert).
"""
import pages_match as P

TYPES = [("ATT 1-2-1", "Attaque 1-2-1"), ("ATT 4-0", "Attaque 4-0"), ("ATT", "Attaque"), ("Trans OFF", "Transition"),
         ("Corner", "Corner"), ("Coup Franc", "Coup franc"), ("Touche OFF", "Touche off."), ("Touche DEF", "Touche déf.")]
MAX_TAG = 120
TROU = 90   # s sans aucun tag : le jeu est arrêté (mi-temps, coupure)


def _vid(t):
    """Temps vidéo comme la timeline Nacsport (1:17:17 au-delà d'une heure)."""
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def _union(iv):
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def _hors(a, b, arrets):
    segs = [(a, b)]
    for x, y in arrets:
        n = []
        for p, q in segs:
            if y <= p or x >= q:
                n.append((p, q))
            else:
                if x > p:
                    n.append((p, x))
                if y < q:
                    n.append((y, q))
        segs = n
    return sum(q - p for p, q in segs)


def calculer(xml_path, equipes):
    """None si le XML n'a ni tags de possession ni « Sortie de Jeu ». Sinon dict :
    {equipe: dict(sec, pct, n, moy, pct_mt1, pct_mt2)}, effectif (s), alertes."""
    inst = P._instances(xml_path)
    t2 = next((i["t"] for i in inst if i["code"].lower().startswith("debut 2")), None)
    poss, alertes = [], []
    for i in inst:
        c = " ".join(i["code"].split())
        e = next((x for x in equipes if c.upper().endswith(" " + x.upper())), None)
        if not e:
            continue
        base = c[: -len(e)].strip()
        if not any(base == pre for pre, _ in TYPES):
            continue
        if i["fin"] - i["t"] > MAX_TAG:
            alertes.append(f"Possession : tag ID {i['id']} « {c} » à {_vid(i['t'])} (vidéo) dure "
                           f"{(i['fin'] - i['t']) / 60:.0f} min, écarté : ferme-le à la fin de l'action dans Nacsport")
            continue
        poss.append((e, i["t"], i["fin"]))
    arrets = sorted((i["t"], i["fin"]) for i in inst if " ".join(i["code"].split()).lower() == "sortie de jeu")
    if not poss or not arrets:
        return None
    # deux possessions qui se chevauchent : le ballon a changé de camp, la plus ancienne s'arrête
    # au début de celle de l'adversaire (sinon le même temps compterait pour les deux équipes)
    poss.sort(key=lambda x: x[1])
    coupees = []
    for k, (e, a, b) in enumerate(poss):
        suiv = next((a2 for e2, a2, _ in poss[k + 1:] if e2 != e and a2 < b), None)
        coupees.append((e, a, min(b, suiv) if suiv is not None else b))
    poss = coupees
    # temps de jeu effectif = tout le temps hors « Sortie de Jeu », dans chaque mi-temps.
    # Ballon en jeu = forcément à une équipe : chaque instant va à l'équipe dont la dernière possession
    # a commencé avant lui (dans la même séquence de jeu) ; avant le 1er tag de la séquence, à l'équipe
    # de ce 1er tag (c'est elle qui remet le ballon en jeu). Le total fait donc le temps de jeu effectif.
    t1 = next((i["t"] for i in inst if i["code"].lower().startswith("debut 1")), None)
    debut = t1 if t1 is not None else min(a for _, a, _ in poss)
    fin = max(i["fin"] for i in inst if not i["code"].lower().startswith("debut"))
    bornes = [(1, debut, t2 if t2 is not None else fin)] + ([(2, t2, fin)] if t2 is not None else [])
    sec = {(e, mt): 0.0 for e in equipes for mt in (1, 2)}
    sans_tag = 0.0
    trous = [0.0]
    liste_trous = []
    for mt, a0, b0 in bornes:
        sorties = [(p, q) for p, q in arrets if a0 <= p < b0]
        segs, cur = [], a0
        for p, q in sorties:
            if p > cur:
                segs.append((cur, p))
            cur = max(cur, q)
        dern = max((y for _, x_, y in poss if a0 <= x_ < b0), default=cur)
        if dern > cur:
            segs.append((cur, min(dern, b0)))
        # trou de plus de 90 s sans aucun tag (mi-temps sans « Debut 2eme MT », coupure vidéo) : hors jeu
        pts = sorted({v for i in inst if i["fin"] - i["t"] <= MAX_TAG for v in (i["t"], i["fin"])})
        segs2 = []
        for sa, sb in segs:
            p_ = [sa] + [v for v in pts if sa < v < sb] + [sb]
            debut_s = sa
            for u, v in zip(p_, p_[1:]):
                if v - u > TROU:
                    liste_trous.append((u, v))
                    if u > debut_s:
                        segs2.append((debut_s, u))
                    trous[0] += v - u
                    debut_s = v
            if sb > debut_s:
                segs2.append((debut_s, sb))
        segs = segs2
        for sa, sb in segs:
            dans = sorted((x_, e) for e, x_, _ in poss if sa - 2 <= x_ < sb)
            if not dans:
                sans_tag += sb - sa
                continue
            for k, (x_, e) in enumerate(dans):
                deb = sa if k == 0 else max(sa, x_)
                fn = dans[k + 1][0] if k + 1 < len(dans) else sb
                sec[(e, mt)] += max(0.0, min(fn, sb) - deb)
    if trous[0] > 60:
        alertes.append(f"Possession : {trous[0] / 60:.1f} min sans aucun tag écartées ("
                       + ", ".join(f"{_vid(u)} → {_vid(v)}" for u, v in liste_trous) +
                       " vidéo) : normal si c'est la mi-temps ou une coupure, sinon tague les actions manquantes")
    if sans_tag > 30:
        alertes.append(f"Possession : {sans_tag / 60:.1f} min de jeu sans aucun tag de possession (non attribuées)")
    tot = {e: sec[(e, 1)] + sec[(e, 2)] for e in equipes}
    mesure = sum(tot.values())
    # un match = 40 min de jeu effectif : le temps mesuré (souvent un peu moins, tags manquants ou vidéo
    # incomplète) est ramené à 40 min en gardant la part de chaque équipe
    if mesure:
        k = 2400 / mesure
        tot = {e: v * k for e, v in tot.items()}
    # secondes entières qui font exactement 40:00 au total (sinon 15:48 + 24:11 = 39:59)
    if mesure and len(equipes) == 2:
        a = round(tot[equipes[0]])
        tot = {equipes[0]: a, equipes[1]: 2400 - a}
    eff = sum(tot.values())
    res = {}
    for e in equipes:
        n = sum(1 for x, _, _ in poss if x == e)
        m = {mt: sec[(e, mt)] / max(1, sum(sec[(x, mt)] for x in equipes)) * 100 for mt in (1, 2)}
        res[e] = dict(sec=tot[e], pct=round(tot[e] / eff * 100) if eff else 0, n=n,
                      moy=round(tot[e] / n) if n else 0, pct_mt1=round(m[1]), pct_mt2=round(m[2]),
                      mmss=f"{int(tot[e] // 60)} min {int(tot[e] % 60):02d}")
    if abs(mesure / 60 - 40) > 4:
        alertes.append(f"Possession : {mesure / 60:.1f} min de jeu mesurées, ramenées à 40 min (parts gardées) : "
                       "vérifier les tags de possession et « Sortie de Jeu »")
    return dict(equipes=res, effectif=eff, mesure=mesure, alertes=alertes, mt=t2 is not None)
