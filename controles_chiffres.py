"""
Relecture « aucun chiffre inventé » d'un PDF envoyé à un club (dossier adversaire, état des lieux, bilan, rapport club).

Chaque nombre imprimé dans le PDF doit venir du calcul (ctx) : on rassemble tous les nombres du ctx,
on relit le PDF, et tout nombre imprimé qui n'est nulle part dans le calcul est signalé.
En plus, les bilans V / N / D, points et buts trouvés dans le ctx sont recomptés.
"""
import re

COR, VER = "À corriger : ", "À vérifier : "
NB = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)(?![\w])")


def _nombres(x, acc, vus=None):
    vus = vus if vus is not None else set()
    if id(x) in vus:
        return acc
    if isinstance(x, (dict, list, tuple, set)):
        vus.add(id(x))
    if isinstance(x, bool) or x is None:
        return acc
    if isinstance(x, (int, float)):
        if x == x:
            for v in (x, round(x), round(x, 1), round(x, 2), abs(x)):
                acc.add(_cle(v))
            if isinstance(x, float) and 0 < abs(x) <= 1:     # part, en pourcentage
                acc.add(_cle(round(100 * x)))
                acc.add(_cle(round(100 * x, 1)))
    elif isinstance(x, str):
        for m in NB.findall(x):
            acc.add(_cle(m))
    elif isinstance(x, dict):
        for k, v in x.items():
            _nombres(k, acc, vus)
            _nombres(v, acc, vus)
    elif isinstance(x, (list, tuple, set)):
        for v in x:
            _nombres(v, acc, vus)
    else:
        _nombres(str(x), acc, vus)
    return acc


def _cle(v):
    s = str(v).replace(",", ".")
    try:
        f = float(s)
    except ValueError:
        return s
    return str(int(f)) if f == int(f) else f"{f:g}"


def inventes(pdf_path, ctx, textes=None, autorises=(), ignorer=()):
    """textes : phrases écrites à la main (leurs chiffres sont signalés à part, non vérifiés)."""
    import pymupdf
    connus = _nombres(ctx, set())
    connus |= {_cle(a) for a in autorises}
    a_la_main = _nombres(textes, set()) if textes else set()
    out = []
    doc = pymupdf.open(pdf_path)
    for i, page in enumerate(doc, 1):
        connus.add(_cle(i))                                   # numéro de page
        if i in ignorer:
            continue
        txt = page.get_text()
        txt = re.sub(r"\b(19|20)\d{2}\b", " ", txt)            # années
        txt = re.sub(r"\b\d{1,2}/\d{1,2}(/\d{2,4})?\b", " ", txt)   # dates
        txt = re.sub(r"\b\d{1,2}[h:]\d{2}\b", " ", txt)         # heures
        txt = re.sub(r"\b\d{1,2}\s*-\s*\d{1,2}\b", lambda m: " ".join(re.findall(r"\d+", m.group(0))), txt)
        hors = []
        for m in NB.findall(txt):
            k = _cle(m)
            if k not in connus and k not in hors:
                hors.append(k)
        for k in hors:
            if k in a_la_main:
                out.append(f"{VER}page {i:02d} : « {k} » vient d'une phrase écrite à la main, chiffre non vérifié")
            else:
                out.append(f"{COR}page {i:02d} : « {k} » imprimé mais absent du calcul (chiffre inventé ou mal recopié)")
    # bilans recomptés
    def bilans(x, chemin="", vus=None):
        vus = vus if vus is not None else set()
        if id(x) in vus:
            return
        vus.add(id(x))
        if isinstance(x, dict):
            if {"V", "N", "D", "n"} <= set(x) and all(isinstance(x[k], int) for k in ("V", "N", "D", "n")):
                if x["V"] + x["N"] + x["D"] != x["n"]:
                    out.append(f"{COR}bilan {chemin} : {x['V']} V + {x['N']} N + {x['D']} D ≠ {x['n']} matchs")
            for k, v in x.items():
                bilans(v, f"{chemin}.{k}" if chemin else str(k), vus)
        elif isinstance(x, (list, tuple)):
            for k, v in enumerate(x):
                bilans(v, f"{chemin}[{k}]", vus)
    bilans(ctx)
    return list(dict.fromkeys(out))
