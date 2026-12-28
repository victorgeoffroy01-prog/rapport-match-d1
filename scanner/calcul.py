"""
Recalcul à zéro depuis le XML Nacsport, écrit à partir des règles du projet et SANS importer le générateur.
Ne dépend que de la bibliothèque standard : si le générateur a un bug, ce module ne l'a pas hérité.

Règles (01_REFERENTIEL et décisions de Victor) :
- équipe d'un tag = dernier mot du code ; accents et espaces doublés ignorés.
- tirs = cadrés (buts compris) + hors cadre (poteau compris) + contrés.
- pertes de balle = perte de balle + ballon rendu + récupération de l'adversaire ;
  passes loupées = passe loupée + interception de l'adversaire.
- duels gagnés = duels offensifs gagnés + duels offensifs perdus par l'adversaire.
- fautes commises = fautes subies par l'adversaire.
- possessions = phases taguées (8 types) ; penalty et jet franc n'en sont pas.
- un tir appartient à la phase de son équipe qui chevauche [début du tag, début + 6 s] (la plus récente).
- moment d'une action = début du tag + 5 s ; minute = temps de jeu effectif (union des phases) recalé sur 20 min par mi-temps.
- origine d'un but = phase de l'équipe qui porte le descripteur « But EQ » ; passe décisive = tag Passe Décisive à 4 s près ;
  power play = descripteur « Power Play » sur cette phase.
"""
import unicodedata
import xml.etree.ElementTree as ET

TYPES = ['ATT 1-2-1', 'ATT 4-0', 'ATT', 'TRANS OFF', 'TOUCHE OFF', 'TOUCHE DEF', 'CORNER', 'COUP FRANC']
HORS = ['PENALTY', 'JET FRANC']
NOM_TYPE = {'ATT 1-2-1': 'Attaque placée 1-2-1', 'ATT 4-0': 'Attaque placée 4-0', 'ATT': 'Attaque placée (autre)',
            'TRANS OFF': 'Transition offensive', 'TOUCHE OFF': 'Touche offensive', 'TOUCHE DEF': 'Touche défensive',
            'CORNER': 'Corner', 'COUP FRANC': 'Coup franc', 'PENALTY': 'Penalty', 'JET FRANC': 'Jet franc'}
TIRS = ('TIR CADRE', 'TIR HC', 'TIR CONTRE', 'POTEAU', 'BUT')


def n(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode()
    return ' '.join(s.split()).upper()


def lire(xml, eq, adv):
    out = []
    for x in ET.parse(xml).getroot().find('ALL_INSTANCES'):
        c = n(x.findtext('code'))
        t = next((e for e in (n(eq), n(adv)) if c.endswith(' ' + e)), None)
        out.append(dict(id=int(x.findtext('ID')), s=float(x.findtext('start')), e=float(x.findtext('end')), c=c,
                        t=t, b=c[:-len(t) - 1] if t else c, lab=[n(l.findtext('text')) for l in x.findall('label')]))
    out.sort(key=lambda i: i['s'])
    return out


def _union(iv):
    tot, cur = 0.0, None
    for a, b in sorted(iv):
        if cur is None or a > cur[1]:
            if cur:
                tot += cur[1] - cur[0]
            cur = [a, b]
        else:
            cur[1] = max(cur[1], b)
    return tot + (cur[1] - cur[0] if cur else 0)


class Match:
    def __init__(self, xml, eq, adv, seule=None):
        self.eq, self.adv = n(eq), n(adv)
        self.I = I = lire(xml, eq, adv)
        self.seule = seule
        self.ph = [i for i in I if i['t'] and i['b'] in TYPES + HORS]
        d2 = next((i['s'] for i in I if i['c'].startswith('DEBUT 2')), None)
        fin = max(i['e'] for i in I)
        if seule:
            self.mt = [(0.0, fin + 1, 0 if seule == 1 else 20)]
        else:
            self.mt = [(0.0, d2, 0), (d2, fin + 1, 20)]
        self.brut = [_union([(max(p['s'], a), min(p['e'], b)) for p in self.ph if min(p['e'], b) > max(p['s'], a)])
                     for a, b, _ in self.mt]

    def autre(self, t):
        return self.adv if t == self.eq else self.eq

    def minute(self, v):
        k = next((k for k, (a, b, _) in enumerate(self.mt) if a <= v < b), len(self.mt) - 1)
        a, b, off = self.mt[k]
        jb = _union([(max(p['s'], a), min(p['e'], v)) for p in self.ph if min(p['e'], v) > max(p['s'], a)])
        return min(int(jb * 1200 / self.brut[k] / 60) + 1, 20) + off

    def nb(self, base, t):
        return sum(1 for i in self.I if i['t'] == t and i['b'] == base)

    def stats(self, t):
        a = self.autre(t)
        nb = self.nb
        s = dict(buts=nb('BUT', t), cadres=nb('TIR CADRE', t) + nb('BUT', t), hc=nb('TIR HC', t) + nb('POTEAU', t),
                 contres=nb('TIR CONTRE', t))
        s['tirs'] = s['cadres'] + s['hc'] + s['contres']
        s['pertes'] = nb('PERTE DE BALLE', t) + nb('BALLON RENDU', t) + nb('RECUPERATION', a)
        s['pl'] = nb('PASSE LOUPEE', t) + nb('INTERCEPTION', a)
        s['recup'], s['inter'] = nb('RECUPERATION', t), nb('INTERCEPTION', t)
        s['dog'], s['dot'] = nb('DUEL GAGNE OFF', t), nb('DUEL GAGNE OFF', t) + nb('DUEL PERDU OFF', t)
        s['ddg'], s['ddt'] = nb('DUEL PERDU OFF', a), nb('DUEL PERDU OFF', a) + nb('DUEL GAGNE OFF', a)
        s['duels_g'], s['duels_t'] = s['dog'] + s['ddg'], s['dot'] + s['ddt']
        s['fautes_commises'], s['fautes_subies'] = nb('FAUTE SUBIE', a), nb('FAUTE SUBIE', t)
        s['types'] = {ty: nb(ty, t) for ty in TYPES + HORS}
        s['corners'], s['cf'] = s['types']['CORNER'], s['types']['COUP FRANC']
        s['possessions'] = sum(s['types'][ty] for ty in TYPES)
        s['rf'], s['rdo'], s['rdl'] = nb('RELANCE FACILE REUSSI', t), nb('RELANCE DIFFICILE REUSSI', t), nb('RELANCE DIFFICILE LOUPEE', t)
        s['pd'] = nb('PASSE DESICIVE', t) + nb('PASSE DECISIVE', t)
        return s

    def phase_du_tir(self, i):
        c = [p for p in self.ph if p['t'] == i['t'] and p['s'] <= i['s'] + 6 and i['s'] <= p['e']]
        return max(c, key=lambda p: p['s']) if c else None

    def rendement(self, t):
        r = {ty: [0, 0, 0] for ty in TYPES + HORS}
        for p in self.ph:
            if p['t'] == t:
                r[p['b']][0] += 1
        hors = 0
        for i in self.I:
            if i['t'] == t and i['b'] in TIRS:
                p = self.phase_du_tir(i)
                if p:
                    r[p['b']][1] += 1
                    r[p['b']][2] += i['b'] == 'BUT'
                else:
                    hors += 1
        return r, hors

    def buts(self):
        out = []
        for i in self.I:
            if i['b'] == 'BUT' and i['t']:
                t, v = i['t'], i['s'] + 5
                ph = [p for p in self.ph if p['t'] == t and ('BUT ' + t) in p['lab'] and p['s'] - 1 <= v <= p['e'] + 6]
                ph = ph[-1] if ph else None
                pd = any(j['t'] == t and j['b'] in ('PASSE DESICIVE', 'PASSE DECISIVE') and abs(j['s'] - i['s']) <= 4 for j in self.I)
                out.append(dict(t=t, v=v, min=self.minute(v), ori=NOM_TYPE[ph['b']] if ph else None, pd=pd,
                                pp=bool(ph and 'POWER PLAY' in ph['lab']), gv=bool(ph and 'GARDIEN VOLANT' in ph['lab'])))
        sc = [0, 0]
        for b in out:
            sc[0 if b['t'] == self.eq else 1] += 1
            b['score'] = tuple(sc)
        return out

    def pp_gardien_sorti(self, but):
        """But encaissé par eq pendant que eq jouait en power play gardien sorti : dernière phase eq avant le but."""
        av = [p for p in self.ph if p['t'] == self.eq and p['s'] <= but['v']]
        return bool(av) and 'POWER PLAY' in av[-1]['lab'] and 'GARDIEN VOLANT' not in av[-1]['lab']

    def enchainements(self, t):
        a = self.autre(t)
        gains = [i['s'] for i in self.I if i['t'] == t and i['b'] in ('RECUPERATION', 'INTERCEPTION')]
        pertes = [i['s'] for i in self.I if (i['t'] == t and i['b'] in ('PERTE DE BALLE', 'BALLON RENDU', 'PASSE LOUPEE'))
                  or (i['t'] == a and i['b'] in ('RECUPERATION', 'INTERCEPTION'))]
        tirs = lambda e: [i['s'] for i in self.I if i['t'] == e and i['b'] in TIRS]
        suivis = lambda dep, T: sum(1 for d in dep if any(0 < x - d <= 10 for x in T))
        nb_tirs = lambda dep, T: sum(1 for x in T if any(0 < x - d <= 10 for d in dep))
        return dict(gains=len(gains), gains_suivis=suivis(gains, tirs(t)), tirs_apres_gain=nb_tirs(gains, tirs(t)),
                    pertes=len(pertes), pertes_suivies=suivis(pertes, tirs(a)), tirs_apres_perte=nb_tirs(pertes, tirs(a)))

    def tranches(self, t, buts_minutes):
        a = self.autre(t)
        tr = {k: [0] * 8 for k in ('tirs', 'buts', 'pertes')}
        for i in self.I:
            k = (self.minute(i['s'] + 5) - 1) // 5
            if i['t'] == t and i['b'] in TIRS:
                tr['tirs'][k] += 1
            if (i['t'] == t and i['b'] in ('PERTE DE BALLE', 'BALLON RENDU')) or (i['t'] == a and i['b'] == 'RECUPERATION'):
                tr['pertes'][k] += 1
        for m in buts_minutes:
            tr['buts'][min(7, (m - 1) // 5)] += 1
        return tr

    def temps_forts_test(self, buts_m=None):
        """Version sans positions (page « VERSION TEST ») : points par tranche de 2 min, dominations."""
        P = [(('TIR CADRE', 'BUT'), 3), (('TIR HC', 'POTEAU', 'TIR CONTRE'), 1.5), (('CORNER',), 1), (('COUP FRANC',), 1),
             (('TOUCHE OFF',), .5), (('TRANS OFF',), .5), (('RECUPERATION', 'INTERCEPTION'), .5), (('DUEL GAGNE OFF',), .25),
             (('FAUTE SUBIE',), .25)]
        PHASE = ('CORNER', 'COUP FRANC', 'TOUCHE OFF', 'TRANS OFF')
        val = {self.eq: [0.0] * 40, self.adv: [0.0] * 40}
        cnt = {self.eq: [0] * len(P), self.adv: [0] * len(P)}
        for i in self.I:
            if not i['t']:
                continue
            for k, (codes, p) in enumerate(P):
                if i['b'] in codes:
                    v = i['s'] if i['b'] in PHASE else i['s'] + 5
                    val[i['t']][self.minute(v) - 1] += p
                    cnt[i['t']][k] += 1
        D0 = 20 if self.seule == 2 else 0
        nt = 10 if self.seule else 20
        net = [sum(val[self.eq][D0 + 2 * k:D0 + 2 * k + 2]) - sum(val[self.adv][D0 + 2 * k:D0 + 2 * k + 2]) for k in range(nt)]
        return dict(cnt=cnt, poids=[p for _, p in P], dom_a=sum(1 for x in net if x > 1e-9), dom_b=sum(1 for x in net if x < -1e-9),
                    egal=sum(1 for x in net if abs(x) <= 1e-9), nt=nt)

    def zones(self, t):
        """Ballons perdus par t avec un descripteur de zone (« Zone 1 », « Z1 » ou « 1 ») : [z1, z2, z3], sans zone."""
        import re
        a = self.autre(t)
        z, sans = [0, 0, 0], 0
        for i in self.I:
            if (i['t'] == t and i['b'] in ('PERTE DE BALLE', 'BALLON RENDU', 'PASSE LOUPEE')) or \
               (i['t'] == a and i['b'] in ('RECUPERATION', 'INTERCEPTION')):
                k = next((int(m.group(1)) for l in i['lab'] for m in [re.fullmatch(r"(?:ZONE ?|Z)?([123])", l)] if m), None)
                if k:
                    z[k - 1] += 1
                else:
                    sans += 1
        return z, sans

    def possession_estimee(self):
        """Estimation simple (union des phases de chaque équipe), pour un écart grossier seulement."""
        u = {t: _union([(p['s'], p['e']) for p in self.ph if p['t'] == t and p['b'] in TYPES]) for t in (self.eq, self.adv)}
        tot = sum(u.values()) or 1
        return {t: 100 * v / tot for t, v in u.items()}
