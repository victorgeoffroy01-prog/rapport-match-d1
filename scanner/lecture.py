"""Lecture du PDF fini, page par page, en jetons de texte. Aucun code du générateur."""
import re

import pymupdf

NUM = re.compile(r"^(\d+(?:[.,]\d+)?)( ?%)?$|^(\d+)'$|^(\d+)-(\d+)$|^(\d+)/(\d+)$|^\d+ min \d{2}")


def num(t):
    return bool(NUM.match(t))


class Page:
    def __init__(self, k, texte, lignes=()):
        self.k = k
        self.lignes = list(lignes)   # (texte, x, y) : pour les pages en colonnes (cartes des buts)
        self.tok = [l.strip() for l in texte.split('\n') if l.strip()]
        self.vus = set()           # index des jetons déjà vérifiés

    @property
    def titre(self):
        return ' '.join(self.tok[:6])

    def cherche(self, lib, n=1, entoure=True):
        """n-ième occurrence de lib entourée de deux nombres (a LIB b) : (index, a, b)."""
        c = 0
        for i, t in enumerate(self.tok):
            if t.upper() == lib.upper():
                if not entoure or (0 < i < len(self.tok) - 1 and num(self.tok[i - 1]) and num(self.tok[i + 1])):
                    c += 1
                    if c == n:
                        return i
        return None

    def apres(self, lib, k=1, n=1):
        """k jetons qui suivent la n-ième occurrence exacte de lib."""
        c = 0
        for i, t in enumerate(self.tok):
            if t.upper() == lib.upper():
                c += 1
                if c == n:
                    return i, self.tok[i + 1:i + 1 + k]
        return None, []

    def marque(self, *ix):
        for i in ix:
            if i is not None:
                self.vus.add(i)

    def restes(self):
        """Nombres de la page qu'aucune vérification n'a lus (numéro de page exclu)."""
        out = []
        for i, t in enumerate(self.tok):
            if i not in self.vus and num(t) and t != f"{self.k:02d}":
                out.append(t)
        return out


def _lignes(p):
    out = []
    for b in p.get_text('dict')['blocks']:
        for l in b.get('lines', []):
            t = ''.join(s['text'] for s in l['spans']).strip()
            if t:
                out.append((t, l['bbox'][0], l['bbox'][1]))
    return out


def _morceaux(p):
    """Un jeton par morceau de texte du PDF (pages matplotlib : chaque texte posé est un morceau)."""
    out = []
    for b in p.get_text('dict')['blocks']:
        for l in b.get('lines', []):
            for s in l['spans']:
                if s['text'].strip():
                    out.append(s['text'].strip())
    return '\n'.join(out)


def lire(pdf, morceaux=False):
    return [Page(k, _morceaux(p) if morceaux else p.get_text(), _lignes(p)) for k, p in enumerate(pymupdf.open(pdf), 1)]


def entier(t):
    m = re.match(r"^(\d+)", t.replace(' ', ''))
    return int(m.group(1)) if m else None
