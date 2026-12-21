"""
Contrôles de cohérence à lancer sur le contexte du template, juste avant le rendu PDF.
Usage dans render_report.py :
    from controles import controler
    alertes = controler(ctx)          # ctx = dict passé à template.render()
    for a in alertes: print("⚠", a)   # ou st.warning(a) dans l'app Streamlit
"""


def _somme(joueurs, cle):
    return sum(int(p[cle]) for p in joueurs)


def controler(ctx):
    alertes = []
    equipes = [("a", "b"), ("b", "a")]

    for moi, adv in equipes:
        nom = ctx[f"team_{moi}"]
        joueurs = ctx[f"joueurs_{moi}"]
        gardiens_moi = ctx[f"gardiens_{moi}"]
        gardiens_adv = ctx[f"gardiens_{adv}"]

        # 0. Chaque relance loupée doit être taguée aussi Passe Loupée OU Interception adverse
        for g in gardiens_moi:
            if int(g.get("relance_diff_ko", 0)) > int(g.get("passe_loupee", 0)):
                alertes.append(f"{nom} / {g['nom']} : {g['relance_diff_ko']} relance(s) loupée(s) mais seulement "
                               f"{g['passe_loupee']} passe(s) loupée(s) ou interception(s) adverse(s) : il manque "
                               "un tag Passe Loupée ou Interception sur une relance loupée")

        # 1. Un but est un tir cadré : cadrés >= buts pour chaque joueur
        for p in joueurs:
            if int(p["tirs_cadres"]) < int(p["buts"]):
                alertes.append(f"{nom} / {p['nom']} : {p['buts']} but(s) pour {p['tirs_cadres']} tir(s) cadré(s)")

        # 2. Tirs cadrés de l'équipe (joueurs de champ + son propre gardien, ex. gardien volant)
        #    = tirs subis par les gardiens adverses
        sans_feuille = not joueurs and not gardiens_moi        # adversaire d'un rapport « une équipe »
        csc = int(ctx.get(f"csc_{moi}") or 0)   # contre son camp : chez le gardien adverse, chez aucun joueur
        cadres = ctx[f"tot_cadres_{moi}"] if sans_feuille else \
            _somme(joueurs, "tirs_cadres") + _somme(gardiens_moi, "tirs_cadres") + csc
        pp = sum(int(g.get("buts_pp") or 0) for g in gardiens_adv)   # pris en power play, gardien sorti
        subis = sum(int(g["tirs_cadres_subis"]) for g in gardiens_adv) + pp
        if gardiens_adv and cadres != subis:
            alertes.append(f"{nom} : {cadres} tirs cadrés (joueurs, gardien" + (f", {csc} CSC" if csc else "")
                           + f") mais {subis} tirs subis par les gardiens adverses")

        # 3. Buts de l'équipe (joueurs de champ + son propre gardien) = score = buts subis adverses
        score = int(ctx[f"score_{moi}"])
        buts = score if sans_feuille else _somme(joueurs, "buts") + _somme(gardiens_moi, "buts") + csc
        buts_subis = sum(int(g["buts_subis"]) for g in gardiens_adv) + pp if gardiens_adv else score
        if not (buts == score == buts_subis):
            alertes.append(f"{nom} : buts joueurs {buts}" + (f" (dont {csc} CSC)" if csc else "")
                           + f", score {score}, buts subis gardiens adverses {buts_subis}")

    # 4. Gardien : arrêts = tirs subis - buts subis
    for cote in ("a", "b"):
        for g in ctx[f"gardiens_{cote}"]:
            if int(g["arrets"]) != int(g["tirs_cadres_subis"]) - int(g["buts_subis"]):
                alertes.append(f"{g['nom']} : arrêts {g['arrets']} ≠ tirs subis {g['tirs_cadres_subis']} - buts subis {g['buts_subis']}")

    return alertes
