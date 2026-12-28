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
import scanner.lecture as L, scanner.scan as SC
base, orig = L.lire(pdf), L.lire
# chaque essai change un chiffre à sa place dans le texte relu (comme une erreur du générateur)
for essai in range(int(os.environ.get("ESSAIS", 60))):
    k = random.randrange(1, len(base) + 1)
    cand = [i for i, t in enumerate(base[k - 1].tok) if re.search(r"\d", t) and t != f"{k:02d}" and i > 2]
    if not cand:
        continue
    i = random.choice(cand); t = base[k - 1].tok[i]
    m = random.choice(list(re.finditer(r"\d+", t))); v = int(m.group())
    nv = (v + 1) % 60 if ":" in t and m.start() == t.index(":") + 1 else (v + random.choice([1, -1]) if v else 1)
    new = t[:m.start()] + (f"{nv:02d}" if m.group()[0] == "0" and len(m.group()) == 2 else str(nv)) + t[m.end():]

    def lire(p, k=k, i=i, t=t, new=new):
        P = orig(p); pg = P[k - 1]
        rang = sum(1 for x in pg.tok[:i] if x == t)
        pg.tok[i] = new
        c = 0
        for j, (tx, x, y) in enumerate(pg.lignes):
            if tx == t:
                if c == rang:
                    pg.lignes[j] = (new, x, y); break
                c += 1
        return P
    SC.lire = lire
    vu = [m_ for m_ in SC.scanner(pdf, xml, "ARTISTES", "LAVAL") if m_.startswith(COR) and (f"page {k:02d}" in m_ or "incohérence" in m_)]
    SC.lire = orig
    if not vu:
        rates += 1
        print("RATÉ page", k, repr(t), "->", repr(new))
print("retouches ratées :", rates)

# ---- rapport Basic (deux équipes taguées, positions sur le terrain)
import render_report, nacsport_xml as N
from scanner.basic import scanner_basic
db = tempfile.mkdtemp()
t = TG.match(True); TG.fichiers(t, db)
P = N.PITCH; rnd = random.Random(4)
s_ = open(f"{db}/m.xml", encoding="utf-8").read()
def _pos(m):
    c = m.group(0); art = c[:-len("</code>")].endswith("ARTISTES")
    v = rnd.uniform(.6, .95) if art else rnd.uniform(.05, .4); u = rnd.uniform(.1, .9)
    return c + f"<pos_x>{P['left'] + u * (P['right'] - P['left'])}</pos_x><pos_y>{P['top'] + v * (P['bottom'] - P['top'])}</pos_y>"
open(f"{db}/m.xml", "w", encoding="utf-8").write(re.sub(r"<code>[^<]*</code>", _pos, s_))
render_report.render(f"{db}/raw.xlsx", f"{db}/compo.xlsx", {"saison": "S", "journee": "J01"}, f"{db}/b.pdf",
                     goals_db_path=f"{db}/buts.xlsx", xml_path=f"{db}/m.xml")
bpdf, bxml = f"{db}/b.pdf", f"{db}/m.xml"
rb = scanner_basic(bpdf, bxml)
echec_b = [m for m in rb if m.startswith(COR)]
print("Basic juste :", "OK" if not echec_b else echec_b)
base_b, rates_b = L.lire(bpdf, morceaux=True), 0
for essai in range(int(os.environ.get("ESSAIS", 60))):
    k = random.randrange(2, len(base_b) + 1)       # couverture exclue : ses minutes viennent de la base buteurs
    cand = [i for i, t_ in enumerate(base_b[k - 1].tok) if re.search(r"\d", t_) and t_ != f"{k:02d}"]
    if not cand:
        continue
    i = random.choice(cand); t_ = base_b[k - 1].tok[i]
    m = random.choice(list(re.finditer(r"\d+", t_))); v = int(m.group())
    nv = (v + 1) % 60 if ":" in t_ and m.start() == t_.index(":") + 1 else (v + random.choice([1, -1]) if v else 1)
    new = t_[:m.start()] + (f"{nv:02d}" if m.group()[0] == "0" and len(m.group()) == 2 else str(nv)) + t_[m.end():]

    def lire_b(p, morceaux=False, k=k, i=i, new=new):
        P_ = orig(p, morceaux)
        if morceaux:
            P_[k - 1].tok[i] = new
        return P_
    L.lire = lire_b
    vu = [m_ for m_ in scanner_basic(bpdf, bxml) if m_.startswith(COR) and (f"page {k:02d}" in m_ or "incohérence" in m_)]
    L.lire = orig
    if not vu:
        rates_b += 1
        print("RATÉ Basic page", k, repr(t_), "->", repr(new))
print("retouches Basic ratées :", rates_b)
print("TOUT PASSE" if not echec and not rates and not echec_b and not rates_b else "ÉCHEC")
