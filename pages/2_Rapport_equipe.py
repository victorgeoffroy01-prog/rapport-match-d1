"""
Page « Rapport d'équipe » : sélection ou match sans boutons joueurs (ex. Nouvelle-Calédonie).
Tout vient du XML Nacsport. Minutes des buts calculées sur le temps de jeu effectif. Rapport privé, pour le staff.
"""
import hashlib
import importlib
import os
import re
import tempfile

import streamlit as st

import controles_equipe
import equipe_xml
import rapport_equipe
import controles_chiffres
import controles_tags
import empreinte
import nc_rapport
import zones
for _m in (zones, controles_tags, controles_chiffres, empreinte, equipe_xml, controles_equipe, nc_rapport, rapport_equipe):
    importlib.reload(_m)

st.set_page_config(page_title="Rapport d'équipe", page_icon="🥅", layout="wide")
st.title("Rapport d'équipe (sans joueurs)")
st.caption("Pour une sélection ou un match tagué sans boutons joueurs. Rien n'est mis en ligne d'ici.")

c1, c2 = st.columns(2)
with c1:
    xml = st.file_uploader("XML Nacsport du match", type=["xml"])
    feuille = st.file_uploader("Feuille Nacsport (.xlsx), pour vérifier qu'elle colle au XML", type=["xlsx"])
    logo = st.file_uploader("Logo de ton équipe (PNG)", type=["png"])
    logo_adv = st.file_uploader("Logo de l'adversaire (PNG, facultatif)", type=["png"])
with c2:
    nom_eq = st.text_input("Nom affiché de ton équipe", "NOUVELLE-CALÉDONIE")
    eq = st.text_input("Code de ton équipe dans les tags", "NC")
    adv = st.text_input("Nom affiché de l'adversaire", "")
    adv_code = st.text_input("Code de l'adversaire dans les tags", "ADV")
    type_match = st.text_input("Type de match", "Match de préparation")
    date = st.text_input("Date (facultatif)", "")
    accent = st.color_picker("Couleur principale", "#EF3B30")
    duree = st.radio("Le XML couvre", ["Le match entier", "La 1re mi-temps seulement", "La 2e mi-temps seulement"], horizontal=True)
seule = {"Le match entier": None, "La 1re mi-temps seulement": 1, "La 2e mi-temps seulement": 2}[duree]

if st.button("Générer", type="primary", disabled=not (xml and adv.strip())):
    d = tempfile.mkdtemp()
    xp = os.path.join(d, "m.xml"); open(xp, "wb").write(xml.getvalue())
    fp = None
    if feuille:
        fp = os.path.join(d, "f.xlsx"); open(fp, "wb").write(feuille.getvalue())
    try:
        ctrl = controles_equipe.tout(xp, eq.strip(), adv_code.strip(), fp, seule)
        pdf = os.path.join(d, "r.pdf")
        R = rapport_equipe.generer(xp, pdf, eq.strip(), adv_code.strip(), nom_eq.strip().upper(), adv.strip().upper(), type_match.strip(),
                                   date.strip(), logo.getvalue() if logo else None, logo_adv.getvalue() if logo_adv else None, accent, seule)
        import scanner.branche as SB
        ctrl = ctrl + R["relecture"] + SB.messages(pdf, xp, eq.strip(), adv_code.strip(), seule)   # second filtre, code indépendant
        nom = re.sub(r"[^A-Za-z0-9]+", "-", f"{eq}-{adv}".upper()).strip("-") + ".pdf"
        st.session_state["equipe"] = dict(pdf=open(pdf, "rb").read(), ctrl=ctrl, nom=nom, gen=st.session_state.get("equipe", {}).get("gen", 0) + 1,
                                          score=(R['S'][eq.strip()]['buts'], R['S'][adv_code.strip()]['buts']))
    except Exception as e:
        st.error(f"Erreur : {e}")

res = st.session_state.get("equipe")
if res:
    st.subheader(f"{res['nom'][:-4]} ({res['score'][0]}-{res['score'][1]})")
    err = [c.removeprefix("À corriger : ") for c in res["ctrl"] if c.startswith("À corriger : ")]
    ver = [c.removeprefix("À vérifier : ") for c in res["ctrl"] if not c.startswith("À corriger : ")]
    cle = lambda t: f"eq_{res['gen']}_{hashlib.md5(t.encode()).hexdigest()}"
    restent = 0
    if err:
        st.error(f"{len(err)} erreur(s). Corrige dans Nacsport, réexporte et régénère. Ne coche que si tu as revu l'action.")
        for e in err:
            restent += not st.checkbox(e, key=cle(e))
    if ver:
        with st.expander(f"À vérifier à la vidéo ({len(ver)})", expanded=True):
            st.markdown("\n".join(f"- {a}" for a in ver))
        restent += not st.checkbox("J'ai vérifié ces points", key=cle("\n".join(ver)))
    if restent:
        st.warning(f"Téléchargement bloqué : {restent} point(s) à traiter ci-dessus.")
    else:
        st.success("Tous les contrôles sont passés." if not (err or ver) else "Tous les points sont traités.")
    st.download_button("PDF A4 (staff)", data=res["pdf"], file_name=res["nom"], mime="application/pdf", disabled=restent > 0)
