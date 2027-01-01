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
        self._pdf, self._xml_path = pdf, xml
        self.M = K.Match(xml, eq, adv, seule)
        self.eq, self.adv = self.M.eq, self.M.adv
        self.A, self.B = self.M.stats(self.eq), self.M.stats(self.adv)
        self.pages = lire(pdf)
        self.out = []
        self.verifies = 0
        self.buts_xml = self.M.buts()
        self.minutes_pdf = None          # minutes des buts lues page des buts (référence des autres pages)
        self.min_eq = None               # les mêmes, par équipe : {équipe: [minutes]}
        self.reg = {}                    # (sujet, clé) -> [(page, valeur)] : incohérences entre pages
        self._origines = {}
        self._csc = {}                   # buts contre son camp lus page des buts : {équipe: n}              # origine de chaque but lue page des buts (base buteurs) : {équipe: [origine]}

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
    def communs(self, p):
        """Sur toutes les pages : saison et journée identiques partout, années qui se suivent."""
        for i, t in enumerate(p.tok):
            m = re.search(r"Saison (\d{4})-(\d{4})", t)
            if m:
                self.verifies += 1
                if int(m.group(2)) != int(m.group(1)) + 1:
                    self.out.append(f"{COR}page {p.k:02d}, « Saison {m.group(1)}-{m.group(2)} » : les années ne se suivent pas")
                self.note(('saison',), p, m.group(0))
            for m in re.finditer(r"(?:JOURNÉE |- J)(\d+)\b", t.upper()):
                self.note(('journée',), p, int(m.group(1)))
                p.marque(i)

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
        pb = next((q.k for q in self.pages if any(t == "Les buts" for t in q.tok[:6])), None)
        for i, t in enumerate(p.tok):
            m = re.fullmatch(r"(\d+) buts?, détail page (\d+)", t)
            if m:
                self.cmp(p, i, int(m.group(1)), self.A['buts'], "buts sur la couverture")
                self.verifies += 1
                if int(m.group(2)) != pb:
                    self.out.append(f"{COR}page 01, « {t} » : les buts sont page {pb:02d}")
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

    def _courts(self):
        """Noms courts des deux équipes, lus dans l'en-tête « NC 9-3 U23 » (le score y est vérifié)."""
        for q in self.pages[1:]:
            for t in q.tok[:3]:
                m = re.fullmatch(r"(.+?) (\d+)-(\d+) (.+)", t)
                if m:
                    return m.group(1), m.group(4)
        return self.eq, self.adv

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
            court = self._courts()
            att_eq = court[0] if b['t'] == self.eq else court[1]
            if K.n(eq) != K.n(att_eq):
                self.out.append(f"{COR}page {p.k:02d}, {q} : équipe {eq}, le XML donne {att_eq}")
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
        # tableau (NC) : minute écrite juste après chaque score de la frise
        if self.minutes_pdf is not None and not getattr(self, '_cartes_buts', None):
            apres = []
            for i, t in sc:
                if i + 1 < len(p.tok) and re.fullmatch(r"\d+'", p.tok[i + 1]):
                    apres.append(entier(p.tok[i + 1]))
            self.verifies += 1
            if apres and apres != self.minutes_pdf:
                self.out.append(f"{COR}incohérence sur la page {p.k:02d}, minutes de la frise {', '.join(map(str, apres))} ; "
                                f"tableau {', '.join(map(str, self.minutes_pdf))}")
            reste = [t for i, t in mins if not any(i == j + 1 for j, _ in sc)]
            att_axe = (["20'", "30'", "40'"] if self.M.seule == 2 else ["0'", "10'", "20'"] if self.M.seule == 1 else ["0'", "40'"])
            self.verifies += 1
            if reste != att_axe:
                self.out.append(f"{COR}page {p.k:02d}, axe de la frise {', '.join(reste)} au lieu de {', '.join(att_axe)}")
        elif getattr(self, '_cartes_buts', None):
            reste = [t for i, t in mins if ' ' not in t]
            self.verifies += 1
            if reste != ["0'", "40'"]:
                self.out.append(f"{COR}page {p.k:02d}, axe de la frise {', '.join(reste)} au lieu de 0', 40'")
        # étiquettes de la frise (« 21' EL MESRAR ») contre les cartes des buts (minute et buteur)
        if getattr(self, '_cartes_buts', None):
            et = [t for _, t in mins if ' ' in t]
            if et:
                self.verifies += 1
                lus = sorted((entier(t), K.n(t.split(' ', 1)[1])) for t in et)
                cart = sorted((m, K.n(n or '')) for m, n in self._cartes_buts)
                if lus != cart:
                    self.out.append(f"{COR}incohérence sur la page {p.k:02d}, frise {', '.join(f'{m} {n}' for m, n in lus)} ; "
                                    f"cartes des buts {', '.join(f'{m} {n}' for m, n in cart)}")
            # minutes dans l'ordre du score
            ordre = [m for m, _ in sorted(self._cartes_sc, key=lambda x: sum(x[1]))]
            self.verifies += 1
            if ordre != sorted(ordre):
                self.out.append(f"{COR}page {p.k:02d}, minutes des buts dans le désordre par rapport au score : {', '.join(map(str, ordre))}")

    def _origines(self, p, xs):
        try:
            d = next(i for i, t in enumerate(p.tok) if t.upper().startswith("D'OÙ VIENNENT"))
            f = next(i for i, t in enumerate(p.tok) if t.startswith("@victorfutsalpro"))
        except StopIteration:
            return
        txt = ' '.join(p.tok[d + 1:f])
        p.marque(*range(d, f))
        # par équipe : bloc de l'équipe analysée puis bloc adverse, chacun annoncé par le nom de l'équipe
        court = self._courts()
        bloc = p.tok[d + 1:f]
        j2 = next((j for j, t in enumerate(bloc) if j > 0 and K.n(t) == K.n(court[1])), None)
        self.verifies += 1
        if bloc and K.n(bloc[0]) not in (K.n(court[0]), K.n(p.tok[0].split(',')[0])):
            self.out.append(f"{COR}page {p.k:02d}, origines : bloc « {bloc[0]} » au lieu de l'équipe analysée")
        nb_adv = sum(1 for b in xs if b['t'] == self.adv)
        if j2 is None and nb_adv:
            self.out.append(f"{COR}page {p.k:02d}, origines : bloc « {court[1]} » introuvable alors qu'il a marqué {nb_adv} but(s)")
        else:
            noms_o = sorted(set(K.NOM_TYPE.values()), key=len, reverse=True)
            for eq_, part in ((self.eq, bloc[1:j2] if j2 else bloc[1:]), (self.adv, bloc[j2 + 1:] if j2 else [])):
                tx = ' '.join(part)
                lu = Counter()
                for nom in noms_o:
                    for m in re.finditer(r"(\d+) " + re.escape(nom) + r"(?![\w-])", tx):
                        lu[K.n(nom)] += int(m.group(1))
                    tx = re.sub(r"(\d+) " + re.escape(nom) + r"(?![\w-])", " ", tx)
                att = Counter(K.n(b['ori'] or '?') for b in xs if b['t'] == eq_)
                self.verifies += 1
                if lu != att:
                    self.out.append(f"{COR}page {p.k:02d}, origines des buts {court[0] if eq_ == self.eq else court[1]} : "
                                    f"{dict(lu)} lu, {dict(att)} dans le XML")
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
        self._cartes_buts, self._cartes_sc = [], []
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
                ori = next((x for x in c if x.startswith(('Sur ', 'En power play'))), None)
                q = f"but {quoi} {c[0]}"
                self._cartes_buts.append((mi, nom))
                if sc:
                    self._cartes_sc.append((mi, tuple(map(int, sc.split('-')))))
                self.minutes_pdf.append(mi)
                self.min_eq = self.min_eq or {self.eq: [], self.adv: []}
                self.min_eq[t].append(mi)
                self.verifies += 4
                if sc and tuple(map(int, sc.split('-'))) != b['score']:
                    self.out.append(f"{COR}page {p.k:02d}, {q} : score {sc}, le XML donne {b['score'][0]}-{b['score'][1]}")
                # minute : la base buteurs fait foi (pas de comparaison au temps du XML)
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
                # origine : celle de la base buteurs fait foi (décision de Victor), elle n'est pas comparée à la phase taguée
                if nom and K.n(nom) == 'CSC':
                    self._csc[t] = self._csc.get(t, 0) + 1
                self._origines.setdefault(t, []).append(K.n(re.sub(r"^(Sur|En) ", "", ori)) if ori else None)
                if not ori:
                    self.out.append(f"{VER}page {p.k:02d}, {q} : pas d'origine affichée (à remplir dans la base buteurs)")
        for t, x, y in p.lignes:
            pass
        for i, t in enumerate(p.tok):
            if re.fullmatch(r"\d+'", t.split(' ')[0]) or re.fullmatch(r"\d+-\d+", t) or re.fullmatch(r"\d+'", t):
                p.marque(i)
            m = re.match(r"BUTS (MARQUÉS|ENCAISSÉS) \((\d+)\)", t)
            if m:
                self.cmp(p, i, int(m.group(2)), self.A['buts'] if m.group(1) == 'MARQUÉS' else self.B['buts'], f"buts {m.group(1).lower()}")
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
            if moy != round(sec / n_):
                self.out.append(f"{COR}page {p.k:02d}, {moy} s en moyenne, {sec} s pour {n_} possessions donnent {sec / n_:.1f} s")
            if vals and round(sec / duree * 100) != vals[k]:
                self.out.append(f"{COR}page {p.k:02d}, {tb} ne donne pas {vals[k]} % de {duree // 60} min ({sec / duree * 100:.1f} %)")
        if blocs and tot_s != duree:
            self.out.append(f"{COR}page {p.k:02d}, temps avec le ballon {tot_s} s au total au lieu de {duree} s")
        if len(vals) == 12:
            # match (a, b, rappel a, rappel b), puis chaque mi-temps (a, b, rappel a, rappel b)
            for j, quoi in ((0, "match"), (4, "1re mi-temps"), (8, "2e mi-temps")):
                v = vals[j:j + 4]
                if v[0] + v[1] != 100 or v[2] != v[0] or v[3] != v[1]:
                    self.out.append(f"{COR}page {p.k:02d}, possession {quoi} {v} : a + b ≠ 100 ou chiffre répété différent")
            if abs(vals[0] - (vals[4] + vals[8]) / 2) > 1:
                self.out.append(f"{COR}page {p.k:02d}, possession du match {vals[0]} % loin de la moyenne des mi-temps "
                                f"({vals[4]} % et {vals[8]} %)")
        else:
            for j in range(2, len(vals) - 1, 4):
                if vals[j] + vals[j + 1] != 100 and vals[j] + vals[j + 2] != 100:
                    self.out.append(f"{COR}page {p.k:02d}, pourcentages par mi-temps {vals[j:j + 4]} incohérents")

    def temps_forts(self, p):
        test = any("VERSION TEST" in t for t in p.tok)
        mm = [(i, t) for i, t in enumerate(p.tok) if re.fullmatch(r"\d+'", t)]
        if mm:
            fin = 20 if self.M.seule else 40
            axe = [f"{m}'" for m in (range(0, 41, 4) if not self.M.seule else range(20 * (self.M.seule - 1), 20 * self.M.seule + 1, 4))]
            ax0 = len(mm) - len(axe) if len(mm) >= len(axe) else None
            if ax0 is not None:
                lus = [t for _, t in mm[ax0:]]
                p.marque(*[i for i, _ in mm[ax0:]])
                self.verifies += 1
                if axe and lus != axe:
                    self.out.append(f"{COR}page {p.k:02d}, axe des minutes {', '.join(lus)} au lieu de {', '.join(axe)}")
                bm = [entier(t) for _, t in mm[:ax0]]
                p.marque(*[i for i, _ in mm[:ax0]])
                ref = sorted(self.minutes_pdf) if self.minutes_pdf is not None else sorted(b['min'] for b in self.buts_xml)
                self.verifies += 1
                if sorted(bm) != ref:
                    self.out.append(f"{COR}incohérence entre pages, minutes des buts page {p.k:02d} : {', '.join(map(str, bm))}, "
                                    f"page des buts {', '.join(map(str, ref))}")
        tf = self.M.temps_forts_test()
        if test:
            for i, t in enumerate(p.tok):
                if t.startswith("tranches dominées par"):
                    qui = K.n(t.replace("tranches dominées par", ""))
                    att = tf['dom_a'] if qui in (K.n(p.tok[0].split(',')[0]), self.eq) or qui.startswith(K.n(p.tok[0].split(',')[0])) else tf['dom_b']
                    if i > 0 and num(p.tok[i - 1]):
                        self.cmp(p, i - 1, entier(p.tok[i - 1]), att, f"tranches dominées par {qui}")
                m = re.match(r"sur (\d+) tranches", t)
                if m and not re.fullmatch(r"sur \d+ tranches de 2 minutes", t):
                    self.out.append(f"{COR}page {p.k:02d}, « {t} » : les tranches font 2 minutes")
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
        axe = [f"{j * 5 + 1}-{j * 5 + 5}" for j in JJ]
        i = 0
        while i < len(p.tok):
            if re.fullmatch(r"\d+-\d+", p.tok[i]) and i > 2:
                lus = p.tok[i:i + len(axe)]
                p.marque(*range(i, i + len(axe)))
                self.verifies += 1
                if lus != axe:
                    self.out.append(f"{COR}page {p.k:02d}, axe des tranches {', '.join(lus)} au lieu de {', '.join(axe)}")
                i += len(axe)
            else:
                i += 1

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
            m3 = re.match(r"(?:réussies, )?sur (\d+) relances", t)
            if m3:
                self.cmp(p, i, int(m3.group(1)), A['rf'] + A['rdo'], "relances réussies (texte)")
        if pp == 0 and any(t.startswith('+ ') and 'power play' in t for t in p.tok):
            self.out.append(f"{COR}page {p.k:02d}, but en power play gardien sorti affiché, le XML n'en a pas")
        try:
            d = next(i for i, t in enumerate(p.tok) if t.upper() == "BUTS ENCAISSÉS PAR ORIGINE")
            f = next(i for i, t in enumerate(p.tok) if t.startswith("Chiffres de tous"))
            # buts encaissés par origine : mêmes origines (base buteurs) que la page des buts
            base_o = [o for o in getattr(self, '_origines', {}).get(self.adv, []) if o]
            att = Counter(base_o) if base_o else Counter(K.n(b['ori'] or '?') for b in self.buts_xml if b['t'] == self.adv)
            lus = Counter()
            for i in range(d + 1, f):
                m = re.match(r"(\d+) (.+)", p.tok[i])
                if m:
                    lus[K.n(m.group(2))] += int(m.group(1))
                    p.marque(i)
            self.verifies += 1
            if sum(lus.values()) != sum(att.values()) or any(not any(k.startswith(x) or x.startswith(k) for x in att) for k in lus):
                self.out.append(f"{COR}page {p.k:02d}, buts encaissés par origine {dict(lus)}, la page des buts donne {dict(att)}")
        except StopIteration:
            pass

    def coherence(self):
        """Incohérences entre pages : une même donnée lue sur deux pages doit avoir la même valeur."""
        groupes = {}
        for cle, L in self.reg.items():
            if cle[0] in ('sur le terrain',):
                continue
            vals = {v for _, v in L}
            self.verifies += len(L) > 1
            if len(vals) > 1:
                det = ', '.join(f"page {k:02d} : {v if not isinstance(v, int) or cle[0] != 'tdj' else f'{v // 60:02d}:{v % 60:02d}'}" for k, v in L)
                self.out.append(f"{COR}incohérence entre pages, {' '.join(str(c) for c in cle)} : {det}")
        # sur le terrain (page des buts) contre la ligne « Sur le terrain » de chaque fiche
        for (_, nom), L in [(k, v) for k, v in self.reg.items() if k[0] == 'terrain fiche']:
            mq = len(self.reg.get(('sur le terrain', nom, 'marqués'), []))
            en = len(self.reg.get(('sur le terrain', nom, 'encaissés'), []))
            if any(c[0] == 'sur le terrain' for c in self.reg):
                self.verifies += 1
                if L[0][1] != (mq, en):
                    self.out.append(f"{COR}incohérence entre pages, {nom} : fiche page {L[0][0]:02d} sur le terrain {L[0][1][0]} marqués / "
                                    f"{L[0][1][1]} encaissés, la page « Sur le terrain » en compte {mq} / {en}")
        # tableau « Les joueurs » : somme des joueurs contre le total de l'équipe (page 02)
        if getattr(self, '_table', None):
            J = self._jj
            for lib, k in (('buts', 'buts'), ('tirs', 'tirs'), ('cadrés', 'cadres')):
                s_pdf = sum(v.get(lib, 0) for v in self._table.values() if isinstance(v.get(lib), int))
                s_pdf += sum(J[g][k] for g in self._gk)
                self.verifies += 1
                csc = self._csc.get(self.eq, 0)      # but CSC : compté pour l'équipe, chez aucun joueur (pas de bouton)
                if s_pdf + csc == self.A[k] and self.A[k] - sum(x[k] for x in J.values()) == csc:
                    continue
                if s_pdf != self.A[k]:
                    sans = self.A[k] - sum(x[k] for x in J.values())
                    msg = (f"{sans} action(s) sans bouton joueur dans le XML" if sans else "écart à expliquer")
                    self.out.append(f"{VER if sans == self.A[k] - s_pdf else COR}incohérence entre pages, {lib} : "
                                    f"{s_pdf} en additionnant les joueurs, {self.A[k]} pour l'équipe page 02 ({msg})")

    def zones(self, p):
        if any(t == "PAR JOUEUR" for t in p.tok):
            return self.zones_club(p)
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

    # -- pages joueurs du rapport club
    def _J(self):
        if not hasattr(self, '_jj'):
            self._jj = self.M.joueurs(self.eq)
            self._pres = self.M.presences()
            self._tdj = self.M.temps_de_jeu_estime()
            gk = [n for n, s in self._jj.items() if s['subis'] or s['rf'] + s['rdo'] + s['rdl']]
            self._gk = set(gk)
            self._signales = set()
            self._table = {}
            for n_ in self._gk:
                c_ = self._jj[n_].get('cadre_gk_sorti', 0)
                if c_:
                    self.out.append(f"{VER}{c_} tir(s) cadré(s) adverse(s) sans but alors que le gardien était sorti (power play), "
                                    f"comptés comme arrêts de {n_} : à vérifier à la vidéo")
        return self._jj

    def _nom(self, t):
        """Nom de joueur reconnu dans un jeton (« 24 HAMMAD », « MARTINS GB », « Ibrahim »...)."""
        J = self._J()
        u = K.n(t)
        u = re.sub(r"^\d+ ", "", u)
        u = re.sub(r" GB$", "", u)
        if u in J:
            return u
        return next((n for n in J if u and (n == u or n.startswith(u + ' ') or u.startswith(n + ' '))), None)

    def _par_num(self, p, num, nom_lu):
        """Joueur d'après son numéro (le nom du PDF vient de la compo et peut s'écrire autrement que dans le XML)."""
        J = self._J()
        x = self._nom(nom_lu)
        if x:
            return x
        c = [n for n, s in J.items() if str(s['num']) == str(num)]
        if len(c) == 1:
            if (p.k, c[0]) not in self._signales:
                self._signales.add((p.k, c[0]))
                self.out.append(f"{VER}page {p.k:02d}, n°{num} écrit « {nom_lu} » dans le PDF et « {c[0]} » dans le XML : "
                                "même joueur ? (orthographe à aligner dans la compo ou le bouton Nacsport)")
            return c[0]
        return None

    def _gk_principal(self):
        J = self._J()
        return max(self._gk, key=lambda n: (J[n]['subis'], J[n]['rf'] + J[n]['rdo'])) if self._gk else None

    def _enc_gk_sorti(self):
        return sum(1 for b in self.buts_xml if b['t'] == self.adv and self.M.gk_sorti(b['v']))

    def _dernier_gk(self, v):
        av = [i for i in self.M.I if i['s'] <= v and (j := self.M.joueur_de(i)) and j[1] in self._gk]
        return self.M.joueur_de(av[-1])[1] if av else '?'

    def note(self, cle, p, val):
        self.reg.setdefault(cle, []).append((p.k, val))

    def terrain(self, p):
        """Sur le terrain au moment des buts : gardien et joueurs de champ, recalculés depuis les boutons de présence."""
        self._J()
        xs = sorted(self.buts_xml, key=lambda b: b['v'])
        rows = [i for i, t in enumerate(p.tok) if re.fullmatch(r"\d+'", t) and i + 4 < len(p.tok) and p.tok[i + 2] in ('Marqué', 'Encaissé')]
        self.verifies += 1
        if len(rows) != len(xs):
            self.out.append(f"{COR}page {p.k:02d}, {len(rows)} buts sur la page, le XML en a {len(xs)}")
        mins = [entier(p.tok[i]) for i in rows]
        self.verifies += 1
        if self.minutes_pdf is not None and sorted(mins) != sorted(self.minutes_pdf):
            self.out.append(f"{COR}incohérence entre pages, minutes des buts : page {p.k:02d} {', '.join(map(str, mins))}, "
                            f"page des buts {', '.join(map(str, sorted(self.minutes_pdf)))}")
        for i, b in zip(rows, xs):
            mi, sc, mq, gk, champ = p.tok[i:i + 5]
            p.marque(*range(i, i + 5))
            q = f"but {mi} {sc}"
            self.note(('minute but', b['score']), p, entier(mi))
            self.verifies += 3
            if tuple(map(int, sc.split('-'))) != b['score']:
                self.out.append(f"{COR}page {p.k:02d}, {q} : score, le XML donne {b['score'][0]}-{b['score'][1]}")
            if (mq == 'Marqué') != (b['t'] == self.eq):
                self.out.append(f"{COR}page {p.k:02d}, {q} : « {mq} », le XML dit le contraire")
            lus_gk = 'POWER PLAY' if K.n(gk) == 'POWER PLAY' else (self._nom(gk) or K.n(gk))
            lus_ch = sorted(self._nom(x) or K.n(x) for x in champ.split(',') if x.strip())
            att = []
            for v in (b['v'] - 5, b['v']):
                pres = self.M.sur_le_terrain(v)
                ch = sorted(n for n in pres if n not in self._gk)
                g = [n for n in pres if n in self._gk]
                if self.M.gk_sorti(v):
                    g = 'POWER PLAY'
                elif g:
                    g = g[0]
                elif len(self._gk) == 1:
                    g = next(iter(self._gk))
                else:
                    g = self._dernier_gk(v)
                att.append((g, ch))
            if (lus_gk, lus_ch) not in att:
                g, ch = att[0]
                self.out.append(f"{COR}page {p.k:02d}, {q} : sur le terrain {lus_gk}, {', '.join(lus_ch)} ; "
                                f"d'après le XML {g}, {', '.join(ch)}")
            lus = lus_ch + ([lus_gk] if lus_gk != 'POWER PLAY' else [])
            for nm in lus:
                self.note(('sur le terrain', nm, 'marqués' if mq == 'Marqué' else 'encaissés'), p, 1)

    def temps_de_jeu(self, p):
        self._J()
        for lib in ("1RE MT", "2E MT", "TOTAL"):
            self.verifies += 1
            if lib not in p.tok:
                self.out.append(f"{COR}page {p.k:02d}, en-tête « {lib} » absent du tableau du temps de jeu")
        rows = []
        for i, t in enumerate(p.tok):
            if re.fullmatch(r"\d+", t) and i + 4 < len(p.tok) and all(re.fullmatch(r"\d{2}:\d{2}", x) for x in p.tok[i + 2:i + 5]):
                rows.append(i)
        tot = [0, 0]
        sec = lambda x: int(x[:2]) * 60 + int(x[3:])
        for i in rows:
            nom = self._nom(p.tok[i + 1]) or self._par_num(p, p.tok[i], p.tok[i + 1]) or K.n(p.tok[i + 1])
            self.verifies += 1
            if nom in self._jj and int(p.tok[i]) != self._jj[nom]['num']:
                self.out.append(f"{COR}page {p.k:02d}, temps de jeu {nom} n°{p.tok[i]}, le XML donne n°{self._jj[nom]['num']}")
            m1, m2, tt = (sec(x) for x in p.tok[i + 2:i + 5])
            p.marque(*range(i, i + 5))
            self.verifies += 2
            if m1 + m2 != tt:
                self.out.append(f"{COR}page {p.k:02d}, temps de jeu {nom} : {p.tok[i + 2]} + {p.tok[i + 3]} ≠ {p.tok[i + 4]}")
            for k_, v in (('1', m1), ('2', m2), ('t', tt)):
                self.note(('tdj', nom, k_), p, v)
            est = self._tdj.get(nom)
            if nom not in self._gk:
                tot[0] += m1; tot[1] += m2
                if est is None:
                    self.out.append(f"{VER}page {p.k:02d}, {nom} : aucun bouton de présence dans le XML pour recalculer son temps de jeu")
                else:
                    for k_, (lu, e) in enumerate(((m1, est[0]), (m2, est[1]))):
                        if abs(lu - e) > 15:
                            self.out.append(f"{VER}page {p.k:02d}, temps de jeu {nom} {('1re', '2e')[k_]} MT : PDF {lu // 60:02d}:{lu % 60:02d}, "
                                            f"présence dans le XML {int(e) // 60:02d}:{int(e) % 60:02d} (correction automatique du générateur ? bouton à vérifier)")
            else:
                if m1 > 1200 or m2 > 1200:
                    self.out.append(f"{COR}page {p.k:02d}, gardien {nom} plus de 20:00 sur une mi-temps")
                gk_abs = [1200 - m1, 1200 - m2]
        for k_ in (0, 1):
            att = 4800 + (gk_abs[k_] if 'gk_abs' in locals() else 0)
            if rows and abs(tot[k_] - att) > len(rows) // 2:
                self.out.append(f"{COR}page {p.k:02d}, joueurs de champ {('1re', '2e')[k_]} MT : {tot[k_] // 60}:{tot[k_] % 60:02d} au total, "
                                f"attendu {att // 60}:{att % 60:02d} (4 joueurs + le temps sans gardien)")
        for i, t in enumerate(p.tok):
            if re.fullmatch(r"\d{2}:\d{2}", t):
                p.marque(i)

    def joueurs_page(self, p):
        J = self._J()
        champ = {n: s for n, s in J.items() if n not in self._gk}
        i = 0
        while i < len(p.tok):
            t = p.tok[i]
            m = re.fullmatch(r"(\d+) ([A-ZÀ-Ü][A-ZÀ-Ü '\-]+)", t)
            if re.fullmatch(r"\d+", t) and i + 12 < len(p.tok) and re.fullmatch(r"[A-ZÀ-Ü][A-ZÀ-Ü '\-]+", p.tok[i + 1]) \
                    and self._par_num(p, t, p.tok[i + 1]):
                nom, j0 = self._par_num(p, t, p.tok[i + 1]), i + 2
            elif m and i + 11 < len(p.tok) and num(p.tok[i + 1]) and self._par_num(p, m.group(1), m.group(2)):
                nom, j0 = self._par_num(p, m.group(1), m.group(2)), i + 1
            else:
                i += 1
                continue
            v = p.tok[j0:j0 + 11]
            if not (num(v[0]) and num(v[1])):
                i += 1
                continue
            s = J[nom]
            nlu = int(t) if re.fullmatch(r"\d+", t) else int(m.group(1))
            self.verifies += 1
            if nlu != s['num']:
                self.out.append(f"{COR}page {p.k:02d}, {nom} n°{nlu}, le XML donne n°{s['num']}")
            p.marque(*range(i, j0 + 11))
            att = [s['buts'], s['tirs'], s['cadres'], (f"{round(100 * s['cadres'] / s['tirs'])} %" if s['tirs'] else '-'),
                   s['pertes'], s['pl'], s['recup'], s['inter'], f"{s['dog']}/{s['dot']}", f"{s['ddg']}/{s['ddt']}", f"{s['fs']} / {s['fc']}"]
            libs = ['buts', 'tirs', 'cadrés', '% cadrés', 'pertes', 'passes loupées', 'récupérations', 'interceptions', 'duels off.', 'duels déf.', 'fautes S / C']
            for lib, lu, a in zip(libs, v, att):
                lu2 = entier(lu) if isinstance(a, int) else lu
                self.verifies += 1
                if lu2 != a:
                    self.out.append(f"{COR}page {p.k:02d}, {nom} {lib} : le PDF dit {lu}, le XML donne {a}")
                cle = {'buts': 'buts', 'tirs': 'tirs', 'cadrés': 'cadres', 'pertes': 'pertes', 'passes loupées': 'pl',
                       'récupérations': 'recup', 'interceptions': 'inter', 'duels off.': 'do', 'duels déf.': 'dd'}.get(lib)
                if cle:
                    self.note(('stat', nom, cle), p, str(lu2))
                if lib == 'fautes S / C':
                    a_, b_ = ([x.strip() for x in lu.split('/')] + ['?'])[:2]
                    self.note(('stat', nom, 'fs'), p, a_)
                    self.note(('stat', nom, 'fc'), p, b_)
                self._table.setdefault(nom, {})[lib] = lu2
            i = j0 + 11
        # bloc du gardien
        for i, t in enumerate(p.tok):
            if t == "LE GARDIEN" and i + 1 < len(p.tok):
                m = re.fullmatch(r"(\d+) (.+)", p.tok[i + 1])
                if m:
                    gn = self._nom(m.group(2)) or self._par_num(p, m.group(1), m.group(2))
                    if gn:
                        self.cmp(p, i + 1, int(m.group(1)), J[gn]['num'], f"numéro du gardien {gn}")
            if t == "ARRÊTS" and i + 1 < len(p.tok) and re.fullmatch(r"\d+/\d+", p.tok[i + 1]):
                g = next((J[n] for n in self._gk if J[n]['subis']), None)
                if g:
                    a, b = map(int, p.tok[i + 1].split('/'))
                    self.cmp(p, i + 1, (a, b), (g['subis'] - g['enc'], g['subis']), "arrêts / tirs cadrés subis du gardien")
                    gn = self._gk_principal()
                    self.note(('stat', gn, 'arrets'), p, str(a))
                    self.note(('stat', gn, 'subis'), p, str(b))
            if t == "% D'ARRÊTS" and i + 1 < len(p.tok):
                g = self._jj.get(self._gk_principal())
                if g:
                    self.cmp(p, i + 1, entier(p.tok[i + 1]), round(100 * (g['subis'] - g['enc']) / g['subis']) if g['subis'] else 0, "% d'arrêts du gardien")
            m = re.match(r"(\d+) buts? encaissés?", t)
            if m:
                g = next((J[n] for n in self._gk if J[n]['subis']), None)
                if g:
                    self.cmp(p, i, int(m.group(1)), g['enc'], "buts encaissés du gardien")
                    self.note(('stat', self._gk_principal(), 'enc'), p, m.group(1))
            if t == "RELANCES RÉUSSIES" and i + 1 < len(p.tok) and re.fullmatch(r"\d+/\d+", p.tok[i + 1]):
                g = next((J[n] for n in self._gk), None)
                a, b = map(int, p.tok[i + 1].split('/'))
                self.cmp(p, i + 1, (a, b), (g['rf'] + g['rdo'], g['rf'] + g['rdo'] + g['rdl']), "relances réussies du gardien")
                self.note(('stat', self._gk_principal(), 'rel'), p, f"{a}/{b}")
            m = re.match(r"RELANCES À LA MAIN : (\d+) FACILES, (\d+)/(\d+) DIFFICILES", t)
            if m:
                g = next((J[n] for n in self._gk), None)
                self.cmp(p, i, tuple(map(int, m.groups())), (g['rf'], g['rdo'], g['rdo'] + g['rdl']), "relances du gardien")
            if t == "PASSES LOUPÉES JEU" and i + 1 < len(p.tok):
                g = next((J[n] for n in self._gk), None)
                self.cmp(p, i + 1, entier(p.tok[i + 1]), g['pl'] - g['rdl'], "passes loupées du gardien dans le jeu (hors relances)")
            m = re.match(r"Aussi : (\d+) tirs? \((\d+) cadrés?\), (\d+)/(\d+) duels? gagnés?(?:, (\d+) fautes? subies?)?$", t)
            if m:
                g = self._jj[self._gk_principal()]
                lu = tuple(int(x) for x in m.groups() if x is not None)
                att = (g['tirs'], g['cadres'], g['dog'] + g['ddg'], g['dot'] + g['ddt']) + ((g['fs'],) if m.group(5) else ())
                self.cmp(p, i, lu, att, "gardien, tirs / cadrés / duels / fautes subies")
                if not m.group(5) and g['fs']:
                    self.out.append(f"{COR}page {p.k:02d}, gardien : {g['fs']} faute(s) subie(s) non affichée(s)")
            m = re.search(r"(\d+) buts? encaissés? en power play non comptés?", t)
            if m:
                self.cmp(p, i, int(m.group(1)), self._enc_gk_sorti(), "buts encaissés gardien sorti")
            for lib, k_ in (("INTERCEPTIONS", 'inter'), ("INTERCEPTION", 'inter'), ("RÉCUPÉRATION", 'recup'), ("RÉCUPÉRATIONS", 'recup'),
                            ("PERTE DE BALLE", 'pertes'), ("PERTES DE BALLE", 'pertes')):
                if t == lib and i > 0 and num(p.tok[i - 1]) and any(x.startswith("HORS CAGE") for x in p.tok[max(0, i - 8):i]):
                    g = next((J[n] for n in self._gk), None)
                    self.cmp(p, i - 1, entier(p.tok[i - 1]), g[k_], f"{lib.lower()} du gardien")
        for i, t in enumerate(p.tok):
            if re.fullmatch(r"\d+ % de réussite", t) and self._gk:
                g = self._jj[self._gk_principal()]
                n_ = g['rf'] + g['rdo'] + g['rdl']
                self.cmp(p, i, entier(t), round(100 * (g['rf'] + g['rdo']) / n_) if n_ else 0, "% de relances réussies du gardien")
            elif re.fullmatch(r"\d+ %", t):
                p.marque(i)

    def fiche(self, p, nom):
        J = self._J()
        s = J[nom]
        champ = {n: x for n, x in J.items() if n not in self._gk}
        tot = lambda k: sum(x[k] for x in champ.values())
        self.note(('fiche', nom), p, 1)
        for i, t in enumerate(p.tok[:8]):
            if re.fullmatch(r"\d+", t) and i + 1 < len(p.tok) and (self._nom(p.tok[i + 1]) == nom or self._nom(p.tok[i + 2] if i + 2 < len(p.tok) else '') == nom):
                self.cmp(p, i, int(t), s['num'], f"numéro de {nom}")
                break
            if re.fullmatch(r"\d+", t) and i == 3:
                self.cmp(p, i, int(t), s['num'], f"numéro de {nom}")
                break
            m = re.fullmatch(r"(\d+) (.+)", t)
            if m and self._nom(m.group(2)) == nom:
                self.cmp(p, i, int(m.group(1)), s['num'], f"numéro de {nom}")
                break
        LIB = {"Tirs": ('tirs', None), "Tirs cadrés (buts compris)": ('cadres', None), "Tirs hors cadre": ('hc', None),
               "Tirs contrés": ('contres', None), "Duels offensifs gagnés": ('dog', 'dot'), "Fautes subies": ('fs', None),
               "Récupérations": ('recup', None), "Interceptions": ('inter', None), "Duels défensifs gagnés": ('ddg', 'ddt'),
               "Pertes de balle": ('pertes', None), "Passes loupées": ('pl', None), "Fautes commises": ('fc', None)}
        gardien = nom in self._gk
        if gardien:
            LIB = {"Tirs cadrés subis": ('subis', None), "Arrêts": (lambda x: x['subis'] - x['enc'], None),
                   "Buts encaissés": ('enc', None), "Relances réussies": (lambda x: x['rf'] + x['rdo'], lambda x: x['rf'] + x['rdo'] + x['rdl']),
                   "Relances faciles": ('rf', None), "Relances difficiles réussies": ('rdo', lambda x: x['rdo'] + x['rdl']),
                   "Passes loupées dans le jeu": (lambda x: x['pl'] - x['rdl'], None), "Pertes de balle": ('pertes', None),
                   "Interceptions": ('inter', None), "Récupérations": ('recup', None),
                   "Tirs": ('tirs', None), "Tirs cadrés": ('cadres', None), "Duels gagnés": (lambda x: x['dog'] + x['ddg'], lambda x: x['dot'] + x['ddt']), "Fautes subies": ('fs', None)}
            i = next((i for i, t in enumerate(p.tok) if t.startswith("Encaissés en power play")), None)
            if i is not None and i + 1 < len(p.tok):
                self.cmp(p, i + 1, entier(p.tok[i + 1]), self._enc_gk_sorti(), f"fiche {nom}, buts encaissés gardien sorti")
        v = lambda k: k(s) if callable(k) else s[k]
        for lib, (k, kt) in LIB.items():
            i = next((i for i, t in enumerate(p.tok) if t == lib and i + 1 < len(p.tok) and num(p.tok[i + 1])), None)
            if i is None:
                if gardien and lib in ("Tirs", "Tirs cadrés", "Duels gagnés", "Fautes subies") and not v(k):
                    continue
                self.out.append(f"{VER}page {p.k:02d}, fiche {nom} : ligne « {lib} » non trouvée")
                continue
            lu = p.tok[i + 1]
            att = f"{v(k)}/{v(kt)}" if kt else v(k)
            lu2 = lu if kt else entier(lu)
            self.cmp(p, i + 1, lu2, att, f"fiche {nom}, {lib.lower()}")
            cle = {"Tirs": 'tirs', "Tirs cadrés (buts compris)": 'cadres', "Duels offensifs gagnés": 'do', "Fautes subies": 'fs',
                   "Récupérations": 'recup', "Interceptions": 'inter', "Duels défensifs gagnés": 'dd', "Pertes de balle": 'pertes',
                   "Passes loupées": 'pl', "Fautes commises": 'fc'}.get(lib) if not gardien else \
                  {"Tirs cadrés subis": 'subis', "Arrêts": 'arrets', "Buts encaissés": 'enc', "Relances réussies": 'rel'}.get(lib)
            if cle:
                self.note(('stat', nom, cle), p, str(lu2))
            if not gardien and i + 2 < len(p.tok) and p.tok[i + 2].endswith("% de l'équipe"):
                t_ = tot(k)
                self.cmp(p, i + 2, entier(p.tok[i + 2]), round(100 * v(k) / t_) if t_ else 0, f"fiche {nom}, part de l'équipe « {lib} »")
        # en-tête de la fiche
        for i, t in enumerate(p.tok[:16]):
            if t in ("BUT", "BUTS") and i > 0 and num(p.tok[i - 1]):
                self.cmp(p, i - 1, entier(p.tok[i - 1]), s['buts'], f"fiche {nom}, buts")
                self.note(('stat', nom, 'buts'), p, str(entier(p.tok[i - 1])))
            if t.startswith("PASSE") and "DÉCISIVE" in t and i > 0 and num(p.tok[i - 1]):
                self.cmp(p, i - 1, entier(p.tok[i - 1]), s['pd'], f"fiche {nom}, passes décisives")
            if t == "TIRS CADRÉS" and i > 0 and re.fullmatch(r"\d+/\d+", p.tok[i - 1]):
                self.cmp(p, i - 1, p.tok[i - 1], f"{s['cadres']}/{s['tirs']}", f"fiche {nom}, tirs cadrés")
            if t == "ARRÊTS" and i > 0 and re.fullmatch(r"\d+/\d+", p.tok[i - 1]):
                self.cmp(p, i - 1, p.tok[i - 1], f"{s['subis'] - s['enc']}/{s['subis']}", f"fiche {nom}, arrêts")
            if t == "D'ARRÊTS" and i > 0:
                self.cmp(p, i - 1, entier(p.tok[i - 1]), round(100 * (s['subis'] - s['enc']) / s['subis']) if s['subis'] else 0, f"fiche {nom}, % d'arrêts")
            if t == "BUTS ENCAISSÉS" and i > 0 and num(p.tok[i - 1]):
                self.cmp(p, i - 1, entier(p.tok[i - 1]), s['enc'], f"fiche {nom}, buts encaissés")
            if t == "TEMPS DE JEU" and i > 0 and re.fullmatch(r"\d{2}:\d{2}", p.tok[i - 1]):
                p.marque(i - 1)
                self.note(('tdj', nom, 't'), p, int(p.tok[i - 1][:2]) * 60 + int(p.tok[i - 1][3:]))
        for i, t in enumerate(p.tok):
            m = re.match(r"Temps de jeu effectif : (\d{2}):(\d{2}) en 1re mi-temps, (\d{2}):(\d{2}) en 2e, (\d{2}):(\d{2}) au total", t)
            if t.startswith("Temps de jeu effectif") and not m:
                self.out.append(f"{COR}page {p.k:02d}, fiche {nom} : ligne du temps de jeu illisible « {t} »")
                p.marque(i)
            if m:
                a, b, c, d, e, f = map(int, m.groups())
                p.marque(i)
                self.verifies += 1
                if (a * 60 + b) + (c * 60 + d) != e * 60 + f:
                    self.out.append(f"{COR}page {p.k:02d}, fiche {nom} : temps de jeu 1re + 2e ≠ total")
                for k_, x in (('1', a * 60 + b), ('2', c * 60 + d), ('t', e * 60 + f)):
                    self.note(('tdj', nom, k_), p, x)
            m = re.match(r"Sur le terrain : (\d+) buts? marqués?, (\d+) encaissés?", t)
            if m:
                p.marque(i)
                self.verifies += 1
                mq, en = int(m.group(1)), int(m.group(2))
                xs = self.buts_xml
                pres = self._pres.get(nom, [])
                sur = lambda b: any(a_ <= b['v'] - 5 <= z_ or a_ <= b['v'] <= z_ for a_, z_ in pres)
                if gardien and not pres:
                    sur = lambda b: not self.M.gk_sorti(b['v']) and not self.M.gk_sorti(b['v'] - 5) and \
                        (len(self._gk) == 1 or self._dernier_gk(b['v']) == nom)
                att = (sum(1 for b in xs if b['t'] == self.eq and sur(b)), sum(1 for b in xs if b['t'] == self.adv and sur(b)))
                if (mq, en) != att:
                    self.out.append(f"{COR}page {p.k:02d}, fiche {nom} : sur le terrain {mq} marqués / {en} encaissés, "
                                    f"les boutons de présence donnent {att[0]} / {att[1]}")
                self.note(('terrain fiche', nom), p, (mq, en))

    def zones_club(self, p):
        """Zones du rapport club : total de l'équipe, les 3 zones, puis le tableau par joueur."""
        J = self._J()
        z, sans = self.M.zones(self.eq)
        m = next(((i, t) for i, t in enumerate(p.tok) if re.match(r"\d+ ballons perdus placés", t)), None)
        if m:
            self.cmp(p, m[0], entier(m[1]), sum(z), "ballons perdus placés")
        i = next((i for i, t in enumerate(p.tok) if t == "ZONE OFFENSIVE"), None)
        if i is not None:
            for k in range(3):
                self.cmp(p, i + 1 + 2 * k, entier(p.tok[i + 1 + 2 * k]), z[k], f"zone {k + 1}")
                self.cmp(p, i + 2 + 2 * k, entier(p.tok[i + 2 + 2 * k]), round(100 * z[k] / sum(z)) if sum(z) else 0, f"% zone {k + 1}")
        zj = self.M.zones_par_joueur(self.eq)
        d = next((i for i, t in enumerate(p.tok) if t == "TOTAL"), None)
        if d is not None:
            i = d + 1
            while i + 5 < len(p.tok) and re.fullmatch(r"\d+", p.tok[i]) and self._nom(p.tok[i + 1]):
                nom = self._nom(p.tok[i + 1])
                self.verifies += 1
                if int(p.tok[i]) != J[nom]['num']:
                    self.out.append(f"{COR}page {p.k:02d}, zones {nom} n°{p.tok[i]}, le XML donne n°{J[nom]['num']}")
                vals = [entier(x) for x in p.tok[i + 2:i + 6]]
                a = zj.get(nom, [0, 0, 0])
                p.marque(*range(i, i + 6))
                self.cmp(p, i + 2, vals, a + [sum(a)], f"zones de {nom}")
                i += 6
        pz = {round(100 * x / sum(z)) for x in z} if sum(z) else set()
        for i, t in enumerate(p.tok):
            for m3 in re.finditer(r"\((\d+) %\)", t):
                self.verifies += 1
                if int(m3.group(1)) not in pz:
                    self.out.append(f"{COR}page {p.k:02d}, « {m3.group(0)} » dans le texte ne correspond à aucune zone ({', '.join(f'{x} %' for x in sorted(pz))})")
        for i, t in enumerate(p.tok):
            m2 = re.search(r"(\d+) au total", t)
            if m2:
                self.cmp(p, i, int(m2.group(1)), sum(z), "total des ballons perdus (note)")
            if re.search(r"\((\d+) %\)", t):
                p.marque(i)

    # -- lancement
    PAGES = [("Rapport de match", "couverture"), ("L'essentiel du match", "essentiel"), ("Les buts", "buts_nc"),
             ("Tirs, duels et possessions", "tirs"), ("Ce que donne chaque possession", "rendement"),
             ("Temps avec le ballon", "possession"), ("Les temps forts", "temps_forts"),
             ("Le match tranche par tranche", "tranches"), ("Les gardiens", "gardiens"),
             ("Ballons perdus : où sur le terrain", "zones"), ("SUR LE TERRAIN AU MOMENT DES BUTS", "terrain"),
             ("Temps de jeu", "temps_de_jeu"), ("Les joueurs", "joueurs_page")]

    # morceaux de texte fixes des modèles qui contiennent un chiffre (tout autre chiffre dans un texte doit avoir été relu)
    FIXES = ("D1 FUTSAL", "RAPPORT DE MATCH - ", "Attaque placée 1-2-1", "ATT 1-2-1", "Attaque placée 4-0", "ATT 4-0", "coupé en 3", "moins de 10 s",
             "tranche de 2 minutes", "TRANCHE DE 5 MINUTES", "1RE MI-TEMPS", "2E MI-TEMPS", "1RE MT", "2E MT",
             "1re mi-temps", "2e mi-temps", "1re MT", "2e MT")

    def textes(self, p):
        """Chiffres restés dans un texte après toutes les vérifications : texte fixe connu, nom d'équipe, ou erreur."""
        noms = sorted({self.eq, self.adv, *(x for q in self.pages for t in q.tok[:3] if re.search(r"\d+-\d+", t)
                                             for x in re.findall(r"[A-Z]+\d+", t))}, key=len, reverse=True)
        for i, t in enumerate(p.tok):
            if i in p.vus or not re.search(r"\d", t) or num(t) or t == f"{p.k:02d}":
                continue
            r = t
            for f in self.FIXES:
                r = r.replace(f, '')
            for n_ in noms:
                if re.search(r"\d", n_):
                    r = re.sub(re.escape(n_), '', r, flags=re.I)
                    r = r.replace(' '.join(n_), '')            # titre espacé « B U T S U 2 3 »
            if re.search(r"Saison \d{4}-\d{4}", r):
                r = re.sub(r"Saison \d{4}-\d{4}", '', r)
            m = re.search(r"TOUS LES BUTS \((\d+)\)", r)
            if m:
                self.cmp(p, i, int(m.group(1)), len(self.buts_xml), "nombre de buts du tableau")
                r = r.replace(m.group(0), '')
            if re.search(r"\d", r):
                self.out.append(f"{COR}page {p.k:02d}, chiffre non relu dans le texte « {t[:90]} » : à contrôler")
            p.marque(i)

    def _sur(self, p, f):
        """Une page que le scanner ne sait pas relire est une erreur, jamais un plantage."""
        try:
            f()
        except Exception as e:
            self.out.append(f"{COR}page {p.k:02d}, le scanner n'arrive pas à relire la page ({type(e).__name__} : {e}) : à contrôler à la main")

    def lancer(self):
        if any(t == "STATISTIQUES COLLECTIVES" for p in self.pages for t in p.tok[:3]):
            from .basic import scanner_basic
            return scanner_basic(self._pdf, self._xml_path)
        ordre = sorted(self.pages, key=lambda p: (0 if any(t == "Les buts" for t in p.tok[:6]) else 1, p.k))
        non = []
        for p in ordre:
            self.communs(p)
            h = next((f for lib, f in self.PAGES if any(t.startswith(lib) for t in p.tok[:7])), None)
            if p.k == 1:
                h = "couverture"
            fiche = None
            if h is None:
                self._J()
                fiche = next((self._nom(t) for t in p.tok[3:6] if self._nom(t)), None)
                if fiche is None and len(p.tok) > 5 and re.fullmatch(r"\d+", p.tok[3]) and any(t in ("BUT", "BUTS", "ARRÊTS") for t in p.tok[5:10]):
                    fiche = self._par_num(p, p.tok[3], ' '.join(p.tok[4:6]))
                if fiche is None:
                    non.append(p.k)
                    continue
                self._sur(p, lambda: (self.entete(p), self.fiche(p, fiche)))
                continue
            self._sur(p, lambda: (h != "couverture" and self.entete(p), getattr(self, h)(p)))
        self.coherence()
        for p in self.pages:
            if p.k not in non:
                self._sur(p, lambda: self.textes(p))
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
