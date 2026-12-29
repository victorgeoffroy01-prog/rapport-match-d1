"""Pages propres aux bilans de mi-saison (canevas) : À retenir, Qui a joué, Objectif maintien, Les matchs du maintien.
Tout est recalculé depuis la base (buts, passes, feuilles de match, fiches). Ce que la base ne contient pas
(saisons passées, tirs des rapports de match) est signalé « à vérifier », jamais validé en silence."""
import re
from collections import Counter, defaultdict

from .saison_base import net, pct

OK, COR, VER = "OK : ", "À corriger : ", "À vérifier : "
SEP = r"\s*\|?\s*"
NB_J = 22                      # 12 clubs, matchs aller et retour
RELEGUES = 2                   # 11e et 12e descendent


def signe(x):
    return f"+{x}" if x > 0 else str(x).replace("-", "−") if False else str(x)


def res_de(bp, bc):
    return "V" if bp > bc else "N" if bp == bc else "D"


PTS = {"V": 3, "N": 1, "D": 0}


class BilanMixin:
    # ------------------------------------------------------------------ page 1 du bilan : phrases propres
    def bilan_identite(self, p):
        I, F, S = self.i, self.F, self.S
        # « 1ER À CHAQUE JOURNÉE : L'AVANCE SUR LE 2E » : « +3 | J7 | Toulon »
        mo = re.search(r"L'AVANCE SUR LE 2E, EN POINTS((?: \| [+−-]?\d+ \| J\d+ \| [A-Z][\w' ]+?)+) \| [ÉE]galité", p.t)
        if mo:
            lus, att = [], []
            for a, j, c in re.findall(r"\| ([+−-]?\d+) \| J(\d+) \| ([A-Z][\w' ]+?)(?= \||$)", mo.group(1)):
                j = I(j)
                if j > self.J:
                    lus.append((j, None, None)); att.append((j, "journée pas encore jouée", None))
                    continue
                C = S.classement(j)
                lus.append((j, I(a.replace("−", "-")), self._club_lu(c)))
                att.append((j, C[0]["pts"] - C[1]["pts"], C[1]["club"] if C[0]["club"] == self.club else None))
            self.ok(p, mo, [1], lus, att, "avance sur le 2e à chaque journée (et nom du 2e)")
            self.ok(p, None, [], all(S.classement(j)[0]["club"] == self.club for j, _, _ in lus), True, "1er à chaque journée")
        self.tu(p, r"Égalité de points en tête jusqu'à la J(\d+)\. [\w' ]+? est seul devant depuis la J(\d+)", lambda m: self._seul(p, m))
        # 30 secondes
        self.tu(p, r"Niveau : (invaincu|[^.]+?)\. (\d+) points sur (\d+) contre le top 6, (\d+) sur (\d+) contre le reste", lambda m: self.ok(
            p, m, [2, 3, 4, 5], (m.group(1) == "invaincu", I(m.group(2)), I(m.group(3)), I(m.group(4)), I(m.group(5))),
            (m.group(1) != "invaincu" or F["tot"]["D"] == 0, F["top6"]["pts"], 3 * F["top6"]["n"], F["niveaux"]["7e au 12e"]["pts"], 3 * F["niveaux"]["7e au 12e"]["n"]), "niveau (30 secondes)"))
        self.tu(p, r"Points forts : (?:l'|la |le )([a-zé ]+?), (\d+) % des buts \(D1 (\d+) %\)", lambda m: self.ok(
            p, m, [2, 3], (I(m.group(2)), I(m.group(3))), (F["types_p"][self._type_nom(m.group(1))][1], F["types_d1"][self._type_nom(m.group(1))]) if self._type_nom(m.group(1)) else None,
            f"point fort {m.group(1)}"))
        self.tu(p, r"l'attaque ralentit depuis la J(\d+)", lambda m: self._ralentit(p, m))
        self.tu(p, r"(\d+) cartons rouges entre J(\d+) et J(\d+)", lambda m: self._rouges(p, m, 1, 2, 3))
        self.tu(p, r"\(p\. (\d+) et (\d+)\)", lambda m: self._renvoi2(p, m))

    def bilan_fins(self, p):
        I, F, S = self.i, self.F, self.S
        # « 7 POINTS GAGNÉS APRÈS LA 35E | J3, Montpellier | 3-3 → 4-3 | +2 pts | 37e, MEGROUS »
        mo = re.search(r"(\d+) POINTS? (GAGNÉS|PERDUS) APRÈS LA (35)E((?: \| J\d+, [A-Z][\w' ]+? \| \d+-\d+ → \d+-\d+ \| [+−-]\d+ pts? \| [^|]*[^| ])+)", p.t)
        if mo:
            lus, att = [], []
            for j, c, a, b, x, y, e, qui in re.findall(r"\| J(\d+), ([A-Z][\w' ]+?) \| (\d+)-(\d+) → (\d+)-(\d+) \| ([+−-]\d+) pts? \| ([^|]*[^| ])", mo.group(4)):
                d = self._match(I(j))
                fin = [b_ for b_ in d["buts"] if b_["min"] >= 36 and b_["club"] == self.club] if d else []
                qui_l = [(I(mi), "CSC" if n.strip().startswith("CSC") else self.jid(n.strip())) for mi, n in re.findall(r"(\d+)e, ([A-Z][A-Z.' -]+)", qui)]
                lus.append((I(j), self._club_lu(c), I(a), I(b), I(x), I(y), I(e.replace("−", "-")), qui_l))
                if d:
                    s35 = self._score_a(d, 35)
                    att.append((d["j"], d["adv"], s35[0], s35[1], d["bp"], d["bc"], d["pts"] - PTS[res_de(*s35)],
                                [(b_["min"], b_["buteur"]["id"] if b_["buteur"] else "CSC") for b_ in fin]))
            att_tous = []
            for d in sorted(S.de(self.club), key=lambda d: d["j"]):
                s35 = self._score_a(d, 35)
                e = d["pts"] - PTS[res_de(*s35)]
                if e > 0:
                    att_tous.append(d["j"])
            self.ok(p, mo, [1, 3, 4], (lus, sorted(x[0] for x in lus), I(mo.group(1))),
                    (att, att_tous, sum(x[6] for x in att)), "points gagnés après la 35e (matchs, scores, buteurs)")
        self.tu(p, r"Aucun point perdu dans ces 5 minutes", lambda m: self.ok(
            p, None, [], [d["j"] for d in S.de(self.club) if d["pts"] < PTS[res_de(*self._score_a(d, 35))]], [], "aucun point perdu après la 35e"))
        # « SI LES MATCHS S'ARRÊTAIENT À LA 35E | Sporting | 23 | en réalité 21 »
        mo = re.search(r"S'ARRÊTAIENT À LA 35E((?: \| [A-Z][\w' ]+? \| \d+ \| en réalité \d+)+)", p.t)
        if mo:
            p35 = self._points_35()
            vrai = {c["club"]: c["pts"] for c in S.classement()}
            lus = [(self._club_lu(c), I(a), I(b)) for c, a, b in re.findall(r"\| ([A-Z][\w' ]+?) \| (\d+) \| en réalité (\d+)", mo.group(1))]
            cites = {c for c, _, _ in lus}
            reste = max((v for c, v in p35.items() if c not in cites), default=-1)
            vrais_top = {c["club"] for c in S.classement()[:len(lus)]}
            self.ok(p, mo, [1], (lus, all(p35[c] >= reste for c in cites) or cites == vrais_top, [x[1] for x in lus] == sorted((x[1] for x in lus), reverse=True)),
                    ([(c, p35[c], vrai[c]) for c, _, _ in lus], True, True), "points à la 35e de chaque club (les premiers, dans l'ordre)")
        self.tu(p, r"gagner à la (\d+)e", lambda m: self.ok(
            p, m, [1], any(b["min"] == self.i(m.group(1)) for b in F["fin_p"]), True, "but gagnant cité en fin de match"))

    SUJETS2 = [(r"attaque|buts?\b|placée|transition|CPA", "p_attaque"), (r"encaiss|défense", "p_defense"), (r"niveau|top \d", "p_niveau"),
               (r"dernières minutes|35e|fins? de match", "p_fins"), (r"cartons?|rouges?|jaunes?", "p_qui"), (r"[Tt]itre|1er|maintien", "p_titre"),
               (r"[Mm]aintien|relégable", "p_maintien")]

    def _renvoi2(self, p, m):
        I = self.i
        phrase = re.split(r"\. ", p.u[max(0, m.start() - 200):m.start()])[-1]
        permis = {"p_retenir"} | {h for motif, h in self.SUJETS2 if re.search(motif, phrase)}
        h_de = lambda k: next((f for motif, f in self.PAGES if 1 <= k <= len(self.pages) and re.search(motif, " | ".join(self.pages[k - 1].l[:6]))), None)
        cibles = [h_de(I(m.group(k))) for k in (1, 2)]
        self.ok(p, m, [1, 2], all(c in permis for c in cibles), True, f"renvoi « {m.group(0)} » ({', '.join(str(c) for c in cibles)})")

    def _seul(self, p, m):
        I, S = self.i, self.S
        a, b = I(m.group(1)), I(m.group(2))
        eg = [j for j in range(1, self.J + 1) if S.classement(j)[0]["pts"] == S.classement(j)[1]["pts"]]
        self.ok(p, m, [1, 2], (a, b), (max(eg) if eg else 0, (max(eg) if eg else 0) + 1), "égalité en tête puis seul devant")
        self.ok(p, None, [], eg == list(range(1, max(eg) + 1)) if eg else True, True, "égalité en tête sans interruption")

    def _coupure(self, p, j, quoi):
        self.coupure = getattr(self, "coupure", None) or j
        self.ok(p, None, [], j, self.coupure, f"journée de coupure « {quoi} » (la même dans tout le document)")

    def _ralentit(self, p, m):
        j = self.i(m.group(1))
        self._coupure(p, j, "l'attaque ralentit")
        M = self.S.de(self.club)
        av = [d["bp"] for d in M if d["j"] < j]
        ap = [d["bp"] for d in M if d["j"] >= j]
        self.ok(p, m, [1], sum(ap) / len(ap) < sum(av) / len(av) if av and ap else None, True, f"l'attaque ralentit depuis la J{j}")

    def _rouges(self, p, m, gn, ga, gb):
        I = self.i
        R = [r for r in self.S.feuilles if r["club"] == self.club and r["rouge"]]
        js = sorted(r["j"] for r in R)
        self.ok(p, m, [gn, ga, gb], (I(m.group(gn)), I(m.group(ga)), I(m.group(gb))), (len(R), js[0] if js else None, js[-1] if js else None), "cartons rouges")

    # ------------------------------------------------------------------ outils
    def _score_a(self, d, t):
        """score (club, adversaire) à la fin de la minute t"""
        sc = (0, 0)
        for b in d["buts"]:
            if b["min"] <= t:
                sc = b["apres"]
        return sc[d["i"]], sc[1 - d["i"]]

    def _match(self, j, club=None):
        return next((d for d in self.S.de(club or self.club) if d["j"] == j), None)

    def _contre(self, adv, club=None):
        return [d for d in self.S.de(club or self.club) if d["adv"] == adv]

    def _club_lu(self, nom):
        from .documents import club_de
        return club_de(nom)

    def _marque(self, p, mo, g=0):
        """marque tous les chiffres du morceau relu (groupe g de mo)"""
        from .documents import TOUT
        a, z = mo.span(g)
        texte = mo.string
        for x in TOUT.finditer(texte, a, z):
            p.vus.add(p.carte[x.start()] if texte is p.u else x.start())

    def _hors_base(self, p, mo, quoi):
        self._marque(p, mo)
        self.out.append(f"{VER}page {p.k:02d}, {quoi} : hors de la base, à vérifier par Victor")

    # ------------------------------------------------------------------ page À retenir
    def p_retenir(self, p):
        I, F, S = self.i, self.F, self.S
        M = sorted(S.de(self.club), key=lambda d: d["j"])
        self.tu(p, r"Ce qui ressort des (\d+) premiers matchs", lambda m: self.ok(p, m, [1], I(m.group(1)), len(M), "nombre de matchs"))
        # 1. écart de buts à chaque match : « -5 | J1 | -1 | J2 ... »
        ec = list(re.finditer(r"(?:^|\| )([+−-]?\d+) \| J(\d+)(?= \|)", p.t))
        if ec:
            lus = [(I(x.group(2)), I(x.group(1).replace("−", "-"))) for x in ec]
            self.ok(p, None, [], lus, [(d["j"], d["bp"] - d["bc"]) for d in M], "écart de buts à chaque match")
            for x in ec:
                self._marque(p, x)
        D = [d for d in M if d["res"] == "D"]
        self.tu(p, r"Sur (\d+) défaites, (\d+) se jouent à 1 ou 2 buts", lambda m: [self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (len(D), sum(d["bc"] - d["bp"] <= 2 for d in D)), "défaites à 1 ou 2 buts"),
            self._marque(p, m)])
        self.tu(p, r"Seuls ([A-Z][\w' ]+?) et ([A-Z][\w' ]+?) les ont vraiment dominés", lambda m: self.ok(
            p, m, [], sorted(filter(None, (self._club_lu(m.group(1)), self._club_lu(m.group(2))))),
            sorted(d["adv"] for d in D if d["bc"] - d["bp"] >= 3), "défaites lourdes (3 buts ou plus)"))
        # 2. marquer en premier
        P1 = [d for d in M if d["premier"]]
        self.tu(p, r"Marquer en premier [^.]*?(?:aux |à |au )?[\w' ]+? [A-Z][\w']+ (\d+) victoires? sur (\d+) En D1", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (sum(d["res"] == "V" for d in P1), len(P1)), "victoires quand ils marquent en premier"))
        tous = [d for d in S.vu if d["premier"] and d["j"] <= self.J]
        taux = sum(d["res"] == "V" for d in tous) / len(tous) if tous else 0
        self.tu(p, r"En D1 (\d+) victoires? sur (\d+)", lambda m: self.ok(
            p, m, [1, 2], round(taux * I(m.group(2))), I(m.group(1)), f"en D1 quand on marque en premier ({pct(sum(d['res'] == 'V' for d in tous), len(tous))} %)"))
        if re.search(r"l'adversaire revient toujours", p.u):
            rev = [d for d in P1 if any(self._score_a(d, b["min"])[0] <= self._score_a(d, b["min"])[1] for b in d["buts"][1:])]
            self.ok(p, None, [], len(rev), len(P1), "« l'adversaire revient toujours »")
        # 3. et 4. deux périodes : « J1 à J6 | 6 sur 23 | J7 à J11 | 9 sur 18 | Buts encaissés sur attaque placée ... »
        for mo in re.finditer(r"J(\d+) à J(\d+) (\d+) sur (\d+) J(\d+) à J(\d+) (\d+) sur (\d+) (.{0,90})", p.u):
            self._periodes(p, mo)
        # numéros des blocs 1 à 5
        bl = list(re.finditer(r"(?:^|\. \| |\. |Ce qui ressort des \d+ premiers matchs\. \| )(\d) \| (?=[A-ZÉ]|\d+ [a-z])", p.t))
        if bl:
            self.ok(p, None, [], [I(x.group(1)) for x in bl], list(range(1, len(bl) + 1)), "numéros des blocs")
            p.vus.update(x.start(1) for x in bl)
        # bilan Laval : variantes
        V = [d for d in M if d["res"] == "V"]
        self.tu(p, r"(\d+) victoires sur (\d+) avec un seul but d'avance", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (sum(d["bp"] - d["bc"] == 1 for d in V), len(V)), "victoires d'un but"))
        self.tu(p, r"Aucune défaite\.", lambda m: self.ok(p, None, [], sum(d["res"] == "D" for d in M), 0, "aucune défaite"))
        moi = S.classement()
        pts = next(c["pts"] for c in moi if c["club"] == self.club)
        p35 = self._points_35()
        self.tu(p, r"(\d+) points gagnés dans les 5 dernières minutes À la (35)e (\d+) pts À la fin (\d+) pts", lambda m: self.ok(
            p, m, [1, 2, 3, 4], (I(m.group(1)), I(m.group(3)), I(m.group(4))), (pts - p35[self.club], p35[self.club], pts), "points à la 35e et à la fin"))
        self.tu(p, r"s'arrêtaient à la 35e, (?:le |la |les |l')?([A-Z][\w' ]+?) serait (\d+)(?:er|e) avec (\d+) points", lambda m: self.ok(
            p, m, [2, 3], (self._club_lu(m.group(1)), I(m.group(2)), I(m.group(3))),
            (max(p35, key=p35.get), 1, max(p35.values())) if I(m.group(2)) == 1 else None, "1er si les matchs s'arrêtaient à la 35e"))
        self.tu(p, r"Détail en page (\d+)", lambda m: self.ok(p, m, [1], True, True, ""))
        self.tu(p, r"J1 à J(\d+) (\d+,\d) J(\d+) à J(\d+) (\d+,\d) Buts marqués par match\. La défense, elle, tient : (\d+,\d) buts encaissés puis (\d+,\d)", lambda m: self._moy_periodes(p, m))
        mo = re.search(r"APRÈS (\d+) MATCHS (\d{4})-(\d{4}) (\d{4})-(\d{4}) Points (\d+) (\d+) Buts marqués (\d+) (\d+) Buts encaissés (\d+) (\d+)", p.u)
        if mo:
            t = F["tot"]
            self.ok(p, mo, [1, 6, 8, 10], (I(mo.group(1)), I(mo.group(7)), I(mo.group(9)), I(mo.group(11))), (len(M), t["pts"], F["bp"], F["bc"]), "saison en cours (après N matchs)")
            self._hors_base(p, mo, f"saison {mo.group(2)}-{mo.group(3)} ({mo.group(6)} pts, {mo.group(8)} buts marqués, {mo.group(10)} encaissés)")
            x = re.search(r"Même bilan, (\d+) victoires et (\d+) nuls, même défense\. La différence est devant : (\d+) buts de (moins|plus)", p.u)
            if x:
                self.ok(p, x, [1, 2, 3], (I(x.group(1)), I(x.group(2)), I(x.group(3)), x.group(4)),
                        (t["V"], t["N"], abs(I(mo.group(8)) - F["bp"]), "moins" if F["bp"] < I(mo.group(8)) else "plus"), "comparaison avec l'an dernier")
                self.ok(p, None, [], (I(mo.group(6)), I(mo.group(10))), (t["pts"], F["bc"]), "« même bilan, même défense » : points et buts encaissés de l'an dernier")
        self.tu(p, r"([A-Z][A-Z.' -]+?), la plaque tournante Avec lui (\d+,\d) Sans lui (\d+,\d) Buts par match\. Il marque ou fait marquer (\d+) des (\d+) buts\. Absent à la ((?:J\d+(?: et à la | et |, )?)+) : (.+?)\.", lambda m: self._avec_sans(p, m))
        # 5. buts encaissés après la 35e : « Avion | 13 | Montpellier | 11 ... | Buts encaissés après la 35e minute »
        mo = re.search(r"craquent[^|]*\|((?: [A-Z][\w' ]+? \| \d+ \|)+) Buts encaissés après la 35e", p.t)
        if mo:
            lus = [(self._club_lu(c), I(n)) for c, n in re.findall(r" ([A-Z][\w' ]+?) \| (\d+) \|", mo.group(1))]
            att = [(c, sum(b["min"] >= 36 and b["club"] != c for d in S.de(c) for b in d["buts"])) for c, _ in lus]
            self.ok(p, mo, [1], lus, att, "buts encaissés après la 35e par club")
            self.ok(p, None, [], [n for _, n in lus], sorted((n for _, n in lus), reverse=True), "ordre du classement des buts encaissés après la 35e")

    def _points_35(self):
        """points de chaque club si les matchs s'arrêtaient à la fin de la 35e (scores du terrain)"""
        out = defaultdict(int)
        for d in self.S.vu:
            if d["j"] <= self.J:
                out[d["club"]] += PTS[res_de(*self._score_a(d, 35))]
        return out

    def _moy_periodes(self, p, m):
        from .documents import dec
        I = self.i
        M = self.S.de(self.club)
        a, b, c = I(m.group(1)), I(m.group(3)), I(m.group(4))
        self._coupure(p, b, "J1 à J.. puis J.. à J..")
        P1, P2 = [d for d in M if d["j"] <= a], [d for d in M if b <= d["j"] <= c]
        moy = lambda L, k: dec(sum(d[k] for d in L) / len(L)) if L else None
        self.ok(p, m, range(1, 8), (a, b, c, m.group(2), m.group(5), m.group(6), m.group(7)),
                (b - 1, a + 1, self.J, moy(P1, "bp"), moy(P2, "bp"), moy(P1, "bc"), moy(P2, "bc")), "buts par match avant et après")

    def _avec_sans(self, p, m):
        from .documents import dec
        I, F, S = self.i, self.F, self.S
        i = self.jid(m.group(1))
        M = {d["j"]: d for d in S.de(self.club)}
        avec = {r["j"] for r in S.feuilles if r["club"] == self.club and r["id"] == i and r["joue"]}
        sans = sorted(set(M) - avec)
        moy = lambda js: dec(sum(M[j]["bp"] for j in js) / len(js)) if js else None
        lus_abs = [I(x) for x in re.findall(r"J(\d+)", m.group(6))]
        res = m.group(7)
        self.ok(p, m, [2, 3, 4, 5, 6], (m.group(2), m.group(3), I(m.group(4)), I(m.group(5)), lus_abs),
                (moy(avec), moy(sans), F["buteurs"].get(i, 0) + F["passeurs"].get(i, 0), F["bp"], sans), f"avec et sans {m.group(1)}")
        x = re.match(r"(deux|trois|\d+) victoires (\d+)-(\d+)", res)
        if x:
            self.ok(p, m, [7], all(M[j]["res"] == "V" and (M[j]["bp"], M[j]["bc"]) == (I(x.group(2)), I(x.group(3))) for j in sans), True, "résultats sans lui")

    def _periodes(self, p, mo):
        I, S = self.i, self.S
        a1, b1, n1, t1, a2, b2, n2, t2, leg = (mo.group(k) for k in range(1, 10))
        enc = re.search(r"encaissés sur ([a-zé ]+?)[.,]", leg)
        mar = re.search(r"Buts (?:des |du |de )?[\w' ]+? en ([a-zé ]+?)[.,]", leg)
        cote, lib = ("c", enc.group(1)) if enc else ("p", mar.group(1)) if mar else (None, None)
        t = self._type_nom(lib) if lib else None
        if not t:
            self.out.append(f"{COR}page {p.k:02d}, comparaison de périodes « {mo.group(0)[:60]} » : type d'action non reconnu")
            return
        def compte(a, b):
            L = [x for d in S.de(self.club) if I(a) <= d["j"] <= I(b) for x in d["buts"] if (x["club"] == self.club) == (cote == "p")]
            return sum(x["type"] == t for x in L), len(L)
        att = compte(a1, b1) + compte(a2, b2)
        self.ok(p, mo, range(1, 9), (I(n1), I(t1), I(n2), I(t2)), att, f"{lib} {'encaissés' if cote == 'c' else 'marqués'} J{a1}-J{b1} et J{a2}-J{b2}")
        self.ok(p, None, [], (I(a1), I(b2), I(a2)), (1, self.J, I(b1) + 1), "périodes qui se suivent et couvrent J1 à J" + str(self.J))
        # « Depuis la J7 » : début de la 2e période
        fen = re.split(r" J\d+ à J\d+ ", mo.string[mo.end(8):])[0]
        for x in re.finditer(r"[Dd]epuis la J(\d+)", fen):
            self.ok(p, None, [], I(x.group(1)), I(a2), "« depuis la J.. » = début de la 2e période")
            p.vus.add(p.carte[mo.end(8) + x.start(1)])
        # proportions dites en mots juste après
        r1, r2 = att[0] / att[1] if att[1] else 0, att[2] / att[3] if att[3] else 0
        mots = mo.string[mo.end(8):mo.end(8) + 220]
        mots = re.split(r" J\d+ à J\d+ ", mots)[0]
        for motif, r in ((r"[Ll]a moitié", r1), (r"un but encaissé sur deux|un but sur deux", r2), (r"moins d'un sur quatre", r2)):
            if re.search(motif, mots):
                bon = abs(r - 0.5) < 1e-9 if "moitié" in motif or "deux" in motif else r < 0.25
                self.ok(p, None, [], bon, True, f"« {re.search(motif, mots).group(0)} » ({round(100 * r)} %)")

    # ------------------------------------------------------------------ page Qui a joué (feuilles de match)
    def p_qui(self, p):
        I, F, S = self.i, self.F, self.S
        from .documents import dec
        R = [r for r in S.feuilles if r["club"] == self.club and r["j"] <= self.J]
        M = sorted({r["j"] for r in R})
        par = defaultdict(lambda: dict(m=0, t=0, e=0, y=0, r=0, num=None))
        for r in R:
            q = par[r["id"]]
            q["num"] = r["num"]
            q["y"] += r["jaunes"]
            q["r"] += r["rouge"]
            if r["joue"]:
                q["m"] += 1
                q["t" if r["titu"] else "e"] += 1
        alignes = [i for i, q in par.items() if q["m"]]
        self.tu(p, r"(\d+) joueurs utilisés en (\d+) matchs", lambda m: self.ok(p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (len(alignes), len(M)), "joueurs utilisés"))
        self.tu(p, r"JOUEURS UTILISÉS (\d+) en (\d+) matchs", lambda m: self.ok(p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (len(alignes), len(M)), "joueurs utilisés (encadré)"))
        self.tu(p, r"(\d+) joueurs alignés en (\d+) matchs", lambda m: self.ok(p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (len(alignes), len(M)), "joueurs alignés"))
        self.tu(p, r"JOUEURS ALIGNÉS (\d+) sur (\d+) matchs", lambda m: self.ok(p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (len(alignes), len(M)), "joueurs alignés (encadré)"))
        chaque = sorted(i for i in alignes if par[i]["m"] == len(M))
        self.tu(p, r"PRÉSENTS À CHAQUE MATCH (\d+) ([A-Z][A-Z, .'-]+?) (?:BUTEURS|CARTONS)", lambda m: self.ok(
            p, m, [1], (I(m.group(1)), sorted(self.jid(x.strip()) for x in m.group(2).split(","))), (len(chaque), chaque), "présents à chaque match"))
        dec_ = [i for i in alignes if F["buteurs"].get(i, 0) + F["passeurs"].get(i, 0)]
        self.tu(p, r"BUTEURS OU PASSEURS (\d+) sur (\d+) joueurs alignés", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (len(dec_), len(alignes)), "buteurs ou passeurs"))
        jaunes, rouges = sum(q["y"] for q in par.values()), sum(q["r"] for q in par.values())
        self.tu(p, r"CARTONS JAUNES (\d+) (aucun rouge|(\d+) rouges?)", lambda m: self.ok(
            p, m, [1, 3], (I(m.group(1)), I(m.group(3)) if m.group(3) else 0), (jaunes, rouges), "cartons"))
        maxj = max((q["y"] for q in par.values()), default=0)
        self.tu(p, r"CARTONS JAUNES (\d+) ([A-Z][A-Z.' -]+?) : (\d+)", lambda m: self.ok(
            p, m, [1, 3], (I(m.group(1)), I(m.group(3)), par.get(self.jid(m.group(2)), {}).get("y")), (jaunes, maxj, maxj), "cartons jaunes (et le plus averti)"))
        self.tu(p, r"CARTONS ROUGES (\d+) de la J(\d+) à la J(\d+)", lambda m: self._rouges(p, m, 1, 2, 3))
        mo = re.search(r"(\d+) rouges en (\d+) matchs : (.+?)\. Chacun a manqué le match suivant", p.u)
        if mo:
            R = sorted((r["j"], r["id"]) for r in S.feuilles if r["club"] == self.club and r["rouge"])
            lus = sorted((I(j), self.jid(n.strip())) for n, j in re.findall(r"([A-Z][A-Z.' -]+?) \(J(\d+)\)", mo.group(3)))
            manque = all(not any(r["joue"] and r["id"] == i and r["j"] == j + 1 and r["club"] == self.club for r in S.feuilles) for j, i in R)
            self.ok(p, mo, [1, 2, 3], (I(mo.group(1)), I(mo.group(2)), lus, True), (len(R), len({j for j, _ in R}), R, manque), "rouges et match suivant manqué")
        # tableau : numéro | NOM | matchs | titulaire | entré | buts | passes | B+P par match | jaunes
        vus = []
        for m in re.finditer(r"\| (\d+)(?: \| | )([A-Z][A-Z.' -]+?) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \| (\d+) \| (\d+(?:,\d)?) \| (\d+)(?= \|)|\| (\d+)(?: \| | )([A-Z][A-Z.' -]+?) \| (0) \| (0) \| (0) \| (0) \| (0) \| (0)(?= \| [A-Z])", p.t):
            if m.group(10):        # joueur jamais entré : pas de colonne B+P par match
                i = self.jid(m.group(11))
                q = par.get(i)
                self.ok(p, m, range(10, 18), (I(m.group(10)), 0, 0, 0, F["buteurs"].get(i, 0), F["passeurs"].get(i, 0), 0),
                        (q["num"], q["m"], q["t"], q["e"], 0, 0, q["y"]) if q else None, f"ligne de {m.group(11)}")
                vus.append(i)
                continue
            i = self.jid(m.group(2))
            q = par.get(i)
            b, pd = F["buteurs"].get(i, 0), F["passeurs"].get(i, 0)
            att = (q["num"], q["m"], q["t"], q["e"], b, pd, dec((b + pd) / q["m"]).replace(",0", "") if q["m"] else "0", q["y"]) if q else None
            self.ok(p, m, range(1, 10), (I(m.group(1)), I(m.group(3)), I(m.group(4)), I(m.group(5)), I(m.group(6)), I(m.group(7)),
                                         m.group(8).replace(",0", ""), I(m.group(9))), att, f"ligne de {m.group(2)}")
            vus.append(i)
        tous = sorted(par)
        if vus:
            self.ok(p, None, [], sorted(vus), tous, "tous les joueurs de la feuille dans le tableau")
            ordre = sorted(vus, key=lambda i: (-par[i]["m"], -par[i]["t"]))
            self.ok(p, None, [], [par[i]["m"] for i in vus], [par[i]["m"] for i in ordre], "tableau trié par matchs joués")
        # les plus présents : « A, B, C (11), D, E (10). »
        mo = re.search(r"Les plus présents (.+?)\.(?: |$)", p.u)
        if mo:
            lus = [(self.jid(n.strip()), I(g)) for bloc, g in re.findall(r"([A-Z][A-Z, '-]+?) \((\d+)\)", mo.group(1)) for n in bloc.split(",") if n.strip()]
            top = sorted({q["m"] for q in par.values() if q["m"]}, reverse=True)[:len({g for _, g in lus})]
            att = sorted((i, q["m"]) for i, q in par.items() if q["m"] in top)
            self.ok(p, mo, [1], sorted(lus), att, "les plus présents")
        mo = re.search(r"Les plus décisifs par match \((\d+) matchs minimum\) (.+?) but ou passe par match", p.u)
        if mo:
            mini = I(mo.group(1))
            lus = [(self.jid(n.strip()), v) for n, v in re.findall(r"([A-Z][A-Z' -]+?) (\d+,\d)", mo.group(2))]
            cand = sorted(((i, (F["buteurs"].get(i, 0) + F["passeurs"].get(i, 0)) / q["m"]) for i, q in par.items() if q["m"] >= mini), key=lambda t: -t[1])
            att = [(i, dec(v)) for i, v in cand[:len(lus)]]
            self.ok(p, mo, [1, 2], lus, att, "les plus décisifs par match")

    # ------------------------------------------------------------------ page Objectif maintien
    def p_maintien(self, p):
        I, F, S = self.i, self.F, self.S
        C = S.classement()
        R = {c["club"]: c for c in C}
        moi = R[self.club]
        reste = NB_J - self.J
        self.tu(p, r"(\d+) POINTS À PRENDRE en (\d+) matchs retour", lambda m: self.ok(p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (3 * reste, reste), "points à prendre au retour"))
        # bas du classement : « 8e | Avion | 11 pts | 5 points devant »
        for m in re.finditer(r"(\d+)(?:er|e) ([A-Z][\w' ]+?) (\d+) pts (\d+ points? devant|\d+ points? derrière|Même total|Relégables?|En tête)", p.u):
            c = self._club_lu(m.group(2))
            r = R.get(c)
            if not r:
                self.ok(p, m, [1, 3], m.group(2), None, "club du bas de classement")
                continue
            e = r["pts"] - moi["pts"]
            if c == self.club and m.group(4) == "En tête":
                quoi = "En tête" if r["rang"] == 1 else "pas en tête"
            elif c == self.club:
                quoi = "Relégables" if r["rang"] > 12 - RELEGUES else "Maintenus"
            else:
                quoi = "Même total" if e == 0 else f"{abs(e)} point{'s' if abs(e) > 1 else ''} {'devant' if e > 0 else 'derrière'}"
            lu = m.group(4)
            self.ok(p, m, [1, 3, 4], (I(m.group(1)), I(m.group(3)), lu.rstrip("s") if lu.startswith("Relégable") else lu),
                    (r["rang"], r["pts"], quoi.rstrip("s") if quoi.startswith("Relégable") else quoi), f"bas de classement, {m.group(2)}")
        self.tu(p, r"\b([A-Z][\w']+(?: [A-Z][\w']+){0,2}) est devant (?:les |le |la |l')?([A-Z][\w']+(?: [A-Z][\w']+){0,2}) avec le même total : ils ont gagné le match aller (\d+)-(\d+)", lambda m: self._devant(p, m))
        self.tu(p, r"Les (\d+) points de l'aller", lambda m: self.ok(p, m, [1], I(m.group(1)), moi["pts"], "points de l'aller"))
        # repères des saisons passées : hors base ; on vérifie le calcul « +14 points » et l'exemple V/N
        for m in re.finditer(r"(?:Saison (\d{4})-(\d{4}) : ([A-Z][\w' ]+?) se maintient avec|(?:Passer devant|Refaire) [^:]*?(\d{4})-(\d{4}) :) (\d+) points \+(\d+) points Par exemple ((?:[VND](?: |$))+)", p.u):
            an = (m.group(1) or m.group(4)) + "-" + (m.group(2) or m.group(5))
            self._hors_base(p, m, f"saison {an}, {m.group(6)} points")
            ex = m.group(8).split()
            self.ok(p, None, [], (I(m.group(7)), sum(PTS[x] for x in ex), len(ex) <= reste), (I(m.group(6)) - moi["pts"], I(m.group(7)), True),
                    f"calcul « +{m.group(7)} points » (saison {an})")
            self.cibles = getattr(self, "cibles", []) + [I(m.group(7))]
        self.tu(p, r"Repère : (\d{4})-(\d{4}), la dernière saison à (\d+) clubs et (\d+) matchs \(([^)]+)\)", lambda m: [self._hors_base(p, m, "repère 2024-2025"),
                self.ok(p, None, [], (I(m.group(3)), I(m.group(4))), (12, NB_J), "D1 à 12 clubs et 22 matchs")])
        self.tu(p, r"L'objectif : (\d+) points minimum sur (\d+), (\d+) dans l'idéal", lambda m: self.ok(
            p, m, [1, 2, 3], (sorted([I(m.group(1)), I(m.group(3))]), I(m.group(2))), (sorted(getattr(self, "cibles", [])), 3 * reste), "objectif de points au retour"))
        self.tu(p, r"[\w' ]+? a pris (\d+) points sur (\d+) à domicile", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["DOM"]["pts"], 3 * F["DOM"]["n"]), "points à domicile"))
        # règlement et palmarès : hors base
        mo = re.search(r"POURQUOI FINIR 1ER (.+?) La 1re place", p.u)
        if mo:
            num = [I(x) for x in re.findall(r"(?:^| )(\d) (?=[A-Z])", mo.group(1))]
            self.ok(p, None, [], num, list(range(1, len(num) + 1)), "numéros des raisons")
            self._hors_base(p, mo, "règlement des play-offs (dates, format)")
        mo = re.search(r"LES (\d+) DERNIÈRES FINALES : [^|]*?((?: Finale \d{4} \d+-\d+ \+\d+ écart)+)", p.u)
        if mo:
            L = re.findall(r"Finale (\d{4}) (\d+)-(\d+) \+(\d+) écart", mo.group(2))
            self.ok(p, None, [], [I(e) for _, a, b, e in L], [I(a) - I(b) for _, a, b, e in L], "écarts des finales (calcul)")
            self.ok(p, None, [], I(mo.group(1)), len(L), "nombre de finales")
            an = [I(a) for a, _, _, _ in L]
            self.ok(p, None, [], an, list(range(an[0], an[0] + len(an))) if an else [], "années des finales qui se suivent")
            self._hors_base(p, mo, "scores des finales passées")
        self.tu(p, r"(\d+) titres de suite, un (\d+)e en vue", lambda m: [self._hors_base(p, m, "palmarès"),
                self.ok(p, None, [], I(m.group(2)), I(m.group(1)) + 1, "titres de suite puis le suivant")])
        self.tu(p, r"\((\d+) clubs en (\d{4})-(\d{4}), non comptée\)", lambda m: self._hors_base(p, m, "saison à 11 clubs"))
        # critères d'égalité (règlement) : numérotés 1 à 4
        mo = re.search(r"QUI PASSE DEVANT \? (1) Points dans les deux matchs entre eux (2) Différence de buts dans ces deux matchs (3) Différence générale sur toute la saison (4) Buts marqués sur toute la saison", p.u)
        if mo:
            self._marque(p, mo)
        self.tu(p, r"Repère : le total du (\d+)e, dernier club maintenu, sur les deux dernières saisons à (\d+) clubs", lambda m: [self._hors_base(p, m, "repère des saisons passées"),
                self.ok(p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (12 - RELEGUES, 12), "dernier club maintenu dans une D1 à 12")])
        self.tu(p, r"L'objectif : (\d+) à (\d+) points au retour, au moins le double de l'aller", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)) >= 2 * moi["pts"], [I(m.group(1)), I(m.group(2))]), (True, sorted(getattr(self, "cibles", []))), "objectif « au moins le double de l'aller »"))
        # les 5 dernières minutes : « J2 | 3-3 → 3-4 | -1 pt »
        lig = list(re.finditer(r"J(\d+) (\d+)-(\d+) → (\d+)-(\d+) ([+−-]\d+) pts?", p.u))
        att = []
        for d in sorted(S.de(self.club), key=lambda d: d["j"]):
            a = self._score_a(d, 35)
            e = d["pts"] - PTS[res_de(*a)]
            if e:
                att.append((d["j"], a[0], a[1], d["bp"], d["bc"], e))
        if lig:
            lus = [(I(x.group(1)), I(x.group(2)), I(x.group(3)), I(x.group(4)), I(x.group(5)), I(x.group(6).replace("−", "-"))) for x in lig]
            self.ok(p, None, [], lus, att, "score à la 35e puis score final")
            for x in lig:
                self._marque(p, x)
        tot = sum(x[-1] for x in att)
        self.tu(p, r"LES 5 DERNIÈRES MINUTES (COÛTENT|RAPPORTENT) (\d+) POINTS?", lambda m: self.ok(
            p, m, [2], (m.group(1), I(m.group(2))), ("COÛTENT" if tot < 0 else "RAPPORTENT", abs(tot)), "bilan des 5 dernières minutes"))
        self.tu(p, r"s'arrêtaient à la 35e, ils auraient (\d+) points au lieu de (\d+)", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (moi["pts"] - tot, moi["pts"]), "points à la 35e"))

    def _devant(self, p, m):
        I = self.i
        a, b = self._club_lu(m.group(1)), self._club_lu(m.group(2))
        R = self.S.rangs()
        pts = {c["club"]: c["pts"] for c in self.S.classement()}
        d = next((x for x in self._contre(b, a)), None)
        self.ok(p, m, [3, 4], (R.get(a, 99) < R.get(b, 0), pts.get(a) == pts.get(b), (I(m.group(3)), I(m.group(4)))),
                (True, True, (d["bp"], d["bc"]) if d else None), f"{m.group(1)} devant {m.group(2)} (même total, match aller)")

    # ------------------------------------------------------------------ page Les matchs du maintien
    def p_matchs_maintien(self, p):
        I, F, S = self.i, self.F, self.S
        R = S.rangs()
        C = {c["club"]: c for c in S.classement()}
        rivaux = []
        bloc = re.search(r"selon le retour : (?:ADVERSAIRE ALLER [^,]*, À ÉGALITÉ DE POINTS EN FIN DE SAISON )?(.+?) Différence générale aujourd'hui", p.u)
        if bloc:
            NOM = r"[A-Z][\w']+(?: [A-Z][\w']+)?"
            motif = re.compile(r"(" + NOM + r") (\d+)(?:er|e) (à l'extérieur|à domicile) (\d+)-(\d+) (Nul|Perdu|Gagné) (.+?)(?= " + NOM + r" \d+(?:er|e) à |$)")
            for m in motif.finditer(p.u, bloc.start(1), bloc.end(1)):
                c = self._club_lu(m.group(1))
                d = next(iter(self._contre(c)), None) if c else None
                rivaux.append(c)
                if not d:
                    self.ok(p, m, [2, 4, 5], m.group(1), None, "rival")
                    continue
                lieu_retour = "à domicile" if d["lieu"] == "EXT" else "à l'extérieur"
                self.ok(p, m, [2, 4, 5], (I(m.group(2)), m.group(3), I(m.group(4)), I(m.group(5)), m.group(6)),
                        (R[c], lieu_retour, d["bp"], d["bc"], {"N": "Nul", "D": "Perdu", "V": "Gagné"}[d["res"]]), f"match aller contre {m.group(1)}")
                self._retour(p, m, c, d)
        self.tu(p, r"(\d+) MATCHS CONTRE LE TOP (\d+)", lambda m: self.ok(
            p, m, [1, 2], I(m.group(1)), len([c for c in rivaux if c and R[c] <= I(m.group(2))]), "matchs contre le top"))
        self.tu(p, r"(\d+) MATCHS QUI COMPTENT DOUBLE", lambda m: self.ok(p, m, [1], I(m.group(1)), len(rivaux), "matchs qui comptent double"))
        self.tu(p, r"Les (\d+) matchs qui pèsent le plus", lambda m: self.ok(p, m, [1], I(m.group(1)), len(rivaux), "matchs qui pèsent le plus"))
        self.tu(p, r"Les (\d+) rivaux directs", lambda m: self.ok(p, m, [1], I(m.group(1)), len(rivaux), "rivaux directs"))
        # différence générale : « -8 | -12 | ... » (logos à la place des noms)
        mo = re.search(r"Différence générale aujourd'hui\. (.+?)\. ((?:L )?[+−-]?\d+(?: (?:L )?[+−-]?\d+)+) (?=Les \d+ rivaux|LES \d+ MATCHS RETOUR)", p.u)
        if mo:
            lus = [I(x.replace("−", "-")) for x in re.findall(r"[+−-]?\d+", mo.group(2))]
            gr = [self.club] + [c for c in rivaux if c]
            att = sorted((C[c]["bp"] - C[c]["bc"] for c in gr), reverse=True)
            self.ok(p, mo, [2], lus, att, "différences générales (club et rivaux)")
            moi = C[self.club]["bp"] - C[self.club]["bc"]
            phr = mo.group(1)
            for x in re.finditer(r"Égalité avec ([A-Z][\w' ]+?)(?:,|$| mieux)", phr):
                c = self._club_lu(x.group(1))
                self.ok(p, None, [], C[c]["bp"] - C[c]["bc"] if c else None, moi, f"égalité de différence avec {x.group(1)}")
            x = re.search(r"^(?:Le |La |Les |L')?([A-Z][\w' ]+?) est loin devant$", phr)
            if x:
                c = self._club_lu(x.group(1))
                dd = sorted((C[k]["bp"] - C[k]["bc"] for k in gr), reverse=True)
                self.ok(p, None, [], (c in gr and C[c]["bp"] - C[c]["bc"] == dd[0], dd[0] - dd[1] >= 10 if len(dd) > 1 else True), (True, True), f"{x.group(1)} loin devant (différence)")
            x = re.search(r"mieux que (.+)$", phr)
            if x:
                for n in re.split(r",| et ", x.group(1)):
                    c = self._club_lu(n.strip())
                    self.ok(p, None, [], c is not None and C[c]["bp"] - C[c]["bc"] < moi, True, f"meilleure différence que {n.strip()}")
        # les matchs retour : « 6 | à domicile | Laval 1er | ... | 5 | à l'extérieur | ... »
        mo = re.search(r"LES (\d+) MATCHS RETOUR (?:Top \d+ )?(\d+) à domicile (.+?) (\d+) à l'extérieur (.+?) (\d+) PRIORITÉS", p.u)
        if mo:
            M = S.de(self.club)
            att_dom = sorted((d["adv"], R[d["adv"]]) for d in M if d["lieu"] == "EXT")
            att_ext = sorted((d["adv"], R[d["adv"]]) for d in M if d["lieu"] == "DOM")
            lus = lambda t: sorted((self._club_lu(n), I(r)) for n, r in re.findall(r"([A-Z][\w' ]+?) (\d+)(?:er|e)", t))
            self.ok(p, mo, [1, 2, 3, 4, 5], (I(mo.group(1)), I(mo.group(2)), lus(mo.group(3)), I(mo.group(4)), lus(mo.group(5))),
                    (NB_J - self.J, len(att_dom), att_dom, len(att_ext), att_ext), "matchs retour")
        # priorités
        pr = re.search(r"(\d+) PRIORITÉS POUR LE (?:MAINTIEN|TITRE) (.+?) @victorfutsalpro", p.u)
        if pr:
            num = [I(x) for x in re.findall(r"(?:^| )(\d) [A-Z]", pr.group(2))]
            self.ok(p, pr, [1], (I(pr.group(1)), num), (len(num), list(range(1, len(num) + 1))), "numéros des priorités")
            for x in re.finditer(r"(?:^| )(\d)(?= [A-Z])", pr.group(2)):
                p.vus.add(p.carte[pr.start(2) + x.start(1)])
        self.tu(p, r"(\d+) points perdus après avoir mené au score", lambda m: self.ok(p, m, [1], I(m.group(1)), F["perdus"], "points perdus après avoir mené"))
        self.tu(p, r"(\d+) buts encaissés après la 35e\.", lambda m: self.ok(p, m, [1], I(m.group(1)), len(F["fin_c"]), "buts encaissés après la 35e"))
        self.tu(p, r"Seulement (\d+) points? sur (\d+) à l'aller", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["DOM"]["pts"], 3 * F["DOM"]["n"]), "points à domicile à l'aller"))
        self.tu(p, r"Plus de tirs que l'adversaire, moins de buts", lambda m: self.out.append(
            f"{VER}page {p.k:02d}, « {m.group(0)} » : vient des rapports de match (tirs), pas de la base"))
        from .documents import dec
        M = self.S.de(self.club)
        self.tu(p, r"(\d+,\d) buts par match depuis la J(\d+), (\d+,\d) avant", lambda m: self.ok(
            p, m, [1, 2, 3], (m.group(1), m.group(3)),
            (dec(sum(d["bp"] for d in M if d["j"] >= I(m.group(2))) / max(1, sum(d["j"] >= I(m.group(2)) for d in M))),
             dec(sum(d["bp"] for d in M if d["j"] < I(m.group(2))) / max(1, sum(d["j"] < I(m.group(2)) for d in M)))), "buts par match avant et après"))
        self.tu(p, r"(\d+) buts sur (\d+) en ([a-zé ]+?) ou ([a-zé ]+?)\.", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["types_c"][self._type_nom(m.group(3))][0] + F["types_c"][self._type_nom(m.group(4))][0], F["bc"]), "buts encaissés sur deux types"))
        self.tu(p, r"(\d+) buts encaissés entre la (\d+)e et la (\d+)e", lambda m: self.ok(
            p, m, [1, 2, 3], I(m.group(1)), sum(I(m.group(2)) <= b["min"] <= I(m.group(3)) for d in M for b in d["buts"] if b["club"] != self.club), "buts encaissés sur la tranche"))
        self.tu(p, r"(\d+) rouges de la J(\d+) à la J(\d+)", lambda m: self._rouges(p, m, 1, 2, 3))
        self.tu(p, r"efficacité sur CPA (\d+) % des buts, (\d+) % en D1", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["types_p"]["CPA"][1], F["types_d1"]["CPA"]), "CPA"))
        self.tu(p, r"Défendre le power play (\d+) buts encaissés, (\d+) en moyenne en D1", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), m.group(2)), (len(F["pp_c"]), dec(F["pp_d1"]).replace(",0", "")), "power play encaissé"))
        self.tu(p, r"Moins efficace depuis la J(\d+)", lambda m: self._baisse(p, m, self._type_nom("transition")))
        self.tu(p, r"C'est là que (?:les )?[\w' ]+? encaissent le plus", lambda m: self._plus_encaisse(p, m))

    def p_titre(self, p):
        self.p_maintien(p)
        self.tu(p, r"LA COURSE À LA (1)RE PLACE", lambda m: self._marque(p, m))

    def p_offre(self, p):
        I = self.i
        n_rap = len(re.findall(r"J\d+", (re.search(r"rapports de match publics ((?:J\d+(?:, | et )?)+)", " ".join(x.u for x in self.pages)) or re.search("$", "")).group(1) or ""))
        for m in re.finditer(r"(?<![\w,])(\d+) matchs(?! retour)", p.u):
            self.ok(p, m, [1], I(m.group(1)) in (self.J, n_rap), True, f"« {m.group(0)} » (saison ou matchs tagués)")
        for m in re.finditer(r"(\d+) QUESTIONS", p.u):
            reste_ = re.sub(r"^[A-ZÉ ]+(?= \d)", "", p.u[m.end():])
            zone = re.split(r" UNE SEMAINE TYPE| [A-ZÉ]{4,} [A-ZÉ]{4,}", reste_)[0]
            num = re.findall(r"(?:^| )(\d) (?=[A-Z])", zone)
            self.ok(p, m, [1], [I(x) for x in num], list(range(1, I(m.group(1)) + 1)), "numéros des questions")
            for x in re.finditer(r"(?:^| )(\d) (?=[A-Z])", p.u[m.end():]):
                p.vus.add(p.carte[m.end() + x.start(1)])
        self.tu(p, r"l'attaque ralentit depuis la J(\d+)", lambda m: self._ralentit(p, m))


    def _plus_encaisse(self, p, m):
        av = p.u[max(0, m.start() - 80):m.start()]
        t = self._type_nom(re.findall(r"défendre (?:l'|le |la )?([a-zé ]+)", av)[-1]) if re.search(r"défendre", av) else None
        c = {k: v[0] for k, v in self.F["types_c"].items()}
        self.ok(p, None, [], t, max(c, key=c.get) if c else None, "type d'action le plus encaissé")

    def _baisse(self, p, m, t, depuis=None):
        """« en baisse / moins efficace depuis la Jx » : part du type après Jx plus faible qu'avant"""
        j = self.i(m.group(1)) if depuis is None else depuis
        L = [b for d in self.S.de(self.club) for b in d["buts"] if b["club"] == self.club]
        av, ap = [b for b in L if b["j"] < j], [b for b in L if b["j"] >= j]
        r = lambda X: sum(b["type"] == t for b in X) / len(X) if X else 0
        self.ok(p, m, [1] if depuis is None else [], r(ap) < r(av), True, f"baisse depuis la J{j} ({round(100 * r(av))} % puis {round(100 * r(ap))} %)")

    def _retour(self, p, m, c, d):
        """« Victoire | Artistes devant | Nul | diff. générale | Défaite | Avion devant » : qui passe devant à égalité de points
        selon l'écart du match retour. Recalculé : points puis différence de buts des deux matchs entre eux."""
        I = self.i
        txt = m.group(7)
        parts = [x.strip() for x in re.split(r" (?=(?:[A-Z][\w' ]+? devant|diff\. générale)(?: |$))", txt)]
        cas = re.findall(r"(.+?) ((?:[A-Z][\w' ]+?) devant|diff\. générale)(?: |$)", txt + " ")
        a = d["bp"] - d["bc"]

        def qui(r):
            pa = PTS[res_de(a, 0)] + PTS[res_de(r, 0)]
            pb = PTS[res_de(0, a)] + PTS[res_de(0, r)]
            if pa != pb:
                return self.club if pa > pb else c
            if a + r != 0:
                return self.club if a + r > 0 else c
            return "diff"

        def plage(t):
            t = t.strip().lower()
            for motif, f in ((r"victoire de (\d+) ou \+", lambda n: range(n, 21)), (r"victoire de (\d+)", lambda n: range(n, n + 1)),
                             (r"défaite de (\d+) ou \+", lambda n: range(-20, -n + 1)), (r"défaite de (\d+)$", lambda n: range(-n, -n + 1)),
                             (r"victoire, nul, défaite de (\d+)(?: max)?", lambda n: range(-n, 21)), (r"nul ou défaite", lambda n: range(-20, 1)),
                             (r"victoire ou nul", lambda n: range(0, 21)), (r"victoire", lambda n: range(1, 21)), (r"nul", lambda n: range(0, 1)),
                             (r"défaite", lambda n: range(-20, 0))):
                x = re.fullmatch(motif, t)
                if x:
                    return set(f(I(x.group(1)) if x.groups() else 0))
            return None
        lu, couvert = {}, set()
        for t, q in cas:
            pl = plage(t)
            qq = "diff" if q.startswith("diff") else self._club_lu(q[:-7])
            if pl is None:
                self.out.append(f"{COR}page {p.k:02d}, retour contre {m.group(1)} : « {t} » non compris")
                continue
            dbl = sorted(pl & couvert)
            if dbl:
                self.out.append(f"{COR}page {p.k:02d}, retour contre {m.group(1)} : « {t} » chevauche un autre cas (écarts {dbl[:3]})")
            for r in pl:
                lu[r] = qq
            couvert |= pl
        att = {r: qui(r) for r in range(-20, 21)}
        faux = sorted(r for r in couvert if lu[r] != att[r])
        manque = sorted(set(range(-20, 21)) - couvert)
        self.ok(p, m, [7], (faux, manque), ([], []), f"scénarios du retour contre {m.group(1)} (écarts faux, écarts oubliés)")
