"""
Page « Dossier adversaire » : dossier de 6 pages sur n'importe quel club (modèle AVION), ou état des lieux d'un club.
Les bases (buts, passes, fiches, photos) sont lues sur le dépôt du site, en lecture seule, ou déposées à la main.
"""
import importlib
import json
import os
import re
import tempfile
import urllib.request

import streamlit as st

import adversaire
import bilan_club
import fichiers
import lecture_club
import lecture_site
import saison
import story
for _m in (saison, adversaire, lecture_site, lecture_club, bilan_club, story):
    importlib.reload(_m)

DEPOT = "victorgeoffroy01-prog/d1-futsal-2026"
ROLES = ("buteurs", "passes", "fiches")
NOMS = adversaire.NOMS

st.set_page_config(page_title="Dossier adversaire", page_icon="🥅", layout="wide")
st.title("Dossier adversaire et état des lieux")
st.caption("Rien n'est mis en ligne d'ici. Tous les chiffres viennent de la base des buts, des passes décisives et des fiches.")


try:
    JETON = st.secrets.get("github_token")
except Exception:              # pas de secrets.toml : le dépôt du site est public, on lit sans jeton
    JETON = None


def _lire(url):
    h = {"User-Agent": "rapport-match-d1"}
    if JETON and "api.github.com" in url:
        h["Authorization"] = f"Bearer {JETON}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=25) as r:
        return r.read()


def _brut(chemin):
    return _lire(f"https://raw.githubusercontent.com/{DEPOT}/main/{urllib.request.quote(chemin)}")


@st.cache_data(ttl=120, show_spinner="Lecture des bases du site...")
def bases():
    return {r: _brut(fichiers.DEPOT_SITE[r]) for r in ROLES}


@st.cache_data(ttl=3600, show_spinner=False)
def liste_photos():
    """Nom simplifié -> nom exact du fichier (majuscules et espaces en trop compris)."""
    L = json.loads(_lire(f"https://api.github.com/repos/{DEPOT}/contents/assets/joueurs?ref=main"))
    return {saison.slug(os.path.splitext(x["name"])[0]): x["name"] for x in L}


@st.cache_data(ttl=3600, show_spinner=False, max_entries=60)
def _photo(nom):
    return _brut("assets/joueurs/" + nom)


def photo(j):
    base = os.path.splitext(j["photo"])[0] if j.get("photo") else j["id"]
    try:
        P = liste_photos()
        noms = [P[k] for k in (saison.slug(base), j["id"]) if k in P]
    except Exception:          # liste refusée par GitHub (trop de demandes) : on essaie les orthographes habituelles
        noms = [v + fin for v in dict.fromkeys((base, base.lower(), base.capitalize(), j["id"])) for fin in (".png", " .png")]
    for n in noms:
        try:
            return _photo(n)
        except Exception:
            continue
    return None


# ------------------------------------------------------------------ données
with st.expander("Utiliser mes fichiers au lieu de ceux du site"):
    F, inconnus, _ = fichiers.trier(st.file_uploader("Base des buts, base des passes, fiches", type=["xlsx"], accept_multiple_files=True))
    for n in inconnus:
        st.warning(f"{n} : fichier non reconnu, ignoré.")
if st.button("Recharger les bases du site (après un Push)"):
    bases.clear()
    liste_photos.clear()
    _photo.clear()
donnees = {r: F[r].data for r in ROLES if r in F}
if len(donnees) < len(ROLES):
    try:
        donnees = {**bases(), **donnees}
    except Exception as e:
        st.error(f"Bases du site illisibles ({e}). Dépose les 3 fichiers à la main.")
        st.stop()


@st.cache_data(show_spinner="Contrôle des bases...", max_entries=4)
def derniere(b, p, f):
    return saison.Saison(b, p, f).derniere


try:
    jmax = derniere(*(donnees[r] for r in ROLES))
except saison.SaisonError as e:
    st.error("Bases à corriger avant de sortir un rapport :")
    for x in str(e).split("\n")[:30]:
        st.write("- " + x)
    st.stop()

# ------------------------------------------------------------------ réglages
mode = st.radio("Rapport", ["Dossier adversaire", "État des lieux d'un club"], horizontal=True)
adv = mode == "Dossier adversaire"
clubs = sorted(NOMS, key=NOMS.get)
c = st.columns(4)
club = c[0].selectbox("Club analysé", clubs, format_func=NOMS.get, index=clubs.index("AVION"))
jusqua = c[1].number_input("Données jusqu'à la journée", 1, jmax, jmax)
pour = lieu = journee = youtube = None
if adv:
    autres = [k for k in clubs if k != club]
    pour = c[2].selectbox("Dossier pour", autres, format_func=NOMS.get, index=autres.index("ARTISTES") if "ARTISTES" in autres else 0)
    journee = c[3].number_input("Journée du match", 1, 30, int(jusqua) + 1)
    c = st.columns([1, 2])
    lieu = "DOM" if c[0].radio("Le match se joue", [f"chez {adversaire.Nom(pour).s}", f"chez {adversaire.Nom(club).s}"]).endswith(adversaire.Nom(pour).s) else "EXT"
    youtube = c[1].text_input("Lien YouTube de l'analyse vidéo (facultatif)", placeholder="https://youtu.be/...").strip()
    if youtube and not youtube.startswith("https://"):
        st.warning("Le lien doit commencer par https:// : il est ignoré.")
        youtube = None
feuilles, pdfs = None, []
if not adv:
    with st.expander("Bilan complet d'un club suivi : matchs joués, rapports de match, objectif maintien"):
        complet = st.checkbox("Ajouter ces pages", value=False)
        feuilles = st.file_uploader("Feuilles de match (Feuilles_D1_26_27.xlsx)", type=["xlsx"])
        pdfs = st.file_uploader("Rapports de match du club (PDF club ou carrés, nommés J09_ARTISTES-MTP.pdf)", type=["pdf"], accept_multiple_files=True)
        st.caption("Ces fichiers restent dans ta session, rien n'est enregistré.")
else:
    complet = False
cle = (club, pour, int(jusqua), journee, lieu, youtube, complet, feuilles and feuilles.name, tuple(f.name for f in pdfs or []))


@st.cache_data(ttl=3600, show_spinner="Lecture des rapports D1 du site...")
def rapports_d1():
    """Rapports publics du site, pour la moyenne D1 : {nom: lecture}."""
    L = json.loads(_lire(f"https://api.github.com/repos/{DEPOT}/contents/rapport?ref=main"))
    out = {}
    for x in L:
        if x["name"].lower().endswith(".pdf") and "FRANCE" not in x["name"].upper():
            try:
                out[x["name"]] = lire_pdf(_brut("rapport/" + x["name"]))
            except Exception:
                continue
    return out


def lire_pdf(octets):
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(octets)
    try:
        return lecture_club.lire_tout(f.name)
    finally:
        os.unlink(f.name)


def ajouter_bilan(ctx, s):
    rel = []
    for f in pdfs or []:
        m = re.match(r"J(\d+)_", f.name, re.IGNORECASE)
        if not m:
            raise saison.SaisonError(f"{f.name} : le nom doit commencer par la journée, par exemple J09_")
        rel.append((int(m.group(1)), lire_pdf(f.getvalue())))
    try:
        d1 = [r for r in rapports_d1().values() if club not in [str(e).upper() for e in r["equipes"]]] if rel else []
    except Exception:
        d1 = []
        st.warning("Rapports D1 du site illisibles : pas de colonne « Moyenne D1 ».")
    bilan_club.completer(ctx, s, feuilles.getvalue() if feuilles else None, rel, d1, tdj=bilan_club.temps_cumule(rel))


def fabriquer(ctx, textes=None):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "r.pdf")
        al = adversaire.generer(ctx, p, photo, textes)
        with open(p, "rb") as f:
            return f.read(), al


if st.button("Générer", type="primary", use_container_width=True):
    try:
        with st.spinner("Génération en cours..."):
            s = saison.Saison(*(donnees[r] for r in ROLES), jusqua=int(jusqua))
            ctx = adversaire.calculer(s, club, pour, journee, lieu or "DOM", youtube)
            if complet:
                ajouter_bilan(ctx, s)
            pdf, al = fabriquer(ctx)
        st.session_state["adv"] = dict(cle=cle, ctx=ctx, pdf=pdf, al=al, n=st.session_state.get("adv", {}).get("n", 0) + 1, zips={})
    except Exception as e:
        st.session_state.pop("adv", None)
        st.error(f"Rapport non généré : {e}")

R = st.session_state.get("adv")
if R and R["cle"] != cle:
    st.info("Les réglages ont changé : clique sur Générer.")
elif R:
    for a in R["al"]:
        (st.error if a.startswith("À corriger") else st.warning)(a[0].upper() + a[1:])
    nom = f"Dossier_adversaire_J{journee}_{club}_pour_{pour}" if pour else f"Etat_des_lieux_J{int(jusqua)}_{club}"
    d = st.columns(3)
    d[0].download_button("PDF A4", R["pdf"], nom + ".pdf", "application/pdf", use_container_width=True)
    for col, f_, lib in ((d[1], "post", "Post Insta 4:5"), (d[2], "story", "Story 9:16")):
        if f_ in R["zips"]:
            col.download_button(f"Télécharger : {lib}", R["zips"][f_], f"{nom}_{f_}.zip", "application/zip", use_container_width=True)
        elif col.button(f"Préparer : {lib}", use_container_width=True):
            R["zips"][f_] = story.zip_a4(R["pdf"], f_, R["ctx"]["bande"])
            st.rerun()

    st.subheader("Les phrases du rapport")
    st.caption("Proposées à partir des chiffres. Corrige-les, puis « Générer avec mes phrases ». Les chiffres que tu écris ici ne sont pas vérifiés.")
    T, n = R.get("textes") or R["ctx"], R["n"]
    tr = [st.text_area(t, v, height=70, key=f"t{i}_{n}") for i, (t, v) in enumerate(zip(("Niveau", "Leurs armes", "Leurs failles"), T["trente"]))]
    sc = st.data_editor([dict(Titre=x["titre"], Texte=x["texte"]) for x in T["scenarios"]], key=f"s_{n}", use_container_width=True)
    cl = []
    if pour:
        cl = st.data_editor([dict(Clé=a, Détail=b) for a, b in T["cles"]], key=f"c_{n}", use_container_width=True)
    if st.button("Générer avec mes phrases", use_container_width=True):
        textes = dict(trente=tr, scenarios=[dict(titre=x["Titre"] or "", texte=x["Texte"] or "") for x in sc],
                      cles=[(x["Clé"] or "", x["Détail"] or "") for x in cl])
        with st.spinner("Génération en cours..."):
            R["pdf"], R["al"] = fabriquer(R["ctx"], textes)
        R["textes"], R["zips"] = textes, {}
        st.rerun()
