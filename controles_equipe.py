"""Contrôles du rapport d'équipe sans joueurs. Même principe que le reste du générateur :
tout point « À corriger » bloque les téléchargements. Chaque alerte donne le temps vidéo (comme la timeline Nacsport)."""
import openpyxl
import equipe_xml as EX
from nacsport_xml import norm

ACTIONS = ('Tir', 'But', 'Poteau')


def _vid(t):
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def tout(xml_path, eq, adv, xlsx_path=None, seule_mt=None):
    I = EX.lire(xml_path)
    EX.EQ = (eq, adv)
    out = []
    codes = [i['c'] for i in I]
    attendus = ('Debut 1ere MT', 'Debut 2eme MT') if not seule_mt else ()
    if seule_mt and any(m in codes for m in ('Debut 1ere MT', 'Debut 2eme MT')):
        out.append("À corriger : XML déclaré sur une seule mi-temps mais il contient un tag « Debut ... MT »")
    for m in attendus:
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
    # 1 bis. un tir des deux équipes au même moment : une des deux attributions est fausse
    T = [(i['s'], i['c']) for i in I if i['c'].split()[0] in ACTIONS and i['c'].split()[-1] in (eq, adv)]
    for s1, c1 in T:
        for s2, c2 in T:
            if c1.split()[-1] == eq and c2.split()[-1] == adv and abs(s1 - s2) < 1:
                out.append(f"À corriger : « {c1} » et « {c2} » au même moment, à {_vid(s1)} (vidéo) : un des deux est en trop")
    # 1 ter. un but n'est jamais tagué en plus comme tir (tags exclusifs : cadrés = Tir Cadré + But)
    for b in [i for i in I if i['c'].split()[0] == 'But' and i['c'].split()[-1] in (eq, adv)]:
        t = b['c'].split()[-1]
        for i in I:
            w = i['c'].split()
            if w[0] in ('Tir', 'Poteau') and w[-1] == t and abs(i['s'] - b['s']) < 1:
                out.append(f"À corriger : « {b['c']} » et « {i['c']} » au même moment, à {_vid(b['s'])} (vidéo) : "
                           "un but ne se tague pas aussi en tir, sinon il compte deux fois")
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
    # 4 bis. faute subie -> la phase de jeu suivante est un coup franc (ou penalty, jet franc) de la même équipe,
    # sinon avantage ou tag oublié ; et tout coup franc vient d'une faute subie de la même équipe
    PH = sorted(phases, key=lambda p: p['s'])
    CFC = ('Coup Franc', 'Penalty', 'Jet Franc')
    lies = set()
    for f in [i for i in I if i['c'].startswith('Faute Subie ') and i['c'].split()[-1] in (eq, adv)]:
        t = f['c'].split()[-1]
        nxt = None
        for p in PH:                       # phases suivantes de la même équipe (jeu qui continue jusqu'au coup de sifflet)
            if p['s'] < f['s'] + 5 - 1:
                continue
            if p['eq'] != t:
                break
            if any(p['c'] == f'{k} {t}' for k in CFC):
                nxt = p
                break
        if nxt:
            lies.add(id(nxt))
        else:
            out.append(f"À vérifier : faute subie {t} à {_vid(f['s'])} (vidéo), la phase suivante n'est pas un coup franc {t} (avantage ou tag oublié)")
    for p in PH:
        if any(p['c'] == f"{k} {p['eq']}" for k in CFC) and id(p) not in lies:
            out.append(f"À vérifier : « {p['c']} » à {_vid(p['s'])} (vidéo) sans faute subie {p['eq']} juste avant")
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
    R = EX.calc(xml_path, eq, adv, seule_mt)
    for k, v in R['brut'].items():
        if not 900 <= v <= 1500:
            out.append(f"À vérifier : jeu effectif {k.replace('mt', '')}e mi-temps = {_vid(v)} : minutes des buts peu fiables")
    return out
