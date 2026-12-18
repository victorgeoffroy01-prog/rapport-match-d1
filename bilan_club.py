"""
Bilan de saison d'un club suivi : complète l'état des lieux (adversaire.py) avec
- les matchs joués par joueur (feuilles de match, format de Feuilles_D1_26_27.xlsx, onglet FEUILLES),
- le cumul des rapports de match du club (PDF carrés relus par lecture_site),
- la page « objectif maintien » (tirée de la base des buts).
Les rapports du club sont privés : ils sont donnés en entrée, jamais rangés dans ce dépôt.
"""
from collections import Counter, defaultdict

import adversaire as A
import lecture_site
from saison import NB_CLUBS, SaisonError, _ouvrir, slug

NB_DESCENTE = 2
NB_JOURNEES = 2 * (NB_CLUBS - 1)


def presences(s, club, src):
    """{id: dict(j, matchs={journée: T/R/B}, jaunes, rouges)} contrôlé avec la base des buts."""
    ws = _ouvrir(src)["FEUILLES"]
    if hasattr(ws, "reset_dimensions"):
        ws.reset_dimensions()
    L = list(ws.iter_rows(values_only=True))
    cols = [str(c or "").strip() for c in L[0]]
    out, par_j = {}, defaultdict(set)
    for r in L[1:]:
        d = dict(zip(cols, r))
        if d.get("club") != club or int(d["journee"]) > s.jusqua:
            continue
        j = s._resoudre(d["joueur"], club)
        j["numero"] = j.get("numero") or d.get("numero")
        p = out.setdefault(j["id"], dict(j=j, matchs={}, jaunes=0, rouges=0))
        oui = str(d["a_joue"]).strip().lower() == "oui"
        p["matchs"][int(d["journee"])] = ("T" if d["statut"] == "Titulaire" else "R") if oui else "B"
        p["jaunes"] += int(d.get("jaunes") or 0)
        p["rouges"] += bool(d.get("rouge"))
        if oui:
            par_j[int(d["journee"])].add(j["id"])
    manque = [f"J{m['j']}" for m in s.de(club) if m["j"] not in par_j]
    if manque:
        raise SaisonError("feuilles de match absentes : " + ", ".join(manque))
    for b in s.buts:
        if b["club"] == club:
            for k in ("buteur", "passeur"):
                if b[k] and b[k]["id"] not in par_j[b["j"]]:
                    raise SaisonError(f"J{b['j']} : {b[k]['unique']} a un but ou une passe mais n'est pas noté comme ayant joué")
    return out


def effectif(s, club, P):
    J = [d["j"] for d in s.de(club)]
    B = [b for b in s.buts if b["club"] == club]
    L = []
    for i, p in P.items():
        m = p["matchs"]
        tit, ent = sum(v == "T" for v in m.values()), sum(v == "R" for v in m.values())
        nb, np_ = sum(bool(b["buteur"]) and b["buteur"]["id"] == i for b in B), sum(bool(b["passeur"]) and b["passeur"]["id"] == i for b in B)
        mj = tit + ent
        L.append(dict(j=p["j"], mj=mj, tit=tit, ent=ent, b=nb, p=np_, r=A.dec((nb + np_) / mj) if mj else "", ratio=(nb + np_) / mj if mj else 0,
                      br=nb / mj if mj else 0, jaunes=p["jaunes"], rouges=p["rouges"], frise=[(j, m.get(j, "")) for j in J]))
    L.sort(key=lambda x: (-x["mj"], -x["tit"], -x["b"], x["j"]["unique"]))
    banc = sum(bool(b["buteur"]) and P[b["buteur"]["id"]]["matchs"][b["j"]] == "R" for b in B)
    avec = sum(bool(b["buteur"]) for b in B)
    g = max((x for x in L if x["j"]["role"] == "Gardien"), key=lambda x: x["tit"])
    cinq = [g] + sorted([x for x in L if x["j"]["role"] != "Gardien"], key=lambda x: (-x["tit"], -x["mj"]))[:4]
    best = sorted([x for x in L if x["mj"] >= 4 and x["ratio"]], key=lambda x: -x["ratio"])[:3]
    return dict(L=L, J=J, utilises=sum(x["mj"] > 0 for x in L), tous=[x["j"]["unique"] for x in L if x["mj"] == len(J)], banc=banc, avec=avec, cinq=cinq,
                best=best, jaunes=sum(x["jaunes"] for x in L), rouges=sum(x["rouges"] for x in L))


STATS = [("tirs", "Tirs", 1), ("cadres", "Tirs cadrés", 1), ("contres", "Tirs contrés", 0), ("duels", "Duels gagnés", 1), ("pertes", "Pertes de balle", -1),
         ("passes_loupees", "Passes loupées", -1), ("recup", "Récupérations", 1), ("inter", "Interceptions", 1), ("attaques", "Possessions", 1),
         ("transitions", "Transitions offensives", 1), ("corners", "Corners", 1), ("fautes", "Fautes commises", -1)]


def _val(c, k, i):
    return c[k][i][0] if k == "duels" else (c[k][i][1] if k == "fautes" else c[k][i])


def rapports(s, club, releves, d1):
    """Cumul des rapports du club. releves : [(journée, lecture_site.lire(...))]. d1 : lectures des autres matchs de D1, pour la moyenne."""
    if not releves:
        return None
    M, joueurs, gard = [], {}, {}
    for jn, r in sorted(releves, key=lambda t: t[0]):
        m = next((x for x in s.de(club) if x["j"] == jn), None)
        noms = [A.slug(e) for e in r["equipes"]]
        i = noms.index(A.slug(club))
        if not m or (r["collectif"]["buts"][i], r["collectif"]["buts"][1 - i]) != (m["bp"], m["bc"]):
            raise SaisonError(f"rapport J{jn} : le score ne correspond pas à la base des buts")
        err, _ = lecture_site.controler(r, tuple(r["collectif"]["buts"]), r.get("csc"))
        if err:
            raise SaisonError(f"rapport J{jn} : " + " ; ".join(err))
        # buts par joueur du rapport = base des buts
        base = Counter(b["buteur"]["unique"] for b in s.buts if b["club"] == club and b["j"] == jn and b["buteur"] and b["buteur"]["role"] != "Gardien")
        lus = Counter({p["nom"]: p["buts"] for p in r["joueurs"][i] if p["buts"]})
        if base != lus:
            raise SaisonError(f"rapport J{jn} : buteurs du tableau des joueurs {dict(lus)}, base des buts {dict(base)}")
        M.append(dict(j=jn, adv=A.NOMS[m["adv"]], score=f"{m['bp']}-{m['bc']}", res=m["res"], lieu=m["lieu"], c=r["collectif"], i=i))
        for p in r["joueurs"][i]:
            q = joueurs.setdefault(p["nom"], defaultdict(int))
            q["m"] += 1
            for k, v in p.items():
                if k in ("duels_off", "duels_def"):
                    q["dg"] += v[0]
                    q["dj"] += v[1]
                elif k != "nom":
                    q[k] += v
        for g in r["gardiens"][i]:
            q = gard.setdefault(g["nom"], defaultdict(int))
            q["m"] += 1
            for k in ("arrets", "tirs_subis", "buts_subis", "rel_faciles", "rel_diff_ok", "rel_diff_ko", "hc_inter", "hc_recup", "hc_pertes", "hc_passes_loupees"):
                q[k] += g.get(k) or 0
    n = len(M)
    num = [str(m["j"]) for m in M]
    js = "J" + num[0] if n == 1 else (f"J{num[0]} à J{num[-1]}" if n > 2 and int(num[-1]) - int(num[0]) == n - 1
                                      else ", ".join("J" + x for x in num[:-1]) + " et J" + num[-1])
    L = []
    for k, lib, sens in STATS:
        a = [_val(m["c"], k, m["i"]) for m in M]
        b = [_val(m["c"], k, 1 - m["i"]) for m in M]
        ma, mb = sum(a) / n, sum(b) / n
        md = sum(_val(r["collectif"], k, i) for r in d1 for i in (0, 1)) / (2 * len(d1)) if d1 else None
        L.append(dict(lib=lib, vals=list(zip(a, b)), a=A.dec(ma), b=A.dec(mb), d=A.dec(md) if md else "", sens=sens,
                      mieux=sens and (ma - mb) * sens > 0.05 * max(ma, mb), moins=sens and (ma - mb) * sens < -0.05 * max(ma, mb)))
    som = lambda k, w: sum(_val(m["c"], k, m["i"] if w else 1 - m["i"]) for m in M)
    T = dict(tirs=som("tirs", 1), tirs_c=som("tirs", 0), cad=som("cadres", 1), cad_c=som("cadres", 0), buts=som("buts", 1), buts_c=som("buts", 0),
             contres=som("contres", 1), dg=som("duels", 1), dj=sum(m["c"]["duels"][m["i"]][1] for m in M),
             perdus=som("pertes", 1) + som("passes_loupees", 1), perdus_c=som("pertes", 0) + som("passes_loupees", 0))
    d1t, d1b = (sum(sum(r["collectif"][k]) for r in d1) for k in ("tirs", "buts")) if d1 else (0, 0)
    T["tpb"], T["tpb_c"] = A.dec(T["tirs"] / T["buts"]) if T["buts"] else "", A.dec(T["tirs_c"] / T["buts_c"]) if T["buts_c"] else ""
    T["tpb_d1"] = A.dec(d1t / d1b) if d1b else ""
    T["pcad"], T["pduel"], T["pcon"] = A.pct(T["cad"], T["tirs"]), A.pct(T["dg"], T["dj"]), A.pct(T["contres"], T["tirs"])
    JL = [dict(q, nom=nom, ball=q["pertes"] + q["passes_loupees"], gagne=q["recup"] + q["inter"], pd=A.pct(q["dg"], q["dj"])) for nom, q in joueurs.items()]
    JL.sort(key=lambda q: (-q["tirs"], -q["cadres"], q["nom"]))
    maxi = {k: max(q[k] for q in JL) for k in ("tirs", "cadres", "buts", "gagne", "dg")}
    return dict(M=M, n=n, L=L, T=T, joueurs=JL, maxi=maxi, nd1=len(d1),
                gardiens=[dict(g, nom=k, pa=A.pct(g["arrets"], g["tirs_subis"])) for k, g in gard.items()], js=js)


def temps_cumule(releves):
    """Temps de jeu effectif additionné sur les rapports qui le donnent (lecture_club) : dict pour completer(tdj=...)."""
    R_ = sorted(((j, r["tdj"]) for j, r in releves if r.get("tdj")), key=lambda t: t[0])
    if not R_:
        return None
    tot = Counter()
    for _, t in R_:
        tot.update(t)
    titre = f"J{R_[0][0]}" if len(R_) == 1 else f"cumul J{R_[0][0]} à J{R_[-1][0]}"
    return dict(match=titre, L=[(n, f"{t // 60}:{t % 60:02d}", round(t / (24 * len(R_)), 1)) for n, t in tot.most_common()])


def maintien(s, club):
    C, rang = s.classement(), s.rangs()
    joues = {c: len(s.de(c)) for c in s.clubs}
    lim = NB_CLUBS - NB_DESCENTE                       # dernier rang qui se maintient
    moi = next(r for r in C if r[0] == club)
    dern = C[lim - 1]
    bas = [r for r in C if rang[r[0]] >= min(lim - 2, rang[club] - 1)]
    rythme = lambda r: A.arr(r[1] / joues[r[0]] * NB_JOURNEES)
    table = [dict(rg=A.rg(rang[r[0]]), nom=A.NOMS[r[0]], pts=r[1], bp=r[2], bc=r[3], diff=r[2] - r[3], proj=rythme(r), moi=r[0] == club,
                  rel=rang[r[0]] > lim, seuil=rang[r[0]] == lim + 1) for r in bas]
    noms = [r[0] for r in bas]
    mini = []
    for c in noms:
        b = A._bilan([s.officiel(d) for d in s.de(c) if d["adv"] in noms])
        b["pts"] += sum(s.officiel(d)["malus"] for d in s.de(c) if d["adv"] in noms)
        mini.append(dict(b, nom=A.NOMS[c], moi=c == club))
    mini.sort(key=lambda b: (-b["pts"], -(b["bp"] - b["bc"]), -b["bp"]))
    # ce que donnerait le classement si les matchs s'arrêtaient à la 35e
    val = {"V": 3, "N": 1, "D": 0}
    fin = []
    for d in s.de(club):
        p, c = A._score(d, 35)
        av = val[A._etat(p, c)]
        if av != d["pts"] and not s.officiel(d)["penalite"]:
            fin.append(dict(j=d["j"], nom=A.Nom(d["adv"]).s, s35=f"{p}-{c}", final=f"{d['bp']}-{d['bc']}", delta=d["pts"] - av))
    # un match perdu par pénalité garde ses points officiels, quel que soit le score à la 35e
    pts35 = {c: sum(o["pts"] + o["malus"] if o["penalite"] else val[A._etat(*A._score(d, 35))] for d in s.de(c) for o in (s.officiel(d),)) for c in s.clubs}
    # matchs retour : adversaires joués une seule fois, lieu inversé
    vus = Counter(d["adv"] for d in s.de(club))
    ret = [dict(nom=A.NOMS[d["adv"]], rg=rang[d["adv"]], rgt=A.rg(rang[d["adv"]]), lieu="DOM" if d["lieu"] == "EXT" else "EXT", aller=f"{d['bp']}-{d['bc']}",
                res=d["res"], coul=A.COUL[d["res"]], direct=d["adv"] in noms, adv=d["adv"], ec=d["bp"] - d["bc"])
           for d in map(s.officiel, s.de(club)) if vus[d["adv"]] == 1]
    ret.sort(key=lambda r: r["rg"])
    for r in ret:
        if r["direct"]:
            r["besoin"] = ("une victoire donne l'avantage" if r["ec"] == 0 else
                           (f"gagner de {1 - r['ec']} buts donne l'avantage" + (" ; de 1 but, la différence générale tranche" if r["ec"] == -1 else "") if r["ec"] < 0 else "un nul suffit pour garder l'avantage"))
    reste = NB_JOURNEES - joues[club]
    paliers = []
    for r in bas:
        if r[0] != club and rang[r[0]] < rang[club] or r[0] != club and rang[r[0]] == lim:
            paliers.append(dict(nom=A.Nom(r[0]).s, proj=rythme(r), besoin=max(rythme(r) + 1 - moi[1], 0)))
    paliers.sort(key=lambda p: p["proj"])
    return dict(rg=A.rg(rang[club]), pts=moi[1], ecart=dern[1] - moi[1], dern=A.Nom(dern[0]).s, lim=A.rg(lim), reste=reste, possible=3 * reste, table=table, mini=mini,
                fin=fin, net=sum(f["delta"] for f in fin), pts35=pts35[club], retour=ret, paliers=paliers, proj=rythme(moi), rel=rang[club] > lim,
                dom=sum(r["lieu"] == "DOM" for r in ret), ext=sum(r["lieu"] == "EXT" for r in ret), directs=[r for r in ret if r["direct"]])


def completer(ctx, s, feuilles=None, releves=(), d1=(), chantiers=None, tdj=None):
    """Ajoute les pages du bilan au contexte de adversaire.calculer(s, club)."""
    club = ctx["club"]
    bc = dict(eff=None, rap=None, mt=maintien(s, club), tdj=tdj)
    if feuilles:
        bc["eff"] = effectif(s, club, presences(s, club, feuilles))
    if releves:
        bc["rap"] = rapports(s, club, list(releves), list(d1))
    M = s.de(club)
    if releves:
        j0 = min(j for j, _ in releves)
        bc["avant"], bc["depuis"], bc["j0"] = A._bilan([d for d in M if d["j"] < j0]), A._bilan([d for d in M if d["j"] >= j0]), j0
    m = bc["mt"]
    n_ = ctx["N"]
    if m["rel"]:
        bc["phrase"] = (f"{m['rg']} et relégable, " + (f"à égalité de points avec {m['dern']} ({m['lim']}), dernier non relégable." if not m["ecart"]
                        else f"à {A.pl(m['ecart'], 'point')} de {m['dern']} ({m['lim']}), dernier non relégable."))
    else:
        bc["phrase"] = f"{m['rg']}, hors de la zone de relégation."
    bc["chantiers"] = chantiers or proposer(ctx, bc)
    ctx["bc"] = bc
    ctx["titre_doc"] = "Bilan de mi-saison" if s.jusqua == NB_CLUBS - 1 else "Bilan"
    bc["page"] = 7 + bool(bc["eff"]) + 2 * bool(bc["rap"])
    return bc


def proposer(ctx, bc):
    """Chantiers pour le maintien, tirés des chiffres (6 au plus, les plus nets d'abord)."""
    K, dom, r = [], ctx["dom"], bc["rap"]
    if ctx["perdus"] >= 5:
        o = ctx["premier_o"]
        K.append((ctx["perdus"] / 2, "Garder l'avantage.", f"{ctx['perdus']} points perdus après avoir mené. {A.pl(o['V'], 'victoire')} en {o['n']} matchs quand ils ouvrent le score."))
    if ctx["c5"] >= 5:
        K.append((5.5, "Tenir les 5 dernières minutes.", f"{ctx['c5']} buts encaissés après la 35e, leur moment le plus fragile." if max(t["n"] for t in ctx["tr_c"]) == ctx["c5"]
                  else f"{ctx['c5']} buts encaissés après la 35e, {ctx['c5_p']} % du total."))
    if r and r["T"]["tpb_d1"] and r["T"]["tirs"] / max(r["T"]["buts"], 1) > 1.2 * r["T"]["tirs_c"] / max(r["T"]["buts_c"], 1):
        K.append((5, "Mettre les tirs au fond.", f"{r['T']['tirs']} tirs pour {r['T']['buts']} buts sur {r['js']}. Un but tous les {r['T']['tpb']} tirs, {r['T']['tpb_d1']} en D1."))
    if dom["n"] and dom["pts"] / (3 * dom["n"]) < .4:
        K.append((4.8, "Gagner à domicile.", f"{A.pl(dom['pts'], 'point')} sur {3 * dom['n']} à domicile. {bc['mt']['dom']} des {bc['mt']['reste']} matchs retour s'y jouent."))
    w = A._arme(ctx, ctx["types_c"], ctx["tot"]["bc"])
    K.append((4, f"Mieux défendre {A.ARTICLE_TYPE[w['nom']]}.", f"{w['n']} des {ctx['tot']['bc']} buts encaissés ({w['p']} %, D1 {w['d1']} %)."))
    a = A._arme(ctx, ctx["types_p"], ctx["tot"]["bp"])
    plus = ""
    if bc["eff"] and bc["eff"]["best"]:
        x = bc["eff"]["best"][0]
        plus = f" {x['j']['unique']} : {A.pl(x['b'], 'but')} en {x['mj']} matchs."
    K.append((3.9, f"S'appuyer sur {A.ARTICLE_TYPE[a['nom']]}.", f"{a['n']} de leurs {ctx['tot']['bp']} buts ({a['p']} %, D1 {a['d1']} %).{plus}"))
    return [(t, d) for _, t, d in sorted(K, key=lambda t: -t[0])[:6]]
