"""
Dépôt unique : on glisse tous les fichiers du match d'un coup, chacun est reconnu à son contenu.

Rôles : brute (feuille de tag Nacsport), compo, buteurs (base des buts, onglet « BUT D1 »),
passes (base des passes décisives, onglet « PASSE D »), temps_jeu (export de l'appli, onglet « Temps de jeu »),
xml (export XML Nacsport).
Les bases qui changent peu (compo, buteurs, passes) peuvent être lues directement dans le dépôt du site
(lecture seule) si un jeton GitHub est mis dans les secrets Streamlit : on n'a plus qu'à déposer la feuille brute.
"""
import io
import re
import json
import urllib.request

import openpyxl

ROLES = {
    "brute": ("Feuille de tag brute", True),
    "compo": ("Compo", True),
    "buteurs": ("Base des buteurs", True),
    "passes": ("Base des passes décisives", False),
    "temps_jeu": ("Temps de jeu (appli)", False),
    "xml": ("Export XML Nacsport", False),
    "fiches": ("Fiches joueurs (photos des pages joueurs)", False),
}
# fichiers du dépôt du site, lus en lecture seule (jamais écrits d'ici)
DEPOT_SITE = {"compo": "Compo D1 .xlsx", "buteurs": "But_D1_26_27.xlsx", "passes": "PasseD_26_27.xlsx",
              "fiches": "D1_Fiches_Clubs_Joueurs_26_27.xlsx"}


class Fichier:
    """Fichier déposé ou lu sur le dépôt du site, utilisable comme un fichier Streamlit (getbuffer)."""
    def __init__(self, nom, data, source="déposé"):
        self.name, self.data, self.source = nom, bytes(data), source
        # XML : positions sur le terrain présentes ? (sans elles : pas de cartes, mais possession et temps de jeu)
        self.positions = nom.lower().endswith(".xml") and b"<pos_x>" in self.data

    def getbuffer(self):
        return self.data


def role(nom, data):
    """Rôle d'un fichier d'après son contenu (None si inconnu)."""
    if nom.lower().endswith(".xml"):
        return "xml"
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        return None
    onglets = [s.strip().upper() for s in wb.sheetnames]
    if "MODE EMPLOI" in onglets and len(onglets) > 1 and \
            str(wb[wb.sheetnames[1]]["A1"].value or "").upper().startswith("FICHE CLUB"):
        return "fiches"
    if "TEMPS DE JEU" in onglets:
        return "temps_jeu"
    if any(s.startswith("PASSE") for s in onglets):
        return "passes"
    if any(s.startswith("BUT D1") or s.startswith("BUT ") for s in onglets):
        return "buteurs"
    ws = wb[wb.sheetnames[0]]
    lignes = [list(r) for r in ws.iter_rows(min_row=1, max_row=4, values_only=True)]
    if lignes and lignes[0] and lignes[0][0] is None and any(isinstance(v, str) and ". " in v for v in lignes[0][1:6]):
        return "brute"
    # feuille brute sans aucun joueur coché (les deux équipes en collectif) : A1 vide, colonnes « But EQ »,
    # lignes de tags Nacsport (ATT, Tir Cadré...)
    tags = [str(r[0] or "") for r in ws.iter_rows(min_row=2, max_row=12, values_only=True)]
    if lignes and lignes[0] and lignes[0][0] is None and any(isinstance(v, str) and v.startswith("But ") for v in lignes[0][1:6]) \
            and sum(bool(re.match(r"(ATT|Trans OFF|Touche|Duel|Tir|Corner|Coup Franc|Perte|Passe)", t)) for t in tags) >= 3:
        return "brute"
    if any(r and r[0] == "Nom" for r in lignes) or (lignes and str(lignes[0][0] or "").lower().startswith("nom d")):
        return "compo"
    return None


def trier(deposes):
    """dict rôle -> Fichier, liste des inconnus, liste des doublons."""
    F, inconnus, doublons = {}, [], []
    for f in deposes or []:
        data = f.getvalue()
        r = role(f.name, data)
        if r is None:
            inconnus.append(f.name)
        elif r in F:
            doublons.append(f"{f.name} ({ROLES[r][0]}, déjà : {F[r].name})")
        else:
            F[r] = Fichier(f.name, data)
    return F, inconnus, doublons


def depuis_site(jeton, depot="victorgeoffroy01-prog/d1-futsal-2026", branche="main"):
    """Compo, buteurs et passes à jour, lus sur le dépôt du site (lecture seule). dict rôle -> Fichier."""
    out = {}
    for r, chemin in DEPOT_SITE.items():
        url = f"https://api.github.com/repos/{depot}/contents/{urllib.request.quote(chemin)}?ref={branche}"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {jeton}",
                                                   "Accept": "application/vnd.github.raw"})
        try:
            with urllib.request.urlopen(req, timeout=20) as rep:
                out[r] = Fichier(chemin, rep.read(), "site D1")
        except Exception:
            pass
    return out


def photo_site(jeton, fichier, depot="victorgeoffroy01-prog/d1-futsal-2026", branche="main"):
    """Photo d'un joueur (assets/joueurs/<fichier>) lue sur le dépôt du site, ou None."""
    url = (f"https://api.github.com/repos/{depot}/contents/"
           f"{urllib.request.quote('assets/joueurs/' + fichier)}?ref={branche}")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {jeton}",
                                               "Accept": "application/vnd.github.raw"})
    try:
        with urllib.request.urlopen(req, timeout=20) as rep:
            return rep.read()
    except Exception:
        return None


def equipes(F):
    """Les 2 équipes de la feuille brute (noms de la compo), ou []. La raison d'un échec est dans equipes.raison."""
    equipes.raison = ""
    if "brute" not in F or "compo" not in F:
        manque = [lib for r, lib in (("brute", "la feuille brute"), ("compo", "la compo")) if r not in F]
        equipes.raison = "Il manque " + " et ".join(manque) + " : l'équipe analysée ne peut pas être proposée."
        return []
    import tempfile, os
    import parse_match
    try:
        d = tempfile.mkdtemp()
        pb, pc = os.path.join(d, "b.xlsx"), os.path.join(d, "c.xlsx")
        open(pb, "wb").write(F["brute"].data)
        open(pc, "wb").write(F["compo"].data)
        header, rows = parse_match.load_raw(pb)
        compo = parse_match.load_compo(pc)
        avec, sans = parse_match.detect_teams_in_raw(rows, list(compo.keys()))
        if not avec and not sans:
            equipes.raison = ("Aucune équipe de la compo n'est reconnue dans la feuille brute. "
                              "Vérifie que les noms d'équipe des codes Nacsport (ex. « PERTE DE BALLE LAVAL ») "
                              "sont écrits comme dans la compo : " + ", ".join(sorted(compo)) + ".")
            if getattr(F["compo"], "source", "") == "site D1":
                equipes.raison += (" La compo utilisée est celle de la D1 (site) : pour un match de l'équipe de France, "
                                   "ajoute ta « Compo EDF.xlsx » (et ta base buteurs EDF).")
        return sorted(avec) + sorted(sans)
    except Exception as e:
        equipes.raison = f"Lecture impossible de la feuille brute ou de la compo ({type(e).__name__} {e})".replace(" )", ")")
        return []


equipes.raison = ""
