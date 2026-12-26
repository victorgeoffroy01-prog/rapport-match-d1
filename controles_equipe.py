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
    # 9. zones de perte : page absente si rien n'est tagué, ballon perdu sans zone si une partie l'est
    # par équipe : tout ou rien (une équipe peut ne pas être taguée, elle n'apparaît alors pas sur la page)
    from zones import ZONE
    places = 0
    for t, a in ((eq, adv), (adv, eq)):
        perdus = [i for i in I if i['c'] in {f'{c} {t}' for c in ('Perte de balle', 'Ballon Rendu', 'Passe Loupee')}
                  | {f'{c} {a}' for c in ('Recuperation', 'Interception')}]
        avec = [i for i in perdus if any(l and ZONE.match(l) for l in i['lab'])]
        places += len(avec)
        if avec and len(avec) < len(perdus):
            for i in [i for i in perdus if i not in avec][:15]:
                out.append(f"À corriger : ballon perdu par {t}, « {i['c']} » à {_vid(i['s'])} (vidéo) sans zone 1, 2 ou 3")
            if len(perdus) - len(avec) > 15:
                out.append(f"À corriger : {len(perdus) - len(avec) - 15} autres ballons perdus par {t} sans zone")
        elif perdus and not avec and t == eq:
            out.append(f"À vérifier : aucune zone 1, 2 ou 3 sur les {len(perdus)} ballons perdus par {t} : pas de page des zones de perte")
    # 9. chaque total du rapport retrouvé par un autre chemin
    out += coherence(R)
    return out


def coherence(R):
    """Second regard sur les chiffres du rapport d'équipe : chaque total se retrouve par un autre chemin."""
    out, eq, adv = [], R["eq"], R["adv"]
    S = R["S"]
    for t, o in ((eq, adv), (adv, eq)):
        s = S[t]
        if s["tirs"] != s["cadres"] + s["hc"] + s["contres"]:
            out.append(f"À corriger : {t}, {s['tirs']} tirs mais {s['cadres']} cadrés + {s['hc']} hors cadre + {s['contres']} contrés")
        if s["buts"] > s["cadres"]:
            out.append(f"À corriger : {t}, plus de buts ({s['buts']}) que de tirs cadrés ({s['cadres']})")
        nb = sum(1 for b in R["buts"] if b["t"] == t)
        if nb != s["buts"]:
            out.append(f"À corriger : {t}, {nb} buts dans la liste des buts, {s['buts']} au tableau")
        rd = R["rend"][t]
        for k, lib in ((0, "possessions"), (1, "tirs"), (2, "buts")):
            tot = sum(v[k] for p, v in rd.items() if not (k == 0 and p in ('Penalty', 'Jet Franc')))
            att = {0: s["poss"], 1: s["tirs"], 2: s["buts"]}[k]
            if tot != att:
                out.append(f"À corriger : {t}, {tot} {lib} dans le rendement par type de possession, {att} au total")
        if sum(v for p, v in s["types"].items() if p not in ('Penalty', 'Jet Franc')) != s["poss"]:
            out.append(f"À corriger : {t}, {sum(s['types'].values())} phases par type, {s['poss']} possessions")
        tr = R["tr"][t]
        if sum(tr["tirs"]) != s["tirs"] or sum(tr["buts"]) != s["buts"] or sum(tr["pertes"]) != s["pertes"]:
            out.append(f"À corriger : {t}, tranches de 5 min ({sum(tr['tirs'])} tirs, {sum(tr['buts'])} buts, {sum(tr['pertes'])} pertes) "
                       f"différentes du total ({s['tirs']}, {s['buts']}, {s['pertes']})")
        g, p = R["ench"][t]["gain"], R["ench"][t]["perte"]
        if g[0] != s["recup"] + s["inter"]:
            out.append(f"À corriger : {t}, enchaînements sur {g[0]} ballons gagnés, {s['recup'] + s['inter']} au tableau")
        if p[0] != s["pertes"] + s["pl"]:
            out.append(f"À corriger : {t}, enchaînements sur {p[0]} ballons perdus, {s['pertes'] + s['pl']} au tableau")
        if g[1] > S[t]["tirs"] or p[1] > S[o]["tirs"]:
            out.append(f"À corriger : {t}, plus de tirs après un ballon gagné ou perdu que de tirs")
        z = R["zones"][t]
        if sum(z) and sum(z) != s["pertes"] + s["pl"]:
            out.append(f"À vérifier : {t}, {sum(z)} ballons perdus placés en zone sur {s['pertes'] + s['pl']} (zone oubliée ?)")
        rf, rdo, rdl = s["rel"]
        if min(rf, rdo, rdl) < 0:
            out.append(f"À corriger : {t}, relances négatives")
    # score au fil du match : +1 à chaque but, et score final = tableau
    sc = (0, 0)
    for b in sorted(R["buts"], key=lambda b: b["v"]):
        sc = (sc[0] + (b["t"] == eq), sc[1] + (b["t"] == adv))
        if tuple(b["score"]) != sc:
            out.append(f"À corriger : but {b['t']} {b['min']}', score affiché {b['score'][0]}-{b['score'][1]} au lieu de {sc[0]}-{sc[1]}")
    if sc != (S[eq]["buts"], S[adv]["buts"]):
        out.append(f"À corriger : score final {sc[0]}-{sc[1]} au fil des buts, {S[eq]['buts']}-{S[adv]['buts']} au tableau")
    mins = [b["min"] for b in sorted(R["buts"], key=lambda b: b["v"])]
    lo, hi = {None: (1, 40), 1: (1, 20), 2: (21, 40)}[R.get("seule")]
    if mins != sorted(mins) or any(not lo <= m <= hi for m in mins):
        out.append(f"À corriger : minutes des buts hors de {lo}'-{hi}' ou dans le désordre ({', '.join(map(str, mins))})")
    pt = sum(R["poss"].values())
    if pt <= 0:
        out.append("À corriger : aucun temps de possession")
    return out
