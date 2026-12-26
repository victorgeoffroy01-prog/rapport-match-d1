"""Rapport A4 d'une équipe sans joueurs (sélection), pour le staff. Données : equipe_xml.calc. Contrôles : controles_equipe."""
import base64, os, weasyprint
import equipe_xml as EX

ICI = os.path.dirname(os.path.abspath(__file__))

CSS_EQ = '''@font-face{font-family:PF;src:url(Playfair-Black.ttf)}@font-face{font-family:Po;src:url(Poppins-Regular.ttf)}@font-face{font-family:Po;font-weight:600;src:url(Poppins-SemiBold.ttf)}@font-face{font-family:Po;font-weight:700;src:url(Poppins-Bold.ttf)}
    @page{size:A4;margin:0}body{margin:0;font-family:Po;color:#151515}
    section{width:210mm;height:297mm;box-sizing:border-box;padding:16mm 15mm 22mm;background:#F3F1EA;border:3mm solid #151515;position:relative;page-break-after:always}
    .haut{display:flex;justify-content:space-between;font-size:8pt;font-weight:600;color:#7a7a7a;border-bottom:1.5pt solid #151515;padding-bottom:3mm}
    h1{font-family:PF;font-size:28pt;margin:8mm 0 2mm;font-weight:900}h1 em{color:#EF3B30;font-style:normal}
    h2{font-size:10pt;font-weight:700;text-transform:uppercase;margin:7mm 0 3mm;border-left:3pt solid #EF3B30;padding-left:2mm}
    .sous{font-size:8pt;color:#7a7a7a;margin:0}
    .pied{position:absolute;bottom:8mm;left:15mm;right:15mm;display:flex;justify-content:space-between;font-size:7.5pt;color:#7a7a7a;border-top:.5pt solid #ccc;padding-top:2mm}.pied b{color:#151515}
    .note{font-size:7.5pt;color:#7a7a7a;margin-top:3mm}
    table{width:100%;border-collapse:collapse}
    .ff td{padding:1.3mm 0;font-size:9pt}.ff th{font-size:8pt;color:#7a7a7a}.ff .n{width:18%;text-align:center;font-weight:700;font-size:11pt}.ff .l{text-align:center;font-size:8pt;font-weight:600}
    .bar{display:flex;height:2mm;margin-top:1mm;background:#ddd}.bar i{background:#EF3B30}.bar b{background:#151515}
    .gk{display:flex;gap:3mm}.gk div{flex:1;background:#fff;padding:3mm;text-align:center;font-size:8pt;color:#7a7a7a}.gk b{display:block;font-size:18pt;color:#EF3B30}
    .cover{background:#151515;color:#fff;border-color:#151515}.kick{color:#EF3B30;font-weight:700;letter-spacing:1pt;font-size:10pt;text-align:center;margin-top:12mm}
    .logos{display:flex;align-items:center;justify-content:space-around;margin-top:20mm}.logo{width:38mm;height:38mm;border:1pt dashed #EF3B30;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:9pt;color:#EF3B30}.logo.gris{border-color:#777;color:#bbb}
    .score{font-family:PF;font-size:60pt}.score span{color:#EF3B30;margin:0 4mm}
    .eqs{display:flex;justify-content:space-around;font-weight:700;font-size:11pt;margin-top:4mm}
    .buteurs{display:flex;gap:10mm;margin-top:14mm}.buteurs ul{flex:1;list-style:none;padding:0;border-top:1pt solid #444}.buteurs li{font-size:9pt;padding:1.2mm 0;border-bottom:.5pt solid #333}.buteurs li b{color:#EF3B30;display:inline-block;width:10mm}.buteurs small{color:#999;margin-left:3mm}
    .cover .note{color:#999;text-align:center}.cover .pied{border-color:#333}.cover .pied b{color:#fff}
    .buts td,.buts th{font-size:8.5pt;padding:1.4mm 1.5mm;text-align:left;border-bottom:.5pt solid #ddd}.buts th{color:#7a7a7a;font-size:7.5pt}.buts tr.adv{color:#7a7a7a}.buts tr.nc td:first-child b{color:#EF3B30}
    .tl{position:relative;height:12mm;border-bottom:1.5pt solid #151515;margin:4mm 0 8mm}.tl i{position:absolute;bottom:-1.5mm;width:3mm;height:3mm;border-radius:50%;background:#EF3B30;margin-left:-1.5mm}.tl i.adv{background:#151515;bottom:3mm}.tl .mi{position:absolute;left:50%;bottom:-5mm;font-size:7pt;color:#7a7a7a;border-left:1pt dashed #999;height:16mm;padding-left:1mm}
    .oris{display:flex;flex-wrap:wrap;gap:3mm}.o{background:#fff;padding:2.5mm 4mm;font-size:8.5pt}.o b{color:#EF3B30;font-size:14pt;margin-right:2mm}
    .poss{display:flex;gap:4mm;margin:4mm 0}.poss div{flex:1;background:#fff;padding:4mm;font-size:9pt}.poss b{display:block;font-family:PF;font-size:28pt;color:#EF3B30}.poss .g b{color:#151515}.poss small{display:block;color:#7a7a7a;font-size:7.5pt}
    .rend td,.rend th{font-size:8.5pt;padding:1.4mm;text-align:center;border-bottom:.5pt solid #ddd}.rend td:first-child,.rend th:first-child{text-align:left}.rend th{font-size:7.5pt;color:#7a7a7a}.sep{border-left:1pt solid #151515}
    .leg{font-size:8pt;margin-top:4mm}.leg i,.leg b{display:inline-block;width:3mm;height:3mm;background:#EF3B30;margin:0 1.5mm 0 0}.leg b{background:#151515;margin-left:5mm}
    .tr{display:flex;gap:2mm;height:38mm}.tr .c{flex:1;display:flex;flex-direction:column}.tr .b{height:34mm;display:flex;align-items:flex-end;gap:1mm}.tr .b i,.tr .b b{flex:1;background:#EF3B30;position:relative;min-height:.3mm}.tr .b b{background:#151515}.tr s{position:absolute;top:-4mm;width:100%;text-align:center;font-size:7pt;text-decoration:none;color:#151515}.tr small{font-size:6.5pt;text-align:center;color:#7a7a7a;margin-top:1mm}
    .ench{display:flex;gap:4mm}.ench div{flex:1;background:#fff;padding:4mm;font-size:8.5pt}.ench b{display:block;font-family:PF;font-size:26pt;color:#EF3B30}.ench .g b{color:#151515}.ench small{display:block;color:#7a7a7a;font-size:7.5pt;margin-top:1mm}
    .avenir{display:flex;gap:5mm;align-items:center;margin-top:7mm;opacity:.9}.avenir p{flex:1;font-size:9pt}.terrain{width:80mm;height:42mm;border:1pt dashed #999;display:flex;background:#e8e5dc}.terrain span{flex:1;border-right:1pt dashed #999;display:flex;align-items:flex-end;justify-content:center;font-size:6.5pt;color:#999;padding-bottom:2mm}.terrain.carte{background:repeating-linear-gradient(45deg,#e8e5dc,#e8e5dc 3mm,#efece4 3mm,#efece4 6mm)}
    .terrain.plein span{flex-direction:column;align-items:center;justify-content:center;font-size:9pt;color:#151515;background:#fff;border-right:1pt solid #151515}.terrain.plein b{font-family:PF;font-size:22pt;color:#EF3B30}.terrain.plein small{color:#7a7a7a;font-size:7pt}.terrain.plein{width:100%;height:30mm;border:1pt solid #151515}img.logo{border:none;border-radius:0;object-fit:contain}.numeros{width:80mm;height:20mm;border:1pt dashed #999;display:flex;align-items:center;justify-content:center;color:#999;font-size:10pt}'''


def generer_ancien(xml, sortie, eq='NC', adv_code='ADV', nom_eq='NOUVELLE-CALÉDONIE', adv='ADVERSAIRE', type_match='Match de préparation',
            date='', logo=None, logo_adv=None, accent='#EF3B30', seule_mt=None):
    R = EX.calc(xml, eq, adv_code, seule_mt); S = R['S']; N, A = S[eq], S[adv_code]; B = R['buts']
    NC = nom_eq
    JJ = range(8) if not R.get('seule') else (range(0, 4) if R['seule'] == 1 else range(4, 8))
    D0, DL = (0, 40) if not R.get('seule') else ((0, 20) if R['seule'] == 1 else (20, 20))
    for b in B: b['t'] = 'NC' if b['t'] == eq else 'ADV'
    R['rend'] = {'NC': R['rend'][eq], 'ADV': R['rend'][adv_code]}; R['tr'] = {'NC': R['tr'][eq], 'ADV': R['tr'][adv_code]}
    R['ench'] = {'NC': R['ench'][eq], 'ADV': R['ench'][adv_code]}; R['zones'] = {'NC': R['zones'][eq], 'ADV': R['zones'][adv_code]}
    R['poss'] = {('NC' if k[0] == eq else 'ADV', k[1]): v for k, v in R['poss'].items()}
    img = lambda b, alt, cl: f'<img class="logo" src="data:image/png;base64,{base64.b64encode(b).decode()}">' if b else f'<div class="logo {cl}">{alt}</div>'

    def mmss(s): return f"{int(s//60)} min {int(s%60):02d}"
    pN = sum(v for k, v in R['poss'].items() if k[0] == 'NC'); pA = sum(v for k, v in R['poss'].items() if k[0] == 'ADV')
    pc = lambda a,b: round(a/(a+b)*100) if a+b else 0
    def ligne(lib, a, b, num=True):
        if num:
            t = (a+b) or 1; wa, wb = a/t*100, b/t*100
            bar = f'<div class="bar"><i style="width:{wa}%"></i><b style="width:{wb}%"></b></div>'
        else: bar = '<div class="bar vide"></div>'
        return f'<tr><td class="n">{a if num else a}</td><td class="l">{lib}{bar}</td><td class="n">{b if num else b}</td></tr>'
    def page(n, titre, corps, sous=''):
        return f'''<section><div class="haut"><span>{NC} - {adv}</span><span>Rapport de match, staff</span></div>
    <h1>{titre}</h1>{f'<p class="sous">{sous}</p>' if sous else ''}{corps}
    <div class="pied"><b>@victorfutsalpro</b><span>Analyse vidéo et data, Victor Geoffroy</span><span>{n:02d}</span></div></section>'''
    P = []
    # 1. Couverture
    bn = [b for b in B if b['t']=='NC']; ba = [b for b in B if b['t']=='ADV']
    lb = lambda L: ''.join(f'<li><b>{b["min"]}\'</b><small>{b["ori"]}</small></li>' for b in L) or '<li>-</li>'
    P.append(f'''<section class="cover"><div class="kick">{type_match.upper()}{(" - " + date) if date else ""}{(" - " + ("1re" if R["seule"]==1 else "2e") + " MI-TEMPS SEULEMENT") if R.get("seule") else ""}</div>
    <div class="logos">{img(logo, "LOGO", "")}<div class="score">{N["buts"]}<span>-</span>{A["buts"]}</div>{img(logo_adv, adv, "gris")}</div>
    <div class="eqs"><span>{NC}</span><span>{adv}</span></div>
    <div class="buteurs"><ul>{lb(bn)}</ul><ul>{lb(ba)}</ul></div>
    <p class="note">Minutes calculées sur le temps de jeu effectif de la vidéo.</p>
    <div class="pied"><b>@victorfutsalpro</b><span>Analyse vidéo et data, Victor Geoffroy</span><span>01</span></div></section>''')
    # 2. L'essentiel
    t = ''.join([ligne('Buts',N['buts'],A['buts']), ligne('Tirs',N['tirs'],A['tirs']), ligne('Tirs cadrés (buts compris)',N['cadres'],A['cadres']),
      ligne('Tirs hors cadre',N['hc'],A['hc']), ligne('Tirs contrés',N['contres'],A['contres']),
      ligne('Possession (%)',pc(pN,pA),pc(pA,pN)), ligne('Possessions',N['poss'],A['poss']),
      ligne('Duels gagnés',N['duels'][0],A['duels'][0]), ligne('Pertes de balle',N['pertes'],A['pertes']), ligne('Passes loupées',N['pl'],A['pl']),
      ligne('Récupérations',N['recup'],A['recup']), ligne('Interceptions',N['inter'],A['inter']),
      ligne('Fautes commises',N['fc'],A['fc']), ligne('Corners',N['corners'],A['corners']), ligne('Coups francs',N['cf'],A['cf'])])
    rf, rdo, rdl = N['rel']
    gk = f'''<div class="gk"><div><b>{A["cadres"]-A["buts"]}/{A["cadres"]}</b>arrêts</div><div><b>{f"{round((A['cadres']-A['buts'])/A['cadres']*100)} %" if A["cadres"] else "-"}</b>d'arrêts</div>
    <div><b>{rf+rdo}/{rf+rdo+rdl}</b>relances réussies</div><div><b>{rdo}/{rdo+rdl}</b>relances difficiles</div></div>'''
    P.append(page(2,'L\'essentiel <em>du match</em>', f'<table class="ff"><tr><th>{NC}</th><th></th><th>{adv}</th></tr>{t}</table><h2>Les gardiens de {NC}</h2>{gk}<p class="note">Chiffres de tous les gardiens réunis.</p>'))
    # 3. Les buts
    items = ''.join(f'<tr class="{"nc" if b["t"]=="NC" else "adv"}"><td><b>{b["min"]}\'</b></td><td>{b["score"][0]}-{b["score"][1]}</td><td>{NC if b["t"]=="NC" else adv}</td><td>{b["ori"]}</td><td>{"Avec passe" if b["pd"] else "Sans passe"}</td></tr>' for b in B)
    tl = ''.join(f'<i class="{ "nc" if b["t"]=="NC" else "adv"}" style="left:{(b["min"]-D0-0.5)/DL*100}%"></i>' for b in B)
    ori = {}
    for b in bn: ori[b['ori']] = ori.get(b['ori'],0)+1
    oh = ''.join(f'<div class="o"><b>{v}</b>{k}</div>' for k,v in sorted(ori.items(), key=lambda x:-x[1]))
    P.append(page(3,'Les <em>buts</em>', f'<table class="buts"><tr><th>Min.</th><th>Score</th><th>But</th><th>Origine</th><th>Passe</th></tr>{items}</table><h2>Le score au fil du match</h2><div class="tl">{tl}{"" if R.get("seule") else chr(60)+"span class=mi>Mi-temps"+chr(60)+"/span>"}</div><h2>D\'où viennent les buts de {NC}</h2><div class="oris">{oh}</div>'))
    # 4. Possessions
    LIB = {'ATT 1-2-1':'Attaque placée 1-2-1','ATT 4-0':'Attaque placée 4-0','ATT':'Attaque placée (autre)','Trans OFF':'Transition offensive','Touche OFF':'Touche offensive','Touche DEF':'Touche défensive','Corner':'Corner','Coup Franc':'Coup franc'}
    rows = ''.join(f'<tr><td>{LIB[p]}</td><td>{R["rend"]["NC"][p][0]}</td><td>{R["rend"]["NC"][p][1]}</td><td><b>{R["rend"]["NC"][p][2]}</b></td><td class="sep">{R["rend"]["ADV"][p][0]}</td><td>{R["rend"]["ADV"][p][1]}</td><td><b>{R["rend"]["ADV"][p][2]}</b></td></tr>' for p in LIB if R['rend']['NC'][p][0] or R['rend']['ADV'][p][0])
    mt = lambda k: pc(R['poss'][('NC',k)], R['poss'][('ADV',k)])
    P.append(page(4,'Possessions <em>et rendement</em>', f'''<div class="poss"><div><b>{pc(pN,pA)} %</b>{mmss(pN)} avec le ballon<small>{N["poss"]} possessions, {round(pN/N["poss"]) if N["poss"] else 0} s en moyenne</small></div><div class="g"><b>{pc(pA,pN)} %</b>{mmss(pA)} avec le ballon<small>{A["poss"]} possessions, {round(pA/A["poss"]) if A["poss"] else 0} s en moyenne</small></div></div>
    {"" if R.get("seule") else chr(60)+"table class=ff>"+chr(60)+"tr>"+chr(60)+"th>NC"+chr(60)+"/th>"+chr(60)+"th>"+chr(60)+"/th>"+chr(60)+"th>"+adv+chr(60)+"/th>"+chr(60)+"/tr>" + ligne("1re mi-temps (%)",mt("mt1"),100-mt("mt1")) + ligne("2e mi-temps (%)",mt("mt2"),100-mt("mt2")) + chr(60)+"/table>"}
    <h2>Ce que donne chaque type de possession</h2><table class="rend"><tr><th></th><th colspan="3">{NC}</th><th colspan="3" class="sep">{adv}</th></tr><tr><th>Type</th><th>Poss.</th><th>Tirs</th><th>Buts</th><th class="sep">Poss.</th><th>Tirs</th><th>Buts</th></tr>{rows}</table>'''))
    # 5. Tranches et enchaînements
    def tranches(k):
        m = max(max(R['tr']['NC'][k][j] for j in JJ), max(R['tr']['ADV'][k][j] for j in JJ)) or 1
        cols = ''.join(f'<div class="c"><div class="b"><i style="height:{R["tr"]["NC"][k][j]/m*30:.1f}mm"><s>{R["tr"]["NC"][k][j]}</s></i><b style="height:{R["tr"]["ADV"][k][j]/m*30:.1f}mm"><s>{R["tr"]["ADV"][k][j]}</s></b></div><small>{j*5+1}-{j*5+5}</small></div>' for j in JJ)
        return f'<div class="tr">{cols}</div>'
    gN, gA, lN, lA = R['ench']['NC']['gain'], R['ench']['ADV']['gain'], R['ench']['NC']['perte'], R['ench']['ADV']['perte']
    P.append(page(5,'Le match <em>tranche par tranche</em>', f'''<p class="leg"><i></i>{NC} <b></b>{adv}</p><h2>Tirs par tranche de 5 minutes</h2>{tranches("tirs")}<h2>Pertes de balle par tranche de 5 minutes</h2>{tranches("pertes")}
    <h2>Les enchaînements</h2><div class="ench"><div><b>{gN[1]}</b>tirs de {NC} moins de 10 s après un ballon gagné<small>sur {gN[0]} récupérations et interceptions ({gA[1]} pour {adv})</small></div>
    <div class="g"><b>{lN[1]}</b>tirs adverses moins de 10 s après un ballon perdu par {NC}<small>sur {lN[0]} pertes et passes loupées ({lA[1]} pour {adv})</small></div></div>''', 'Minutes calculées sur le temps de jeu effectif'))
    # 6. Zones de perte, si les descripteurs Zone 1/2/3 sont tagués
    zn, za = R['zones']['NC'], R['zones']['ADV']
    if sum(zn) + sum(za):
        def bande(z, lib):
            t = sum(z) or 1
            return f'<h2>{lib}, {sum(z)} ballons perdus placés</h2><div class="terrain plein">' + ''.join(f'<span><b>{v}</b>{round(v/t*100)} %<small>{n}</small></span>' for v, n in zip(z, ("Zone défensive", "Milieu", "Zone offensive"))) + '</div>'
        P.append(page(6, 'Ballons perdus : <em>où sur le terrain</em>', bande(zn, NC) + bande(za, adv) + '<p class="note">Ballons perdus = pertes de balle, ballons rendus, passes loupées, interceptions et récupérations de l\'adversaire. Terrain coupé en 3 dans le sens du jeu de l\'équipe qui perd le ballon.</p>'))
    CSS = CSS_EQ.replace('#EF3B30', accent)
    html = f'<html><head><meta charset="utf-8"><style>{CSS}</style></head><body>{"".join(P)}</body></html>'
    weasyprint.HTML(string=html, base_url=ICI + '/').write_pdf(sortie)
    import empreinte
    empreinte.ranger(sortie, {})               # pour la vérification du PDF final
    return R


def generer(xml, sortie, eq='NC', adv_code='ADV', nom_eq='NOUVELLE-CALÉDONIE', adv='ADVERSAIRE', type_match='Match de préparation',
            date='', logo=None, logo_adv=None, accent='#EF3B30', seule_mt=None, bilan_perso=None):
    """Mise en page du rapport club Premium (nc_rapport). Renvoie le contexte : chiffres de equipe_xml (clé S, R...),
    plus « relecture » : débordements et chiffres imprimés hors du calcul."""
    import nc_rapport
    x = nc_rapport.generer(xml, sortie, eq=eq, adv_code=adv_code, nom_eq=nom_eq, adv=adv, type_match=type_match, date=date,
                           logo=logo, logo_adv=logo_adv, accent=accent, seule_mt=seule_mt, bilan_perso=bilan_perso)
    out = dict(x['R'])
    out['bilan_auto'] = x['bilan_auto']
    out['relecture'] = nc_rapport.relire(sortie, x)
    return out
