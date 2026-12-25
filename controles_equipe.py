"""Contrôles du rapport d'équipe sans joueurs. Même principe que le reste du générateur :
tout point « À corriger » bloque les téléchargements. Chaque alerte donne le temps vidéo (comme la timeline Nacsport)."""
import openpyxl
import equipe_xml as EX
from nacsport_xml import norm

ACTIONS = ('Tir', 'But', 'Poteau')


def _vid(t):
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def tout(xml_path, eq, adv, xlsx_path=None):
    I = EX.lire(xml_path)
    EX.EQ = (eq, adv)
    out = []
    codes = [i['c'] for i in I]
    for m in ('Debut 1ere MT', 'Debut 2eme MT'):
        if codes.count(m) != 1:
            out.append(f"À corriger : « {m} » tagué {codes.count(m)} fois (il en faut 1)")
    phases = [dict(i, eq=EX.eq_ph(i['c'])[1]) for i in I if EX.eq_ph(i['c'])]
    # 1. chaque tir ou but tombe dans une phase de jeu de son équipe
    for i in I:
        w = i['c'].split()
        if w[0] in ACTIONS and w[-1] in (eq, adv):
            t = i['s'] + 5
            if not [p for p in phases if p['eq'] == w[-1] and p['s'] - 0.5 <= t <= p['e'] + 3]:
                pend = [p['c'] for p in phases if p['s'] - 0.5 <= t <= p['e'] + 1.5]
                out.append(f"À corriger : « {i['c']} » à {_vid(i['s'])} (vidéo) tombe "
                           + (f"pendant « {pend[0]} »" if pend else "hors de toute phase de jeu")
                           + f" : tir de l'autre équipe, ou phase {w[-1]} manquante")
    # 2. chaque but a sa phase avec le label « But EQ », et autant de labels que de buts
    for t in (eq, adv):
        B = [i for i in I if i['c'] == f'But {t}']
        L = [p for p in phases if f'But {t}' in p['lab']]
        for b in B:
            if not [p for p in L if p['eq'] == t and p['s'] - 1 <= b['s'] + 5 <= p['e'] + 6]:
                out.append(f"À corriger : « But {t} » à {_vid(b['s'])} (vidéo) sans phase {t} portant le label « But {t} »")
        if len(L) != len(B):
            out.append(f"À corriger : {len(B)} « But {t} » mais {len(L)} phases avec le label « But {t} »")
        # 3. passes décisives : jamais plus que de buts, et chacune collée à un but
        for p in [i for i in I if i['c'] == f'Passe Desicive {t}']:
            if not [b for b in B if abs(b['s'] - p['s']) < 2]:
                out.append(f"À corriger : « Passe Desicive {t} » à {_vid(p['s'])} (vidéo) sans but {t} au même moment")
    # 4. relance difficile loupée = aussi Passe Loupée de l'équipe ou Interception adverse
    for t, a in ((eq, adv), (adv, eq)):
        for r in [i for i in I if i['c'] == f'Relance Difficile Loupee {t}']:
            if not [i for i in I if i['c'] in (f'Passe Loupee {t}', f'Interception {a}') and abs(i['s'] - r['s']) <= 10]:
                out.append(f"À corriger : « Relance Difficile Loupee {t} » à {_vid(r['s'])} (vidéo) sans « Passe Loupee {t} » "
                           f"ni « Interception {a} » dans les 10 s")
    # 5. doubles clics (même tag deux fois en moins de 1 s)
    vus = sorted((i['c'], i['s']) for i in I)
    for (c1, s1), (c2, s2) in zip(vus, vus[1:]):
        if c1 == c2 and s2 - s1 < 1 and c1 != 'Sortie de Jeu':
            out.append(f"À vérifier : « {c1} » tagué deux fois à {_vid(s1)} (vidéo), double clic ?")
    # 6. tags sans équipe reconnue (faute de frappe dans un code)
    connus = {'Debut 1ere MT', 'Debut 2eme MT', 'Sortie de Jeu'}
    for c in sorted(set(codes) - connus):
        if c.split()[-1] not in (eq, adv):
            out.append(f"À vérifier : code « {c} » sans équipe {eq} ou {adv}, ignoré")
    # 7. feuille Nacsport = XML (même export)
    if xlsx_path:
        ws = openpyxl.load_workbook(xlsx_path, data_only=True).active
        compte = {}
        for c in codes:
            compte[norm(c)] = compte.get(norm(c), 0) + 1
        for r in ws.iter_rows(values_only=True):
            if not r or not isinstance(r[0], str):
                continue
            tot = next((v for v in reversed(r) if isinstance(v, (int, float))), None)
            c = norm(r[0])
            if tot is not None and compte.get(c, 0) != tot:
                out.append(f"À corriger : « {c} » {int(tot)} dans la feuille, {compte.get(c, 0)} dans le XML : réexporte les deux")
    # 8. temps de jeu effectif plausible par mi-temps (sert aux minutes des buts)
    R = EX.calc(xml_path, eq, adv)
    for k, v in R['brut'].items():
        if not 900 <= v <= 1500:
            out.append(f"À vérifier : jeu effectif {k.replace('mt', '')}e mi-temps = {_vid(v)} : minutes des buts peu fiables")
    return out
