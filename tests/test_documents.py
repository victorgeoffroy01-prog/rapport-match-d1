"""Test du scanner des documents de saison : un dossier adversaire et un état des lieux justes passent,
une retouche au hasard d'un chiffre est vue (erreur ou chiffre non relu).
Lancer : python3 tests/test_documents.py (lit la base publique du site sur GitHub, ou BASE=dossier local)."""
import os, random, re, sys, tempfile, urllib.request
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import adversaire
import saison
import scanner.documents as D

FICHIERS = ["But_D1_26_27.xlsx", "PasseD_26_27.xlsx", "Feuilles_D1_26_27.xlsx", "D1_Fiches_Clubs_Joueurs_26_27.xlsx"]
d = tempfile.mkdtemp()
if os.environ.get("BASE"):
    base = tuple(os.path.join(os.environ["BASE"], f) for f in FICHIERS)
else:
    base = []
    for f in FICHIERS:
        u = f"https://raw.githubusercontent.com/victorgeoffroy01-prog/d1-futsal-2026/main/{urllib.request.quote(f)}"
        open(os.path.join(d, f), "wb").write(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "test"}), timeout=30).read())
        base.append(os.path.join(d, f))
    base = tuple(base)

s = saison.Saison(base[0], base[1], base[3], jusqua=11)
docs = []
for club, pour in (("AVION", "LAVAL"), ("GARGES", None)):
    ctx = adversaire.calculer(s, club, pour, 12 if pour else None, "DOM", None)
    out = os.path.join(d, f"{club}_{pour or 'etat'}.pdf")
    adversaire.generer(ctx, out)
    docs.append(out)

echec = 0
for f in docs:
    r = D.scanner_document(f, base)
    cor = [m for m in r if m.startswith(D.COR)]
    print(os.path.basename(f), "juste :", "OK" if not cor else cor)
    echec += bool(cor)

random.seed(int(os.environ.get("SEED", 7)))
rates = 0
orig = D.lire_pdf
cache = {f: orig(f) for f in docs}
ref = {f: D.scanner_document(f, base) for f in docs}
n = int(os.environ.get("ESSAIS", 40))
for _ in range(n):
    f = random.choice(docs)
    k = random.randrange(len(cache[f]))
    L = cache[f][k].l
    cand = [(i, m) for i, l in enumerate(L) for m in re.finditer(r"\d+", l) if not (re.fullmatch(r"\d\d", l) and int(l) == k + 1) and "youtu" not in l]
    if not cand:
        continue
    i, m = random.choice(cand)
    v = int(m.group())
    nv = v + random.choice([1, -1]) if v else 1
    new = L[i][:m.start()] + (f"{nv:02d}" if m.group()[0] == "0" and len(m.group()) == 2 else str(nv)) + L[i][m.end():]

    def lire(pdf, f=f, k=k, i=i, new=new):
        Q = [D.Page(p.k, list(p.l)) for p in cache[pdf]]
        if pdf == f:
            l = list(Q[k].l)
            l[i] = new
            Q[k] = D.Page(k + 1, l)
        return Q
    D.lire_pdf = lire
    r = D.scanner_document(f, base)
    D.lire_pdf = orig
    vu = [x for x in r if (x.startswith(D.COR) or "non relus" in x) and x not in ref[f]]
    if not vu:
        rates += 1
        print("RATÉ", os.path.basename(f), "p", k + 1, repr(L[i][:70]), "->", repr(new[:70]))
print(f"retouches : {n}, ratées : {rates}")
sys.exit(1 if echec or rates else 0)
