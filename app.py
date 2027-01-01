"""
Interface Streamlit pour générer le rapport de match D1 Futsal automatiquement.
Upload : feuille de stats brute (xlsx) + compo (xlsx) + base des buteurs (xlsx) -> PDF direct.
Optionnel : export XML Nacsport (positions) -> 4 pages de cartes de terrain ajoutées au rapport.
"""
import io
import zipfile
import shutil
import tempfile

import collectif
import hashlib
import os
import time
import importlib
import streamlit as st
# Recharge les modules du générateur à chaque exécution : après un push, Streamlit peut garder
# l'ancienne version en mémoire (erreur « unexpected keyword argument ») tant qu'on ne fait pas Reboot.
import fichiers, nacsport_xml, logos, cartes, temps_jeu, tdj, controles_club, possession, pages_match, lecture_site, verification, parse_match, export_site, render_report, story, rapport_club, garde_fous, power_play
for _m in (fichiers, nacsport_xml, logos, cartes, temps_jeu, tdj, controles_club, possession, pages_match, lecture_site, verification, parse_match, power_play, garde_fous, export_site,
           render_report, story, rapport_club):
    importlib.reload(_m)
from parse_match import CompoError
from render_report import render, GoalsDbError, nom_fichier

st.set_page_config(page_title="Rapport de match", page_icon="🥅", layout="wide")
st.title("Rapport de match")
st.caption("Dépose les fichiers, choisis le rapport, génère. Rien n'est mis en ligne d'ici : "
           "le site D1 ne reçoit un rapport que si tu le déposes toi-même.")

# ------------------------------------------------------------------ 1. fichiers
st.subheader("1. Les fichiers du match")
deposes = st.file_uploader("Glisse tous les fichiers d'un coup : feuille brute, compo, buteurs, passes, temps de jeu, XML. "
                           "Chacun est reconnu tout seul.", type=["xlsx", "xml"], accept_multiple_files=True)
F, inconnus, doublons = fichiers.trier(deposes)
# compo, buteurs, passes : pris à jour sur le dépôt du site (lecture seule) s'ils ne sont pas déposés
try:
    jeton = st.secrets.get("github_token")
except Exception:          # pas de secrets.toml : on dépose les bases à la main
    jeton = None
@st.cache_data(ttl=3600, show_spinner=False)
def _photo_site(j, fichier):
    return fichiers.photo_site(j, fichier)


@st.cache_data(ttl=120, show_spinner=False)
def _bases_site(j):
    return {r: (f.name, f.data) for r, f in fichiers.depuis_site(j).items()}


if jeton and any(r not in F for r in fichiers.DEPOT_SITE):
    # relu sur GitHub toutes les 2 min au plus ; le bouton force la relecture juste après un Push
    if st.button("Recharger compo, buteurs, passes et fiches depuis le site (après un Push)"):
        _bases_site.clear()
    for r, (n, d) in _bases_site(jeton).items():
        F.setdefault(r, fichiers.Fichier(n, d, "site D1"))
lignes = []
for r, (lib, oblig) in fichiers.ROLES.items():
    f = F.get(r)
    etat = (f"✅ {f.name}" + (" (lu sur le site D1, dernière version poussée)" if f.source == "site D1" else "")
            + (" (sans positions : pas de cartes)" if r == "xml" and not f.positions else "")) if f else ("❌ manquant" if oblig else "facultatif")
    lignes.append({"Fichier": lib + (" *" if oblig else ""), "Reconnu": etat})
st.dataframe(lignes, hide_index=True, use_container_width=True)
for n in inconnus:
    st.warning(f"{n} : fichier non reconnu, ignoré.")
for n in doublons:
    st.warning(f"Deux fichiers pour le même rôle : {n}. Le premier est gardé.")
raw_file, compo_file, goals_file = F.get("brute"), F.get("compo"), F.get("buteurs")
passes_file, tj_file, xml_file = F.get("passes"), F.get("temps_jeu"), F.get("xml")
equipes_match = fichiers.equipes(F)
if equipes_match:
    st.success(f"Match détecté : {' - '.join(equipes_match)}")
elif raw_file or compo_file:
    st.error("Équipes non détectées. " + fichiers.equipes.raison)

# ------------------------------------------------------------------ 2. le rapport
st.subheader("2. Le rapport")
edf = any(e.upper() == "FRANCE" for e in equipes_match)
if edf:
    # bases D1 lues sur le site : sans objet pour un match de l'équipe de France
    retires = [F.pop(r).name for r in ("buteurs", "passes", "fiches") if F.get(r) and F[r].source == "site D1"]
    if retires:
        st.info("Match de l'équipe de France : bases D1 du site ignorées (" + ", ".join(retires) + "). "
                "Ajoute ta base buteurs EDF si tu veux les buteurs.")
    goals_file, passes_file = F.get("buteurs"), F.get("passes")
competition = "ÉQUIPE DE FRANCE" if edf else "D1 FUTSAL"
k1, k2, k3 = st.columns([1.3, 1.3, 1])
with k1:
    # Basic = rapport Insta (carré, post, story) ; Complet = + rapport club A4 ; Premium = Complet + cartes
    niveau = st.radio("Niveau", ["Basic", "Complet", "Premium"], horizontal=True,
                      help="Basic : rapport Insta (carré, post, story), pour Insta, le site et les journalistes. "
                           "Complet : + rapport club privé aux couleurs du club. Premium : Complet + cartes de terrain.")
with k2:
    choix_eq = ["Les 2 équipes"] + equipes_match
    defaut = 1 if (niveau != "Basic" and len(choix_eq) > 1) else 0
    if niveau != "Basic" and "ARTISTES" in equipes_match:
        defaut = choix_eq.index("ARTISTES")
    if any(e.upper() == "FRANCE" for e in equipes_match):
        defaut = 0          # EDF : rapport des 2 équipes, comme d'habitude
    analyse = st.selectbox("Équipe analysée", choix_eq, index=defaut,
                           help="Une seule équipe : sa feuille joueurs et son gardien, et le rapport club.")
    equipe_analysee = None if analyse == "Les 2 équipes" else analyse
with k3:
    jtxt = st.text_input("Journée", value="", placeholder="auto",
                         help="Vide : trouvée dans la base des buteurs. Sinon le numéro (D1) ou le texte exact (EDF).")
    jtxt = jtxt.strip()
    journee_in = (int(jtxt) if jtxt.isdigit() else jtxt) or None
journee_label = (f"Journée {journee_in}" if isinstance(journee_in, int) else "") if not edf else ""
saison = "Saison 2026 / 2027"
if niveau != "Basic" and not equipe_analysee:
    st.info("Les 2 équipes : rapport des deux équipes (feuilles, gardiens, cartes et pages d'analyse si le XML a les positions), "
            "comme pour l'équipe de France. Pas de rapport club : il se fait sur une seule équipe.")
if niveau == "Premium" and not (xml_file and xml_file.positions):
    st.warning("Premium : il faut l'export XML Nacsport avec les positions.")

# Contenu de chaque rapport : on coche ce qu'on veut (tout est coché par défaut)
CONTENU_BASIC = [("couverture", "Couverture : score, buteurs et minutes", None),
                 ("collectif", "Stats collectives", None),
                 ("feuilles", "Feuilles de stats des joueurs", None),
                 ("gardiens", "Gardiens", None),
                 ("temps_jeu", "Temps de jeu", "fichier temps de jeu ou XML"),
                 ("cartes", "Cartes de terrain", "XML avec positions"),
                 ("analyse", "Pages d'analyse : joueurs sur le terrain aux buts, entrées dans la moitié adverse, temps forts, "
                             "ce que donne chaque possession, tranches de 5 minutes",
                  "XML avec positions")]
CONTENU_CLUB = [("couverture", "Couverture : score, buteurs, passeurs et minutes", None),
                ("essentiel", "L'essentiel du match : chiffres clés, face-à-face, points forts et faibles", None),
                ("buts", "Les buts : score au fil du match, joueurs sur le terrain", None),
                ("tirs_duels", "Tirs, duels, ballons perdus et gagnés, possessions par type", None),
                ("occasions", "Occasions : qui crée, qui finit (bouton Occasions)", "XML"),
                ("zones", "Pertes de balle par zone du terrain (défense, milieu, attaque)", "XML"),
                ("possession", "Temps avec le ballon, par mi-temps", "XML"),
                ("rendement", "Ce que donne chaque possession : possessions, tirs et buts par type, enchaînements", "XML"),
                ("temps_forts", "Temps forts : qui pousse, tranche de 2 minutes par tranche de 2 minutes", "XML"),
                ("tranches", "Le match tranche par tranche : tirs, buts et pertes par 5 minutes", "XML"),
                ("temps_jeu", "Temps de jeu effectif", "temps de jeu (appli ou XML)"),
                ("joueurs", "Tableau des joueurs et gardien", None),
                ("gardiens", "Les gardiens : arrêts, relances, buts encaissés par origine", "XML"),
                ("fiches_joueurs", "Une page par joueur : photo, numéro, stats détaillées", None)]


def cocher(contenu, dispo, cle):
    """Cases à cocher du contenu d'un rapport. Renvoie l'ensemble des clés cochées."""
    choix = set()
    for k, lib, besoin in contenu:
        ok = dispo.get(k, True)
        if st.checkbox(lib + ("" if ok else f" (il manque : {besoin})"), value=ok, disabled=not ok, key=f"{cle}_{k}"):
            choix.add(k)
    return choix


xml_pos = bool(xml_file and xml_file.positions)
dispo_basic = {"temps_jeu": bool(tj_file or xml_file), "cartes": xml_pos, "analyse": xml_pos}
club_actif = niveau != "Basic" and bool(equipe_analysee)
cb, cc_ = st.columns(2)
with cb:
    with st.expander("Contenu du rapport Basic (tout est coché)"):
        sections_basic = cocher(CONTENU_BASIC, dispo_basic, "b")
sections_club, couleurs_choisies = None, None
source_tdj, gardien_tdj, gardiens_tdj = "Aucun", None, {}
if club_actif:
    with cc_:
        with st.expander(f"Rapport {niveau} : contenu et réglages"):
            contenu_club = CONTENU_CLUB + ([("cartes", "Cartes de terrain", "XML avec positions")] if niveau == "Premium" else [])
            dispo_club = {"possession": bool(xml_file), "occasions": bool(xml_file), "zones": bool(xml_file), "cartes": xml_pos,
                          "rendement": bool(xml_file), "temps_forts": bool(xml_file), "tranches": bool(xml_file), "gardiens": bool(xml_file),
                          "temps_jeu": bool(tj_file or xml_file)}
            sections_club = cocher(contenu_club, dispo_club, "c")
            c_def = rapport_club.couleurs(equipe_analysee)
            q1, q2 = st.columns(2)
            with q1:
                cc1 = st.color_picker("Couleur principale", c_def[0])
            with q2:
                cc2 = st.color_picker("Couleur secondaire", c_def[1])
            couleurs_choisies = (cc1, cc2)
            # temps de jeu : appli / saisie (EDF, précis) ou boutons joueurs du XML Nacsport (estimé)
            choix = ["Aucun"] + (["Appli / saisie (précis)"] if tj_file else []) + (["Nacsport XML (estimé)"] if xml_file else [])
            source_tdj = st.radio("Temps de jeu", choix, index=1 if len(choix) > 1 else 0, horizontal=True,
                                  help="Nacsport : boutons joueurs « 13. NOM » du XML, recalés sur 20:00 par mi-temps.")
            if compo_file:
                try:
                    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f_:
                        f_.write(compo_file.getbuffer())
                    gardiens_tdj = {p["nom"]: p["numero"] for p in parse_match.load_compo(f_.name).get(equipe_analysee, [])
                                    if p["gardien"]}
                except Exception:
                    gardiens_tdj = {}
            if source_tdj.startswith("Nacsport") and len(gardiens_tdj) > 1:
                gks_ = list(gardiens_tdj)
                # gardien de chaque mi-temps lu dans les descripteurs du XML : 2 gardiens différents = changement à la mi-temps
                det_ = {}
                try:
                    with tempfile.NamedTemporaryFile(suffix=".xml", delete=False) as fx_:
                        fx_.write(xml_file.getbuffer())
                    det_ = {mt: next((g for g in gks_ if g.upper() == n), None)
                            for mt, n in tdj.gardiens_detectes(fx_.name, gardiens_tdj).items()}
                except Exception:
                    det_ = {}
                deux_det = bool(det_.get(1) and det_.get(2) and det_[1] != det_[2])
                deux_gk = st.radio("Gardiens (s'ils n'ont pas de bouton dans Nacsport)",
                                   ["Un seul gardien", "Deux gardiens (changement)"], index=1 if deux_det else 0,
                                   horizontal=True,
                                   help="Gardien volant : le gardien reste sur le terrain, son temps n'est pas réduit. "
                                        "Seul le power play (5 joueurs de champ codés) lui retire du temps.") != "Un seul gardien"
                if deux_det:
                    st.caption(f"Détecté dans le XML : {det_[1]} en 1re MT, {det_[2]} en 2e MT.")
                if not deux_gk:
                    g0_ = det_.get(1) or det_.get(2)
                    gardien_tdj = st.selectbox("Gardien qui a joué", gks_, index=gks_.index(g0_) if g0_ in gks_ else 0)
                else:
                    cg1, cg2, cg3 = st.columns([2, 2, 1])
                    g1_ = cg1.selectbox("Gardien au début", gks_, index=gks_.index(det_[1]) if deux_det else 0, key="gk1")
                    autres_ = [g for g in gks_ if g != g1_]
                    g2_ = cg2.selectbox("Gardien après le changement", autres_,
                                        index=autres_.index(det_[2]) if deux_det and det_[2] in autres_ else 0, key="gk2")
                    m_ = cg3.number_input("Minute du changement", 1, 39, 20, help="20 = à la mi-temps")
                    gardien_tdj = [(g1_, 0, m_), (g2_, m_, 40)]
    if source_tdj == "Aucun":
        sections_club.discard("temps_jeu")

# ------------------------------------------------------------------ 3. générer
manque = [fichiers.ROLES[r][0] for r in ("brute", "compo", "buteurs") if r not in F]
if not sections_basic:
    st.warning("Coche au moins une partie du rapport Basic.")
# Formats à sortir : on ne génère que ce qui est coché (moins long, moins de mémoire)
st.markdown("**Formats à sortir**")
fc = st.columns(3)
with fc[0]:
    st.checkbox("Basic : PDF carré", value=True, disabled=True, help="Toujours généré : les autres formats sont vérifiés à partir de lui.")
    f_club_pdf = st.checkbox("Club : PDF A4", value=niveau != "Basic", disabled=niveau == "Basic" or not equipe_analysee)
with fc[1]:
    f_post = st.checkbox("Basic : post Insta 4:5", value=False)
    f_club_post = st.checkbox("Club : post 4:5", value=False, disabled=niveau == "Basic" or not equipe_analysee)
with fc[2]:
    f_story = st.checkbox("Basic : story 9:16", value=False)
    f_club_story = st.checkbox("Club : story 9:16", value=False, disabled=niveau == "Basic" or not equipe_analysee)
f_club = niveau != "Basic" and bool(equipe_analysee) and (f_club_pdf or f_club_post or f_club_story)
CHECKLIST_PREMIUM = """
**Fichiers**
- Compo à jour : tous les joueurs qui ont joué, mêmes nom et numéro que les boutons Nacsport
- Base buteurs : minute, buteur (ou CSC), origine du but
- Base passes décisives remplie

**Chrono et temps de jeu**
- « Début 1ère MT » et « Début 2ème MT »
- Boutons joueurs « N. NOM » ouverts à l'entrée, fermés à la sortie, gardien compris
- « Sortie de Jeu » à chaque arrêt du chrono
- Descripteur « Power Play » sur les tags du club pendant ses power play

**Phases (les 2 équipes)**
- ATT (1-2-1, 4-0…), Trans OFF, Touche OFF / DEF, Corner, Coup Franc, Penalty, Jet Franc
- Sur chaque ATT : Entree_gauche, Entree_axe, Entree_droite ou Sans_entree

**Actions du club, avec le joueur coché**
- Tir Cadré, Tir HC, Tir Contré, Poteau, But (un but n'est pas tagué Tir Cadré en plus)
- Sur chaque clip But : cases T_ des joueurs sur le terrain, gardien compris
- Duel Gagné OFF / Duel Perdu OFF
- Faute Subie, puis Coup Franc, Jet Franc ou Penalty derrière
- Récupération, Interception, Perte de balle, Ballon Rendu, Passe Loupée
- Passe Décisive
- Bouton Occasions avec 2 joueurs : celui qui crée, puis celui qui tire

**Zones de perte de balle**
- Zone 1, 2 ou 3 sur chaque Perte de balle, Ballon Rendu et Passe Loupée du club, et sur chaque Récupération et Interception adverse (zone dans le sens du jeu du club)

**Gardien**
- Relance Facile Réussi, Relance Difficile Réussi, Relance Difficile Loupée
- Relance loupée : ajoute aussi Passe Loupée du club ou Interception adverse avec le gardien coché
- Tirs et buts adverses : le gardien qui les subit coché

**Premium : cartes**
- Position cliquée sur le terrain pour chaque tir, gain de balle, perte et duel

**Exports**
- Feuille brute (xlsx) et XML avec positions, exportés après la dernière modif
"""
if club_actif:
    with st.expander(f"Check-list {niveau} complet : tout ce qu'il faut taguer avant de générer"):
        st.markdown(CHECKLIST_PREMIUM)
generer = st.button("Générer", type="primary", use_container_width=True,
                    disabled=bool(manque) or not sections_basic)
if manque:
    st.info("Il manque : " + ", ".join(manque) + ".")

def faire_club(p, bilan_perso=None):
    """Rapport club (PDF A4, HTML modifiable, post, story) et ses contrôles. p : fichiers copiés dans un dossier
    qui reste (p["dir"]) et réglages, pour pouvoir le refaire après avoir écrit le bilan dans l'appli."""
    out = dict(club=None, club_html=None, erreur_club=None, controles_rc=[], club_story=None, club_post=None,
               bilan_auto=None)
    equipe_analysee, xml_path, raw_path, compo_path = p["equipe"], p["xml"], p["raw"], p["compo"]
    try:
        chemin_club = os.path.join(p["dir"], "rapport_club.pdf")
        ctx_club = rapport_club.generer(raw_path, compo_path, equipe_analysee, chemin_club,
                                        saison=p["saison"], goals_db_path=p["goals"], journee_num=p["journee"],
                                        competition=p["competition"], xml_path=xml_path,
                                        sortie_html=chemin_club.replace(".pdf", ".html"), tdj=p["tdj"],
                                        passes_db_path=p["passes"], couleurs_club=p["couleurs"],
                                        sections=p["sections"], profils=p["profils"], bilan_perso=bilan_perso)
        out["bilan_auto"] = ctx_club.get("bilan_auto")
        controles_rc_premium = None
        if p["niveau"] == "Premium" and xml_path and "cartes" in (p["sections"] or set()):
            try:
                rapport_club.ajouter_cartes(chemin_club, xml_path, ctx_club)
            except Exception as e_:
                controles_rc_premium = f"À corriger : Premium, cartes non ajoutées ({e_})"
        ctx_club["nom_compo"] = p["nom_compo"]
        # relecture du PDF fini et croisement de toutes les sources (garde_fous.py)
        gf_ = garde_fous.club(ctx_club, raw_path, compo_path, xml_path, p["tdj"], p["goals"], p["passes"], chemin_club,
                              p["sections"], bilan_perso)
        controles_rc = gf_ + controles_club.tout(ctx_club, raw_path, xml_path, p["tdj"], compo_path)
        occ_ = ctx_club.get("occ") or {}
        controles_rc += [f"À vérifier : occasion {x_}" for x_ in occ_.get("a_verifier", [])]
        zo_ = ctx_club.get("zones") or {}
        controles_rc += [f"À vérifier : ballon perdu à {t_} (vidéo) sans zone 1, 2 ou 3"
                         for t_ in zo_.get("sans_zone", [])]
        if zo_ and zo_.get("total") != zo_.get("collectif"):
            controles_rc.append(f"À corriger : {zo_.get('total')} ballons perdus dans le XML, "
                                f"{zo_.get('collectif')} au collectif (pertes + passes loupées)")
        if zo_.get("sans_joueur"):
            controles_rc.append(f"À vérifier : {zo_['sans_joueur']} ballons perdus sans joueur "
                                f"{equipe_analysee} dans le XML : absents du tableau par joueur")
        if zo_ and zo_.get("total") == zo_.get("collectif") and zo_.get("n"):
            controles_rc.append(f"OK : {zo_['n']} ballons perdus placés par zone sur {zo_['total']}")
        if occ_.get("n"):
            controles_rc.append(f"OK : {occ_['n']} occasions lues (origine / conclusion)")
        controles_rc += [("À corriger : bilan de la page 2 trop long, il touche le pied de page. Raccourcis un "
                          "texte ou retire une ligne dans « Bilan de la page 2 »")
                         if t_ == "P02b" or (t_ == "P02" and bilan_perso) else
                         f"À corriger : texte qui sort du cadre page {p_} du rapport club"
                         for p_, t_ in ctx_club.get("debordements") or []]
        controles_rc = garde_fous.trier(controles_rc)         # une seule fois chaque message, À corriger d'abord
        if controles_rc_premium:
            controles_rc = [controles_rc_premium] + controles_rc
        try:                                   # empreinte rangée dans le PDF, relue par « Vérifier un PDF final »
            import empreinte
            empreinte.ranger(chemin_club, ctx_club)
        except Exception as e_:
            controles_rc = [f"À corriger : empreinte du PDF non rangée ({e_}), la vérification du PDF final ne pourra pas comparer"] + controles_rc
        if xml_path:                           # second filtre : scanner indépendant du générateur
            import scanner.branche as SB
            controles_rc = controles_rc + SB.messages(chemin_club, xml_path, equipe_analysee, ctx_club["adv"])
        out["controles_rc"] = controles_rc
        with open(chemin_club, "rb") as f:
            out["club"] = f.read()
        with open(chemin_club.replace(".pdf", ".html"), "rb") as f:
            out["club_html"] = f.read()
        c1_ = rapport_club.couleurs(equipe_analysee, p["couleurs"])[0]
        out["club_story"] = story.zip_a4(out["club"], "story", c1_) if p["f_story"] else None
        out["club_post"] = story.zip_a4(out["club"], "post", c1_) if p["f_post"] else None
    except Exception as e:
        out["erreur_club"] = str(e)
    return out


if generer:
    with tempfile.TemporaryDirectory() as tmp:
        raw_path = os.path.join(tmp, "raw.xlsx")
        compo_path = os.path.join(tmp, "compo.xlsx")
        goals_path = os.path.join(tmp, "goals.xlsx")
        with open(raw_path, "wb") as f:
            f.write(raw_file.getbuffer())
        with open(compo_path, "wb") as f:
            f.write(compo_file.getbuffer())
        with open(goals_path, "wb") as f:
            f.write(goals_file.getbuffer())

        xml_path = None
        if xml_file:
            xml_path = os.path.join(tmp, "positions.xml")
            with open(xml_path, "wb") as f:
                f.write(xml_file.getbuffer())
        passes_path = None
        if passes_file:
            passes_path = os.path.join(tmp, "passes.xlsx")
            with open(passes_path, "wb") as f:
                f.write(passes_file.getbuffer())
        tj_path = None
        if tj_file:
            tj_path = os.path.join(tmp, "temps_jeu.xlsx")
            with open(tj_path, "wb") as f:
                f.write(tj_file.getbuffer())
        # adversaire suivi en collectif (seuls ses buteurs cochés) : boutons buteurs retirés, la base buteurs fait foi
        infos_collectif = collectif.appliquer(raw_path, xml_path, list(equipes_match))
        dossier_png = os.path.join(tmp, "cartes_png")
        os.makedirs(dossier_png)

        output_pdf = os.path.join(tmp, "rapport.pdf")
        match_info = {"saison": saison, "journee": journee_label, "competition": competition,
                      "nom_compo": compo_file.name}

        # version complète = tout ce que les fichiers permettent (sans cartes si le XML n'a pas de positions)
        tout_basic = {k for k, _, _ in CONTENU_BASIC if dispo_basic.get(k, True)}
        try:
            with st.spinner("Génération en cours..."):
                _, alertes, ic = render(raw_path, compo_path, match_info, output_pdf,
                                        goals_db_path=goals_path, journee_num=journee_in,
                                        xml_path=xml_path, dossier_png=dossier_png, tj_path=tj_path,
                                        equipe_analysee=equipe_analysee, sections=tout_basic)
            if xml_path:
                import importlib, scanner.calcul, scanner.lecture, scanner.scan, scanner.basic, scanner.branche
                for _m in (scanner.calcul, scanner.lecture, scanner.scan, scanner.basic, scanner.branche):
                    importlib.reload(_m)
                # second filtre : relecture du PDF Basic par le scanner indépendant (code à part du générateur)
                _sc = scanner.branche.messages(output_pdf, xml_path, None, None)
                alertes = list(alertes) + [m.removeprefix("À corriger : ") for m in _sc if m.startswith("À corriger : ")]
                ic["alertes"] = infos_collectif + list(ic.get("alertes") or []) + [m for m in _sc if not m.startswith("À corriger : ")]
            with open(output_pdf, "rb") as f:
                pdf_complet = f.read()
            journee_in = match_info.get("journee_resolue", journee_in)   # journée trouvée dans la base (auto)
            # Version cochée : même rapport sans les pages décochées, numérotation resserrée.
            # La version complète (vérifiée, lue par le site D1) reste à part.
            partiel = sections_basic != tout_basic
            ref_pdf = output_pdf
            if partiel:
                sel_pdf = os.path.join(tmp, "rapport_choisi.pdf")
                render(raw_path, compo_path, dict(match_info), sel_pdf, goals_db_path=goals_path, journee_num=journee_in,
                       xml_path=xml_path, tj_path=tj_path, equipe_analysee=equipe_analysee, sections=sections_basic)
                err_v = verification.verifier_derive(sel_pdf, output_pdf, None, "rapport choisi", sous_ensemble=True)
                if err_v:
                    raise ValueError("vérification du rapport choisi : " + " ; ".join(err_v))
                ref_pdf = sel_pdf
            with open(ref_pdf, "rb") as f:
                pdf_bytes = f.read()
            import pymupdf as _pm
            nb_ref = len(_pm.open(ref_pdf))
            zip_bytes = None
            if ic["png"]:
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w") as z:
                    for p in ic["png"]:
                        z.write(p, os.path.basename(p))
                zip_bytes = buf.getvalue()
            # Même rapport au format story Instagram (pages 9:16 mises en page pour ce format)
            story_zip, erreur_story = None, None
            if f_story:
              try:
                  with st.spinner("Format story en cours..."):
                      story_pdf = os.path.join(tmp, "rapport_story.pdf")
                      render(raw_path, compo_path, dict(match_info), story_pdf, goals_db_path=goals_path,
                             journee_num=journee_in, xml_path=xml_path, tj_path=tj_path, story=True,
                             equipe_analysee=equipe_analysee, sections=sections_basic if partiel else None)
                      err_v = verification.verifier_derive(story_pdf, ref_pdf, nb_ref, "story")
                      if err_v:
                          raise ValueError("vérification : " + " ; ".join(err_v))
                      story_zip = story.zip_story(story_pdf, ic.get("legende"))
              except Exception as e:
                  erreur_story = str(e)
            # Post Instagram 4:5 (1080 x 1350) : même rapport, pages allongées et textes agrandis
            post_zip, erreur_post = None, None
            if f_post:
              try:
                  with st.spinner("Format post en cours..."):
                      post_pdf = os.path.join(tmp, "rapport_post.pdf")
                      render(raw_path, compo_path, dict(match_info), post_pdf, goals_db_path=goals_path,
                             journee_num=journee_in, xml_path=xml_path, tj_path=tj_path, post=True,
                             equipe_analysee=equipe_analysee, sections=sections_basic if partiel else None)
                      err_v = verification.verifier_derive(post_pdf, ref_pdf, nb_ref, "post")
                      if err_v:
                          raise ValueError("vérification : " + " ; ".join(err_v))
                      post_zip = story.zip_post(post_pdf, ic.get("legende"))
              except Exception as e:
                  erreur_post = str(e)
            # Rapport club (A4, aux couleurs du club) : seulement en analyse d'une équipe
            club_pdf, club_html, erreur_club, controles_rc = None, None, None, []
            tdj_res, erreur_tdj = None, None
            if equipe_analysee and source_tdj != "Aucun":
                try:
                    if source_tdj.startswith("Appli"):
                        tdj_res = tdj.depuis_appli(tj_path)
                        if tdj_res["equipe"] and tdj_res["equipe"] != equipe_analysee:
                            raise tdj.TdjError(f"le fichier temps de jeu est celui de {tdj_res['equipe']}, "
                                               f"pas de {equipe_analysee}")
                        tdj_res["equipe"] = equipe_analysee
                    else:
                        tdj_res = tdj.depuis_nacsport(xml_path, equipe_analysee, gardiens_tdj, gardien_tdj,
                                                      parse_match.load_compo(compo_path).get(equipe_analysee))
                except Exception as e:
                    tdj_res, erreur_tdj = None, str(e)
            club_story, club_post, club_args, bilan_auto = None, None, None, None
            if f_club:
                with st.spinner("Rapport club en cours..."):
                    profils = None
                    try:
                        if "fiches_joueurs" in (sections_club or set()) and F.get("fiches"):
                            import fiches, parse_match as PM_
                            compo_eq = PM_.load_compo(compo_path).get(equipe_analysee, [])
                            profils = fiches.profils(F["fiches"].data, equipe_analysee,
                                                     [(p["nom"], p.get("numero")) for p in compo_eq],
                                                     (lambda n: _photo_site(jeton, n)) if jeton else None)
                    except Exception:
                        profils = None
                    # dossier qui survit à la génération : le rapport club peut être refait avec le bilan écrit à la main
                    garde = tempfile.mkdtemp(prefix="club_")
                    ancien_ = (st.session_state.get("resultat") or {}).get("club_args")
                    if ancien_:
                        shutil.rmtree(ancien_["dir"], ignore_errors=True)

                    def copie(chemin_):
                        return shutil.copy(chemin_, garde) if chemin_ else None
                    club_args = dict(dir=garde, equipe=equipe_analysee, raw=copie(raw_path), compo=copie(compo_path),
                                     xml=copie(xml_path), goals=copie(goals_path), passes=copie(passes_path),
                                     saison=saison.replace("Saison ", ""), journee=journee_in,
                                     competition=competition.title(), tdj=tdj_res, couleurs=couleurs_choisies,
                                     sections=sections_club, profils=profils, niveau=niveau,
                                     nom_compo=compo_file.name, f_story=f_club_story, f_post=f_club_post)
                    r_ = faire_club(club_args)
                club_pdf, club_html, erreur_club, controles_rc = r_["club"], r_["club_html"], r_["erreur_club"], r_["controles_rc"]
                club_story, club_post, bilan_auto = r_["club_story"], r_["club_post"], r_["bilan_auto"]
            for k_ in ("bilan_plus", "bilan_moins"):      # tableaux du bilan : repartir de la nouvelle proposition
                st.session_state.pop(k_, None)
            # Gardé en mémoire : les boutons de téléchargement restent après un clic
            st.session_state["resultat"] = dict(gen=time.time(), story=story_zip, erreur_story=erreur_story,
                club=club_pdf, club_html=club_html, erreur_club=erreur_club, controles_rc=controles_rc, tdj=tdj_res, erreur_tdj=erreur_tdj,
                club_story=club_story, club_post=club_post, niveau=niveau, club_args=club_args, bilan_auto=bilan_auto,
                club_nom=nom_fichier(match_info).replace(".pdf", "_club.pdf"),
                post=post_zip, erreur_post=erreur_post,
                pdf=pdf_bytes, pdf_complet=pdf_complet, partiel=partiel, nom=nom_fichier(match_info), zip=zip_bytes, alertes=alertes, cartes=ic,
                json=ic.get("json_site"),
                avec_xml=bool(xml_file))
        except CompoError as e:
            st.session_state.pop("resultat", None)
            st.error("Incohérence compo / feuille brute :\n\n" + str(e))
        except GoalsDbError as e:
            st.session_state.pop("resultat", None)
            st.error("Problème avec la base des buteurs :\n\n" + str(e))
        except Exception as e:
            st.session_state.pop("resultat", None)
            # où l'erreur s'est produite (fichier et ligne du générateur), pour la corriger vite
            import traceback
            pile = [f for f in traceback.extract_tb(e.__traceback__) if "site-packages" not in f.filename]
            ou = f" ({os.path.basename(pile[-1].filename)}, ligne {pile[-1].lineno})" if pile else ""
            st.error(f"Erreur inattendue : {e}{ou}")

res = st.session_state.get("resultat")
if res:
    ic = res["cartes"]
    nom = res["nom"]
    # ---------------- bilan : ce qui bloque d'abord, en une ligne si tout va bien
    rc_ = res.get("controles_rc", [])
    erreurs = list(ic.get("verif_erreurs") or []) + list(res["alertes"]) \
        + ([f"Page temps de jeu non ajoutée : {ic['erreur_tj']}"] if ic.get("erreur_tj") else []) \
        + ([f"XML inutilisable : {ic['erreur_xml']}"] if ic.get("erreur_xml") else []) \
        + [e if e.startswith("carte ") else f"Action sans position : {e}" for e in ic.get("erreurs", [])] \
        + ([f"Story : {res['erreur_story']}"] if res.get("erreur_story") else []) + ([f"Post : {res['erreur_post']}"] if res.get("erreur_post") else []) \
        + ([f"Rapport club : {res['erreur_club']}"] if res.get("erreur_club") else []) \
        + ([f"Temps de jeu non calculé : {res['erreur_tdj']}"] if res.get("erreur_tdj") else []) \
        + [c[len("À corriger : "):] for c in rc_ if c.startswith("À corriger : ")]
    autres = [c for c in rc_ if not c.startswith("À corriger : ")] + list(ic.get("verif_alertes") or []) \
        + list(ic.get("alertes") or []) + list(ic.get("alertes_tags") or [])
    erreurs = list(dict.fromkeys(erreurs))
    # ce qui n'est pas un point à regarder : contrôles réussis, contrôles impossibles faute de source
    infos_ctrl = [c for c in dict.fromkeys(autres) if c.startswith(("OK : ", "Non contrôlé : ", "Temps de jeu calculé depuis"))]
    a_verifier = [c for c in dict.fromkeys(c.removeprefix("À vérifier : ") for c in autres if c not in infos_ctrl)]
    st.subheader(f"3. {nom.replace('.pdf', '')}")
    # Rien ne se télécharge tant qu'il reste un point ouvert. Les coches repartent à zéro à chaque génération.
    gen_ = res.get("gen", 0)
    cle_ = lambda t: f"ok_{gen_}_{hashlib.md5(t.encode()).hexdigest()}"
    restent = 0
    if erreurs:
        st.error(f"{len(erreurs)} erreur(s) : des chiffres se contredisent. Corrige dans Nacsport ou dans les bases, réexporte et "
                 "régénère. Ne coche une ligne que si tu as revu l'action et que le rapport est juste quand même.")
        for e in erreurs:
            restent += not st.checkbox(e, key=cle_(e))
    if a_verifier:
        with st.expander(f"À vérifier à la vidéo ({len(a_verifier)})", expanded=True):
            st.markdown("\n".join(f"- {a}" for a in a_verifier))
        restent += not st.checkbox(f"J'ai vérifié ces {len(a_verifier)} point(s)" if len(a_verifier) > 1 else "J'ai vérifié ce point",
                                   key=cle_("\n".join(a_verifier)))
    if infos_ctrl:
        with st.expander(f"Contrôles réussis ou impossibles ({len(infos_ctrl)})",
                         expanded=any(c.startswith("Non contrôlé") for c in infos_ctrl)):
            st.markdown("\n".join(f"- {a}" for a in infos_ctrl))
    bloque = restent > 0
    if bloque:
        st.warning(f"Téléchargements bloqués : {restent} point(s) à traiter ci-dessus.")
    elif erreurs or a_verifier:
        st.success("Tous les points sont traités, téléchargements débloqués.")
    else:
        st.success(f"Aucune incohérence : {ic.get('nb_pages', '?')} pages du Basic relues"
                   + (", rapport club relu chiffre par chiffre" if res.get("club") else "") + ".")
    st.caption("Limite : une action mal vue mais taguée de façon cohérente partout ne se voit qu'à la vidéo.")
    for info in ic.get("infos", []):
        st.caption(info)

    onglets = ["Insta (Basic)"] + (["Rapport club"] if res.get("club") or res.get("erreur_club") else []) \
        + (["Temps de jeu"] if res.get("tdj") or res.get("erreur_tdj") else []) + ["Site D1"]
    T = dict(zip(onglets, st.tabs(onglets)))

    with T["Insta (Basic)"]:
        a1, a2, a3 = st.columns(3)
        with a1:
            st.download_button("PDF carré" + (" (contenu coché)" if res.get("partiel") else ""), data=res["pdf"], disabled=bloque,
                               file_name=nom, mime="application/pdf", use_container_width=True)
        with a2:
            if res.get("post"):
                st.download_button("Post 4:5 (images)", data=res["post"], disabled=bloque, file_name=nom.replace(".pdf", "_post.zip"),
                                   mime="application/zip", use_container_width=True)
        with a3:
            if res.get("story"):
                st.download_button("Story 9:16 (images)", data=res["story"], disabled=bloque, file_name=nom.replace(".pdf", "_story.zip"),
                                   mime="application/zip", use_container_width=True)
        if ic.get("legende"):
            st.caption("Légende du post (bouton copier en haut à droite)")
            st.code(ic["legende"], language=None, wrap_lines=True)

    if "Rapport club" in T:
        with T["Rapport club"]:
            sec_ = (res.get("club_args") or {}).get("sections")
            if res.get("club_args") and res.get("bilan_auto") and (sec_ is None or "essentiel" in sec_):
                # bilan de la page 2 écrit à la main : on part de la proposition automatique, on modifie, on régénère
                st.markdown("**Bilan de la page 2**")
                st.caption("Chiffre en gros (facultatif) + texte. 3 lignes maximum par colonne. "
                           "Puis « Générer le rapport club final ».")
                import pandas as pd

                def _tab(liste):
                    return pd.DataFrame([{"Chiffre": str(x_.get("n", "")), "Texte": x_.get("texte", "")} for x_ in liste]
                                        or [{"Chiffre": "", "Texte": ""}])

                cfg_ = {"Chiffre": st.column_config.TextColumn("Chiffre", width="small", max_chars=6),
                        "Texte": st.column_config.TextColumn("Texte", width="large", max_chars=140)}
                bp, bm = res.get("bilan_edite") or res["bilan_auto"]
                k1, k2 = st.columns(2)
                with k1:
                    st.caption("Ce qui a marché")
                    ed_plus = st.data_editor(_tab(bp), num_rows="dynamic", column_config=cfg_, hide_index=True,
                                             use_container_width=True, key="bilan_plus")
                with k2:
                    st.caption("Là où ça a péché")
                    ed_moins = st.data_editor(_tab(bm), num_rows="dynamic", column_config=cfg_, hide_index=True,
                                              use_container_width=True, key="bilan_moins")

                def _lignes(df):
                    return [dict(n=str(r_["Chiffre"] or "").strip(), texte=str(r_["Texte"] or "").strip())
                            for _, r_ in df.iterrows() if str(r_["Texte"] or "").strip() and str(r_["Texte"]) != "None"]

                lp, lm = _lignes(ed_plus), _lignes(ed_moins)
                trop_ = len(lp) > 3 or len(lm) > 3
                if trop_:
                    st.warning("3 lignes maximum par colonne, sinon ça sort de la page.")
                g1, g2 = st.columns(2)
                with g1:
                    refaire = st.button("Générer le rapport club final", type="primary", use_container_width=True,
                                        disabled=trop_ or not (lp or lm))
                with g2:
                    remettre = st.button("Remettre le bilan automatique", use_container_width=True)
                if refaire or remettre:
                    with st.spinner("Rapport club final en cours..."):
                        r_ = faire_club(res["club_args"], None if remettre else (lp, lm))
                    if r_["erreur_club"]:
                        st.error("Rapport club : " + r_["erreur_club"])
                    else:
                        res.update({k_: r_[k_] for k_ in ("club", "club_html", "controles_rc", "club_story", "club_post")})
                        res["bilan_edite"] = None if remettre else (lp, lm)
                        for k_ in ("bilan_plus", "bilan_moins"):
                            st.session_state.pop(k_, None)
                        st.session_state["resultat"] = res
                        st.rerun()
                if res.get("bilan_edite"):
                    st.success("Bilan écrit à la main dans le PDF ci-dessous.")
                st.divider()
            if res.get("club"):
                cn = res.get("club_nom") or "rapport_club.pdf"
                b1, b2, b3, b4 = st.columns(4)
                with b1:
                    st.download_button("PDF A4", data=res["club"], disabled=bloque, file_name=cn, mime="application/pdf",
                                       use_container_width=True)
                with b2:
                    if res.get("club_html"):
                        # à ouvrir dans Chrome : on clique sur un texte pour le changer, puis « Enregistrer en PDF »
                        st.download_button("Modifiable (Chrome)", data=res["club_html"], disabled=bloque,
                                           file_name=cn.replace(".pdf", "_modifiable.html"), mime="text/html",
                                           use_container_width=True)
                with b3:
                    if res.get("club_post"):
                        st.download_button("Post 4:5 (images)", data=res["club_post"], disabled=bloque,
                                           file_name=cn.replace(".pdf", "_post.zip"), mime="application/zip",
                                           use_container_width=True)
                with b4:
                    if res.get("club_story"):
                        st.download_button("Story 9:16 (images)", data=res["club_story"], disabled=bloque,
                                           file_name=cn.replace(".pdf", "_story.zip"), mime="application/zip",
                                           use_container_width=True)
                st.caption("Privé : ce rapport ne va jamais sur le site D1. Version modifiable : ce que tu changes dans Chrome n'est plus contrôlé, "
                           "relis chaque chiffre touché.")
                if st.checkbox("Voir l'aperçu du rapport club", value=False):
                    import pymupdf
                    for page_ in pymupdf.open(stream=res["club"], filetype="pdf"):
                        pix_ = page_.get_pixmap(matrix=pymupdf.Matrix(1.4, 1.4), alpha=False)
                        st.image(pix_.tobytes("png"), use_container_width=True)

    if "Temps de jeu" in T:
        with T["Temps de jeu"]:
            if res.get("erreur_tdj"):
                st.error(f"Temps de jeu non calculé : {res['erreur_tdj']}")
            if res.get("tdj"):
                TJ = res["tdj"]
                c = TJ.get("controles")
                st.caption(f"Source {TJ['source']}, {TJ['precision']}")
                for al in TJ["alertes"]:
                    st.warning(al)
                st.dataframe(tdj.tableau(TJ), hide_index=True, use_container_width=True)
                if c:
                    st.caption(f"Somme des joueurs : {tdj.mmss(c['somme'])} (200:00 attendu), jeu brut 1re MT "
                               f"{tdj.mmss(c['brut'][1])} (k = {c['k'][1]:.3f}), 2e MT {tdj.mmss(c['brut'][2])} "
                               f"(k = {c['k'][2]:.3f})")
                    def lignes_(xs):
                        return [dict(MT=x["mt"], **{"Temps vidéo": x["video"], "Durée (s)": x["duree"],
                                                    "Problème": x.get("detail", "trou sans phase ni Sortie de Jeu")})
                                for x in sorted(xs, key=lambda x: x["debut"])]
                    a_corriger = lignes_(c["changements"] + c["ecarts"])
                    if a_corriger:
                        st.markdown("**À vérifier dans Nacsport**")
                        st.dataframe(a_corriger, hide_index=True, use_container_width=True)
                    else:
                        st.success("Rien à corriger dans Nacsport.")
                    if c.get("pp_moments"):
                        with st.expander(f"Power play compté au gardien ({len(c['pp_moments'])} moment(s))"):
                            st.dataframe(lignes_(c["pp_moments"]), hide_index=True, use_container_width=True)
                    if c.get("auto"):
                        with st.expander(f"Départagé automatiquement, quelques secondes ({len(c['auto'])})"):
                            st.dataframe(lignes_(c["auto"]), hide_index=True, use_container_width=True)
                st.download_button("Temps de jeu (CSV)", data=tdj.csv(TJ).encode("utf-8"),
                                   file_name=f"TDJ_{TJ['equipe']}_{TJ['source']}.csv", mime="text/csv")

    with T["Site D1"]:
        st.info("Rien n'est envoyé d'ici. Ces fichiers vont dans le dossier rapport/ du site seulement si tu décides "
                "de publier ce match.")
        s1, s2, s3 = st.columns(3)
        with s1:
            st.download_button("PDF complet (lu par le site)", data=res.get("pdf_complet") or res["pdf"], disabled=bloque, file_name=nom,
                               mime="application/pdf", use_container_width=True)
        with s2:
            if res.get("json"):
                st.download_button("Données (.json)", data=res["json"].encode("utf-8"), disabled=bloque, file_name=nom.replace(".pdf", ".json"),
                                   mime="application/json", use_container_width=True)
        with s3:
            if res["zip"]:
                st.download_button("Cartes en images", data=res["zip"], disabled=bloque, file_name=nom.replace(".pdf", "_cartes.zip"),
                                   mime="application/zip", use_container_width=True)
        if ic.get("erreur_json"):
            st.error("Données pour le site non créées : " + ic["erreur_json"])
