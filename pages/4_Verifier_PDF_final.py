"""
Page « Vérifier un PDF final » : seconde vérification du PDF que tu envoies (club, Basic, NC, bilan).

Le PDF généré porte son empreinte (empreinte.py). Tu déposes le PDF final, retouché ou non :
il est relu chiffre par chiffre, mot par mot et pixel par pixel contre le rapport contrôlé à la génération,
puis contre les règles d'écriture du projet. Si le PDF final a perdu l'empreinte (export depuis le HTML,
autre logiciel), dépose aussi le PDF généré par l'appli.
Rien n'est gardé ni mis en ligne : les fichiers restent le temps de la page.
"""
import importlib
import os
import tempfile

import numpy as np
import pymupdf
import streamlit as st

import empreinte
import garde_fous
for _m in (empreinte, garde_fous):
    importlib.reload(_m)

st.set_page_config(page_title="Vérifier un PDF final", page_icon="🔎", layout="wide")
st.title("Vérifier un PDF final")
st.caption("Dernier contrôle avant d'envoyer : chaque chiffre, chaque mot, chaque pixel du PDF final "
           "contre le rapport contrôlé à la génération. Rien n'est gardé ni mis en ligne.")

final = st.file_uploader("PDF final, celui que tu vas envoyer", type=["pdf"])
genere = st.file_uploader("PDF généré par l'appli (seulement si le PDF final n'a plus son empreinte)", type=["pdf"])

if final:
    d = tempfile.mkdtemp()
    pf = os.path.join(d, "final.pdf")
    open(pf, "wb").write(final.getvalue())
    ref = empreinte.lire(pf)
    if genere:
        pg = os.path.join(d, "genere.pdf")
        open(pg, "wb").write(genere.getvalue())
        ref = empreinte.lire(pg) or ref
    if not ref:
        st.error("Pas d'empreinte dans ce PDF : il ne vient pas de l'appli, ou il a été réexporté. "
                 "Dépose aussi le PDF généré par l'appli pour comparer.")
        st.stop()
    msgs, zones = empreinte.comparer(pf, ref, garde_fous.relire_pdf)
    cor = [m for m in msgs if m.startswith(empreinte.COR)]
    ver = [m for m in msgs if m.startswith(empreinte.VER)]
    ok = [m for m in msgs if m.startswith(empreinte.OK)]
    if cor:
        st.error(f"{len(cor)} point(s) à corriger : ne l'envoie pas tel quel.")
        for m in cor:
            st.markdown(f"- {m.removeprefix(empreinte.COR)}")
    if ver:
        st.warning(f"{len(ver)} point(s) à vérifier : retouches volontaires ? Confirme chacune.")
        coches = [st.checkbox(m.removeprefix(empreinte.VER), key=f"v{k}") for k, m in enumerate(ver)]
    else:
        coches = []
    for m in ok:
        st.success(m.removeprefix(empreinte.OK))
    if not cor and all(coches):
        st.success("PDF prêt à envoyer.")
    # pages changées, zones encadrées en rouge
    if zones:
        st.subheader("Pages changées depuis la génération")
        doc = pymupdf.open(pf)
        cols = st.columns(3)
        for k, (n, boites) in enumerate(sorted(zones.items())):
            page = doc[n - 1]
            for x0, y0, x1, y1 in boites:
                r = page.rect
                page.draw_rect(pymupdf.Rect(x0 * r.width - 2, y0 * r.height - 2, x1 * r.width + 2, y1 * r.height + 2),
                               color=(1, 0, 0), width=1.2)
            pix = page.get_pixmap(dpi=70)
            cols[k % 3].image(np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n),
                              caption=f"page {n:02d}", use_container_width=True)
