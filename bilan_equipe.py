"""Bilan de plusieurs matchs d'une équipe sans joueurs (section NC) : cumuls, moyennes par 40 min de jeu effectif,
rendement des possessions, origine des buts, tranches de 5 min (moyenne par match qui couvre la tranche), enchaînements, zones."""
import base64
import weasyprint
import equipe_xml as EX
from rapport_equipe import CSS_EQ, ICI

LIB = {'ATT 1-2-1': 'Attaque placée 1-2-1', 'ATT 4-0': 'Attaque placée 4-0', 'ATT': 'Attaque placée (autre)', 'Trans OFF': 'Transition offensive',
       'Touche OFF': 'Touche offensive', 'Touche DEF': 'Touche défensive', 'Corner': 'Corner', 'Coup Franc': 'Coup franc'}
STATS = [('Buts', 'buts'), ('Tirs', 'tirs'), ('Tirs cadrés (buts compris)', 'cadres'), ('Tirs hors cadre', 'hc'), ('Tirs contrés', 'contres'),
         ('Possessions', 'poss'), ('Duels gagnés', 'duels'), ('Pertes de balle', 'pertes'), ('Passes loupées', 'pl'), ('Récupérations', 'recup'),
         ('Interceptions', 'inter'), ('Fautes commises', 'fc'), ('Corners', 'corners'), ('Coups francs', 'cf')]


def _f(x):
    return f"{x:.1f}".replace('.', ',')


def bilan(matchs, sortie, eq='NC', adv_code='ADV', nom_eq='NOUVELLE-CALÉDONIE', titre='Bilan des matchs de préparation', logo=None, accent='#EF3B30'):
    """matchs : liste de dict(xml, adv, type, date, seule)."""
    L = []
    for m in matchs:
        R = EX.calc(m['xml'], eq, adv_code, m.get('seule'))
        L.append(dict(m, R=R, eff=sum(R['brut'].values())))
    eff = sum(x['eff'] for x in L); k40 = 2400 / eff
    tot = {t: {} for t in (eq, adv_code)}
    for x in L:
        for t in (eq, adv_code):
            for _, c in STATS:
                v = x['R']['S'][t][c]
                tot[t][c] = tot[t].get(c, 0) + (v[0] if c == 'duels' else v)
    pos = {t: sum(v for x in L for kk, v in x['R']['poss'].items() if kk[0] == t) for t in (eq, adv_code)}
    pc = lambda a, b: round(a / (a + b) * 100) if a + b else 0
    NC = nom_eq

    def page(n, h1, corps, sous=''):
        return (f'<section><div class="haut"><span>{NC}</span><span>{titre}</span></div><h1>{h1}</h1>'
                + (f'<p class="sous">{sous}</p>' if sous else '') + corps
                + f'<div class="pied"><b>@victorfutsalpro</b><span>Analyse vidéo et data, Victor Geoffroy</span><span>{n:02d}</span></div></section>')

    def ligne(lib, a, b, fa=None, fb=None):
        t = (a + b) or 1
        return (f'<tr><td class="n">{fa or a}</td><td class="l">{lib}<div class="bar"><i style="width:{a/t*100}%"></i>'
                f'<b style="width:{b/t*100}%"></b></div></td><td class="n">{fb or b}</td></tr>')
    P = []
    # 1. couverture
    lg = f'<img class="logo" src="data:image/png;base64,{base64.b64encode(logo).decode()}">' if logo else '<div class="logo">LOGO</div>'
    bn, ba = tot[eq]['buts'], tot[adv_code]['buts']
    li = ''.join(f'<li><b>{x["R"]["S"][eq]["buts"]}-{x["R"]["S"][adv_code]["buts"]}</b>{x["adv"]}<small>{x["type"]}{(", " + x["date"]) if x.get("date") else ""}'
                 f'{", " + ("1re" if x.get("seule") == 1 else "2e") + " MT seulement" if x.get("seule") else ""}</small></li>' for x in L)
    P.append(f'''<section class="cover"><div class="kick">{titre.upper()}</div><div class="logos">{lg}</div>
<div class="eqs"><span>{NC}</span></div><div class="buteurs"><ul>{li}</ul></div>
<p class="note">{len(L)} matchs, {int(eff // 60)} min {int(eff % 60):02d} de jeu effectif, {bn} buts marqués, {ba} encaissés.</p>
<div class="pied"><b>@victorfutsalpro</b><span>Analyse vidéo et data, Victor Geoffroy</span><span>01</span></div></section>''')
    # 2. match par match
    rows = ''.join(f'<tr><td>{x["adv"]}</td><td>{x["type"]}{"<br><small>" + ("1re" if x.get("seule") == 1 else "2e") + " MT seulement</small>" if x.get("seule") else ""}</td>'
                   f'<td>{int(x["eff"] // 60)}:{int(x["eff"] % 60):02d}</td><td><b>{x["R"]["S"][eq]["buts"]}-{x["R"]["S"][adv_code]["buts"]}</b></td>'
                   f'<td>{x["R"]["S"][eq]["tirs"]}-{x["R"]["S"][adv_code]["tirs"]}</td>'
                   f'<td>{pc(sum(v for kk, v in x["R"]["poss"].items() if kk[0] == eq), sum(v for kk, v in x["R"]["poss"].items() if kk[0] == adv_code))} %</td></tr>' for x in L)
    P.append(page(2, 'Match <em>par match</em>', f'<table class="buts"><tr><th>Adversaire</th><th>Type</th><th>Jeu effectif</th><th>Score</th><th>Tirs</th><th>Possession NC</th></tr>{rows}</table>'
                  f'<p class="note">Jeu effectif : temps où le ballon est en jeu, phases de jeu réunies.</p>'))
    # 3. moyennes par 40 min
    t = ''.join(ligne(lib, tot[eq][c] * k40, tot[adv_code][c] * k40, _f(tot[eq][c] * k40), _f(tot[adv_code][c] * k40)) for lib, c in STATS)
    t += ligne('Possession (%)', pc(pos[eq], pos[adv_code]), pc(pos[adv_code], pos[eq]))
    P.append(page(3, 'Par 40 minutes <em>de jeu effectif</em>', f'<table class="ff"><tr><th>{NC}</th><th></th><th>ADVERSAIRES</th></tr>{t}</table>',
                  f'Totaux des {len(L)} matchs ramenés à 40 min de jeu effectif'))
    # 4. possessions et buts
    rend = {t: {p: [0, 0, 0] for p in LIB} for t in (eq, adv_code)}
    for x in L:
        for t in (eq, adv_code):
            for p in LIB:
                for i in range(3):
                    rend[t][p][i] += x['R']['rend'][t][p][i]
    rr = ''.join(f'<tr><td>{LIB[p]}</td><td>{rend[eq][p][0]}</td><td>{rend[eq][p][1]}</td><td><b>{rend[eq][p][2]}</b></td>'
                 f'<td>{round(rend[eq][p][1] / rend[eq][p][0] * 100) if rend[eq][p][0] else 0} %</td><td class="sep">{rend[adv_code][p][0]}</td>'
                 f'<td>{rend[adv_code][p][1]}</td><td><b>{rend[adv_code][p][2]}</b></td></tr>' for p in LIB if rend[eq][p][0] or rend[adv_code][p][0])
    ori = {eq: {}, adv_code: {}}
    for x in L:
        for b in x['R']['buts']:
            ori[b['t']][b['ori']] = ori[b['t']].get(b['ori'], 0) + 1
    oh = lambda t: ''.join(f'<div class="o"><b>{v}</b>{k}</div>' for k, v in sorted(ori[t].items(), key=lambda z: -z[1])) or '<div class="o">Aucun</div>'
    P.append(page(4, 'Possessions <em>et buts</em>', f'''<table class="rend"><tr><th></th><th colspan="4">{NC}</th><th colspan="3" class="sep">ADVERSAIRES</th></tr>
<tr><th>Type</th><th>Poss.</th><th>Tirs</th><th>Buts</th><th>Tirs/poss.</th><th class="sep">Poss.</th><th>Tirs</th><th>Buts</th></tr>{rr}</table>
<h2>D'où viennent les buts marqués</h2><div class="oris">{oh(eq)}</div><h2>D'où viennent les buts encaissés</h2><div class="oris">{oh(adv_code)}</div>'''))
    # 5. tranches : moyenne par match qui couvre la tranche
    cov = [sum(1 for x in L if not x.get('seule') or (x['seule'] == 1 and j < 4) or (x['seule'] == 2 and j >= 4)) for j in range(8)]

    def tranches(kk):
        v = {t: [sum(x['R']['tr'][t][kk][j] for x in L) / (cov[j] or 1) for j in range(8)] for t in (eq, adv_code)}
        m = max(max(v[eq]), max(v[adv_code])) or 1
        return '<div class="tr">' + ''.join(
            f'<div class="c"><div class="b"><i style="height:{v[eq][j]/m*30:.1f}mm"><s>{_f(v[eq][j])}</s></i><b style="height:{v[adv_code][j]/m*30:.1f}mm">'
            f'<s>{_f(v[adv_code][j])}</s></b></div><small>{j*5+1}-{j*5+5}<br>{cov[j]} m.</small></div>' for j in range(8)) + '</div>'
    g = [sum(x['R']['ench'][t][q][i] for x in L) for t, q in ((eq, 'gain'), (eq, 'perte')) for i in (0, 1)]
    P.append(page(5, 'Le temps <em>et les enchaînements</em>', f'''<p class="leg"><i></i>{NC} <b></b>ADVERSAIRES</p><h2>Tirs par tranche de 5 min, moyenne par match</h2>{tranches("tirs")}
<h2>Buts par tranche de 5 min, moyenne par match</h2>{tranches("buts")}<h2>Les enchaînements</h2><div class="ench"><div><b>{g[1]}</b>tirs moins de 10 s après un ballon gagné
<small>sur {g[0]} récupérations et interceptions</small></div><div class="g"><b>{g[3]}</b>tirs adverses moins de 10 s après un ballon perdu<small>sur {g[2]} pertes et passes loupées</small></div></div>''',
                  'Sous chaque tranche : nombre de matchs qui la couvrent'))
    # 6. zones, si taguées
    z = {t: [sum(x['R']['zones'][t][i] for x in L) for i in range(3)] for t in (eq, adv_code)}
    if sum(z[eq]) + sum(z[adv_code]):
        def bande(zz, lib):
            s = sum(zz) or 1
            return (f'<h2>{lib}, {sum(zz)} ballons perdus placés</h2><div class="terrain plein">'
                    + ''.join(f'<span><b>{v}</b>{round(v/s*100)} %<small>{n}</small></span>' for v, n in zip(zz, ("Zone défensive", "Milieu", "Zone offensive"))) + '</div>')
        P.append(page(6, 'Ballons perdus : <em>où sur le terrain</em>', bande(z[eq], NC) + bande(z[adv_code], 'ADVERSAIRES')))
    css = CSS_EQ.replace('#EF3B30', accent) + '.buts small{color:#7a7a7a}.buteurs li small{display:block;margin-left:10mm}'
    weasyprint.HTML(string=f'<html><head><meta charset="utf-8"><style>{css}</style></head><body>{"".join(P)}</body></html>', base_url=ICI + '/').write_pdf(sortie)
    import empreinte
    empreinte.ranger(sortie, {})               # pour la vérification du PDF final
    return dict(L=L, tot=tot, eff=eff, rend=rend, ori=ori)
