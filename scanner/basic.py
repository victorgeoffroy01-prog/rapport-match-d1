"""Scanner du rapport Basic (site D1, Instagram, EDF) : chaque page relue et recalculée depuis le XML.
Même principe que scan.py : aucun code du générateur, seulement le XML, le PDF et les règles du projet.
Le Basic compte les deux équipes : la 1re nommée en couverture est « eq », la 2e « adv »."""
import re

from . import calcul as K
from .lecture import num, entier
from .scan import Scan, COR, VER, OK


class ScanBasic(Scan):
    PAGES_B = [("STATISTIQUES COLLECTIVES", "collectives"), ("Feuille de stats", "feuille"),
               ("Les gardiens au révélateur", "gardiens_b"), ("TEMPS DE JEU", "tdj_b"), ("Où l'on frappe", "carte_tirs"),
               ("Où l'on récupère", "carte_gains"), ("Où l'on rend le ballon", "carte_pertes"),
               ("Où l'on provoque", "carte_duels"), ("Ce que donne chaque possession", "rendement"),
               ("Tranche par tranche", "tranches_b"), ("SUR LE TERRAIN", "terrain_b"), ("PROGRESSION", "entrees_b"),
               ("MOMENTUM", "momentum_b")]

    def __init__(self, pdf, xml, eq=None, adv=None, seule=None):
        from . import lecture as _L
        pages = _L.lire(pdf, morceaux=True)
        if eq is None:
            eq, adv = pages[0].tok[1], pages[0].tok[2]
        super().__init__(pdf, xml, eq, adv, seule)
        self.pages = pages
        self.roster = self._roster()
        self.M._eqj = (self.roster, [])
        self.JJ = {t: self.M.joueurs(t) for t in (self.eq, self.adv)}
        self.GK = {t: {n for n, s in J.items() if s['subis'] or s['rf'] + s['rdo'] + s['rdl']} for t, J in self.JJ.items()}

    def _roster(self):
        """Équipe de chaque joueur : lue dans les feuilles de stats et la page des gardiens du PDF (le Basic met
        deux joueurs sur un même tag, le tireur et le gardien adverse). Chaque nom doit exister dans le XML."""
        xml_noms = {j[1] for i in self.M.I for j in self.M.joueurs_de(i)}
        R = {}
        def ajoute(t, nom):
            u = re.sub(r" \(GB\)$", "", K.n(nom))
            x = u if u in xml_noms else next((n for n in xml_noms if n.startswith(u + ' ') or u.startswith(n + ' ')), None)
            if x:
                R[x] = t
        for p in self.pages:
            m = next((re.match(r"Feuille de stats (.+)", t) for t in p.tok[:3] if t.startswith("Feuille de stats")), None)
            if m:
                t = K.n(m.group(1))
                i0 = next((i for i, x in enumerate(p.tok) if x.startswith("F. SUB.")), None)
                i = (i0 or 0) + 1
                while i0 is not None and i + 10 < len(p.tok) and not num(p.tok[i]):
                    ajoute(t, p.tok[i]); i += 11
            if any(x.startswith("Les gardiens au révélateur") for x in p.tok[:3]):
                for i, x in enumerate(p.tok[:-1]):
                    if K.n(x) in (self.M.eq, self.M.adv):
                        ajoute(K.n(x), p.tok[i + 1])
        sans = sorted(xml_noms - set(R))
        if sans:
            self.out.append(f"{COR}joueur(s) du XML absent(s) des feuilles de stats et des gardiens : {', '.join(sans)}")
        return R

    # -- outils
    def nom_eq(self, t):
        return next((e for e in (self.eq, self.adv) if K.n(t) == e), None)

    def joueur(self, t, nom):
        J = self.JJ[t]
        u = re.sub(r"^\d+ ", "", K.n(nom))
        u = re.sub(r" \(GB\)$", "", u)
        if u in J:
            return u
        return next((x for x in J if x.startswith(u + ' ') or u.startswith(x + ' ')), None)

    def minute_b(self, b):
        return self.M.minute_basic(b['v'])

    # -- page 1 : couverture
    def couv_b(self, p):
        tok = p.tok
        blocs, cur = {}, None
        for i, t in enumerate(tok):
            m = re.fullmatch(r"BUTEURS (.+)", t)
            if m:
                cur = self.nom_eq(m.group(1))
                blocs[cur] = []
                p.marque(i)
                continue
            if cur and re.fullmatch(r"\d+'", t) and i + 1 < len(tok):
                blocs[cur].append((i, entier(t), tok[i + 1]))
                p.marque(i)
            elif cur and num(t):
                cur = None
        f = next((i for i, t in enumerate(tok) if t.startswith("fait par")), None)
        if f is not None and f >= 2 and num(tok[f - 1]) and num(tok[f - 2]):
            self.cmp(p, f - 2, entier(tok[f - 2]), self.A['buts'], f"score {self.eq} en couverture")
            self.cmp(p, f - 1, entier(tok[f - 1]), self.B['buts'], f"score {self.adv} en couverture")
        else:
            self.out.append(f"{COR}page 01, score de la couverture introuvable")
        self.min_eq = {self.eq: [], self.adv: []}
        self.minutes_pdf = []
        self._couv = {}
        for t in (self.eq, self.adv):
            xs = sorted((b for b in self.buts_xml if b['t'] == t), key=lambda b: b['v'])
            lus = blocs.get(t, [])
            self.verifies += 1
            if len(lus) != len(xs):
                self.out.append(f"{COR}page 01, {len(lus)} buteur(s) {t} en couverture, le XML a {len(xs)} but(s)")
            for (i, mi, nom), b in zip(sorted(lus, key=lambda x: x[1]), xs):
                self.min_eq[t].append(mi)
                self.minutes_pdf.append(mi)
                # buteur et minute : la base buteurs fait foi (décision de Victor), pas le bouton joueur du XML
                self.verifies += 2
                self._couv.setdefault(t, []).append((mi, nom))
            ordre = [m for _, m, _ in lus]
            self.verifies += 1
            if ordre != sorted(ordre):
                self.out.append(f"{COR}page 01, buteurs {t} pas dans l'ordre des minutes")
        self.minutes_pdf.sort()

    # -- page 2 : stats collectives
    def collectives(self, p):
        S = {t: self.M.stats(t) for t in (self.eq, self.adv)}
        tot = {t: {k: sum(s[k] for s in self.JJ[t].values()) for k in ('dog', 'dot', 'ddg', 'ddt')} for t in S}
        R = {t: self.M.rendement(t)[0] for t in S}
        poss = {t: sum(v[0] for ty, v in R[t].items() if ty in K.TYPES) for t in S}
        nb_ph = lambda t, ty: sum(1 for i in self.M.ph if i['t'] == t and i['b'] == ty)
        lignes = {"BUTS": 'buts', "TIRS TOTAUX": 'tirs', "TIRS CADRÉS": 'cadres', "TIRS HORS CADRE": 'hc',
                  "TIRS CONTRÉS": 'contres', "PERTES DE BALLE": 'pertes', "RÉCUPÉRATIONS": 'recup',
                  "PASSES LOUPÉES": 'pl', "INTERCEPTIONS": 'inter'}
        for lib, k in lignes.items():
            self.paire(p, lib, k, k, lib.lower())
        i = p.cherche("DUELS")
        if i is not None:
            for j, t in ((i - 1, self.eq), (i + 1, self.adv)):
                d = tot[t]
                s = S[t]
                eq_ = (s['duels_g'], s['duels_t']) if 'duels_g' in s and 'duels_t' in s else None
                if not self.JJ[t]:
                    # équipe sans boutons joueurs (suivie en collectif) : duels par les tags d'équipe
                    g_ = sum(1 for x in self.M.I if (x['t'] == t and x['b'] == 'DUEL GAGNE OFF') or (x['t'] == self.M.autre(t) and x['b'] == 'DUEL PERDU OFF'))
                    n_ = sum(1 for x in self.M.I if x['t'] in (self.eq, self.adv) and x['b'] in ('DUEL GAGNE OFF', 'DUEL PERDU OFF'))
                    self.cmp(p, j, p.tok[j], f"{g_}/{n_}", f"duels gagnés / joués {t} (tags d'équipe)")
                    continue
                self.cmp(p, j, p.tok[j], f"{d['dog'] + d['ddg']}/{d['dot'] + d['ddt']}", f"duels gagnés / joués {t}")
                if eq_ and eq_ != (d['dog'] + d['ddg'], d['dot'] + d['ddt']):
                    self.out.append(f"{VER}page {p.k:02d}, duels {t} : {d['dog'] + d['ddg']}/{d['dot'] + d['ddt']} par les boutons joueurs, "
                                    f"{eq_[0]}/{eq_[1]} par les tags d'équipe (duel sans joueur, ou deux joueurs sur un duel)")
        else:
            self.out.append(f"{COR}page {p.k:02d}, ligne « DUELS » introuvable")
        i = next((i for i, t in enumerate(p.tok) if t == "FAUTES SUBIES / COMMISES"), None)
        if i is not None:
            for j, t in ((i - 1, self.eq), (i + 1, self.adv)):
                self.cmp(p, j, p.tok[j].replace(' ', ''), f"{S[t]['fautes_subies']}/{S[t]['fautes_commises']}", f"fautes subies / commises {t}")
        for lib, ty in (("COUPS FRANCS", 'COUP FRANC'), ("TRANSITIONS OFF", 'TRANS OFF'), ("CORNERS", 'CORNER')):
            self.paire(p, lib, lambda s, ty=ty: nb_ph(self.eq, ty), lambda s, ty=ty: nb_ph(self.adv, ty), lib.lower())
        i = p.cherche("POSSESSIONS")
        if i is not None:
            p.marque(i)
            self.cmp(p, i - 1, entier(p.tok[i - 1]), poss[self.eq], f"possessions {self.eq} (penalty et jet franc exclus)")
            self.cmp(p, i + 1, entier(p.tok[i + 1]), poss[self.adv], f"possessions {self.adv} (penalty et jet franc exclus)")
            self.note(('possessions', self.eq), p, entier(p.tok[i - 1]))
            self.note(('possessions', self.adv), p, entier(p.tok[i + 1]))
        for i, t in enumerate(p.tok):
            if t in ("DUELS / PERTES", "DISCIPLINE / PHASE", "TIRS"):
                p.marque(i)
            if i < len(p.tok) - 1 and p.tok[i + 1] in ("DUELS", "FAUTES SUBIES / COMMISES") and re.fullmatch(r"\d+ ?/ ?\d+", t):
                p.marque(i)


    # -- pages 3-4 : feuille de stats d'une équipe
    def feuille(self, p):
        m = next((re.match(r"Feuille de stats (.+)", t) for t in p.tok[:3] if t.startswith("Feuille de stats")), None)
        t = self.nom_eq(m.group(1)) if m else None
        if t is None:
            self.out.append(f"{COR}page {p.k:02d}, équipe de la feuille de stats non reconnue")
            return
        J = self.JJ[t]
        i0 = next(i for i, x in enumerate(p.tok) if x.startswith("F. SUB."))
        vus, i = [], i0 + 1
        while i + 11 <= len(p.tok) and self.joueur(t, p.tok[i]):
            nom = self.joueur(t, p.tok[i]); s = J[nom]; v = p.tok[i + 1:i + 11]
            p.marque(*range(i, i + 11))
            att = [s['tirs'], s['cadres'], s['buts'], f"{s['dog']}/{s['dot']}", f"{s['ddg']}/{s['ddt']}", s['pertes'],
                   s['recup'], s['inter'], s['pl'], f"{s['fs']}/{s['fc']}"]
            libs = ['tirs', 'cadrés', 'buts', 'duels off.', 'duels déf.', 'pertes', 'récupérations', 'interceptions',
                    'passes loupées', 'fautes S / C']
            for lib, lu, a in zip(libs, v, att):
                lu2 = entier(lu) if isinstance(a, int) else lu.replace(' ', '')
                self.verifies += 1
                if lu2 != a:
                    self.out.append(f"{COR}page {p.k:02d}, {t} {nom} {lib} : le PDF dit {lu}, le XML donne {a}")
                self.note(('stat', t, nom, lib), p, str(lu2))
            vus.append(nom)
            i += 11
        champ = sorted(n for n in J if n not in self.GK[t])
        self.verifies += 1
        if sorted(vus) != champ:
            self.out.append(f"{COR}page {p.k:02d}, joueurs de {t} : {', '.join(sorted(vus))} ; le XML a {', '.join(champ)}")
        for i, x in enumerate(p.tok):
            m = re.search(r"(\d+) joueurs? de champ \+ (\d+) gardiens?", x)
            if m:
                self.cmp(p, i, (int(m.group(1)), int(m.group(2))), (len(champ), len(self.GK[t])), f"nombre de joueurs de {t}")

    # -- page 5 : gardiens
    def gardiens_b(self, p):
        blocs = [i for i, x in enumerate(p.tok) if self.nom_eq(x)]
        for k, i0 in enumerate(blocs):
            t = self.nom_eq(p.tok[i0])
            fin = blocs[k + 1] if k + 1 < len(blocs) else len(p.tok)
            seg = range(i0, fin)
            nom = self.joueur(t, p.tok[i0 + 1]) if i0 + 1 < len(p.tok) else None
            if nom is None or nom not in self.GK[t]:
                self.out.append(f"{COR}page {p.k:02d}, gardien de {t} « {p.tok[i0 + 1]} » non reconnu dans le XML")
                continue
            g = self.JJ[t][nom]
            arr, sub = g['subis'] - g['enc'], g['subis']
            vus = set()
            for i in seg:
                x = p.tok[i]
                nxt = p.tok[i + 1] if i + 1 < len(p.tok) else ''
                for lib, a in (("Arrêts", arr), ("Tirs subis", sub), ("Buts subis", g['enc']),
                               ("% Arrêts", round(100 * arr / sub) if sub else 0)):
                    if x == lib and i + 1 < fin and num(nxt.replace('%', ' %')):
                        self.cmp(p, i + 1, entier(nxt), a, f"{lib.lower()} de {nom}")
                        vus.add(lib)
                m = re.fullmatch(r"(\d+)/(\d+)", x)
                if m and nxt.startswith("réussies ("):
                    mm = re.fullmatch(r"réussies \((\d+) %\)", nxt)
                    tot_r = g['rf'] + g['rdo'] + g['rdl']
                    lu = tuple(map(int, m.groups())) + ((int(mm.group(1)),) if mm else (None,))
                    self.cmp(p, i, lu, (g['rf'] + g['rdo'], tot_r, round(100 * (g['rf'] + g['rdo']) / tot_r) if tot_r else 0),
                             f"relances de {nom}")
                    p.marque(i + 1)
                    vus.add("Relances")
                if x == "Encaissé en power play":
                    enc_pp = sum(1 for b in self.buts_xml if b['t'] != t and self._gk_sorti_t(t, b['v']))
                    self.cmp(p, i + 1, entier(p.tok[i + 1]), enc_pp, f"buts encaissés gardien sorti ({t})")
                m = re.fullmatch(r"(\d+) faciles(?:, (\d+)/(\d+) difficiles)?", x)
                if m:
                    lu = tuple(int(v) for v in m.groups() if v is not None)
                    att = (g['rf'],) + ((g['rdo'], g['rdo'] + g['rdl']) if m.group(2) else ())
                    self.cmp(p, i, lu, att, f"relances faciles / difficiles de {nom}")
                    self.verifies += 1
                    if not m.group(2) and g['rdo'] + g['rdl']:
                        self.out.append(f"{COR}page {p.k:02d}, {nom} : relances difficiles absentes, le XML en a {g['rdo'] + g['rdl']}")
                hc = {"Tirs cadrés": f"{g['cadres']}/{g['tirs']}", "Duels": f"{g['dog'] + g['ddg']}/{g['dot'] + g['ddt']}",
                      "Perte": g['pertes'], "Récup": g['recup'], "Inter": g['inter'], "P.Loupé jeu": g['pl'] - g['rdl'],
                      "Faute S/C": f"{g['fs']}/{g['fc']}"}
                if x in hc and i + 1 < fin:
                    a = hc[x]
                    self.cmp(p, i + 1, entier(p.tok[i + 1]) if isinstance(a, int) else p.tok[i + 1].replace(' ', ''), a, f"{nom}, {x.lower()}")
            for lib in ("Arrêts", "Tirs subis", "Buts subis", "% Arrêts", "Relances"):
                self.verifies += 1
                if lib not in vus:
                    self.out.append(f"{COR}page {p.k:02d}, {nom} : « {lib} » introuvable")

    def _gk_sorti_t(self, t, v):
        return self.M.gk_sorti(v, t)

    # -- page 6 : temps de jeu (équipe qui a les boutons joueurs)
    def tdj_b(self, p):
        t = next((self.nom_eq(x) for x in p.tok[:8] if self.nom_eq(x)), None)
        if t is None:
            self.out.append(f"{COR}page {p.k:02d}, équipe du temps de jeu non reconnue")
            return
        M = self.M if t == self.M.eq else K.Match(self._xml, t, self.M.autre(t))
        M._eqj = (self.roster, [])
        est = M.temps_de_jeu_estime()
        pres = M.presences()
        sec = lambda x: int(x[:2]) * 60 + int(x[3:])
        tot, gk_abs, n = [0, 0], [0, 0], 0
        i = 0
        while i < len(p.tok):
            x = p.tok[i]
            m = re.fullmatch(r"(\d+) (.+)", x)
            if re.fullmatch(r"\d+", x) and i + 6 < len(p.tok) and re.fullmatch(r"\d{2}:\d{2}", p.tok[i + 2]):
                no, nom_l, j0 = int(x), p.tok[i + 1], i + 2
            elif m and i + 5 < len(p.tok) and re.fullmatch(r"\d{2}:\d{2}", p.tok[i + 1]):
                no, nom_l, j0 = int(m.group(1)), m.group(2), i + 1
            else:
                i += 1
                continue
            nom = self.joueur(t, nom_l)
            m1, m2, tt = (sec(y) for y in p.tok[j0:j0 + 3])
            ent, moy = entier(p.tok[j0 + 3]), p.tok[j0 + 4]
            p.marque(*range(i, j0 + 5))
            n += 1
            q = f"temps de jeu {nom or nom_l}"
            self.verifies += 4
            if nom is None:
                self.out.append(f"{COR}page {p.k:02d}, {q} : joueur absent du XML")
                i = j0 + 5
                continue
            if no != self.JJ[t][nom]['num']:
                self.out.append(f"{COR}page {p.k:02d}, {q} : n°{no}, le XML donne n°{self.JJ[t][nom]['num']}")
            if m1 + m2 != tt:
                self.out.append(f"{COR}page {p.k:02d}, {q} : {p.tok[j0]} + {p.tok[j0 + 1]} ≠ {p.tok[j0 + 2]}")
            if ent and abs(sec(moy) - tt / ent) > 0.5 + 1e-9:
                self.out.append(f"{COR}page {p.k:02d}, {q} : moyenne {moy} pour {tt} s en {ent} entrée(s) ({tt / ent:.0f} s)")
            gard = "(GB)" in nom_l or nom in self.GK[t]
            if gard:
                gk_abs = [1200 - m1, 1200 - m2]
                att_e = self._entrees(M, pres[nom]) if pres.get(nom) else 1
                if ent != att_e:
                    self.out.append(f"{COR}page {p.k:02d}, {q} : {ent} entrée(s) pour le gardien, attendu {att_e}")
            else:
                tot[0] += m1; tot[1] += m2
                e = est.get(nom)
                if e is None:
                    self.out.append(f"{VER}page {p.k:02d}, {q} : aucun bouton de présence pour le recalculer")
                else:
                    for k_, (lu, x_) in enumerate(((m1, e[0]), (m2, e[1]))):
                        if abs(lu - x_) > 15:
                            self.out.append(f"{VER}page {p.k:02d}, {q} {('1re', '2e')[k_]} MT : PDF {lu // 60:02d}:{lu % 60:02d}, "
                                            f"présence dans le XML {int(x_) // 60:02d}:{int(x_) % 60:02d}")
                nb = self._entrees(M, pres.get(nom, []))
                if nb != ent:
                    self.out.append(f"{COR}page {p.k:02d}, {q} : {ent} entrée(s), les boutons de présence en donnent {nb}")
            for k_, v in (('1', m1), ('2', m2), ('t', tt)):
                self.note(('tdj', t, nom, k_), p, v)
            i = j0 + 5
        for k_ in (0, 1):
            att = 4800 + gk_abs[k_]
            if n and abs(tot[k_] - att) > n // 2:
                self.out.append(f"{COR}page {p.k:02d}, joueurs de champ {('1re', '2e')[k_]} MT : {tot[k_] // 60}:{tot[k_] % 60:02d}, "
                                f"attendu {att // 60}:{att % 60:02d}")
        for lib in ("1re MT", "2e MT", "TOTAL", "ENTRÉES", "MOY."):
            self.verifies += 1
            if lib not in p.tok:
                self.out.append(f"{COR}page {p.k:02d}, en-tête « {lib} » absent du temps de jeu")

    @staticmethod
    def _entrees(M, iv):
        """Entrées : présences de 10 s et plus ; deux présences sans temps de jeu entre elles (sortie et retour pendant le
        même arrêt) ou de part et d'autre de la mi-temps (sur le terrain à la fin de la 1re et à la reprise) = une entrée."""
        ph = [(p['s'], p['e']) for p in M.ph]
        jeu = lambda a, b: K._union([(max(x, a), min(y, b)) for x, y in ph if min(y, b) > max(x, a)])
        d2 = M.mt[1][0] if len(M.mt) > 1 else None
        L = sorted((a, b) for a, b in iv if b - a >= 10)
        n, fin = 0, None
        for a, b in L:
            mi_temps = d2 is not None and fin is not None and fin < d2 <= a and jeu(fin, d2) < 30 and jeu(d2, a) < 30
            if fin is None or not (jeu(fin, a) < 1 or mi_temps):
                n += 1
            fin = b if fin is None else max(fin, b)
        return n

    # -- pages 7-10 : cartes
    def _blocs_eq(self, p):
        out, cur = {}, None
        for i, x in enumerate(p.tok):
            e = self.nom_eq(x)
            if e and i > 6:
                cur = e
                out[cur] = []
            elif cur:
                out[cur].append(i)
        return out

    def _carte(self, p, regles, legende=None):
        C = {t: self.M.cartes(t) for t in (self.eq, self.adv)}
        B = self._blocs_eq(p)
        for t in (self.eq, self.adv):
            self.verifies += 1
            if t not in B:
                self.out.append(f"{COR}page {p.k:02d}, bloc {t} introuvable")
                continue
            c = C[t]
            vus = set()
            for i in B[t]:
                x = p.tok[i]
                nxt = p.tok[i + 1] if i + 1 < len(p.tok) else ''
                lab = next((r for r in regles if r[0] == nxt and '(' not in r[0]), None)
                if lab and (num(x) or re.fullmatch(r"\d+/\d+", x) or re.fullmatch(r"\d+ m", x)):
                    a = lab[1](c)
                    self.cmp(p, i, x if isinstance(a, str) else entier(x), a, f"{lab[2]} {t}")
                    vus.add(lab[0]); p.marque(i + 1)
                    continue
                for motif, f, quoi in regles:
                    if '(' not in motif:
                        continue
                    m = re.fullmatch(motif, x)
                    if m:
                        g = tuple(int(v) for v in m.groups())
                        a = f(c)
                        self.cmp(p, i, g if isinstance(a, tuple) else g[0], a, f"{quoi} {t}")
                        vus.add(motif)
                        break
            for motif, f, quoi in regles:
                self.verifies += 1
                if motif not in vus:
                    self.out.append(f"{COR}page {p.k:02d}, {quoi} {t} introuvable sur la carte")
        if legende:
            hs = [(i, x) for i, x in enumerate(p.tok[:8]) if re.fullmatch(r"\d+ m", x)]
            for (i, x), t in zip(hs, (self.eq, self.adv)):
                self.cmp(p, i, entier(x), C[t][legende], f"hauteur moyenne (légende) {t}")
        return C

    def carte_tirs(self, p):
        self._carte(p, [
            (r"(\d+) contrés? +(\d+) hors cadre \(poteaux? compris\)", lambda c: (c['contres'], c['hc']), "contrés / hors cadre"),
            ("TIRS", lambda c: c['tirs'], "tirs (carte)"), ("CADRÉS", lambda c: c['cadres'], "cadrés (carte)"),
            ("BUTS", lambda c: c['buts'], "buts (carte)"), ("DANS LES 10 M", lambda c: f"{c['dix']}/{c['tirs']}", "tirs dans les 10 m"),
        ])

    def carte_gains(self, p):
        self._carte(p, [
            (r"(\d+) récupérations? +(\d+) interceptions?", lambda c: (c['recup'], c['inter']), "récupérations / interceptions"),
            ("GAINS DE BALLE", lambda c: c['gains'], "gains de balle"), ("CAMP ADVERSE", lambda c: f"{c['camp_adv_g']}/{c['pos_g']}", "gains camp adverse"),
            ("DERNIER QUART", lambda c: c['dernier_quart'], "gains dernier quart"), ("HAUTEUR MOY.", lambda c: c['haut_g'], "hauteur moyenne des gains"),
        ], legende='haut_g')

    def carte_pertes(self, p):
        self._carte(p, [
            (r"(\d+) pertes? de balle \(dont (\d+) ballons? rendus?\) +(\d+) passes? loupées?", lambda c: (c['pb'], c['br'], c['pl']), "pertes / ballons rendus / passes loupées"),
            ("BALLONS PERDUS", lambda c: c['perdus'], "ballons perdus"), ("DANS SON CAMP", lambda c: f"{c['son_camp']}/{c['perdus']}", "pertes dans son camp"),
            ("PREMIER QUART", lambda c: c['premier_quart'], "pertes premier quart"), ("HAUTEUR MOY.", lambda c: c['haut_p'], "hauteur moyenne des pertes"),
        ], legende='haut_p')
        # lien avec la page des stats collectives : pertes + passes loupées = ballons perdus
        for t, s in ((self.eq, self.A), (self.adv, self.B)):
            self.verifies += 1
            c = self.M.cartes(t)
            if c['perdus'] != s['pertes'] + s['pl']:
                self.out.append(f"{COR}incohérence entre pages, {t} : {c['perdus']} ballons perdus sur la carte, "
                                f"{s['pertes']} pertes + {s['pl']} passes loupées dans les stats")

    def carte_duels(self, p):
        self._carte(p, [
            (r"(\d+) duels? gagnés? +(\d+) duels? perdus?", lambda c: (c['dg'], c['dp']), "duels gagnés / perdus"),
            ("DUELS GAGNÉS", lambda c: f"{c['dg']}/{c['dg'] + c['dp']}", "duels gagnés"),
            (r"(\d+) %", lambda c: round(100 * c['dg'] / (c['dg'] + c['dp'])) if c['dg'] + c['dp'] else 0, "% de duels gagnés"),
            ("FAUTES SUBIES", lambda c: c['fs'], "fautes subies"), ("CAMP ADVERSE", lambda c: f"{c['camp_adv_d']}/{c['dg'] + c['dp']}", "duels camp adverse"),
        ])

    # -- sur le terrain aux buts (descripteurs T_ du clip But)
    def _terrain_xml(self):
        num = {(t, s['num']): n for t, J in self.JJ.items() for n, s in J.items()}
        buts = []
        for i in sorted((i for i in self.M.I if i['b'] == 'BUT' and i['t'] in (self.eq, self.adv)), key=lambda i: i['s']):
            pres = {self.eq: [], self.adv: []}
            for l in i['lab']:
                m = re.fullmatch(r"T_ ?(\d+) ?\.? ?(.+)", l)
                if m:
                    cand = [(t, n) for (t, k), n in num.items() if k == int(m.group(1))]
                    tn = next(((t, n) for t, n in cand if n == m.group(2).strip()), cand[0] if len(cand) == 1 else None)
                    if tn is None:
                        self.out.append(f"{COR}but {i['t']} : « {l} » ne correspond à aucun joueur du XML")
                        continue
                    pres[tn[0]].append(tn[1])
            for j in self.M.joueurs_de(i):          # gardien coché sans T_ : sur le terrain s'il manque un joueur
                t = self.roster.get(j[1])
                if t and j[1] in self.GK[t] and pres[t] and j[1] not in pres[t] and len(pres[t]) < 5:
                    pres[t].append(j[1])
            buts.append(dict(t=i['t'], pres=pres))
        k = {self.eq: 0, self.adv: 0}
        for b in buts:                               # minute et buteur : la base buteurs (couverture) fait foi
            L = self._couv.get(b['t'], [])
            b['min'], b['buteur'] = L[k[b['t']]] if k[b['t']] < len(L) else (None, None)
            k[b['t']] += 1
        return buts

    def terrain_b(self, p):
        X = self._terrain_xml()
        tok = p.tok
        d = tok.index("LES BUTS") if "LES BUTS" in tok else None
        f = tok.index("JOUEUR") if "JOUEUR" in tok else len(tok)
        if d is None:
            self.out.append(f"{COR}page {p.k:02d}, bloc « LES BUTS » introuvable")
            return
        lus, i = [], d + 1
        while i < f:
            if re.fullmatch(r"\d+'", tok[i]):
                j = i + 1
                while j < f and not re.fullmatch(r"\d+'", tok[j]):
                    j += 1
                lus.append((i, tok[i:j]))
                p.marque(*range(i, j))
                i = j
            else:
                i += 1
        self.verifies += 1
        if len(lus) != len(X):
            self.out.append(f"{COR}page {p.k:02d}, {len(lus)} buts sur la page, {len(X)} dans le XML")
        for (i, bloc), b in zip(lus, X):
            q = f"but {bloc[0]}"
            m = re.fullmatch(r"(.+?)  \((.+)\)", bloc[1]) if len(bloc) > 1 else None
            self.verifies += 3
            if entier(bloc[0]) != b['min']:
                self.out.append(f"{COR}page {p.k:02d}, {q} : la couverture (base buteurs) donne {b['min']}'")
            if not m or self.nom_eq(m.group(2)) != b['t'] or K.n(m.group(1)) != K.n(b['buteur'] or '?'):
                self.out.append(f"{COR}page {p.k:02d}, {q} : « {bloc[1] if len(bloc) > 1 else ''} », attendu {b['buteur']}  ({b['t']})")
            eq_p = b['t'] if b['pres'][b['t']] else next((e for e in (self.eq, self.adv) if b['pres'][e]), b['t'])
            txt = "  ".join(bloc[2:])
            pref = f"{eq_p} : " if eq_p != b['t'] else ""
            if not b['pres'][eq_p]:
                att = "joueurs non cochés"
            else:
                champ = [n for n in b['pres'][eq_p] if n not in self.GK[eq_p]]
                gk = [n for n in b['pres'][eq_p] if n in self.GK[eq_p]]
                att = pref + "  ".join(champ) + (f", GB {gk[0]}" if gk else "")
            if K.n(txt) != K.n(att):
                self.out.append(f"{COR}page {p.k:02d}, {q} : sur le terrain « {txt} », le XML donne « {att} »")
        # tableau pour / contre
        st = {}
        for e in (self.eq, self.adv):
            coche = [b for b in X if b['pres'][e]]
            if not coche:
                continue
            connu = all(b['pres'][e] for b in X if b['t'] != e)
            for b in coche:
                for n in b['pres'][e]:
                    s = st.setdefault(n, dict(e=e, pour=0, contre=0, connu=connu))
                    s['pour' if b['t'] == e else 'contre'] += 1
        i, vus = f + 4, set()
        while i + 4 < len(tok) and re.fullmatch(r"\d+", tok[i]):
            no, nom_l, po, co, pm = tok[i:i + 5]
            nom = re.sub(r" \(GB\)$", "", K.n(nom_l))
            p.marque(*range(i, i + 5))
            s = st.get(nom)
            self.verifies += 1
            if s is None:
                self.out.append(f"{COR}page {p.k:02d}, {nom_l} dans le tableau pour / contre, jamais coché sur le terrain")
            else:
                vus.add(nom)
                att = (str(self.JJ[s['e']][nom]['num']), str(s['pour']), str(s['contre']) if s['connu'] else "–",
                       (f"{'+' if s['pour'] - s['contre'] > 0 else ''}{s['pour'] - s['contre']}") if s['connu'] else "–")
                if (no, po, co, pm) != att:
                    self.out.append(f"{COR}page {p.k:02d}, {nom} : n°/pour/contre/+- {no}/{po}/{co}/{pm}, le XML donne {'/'.join(att)}")
                if nom.endswith('') and (" (GB)" in nom_l) != (nom in self.GK[s['e']]):
                    self.out.append(f"{COR}page {p.k:02d}, {nom} : mention (GB) {'en trop' if ' (GB)' in nom_l else 'manquante'}")
            i += 5
        self.verifies += 1
        if set(st) - vus:
            self.out.append(f"{COR}page {p.k:02d}, absents du tableau pour / contre : {', '.join(sorted(set(st) - vus))}")
        ordre = [n for n in (re.sub(r" \(GB\)$", "", K.n(tok[j + 1])) for j in range(f + 4, i, 5)) if n in st]
        att_o = sorted(ordre, key=lambda n: ((self.eq, self.adv).index(st[n]['e']), -(st[n]['pour'] - st[n]['contre']), n))
        self.verifies += 1
        if ordre != att_o:
            self.out.append(f"{COR}page {p.k:02d}, ordre du tableau pour / contre : par équipe puis par +/-")

    # -- entrées dans le camp adverse (descripteurs Entree_ / Sans_entree)
    def entrees_b(self, p):
        ENT = {'ENTREE_GAUCHE': 'Gauche', 'ENTREE_AXE': 'Axe', 'ENTREE_DROITE': 'Droite', 'SANS_ENTREE': 'Sans entrée'}
        R = {}
        for e in (self.eq, self.adv):
            L = {}
            for i in self.M.I:
                if i['t'] != e:
                    continue
                c = next((ENT[l] for l in i['lab'] if l in ENT), None)
                if c:
                    L[c] = L.get(c, 0) + 1
            if L:
                poss = sum(v[0] for ty, v in self.M.rendement(e)[0].items() if ty in K.TYPES)
                R[e] = dict(L=L, total=sum(L.values()), poss=poss)
        tok = p.tok
        blocs = [j for j in range(len(tok)) if tok[j] == "Gauche" and j + 8 < len(tok) and tok[j + 7] == "sans"]
        self.verifies += 1
        if len(blocs) != len(R):
            self.out.append(f"{COR}page {p.k:02d}, {len(blocs)} terrain(s) d'entrées, le XML a des entrées pour {len(R)} équipe(s)")
        for j, e in zip(blocs, R):
            d = R[e]
            for k, c in enumerate(("Gauche", "Axe", "Droite")):
                x = tok[j + 2 * k + 1]
                n = d['L'].get(c, 0)
                self.cmp(p, j + 2 * k + 1, x, f"{n} ({round(100 * n / d['total'])} %)", f"entrées {c.lower()} {e}")
                p.marque(j + 2 * k)
            self.cmp(p, j + 6, entier(tok[j + 6]), d['L'].get('Sans entrée', 0), f"possessions sans entrée {e}")
            p.marque(j + 7, j + 8)
        for j, x in enumerate(tok):
            e = self.nom_eq(x)
            if not e or e not in R or j < 10:
                continue
            d = R[e]
            autres = d['poss'] - d['total']
            m = re.match(r"(\d+) possessions? parties? de notre moitié\. (?:Les (\d+) autres démarrent|(L'autre) démarre|(Aucune) ne démarre)", tok[j + 1])
            if not m:
                self.out.append(f"{COR}page {p.k:02d}, phrase des possessions de {e} illisible")
                continue
            lu_a = int(m.group(2)) if m.group(2) else (1 if m.group(3) else 0)
            self.cmp(p, j + 1, (int(m.group(1)), lu_a), (d['total'], autres), f"possessions avec entrée / autres {e}")
            p.marque(j + 2)
            sans = d['L'].get('Sans entrée', 0)
            fav = max(("Gauche", "Axe", "Droite"), key=lambda c: d['L'].get(c, 0))
            for k in range(j + 2, min(j + 9, len(tok))):
                if tok[k] == "ENTRÉES CAMP ADVERSE":
                    self.cmp(p, k - 1, tok[k - 1], f"{d['total'] - sans}/{d['total']}", f"entrées camp adverse {e}")
                if tok[k] == "COULOIR FAVORI":
                    self.cmp(p, k - 1, tok[k - 1], fav, f"couloir favori {e}")
            self.note(('possessions', e), p, d['poss'])

    # -- momentum (barres lues dans le dessin du PDF)
    def momentum_b(self, p):
        net = self.M.momentum_basic()
        if net is None:
            self.out.append(f"{COR}page {p.k:02d}, page momentum alors que le XML n'a aucun repère du chrono")
            return
        import pymupdf
        pg = pymupdf.open(self._pdf)[p.k - 1]
        spans = [(s['bbox'], s['text'].strip()) for b in pg.get_text('dict')['blocks'] for l in b.get('lines', [])
                 for s in l['spans'] if s['text'].strip()]
        axe = {int(t[:-1]): (bb[0] + bb[2]) / 2 for bb, t in spans if re.fullmatch(r"\d+'", t) and t in [f"{m}'" for m in range(0, 41, 4)]}
        axe_y = max((bb[1] for bb, t in spans if t == "40'"), default=None)
        if 0 not in axe or 40 not in axe:
            self.out.append(f"{COR}page {p.k:02d}, axe du momentum illisible")
            return
        x_de = lambda m: axe[0] + (axe[40] - axe[0]) * m / 40
        # ligne du zéro : trait horizontal le plus long dans la zone du graphique
        bars = []
        for dr in pg.get_drawings():
            if dr.get('fill') and len(dr['items']) == 1 and dr['items'][0][0] == 're':
                r = dr['rect']
                w = r.width
                if abs(w - 1.7 * (axe[40] - axe[0]) / 40) < 0.8 and r.y1 < axe_y:
                    bars.append((r, tuple(round(c, 2) for c in dr['fill'])))
        if not bars:
            self.out.append(f"{COR}page {p.k:02d}, barres du momentum introuvables")
            return
        # zéro : bord commun des barres (bas des barres du haut, haut des barres du bas)
        from collections import Counter
        bords = Counter([round(r.y1, 1) for r, _ in bars] + [round(r.y0, 1) for r, _ in bars])
        y0 = bords.most_common(1)[0][0]
        lu = [0.0] * 20
        coul = {}
        for r, c in bars:
            k = round(((r.x0 + r.x1) / 2 - axe[0]) / ((axe[40] - axe[0]) / 40) - 1) // 2
            if not 0 <= k < 20:
                continue
            h = (y0 - r.y0) if abs(r.y1 - y0) < 0.3 else -(r.y1 - y0)
            lu[k] = h
            coul.setdefault(c, []).append(h)
        mx_l, mx_x = max(abs(v) for v in lu), max(abs(v) for v in net)
        for k in range(20):
            a, b = (lu[k] / mx_l if mx_l else 0), (net[k] / mx_x if mx_x else 0)
            self.verifies += 1
            if abs(a - b) > 0.02:
                self.out.append(f"{COR}page {p.k:02d}, momentum {2 * k}'-{2 * k + 2}' : barre à {a:+.2f} du maximum, "
                                f"le XML donne {b:+.2f}")
        cs = [c for c, L in coul.items() if all(v > 0 for v in L)], [c for c, L in coul.items() if all(v < 0 for v in L)]
        self.verifies += 1
        if any(len(x) > 1 for x in cs) or set(cs[0]) & set(cs[1]):
            self.out.append(f"{COR}page {p.k:02d}, couleurs des barres du momentum mélangées entre les deux équipes")
        # buts : minute de la base buteurs, du côté de l'équipe qui marque
        ys = [(bb[1] + bb[3]) / 2 for bb, t in spans if re.fullmatch(r"\d+'", t) and bb[1] < axe_y - 2]
        mi = p.tok.index("MI-TEMPS") if "MI-TEMPS" in p.tok else len(p.tok)
        mt = [entier(t) for t in p.tok[mi + 1:] if re.fullmatch(r"\d+'", t)]     # minutes lues, dans l'ordre du PDF
        self.verifies += 1
        if len(mt) != len(ys):
            self.out.append(f"{COR}page {p.k:02d}, {len(mt)} minutes de but lues pour {len(ys)} ballons dessinés")
        lus = sorted((m, self.eq if y < y0 else self.adv) for m, y in zip(mt, ys))
        att = sorted((m, t) for t in (self.eq, self.adv) for m in (self.min_eq or {}).get(t, []))
        self.verifies += 1
        if lus != att:
            self.out.append(f"{COR}incohérence entre pages, buts du momentum page {p.k:02d} {lus}, couverture {att}")
        for j, t in enumerate(p.tok):
            if re.fullmatch(r"\d+'", t):
                p.marque(j)
        ax_lus = [t for t in p.tok if re.fullmatch(r"\d+'", t)][:11]
        self.verifies += 1
        if ax_lus != [f"{m}'" for m in range(0, 41, 4)]:
            self.out.append(f"{COR}page {p.k:02d}, axe du momentum {', '.join(ax_lus)}")

    # -- page des tranches (valeurs après chaque axe)
    def tranches_b(self, p):
        bm = self.min_eq or {self.eq: [], self.adv: []}
        mins = lambda t: bm[t]
        tr = {t: self.M.tranches(t, mins(t), self.M.minute_basic) for t in (self.eq, self.adv)}
        axe = [f"{j * 5 + 1}-{j * 5 + 5}" for j in range(8)]
        debuts = [i for i in range(len(p.tok) - 7) if p.tok[i:i + 8] == axe]
        self.verifies += 1
        if len(debuts) != 3:
            self.out.append(f"{COR}page {p.k:02d}, {len(debuts)} axes de tranches lus au lieu de 3")
        for d, cle in zip(debuts, ('tirs', 'buts', 'pertes')):
            p.marque(*range(d, d + 8))
            vals = p.tok[d + 8:d + 24]
            att = [v for j in range(8) for v in (tr[self.eq][cle][j], tr[self.adv][cle][j])]
            for k, (x, v) in enumerate(zip(vals, att)):
                self.cmp(p, d + 8 + k, entier(x), v, f"{cle} {axe[k // 2]} {(self.eq, self.adv)[k % 2]}")
        chrono = self.M.reperes_chrono() is not None
        lib = "Minutes du chrono du match" if chrono else "Minutes de jeu effectif"
        self.verifies += 1
        if not any(x == lib for x in p.tok):
            self.out.append(f"{COR}page {p.k:02d}, la légende doit dire « {lib} » "
                            f"({'repères du chrono dans le XML' if chrono else 'pas de repère du chrono dans le XML'})")

    # -- lancement
    def lancer(self):
        non = []
        for p in self.pages:
            self.communs(p)
            if p.k == 1:
                self._sur(p, lambda: self.couv_b(p))
                continue
            h = next((f for lib, f in self.PAGES_B if any(t.startswith(lib) for t in p.tok)), None)
            if h is None:
                non.append(p.k)
                continue
            self._sur(p, lambda: getattr(self, h)(p))
        self.coherence()
        for p in self.pages:
            if p.k not in non:
                self._sur(p, lambda: self.textes(p))
        for p in self.pages:
            if p.k not in non and p.restes():
                r = p.restes()
                self.out.append(f"{VER}page {p.k:02d}, nombres non relus par le scanner : {', '.join(r[:12])}{'...' if len(r) > 12 else ''}")
        if non:
            self.out.append(f"{VER}pages non scannées : {', '.join(f'{k:02d}' for k in non)}")
        cor = [m for m in self.out if m.startswith(COR)]
        self.out.append(f"{OK if not cor else COR}{self.verifies} nombres vérifiés contre le XML, {len(cor)} erreur(s)")
        return self.out


def scanner_basic(pdf, xml, eq=None, adv=None):
    s = ScanBasic.__new__(ScanBasic)
    s._xml = xml
    ScanBasic.__init__(s, pdf, xml, eq, adv)
    return s.lancer()
