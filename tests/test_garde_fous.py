"""
Test des garde-fous : un match fictif complet et juste (feuille brute + XML + bases), puis une erreur injectée à la fois.
Le match juste ne doit donner aucun « À corriger » ; chaque erreur doit être attrapée.
Lancer : python tests/test_garde_fous.py   (à refaire après chaque modif du générateur)
"""
import copy
import os
import random
import sys
import tempfile
from xml.sax.saxutils import escape

import openpyxl

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ICI)
os.chdir(ICI)
import controles_club, garde_fous, lecture_site, rapport_club, render_report, tdj as T  # noqa: E402

ART = [(1, "MARTINS", 1), (4, "PUCH", 0), (8, "DOUCOURE", 0), (10, "DHEE", 0), (11, "BULBUL", 0), (13, "MARIE SAINTE", 0),
       (17, "KOITA", 0), (21, "IDAASSI", 0), (24, "HAMMAD", 0)]
LAV = [(1, "MARQUET", 1), (10, "EL MESRAR", 0), (11, "BAKKALI", 0), (7, "GUIRIO", 0), (9, "LUTIN", 0), (5, "ABERKAN", 0), (6, "TOM KOLSKI", 0)]
E = {"ARTISTES": ART, "LAVAL": LAV}
LONG = {"ARTISTES": "ARTISTES FUTSAL", "LAVAL": "ETOILE LAVALLOISE FC"}
CHAMP = [n for _, n, g in ART if not g]
NUM = {(e, n): k for e, l in E.items() for k, n, _ in l}
# minute, équipe, buteur, passeur, origine, joueurs des Artistes sur le terrain
BUTS = [(8, "ARTISTES", "KOITA", "BULBUL", "transition off", ["KOITA", "BULBUL", "PUCH", "HAMMAD"]),
        (10, "LAVAL", "EL MESRAR", None, "penalty", ["DOUCOURE", "IDAASSI", "DHEE", "MARIE SAINTE"]),
        (14, "LAVAL", "EL MESRAR", "GUIRIO", "attaque placée", ["BULBUL", "HAMMAD", "DOUCOURE", "IDAASSI"]),
        (21, "LAVAL", "EL MESRAR", "GUIRIO", "attaque placée", ["KOITA", "IDAASSI", "DHEE", "MARIE SAINTE"]),
        (37, "ARTISTES", "DHEE", None, "transition off", ["BULBUL", "PUCH", "DOUCOURE", "DHEE", "MARIE SAINTE"]),
        (39, "LAVAL", "GUIRIO", None, "transition off", ["BULBUL", "HAMMAD", "DOUCOURE", "DHEE", "MARIE SAINTE"])]


def match(deux_equipes=False):
    """Liste de tags [code, début, fin, labels] d'un match juste. deux_equipes : les joueurs de Laval sont cochés aussi."""
    rnd = random.Random(10)
    lab = lambda e, n: f"{NUM[(e, n)]}. {n}"
    tags, vid = [], lambda m: 60 + m * 90 + (600 if m >= 20 else 0)      # 60 s de jeu + 30 s d'arrêt par minute
    tags += [["Debut 1ere MT", 59, 60, []], ["Debut 2eme MT", vid(20) - 1, vid(20), []]]
    # composition de chaque tranche de 2 minutes
    bloc = {}
    for b in range(20):
        g = [x for x in BUTS if (x[0] - 1) // 2 == b]
        bloc[b] = g[0][5] if g else [CHAMP[(b + k * 2 + b // 4) % 8] for k in range(4)]
    for b in range(20):
        assert len(set(bloc[b])) == len(bloc[b])
        a = vid(b * 2)
        for n in bloc[b]:
            tags.append([lab("ARTISTES", n), a, a + 180, []])
    for m in range(40):
        a, pp = vid(m), len(bloc[m // 2]) == 5
        for k, (cat, e) in enumerate([("ATT 4-0", "LAVAL"), ("Trans OFF", "ARTISTES"), ("ATT 1-2-1", "ARTISTES"), ("ATT", "LAVAL")]):
            tags.append([f"{cat} {e}", a + 15 * k, a + 15 * (k + 1), ["Power Play"] if pp and e == "ARTISTES" else []])
        tags.append(["Sortie de Jeu", a + 60, a + 90, []])

    def quand(nom=None, tir=None):
        ms = [m for m in range(40) if nom is None or nom in bloc[m // 2]]
        a = vid(rnd.choice(ms))
        if tir == "ARTISTES":            # un tir tombe dans une phase de son équipe (Trans OFF / ATT 1-2-1 des Artistes)
            return a + rnd.uniform(16, 40)
        if tir == "LAVAL":               # ATT 4-0 ou ATT de Laval
            return a + rnd.choice([rnd.uniform(1, 8), rnd.uniform(46, 58)])
        return a + rnd.uniform(1, 40)

    def tag(cat, e, n, vis=None, extra=()):
        """n : auteur ; vis : adversaire concerné."""
        adv = "LAVAL" if e == "ARTISTES" else "ARTISTES"
        a_ = n if e == "ARTISTES" else vis
        t = quand(None if a_ == "MARTINS" else a_, e if cat in ("Tir HC", "Tir Contré", "Poteau", "Tir Cadré") else None)
        L = []
        if n and (deux_equipes or e == "ARTISTES"):
            L.append(lab(e, n))
        if vis and (deux_equipes or adv == "ARTISTES"):
            L.append(lab(adv, vis))
        tags.append([f"{cat} {e}", t, t + 5, L + list(extra)])
    lch = [n for _, n, g in LAV if not g]
    z = lambda: [f"Zone {rnd.randint(1, 3)}"]
    for i in range(24):
        n, v = CHAMP[i % 8], lch[i % 6]
        tag(["Tir HC", "Tir Contré", "Poteau"][i % 3], "ARTISTES", n)
        tag(["Tir HC", "Tir Contré"][i % 2], "LAVAL", v)
        if i < 10:
            tag("Tir Cadré", "ARTISTES", n, "MARQUET"); tag("Tir Cadré", "LAVAL", v, "MARTINS")
        tag(["Duel Gagné OFF", "Duel Perdu OFF"][i % 2], "ARTISTES", n, v)
        tag(["Duel Gagné OFF", "Duel Perdu OFF"][i % 2], "LAVAL", v, n)
        tag(["Perte de balle", "Ballon Rendu", "Passe Loupée"][i % 3], "ARTISTES", n, extra=z())
        tag(["Perte de balle", "Ballon Rendu", "Passe Loupée"][i % 3], "LAVAL", v)
        tag(["Récupération", "Interception"][i % 2], "ARTISTES", n, v)
        tag(["Récupération", "Interception"][i % 2], "LAVAL", v, n, extra=z())
    tag("Tir Cadré", "ARTISTES", "MARTINS", "MARQUET")           # le gardien tire, fait un duel et subit une faute
    tag("Duel Perdu OFF", "LAVAL", lch[0], "MARTINS")
    for i in range(6):
        tag("Relance Facile Réussi", "ARTISTES", "MARTINS"); tag("Relance Difficile Réussi", "ARTISTES", "MARTINS")
        tag("Relance Facile Réussi", "LAVAL", "MARQUET")
    tag("Relance Difficile Loupée", "ARTISTES", "MARTINS")
    t = tags[-1][1]
    tags.append(["Passe Loupée ARTISTES", t + 1, t + 6, [lab("ARTISTES", "MARTINS"), "Zone 2"]])
    for e, n, v in (("ARTISTES", "MARTINS", lch[1]), ("ARTISTES", "DHEE", lch[2]), ("LAVAL", lch[3], "PUCH"), ("LAVAL", lch[4], "KOITA")):
        tag("Faute Subie", e, n, v)
        t = tags[-1][1]
        tags.append([f"Coup Franc {e}", t + 6, t + 9, []])
    for mn, e, n, p, _, pres in BUTS:
        t = vid(mn - 1) + (30 if e == "ARTISTES" else 50)
        typ = {"transition off": "Trans OFF", "penalty": "Penalty"}.get(_)
        if typ:                                            # phase du type de l'origine, avec le descripteur « But EQ »
            tags.append([f"{typ} {e}", t - 3, t + 2, [f"But {e}"]])
            if typ == "Penalty":                           # un penalty vient d'une faute subie
                tags.append([f"Faute Subie {e}", t - 14, t - 9, ([lab("LAVAL", n)] if deux_equipes else []) + [lab("ARTISTES", pres[0])]])
        else:                                              # attaque placée : descripteur sur la phase ATT en cours
            ph = next(x for x in tags if x[0].endswith(" " + e) and x[0].split()[0] == "ATT" and x[1] <= t <= x[2])
            ph[3] = ph[3] + [f"But {e}"]
        L = [lab(e, n)] if deux_equipes or e == "ARTISTES" else []
        if e == "ARTISTES" and deux_equipes:
            L.append(lab("LAVAL", "MARQUET"))
        if e == "LAVAL":
            L.append(lab("ARTISTES", "MARTINS"))         # coché même en power play, comme dans tes tags
        tags.append([f"But {e}", t, t + 5, L])
        if p:
            tags.append([f"Passe Désicive {e}", t - 2, t + 2, [lab(e, p)] if deux_equipes or e == "ARTISTES" else []])
    return tags


def fichiers(tags, d, buts=BUTS, passes=BUTS, xml_tags=None):
    """Écrit feuille brute, XML, compo et bases dans le dossier d."""
    wb = openpyxl.Workbook(); wb.remove(wb.active)
    for e, l in E.items():
        ws = wb.create_sheet(e); ws.append(["Nom d'équipe", e]); ws.append(["Nom", "Gardien", "Numéro", "Alias"])
        for k, n, g in l:
            ws.append([n, "OUI" if g else "NON", k])
    wb.save(f"{d}/compo.xlsx")
    acts = [t for t in tags if t[0].endswith(tuple(E))]
    cols = sorted({x for t in acts for x in t[3] if ". " in x})
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Sheet1"; ws.append([None] + cols + ["Total"])
    for c in sorted({t[0] for t in acts}):
        L = [t for t in acts if t[0] == c]
        ws.append([c] + [sum(x in t[3] for t in L) or None for x in cols] + [len(L)])
    wb.save(f"{d}/raw.xlsx")
    with open(f"{d}/m.xml", "w", encoding="utf-8") as f:
        f.write("<?xml version='1.0' encoding='utf-8'?><file><ALL_INSTANCES>")
        for i, (c, a, b, L) in enumerate(xml_tags or tags, 1):
            f.write(f"<instance><ID>{i}</ID><start>{a:.2f}</start><end>{b:.2f}</end><code>{escape(c)}</code>"
                    + "".join(f"<label><text>{escape(x)}</text></label>" for x in L) + "</instance>")
        f.write("</ALL_INSTANCES></file>")
    tete = ["journee", "equipe_domicile", "equipe_exterieure", "equipe_marque", "equipe_encaisse", "periode", "minute", "score_dom_avant",
            "score_ext_avant", "score_dom_apres", "score_ext_apres", "joueur"]
    for nom, maitre, src, k in (("buts", "BUT D1 ", buts, 2), ("passes", "PASSE D D1 ", passes, 3)):
        wb = openpyxl.Workbook(); wb.remove(wb.active)
        S = {x: wb.create_sheet(x) for x in (maitre, "ARTISTES", "LAVAL")}
        for x, ws in S.items():
            ws.append(tete + (["origine_but"] if k == 2 and x != maitre else []))
        sc = [0, 0]
        for b in src:
            av = list(sc); sc[b[1] == "ARTISTES"] += 1
            adv = "LAVAL" if b[1] == "ARTISTES" else "ARTISTES"
            r = [10, LONG["LAVAL"], LONG["ARTISTES"], LONG[b[1]], LONG[adv], 1 if b[0] <= 20 else 2, b[0], *av, *sc, b[k] or "x"]
            if k == 2:
                S[maitre].append(r)
            S[b[1]].append(r + ([b[4]] if k == 2 else []))
        wb.save(f"{d}/{nom}.xlsx")


def lancer(tags, club="ARTISTES", bilan=None, profils=None, **k):
    """Rapport club complet puis tous les contrôles, comme l'appli."""
    with tempfile.TemporaryDirectory() as d:
        fichiers(tags, d, **k)
        p = lambda n: f"{d}/{n}"
        import parse_match as PM
        compo = PM.load_compo(p("compo.xlsx"))[club]
        gk = {x["nom"]: x["numero"] for x in compo if x["gardien"]}
        try:
            tj, err = T.depuis_nacsport(p("m.xml"), club, gk, None, compo), []
        except T.TdjError as e:
            tj, err = None, [f"À corriger : temps de jeu {e}"]
        ctx = rapport_club.generer(p("raw.xlsx"), p("compo.xlsx"), club, p("club.pdf"), goals_db_path=p("buts.xlsx"), xml_path=p("m.xml"),
                                   tdj=tj, passes_db_path=p("passes.xlsx"), profils=profils, bilan_perso=bilan)
        out = garde_fous.club(ctx, p("raw.xlsx"), p("compo.xlsx"), p("m.xml"), tj, p("buts.xlsx"), p("passes.xlsx"), p("club.pdf"), None, bilan)
        out += controles_club.tout(ctx, p("raw.xlsx"), p("m.xml"), tj, p("compo.xlsx"))
        out += [f"À corriger : texte qui sort du cadre {x}" for x in ctx.get("debordements") or []]
        if os.environ.get("GARDER"):
            import shutil; shutil.copy(p("club.pdf"), os.environ["GARDER"]); shutil.copy(p("m.xml"), os.environ["GARDER"] + ".xml")
        return garde_fous.trier(err + out), ctx


def basic(tags, **k):
    with tempfile.TemporaryDirectory() as d:
        fichiers(tags, d, **k)
        _, al, ic = render_report.render(f"{d}/raw.xlsx", f"{d}/compo.xlsx", {"saison": "S", "journee": ""}, f"{d}/r.pdf",
                                         goals_db_path=f"{d}/buts.xlsx", xml_path=f"{d}/m.xml")
        global LU
        LU = lecture_site.lire(f"{d}/r.pdf")            # ce que le site D1 lit dans le PDF
        if os.environ.get("GARDER"):
            import shutil; shutil.copy(f"{d}/r.pdf", os.environ["GARDER"]); shutil.copy(f"{d}/m.xml", os.environ["GARDER"] + ".xml")
        return list(al) + ic["verif_erreurs"]


# ------------------------------------------------------------------ erreurs injectées : (nom, modif, morceau de texte attendu)
def _i(tags, code, joueur=None):
    return next(i for i, t in enumerate(tags) if t[0] == code and (joueur is None or any(x.endswith(joueur) for x in t[3])))


def mauvais_buteur(t):
    t[_i(t, "But ARTISTES", "KOITA")][3][0] = "10. DHEE"


def sans_auteur(t):
    t[_i(t, "Interception ARTISTES")][3].clear()


def sans_victime(t):
    k = _i(t, "Récupération LAVAL"); t[k][3] = [x for x in t[k][3] if "Zone" in x]


def deux_coches(t):
    t[_i(t, "Tir HC ARTISTES")][3].append("1. MARTINS")


def double_clic(t):
    x = copy.deepcopy(t[_i(t, "Tir HC ARTISTES")]); x[1] += .3; t.append(x)


def tir_et_but(t):
    x = copy.deepcopy(t[_i(t, "But ARTISTES", "KOITA")]); x[0] = "Tir Cadré ARTISTES"; t.append(x)


def banc(t):
    """Récupération donnée à un joueur sur le banc : cohérent partout, visible seulement par les boutons."""
    k = _i(t, "Tir HC ARTISTES"); m = t[k][1]
    sur = {x[0] for x in t if x[0][0].isdigit() and x[1] - 5 <= m <= x[2] + 5}
    t[k][3][0] = next(f"{n}. {j}" for n, j, g in ART if not g and f"{n}. {j}" not in sur)


def tir_hors_phase(t):          # point 1 : tir des Artistes pendant une phase de Laval
    k = _i(t, "Tir HC ARTISTES"); ph = next(x for x in t if x[0] == "ATT 4-0 LAVAL")
    t[k][1], t[k][2] = ph[1] + 3, ph[1] + 8


def tirs_simultanes(t):         # point 2 : tir de Laval au même instant qu'un tir des Artistes
    a = t[_i(t, "Tir HC ARTISTES")]; b = t[_i(t, "Tir HC LAVAL")]
    b[1], b[2] = a[1] + .4, a[2] + .4


def pd_sans_but(t):             # point 4 : passe décisive déplacée loin du but
    k = _i(t, "Passe Désicive ARTISTES"); t[k][1] += 300; t[k][2] += 300


def relance_sans_perte(t):      # point 5 : relance loupée sans passe loupée ni interception
    k = _i(t, "Relance Difficile Loupée ARTISTES"); del t[k + 1]


def but_sans_descripteur(t):    # point 6 : phase du but sans « But ARTISTES »
    for x in t:
        if "But ARTISTES" in x[3]:
            x[3].remove("But ARTISTES"); break


def origine_fausse(t):          # point 6 : la phase du but de Laval sur penalty devient une attaque
    k = next(i for i, x in enumerate(t) if x[0] == "Penalty LAVAL"); t[k][0] = "ATT LAVAL"


def zone_oubliee(t):
    t[_i(t, "Perte de balle ARTISTES")][3].pop()


def passeur_faux(t):
    t[_i(t, "Passe Désicive ARTISTES")][3][0] = "4. PUCH"


def principal():
    rates = []

    def verdict(nom, ok, detail=""):
        print(("OK    " if ok else "RATÉ  ") + nom + ("" if ok else "\n        " + "\n        ".join(detail)))
        if not ok:
            rates.append(nom)
    juste = match()
    out, ctx = lancer(juste)
    cor = [x for x in out if x.startswith(garde_fous.COR)]
    verdict("match juste, une équipe : aucune erreur", not cor, cor)
    ver = [x for x in out if x.startswith(garde_fous.VER)]
    verdict("match juste, une équipe : aucun faux point à vérifier", not ver, ver)
    g = ctx["gardiens"][0]
    verdict("gardien : le but en power play ne compte pas pour lui", (g["buts"], g["subis"], g["buts_pp"]) == (3, 13, 1), [str(g)])
    f = ctx["fiches_joueurs"][0]["terrain"]
    verdict("gardien : 1 but marqué et 3 encaissés sur le terrain", (f["pour"], f["contre"]) == (1, 3), [str(f)])
    deux = match(True)
    verdict("match juste, deux équipes : aucune erreur Basic", not (o := basic(deux)), o)

    def gk_site():
        g_ = LU["gardiens"][LU["equipes"].index("ARTISTES")][0]
        return (g_["arrets"], g_["tirs_subis"], g_["buts_subis"], g_["pct_arrets"], g_.get("buts_pp"))
    attendu_ = (g["arrets"], g["subis"], g["buts"], g["pct"], 1)
    verdict("power play : Basic = rapport club", gk_site() == attendu_, [str(gk_site()), str(attendu_)])
    verdict("power play : le site D1 accepte le rapport", not lecture_site.controler(LU, (4, 2))[0], lecture_site.controler(LU, (4, 2))[0])
    t = copy.deepcopy(deux); k_ = max(i for i, x in enumerate(t) if x[0] == "But LAVAL"); t[k_][3].remove("1. MARTINS")
    o = basic(t)
    verdict("power play, gardien non coché sur le but : mêmes chiffres, aucune erreur", not o and gk_site() == attendu_, o + [str(gk_site())])
    t = copy.deepcopy(juste); t[max(i for i, x in enumerate(t) if x[0] == "But LAVAL")][3].remove("1. MARTINS")
    o, c = lancer(t); o = [x for x in o if x.startswith(garde_fous.COR)]; h = c["gardiens"][0]
    verdict("idem dans le rapport club", not o and (h["subis"], h["buts"], h["buts_pp"]) == (g["subis"], g["buts"], 1), o + [str(h)])
    t = copy.deepcopy(deux)
    for x in t:
        x[3] = ["Gardien Volant" if y == "Power Play" else y for y in x[3]]
    o = basic(t)
    verdict("gardien volant : le but reste au gardien", gk_site()[2] == 4 and not gk_site()[4], o + [str(gk_site())])

    B = [list(b) for b in BUTS]
    score = copy.deepcopy(B); score[1][0] = 7                       # but de la 10' saisi à la 7'
    meme = copy.deepcopy(B); meme[0][3] = "KOITA"
    manque = [b for b in B if b[0] != 39]
    ex = lambda **k: k
    cas = [("mauvais buteur coché (cas J10)", mauvais_buteur, {}, "KOITA dans la base buteurs"),
           ("action sans joueur (cas interception J10)", sans_auteur, {}, "chez aucun joueur"),
           ("ballon perdu sans joueur", sans_victime, {}, "chez aucun joueur"),
           ("deux joueurs sur une action", deux_coches, {}, "attribué(s) aux joueurs"),
           ("double clic", double_clic, {}, "tagué deux fois"),
           ("tir cadré et but pour la même frappe", tir_et_but, {}, "compte deux fois"),
           ("joueur du banc coché", banc, {}, "n'est pas sur le terrain à ce moment"),
           ("zone oubliée", zone_oubliee, {}, None),
           ("tir pendant une phase adverse", tir_hors_phase, {}, "pendant « ATT 4-0 LAVAL »"),
           ("tirs des deux équipes au même moment", tirs_simultanes, {}, "tirs des deux équipes au même moment"),
           ("passe décisive sans but", pd_sans_but, {}, "passe décisive sans but"),
           ("relance loupée sans perte", relance_sans_perte, {}, "relance difficile loupée sans"),
           ("but sans descripteur sur la phase", but_sans_descripteur, {}, "portant le descripteur"),
           ("origine base ≠ phase taguée", origine_fausse, {}, "dans la base buteurs, phase taguée"),
           ("mauvais passeur", passeur_faux, {}, "passeurs différents"),
           ("buteur = passeur", None, ex(passes=meme), "à la fois buteur et passeur"),
           ("minute mal saisie dans la base", None, ex(buts=score), "but placé après"),
           ("but absent de la base", None, ex(buts=manque, passes=manque), "dans la base buteurs"),
           ("bilan : mauvais chiffre", None, ex(bilan=([dict(n="9", texte="corners contre 4")], [])), "les chiffres du match sont"),
           ("bilan : accent oublié", None, ex(bilan=([dict(n="", texte="EFFICACITE devant le but")], [])), "accent oublié"),
           ("fiche : SACKO au lieu de SAKO", None, ex(profils={"KOITA": dict(nom_complet="Ibrahim KOITTA", prenom="Ibrahim", nom="KOITTA")}),
            "corrige la colonne nom")]
    for nom, modif, k, attendu in cas:
        t = copy.deepcopy(juste)
        if modif:
            modif(t)
        out, c = lancer(t, **k)
        if attendu is None:
            verdict(nom, bool(c["zones"]["sans_zone"]), out)
        else:
            verdict(nom, any(attendu in x for x in out), [x for x in out if not x.startswith("OK")][:6])
    # XML exporté avant la dernière modif
    vieux = [x for i, x in enumerate(juste) if i != _i(juste, "Tir HC ARTISTES")]
    verdict("feuille brute et XML exportés à des moments différents", any("exports pas faits" in x for x in lancer(juste, xml_tags=vieux)[0]))
    # rapport de Laval alors que seuls les boutons des Artistes existent
    out, c = lancer(deux, club="LAVAL")
    verdict("rapport Laval : pas de temps de jeu des Artistes", c["tdj"] is None and not any(b["champ"] for b in c["buts_chrono"])
            and any("ne sont pas ceux de LAVAL" in x for x in out), out[:6])
    for nom, modif, attendu in (("Basic : action sans joueur", sans_auteur, "chez aucun joueur"), ("Basic : mauvais buteur", mauvais_buteur, "KOITA dans la base")):
        t = copy.deepcopy(deux); modif(t)
        verdict(nom, any(attendu in x for x in basic(t)), basic(t)[:5])
    # chiffre changé dans le PDF après calcul
    with tempfile.TemporaryDirectory() as d:
        os.environ["GARDER"] = f"{d}/c.pdf"
        _, ctx = lancer(juste); del os.environ["GARDER"]
        ctx["joueurs"][0]["recup"] += 1; ctx["A"]["corners"] += 1; ctx["fiches_joueurs"][1]["defense"][0]["val"] = "99"
        r = garde_fous.relire_pdf(f"{d}/c.pdf", ctx, ctx["fiches_joueurs"])
        verdict("PDF : chiffre imprimé différent du calcul (tableau, face-à-face, fiche)", len(r) == 3, r)
    print(f"\n{'TOUT PASSE' if not rates else str(len(rates)) + ' ÉCHEC(S) : ' + ', '.join(rates)}")
    return not rates


if __name__ == "__main__":
    sys.exit(0 if principal() else 1)
