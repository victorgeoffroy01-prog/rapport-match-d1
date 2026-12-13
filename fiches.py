"""
Fiches joueurs du site D1 (D1_Fiches_Clubs_Joueurs_26_27.xlsx, 1 onglet par club) : nom complet, poste,
pied, nationalité et photo de chaque joueur, pour les pages joueur du rapport club.
Les photos sont lues dans le dépôt du site (assets/joueurs/), en lecture seule, avec le jeton GitHub.
"""
import base64
import io
import unicodedata

import openpyxl


def _sa(t):
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().upper()
    return " ".join(t.replace("-", " ").split())


def lire(data):
    """{CLUB: [dict(nom_base, surnom, numero, poste, pied, nationalite, photo, prenom, nom)]} depuis le fichier fiches."""
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    out = {}
    for s in wb.sheetnames:
        if s.lower().startswith("mode"):
            continue
        ws_ = wb[s]
        ws_.reset_dimensions()
        lignes = [list(r[:60]) for r in ws_.iter_rows(values_only=True)
                  if any(v not in (None, "") for v in r[:60])]
        h = next((i for i, r in enumerate(lignes) if r and str(r[0] or "").strip() == "id_joueur"), None)
        if h is None:
            continue
        cols = [str(c).strip() if c else "" for c in lignes[h]]
        joueurs = []
        for r in lignes[h + 1:]:
            if not r or str(r[0] or "").strip() == "COMPO TYPE" or not any(r):
                break
            d = {c: r[i] for i, c in enumerate(cols) if c and i < len(r)}
            if d.get("nom_base"):
                joueurs.append(d)
        out[s.strip().upper()] = joueurs
    return out


def trouver(fiches_club, nom_compo, numero=None):
    """Fiche du joueur de la compo : surnom, nom complet, ou nom contenu mot pour mot dans le nom complet."""
    n = _sa(nom_compo)
    cand = []
    for f in fiches_club:
        noms = [_sa(f.get("nom_base")), _sa(f.get("surnom"))]
        if n in noms:
            return f
        if any(x and f" {n} " in f" {x} " for x in noms):
            cand.append(f)
    if len(cand) > 1 and numero:
        cand = [f for f in cand if str(f.get("numero") or "").strip() == str(numero).strip()] or cand
    return cand[0] if len(cand) == 1 else None


def profils(fiches_data, club, joueurs_compo, lire_photo=None):
    """{nom_compo: dict(nom_complet, poste, pied, nationalite, photo=data URI ou None)}.
    joueurs_compo : [(nom, numero)] ; lire_photo(nom_fichier) -> bytes ou None."""
    if not fiches_data:
        return {}
    F = lire(fiches_data)
    alias = {"NMF": "NANTES", "UJS": "TOULOUSE", "SCP": "SPORTING", "PARIS ACASA": "ACASA"}
    fc = F.get(str(club).upper()) or F.get(alias.get(str(club).upper(), ""), [])
    out = {}
    for nom, num in joueurs_compo:
        f = trouver(fc, nom, num)
        if not f:
            continue
        prenom = str(f.get("prenom") or "").strip()
        nom_f = str(f.get("nom") or "").strip() or str(f.get("nom_base") or "").strip()
        uri = None
        if lire_photo and f.get("photo"):
            try:
                b = lire_photo(str(f["photo"]).strip())
                if b:
                    ext = "png" if str(f["photo"]).lower().endswith("png") else "jpeg"
                    uri = f"data:image/{ext};base64," + base64.b64encode(b).decode()
            except Exception:
                uri = None
        out[nom] = dict(nom_complet=(prenom.title() + " " + nom_f.upper()).strip(), prenom=prenom.title(), nom=nom_f.upper(), poste=f.get("poste"),
                        pied=f.get("pied"), nationalite=f.get("nationalite"), photo=uri)
    return out
