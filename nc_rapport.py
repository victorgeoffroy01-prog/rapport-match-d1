"""
Rapport d'équipe (sélection sans boutons joueurs, ex. Nouvelle-Calédonie), mise en page du rapport club Premium.

Pages : couverture, l'essentiel (P02 du club), les buts, tirs duels et possessions (P04 du club),
ce que donne chaque possession, temps avec le ballon (P05 du club), tranches de 5 minutes, gardiens, zones (si taguées).
Tous les chiffres viennent de equipe_xml.calc (XML Nacsport) et de possession.calculer (même calcul que les clubs).
Chaque chiffre affiché est rangé dans le contexte renvoyé, pour la relecture « aucun chiffre inventé ».
"""
import base64
import os
from collections import Counter

import jinja2

import equipe_xml as EX
import possession as PO
import rapport_club as RC

ICI = os.path.dirname(os.path.abspath(__file__))
LIB = {'ATT 1-2-1': 'Attaque placée 1-2-1', 'ATT 4-0': 'Attaque placée 4-0', 'ATT': 'Attaque placée (autre)',
       'Trans OFF': 'Transition offensive', 'Touche OFF': 'Touche offensive', 'Touche DEF': 'Touche défensive',
       'Corner': 'Corner', 'Coup Franc': 'Coup franc', 'Penalty': 'Penalty', 'Jet Franc': 'Jet franc'}


def _uri(octets):
    return "data:image/png;base64," + base64.b64encode(octets).decode() if octets else None


def _logo_texte(nom):
    """Logo de remplacement : cercle gris avec le nom (pas d'image cassée sur les pages)."""
    t = nom[:6].upper()
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200"><circle cx="100" cy="100" r="96" fill="#E4E4E4"/>'
           f'<text x="100" y="114" font-family="Poppins, sans-serif" font-size="{44 if len(t) <= 4 else 32}" font-weight="700" '
           f'text-anchor="middle" fill="#7A7A7A">{t}</text></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()


def _mmss(s):
    s = int(round(s))
    return f"{s // 60} min {s % 60:02d}"


def contexte(xml, eq='NC', adv_code='ADV', nom_eq='NOUVELLE-CALÉDONIE', adv='ADVERSAIRE', type_match='Match de préparation',
             date='', logo=None, logo_adv=None, accent='#FF1F15', seule_mt=None, bilan_perso=None):
    R = EX.calc(xml, eq, adv_code, seule_mt)
    minute = R.pop('_minute')            # temps vidéo -> minute de jeu effectif (même calcul que les buts)
    R.pop('_I')
    I = EX.lire(xml)
    cnt = Counter(i['c'] for i in I)
    T = lambda c: cnt.get(c, 0)
    S = R['S']

    def stats(t, a):
        s = S[t]
        dog, dop = T(f'Duel Gagne OFF {t}'), T(f'Duel Perdu OFF {t}')
        ddg, ddp = T(f'Duel Perdu OFF {a}'), T(f'Duel Gagne OFF {a}')
        ty = s['types']
        return dict(buts=s['buts'], tirs=s['tirs'], cadres=s['cadres'], hc=s['hc'], contres=s['contres'],
                    pertes=s['pertes'], passes_loupees=s['pl'], recup=s['recup'], inter=s['inter'],
                    duels_off=(dog, dog + dop), duels_def=(ddg, ddg + ddp), duels_g=dog + ddg, duels_t=dog + dop + ddg + ddp,
                    fautes_subies=s['fs'], fautes_commises=s['fc'], corners=s['corners'], coups_francs=s['cf'],
                    att_121=ty['ATT 1-2-1'], att_40=ty['ATT 4-0'], att_autre=ty['ATT'], trans=ty['Trans OFF'],
                    touche_off=ty['Touche OFF'], touche_def=ty['Touche DEF'], possessions=s['poss'], passes_dec=s['pd'],
                    relances=s['rel'])
    A, B = stats(eq, adv_code), stats(adv_code, eq)
    for s_ in (A, B):                       # pourcentages affichés par les pages du club, rangés ici pour la relecture
        s_['pct_cadres'] = round(100 * s_['cadres'] / s_['tirs']) if s_['tirs'] else 0
    # contrôle de cohérence avec les totaux d'equipe_xml (deux chemins de comptage)
    assert (A['duels_g'], A['duels_t']) == tuple(S[eq]['duels']), "duels : comptages différents"
    x = dict(club=eq, adv=adv.upper(), club_long=nom_eq.upper(), adv_long=adv.upper(), A=A, B=B, c1=accent, c2='#111111',
             logo_club=_uri(logo) or _logo_texte(eq), logo_adv=_uri(logo_adv) or _logo_texte(adv),
             journee=date, competition='', type_match=type_match, seule=R.get('seule'))
    de_ = lambda n: f"d'{n}" if n[:1].upper() in "AEIOUYÉÈÊ" else f"de {n}"
    x['de_adv'], x['de_club'] = de_(x['adv_long']), de_(x['club_long'])      # élision : d'ATJD, de U23
    x['kicker'] = 'Rapport de match - ' + type_match + (f' - {date}' if date else '') + \
        (f" - {'1re' if R['seule'] == 1 else '2e'} mi-temps seulement" if R.get('seule') else '')
    x['resultat'] = 'VICTOIRE' if A['buts'] > B['buts'] else ('DÉFAITE' if A['buts'] < B['buts'] else 'MATCH NUL')
    # buts
    D0, DL = (0, 40) if not R.get('seule') else ((0, 20) if R['seule'] == 1 else (20, 20))
    x['frise_debut'], x['frise_milieu'] = ("0'", 'Mi-temps') if not R.get('seule') else \
        (("0'", "10'") if R['seule'] == 1 else ("20'", "30'"))
    if R.get('seule') == 1:
        x['frise_fin'] = "20'"
    ph_nc = [i for i in I if EX.eq_ph(i['c']) and EX.eq_ph(i['c'])[1] == eq]
    bc = []
    for b in sorted(R['buts'], key=lambda b: b['v']):
        pour = b['t'] == eq
        pp_txt = ''
        if b['pp']:
            pp_txt = f"{eq if pour else adv.upper()} en power play"
        elif not pour:          # but encaissé : la NC jouait-elle en power play (gardien sorti) ?
            av = [p for p in ph_nc if p['s'] <= b['v']]
            if av and any(l == 'Power Play' for l in av[-1]['lab']) and not any(l == 'Gardien Volant' for l in av[-1]['lab']):
                pp_txt = f"{eq} en power play, gardien sorti"
        m = b['min'] - 0.5
        bb = dict(pour=pour, minute=f"{b['min']}'", score=f"{b['score'][0]}-{b['score'][1]}", origine=b['ori'], pd=b['pd'],
                  pp=bool(pp_txt), pp_txt=pp_txt or '-', joueur='', passeur=None)
        xx = (m - D0) / DL * 680
        bb['fx'] = round(xx - 7)
        bb['lw'] = 44
        bb['flx'] = round(min(max(xx - 22, -8), 688 - 44))
        bc.append(bb)
    for pour in (True, False):
        lignes = []
        for b in [b for b in bc if b['pour'] == pour]:
            a_, z_ = b['flx'] - 6, b['flx'] + b['lw'] + 6
            r = next((i for i, L in enumerate(lignes) if all(z_ <= p or a_ >= q for p, q in L)), len(lignes))
            if r == len(lignes):
                lignes.append([])
            lignes[r].append((a_, z_))
            b['fr'] = r
    x['buts_chrono'] = bc
    det = lambda b: ('Avec passe décisive' if b['pd'] else 'Sans passe décisive') + (', power play' if b['pp_txt'] != '-' and b['pour'] else '')
    x['buts_club'] = [dict(minute=b['minute'], origine=b['origine'], detail=det(b)) for b in bc if b['pour']]
    x['buts_adv'] = [dict(minute=b['minute'], origine=b['origine'], detail=det(b)) for b in bc if not b['pour']]
    nb = max(len(x['buts_club']), len(x['buts_adv']), 1)
    x['pad_couv'] = 12 if nb <= 3 else (8 if nb <= 4 else 4)
    n = len(bc)
    x['n_buts'] = n
    x['p3_pad'] = 5 if n <= 10 else (3 if n <= 16 else 2)
    x['p3_y_frise'] = round(172 + 24 + n * (2 * x['p3_pad'] + 20) + 8)   # ligne de tableau : 2 x marge + 20 px
    rh = 1 + max([b['fr'] for b in bc if b['pour']] + [0])
    rb = 1 + max([b['fr'] for b in bc if not b['pour']] + [0])
    x['p3_axe'] = (rh - 1) * 36 + 58
    x['p3_bas'] = x['p3_axe'] + 26
    x['p3_echelle'] = x['p3_bas'] + rb * 36 + 2
    x['p3_y_ori'] = x['p3_y_frise'] + 38 + x['p3_echelle'] + 24
    def origines(L):
        c = Counter(b['origine'] for b in L)
        return [dict(lib=k, n=v) for k, v in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))]
    x['ori_club'], x['ori_adv'] = origines([b for b in bc if b['pour']]), origines([b for b in bc if not b['pour']])
    # essentiel : mêmes groupes que le rapport club
    pos = PO.calculer(xml, [eq, adv_code])
    poss = None
    if pos:
        f = 0.5 if R.get('seule') else 1         # une seule mi-temps : ramené sur 20 min, pas 40
        def p(e):
            d = dict(pos['equipes'][e])
            d['sec'] = round(d['sec'] * f)
            d['mmss'] = _mmss(d['sec'])
            d['moy'] = round(d['sec'] / d['n']) if d['n'] else 0
            return d
        poss = dict(A=p(eq), B=p(adv_code), effectif=round(pos['effectif'] * f / 60), mt=bool(pos.get('mt')) and not R.get('seule'))
    x['poss'] = poss

    def ligne(lib, a, b, fa="{}", fb="{}"):
        m = max(a, b) or 1
        return dict(lib=lib, a=fa.format(a), b=fb.format(b), wa=round(100 * a / m, 1), wb=round(100 * b / m, 1))
    pl = [ligne("Possession", poss["A"]["pct"], poss["B"]["pct"], "{} %", "{} %")] if poss else []
    x['ff_groupes'] = [
        dict(titre="Tirs", lignes=[ligne("Buts", A["buts"], B["buts"]), ligne("Tirs", A["tirs"], B["tirs"]),
                                   ligne("Tirs cadrés", A["cadres"], B["cadres"]), ligne("Tirs hors cadre", A["hc"], B["hc"]),
                                   ligne("Tirs contrés", A["contres"], B["contres"])]),
        dict(titre="Possession", lignes=pl + [ligne("Possessions", A["possessions"], B["possessions"])]),
        dict(titre="Duels et pertes", lignes=[ligne("Duels gagnés", A["duels_g"], B["duels_g"]),
                                              ligne("Pertes de balle", A["pertes"], B["pertes"]),
                                              ligne("Récupérations", A["recup"], B["recup"]),
                                              ligne("Passes loupées", A["passes_loupees"], B["passes_loupees"]),
                                              ligne("Interceptions", A["inter"], B["inter"])]),
        dict(titre="Discipline et coups de pied arrêtés",
             lignes=[ligne("Fautes commises", A["fautes_commises"], B["fautes_commises"]),
                     ligne("Coups francs", A["coups_francs"], B["coups_francs"]), ligne("Corners", A["corners"], B["corners"])]),
    ]
    x['bilan_auto'] = RC.bilan(x)                     # proposé dans l'appli, modifiable comme pour la D1
    x['bilan_plus'], x['bilan_moins'] = bilan_perso or x['bilan_auto']
    x['bilan_perso'] = bool(bilan_perso)
    x['pct_duels_a'] = round(100 * A["duels_g"] / A["duels_t"]) if A["duels_t"] else 0
    x['pct_duels_b'] = round(100 * B["duels_g"] / B["duels_t"]) if B["duels_t"] else 0
    types = [("Attaque placée 1-2-1", "att_121"), ("Attaque placée 4-0", "att_40"), ("Attaque placée (autre)", "att_autre"),
             ("Transition offensive", "trans"), ("Touche offensive", "touche_off"), ("Touche défensive", "touche_def"),
             ("Corner", "corners"), ("Coup franc", "coups_francs")]
    mx = max([A[k] for _, k in types] + [B[k] for _, k in types] + [1])
    x['types_poss'] = [dict(lib=l, a=A[k], b=B[k], wa=round(100 * A[k] / mx, 2), wb=round(100 * B[k] / mx, 2)) for l, k in types]
    # rendement par type
    rd = R['rend']
    x['rendement'] = [dict(lib=LIB[p], a=rd[eq][p], b=rd[adv_code][p]) for p in LIB if rd[eq][p][0] or rd[adv_code][p][0]]
    x['y_ench'] = 172 + (len(x['rendement']) + 3) * 27 + 24
    e = R['ench']
    x['ench'] = dict(gain_tirs=e[eq]['gain'][1], gains=e[eq]['gain'][0], gain_tirs_adv=e[adv_code]['gain'][1],
                     perte_tirs=e[eq]['perte'][1], pertes=e[eq]['perte'][0])
    # tranches
    JJ = range(8) if not R.get('seule') else (range(0, 4) if R['seule'] == 1 else range(4, 8))
    x['tranches'] = {}
    for cle in ('tirs', 'buts', 'pertes'):
        va, vb = R['tr'][eq][cle], R['tr'][adv_code][cle]
        m = max([va[j] for j in JJ] + [vb[j] for j in JJ] + [1])
        x['tranches'][cle] = [dict(a=va[j], b=vb[j], ha=round(va[j] / m * 150), hb=round(vb[j] / m * 150),
                                   lib=f"{j * 5 + 1}-{j * 5 + 5}") for j in JJ]
    # gardiens (tous réunis)
    rf, rdo, rdl = A['relances']
    pp_enc = sum(1 for b in bc if not b['pour'] and 'gardien sorti' in b['pp_txt'])
    enc = B['buts'] - pp_enc
    x['gk'] = dict(cadres=B['cadres'] - pp_enc, arrets=B['cadres'] - B['buts'], buts=enc,
                   pct=f"{round(100 * (B['cadres'] - B['buts']) / (B['cadres'] - pp_enc))} %" if B['cadres'] - pp_enc else '-',
                   buts_pp=(f"+ {pp_enc} en power play, gardien sorti" if pp_enc else "tous gardiens réunis"),
                   rf=rf, rel_ok=rf + rdo, rel_tot=rf + rdo + rdl, rd_ok=rdo, rd_tot=rdo + rdl,
                   rd_pct=f"{round(100 * rdo / (rdo + rdl))} % de réussite" if rdo + rdl else "aucune")
    # zones
    def zones(z):
        s = sum(z)
        if not s:
            return None
        mz = max(z) or 1
        return dict(n=s, z=[dict(n=v, pct=round(100 * v / s), lib=l, op=f"{0.06 + 0.3 * v / mz:.2f}")
                            for v, l in zip(z, ("Zone défensive", "Milieu", "Zone offensive"))])
    x['zones_nc'], x['zones_adv'] = zones(R['zones'][eq]), zones(R['zones'][adv_code])
    x['mom'] = momentum(I, eq, adv_code, minute, R, x)
    x['R'] = R
    return x


# Temps forts, VERSION TEST : poids du momentum des rapports Basic, sans ce qui demande une position sur le terrain.
# Les ballons gagnés, duels gagnés et fautes subies comptent partout (pas seulement dans le camp adverse), à poids réduit.
POIDS_NC = [("Tir cadré (but compris)", ('Tir Cadre', 'But'), 3), ("Tir hors cadre, poteau ou contré", ('Tir HC', 'Poteau', 'Tir Contre'), 1.5),
            ("Corner", ('Corner',), 1), ("Coup franc", ('Coup Franc',), 1), ("Touche offensive", ('Touche OFF',), 0.5),
            ("Transition offensive", ('Trans OFF',), 0.5), ("Récupération ou interception", ('Recuperation', 'Interception'), 0.5),
            ("Duel offensif gagné", ('Duel Gagne OFF',), 0.25), ("Faute subie", ('Faute Subie',), 0.25)]
PHASES_MOM = ('Corner', 'Coup Franc', 'Touche OFF', 'Trans OFF')


def momentum(I, eq, adv, minute, R, x):
    """Pression offensive par tranche de 2 minutes de jeu effectif : barre nette (NC moins adversaire)."""
    val = {eq: [0.0] * 40, adv: [0.0] * 40}
    detail = {eq: Counter(), adv: Counter()}
    for i in I:
        w = i['c'].split()
        if len(w) < 2 or w[-1] not in val:
            continue
        t, base = w[-1], ' '.join(w[:-1])
        for lib, codes, p in POIDS_NC:
            if base in codes:
                tv = i['s'] if base in PHASES_MOM else i['s'] + 5      # phase : début ; action : moment du clic
                m = minute(tv)
                val[t][m - 1] += p
                detail[t][lib] += 1
    D0 = 0 if not R.get('seule') else (0 if R['seule'] == 1 else 20)
    nt = 20 if not R.get('seule') else 10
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
    buts = []
    for b in x['buts_chrono']:
        k = min(nt - 1, max(0, int((int(b['minute'][:-1]) - 1 - D0) // 2)))
        buts.append(dict(pour=b['pour'], minute=b['minute'], k=k))
    pile = Counter()
    for b in buts:
        b['etage'] = pile[(b['k'], b['pour'])]
        pile[(b['k'], b['pour'])] += 1
        b['x'] = round(b['k'] * larg + larg / 2 - 13)
        t = tr[b['k']]
        haut = t['h'] if (t['net'] >= 0) == b['pour'] else 0
        b['y'] = (170 - haut - 28 - b['etage'] * 22) if b['pour'] else (172 + haut + 4 + b['etage'] * 22)
    tot_a, tot_b = round(sum(val[eq]), 2), round(sum(val[adv]), 2)
    return dict(tr=tr, buts=buts, nt=nt, larg=round(larg, 2), mi=not R.get('seule'),
                dom_a=sum(1 for t in tr if t['net'] > 0), dom_b=sum(1 for t in tr if t['net'] < 0),
                egal=sum(1 for t in tr if t['net'] == 0), tot_a=tot_a, tot_b=tot_b,
                poids=[dict(lib=l, p=f"{p:g}".replace('.', ','), na=detail[eq][l], nb=detail[adv][l]) for l, _, p in POIDS_NC],
                reperes=[dict(x=round(k * larg * (2 if nt == 20 else 1)), lib=f"{D0 + 4 * k}'") for k in range(nt // 2 + 1)] if nt == 20 else
                        [dict(x=round(k * larg * 2), lib=f"{D0 + 4 * k}'") for k in range(nt // 2 + 1)])


def generer(xml, sortie, **k):
    x = contexte(xml, **k)
    env = jinja2.Environment(loader=jinja2.FileSystemLoader([os.path.join(ICI, 'nc_v2'), os.path.join(ICI, 'club_v2')]))
    from weasyprint import HTML
    for _ in range(4):                 # bilan écrit à la main trop long : texte plus petit (comme le rapport club)
        html = env.get_template('base.html.j2').render(**x)
        doc = HTML(string=html, base_url=ICI).render()
        x['debordements'] = RC.debordements(doc)
        if any(t == 'P02b' for _, t in x['debordements']) and x.get('bilan_fs', 12) > 10:
            x['bilan_fs'] = x.get('bilan_fs', 12) - 1
            continue
        break
    doc.write_pdf(sortie)
    x['html'] = html
    import empreinte
    empreinte.ranger(sortie, {})
    return x


def relire(pdf, x):
    """Relecture du PDF NC : aucun texte hors du cadre, aucun chiffre imprimé qui ne vient pas du calcul."""
    import controles_chiffres as CC
    out = [("À corriger : bilan de la page 2 trop long, il touche le pied de page. Raccourcis un texte ou retire une ligne"
            if t == "P02b" else f"À corriger : texte qui sort du cadre, page {p} ({t})") for p, t in x.get('debordements') or []]
    # texte qui descend sur le pied de page (au-dessus de la ligne @victorfutsalpro)
    import pymupdf
    for k, page in enumerate(pymupdf.open(pdf), 1):
        mots = page.get_text("words")
        pied = [m for m in mots if m[4] == "@victorfutsalpro"]
        if not pied:
            continue
        y0 = pied[0][1]
        dessus = [m[4] for m in mots if abs(m[1] - y0) > 1.5 and m[3] > y0 - 2]
        if dessus:
            out.append(f"À corriger : page {k:02d}, texte qui touche le pied de page ({' '.join(dessus[:6])})")
    # temps forts : points par action x nombre d'actions = total = somme des tranches
    mo = x.get('mom')
    if mo:
        for cote, tot, cle in (('a', mo['tot_a'], 'na'), ('b', mo['tot_b'], 'nb')):
            par_action = sum(float(p['p'].replace(',', '.')) * p[cle] for p in mo['poids'])
            tranches = sum(t[cote] for t in mo['tr'])
            if abs(par_action - tot) > 1e-6 or abs(tranches - tot) > 1e-6:
                out.append(f"À corriger : temps forts, total {tot:g} mais {par_action:g} par action et {tranches:g} par tranche")
    ctx = {k: v for k, v in x.items() if k not in ('html', 'logo_club', 'logo_adv')}
    textes = None
    if x.get('bilan_perso'):           # chiffres écrits à la main : signalés à vérifier, pas pris pour du calcul
        textes = (x['bilan_plus'], x['bilan_moins'])
        ctx = {k: v for k, v in ctx.items() if k not in ('bilan_plus', 'bilan_moins')}
    return out + CC.inventes(pdf, ctx, textes)
