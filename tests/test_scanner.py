"""Test du scanner indépendant : un rapport juste passe, une retouche au hasard est vue.
Lancer : python3 tests/test_scanner.py (fabrique son match avec tests/test_garde_fous)."""
import os, random, re, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pymupdf
import test_garde_fous as TG
from scanner.scan import scanner, COR

d = tempfile.mkdtemp()
os.environ["GARDER"] = f"{d}/club.pdf"
TG.lancer(TG.match())
pdf, xml = f"{d}/club.pdf", f"{d}/club.pdf.xml"
res = scanner(pdf, xml, "ARTISTES", "LAVAL")
echec = [m for m in res if m.startswith(COR)]
print("rapport juste :", "OK" if not echec else echec)
random.seed(7)
rates = 0
non = {int(x) for m in res if "pages non scannées" in m for x in re.findall(r"\d{2}", m.rsplit(":", 1)[1])}
for essai in range(20):
    doc = pymupdf.open(pdf)
    k = random.choice([k for k in range(len(doc)) if k + 1 not in non and k + 1 != 6])
    mots = [w for w in doc[k].get_text("words") if re.fullmatch(r"\d+", w[4]) and w[4] != f"{k + 1:02d}"]
    if not mots:
        continue
    w = random.choice(mots)
    r = pymupdf.Rect(w[:4])
    doc[k].add_redact_annot(r, fill=(1, 1, 1)); doc[k].apply_redactions()
    doc[k].insert_text((r.x0, r.y1 - 1), str(int(w[4]) + 1), fontsize=8)
    f = tempfile.mktemp(suffix=".pdf"); doc.save(f)
    vu = [m for m in scanner(f, xml, "ARTISTES", "LAVAL") if f"page {k + 1:02d}" in m and "non scannées" not in m]
    if not vu:
        rates += 1
        print("RATÉ page", k + 1, w[4])
print("retouches ratées :", rates)
print("TOUT PASSE" if not echec and not rates else "ÉCHEC")
