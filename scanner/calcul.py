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
        px, py = x.findtext('pos_x'), x.findtext('pos_y')
        out.append(dict(id=int(x.findtext('ID')), s=float(x.findtext('start')), e=float(x.findtext('end')), c=c,
                        t=t, b=c[:-len(t) - 1] if t else c, lab=[n(l.findtext('text')) for l in x.findall('label')],
                        lab_t=[(n(l.findtext('text')), float(l.findtext('click_time') or 0)) for l in x.findall('label')],
                        px=float(px) if px else None, py=float(py) if py else None))
    out.sort(key=lambda i: i['s'])
    collectif(out, (n(eq), n(adv)))
    return out


def collectif(I, equipes):
    """Équipe suivie en collectif (méthode de Victor pour l'adversaire) : seuls ses buteurs ont un bouton joueur,
    posé sur ses tags But ou Passe décisive. La base buteurs fait foi pour eux : ces boutons sont retirés, l'équipe
    est lue comme une équipe non taguée (stats par les tags d'équipe). Un joueur est de l'équipe de ses relances,
    sinon de ses actions à lui ; le gardien qui subit un tir adverse reste donc de son équipe. Écrit sans le générateur."""
    import re
    BUT = ('BUT', 'PASSE DESICIVE', 'PASSE DECISIVE')
    PROPRES = ('TIR CADRE', 'TIR HC', 'TIR CONTRE', 'POTEAU', 'PERTE DE BALLE', 'BALLON RENDU', 'PASSE LOUPEE')
    gk, fait, vu = {}, {}, {}
    for i in I:
        if not i['t']:
            continue
        for l in i['lab']:
            if not re.fullmatch(r"\d+\. ?.+", l):
                continue
            vu.setdefault(l, set()).add((i['b'], i['t']))
            if i['b'].startswith('RELANCE'):
                gk.setdefault(l, i['t'])
            elif i['b'] in PROPRES:
                fait.setdefault(l, {}).setdefault(i['t'], 0)
                fait[l][i['t']] += 1

    def eq_de(l):
        if l in gk:
            return gk[l]
        if l in fait:
            return max(fait[l], key=fait[l].get)
        e = {t for b, t in vu[l] if b in BUT}
        return e.pop() if len(e) == 1 else None
    retire = set()
    for e in equipes:
        siens = [l for l in vu if eq_de(l) == e]
        if siens and all(all(t == e and b in BUT for b, t in vu[l]) for l in siens):
            retire |= set(siens)
    for i in I:
        i['lab'] = [l for l in i['lab'] if l not in retire]
        i['lab_t'] = [x for x in i['lab_t'] if x[0] not in retire]
    return retire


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
        if d2 is None:
            # pas de tag « Debut 2eme MT » : la pause = le plus grand trou sans aucun tag (au moins 5 min)
            ss = sorted(I, key=lambda i: i['s'])
            fin_ = 0.0
            trous = []
            for i in ss:
                if fin_ and i['s'] - fin_ >= 300:
                    trous.append((i['s'] - fin_, i['s']))
                fin_ = max(fin_, i['e'])
            d2 = max(trous)[1] if trous else None
            self.sans_debut_mt = True
        fin = max(i['e'] for i in I)
        if seule or d2 is None:
            self.mt = [(0.0, fin + 1, 0 if seule in (None, 1) else 20)]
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

    def tranches(self, t, buts_minutes, minute=None):
        a = self.autre(t)
        minute = minute or self.minute
        tr = {k: [0] * 8 for k in ('tirs', 'buts', 'pertes')}
        for i in self.I:
            k = min(7, (minute(i['s'] + 5) - 1) // 5)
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

    @staticmethod
    def joueurs_de(i):
        import re
        out = []
        for l in i['lab']:
            m = re.fullmatch(r"(\d+)\. ?(.+)", l)
            if m:
                out.append((int(m.group(1)), m.group(2).strip()))
        return out

    def zones_par_joueur(self, t):
        import re
        a = self.autre(t)
        out = {}
        for i in self.I:
            if (i['t'] == t and i['b'] in ('PERTE DE BALLE', 'BALLON RENDU', 'PASSE LOUPEE')) or \
               (i['t'] == a and i['b'] in ('RECUPERATION', 'INTERCEPTION')):
                k = next((int(m.group(1)) for l in i['lab'] for m in [re.fullmatch(r"(?:ZONE ?|Z)?([123])", l)] if m), None)
                j = self.joueur_de(i)
                if k and j:
                    out.setdefault(j[1], [0, 0, 0])[k - 1] += 1
        return out

    # -- joueurs (rapport club) : bouton « N. NOM » sur le tag
    @staticmethod
    def joueur_de(i):
        import re
        for l in i['lab']:
            m = re.fullmatch(r"(\d+)\. ?(.+)", l)
            if m:
                return int(m.group(1)), m.group(2).strip()
        return None

    PROPRES = ('TIR CADRE', 'TIR HC', 'TIR CONTRE', 'POTEAU', 'BUT', 'PERTE DE BALLE', 'BALLON RENDU', 'PASSE LOUPEE',
               'RELANCE FACILE REUSSI', 'RELANCE DIFFICILE REUSSI', 'RELANCE DIFFICILE LOUPEE', 'PASSE DESICIVE', 'PASSE DECISIVE')

    def equipe_des_joueurs(self):
        """Équipe de chaque joueur d'après ses actions à lui seul (tirs, pertes, passes loupées, relances, passes décisives) ;
        sans aucune, l'équipe des boutons de présence ; sinon l'équipe analysée. Renvoie aussi les cas partagés."""
        if hasattr(self, '_eqj'):
            return self._eqj
        from collections import Counter
        c = {}
        for i in self.I:
            j = self.joueur_de(i)
            if j and i['t'] and i['b'] in self.PROPRES:
                c.setdefault(j[1], Counter())[i['t']] += 1
        pres = set(self.presences())
        out, doute = {}, []
        for i in self.I:
            j = self.joueur_de(i)
            if not j or j[1] in out:
                continue
            k = c.get(j[1])
            if k:
                (e1, n1), *r = k.most_common()
                out[j[1]] = e1
                if r and r[0][1]:
                    doute.append(j[1])
            else:
                out[j[1]] = self.eq
        self._eqj = (out, doute)
        return self._eqj

    def joueurs(self, t, brut=False):
        """Stats par joueur de t, d'après le bouton joueur posé sur chaque tag (le sien, ou celui de l'adversaire
        quand le tag adverse porte notre joueur : ballon perdu, passe interceptée, duel défensif, faute commise, tir subi)."""
        a = self.autre(t)
        J = {}
        z = lambda: dict(num=None, buts=0, tirs=0, cadres=0, hc=0, contres=0, pertes=0, pl=0, recup=0, inter=0, dog=0, dot=0,
                         ddg=0, ddt=0, fs=0, fc=0, pd=0, rf=0, rdo=0, rdl=0, subis=0, enc=0, pb=0, pl_seules=0)
        eqj, _ = self.equipe_des_joueurs()
        for i in self.I:
            if i['t'] not in (t, a):
                continue
            for j in self.joueurs_de(i):
                if eqj.get(j[1]) != t:
                    continue
                s = J.setdefault(j[1], z())
                s['num'] = j[0]
                b, chez_nous = i['b'], i['t'] == t
                if chez_nous:
                    if b in TIRS:
                        s['tirs'] += 1
                    if b in ('TIR CADRE', 'BUT'):
                        s['cadres'] += 1
                    if b == 'BUT':
                        s['buts'] += 1
                    if b in ('TIR HC', 'POTEAU'):
                        s['hc'] += 1
                    if b == 'TIR CONTRE':
                        s['contres'] += 1
                    if b in ('PERTE DE BALLE', 'BALLON RENDU'):
                        s['pertes'] += 1
                        s['pb'] += b == 'PERTE DE BALLE'
                    if b == 'PASSE LOUPEE':
                        s['pl'] += 1
                        s['pl_seules'] += 1
                    if b == 'RECUPERATION':
                        s['recup'] += 1
                    if b == 'INTERCEPTION':
                        s['inter'] += 1
                    if b == 'DUEL GAGNE OFF':
                        s['dog'] += 1; s['dot'] += 1
                    if b == 'DUEL PERDU OFF':
                        s['dot'] += 1
                    if b == 'FAUTE SUBIE':
                        s['fs'] += 1
                    if b in ('PASSE DESICIVE', 'PASSE DECISIVE'):
                        s['pd'] += 1
                    if b == 'RELANCE FACILE REUSSI':
                        s['rf'] += 1
                    if b == 'RELANCE DIFFICILE REUSSI':
                        s['rdo'] += 1
                    if b == 'RELANCE DIFFICILE LOUPEE':
                        s['rdl'] += 1
                else:
                    if b == 'RECUPERATION':
                        s['pertes'] += 1
                    if b == 'INTERCEPTION':
                        s['pl'] += 1
                    if b == 'DUEL PERDU OFF':
                        s['ddg'] += 1; s['ddt'] += 1
                    if b == 'DUEL GAGNE OFF':
                        s['ddt'] += 1
                    if b == 'FAUTE SUBIE':
                        s['fc'] += 1
                    if not brut and b in ('TIR CADRE', 'BUT') and self.gk_sorti(i['s'] + 5, t):
                        if b == 'BUT':
                            continue          # but encaissé gardien sorti (power play) : ne compte pas pour lui
                        s['cadre_gk_sorti'] = s.get('cadre_gk_sorti', 0) + 1   # tir arrêté gardien sorti : compté, signalé
                    if b in ('TIR CADRE', 'BUT'):
                        s['subis'] += 1
                    if b == 'BUT':
                        s['enc'] += 1
        return J

    def gk_sorti(self, v, t=None):
        """Gardien de t (par défaut eq) sorti à l'instant v : 5 joueurs de champ de t sur le terrain (boutons de présence),
        ou dernière phase de t commencée avant v en « Power Play » sans « Gardien Volant »."""
        t = t or self.eq
        if not hasattr(self, '_gk_noms'):
            self._gk_noms = {}
        if t not in self._gk_noms:
            J = self.joueurs(t, brut=True)
            self._gk_noms[t] = {n for n, s in J.items() if s['subis'] or s['rf'] + s['rdo'] + s['rdl']}
        eqj, _ = self.equipe_des_joueurs()
        champ = [n for n in self.sur_le_terrain(v) if n not in self._gk_noms[t] and eqj.get(n, self.eq) == t]
        if len(champ) >= 5:
            return True
        av = [p for p in self.ph if p['t'] == t and p['s'] <= v]
        return bool(av) and 'POWER PLAY' in av[-1]['lab'] and 'GARDIEN VOLANT' not in av[-1]['lab']

    def presences(self):
        """Intervalles de présence sur le terrain : tags « N. NOM » sans équipe."""
        import re
        P = {}
        for i in self.I:
            m = re.fullmatch(r"(\d+)\. ?(.+)", i['c'])
            if m and not i['t']:
                P.setdefault(m.group(2).strip(), []).append((i['s'], i['e']))
        return P

    def sur_le_terrain(self, v):
        return sorted(n for n, iv in self.presences().items() if any(a <= v <= b for a, b in iv))

    def temps_de_jeu_estime(self):
        """Estimation indépendante : présence ∩ jeu brut (phases) x 1200 / jeu brut, par mi-temps, en secondes."""
        out = {}
        for nom, iv in self.presences().items():
            par = []
            for k, (a, b, _) in enumerate(self.mt):
                ph = [(max(p['s'], a), min(p['e'], b)) for p in self.ph if min(p['e'], b) > max(p['s'], a)]
                inter = []
                for x, y in iv:
                    for p, q in ph:
                        if min(y, q) > max(x, p):
                            inter.append((max(x, p), min(y, q)))
                par.append(_union(inter) * 1200 / self.brut[k] if self.brut[k] else 0)
            out[nom] = par
        return out

    # -- rapport Basic : chrono du match et positions
    def reperes_chrono(self):
        """Repères (temps vidéo, minute du chrono) : boutons « 02 », « 04 »... ou descripteurs du Debut de période."""
        d2 = next((i['s'] for i in self.I if i['c'].startswith('DEBUT 2')), None)
        R = []
        for i in self.I:
            if i['c'].strip().isdigit():
                m = int(i['c'])
                R.append((i['s'], m + 20 if d2 is not None and i['s'] >= d2 and m <= 20 else m))
            elif i['c'].startswith('DEBUT'):
                deux = i['c'].startswith('DEBUT 2')
                R.append((i['s'], 20 if deux else 0))
                for txt, ct in i['lab_t']:
                    if txt.isdigit():
                        m = int(txt)
                        R.append((ct, m + 20 if deux and m <= 20 else m))
        R.sort()
        return R if len(R) >= 3 else None

    def minute_chrono(self, v):
        R = self.reperes_chrono()
        if not R:
            return None
        if v <= R[0][0]:
            x = 0.0
        else:
            x = float(R[-1][1])
            for (t0, m0), (t1, m1) in zip(R, R[1:]):
                if t0 <= v <= t1:
                    x = float(m0) if m1 <= m0 else m0 + (m1 - m0) * (v - t0) / (t1 - t0)
                    break
        return max(1, min(40, int(x) + 1))

    def minute_basic(self, v):
        """Minute des pages Basic : chrono s'il est tagué, sinon temps de jeu effectif."""
        m = self.minute_chrono(v)
        return m if m is not None else self.minute(v)

    TERRAIN = dict(left=38, right=449, top=49, bottom=815)   # cadre du terrain dans l'export Nacsport (pixels)

    def positions(self):
        """Y (0 = son but, 40 = but adverse) de chaque tag positionné, dans le sens d'attaque de son équipe.
        Sens de chaque mi-temps : équipe dont les tirs sont en moyenne vers le bas de l'écran."""
        P = self.TERRAIN
        d1 = next((i['s'] for i in self.I if i['c'].startswith('DEBUT 1')), None)
        d2 = next((i['s'] for i in self.I if i['c'].startswith('DEBUT 2')), None)
        mt = lambda i: 0 if d1 is not None and i['s'] < d1 else (2 if d2 is not None and i['s'] >= d2 else 1)
        milieu = (P['top'] + P['bottom']) / 2
        bas = {}
        for k in (1, 2):
            moy = {}
            for e in (self.eq, self.adv):
                ys = [i['py'] for i in self.I if i['t'] == e and i['b'] in TIRS and i['py'] is not None and mt(i) == k]
                moy[e] = sum(ys) / len(ys) if ys else None
            a, b = self.eq, self.adv
            if moy[a] is None and moy[b] is None:
                bas[k] = (self.autre(bas[1]) if k == 2 and 1 in bas else None)
            elif moy[a] is not None and moy[b] is not None:
                bas[k] = a if moy[a] > moy[b] else b
            else:
                e = a if moy[a] is not None else b
                bas[k] = e if moy[e] > milieu else self.autre(e)
        out = {}
        for i in self.I:
            if i['py'] is None or not i['t'] or mt(i) == 0:
                continue
            v = (i['py'] - P['top']) / (P['bottom'] - P['top'])
            y = v * 40 if bas.get(mt(i)) == i['t'] else (1 - v) * 40
            out[i['id']] = min(40.0, max(0.0, y))
        return out

    def cartes(self, t):
        """Chiffres des 4 cartes du rapport Basic pour l'équipe t (règles des cartes : pertes adverses retournées)."""
        a = self.autre(t)
        Y = self.positions()
        d1 = next((i['s'] for i in self.I if i['c'].startswith('DEBUT 1')), None)
        I = [i for i in self.I if d1 is None or i['s'] >= d1]
        mine = lambda bs: [i for i in I if i['t'] == t and i['b'] in bs]
        y = lambda L: [Y.get(i['id']) for i in L]
        tirs = mine(TIRS)
        yt = y(tirs)
        gains = mine(('RECUPERATION', 'INTERCEPTION'))
        yg = [v for v in y(gains) if v is not None]
        pertes = mine(('PERTE DE BALLE', 'BALLON RENDU', 'PASSE LOUPEE'))
        adv_p = [i for i in I if i['t'] == a and i['b'] in ('RECUPERATION', 'INTERCEPTION')]
        yp = y(pertes) + [None if Y.get(i['id']) is None else 40 - Y[i['id']] for i in adv_p]
        ypp = [v for v in yp if v is not None]
        duels = mine(('DUEL GAGNE OFF', 'DUEL PERDU OFF'))
        retires = []           # chaque duel tagué est sur la carte (décision du 28/12)
        yd = y(duels)
        nb = lambda bs: sum(1 for i in I if i['t'] == t and i['b'] in bs)
        moy = lambda L: round(sum(L) / len(L)) if L else None
        return dict(
            tirs=len(tirs), cadres=nb(('TIR CADRE', 'BUT')), buts=nb(('BUT',)), contres=nb(('TIR CONTRE',)),
            hc=nb(('TIR HC', 'POTEAU')), dix=sum(1 for v in yt if v is not None and v >= 30),
            gains=len(gains), recup=nb(('RECUPERATION',)), inter=nb(('INTERCEPTION',)),
            camp_adv_g=sum(1 for v in yg if v >= 20), pos_g=len(yg), dernier_quart=sum(1 for v in yg if v >= 30), haut_g=moy(yg),
            perdus=len(yp), pb=nb(('PERTE DE BALLE', 'BALLON RENDU')) + sum(1 for i in adv_p if i['b'] == 'RECUPERATION'),
            br=nb(('BALLON RENDU',)), pl=nb(('PASSE LOUPEE',)) + sum(1 for i in adv_p if i['b'] == 'INTERCEPTION'),
            son_camp=sum(1 for v in ypp if v < 20), premier_quart=sum(1 for v in ypp if v < 10), haut_p=moy(ypp),
            dg=sum(1 for i in duels if i['b'] == 'DUEL GAGNE OFF'), dp=sum(1 for i in duels if i['b'] == 'DUEL PERDU OFF'),
            duels_retires=len(retires), fs=nb(('FAUTE SUBIE',)),
            camp_adv_d=sum(1 for v in yd if v is not None and v >= 20), haut_g_brut=(sum(yg) / len(yg)) if yg else None,
            haut_p_brut=(sum(ypp) / len(ypp)) if ypp else None)

    def momentum_basic(self):
        """Pression offensive par minute (0..39) de eq et adv, comme la page « Momentum » du Basic, recalculée :
        tir cadré (but compris) 3, +1 dans les 10 m, tir non cadré ou contré 1,5, ballon gagné dans le camp adverse 1,
        duel gagné et faute subie dans le camp adverse 0,5, corner et coup franc 1, touche off et transition 0,5.
        Minute = chrono du match (repères) ; renvoie None sans repère."""
        R = self.reperes_chrono()
        if not R:
            return None
        def mj(v):
            if v <= R[0][0]:
                return 0.0
            for (t0, m0), (t1, m1) in zip(R, R[1:]):
                if t0 <= v <= t1:
                    return float(m0) if m1 <= m0 else m0 + (m1 - m0) * (v - t0) / (t1 - t0)
            return float(R[-1][1])
        Y = self.positions()
        val = {self.eq: [0.0] * 40, self.adv: [0.0] * 40}
        poids_ph = {'CORNER': 1, 'COUP FRANC': 1, 'TOUCHE OFF': 0.5, 'TRANS OFF': 0.5}
        for i in self.I:
            if i['t'] not in val:
                continue
            k = min(39, int(mj(i['s'])))
            y = Y.get(i['id'])
            b, p = i['b'], 0
            if b in ('TIR CADRE', 'BUT'):
                p = 3 + (1 if y is not None and y >= 30 else 0)
            elif b in ('TIR CONTRE', 'TIR HC', 'POTEAU'):
                p = 1.5
            elif b in ('RECUPERATION', 'INTERCEPTION') and y is not None and y >= 20:
                p = 1
            elif b in ('DUEL GAGNE OFF', 'FAUTE SUBIE') and y is not None and y >= 20:
                p = 0.5
            elif b in poids_ph:
                p = poids_ph[b]
            val[i['t']][k] += p
        tr = {e: [v[2 * j] + v[2 * j + 1] for j in range(20)] for e, v in val.items()}
        return [a - b for a, b in zip(tr[self.eq], tr[self.adv])]

    def possession_estimee(self):
        """Estimation simple (union des phases de chaque équipe), pour un écart grossier seulement."""
        u = {t: _union([(p['s'], p['e']) for p in self.ph if p['t'] == t and p['b'] in TYPES]) for t in (self.eq, self.adv)}
        tot = sum(u.values()) or 1
        return {t: 100 * v / tot for t, v in u.items()}
