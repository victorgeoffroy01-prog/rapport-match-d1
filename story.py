"""
Rapport pour Instagram, une image par page dans un .zip (01.png, 02.png...) + legende.txt :
  - post (carrousel) : 1080 x 1350 (4:5), pages du PDF post
  - story : 1080 x 1920, pages du PDF story
Le PDF story est généré par render(..., story=True) : pages 9:16 mises en page pour ce format.
"""
import io
import zipfile
import pymupdf
from PIL import Image

LARGEUR, HAUTEUR = 1080, 1920


def images(pdf_story):
    """pdf_story : chemin ou octets du PDF story. Liste d'images PIL 1080 x 1920."""
    doc = pymupdf.open(stream=pdf_story, filetype="pdf") if isinstance(pdf_story, bytes) else pymupdf.open(pdf_story)
    out = []
    for page in doc:
        zoom = LARGEUR / page.rect.width
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        if im.size != (LARGEUR, HAUTEUR):
            im = im.resize((LARGEUR, HAUTEUR), Image.LANCZOS)
        out.append(im)
    return out


def zip_story(pdf_story, legende=None):
    return _zip(images(pdf_story), legende)


def images_post(pdf_carre):
    """Post Instagram (carrousel) : chaque page du PDF post (4:5) en image 1080 x 1350."""
    doc = pymupdf.open(stream=pdf_carre, filetype="pdf") if isinstance(pdf_carre, bytes) else pymupdf.open(pdf_carre)
    out = []
    for page in doc:
        zoom = LARGEUR / page.rect.width
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        if im.width != LARGEUR:
            im = im.resize((LARGEUR, round(im.height * LARGEUR / im.width)), Image.LANCZOS)
        out.append(im)
    return out


def zip_post(pdf_carre, legende=None):
    return _zip(images_post(pdf_carre), legende)


def _zip(ims, legende):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if legende:
            z.writestr("legende.txt", legende)
        for k, im in enumerate(ims, 1):
            b = io.BytesIO()
            im.save(b, "PNG", optimize=True)
            z.writestr(f"{k:02d}.png", b.getvalue())
    return buf.getvalue()


def images_a4(pdf_a4, format_="story", couleur="#111111"):
    """Rapport A4 (rapport club, niveaux Complet et Premium) en images Instagram : chaque page posée
    sur un fond clair, avec une bande à la couleur du club en haut et en bas. story 1080 x 1920, post 1080 x 1350."""
    W, H = (LARGEUR, HAUTEUR) if format_ == "story" else (LARGEUR, 1350)
    doc = pymupdf.open(stream=pdf_a4, filetype="pdf") if isinstance(pdf_a4, bytes) else pymupdf.open(pdf_a4)
    out = []
    for page in doc:
        marge, bande = 28, 14
        zoom = min((W - 2 * marge) / page.rect.width, (H - 2 * (marge + bande)) / page.rect.height)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom * 1.0, zoom * 1.0), alpha=False)
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        fond = Image.new("RGB", (W, H), "#EFEFEF")
        bandeau = Image.new("RGB", (W, bande), couleur)
        fond.paste(bandeau, (0, 0)); fond.paste(bandeau, (0, H - bande))
        fond.paste(im, ((W - im.width) // 2, (H - im.height) // 2))
        out.append(fond)
    return out


def zip_a4(pdf_a4, format_="story", couleur="#111111", legende=None):
    return _zip(images_a4(pdf_a4, format_, couleur), legende)
