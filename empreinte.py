"""
Empreinte d'un rapport PDF, pour la seconde vérification du PDF final (page « Vérifier un PDF final »).

À la génération, l'appli range dans le PDF (fichier joint invisible « controle_rapport.json ») :
  - les chiffres calculés qui ont servi au rapport (mêmes clés que garde_fous.relire_pdf) ;
  - le texte de chaque page, mot par mot ;
  - une image réduite de chaque page (niveaux de gris), pour la comparaison pixel par pixel.
Le PDF final (retouché ou non) est ensuite relu contre cette empreinte : chiffre par chiffre, mot par mot,
pixel par pixel, plus les règles d'écriture du projet.
Rien d'autre que ce que le rapport affiche déjà n'y est rangé : il part au club avec son rapport.
"""
import base64
import difflib
import json
import re
import zlib

import numpy as np
import pymupdf

NOM = "controle_rapport.json"
DPI = 60                      # assez fin pour voir un chiffre changé, assez léger pour le PDF
SEUIL = 18                    # écart de gris (0-255) en dessous duquel un pixel est le même (anticrénelage)
CLES = ("club", "adv", "A", "B", "buts_club", "buts_adv", "joueurs", "tdj", "fiches_joueurs", "journee_num")

COR, VER, OK = "À corriger : ", "À vérifier : ", "OK : "

# règles d'écriture du projet, sur tout le texte du PDF
REGLES = [(re.compile(r"·"), "point médian"), (re.compile(r"—"), "tiret long"),
          (re.compile(r"\b5\s*(contre|c|vs)\s*4\b", re.I), "« 5 contre 4 » au lieu de « power play »"),
          (re.compile(r"\bfixo\b", re.I), "« fixo » au lieu de « meneur »"),
          (re.compile(r"\b(nan|none|null|undefined|inf)\b", re.I), "valeur vide affichée"),
          (re.compile(r"\{\{|\}\}|\?\?"), "trou de gabarit"),
          (re.compile(r"(\b\w+\b) \1\b", re.I), "mot répété")]


def _image(page):
    pix = page.get_pixmap(dpi=DPI, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)


def _mots(page):
    return [m[4] for m in sorted(page.get_text("words"), key=lambda m: (round(m[1] / 3), m[0]))]


def calculer(pdf_path, ctx):
    doc = pymupdf.open(pdf_path)
    pages = []
    for p in doc:
        im = _image(p)
        pages.append(dict(mots=_mots(p), h=im.shape[0], w=im.shape[1],
                          img=base64.b64encode(zlib.compress(im.tobytes(), 9)).decode()))
    data = {k: ctx.get(k) for k in CLES}
    return dict(version=1, pages=pages, ctx=json.loads(json.dumps(data, default=lambda o: list(o) if isinstance(o, tuple) else str(o))))


def ranger(pdf_path, ctx):
    """Calcule l'empreinte du PDF fini et la joint au PDF (à appeler en dernier, une fois toutes les pages posées)."""
    e = calculer(pdf_path, ctx)
    doc = pymupdf.open(pdf_path)
    if NOM in doc.embfile_names():
        doc.embfile_del(NOM)
    doc.embfile_add(NOM, json.dumps(e, ensure_ascii=False).encode(), filename=NOM)
    doc.saveIncr() if doc.can_save_incrementally() else None
    doc.close()
    return e


def lire(pdf_path):
    doc = pymupdf.open(pdf_path)
    if NOM not in doc.embfile_names():
        return None
    return json.loads(doc.embfile_get(NOM))


def _img(p):
    return np.frombuffer(zlib.decompress(base64.b64decode(p["img"])), np.uint8).reshape(p["h"], p["w"])


def comparer(pdf_final, ref, relire=None):
    """Relit le PDF final contre l'empreinte ref. relire : garde_fous.relire_pdf, passé par l'appelant.
    Renvoie (messages, zones) ; zones = {page: [(x0, y0, x1, y1) en fraction de page]} des pixels changés."""
    out, zones = [], {}
    doc = pymupdf.open(pdf_final)
    P = ref["pages"]
    if len(doc) != len(P):
        out.append(f"{COR}{len(doc)} pages dans le PDF final, {len(P)} dans le rapport généré")
    texte = ""
    for i, page in enumerate(doc):
        n = i + 1
        mots = _mots(page)
        texte += " " + " ".join(mots)
        if i >= len(P):
            out.append(f"{COR}page {n:02d} en plus du rapport généré")
            continue
        r = P[i]
        # 1. mot par mot
        sm = difflib.SequenceMatcher(a=r["mots"], b=mots, autojunk=False)
        for op, a0, a1, b0, b1 in sm.get_opcodes():
            if op == "equal":
                continue
            avant, apres = " ".join(r["mots"][a0:a1]) or "(rien)", " ".join(mots[b0:b1]) or "(rien)"
            chiffre = any(re.search(r"\d", x) for x in (avant, apres))
            out.append(f"{COR if chiffre else VER}page {n:02d} : « {avant} » devenu « {apres} »")
        # 2. pixel par pixel
        im, ri = _image(page), _img(r)
        if im.shape != ri.shape:
            out.append(f"{COR}page {n:02d} : format de page changé")
            continue
        d = np.abs(im.astype(int) - ri.astype(int)) > SEUIL
        if d.any():
            ys, xs = np.nonzero(d)
            # blocs de pixels changés, regroupés par bandes de 20 px
            boites = []
            for y in sorted(set(ys // 20)):
                m = ys // 20 == y
                boites.append((xs[m].min() / im.shape[1], ys[m].min() / im.shape[0],
                               (xs[m].max() + 1) / im.shape[1], (ys[m].max() + 1) / im.shape[0]))
            zones[n] = boites
            if sm.ratio() == 1.0:
                out.append(f"{VER}page {n:02d} : {int(d.sum())} pixels changés sans changement de texte (image, trait ou couleur)")
    # 3. chiffres relus contre le calcul du rapport
    if relire and ref.get("ctx", {}).get("A"):
        c = ref["ctx"]
        out += relire(pdf_final, c, c.get("fiches_joueurs"))
    # 4. règles d'écriture
    for rx, lib in REGLES:
        for m in sorted(set(x.group(0) for x in rx.finditer(texte)))[:5]:
            if lib == "mot répété" and m.split()[0].isdigit():
                continue
            out.append(f"{COR}{lib} : « {m} »")
    # 5. polices : uniquement celles de la charte (pas de police de secours)
    polices = {f[3].split("+")[-1] for p in doc for f in p.get_fonts()}
    autres = sorted(f for f in polices if not re.match(r"(Playfair|Poppins|PF-|Po$|Po-)", f, re.I))
    if autres:
        out.append(f"{VER}polices hors charte dans le PDF : {', '.join(autres)}")
    if not out and not zones:
        out.append(f"{OK}PDF final identique au rapport contrôlé : {len(doc)} pages, chaque mot et chaque pixel")
    elif not any(m.startswith(COR) for m in out):
        out.append(f"{OK}aucun chiffre changé, chiffres relus conformes au calcul")
    return list(dict.fromkeys(out)), zones
