"""
Rapport club (A4 portrait) : rapport complet centré sur le club tagué, aux couleurs du club.

Données : la feuille brute Nacsport seule suffit (les joueurs du club en colonnes, l'adversaire
lu dans la colonne Total). La compo du club donne les gardiens et les numéros.
Les stats de l'adversaire viennent des totaux ; celles du club, de ses joueurs.
"""
import os
import re
import jinja2
from weasyprint import HTML

import parse_match as PM
import logos
import power_play

ICI = os.path.dirname(os.path.abspath(__file__))
GABARIT = os.path.join(ICI, "club_v2", "base.html.j2")   # mise en page du canevas validé

# couleurs des clubs (fiches clubs du site D1) : (principale, secondaire)
COULEURS = {"ACASA": ("#2E9E48", "#F2C230"), "ARTISTES": ("#3A9AD9", "#111111"), "AVION": ("#111111", "#8C8C8C"),
            "GARGES": ("#E2261B", "#FFFFFF"), "GOAL": ("#B8975A", "#111111"), "LAVAL": ("#E8641E", "#FFFFFF"),
            "MTP": ("#C2185B", "#FFFFFF"), "NANTES": ("#1B2A4A", "#E4B43C"), "NICE": ("#111111", "#C9A227"),
            "SPORTING": ("#0B6B53", "#FFFFFF"), "TOULON": ("#8B1E24", "#111111"), "TOULOUSE": ("#E03C3C", "#FFFFFF"),
            "FRANCE": ("#2F5FD0", "#111111")}


def _clair(h):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.299 * r + 0.587 * g + 0.114 * b > 150


def couleurs(club, choix=None):
    """(couleur principale, couleur sombre) du rapport. La 2e sert au texte et aux aplats sombres :
    si la couleur secondaire du club est claire (blanc, jaune), on garde l'encre noire."""
    alias = {"NMF": "NANTES", "UJS": "TOULOUSE", "SCP": "SPORTING", "SPORTING PARIS": "SPORTING", "PARIS ACASA": "ACASA"}
    c1, c2 = choix or COULEURS.get(club, COULEURS.get(alias.get(str(club).upper(), ""), ("#2F5FD0", "#111111")))
    return c1, (c2 if not _clair(c2) else "#111111")
NOMS_LONGS = {"ARTISTES": "Artistes Futsal", "MTP": "Montpellier", "NMF": "Nantes", "UJS": "Toulouse",
              "SCP": "Sporting Paris", "GOAL": "Goal FC", "ACASA": "Paris Acasa", "LAVAL": "Laval", "NICE": "Nice", "TOULON": "Toulon", "GARGES": "Garges", "AVION": "Avion", "NANTES": "Nantes", "TOULOUSE": "Toulouse", "SPORTING": "Sporting Paris", "FRANCE": "France"}


def aussi_gardien(g):
    """Actions du gardien qui comptent dans les totaux de l'équipe sans avoir de ligne au tableau : « 1 tir (1 cadré) »."""
    s = lambda n: "s" if n > 1 else ""
    d_g, d_t = g["doff"][0] + g["ddef"][0], g["doff"][1] + g["ddef"][1]
    out = []
    if g["buts_m"]:
        out.append(f"{g['buts_m']} but{s(g['buts_m'])} marqué{s(g['buts_m'])}")
    if g["tirs"]:
        out.append(f"{g['tirs']} tir{s(g['tirs'])} ({g['cadres']} cadré{s(g['cadres'])})")
    if d_t:
        out.append(f"{d_g}/{d_t} duel{s(d_t)} gagné{s(d_g)}")
    if g["fs"]:
        out.append(f"{g['fs']} faute{s(g['fs'])} subie{s(g['fs'])}")
    if g["fc"]:
        out.append(f"{g['fc']} faute{s(g['fc'])} commise{s(g['fc'])}")
    return ", ".join(out)


def _t(ri, cat, eq):
    return PM.get_total(ri, cat, eq)


def stats_equipe(ri, eq, adv):
    """Stats collectives d'une équipe lues dans les totaux (mêmes règles que le rapport D1)."""
    buts = _t(ri, "But", eq)
    cadres = _t(ri, "Tir Cadré", eq) + buts
    hc = _t(ri, "Tir HC", eq) + _t(ri, "Poteau", eq)
    contres = _t(ri, "Tir Contré", eq)
    d_off_g, d_off_p = _t(ri, "Duel Gagné OFF", eq), _t(ri, "Duel Perdu OFF", eq)
    d_def_g, d_def_p = _t(ri, "Duel Perdu OFF", adv), _t(ri, "Duel Gagné OFF", adv)
    s = dict(
        buts=buts, tirs=cadres + hc + contres, cadres=cadres, hc=hc, contres=contres,
        pertes=_t(ri, "Perte de balle", eq) + _t(ri, "Ballon Rendu", eq) + _t(ri, "Récupération", adv),
        passes_loupees=_t(ri, "Passe Loupée", eq) + _t(ri, "Interception", adv),
        recup=_t(ri, "Récupération", eq), inter=_t(ri, "Interception", eq),
        duels_g=d_off_g + d_def_g, duels_t=d_off_g + d_off_p + d_def_g + d_def_p,
        duels_off=(d_off_g, d_off_g + d_off_p), duels_def=(d_def_g, d_def_g + d_def_p),
        fautes_subies=_t(ri, "Faute Subie", eq), fautes_commises=_t(ri, "Faute Subie", adv),
        att_121=_t(ri, "ATT 1-2-1", eq), att_40=_t(ri, "ATT 4-0", eq), att_autre=_t(ri, "ATT", eq),
        trans=_t(ri, "Trans OFF", eq), touche_off=_t(ri, "Touche OFF", eq), touche_def=_t(ri, "Touche DEF", eq),
        corners=_t(ri, "Corner", eq), coups_francs=_t(ri, "Coup Franc", eq),
        passes_dec=_t(ri, "Passe Désicive", eq) + _t(ri, "Passe Décisive", eq),
        relances=(_t(ri, "Relance Facile Réussi", eq), _t(ri, "Relance Difficile Réussi", eq),
                  _t(ri, "Relance Difficile Loupée", eq)),
    )
    s["pct_cadres"] = round(s["cadres"] / s["tirs"] * 100) if s["tirs"] else 0
    s["pct_duels"] = round(s["duels_g"] / s["duels_t"] * 100) if s["duels_t"] else 0
    s["possessions"] = s["att_121"] + s["att_40"] + s["att_autre"] + s["trans"] + s["touche_off"] + \
        s["touche_def"] + s["corners"] + s["coups_francs"]
    s["att_placees"] = s["att_121"] + s["att_40"] + s["att_autre"]
    s["cpa"] = s["corners"] + s["coups_francs"] + s["touche_off"]
    return s


def generer(raw_path, compo_path, club, sortie_pdf, journee="", competition="D1 Futsal", saison="2026-2027",
            date="", goals_db_path=None, journee_num=None, xml_path=None, sortie_html=None, tdj=None,
            passes_db_path=None, couleurs_club=None, sections=None, profils=None, bilan_perso=None):
    """tdj : temps de jeu au format commun (tdj.depuis_appli / tdj.depuis_nacsport), ou None.
    bilan_perso : (ce qui a marché, là où ça a péché) écrits dans l'appli, listes de {"n": chiffre, "texte": …} ;
    remplace le bilan automatique de la page 2."""
    header, rows = PM.load_raw(raw_path)
    ps, ts, _, _ = PM.compute(raw_path, compo_path)
    equipes = list(ts)
    if club not in equipes:
        raise ValueError(f"{club} absent de la feuille brute (équipes lues : {equipes})")
    adv = next(e for e in equipes if e != club)
    ri = PM.build_row_index(rows, equipes)
    A, B = stats_equipe(ri, club, adv), stats_equipe(ri, adv, club)

    joueurs, gardiens = [], []
    for s in ps.values():
        if s["equipe"] != club:
            continue
        if s["gardien"]:
            rel_tot = s["relance_facile"] + s["relance_diff_ok"] + s["relance_diff_ko"]
            gardiens.append(dict(
                nom=s["nom"], arrets=s["arrets"], subis=s["tirs_cadres_subis"], buts=s["buts_subis"],
                pct=round(s["arrets"] / s["tirs_cadres_subis"] * 100) if s["tirs_cadres_subis"] else 0,
                rel_ok=s["relance_facile"] + s["relance_diff_ok"], rel_tot=rel_tot,
                rel_pct=round((s["relance_facile"] + s["relance_diff_ok"]) / rel_tot * 100) if rel_tot else 0,
                rel_fac=s["relance_facile"], rel_dok=s["relance_diff_ok"],
                rel_dtot=s["relance_diff_ok"] + s["relance_diff_ko"],
                pl_jeu=max(0, s["passe_loupee"] - s["relance_diff_ko"]), pertes=s["perte_balle"],
                inter=s["interception"], recup=s["recuperation"], buts_pp=0,
                # le gardien peut aussi tirer, disputer un duel, faire ou subir une faute : compté dans les totaux de l'équipe
                buts_m=s["buts"], tirs=s["tirs"], cadres=s["tirs_cadres"], hc=s["tirs_hc"], contres=s["tirs_contres"],
                doff=(s["duel_off_gagne"], s["duel_off_gagne"] + s["duel_off_perdu"]),
                ddef=(s["duel_def_gagne"], s["duel_def_gagne"] + s["duel_def_perdu"]),
                fs=s["faute_subie"], fc=s["faute_commise"]))
            gardiens[-1]["aussi"] = aussi_gardien(gardiens[-1])
            continue
        if sum(s[k] for k in ("tirs", "perte_balle", "recuperation", "interception", "passe_loupee",
                              "duel_off_gagne", "duel_off_perdu", "duel_def_gagne", "duel_def_perdu", "passe_decisive",
                              "faute_subie", "faute_commise")) == 0:
            continue   # joueur sans aucune action taguée
        joueurs.append(dict(
            nom=s["nom"], buts=s["buts"], buts_m=s["buts"], tirs=s["tirs"], cadres=s["tirs_cadres"],
            pct=round(s["tirs_cadres"] / s["tirs"] * 100) if s["tirs"] else None,
            pertes=s["perte_balle"], pl=s["passe_loupee"], recup=s["recuperation"], inter=s["interception"],
            doff=(s["duel_off_gagne"], s["duel_off_gagne"] + s["duel_off_perdu"]),
            ddef=(s["duel_def_gagne"], s["duel_def_gagne"] + s["duel_def_perdu"]),
            fs=s["faute_subie"], fc=s["faute_commise"], pd=s["passe_decisive"],
            hc=s["tirs_hc"], contres=s["tirs_contres"]))
    joueurs.sort(key=lambda j: (-j["buts"], -j["tirs"], j["nom"]))
    # numéros de maillot (compo)
    nums = {p["nom"]: p.get("numero") for p in PM.load_compo(compo_path).get(club, [])}
    for j_ in joueurs + gardiens:
        j_["num"] = nums.get(j_["nom"], "")
    # meilleure valeur de chaque colonne, surlignée dans le tableau
    top = {k: max((j[k] for j in joueurs), default=0) for k in ("buts", "tirs", "cadres", "recup", "inter")}

    # buts : minute, buteur et origine depuis la base buteurs (sinon pas de page buts)
    buts_club, buts_adv = [], []
    j = journee_num
    if goals_db_path:
        j = PM.resolve_journee(goals_db_path, club, adv, journee_num)
        dom, ext = PM.get_home_away(goals_db_path, club, adv, j)
        compo = PM.load_compo(compo_path)
        # adversaire non tagué : son buteur garde le nom de la base, sans le chercher dans une compo
        noms = {t: [{"nom": p["nom"], "alias": p.get("alias")} for p in compo.get(t, [])] for t in (dom, ext)}
        # club analysé sans aucun bouton joueur (rapport « au plus simple », stats collectives) : ses buteurs gardent
        # aussi le nom de la base, sans les chercher dans la compo
        tete_, _ = PM.load_raw(raw_path)
        nums_ = {(p["numero"], p["nom"]) for p in compo.get(club, [])}
        club_sans_joueurs = not any(m and (int(m.group(1)), m.group(2).strip().upper()) in nums_
                                    for h in tete_[1:] for m in [PM.HEADER_RE.match(str(h or ""))])
        b_dom, b_ext = PM.load_goals_for_match(goals_db_path, dom, ext, j, noms,
                                               souples=[adv] + ([club] if club_sans_joueurs else []))
        buts_club, buts_adv = (b_dom, b_ext) if dom == club else (b_ext, b_dom)
        if passes_db_path:
            noms_compo = {t: [{"nom": p["nom"], "alias": p.get("alias")} for p in compo.get(t, [])] for t in (club, adv)}
            for t, liste in ((club, buts_club), (adv, buts_adv)):
                pas = passeurs(passes_db_path, t, j, noms_compo[t])
                for b in liste:
                    b["passeur"] = pas.get(_minute(b.get("minute")))
        if not journee:
            journee = j if isinstance(j, str) else f"Journée {j}"
    for b in buts_club + buts_adv:
        b["origine"] = (b.get("origine") or "").strip().capitalize() or "Non renseignée"
    origines = {}
    for b in buts_club:
        origines[b["origine"]] = origines.get(b["origine"], 0) + 1
    origines_adv = {}
    for b in buts_adv:
        origines_adv[b["origine"]] = origines_adv.get(b["origine"], 0) + 1

    # temps passé avec le ballon (XML : tags de possession et « Sortie de Jeu »)
    poss = None
    if xml_path:
        import possession
        p_ = possession.calculer(xml_path, [club, adv])
        if p_:
            poss = dict(A=p_["equipes"][club], B=p_["equipes"][adv], effectif=round(p_["effectif"] / 60), mt=p_.get("mt", True),
                        alertes=p_["alertes"])

    tdj_ctx = contexte_tdj(tdj) if tdj else None

    res = "VICTOIRE" if A["buts"] > B["buts"] else ("DÉFAITE" if A["buts"] < B["buts"] else "MATCH NUL")
    c1, c2 = couleurs(club, couleurs_club)
    ctx = dict(club=club, adv=adv, club_long=NOMS_LONGS.get(club, club.title()), adv_long=NOMS_LONGS.get(adv, adv.title()),
               A=A, B=B, joueurs=joueurs, gardiens=gardiens, top=top, resultat=res, c1=c1, c2=c2,
               logo_club=logos.uri(club), logo_adv=logos.uri(adv), journee=journee, competition=competition,
               saison=saison, date=date, buts_club=buts_club, buts_adv=buts_adv, origines=origines,
               origines_adv=origines_adv, poss=poss, tdj=tdj_ctx, journee_num=j)
    # mise en page club_v2 : celle du canevas ARTISTES - MTP validé et envoyé au coach (déc. 2026).
    # sections cochées dans l'appli (None = tout) : couverture, essentiel, buts, tirs_duels, possession,
    # temps_jeu, joueurs. Les pages retirées disparaissent, la numérotation se resserre.
    env = jinja2.Environment(loader=jinja2.FileSystemLoader([os.path.join(ICI, "club_v2"), os.path.join(ICI, "nc_v2")]))
    ctx["profils"] = profils or {}
    ctx["encaisses_pp"] = power_play.buts_encaisses(xml_path, PM.load_compo(compo_path), [club, adv])[club]
    x2 = contexte_v2(ctx, xml_path, tdj)
    ctx["bilan_auto"] = (x2["bilan_plus"], x2["bilan_moins"])   # proposé dans l'appli, modifiable
    if bilan_perso is not None:
        x2["bilan_plus"], x2["bilan_moins"] = bilan_perso
    ctx["occ"] = x2["occ"]                       # gardé pour les contrôles de l'appli
    ctx["zones"], ctx["zones_adv"] = x2["zones"], x2["zones_adv"]
    ctx["buts_chrono"], ctx["fiches_joueurs"] = x2["buts_chrono"], x2["fiches_joueurs"]   # relus par garde_fous
    # pages communes avec la NC (même calcul, même mise en page) : possessions par type, enchaînements,
    # tranches de 5 min, temps forts, gardiens. Minutes : repères du chrono s'il y en a, sinon temps effectif.
    x2["rendement"] = x2["mom"] = x2["tranches"] = x2["gk"] = None
    if xml_path:
        import pages_communes as PC
        ori_adv = [dict(lib=k, n=v) for k, v in sorted((origines_adv or {}).items(), key=lambda kv: (-kv[1], kv[0]))]
        buts_pc = [dict(pour=b["pour"], minute=b["minute"]) for b in x2["buts_chrono"]]
        try:
            garde = {k: x2.get(k) for k in ("zones", "zones_adv")}      # le club a sa propre page des zones (par joueur)
            x2.update(PC.contexte(xml_path, club, adv, A, B, buts_pc, len(ctx.get("encaisses_pp") or []),
                                  minute=PC.minute_chrono(xml_path), ori_adv=ori_adv,
                                  club_long=ctx["club_long"], adv_long=ctx["adv_long"]))
            x2.update(garde)
            x2["zones_nc"] = None
            ctx["pages_communes"] = {k: x2[k] for k in ("rendement", "ench", "tranches", "mom", "gk")}   # relu par les contrôles
            ctx["controles_pc"] = PC.controler(dict(x2, A=A, B=B))
        except Exception as e:
            ctx["controles_pc"] = [f"À corriger : pages communes non ajoutées ({type(e).__name__} : {e})"]
    # Ajustement automatique : si un bloc sort du cadre, il passe sur une page suivante ; sinon on resserre les lignes.
    vois = lambda k: sections is None or k in sections
    for _ in range(6):
        html = env.get_template("base.html.j2").render(**{**ctx, **x2}, vois=vois)
        doc = HTML(string=html, base_url=ICI).render()
        trop = debordements(doc)
        if not trop:
            break
        pages = {t for _, t in trop}
        if "P02b" in pages and x2.get("bilan_fs", 12) > 10:      # bilan écrit à la main trop long : plus petit
            x2["bilan_fs"] = x2.get("bilan_fs", 12) - 1
            continue
        if "P07" in pages and not x2["p7_suite"]:
            x2["p7_suite"] = True
        elif "P03" in pages and not x2["p3_suite"]:
            x2["p3_suite"] = True
        elif "P07" in pages and x2["pad_pl"] > 3:
            x2["pad_pl"] -= 1
            x2["y_note_pl"] = round(180 + 48 + len(ctx["joueurs"]) * (2 * x2["pad_pl"] + 21.4))
        elif "P06" in pages and x2["pad_tdj"] > 3:
            nj = len((ctx.get("tdj") or {}).get("joueurs") or [])
            x2["pad_tdj"] -= 2
            x2["y_legende_tdj"] = 180 + 34 + nj * (2 * x2["pad_tdj"] + 33) + 28
        else:
            break
    ctx["debordements"] = trop
    doc.write_pdf(sortie_pdf)
    if sortie_html:
        with open(sortie_html, "w", encoding="utf-8") as f:
            f.write(version_modifiable(html, f"Rapport {club} - {adv}"))
    return ctx


def _vid(t):
    """Temps vidéo comme la timeline Nacsport (1:17:17 au-delà d'une heure)."""
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def _minute(m):
    try:
        return int(str(m).replace("'", "").strip())
    except ValueError:
        return None


def passeurs(passes_db_path, equipe, journee, noms_compo):
    """{minute: passeur} pour les buts de `equipe` à cette journée, lus dans l'onglet du club de la base
    passes décisives (PasseD). « x » = but sans passeur. Nom affiché : celui de la compo s'il est
    contenu dans le nom complet, sinon le nom complet sans le prénom."""
    import openpyxl, re
    wb = PM.charger_classeur(passes_db_path)
    onglet = next((s for s in wb.sheetnames if s.strip().upper() == equipe.upper()), None)
    if onglet is None:
        return {}
    rows = list(wb[onglet].iter_rows(values_only=True))
    tete = [str(h).strip() if h else "" for h in rows[0]]
    col = {h: i for i, h in enumerate(tete)}
    out = {}
    for r in rows[1:]:
        if not r or str(r[col["journee"]]).strip() != str(journee).strip():
            continue
        nom = str(r[col["joueur"]] or "").strip().upper()
        mn = _minute(r[col["minute"]])
        if mn is None:
            continue
        if not nom or nom == "X":
            out[mn] = None
            continue
        # même correspondance que pour les buteurs (nom ou alias de la compo) : un joueur garde un seul nom
        # dans tout le rapport (PEDRO OLIVEIRA MARTINS = COELHO, alias PEDRO, en buteur comme en passeur)
        joueurs = [c if isinstance(c, dict) else {"nom": c, "alias": None} for c in noms_compo]
        court = PM.match_scorer_name(nom, joueurs) or next((c["nom"] for c in sorted(joueurs, key=lambda c: len(c["nom"]), reverse=True)
                                                             if re.search(r"\b" + re.escape(c["nom"]) + r"\b", nom)), None)
        out[mn] = court or (nom.split(" ", 1)[1] if " " in nom else nom)
    return out


def contexte_tdj(tdj):
    """Lignes de la page temps de jeu : triées par total, barres sur 40 min. Même rendu pour les deux sources."""
    import tdj as T
    lignes = []
    for j in sorted(tdj["joueurs"], key=lambda j: -j["total"]):
        if j["total"] <= 0:
            continue
        lignes.append(dict(num=j["num"], nom=j["nom"], gardien=j["gardien"], entrees=j.get("entrees") or "-",
                           t1=T.mmss(j["mt1"]), t2=T.mmss(j["mt2"]), tt=T.mmss(j["total"]),
                           p1=round(j["mt1"] / 24, 2), p2=round(j["mt2"] / 24, 2)))
    pp = ""
    c = tdj.get("controles") or {}
    if c.get("power_play"):
        pp = " et ".join(f"{T.mmss(v)} en {m}{'re' if m == 1 else 'e'} MT" for m, v in c["power_play"].items() if v >= 1)
    return dict(joueurs=lignes, source=tdj["source"], precision=tdj["precision"], pp=pp,
                avec_entrees=any(j.get("entrees") for j in tdj["joueurs"]))


# Version modifiable : on ouvre le fichier dans Chrome, on clique sur un texte pour le changer,
# puis « Enregistrer en PDF ». Les modifs restent dans le navigateur tant qu'on ne réinitialise pas.
OUTILS = """
<link href="https://fonts.googleapis.com/css2?family=Poppins:wght@400;600;700;800&display=swap" rel="stylesheet">
<style>
  @media screen{
    html{ background:#D9DDE2; }
    body{ padding:70px 0 40px; }
    .page{ margin:0 auto 24px; box-shadow:0 2px 14px rgba(0,0,0,.18); }
    [contenteditable]:focus{ outline:none; }
    [contenteditable] *:hover{ outline:1px dashed rgba(58,154,217,.6); }
  }
  *{ -webkit-print-color-adjust:exact; print-color-adjust:exact; }
  #outils{ position:fixed; top:0; left:0; right:0; z-index:9; background:#111; color:#fff; font:13px Poppins,sans-serif;
           display:flex; align-items:center; gap:12px; padding:12px 20px; }
  #outils b{ flex:1; font-weight:600; } #outils span{ color:#9AA; font-size:12px; }
  #outils button{ font:600 13px Poppins,sans-serif; border:0; padding:8px 16px; cursor:pointer; background:#3A9AD9; color:#fff; }
  #outils button.gris{ background:#444; }
  @media print{ #outils{ display:none; } body{ padding:0; } .page{ margin:0; box-shadow:none; } }
</style>
"""
BARRE = """
<div id="outils"><b>Clique sur un texte pour le modifier</b><span id="etat"></span>
  <button class="gris" onclick="reinit()">Revenir à l'original</button>
  <button onclick="window.print()">Enregistrer en PDF</button></div>
<script>
  var CLE = "rapport_club_" + document.title, zone = document.getElementById("rapport");
  try { var s = localStorage.getItem(CLE); if (s) { zone.innerHTML = s; document.getElementById("etat").textContent = "modifs reprises"; } } catch (e) {}
  zone.addEventListener("input", function () {
    try { localStorage.setItem(CLE, zone.innerHTML); document.getElementById("etat").textContent = "modifs gardées"; } catch (e) {}
  });
  function reinit() { if (confirm("Effacer tes modifs ?")) { try { localStorage.removeItem(CLE); } catch (e) {} location.reload(); } }
</script>
"""


def version_modifiable(html, titre):
    """HTML du rapport avec les textes modifiables et un bouton d'impression en PDF (A4, marges à 0)."""
    html = html.replace("<head>", f"<head><title>{titre}</title>", 1).replace("</head>", OUTILS + "</head>", 1)
    debut = html.index("<body")
    debut = html.index(">", debut) + 1
    fin = html.rindex("</body>")
    return (html[:debut] + '<div id="rapport" contenteditable="true" spellcheck="false">' + html[debut:fin]
            + "</div>" + BARRE + html[fin:])


if __name__ == "__main__":
    import sys
    generer(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], journee=sys.argv[5] if len(sys.argv) > 5 else "")


def donnees_site(ctx, tdj=None, journee_num=None, saison=""):
    """JSON du rapport club pour le site (rapport/club/Jxx_DOM-EXT_club.json). Mêmes chiffres que le PDF,
    le site les recontrôle (score et buteurs contre ses fichiers, sommes, duels, fautes, possession, temps de jeu)."""
    import json
    tl = lambda d: {k: (list(v) if isinstance(v, tuple) else v) for k, v in d.items()}
    poss = None
    if ctx.get("poss"):
        p = ctx["poss"]
        poss = {k: {c: p[k][c] for c in ("sec", "pct", "n", "pct_mt1", "pct_mt2")} for k in ("A", "B")}
    tj = None
    if tdj:
        tj = dict(source=tdj.get("source"), precision=tdj.get("precision"),
                  joueurs=[dict(numero=str(p.get("num") or ""), nom=p["nom"], gardien=bool(p.get("gardien")),
                                mt1=p["mt1"], mt2=p["mt2"], total=p["total"]) for p in tdj["joueurs"]])
    out = dict(version=1, type="club", competition=ctx.get("competition"), saison=saison,
               journee=journee_num, journee_label=ctx.get("journee"),
               club=ctx["club"], adv=ctx["adv"], club_long=ctx.get("club_long"), adv_long=ctx.get("adv_long"),
               score=[ctx["A"]["buts"], ctx["B"]["buts"]], A=tl(ctx["A"]), B=tl(ctx["B"]),
               joueurs=[tl(j) for j in ctx["joueurs"]], gardiens=[tl(g) for g in ctx["gardiens"]],
               buts_club=ctx.get("buts_club"), buts_adv=ctx.get("buts_adv"), possession=poss, temps_jeu=tj)
    return json.dumps(out, ensure_ascii=False, indent=1)


def ajouter_cartes(pdf_club, xml_path, ctx):
    """Niveau Premium : les cartes de terrain (positions du XML Nacsport) à la suite du rapport club,
    numérotées après la dernière page du rapport."""
    import tempfile
    import pymupdf
    import cartes
    doc = pymupdf.open(pdf_club)
    n = len(doc)
    tmp = os.path.join(tempfile.mkdtemp(), "cartes.pdf")
    res = cartes.generer(xml_path, [ctx["club"], ctx["adv"]], tmp, num_depart=n + 1)
    if res.get("erreurs"):
        raise ValueError("cartes : " + " ; ".join(res["erreurs"][:5]))
    doc.insert_pdf(pymupdf.open(tmp))
    ctx["pages_cartes"] = list(range(n + 1, len(doc) + 1))   # contrôlées à part (points = tableau)
    out = pdf_club + ".tmp"
    doc.save(out)
    doc.close()
    os.replace(out, pdf_club)
    return res


ORIGINES = {"attaque placée": "Sur attaque placée", "transition off": "Sur transition offensive",
            "attaque rapide": "Sur attaque rapide", "power play": "En power play", "corner": "Sur corner",
            "touche off": "Sur touche offensive", "trans off": "Sur transition offensive",
            "transition offensive": "Sur transition offensive", "touche def": "Sur touche défensive", "coup franc": "Sur coup franc",
            "penalty": "Sur penalty", "jet franc": "Sur jet franc", "csc": "Contre son camp"}


def _min_int(m):
    import re as _re
    x = _re.match(r"\s*(\d+)", str(m))
    return int(x.group(1)) if x else 0


def chrono_buts(ctx, xml_path=None, tdj=None):
    """Buts dans l'ordre : score après le but, origine en clair, et qui était sur le terrain
    (boutons joueurs du XML Nacsport : temps de jeu source Nacsport). Gardien absent + 5 joueurs = power play."""
    buts = sorted([dict(b, pour=True) for b in ctx.get("buts_club") or []] + [dict(b, pour=False) for b in ctx.get("buts_adv") or []],
                  key=lambda b: (_min_int(b["minute"]), b.get("ordre", 0)))   # même minute : ordre de la base
    # clips But du XML, par équipe et dans l'ordre (appariés aux buts de la base dans l'ordre)
    clips = {True: [], False: []}
    inst = []
    if xml_path:
        import pages_match
        inst = sorted(pages_match._instances(xml_path), key=lambda i: i["t"])
        for i in inst:
            c = i["code"].strip().upper()
            if c.startswith("BUT "):
                clips[c[4:].strip() == ctx["club"].upper()].append(i)
    gks = {g["nom"]: g.get("num") for g in ctx.get("gardiens") or []}
    roster = {ctx["club"]: [dict(nom=p["nom"], numero=int(p["num"]), gardien=p in (ctx.get("gardiens") or []))
                            for p in (ctx.get("joueurs") or []) + (ctx.get("gardiens") or [])
                            if str(p.get("num", "")).isdigit()]}
    suffixe = " " + ctx["club"].upper()
    # power play du club : ses tags portant le descripteur « Power Play » (le gardien est sorti)
    pp_club = [(i["t"], i["fin"]) for i in inst if i["code"].strip().upper().endswith(suffixe)
               and any(l[0].strip().lower() == "power play" for l in i["labels"])]

    def gk_coche(i):
        """Gardien du club coché sur un tag (« 1. MARTINS » ou « T_1.MARTINS »)."""
        out = []
        for lab, _ in i["labels"]:
            m = re.match(r"(?:T_)?\s*(\d+)\s*\.\s*(.+)$", lab.strip(), re.I)
            if m and m.group(2).strip().upper() in gks:
                out.append((m.group(2).strip().upper(), lab.strip().upper().startswith("T_")))
        return out

    k = {True: 0, False: 0}
    sa = sb = 0
    gk_tdj = next((j["nom"] for j in (tdj or {}).get("joueurs", []) if j.get("gardien") and j["total"] > 0), None)
    presences = (tdj or {}).get("presences") or {}
    alertes = []
    for b in buts:
        if b["pour"]:
            sa += 1
        else:
            sb += 1
        b["score"] = f"{sa}-{sb}"
        b["m"] = _min_int(b["minute"])
        o = str(b.get("origine") or "").strip().lower()
        b["origine_txt"] = ORIGINES.get(o, ("Sur " + o) if o and o != "non renseignée" else "")
        b["champ"], b["gardien"], b["source_gk"] = None, None, None
        liste = clips[b["pour"]]
        if liste and len(liste) == len([x for x in buts if x["pour"] == b["pour"]]):
            clip = liste[k[b["pour"]]]
            k[b["pour"]] += 1
            t = clip["t"]
            quand = f"but {'marqué' if b['pour'] else 'encaissé'} à la {b['minute']} ({_vid(t)} vidéo)"
            # 1. joueurs de champ sur le terrain : boutons joueurs (TDJ Nacsport), sinon cases T_ du clip But
            if presences:
                pres = [n for n, p in presences.items() if not p["gardien"] and any(a <= t - 0.5 <= z for a, z in p["iv"])]
                gk_iv = [n for n, p in presences.items() if p["gardien"] and any(a <= t - 0.5 <= z for a, z in p["iv"])]
            else:
                t_club = [pages_match._joueur_T(l[0], roster)[1] for l in clip["labels"] if l[0].strip().upper().startswith("T_")]
                t_club = [n for n in t_club if n]
                pres = [n for n in t_club if n not in gks] or None
                gk_iv = [n for n in t_club if n in gks]
            b["champ"] = pres
            # 2. power play du club : gardien sorti, le but ne compte pas pour lui
            coches = gk_coche(clip)
            if b["pour"]:
                pp = o == "power play" or (pres is not None and len(pres) >= 5) or any(p - 3 <= t <= q + 3 for p, q in pp_club)
            else:                      # but encaissé : même détection que le rapport Basic
                pp = clip["id"] in {e_["id"] for e_ in ctx.get("encaisses_pp") or []}
            if pp:
                b["gardien"], b["source_gk"] = "Power play", "power play"
                if coches and any(c[1] for c in coches):
                    alertes.append(f"À vérifier : {quand} : power play du club mais gardien {coches[0][0]} coché T_ sur le clip "
                                   "(décoche-le s'il était sorti, ou retire le power play)")
                if b["pour"] and o != "power play" and b["origine_txt"]:
                    b["origine_txt"] += ", en power play"
            else:
                # 3. gardien dans le but, de la source la plus sûre à la moins sûre
                cands = []
                if gk_iv:
                    cands.append((gk_iv[0], "boutons joueurs" if presences else "case T_ du clip But"))
                if not b["pour"] and coches:
                    cands.append((coches[0][0], "gardien coché sur le but encaissé"))
                avant = [i for i in inst if i["t"] <= t and i is not clip and gk_coche(i)]
                apres = [i for i in inst if i["t"] > t and gk_coche(i)]
                dernier = avant[-1] if avant else (apres[0] if apres else None)
                if dernier:
                    cands.append((gk_coche(dernier)[0][0], f"dernière action d'un gardien avant le but ({_vid(dernier['t'])} vidéo)"))
                if len(gks) == 1:
                    cands.append((next(iter(gks)), "seul gardien du match"))
                elif gk_tdj:
                    cands.append((gk_tdj, "gardien du temps de jeu"))
                if cands:
                    b["gardien"], b["source_gk"] = cands[0]
                    autres = {n for n, _ in cands[1:2]} - {cands[0][0]}
                    if autres:
                        alertes.append(f"À vérifier : {quand} : {cands[0][0]} dans le but d'après {cands[0][1]}, mais "
                                       f"{cands[1][0]} d'après {cands[1][1]}. Coche T_{cands[0][0]} ou T_{cands[1][0]} "
                                       "sur le clip But pour trancher")
        # frise : position sur 680 px, étiquette au-dessus (but marqué) ou en dessous (but encaissé)
        x = b["m"] / 40 * 680
        b["fx"] = round(x - 7)
        b["lw"] = max(44, round(len(f"{b['minute']} {b['joueur']}") * 6.4) + 8)   # largeur de l'étiquette
        b["flx"] = round(min(max(x - b["lw"] / 2, -8), 688 - b["lw"]))   # reste dans les marges de la page
    # étiquettes qui se chevauchent : on les étage sur plusieurs lignes (la 1re ligne colle à l'axe)
    for pour in (True, False):
        lignes = []                      # intervalles déjà pris sur chaque ligne
        for b in sorted([b for b in buts if b["pour"] == pour], key=lambda b: b["m"]):
            a_, z_ = b["flx"] - 6, b["flx"] + b["lw"] + 6
            r = next((i for i, L in enumerate(lignes) if all(z_ <= p or a_ >= q for p, q in L)), len(lignes))
            if r == len(lignes):
                lignes.append([])
            lignes[r].append((a_, z_))
            b["fr"] = r
    ctx["alertes_gardien_buts"] = alertes
    return buts


def contexte_occasions(ctx, xml_path, tdj=None):
    """Bloc « Occasions : qui crée, qui finit » (bouton Nacsport Occasions, 2 descripteurs joueurs)."""
    import occasions as O
    noms = [j["nom"] for j in ctx["joueurs"]] + [g["nom"] for g in ctx["gardiens"]]
    r = O.lire(xml_path, ctx["club"], noms)
    if not r["n"]:
        return r
    O.par_10_min(r, tdj)
    r["lecture"] = O.lecture(r)
    r["duos"] = [d for d in r["duos"] if d["n"] >= 2][:5]
    r["max_total"] = max(j["total"] for j in r["joueurs"])
    r["p10"] = any(j.get("p10") is not None for j in r["joueurs"])
    nj = len(r["joueurs"])
    r["pad"] = 6 if nj <= 10 else max(3, 6 - (nj - 10))
    return r


def pages_joueurs(ctx, x):
    """Une page par joueur (et par gardien) : photo, nom, numéro, ses stats détaillées et sa part dans l'équipe."""
    prof = ctx.get("profils") or {}
    tj = {p["nom"]: p for p in (ctx.get("tdj") or {}).get("joueurs", [])}
    occ_n = (x.get("occ") or {}).get("n", 0)
    occ = {j["nom"]: j for j in ((x.get("occ") or {}).get("joueurs") or [])} if occ_n else {}
    # passes décisives : base passeurs si elle a servi, sinon le tag Nacsport
    pd_base = None
    if any("passeur" in b for b in ctx.get("buts_club") or []):
        pd_base = {}
        for b in ctx["buts_club"]:
            if b.get("passeur"):
                pd_base[b["passeur"]] = pd_base.get(b["passeur"], 0) + 1
    tous = ctx["joueurs"]

    def ligne(lib, v, total, sur=None):
        val = f"{v}/{sur}" if sur is not None else str(v)
        return dict(lib=lib, val=val, w=round(100 * v / total, 1) if total else 0,
                    part=f"{round(100 * v / total)} % de l'équipe" if total else "-")

    def tot(cle, i=None):
        return sum((k[cle][i] if i is not None else (k.get(cle) or 0)) for k in tous)

    def entete(nom, num):
        p = prof.get(nom, {})
        infos = [v for v in (p.get("poste"), (f"pied {str(p['pied']).lower()}" if p.get("pied") else None),
                             p.get("nationalite")) if v]
        return dict(nom=nom, num=num or "", nom_complet=p.get("nom_complet") or nom, infos=", ".join(infos),
                    prenom=p.get("prenom") or "", nom_famille=p.get("nom") or nom,
                    photo=p.get("photo"))

    def terrain(nom, gardien=False):
        """Temps de jeu (si TDJ) et buts marqués / encaissés sur le terrain (si connus pour tous les buts).
        Gardien : buts où il était dans le but (power play du club exclu : il est sorti)."""
        t = tj.get(nom) or {}
        connu = x.get("gardien_connu") if gardien else x.get("terrain_complet")
        if not t and not connu:
            return None
        if gardien:
            bm = [b for b in x.get("buts_chrono", []) if b.get("gardien") == nom]
        else:
            bm = [b for b in x.get("buts_chrono", []) if b.get("champ") and nom in b["champ"]]
        return dict(t1=t.get("t1"), t2=t.get("t2"), tt=t.get("tt"), pour=sum(b["pour"] for b in bm),
                    contre=sum(not b["pour"] for b in bm), connu=connu)

    def pl(n, mot):
        return mot + ("s" if n > 1 else "")

    pages = []
    for g in ctx.get("gardiens") or []:
        t = tj.get(g["nom"])
        f = entete(g["nom"], g.get("num"))
        f.update(gardien=True, terrain=terrain(g["nom"], gardien=True),
                 tuiles=[dict(v=f"{g['arrets']}/{g['subis']}", l="arrêts"), dict(v=f"{g['pct']} %", l="d'arrêts"),
                         dict(v=str(g["buts"]), l=pl(g["buts"], "but") + " " + pl(g["buts"], "encaissé")),
                         dict(v=t["tt"] if t else "-", l="temps de jeu")],
                 blocs=[("Dans le but", [dict(lib="Tirs cadrés subis", val=str(g["subis"])),
                                         dict(lib="Arrêts", val=str(g["arrets"])),
                                         dict(lib="Buts encaissés", val=str(g["buts"]))]),
                        ("Relances et ballon", [dict(lib="Relances réussies", val=f"{g['rel_ok']}/{g['rel_tot']}"),
                                                dict(lib="Relances faciles", val=str(g["rel_fac"])),
                                                dict(lib="Relances difficiles réussies", val=f"{g['rel_dok']}/{g['rel_dtot']}"),
                                                dict(lib="Passes loupées dans le jeu", val=str(g["pl_jeu"])),
                                                dict(lib="Pertes de balle", val=str(g["pertes"])),
                                                dict(lib="Interceptions", val=str(g["inter"])),
                                                dict(lib="Récupérations", val=str(g["recup"]))]
                         + ([dict(lib="Tirs", val=str(g["tirs"])), dict(lib="Tirs cadrés", val=str(g["cadres"]))] if g["tirs"] else [])
                         + ([dict(lib="Duels gagnés", val=f"{g['doff'][0] + g['ddef'][0]}/{g['doff'][1] + g['ddef'][1]}")]
                            if g["doff"][1] + g["ddef"][1] else [])
                         + ([dict(lib="Fautes subies", val=str(g["fs"]))] if g["fs"] else [])
                         + ([dict(lib="Fautes commises", val=str(g["fc"]))] if g["fc"] else []))])
        if g.get("buts_pp"):
            f["blocs"][0][1].append(dict(lib="Encaissés en power play, gardien sorti (non comptés)", val=str(g["buts_pp"])))
        pages.append(f)
    for j in sorted(tous, key=lambda k: (int(k["num"]) if str(k.get("num", "")).isdigit() else 999, k["nom"])):
        pd = pd_base.get(j["nom"], 0) if pd_base is not None else j.get("pd", 0)
        t = tj.get(j["nom"])
        f = entete(j["nom"], j.get("num"))
        attaque = [ligne("Tirs", j["tirs"], tot("tirs")), ligne("Tirs cadrés (buts compris)", j["cadres"], tot("cadres")),
                   ligne("Tirs hors cadre", j.get("hc", 0), tot("hc")), ligne("Tirs contrés", j.get("contres", 0), tot("contres")),
                   ligne("Duels offensifs gagnés", j["doff"][0], tot("doff", 0), sur=j["doff"][1]),
                   ligne("Fautes subies", j["fs"], tot("fs"))]
        if occ_n:
            o = occ.get(j["nom"], {})
            attaque += [ligne("Occasions créées", o.get("origine", 0), occ_n),
                        ligne("Occasions conclues", o.get("conclusion", 0), occ_n)]
        defense = [ligne("Récupérations", j["recup"], tot("recup")), ligne("Interceptions", j["inter"], tot("inter")),
                   ligne("Duels défensifs gagnés", j["ddef"][0], tot("ddef", 0), sur=j["ddef"][1]),
                   ligne("Pertes de balle", j["pertes"], tot("pertes")), ligne("Passes loupées", j["pl"], tot("pl")),
                   ligne("Fautes commises", j["fc"], tot("fc"))]
        f.update(gardien=False, terrain=terrain(j["nom"]),
                 tuiles=[dict(v=str(j["buts"]), l=pl(j["buts"], "but")),
                         dict(v=str(pd), l=pl(pd, "passe") + " " + pl(pd, "décisive")),
                         dict(v=f"{j['cadres']}/{j['tirs']}", l="tirs cadrés"),
                         dict(v=t["tt"] if t else "-", l="temps de jeu")],
                 attaque=attaque, defense=defense)
        pages.append(f)
    return pages


def contexte_v2(ctx, xml_path=None, tdj=None):
    """Valeurs calculées pour la mise en page club_v2 (canevas validé) : espacements selon le nombre de lignes,
    largeurs des barres, textes des points forts et faibles."""
    n_buts = max(len(ctx.get("buts_club") or []), len(ctx.get("buts_adv") or []), 1)
    x = dict(pad_couv=12 if n_buts <= 3 else (8 if n_buts <= 4 else 4))
    # 5 buts ou plus d'un côté : minute et nom plus petits, pour ne pas toucher le pied de page
    x["couv_min_fs"], x["couv_nom_fs"] = (24, 16) if n_buts >= 5 else (32, 19)
    if n_buts >= 5:
        x["pad_couv"] = 2
    A, B, poss = ctx["A"], ctx["B"], ctx.get("poss")

    def ligne(lib, a, b, fa="{}", fb="{}"):
        m = max(a, b) or 1
        return dict(lib=lib, a=fa.format(a), b=fb.format(b), wa=round(100 * a / m, 1), wb=round(100 * b / m, 1))
    pos = [ligne("Possession", poss["A"]["pct"], poss["B"]["pct"], "{} %", "{} %")] if poss else []
    x["ff_groupes"] = [
        dict(titre="Tirs", lignes=[ligne("Buts", A["buts"], B["buts"]), ligne("Tirs", A["tirs"], B["tirs"]),
                                   ligne("Tirs cadrés", A["cadres"], B["cadres"]), ligne("Tirs hors cadre", A["hc"], B["hc"]),
                                   ligne("Tirs contrés", A["contres"], B["contres"])]),
        dict(titre="Possession", lignes=pos + [ligne("Possessions", A["possessions"], B["possessions"])]),
        dict(titre="Duels et pertes", lignes=[ligne("Duels gagnés", A["duels_g"], B["duels_g"]),
                                              ligne("Pertes de balle", A["pertes"], B["pertes"]),
                                              ligne("Récupérations", A["recup"], B["recup"]),
                                              ligne("Passes loupées", A["passes_loupees"], B["passes_loupees"]),
                                              ligne("Interceptions", A["inter"], B["inter"])]),
        dict(titre="Discipline et coups de pied arrêtés",
             lignes=[ligne("Fautes commises", A["fautes_commises"], B["fautes_commises"]),
                     ligne("Coups francs", A["coups_francs"], B["coups_francs"]), ligne("Corners", A["corners"], B["corners"])]),
    ]
    x["pct_duels_a"] = round(100 * A["duels_g"] / A["duels_t"]) if A["duels_t"] else 0
    x["pct_duels_b"] = round(100 * B["duels_g"] / B["duels_t"]) if B["duels_t"] else 0
    types = [("Attaque placée 1-2-1", "att_121"), ("Attaque placée 4-0", "att_40"), ("Attaque placée (autre)", "att_autre"),
             ("Transition offensive", "trans"), ("Touche offensive", "touche_off"), ("Touche défensive", "touche_def"),
             ("Corner", "corners"), ("Coup franc", "coups_francs")]
    m = max([A[k] for _, k in types] + [B[k] for _, k in types] + [1])
    x["types_poss"] = [dict(lib=l, a=A[k], b=B[k], wa=round(100 * A[k] / m, 2), wb=round(100 * B[k] / m, 2)) for l, k in types]
    nj = len((ctx.get("tdj") or {}).get("joueurs") or [])
    x["pad_tdj"] = 13 if nj <= 10 else max(5, 13 - (nj - 10) * 2)
    x["y_legende_tdj"] = 180 + 34 + nj * (2 * x["pad_tdj"] + 33) + 28
    n = len(ctx.get("joueurs") or [])
    x["pad_pl"] = 9 if n <= 9 else max(4, 9 - (n - 9))
    x["y_note_pl"] = round(180 + 48 + n * (2 * x["pad_pl"] + 21.4))
    x["bilan_plus"], x["bilan_moins"] = bilan(ctx)
    x["buts_chrono"] = chrono_buts(ctx, xml_path, tdj)
    power_play.corriger(ctx.get("gardiens") or [], ctx.get("encaisses_pp") or [], "subis", "buts", "pct")
    x["occ"] = contexte_occasions(ctx, xml_path, tdj) if xml_path else None
    x["zones"] = x["zones_adv"] = None
    if xml_path:
        import zones as Z
        x["zones"] = Z.lire(xml_path, ctx["club"], ctx["adv"],
                            [j["nom"] for j in ctx["joueurs"]] + [g["nom"] for g in ctx["gardiens"]],
                            {j["nom"]: j.get("num", "") for j in ctx["joueurs"] + ctx["gardiens"]})
        x["zones_adv"] = Z.lire(xml_path, ctx["adv"], ctx["club"])
        if x["zones"]:
            x["zones"]["collectif"] = ctx["A"]["pertes"] + ctx["A"]["passes_loupees"]
    x["terrain_connu"] = any(b["champ"] for b in x["buts_chrono"])        # tableau des buts
    x["terrain_complet"] = bool(x["buts_chrono"]) and all(b["champ"] for b in x["buts_chrono"])   # fiches
    x["gardien_connu"] = all(b.get("gardien") for b in x["buts_chrono"]) and bool(x["buts_chrono"])
    x["fiches_joueurs"] = pages_joueurs(ctx, x)
    # page des buts : cartes compactes au-delà de 2 buts d'un côté, puis frise et tableau à la suite
    n = max(sum(b["pour"] for b in x["buts_chrono"]), sum(not b["pour"] for b in x["buts_chrono"]), 1)
    x["p3_compact"] = n > 2
    rh = 1 + max([b["fr"] for b in x["buts_chrono"] if b["pour"]] + [0])        # lignes d'étiquettes au-dessus
    rb = 1 + max([b["fr"] for b in x["buts_chrono"] if not b["pour"]] + [0])    # et en dessous
    h_frise = 38 + (rh - 1) * 36 + 58 + 26 + rb * 36 + 2 + 20
    # 5 buts ou plus d'un côté : cartes serrées, pour que la frise tienne sur la page
    x["p3_serre"] = n > 2 and 206 + n * 128 + 36 + h_frise > 1123 - 80
    h_carte = 104 if x["p3_serre"] else 128 if n > 2 else 160
    x["p3_y_frise"] = 206 + n * h_carte + 36
    x["p3_axe"] = (rh - 1) * 36 + 58                   # position de l'axe dans la frise
    x["p3_bas"] = x["p3_axe"] + 26                     # 1re ligne d'étiquettes sous l'axe
    x["p3_echelle"] = x["p3_bas"] + rb * 36 + 2        # 0', Mi-temps, 40' sous les étiquettes
    x["p3_y_terrain"] = x["p3_y_frise"] + 38 + x["p3_echelle"] + 40
    # tableau « sur le terrain » : ~38 px par but ; s'il dépasse le pied de page, il passe sur une page suivante
    x["p3_suite"] = x["p3_y_terrain"] + 36 + 34 + 40 * len(x["buts_chrono"]) > 1123 - 80
    # gardiens sous le tableau joueurs : 1 carte (~330 px), 2 cartes côte à côte (~330 px), sinon empilées
    ng = len(ctx.get("gardiens") or [])
    h_gk = 55 + (340 if ng <= 2 else 340 * ng) + 30 * any(g.get("aussi") or g.get("buts_pp") for g in ctx.get("gardiens") or [])
    x["p7_suite"] = bool(ng) and x["y_note_pl"] + 39 + h_gk > 1123 - 80
    return x


def debordements(doc):
    """Pages où du texte sort du cadre : [(page, repère data-p du modèle)].
    Texte sous le pied de page, ou page sans modèle (le contenu de la page d'avant a coulé dessus)."""
    from weasyprint.formatting_structure import boxes as BX
    out, prec = [], "?"
    for i, p in enumerate(doc.pages):
        limite = p.height - 20

        def walk(b, tag=None, bil=False):
            el = getattr(b, "element", None)
            if el is not None and el.get("data-p"):
                tag = el.get("data-p")
            if el is not None and "bilan-" in (el.get("class") or ""):
                bil = True
            if isinstance(b, BX.TextBox) and b.text.strip():
                yield tag, b.position_y + b.height, bil
            for c in getattr(b, "children", None) or []:
                yield from walk(c, tag, bil)
        textes = list(walk(p._page_box))
        tags = [t for t, _, _ in textes if t]
        if not tags:                                   # page en trop
            out.append((i + 1, prec))
            continue
        prec = max(set(tags), key=tags.count)
        if any(bas > limite for _, bas, _ in textes):
            out.append((i + 1, prec))
        elif any(bil and bas > p.height - 58 for _, bas, bil in textes):   # bilan qui touche le pied de page
            out.append((i + 1, "P02b"))
    return out


def bilan(ctx):
    """2 points forts et 2 points faibles du club, choisis sur les plus gros écarts avec l'adversaire.
    Textes de départ : modifiables dans la version HTML avant envoi."""
    A, B, adv = ctx["A"], ctx["B"], ctx.get("adv_long") or ctx["adv"]
    # (clé, libellé, plus haut = mieux)
    stats = [("tirs", "tir", "tirs", True), ("cadres", "tir cadré", "tirs cadrés", True), ("duels_g", "duel gagné", "duels gagnés", True),
             ("recup", "récupération", "récupérations", True), ("inter", "interception", "interceptions", True),
             ("possessions", "possession", "possessions", True), ("touche_off", "touche offensive", "touches offensives", True),
             ("corners", "corner", "corners", True), ("trans", "transition offensive", "transitions offensives", True),
             ("pertes", "perte de balle", "pertes de balle", False), ("passes_loupees", "passe loupée", "passes loupées", False),
             ("fautes_commises", "faute commise", "fautes commises", False)]
    cand = []
    for k, lib1, libn, haut in stats:
        a, b = A.get(k), B.get(k)
        lib = lib1 if (a or 0) <= 1 else libn
        if a is None or b is None or max(a, b) < 4:
            continue
        ecart = (a - b) / max(a, b) * (1 if haut else -1)
        cand.append((ecart, dict(n=a, texte=f"{lib} contre {b}")))
    plus = [c for e, c in sorted(cand, key=lambda t: -t[0]) if e > 0.08][:2]
    moins = [c for e, c in sorted(cand, key=lambda t: t[0]) if e < -0.08][:2]
    # efficacité : plus de tirs mais pas plus de buts
    if A["tirs"] > B["tirs"] and A["buts"] <= B["buts"] and A["tirs"]:
        pct = round(100 * A["cadres"] / A["tirs"])
        moins = [dict(n=A["buts"], texte=f"but{'s' if A['buts'] > 1 else ''} pour {A['tirs']} tirs, {A['cadres']} cadrés ({pct} %). "
                                       f"{adv} en marque {'autant' if A['buts'] == B['buts'] else 'plus'} avec {B['tirs']} tirs.")] + moins[:1]
    return plus, moins
