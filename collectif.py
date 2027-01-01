"""Équipe suivie en collectif : seuls ses buteurs sont cochés dans Nacsport (méthode de Victor pour l'adversaire).

Règle : les joueurs de l'équipe analysée sont tous tagués. Pour l'adversaire, on ne tague que les stats collectives,
plus parfois le nom du buteur sur « But ADV ». Ce nom ne sert à rien (la base buteurs fait foi pour les buteurs)
et fausserait tout : l'adversaire aurait des « joueurs » avec un but et zéro tir, ses duels compteraient 0/0, etc.

Une équipe est « collective » quand tous ses boutons joueurs ne sont posés que sur ses tags But ou Passe décisive.
Les boutons des joueurs de l'autre équipe posés sur ses tags (gardien qui subit le tir, défenseur du duel) ne comptent
pas : un joueur est de l'équipe de ses relances, ou à défaut de ses actions à lui (tirs, pertes, passes loupées).
On retire alors ces boutons buteurs du brut et du XML, avant tout calcul : l'équipe redevient une équipe non taguée."""
import re
import unicodedata
import xml.etree.ElementTree as ET

import openpyxl

JOUEUR = re.compile(r"^\s*(\d+)\.\s*(.+?)\s*$")
BUT = ("but", "passe desicive", "passe decisive")
PROPRES = ("tir cadre", "tir hc", "tir contre", "poteau", "but", "perte de balle", "ballon rendu", "passe loupee",
           "relance facile reussi", "relance difficile reussi", "relance difficile loupee", "relance facile loupee",
           "passe desicive", "passe decisive")


def _n(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


def _code(code, equipes):
    """« Tir Cadré GOAL » -> ('tir cadre', 'GOAL')"""
    c = _n(code)
    for e in equipes:
        if c.endswith(" " + _n(e)):
            return c[: -len(_n(e))].strip(), e
    return c, None


def _analyse(tags, equipes):
    """tags = [(action, équipe, [boutons joueurs])] -> {équipe collective: boutons à retirer}"""
    gk, fait, vu = {}, {}, {}
    for a, e, L in tags:
        if e is None:
            continue
        for j in L:
            vu.setdefault(j, set()).add((a, e))
            if a.startswith("relance"):
                gk.setdefault(j, e)
            elif a in PROPRES and a not in BUT:
                fait.setdefault(j, {}).setdefault(e, 0)
                fait[j][e] += 1

    def equipe_de(j):
        if j in gk:                          # ses relances disent son équipe
            return gk[j]
        if j in fait:                        # sinon ses actions à lui (tirs, pertes, passes loupées)
            return max(fait[j], key=fait[j].get)
        e = {t for a, t in vu[j] if a in BUT}
        return e.pop() if len(e) == 1 else None
    out = {}
    for e in equipes:
        siens = [j for j in vu if equipe_de(j) == e]
        if siens and all(all(t == e and a in BUT for a, t in vu[j]) for j in siens):
            out[e] = set(siens)
    return out


def depuis_xml(xml_path, equipes):
    root = ET.parse(xml_path).getroot()
    tags = []
    for i in root.iter("instance"):
        a, e = _code(i.findtext("code"), equipes)
        L = [l.findtext("text").strip() for l in i.findall("label") if l.findtext("text") and JOUEUR.match(l.findtext("text"))]
        tags.append((a, e, L))
    return _analyse(tags, equipes)


def depuis_brut(raw_path, equipes):
    ws = openpyxl.load_workbook(raw_path, data_only=True)["Sheet1"]
    R = list(ws.iter_rows(values_only=True))
    tete = R[0]
    tags = []
    for r in R[1:]:
        if not r or r[0] is None:
            continue
        a, e = _code(r[0], equipes)
        for k, h in enumerate(tete):
            if k and h and JOUEUR.match(str(h)) and isinstance(r[k], (int, float)) and r[k]:
                tags += [(a, e, [str(h).strip()])] * int(r[k])
    return _analyse(tags, equipes)


def appliquer(raw_path, xml_path, equipes):
    """Retire, en place, les boutons buteurs d'une équipe suivie en collectif. Renvoie les messages pour Victor."""
    C = depuis_xml(xml_path, equipes) if xml_path else {}
    if raw_path:
        for e, s in depuis_brut(raw_path, equipes).items():
            C.setdefault(e, set()).update(s)
    if not C:
        return []
    retire = {j for s in C.values() for j in s}
    if raw_path:
        wb = openpyxl.load_workbook(raw_path)
        ws = wb["Sheet1"]
        for c in ws[1]:
            if c.value and str(c.value).strip() in retire:
                c.value = None                       # colonne ignorée par la lecture du brut
        wb.save(raw_path)
    if xml_path:
        tree = ET.parse(xml_path)
        for i in tree.getroot().iter("instance"):
            for l in list(i.findall("label")):
                if (l.findtext("text") or "").strip() in retire:
                    i.remove(l)
        tree.write(xml_path, encoding="utf-8", xml_declaration=True)
    return [f"Info : {e} suivi en collectif (seuls ses buteurs sont cochés : {', '.join(sorted(s))}). "
            "Ces boutons sont ignorés : buteurs de la base, stats collectives par les tags d'équipe." for e, s in C.items()]
