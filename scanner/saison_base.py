"""Saison D1 recalculée à part, pour relire les documents faits depuis la base (dossier adversaire, état des lieux,
bilan de mi-saison, posts). N'importe rien du générateur : seulement openpyxl et les fichiers de la base.

Règles du projet (01_REFERENTIEL, décisions de Victor) :
- buts : onglet global de But_D1 ; origine dans l'onglet du club qui marque ; passeur dans PasseD (« x » = sans passe) ;
- matchs joués : feuilles de match (un 0-0 n'a pas de but) ;
- résultats, buts et déroulé : ceux du terrain ; classement : officiel (onglet PENALITES : 0-3 et -1 point à partir de la
  journée indiquée), départage points puis différence entre clubs à égalité, différence générale, buts marqués ;
- un but de la minute m change le score à m - 0,5 (temps devant / derrière) ; fins de match : 36e à 40e.
"""
import re
import unicodedata
from collections import Counter, defaultdict

import openpyxl

CPA = ("corner", "touche off", "touche def", "coup franc", "jet franc")
TYPE = {"transition off": "Transition", "attaque placée": "Attaque placée", "attaque rapide": "Attaque rapide",
        "power play": "Power play", "penalty": "Penalty", **{c: "CPA" for c in CPA}}
TYPES = ("Transition", "CPA", "Attaque placée", "Attaque rapide", "Power play", "Penalty")
AFFICHE = {"ACASA": "Paris Acasa", "ARTISTES": "Artistes", "AVION": "Avion", "GARGES": "Garges", "GOAL": "Goal FC",
           "LAVAL": "Laval", "MTP": "Montpellier", "NANTES": "Nantes", "NICE": "Nice", "SPORTING": "Sporting",
           "TOULON": "Toulon", "TOULOUSE": "Toulouse"}


def net(t):
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).strip().upper()


def arr(x):
    return int(x + 0.5 + 1e-9) if x >= 0 else -int(-x + 0.5 + 1e-9)


def pct(a, b):
    return arr(100 * a / b) if b else 0


def _table(ws):
    L = list(ws.iter_rows(values_only=True))
    if not L:
        return []
    h = [str(c).strip() if c is not None else None for c in L[0]]
    return [{k: v for k, v in zip(h, r) if k} for r in L[1:] if r and r[0] not in (None, "")]


class Saison:
    def __init__(self, buts, passes, feuilles, fiches, jusqua=None, mode="officiel"):
        # mode de lecture des pénalités : « officiel » (0-3 et point retiré), « sans_point » (0-3, point non retiré),
        # « terrain » (pénalité ignorée, résultat du terrain)
        self.mode = mode
        self.alertes = []
        self._fiches(fiches)
        wb = openpyxl.load_workbook(buts, read_only=True, data_only=True)
        glob = _table(wb[wb.sheetnames[0]])
        orig = {}
        for s in wb.sheetnames[1:]:
            if s == "PENALITES":
                continue
            for d in _table(wb[s]):
                if d.get("origine_but"):
                    orig.setdefault(self._cle(d), str(d["origine_but"]).strip().lower())
        self.penalites = {}
        if "PENALITES" in wb.sheetnames:
            for d in _table(wb["PENALITES"]):
                k = (int(d["journee_match"]), self.court[net(d["equipe_domicile"])], self.court[net(d["equipe_exterieure"])])
                self.penalites[k] = (self.court[net(d["equipe_sanctionnee"])], int(d.get("compte_a_partir_de_J") or d["journee_match"]))
        wp = openpyxl.load_workbook(passes, read_only=True, data_only=True)
        pas = {}
        for s in wp.sheetnames[1:]:
            for d in _table(wp[s]):
                pas.setdefault(self._cle(d), d.get("joueur"))
        self.derniere = max(int(d["journee"]) for d in glob)
        self.J = min(jusqua or self.derniere, self.derniere)
        self.buts = []
        for d in glob:
            if int(d["journee"]) > self.J:
                continue
            k = self._cle(d)
            o = orig.get(k)
            p = pas.get(k)
            club = self.court[net(d["equipe_marque"])]
            csc = net(d["joueur"]) == "CSC"
            self.buts.append(dict(j=k[0], dom=k[1], ext=k[2], club=club, contre=self.court[net(d["equipe_encaisse"])],
                                  min=int(d["minute"]), mt=int(d["periode"]), apres=(k[3], k[4]), origine=o, type=TYPE.get(o),
                                  csc=csc, buteur=None if csc else self.joueur(d["joueur"], club),
                                  passeur=self.joueur(p, club) if p and net(p) not in ("X", "CSC") else None))
            if o not in TYPE:
                self.alertes.append(f"J{k[0]} {k[1]}-{k[2]} {d['minute']}e : origine du but « {o} » inconnue")
        self.buts.sort(key=lambda b: (b["j"], b["dom"], sum(b["apres"])))
        self._matchs(feuilles)

    # -- noms
    def _cle(self, d):
        return (int(d["journee"]), self.court[net(d["equipe_domicile"])], self.court[net(d["equipe_exterieure"])],
                int(d["score_dom_apres"]), int(d["score_ext_apres"]))

    def _fiches(self, fiches):
        wb = openpyxl.load_workbook(fiches, read_only=True, data_only=True)
        self.court, self.info, self.fiche, self.compo = {}, {}, {}, {}
        for s in wb.sheetnames:
            L = [tuple(c for c in r) for r in wb[s].iter_rows(values_only=True)]
            kv = {str(r[0]).strip(): r[1] for r in L if r and r[0] and len(r) > 1}
            if "nom_officiel" not in kv:
                continue
            self.court[net(kv["nom_officiel"])] = s
            self.court[net(s)] = s
            self.info[s] = kv
            h = next((i for i, r in enumerate(L) if r and r[0] == "id_joueur"), None)
            js = []
            if h is not None:
                hd = [str(c).strip() if c else None for c in L[h]]
                for r in L[h + 1:]:
                    if not r or r[0] in (None, "") or r[0] in ("COMPO TYPE", "poste_terrain"):
                        break
                    js.append({k: v for k, v in zip(hd, r) if k})
            self.fiche[s] = js
            c = next((i for i, r in enumerate(L) if r and r[0] == "poste_terrain"), None)
            self.compo[s] = {str(r[0]).strip(): str(r[1]).strip() for r in L[c + 1:] if r and r[0] and r[1]} if c is not None else {}
        self.clubs = sorted(self.fiche)

    # noms courts et alias : données du projet (orthographes validées par Victor), pas du code du générateur
    COURTS = {
        "wilmar-hernan-ramirez-leon": "RAMIREZ", "pablo-maria-del-moral-jimenez": "DEL MORAL", "david-mesquita-rodrigues": "MESQUITA",
        "johnatan-pereira-de-oliveira": "RUAS", "cristiano-alexandre-barbosa-marques": "MARQUES", "fineo-de-araujo": "FINEO",
        "francisco-valdelvira-jimenez": "VALDELVIRA", "leonardo-almeida-rosa": "LEOZINHO", "david-velasco-gonzalez": "VELASCO",
        "lucas-nahuel-paroldo-ferreri": "PAROLDO", "gabriel-pereira-da-silva": "DA SILVA", "franco-duque-cancela": "DUQUE",
        "gustavo-henrique-de-oliveira-barbosa": "GUSTAVO", "ruben-ordonez-martin": "ORDONEZ", "hugo-martinez-villalba": "MARTINEZ",
        "hugo-javier-martinez-villalba": "MARTINEZ", "mosaab-sarghini-klalouzi": "SARGHINI", "kaique-ivo": "IVO",
        "kaique-dener-ivo-de-souza": "IVO", "ricardo-antonio-bento-goncalves": "BENTO", "bruno-felipe-monteiro-da-silva": "DA SILVA",
        "babe-demba-sow": "SOW", "sergio-alves": "ALVES", "japhet-mutombo": "MUTOMBO", "japhet-mutombo-ngandy-kalal": "MUTOMBO",
        "caio-dos-santos": "CAIO", "yanis-puch-herrantz": "PUCH", "mamadou-sako": "SAKO", "raul-villaverde-cabrera": "VILLAVERDE"}
    ALIAS = {("JHONATAN PEREIRA DE OLIVEIRA", "MTP"): "johnatan-pereira-de-oliveira",
             ("RENATO PAES LEME BAPTISTA J", "NANTES"): "renatinho"}

    @staticmethod
    def _slug(t):
        return re.sub(r"[^a-z0-9]+", "-", net(t).lower()).strip("-")

    def _joueurs_club(self, club):
        if not hasattr(self, "_jc"):
            self._jc = {}
        if club not in self._jc:
            L = []
            for j in self.fiche.get(club, []):
                if not j.get("nom_base"):
                    continue
                i = self._slug(j.get("id_joueur") or j["nom_base"])
                nb = net(j["nom_base"]).split()
                nom = net(j.get("nom")) or (" ".join(nb[1:]) if len(nb) > 1 else nb[0])
                pre = net(j.get("prenom")) or (nb[0] if len(nb) > 1 else "")
                if pre and len(pre.split()) > 1 and pre.endswith(nom):
                    pre = pre.split()[0]
                L.append(dict(id=i, nom_base=net(j["nom_base"]), surnom=net(j.get("surnom")), prenom=pre.rstrip("-") or (nb[0] if nb else ""),
                              court=self.COURTS.get(i, nom), num=j.get("numero"), poste=j.get("poste"),
                              gardien=str(j.get("gardien") or "").strip().lower() == "oui", fiche=True))
            self._jc[club] = L
        return self._jc[club]

    def joueur(self, nom, club):
        """Joueur de la base retrouvé dans les fiches (nom de base, id, surnom, au moins 2 mots communs)."""
        n = net(nom)
        js = self._joueurs_club(club)
        s = self._slug(n)
        mots = set(s.split("-"))
        ens = lambda t: set(self._slug(t).split("-")) if t else set()
        j = next((x for x in js if self.ALIAS.get((n, club)) == x["id"]), None) or \
            next((x for x in js if s in (self._slug(x["nom_base"]), x["id"], self._slug(x["surnom"]) if x["surnom"] else None)), None)
        if not j:
            c = [x for x in js if x["surnom"] and ens(x["surnom"]) <= mots]
            j = c[0] if len(c) == 1 else None
        if not j:
            c = [x for x in js if len(mots & ens(x["nom_base"])) >= 2 and (ens(x["nom_base"]) <= mots or mots <= ens(x["nom_base"]))]
            j = c[0] if len(c) == 1 else None
        if not j:
            m = n.split()
            j = dict(id=s, nom_base=n, surnom="", prenom=m[0] if len(m) > 1 else "", court=" ".join(m[1:]) or n, num=None, poste=None,
                     gardien=False, fiche=False)
            js.append(j)
        return dict(j, nom=j["id"])

    def du_document(self, texte, club):
        """Joueur d'après le nom écrit dans un document : « BENTOUT », « T. KOLSKI », « Billal BENTOUT », « 22. BENTOUT »."""
        t = re.sub(r"^\d+\.\s*", "", texte.strip())
        m = re.match(r"^([A-Za-zÀ-ÿ'-]+)\.\s+(.+)$", t)
        js = self._joueurs_club(club)
        if m:
            ini, nom = net(m.group(1)), net(m.group(2))
            c = [j for j in js if j["court"] == nom and j["prenom"].startswith(ini)]
        else:
            u = net(t)
            c = [j for j in js if j["court"] == u]
            if not c:
                c = [j for j in js if u.endswith(" " + j["court"]) and u[: -len(j["court"]) - 1].replace(" ", "") ==
                     j["prenom"].replace(" ", "")[: len(u) - len(j["court"]) - 1]]
            if not c:
                c = [j for j in js if net(j["nom_base"]) == u]
        return c[0]["id"] if len(c) == 1 else None

    # -- matchs (feuilles de match : 0-0 compris)
    def _matchs(self, feuilles):
        wb = openpyxl.load_workbook(feuilles, read_only=True, data_only=True)
        vus = set()
        for d in _table(wb["FEUILLES"]):
            j = int(d["journee"])
            if j <= self.J:
                vus.add((j, self.court[net(d["domicile"])], self.court[net(d["exterieur"])]))
        g = defaultdict(list)
        for b in self.buts:
            g[(b["j"], b["dom"], b["ext"])].append(b)
        for k in g:
            if k not in vus:
                vus.add(k)
                self.alertes.append(f"J{k[0]} {k[1]}-{k[2]} : buts dans la base sans feuille de match")
        # joueurs de chaque feuille : retrouvés par le numéro de la fiche, nom contrôlé
        self.feuilles = []
        for d in _table(wb["FEUILLES"]):
            j = int(d["journee"])
            if j > self.J or not d.get("joueur"):
                continue
            club = self.court[net(d["club"])]
            num = int(d["numero"]) if d.get("numero") not in (None, "") else None
            js = self._joueurs_club(club)
            x = next((x for x in js if x["num"] == num), None)
            mots = set(self._slug(net(d["joueur"])).split("-"))
            if not x or not (set(self._slug(x["nom_base"]).split("-")) & mots or (x["surnom"] and set(self._slug(x["surnom"]).split("-")) & mots)):
                y = self.joueur(d["joueur"], club)
                if x and y["id"] != x["id"]:
                    self.alertes.append(f"J{j} {club} : n°{num} {d['joueur']} sur la feuille, n°{num} = {x['nom_base']} dans la fiche")
                x = y
            jj = lambda v: 0 if v in (None, "") else int(v) if str(v).strip().isdigit() else 1      # « direct » : 1 rouge
            self.feuilles.append(dict(j=j, club=club, id=x["id"], num=num, joue=net(d.get("a_joue") or "") == "OUI",
                                      titu=net(d.get("statut") or "") == "TITULAIRE", jaunes=jj(d.get("jaunes")), rouge=jj(d.get("rouge"))))
        self.matchs = []
        for k in sorted(vus):
            L = g.get(k, [])
            self.matchs.append(dict(j=k[0], dom=k[1], ext=k[2], buts=L, score=L[-1]["apres"] if L else (0, 0)))
        self.vu = []
        for m in self.matchs:
            for i, (c, a) in enumerate(((m["dom"], m["ext"]), (m["ext"], m["dom"]))):
                bp, bc = m["score"][i], m["score"][1 - i]
                t, t0, e, mi, ec = {"devant": 0.0, "egal": 0.0, "derriere": 0.0}, 0.0, 0, 0, []
                et = lambda x: "devant" if x > 0 else ("derriere" if x < 0 else "egal")
                for b in m["buts"]:
                    t[et(e)] += b["min"] - 0.5 - t0
                    t0, e = b["min"] - 0.5, b["apres"][i] - b["apres"][1 - i]
                    ec.append(e)
                    if b["mt"] == 1:
                        mi = e
                t[et(e)] += 40 - t0
                res = "V" if bp > bc else "N" if bp == bc else "D"
                pen = self.penalites.get((m["j"], m["dom"], m["ext"]))
                self.vu.append(dict(j=m["j"], club=c, adv=a, lieu="DOM" if i == 0 else "EXT", i=i, bp=bp, bc=bc, res=res,
                                    pts=3 if res == "V" else 1 if res == "N" else 0, buts=m["buts"], temps=t, mt=et(mi),
                                    a_mene=any(x > 0 for x in ec), a_ete_mene=any(x < 0 for x in ec),
                                    premier=(m["buts"][0]["club"] == c) if m["buts"] else None, pen=pen))

    def officiel(self, d, jusqua=None):
        p = d["pen"]
        if not p or p[1] > (jusqua or self.J) or self.mode == "terrain":
            return dict(d, malus=0, penalite=False)
        s = p[0] == d["club"]
        bp, bc = (0, max(3, d["bc"])) if s else (max(3, d["bp"]), 0)
        r = "V" if bp > bc else "N" if bp == bc else "D"
        return dict(d, bp=bp, bc=bc, res=r, pts=3 if r == "V" else 1 if r == "N" else 0,
                    malus=-1 if s and self.mode == "officiel" else 0, penalite=True)

    def de(self, club, jusqua=None):
        return [d for d in self.vu if d["club"] == club and d["j"] <= (jusqua or self.J)]

    def classement(self, jusqua=None, lieu=None):
        J = jusqua or self.J
        L = [self.officiel(d, J) for d in self.vu if d["j"] <= J and (lieu is None or d["lieu"] == lieu)]
        S = {c: (sum(d["pts"] + d["malus"] for d in L if d["club"] == c), sum(d["bp"] for d in L if d["club"] == c),
                 sum(d["bc"] for d in L if d["club"] == c), sum(1 for d in L if d["club"] == c)) for c in self.clubs}

        def entre(c):
            ex = {x for x in S if S[x][0] == S[c][0]}
            if lieu is not None or len(ex) < 2:
                return (0, 0)
            dd = [d for d in L if d["club"] == c and d["adv"] in ex]
            return (sum(d["pts"] + d["malus"] for d in dd), sum(d["bp"] - d["bc"] for d in dd))
        ordre = sorted(S, key=lambda c: (-S[c][0], -entre(c)[0], -entre(c)[1], -(S[c][1] - S[c][2]), -S[c][1], c))
        return [dict(club=c, pts=S[c][0], bp=S[c][1], bc=S[c][2], n=S[c][3], rang=i) for i, c in enumerate(ordre, 1)]

    def rangs(self, jusqua=None, lieu=None):
        return {r["club"]: r["rang"] for r in self.classement(jusqua, lieu)}

    # -- faits d'un club (tout ce qu'un dossier, un état des lieux ou un bilan peut écrire)
    def faits(self, club, pour=None):
        J, R = self.J, self.rangs()
        M = sorted(self.de(club), key=lambda d: d["j"])
        MO = [dict(d, res=o["res"], pts=o["pts"], malus=o["malus"], penalite=o["penalite"]) for d in M for o in (self.officiel(d),)]
        BP = [b for b in self.buts if b["club"] == club]
        BC = [b for b in self.buts if b["contre"] == club]
        D1 = self.buts
        nd = len(self.vu)                                    # matchs vus par chaque club (2 par match)

        def bil(L):
            c = Counter(d["res"] for d in L)
            return dict(n=len(L), pts=sum(d["pts"] + d.get("malus", 0) for d in L), V=c["V"], N=c["N"], D=c["D"],
                        bp=sum(d["bp"] for d in L), bc=sum(d["bc"] for d in L), pv=pct(c["V"], len(L)))
        F = dict(club=club, J=J, nm=len(M), rang=R[club], tot=bil(MO))
        F["tot_terrain"] = dict(bp=sum(d["bp"] for d in M), bc=sum(d["bc"] for d in M))
        F["matchs"] = [dict(j=d["j"], lieu=d["lieu"], adv=d["adv"], rang_adv=R[d["adv"]], bp=d["bp"], bc=d["bc"],
                            res=o["res"], pen=o["penalite"]) for d, o in zip(M, MO)]
        F["forme"] = [o["res"] for o in MO[-5:]]
        F["top4"] = bil([o for o in MO if R[o["adv"]] <= 4])
        F["top6"] = bil([o for o in MO if R[o["adv"]] <= 6])
        F["liste_top4"] = [r["club"] for r in self.classement()[:4]]
        for k in ("DOM", "EXT"):
            F[k] = dict(bil([o for o in MO if o["lieu"] == k]), rang=self.rangs(lieu=k)[club],
                        res=[(o["j"], o["res"]) for o in MO if o["lieu"] == k],
                        bp_t=sum(d["bp"] for d in M if d["lieu"] == k), bc_t=sum(d["bc"] for d in M if d["lieu"] == k))
        F["evol"] = [(d["j"], self.rangs(jusqua=d["j"])[club]) for d in M]
        # buts
        F["bp"], F["bc"] = len(BP), len(BC)
        F["bpm"], F["bcm"] = len(BP) / len(M), len(BC) / len(M)
        F["moy_d1"] = len(D1) / nd
        F["p_pd"], F["p_pd_d1"] = pct(sum(1 for b in BP if b["passeur"]), len(BP)), pct(sum(1 for b in D1 if b["passeur"]), len(D1))
        cb = Counter(b["buteur"]["id"] for b in BP if b["buteur"])
        cp = Counter(b["passeur"]["id"] for b in BP if b["passeur"])
        F["buteurs_id"] = cb
        F["buteurs"], F["passeurs"], F["csc"] = cb, cp, sum(b["csc"] for b in BP)
        F["duos"] = Counter((b["passeur"]["id"], b["buteur"]["id"]) for b in BP if b["passeur"] and b["buteur"])
        par_club = []
        for c in self.clubs:
            k = Counter(b["buteur"]["id"] for b in D1 if b["club"] == c and b["buteur"])
            t = sum(b["club"] == c for b in D1)
            if k:
                par_club.append((len(k), 100 * max(k.values()) / t))
        F["nb_buteurs"], F["nb_buteurs_d1"] = len(F["buteurs_id"]), sum(n for n, _ in par_club) / len(par_club)
        F["part1"] = pct(max(cb.values()), len(BP)) if cb else 0
        F["part1_d1"] = arr(sum(p for _, p in par_club) / len(par_club))
        F["nb_part1"] = sum(1 for v in cb.values() if cb and v == max(cb.values()))
        for cle, L in (("p", BP), ("c", BC)):
            c = Counter(b["type"] for b in L)
            F["types_" + cle] = {t: (c[t], pct(c[t], len(L))) for t in TYPES}
            F["cpa_" + cle] = Counter(b["origine"] for b in L if b["type"] == "CPA")
            F["tr_" + cle] = [sum(a <= b["min"] <= a + 4 for b in L) for a in range(1, 41, 5)]
            F["mt_" + cle] = (sum(b["mt"] == 1 for b in L), sum(b["mt"] == 2 for b in L))
            F["fin_" + cle] = [b for b in L if b["min"] >= 36]
            F["pp_" + cle] = [b for b in L if b["origine"] == "power play"]
            F["orig_" + cle] = Counter(b["origine"] for b in L)
        cd = Counter(b["type"] for b in D1)
        F["types_d1"] = {t: pct(cd[t], len(D1)) for t in TYPES}
        F["orig_d1"] = Counter(b["origine"] for b in D1)
        F["fin_d1"] = pct(sum(b["min"] >= 36 for b in D1), len(D1))
        F["mt2_d1"] = pct(sum(b["mt"] == 2 for b in D1), len(D1))
        F["cs"], F["cs_d1"], F["nd"] = sum(d["bc"] == 0 for d in M), sum(d["bc"] == 0 for d in self.vu), nd
        F["pp_d1"] = sum(b["origine"] == "power play" for b in D1) / len(self.clubs)
        # gestion du score (terrain)
        F["ouvre"] = bil([d for d in M if d["premier"]])
        F["encaisse1"] = bil([d for d in M if d["premier"] is False])
        F["mene_mt"] = bil([d for d in M if d["mt"] == "derriere"])
        F["derriere"] = arr(100 * sum(d["temps"]["derriere"] for d in M) / (40 * len(M)))
        F["derriere_d1"] = arr(100 * sum(d["temps"]["derriere"] for d in self.vu) / (40 * nd))
        pr = [d for d in M if d["a_mene"] and d["res"] != "V"]
        F["perdus"], F["perdus_n"] = sum(3 - d["pts"] for d in pr), len(pr)
        F["remontees"] = sum(d["a_ete_mene"] and d["res"] == "V" for d in M)
        F["remontees_d1"] = sum(d["a_ete_mene"] and d["res"] == "V" for d in self.vu) / len(self.clubs)
        # niveau (rang de l'adversaire aujourd'hui)
        F["niveaux"] = {lib: bil([o for o in MO if a <= R[o["adv"]] <= z]) for lib, a, z in
                        (("Top 4", 1, 4), ("5e et 6e", 5, 6), ("7e au 12e", 7, 12))}
        # score à la 35e (fin de la 35e minute)
        F["a35"] = {}
        for d in M:
            s = (0, 0)
            for b in d["buts"]:
                if b["min"] <= 35:
                    s = b["apres"]
            F["a35"][d["j"]] = (s[d["i"]], s[1 - d["i"]])
        return F
