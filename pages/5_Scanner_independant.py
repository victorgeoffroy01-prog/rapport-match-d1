"""
Page « Scanner indépendant » : deuxième filtre, séparé du générateur.

Tu déposes le PDF que tu vas envoyer et le XML Nacsport du match. Le scanner relit le PDF et recalcule chaque stat
à zéro depuis le XML avec son propre code (dossier scanner/, qui n'importe rien du générateur), puis compare
nombre par nombre. Il dit aussi ce qu'il n'a pas pu relire : rien n'est passé sous silence.
Rien n'est gardé ni mis en ligne.
"""
import importlib
import os
import tempfile
from collections import Counter

import streamlit as st

import scanner.calcul as SK
import scanner.lecture as SL
import scanner.scan as SS
import scanner.basic as SBa
for _m in (SK, SL, SS, SBa):
    importlib.reload(_m)

st.set_page_config(page_title="Scanner indépendant", page_icon="🔬", layout="wide")
st.title("Scanner indépendant")
st.caption("Deuxième filtre : relit le PDF et recalcule chaque stat à zéro depuis le XML, avec un code séparé du générateur. "
           "Rien n'est gardé ni mis en ligne.")

c1, c2 = st.columns(2)
pdf = c1.file_uploader("PDF à envoyer", type=["pdf"])
xml = c2.file_uploader("XML Nacsport du match", type=["xml"])

if pdf and xml:
    d = tempfile.mkdtemp()
    pp, px = os.path.join(d, "r.pdf"), os.path.join(d, "m.xml")
    open(pp, "wb").write(pdf.getvalue())
    open(px, "wb").write(xml.getvalue())
    # équipes du XML : dernier mot des phases de jeu
    import xml.etree.ElementTree as ET
    eqs = Counter()
    for i in ET.parse(px).getroot().find("ALL_INSTANCES"):
        c = SK.n(i.findtext("code"))
        for ty in SK.TYPES:
            if c.startswith(ty + " "):
                eqs[c[len(ty) + 1:]] += 1
    choix = [e for e, _ in eqs.most_common()]
    if len(choix) < 2:
        st.error("Le XML n'a pas deux équipes avec des phases de jeu.")
        st.stop()
    import pymupdf as _pm
    basic = any(t.strip() == "STATISTIQUES COLLECTIVES" for pg in _pm.open(pp) for t in pg.get_text().split("\n")[:3])
    if basic:
        st.caption("Rapport Basic : les deux équipes sont lues sur la couverture.")
    e1, e2, e3 = st.columns(3)
    eq = e1.selectbox("Équipe du rapport (code du XML)", choix, index=0)
    adv = e2.selectbox("Adversaire (code du XML)", [c for c in choix if c != eq], index=0)
    cov = e3.radio("Le XML couvre", ["Le match entier", "La 1re mi-temps seulement", "La 2e mi-temps seulement"], index=0)
    seule = {"Le match entier": None, "La 1re mi-temps seulement": 1, "La 2e mi-temps seulement": 2}[cov]
    if st.button("Scanner le PDF", type="primary"):
        with st.spinner("Relecture et recalcul..."):
            try:
                res = SS.scanner(pp, px, eq, adv, seule)
            except Exception as e:
                st.error(f"Le scanner n'a pas pu lire ce PDF ou ce XML : {type(e).__name__} : {e}")
                st.stop()
        st.session_state["scan"] = res
    res = st.session_state.get("scan")
    if res:
        fin, corps = res[-1], res[:-1]          # la dernière ligne est le bilan
        cor = [m for m in corps if m.startswith(SS.COR)]
        ver = [m for m in corps if m.startswith(SS.VER)]
        if cor:
            st.error(f"{len(cor)} erreur(s) : ne l'envoie pas tel quel.")
            for m in cor:
                st.markdown(f"- {m.removeprefix(SS.COR)}")
        if ver:
            st.warning(f"{len(ver)} point(s) que le scanner ne peut pas trancher seul : coche chacun après vérification.")
            coches = [st.checkbox(m.removeprefix(SS.VER), key=f"sv{k}") for k, m in enumerate(ver)]
        else:
            coches = []
        st.info(fin.removeprefix(SS.OK).removeprefix(SS.COR))
        if not cor and all(coches):
            st.success("Scanner : aucun écart entre le PDF et le XML sur tout ce qu'il a relu.")
