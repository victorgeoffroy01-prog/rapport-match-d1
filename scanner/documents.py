"""Scanner des documents faits depuis la base de la saison : dossier adversaire, état des lieux, bilan de mi-saison.
Chaque page est reconnue par son titre, chaque chiffre est relu dans le texte du PDF et recalculé depuis la base
(saison_base.py, code à part du générateur). Un chiffre qu'aucune règle n'a relu est listé : rien ne passe en silence.
Les pages qui viennent des rapports de match club (stats Nacsport J9 à J11...) sont signalées « source rapports » :
elles se vérifient avec le scanner des rapports, pas avec la base."""
import re
from collections import Counter

import pymupdf

from .bilan import BilanMixin
from .saison_base import AFFICHE, TYPES, Saison, arr, net, pct

OK, COR, VER = "OK : ", "À corriger : ", "À vérifier : "
COMPLETS = {"PARIS ACASA FUTSAL": "ACASA", "ARTISTES FUTSAL": "ARTISTES", "AS AVION FUTSAL": "AVION", "GARGES DJIBSON": "GARGES",
            "GOAL FUTSAL CLUB": "GOAL", "ETOILE LAVALLOISE": "LAVAL", "MONTPELLIER MEDITERRANEE": "MTP",
            "NANTES METROPOLE FUTSAL": "NANTES", "NICE FUTSAL CLUB": "NICE", "SPORTING CLUB DE PARIS": "SPORTING",
            "TOULON METROPOLE FUTSAL": "TOULON", "UJS TOULOUSE": "TOULOUSE"}
LIB = {"corner": ("corner", "corners"), "touche off": ("touche offensive", "touches offensives"),
       "touche def": ("touche défensive", "touches défensives"), "coup franc": ("coup franc", "coups francs"),
       "jet franc": ("jet franc", "jets francs"), "transition off": ("transition", "transitions"),
       "attaque placée": ("attaque placée", "attaques placées"), "attaque rapide": ("attaque rapide", "attaques rapides"),
       "power play": ("power play", "power play"), "penalty": ("penalty", "penaltys")}
COURT = {"attaque placée": "att. placée", "attaque rapide": "att. rapide", "transition off": "transition", "touche off": "touche",
         "touche def": "touche déf."}
N = r"(\d+)"
SEP = r"\s*\|?\s*"
NUM = re.compile(r"(?<![\w])[−+-]?\d+(?:,\d+)?(?![\w])")


def a_z(lib):
    return {"Top 4": (1, 4), "5e et 6e": (5, 6), "7e au 12e": (7, 12)}[lib]


def rg(n):
    return "1er" if n == 1 else f"{n}e"


def dec(x):
    return f"{arr(10 * x) / 10:.1f}".replace(".", ",")


def club_de(nom):
    u = net(nom)
    for k, v in COMPLETS.items():
        if net(k) == u:
            return v
    for k, v in AFFICHE.items():
        if net(v) == u or k == u:
            return k
    return None


# tout chiffre, même collé à une lettre (J12, 35e, D1) : rien ne doit rester non relu
TOUT = re.compile(r"(?<![\d,])\d+(?:,\d+)?")


class Page:
    def __init__(self, k, lignes):
        self.k = k
        self.l = [x.replace("\xa0", " ").replace("\u202f", " ").strip() for x in lignes if x.strip()]
        self.t = " | ".join(self.l)
        self.vus = set()           # positions des chiffres relus dans self.t
        # même texte sans les coupures de ligne, pour les phrases : u[i] correspond à t[self.carte[i]]
        self.u, self.carte = "", []
        i = 0
        while i < len(self.t):
            if self.t.startswith(" | ", i):
                if not (i > 1 and self.t[i - 1] == "-" and self.t[i - 2].isalpha()):     # « mi- | temps » : mot coupé
                    self.u += " "
                    self.carte.append(i)
                i += 3
            else:
                self.u += self.t[i]
                self.carte.append(i)
                i += 1

    def titre(self):
        """titre de la page : la 1re ligne qui n'est ni l'en-tête du document ni « J1 À J.. »"""
        for x in self.l[:5]:
            if not re.match(r"^(?:BILAN|DOSSIER|ÉTAT|D O S S I E R|B I L A N|É T A T|Logo|A ti t)|^J\d+ [ÀA] J\d+$", x):
                return x
        return self.l[1] if len(self.l) > 1 else ""

    def restes(self):
        out = []
        for m in TOUT.finditer(self.t):
            if not any(x in self.vus for x in range(m.start() - 1, m.end())) and not (m.start() in self.vus):
                out.append(m.group())
        return out


class ScanDocument(BilanMixin):
    def __init__(self, pages, base, J=None, mode="officiel"):
        self.pages = pages
        self.out, self.verifies = [], 0
        self.releves = []          # chaque contrôle : (clé, lu, att, message d'erreur ou None), pour croiser les lectures de pénalité
        self._cles = Counter()
        self.texte = " | ".join(p.t for p in pages)
        self.J = J or self._journee()
        self.S = Saison(*base, jusqua=self.J, mode=mode)
        self.club, self.pour = self._clubs()
        self.F = self.S.faits(self.club)
        self.nom = AFFICHE[self.club]

    # -- lecture du document
    def _journee(self):
        m = re.search(r"Données J1 à J(\d+)", self.texte) or re.search(r"J1 [àÀ] J(\d+)", self.texte)
        if not m:
            raise ValueError("journée de fin introuvable (« Données J1 à J.. »)")
        return int(m.group(1))

    def _clubs(self):
        t = self.texte
        m = re.search(r"(?:DOSSIER ADVERSAIRE|Dossier adversaire|Bilan de mi-saison|ÉTAT DES LIEUX|État des lieux)\s*:\s*([^|]+?)\s*\|", t)
        cands = [m.group(1)] if m else []
        cands += self.pages[0].l[:4]
        club = next((c for c in map(club_de, cands) if c), None)
        if club is None:
            raise ValueError("club du document introuvable")
        pour = None
        m = re.search(r"J\d+, ([A-Z ]+) - ([A-Z ]+) \|", t)
        if m:
            a, b = club_de(m.group(1)), club_de(m.group(2))
            pour = b if a == club else a if b == club else None
        return club, pour

    # -- outils de contrôle
    def ok(self, p, m, groupes, lu, att, quoi):
        """lu (valeurs relues dans les groupes de m) contre att (recalculé). Marque les chiffres des groupes comme relus."""
        u = getattr(m, "string", None) is p.u
        for g in groupes:
            a, z = m.span(g)
            if a < 0:
                continue
            # un groupe relu : on marque tous ses chiffres (même collés à une lettre, ex. « 37e », « J7 »)
            if u:
                for x in TOUT.finditer(p.u, a, z):
                    p.vus.add(p.carte[x.start()])
            else:
                for x in TOUT.finditer(p.t, a, z):
                    p.vus.add(x.start())
        self.verifies += 1
        cle = (p.k, quoi)
        self._cles[cle] += 1
        msg = None
        if lu != att:
            msg = f"{COR}page {p.k:02d}, {quoi} : le document dit {lu}, la base donne {att}"
            self.out.append(msg)
        self.releves.append(((cle, self._cles[cle]), lu, att, msg))
        return msg is None

    def tous(self, p, motif, f, flags=0, u=False):
        n = 0
        for m in re.finditer(motif, p.u if u else p.t, flags):
            f(m)
            n += 1
        return n

    def tu(self, p, motif, f, flags=0):
        return self.tous(p, motif, f, flags, True)

    def exige_un(self, p, variantes, quoi, flags=0):
        """au moins une des formulations (motif, f) doit être dans la page"""
        for motif, f in variantes:
            if self.tous(p, motif, f, flags):
                return True
        self.out.append(f"{COR}page {p.k:02d}, « {quoi} » introuvable")

    def exige(self, p, motif, f, quoi, flags=0, u=False):
        if not self.tous(p, motif, f, flags, u):
            self.out.append(f"{COR}page {p.k:02d}, « {quoi} » introuvable")

    def jid(self, nom):
        """id du joueur du club d'après le nom écrit (None si inconnu ou ambigu)."""
        return self.S.du_document(nom, self.club) or ("CSC" if net(nom) == "CSC" else None)

    def nom_id(self, i):
        j = next((x for x in self.S._joueurs_club(self.club) if x["id"] == i), None)
        return j["court"] if j else i

    @staticmethod
    def i(x):
        return int(str(x).replace("−", "-").replace("+", ""))

    @staticmethod
    def f(x):
        return float(str(x).replace(",", "."))

    # textes fixes des modèles qui contiennent un chiffre : écrits tels quels, sinon c'est une erreur
    FIXES = ["D 1 F U T S A L", "D1 FUTSAL", "base buts D1", "Moyenne D1", "Top 4", "TOP 4", "top 4", "top 6", "7e au 12e", "7E AU 12E",
             "5e et 6e", "5e et le 6e", "5 derniers matchs", "30 SECONDES", "TRANCHE DE 5 MIN", "(36E-40E)", "après la 35e", "à la 35e",
             "5 dernières minutes", "5 DERNIÈRES MINUTES", "5 DERN. MIN", "1re mi-temps", "2e mi-temps", "1RE MI-TEMPS", "2E MI-TEMPS",
             "1re MT", "2e MT", "1er but", "1ER BUTEUR", "1er buteur", "au moins 3 buts", "Au moins 3 buts", "au moins 2 buts", "5 fautes",
             "6e faute", "Données J1 à", "J1 À J", "J1 à J", "article 6", "(D1 ", "D1 :", "en D1", "de la D1", "toute la D1",
             "D1", "Saison 2026-2027", "2026-2027", "5E ET LE 6E", "5E ET 6E", "Après la 35e", "prendre 3 points",
             "Règlement FFF 2026-2027", "1 ou 2 buts", "descente en D2",
             "finir 1er", "Finir 1er", "1ER À CHAQUE JOURNÉE", "SUR LE 2E", "le 2e du moment", "FINIR 1ER", "LA 1RE PLACE", "La 1re place", "TOP 6", "Top 6", "APRÈS LA 35E", "À LA 35E", "ces 5 minutes", "8 à 10 min après chaque match"]

    def fixes(self, p):
        # texte fixe écrit à l'identique : ses chiffres sont lus. Un texte fixe retouché laisse son chiffre non relu (signalé).
        for f in self.FIXES:
            fin = r"(?![\w])" if f[-1].isdigit() else r"(?![\d])" if not f[-1].isalpha() else ""
            for m in re.finditer(r"(?<![\w])" + re.escape(f) + fin, p.t):
                for x in re.finditer(r"\d+", m.group(0)):
                    p.vus.add(m.start() + x.start())
            for m in re.finditer(r"(?<![\w])" + re.escape(f) + fin, p.u):
                for x in re.finditer(r"\d+", m.group(0)):
                    p.vus.add(p.carte[m.start() + x.start()])

    # -- règles communes à toutes les pages (texte libre compris)
    def communes(self, p):
        F, I = self.F, self.i
        self.fixes(p)
        self.tu(p, r"(\d+) des (\d+) buts encaissés sur ([A-Za-zé ]+?) \(D1 (\d+) %, eux (\d+) %\)", lambda m: self._type_c(p, m))
        self.tu(p, r"(\d+) %\s*\|?\s*des buts encaissés en 2e\s*\|?\s*mi-temps", lambda m: self.ok(
            p, m, [1], I(m.group(1)), pct(F["mt_c"][1], F["bc"]), "% encaissés en 2e mi-temps"))
        self.tu(p, r"l'([a-zé ]+?) \((\d+) buts sur (\d+), (\d+) % contre (\d+) % en D1\)", lambda m: self._type_p(p, m))
        self.tu(p, r"Premier buteur sur CPA : ([A-Z][A-Z.' -]+?) \((\d+)\)", lambda m: self.ok(
            p, m, [2], I(m.group(2)), Counter(b["buteur"]["id"] for b in self.S.buts if b["club"] == self.club and b["type"] == "CPA" and b["buteur"])
            .get(self.jid(m.group(1)), 0), "premier buteur sur CPA"))
        self.tu(p, r"derrière au score (\d+) % du temps", lambda m: self.ok(p, m, [1], I(m.group(1)), F["derriere"], "temps passé derrière"))
        self.tu(p, r"(\d+) buts? en (1)re mi-temps, (\d+) en (2)e\.", lambda m: self.ok(
            p, m, [1, 2, 3, 4], (I(m.group(1)), I(m.group(3))), tuple(F["mt_c" if self._defense(p) else "mt_p"]), "buts par mi-temps"))
        self.tu(p, r"(\d+) buts? encaissés? sur (\d+) en (1re|2e) mi-temps", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["mt_c"][0 if m.group(3) == "1re" else 1], F["bc"]), "buts encaissés par mi-temps"))
        self.tu(p, r"(\d+) buts? encaissés? en (\d+) matchs, (aucun|\d+) matchs? sans encaisser", lambda m: self.ok(
            p, m, [1, 2, 3], (I(m.group(1)), I(m.group(2)), 0 if m.group(3) == "aucun" else I(m.group(3))), (F["bc"], F["nm"], F["cs"]), "titre de la page défense"))
        self.tu(p, r"\+ (\d+) buts? contre son camp", lambda m: self.ok(p, m, [1], I(m.group(1)), F["csc"], "buts contre son camp"))
        self.tu(p, r"\*\s*J(\d+) [^*]*?: (\d+)-(\d+) sur le terrain, (?:gagné (\d+)-(\d+)|match perdu par pénalité \((\d+)-(\d+), ([−-]?\d+) point)", lambda m: self._penalite(p, m))
        self.tu(p, r"(\d+) points? sur (\d+), (?:(\d+) buts? de (plus|moins) que leurs adversaires|(autant) de buts)", lambda m: self._zone(p, m))
        # clés du match et textes libres
        for lib, cle in (("le top 4", "Top 4"), ("le 5e et le 6e", "5e et 6e"), ("le 7e au 12e", "7e au 12e")):
            self.tu(p, r"Contre " + re.escape(lib) + r" : (\d+) points? sur (\d+) \(([^)]*)\)", lambda m, cle=cle: self.ok(
                p, m, [1, 2, 3], (I(m.group(1)), I(m.group(2)), self._vnd(m.group(3))),
                (self._niveau_doc(cle)["pts"], 3 * self._niveau_doc(cle)["n"], tuple(self._niveau_doc(cle)[k] for k in "VND")), f"clé contre {lib}"))
        self.tu(p, r"[Ii]ls sont menés (\d+) % du temps", lambda m: self.ok(p, m, [1], I(m.group(1)), F["derriere"], "temps passé derrière"))
        self.tu(p, r"encaissen?t? le 1er but : (\d+) points? sur (\d+) possibles", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["encaisse1"]["pts"], 3 * F["encaisse1"]["n"]), "points quand ils encaissent le 1er but"))
        self.tu(p, r"(?:Le |La |L'|Les )([A-Za-zé ]+?) : (\d+) de leurs (\d+) buts \((\d+) %, D1 (\d+) %\)", lambda m: self._type_cle(p, m, "p"))
        self.tu(p, r"(\d+) des (\d+) buts encaissés sur ([A-Za-zé ]+?) \((\d+) %, D1 (\d+) %\)", lambda m: self._type_cle(p, m, "c"))
        self.tu(p, r"(\d+) buts? marqués? et (\d+) encaissés? après la 35e", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (len(F["fin_p"]), len(F["fin_c"])), "buts après la 35e"))
        self.tu(p, r"Power play : (\d+) buts? marqués?, (\d+) encaissés?", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (len(F["pp_p"]), len(F["pp_c"])), "power play (clés)"))
        self.tu(p, r"jusqu'à la (40)e", lambda m: self.ok(p, m, [1], 40, 40, ""))
        self.tu(p, r"(\d+) duos ont fait au moins 2 buts ensemble", lambda m: self.ok(
            p, m, [1], I(m.group(1)), sum(v >= 2 for v in F["duos"].values()), "duos à 2 buts ou plus"))
        self.tu(p, r"Données J1 à J(\d+)", lambda m: self.ok(p, m, [1], I(m.group(1)), self.J, "journée des données"))
        self.tu(p, r"J1 À J(\d+)|, J1 à J(\d+)|décisives de J1 à J(\d+)", lambda m: self.ok(p, m, [3], I(m.group(3)), self.J, "journée des données") if m.group(3) else None)
        self.tu(p, r"J1 À J(\d+)|, J1 à J(\d+)", lambda m: self.ok(p, m, [1, 2], I(m.group(1) or m.group(2)), self.J, "journée des données"))
        self.tu(p, r"Saison (\d{4})-(\d{4})", lambda m: self.ok(p, m, [1, 2], I(m.group(2)) - I(m.group(1)), 1, "saison"))
        self.tu(p, r"\bJ(\d+), [A-Z][A-Z' ]+ - [A-Z]", lambda m: self.ok(p, m, [1], I(m.group(1)), self.J + 1, "journée du match"))
        # en-tête en lettres espacées : « J 1 2 »
        self.tous(p, r"\bJ ((?:\d ?)+?) (?=D 1 F U T S A L)", lambda m: [p.vus.update(m.start(1) + x.start() for x in re.finditer(r"\d", m.group(1))),
                  self.ok(p, None, [], I(m.group(1).replace(" ", "")), self.J + 1, "journée du match (en-tête)")])
        self.tu(p, r"(\d+) points? sur (\d+) contre le top 6", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["top6"]["pts"], 3 * F["top6"]["n"]), "points contre le top 6"))
        for lib, cle in (("top 4", "Top 4"), ("5e et le 6e", "5e et 6e"), ("7e au 12e", "7e au 12e")):
            b = self._niveau_doc(cle)
            self.tu(p, rf"(\d+) (?:points? )?sur (\d+) contre (?:le |la )?{re.escape(lib)}", lambda m, b=b, lib=lib: self.ok(
                p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (b["pts"], 3 * b["n"]), f"points contre {lib}"))
        self.tu(p, r"(\d+) points? perdus? après avoir mené", lambda m: self.ok(p, m, [1], I(m.group(1)), F["perdus"], "points perdus après avoir mené"))
        self.tu(p, r"(\d+),(\d) buts? encaissés? par match \(D1 (\d+),(\d)\)", lambda m: self.ok(
            p, m, [1, 2, 3, 4], (m.group(1) + "," + m.group(2), m.group(3) + "," + m.group(4)), (dec(F["bcm"]), dec(F["moy_d1"])), "buts encaissés par match"))
        self.tu(p, r"(\d+) % des buts encaissés en 2e mi-temps", lambda m: self.ok(p, m, [1], I(m.group(1)), pct(F["mt_c"][1], F["bc"]), "% encaissés en 2e mi-temps"))
        self.tu(p, r"(\d+) buts? sur (\d+), (\d+) % contre (\d+) % en D1", lambda m: self._type_phrase(p, m))
        self.tu(p, r"(?:^| )(\d+) buts(?: encaissés)? en (\d+) matchs\.", lambda m: self._buts_en(p, m))
        self.tu(p, r"Points forts : (?:la |le |l')?([a-zé ]+?) \((\d+) % des buts, D1 (\d+) %\)(?:, en (baisse|hausse) depuis la J(\d+))?", lambda m: self._forts(p, m))
        self.tu(p, r"Maintien : (\d+)(?:er|e) et (relégable|non relégable), à égalité de points avec ([A-Z][\w']+(?: [A-Z][\w']+)?) \((\d+)(?:er|e)\)(, dernier non relégable)?", lambda m: self._maintien1(p, m))
        self.tu(p, r"\(p\. \d+\), ((?:[A-Z][A-Z' -]+?)(?:, | et )?)+ \(p\. \d+\)", lambda m: self._forts_noms(p, m))
        # saisons écrites « 2024-2025 » : deux années qui se suivent
        for mo in re.finditer(r"(?<!\d)(20\d\d)-(20\d\d)(?!\d)", p.u):
            if I(mo.group(2)) != I(mo.group(1)) + 1:
                self.out.append(f"{COR}page {p.k:02d}, saison « {mo.group(0)} » : les deux années ne se suivent pas")
        # période des rapports de match club : la même partout dans le document
        for mo in re.finditer(r"(?:rapports?(?: de match)? J|de la J)(\d+) à (?:la )?J(\d+)", p.u):
            per = (I(mo.group(1)), I(mo.group(2)))
            self.periode_rapports = getattr(self, "periode_rapports", per)
            self.ok(p, mo, [1, 2], per, self.periode_rapports, "période des rapports de match (la même sur toutes les pages)")
        self.tu(p, r"\(p\. (\d+)\)", lambda m: self._renvoi(p, m))
        self.tu(p, r"en page (\d+)", lambda m: self._renvoi(p, m))

    SUJETS = [(r"niveau", "p_niveau"), (r"failles|À corriger|encaiss|défense", "p_defense"), (r"armes|Points forts|marque|attaque|buteur", "p_attaque"),
              (r"fins? de match", "p_fins"), (r"effectif|joueurs", "p_effectif"), (r"Maintien|relégable", "p_maintien")]

    def _renvoi(self, p, m):
        k = self.i(m.group(1))
        cible = self.pages[k - 1] if 1 <= k <= len(self.pages) else None
        h = next((f for motif, f in self.PAGES if cible and re.search(motif, " | ".join(cible.l[:6]))), None)
        avant = re.split(r"\. |\. \| |^\| ", m.string[max(0, m.start() - 220):m.start()])[-1]
        # sujet = le premier mot-clé de la phrase du renvoi (« Leurs armes : ... (p. 2) »)
        vu = [(x.start(), f) for motif, f in self.SUJETS for x in re.finditer(motif, avant, re.I)]
        att = min(vu)[1] if vu else h
        if h == "p_retenir":        # la page « À retenir » résume tout : un renvoi vers elle vaut pour tout sujet
            att = h
        self.ok(p, m, [1], (k, h), (k, att) if cible else None, f"renvoi « {m.group(0)} »")

    def _pp_court(self, p, m, pp):
        I = self.i
        lus = [(I(mi), self.jid(n.strip()), club_de(c)) for n, mi, c in re.findall(r"([A-Z][A-Z.' -]+?), (\d+)e contre (?:le |la |les |l')?([A-Z][\w' ]+?)(?:;|$)", m.group(2).strip())]
        att = [(b["min"], b["buteur"]["id"] if b["buteur"] else "CSC", b["contre"]) for b in pp]
        self.ok(p, m, [1, 2], (I(m.group(1)), sorted(lus, key=str)), (len(pp), sorted(att, key=str)), "buts marqués en power play")

    def _pp_liste(self, p, m, c):
        I, F = self.i, self.F
        L = F["pp_" + c]
        lus = []
        for nom, mins in re.findall(r"([A-Z][\w' ]+?) ((?:\d+e(?:,? et |, )?)+)", m.group(2)):
            for x in re.findall(r"(\d+)e", mins):
                lus.append((I(x), club_de(nom) if c == "c" else self.jid(nom)))
        att = [(b["min"], b["club"] if c == "c" else (b["buteur"]["id"] if b["buteur"] else "CSC")) for b in L]
        self.ok(p, m, [1, 2], (I(m.group(1)), sorted(lus, key=str)), (len(L), sorted(att, key=str)), "buts en power play (minute, club)")

    def _deux_types(self, p, m):
        I, F = self.i, self.F
        t1, t2 = self._type_nom(m.group(3)), self._type_nom(m.group(4))
        n = F["types_c"][t1][0] + F["types_c"][t2][0]
        d1 = F["types_d1"][t1] + F["types_d1"][t2]
        frac = {"deux": 50, "trois": 33, "quatre": 25}[m.group(5)]
        self.ok(p, m, [1, 2], (I(m.group(1)), I(m.group(2)), abs(d1 - frac) <= 3), (n, F["bc"], True), f"{m.group(3)} et {m.group(4)} encaissées ({d1} % en D1)")

    def _buts_en(self, p, m):
        F = self.F
        d = self._defense(p)
        self.ok(p, m, [1, 2], (self.i(m.group(1)), self.i(m.group(2))), (F["bc"] if d else F["bp"], F["nm"]), "buts " + ("encaissés" if d else "marqués") + " en N matchs")

    def _forts(self, p, m):
        t = self._type_nom(m.group(1))
        I, F = self.i, self.F
        self.ok(p, m, [2, 3], (I(m.group(2)), I(m.group(3))), (F["types_p"][t][1], F["types_d1"][t]) if t else None, f"point fort « {m.group(1)} »")
        if m.group(4):
            j = I(m.group(5))
            L = [b for d in self.S.de(self.club) for b in d["buts"] if b["club"] == self.club]
            r = lambda X: sum(b["type"] == t for b in X) / len(X) if X else 0
            av, ap = r([b for b in L if b["j"] < j]), r([b for b in L if b["j"] >= j])
            self.ok(p, m, [5], (ap < av) if m.group(4) == "baisse" else (ap > av), True, f"en {m.group(4)} depuis la J{j} ({round(100 * av)} % puis {round(100 * ap)} %)")

    def _forts_noms(self, p, m):
        noms = re.findall(r"[A-Z][A-Z' -]+?(?=, | et | \(p)", m.group(0).split("), ", 1)[1])
        ids = [self.jid(n.strip()) for n in noms]
        B = self.F["buteurs"]
        top = sorted(B.values(), reverse=True)[:len(ids)]
        self.ok(p, None, [], sorted(B.get(i, 0) for i in ids)[::-1], top, f"meilleurs buteurs cités ({', '.join(noms)})")

    def _maintien1(self, p, m):
        I, C = self.i, {c["club"]: c for c in self.S.classement()}
        moi, a = C[self.club], self.club_de_txt(m.group(3))
        rel = moi["rang"] > 10
        self.ok(p, m, [1, 4], (I(m.group(1)), m.group(2) == "relégable", a and C[a]["pts"] == moi["pts"], I(m.group(4)), bool(m.group(5)) and a and C[a]["rang"] == 10 or not m.group(5)),
                (moi["rang"], rel, True, C[a]["rang"] if a else None, True), "phrase maintien")

    def club_de_txt(self, t):
        return club_de(t)

    def _defense(self, p):
        tete = " ".join(p.l[:6])
        return bool(re.search(r"encaiss|D[ÉE]FENSE", tete, re.I))

    def _premier_cle(self, p, m):
        I, F = self.i, self.F
        top = max(F["buteurs"].values()) if F["buteurs"] else 0
        ids = [k for k, v in F["buteurs"].items() if v == top]
        pd = I(m.group(3)) if m.group(3) else None
        att_pd = pd if pd is not None and any(F["passeurs"].get(k, 0) == pd for k in ids) else (F["passeurs"].get(ids[0], 0) if ids else 0)
        self.ok(p, m, [1, 2, 3], (I(m.group(1)), I(m.group(2)), pd), (top, F["part1"], att_pd if pd is not None else None), "1er buteur (clés)")

    def _type_cle(self, p, m, c):
        I, F = self.i, self.F
        if c == "p":
            t, n, tot, x, d = self._type_nom(m.group(1)), I(m.group(2)), I(m.group(3)), I(m.group(4)), I(m.group(5))
            att = (F["types_p"][t][0], F["bp"], F["types_p"][t][1], F["types_d1"][t]) if t else None
        else:
            t, n, tot, x, d = self._type_nom(m.group(3)), I(m.group(1)), I(m.group(2)), I(m.group(4)), I(m.group(5))
            att = (F["types_c"][t][0], F["bc"], F["types_c"][t][1], F["types_d1"][t]) if t else None
        self.ok(p, m, [1, 2, 3, 4, 5], (n, tot, x, d), att, f"type d'action « {m.group(0)[:40]} »")

    def _type_nom(self, t):
        t = t.strip().lower().replace(" adverse", "")
        for k, (s, pl) in LIB.items():
            if t in (s, pl):
                from .saison_base import TYPE
                return TYPE[k]
        return {"cpa": "CPA", "les cpa": "CPA"}.get(t)

    def _type_c(self, p, m):
        I, F = self.i, self.F
        t = self._type_nom(m.group(3))
        self.ok(p, m, [1, 2, 4, 5], (I(m.group(1)), I(m.group(2)), I(m.group(4)), I(m.group(5))),
                (F["types_c"][t][0], F["bc"], F["types_d1"][t], F["types_c"][t][1]) if t else None, f"buts encaissés sur {m.group(3)}")

    def _type_p(self, p, m):
        I, F = self.i, self.F
        t = self._type_nom(m.group(1))
        self.ok(p, m, [2, 3, 4, 5], tuple(I(m.group(k)) for k in (2, 3, 4, 5)),
                (F["types_p"][t][0], F["bp"], F["types_p"][t][1], F["types_d1"][t]) if t else None, f"buts sur {m.group(1)}")

    def _type_phrase(self, p, m):
        I, F = self.i, self.F
        a, b, x, y = (I(m.group(k)) for k in range(1, 5))
        cand = [t for t in TYPES if F["types_p"][t][0] == a] + [t for t in TYPES if F["types_c"][t][0] == a]
        ok = (b == F["bp"] and any(F["types_p"][t] == (a, x) and F["types_d1"][t] == y for t in TYPES)) or \
             (b == F["bc"] and any(F["types_c"][t] == (a, x) and F["types_d1"][t] == y for t in TYPES))
        self.ok(p, m, [1, 2, 3, 4], ok, True, f"« {m.group(0)} » (type d'action)")

    # -- page 1 : identité et résultats
    def p_identite(self, p):
        F, I, R = self.F, self.i, self.S.rangs()
        t = F["tot"]
        for c in self.S.clubs:
            v = (self.S.info[c].get("ville") or "").strip()
            if v and re.search(r"\d", v):
                for m in re.finditer(r"\(" + re.escape(v).replace(r"\ ", r"\s*\|?\s*") + r"\)", p.t):
                    p.vus.update(x.start() + m.start() for x in TOUT.finditer(m.group(0)))
        C = self.S.classement()
        self.exige_un(p, [(r"CLASSEMENT" + SEP + r"(\d+)(?:er|e)" + SEP + r"(\d+) pts? après (\d+) matchs", lambda m: self.ok(
            p, m, [1, 2, 3], (I(m.group(1)), I(m.group(2)), I(m.group(3))), (F["rang"], t["pts"], F["nm"]), "classement, points, matchs")),
            (r"CLASSEMENT" + SEP + r"(\d+)(?:er|e)" + SEP + r"(\d+) pts?, (\d+) de (plus|moins) que le (\d+)(?:er|e)", lambda m: self.ok(
                p, m, [1, 2, 3, 5], (I(m.group(1)), I(m.group(2)), I(m.group(3)), m.group(4), I(m.group(5))),
                (F["rang"], t["pts"], abs(t["pts"] - C[1 if F["rang"] == 1 else 0]["pts"]), "plus" if F["rang"] == 1 else "moins", 2 if F["rang"] == 1 else 1),
                "classement, écart"))], "classement", re.I)
        self.exige(p, r"BILAN" + SEP + r"(\d+)-(\d+)-(\d+)", lambda m: self.ok(
            p, m, [1, 2, 3], tuple(I(m.group(k)) for k in (1, 2, 3)), (t["V"], t["N"], t["D"]), "bilan V-N-D"), "bilan", re.I)
        tt = F["tot_terrain"]
        self.exige(p, r"BUTS" + SEP + r"(\d+)-(\d+)" + SEP + r"différence de ([−+-]?\d+)", lambda m: self.ok(
            p, m, [1, 2, 3], (I(m.group(1)), I(m.group(2)), I(m.group(3))), (tt["bp"], tt["bc"], tt["bp"] - tt["bc"]), "buts pour, contre, différence"),
            "buts", re.I)
        self.exige(p, r"FORME" + SEP + r"((?:[VND]\s*\|?\s*){5})", lambda m: self.ok(
            p, m, [1], re.findall(r"[VND]", m.group(1)), F["forme"], "forme des 5 derniers matchs"), "forme", re.I)
        # les matchs
        lus = {}
        for m in re.finditer(r"J(\d+)" + SEP + r"(DOM|EXT)" + SEP + r"([A-Za-zéÉ ]+?)\s*\((\d+)(?:er|e)\)" + SEP + r"(?:TOP 4" + SEP + r")?(?:ALLER" + SEP +
                             r")?(\d+)-(\d+)(\*?)" + SEP + r"([VND])", p.t):
            j = I(m.group(1))
            d = next((x for x in F["matchs"] if x["j"] == j), None)
            lus[j] = 1
            if not d:
                self.ok(p, m, [1], j, "aucun match", "match")
                continue
            self.ok(p, m, [1, 4, 5, 6], (m.group(2), club_de(m.group(3)), I(m.group(4)), I(m.group(5)), I(m.group(6)), m.group(8), bool(m.group(7))),
                    (d["lieu"], d["adv"], d["rang_adv"], d["bp"], d["bc"], d["res"], d["pen"]), f"J{j}")
            self.ok(p, m, [], "TOP 4" in m.group(0), d["rang_adv"] <= 4, f"J{j}, badge TOP 4")
        if lus:
            self.ok(p, re.search(".", p.t), [], sorted(lus), [d["j"] for d in F["matchs"]][-len(lus):], "liste des matchs")
        # haut de tableau
        for cle, motif in (("top4", r"(\d+)\s*/\s*(\d+)" + SEP + r"victoires? contre le top 4" + SEP + r"(\d+)-(\d+)-(\d+), (\d+) buts? pour, (\d+)" + SEP + r"contre"),
                           ("top6", r"(\d+)\s*/\s*(\d+)" + SEP + r"points? contre le top 6" + SEP + r"(\d+)-(\d+)-(\d+), (\d+) buts? pour, (\d+)" + SEP + r"contre")):
            b = F[cle]
            att = ((b["V"], b["n"]) if cle == "top4" else (b["pts"], 3 * b["n"])) + (b["V"], b["N"], b["D"], b["bp"], b["bc"])
            court = r"(\d+)\s*/\s*(\d+)" + SEP + (r"victoires? contre le top 4" if cle == "top4" else r"points? contre le top 6") + SEP + r"([^|]+?)(?= \||$)"
            self.exige_un(p, [(motif, lambda m, att=att, cle=cle: self.ok(p, m, range(1, 8), tuple(I(m.group(k)) for k in range(1, 8)), att, cle.replace("top", "face au top "))),
                              (court, lambda m, b=b, cle=cle: self.ok(p, m, [1, 2, 3], (I(m.group(1)), I(m.group(2)), self._vnd_cite(m.group(3))),
                                                                   ((b["V"], b["n"]) if cle == "top4" else (b["pts"], 3 * b["n"])) + (self._vnd_cite(m.group(3), b),), cle.replace("top", "face au top ")))],
                          cle, re.I)
        self.tous(p, r"Top 4 actuel\s*:\s*([^.|]+)\.", lambda m: self.ok(p, m, [], [club_de(x) for x in m.group(1).split(",")], F["liste_top4"], "top 4 actuel"))
        # domicile / extérieur
        for k, lib in (("DOM", "domicile"), ("EXT", "l'extérieur")):
            b = F[k]
            mo = re.search(r"À " + ("DOMICILE" if k == "DOM" else "L'EXTÉRIEUR") + SEP + r"(\d+) pts?" + SEP + r"en (\d+) matchs,?" + SEP + r"(\d+) %" + SEP +
                           r"de" + SEP + r"victoires" + SEP + r"((?:[VND]" + SEP + r"J\d+" + SEP + r")*)(\d+)-(\d+)\. (\d+)(?:er|e) à " + re.escape(lib), p.t, re.I)
            if not mo:
                self.out.append(f"{COR}page {p.k:02d}, bloc « à {lib} » introuvable")
                continue
            seq = [(I(j), r) for r, j in re.findall(r"([VND])" + SEP + r"J(\d+)", mo.group(4))]
            for x in re.finditer(r"J(\d+)", mo.group(4)):
                p.vus.update(y.start() for y in TOUT.finditer(p.t, mo.start(4) + x.start(1) - 0, mo.start(4) + x.end(1)))
            if seq != b["res"] and seq == b["res"][-len(seq):]:
                manque = ", ".join(f"J{j}" for j, _ in b["res"][:len(b["res"]) - len(seq)])
                self.out.append(f"{COR}page {p.k:02d}, bloc « à {lib} » : {b['n']} matchs annoncés, {len(seq)} résultats affichés ({manque} manque)")
                seq = b["res"]
            self.ok(p, mo, [1, 2, 3, 5, 6, 7], (I(mo.group(1)), I(mo.group(2)), I(mo.group(3)), seq, I(mo.group(5)), I(mo.group(6)), I(mo.group(7))),
                    (b["pts"], b["n"], b["pv"], b["res"], b["bp_t"], b["bc_t"], b["rang"]), f"bilan à {lib}")
        # évolution au classement
        mo = re.search(r"JOURNÉE PAR JOURNÉE" + SEP + r"((?:\d+" + SEP + r")+?)((?:\d+" + SEP + r"J\d+" + SEP + r"\d+-\d+" + SEP + r")+)", p.t, re.I)
        if mo:
            ax = [I(x) for x in re.findall(r"\d+", mo.group(1))]
            self.ok(p, mo, [1], ax, list(range(1, 13)), "axe des rangs")
            ev = [(I(j), I(r)) for r, j in re.findall(r"(\d+)" + SEP + r"J(\d+)" + SEP + r"\d+-\d+", mo.group(2))]
            sc = [(I(j), I(a), I(b)) for j, a, b in re.findall(r"J(\d+)" + SEP + r"(\d+)-(\d+)", mo.group(2))]
            self.ok(p, mo, [2], (ev, sc), (F["evol"], [(d["j"], d["bp"], d["bc"]) for d in F["matchs"]]), "évolution au classement")
        elif "JOURNÉE PAR JOURNÉE" in p.t.upper():
            self.out.append(f"{VER}page {p.k:02d}, courbe du classement non relue (format inconnu)")
        self.bilan_identite(p)
        # 30 secondes : phrases
        self.tous(p, r"les CPA \((\d+) buts? sur (\d+), (\d+) % contre (\d+) % en D1\)", lambda m: self.ok(
            p, m, [1, 2, 3, 4], tuple(I(m.group(k)) for k in range(1, 5)), (F["types_p"]["CPA"][0], F["bp"], F["types_p"]["CPA"][1], F["types_d1"]["CPA"]), "CPA (30 secondes)"))
        self.tu(p, r"([A-Z][A-Z.' -]+?) et ([A-Z][A-Z.' -]+?) \((\d+) buts chacun\)", lambda m: self.ok(
            p, m, [3], (F["buteurs"].get(self.jid(m.group(1)), 0), F["buteurs"].get(self.jid(m.group(2)), 0)), (I(m.group(3)),) * 2, "buts des deux premiers buteurs"))
        self.tu(p, r"et ([A-Z][A-Z.' -]+?) \((\d+) buts?\)", lambda m: self.ok(
            p, m, [2], I(m.group(2)), F["buteurs"].get(self.jid(m.group(1)), 0), f"buts de {m.group(1)}"))
        self.tous(p, r"(\d+) % des buts encaissés en 2e" + SEP + r"mi-temps", lambda m: self.ok(p, m, [1], I(m.group(1)), pct(F["mt_c"][1], F["bc"]), "% encaissés en 2e mi-temps"))
        self.tous(p, r"LES (\d+) MATCHS", lambda m: self.ok(p, m, [1], I(m.group(1)), F["nm"], "nombre de matchs"))

    def _penalite(self, p, m):
        I = self.i
        d = next((x for x in self.F["matchs"] if x["j"] == I(m.group(1))), None)
        o = self.S.officiel(next(x for x in self.S.de(self.club) if x["j"] == d["j"])) if d else None
        lu = (I(m.group(2)), I(m.group(3)), (I(m.group(4)), I(m.group(5))) if m.group(4) else (I(m.group(6)), I(m.group(7)), I(m.group(8))))
        att = (d["bp"], d["bc"], (o["bp"], o["bc"]) if o and not o["malus"] else (o["bp"], o["bc"], o["malus"])) if d and o["penalite"] else None
        self.ok(p, m, range(1, 9), lu, att, f"note pénalité J{m.group(1)}")

    # -- pages 2 et 3 : attaque et défense
    def _cote(self, p, c):
        """c = 'p' (buts marqués) ou 'c' (encaissés)"""
        F, I = self.F, self.i
        n = F["bp"] if c == "p" else F["bc"]
        lib = "BUTS MARQUÉS" if c == "p" else "BUTS ENCAISSÉS"
        self.exige(p, r"(\d+)" + SEP + lib + SEP + r"en (\d+) matchs", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (n, F["nm"]), lib.lower()), lib.lower(), re.I)
        self.tous(p, r"(\d+) buts?(?: encaissés)? en (\d+) matchs\.", lambda m: self.ok(p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (n, F["nm"]), "titre de la page"))
        par = "BUTS PAR MATCH" if c == "p" else "ENCAISSÉS PAR MATCH"
        self.exige(p, par + SEP + r"(\d+,\d)" + SEP + r"D1\s*:\s*(\d+,\d) par équipe", lambda m: self.ok(
            p, m, [1, 2], (m.group(1), m.group(2)), (dec(F["bpm"] if c == "p" else F["bcm"]), dec(F["moy_d1"])), par.lower()), par.lower(), re.I)
        # types d'action
        tp = F["types_" + c]
        TY = r"(Transition|CPA|Attaque placée|Attaque rapide|Power play|Penalty)" + SEP + r"(\d+)" + SEP + r"\((\d+) %(?:\)" + SEP + r"\(|, )D1 (\d+) %\)"
        L = re.findall(TY, p.t, re.I)
        for m in re.finditer(TY, p.t, re.I):
            ty = next(t for t in TYPES if t.lower() == m.group(1).lower())
            self.ok(p, m, [2, 3, 4], (I(m.group(2)), I(m.group(3)), I(m.group(4))), (tp[ty][0], tp[ty][1], F["types_d1"][ty]), f"type {ty}")
        if L:
            ordre = [next(t for t in TYPES if t.lower() == x[0].lower()) for x in L]
            att = sorted(TYPES, key=lambda t: (-tp[t][0], TYPES.index(t)))
            self.ok(p, re.search(".", p.t), [], ordre, att, "ordre des types d'action")
        else:
            self.out.append(f"{COR}page {p.k:02d}, tableau des types d'action introuvable")
        cpa = F["cpa_" + c]
        self.tous(p, r"Détail des (\d+) CPA\s*:\s*([^|.]+)\.", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), self._liste_cpa(m.group(2))), (sum(cpa.values()), dict(cpa)), "détail des CPA"))
        self.tu(p, r"Les (\d+) buts sur CPA : ([^.]+)\.", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), self._liste_cpa(m.group(2))), (sum(cpa.values()), dict(cpa)), "détail des CPA"))
        self.tu(p, r"Les (\d+) sur power play : ([^.]+)\.", lambda m: self._pp_liste(p, m, c))
        # tranches
        tr = F["tr_" + c]
        mo = re.search(r"\(PAR TRANCHE DE 5 MIN\)" + SEP + r"((?:\d+" + SEP + r"){8})((?:\d+-\d+" + SEP + r"){8})", p.t, re.I)
        mo2 = re.search(r"\(PAR TRANCHE DE 5 MIN\)((?: \| \d+ \| \d+-\d+){8})", p.t, re.I)
        if mo2:
            self.ok(p, mo2, [1], ([I(x) for x in re.findall(r"\| (\d+) \| \d+-", mo2.group(1))], re.findall(r"\d+-\d+", mo2.group(1))),
                    (tr, [f"{a}-{a + 4}" for a in range(1, 41, 5)]), "buts par tranche de 5 min")
        elif mo:
            self.ok(p, mo, [1, 2], ([I(x) for x in re.findall(r"\d+", mo.group(1))], re.findall(r"\d+-\d+", mo.group(2))),
                    (tr, [f"{a}-{a + 4}" for a in range(1, 41, 5)]), "buts par tranche de 5 min")
        else:
            self.out.append(f"{COR}page {p.k:02d}, buts par tranche de 5 min introuvables")
        mt = F["mt_" + c]
        self.tu(p, r"(?:^| )(\d+) buts dans les 5 dernières minutes\.", lambda m: self.ok(p, m, [1], I(m.group(1)), len(F["fin_" + c]), "buts dans les 5 dernières minutes"))
        self.tu(p, r"(\d+) % des buts sur ([a-zé ]+?)\.", lambda m: self.ok(
            p, m, [1], I(m.group(1)), F["types_" + c][self._type_nom(m.group(2))][1] if self._type_nom(m.group(2)) else None, "titre (part d'un type)"))
        self.tu(p, r"(\d+) buts encaissés sur (\d+) après la pause\.", lambda m: self.ok(p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["mt_c"][1], F["bc"]), "titre (après la pause)"))
        self.tous(p, r"(\d+) buts? en 1re mi-temps,\s*\|?\s*(\d+) en 2e", lambda m: self.ok(p, m, [1, 2], (I(m.group(1)), I(m.group(2))), mt, "buts par mi-temps"))
        return n

    @staticmethod
    def _liste_cpa(t):
        out = {}
        for n, x in re.findall(r"(\d+) ([a-zé ]+?)(?:,|$)", t.strip()):
            k = next((k for k, (s, pl) in LIB.items() if x.strip() in (s, pl)), x.strip())
            out[k] = int(n)
        return out

    def p_attaque(self, p):
        F, I = self.F, self.i
        self._cote(p, "p")
        self.tous(p, r"BUTS AVEC PASSE DÉC\.?" + SEP + r"(\d+) %" + SEP + r"D1\s*:\s*(\d+) %", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["p_pd"], F["p_pd_d1"]), "% avec passe décisive"), re.I)
        self.exige(p, r"BUTEURS DIFFÉRENTS" + SEP + r"(\d+)" + SEP + r"D1\s*:\s*(\d+,\d) (?:en moyenne|par équipe)", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), m.group(2)), (F["nb_buteurs"], dec(F["nb_buteurs_d1"])), "buteurs différents"), "buteurs différents", re.I)
        self.exige(p, r"PART DU 1ER BUTEUR" + SEP + r"(\d+) %" + SEP + r"(?:(?:(\d+) à égalité|[^|,]+), )?D1\s*:\s*(\d+) %", lambda m: self.ok(
            p, m, [1, 2, 3], (I(m.group(1)), I(m.group(2)) if m.group(2) else 1, I(m.group(3))), (F["part1"], F["nb_part1"], F["part1_d1"]), "part du 1er buteur"),
            "part du 1er buteur", re.I)
        # buteurs et passeurs
        mo = re.search(r"\| BUTEURS \|(.*?)\| PASSEURS \|(.*?)(?:Duos? qui revien(?:nen)?t|Pas de duo)", p.t, re.I)
        if mo:
            self._liste_joueurs(p, mo, 1, F["buteurs"], "but", F["bp"])
            self._liste_joueurs(p, mo, 2, F["passeurs"], "passe", None)
        else:
            self.out.append(f"{COR}page {p.k:02d}, buteurs et passeurs introuvables")
        self.tu(p, r"Duos? qui revien(?:nen)?t\s*:\s*(.+?), (\d+) buts", lambda m: self._duos(p, m))
        self.tous(p, r"BUTS SUR CPA" + SEP + r"(\d+)" + SEP + r"(\d+) % des buts, D1 (\d+) %", lambda m: self.ok(
            p, m, [1, 2, 3], (I(m.group(1)), I(m.group(2)), I(m.group(3))), (F["types_p"]["CPA"][0], F["types_p"]["CPA"][1], F["types_d1"]["CPA"]), "buts sur CPA"))
        self.tu(p, r"avec (\d+) buteurs", lambda m: self.ok(p, m, [1], I(m.group(1)), F["nb_buteurs"], "nombre de buteurs"))
        self.tu(p, r"\+ (\d+) buts? contre son camp", lambda m: self.ok(p, m, [1], I(m.group(1)), F["csc"], "buts contre son camp"))
        self.tous(p, r"(\d+) buts? dans les 5 dernières minutes\s*\|?\s*\((\d+) % de leurs buts, D1\s*:\s*(\d+) %\)", lambda m: self.ok(
            p, m, [1, 2, 3], tuple(I(m.group(k)) for k in (1, 2, 3)), (len(F["fin_p"]), pct(len(F["fin_p"]), F["bp"]), F["fin_d1"]), "buts dans les 5 dernières minutes"))
        self.tous(p, r"marqué (\d+) des (\d+) buts sur ([a-zé ]+?) de toute la D1 \(([^)]+)\)", lambda m: self._special(p, m))
        self.tous(p, r"(\d+) % (?:de leurs buts|des buts d[e'u] ?[^,|]*?), (\d+) % en moyenne en D1", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["types_p"]["CPA"][1], F["types_d1"]["CPA"]), "part des CPA"))

    def _liste_joueurs(self, p, mo, g, C, mot, total):
        I = self.i
        seg = mo.group(g)
        base = mo.start(g)
        lus = {}
        for m in re.finditer(r"\| ([A-Z][a-zéèëïçA-Z' -]*?[a-zéèëïç] [A-Z][A-Z' -]+|[A-Z][A-Z' -]+) \| (\d+)(?: \| (\d+) %)?", "|" + seg):
            nom, n = self.jid(m.group(1)) or net(m.group(1)), I(m.group(2))
            m_ = m
            class G:
                def group(self, k):
                    return m_.group(k - 1)
                def start(self, k):
                    return m_.start(k - 1)
                def end(self, k):
                    return m_.end(k - 1)
            m = G()
            lus[nom] = n
            for k in (3, 4):
                if m.group(k):
                    p.vus.update(x.start() for x in TOUT.finditer(p.t, base + m.start(k) - 1, base + m.end(k) - 1))
            self.verifies += 1
            if C.get(nom, 0) != n:
                self.out.append(f"{COR}page {p.k:02d}, {self.nom_id(nom)} : {n} {mot}(s) dans le document, la base en donne {C.get(nom, 0)}")
            if m.group(4) and total:
                self.ok(p, re.search(".", p.t), [], I(m.group(4)), pct(n, total), f"part de {nom}")
        for m in re.finditer(r"(\d+)(?: \| | )" + mot + r"s?\s*:\s*(.+?)(?<! [A-Z])(?<! [A-Z][a-z])\.(?=\s*\|?\s*(?:\d+(?: \| | )" + mot + r"s? :|\+|$|\|\s*[A-Z]{4}))", seg):
            n = I(m.group(1))
            p.vus.update(x.start() for x in TOUT.finditer(p.t, base + m.start(1), base + m.end(1)))
            for x in m.group(2).replace("|", " ").split(","):
                nom = self.jid(x) or net(x)
                lus[nom] = n
                self.verifies += 1
                if C.get(nom, 0) != n:
                    self.out.append(f"{COR}page {p.k:02d}, {self.nom_id(nom)} : {n} {mot}(s) dans le document, la base en donne {C.get(nom, 0)}")
        manque = sorted(set(C) - set(lus))
        self.verifies += 1
        if manque:
            self.out.append(f"{COR}page {p.k:02d}, {mot}s absents de la liste : {', '.join(self.nom_id(x) for x in manque)}")
        ordre = list(lus)
        att = sorted(ordre, key=lambda k: -lus[k])
        if [lus[k] for k in ordre] != [lus[k] for k in att]:
            self.out.append(f"{COR}page {p.k:02d}, liste des {mot}s pas dans l'ordre")

    def _duos(self, p, m):
        n = self.i(m.group(2))
        D = self.F["duos"]
        paires = [tuple(self.jid(x) for x in d.split(" pour ")) for d in re.split(r",| et ", m.group(1)) if " pour " in d]
        self.ok(p, m, [2], [(a, b, D.get((a, b), 0)) for a, b in paires], [(a, b, n) for a, b in paires], "duos")
        self.ok(p, m, [], n, max(D.values()) if D else 0, "duo qui revient le plus")

    def _special(self, p, m):
        I, F = self.i, self.F
        k = next((k for k, (s, pl) in LIB.items() if m.group(3) in (s, pl)), m.group(3))
        qui = Counter(b["buteur"]["id"] if b["buteur"] else "CSC" for b in self.S.buts if b["club"] == self.club and b["origine"] == k)
        lus = {self.jid(a): I(b) for a, b in re.findall(r"([A-Z][A-Z.' -]+?) (\d+)", m.group(4))}
        self.ok(p, m, [1, 2, 4], (I(m.group(1)), I(m.group(2)), lus), (F["orig_p"][k], F["orig_d1"][k], dict(qui)), f"buts sur {m.group(3)}")

    def p_defense(self, p):
        F, I = self.F, self.i
        self._cote(p, "c")
        self.exige(p, r"EN 2E MI-TEMPS" + SEP + r"(\d+) %" + SEP + r"(\d+) buts sur (\d+)", lambda m: self.ok(
            p, m, [1, 2, 3], tuple(I(m.group(k)) for k in (1, 2, 3)), (pct(F["mt_c"][1], F["bc"]), F["mt_c"][1], F["bc"]), "encaissés en 2e mi-temps"),
            "en 2e mi-temps", re.I)
        self.exige_un(p, [(r"DANS LES 5 DERN\. MIN" + SEP + r"(\d+)" + SEP + r"(\d+) % des buts encaissés", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (len(F["fin_c"]), pct(len(F["fin_c"]), F["bc"])), "encaissés dans les 5 dernières minutes")),
            (r"APRÈS LA (35)E" + SEP + r"(\d+)" + SEP + r"((?:J\d+(?:, | et )?)+)", lambda m: self.ok(
                p, m, [1, 2, 3], (I(m.group(2)), [I(x) for x in re.findall(r"J(\d+)", m.group(3))]), (len(F["fin_c"]), sorted({b["j"] for b in F["fin_c"]})),
                "encaissés après la 35e"))], "dans les 5 dernières minutes", re.I)
        self.exige(p, r"MATCHS? SANS ENCAISSER" + SEP + r"(\d+)" + SEP + r"D1\s*:\s*(\d+) sur (\d+)", lambda m: self.ok(
            p, m, [1, 2, 3], tuple(I(m.group(k)) for k in (1, 2, 3)), (F["cs"], F["cs_d1"], F["nd"]), "matchs sans encaisser"), "match sans encaisser", re.I)
        self.tous(p, r"(\d+) buts sur corner ou touche", lambda m: self.ok(
            p, m, [1], I(m.group(1)), F["cpa_c"]["corner"] + F["cpa_c"]["touche off"], "buts encaissés sur corner ou touche"))
        self.tous(p, r"(\d+) % des buts encaissés, (\d+) % en moyenne en D1", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["types_c"]["CPA"][1], F["types_d1"]["CPA"]), "part des CPA encaissés"))
        tr = F["tr_c"]
        mx = max(tr)
        self.tous(p, r"Moments? les? plus fragiles?\s*:\s*([^(]+)\((\d+) buts?", lambda m: self.ok(
            p, m, [1, 2], ([x for x in re.findall(r"(\d+)e(?:-| à )(\d+)e", m.group(1))], I(m.group(2))),
            ([(str(a), str(a + 4)) for a, n in zip(range(1, 41, 5), tr) if n == mx], mx), "moment le plus fragile"))
        # gestion du score
        o, c, mn = F["ouvre"], F["encaisse1"], F["mene_mt"]
        tous_p = [d for d in self.S.vu if d["premier"] and d["j"] <= self.J]
        taux = sum(d["res"] == "V" for d in tous_p) / len(tous_p) if tous_p else 0
        self.tous(p, r"Quand (?:ils|les \w+|[A-Z][\w' ]+?) ouvre(?:nt)? le score" + SEP + r"(\d+) fois" + SEP + r"([^|(]*)(?:\(D1 : (\d+) sur (\d+)\))?", lambda m: self.ok(
            p, m, [1, 2, 3, 4], (I(m.group(1)), self._vnd(m.group(2)), I(m.group(3)) if m.group(3) else None),
            (o["n"], (o["V"], o["N"], o["D"]), round(taux * I(m.group(4))) if m.group(4) else None), "quand ils ouvrent le score"))
        self.tous(p, r"Quand (?:ils|les \w+|[A-Z][\w' ]+?) encaisse(?:nt)? le 1er but" + SEP + r"(\d+) fois" + SEP + r"([^|]*)", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), self._vnd(m.group(2))), (c["n"], (c["V"], c["N"], c["D"])), "quand ils encaissent le 1er but"))
        self.tous(p, r"Menés? à la mi-temps" + SEP + r"(\d+) fois(?:" + SEP + r"(\d+) points? pris sur (\d+))?(?:" + SEP + r"([^|]*\d[^|]*))?", lambda m: self.ok(
            p, m, [1, 2, 3, 4], (I(m.group(1)), I(m.group(2) or 0), I(m.group(3) or 0), self._vnd(m.group(4) or "")),
            (mn["n"], mn["pts"] if mn["n"] and m.group(2) else 0, 3 * mn["n"] if m.group(3) else 0, (mn["V"], mn["N"], mn["D"]) if m.group(4) else (0, 0, 0)), "menés à la mi-temps"))
        self.tous(p, r"Temps passé derrière au score" + SEP + r"(\d+) %" + SEP + r"\(?D1 :? ?(\d+) %\)?", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["derriere"], F["derriere_d1"]), "temps passé derrière"))
        self.tous(p, r"Points perdus après avoir mené" + SEP + r"(\d+)(?:" + SEP + r"en (\d+) matchs)?", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2)) if m.group(2) else None), (F["perdus"], F["perdus_n"] if m.group(2) else None), "points perdus après avoir mené"))
        pr = [d for d in self.S.de(self.club) if d["a_mene"] and d["res"] != "V"]
        self.tous(p, r"Points perdus après avoir mené" + SEP + r"\d+" + SEP + r"((?:[A-Z][A-Za-z ]+,? \d+-\d+(?:, )?)+)\s*\|", lambda m: self.ok(
            p, m, [1], [(club_de(a), I(x), I(y)) for a, x, y in re.findall(r"([A-Z][A-Za-z ]+?),? (\d+)-(\d+)", m.group(1))],
            [(d["adv"], d["bp"], d["bc"]) for d in pr], "matchs des points perdus après avoir mené"))
        self.tous(p, r"Victoires? après avoir été menés?" + SEP + r"(\d+)" + SEP + r"\(?D1 :? ?(\d+,\d) par club\)?", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), m.group(2)), (F["remontees"], dec(F["remontees_d1"])), "victoires après avoir été menés"))
        self.tous(p, r"aucun match sans encaisser", lambda m: self.ok(p, m, [], F["cs"], 0, "aucun match sans encaisser"))
        self.tu(p, r"Laval encaisse peu : (\d+) buts sur ([a-zé ]+?)\.|encaisse peu : (\d+) buts sur ([a-zé ]+?)\.", lambda m: self.ok(
            p, m, [1, 3], I(m.group(1) or m.group(3)), F["types_c"][self._type_nom(m.group(2) or m.group(4))][0], "buts encaissés sur un type"))
        self.tu(p, r"\((\d+) sur (\d+)\) vient d'une ([a-zé ]+?) ou d'une ([a-zé ]+?), contre un sur (deux|trois|quatre) en D1", lambda m: self._deux_types(p, m))

    @staticmethod
    def _vnd_cite(t, b=None):
        """victoires, nuls, défaites cités dans la phrase (ceux qui ne sont pas cités ne sont pas comparés)"""
        out = {}
        for k, mot in (("V", "victoire"), ("N", "nul"), ("D", "défaite")):
            x = re.search(r"(\d+) " + mot + r"s?", t)
            if x:
                out[k] = b[k] if b else int(x.group(1))
        return out

    @staticmethod
    def _vnd(t):
        v = re.search(r"(\d+) victoires?", t)
        n = re.search(r"(\d+) nuls?", t)
        d = re.search(r"(\d+) défaites?", t)
        return tuple(int(x.group(1)) if x else 0 for x in (v, n, d))

    # -- page 4 : selon l'adversaire
    def p_niveau(self, p):
        F, I = self.F, self.i
        z = re.search(r"MATCHS CONTRE LE (TOP 6|TOP 4|5E ET LE 6E|7E AU 12E)", p.t)
        self.zone_force = {"TOP 6": (1, 6), "TOP 4": (1, 4), "5E ET LE 6E": (5, 6), "7E AU 12E": (7, 12)}[z.group(1)] if z and "TOP 6" in z.group(1) else None
        for lib in ("Top 4", "5e et 6e", "7e au 12e"):
            b = self._niveau_doc(lib)
            m2 = re.search(re.escape(lib) + SEP + r"(\d+) pts sur (\d+)" + SEP + r"(\d+)-(\d+)-(\d+)" + SEP + r"(\d+)-(\d+)", p.t)
            if m2:
                self.ok(p, m2, range(1, 8), tuple(I(m2.group(k)) for k in range(1, 8)), (b["pts"], 3 * b["n"], b["V"], b["N"], b["D"], b["bp"], b["bc"]), f"contre {lib}")
                continue
            mo = re.search(re.escape(lib) + SEP + r"(?:[A-Z ]+ \d+(?:er|e)" + SEP + r")?(\d+)" + SEP + r"(\d+)" + SEP + r"(\d+)-(\d+)-(\d+)" + SEP + r"(\d+)" + SEP +
                           r"(\d+)" + SEP + r"(\d+) %", p.t)
            if not mo:
                self.out.append(f"{COR}page {p.k:02d}, ligne « {lib} » introuvable")
                continue
            self.ok(p, mo, range(1, 9), tuple(I(mo.group(k)) for k in range(1, 9)), (b["n"], b["pts"], b["V"], b["N"], b["D"], b["bp"], b["bc"], b["pv"]), f"contre {lib}")
        ref = self.S.rangs()[self.pour or self.club]
        self.tous(p, r"([A-Z][A-Z' ]*?) (\d+)(?:er|e) \|", lambda m: self.ok(p, m, [2], (club_de(m.group(1)), I(m.group(2))), (self.pour or self.club, ref), "rang du club de référence")
                  if club_de(m.group(1)) else None)

        # frise : matchs de la zone
        self.tu(p, r"(\d+) points sur (\d+), (\d+) buts? de (moins|plus) que leurs adversaires", lambda m: self._phrase_zone(p, m))
        par_ligne = False
        vus_j = []
        for m in re.finditer(r"([A-Z][\w' ]+?) (\d+)(?:er|e) \| J(\d+), (à l'extérieur|à domicile) \| (\d+)-(\d+) \| ([VND])", p.t):
            d = next((x for x in F["matchs"] if x["j"] == I(m.group(3))), None)
            vus_j.append(I(m.group(3)))
            self.ok(p, m, [2, 3, 5, 6], (club_de(m.group(1)), I(m.group(2)), I(m.group(5)), I(m.group(6)), m.group(7), "domicile" in m.group(4)),
                    (d["adv"], d["rang_adv"], d["bp"], d["bc"], d["res"], d["lieu"] == "DOM") if d else None, f"frise J{m.group(3)}")
        if vus_j:
            self.ok(p, None, [], sorted(vus_j), sorted(d["j"] for d in self._zone_matchs()), "matchs de la frise")
            fin = list(re.finditer(r"((?: \| \d+)+) \| @victorfutsalpro", p.t))
            if fin:
                mins = [I(x) for x in re.findall(r"\d+", fin[-1].group(1))]
                att = sorted(b["min"] for d in self._zone_matchs() for b in self._buts_match(d))
                self.ok(p, fin[-1], [1], sorted(mins), att, "minutes des buts de la frise")
                par_ligne = True
        # mini-championnat entre les 6 premiers : « 11 | Laval | 9 | Goal FC ... »
        mo = re.search(r"CHAMPIONNAT ENTRE LES (\d+) PREMIERS((?: \| \d+ \| [A-Z][\w' ]+?)+) \| Points pris dans les (\d+) matchs", p.t)
        if mo:
            n = I(mo.group(1))
            R = self.S.rangs()
            top = [c for c, r in R.items() if r <= n]
            pts = {c: sum(self.S.officiel(d)["pts"] for d in self.S.de(c) if d["adv"] in top) for c in top}
            lus = [(club_de(c), I(x)) for x, c in re.findall(r"\| (\d+) \| ([A-Z][\w' ]+?)(?= \||$)", mo.group(2))]
            att = sorted(pts.items(), key=lambda t: -t[1])
            self.ok(p, mo, [1, 2, 3], (lus == sorted(lus, key=lambda t: -t[1]), sorted(lus), I(mo.group(3))), (True, sorted(att), n - 1), "mini-championnat du top " + str(n))
            self.tu(p, r"est aussi (\d+)(?:er|e) de ce mini-championnat", lambda m: self.ok(p, m, [1], I(m.group(1)), [c for c, _ in att].index(self.club) + 1, "rang au mini-championnat"))
        self.tu(p, r"leur marque (\d+,\d) buts par match et en encaisse (\d+,\d)", lambda m: self.ok(
            p, m, [1, 2], (m.group(1), m.group(2)), (dec(self._zone_b()["bp"] / self._zone_b()["n"]), dec(self._zone_b()["bc"] / self._zone_b()["n"])), "buts par match contre la zone"))
        self.tu(p, r"(Deux|Trois|\d+) nuls, contre ([A-Z][\w' ]+?) et (?:le |la |les )?([A-Z][\w' ]+?) : les (?:deux|trois) équipes qu'il n'a pas battues", lambda m: self.ok(
            p, m, [], sorted(filter(None, (club_de(m.group(2)), club_de(m.group(3))))), sorted(d["adv"] for d in self._zone_matchs() if d["res"] != "V"), "équipes non battues"))
        for m in re.finditer(r"J(\d+) ([A-Za-zéÉ ]+?) \((\d+)(?:er|e)\)" + SEP + r"(?:à l'extérieur|à domicile)" + SEP + r"((?:\d+ \| )*)(\d+)-(\d+)\*?" + SEP + r"([VND])", p.t):
            d = next((x for x in F["matchs"] if x["j"] == I(m.group(1))), None)
            self.ok(p, m, [1, 3, 5, 6], (club_de(m.group(2)), I(m.group(3)), I(m.group(5)), I(m.group(6)), m.group(7), "domicile" in m.group(0)),
                    (d["adv"], d["rang_adv"], d["bp"], d["bc"], d["res"], d["lieu"] == "DOM") if d else None, f"frise J{m.group(1)}")
            if m.group(4):
                par_ligne = True
                dd = next((x for x in self.S.de(self.club) if x["j"] == I(m.group(1))), None)
                self.ok(p, m, [4], sorted(I(x) for x in re.findall(r"\d+", m.group(4))), sorted(b["min"] for b in dd["buts"]) if dd else None,
                        f"minutes des buts de la frise, J{m.group(1)}")
        self.tu(p, r"(?:ont|a) marqué au moins (\d+) buts dans (\d+) de ces (\d+) matchs", lambda m: self._frise_n(p, m, "bp"))
        self.tu(p, r"Au moins (\d+) buts encaissés dans (\d+) de ces (\d+) matchs", lambda m: self._frise_n(p, m, "bc"))
        self.tu(p, r"[Aa]u moins (\d+) buts encaissés dans ces ()(\d+) matchs", lambda m: self._frise_n(p, m, "bc", tous=True))
        self.tu(p, r"(?:ont|a) marqué au moins (\d+) buts dans ces ()(\d+) matchs", lambda m: self._frise_n(p, m, "bp", tous=True))
        self.tu(p, r"n'(?:ont|a) marqué au moins (\d+) buts dans (aucun) de ces (\d+) matchs", lambda m: self._frise_n(p, m, "bp"))
        self.tu(p, r"n'(?:ont|a) encaissé au moins (\d+) buts dans (aucun) de ces (\d+) matchs", lambda m: self._frise_n(p, m, "bc"))
        self.tous(p, r"(?:LEURS|LES) (\d+) MATCHS CONTRE", lambda m: self.ok(p, m, [1], I(m.group(1)), self._zone_b()["n"], "matchs contre la zone"), re.I)
        # minutes des buts de la frise : toutes les minutes des matchs de la zone, dans l'ordre
        mo = None if par_ligne else re.search(r"Mi-temps \|(.*?)\| " + f"{p.k:02d}" + r" \|", p.t)
        if mo:
            g = mo.group(1)
            fin = max([x.end() for x in re.finditer(r"matchs\.", g)] + [0])
            mins = [I(x) for x in re.findall(r"\d+", g[fin:])]
            zone = self._zone_matchs()
            att = sorted(b["min"] for d in zone for b in self._buts_match(d))
            self.ok(p, None, [], sorted(mins), att, "minutes des buts de la frise")
            for x in TOUT.finditer(g, fin):
                p.vus.add(mo.start(1) + x.start())

    def _niveau_doc(self, lib):
        """Bilan contre un groupe de niveau. Un match perdu par pénalité y compte pour 0 point ; le -1 point de sanction
        n'y est pas retiré (il ne vient pas du match). Choix à valider par Victor : signalé une fois."""
        return dict(self.F["niveaux"][lib])

    def _zone_b(self):
        if getattr(self, "zone_force", None):
            L = self._zone_matchs()
            c = Counter(d["res"] for d in L)
            return dict(n=len(L), V=c["V"], N=c["N"], D=c["D"], pts=3 * c["V"] + c["N"], bp=sum(d["bp"] for d in L), bc=sum(d["bc"] for d in L))
        ref = self.S.rangs()[self.pour or self.club]
        return next(self._niveau_doc(l) for l, a, z in (("Top 4", 1, 4), ("5e et 6e", 5, 6), ("7e au 12e", 7, 12)) if a <= ref <= z)

    def _zone_matchs(self):
        if getattr(self, "zone_force", None):
            a, z = self.zone_force
            return [d for d in self.F["matchs"] if a <= d["rang_adv"] <= z]
        ref = self.S.rangs()[self.pour or self.club]
        a, z = next((a, z) for a, z in ((1, 4), (5, 6), (7, 12)) if a <= ref <= z)
        return [d for d in self.F["matchs"] if a <= d["rang_adv"] <= z][-6:]

    def _buts_match(self, d):
        return [b for b in self.S.buts if b["j"] == d["j"] and self.club in (b["dom"], b["ext"])]

    def _zone(self, p, m):
        b = self._zone_b()
        I = self.i
        e = 0 if m.group(5) else I(m.group(3)) * (1 if m.group(4) == "plus" else -1)
        self.ok(p, m, [1, 2, 3], (I(m.group(1)), I(m.group(2)), e), (b["pts"], 3 * b["n"], b["bp"] - b["bc"]), "bilan contre la zone")

    def _phrase_zone(self, p, m):
        b = self._zone_b()
        e = b["bp"] - b["bc"]
        self.ok(p, m, [1, 2, 3], (self.i(m.group(1)), self.i(m.group(2)), self.i(m.group(3)), m.group(4)),
                (b["pts"], 3 * b["n"], abs(e), "moins" if e < 0 else "plus"), "bilan contre la zone")

    def _frise_n(self, p, m, k, tous=False):
        L = self._zone_matchs()
        n = len(L) if tous else 0 if m.group(2) in ("aucun", None) else self.i(m.group(2))
        self.ok(p, m, [1, 2, 3], (self.i(m.group(1)), n, self.i(m.group(3))), (3, sum(d[k] >= 3 for d in L), len(L)), "matchs à 3 buts ou plus")

    # -- page 5 : fins de match et power play
    def p_fins(self, p):
        F, I = self.F, self.i
        self.exige_un(p, [(r"(\d+) BUTS? MARQUÉS?\s*\(\s*(\d+) % (?:de leurs buts|des buts d[eu]s? [\w' ]+?)\)", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (len(F["fin_p"]), pct(len(F["fin_p"]), F["bp"])), "buts marqués après la 35e")),
            (r"(\d+) BUTS? MARQUÉS? \| J\d+ \| \d+e", lambda m: self.ok(p, m, [1], I(m.group(1)), len(F["fin_p"]), "buts marqués après la 35e"))],
            "buts marqués après la 35e", re.I)
        self.exige_un(p, [(r"(\d+) BUTS? ENCAISSÉS?\s*\((?:dans (\d+) matchs?|(\d+) % des buts encaissés)\)", lambda m: self.ok(
            p, m, [1, 2, 3], (I(m.group(1)), I(m.group(2)) if m.group(2) else I(m.group(3))),
            (len(F["fin_c"]), len({b["j"] for b in F["fin_c"]}) if m.group(2) else pct(len(F["fin_c"]), F["bc"])), "buts encaissés après la 35e")),
            (r"(\d+) BUTS? ENCAISSÉS? \| J\d+ \| \d+e", lambda m: self.ok(p, m, [1], I(m.group(1)), len(F["fin_c"]), "buts encaissés après la 35e"))],
            "buts encaissés après la 35e", re.I)
        att = [(b["j"], b["min"], b["buteur"]["id"] if b["buteur"] else "CSC", COURT.get(b["origine"], b["origine"])) for b in F["fin_p"]]
        def court(x):        # « attaque placée » ou « att. placée » : même action
            k = next((k for k, (s1, _) in LIB.items() if x in (s1, COURT.get(k))), None)
            return COURT.get(k, k) if k else x
        ligne = r"J(\d+)" + SEP + r"(\d+)e" + SEP + r"([A-Z][A-Z.' -]+?) {1,3}([a-zé. ]+?)\s*\|"
        enc = re.search(r"\d+ BUTS? ENCAISSÉS? \|", p.t)
        haut = p.t[:enc.start()] if enc else p.t
        lus = [(I(j), I(mi), "CSC" if n.startswith("CSC") else self.jid(n), re.sub(r"^adverse ", "", a.strip()) if n.startswith("CSC") else a.strip())
               for j, mi, n, a in re.findall(ligne, haut)]
        lus = [(j, mi, n, court(a)) for j, mi, n, a in lus]
        if enc:          # buts encaissés détaillés : buteur adverse
            bas = p.t[enc.end():]
            bas = re.split(r"\| (?:LE POWER PLAY|DEUX SCÉNARIOS)", bas)[0]
            L2 = [(I(j), I(mi), n.strip(), a.strip()) for j, mi, n, a in re.findall(ligne, bas + " |")]
            if L2:
                lus2 = [(j, mi, self.S.du_document(n, next((b["club"] for b in F["fin_c"] if b["j"] == j and b["min"] == mi), self.club)), court(a)) for j, mi, n, a in L2]
                att2 = [(b["j"], b["min"], b["buteur"]["id"] if b["buteur"] else "CSC", COURT.get(b["origine"], b["origine"])) for b in F["fin_c"]]
                self.ok(p, None, [], sorted(lus2, key=str), sorted(att2, key=str), "buts encaissés après la 35e (journée, minute, buteur adverse, action)")
                for x in re.finditer(ligne, p.t[enc.end():]):
                    for g in (1, 2):
                        p.vus.add(enc.end() + x.start(g))
        for m in re.finditer(r"J(\d+)" + SEP + r"(\d+)e" + SEP + r"[A-Z][A-Z.' -]+? {1,3}[a-zé. ]+?\s*\|", p.t):
            self.ok(p, m, [1, 2], True, True, "")
        if lus or not re.search(r"\(\d+ % (?:de leurs buts|des buts d[eu]s? [\w' ]+?)\)" + SEP + r"[A-ZÉ][a-zé ]+" + SEP + r"\d+", p.t):
            self.ok(p, re.search(".", p.t), [], sorted(lus), sorted(att), "buts après la 35e (journée, minute, buteur, action)")
        for motif, L, quoi in ((r"\((?:dans \d+ matchs?|\d+ % des buts encaissés)\)", F["fin_c"], "encaissés"),
                               (r"\(\d+ % (?:de leurs buts|des buts d[eu]s? [\w' ]+?)\)", F["fin_p"], "marqués")):
            c = Counter(LIB[b["origine"]][0].capitalize() for b in L)
            mo = re.search(motif + SEP + r"((?:[A-ZÉ][a-zé ]+?" + SEP + r"\d+" + SEP + r")+)", p.t)
            if mo:
                lus2 = {a.strip(): I(n) for a, n in re.findall(r"([A-ZÉ][a-zé ]+?)" + SEP + r"(\d+)", mo.group(1))}
                self.ok(p, mo, [1], lus2, dict(c), f"types des buts {quoi} après la 35e")
        self.tu(p, r"J(\d+) contre (?:les |le |la )?([A-Za-zé ]+?) \((\d+)-(\d+)\) (Devant|Menés|À égalité) (\d+)-(\d+) à la (mi-temps|\d+e), puis (\d+) buts? (encaissés?|marqués?)[^(]*\(((?:\d+e(?:, )?)+)\)", lambda m: self._scenario(p, m))
        pp, pc = F["pp_p"], F["pp_c"]
        self.exige_un(p, [(r"(\d+)" + SEP + r"buts? marqués? en power play", lambda m: self.ok(p, m, [1], I(m.group(1)), len(pp), "buts marqués en power play")),
                          (r"BUTS? MARQUÉS? EN POWER PLAY \| (\d+) \| ([^|]+)", lambda m: self._pp_court(p, m, pp))], "buts marqués en power play")
        self.exige_un(p, [(r"(\d+)" + SEP + r"buts? encaissés? face au power play adverse", lambda m: self.ok(p, m, [1], I(m.group(1)), len(pc), "buts encaissés face au power play")),
                          (r"ENCAISSÉS SUR POWER PLAY ADVERSE \| (\d+) \| moyenne D1 : (\d+) par club", lambda m: self.ok(
                              p, m, [1, 2], (I(m.group(1)), m.group(2)), (len(pc), dec(F["pp_d1"]).replace(",0", "")), "buts encaissés face au power play"))],
                      "buts encaissés face au power play")
        self.bilan_fins(p)
        mo = re.search(r"buts? marqués? en power play (.*?) \d+ buts? encaissés? face au power play adverse (.*?) Moyenne D1", p.u)
        if mo:
            for g, L, marque in ((1, pp, True), (2, pc, False)):
                t = mo.group(g)
                d = re.match(r"dans (\d+) matchs, dont (\d+) après la 35e", t)
                if d:
                    self.ok(p, mo, [g], (I(d.group(1)), I(d.group(2))), (len({b["j"] for b in L}), sum(b["min"] >= 36 for b in L)), "power play (résumé)")
                    continue
                lus3 = []
                for bloc in re.split(r" ; |, (?=[A-Z][a-z])", t.strip()):
                    qui = re.match(r"(.+?) ((?:\d+e(?:, | et )?)+)(?: contre (?:le |la |les |l')?(.+))?$", bloc.strip())
                    if not qui:
                        continue
                    for x in re.findall(r"(\d+)e", qui.group(2)):
                        lus3.append((I(x), club_de(qui.group(3)) if marque and qui.group(3) else (self.jid(qui.group(1)) if marque else club_de(qui.group(1)))))
                att = [(b["min"], b["contre"] if marque else b["club"]) for b in L]
                if marque:
                    lus_b = [(I(x), self.jid(n)) for n, ms in re.findall(r"([A-Z][A-Za-z.' -]+?) ((?:\d+e(?:, | et )?)+)", t)
                             for x in re.findall(r"(\d+)e", ms)]
                    att2 = [(b["min"], b["buteur"]["id"] if b["buteur"] else "CSC") for b in L]
                    self.ok(p, mo, [g], sorted(lus_b), sorted(att2), "buts marqués en power play (minute, buteur)")
                else:
                    self.ok(p, mo, [g], sorted(lus3), sorted(att), "buts encaissés face au power play (minute, club)")
        self.tous(p, r"Moyenne D1\s*:\s*(\d+(?:,\d)?) buts? en power play par club", lambda m: self.ok(
            p, m, [1], m.group(1).replace(",0", ""), dec(F["pp_d1"]).replace(",0", ""), "moyenne D1 du power play"))

    def _scenario(self, p, m):
        I, F = self.i, self.F
        j = I(m.group(1))
        d = next((x for x in self.S.de(self.club) if x["j"] == j), None)
        if not d:
            return self.ok(p, m, [1], j, None, "scénario")
        # moment du scénario : 35e, sinon 30e, sinon mi-temps (le premier où le score ne donne pas encore le résultat final)
        def etat(t):
            sc = (0, 0)
            for b in d["buts"]:
                if b["min"] <= t:
                    sc = b["apres"]
            a_, c_ = sc[d["i"]], sc[1 - d["i"]]
            return "V" if a_ > c_ else "N" if a_ == c_ else "D"
        fin_t = "V" if d["bp"] > d["bc"] else "N" if d["bp"] == d["bc"] else "D"      # résultat du terrain
        tt = next((t for t in (35, 30) if etat(t) != fin_t), 20)
        lu_t = 20 if m.group(8) == "mi-temps" else I(m.group(8)[:-1])
        if lu_t != tt and not (tt == 20 and lu_t in (35, 30)):
            self.out.append(f"{COR}page {p.k:02d}, scénario J{j} : « à la {m.group(8)} », la base donne « à la {'mi-temps' if tt == 20 else str(tt) + 'e'} »")
        t = 20 if m.group(8) == "mi-temps" else I(m.group(8)[:-1])
        s = (0, 0)
        for b in d["buts"]:
            if b["min"] <= t:
                s = b["apres"]
        a = (s[d["i"]], s[1 - d["i"]])
        apres = [b for b in d["buts"] if b["min"] > t]
        marque = m.group(10).startswith("marqu")
        ap = [b["min"] for b in apres if (b["club"] == self.club) == marque]
        self.ok(p, m, [1, 3, 4, 6, 7, 8, 9, 11], (club_de(m.group(2)), I(m.group(3)), I(m.group(4)), I(m.group(6)), I(m.group(7)), m.group(5),
                                               I(m.group(9)), [I(x) for x in re.findall(r"(\d+)e", m.group(11))]),
                (d["adv"], d["bp"], d["bc"], a[0], a[1], "Devant" if a[0] > a[1] else "À égalité" if a[0] == a[1] else "Menés", len(ap), ap),
                f"scénario J{j}")

    # -- page 6 : effectif
    def p_effectif(self, p):
        F, I, S = self.F, self.i, self.S
        num = {j["id"]: j["num"] for j in S._joueurs_club(self.club)}
        for m in re.finditer(r"(\d+)\. ([A-Z][A-Z.' -]+?) \| (\d+) B, (\d+) PD", p.t):
            i = self.jid(m.group(2))
            self.ok(p, m, [1, 3, 4], (I(m.group(1)), I(m.group(3)), I(m.group(4))), (num.get(i), F["buteurs"].get(i, 0), F["passeurs"].get(i, 0)), f"joueur {m.group(2)}")
        for m in re.finditer(r"\| (\d+) \| (\d+)\. ([A-Z][A-Z.' -]+?) \|", p.t):
            self.ok(p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (num.get(self.jid(m.group(3))),) * 2, f"numéro de {m.group(3)}")
        for m in re.finditer(r"(?=\| (\d+)(?: \| | )([A-Z][A-Za-z.' -]{2,}?) \|)", p.t):
            i = self.jid(m.group(2))
            if i:
                self.ok(p, m, [1], I(m.group(1)), num.get(i), f"numéro de {m.group(2)}")
        POSTE = {"Gardien": "GB", "Meneur": "Meneur", "Ailier G": "Ailier G", "Ailier D": "Ailier D", "Pivot": "Pivot"}
        lus = {}
        for m in re.finditer(r"(?:^|\| )(\d+)\. ([A-Z][A-Z.' -]+?) \| (Gardien|Meneur|Ailier G|Ailier D|Pivot)(?= \||$)", p.t):
            i = self.jid(m.group(2))
            lus[POSTE[m.group(3)]] = i
            self.ok(p, m, [1], I(m.group(1)), num.get(i), f"numéro de {m.group(2)} (compo type)")
        if lus:
            self.ok(p, None, [], lus, dict(S.compo.get(self.club, {})), "compo type (fiche du club)")
        self.tu(p, r"(\d+) buteurs, (\d+) passeurs", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["nb_buteurs"], len([k for k in F["passeurs"] if k != "CSC"])), "nombre de buteurs et de passeurs"))
        # « Aussi décisif : CASAMAYOU, 1 passe ; X, 2 buts. » : joueurs décisifs hors des cartes
        mo = re.search(r"Aussi décisifs? : (.+?)\.(?: \||$)", p.t)
        if mo:
            cartes = {self.jid(x) for x in re.findall(r"\d+\. ([A-Z][A-Z.' -]+?) \| \d+ B, \d+ PD", p.t)}
            lus, att = [], []
            for noms, n, quoi in re.findall(r"([A-Z][A-Z.' -]+?(?: et [A-Z][A-Z.' -]+?)*), (\d+) (but|passe)s?(?: chacun)?", mo.group(1)):
                for nom in noms.split(" et "):
                    lus.append((self.jid(nom.strip()), quoi, I(n)))
            reste = [i for i in set(F["buteurs"]) | set(F["passeurs"]) if i not in cartes and i != "CSC"]
            for i in reste:
                if F["buteurs"].get(i):
                    att.append((i, "but", F["buteurs"][i]))
                if F["passeurs"].get(i):
                    att.append((i, "passe", F["passeurs"][i]))
            self.ok(p, mo, [1], sorted(lus, key=str), sorted(att, key=str), "« aussi décisif » (joueurs hors des cartes)")
        # détail sous chaque joueur : actions et moments, recalculés
        for m in re.finditer(r"\d+\. ([A-Z][A-Z.' -]+?) \| \d+ B, \d+ PD \| (.+?)(?=\| \d+ \| \d+\. |\| \d+\. [A-Z]|\| B : buts)", p.t):
            self._detail_joueur(p, m)
        # clés du match : phrases connues
        self.tous(p, r"Quand \w+ encaisse(?:nt)? le 1er but\s*:\s*(\d+) points? sur (\d+)", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["encaisse1"]["pts"], 3 * F["encaisse1"]["n"]), "points quand ils encaissent le 1er but"))
        self.tous(p, r"Les cpa\s*:\s*(\d+) de leurs (\d+) buts \((\d+) %, D1 (\d+) %\)", lambda m: self.ok(
            p, m, range(1, 5), tuple(I(m.group(k)) for k in range(1, 5)), (F["types_p"]["CPA"][0], F["bp"], F["types_p"]["CPA"][1], F["types_d1"]["CPA"]), "cpa (clés)"), re.I)
        self.tu(p, r"1er buteur\s*:\s*(\d+) buts? \((\d+) % du total\)(?: et (\d+) passes?(?: décisives?)?)?", lambda m: self._premier_cle(p, m))
        self.tu(p, r"[Ii]ls ont perdu (\d+) points? après avoir mené", lambda m: self.ok(p, m, [1], I(m.group(1)), F["perdus"], "points perdus après avoir mené"))
        self.tu(p, r"Ils encaissent (\d+) buts sur (\d+) (après la pause|en 1re mi-temps)", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["mt_c"][1 if "pause" in m.group(3) else 0], F["bc"]), "buts encaissés par mi-temps"))
        self.tu(p, r"Ils marquent (\d+) buts sur (\d+) (après la pause|en 1re mi-temps)", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["mt_p"][1 if "pause" in m.group(3) else 0], F["bp"]), "buts marqués par mi-temps"))
        self.tous(p, r"a marqué (\d+) des (\d+) buts sur jet franc de la D1", lambda m: self.ok(
            p, m, [1, 2], (I(m.group(1)), I(m.group(2))), (F["orig_p"]["jet franc"], F["orig_d1"]["jet franc"]), "jets francs"))
        self.tous(p, r"Contre le 7e au 12e\s*:\s*(\d+) points sur (\d+) \((\d+) victoires?, (\d+)\s*\|?\s*nuls?\)", lambda m: self.ok(
            p, m, range(1, 5), tuple(I(m.group(k)) for k in range(1, 5)),
            (F["niveaux"]["7e au 12e"]["pts"], 3 * F["niveaux"]["7e au 12e"]["n"], F["niveaux"]["7e au 12e"]["V"], F["niveaux"]["7e au 12e"]["N"]), "clé contre le 7e au 12e"))
        self.tous(p, r"Rester sous les (\d+) fautes", lambda m: self.ok(p, m, [1], I(m.group(1)), 5, "fautes"))
        # clés numérotées : 1, 2, 3... dans l'ordre, sans trou
        dc = p.t.find("CLÉS DU MATCH")
        cles = list(re.compile(r"\| (\d) \| [A-Z][^|]*\.").finditer(p.t, dc)) if dc >= 0 else []
        if cles:
            self.ok(p, None, [], [self.i(x.group(1)) for x in cles], list(range(1, len(cles) + 1)), "numéros des clés du match")
            p.vus.update(x.start(1) for x in cles)

    def _detail_joueur(self, p, m):
        I = self.i
        i = self.jid(m.group(1))
        bu = [b for b in self.S.buts if b["club"] == self.club and b["buteur"] and b["buteur"]["id"] == i]
        pa = [b for b in self.S.buts if b["club"] == self.club and b["passeur"] and b["passeur"]["id"] == i]
        txt = m.group(2).replace(" | ", " ").strip(" |")
        o = Counter(b["origine"] for b in (bu or pa))
        coupe = lambda k: COURT.get(k, k).lower()
        ok = True
        pris = []          # morceaux du texte relus : à la fin, aucun chiffre ne doit rester hors d'eux

        def cherche(motif):
            for x in re.finditer(motif, txt):
                pris.append(x.span())
                yield x
        for x in cherche(r"(\d+) ((?:att\. |attaques? )?[a-zé]+(?: [a-zé]+)?)"):
            n, lib = I(x.group(1)), x.group(2).strip().lower()
            if lib.startswith(("but", "passe", "match")):
                pris.pop()
                continue
            k = next((k for k, (s, pl) in LIB.items() if lib in (s, pl, pl.replace("attaques", "att."), s.replace("attaque", "att."), coupe(k))), None)
            if k is None and re.match(r"sur ", lib):
                pris.pop()
                continue
            ok &= k is not None and o.get(k, 0) == n
        x = re.match(r"^((?:[A-Za-zé. ]+, )+[A-Za-zé. ]+?) (?=\d|Buts?|A marqué|Passe)", txt)
        if x and not re.match(r"\d", txt):
            lus = [y.strip().lower() for y in x.group(1).split(",")]
            att = [coupe(k) for k, _ in sorted(o.items(), key=lambda t: -t[1])][:3]
            ok &= (sorted(lus) == sorted(att) or sorted(lus) == sorted(coupe(k) for k in o)) and len(o) > 1
        for x in cherche(r"(\d+) buts? après la (\d+)e"):
            ok &= x.group(2) == "35" and I(x.group(1)) == sum(b["min"] >= 36 for b in bu)
        for x in cherche(r"(\d+) buts? en (\d+)(?:re|e) MT"):
            ok &= x.group(2) in ("1", "2") and I(x.group(1)) == sum(b["mt"] == I(x.group(2)) for b in bu)
        for x in cherche(r"A marqué dans (\d+) matchs"):
            ok &= I(x.group(1)) == len({b["j"] for b in bu})
        for x in cherche(r"\bButs? ((?:\d+e(?:, | et )?)+)"):
            ok &= [I(y) for y in re.findall(r"(\d+)e", x.group(1))] == sorted(b["min"] for b in bu)
        for x in cherche(r"\bPasses? ((?:\d+e(?:, | et )?)+)"):
            ok &= sorted(I(y) for y in re.findall(r"(\d+)e", x.group(1))) == sorted(b["min"] for b in pa)[:3]
        for x in cherche(r"(\d+) passes pour ([A-Z][a-zA-Z'-]+(?: [A-Z][A-Z'-]+)*)"):
            ok &= I(x.group(1)) == sum(1 for b in pa if b["buteur"] and b["buteur"]["id"] == self.jid(x.group(2)))
        for x in cherche(r"(\d+) sur ([a-zé. ]+)"):
            k = next((k for k in LIB if coupe(k) == x.group(2).strip() or LIB[k][0] == x.group(2).strip()), None)
            ok &= k is not None and o.get(k, 0) == I(x.group(1))
        for x in TOUT.finditer(txt):
            if not any(a <= x.start() < z for a, z in pris):
                ok = False
        self.ok(p, m, [2], ok, True, f"détail de {m.group(1)} « {txt} »")

    # -- pages faites depuis les rapports de match (Nacsport) : pas dans la base
    def p_rapports(self, p):
        self.out.append(f"{VER}page {p.k:02d} « {p.titre()} » : chiffres des rapports de match, à relire avec le scanner des rapports "
                        "(XML de chaque match), pas avec la base")
        p.vus.update(m.start() for m in TOUT.finditer(p.t))

    # -- lancement
    PAGES = [(r"CLASSEMENT", "p_identite"), (r"Comment [\w' ]+ marque(?:nt)?\b|L'attaque", "p_attaque"), (r"Comment [\w' ]+ encaisse(?:nt)?\b|La défense", "p_defense"),
             (r"Selon l'adversaire", "p_niveau"), (r"Fins de match et power play", "p_fins"), (r"Effectif|L'effectif", "p_effectif"),
             (r"\| À retenir \|", "p_retenir"), (r"\| Qui a joué \|", "p_qui"), (r"\| Objectif maintien \|", "p_maintien"),
             (r"\| Les matchs du (?:maintien|titre) \|", "p_matchs_maintien"), (r"\| Objectif titre \|", "p_titre"),
             (r"\| Les fins de match \|", "p_fins"), (r"\| Aller plus loin \|", "p_offre"),
             (r"\| \d+ matchs à la loupe \||\| Les joueurs \|", "p_rapports"),
             (r"Notre collaboration|Les stats collectives|Les joueurs dans ces matchs|Depuis le début", "p_rapports")]

    def lancer(self):
        non = []
        for p in self.pages:
            h = next((f for motif, f in self.PAGES if re.search(motif, " | ".join(p.l[:6]))), None)
            self.zone_force = None
            try:
                if h:
                    getattr(self, h)(p)
                self.communes(p)
            except Exception as e:
                self.out.append(f"{COR}page {p.k:02d}, le scanner n'arrive pas à relire la page ({type(e).__name__} : {e})")
            if not h:
                non.append(p.k)
            # numéro de page et pied
            m = re.search(r"\| (\d\d) \|", p.t + " |")
            for x in re.finditer(r"(?:^|\| )(\d\d)(?= \||$)", p.t):
                if self.i(x.group(1)) == p.k:
                    p.vus.add(x.start(1))
        for p in self.pages:
            r = p.restes()
            if r and p.k not in non:
                self.out.append(f"{VER}page {p.k:02d}, chiffres non relus par le scanner : {', '.join(r[:15])}{'...' if len(r) > 15 else ''}")
        if non:
            self.out.append(f"{VER}pages non reconnues, non vérifiées : {', '.join(f'{k:02d}' for k in non)}")
        cor = [m for m in self.out if m.startswith(COR)]
        self.out.append(f"{OK if not cor else COR}{self.verifies} contrôles contre la base (J1 à J{self.J}), {len(cor)} erreur(s)")
        return self.out


def lire_pdf(pdf):
    return [Page(k, p.get_text().split("\n")) for k, p in enumerate(pymupdf.open(pdf), 1)]


MODES = {"officiel": "officiel (match perdu et point retiré)", "terrain": "terrain (sans pénalité)"}


def _ecart(lu, atts):
    """ne garde que les éléments qui changent d'une lecture à l'autre (en descendant dans les listes) :
    (ce que dit le document, {mode: valeur})"""
    vals = list(atts.values())
    if isinstance(lu, (tuple, list)) and all(isinstance(v, (tuple, list)) and len(v) == len(lu) for v in vals):
        idx = [i for i in range(len(lu)) if len({repr(v[i]) for v in vals}) > 1]
        if idx:
            sous = [_ecart(lu[i], {m: v[i] for m, v in atts.items()}) for i in idx]
            if len(sous) == 1:
                return sous[0]
            return tuple(x for x, _ in sous), {m: tuple(d[m] for _, d in sous) for m in atts}
    return lu, atts


def scanner_document(pdf, base, J=None):
    """base = (But_D1.xlsx, PasseD.xlsx, Feuilles.xlsx, Fiches.xlsx).
    S'il y a une pénalité dans la base, le document est relu deux fois : officiel (match perdu et point retiré) et terrain.
    Un chiffre qui suit l'une des deux est annoté avec les deux valeurs (Victor règle au cas par cas) ;
    un chiffre entre les deux (ex. match perdu sans retirer le point) est une erreur."""
    pages = lire_pdf(pdf)
    copie = lambda: [Page(p.k, p.l) for p in pages]
    S0 = ScanDocument(copie(), base, J)
    res0 = S0.lancer()
    pens = sorted({(d["j"], d["club"] if d["i"] == 0 else d["adv"], d["adv"] if d["i"] == 0 else d["club"], d["pen"][0], d["pen"][1])
                   for d in S0.S.vu if d["pen"] and d["j"] <= S0.J})
    if not pens:
        return res0
    autres = {}
    for mode in ("terrain",):
        S = ScanDocument(copie(), base, S0.J, mode)
        S.lancer()
        autres[mode] = {k: (lu, att) for k, lu, att, _ in S.releves}
    txt_pen = " ; ".join(f"{a} - {b} J{j}, perdu par {c} (à partir de la J{e})" for j, a, b, c, e in pens)
    retire, ajout = set(), []
    for k, lu, att, msg in S0.releves:
        if "pénalité" in k[0][1]:          # note qui parle de la pénalité elle-même : lecture officielle seulement
            continue
        att_m = {"officiel": att, **{m: autres[m].get(k, (None, att))[1] for m in autres}}
        if len({repr(v) for v in att_m.values()}) == 1:
            continue
        suit = [MODES[m] for m, v in att_m.items() if v == lu]
        lu_c, att_c = _ecart(lu, att_m)
        vals = ", ".join(f"{MODES[m]} {v}" for m, v in att_c.items())
        page, quoi = k[0]
        if msg:
            retire.add(msg)
        if suit:
            ajout.append(f"{VER}page {page:02d}, {quoi} (pénalité) : le document dit {lu_c}, soit la lecture « {suit[0]} ». {vals}")
        else:
            ajout.append(f"{COR}page {page:02d}, {quoi} (pénalité) : le document dit {lu_c}, aucune lecture ne donne ça. {vals}")
    corps = [m for m in res0[:-1] if m not in retire] + ajout
    if ajout:
        corps.insert(0, f"{VER}pénalité dans la base : {txt_pen}. {len(ajout)} chiffre(s) changent selon la lecture : "
                        "chacun est annoté avec la valeur officielle et celle du terrain, à régler au cas par cas")
    cor = [m for m in corps if m.startswith(COR)]
    return corps + [f"{OK if not cor else COR}{S0.verifies} contrôles contre la base (J1 à J{S0.J}), {len(cor)} erreur(s)"]
