"""
Interface Streamlit pour générer le rapport de match D1 Futsal automatiquement.
Upload : feuille de stats brute (xlsx) + compo (xlsx) + base des buteurs (xlsx) -> PDF direct.
Optionnel : export XML Nacsport (positions) -> 4 pages de cartes de terrain ajoutées au rapport.
"""
import io
import zipfile
import tempfile
import os
import importlib
import streamlit as st
# Recharge les modules du générateur à chaque exécution : après un push, Streamlit peut garder
# l'ancienne version en mémoire (erreur « unexpected keyword argument ») tant qu'on ne fait pas Reboot.
import nacsport_xml, logos, cartes, temps_jeu, tdj, controles_club, possession, pages_match, lecture_site, verification, parse_match, export_site, render_report, story, rapport_club
for _m in (nacsport_xml, logos, cartes, temps_jeu, tdj, controles_club, possession, pages_match, lecture_site, verification, parse_match, export_site,
           render_report, story, rapport_club):
    importlib.reload(_m)
from parse_match import CompoError
from render_report import render, GoalsDbError, nom_fichier

st.set_page_config(page_title="D1 Futsal — Rapport de match", page_icon="🥅")
st.title("D1 Futsal — Générateur de rapport de match")
st.caption("Feuille de tag brute + compo + base des buteurs → PDF automatique, sans étape manuelle.")

col1, col2, col3 = st.columns(3)
with col1:
    raw_file = st.file_uploader("Feuille de stats brute", type=["xlsx"])
with col2:
    compo_file = st.file_uploader("Compo (2 équipes)", type=["xlsx"])
with col3:
    goals_file = st.file_uploader("Base des buteurs", type=["xlsx"])
xml_file = st.file_uploader("Export XML Nacsport (positions sur le terrain) : optionnel, ajoute les cartes",
                            type=["xml"])
passes_file = st.file_uploader("Base des passes décisives (PasseD) : optionnel, ajoute les passeurs au rapport club",
                               type=["xlsx"])
tj_file = st.file_uploader("Temps de jeu (export de l'appli) : optionnel, ajoute la page temps de jeu",
                           type=["xlsx"])

mode = st.radio("Compétition", ["D1 Futsal", "Équipe de France"], horizontal=True)
c1, c2 = st.columns(2)
if mode == "D1 Futsal":
    with c1:
        saison = st.text_input("Saison (affichage)", value="Saison 2026 / 2027")
    with c2:
        journee_in = int(st.number_input("Journée", min_value=1, step=1, value=1))
    journee_label = f"Journée {journee_in}"
    competition = "D1 FUTSAL"
else:
    with c1:
        saison = st.text_input("Saison (affichage)", value="Saison 2026 / 2027")
    with c2:
        txt = st.text_input("Match (texte exact de la base, vide = automatique)", value="")
    journee_in = txt.strip() or None
    journee_label = ""  # repris de la base (ex. "J2 – Qualif Mondial")
    competition = "ÉQUIPE DE FRANCE"

# Analyse des 2 équipes (rapport D1 classique) ou d'1 seule équipe (club suivi) : stats collectives des 2,
# feuille individuelle et gardien de l'équipe analysée seulement, + rapport club PDF
analyse = st.radio("Analyse", ["Les 2 équipes", "1 équipe"], horizontal=True)
equipe_analysee = None
if analyse == "1 équipe":
    equipes_compo = []
    if compo_file:
        try:
            with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f_:
                f_.write(compo_file.getbuffer())
            equipes_compo = list(parse_match.load_compo(f_.name).keys())
        except Exception:
            equipes_compo = []
    if equipes_compo:
        equipe_analysee = st.selectbox("Équipe analysée", equipes_compo)
    else:
        equipe_analysee = st.text_input("Équipe analysée (nom écrit dans la feuille brute)", value="").strip().upper() or None

# Niveau du rapport : plus on monte, plus il y a de stats (et de temps de travail derrière).
#   Basic   : le rapport Insta (carré, post 4:5, story 9:16), pour Insta, le site et les journalistes
#   Complet : + rapport club A4 aux couleurs du club (PDF, HTML modifiable, JSON site, post, story)
#   Premium : + cartes de terrain dans le rapport club (XML avec positions), EDF ou club D1 qui le prend
niveau = st.radio("Niveau du rapport", ["Basic", "Complet", "Premium"], horizontal=True,
                  help="Basic = rapport Insta. Complet = rapport club (analyse d'1 équipe). Premium = Complet + cartes (XML avec positions).")
couleurs_choisies = None
if niveau != "Basic":
    if not equipe_analysee:
        st.warning("Complet et Premium : choisis « 1 équipe » et l'équipe analysée.")
    else:
        c_def = rapport_club.COULEURS.get(equipe_analysee, ("#2F5FD0", "#111111"))
        k1, k2 = st.columns(2)
        with k1:
            cc1 = st.color_picker("Couleur principale du club", c_def[0])
        with k2:
            cc2 = st.color_picker("Couleur secondaire (texte sombre)", c_def[1])
        couleurs_choisies = (cc1, cc2)
    if niveau == "Premium" and not xml_file:
        st.warning("Premium : ajoute l'export XML Nacsport avec les positions.")

# Contenu de chaque rapport : on coche ce qu'on veut (tout est coché par défaut)
CONTENU_BASIC = [("couverture", "Couverture : score, buteurs et minutes", None),
                 ("collectif", "Stats collectives", None),
                 ("feuilles", "Feuilles de stats des joueurs", None),
                 ("gardiens", "Gardiens", None),
                 ("temps_jeu", "Temps de jeu", "fichier temps de jeu"),
                 ("cartes", "Cartes de terrain", "XML avec positions"),
                 ("analyse", "Pages d'analyse : joueurs sur le terrain aux buts, entrées dans la moitié adverse, temps forts",
                  "XML avec positions")]
CONTENU_CLUB = [("couverture", "Couverture : score, buteurs, passeurs et minutes", None),
                ("essentiel", "L'essentiel du match : chiffres clés, face-à-face, points forts et faibles", None),
                ("buts", "Les buts : score au fil du match, joueurs sur le terrain", None),
                ("tirs_duels", "Tirs, duels, ballons perdus et gagnés, possessions par type", None),
                ("possession", "Temps avec le ballon, par mi-temps", "XML"),
                ("temps_jeu", "Temps de jeu effectif", "source de temps de jeu"),
                ("joueurs", "Tableau des joueurs et gardien", None)]


def cocher(titre, contenu, dispo, cle):
    """Cases à cocher du contenu d'un rapport. Renvoie l'ensemble des clés cochées."""
    st.markdown(f"**{titre}**")
    choix = set()
    for k, lib, besoin in contenu:
        ok = dispo.get(k, True)
        aide = f"Demande : {besoin}." if besoin and not ok else None
        if st.checkbox(lib + ("" if ok else f" (il manque : {besoin})"), value=ok, disabled=not ok, key=f"{cle}_{k}", help=aide):
            choix.add(k)
    return choix


dispo_basic = {"temps_jeu": bool(tj_file), "cartes": bool(xml_file), "analyse": bool(xml_file)}
sections_basic = cocher("Contenu du rapport Basic (carré, post, story)", CONTENU_BASIC, dispo_basic, "b")
sections_club = None
if niveau != "Basic" and equipe_analysee:
    contenu_club = CONTENU_CLUB + ([("cartes", "Cartes de terrain", "XML avec positions")] if niveau == "Premium" else [])
    dispo_club = {"possession": bool(xml_file), "cartes": bool(xml_file), "temps_jeu": bool(tj_file or xml_file)}
    sections_club = cocher(f"Contenu du rapport {niveau} (club)", contenu_club, dispo_club, "c")

# Temps de jeu du rapport club : appli / saisie (EDF, précis) ou boutons joueurs du XML Nacsport (estimé)
source_tdj, gardien_tdj, gardiens_tdj = "Aucun", None, {}
if equipe_analysee:
    choix = ["Aucun"] + (["Appli / saisie (précis)"] if tj_file else []) + (["Nacsport XML (estimé)"] if xml_file else [])
    source_tdj = st.radio("Temps de jeu du rapport club", choix, index=1 if len(choix) > 1 else 0, horizontal=True,
                          help="Appli / saisie : fichier temps de jeu ci-dessus. Nacsport : boutons joueurs « 13. NOM » "
                               "du XML, recalés sur 20:00 par mi-temps (±30 s).")
    if compo_file:
        try:
            gardiens_tdj = {p["nom"]: p["numero"] for p in parse_match.load_compo(f_.name).get(equipe_analysee, [])
                            if p["gardien"]}
        except Exception:
            gardiens_tdj = {}
    if source_tdj.startswith("Nacsport") and len(gardiens_tdj) > 1:
        gardien_tdj = st.selectbox("Gardien qui a joué (utilisé seulement s'il n'a pas de bouton dans Nacsport)",
                                   list(gardiens_tdj))

if sections_club is not None and source_tdj == "Aucun":
    sections_club.discard("temps_jeu")
if not sections_basic:
    st.warning("Coche au moins une partie du rapport Basic.")
generer = st.button("Générer le rapport", type="primary", disabled=not (raw_file and compo_file and goals_file))

if not (raw_file and compo_file and goals_file):
    st.info("Upload les 3 fichiers pour activer la génération.")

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
        dossier_png = os.path.join(tmp, "cartes_png")
        os.makedirs(dossier_png)

        output_pdf = os.path.join(tmp, "rapport.pdf")
        match_info = {"saison": saison, "journee": journee_label, "competition": competition}

        try:
            with st.spinner("Génération en cours..."):
                _, alertes, ic = render(raw_path, compo_path, match_info, output_pdf,
                                        goals_db_path=goals_path, journee_num=journee_in,
                                        xml_path=xml_path, dossier_png=dossier_png, tj_path=tj_path,
                                        equipe_analysee=equipe_analysee)
            with open(output_pdf, "rb") as f:
                pdf_complet = f.read()
            # Version cochée : même rapport sans les pages décochées, numérotation resserrée.
            # La version complète (vérifiée, lue par le site D1) reste à part.
            tout_basic = {k for k, _, _ in CONTENU_BASIC if dispo_basic.get(k, True)}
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
                        tdj_res = tdj.depuis_nacsport(xml_path, equipe_analysee, gardiens_tdj, gardien_tdj)
                except Exception as e:
                    tdj_res, erreur_tdj = None, str(e)
            club_story, club_post = None, None
            if equipe_analysee and niveau != "Basic":
                try:
                    with st.spinner("Rapport club en cours..."):
                        chemin_club = os.path.join(tmp, "rapport_club.pdf")
                        ctx_club = rapport_club.generer(raw_path, compo_path, equipe_analysee, chemin_club,
                                             saison=saison.replace("Saison ", ""), goals_db_path=goals_path,
                                             journee_num=journee_in, competition=competition.title(),
                                             xml_path=xml_path, sortie_html=chemin_club.replace(".pdf", ".html"),
                                             tdj=tdj_res, passes_db_path=passes_path, couleurs_club=couleurs_choisies,
                                             sections=sections_club)
                        if niveau == "Premium" and xml_path and "cartes" in (sections_club or set()):
                            try:
                                rapport_club.ajouter_cartes(chemin_club, xml_path, ctx_club)
                            except Exception as e_:
                                controles_rc_premium = f"À corriger : Premium, cartes non ajoutées ({e_})"
                            else:
                                controles_rc_premium = None
                        else:
                            controles_rc_premium = None
                        controles_rc = controles_club.tout(ctx_club, raw_path, xml_path, tdj_res, compo_path)
                        if controles_rc_premium:
                            controles_rc = [controles_rc_premium] + controles_rc
                        with open(chemin_club, "rb") as f:
                            club_pdf = f.read()
                        with open(chemin_club.replace(".pdf", ".html"), "rb") as f:
                            club_html = f.read()
                        c1_ = rapport_club.couleurs(equipe_analysee, couleurs_choisies)[0]
                        club_story = story.zip_a4(club_pdf, "story", c1_)
                        club_post = story.zip_a4(club_pdf, "post", c1_)
                except Exception as e:
                    erreur_club = str(e)
            # Gardé en mémoire : les boutons de téléchargement restent après un clic
            st.session_state["resultat"] = dict(story=story_zip, erreur_story=erreur_story,
                club=club_pdf, club_html=club_html, erreur_club=erreur_club, controles_rc=controles_rc, tdj=tdj_res, erreur_tdj=erreur_tdj,
                club_story=club_story, club_post=club_post, niveau=niveau,
                club_nom=nom_fichier(match_info).replace(".pdf", "_club.pdf"),
                post=post_zip, erreur_post=erreur_post,
                pdf=pdf_bytes, pdf_complet=pdf_complet if partiel else None, nom=nom_fichier(match_info), zip=zip_bytes, alertes=alertes, cartes=ic,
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
    n_xml = ic["pages"] + ic.get("pages_extras", 0) + (1 if ic.get("pdf_tj") else 0)
    st.success("Rapport généré." + (f" {n_xml} pages d'analyse ajoutées." if n_xml else ""))
    if ic.get("erreur_tj"):
        st.error("Page temps de jeu non ajoutée :\n\n" + ic["erreur_tj"])
    # Contrôles : feuille brute, puis cartes
    for al in res["alertes"]:
        st.warning(al)
    if ic["erreur_xml"]:
        st.error("Cartes non ajoutées, XML inutilisable :\n\n" + ic["erreur_xml"])
    if ic["erreurs"]:
        st.error("Actions sans position (point absent de la carte), à corriger dans Nacsport :\n\n"
                 + "\n".join(f"- {e}" for e in ic["erreurs"]))
    if ic["alertes"]:
        st.warning("Écarts entre le XML et la feuille brute :\n\n"
                   + "\n".join(f"- {e}" for e in ic["alertes"]))
    if ic.get("alertes_tags"):
        st.warning("Tags à vérifier dans Nacsport :\n\n" + "\n".join(f"- {e}" for e in ic["alertes_tags"]))
    for info in ic["infos"]:
        st.info(info)
    if res["avec_xml"] and ic["pages"] and not (ic["erreurs"] or ic["alertes"] or ic.get("alertes_tags")):
        st.success("Cartes : chaque action a son point et les chiffres collent à la feuille brute.")
    # Vérification finale : relecture complète du PDF
    if ic.get("verif_erreurs"):
        st.error(f"Vérification finale : {len(ic['verif_erreurs'])} problème(s) dans le PDF, à corriger avant "
                 "publication :\n\n" + "\n".join(f"- {e}" for e in ic["verif_erreurs"]))
    elif "verif_erreurs" in ic:
        st.success(f"Vérification finale : {ic['nb_pages']} pages relues, numérotation, chiffres et lecture "
                   "par le site D1 conformes.")
    if ic.get("verif_alertes"):
        st.warning("À vérifier :\n\n" + "\n".join(f"- {e}" for e in ic["verif_alertes"]))
    # Nom : J01_LAVAL-NICE (domicile-extérieur)
    st.download_button("Télécharger le PDF" + (" (contenu coché)" if res.get("pdf_complet") else ""), data=res["pdf"],
                       file_name=res["nom"], mime="application/pdf")
    if res.get("pdf_complet"):
        # le site D1 lit le rapport complet : c'est celui-là qu'on dépose dans rapport/
        st.download_button("Télécharger la version complète pour le site D1", data=res["pdf_complet"],
                           file_name=res["nom"], mime="application/pdf")
    if res.get("erreur_tdj"):
        st.error(f"Temps de jeu non ajouté au rapport club : {res['erreur_tdj']}")
    if res.get("tdj"):
        T = res["tdj"]
        c = T.get("controles")
        with st.expander(f"Temps de jeu ({T['source']} · {T['precision']})", expanded=bool(T["alertes"])):
            for al in T["alertes"]:
                st.warning(al)
            st.dataframe(tdj.tableau(T), hide_index=True, use_container_width=True)
            if c:
                st.caption(f"Somme des joueurs : {tdj.mmss(c['somme'])} (200:00 attendu) · jeu brut 1re MT "
                           f"{tdj.mmss(c['brut'][1])} (k = {c['k'][1]:.3f}) · 2e MT {tdj.mmss(c['brut'][2])} "
                           f"(k = {c['k'][2]:.3f})")
                a_corriger = [dict(MT=x["mt"], **{"Temps vidéo": x["video"], "Durée (s)": x["duree"],
                                                  "Problème": x.get("detail", "trou sans phase ni Sortie de Jeu")})
                              for x in c["ecarts"] + c["pp_moments"] + c["trous"]]
                if a_corriger:
                    st.markdown("**À vérifier dans Nacsport**")
                    st.dataframe(a_corriger, hide_index=True, use_container_width=True)
            st.download_button("Télécharger le temps de jeu (CSV, format commun)", data=tdj.csv(T).encode("utf-8"),
                               file_name=f"TDJ_{T['equipe']}_{T['source']}.csv", mime="text/csv")
    if res.get("club") is not None and "controles_rc" in res:
        cc = res["controles_rc"]
        corr = [c for c in cc if c.startswith("À corriger")]
        if corr:
            st.error("Rapport club, à corriger avant envoi :\n\n" + "\n".join(f"- {c}" for c in corr))
        if len(cc) > len(corr):
            st.warning("Rapport club, à vérifier dans Nacsport :\n\n" + "\n".join(f"- {c}" for c in cc if c not in corr))
        if not cc:
            st.success("Rapport club : tous les contrôles sont bons.")
    if res.get("erreur_club"):
        st.error(f"Rapport club non créé : {res['erreur_club']}")
    bloque = bool([c for c in res.get("controles_rc", []) if c.startswith("À corriger")]) and not st.checkbox(
        "Les erreurs « À corriger » du rapport club sont corrigées dans Nacsport ou vérifiées : débloquer le rapport club")
    if res.get("club"):
        st.download_button("Télécharger le rapport club (PDF A4)", data=res["club"], disabled=bloque,
                           file_name=res.get("club_nom") or "rapport_club.pdf", mime="application/pdf")
    if res.get("club_html"):
        # à ouvrir dans Chrome : on clique sur un texte pour le changer, puis « Enregistrer en PDF »
        st.download_button("Télécharger le rapport club modifiable (à ouvrir dans Chrome)", data=res["club_html"],
                           disabled=bloque,
                           file_name=(res.get("club_nom") or "rapport_club.pdf").replace(".pdf", "_modifiable.html"),
                           mime="text/html")
    if res.get("club_post"):
        st.download_button("Télécharger le rapport club en post Instagram (images 4:5, zip)", data=res["club_post"], disabled=bloque,
                           file_name=(res.get("club_nom") or "rapport_club.pdf").replace(".pdf", "_post.zip"), mime="application/zip")
    if res.get("club_story"):
        st.download_button("Télécharger le rapport club en story Instagram (images 9:16, zip)", data=res["club_story"], disabled=bloque,
                           file_name=(res.get("club_nom") or "rapport_club.pdf").replace(".pdf", "_story.zip"), mime="application/zip")
    if res.get("club"):
        # aperçu privé du rapport club, page par page (il ne part jamais sur le site D1)
        with st.expander("Aperçu du rapport club"):
            import pymupdf
            for page_ in pymupdf.open(stream=res["club"], filetype="pdf"):
                pix_ = page_.get_pixmap(matrix=pymupdf.Matrix(1.4, 1.4), alpha=False)
                st.image(pix_.tobytes("png"), use_container_width=True)
    # même rapport en images 1080 x 1920 pour les stories Instagram (une image par page)
    # post Instagram (carrousel 4:5, 1080 x 1350) + légende prête à coller
    if res.get("erreur_post"):
        st.error(f"Format post non créé : {res['erreur_post']}")
    if res.get("post"):
        st.download_button("Télécharger le post Insta (carrousel 4:5, 1080 x 1350)", data=res["post"],
                           file_name=res["nom"].replace(".pdf", "_post.zip"), mime="application/zip")
    if (res.get("cartes") or {}).get("legende"):
        st.caption("Légende du post (bouton copier en haut à droite du cadre)")
        st.code(res["cartes"]["legende"], language=None, wrap_lines=True)
    if res.get("erreur_story"):
        st.error(f"Format story non créé : {res['erreur_story']}")
    if res.get("story"):
        st.download_button("Télécharger le format story Insta (1080 x 1920)", data=res["story"],
                           file_name=res["nom"].replace(".pdf", "_story.zip"), mime="application/zip")
    if res.get("json"):
        # à déposer dans le dossier rapport/ du site, à côté du PDF (même nom)
        st.download_button("Télécharger les données pour le site (.json)", data=res["json"].encode("utf-8"),
                           file_name=res["nom"].replace(".pdf", ".json"), mime="application/json")
    if ic.get("erreur_json"):
        st.error("Données pour le site non créées :\n\n" + ic["erreur_json"])
    if res["zip"]:
        st.download_button("Télécharger les cartes en images (site)", data=res["zip"],
                           file_name=res["nom"].replace(".pdf", "_cartes.zip"), mime="application/zip")
