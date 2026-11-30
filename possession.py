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
            alertes.append(f"Possession : tag ID {i['id']} « {c} » de {(i['fin'] - i['t']) / 60:.0f} min écarté "
                           "(tag resté ouvert ?)")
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
    sec = {}
    for e in equipes:
        for mt in (1, 2):
            iv = _union([(a, b) for x, a, b in poss if x == e and (t2 is None or (a < t2) == (mt == 1))])
            sec[(e, mt)] = sum(_hors(a, b, arrets) for a, b in iv)
    tot = {e: sec[(e, 1)] + sec[(e, 2)] for e in equipes}
    eff = sum(tot.values())
    res = {}
    for e in equipes:
        n = sum(1 for x, _, _ in poss if x == e)
        m = {mt: sec[(e, mt)] / max(1, sum(sec[(x, mt)] for x in equipes)) * 100 for mt in (1, 2)}
        res[e] = dict(sec=tot[e], pct=round(tot[e] / eff * 100) if eff else 0, n=n,
                      moy=round(tot[e] / n) if n else 0, pct_mt1=round(m[1]), pct_mt2=round(m[2]),
                      mmss=f"{int(tot[e] // 60)} min {int(tot[e] % 60):02d}")
    if abs(eff / 60 - 40) > 4:
        alertes.append(f"Possession : {eff / 60:.1f} min de jeu effectif mesurées (40 attendues) : "
                       "vérifier les tags de possession et « Sortie de Jeu »")
    return dict(equipes=res, effectif=eff, alertes=alertes)
