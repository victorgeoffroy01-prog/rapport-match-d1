"""
Rendu du rapport de match final : branche parse_match.compute() sur le template HTML/CSS
et génère le PDF (WeasyPrint).

Les champs suivants restent des INPUTS MANUELS (jugement éditorial, pas calculables depuis
la feuille de tag) : saison, journée, hook_text, verdict, factor_1/2, prochaine_journee,
et les minutes des buteurs (en attendant le fichier "buts saison en cours" évoqué avec Victor).
"""
import jinja2
from weasyprint import HTML
import re
from parse_match import compute, load_compo, load_goals_for_match, get_home_away, resolve_journee, GoalsDbError
from controles import controler
import os
import tempfile
from pypdf import PdfReader, PdfWriter
import cartes
import pages_match
import temps_jeu
import logos
import verification
import localiser
import export_site
import garde_fous
import power_play
from matplotlib.backends.backend_pdf import PdfPages
from nacsport_xml import XmlError

TEMPLATE_PATH = "report_template.html.j2"
PAGES_AVANT_CARTES = 5   # les cartes s'ajoutent après la page gardiens (05), en fin de rapport


def nom_fichier(match_info):
    """J05_NMF-ACASA.pdf (D1) ou J02_MOLDAVIE-FRANCE.pdf (journée texte "J2 – ...")."""
    j = match_info.get("journee_resolue")
    if isinstance(j, int):
        prefixe = f"J{j:02d}"
    else:
        m = re.match(r"\s*J\s*(\d+)", str(j or ""))
        prefixe = f"J{int(m.group(1)):02d}" if m else re.sub(r"\W+", "", str(j or "MATCH"))[:12]
    return f"{prefixe}_{match_info['team_a']}-{match_info['team_b']}.pdf"



class _PasDeTj(Exception):
    """Pas de temps de jeu calculable depuis le XML (pas de boutons joueurs) : page simplement absente."""


def tj_depuis_xml(xml_path, compo_path, team_a, team_b, equipe_analysee=None, gardien=None):
    """Temps de jeu calculé depuis les boutons de présence « N. NOM » du XML Nacsport (même calcul que le
    rapport club), au format de temps_jeu.lire(). None si le XML n'a pas de boutons joueurs."""
    import re as _re
    import tdj as _tdj
    compo = load_compo(compo_path)
    codes = set()
    for code in _re.findall(r"<code>\s*(.*?)\s*</code>", open(xml_path, encoding="utf-8", errors="ignore").read()):
        m = _re.fullmatch(r"(\d+)\s*\.\s*(.+)", code)
        if m:
            codes.add(m.group(2).strip().upper())
    if not codes:
        return None
    equipes = [equipe_analysee] if equipe_analysee else [team_a, team_b]
    score = {e: len(codes & {p["nom"].upper() for p in compo.get(e, [])}) for e in equipes}
    eq = max(score, key=score.get)
    if score[eq] < 5:
        return None
    gks = {p["nom"]: p.get("numero") for p in compo.get(eq, []) if p.get("gardien")}
    if gardien is None and len(gks) > 1:
        # gardien de chaque mi-temps lu dans les descripteurs (relances, arrêts) : changement à la mi-temps
        det = _tdj.gardiens_detectes(xml_path, gks)
        noms = {g.upper(): g for g in gks}
        g1, g2 = noms.get(det.get(1)), noms.get(det.get(2))
        if g1 and g2 and g1 != g2:
            gardien = [(g1, 0, 20), (g2, 20, 40)]
        elif g1 or g2:
            gardien = g1 or g2
    try:
        r = _tdj.depuis_nacsport(xml_path, eq, gks, gardien, compo.get(eq))
    except _tdj.TdjError as e:
        raise temps_jeu.TempsJeuError(f"calcul depuis le XML impossible : {e}")
    joueurs = [dict(num=str(j["num"]), nom=str(j["nom"]).upper(), gardien=bool(j["gardien"]),
                    mt1=int(round(j["mt1"])), mt2=int(round(j["mt2"])), entrees=int(j["entrees"] or 0))
               for j in r["joueurs"]]
    for j in joueurs:
        j["total"] = j["mt1"] + j["mt2"]
    return dict(equipe=eq, adversaire=team_b if eq == team_a else team_a, joueurs=joueurs,
                alertes=["Temps de jeu calculé depuis le XML (boutons joueurs Nacsport)"] + list(r["alertes"]))

def build_duel_pct(gagne, perdu):
    total = gagne + perdu
    if total == 0:
        return 0, 0
    return round(gagne / total * 100), total


def build_player_rows(player_stats, team):
    rows = []
    for s in sorted(player_stats.values(), key=lambda s: s["nom"]):
        nom = s["nom"]
        if s["gardien"] or s["equipe"] != team:
            continue
        pct, total = build_duel_pct(s["duel_off_gagne"], s["duel_off_perdu"])
        def_total = s["duel_def_gagne"] + s["duel_def_perdu"]
        rows.append({
            "nom": nom, "tirs": s["tirs"], "tirs_cadres": s["tirs_cadres"], "buts": s["buts"],
            "duel_off_gagne": s["duel_off_gagne"], "duel_off_perdu": s["duel_off_perdu"],
            "duel_off_pct": pct, "duel_off_total": total,
            "duel_def_gagne": s["duel_def_gagne"], "duel_def_perdu": s["duel_def_perdu"], "duel_def_total": def_total,
            "perte_balle": s["perte_balle"], "recuperation": s["recuperation"],
            "interception": s["interception"], "passe_loupee": s["passe_loupee"], "passe_decisive": s["passe_decisive"],
            "faute_subie": s["faute_subie"], "faute_commise": s["faute_commise"],
        })
    return rows


def build_gk_rows(player_stats, team):
    rows = []
    for s in player_stats.values():
        nom = s["nom"]
        if not s["gardien"] or s["equipe"] != team:
            continue
        pct = round(s["arrets"] / s["tirs_cadres_subis"] * 100) if s["tirs_cadres_subis"] else 0
        duel_gagne = s["duel_off_gagne"] + s["duel_def_gagne"]
        duel_total = duel_gagne + s["duel_off_perdu"] + s["duel_def_perdu"]
        rows.append({
            "nom": nom, "arrets": s["arrets"], "tirs_cadres_subis": s["tirs_cadres_subis"],
            "buts_subis": s["buts_subis"], "pct_arrets": pct,
            "relance_facile": s["relance_facile"], "relance_diff_ok": s["relance_diff_ok"],
            "relance_diff_ko": s["relance_diff_ko"],
            "tirs": s["tirs"], "tirs_cadres": s["tirs_cadres"], "buts": s["buts"],
            "duel_gagne": duel_gagne, "duel_total": duel_total,
            "faute_subie": s["faute_subie"], "faute_commise": s["faute_commise"],
            "perte_balle": s["perte_balle"], "recuperation": s["recuperation"],
            "interception": s["interception"], "passe_loupee": s["passe_loupee"],
            # relances à la main : réussies / total, et passes loupées dans le jeu (relances loupées enlevées,
            # car chaque relance loupée est aussi taguée Passe Loupée OU Interception adverse)
            "relance_total": s["relance_facile"] + s["relance_diff_ok"] + s["relance_diff_ko"],
            "relance_ok": s["relance_facile"] + s["relance_diff_ok"],
            "relance_diff_total": s["relance_diff_ok"] + s["relance_diff_ko"],
            "passe_loupee_jeu": max(0, s["passe_loupee"] - s["relance_diff_ko"]),
        })
        r = rows[-1]
        r["pct_relances"] = round(r["relance_ok"] / r["relance_total"] * 100) if r["relance_total"] else 0
    return rows


def build_stat_groups(team_stats, team_a, team_b):
    a, b = team_stats[team_a], team_stats[team_b]

    def row(label, key_a, key_b=None):
        key_b = key_b or key_a
        return {"label": label, "a": a[key_a], "b": b[key_b]}

    def pair(label, ka1, ka2, kb1, kb2):
        return {"label": label, "a": f"{a[ka1]} / {a[ka2]}", "b": f"{b[kb1]} / {b[kb2]}"}

    def attaque(team):
        # possessions = les 8 types de phase ; penalty et jet franc n'en sont pas (même règle que les autres rapports)
        return (team["touche_off"] + team["touche_def"] + team["transition_off"]
                + team["coup_franc"] + team["corner"] + team["attaque_placee"])

    def duels_combines(team):
        gagne = team["duel_off_gagne"] + team["duel_def_gagne"]
        total = gagne + team["duel_off_perdu"] + team["duel_def_perdu"]
        return f"{gagne}/{total}"

    return [
        {"label": "Tirs", "rows": [
            row("BUTS", "buts"), row("TIRS TOTAUX", "tirs"), row("TIRS CADRÉS", "tirs_cadres"),
            row("TIRS HORS CADRE", "tirs_hc"), row("TIRS CONTRÉS", "tirs_contres"),
        ]},
        {"label": "Duels / pertes", "rows": [
            {"label": "DUELS", "a": duels_combines(a), "b": duels_combines(b)},
            row("PERTES DE BALLE", "perte_balle"), row("RÉCUPÉRATIONS", "recuperation"),
            row("PASSES LOUPÉES", "passe_loupee"), row("INTERCEPTIONS", "interception"),
        ]},
        {"label": "Discipline / phase", "rows": [
            pair("FAUTES SUBIES / COMMISES", "faute_subie", "faute_commise", "faute_subie", "faute_commise"),
            row("COUPS FRANCS", "coup_franc"),
            {"label": "POSSESSIONS", "a": attaque(a), "b": attaque(b)},
            row("TRANSITIONS OFF", "transition_off"),
            row("CORNERS", "corner"),
        ]},
    ]


def stats_totaux(raw_path, eq, adv, teams):
    """Stats collectives d'une équipe sans colonnes joueurs, lues dans la colonne Total (mêmes règles
    que la somme des joueurs : buts dans les cadrés, poteau hors cadre, pertes = solo + rendu + récup adverse...)."""
    from parse_match import load_raw, build_row_index, get_total
    _, rows = load_raw(raw_path)
    ri = build_row_index(rows, teams)
    t = lambda cat, e: get_total(ri, cat, e)
    buts = t("But", eq)
    cadres = t("Tir Cadré", eq) + buts
    hc = t("Tir HC", eq) + t("Poteau", eq)
    contres = t("Tir Contré", eq)
    return dict(
        tirs=cadres + hc + contres, tirs_cadres=cadres, tirs_hc=hc, tirs_contres=contres, buts=buts,
        duel_off_gagne=t("Duel Gagné OFF", eq), duel_off_perdu=t("Duel Perdu OFF", eq),
        duel_def_gagne=t("Duel Perdu OFF", adv), duel_def_perdu=t("Duel Gagné OFF", adv),
        perte_balle=t("Perte de balle", eq) + t("Ballon Rendu", eq) + t("Récupération", adv),
        recuperation=t("Récupération", eq), interception=t("Interception", eq),
        passe_loupee=t("Passe Loupée", eq) + t("Interception", adv),
        passe_decisive=t("Passe Désicive", eq), poteau=t("Poteau", eq),
        faute_subie=t("Faute Subie", eq), faute_commise=t("Faute Subie", adv))


def ecarts_duels(player_stats, team_a, team_b, compo=None):
    """Un duel oppose toujours un joueur de chaque équipe : le tag « Duel Gagné/Perdu OFF X » doit avoir
    un joueur de X ET un défenseur adverse cochés. Sinon le duel ne compte que pour une équipe et les
    totaux de duels des deux équipes ne sont plus égaux. Renvoie la liste des écarts, ligne par ligne."""
    tot = {t: {k: 0 for k in ("og", "op", "dg", "dp")} for t in (team_a, team_b)}
    for s in player_stats.values():
        t = tot[s["equipe"]]
        t["og"] += s["duel_off_gagne"]; t["op"] += s["duel_off_perdu"]
        t["dg"] += s["duel_def_gagne"]; t["dp"] += s["duel_def_perdu"]
    out = []
    for att, dfd in ((team_a, team_b), (team_b, team_a)):
        for k_att, k_def, ligne in (("og", "dp", "Duel Gagné OFF"), ("op", "dg", "Duel Perdu OFF")):
            a, d = tot[att][k_att], tot[dfd][k_def]
            if a != d:
                manque = f"{a - d} tag(s) sans défenseur {dfd} coché" if a > d else \
                    f"{d - a} tag(s) avec un défenseur {dfd} mais sans joueur {att} coché"
                ka = {"og": "duel_off_gagne", "op": "duel_off_perdu"}[k_att]
                kd = {"dp": "duel_def_perdu", "dg": "duel_def_gagne"}[k_def]
                num = {}
                for e_, eq_ in (compo or {}).items():
                    for p_ in eq_:
                        num[(e_, p_["nom"])] = num[p_["nom"]] = p_.get("numero")
                nom_ = lambda n: n[1] if isinstance(n, tuple) else n
                lst = lambda eq_, k_: ", ".join(f"{(str(num[n]) + '. ') if num.get(n) is not None else ''}{nom_(n)} {s[k_]}"
                                                for n, s in player_stats.items() if s["equipe"] == eq_ and s[k_])
                detail = f" Cochés {att} : {lst(att, ka) or 'aucun'}. Cochés {dfd} : {lst(dfd, kd) or 'aucun'}."
                # même numéro dans les deux équipes : erreur de clic fréquente dans Nacsport
                na = {num.get(n): nom_(n) for n, s in player_stats.items() if s["equipe"] == att and s[ka] and num.get(n) is not None}
                nd = {num.get(n): nom_(n) for n, s in player_stats.items() if s["equipe"] == dfd and s[kd] and num.get(n) is not None}
                for k_ in sorted(set(na) & set(nd), key=str):
                    detail += (f" Piste : le n°{k_} existe dans les deux équipes ({na[k_]} / {nd[k_]}), "
                               "vérifie que le bon joueur a été coché.")
                out.append(f"Duels : ligne « {ligne} {att} », {a} joueur(s) {att} cochés pour {d} joueur(s) {dfd} : "
                           f"{manque} (un duel doit avoir un joueur de chaque équipe).{detail}")
    return out


# Comptes Instagram à taguer sur la ligne du score (équipe sans compte connu : nom en majuscules)
COMPTES_INSTA = {"FRANCE": "@equipedefrance", "MONTENEGRO": "@fscg_official", "MOLDAVIE": "@fmfmoldova",
                 "LAVAL": "@etoilelavalloisefutsal"}
# comptes des joueurs (tagués dans l'accroche quand ils font un doublé ou plus)
JOUEURS_INSTA = {"MOHAMMED": "@am10futsal", "MOUHOUDINE": "@souheilofutsal"}
# adjectifs pour « 60 pertes de balle moldaves (38 françaises) » ; sinon « pour ÉQUIPE »
ADJ_EQUIPE = {"FRANCE": "françaises", "MOLDAVIE": "moldaves", "MONTENEGRO": "monténégrines"}

# titre de page dans le PDF -> mot de la phrase « N slides pour tout revoir », dans l'ordre de la légende
CONTENU_PAGES = [("Où l'on frappe", "tirs"), ("Où l'on récupère", "récupérations"), ("Où l'on rend le ballon", "pertes"),
                 ("Où l'on provoque", "duels"), ("Qui a joué", "temps de jeu"), ("Les temps forts", "temps forts")]


def _stat(ctx, label, cote):
    for g in ctx.get("stat_groups") or []:
        for r in g["rows"]:
            if r["label"].upper().startswith(label):
                return r[cote]
    return None


def legende_insta(ctx, buteurs_a, buteurs_b, nb_pages, pdf_path=None):
    """Légende du post Instagram, toujours dans le même ordre (modèle des posts @victorfutsalpro) :
    journée, score avec les comptes tagués, phrase d'accroche, buteurs, 3 chiffres, contenu, signature, hashtags."""
    a, b = ctx["affiche_a"], ctx["affiche_b"]
    sa, sb = int(ctx["score_a"]), int(ctx["score_b"])
    edf = "FRANCE" in (a.upper(), b.upper())
    tag = lambda e: COMPTES_INSTA.get(e.upper(), e.upper())
    nom = lambda e: "LA FRANCE" if e.upper() == "FRANCE" else e.upper()
    journee = str(ctx.get("journee", "")).strip()
    tete = f"{journee} - {ctx.get('competition', '')}".strip(" -") if edf else f"{journee} - D1 Futsal".strip(" -")
    # accroche : tirs du vainqueur face au gardien adverse, puis le résultat
    ta, tb = _stat(ctx, "TIRS TOTAUX", "a") or 0, _stat(ctx, "TIRS TOTAUX", "b") or 0
    gk = lambda c: max(ctx.get("gardiens_" + c) or [{}], key=lambda g: g.get("arrets", 0))
    nom_pays = lambda e: {"MOLDAVIE": "la MOLDAVIE", "FRANCE": "LA FRANCE"}.get(e.upper(), e.upper())
    if sa != sb:
        gag, per, sg, sp, tg, cg = (a, b, sa, sb, ta, "a") if sa > sb else (b, a, sb, sa, tb, "b")
        g_adv = gk("b" if cg == "a" else "a")
        from collections import Counter
        cpt = Counter(g["joueur"] for g in (buteurs_a if cg == "a" else buteurs_b) if g["joueur"] != "CSC")
        mots = {2: "doublé", 3: "triplé", 4: "quadruplé"}
        de_ = lambda x: f"d'{x}" if x[:1].upper() in "AEIOUYÉÈÊ" else f"de {x}"     # élision : d'EL MESRAR
        faits = [f"un {mots.get(n, str(n) + ' buts')} {de_(JOUEURS_INSTA.get(j.upper(), j))}"
                 for j, n in sorted(cpt.items(), key=lambda x: -x[1]) if n >= 2]
        if faits:
            accroche = "Grâce notamment à " + (", ".join(faits[:-1]) + " et " + faits[-1] if len(faits) > 1 else faits[0]) + ". "
        else:
            accroche = (f"{tg} tirs pour faire céder {g_adv['nom']}. " if g_adv.get("arrets", 0) >= 10 and g_adv.get("nom")
                        else f"{tg} tirs à {tb if cg == 'a' else ta}. ")
        accroche += (f"{nom(gag)} s'impose {sg}-{sp} et repart avec une cage inviolée." if sp == 0
                     else f"{nom(gag)} s'impose {sg}-{sp} face à {nom_pays(per)}.")
    else:
        accroche = f"{ta} tirs à {tb}, et un match nul {sa}-{sb} entre {nom(a)} et {nom(b)}."
    # buteurs : NOM minute, regroupés par équipe ; ⚽ devant la 1re ligne
    lb = []
    for eq, bb in ((a, buteurs_a), (b, buteurs_b)):
        if bb:
            lb.append(f"{eq} : " + ", ".join(f"{g['joueur']} {g['minute']}" for g in bb))
    if lb:
        lb[0] = "⚽ " + lb[0]
    # 3 chiffres : gardien le plus décisif, interceptions, duels offensifs du vainqueur (ou de l'équipe A)
    gs = [g for c in ("a", "b") for g in (ctx.get("gardiens_" + c) or []) if g.get("tirs_cadres_subis")]
    chiffres = []
    cv = "a" if sa >= sb else "b"
    ev, ep = (a, b) if cv == "a" else (b, a)
    g = max(gs, key=lambda g: g.get("arrets", 0)) if gs else None
    if g and g.get("arrets", 0) >= 10:
        chiffres.append(f"{g['arrets']} arrêts pour {g['nom']} ({g.get('pct_arrets', 0)} %)")
    else:
        chiffres.append(f"{ta if cv == 'a' else tb} tirs à {tb if cv == 'a' else ta}")
    pv, pp = _stat(ctx, "PERTES DE BALLE", cv), _stat(ctx, "PERTES DE BALLE", "b" if cv == "a" else "a")
    if pv is not None and pp is not None:
        if ep.upper() in ADJ_EQUIPE and ev.upper() in ADJ_EQUIPE:
            chiffres.append(f"{pp} pertes de balle {ADJ_EQUIPE[ep.upper()]} ({pv} {ADJ_EQUIPE[ev.upper()]})")
        else:
            chiffres.append(f"{pp} pertes de balle pour {nom_pays(ep)} ({pv} pour {nom_pays(ev)})")
    du = _stat(ctx, "DUELS", cv)
    if du and "/" in str(du):
        g_, t_ = (int(x) for x in str(du).split("/"))
        if t_:
            chiffres.append(f"{g_} duel{'s' if g_ > 1 else ''} gagné{'s' if g_ > 1 else ''} sur {t_} pour {nom(ev)} "
                            f"({round(100 * g_ / t_)} %)")
    # contenu lu dans le PDF final
    contenu = []
    if pdf_path:
        try:
            import pymupdf
            doc = pymupdf.open(pdf_path)
            nb_pages = len(doc)
            textes = [p.get_text().replace("’", "'") for p in doc]
            contenu = [mot for cle, mot in CONTENU_PAGES if any(cle in t for t in textes)]
        except Exception:
            contenu = []
    if not contenu:
        contenu = ["tirs", "récupérations", "pertes", "duels"]
    liste = ", ".join(contenu[:-1]) + " et " + contenu[-1] if len(contenu) > 1 else contenu[0]
    lignes = [tete, f"{tag(a)} {sa} - {sb} {tag(b)}", "", accroche, ""] + lb
    if chiffres:
        lignes += ["", "📊 Le match en 3 chiffres :"] + chiffres
    lignes += ["", f"{nb_pages} slides pour tout revoir : {liste}.", "",
               "Analyse et tagging : @victorfutsalpro", "",
               " ".join(["#futsal", "#equipedefrance" if edf else "#d1futsal", "#futsalfrance", "#analysevideo",
                         "#futsalstats"])]
    return "\n".join(lignes)


# Couverture seulement : nom complet à la place de l'abréviation. Les autres pages gardent le nom court,
# que le site D1 lit pour reconnaître les équipes.
NOM_AFFICHE = {"MTP": "MONTPELLIER", "NMF": "NANTES", "UJS": "TOULOUSE", "SCP": "SPORTING", "EDF": "FRANCE"}


def render(raw_path, compo_path, match_info, output_pdf, goals_db_path=None, journee_num=None,
           xml_path=None, dossier_png=None, tj_path=None, story=False, post=False, equipe_analysee=None,
           sections=None, gardien_tdj=None):
    """
    match_info attend les clés éditoriales manuelles :
    saison, journee (texte affiché), hook_text, verdict_html, factor_1 {titre, texte},
    factor_2 {titre, texte}, prochaine_journee.
    Si goals_db_path + journee_num sont fournis, buteurs_a/buteurs_b (minute + origine réelles)
    sont chargés depuis la base ; sinon match_info doit fournir buteurs_a/buteurs_b à la main.
    """
    # sections : contenu coché dans l'appli (None = tout). Clés : couverture, collectif, feuilles, gardiens,
    #            temps_jeu, cartes, analyse. Les pages retirées disparaissent et la numérotation se resserre.
    # story=True : même rapport au format story Instagram 9:16 (pas de json ni de vérification site)
    # post=True : post Instagram 4:5 (1080 x 1350), mise en page du carré allongée et agrandie
    cartes.STORY, cartes.POST = story, post and not story
    try:
        return _render(raw_path, compo_path, match_info, output_pdf, goals_db_path, journee_num,
                       xml_path, None if (story or post) else dossier_png, tj_path, story, post and not story,
                       equipe_analysee, sections, gardien_tdj)
    finally:
        cartes.STORY = cartes.POST = False


def _render(raw_path, compo_path, match_info, output_pdf, goals_db_path, journee_num,
            xml_path, dossier_png, tj_path, story, post=False, equipe_analysee=None, sections=None, gardien_tdj=None):
    player_stats, team_stats, gv, pp = compute(raw_path, compo_path)
    teams = list(team_stats.keys())
    # Analyse d'une seule équipe : l'adversaire n'a pas de colonnes joueurs, ses stats collectives
    # sont lues dans la colonne Total de la feuille brute ; pas de feuille ni de gardien pour lui.
    seule = None
    if equipe_analysee:
        if equipe_analysee not in teams:
            raise ValueError(f"Équipe analysée « {equipe_analysee} » absente de la feuille brute ({', '.join(teams)})")
        adv = next(t for t in teams if t != equipe_analysee)
        team_stats[adv].update(stats_totaux(raw_path, adv, equipe_analysee, teams))
        player_stats = {k: v for k, v in player_stats.items() if v["equipe"] == equipe_analysee}
    team_a, team_b = teams[0], teams[1]
    if goals_db_path:
        # journee_num : entier D1, texte exact de la base (ex. "J2 – Qualif Mondial"), ou None = auto
        journee_num = resolve_journee(goals_db_path, team_a, team_b, journee_num)
        match_info["journee_resolue"] = journee_num
        if not match_info.get("journee"):
            match_info["journee"] = journee_num if isinstance(journee_num, str) else f"Journée {journee_num}"
        team_a, team_b = get_home_away(goals_db_path, team_a, team_b, journee_num)

    if goals_db_path:
        compo_full = load_compo(compo_path)
        compo_noms = {t: [{"nom": p["nom"], "alias": p.get("alias")} for p in compo_full.get(t, [])]
                      for t in (team_a, team_b)}
        souples = [t for t in (team_a, team_b) if equipe_analysee and t != equipe_analysee]   # adversaire non tagué
        buteurs_a, buteurs_b = load_goals_for_match(goals_db_path, team_a, team_b, journee_num, compo_noms, souples)
    else:
        buteurs_a, buteurs_b = match_info["buteurs_a"], match_info["buteurs_b"]

    # contre son camp : aucun joueur de l'équipe qui en profite n'est coché sur le clip But, la somme des
    # joueurs l'oublie. On l'ajoute au collectif (but, tir cadré, tir), comme les buts subis du gardien adverse.
    # Ajout limité au manque réel (si un joueur a quand même été coché, rien n'est compté deux fois).
    csc = {}
    for t, bb in ((team_a, buteurs_a), (team_b, buteurs_b)):
        n = sum(1 for b in bb if b.get("joueur") == "CSC")
        csc[t] = 0
        if n and not (equipe_analysee and t != equipe_analysee):
            manque = len(bb) - team_stats[t]["buts"]
            csc[t] = max(0, min(n, manque))
            for k_ in ("buts", "tirs_cadres", "tirs"):
                team_stats[t][k_] += csc[t]
    match_info["team_a"], match_info["team_b"] = team_a, team_b  # pour le nom du fichier
    if equipe_analysee:
        seule = "a" if equipe_analysee == team_a else "b"
    joueurs_a = build_player_rows(player_stats, team_a)
    joueurs_b = build_player_rows(player_stats, team_b)
    gardiens_a = build_gk_rows(player_stats, team_a)
    gardiens_b = build_gk_rows(player_stats, team_b)
    # buts pris en power play : gardien sorti, comptés à part (même règle que le rapport club et le site)
    buts_pp = power_play.buts_encaisses(xml_path, load_compo(compo_path), [team_a, team_b])
    for t_, gs_ in ((team_a, gardiens_a), (team_b, gardiens_b)):
        power_play.corriger(gs_, buts_pp[t_])

    context = {
        "team_a": team_a, "team_b": team_b,
        "affiche_a": NOM_AFFICHE.get(team_a.upper(), team_a), "affiche_b": NOM_AFFICHE.get(team_b.upper(), team_b),
        "story": story, "post": post, "seule": seule, "csc_a": csc.get(team_a, 0), "csc_b": csc.get(team_b, 0), "gk_k": 1.75 if story else (1.35 if post else 1.1),
        "tot_cadres_a": team_stats[team_a]["tirs_cadres"], "tot_cadres_b": team_stats[team_b]["tirs_cadres"],
        "score_a": team_stats[team_a]["buts"], "score_b": team_stats[team_b]["buts"],
        "saison": match_info["saison"], "journee": match_info["journee"],
        "competition": match_info.get("competition", "D1 FUTSAL"),
        "buteurs_a": buteurs_a, "buteurs_b": buteurs_b,
        "logo_a": match_info.get("logo_a") or logos.uri(team_a), "logo_b": match_info.get("logo_b") or logos.uri(team_b),
        "stat_groups": build_stat_groups(team_stats, team_a, team_b),
        "joueurs_a": joueurs_a, "joueurs_b": joueurs_b,
        "gardiens_a": gardiens_a, "gardiens_b": gardiens_b,
        "prochaine_journee_numero": match_info.get("prochaine_journee_numero", ""),
        "prochaine_journee_affiche": match_info.get("prochaine_journee_affiche", ""),
        "prochain_logo_a": match_info.get("prochain_logo_a"),
        "prochain_logo_b": match_info.get("prochain_logo_b"),
    }

    # carré d'une seule équipe : 2 lignes de plus sur la carte (but pris en power play), on la resserre au-dessus du pied de page
    if seule and not story and not post and any(g.get("buts_pp") for g in gardiens_a + gardiens_b):
        context["gk_k"] *= 0.87

    infos_cartes = dict(pdf=None, pages=0, erreurs=[], alertes=[], infos=[], png=[], erreur_xml=None,
                        pdf_extras=None, pages_extras=0, alertes_tags=[], erreur_tj=None, pdf_tj=None)

    # Temps de jeu (export de l'appli temps-de-jeu-d1) : page juste après la feuille de stats de l'équipe
    apres_tj = None
    buts_chrono = None
    tj = None
    veut_tj = sections is None or "temps_jeu" in sections
    if tj_path or (xml_path and veut_tj):
        try:
            tj = temps_jeu.lire(tj_path) if tj_path else tj_depuis_xml(xml_path, compo_path, team_a, team_b, equipe_analysee, gardien_tdj)
            if tj is None:
                raise _PasDeTj()
            if tj["equipe"] not in (team_a, team_b):
                raise temps_jeu.TempsJeuError(f"équipe « {tj['equipe']} » du fichier absente du match "
                                              f"({team_a} - {team_b})")
            joueurs_eq = {s["nom"] for s in player_stats.values() if s["equipe"] == tj["equipe"]}
            # orthographe différente (GUEDDOURA / GUEDDOURRA) : on rattache par le numéro de la compo
            par_num = {str(p["numero"]): p["nom"] for p in load_compo(compo_path).get(tj["equipe"], [])
                       if p["nom"] in joueurs_eq}
            for j in tj["joueurs"]:
                if j["nom"] not in joueurs_eq and par_num.get(j["num"]):
                    tj["alertes"].append(f"Temps de jeu : {j['nom']} (n°{j['num']}) écrit {par_num[j['num']]} "
                                         "dans la compo, rattaché par le numéro")
                    j["nom"] = par_num[j["num"]]
            for j in tj["joueurs"]:
                if j["total"] and j["nom"] not in joueurs_eq:
                    tj["alertes"].append(f"Temps de jeu : {j['nom']} n'a aucune colonne dans la feuille brute")
            if seule and tj["equipe"] != equipe_analysee:
                raise temps_jeu.TempsJeuError(f"le temps de jeu est celui de {tj['equipe']}, pas de l'équipe "
                                              f"analysée ({equipe_analysee})")
            apres_tj = 3 if (seule or tj["equipe"] == team_a) else 4   # page 03 = équipe A, 04 = équipe B
            couleur_tj = cartes.COUL_EQ[sorted([team_a, team_b], key=lambda e: e.upper() != "FRANCE").index(tj["equipe"])]
            infos_cartes["alertes_tags"] += tj["alertes"]
        except _PasDeTj:
            tj = None
        except temps_jeu.TempsJeuError as e:
            infos_cartes["erreur_tj"] = str(e)
            tj = None
    # pages du rapport dans l'ordre, selon ce qui est coché ; numéros 01, 02... sans trou
    inc = lambda k: sections is None or k in sections
    if not inc("temps_jeu"):
        apres_tj = None
    ordre = [k for k, ok in (("cov", inc("couverture")), ("col", inc("collectif")),
                             ("fa", inc("feuilles") and seule != "b")) if ok]
    if inc("feuilles") and seule != "a":
        ordre.append("fb")
    if inc("gardiens"):
        ordre.append("gk")
    if apres_tj is not None:          # temps de jeu après les feuilles de stats et les gardiens
        ordre.append("tj")
    num = {k: f"{i + 1:02d}" for i, k in enumerate(ordre)}
    context.update(num_cov=num.get("cov"), num_col=num.get("col"), num_a=num.get("fa"), num_b=num.get("fb"),
                   num_gk=num.get("gk"))
    if apres_tj and tj:
        infos_cartes["pdf_tj"] = os.path.join(tempfile.mkdtemp(), "temps_jeu.pdf")
        with PdfPages(infos_cartes["pdf_tj"]) as pp_:
            temps_jeu.page(pp_, int(num["tj"]), tj, couleur_tj)
        apres_tj = ordre.index("tj")                      # pages du gabarit avant le temps de jeu
    avant_cartes = len(ordre)

    # Cartes de terrain (optionnel), numérotées à la suite de la page gardiens
    if xml_path and inc("cartes"):
        try:
            pdf_cartes = os.path.join(tempfile.mkdtemp(), "cartes.pdf")
            infos_cartes.update(cartes.generer(xml_path, [team_a, team_b], pdf_cartes,
                                               num_depart=avant_cartes + 1, team_stats=team_stats,
                                               joueurs_equipe={s["nom"]: s["equipe"] for s in player_stats.values()},
                                               dossier_png=dossier_png))
        except XmlError as e:
            infos_cartes["erreur_xml"] = str(e)
    # Pages d'analyse (joueurs sur le terrain aux buts, entrées dans la moitié adverse, momentum)
    if xml_path and infos_cartes["pdf"] and inc("analyse"):
        pdf_extras = os.path.join(tempfile.mkdtemp(), "analyse.pdf")
        with PdfPages(pdf_extras) as pp_:
            n, al, inf, _, buts_chrono = pages_match.generer(xml_path, [team_a, team_b], pp_,
                                                avant_cartes + 1 + infos_cartes["pages"], load_compo(compo_path),
                                                minutes_base={t: [int(str(b["minute"]).rstrip("'")) for b in bb]
                                                              for t, bb in ((team_a, buteurs_a), (team_b, buteurs_b))},
                                                buteurs_base={t: [(int(str(b["minute"]).rstrip("'")), b["joueur"]) for b in bb]
                                                              for t, bb in ((team_a, buteurs_a), (team_b, buteurs_b))})
        infos_cartes["alertes_tags"] += al
        infos_cartes["infos"] += inf
        infos_cartes.update(pdf_extras=pdf_extras if n else None, pages_extras=n)

    lg = max(len(context["affiche_a"]), len(context["affiche_b"]))
    context["tsize_story"] = 62 if lg <= 6 else (52 if lg <= 8 else (42 if lg <= 10 else (37 if lg <= 12 else 31)))
    # hauteur de ligne des feuilles joueurs en story : plus il y a de joueurs, plus c'est serré
    nj = max(len(context.get("joueurs_a", [])), len(context.get("joueurs_b", [])), 1)
    context["pad_story"] = max(8, min(24, int((1000 - 30 * nj) / nj / 2)))
    context["pad_post"] = max(5, min(16, int((560 - 24 * nj) / nj / 2)))
    context["ng_story"] = max(len(buteurs_a), len(buteurs_b))
    context["title_post"] = 36 if max(len(team_a), len(team_b)) <= 8 else 32
    context["tsize_post"] = 56 if lg <= 6 else (48 if lg <= 8 else (40 if lg <= 10 else (35 if lg <= 12 else 29)))
    with open(TEMPLATE_PATH, encoding="utf-8") as f:
        template = jinja2.Template(f.read())
    # Ajustement automatique : si un contenu déborde (une page HTML qui en donne deux), on resserre
    # tailles et marges des cartes gardiens et des lignes joueurs, par paliers, jusqu'à ce que tout tienne.
    base = {k: context[k] for k in ("gk_k", "pad_story", "pad_post")}
    base_url = os.path.dirname(os.path.abspath(__file__))
    for f_ in (1, 0.9, 0.8, 0.7, 0.6, 0.5):
        context.update(gk_k=base["gk_k"] * (f_ if context["seule"] else max(f_, 0.75)),
                       pad_story=max(2, int(base["pad_story"] * f_)), pad_post=max(2, int(base["pad_post"] * f_)))
        html_out = template.render(**context)
        doc = HTML(string=html_out, base_url=base_url).render()
        attendues = html_out.count('<div class="card')
        if len(doc.pages) <= attendues:
            break
    if f_ != 1:
        infos_cartes["infos"].append(f"Mise en page resserrée ({int(f_ * 100)} %) pour que tout tienne sur la page")

    with open("rendered_preview.html", "w", encoding="utf-8") as f:
        f.write(html_out)

    doc.write_pdf(output_pdf)

    if infos_cartes["pdf_tj"]:
        inserer_pages(output_pdf, infos_cartes["pdf_tj"], apres=apres_tj)
    if infos_cartes["pdf"]:
        inserer_pages(output_pdf, infos_cartes["pdf"], apres=avant_cartes)
    if infos_cartes["pdf_extras"]:
        inserer_pages(output_pdf, infos_cartes["pdf_extras"], apres=avant_cartes + infos_cartes["pages"])

    alertes = controler(context)
    context["ecarts_duels"] = [] if seule else ecarts_duels(player_stats, team_a, team_b, load_compo(compo_path))
    alertes += context["ecarts_duels"]
    for a in alertes:
        print("⚠", a)
    infos_cartes["legende"] = legende_insta(context, buteurs_a, buteurs_b,
                                            avant_cartes + infos_cartes["pages"] + infos_cartes["pages_extras"],
                                            output_pdf)
    try:                                         # la légende doit coller au PDF
        import controles_legende
        infos_cartes["erreurs_legende"] = controles_legende.controler(
            infos_cartes["legende"], output_pdf, buteurs_a, buteurs_b, (context["score_a"], context["score_b"]))
    except Exception as e_:
        infos_cartes["erreurs_legende"] = [f"À corriger : légende Insta non contrôlée ({e_})"]
    if story or post:
        return output_pdf, alertes, infos_cartes

    # Données pour le site (cartes, +/-, couloirs, temps forts, temps de jeu) : fichier .json à côté du PDF,
    # même nom, dans le dossier rapport/ du site. Mêmes calculs que les pages du PDF.
    try:
        infos_cartes["json_site"], al = export_site.exporter(
            team_a, team_b, (context["score_a"], context["score_b"]), match_info,
            {team_a: buteurs_a, team_b: buteurs_b}, load_compo(compo_path),
            xml_path=xml_path if infos_cartes["pdf"] else None, tj=tj, xml_possession=xml_path)
    except Exception as e:
        infos_cartes["json_site"], infos_cartes["erreur_json"] = None, str(e)
    # le JSON du site doit dire ce que dit le PDF
    if infos_cartes.get("json_site"):
        try:
            import controles_json
            cc = None
            if infos_cartes["pdf"]:
                eqs = sorted([team_a, team_b], key=lambda e: e.upper() != "FRANCE")
                d_ = cartes.lire_xml(xml_path, eqs)
                d_, _ = cartes.dedoublonner_duels(d_, eqs)
                d_ = cartes.ajouter_pertes_adverses(d_, eqs)
                utiles = {a_ for f_ in cartes.FAMILLES for a_ in f_["actions"]}
                d_ = d_[d_.action.isin(utiles) & d_.X.notna() & d_.equipe.notna()]
                cc = d_.groupby(["equipe", "action"]).size().to_dict()
            infos_cartes["erreurs_json"] = controles_json.controler(
                infos_cartes["json_site"], (context["score_a"], context["score_b"]),
                {team_a: buteurs_a, team_b: buteurs_b}, load_compo(compo_path), cc)
        except Exception as e_:
            infos_cartes["erreurs_json"] = [f"À corriger : JSON du site non contrôlé ({type(e_).__name__} : {e_})"]

    # Vérification finale du PDF assemblé (relu comme par un lecteur et par le site D1)
    nb_pages = avant_cartes + infos_cartes["pages"] + infos_cartes["pages_extras"]
    infos_cartes["verif_erreurs"], infos_cartes["verif_alertes"] = verification.verifier(
        output_pdf, context, nb_pages, buts_chrono)
    # localisation : quel tag, à quel moment vidéo, quoi changer
    try:
        compo_ = load_compo(compo_path)
        absents = localiser.absents_compo(raw_path, xml_path, compo_, [team_a, team_b], equipe_analysee,
                                          match_info.get("nom_compo") or os.path.basename(compo_path))
        precis = []
        if xml_path and not seule:
            txt = " ".join(infos_cartes["verif_erreurs"]).lower()
            themes = {t for t, mots in (("duels", ("duel",)), ("fautes", ("faute",)), ("tirs", ("cadré", "subis")),
                                         ("buts", ("buts subis", "buts,")), ("pertes", ("pertes", "récupération")),
                                         ("passes", ("passes loupées", "interception"))) if any(m in txt for m in mots)}
            if themes:
                precis = localiser.croises(xml_path, compo_, [team_a, team_b], themes, csc)
        if absents:   # joueur hors compo : c'est la cause des écarts de duels / fautes / tirs lus par le site
            infos_cartes["verif_erreurs"] = [
                e + " (cause : joueur absent de la compo, voir la 1re erreur)"
                if any(m in e for m in ("duel", "faute", "cadré", "subis", "somme des joueurs")) else e
                for e in infos_cartes["verif_erreurs"]]
            infos_cartes["alertes_tags"] = [
                a + " : il est absent de la compo, voir la 1re erreur" if "n'a aucune colonne dans la feuille brute" in a
                else a for a in infos_cartes["alertes_tags"]]
        infos_cartes["verif_erreurs"] = absents + infos_cartes["verif_erreurs"] + precis
        infos_cartes["verif_alertes"] = localiser.une_seule_stat(raw_path, xml_path) + infos_cartes["verif_alertes"]
        # coups francs ≠ fautes subies : écart expliqué par un jet franc ou un penalty après la faute = rien à
        # vérifier ; sinon la faute ou le coup franc en cause, au temps vidéo
        if xml_path:
            import controles_club
            reste = []
            for a in infos_cartes["verif_alertes"]:
                m = re.match(r"contrôle du site : (.+?) : \d+ coups francs pour \d+ fautes subies", a)
                if not m:
                    reste.append(a)
                    continue
                reste += [x.replace("À vérifier : ", "Coups francs : ") for x in
                          controles_club.coups_francs(xml_path, [m.group(1)])]
            infos_cartes["verif_alertes"] = reste
    except Exception as e_:
        infos_cartes["alertes"].append(f"Localisation des erreurs impossible : {e_}")
    # garde-fous : action sans joueur coché (elle disparaît des totaux sans bruit), buteur affiché ≠ buteur tagué, base incohérente
    try:
        context["journee_resolue"] = match_info.get("journee_resolue")
        context["buts_pp"] = buts_pp
        gf = garde_fous.basic(context, raw_path, compo_path, xml_path, goals_db_path, seule)
    except Exception as e_:
        gf = [f"{garde_fous.COR}garde-fous non lancés ({type(e_).__name__} : {e_})"]
    infos_cartes["verif_erreurs"] += [g[len(garde_fous.COR):] for g in gf if g.startswith(garde_fous.COR)]
    infos_cartes["verif_alertes"] += [g for g in gf if not g.startswith(garde_fous.COR)]
    infos_cartes["nb_pages"] = nb_pages
    infos_cartes["verif_erreurs"] += [g[len(garde_fous.COR):] for g in infos_cartes.get("erreurs_legende", []) + infos_cartes.get("erreurs_json", []) if g.startswith(garde_fous.COR)]
    infos_cartes["verif_alertes"] += [g for g in infos_cartes.get("erreurs_legende", []) if not g.startswith(garde_fous.COR)]
    try:                                        # empreinte pour la vérification du PDF final
        import empreinte
        empreinte.ranger(output_pdf, {})
    except Exception as e_:
        infos_cartes["verif_erreurs"].append(f"empreinte du PDF non rangée ({e_}) : la vérification du PDF final ne pourra pas comparer")
    return output_pdf, alertes, infos_cartes


def inserer_pages(pdf_rapport, pdf_insert, apres):
    """Insère les pages de pdf_insert dans pdf_rapport après la page n° `apres`, mises au même format."""
    base, ins = PdfReader(pdf_rapport), PdfReader(pdf_insert)
    larg, haut = float(base.pages[0].mediabox.width), float(base.pages[0].mediabox.height)
    w = PdfWriter()

    def ajouter_insert():
        for q in ins.pages:
            # pypdf 7 : la page doit d'abord appartenir au writer avant d'être redimensionnée
            w.add_page(q).scale_to(larg, haut)

    for i, p in enumerate(base.pages):
        if i == apres:
            ajouter_insert()
        w.add_page(p)
    if apres >= len(base.pages):
        ajouter_insert()
    with open(pdf_rapport, "wb") as f:
        w.write(f)


if __name__ == "__main__":
    match_info = {
        "saison": "Saison 2025 / 2026", "journee": "Journée 1",
        "prochaine_journee_numero": "J2",
        "prochaine_journee_affiche": "MONTPELLIER - TOULON",
    }
    try:
        out, alertes, _ = render("LAVAL_-_NICE.xlsx", "Compo_D1_.xlsx", match_info, "Rapport_LAVAL_NICE.pdf",
                     goals_db_path="But_D1_26_27.xlsx", journee_num=1)
        print("PDF généré :", out)
        if not alertes:
            print("Aucune incohérence détectée.")
    except GoalsDbError as e:
        print("ERREUR base buteurs :", e)
