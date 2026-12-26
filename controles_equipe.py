"""Contrôles du rapport d'équipe sans joueurs. Même principe que le reste du générateur :
tout point « À corriger » bloque les téléchargements. Chaque alerte donne le temps vidéo (comme la timeline Nacsport)."""
import openpyxl
import controles_tags as CT
import equipe_xml as EX
import pages_match as P
from nacsport_xml import norm

ACTIONS = ('Tir', 'But', 'Poteau')


def _vid(t):
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def tout(xml_path, eq, adv, xlsx_path=None, seule_mt=None, buts_base=None):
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
    # contrôles des tags communs à tous les rapports (tir hors phase, tirs simultanés, but tagué en tir, passes, relances, descripteurs But)
    inst = sorted(P._instances(xml_path), key=lambda i: i['t'])
    out += [x.replace(' (ID ', ' (vidéo, ID ', 1) for x in CT.tout(inst, [eq, adv], buts_base, avec_joueurs=False)]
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
