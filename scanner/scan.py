"""
Scanner indépendant : relit le PDF fini, recalcule chaque stat à zéro depuis le XML (scanner.calcul)
et compare, nombre par nombre. Aucun code du générateur n'est utilisé.

Renvoie des messages « À corriger » (un nombre faux ou absent), « À vérifier » (non vérifiable automatiquement)
et un bilan de couverture : combien de nombres du PDF ont été vérifiés, lesquels ne l'ont pas été, page par page.
"""
import re
from collections import Counter

from . import calcul as K
from .lecture import entier, lire, num

COR, VER, OK = "À corriger : ", "À vérifier : ", "OK : "


class Scan:
    def __init__(self, pdf, xml, eq, adv, seule=None):
        self.M = K.Match(xml, eq, adv, seule)
        self.eq, self.adv = self.M.eq, self.M.adv
        self.A, self.B = self.M.stats(self.eq), self.M.stats(self.adv)
        self.pages = lire(pdf)
        self.out = []
        self.verifies = 0
        self.buts_xml = self.M.buts()
        self.minutes_pdf = None          # minutes des buts lues page des buts (référence des autres pages)
        self.min_eq = None               # les mêmes, par équipe : {équipe: [minutes]}

    # -- outils
    def cmp(self, p, ix, lu, attendu, quoi):
        """Compare un nombre lu (jeton ix) à la valeur recalculée."""
        p.marque(ix)
        self.verifies += 1
        if lu != attendu:
            self.out.append(f"{COR}page {p.k:02d}, {quoi} : le PDF dit {lu}, le XML donne {attendu}")
            return False
        return True

    def paire(self, p, lib, ka, kb, quoi, n=1, A=None, B=None):
        A, B = A or self.A, B or self.B
        i = p.cherche(lib, n)
        if i is None:
            self.out.append(f"{COR}page {p.k:02d}, « {lib} » introuvable")
            return
        p.marque(i)
        self.cmp(p, i - 1, entier(p.tok[i - 1]), A[ka] if isinstance(ka, str) else ka(A), f"{quoi} {self.eq}")
        self.cmp(p, i + 1, entier(p.tok[i + 1]), B[kb] if isinstance(kb, str) else kb(B), f"{quoi} {self.adv}")

    def suivants(self, p, lib, k, n=1):
        i, L = p.apres(lib, k, n)
        return [(i + 1 + j, t) for j, t in enumerate(L)] if i is not None else []

    # -- pages
    def entete(self, p):
        for i, t in enumerate(p.tok[:4]):
            m = re.search(r"(\d+)-(\d+)", t)
            if m and ' ' in t:
                p.marque(i)
                self.verifies += 1
                if (int(m.group(1)), int(m.group(2))) != (self.A['buts'], self.B['buts']):
                    self.out.append(f"{COR}page {p.k:02d}, score de l'en-tête {m.group(0)}, le XML donne {self.A['buts']}-{self.B['buts']}")
                return

    def couverture(self, p):
        for i, t in enumerate(p.tok):
            if re.fullmatch(r"\d+-\d+", t):
                a, b = map(int, t.split('-'))
                self.cmp(p, i, (a, b), (self.A['buts'], self.B['buts']), "score de la couverture")
                break
        res = 'VICTOIRE' if self.A['buts'] > self.B['buts'] else ('DÉFAITE' if self.A['buts'] < self.B['buts'] else 'MATCH NUL')
        lu = next((t.replace(' ', '') for t in p.tok if t.replace(' ', '') in ('VICTOIRE', 'DÉFAITE', 'MATCHNUL')), None)
        self.verifies += 1
        if lu != res.replace(' ', ''):
            self.out.append(f"{COR}page 01, résultat « {lu} », le score donne {res}")
        mins = []
        for i, t in enumerate(p.tok):
            for m in re.findall(r"(\d+)'", t):
                mins.append(int(m))
                p.marque(i)
        nb = re.search(r"(\d+) buts, détail page", ' '.join(p.tok))
        if nb:
            for i, t in enumerate(p.tok):
                if t.startswith(nb.group(1) + ' buts, détail'):
                    p.marque(i)
        attendu = sorted(b['min'] for b in self.buts_xml) if self.minutes_pdf is None else sorted(self.minutes_pdf)
        self.verifies += 1
        if sorted(mins) != attendu:
            self.out.append(f"{COR}page 01, minutes des buts {sorted(mins)}, attendu {attendu}")
        return mins

    def essentiel(self, p):
        for lib, k, quoi in (("BUTS", "buts", "buts"), ("TIRS", "tirs", "tirs"), ("TIRS CADRÉS", "cadres", "tirs cadrés"),
                             ("TIRS HORS CADRE", "hc", "tirs hors cadre"), ("TIRS CONTRÉS", "contres", "tirs contrés"),
                             ("POSSESSIONS", "possessions", "possessions"), ("DUELS GAGNÉS", "duels_g", "duels gagnés"),
                             ("PERTES DE BALLE", "pertes", "pertes de balle"), ("RÉCUPÉRATIONS", "recup", "récupérations"),
                             ("PASSES LOUPÉES", "pl", "passes loupées"), ("INTERCEPTIONS", "inter", "interceptions"),
                             ("FAUTES COMMISES", "fautes_commises", "fautes commises"), ("COUPS FRANCS", "cf", "coups francs"),
                             ("CORNERS", "corners", "corners")):
            self.paire(p, lib, k, k, quoi)
        # possession en %
        pc = [(i, t) for i, t in enumerate(p.tok) if re.fullmatch(r"\d+ %", t)]
        if len(pc) >= 2:
            a, b = entier(pc[0][1]), entier(pc[1][1])
            p.marque(pc[0][0], pc[1][0])
            self.verifies += 2
            if a + b != 100:
                self.out.append(f"{COR}page {p.k:02d}, possession {a} % + {b} % ≠ 100 %")
            self.poss_pct = (a, b)
        # bilan : « X libellé contre Y »
        LIB = {"tirs cadrés": "cadres", "tirs": "tirs", "buts": "buts", "corners": "corners", "coups francs": "cf",
               "récupérations": "recup", "interceptions": "inter", "pertes de balle": "pertes", "passes loupées": "pl",
               "fautes commises": "fautes_commises", "duels gagnés": "duels_g", "possessions": "possessions",
               "tirs hors cadre": "hc", "tirs contrés": "contres", "transitions offensives": lambda s: s['types']['TRANS OFF'],
               "touches offensives": lambda s: s['types']['TOUCHE OFF'], "fautes subies": "fautes_subies"}
        val = lambda s, k: s[k] if isinstance(k, str) else k(s)
        tout = set()
        for s in (self.A, self.B):
            tout |= {v for v in s.values() if isinstance(v, int)} | set(s['types'].values())
        for i, t in enumerate(p.tok):
            m = re.fullmatch(r"(\d+) (.+) contre (\d+)", t)
            if m:
                k = LIB.get(m.group(2).strip())
                p.marque(i)
                self.verifies += 1
                if k is None:
                    self.out.append(f"{VER}page {p.k:02d}, bilan « {t} » : libellé inconnu du scanner")
                elif (int(m.group(1)), int(m.group(3))) != (val(self.A, k), val(self.B, k)):
                    self.out.append(f"{COR}page {p.k:02d}, bilan « {t} » : le XML donne {val(self.A, k)} contre {val(self.B, k)}")
        # bilan en phrases libres : chaque nombre doit exister dans le calcul
        try:
            d = next(i for i, t in enumerate(p.tok) if t.upper() == "CE QUI A MARCHÉ")
            f = next(i for i, t in enumerate(p.tok) if t.startswith("@victorfutsalpro"))
        except StopIteration:
            return
        for i in range(d, f):
            if i in p.vus:
                continue
            for x in re.findall(r"(?<![\w'])(\d+)(?: ?%)?(?![\w'])", p.tok[i]):
                p.marque(i)
                self.verifies += 1
                if int(x) not in tout and not self._pct_connu(int(x)):
                    self.out.append(f"{VER}page {p.k:02d}, bilan « {p.tok[i]} » : {x} ne correspond à aucun chiffre recalculé")

    def _pct_connu(self, x):
        for s in (self.A, self.B):
            for a, b in (("cadres", "tirs"), ("buts", "tirs"), ("buts", "cadres"), ("duels_g", "duels_t")):
                if s[b] and round(100 * s[a] / s[b]) == x:
                    return True
        return False

    def buts_nc(self, p):
        """Page des buts du rapport d'équipe (tableau Min. / Score / But / Origine / Passe / Power play)."""
        i0 = next((i for i, t in enumerate(p.tok) if t == "POWER PLAY"), None)
        if i0 is None:
            return self.buts_club(p)
        xs = sorted(self.buts_xml, key=lambda b: b['v'])
        lus, i = [], i0 + 1
        while i + 5 < len(p.tok) and re.fullmatch(r"\d+'", p.tok[i]):
            lus.append((i, p.tok[i:i + 6]))
            i += 6
        self.verifies += 1
        if len(lus) != len(xs):
            self.out.append(f"{COR}page {p.k:02d}, {len(lus)} buts dans le tableau, le XML en a {len(xs)}")
        self.minutes_pdf = []
        for (ix, (mi, sc, eq, ori, pdx, ppx)), b in zip(lus, xs):
            p.marque(*range(ix, ix + 6))
            self.minutes_pdf.append(entier(mi))
            self.min_eq = self.min_eq or {self.eq: [], self.adv: []}
            self.min_eq[b['t']].append(entier(mi))
            q = f"but {mi} {sc}"
            self.verifies += 6
            if entier(mi) != b['min']:
                self.out.append(f"{COR}page {p.k:02d}, {q} : minute {mi}, le XML donne {b['min']}'")
            if tuple(map(int, sc.split('-'))) != b['score']:
                self.out.append(f"{COR}page {p.k:02d}, {q} : score, le XML donne {b['score'][0]}-{b['score'][1]}")
            if (b['t'] == self.eq) != (K.n(eq) == self.eq):
                self.out.append(f"{COR}page {p.k:02d}, {q} : équipe {eq}, le XML donne {b['t']}")
            if b['ori'] is None:
                self.out.append(f"{COR}page {p.k:02d}, {q} : aucune phase avec le descripteur « But {b['t']} » dans le XML")
            elif K.n(ori) != K.n(b['ori']).replace(' (AUTRE)', '') and K.n(ori) != K.n(b['ori']):
                self.out.append(f"{COR}page {p.k:02d}, {q} : origine « {ori} », le XML donne « {b['ori']} »")
            if (pdx == 'Avec passe') != b['pd']:
                self.out.append(f"{COR}page {p.k:02d}, {q} : « {pdx} », le XML {'a' if b['pd'] else 'n a pas de'} passe décisive")
            pp_x = b['pp'] or (b['t'] == self.adv and self.M.pp_gardien_sorti(b))
            if (ppx != '-') != pp_x:
                self.out.append(f"{COR}page {p.k:02d}, {q} : power play « {ppx} », le XML dit {'oui' if pp_x else 'non'}")
        self._frise(p, xs)
        self._origines(p, xs)

    def _frise(self, p, xs):
        try:
            d = next(i for i, t in enumerate(p.tok) if t.upper() == "LE SCORE AU FIL DU MATCH")
        except StopIteration:
            return
        sc = [(i, t) for i, t in enumerate(p.tok[d:], d) if re.fullmatch(r"\d+-\d+", t)]
        mins = [(i, t) for i, t in enumerate(p.tok[d:], d) if re.match(r"^\d+'", t)]
        p.marque(*[i for i, _ in sc])
        p.marque(*[i for i, t in mins])
        self.verifies += 1
        attendu = [f"{b['score'][0]}-{b['score'][1]}" for b in xs]
        if [t for _, t in sc] != attendu:
            self.out.append(f"{COR}page {p.k:02d}, frise du score {[t for _, t in sc]}, attendu {attendu}")

    def _origines(self, p, xs):
        try:
            d = next(i for i, t in enumerate(p.tok) if t.upper().startswith("D'OÙ VIENNENT"))
            f = next(i for i, t in enumerate(p.tok) if t.startswith("@victorfutsalpro"))
        except StopIteration:
            return
        txt = ' '.join(p.tok[d + 1:f])
        p.marque(*range(d, f))
        noms = sorted(set(K.NOM_TYPE.values()) | {"Attaque placée"}, key=len, reverse=True)
        lus, reste = [], txt
        for nom in noms:                      # le plus long d'abord : « Attaque placée 1-2-1 » avant « Attaque placée »
            for m in re.finditer(r"(\d+) " + re.escape(nom), reste):
                lus.append((m.group(1), nom))
            reste = re.sub(r"(\d+) " + re.escape(nom), " ", reste)
        att = Counter((b['t'], K.n(b['ori'] or '?')) for b in xs)
        tot_lu = sum(int(x) for x, _ in lus)
        self.verifies += 1
        if tot_lu != len(xs):
            self.out.append(f"{COR}page {p.k:02d}, origines des buts : {tot_lu} buts comptés, {len(xs)} dans le XML")
        for x, lib in lus:
            lib = K.n(lib).strip()
            if not any(K.n(o).startswith(lib) or lib.startswith(K.n(o)) for (_, o) in att):
                self.out.append(f"{VER}page {p.k:02d}, origine « {lib} » non retrouvée dans le XML")

    def buts_club(self, p):
        """Page des buts du rapport club : deux colonnes de cartes (marqués, encaissés), lues par position."""
        xs = sorted(self.buts_xml, key=lambda b: b['v'])
        fin_y = next((y for t, x, y in p.lignes if t.upper() == "LE SCORE AU FIL DU MATCH"), 10 ** 6)
        cartes = {0: [], 1: []}
        for t, x, y in sorted(p.lignes, key=lambda l: (l[2], l[1])):
            if y >= fin_y or y < 150:
                continue
            col = 0 if x < 300 else 1
            if re.fullmatch(r"\d+'", t) and x < 300 + col * 0 + (60 if col == 0 else 340):
                cartes[col].append([t])
            elif cartes[col]:
                cartes[col][-1].append(t)
        self.minutes_pdf = []
        joueur = lambda i: next((re.sub(r"^\d+\.\s*", "", l) for l in i['lab'] if re.match(r"^\d+\.", l)), None)
        for col, t, quoi in ((0, self.eq, "marqué"), (1, self.adv, "encaissé")):
            bx = [b for b in xs if b['t'] == t]
            self.verifies += 1
            if len(cartes[col]) != len(bx):
                self.out.append(f"{COR}page {p.k:02d}, {len(cartes[col])} buts {quoi}s affichés, le XML en a {len(bx)}")
            for c, b in zip(cartes[col], bx):
                mi = entier(c[0])
                sc = next((x for x in c if re.fullmatch(r"\d+-\d+", x)), None)
                nom = next((x for x in c[1:] if not re.fullmatch(r"\d+-\d+", x) and not x.startswith(('Passe de', 'Sans passe', 'Sur '))), None)
                pas = next((x for x in c if x.startswith(('Passe de', 'Sans passe'))), None)
                ori = next((x for x in c if x.startswith('Sur ')), None)
                q = f"but {quoi} {c[0]}"
                self.minutes_pdf.append(mi)
                self.min_eq = self.min_eq or {self.eq: [], self.adv: []}
                self.min_eq[t].append(mi)
                self.verifies += 4
                if sc and tuple(map(int, sc.split('-'))) != b['score']:
                    self.out.append(f"{COR}page {p.k:02d}, {q} : score {sc}, le XML donne {b['score'][0]}-{b['score'][1]}")
                if abs(mi - b['min']) > 2:
                    self.out.append(f"{VER}page {p.k:02d}, {q} : minute de la base {mi}', temps effectif du XML {b['min']}'")
                if (pas or '').startswith('Passe de') != b['pd']:
                    self.out.append(f"{COR}page {p.k:02d}, {q} : « {pas} », le XML {'a une' if b['pd'] else 'n a pas de'} passe décisive")
                if t == self.eq:
                    tag = next(i for i in self.M.I if i['b'] == 'BUT' and i['t'] == t and abs(i['s'] + 5 - b['v']) < 0.01)
                    jx = joueur(tag)
                    self.verifies += 1
                    if jx and nom and K.n(nom) != jx and not jx.startswith(K.n(nom)) and not K.n(nom).startswith(jx):
                        self.out.append(f"{COR}page {p.k:02d}, {q} : buteur {nom}, le XML dit {jx}")
                    if pas and pas.startswith('Passe de'):
                        pdt = [i for i in self.M.I if i['t'] == t and i['b'] in ('PASSE DESICIVE', 'PASSE DECISIVE') and abs(i['s'] - tag['s']) <= 4]
                        jp = joueur(pdt[0]) if pdt else None
                        nomp = K.n(pas[len('Passe de '):])
                        if jp and nomp != jp and not jp.startswith(nomp) and not nomp.startswith(jp):
                            self.out.append(f"{COR}page {p.k:02d}, {q} : passeur {nomp}, le XML dit {jp}")
                fam = {'ATTAQUE PLACEE': 'ATT', 'TRANSITION': 'TRANS OFF', 'CORNER': 'CORNER', 'COUP FRANC': 'COUP FRANC',
                       'JET FRANC': 'JET FRANC', 'PENALTY': 'PENALTY', 'TOUCHE': 'TOUCHE'}
                if ori and b['ori']:
                    o = K.n(ori[4:])
                    f_ = next((v for k_, v in fam.items() if o.startswith(k_)), None)
                    bx_ = K.n(next(k_ for k_, v in K.NOM_TYPE.items() if v == b['ori']))
                    if o.startswith('POWER PLAY'):
                        if not b['pp']:
                            self.out.append(f"{COR}page {p.k:02d}, {q} : « {ori} », pas de descripteur Power Play sur la phase du but")
                    elif f_ is None or not bx_.startswith(f_):
                        self.out.append(f"{COR}page {p.k:02d}, {q} : « {ori} » (base buteurs), la phase taguée du match analysé est « {b['ori']} »")
                elif not ori and b['ori']:
                    self.out.append(f"{VER}page {p.k:02d}, {q} : pas d'origine affichée, le XML donne « {b['ori']} »")
        for t, x, y in p.lignes:
            pass
        for i, t in enumerate(p.tok):
            if re.fullmatch(r"\d+'", t.split(' ')[0]) or re.fullmatch(r"\d+-\d+", t) or re.fullmatch(r"\d+'", t):
                p.marque(i)
            if re.match(r"BUTS (MARQUÉS|ENCAISSÉS) \((\d+)\)", t):
                p.marque(i)
        self._frise(p, xs)

    def tirs(self, p):
        for k, (e, s) in enumerate(((self.eq, self.A), (self.adv, self.B))):
            i = next((i for i, t in enumerate(p.tok) if re.fullmatch(r".+, \d+ tirs", t) and K.n(t.split(',')[0]) in (e,)), None)
            if i is None:
                i = [i for i, t in enumerate(p.tok) if re.fullmatch(r".+, \d+ tirs", t)][k:k + 1]
                i = i[0] if i else None
            if i is None:
                self.out.append(f"{COR}page {p.k:02d}, bloc des tirs {e} introuvable")
                continue
            self.cmp(p, i, int(re.search(r"(\d+) tirs", p.tok[i]).group(1)), s['tirs'], f"tirs {e}")
            m = re.fullmatch(r"(\d+) buts?, (\d+) % cadrés", p.tok[i + 1])
            if m:
                self.cmp(p, i + 1, (int(m.group(1)), int(m.group(2))), (s['buts'], round(100 * s['cadres'] / s['tirs']) if s['tirs'] else 0),
                         f"buts et % cadrés {e}")
            self.cmp(p, i + 2, entier(p.tok[i + 2]), s['cadres'], f"tirs cadrés {e}")
            j = next(j for j in range(i, len(p.tok)) if p.tok[j] == "Contrés")
            self.cmp(p, j + 1, entier(p.tok[j + 1]), s['hc'], f"tirs hors cadre {e}")
            self.cmp(p, j + 2, entier(p.tok[j + 2]), s['contres'], f"tirs contrés {e}")
        for lib, ka, kt in (("Duels offensifs gagnés", "dog", "dot"), ("Duels défensifs gagnés", "ddg", "ddt")):
            L = self.suivants(p, lib, 2)
            vals = []
            for ix, t in L:
                for a, b in re.findall(r"(\d+)/(\d+)", t):
                    vals.append((ix, (int(a), int(b))))
            for (ix, v), s, e in zip(vals[:2], (self.A, self.B), (self.eq, self.adv)):
                self.cmp(p, ix, v, (s[ka], s[kt]), f"{lib.lower()} {e}")
        L = self.suivants(p, "Total", 2, 1)
        if L and all(re.fullmatch(r"\d+ %", t) for _, t in L):
            for (ix, t), s, e in zip(L, (self.A, self.B), (self.eq, self.adv)):
                tot = self.A['duels_t']
                self.cmp(p, ix, entier(t), round(100 * s['duels_g'] / tot) if tot else 0, f"% de duels gagnés {e}")
        for lib, f in (("Pertes de balle", lambda s: s['pertes']), ("Passes loupées", lambda s: s['pl']),
                       ("Récupérations + interceptions", lambda s: s['recup'] + s['inter'])):
            for (ix, t), s, e in zip(self.suivants(p, lib, 2), (self.A, self.B), (self.eq, self.adv)):
                self.cmp(p, ix, entier(t), f(s), f"{lib.lower()} {e}")
        for ty in K.TYPES:
            for (ix, t), s, e in zip(self.suivants(p, K.NOM_TYPE[ty], 2), (self.A, self.B), (self.eq, self.adv)):
                self.cmp(p, ix, entier(t), s['types'][ty], f"possessions {K.NOM_TYPE[ty].lower()} {e}")
        L = [x for x in self.suivants(p, "Total", 2, 2)] or []
        for (ix, t), s, e in zip(L, (self.A, self.B), (self.eq, self.adv)):
            if num(t):
                self.cmp(p, ix, entier(t), s['possessions'], f"total des possessions {e}")

    def rendement(self, p):
        rA, hA = self.M.rendement(self.eq)
        rB, hB = self.M.rendement(self.adv)
        for ty in K.TYPES + K.HORS:
            lib = K.NOM_TYPE[ty] + (' (hors possessions)' if ty in K.HORS else '')
            L = self.suivants(p, lib, 6)
            if not L:
                if rA[ty][0] or rB[ty][0]:
                    self.out.append(f"{COR}page {p.k:02d}, ligne « {lib} » absente alors que le XML a {rA[ty][0]}-{rB[ty][0]} phases")
                continue
            for j, ((ix, t), v) in enumerate(zip(L, rA[ty] + rB[ty])):
                self.cmp(p, ix, entier(t), v, f"{lib} {('possessions', 'tirs', 'buts')[j % 3]} {self.eq if j < 3 else self.adv}")
        L = self.suivants(p, "Total", 6)
        att = [self.A['possessions'], sum(v[1] for v in rA.values()), sum(v[2] for v in rA.values()),
               self.B['possessions'], sum(v[1] for v in rB.values()), sum(v[2] for v in rB.values())]
        for (ix, t), v in zip(L, att):
            self.cmp(p, ix, entier(t), v, "ligne Total")
        if hA or hB:
            self.out.append(f"{COR}page {p.k:02d}, {hA + hB} tir(s) hors de toute phase de son équipe : absents du tableau")
        eA, eB = self.M.enchainements(self.eq), self.M.enchainements(self.adv)
        for i, t in enumerate(p.tok):
            if re.match(r"^tirs (de |d')", t) and 'ballon gagné' in ' '.join(p.tok[i:i + 2]):
                self._ench(p, i - 1, eA['gains_suivis'], eA['tirs_apres_gain'], "tirs après un ballon gagné")
            if re.match(r"^tirs (de |d')", t) and 'perdu' in ' '.join(p.tok[i:i + 3]):
                self._ench(p, i - 1, eA['pertes_suivies'], eA['tirs_apres_perte'], "tirs adverses après un ballon perdu")
            m = re.match(r"sur (\d+) récupérations et interceptions(?: \((\d+) pour)?", t)
            if m:
                self.cmp(p, i, int(m.group(1)), eA['gains'], "ballons gagnés des enchaînements")
                if m.group(2):
                    self._ench(p, i, eB['gains_suivis'], eB['tirs_apres_gain'], "tirs adverses après un ballon gagné", int(m.group(2)))
            m = re.match(r"sur (\d+) pertes et passes loupées", t)
            if m:
                self.cmp(p, i, int(m.group(1)), eA['pertes'], "ballons perdus des enchaînements")

    def _ench(self, p, ix, suivis, tirs, quoi, lu=None):
        lu = entier(p.tok[ix]) if lu is None else lu
        p.marque(ix)
        self.verifies += 1
        if lu == tirs:
            return
        if lu == suivis:
            self.out.append(f"{VER}page {p.k:02d}, {quoi} : le PDF dit {lu}, c'est le nombre de ballons suivis d'un tir ; "
                            f"le nombre de tirs est {tirs}. Le texte dit « tirs »")
        else:
            self.out.append(f"{COR}page {p.k:02d}, {quoi} : le PDF dit {lu}, le XML donne {tirs} tirs ({suivis} ballons suivis d'un tir)")

    def possession(self, p):
        pc = [(i, entier(t)) for i, t in enumerate(p.tok) if re.fullmatch(r"\d+ %", t)]
        p.marque(*[i for i, _ in pc])
        vals = [v for _, v in pc]
        self.verifies += len(vals)
        if len(vals) >= 2 and vals[0] + vals[1] != 100:
            self.out.append(f"{COR}page {p.k:02d}, possession {vals[0]} % + {vals[1]} % ≠ 100 %")
        if getattr(self, 'poss_pct', None) and tuple(vals[:2]) != self.poss_pct:
            self.out.append(f"{COR}page {p.k:02d}, possession {vals[:2]} différente de la page 02 {self.poss_pct}")
        est = self.M.possession_estimee()
        if vals and abs(vals[0] - est[self.eq]) > 6:
            self.out.append(f"{VER}page {p.k:02d}, possession {vals[0]} %, estimation simple du scanner {est[self.eq]:.0f} %")
        duree = 1200 if self.M.seule else 2400
        blocs = [(i, t) for i, t in enumerate(p.tok) if re.match(r"\d+ min \d{2} avec le ballon", t)]
        pos = [(i, t) for i, t in enumerate(p.tok) if re.match(r"\d+ possessions?, \d+ s en moyenne", t)]
        tot_s = 0
        for k, ((ib, tb), (ip, tp), s) in enumerate(zip(blocs, pos, (self.A, self.B))):
            mi, se = map(int, re.match(r"(\d+) min (\d{2})", tb).groups())
            sec = mi * 60 + se
            tot_s += sec
            n_, moy = map(int, re.match(r"(\d+) possessions?, (\d+) s", tp).groups())
            p.marque(ib, ip)
            self.cmp(p, ip, n_, s['possessions'], f"possessions page possession {(self.eq, self.adv)[k]}")
            self.verifies += 1
            if abs(moy - sec / n_) > 0.51:
                self.out.append(f"{COR}page {p.k:02d}, {moy} s en moyenne, {sec} s pour {n_} possessions donnent {sec / n_:.1f} s")
            if vals and abs(sec - vals[k] / 100 * duree) > 15:
                self.out.append(f"{COR}page {p.k:02d}, {tb} ne colle pas à {vals[k]} % de {duree // 60} min")
        if blocs and abs(tot_s - duree) > 2:
            self.out.append(f"{COR}page {p.k:02d}, temps avec le ballon {tot_s} s au total au lieu de {duree} s")
        for j in range(2, len(vals) - 1, 4):
            if vals[j] + vals[j + 1] != 100 and vals[j] + vals[j + 2] != 100:
                self.out.append(f"{COR}page {p.k:02d}, pourcentages par mi-temps {vals[j:j + 4]} incohérents")

    def temps_forts(self, p):
        test = any("VERSION TEST" in t for t in p.tok)
        tf = self.M.temps_forts_test()
        if test:
            for i, t in enumerate(p.tok):
                if t.startswith("tranches dominées par"):
                    qui = K.n(t.replace("tranches dominées par", ""))
                    att = tf['dom_a'] if qui in (K.n(p.tok[0].split(',')[0]), self.eq) or qui.startswith(K.n(p.tok[0].split(',')[0])) else tf['dom_b']
                    if i > 0 and num(p.tok[i - 1]):
                        self.cmp(p, i - 1, entier(p.tok[i - 1]), att, f"tranches dominées par {qui}")
                m = re.match(r"sur (\d+) tranches", t)
                if m:
                    self.cmp(p, i, int(m.group(1)), tf['nt'], "nombre de tranches")
                m = re.match(r"(\d+) à égalité", t)
                if m:
                    self.cmp(p, i, int(m.group(1)), tf['egal'], "tranches à égalité")
            LIB = ["Tir cadré (but compris)", "Tir hors cadre, poteau ou contré", "Corner", "Coup franc", "Touche offensive",
                   "Transition offensive", "Récupération ou interception", "Duel offensif gagné", "Faute subie"]
            for k, lib in enumerate(LIB):
                L = self.suivants(p, lib, 3, n=2 if lib in ("Corner", "Coup franc") and sum(1 for t in p.tok if t == lib) > 1 else 1)
                if len(L) == 3:
                    (i1, t1), (i2, t2), (i3, t3) = L
                    self.cmp(p, i1, float(t1.replace(',', '.')), tf['poids'][k], f"points « {lib} »")
                    self.cmp(p, i2, entier(t2), tf['cnt'][self.eq][k], f"« {lib} » {self.eq}")
                    self.cmp(p, i3, entier(t3), tf['cnt'][self.adv][k], f"« {lib} » {self.adv}")
        else:
            self.out.append(f"{VER}page {p.k:02d}, temps forts avec positions : barres non relues par le scanner (positions)")
        # minutes des buts sur le graphique = minutes de la page des buts
        mins = [entier(t) for i, t in enumerate(p.tok) if re.fullmatch(r"\d+'", t)]
        rep = set(range(0, 41, 4))
        buts_m = [m for m in mins if m not in rep] if self.minutes_pdf else []
        for i, t in enumerate(p.tok):
            if re.fullmatch(r"\d+'", t):
                p.marque(i)
        if self.minutes_pdf is not None:
            self.verifies += 1
            att = Counter(self.minutes_pdf)
            lu = Counter(mins)
            for m, c in att.items():
                if lu[m] < c:
                    self.out.append(f"{COR}page {p.k:02d}, but de la {m}e absent du graphique des temps forts")

    def tranches(self, p):
        bm = {self.eq: [], self.adv: []}
        if self.min_eq is not None:          # minutes de la page des buts (base buteurs pour un club)
            bm = {t: list(v) for t, v in self.min_eq.items()}
        else:
            for b in self.buts_xml:
                bm[b['t']].append(b['min'])
        tA, tB = self.M.tranches(self.eq, bm[self.eq]), self.M.tranches(self.adv, bm[self.adv])
        JJ = range(8) if not self.M.seule else (range(4) if self.M.seule == 1 else range(4, 8))
        for cle, lib in (("tirs", "TIRS PAR TRANCHE DE 5 MINUTES"), ("buts", "BUTS PAR TRANCHE DE 5 MINUTES"),
                         ("pertes", "PERTES DE BALLE PAR TRANCHE DE 5 MINUTES")):
            L = self.suivants(p, lib, 2 * len(JJ))
            att = [v for j in JJ for v in (tA[cle][j], tB[cle][j])]
            for k, ((ix, t), v) in enumerate(zip(L, att)):
                j = list(JJ)[k // 2]
                self.cmp(p, ix, entier(t), v, f"{cle} {j * 5 + 1}-{j * 5 + 5} {(self.eq, self.adv)[k % 2]}")
            for i, t in enumerate(p.tok):
                if re.fullmatch(r"\d+-\d+", t):
                    p.marque(i)

    def gardiens(self, p):
        pp = sum(1 for b in self.buts_xml if b['t'] == self.adv and not b['pp'] and self.M.pp_gardien_sorti(b))
        B, A = self.B, self.A
        arrets, cadres, buts = B['cadres'] - B['buts'], B['cadres'] - pp, B['buts'] - pp
        for i, t in enumerate(p.tok):
            m = re.fullmatch(r"(\d+)/(\d+)", t)
            nxt = p.tok[i + 1] if i + 1 < len(p.tok) else ''
            if m and nxt == 'arrêts':
                self.cmp(p, i, (int(m.group(1)), int(m.group(2))), (arrets, cadres), "arrêts / tirs cadrés subis")
            elif m and nxt.startswith('relances réussies'):
                self.cmp(p, i, (int(m.group(1)), int(m.group(2))), (A['rf'] + A['rdo'], A['rf'] + A['rdo'] + A['rdl']), "relances réussies")
            elif m and nxt.startswith('relances difficiles'):
                self.cmp(p, i, (int(m.group(1)), int(m.group(2))), (A['rdo'], A['rdo'] + A['rdl']), "relances difficiles réussies")
            elif re.fullmatch(r"\d+ %", t) and nxt.startswith("d'arrêts"):
                self.cmp(p, i, entier(t), round(100 * arrets / cadres) if cadres else None, "% d'arrêts")
            elif re.fullmatch(r"\d+ % de réussite", t):
                self.cmp(p, i, entier(t), round(100 * A['rdo'] / (A['rdo'] + A['rdl'])) if A['rdo'] + A['rdl'] else None, "% relances difficiles")
            elif num(t) and nxt.startswith('but') and 'encaissé' in nxt:
                self.cmp(p, i, entier(t), buts, "buts encaissés (gardiens)")
            elif num(t) and nxt.startswith('relances faciles'):
                self.cmp(p, i, entier(t), A['rf'], "relances faciles")
            m2 = re.match(r"\+ (\d+) en power play", t)
            if m2:
                self.cmp(p, i, int(m2.group(1)), pp, "buts encaissés en power play gardien sorti")
            m3 = re.match(r"(?:réussies, )?sur (\d+) relances réussies", t)
            if m3:
                self.cmp(p, i, int(m3.group(1)), A['rf'] + A['rdo'], "relances réussies (texte)")
        if pp == 0 and any(t.startswith('+ ') and 'power play' in t for t in p.tok):
            self.out.append(f"{COR}page {p.k:02d}, but en power play gardien sorti affiché, le XML n'en a pas")
        try:
            d = next(i for i, t in enumerate(p.tok) if t.upper() == "BUTS ENCAISSÉS PAR ORIGINE")
            f = next(i for i, t in enumerate(p.tok) if t.startswith("Chiffres de tous"))
            att = Counter(K.n(b['ori'] or '?') for b in self.buts_xml if b['t'] == self.adv)
            lus = Counter()
            for i in range(d + 1, f):
                m = re.match(r"(\d+) (.+)", p.tok[i])
                if m:
                    lus[K.n(m.group(2))] += int(m.group(1))
                    p.marque(i)
            self.verifies += 1
            if sum(lus.values()) != sum(att.values()) or any(not any(k.startswith(x) or x.startswith(k) for x in att) for k in lus):
                self.out.append(f"{COR}page {p.k:02d}, buts encaissés par origine {dict(lus)}, le XML donne {dict(att)}")
        except StopIteration:
            pass

    def zones(self, p):
        """Page des zones : rapport d'équipe (blocs par équipe). Rapport club (par joueur) : total et zones de l'équipe."""
        blocs = [(i, t) for i, t in enumerate(p.tok) if re.fullmatch(r".+, \d+ BALLONS? PERDUS? PLACÉS?", t)]
        if not blocs:
            m = next(((i, t) for i, t in enumerate(p.tok) if re.match(r"\d+ ballons perdus placés", t)), None)
            if m:
                z, _ = self.M.zones(self.eq)
                self.cmp(p, m[0], entier(m[1]), sum(z), f"ballons perdus placés {self.eq}")
            self.out.append(f"{VER}page {p.k:02d}, zones par joueur du rapport club : seul le total de l'équipe est relu")
            for i, t in enumerate(p.tok):
                if num(t):
                    p.marque(i)
            return
        for k, (i, t) in enumerate(blocs):
            qui = K.n(t.split(',')[0])
            e = self.eq if k == 0 else self.adv
            z, sans = self.M.zones(e)
            self.cmp(p, i, int(re.search(r", (\d+) BALLON", t).group(1)), sum(z), f"ballons perdus placés {qui}")
            if sum(z) == 0:
                self.out.append(f"{COR}page {p.k:02d}, bloc « {t} » affiché alors qu'aucune zone n'est taguée pour {qui}")
            if sum(z) and sans:
                self.out.append(f"{COR}page {p.k:02d}, {sans} ballon(s) perdu(s) par {qui} sans zone dans le XML")
            for zz in range(3):
                ix = i + 1 + zz * 3
                if ix + 1 < len(p.tok):
                    self.cmp(p, ix, entier(p.tok[ix]), z[zz], f"zone {zz + 1} {qui}")
                    self.cmp(p, ix + 1, entier(p.tok[ix + 1]), round(100 * z[zz] / sum(z)) if sum(z) else 0, f"% zone {zz + 1} {qui}")

    # -- lancement
    PAGES = [("Rapport de match", "couverture"), ("L'essentiel du match", "essentiel"), ("Les buts", "buts_nc"),
             ("Tirs, duels et possessions", "tirs"), ("Ce que donne chaque possession", "rendement"),
             ("Temps avec le ballon", "possession"), ("Les temps forts", "temps_forts"),
             ("Le match tranche par tranche", "tranches"), ("Les gardiens", "gardiens"),
             ("Ballons perdus : où sur le terrain", "zones")]

    def lancer(self):
        if any(t == "STATISTIQUES COLLECTIVES" for p in self.pages for t in p.tok[:3]):
            return [f"{VER}rapport Basic (site, Insta, EDF) : pas encore couvert par le scanner, rien n'a été vérifié",
                    f"{COR}0 nombre vérifié"]
        ordre = sorted(self.pages, key=lambda p: (0 if any(t == "Les buts" for t in p.tok[:6]) else 1, p.k))
        non = []
        for p in ordre:
            h = next((f for lib, f in self.PAGES if any(t.startswith(lib) for t in p.tok[:7])), None)
            if p.k == 1:
                h = "couverture"
            if h is None:
                non.append(p.k)
                continue
            if h != "couverture":
                self.entete(p)
            getattr(self, h)(p)
        restes = {p.k: p.restes() for p in self.pages if p.k not in non and p.restes()}
        for k, r in sorted(restes.items()):
            self.out.append(f"{VER}page {k:02d}, nombres non relus par le scanner : {', '.join(r[:12])}{'...' if len(r) > 12 else ''}")
        if non:
            self.out.append(f"{VER}pages non scannées (joueurs, temps de jeu, fiches, cartes) : {', '.join(f'{k:02d}' for k in non)}")
        cor = [m for m in self.out if m.startswith(COR)]
        self.out.append(f"{OK if not cor else COR}{self.verifies} nombres vérifiés contre le XML, {len(cor)} erreur(s)")
        return self.out


def scanner(pdf, xml, eq, adv, seule=None):
    return Scan(pdf, xml, eq, adv, seule).lancer()
