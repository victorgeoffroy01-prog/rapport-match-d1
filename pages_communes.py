"""
Pages communes à tous les rapports d'équipe en charte club Premium (rapport club D1, NC, rapport d'équipe) :
ce que donne chaque possession, enchaînements, tranches de 5 minutes, temps forts, gardiens (collectif), zones.

Un seul calcul ici, une seule mise en page (nc_v2/N04 à N08). Chaque onglet appelle contexte() avec ses propres
stats d'équipe (A, B), sa liste de buts (minute affichée) et sa règle des minutes (repères du chrono si le XML en a,
sinon temps de jeu effectif recalé sur 20 minutes par mi-temps).
"""
from collections import Counter

import equipe_xml as EX

LIB = {'ATT 1-2-1': 'Attaque placée 1-2-1', 'ATT 4-0': 'Attaque placée 4-0', 'ATT': 'Attaque placée (autre)',
       'Trans OFF': 'Transition offensive', 'Touche OFF': 'Touche offensive', 'Touche DEF': 'Touche défensive',
       'Corner': 'Corner', 'Coup Franc': 'Coup franc', 'Penalty': 'Penalty (hors possessions)', 'Jet Franc': 'Jet franc (hors possessions)'}
HORS_POSS = ('Penalty (hors possessions)', 'Jet franc (hors possessions)')

# Temps forts, VERSION TEST : poids du momentum des rapports Basic, sans ce qui demande une position sur le terrain.
POIDS = [("Tir cadré (but compris)", ('Tir Cadre', 'But'), 3), ("Tir hors cadre, poteau ou contré", ('Tir HC', 'Poteau', 'Tir Contre'), 1.5),
         ("Corner", ('Corner',), 1), ("Coup franc", ('Coup Franc',), 1), ("Touche offensive", ('Touche OFF',), 0.5),
         ("Transition offensive", ('Trans OFF',), 0.5), ("Récupération ou interception", ('Recuperation', 'Interception'), 0.5),
         ("Duel offensif gagné", ('Duel Gagne OFF',), 0.25), ("Faute subie", ('Faute Subie',), 0.25)]
PHASES_MOM = ('Corner', 'Coup Franc', 'Touche OFF', 'Trans OFF')


def de_(n):
    """Élision devant une voyelle : d'ATJD, d'U23, d'Artistes Futsal ; de NOUVELLE-CALÉDONIE."""
    return f"d'{n}" if n[:1].upper() in "AEIOUYÉÈÊ" else f"de {n}"


def minute_chrono(xml):
    """Minute d'après les repères du chrono tagués (02, 04...), comme les pages Basic ; None sans repères."""
    import pages_match as PM
    reperes, _ = PM.chrono(PM._instances(xml))
    if not reperes:
        return None
    return lambda t: max(1, min(40, int(PM.minute_jeu(t, reperes)) + 1))


def _int_min(m):
    return int(str(m).strip().rstrip("'").split('+')[0])


def tranches(I, eq, adv, minute, seule, buts):
    JJ = range(8) if not seule else (range(0, 4) if seule == 1 else range(4, 8))
    tr = {t: {k: [0] * 8 for k in ('tirs', 'buts', 'pertes')} for t in (eq, adv)}
    for i in I:
        w = i['c'].split(); t = w[-1] if w else None
        if t not in (eq, adv):
            continue
        a = adv if t == eq else eq
        k = min(7, (minute(i['s'] + 5) - 1) // 5)
        if w[0] in ('Tir', 'Poteau', 'But'):
            tr[t]['tirs'][k] += 1
        if i['c'].startswith(('Perte de balle', 'Ballon Rendu')):
            tr[t]['pertes'][k] += 1
        if i['c'].startswith('Recuperation'):
            tr[a]['pertes'][k] += 1
    for b in buts:                       # buts à la minute affichée sur la couverture et la page des buts
        tr[eq if b['pour'] else adv]['buts'][min(7, (_int_min(b['minute']) - 1) // 5)] += 1
    out = {}
    for cle in ('tirs', 'buts', 'pertes'):
        va, vb = tr[eq][cle], tr[adv][cle]
        m = max([va[j] for j in JJ] + [vb[j] for j in JJ] + [1])
        out[cle] = [dict(a=va[j], b=vb[j], ha=round(va[j] / m * 150), hb=round(vb[j] / m * 150),
                         lib=f"{j * 5 + 1}-{j * 5 + 5}") for j in JJ]
    return out


def avec_positions(xml, eq, adv):
    """Temps forts du rapport Basic (pages_match.momentum, positions sur le terrain) quand le XML a les positions
    et les repères du chrono : (val {équipe: 40 minutes}, détail {équipe: Counter}, poids). Sinon None."""
    try:
        import pages_match as PM
        from nacsport_xml import lire_xml
        inst = PM._instances(xml)
        reperes, _ = PM.chrono(inst)
        if not reperes:
            return None
        df = lire_xml(xml, [eq, adv])
        if not df.Y.notna().any():
            return None
        v, _ = PM.momentum(df, [eq, adv], reperes, inst)
    except Exception:
        return None
    d = df[df.equipe.isin([eq, adv])]
    haut = d.Y >= 20
    cad = d.action.isin(["Tir cadré", "But"])
    regles = [("Tir cadré (but compris)", cad), ("Tir cadré dans les 10 m (bonus)", cad & (d.Y >= 30)),
              ("Tir non cadré ou contré", d.action.isin(["Tir contré", "Tir hors cadre", "Poteau"])),
              ("Ballon gagné dans le camp adverse", d.action.isin(["Récupération", "Interception"]) & haut),
              ("Duel offensif gagné dans le camp adverse", (d.action == "Duel gagné") & haut),
              ("Faute subie dans le camp adverse", (d.action == "Faute subie") & haut)]
    detail = {e: Counter() for e in (eq, adv)}
    for lib, masque in regles:
        for e in (eq, adv):
            detail[e][lib] = int((masque & (d.equipe == e)).sum())
    phases = {"Corner": "corner", "Coup franc": "coup franc", "Touche offensive": "touche off", "Transition offensive": "trans off"}
    for i in inst:
        e = PM._equipe(i["code"], [eq, adv])
        if e:
            b = PM._base(i["code"], e)
            for lib, k in phases.items():
                if b == k:
                    detail[e][lib] += 1
    return {eq: list(v[0]), adv: list(v[1])}, detail, PM.POIDS


def momentum(I, eq, adv, minute, seule, buts, pos=None):
    """Pression offensive par tranche de 2 minutes : barre nette (équipe moins adversaire).
    pos = avec_positions(...) : même calcul que les pages Basic ; sinon version test sans positions."""
    val = {eq: [0.0] * 40, adv: [0.0] * 40}
    detail = {eq: Counter(), adv: Counter()}
    for i in I if not pos else []:
        w = i['c'].split()
        if len(w) < 2 or w[-1] not in val:
            continue
        t, base = w[-1], ' '.join(w[:-1])
        for lib, codes, p in POIDS:
            if base in codes:
                tv = i['s'] if base in PHASES_MOM else i['s'] + 5      # phase : début ; action : moment du clic
                val[t][minute(tv) - 1] += p
                detail[t][lib] += 1
    poids = [(l, p) for l, _, p in POIDS]
    if pos:
        val, detail, poids = pos
    D0 = 0 if not seule else (0 if seule == 1 else 20)
    nt = 20 if not seule else 10
    tr = []
    for k in range(nt):
        a = sum(val[eq][D0 + 2 * k:D0 + 2 * k + 2]); b = sum(val[adv][D0 + 2 * k:D0 + 2 * k + 2])
        tr.append(dict(a=round(a, 2), b=round(b, 2), net=round(a - b, 2), lib=f"{D0 + 2 * k}-{D0 + 2 * k + 2}'"))
    mx = max([abs(t['net']) for t in tr] + [1])
    larg = 680 / nt
    for k, t in enumerate(tr):
        t['h'] = round(abs(t['net']) / mx * 120)
        t['x'] = round(k * larg + larg * 0.12)
        t['w'] = round(larg * 0.76)
    bb = []
    for b in buts:
        k = min(nt - 1, max(0, (_int_min(b['minute']) - 1 - D0) // 2))
        bb.append(dict(pour=b['pour'], minute=b['minute'], k=k))
    pile = Counter()
    for b in bb:
        b['etage'] = pile[(b['k'], b['pour'])]
        pile[(b['k'], b['pour'])] += 1
        b['x'] = round(b['k'] * larg + larg / 2 - 13)
        t = tr[b['k']]
        haut = t['h'] if (t['net'] >= 0) == b['pour'] else 0
        b['y'] = (170 - haut - 28 - b['etage'] * 22) if b['pour'] else (172 + haut + 4 + b['etage'] * 22)
    return dict(tr=tr, buts=bb, nt=nt, larg=round(larg, 2), mi=not seule,
                dom_a=sum(1 for t in tr if t['net'] > 0), dom_b=sum(1 for t in tr if t['net'] < 0),
                egal=sum(1 for t in tr if t['net'] == 0), tot_a=round(sum(val[eq]), 2), tot_b=round(sum(val[adv]), 2),
                positions=bool(pos),
                poids=[dict(lib=l, p=f"{p:g}".replace('.', ','), na=detail[eq][l], nb=detail[adv][l]) for l, p in poids],
                reperes=[dict(x=round(k * larg * 2), lib=f"{D0 + 4 * k}'") for k in range(nt // 2 + 1)])


def gardiens(A, B, pp_enc, ori_adv):
    rf, rdo, rdl = A['relances']
    return dict(cadres=B['cadres'] - pp_enc, arrets=B['cadres'] - B['buts'], buts=B['buts'] - pp_enc,
                pct=f"{round(100 * (B['cadres'] - B['buts']) / (B['cadres'] - pp_enc))} %" if B['cadres'] - pp_enc else '-',
                buts_pp=(f"+ {pp_enc} en power play, gardien sorti" if pp_enc else "tous gardiens réunis"),
                rf=rf, rel_ok=rf + rdo, rel_tot=rf + rdo + rdl, rd_ok=rdo, rd_tot=rdo + rdl,
                rd_pct=f"{round(100 * rdo / (rdo + rdl))} % de réussite" if rdo + rdl else "aucune")


def _zones(z):
    s = sum(z)
    if not s:
        return None
    mz = max(z) or 1
    return dict(n=s, z=[dict(n=v, pct=round(100 * v / s), lib=l, op=f"{0.06 + 0.3 * v / mz:.2f}")
                        for v, l in zip(z, ("Zone défensive", "Milieu", "Zone offensive"))])


def contexte(xml, eq, adv, A, B, buts, pp_enc=0, seule=None, minute=None, R=None, ori_adv=None,
             club_long=None, adv_long=None):
    """buts : [dict(pour, minute « 12' »)] ; A, B : stats de l'onglet (possessions, tirs, buts, cadres, relances).
    Renvoie les clés des pages N04 à N08, plus R (calcul equipe_xml) et la règle des minutes utilisée."""
    R = R or EX.calc(xml, eq, adv, seule)
    min_est = R.pop('_minute', None)
    R.pop('_I', None)
    minute = minute or min_est
    I = EX.lire(xml)
    rd = R['rend']
    x = dict(R=R)
    x['rendement'] = [dict(lib=LIB[p], a=rd[eq][p], b=rd[adv][p]) for p in LIB if rd[eq][p][0] or rd[adv][p][0]]
    x['y_ench'] = 172 + (len(x['rendement']) + 3) * 27 + 24
    e = R['ench']
    x['ench'] = dict(gain_tirs=e[eq]['gain'][1], gains=e[eq]['gain'][0], gain_tirs_adv=e[adv]['gain'][1],
                     perte_tirs=e[eq]['perte'][1], pertes=e[eq]['perte'][0])
    x['tranches'] = tranches(I, eq, adv, minute, R.get('seule'), buts)
    x['mom'] = momentum(I, eq, adv, minute, R.get('seule'), buts, avec_positions(xml, eq, adv))
    if A.get('relances') is not None:
        x['gk'] = gardiens(A, B, pp_enc, ori_adv)
    x['zones_nc'], x['zones_adv'] = _zones(R['zones'][eq]), _zones(R['zones'][adv])
    if ori_adv is not None:
        x['ori_adv'] = ori_adv
    if club_long:
        x['de_club'] = de_(club_long)
    if adv_long:
        x['de_adv'] = de_(adv_long)
    return x


def controler(x):
    """Contrôles des pages communes, pour tous les onglets : chaque total retrouvé par un autre chemin."""
    import controles_equipe as CE
    out = CE.coherence(x['R']) if x.get('R') else []
    mo = x.get('mom')
    if mo:
        for cote, tot, cle in (('a', mo['tot_a'], 'na'), ('b', mo['tot_b'], 'nb')):
            par_action = sum(float(p['p'].replace(',', '.')) * p[cle] for p in mo['poids'])
            tranches_ = sum(t[cote] for t in mo['tr'])
            if abs(par_action - tot) > 1e-6 or abs(tranches_ - tot) > 1e-6:
                out.append(f"À corriger : temps forts, total {tot:g} mais {par_action:g} par action et {tranches_:g} par tranche")
    tr = x.get('tranches')
    A, B = x.get('A'), x.get('B')
    if tr and A and B and not x['R'].get('seule'):
        for cle, ka in (('tirs', 'tirs'), ('buts', 'buts')):
            if sum(c['a'] for c in tr[cle]) != A[ka] or sum(c['b'] for c in tr[cle]) != B[ka]:
                out.append(f"À corriger : tranches de 5 min, {sum(c['a'] for c in tr[cle])}-{sum(c['b'] for c in tr[cle])} {cle}, "
                           f"{A[ka]}-{B[ka]} au tableau")
    rd = x.get('rendement')
    if rd and A and B:
        for k, i_ in (('possessions', 0), ('tirs', 1), ('buts', 2)):
            L_ = [r for r in rd if not (i_ == 0 and r['lib'] in HORS_POSS)]
            sa, sb = sum(r['a'][i_] for r in L_), sum(r['b'][i_] for r in L_)
            if (sa, sb) != (A[k], B[k]):
                out.append(f"À corriger : possessions par type, {sa}-{sb} {k} contre {A[k]}-{B[k]} au tableau")
    return out
