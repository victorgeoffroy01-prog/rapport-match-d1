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
import scanner.saison_base as SSB
import scanner.bilan as SBi
import scanner.documents as SD
for _m in (SK, SL, SS, SBa, SSB, SBi, SD):
    importlib.reload(_m)

st.set_page_config(page_title="Scanner indépendant", page_icon="🔬", layout="wide")
st.title("Scanner indépendant")
st.caption("Deuxième filtre : relit le PDF et recalcule chaque stat à zéro depuis le XML, avec un code séparé du générateur. "
           "Rien n'est gardé ni mis en ligne.")

DEPOT_BASE = "victorgeoffroy01-prog/d1-futsal-2026"
BASE_FICHIERS = ["But_D1_26_27.xlsx", "PasseD_26_27.xlsx", "Feuilles_D1_26_27.xlsx", "D1_Fiches_Clubs_Joueurs_26_27.xlsx"]


@st.cache_data(ttl=120, show_spinner="Lecture de la base du site...")
def base_github():
    import urllib.request
    out = {}
    for f in BASE_FICHIERS:
        u = f"https://raw.githubusercontent.com/{DEPOT_BASE}/main/{urllib.request.quote(f)}"
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "rapport-match-d1"}), timeout=25) as r:
            out[f] = r.read()
    return out


def afficher(res, cle):
    fin, corps = res[-1], res[:-1]          # la dernière ligne est le bilan
    cor = [m for m in corps if m.startswith(SS.COR)]
    ver = [m for m in corps if m.startswith(SS.VER)]
    if cor:
        st.error(f"{len(cor)} erreur(s) : ne l'envoie pas tel quel.")
        for m in cor:
            st.markdown(f"- {m.removeprefix(SS.COR)}")
    coches = []
    if ver:
        st.warning(f"{len(ver)} point(s) que le scanner ne peut pas trancher seul : coche chacun après vérification.")
        coches = [st.checkbox(m.removeprefix(SS.VER), key=f"{cle}{k}") for k, m in enumerate(ver)]
    st.info(fin.removeprefix(SS.OK).removeprefix(SS.COR))
    if not cor and all(coches):
        st.success("Scanner : aucun écart avec la source sur tout ce qu'il a relu.")


mode = st.radio("Document à scanner", ["Rapport de match (avec le XML Nacsport)",
                                        "Document de saison : dossier adversaire, état des lieux, bilan de mi-saison"], index=0)

if mode.startswith("Document de saison"):
    st.caption("Exporte le document en PDF (depuis le générateur ou le canevas), puis dépose-le. Le scanner relit chaque page, "
               "recalcule chaque chiffre depuis la base (buts, passes, feuilles de match, fiches) avec son propre code, "
               "et liste ce qui ne vient pas de la base (saisons passées, rapports de match, règlement) pour que tu le vérifies.")
    doc = st.file_uploader("PDF du document", type=["pdf"], key="doc_saison")
    src = st.radio("Base", ["Celle du site (GitHub d1-futsal-2026)", "Mes fichiers Excel"], horizontal=True)
    fichiers_base = None
    if src.startswith("Celle du site"):
        try:
            fichiers_base = base_github()
        except Exception as e:
            st.error(f"Base du site illisible : {type(e).__name__} : {e}. Dépose tes fichiers Excel à la place.")
    else:
        up = st.file_uploader("But, PasseD, Feuilles et Fiches (xlsx)", type=["xlsx"], accept_multiple_files=True)
        noms = {f.name: f.getvalue() for f in (up or [])}
        manque = [f for f in BASE_FICHIERS if f not in noms]
        if manque:
            st.info("Il manque : " + ", ".join(manque))
        else:
            fichiers_base = noms
    if doc and fichiers_base:
        jour = st.number_input("Données jusqu'à la journée (0 = celle écrite dans le document)", 0, 22, 0)
        if st.button("Scanner le document", type="primary"):
            d = tempfile.mkdtemp()
            chemins = []
            for f in BASE_FICHIERS:
                open(os.path.join(d, f), "wb").write(fichiers_base[f])
                chemins.append(os.path.join(d, f))
            pp = os.path.join(d, "doc.pdf")
            open(pp, "wb").write(doc.getvalue())
            with st.spinner("Relecture et recalcul..."):
                try:
                    st.session_state["scan_doc"] = SD.scanner_document(pp, tuple(chemins), jour or None)
                except Exception as e:
                    st.error(f"Le scanner n'a pas pu lire ce document : {type(e).__name__} : {e}")
                    st.stop()
        if st.session_state.get("scan_doc"):
            afficher(st.session_state["scan_doc"], "sd")
    st.stop()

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
        afficher(res, "sv")
