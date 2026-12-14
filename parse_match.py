"""
Parsing + calcul des stats de match D1 Futsal à partir de la feuille brute (export outil de tag)
et d'une compo (xlsx, 1 feuille par équipe : Nom / Gardien / Numéro).

Principe général observé sur la feuille brute :
- Chaque ligne = un type d'événement, nommé "<Catégorie> <ÉQUIPE>".
- Certaines catégories sont "bilatérales" : la ligne tague à la fois le joueur auteur (de l'équipe nommée)
  ET son vis-à-vis (équipe adverse), avec un sens différent pour chacun :
    Duel Gagné/Perdu OFF, Faute Subie, Interception, Récupération, Tir Cadré, But.
- D'autres catégories sont "solo" (un seul camp tagué) : Perte de balle, Ballon Rendu, Passe Loupée,
  Passe Décisive, Poteau, Relances gardien, Tir HC, Tir Contré.
- D'autres enfin sont des tags de volume au niveau équipe uniquement (pas de joueur) : ATT 4-0/1-2-1/générique,
  Trans OFF, Touche OFF/DEF, Corner, Coup Franc, Sortie de Jeu, Gardien Volant, Power Play.
"""
import openpyxl
import re
import difflib
from collections import defaultdict

# "10. NOM" ou "5 NOM" (le point est parfois oublié dans la feuille de tag)
HEADER_RE = re.compile(r"^\s*(\d+)\s*\.?\s*(.+?)\s*$")

# Nom de feuille de compo -> nom utilisé dans les libellés de la feuille de tag
COMPO_TEAM_ALIASES = {"EDF": "FRANCE"}
# Nom d'équipe -> nom de l'onglet équipe dans la base buteurs (si différent)
GOALS_SHEET_ALIASES = {"FRANCE": "EDF"}

# Catégories connues de la feuille de tag (pour déduire une équipe adverse sans compo)
KNOWN_CATEGORIES = sorted([
    "ATT 4-0", "ATT 1-2-1", "ATT", "Trans OFF", "Touche OFF", "Touche DEF", "Coup Franc", "Corner",
    "Penalty", "Jet Franc", "Duel Gagné OFF", "Duel Perdu OFF", "Ballon Rendu", "Perte de balle",
    "Relance Facile Réussi", "Relance Difficile Réussi", "Relance Difficile Loupée", "Interception",
    "Récupération", "Faute Subie", "Tir Cadré", "Tir HC", "Tir Contré", "But", "Passe Loupée",
    "Passe Désicive", "Passe Décisive", "Poteau",
], key=len, reverse=True)


_CACHE_CLASSEURS = {}


def charger_classeur(path, data_only=True):
    """Ouvre un classeur Excel en ne gardant que la zone réellement remplie.
    Certains fichiers déclarent 16 384 colonnes et des milliers de lignes vides (mise en forme
    étendue dans LibreOffice) : les lire tels quels prend plusieurs Go de mémoire et fait planter
    l'appli. On recopie seulement les cellules utiles dans un classeur en mémoire (mis en cache)."""
    import os
    cle = (os.path.abspath(path), os.path.getmtime(path), os.path.getsize(path), data_only)
    if cle in _CACHE_CLASSEURS:
        return _CACHE_CLASSEURS[cle]
    src = openpyxl.load_workbook(path, read_only=True, data_only=data_only)
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for ws in src.worksheets:
        dst = wb.create_sheet(ws.title)
        lignes, vides, larg = [], 0, 0
        ws.reset_dimensions()            # la taille déclarée dans le fichier est parfois fausse (Nacsport)
        for row in ws.iter_rows(values_only=True):
            row = row[:2000]
            fin = len(row)
            while fin and (row[fin - 1] is None or row[fin - 1] == ""):
                fin -= 1
            if fin == 0:
                vides += 1
                if vides > 200:          # 200 lignes vides de suite : fin des données
                    break
                lignes.append(())
                continue
            vides = 0
            larg = max(larg, fin)
            lignes.append(row[:fin])
        while lignes and not lignes[-1]:
            lignes.pop()
        for row in lignes:
            dst.append(list(row) if row else [None])
    src.close()
    if len(_CACHE_CLASSEURS) > 8:
        _CACHE_CLASSEURS.clear()
    _CACHE_CLASSEURS[cle] = wb
    return wb

def colonne_descripteur(h):
    """Colonnes de descripteurs qui ne sont pas des joueurs : joueurs sur le terrain aux buts (T_9.LUTIN),
    entrées dans la moitié adverse (Entrée_gauche, Sans_entrée...), repères de chrono (2, 4 ... 40)."""
    t = str(h).strip()
    return t.upper().startswith(("T_", "ENTR", "SANS")) or t.isdigit()


RAW_PATH = "LAVAL_-_NICE.xlsx"
COMPO_PATH = "Compo_D1_.xlsx"


def load_compo(path):
    """Colonnes attendues : Nom / Gardien / Numéro / Alias (optionnelle).
    Alias sert uniquement pour rattacher un buteur de la base buts quand son nom y est écrit
    différemment que dans la feuille de tag (ex. compo='DONGO', base buts='DONGMO')."""
    wb = charger_classeur(path)
    compo = {}  # team -> list of dict(nom, numero, gardien, alias)
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        team = str(ws.cell(row=1, column=2).value).strip()
        team = COMPO_TEAM_ALIASES.get(team.upper(), team)
        players = []
        header_row = next(r for r in range(1, ws.max_row + 1) if ws.cell(row=r, column=1).value == "Nom")
        header_cells = [str(c.value).strip() if c.value else "" for c in ws[header_row]]
        alias_col = next((i for i, h in enumerate(header_cells) if h.lower().startswith("alias")), None)
        for row in ws.iter_rows(min_row=header_row + 1, max_row=ws.max_row):
            nom = row[0].value
            if nom is None:
                continue
            gardien = str(row[1].value).strip().upper() == "OUI"
            numero_brut = row[2].value
            if numero_brut is None or str(numero_brut).strip() == "":
                raise CompoError(
                    f"Compo '{team}' : le joueur '{nom}' n'a pas de numéro renseigné (colonne Numéro vide, "
                    f"ligne {row[0].row}). Complète-la avant de régénérer le rapport."
                )
            try:
                numero = int(numero_brut)
            except (TypeError, ValueError):
                raise CompoError(
                    f"Compo '{team}' : le numéro du joueur '{nom}' n'est pas un nombre valide "
                    f"('{numero_brut}', ligne {row[0].row})."
                )
            alias = str(row[alias_col].value).strip().upper() if alias_col is not None and row[alias_col].value else None
            players.append({"nom": str(nom).strip().upper(), "numero": numero, "gardien": gardien, "alias": alias})
        compo[team] = players
    return compo


def load_raw(path):
    wb = charger_classeur(path)
    ws = wb["Sheet1"]
    header = [c.value for c in ws[1]]
    rows = []
    for r in range(2, ws.max_row + 1):
        label = ws.cell(row=r, column=1).value
        if label is None:
            continue
        values = [ws.cell(row=r, column=c).value for c in range(1, ws.max_column + 1)]
        rows.append((label, values))
    return header, rows


def build_column_map(header, compo):
    """col_index (0-based dans la liste header, où 0=label) -> (team, player_key) ou type special."""
    col_map = {}
    special_cols = {}
    all_players = {}  # (numero, nom) -> team
    for team, players in compo.items():
        for p in players:
            all_players[(p["numero"], p["nom"])] = team

    header_re = HEADER_RE
    unmatched = []
    for idx, h in enumerate(header):
        if idx == 0 or h is None:
            continue
        if h in ("Gardien Volant", "Power Play"):
            special_cols[idx] = h
            continue
        if colonne_descripteur(h):
            special_cols[idx] = str(h)  # descripteurs lus dans le XML, pas des joueurs
            continue
        if h in ("But LAVAL", "But NICE") or h.startswith("But "):
            special_cols[idx] = h  # qualificatif "action ayant mené à un but", hors scope v1
            continue
        m = header_re.match(str(h))
        if not m:
            unmatched.append((idx, h))
            continue
        numero = int(m.group(1))
        nom = m.group(2).strip().upper()
        team = all_players.get((numero, nom))
        if team is None:
            unmatched.append((idx, h))
            continue
        col_map[idx] = (team, nom)
    return col_map, special_cols, unmatched


class CompoError(Exception):
    """Levée quand la compo et la feuille brute ne matchent pas parfaitement."""
    pass


def validate_compo_vs_raw(header, compo):
    """
    Contrôle un seul sens : une colonne joueur de la feuille brute (donc quelqu'un qui a vraiment
    joué/tagué) doit être reconnue dans la compo, sinon ses stats disparaîtraient silencieusement
    des totaux (cas DUQUE). L'inverse (un joueur de la compo absent de la feuille brute) est normal :
    la compo est l'effectif du club, pas la feuille de match — un remplaçant qui n'a pas joué n'a
    simplement aucune colonne, ce n'est pas une erreur.
    """
    header_re = HEADER_RE
    raw_players = {}  # (numero, nom) -> libellé brut d'origine
    for h in header:
        if h is None or h in ("Gardien Volant", "Power Play") or str(h).startswith("But ") or colonne_descripteur(h):
            continue
        m = header_re.match(str(h))
        if m:
            raw_players[(int(m.group(1)), m.group(2).strip().upper())] = h

    compo_keys = {(p["numero"], p["nom"]): (team, p["nom"]) for team, players in compo.items() for p in players}
    raw_absents = [(key, label) for key, label in raw_players.items() if key not in compo_keys]

    if raw_absents:
        msg = ["Joueur(s) tagué(s) dans la feuille brute mais absent(s) de la compo :"]
        import difflib
        for (numero, nom), label in raw_absents:
            meme_nom = [(n_, t) for (n_, nm), (t, _) in compo_keys.items() if nm == nom]
            meme_num = {nm: t for (n_, nm), (t, _) in compo_keys.items() if n_ == numero}
            proche = difflib.get_close_matches(nom, list(meme_num), n=1, cutoff=0.6)
            if meme_nom:
                quoi = (f"dans la compo {meme_nom[0][1]}, {nom} a le n°{meme_nom[0][0]} : corrige le numéro "
                        "(bouton Nacsport ou colonne Numéro de la compo)")
            elif proche:
                quoi = (f"dans la compo {meme_num[proche[0]]}, le n°{numero} s'appelle {proche[0]} : mets la même "
                        "orthographe dans Nacsport et dans la compo")
            else:
                quoi = (f"ajoute une ligne dans la feuille de son équipe de la compo : Nom {nom}, Gardien NON "
                        f"(OUI si gardien), Numéro {numero}")
            msg.append(f"  - Colonne « {label} » de la feuille brute : joueur absent de la compo, {quoi}.")
        raise CompoError("\n".join(msg))
    return True


class GoalsDbError(Exception):
    """Levée quand un but de la base buteurs ne peut pas être rattaché à un joueur de la compo."""
    pass


# Mapping nom court (compo / feuille de tag) -> nom officiel complet (base buteurs)
TEAM_NAME_MAP = {
    "GOAL": "GOAL FUTSAL CLUB",
    "NANTES": "NANTES METROPOLE F.", "NMF": "NANTES METROPOLE F.",
    "ACASA": "PARIS ACASA FUTSAL", "PARIS ACASA": "PARIS ACASA FUTSAL",
    "LAVAL": "ETOILE LAVALLOISE FC",
    "MTP": "MONTPELLIER MED. F.",
    "SPORTING": "SPORTING CLUB PARIS", "SPORTING PARIS": "SPORTING CLUB PARIS",
    "AVION": "AS AVION FUTSAL",
    "NICE": "NICE FUTSAL CLUB",
    "TOULON": "TOULON METROPOLE F.",
    "TOULOUSE": "UJS TOULOUSE", "UJS": "UJS TOULOUSE",
    "ARTISTE": "ARTISTES FUTSAL", "ARTISTES": "ARTISTES FUTSAL",
    "GARGES": "GARGES",  # nom officiel pas encore confirmé (pas encore de but dans la base) — à corriger dès qu'on le voit
    "FRANCE": "FRANCE", "EDF": "FRANCE", "MOLDAVIE": "MOLDAVIE",
}


def official(team):
    """Nom officiel dans la base buteurs ; si l'équipe n'est pas dans le dictionnaire (adversaire
    international par ex.), on suppose que la base utilise le même nom que la feuille de tag."""
    return TEAM_NAME_MAP.get(team, team)


def _eq(nom):
    """Nom d'équipe comparable : majuscules, sans accents ni espaces en trop, EDF = FRANCE."""
    import unicodedata
    t = unicodedata.normalize("NFKD", str(nom or "")).encode("ascii", "ignore").decode().upper()
    t = " ".join(t.split())
    return {"EDF": "FRANCE", "EQUIPE DE FRANCE": "FRANCE"}.get(t, t)


def _jr(v):
    """Journée comparable : tirets longs ou courts, espaces et majuscules ignorés."""
    t = str(v if v is not None else "").replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    return " ".join(t.replace("-", " - ").split()).lower()


def _same_journee(cell, wanted):
    if wanted is None:
        return True
    if cell == wanted:
        return True
    return _jr(cell) == _jr(wanted)


def resolve_journee(goals_db_path, team_a, team_b, journee=None):
    """Retourne la valeur exacte de la colonne 'journee' de la base pour ce match.
    journee=None -> déduit automatiquement depuis le couple d'équipes (erreur s'il y a plusieurs matchs)."""
    off = {official(team_a), official(team_b)}
    wb = charger_classeur(goals_db_path)
    sheet_name = next((s for s in wb.sheetnames if s.strip().upper().startswith("BUT D1")), None)
    if sheet_name is None:
        raise GoalsDbError("Onglet maître 'BUT D1' introuvable dans le fichier buteurs.")
    ws = wb[sheet_name]
    header = [c.value for c in ws[1]]
    col = {h: i for i, h in enumerate(header) if h}
    found = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        if r[col["journee"]] is None:
            continue
        if {_eq(r[col["equipe_domicile"]]), _eq(r[col["equipe_exterieure"]])} == {_eq(o) for o in off} \
                and _same_journee(r[col["journee"]], journee):
            if r[col["journee"]] not in found:
                found.append(r[col["journee"]])
    if not found:
        vus = sorted({f"{r[col['journee']]} : {r[col['equipe_domicile']]} - {r[col['equipe_exterieure']]}"
                      for r in ws.iter_rows(min_row=2, values_only=True)
                      if r[col["journee"]] is not None and ({_eq(r[col["equipe_domicile"]]), _eq(r[col["equipe_exterieure"]])}
                                                           & {_eq(o) for o in off})})
        raise GoalsDbError(f"Aucun but trouvé pour {team_a} vs {team_b} (journée : {journee or 'auto'}) dans la base "
                           f"buteurs. Matchs de ces équipes dans la base : {'; '.join(vus) or 'aucun'}.")
    if len(found) > 1:
        raise GoalsDbError(f"Plusieurs matchs {team_a} vs {team_b} dans la base : {found}. Précise le match (journée).")
    return found[0]


def _mots(t):
    """Mots d'un nom, sans accents ni ponctuation ni numéro : 'ABDESSAMAD  Mohammed' -> {'ABDESSAMAD', 'MOHAMMED'}."""
    import unicodedata
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().upper()
    return set(re.sub(r"[^A-Z ]", " ", t).split())


def _une_lettre(a, b):
    """True si a et b ne diffèrent que d'une lettre (remplacée, ajoutée ou enlevée)."""
    if a == b or abs(len(a) - len(b)) > 1:
        return a == b
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    if len(a) > len(b):
        a, b = b, a
    return any(b[:i] + b[i + 1:] == a for i in range(len(b)))


def match_scorer_name(full_name, compo_players):
    """Fait correspondre un nom complet de la base ('ABDESSAMAD MOHAMMED') au nom de la compo ('MOHAMMED') :
    tous les mots du nom compo (ou de son alias) doivent être dans le nom complet. Si plusieurs joueurs
    collent, on garde celui dont le nom compo est le plus long ; égalité -> None.
    compo_players : liste de dicts {nom, alias}. Retourne le nom de la compo ou None."""
    full_words = _mots(full_name)
    matches = []
    for p in compo_players:
        for c in [p["nom"]] + ([p["alias"]] if p.get("alias") else []):
            w = _mots(c)
            if w and w.issubset(full_words):
                matches.append((len(w), p["nom"]))
                break
    if not matches:
        # faute de frappe d'une lettre sur un mot de 5 lettres ou plus (DEL MOREL / DEL MORAL), si un seul joueur colle
        for p in compo_players:
            for c in [p["nom"]] + ([p["alias"]] if p.get("alias") else []):
                w = _mots(c)
                if w and all(m in full_words or (len(m) >= 5 and any(_une_lettre(m, f) for f in full_words))
                             for m in w):
                    matches.append((len(w), p["nom"]))
                    break
        if len(matches) != 1:
            return None
    if not matches:
        return None
    matches.sort(reverse=True)
    if len(matches) > 1 and matches[0][0] == matches[1][0]:
        return None
    return matches[0][1]


def _origine_from_team_sheet(wb, team_short, journee, minute, scorer_full):
    """Repli : si l'origine est vide dans l'onglet maître, on va la chercher dans l'onglet de
    l'équipe qui a marqué (parfois renseignée là seulement, comme observé sur la saison en cours)."""
    sheet = GOALS_SHEET_ALIASES.get(team_short, team_short)
    if sheet not in wb.sheetnames:
        return None
    ws = wb[sheet]
    header = [c.value for c in ws[1]]
    col = {h: i for i, h in enumerate(header) if h}
    needed = {"journee", "minute", "joueur", "origine_but"}
    if not needed.issubset(col):
        return None
    for r in range(2, ws.max_row + 1):
        row = [ws.cell(row=r, column=c + 1).value for c in range(len(header))]
        if _same_journee(row[col["journee"]], journee) and row[col["minute"]] == minute and row[col["joueur"]] == scorer_full:
            return (row[col["origine_but"]] or "").strip()
    return None


def _but_from_team_sheet(wb, team_short, journee, minute):
    """Repli quand la colonne « joueur » de l'onglet maître est vide : (joueur, origine) lus dans
    l'onglet de l'équipe qui a marqué, même journée et même minute. (None, None) sinon."""
    sheet = GOALS_SHEET_ALIASES.get(team_short, team_short)
    sheet = next((x for x in wb.sheetnames if x.strip().upper() == str(sheet).upper()), None)
    if sheet is None:
        return None, None
    ws = wb[sheet]
    header = [c.value for c in ws[1]]
    col = {h: i for i, h in enumerate(header) if h}
    if not {"journee", "minute", "joueur"}.issubset(col):
        return None, None
    for r in range(2, ws.max_row + 1):
        row = [ws.cell(row=r, column=c + 1).value for c in range(len(header))]
        if _same_journee(row[col["journee"]], journee) and row[col["minute"]] == minute and row[col["joueur"]]:
            return str(row[col["joueur"]]).strip(), (row[col["origine_but"]] if "origine_but" in col else None)
    return None, None


def get_home_away(goals_db_path, team_a, team_b, journee):
    """Détermine qui est domicile/extérieur pour CE match via l'onglet maître de la base buteurs
    (colonnes equipe_domicile/equipe_exterieure). Repli sur (team_a, team_b) tel quel si le match
    n'y est pas trouvé (base pas encore à jour, etc.)."""
    off_a, off_b = official(team_a), official(team_b)
    wb = charger_classeur(goals_db_path)
    sheet_name = next((s for s in wb.sheetnames if s.strip().upper().startswith("BUT D1")), None)
    if sheet_name is None:
        return team_a, team_b
    ws = wb[sheet_name]
    header = [c.value for c in ws[1]]
    col = {h: i for i, h in enumerate(header) if h}
    if not {"journee", "equipe_domicile", "equipe_exterieure"}.issubset(col):
        return team_a, team_b
    for r in range(2, ws.max_row + 1):
        dom = ws.cell(row=r, column=col["equipe_domicile"] + 1).value
        ext = ws.cell(row=r, column=col["equipe_exterieure"] + 1).value
        jr = ws.cell(row=r, column=col["journee"] + 1).value
        if _same_journee(jr, journee) and {_eq(dom), _eq(ext)} == {_eq(off_a), _eq(off_b)}:
            return (team_a, team_b) if _eq(dom) == _eq(off_a) else (team_b, team_a)
    return team_a, team_b


def load_goals_for_match(goals_db_path, team_a, team_b, journee, compo, souples=()):
    """Filtre l'onglet maître 'BUT D1' par journée + les 2 équipes (noms courts de la compo),
    rattache chaque buteur à un nom de la compo, et retourne (buteurs_a, buteurs_b) triés par minute."""
    off_a, off_b = official(team_a), official(team_b)

    wb = charger_classeur(goals_db_path)
    sheet_name = next((s for s in wb.sheetnames if s.strip().upper().startswith("BUT D1")), None)
    if sheet_name is None:
        raise GoalsDbError("Onglet maître 'BUT D1' introuvable dans le fichier buteurs.")
    ws = wb[sheet_name]
    header = [c.value for c in ws[1]]
    col = {h: i for i, h in enumerate(header) if h}

    players_a = [{"nom": p["nom"], "alias": p.get("alias")} for p in compo[team_a]]
    players_b = [{"nom": p["nom"], "alias": p.get("alias")} for p in compo[team_b]]

    buteurs_a, buteurs_b, unmatched = [], [], []
    for r in range(2, ws.max_row + 1):
        row = [ws.cell(row=r, column=c + 1).value for c in range(len(header))]
        if not _same_journee(row[col["journee"]], journee):
            continue
        dom, ext = row[col["equipe_domicile"]], row[col["equipe_exterieure"]]
        if {_eq(dom), _eq(ext)} != {_eq(off_a), _eq(off_b)}:
            continue
        marque = row[col["equipe_marque"]]
        scorer_full = row[col["joueur"]]
        minute = row[col["minute"]]
        if (scorer_full is None or str(scorer_full).strip() == "") and (minute is None or str(minute).strip() == ""):
            continue  # ligne préparée mais pas encore remplie (pas de but)
        origine_eq = None
        if (scorer_full is None or str(scorer_full).strip() == "") and marque:
            # buteur parfois renseigné seulement dans l'onglet de l'équipe (ex. onglet EDF)
            scorer_full, origine_eq = _but_from_team_sheet(wb, team_a if _eq(marque) == _eq(off_a) else team_b,
                                                           journee, minute)
        if scorer_full is None or str(scorer_full).strip() == "":
            raise GoalsDbError(f"Base buteurs, onglet « {sheet_name} » ligne {r} : but de {marque} à la {minute}' "
                               "sans buteur (colonne « joueur » vide, et rien dans l'onglet de l'équipe). "
                               "Mets le nom du buteur, ou CSC pour un but contre son camp.")
        if marque is None or str(marque).strip() == "":
            raise GoalsDbError(f"Base buteurs, ligne {r} : but de {scorer_full} à la {minute}' sans équipe "
                               "(colonne « equipe_marque » vide).")
        scorer_full = str(scorer_full).strip()
        origine = ((row[col["origine_but"]] or "") if "origine_but" in col else "").strip() or (origine_eq or "").strip()
        team_short = team_a if _eq(marque) == _eq(off_a) else team_b
        if not origine:
            origine = _origine_from_team_sheet(wb, team_short, journee, minute, scorer_full) or ""
        candidates = players_a if team_short == team_a else players_b
        if est_csc(scorer_full):
            # contre son camp : pas un joueur, compté pour l'équipe qui en profite (equipe_marque)
            entry = {"minute": f"{minute}'", "joueur": "CSC", "origine": origine or "csc"}
            (buteurs_a if team_short == team_a else buteurs_b).append(entry)
            continue
        # équipe sans compo (adversaire) : on garde le nom complet de la base tel quel
        matched = match_scorer_name(scorer_full, candidates) if candidates else \
            (None if team_short in souples else scorer_full.upper())
        if matched is None:
            # nom introuvable dans l'équipe indiquée : on regarde dans l'autre compo (equipe_marque mal lue)
            autre = players_b if team_short == team_a else players_a
            m2 = match_scorer_name(scorer_full, autre) if autre else None
            if m2:
                matched, team_short = m2, (team_b if team_short == team_a else team_a)
        if matched is None and team_short in souples:
            # adversaire non tagué : on n'empêche pas le rapport, on garde le nom de famille de la base
            matched = str(scorer_full).strip().upper().split()[-1]
        entry = {"minute": f"{minute}'", "joueur": matched or f"?? ({scorer_full})", "origine": origine}
        if matched is None:
            unmatched.append(scorer_full)
        (buteurs_a if team_short == team_a else buteurs_b).append(entry)

    if not buteurs_a and not buteurs_b:
        raise GoalsDbError(f"Aucun but trouvé pour {team_a} vs {team_b} à la journée {journee} dans la base buteurs.")
    if unmatched:
        raise GoalsDbError(
            "Buteur(s) non reconnu(s) dans la compo (nom à corriger dans l'un des deux fichiers) : "
            + ", ".join(unmatched) + f". Joueurs de la compo : {team_a} = "
            + ", ".join(p["nom"] for p in players_a) + f" ; {team_b} = " + ", ".join(p["nom"] for p in players_b)
        )
    buteurs_a.sort(key=lambda g: int(g["minute"].rstrip("'")))
    buteurs_b.sort(key=lambda g: int(g["minute"].rstrip("'")))
    return buteurs_a, buteurs_b


def est_csc(nom):
    """« CSC », « csc », « Contre son camp » : but contre son camp, pas un joueur."""
    n = " ".join(str(nom or "").replace(".", " ").split()).upper()
    return n in ("CSC", "C S C", "CONTRE SON CAMP", "CONTRE-SON-CAMP", "BUT CONTRE SON CAMP")


def build_row_index(rows, teams):
    """(categorie_normalisee, team_ou_None) -> (values_list, total)"""
    idx = {}
    for label, values in rows:
        label_clean = " ".join(str(label).split())  # normalise espaces multiples
        matched_team = None
        for team in teams:
            if label_clean.upper().endswith(" " + team.upper()):
                matched_team = team
                category = label_clean[: -(len(team) + 1)].strip()
                break
        if matched_team is None:
            category = label_clean
        idx[(category, matched_team)] = values
    return idx


def get_val(row_index, category, team, col_idx):
    values = row_index.get((category, team))
    if values is None:
        return 0
    v = values[col_idx]
    return v if isinstance(v, (int, float)) else 0


def get_total(row_index, category, team):
    values = row_index.get((category, team))
    if values is None:
        return 0
    v = values[-1]
    return v if isinstance(v, (int, float)) else 0


def detect_teams_in_raw(rows, known_teams):
    """Déduit les 2 équipes du match depuis les suffixes des libellés de ligne.
    Équipes de la compo reconnues d'abord ; une équipe SANS compo (adversaire d'un match de l'équipe de
    France par ex.) est déduite via les catégories connues ("Duel Gagné OFF MOLDAVIE" -> MOLDAVIE).
    Retourne (equipes_compo_presentes, equipes_sans_compo)."""
    present = set()
    for label, _values in rows:
        label_clean = " ".join(str(label).split()).upper()
        for team in known_teams:
            if label_clean.endswith(" " + team.upper()):
                present.add(team)
    inferred = set()
    for label, _values in rows:
        label_clean = " ".join(str(label).split())
        for cat in KNOWN_CATEGORIES:
            if label_clean.upper().startswith(cat.upper() + " "):
                suffix = label_clean[len(cat) + 1:].strip().upper()
                if suffix and suffix not in {t.upper() for t in known_teams}:
                    inferred.add(suffix)
                break
    if len(present) + len(inferred) != 2 or len(present) == 0:
        raise CompoError(
            f"Impossible de déduire les 2 équipes du match depuis la feuille brute (trouvé : "
            f"{sorted(present | inferred)}). Vérifie que le nom d'équipe dans la compo correspond exactement "
            f"au nom utilisé dans les libellés de la feuille de tag (ex. 'LAVAL' partout, pas 'Laval' ou 'FC Laval')."
        )
    return present, inferred


def build_pseudo_compo(header, rows, row_index, team, compo):
    """Compo minimale d'une équipe sans fichier de compo : toutes les colonnes joueur de la feuille
    brute qui ne sont dans aucune compo connue. Gardien = colonne avec des relances taguées pour cette équipe.
    Garde-fou : un nom très proche d'un joueur de la compo (faute de frappe) bloque, sinon il serait
    rangé chez l'adversaire sans que personne le voie."""
    known = {(p["numero"], p["nom"]) for pl in compo.values() for p in pl}
    known_names = [p["nom"] for pl in compo.values() for p in pl]
    players = []
    for idx, h in enumerate(header):
        if (idx == 0 or h is None or h in ("Gardien Volant", "Power Play") or str(h).startswith("But ")
                or colonne_descripteur(h)):
            continue
        m = HEADER_RE.match(str(h))
        if not m:
            continue
        numero, nom = int(m.group(1)), m.group(2).strip().upper()
        if (numero, nom) in known:
            continue
        close = difflib.get_close_matches(nom, known_names, n=1, cutoff=0.8)
        if close:
            raise CompoError(
                f"La colonne '{h}' de la feuille brute ressemble au joueur '{close[0]}' de la compo mais "
                f"l'orthographe diffère. Corrige l'un des deux fichiers (sinon ce joueur serait compté dans {team})."
            )
        relances = sum(get_val(row_index, cat, team, idx)
                       for cat in ("Relance Facile Réussi", "Relance Difficile Réussi", "Relance Difficile Loupée"))
        players.append({"nom": nom, "numero": numero, "gardien": relances > 0, "alias": None})
    return players


def compute(raw_path=RAW_PATH, compo_path=COMPO_PATH):
    compo_full = load_compo(compo_path)
    header, rows = load_raw(raw_path)
    present, sans_compo = detect_teams_in_raw(rows, list(compo_full.keys()))
    # ordre déterministe : celui des feuilles de la compo, puis l'équipe sans compo
    teams = [t for t in compo_full.keys() if t in present] + sorted(sans_compo)
    compo = {team: compo_full[team] for team in teams if team in compo_full}
    row_index = build_row_index(rows, teams)
    for team in sans_compo:
        compo[team] = build_pseudo_compo(header, rows, row_index, team, compo)
    validate_compo_vs_raw(header, compo)  # lève CompoError et stoppe tout si incohérence
    col_map, special_cols, unmatched = build_column_map(header, compo)

    # stats indiv
    player_stats = {}
    for idx, (team, nom) in col_map.items():
        opp = [t for t in teams if t != team][0]
        gardien = any(p["gardien"] for p in compo[team] if p["nom"] == nom)

        buts = get_val(row_index, "But", team, idx)
        # tags mutuellement exclusifs : un but n'est jamais tagué aussi "Tir Cadré" -> tir cadré réel = tagués + buts
        tir_cadre = get_val(row_index, "Tir Cadré", team, idx) + buts
        tir_hc = get_val(row_index, "Tir HC", team, idx)
        tir_contre = get_val(row_index, "Tir Contré", team, idx)

        duel_off_g = get_val(row_index, "Duel Gagné OFF", team, idx)
        duel_off_p = get_val(row_index, "Duel Perdu OFF", team, idx)
        duel_def_p = get_val(row_index, "Duel Gagné OFF", opp, idx)   # adversaire gagne OFF -> je perds DEF
        duel_def_g = get_val(row_index, "Duel Perdu OFF", opp, idx)   # adversaire perd OFF -> je gagne DEF

        perte_solo = get_val(row_index, "Perte de balle", team, idx)
        ballon_rendu = get_val(row_index, "Ballon Rendu", team, idx)
        recup_adverse = get_val(row_index, "Récupération", opp, idx)
        perte_balle = perte_solo + ballon_rendu + recup_adverse

        recuperation = get_val(row_index, "Récupération", team, idx)
        interception = get_val(row_index, "Interception", team, idx)

        passe_loupee_solo = get_val(row_index, "Passe Loupée", team, idx)
        interception_adverse = get_val(row_index, "Interception", opp, idx)
        passe_loupee = passe_loupee_solo + interception_adverse

        passe_decisive = get_val(row_index, "Passe Désicive", team, idx)
        poteau = get_val(row_index, "Poteau", team, idx)
        tir_hc = tir_hc + poteau  # un poteau est un tir non cadré (non arrêté par le gardien)

        faute_subie = get_val(row_index, "Faute Subie", team, idx)
        faute_commise = get_val(row_index, "Faute Subie", opp, idx)

        stats = {
            "equipe": team, "gardien": gardien,
            "tirs": tir_cadre + tir_hc + tir_contre,  # les buts sont inclus dans tir_cadre (tagués + buts)
            "tirs_cadres": tir_cadre, "tirs_hc": tir_hc, "tirs_contres": tir_contre, "buts": buts,
            "duel_off_gagne": duel_off_g, "duel_off_perdu": duel_off_p,
            "duel_def_gagne": duel_def_g, "duel_def_perdu": duel_def_p,
            "perte_balle": perte_balle, "recuperation": recuperation, "interception": interception,
            "passe_loupee": passe_loupee, "passe_decisive": passe_decisive, "poteau": poteau,
            "faute_subie": faute_subie, "faute_commise": faute_commise,
        }

        if gardien:
            # "subis" = valeurs cross-taguées sur la ligne de l'ÉQUIPE ADVERSE (celle qui tire/marque),
            # pas la ligne de sa propre équipe (qui donnerait ses propres tirs/buts marqués).
            tir_cadre_subi = get_val(row_index, "Tir Cadré", opp, idx)
            but_subi = get_val(row_index, "But", opp, idx)
            # garde-fou : un but implique forcément au moins un tir cadré, donc tirs subis >= buts subis.
            # Si le tag "Tir Cadré" manque sur ce but précis dans la feuille source, on complète à 1 minimum
            # (léger écart possible avec le total collectif dans ce cas précis, mais la carte du gardien
            # reste toujours cohérente en elle-même, ce qui compte le plus pour un lecteur).
            tir_cadre_subi = tir_cadre_subi + but_subi  # tags exclusifs : tirs subis = tagués + buts
            stats["arrets"] = tir_cadre_subi - but_subi
            stats["tirs_cadres_subis"] = tir_cadre_subi
            stats["buts_subis"] = but_subi
            stats["relance_facile"] = get_val(row_index, "Relance Facile Réussi", team, idx)
            stats["relance_diff_ok"] = get_val(row_index, "Relance Difficile Réussi", team, idx)
            stats["relance_diff_ko"] = get_val(row_index, "Relance Difficile Loupée", team, idx)

        # clé (équipe, nom) : deux joueurs du même nom dans les deux équipes (MARTINEZ au Sporting
        # et à Toulon) ne s'écrasent plus
        stats["nom"] = nom
        player_stats[(team, nom)] = stats

    # stats équipe (volume only + somme des indiv)
    team_stats = {}
    for team in teams:
        opp = [t for t in teams if t != team][0]
        att_placee = (get_total(row_index, "ATT 4-0", team) + get_total(row_index, "ATT 1-2-1", team)
                      + get_total(row_index, "ATT", team))
        team_stats[team] = {
            "attaque_placee": att_placee,
            "defense": (get_total(row_index, "ATT 4-0", opp) + get_total(row_index, "ATT 1-2-1", opp)
                        + get_total(row_index, "ATT", opp)),
            "transition_off": get_total(row_index, "Trans OFF", team),
            "transition_def": get_total(row_index, "Trans OFF", opp),
            "touche_off": get_total(row_index, "Touche OFF", team),
            "touche_def": get_total(row_index, "Touche DEF", team),
            "corner": get_total(row_index, "Corner", team),
            "penalty": get_total(row_index, "Penalty", team),
            "jet_franc": get_total(row_index, "Jet Franc", team),
            "coup_franc": get_total(row_index, "Coup Franc", team),
        }

    # agrégation indiv -> équipe pour les stats sommables
    agg_fields = ["tirs", "tirs_cadres", "tirs_hc", "tirs_contres", "buts",
                  "duel_off_gagne", "duel_off_perdu", "duel_def_gagne", "duel_def_perdu",
                  "perte_balle", "recuperation", "interception", "passe_loupee",
                  "passe_decisive", "poteau", "faute_subie", "faute_commise"]
    for team in teams:
        for f in agg_fields:
            team_stats[team][f] = sum(s[f] for s in player_stats.values() if s["equipe"] == team)

    # volume gardien volant / power play : toutes lignes confondues, pas par équipe
    gv_total = sum(v for idx_c, h in special_cols.items() if h == "Gardien Volant"
                   for label, values in rows for v in [values[idx_c]] if isinstance(v, (int, float)))
    pp_total = sum(v for idx_c, h in special_cols.items() if h == "Power Play"
                   for label, values in rows for v in [values[idx_c]] if isinstance(v, (int, float)))

    return player_stats, team_stats, gv_total, pp_total


if __name__ == "__main__":
    player_stats, team_stats, gv_total, pp_total = compute()

    print("\n=== STATS ÉQUIPE ===")
    fields = ["buts", "tirs", "tirs_cadres", "tirs_hc", "tirs_contres",
              "duel_off_gagne", "duel_off_perdu", "duel_def_gagne", "duel_def_perdu",
              "perte_balle", "recuperation", "interception", "faute_subie", "faute_commise",
              "attaque_placee", "defense", "transition_off", "transition_def",
              "touche_off", "touche_def", "corner", "coup_franc"]
    header_line = "STAT".ljust(18) + "".join(t.rjust(10) for t in team_stats.keys())
    print(header_line)
    for f in fields:
        print(f.ljust(18) + "".join(str(team_stats[t].get(f, 0)).rjust(10) for t in team_stats.keys()))
    print(f"Gardien Volant (volume total match): {gv_total}")
    print(f"Power Play (volume total match): {pp_total}")

    print("\n=== STATS INDIV (joueurs de champ) ===")
    cols = ["equipe", "tirs", "tirs_cadres", "buts", "duel_off_gagne", "duel_off_perdu",
            "duel_def_gagne", "duel_def_perdu", "perte_balle", "recuperation", "interception",
            "faute_subie", "faute_commise"]
    print("JOUEUR".ljust(16) + "".join(c[:10].rjust(9) for c in cols))
    for (_, nom), s in player_stats.items():
        if s["gardien"]:
            continue
        print(nom.ljust(16) + "".join(str(s.get(c, 0)).rjust(9) for c in cols))

    print("\n=== GARDIENS ===")
    for (_, nom), s in player_stats.items():
        if s["gardien"]:
            print(f"{nom} ({s['equipe']}): {s['arrets']} arrêts / {s['tirs_cadres_subis']} tirs cadrés subis, "
                  f"{s['buts_subis']} buts subis, relances {s['relance_facile']}F/{s['relance_diff_ok']}D+/{s['relance_diff_ko']}D-")
