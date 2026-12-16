"""
Localisation des erreurs dans le XML Nacsport : pour chaque écart de stats, retrouver les tags en cause
(temps vidéo comme sur la timeline Nacsport, ID, catégorie, joueurs cochés) et dire quoi changer.

Règles de tag (celles de parse_match) :
- un tag « Catégorie ÉQUIPE » compte 1 pour chaque joueur coché ;
- duel, faute subie, récupération, interception : le joueur de l'équipe qui fait l'action + le joueur adverse
  concerné (défenseur, fautif, joueur qui perd le ballon) quand les deux équipes sont taguées ;
- tir cadré et but : le tireur + le gardien adverse quand les deux équipes sont taguées ;
- en rapport « une équipe », seul le joueur de l'équipe analysée est coché (auteur ou victime).
"""
import difflib
import re
import unicodedata

import pages_match as P

RE_JOUEUR = re.compile(r"^\s*(\d+)\s*\.\s*(.+?)\s*$")


def _n(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return " ".join(s.split()).upper()


def vid(t):
    """Temps vidéo comme la timeline Nacsport : 12:05, ou 1:17:17 au-delà d'une heure."""
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def _joueur(label):
    """« 19. DEMBELE » -> (19, 'DEMBELE') ; les cases terrain « T_… » et les descripteurs -> None."""
    if not label or str(label).upper().startswith("T_"):
        return None
    m = RE_JOUEUR.match(str(label))
    return (int(m.group(1)), _n(m.group(2))) if m else None


def _tag(i):
    qui = ", ".join(l[0] for l in i["labels"] if _joueur(l[0])) or "aucun joueur coché"
    return f"{vid(i['t'])} (ID {i['id']}, « {' '.join(i['code'].split())} », {qui})"


def _equipe(code, equipes):
    c = _n(code)
    return next((e for e in equipes if c.endswith(" " + _n(e))), None)


def _cat(code, eq):
    return _n(code)[: -len(_n(eq)) - 1]


def _proche(nom, noms, seuil=0.8):
    m = difflib.get_close_matches(nom, list(noms), n=1, cutoff=seuil)
    return m[0] if m else None


def absents_compo(raw_path, xml_path, compo, equipes, equipe_analysee=None, fichier_compo="Compo D1 .xlsx"):
    """Joueurs de la feuille brute (colonnes « 19. NOM ») absents de la compo : leurs stats sont perdues.
    Cas du rapport d'une équipe : seuls ses joueurs sont cochés, un joueur absent de sa compo est rangé chez
    l'adversaire. Renvoie des lignes « À corriger » avec la ligne exacte à mettre dans la compo et ses tags."""
    import parse_match as PM
    header, _ = PM.load_raw(raw_path)
    connus = {(int(p["numero"]), _n(p["nom"])): e for e in equipes for p in compo.get(e, [])}
    if not connus:
        return []
    if not equipe_analysee and any(not compo.get(e) for e in equipes):
        return []   # une équipe sans compo : impossible de dire à qui appartient un joueur coché
    absents = []
    for h in header[1:]:
        if h is None or h in ("Gardien Volant", "Power Play") or str(h).startswith("But ") or PM.colonne_descripteur(h):
            continue
        j = _joueur(h)
        if j and j not in connus:
            absents.append((j, str(h).strip()))
    inst = sorted(P._instances(xml_path), key=lambda i: i["t"]) if xml_path else []
    out = []
    for (num, nom), libelle in absents:
        lst = [i for i in inst if any((lambda j: j and j[0] == num and (j[1] == nom or _proche(nom, [j[1]])))(_joueur(l[0]))
                                      for l in i["labels"])]
        meme_nom = [(n_, e) for (n_, nm), e in connus.items() if nm == nom]
        meme_num = {nm: e for (n_, nm), e in connus.items() if n_ == num}
        proche = _proche(nom, meme_num, 0.6)
        if meme_nom:
            n_, e = meme_nom[0]
            quoi = (f"Dans la compo {e}, {nom} a le n°{n_} : corrige le numéro (bouton Nacsport « {libelle} » "
                    f"ou colonne Numéro de la feuille {e} de « {fichier_compo} »)")
        elif proche:
            e = meme_num[proche]
            quoi = (f"Dans la compo {e}, le n°{num} s'appelle {proche} : mets la même orthographe des deux côtés "
                    f"(bouton Nacsport « {libelle} », ou ajoute {nom} dans la colonne Alias de la feuille {e})")
        else:
            eq = equipe_analysee or "de son équipe"
            quoi = (f"Ajoute une ligne dans la feuille {eq} de « {fichier_compo} » : Nom {nom}, Gardien NON (OUI si "
                    f"gardien), Numéro {num}" +
                    (f", ou décoche-le s'il n'a pas joué pour {equipe_analysee}" if equipe_analysee else ""))
        detail = " ; ".join(_tag(i) for i in lst[:12]) + (f" ; et {len(lst) - 12} autre(s)" if len(lst) > 12 else "")
        out.append(f"À corriger : « {libelle} » est dans la feuille brute mais absent de la compo, ses stats sont "
                   f"perdues (duels, fautes, tirs…). {quoi}." + (f" Tags : {detail}" if detail else ""))
    return out


# catégorie (sans accents, majuscules) -> rôle du joueur adverse attendu sur le tag quand les deux équipes sont taguées
CROISES = {
    "DUEL GAGNE OFF": ("duels", "le défenseur {adv}"),
    "DUEL PERDU OFF": ("duels", "le défenseur {adv}"),
    "FAUTE SUBIE": ("fautes", "le joueur {adv} qui fait la faute"),
    "TIR CADRE": ("tirs", "le gardien {adv}"),
    "BUT": ("buts", "le gardien {adv}"),
    "RECUPERATION": ("pertes", "le joueur {adv} qui perd le ballon"),
    "INTERCEPTION": ("passes", "le joueur {adv} qui fait la passe"),
}


def _rattacher(j, equipe_de):
    """Bouton Nacsport écrit un peu autrement que la compo (« 3.GUEDDOURRA » / GUEDDOURA) : même numéro, nom proche."""
    if j in equipe_de:
        return j
    nm = _proche(j[1], [k[1] for k in equipe_de if k[0] == j[0]])
    return (j[0], nm) if nm else j


def croises(xml_path, compo, equipes, themes=None, csc=None):
    """Rapport des deux équipes : tags où il manque un joueur (ou il y en a deux) d'un côté.
    themes : sous-ensemble de {duels, fautes, tirs, buts, pertes, passes}. csc : {équipe: nb de buts contre son
    camp dans la base} ; ces clips But n'ont aucun joueur de l'équipe qui marque, c'est normal.
    Renvoie des lignes précises."""
    csc = dict(csc or {})
    if any(not compo.get(e) for e in equipes):
        return []
    equipe_de = {}
    gardiens = {e: set() for e in equipes}
    for e in equipes:
        for p in compo[e]:
            for nm in filter(None, (p["nom"], p.get("alias"))):
                equipe_de[(int(p["numero"]), _n(nm))] = e
                if p.get("gardien"):
                    gardiens[e].add(_n(nm))
    out = []
    for i in sorted(P._instances(xml_path), key=lambda i: i["t"]):
        eq = _equipe(i["code"], equipes)
        if not eq:
            continue
        cat = _cat(i["code"], eq)
        regle = CROISES.get(cat)
        if not regle or (themes and regle[0] not in themes):
            continue
        adv = next(e for e in equipes if e != eq)
        js = [_rattacher(j, equipe_de) for j in (_joueur(l[0]) for l in i["labels"]) if j]
        a = [j for j in js if equipe_de.get(j) == eq]
        b = [j for j in js if equipe_de.get(j) == adv]
        if cat == "BUT" and not a and csc.get(eq, 0) > 0:
            csc[eq] -= 1          # contre son camp (base buteurs) : seul le gardien adverse est coché
            continue
        manque = []
        if len(a) != 1:
            manque.append(f"{len(a)} joueur(s) {eq} coché(s) au lieu d'1")
        if regle[0] in ("tirs", "buts"):
            if not gardiens[adv]:
                b_ok = True
            else:
                b_ok = len(b) == 1 and b[0][1] in gardiens[adv]
        else:
            b_ok = len(b) == 1
        if not b_ok:
            role = regle[1].format(adv=adv)
            manque.append(f"{role} n'est pas coché" if not b else f"{len(b)} joueur(s) {adv} coché(s), il faut {role}")
        if manque:
            out.append(f"↳ {_tag(i)} : " + " ; ".join(manque))
    return out


def double_coches(xml_path, compo, equipes, categorie, equipe):
    """Tags d'une catégorie où deux joueurs de la même équipe sont cochés (la feuille compte 2 pour 1 action)."""
    equipe_de = {(int(p["numero"]), _n(nm)): e for e in equipes for p in compo.get(e, [])
                 for nm in filter(None, (p["nom"], p.get("alias")))}
    cle = _n(categorie)
    out = []
    for i in sorted(P._instances(xml_path), key=lambda i: i["t"]):
        if _n(i["code"]) != cle:
            continue
        js = [_rattacher(j, equipe_de) for j in (_joueur(l[0]) for l in i["labels"]) if j]
        par_eq = {}
        for j in js:
            par_eq.setdefault(equipe_de.get(j, equipe), []).append(j)
        for e, lst in par_eq.items():
            if len(lst) > 1 and (equipe is None or e == equipe):
                out.append(f"↳ {_tag(i)} : {len(lst)} joueurs {e} cochés, n'en garde qu'un")
    return out


def tags(xml_path, categorie, equipe):
    """Tous les tags « Catégorie ÉQUIPE », en texte « 12:05 (ID 34, …, joueurs) »."""
    cle = _n(f"{categorie} {equipe}")
    return [_tag(i) for i in sorted(P._instances(xml_path), key=lambda i: i["t"]) if _n(i["code"]) == cle]


def relances_sans_perte(xml_path, equipe, adv, gardien, fenetre=10):
    """Relances difficiles loupées du gardien sans « Passe Loupée » de son équipe ni « Interception » adverse
    à moins de `fenetre` secondes avec lui coché : c'est ce tag qui manque."""
    inst = sorted(P._instances(xml_path), key=lambda i: i["t"])
    g = _n(gardien)
    coche = lambda i: any((_joueur(l[0]) or (0, ""))[1] == g for l in i["labels"])
    rel = [i for i in inst if _n(i["code"]) == _n(f"Relance Difficile Loupee {equipe}") and coche(i)]
    pertes = [i for i in inst if _n(i["code"]) in (_n(f"Passe Loupee {equipe}"), _n(f"Interception {adv}")) and coche(i)]
    out = []
    for r in rel:
        if not any(abs(p["t"] - r["t"]) <= fenetre for p in pertes):
            out.append(f"↳ {_tag(r)} : ajoute « Passe Loupée {equipe} » ou « Interception {adv} » avec {gardien} coché")
    return out


def une_seule_stat(raw_path, xml_path=None):
    """Joueurs qui n'ont qu'une seule stat dans tout le match : souvent un mauvais bouton (joueur qui n'a pas joué
    coché à la place d'un autre). Renvoie des lignes « À vérifier » avec le tag au temps vidéo."""
    import parse_match as PM
    header, rows = PM.load_raw(raw_path)
    inst = sorted(P._instances(xml_path), key=lambda i: i["t"]) if xml_path else []
    out = []
    for idx, h in enumerate(header):
        j = _joueur(h) if idx else None
        if not j:
            continue
        lignes = [(lab, v) for lab, vals in rows if "total" not in str(lab).lower()
                  for v in [vals[idx] if idx < len(vals) else None] if isinstance(v, (int, float)) and v]
        if sum(v for _, v in lignes) != 1:
            continue
        lab = " ".join(str(lignes[0][0]).split())
        ou = [i for i in inst if _n(i["code"]) == _n(lab)
              and any(_joueur(l[0]) == j for l in i["labels"])]
        ou_txt = f" à {vid(ou[0]['t'])} (vidéo, ID {ou[0]['id']})" if ou else ""
        out.append(f"À vérifier : « {str(h).strip()} » n'a qu'une seule stat dans le match (« {lab} »{ou_txt}). "
                   "S'il n'a pas joué, c'est un mauvais bouton : coche le bon joueur sur ce tag")
    return out
