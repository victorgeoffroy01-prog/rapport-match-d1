"""
Section Nouvelle-Calédonie (comme la section des Bleus) : rapports staff collectifs de chaque match et bilan de tous les matchs.
Rien n'est stocké ni mis en ligne : tu déposes les fichiers à chaque fois, le bilan se refait avec ce que tu déposes.
"""
import hashlib
import importlib
import os
import re
import tempfile

import streamlit as st

import bilan_equipe
import controles_equipe
import equipe_xml
import rapport_equipe
import controles_chiffres
import controles_tags
import empreinte
import nc_rapport
import zones
# rechargés à chaque passage : après un Pull, les modules déjà en mémoire ne gardent pas une ancienne version
for _m in (zones, controles_tags, controles_chiffres, empreinte, equipe_xml, controles_equipe, nc_rapport, rapport_equipe, bilan_equipe):
    importlib.reload(_m)

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOM, EQ, ADV, ROUGE = "NOUVELLE-CALÉDONIE", "NC", "ADV", "#FF1F15"
LOGO = open(os.path.join(ICI, "assets", "nc_logo.png"), "rb").read()
TYPES = ["Match de préparation", "Match d'entraînement", "Match de qualification", "Match de tournoi"]
DUREES = {"Match entier": None, "1re mi-temps seulement": 1, "2e mi-temps seulement": 2}

st.set_page_config(page_title="Nouvelle-Calédonie", page_icon="🇳🇨", layout="wide")
st.title("Sélection Nouvelle-Calédonie")
st.caption("Rapports staff, collectif seulement. Codes des tags : NC et ADV. Rien n'est stocké ni mis en ligne.")
titre = st.text_input("Titre du bilan", "Bilan des matchs de préparation")
n = st.number_input("Nombre de matchs", 1, 10, 3)

matchs = []
for i in range(int(n)):
    with st.expander(f"Match {i + 1}", expanded=True):
        c1, c2, c3 = st.columns(3)
        xml = c1.file_uploader("XML Nacsport", type=["xml"], key=f"x{i}")
        fe = c1.file_uploader("Feuille Nacsport (.xlsx)", type=["xlsx"], key=f"f{i}")
        adv = c2.text_input("Adversaire", key=f"a{i}")
        typ = c2.selectbox("Type de match", TYPES, key=f"t{i}")
        date = c3.text_input("Date (facultatif)", key=f"d{i}")
        dur = c3.radio("Le XML couvre", list(DUREES), key=f"u{i}")
        matchs.append(dict(xml=xml, fe=fe, adv=adv.strip().upper(), type=typ, date=date.strip(), seule=DUREES[dur]))

base = st.file_uploader("Base buteurs NC (Buteurs_NC.xlsx, facultatif) : origines confrontées aux phases taguées", type=["xlsx"])


def base_nc(adv):
    """Buts de la base pour ce match (feuille « BUT NC », colonne adversaire), au format des contrôles."""
    if not base:
        return None
    import io
    import openpyxl
    ws = openpyxl.load_workbook(io.BytesIO(base.getvalue()), data_only=True)["BUT NC"]
    lignes = list(ws.iter_rows(values_only=True))
    h = {k: i for i, k in enumerate(lignes[0])}
    out = {EQ: [], ADV: []}
    for r in lignes[1:]:
        if r[h["adversaire"]] and str(r[h["adversaire"]]).strip().upper() == adv:
            cote = EQ if str(r[h["equipe_marque"]]).upper().startswith("NOUVELLE") else ADV
            out[cote].append(dict(minute=r[h["minute"]], origine=r[h["origine_but"]] or "", joueur=r[h["joueur"]] or ""))
    return out if out[EQ] or out[ADV] else None


prets = [m for m in matchs if m["xml"] and m["adv"]]
if st.button("Contrôler et générer", type="primary", disabled=not prets):
    d = tempfile.mkdtemp(); res = []
    for j, m in enumerate(prets):
        xp = os.path.join(d, f"{j}.xml"); open(xp, "wb").write(m["xml"].getvalue())
        fp = None
        if m["fe"]:
            fp = os.path.join(d, f"{j}.xlsx"); open(fp, "wb").write(m["fe"].getvalue())
        try:
            ctrl = controles_equipe.tout(xp, EQ, ADV, fp, m["seule"], base_nc(m["adv"]))
            pdf = os.path.join(d, f"{j}.pdf")
            R = rapport_equipe.generer(xp, pdf, EQ, ADV, NOM, m["adv"], m["type"], m["date"], LOGO, None, ROUGE, m["seule"])
            nom = re.sub(r"[^A-Za-z0-9]+", "-", f"NC-{m['adv']}").upper().strip("-") + ".pdf"
            import scanner.branche as SB
            scan_ = SB.messages(pdf, xp, EQ, ADV, m["seule"])          # second filtre, code indépendant du générateur
            res.append(dict(adv=m["adv"], ctrl_tags=ctrl, ctrl=ctrl + R["relecture"] + scan_, pdf=open(pdf, "rb").read(), nom=nom, xml=xp, type=m["type"],
                            date=m["date"], seule=m["seule"], score=(R["S"][EQ]["buts"], R["S"][ADV]["buts"]),
                            pdf_path=pdf, bilan_auto=R["bilan_auto"], bilan_edite=None))
        except Exception as e:
            st.error(f"{m['adv']} : {e}")
    if res:
        bp = os.path.join(d, "bilan.pdf")
        try:
            bilan_equipe.bilan([dict(xml=r["xml"], adv=r["adv"], type=r["type"], date=r["date"], seule=r["seule"]) for r in res], bp, EQ, ADV, NOM, titre, LOGO, ROUGE)
            bil = open(bp, "rb").read()
        except Exception as e:
            st.error(f"Bilan : {e}"); bil = None
        st.session_state["nc"] = dict(res=res, bilan=bil, gen=st.session_state.get("nc", {}).get("gen", 0) + 1)

def bilan_page2(r, S):
    """Bilan de la page 2 écrit à la main, comme pour le rapport club D1 : on part de la proposition automatique,
    on modifie, on régénère ce match."""
    import pandas as pd
    with st.expander(f"Bilan de la page 2 ({r['adv']})", expanded=False):
        st.caption("Chiffre en gros (facultatif) + texte. 3 lignes maximum par colonne. Puis « Générer le rapport final ». "
                   "Les chiffres écrits ici ne sont pas vérifiés : ils sortent en « à vérifier ».")

        def _tab(liste):
            return pd.DataFrame([{"Chiffre": str(x_.get("n", "")), "Texte": x_.get("texte", "")} for x_ in liste]
                                or [{"Chiffre": "", "Texte": ""}])
        cfg_ = {"Chiffre": st.column_config.TextColumn("Chiffre", width="small", max_chars=6),
                "Texte": st.column_config.TextColumn("Texte", width="large", max_chars=140)}
        bp, bm = r.get("bilan_edite") or r["bilan_auto"]
        k_ = f"{S['gen']}_{r['adv']}"
        k1, k2 = st.columns(2)
        with k1:
            st.caption("Ce qui a marché")
            ed_plus = st.data_editor(_tab(bp), num_rows="dynamic", column_config=cfg_, hide_index=True,
                                     use_container_width=True, key=f"bp_{k_}")
        with k2:
            st.caption("Là où ça a péché")
            ed_moins = st.data_editor(_tab(bm), num_rows="dynamic", column_config=cfg_, hide_index=True,
                                      use_container_width=True, key=f"bm_{k_}")

        def _lignes(df):
            return [dict(n=str(x_["Chiffre"] or "").strip(), texte=str(x_["Texte"] or "").strip())
                    for _, x_ in df.iterrows() if str(x_["Texte"] or "").strip() and str(x_["Texte"]) != "None"]
        lp, lm = _lignes(ed_plus), _lignes(ed_moins)
        trop_ = len(lp) > 3 or len(lm) > 3
        if trop_:
            st.warning("3 lignes maximum par colonne, sinon ça sort de la page.")
        g1, g2 = st.columns(2)
        refaire = g1.button("Générer le rapport final", type="primary", use_container_width=True,
                            disabled=trop_ or not (lp or lm), key=f"gf_{k_}")
        remettre = g2.button("Remettre le bilan automatique", use_container_width=True, key=f"ra_{k_}")
        if refaire or remettre:
            with st.spinner("Rapport final en cours..."):
                try:
                    R = rapport_equipe.generer(r["xml"], r["pdf_path"], EQ, ADV, NOM, r["adv"], r["type"], r["date"], LOGO, None, ROUGE,
                                               r["seule"], None if remettre else (lp, lm))
                except Exception as e:
                    st.error(f"Rapport : {e}")
                    return
            r["pdf"] = open(r["pdf_path"], "rb").read()
            import scanner.branche as SB
            r["ctrl"] = r["ctrl_tags"] + R["relecture"] + SB.messages(r["pdf_path"], r["xml"], EQ, ADV, r["seule"])
            r["bilan_edite"] = None if remettre else (lp, lm)
            for k in (f"bp_{k_}", f"bm_{k_}"):
                st.session_state.pop(k, None)
            st.rerun()
        if r.get("bilan_edite"):
            st.success("Bilan écrit à la main dans le PDF.")


S = st.session_state.get("nc")
if S:
    tous_ok = True
    for r in S["res"]:
        st.subheader(f"{NOM} {r['score'][0]}-{r['score'][1]} {r['adv']}")
        err = [c.removeprefix("À corriger : ") for c in r["ctrl"] if c.startswith("À corriger : ")]
        ver = [c.removeprefix("À vérifier : ") for c in r["ctrl"] if not c.startswith("À corriger : ")]
        cle = lambda t: f"nc_{S['gen']}_{r['adv']}_{hashlib.md5(t.encode()).hexdigest()}"
        restent = 0
        if err:
            st.error(f"{len(err)} erreur(s). Corrige dans Nacsport, réexporte et régénère.")
            for e in err:
                restent += not st.checkbox(e, key=cle(e))
        if ver:
            with st.expander(f"À vérifier à la vidéo ({len(ver)})", expanded=True):
                st.markdown("\n".join(f"- {a}" for a in ver))
            restent += not st.checkbox("J'ai vérifié ces points", key=cle("\n".join(ver)))
        if restent:
            st.warning(f"Téléchargement bloqué : {restent} point(s) à traiter.")
            tous_ok = False
        else:
            st.success("Tous les contrôles sont passés." if not (err or ver) else "Tous les points sont traités.")
        bilan_page2(r, S)
        st.download_button(f"Rapport {r['adv']} (PDF A4)", r["pdf"], r["nom"], "application/pdf", disabled=restent > 0, key=f"dl_{S['gen']}_{r['adv']}")
    st.divider()
    st.subheader("Bilan de tous les matchs")
    if S["bilan"]:
        if not tous_ok:
            st.warning("Bilan bloqué tant qu'un match a un point ouvert.")
        st.download_button("Bilan (PDF A4)", S["bilan"], "NC-BILAN.pdf", "application/pdf", disabled=not tous_ok, key=f"dlb_{S['gen']}")
