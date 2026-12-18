"""
Données de la saison D1 pour les dossiers adversaire et les états des lieux : lit la base des buts,
celle des passes décisives et les fiches clubs, contrôle tout, et calcule classement et déroulé des matchs.

Mêmes règles que le site D1 (data.py, contexte.py) :
- la liste des buts vient de l'onglet global, l'origine et le passeur viennent des onglets clubs ;
- classement : points, confrontations directes entre clubs à égalité, différence de buts, buts marqués ;
- match perdu par pénalité (onglet PENALITES du fichier buts) : classement et résultats officiels (0-3, -1 point),
  mais tous les buts et le déroulé du match restent ceux du terrain ;
- un but dans la minute m change le score à m - 0,5 (temps passé devant / derrière).
Une incohérence dans les bases arrête tout (SaisonError) : on ne sort pas un rapport avec un chiffre faux.
"""
import io
import re
import unicodedata
from collections import defaultdict

import openpyxl

PTS = {"V": 3, "N": 1, "D": 0}
MALUS_PENALITE = -1             # point retiré au club sanctionné, au classement seulement
DUREE = 40
FIN = 36                       # fins de match : 36e à 40e
NB_CLUBS = 12
CPA = ["corner", "touche off", "touche def", "coup franc", "jet franc"]
TYPES = {"transition off": "Transition", "attaque placée": "Attaque placée", "attaque rapide": "Attaque rapide",
         "power play": "Power play", "penalty": "Penalty", **{c: "CPA" for c in CPA}}
ORDRE_TYPES = ["Transition", "CPA", "Attaque placée", "Attaque rapide", "Power play", "Penalty"]

# noms courts quand le nom de famille des fiches est trop long ou pas celui qu'on utilise : (club, numéro) jamais, id_joueur oui
NOMS_COURTS = {
    "wilmar-hernan-ramirez-leon": "RAMIREZ", "pablo-maria-del-moral-jimenez": "DEL MORAL", "david-mesquita-rodrigues": "MESQUITA",
    "johnatan-pereira-de-oliveira": "RUAS", "cristiano-alexandre-barbosa-marques": "MARQUES", "fineo-de-araujo": "FINEO",
    "francisco-valdelvira-jimenez": "VALDELVIRA", "leonardo-almeida-rosa": "LEOZINHO", "david-velasco-gonzalez": "VELASCO",
    "lucas-nahuel-paroldo-ferreri": "PAROLDO", "gabriel-pereira-da-silva": "DA SILVA", "franco-duque-cancela": "DUQUE",
    "gustavo-henrique-de-oliveira-barbosa": "GUSTAVO", "ruben-ordonez-martin": "ORDONEZ", "hugo-martinez-villalba": "MARTINEZ",
    "hugo-javier-martinez-villalba": "MARTINEZ",
    "mosaab-sarghini-klalouzi": "SARGHINI", "kaique-ivo": "IVO", "kaique-dener-ivo-de-souza": "IVO", "ricardo-antonio-bento-goncalves": "BENTO",
    "bruno-felipe-monteiro-da-silva": "DA SILVA", "babe-demba-sow": "SOW", "sergio-alves": "ALVES", "japhet-mutombo": "MUTOMBO",
    "japhet-mutombo-ngandy-kalal": "MUTOMBO", "caio-dos-santos": "CAIO", "yanis-puch-herrantz": "PUCH", "mamadou-sako": "SAKO", "raul-villaverde-cabrera": "VILLAVERDE",
}
# même joueur, orthographe différente dans la base (confirmé par Victor sur le site) : (nom, club) -> id des fiches
ALIAS = {("JHONATAN PEREIRA DE OLIVEIRA", "MTP"): "johnatan-pereira-de-oliveira",
         ("RENATO PAES LEME BAPTISTA J", "NANTES"): "renatinho"}


class SaisonError(Exception):
    pass


def slug(t):
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def _net(v):
    return re.sub(r"\s+", " ", str(v)).strip() if v not in (None, "") else None


def _ouvrir(src):
    if isinstance(src, (bytes, bytearray, memoryview)):
        src = io.BytesIO(bytes(src))
    return openpyxl.load_workbook(src, read_only=True, data_only=True)


def _lignes(ws, n=14):
    if hasattr(ws, "reset_dimensions"):
        ws.reset_dimensions()
    return [tuple(r[:n]) + (None,) * (n - len(r[:n])) for r in ws.iter_rows(values_only=True)]


def _table(ws, n):
    """Lignes d'un onglet sous l'en-tête « journee », en dictionnaires (avec le n° de ligne Excel)."""
    L = _lignes(ws, n)
    h = next((i for i, r in enumerate(L) if r[0] == "journee"), None)
    if h is None:
        return None
    cols = [_net(c) for c in L[h]]
    out = []
    for i, r in enumerate(L[h + 1:], h + 2):
        if r[0] in (None, ""):
            continue
        d = {c: v for c, v in zip(cols, r) if c}
        d["ou"] = f"{ws.title.strip()} ligne {i}"
        for c in ("journee", "periode", "minute", "score_dom_avant", "score_ext_avant", "score_dom_apres", "score_ext_apres"):
            try:
                d[c] = int(float(d[c]))
            except (TypeError, ValueError, KeyError):
                raise SaisonError(f"{d['ou']} : « {c} » vide ou non numérique")
        for c in ("equipe_domicile", "equipe_exterieure", "equipe_marque", "equipe_encaisse", "joueur"):
            d[c] = _net(d.get(c))
        out.append(d)
    return out


def _cle(d):
    return (d["journee"], d["equipe_domicile"], d["equipe_exterieure"], d["score_dom_apres"], d["score_ext_apres"])


def lire_fiches(src):
    """clubs {court: infos}, joueurs {court: [dict]}, compos {court: {poste: id}}"""
    wb = _ouvrir(src)
    clubs, joueurs, compos = {}, {}, {}
    for s in wb.sheetnames:
        if s.lower().startswith("mode"):
            continue
        L = _lignes(wb[s], 30)
        col0 = [_net(r[0]) or "" for r in L]
        if "id_joueur" not in col0:
            continue
        court, h = s.strip().upper(), col0.index("id_joueur")
        clubs[court] = {col0[i].split(" (")[0]: _net(L[i][1]) for i in range(h) if col0[i]}
        cols = [_net(c) for c in L[h]]
        js = []
        for i in range(h + 1, len(L)):
            if col0[i] == "COMPO TYPE" or not any(v not in (None, "") for v in L[i]):
                break
            d = {c: (_net(v) if c != "numero" else v) for c, v in zip(cols, L[i]) if c}
            if d.get("nom_base"):
                d["nom_base"] = d["nom_base"].upper()
                d["id"] = slug(d.get("id_joueur") or d["nom_base"])
                try:
                    d["numero"] = int(float(d["numero"]))
                except (TypeError, ValueError, KeyError):
                    d["numero"] = None
                js.append(d)
        joueurs[court] = js
        compos[court] = {}
        if "COMPO TYPE" in col0:
            k = col0.index("COMPO TYPE")
            for r in L[k + 2:k + 7]:
                if r[0] and r[1]:
                    p = _net(r[0])
                    compos[court]["Meneur" if p == "Fixo" else p] = slug(r[1])       # ancien nom du poste
    return clubs, joueurs, compos


class Saison:
    """Toute la saison jusqu'à la journée de coupure comprise."""

    def __init__(self, buts, passes, fiches, jusqua=None):
        self.alertes = []
        self.clubs, self.joueurs, self.compos = lire_fiches(fiches)
        if len(self.clubs) != NB_CLUBS:
            self.alertes.append(f"{len(self.clubs)} clubs dans les fiches au lieu de {NB_CLUBS}")
        self.court = {c["nom_officiel"]: k for k, c in self.clubs.items()}
        self._noms()
        self._buts(buts, passes, jusqua)
        self._matchs()
        self._deroules()

    # ---------------------------------------------------------------- joueurs
    def _noms(self):
        self.ids = {}
        for club, js in self.joueurs.items():
            postes = {i: p for p, i in self.compos[club].items()}
            for j in js:
                nb = j["nom_base"].split()
                prenom, nom = j.get("prenom"), j.get("nom")
                if not nom:
                    prenom, nom = (nb[0], " ".join(nb[1:])) if len(nb) > 1 else (prenom, nb[0])
                if prenom and nom and len(prenom.split()) > 1 and prenom.upper().endswith(nom.upper()):
                    prenom = prenom.split()[0]              # « AHMAD AIT AMY » saisi dans la colonne prénom
                if prenom and prenom.endswith("-"):
                    prenom = nb[0]                           # prénom coupé dans la fiche
                j["prenom"] = "-".join(x.capitalize() for x in (prenom or "").replace("-", " - ").split() if x != "-") \
                    if "-" in (prenom or "") else " ".join(x.capitalize() for x in (prenom or "").split())
                j["court"] = NOMS_COURTS.get(j["id"], nom.upper())
                j["club"] = club
                j["poste_compo"] = postes.get(j["id"])
                p = (j.get("poste") or "").lower()
                if not p and (j.get("gardien") or "").lower() == "oui":
                    p = "gardien"
                if not p and j["poste_compo"]:               # poste vide : celui de la compo type
                    p = {"GB": "gardien", "Meneur": "meneur", "Pivot": "pivot"}.get(j["poste_compo"], "ailier")
                j["role"] = {"gardien": "Gardien", "meneur": "Meneur", "fixo": "Meneur", "pivot": "Pivot"}.get(p, "Ailier" if p.startswith("ailier") else None)
            for j in js:                                     # homonymes du club : initiale(s) du prénom
                memes = [k for k in js if k["court"] == j["court"]]
                j["unique"] = j["court"]
                if len(memes) > 1 and j["prenom"]:
                    n = next((n for n in range(1, 9) if sum(k["prenom"][:n] == j["prenom"][:n] for k in memes) == 1), 1)
                    j["unique"] = f"{j['prenom'][:n]}. {j['court']}"
                # « Caio CAIO », « Gustavo GUSTAVO » : une seule fois
                j["complet"] = j["court"] if j["prenom"].upper() == j["court"] or not j["prenom"] else f"{j['prenom']} {j['court']}"
            self.ids.update({(club, j["id"]): j for j in js})

    def _resoudre(self, nom, club):
        """Fiche du joueur de la base (mêmes règles que le site). Absent des fiches : fiche minimale + alerte."""
        n = nom.upper()
        if (n, club) in self._vus:
            return self._vus[(n, club)]
        js, s = self.joueurs[club], slug(n)
        mots = set(s.split("-"))
        ens = lambda t: set(slug(t).split("-"))
        j = next((x for x in js if (n, club) in ALIAS and x["id"] == ALIAS[(n, club)]), None) \
            or next((x for x in js if s in (slug(x["nom_base"]), x["id"], slug(x.get("surnom")))), None)
        if not j:
            c = [x for x in js if x.get("surnom") and ens(x["surnom"]) <= mots]
            j = c[0] if len(c) == 1 else None
        if not j:
            c = [x for x in js if len(mots & ens(x["nom_base"])) >= 2 and (ens(x["nom_base"]) <= mots or mots <= ens(x["nom_base"]))]
            j = c[0] if len(c) == 1 else None
        if not j:
            m = n.split()
            j = dict(id=s, nom_base=n, prenom=m[0].capitalize() if len(m) > 1 else "", court=" ".join(m[1:]) or n, club=club,
                     numero=None, role=None, poste_compo=None, absent=True)
            j["unique"] = j["court"]
            j["complet"] = f"{j['prenom']} {j['court']}".strip()
            js.append(j)
            self.ids[(club, s)] = j
            self.alertes.append(f"{n} ({club}) marque ou passe mais n'est pas dans les fiches : ni numéro, ni poste, ni photo")
        self._vus[(n, club)] = j
        return j

    # ---------------------------------------------------------------- buts
    def _buts(self, buts, passes, jusqua):
        wb = _ouvrir(buts)
        glob = _table(wb[wb.sheetnames[0]], 12)
        if not glob:
            raise SaisonError("base des buts : onglet global introuvable")
        orig = {}
        for s in wb.sheetnames[1:]:
            for d in _table(wb[s], 13) or []:
                if d.get("origine_but"):
                    orig.setdefault(_cle(d), (_net(d["origine_but"]).lower(), d))
        self.penalites = {}          # (journée, dom, ext) -> (club sanctionné, journée à partir de laquelle ça compte)
        if "PENALITES" in wb.sheetnames:
            L = _lignes(wb["PENALITES"], 6)
            for r in L[1:]:
                if r[0] in (None, ""):
                    continue
                d, e, p = (self.court.get(_net(x)) for x in r[1:4])
                if not d or not e or p not in (d, e):
                    raise SaisonError(f"onglet PENALITES, J{r[0]} : nom d'équipe inconnu")
                self.penalites[(int(float(r[0])), d, e)] = (p, int(float(r[4] if r[4] not in (None, "") else r[0])))
        wp = _ouvrir(passes)
        pas = {}
        for s in wp.sheetnames[1:]:
            for d in _table(wp[s], 12) or []:
                pas.setdefault(_cle(d), d["joueur"])
        self.derniere = max(d["journee"] for d in glob)
        self.jusqua = min(jusqua or self.derniere, self.derniere)
        self._vus, self.buts, vus, err = {}, [], set(), []
        for d in glob:
            if d["journee"] > self.jusqua:
                continue
            k = _cle(d)
            lieu = f"J{d['journee']} {d['equipe_domicile']} - {d['equipe_exterieure']} {d['minute']}e ({d['ou']})"
            if k in vus:
                err.append(f"{lieu} : but en double")
            vus.add(k)
            if any(x not in self.court for x in k[1:3]) or {d["equipe_marque"], d["equipe_encaisse"]} != set(k[1:3]):
                err.append(f"{lieu} : nom d'équipe inconnu ou incohérent")
                continue
            dom = d["equipe_marque"] == d["equipe_domicile"]
            if (d["score_dom_avant"] + dom, d["score_ext_avant"] + (not dom)) != k[3:]:
                err.append(f"{lieu} : le score après le but ne suit pas le score avant")
            if not 1 <= d["minute"] <= DUREE or (d["minute"] <= 20) != (d["periode"] == 1):
                err.append(f"{lieu} : minute et mi-temps incohérentes")
            o = orig.get(k, (None,))[0]
            if o not in TYPES:
                err.append(f"{lieu} : origine du but {'manquante' if not o else '« ' + o + ' » inconnue'} dans l'onglet du club")
            if k not in pas:
                err.append(f"{lieu} : but absent de la base des passes décisives")
            if not d["joueur"]:
                err.append(f"{lieu} : buteur vide")
                continue
            club = self.court[d["equipe_marque"]]
            csc = d["joueur"].upper() == "CSC"
            p = pas.get(k)
            self.buts.append(dict(
                j=d["journee"], dom=self.court[d["equipe_domicile"]], ext=self.court[d["equipe_exterieure"]], club=club,
                contre=self.court[d["equipe_encaisse"]], min=d["minute"], mt=d["periode"], avant=(d["score_dom_avant"], d["score_ext_avant"]),
                apres=k[3:], origine=o, type=TYPES.get(o), csc=csc, buteur=None if csc else self._resoudre(d["joueur"], club),
                passeur=self._resoudre(p, club) if p and p.lower() != "x" and p.upper() != "CSC" else None))
        if err:
            raise SaisonError("\n".join(err))
        self.buts.sort(key=lambda b: (b["j"], b["dom"], sum(b["apres"])))

    def _matchs(self):
        g = defaultdict(list)
        for b in self.buts:
            g[(b["j"], b["dom"], b["ext"])].append(b)
        self.matchs, err = [], []
        for (j, d, e), L in sorted(g.items()):
            prec, pm = (0, 0), 0
            for b in L:
                if b["avant"] != prec or b["min"] < pm:
                    err.append(f"J{j} {d} - {e} {b['min']}e : les scores ou les minutes ne s'enchaînent pas")
                prec, pm = b["apres"], b["min"]
            self.matchs.append(dict(j=j, dom=d, ext=e, score=prec, buts=L))
        if err:
            raise SaisonError("\n".join(err))
        for j in range(1, self.jusqua + 1):
            eq = [c for m in self.matchs if m["j"] == j for c in (m["dom"], m["ext"])]
            if len(eq) != NB_CLUBS or len(set(eq)) != NB_CLUBS:
                abs_ = sorted(set(self.clubs) - set(eq))
                self.alertes.append(f"J{j} : {len(eq) // 2} matchs dans la base au lieu de {NB_CLUBS // 2}"
                                    + (f" (manque {', '.join(abs_)} : match reporté ou 0-0 ?)" if abs_ else ""))

    # ---------------------------------------------------------------- vu par chaque club
    def _deroules(self):
        self.der = []
        for m in self.matchs:
            for club, adv, i in ((m["dom"], m["ext"], 0), (m["ext"], m["dom"], 1)):
                bp, bc = m["score"][i], m["score"][1 - i]
                temps, t0, e = {"devant": 0.0, "egal": 0.0, "derriere": 0.0}, 0.0, 0
                etat = lambda x: "devant" if x > 0 else ("derriere" if x < 0 else "egal")
                ecarts, mt = [], 0
                for b in m["buts"]:
                    t = b["min"] - 0.5
                    temps[etat(e)] += t - t0
                    t0, e = t, b["apres"][i] - b["apres"][1 - i]
                    ecarts.append(e)
                    if b["mt"] == 1:
                        mt = e
                temps[etat(e)] += DUREE - t0
                res = "V" if bp > bc else ("N" if bp == bc else "D")
                # officiel : identique au terrain, sauf match perdu par pénalité
                p, effet = self.penalites.get((m["j"], m["dom"], m["ext"]), (None, None))
                o = (bp, bc) if not p else ((0, max(3, bc)) if p == club else (max(3, bp), 0))
                ro = "V" if o[0] > o[1] else ("N" if o[0] == o[1] else "D")
                off = dict(bp=o[0], bc=o[1], res=ro, pts=PTS[ro], malus=MALUS_PENALITE if p == club else 0, effet=effet) if p else None
                self.der.append(dict(off=off, **dict(j=m["j"], club=club, adv=adv, lieu="DOM" if i == 0 else "EXT", i=i, bp=bp, bc=bc, res=res, pts=PTS[res],
                                     buts=m["buts"], temps=temps, mt=etat(mt), a_mene=any(x > 0 for x in ecarts),
                                     a_ete_mene=any(x < 0 for x in ecarts),
                                     premier=(m["buts"][0]["club"] == club) if m["buts"] else None)))

    def de(self, club):
        return [d for d in self.der if d["club"] == club]

    def officiel(self, d, jusqua=None):
        """Le match tel qu'il compte au classement après la journée « jusqua » (sinon le match du terrain, inchangé)."""
        o = d["off"]
        if not o or o["effet"] > (jusqua or self.jusqua):
            return dict(d, malus=0, penalite=False)
        return dict(d, res=o["res"], pts=o["pts"], bp=o["bp"], bc=o["bc"], malus=o["malus"], penalite=True)

    def classement(self, jusqua=None, lieu=None):
        """[(club, pts, bp, bc)] dans l'ordre du classement officiel."""
        L = [self.officiel(d, jusqua) for d in self.der if d["j"] <= (jusqua or self.jusqua) and (lieu is None or d["lieu"] == lieu)]
        S = {c: [sum(d["pts"] + d["malus"] for d in L if d["club"] == c), sum(d["bp"] for d in L if d["club"] == c),
                 sum(d["bc"] for d in L if d["club"] == c)] for c in self.clubs}
        part = {}
        for c in S:
            ex = {x for x in S if S[x][0] == S[c][0]}
            dd = [d for d in L if d["club"] == c and d["adv"] in ex] if lieu is None and len(ex) > 1 else []
            part[c] = (sum(d["pts"] + d["malus"] for d in dd), sum(d["bp"] - d["bc"] for d in dd))
        ordre = sorted(S, key=lambda c: (-S[c][0], -part[c][0], -part[c][1], -(S[c][1] - S[c][2]), -S[c][1], c))
        return [(c, *S[c]) for c in ordre]

    def rangs(self, jusqua=None, lieu=None):
        return {r[0]: i for i, r in enumerate(self.classement(jusqua, lieu), 1)}
