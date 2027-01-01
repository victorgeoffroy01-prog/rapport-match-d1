"""
Contrôle de la légende Instagram : elle doit coller au PDF qu'elle accompagne.

Chaque chiffre de la légende se retrouve dans le PDF, chaque buteur avec sa minute aussi,
le score est celui de la couverture, le nombre de slides est celui du PDF, et les règles d'écriture
du projet sont respectées.
"""
import re
import unicodedata

COR, VER = "À corriger : ", "À vérifier : "


def _n(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().upper()
    return " ".join(s.replace("’", "'").split())


def controler(legende, pdf_path, buteurs_a=None, buteurs_b=None, score=None):
    if not legende:
        return []
    import pymupdf
    out = []
    doc = pymupdf.open(pdf_path)
    pages = [_n(p.get_text()) for p in doc]
    tout = " ".join(pages)
    L = legende.splitlines()
    # 1. score (2e ligne) = score de la couverture
    m = re.search(r"(\d+) - (\d+)", L[1] if len(L) > 1 else "")
    if not m:
        out.append(f"{COR}légende Insta : score introuvable en 2e ligne")
    elif score and (int(m.group(1)), int(m.group(2))) != tuple(int(x) for x in score):
        out.append(f"{COR}légende Insta : score {m.group(1)}-{m.group(2)}, {score[0]}-{score[1]} au rapport")
    # 2. nombre de slides
    m = re.search(r"(\d+) slides", legende)
    if m and int(m.group(1)) != len(doc):
        out.append(f"{COR}légende Insta : « {m.group(1)} slides » pour un PDF de {len(doc)} pages")
    # 3. buteurs et minutes : ceux de la base, présents dans le PDF
    for bb in (buteurs_a or [], buteurs_b or []):
        for b in bb:
            if f"{b['joueur']} {b['minute']}" not in legende:
                out.append(f"{COR}légende Insta : but de {b['joueur']} {b['minute']} absent")
            if _n(b["joueur"]) not in tout:
                out.append(f"{COR}légende Insta : {b['joueur']} cité mais absent du PDF")
    nb_leg = sum(len(re.findall(r"\b\d+'", l)) for l in L if l.startswith("⚽") or " : " in l and "'" in l)
    nb_base = len(buteurs_a or []) + len(buteurs_b or [])
    if nb_leg != nb_base:
        out.append(f"{COR}légende Insta : {nb_leg} minute(s) de but, {nb_base} but(s) dans la base")
    # 4. les 3 chiffres : chaque nombre lu dans le PDF
    try:
        i = next(k for k, l in enumerate(L) if "3 chiffres" in l)
    except StopIteration:
        i = None
    if i is not None:
        for l in L[i + 1:i + 4]:
            if not l.strip():
                break
            duel_pct = re.search(r"\d+ duels? gagnés? sur \d+.*?\((\d+) %\)", l)
            for x in re.findall(r"\d+(?: %)?", l):
                v = x.replace(" %", "")
                if duel_pct and x == duel_pct.group(1) + " %":
                    continue                  # pourcentage calculé depuis « N sur M », contrôlé juste après
                if not re.search(rf"(?<!\d){v}(?!\d)", tout):
                    out.append(f"{COR}légende Insta : « {x} » de « {l} » introuvable dans le PDF")
            if "/" not in l and " sur " in l:
                g, t = (int(y) for y in re.findall(r"(\d+) duels? gagnés? sur (\d+)", l)[0]) if re.search(r"duels? gagnés? sur", l) else (None, None)
                if g is not None and f"{g}/{t}" not in tout.replace(" / ", "/"):
                    out.append(f"{VER}légende Insta : « {g} sur {t} » duels, pas de « {g}/{t} » dans le PDF")
            p = re.search(r"\((\d+) %\)", l)
            n = re.findall(r"(\d+) duels? gagnés? sur (\d+)", l)
            if p and n and round(100 * int(n[0][0]) / int(n[0][1])) != int(p.group(1)):
                out.append(f"{COR}légende Insta : {p.group(1)} % faux pour {n[0][0]} sur {n[0][1]}")
    # 5. règles d'écriture
    for rx, lib in ((r"·", "point médian"), (r"—", "tiret long"), (r"\b5\s*(contre|c)\s*4\b", "« 5 contre 4 »"),
                    (r"\bfixo\b", "« fixo »"), (r"\b(nan|none|null)\b", "valeur vide")):
        if re.search(rx, legende, re.I):
            out.append(f"{COR}légende Insta : {lib}")
    return out
