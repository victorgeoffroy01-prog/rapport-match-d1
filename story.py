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
