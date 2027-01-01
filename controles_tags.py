"""
Contrôles des tags Nacsport communs à tous les rapports (Basic, club, Premium, NC). Travaille sur le XML seul.
Un tag d'action est ouvert avant le clic (0 à 6 s selon la réactivité) : on raisonne sur la fenêtre [start, start + 6 s].

1. Tir ou but tagué hors d'une phase de jeu de son équipe          -> À corriger
2. Tirs des deux équipes au même moment                            -> À corriger
3. But tagué aussi en tir (Tir Cadré, HC, Contré, Poteau)          -> À corriger (même joueur ou aucun joueur coché),
                                                                     À vérifier si deux joueurs différents (frappe + reprise)
4. Passe décisive sans but de la même équipe au même moment        -> À corriger (un but sans passe décisive est normal)
5. Relance difficile loupée sans passe loupée de l'équipe ni interception adverse sur le même intervalle -> À corriger
6. But sans phase de l'équipe portant le descripteur « But EQ », ou nombre de descripteurs ≠ nombre de buts -> À corriger ;
   origine de la base buteurs différente de la phase taguée -> À vérifier (la vidéo du match analysé est plus précise)
"""
import localiser as LZ

COR, VER = "À corriger : ", "À vérifier : "
PHASES = ['ATT 1-2-1', 'ATT 4-0', 'ATT', 'Trans OFF', 'Touche OFF', 'Touche DEF', 'Corner', 'Coup Franc', 'Penalty', 'Jet Franc']
TIRS = ('TIR CADRE', 'TIR HC', 'TIR CONTRE', 'POTEAU')
# origine de la base buteurs -> phases taguées acceptées
ORIGINE = {'ATTAQUE PLACEE': {'ATT 1-2-1', 'ATT 4-0', 'ATT'}, 'TRANSITION OFF': {'TRANS OFF'}, 'ATTAQUE RAPIDE': {'TRANS OFF', 'ATT'},
           'CORNER': {'CORNER'}, 'COUP FRANC': {'COUP FRANC'}, 'PENALTY': {'PENALTY'}, 'JET FRANC': {'JET FRANC'},
           'TOUCHE OFF': {'TOUCHE OFF'}, 'TOUCHE DEF': {'TOUCHE DEF'}}


def _mom(i):
    return i['t'] + 5


def _cat(i, eq):
    """Catégorie du code sans le nom d'équipe (normalisée), ou None si le code n'est pas de cette équipe."""
    c, e = LZ._n(i['code']), LZ._n(eq)
    return c[:-len(e) - 1].strip() if c.endswith(' ' + e) else None


def _phases(inst, equipes):
    out = []
    for i in inst:
        for eq in equipes:
            c = _cat(i, eq)
            if c and c in {LZ._n(p) for p in PHASES}:
                out.append(dict(i, eq=eq, ph=c))
    return out


def _joueurs(i):
    return sorted(l[0] for l in i['labels'] if LZ._joueur(l[0]))


def _lab(i, txt):
    return any(LZ._n(l[0]) == LZ._n(txt) for l in i['labels'])


def tout(inst, equipes, buts_base=None, avec_joueurs=True):
    """inst : instances triées (pages_match._instances). buts_base : {équipe: [buts de la base avec 'origine']} ou None."""
    out = []
    PH = _phases(inst, equipes)
    # le clic tombe dans [start, start + 6 s] selon la réactivité : on cherche une phase de l'équipe qui recoupe cette fenêtre
    dans = lambda i, eq: [p for p in PH if p['eq'] == eq and p['t'] <= i['t'] + 6 and i['t'] <= p['fin']]
    actions = {eq: [dict(i, cat=_cat(i, eq)) for i in inst if _cat(i, eq)] for eq in equipes}
    for eq in equipes:
        adv = next(e for e in equipes if e != eq)
        A = actions[eq]
        tirs = [i for i in A if i['cat'] in TIRS]
        buts = [i for i in A if i['cat'] == 'BUT']
        # 1. hors phase
        for i in tirs + buts:
            if not dans(i, eq):
                pend = [p['code'] for p in PH if p['t'] <= i['t'] + 6 and i['t'] <= p['fin']]
                out.append(f"{COR}{LZ._tag(i)} tombe " + (f"pendant « {' '.join(pend[0].split())} »" if pend else "hors de toute phase de jeu")
                           + f" : tir de l'autre équipe, ou phase {eq} manquante")
        # 2. tirs des deux équipes au même moment
        for i in tirs + buts:
            for j in [x for x in actions[adv] if x['cat'] in TIRS + ('BUT',)]:
                if abs(i['t'] - j['t']) < 1 and equipes.index(eq) < equipes.index(adv):
                    out.append(f"{COR}tirs des deux équipes au même moment : {LZ._tag(i)} et {LZ._tag(j)}, un des deux est en trop")
        # 3. but tagué aussi en tir
        # gardien adverse coché sur nos tirs (méthode de Victor quand on est suivi en collectif) : ce n'est pas le tireur
        gk_adv = {j for x in actions[adv] if x['cat'].startswith('RELANCE') for j in _joueurs(x)}
        for b in buts:
            for t in tirs:
                if abs(t['t'] - b['t']) < 1.5:
                    jb = [j for j in _joueurs(b) if j not in gk_adv]
                    jt = [j for j in _joueurs(t) if j not in gk_adv]
                    if avec_joueurs and not jt and (_joueurs(b) or _joueurs(t)) and not (set(jb) & set(jt)):
                        out.append(f"{VER}tir cadré puis but en moins de 2 s, tireur non coché : {LZ._tag(t)} et {LZ._tag(b)}. "
                                   "Normal si c'est une autre frappe (tir arrêté puis but), sinon retire le tir")
                    elif not avec_joueurs or not jb or not jt or set(jb) & set(jt):
                        out.append(f"{COR}but tagué aussi en tir, il compte deux fois dans les tirs : {LZ._tag(b)} et {LZ._tag(t)}. "
                                   "Retire le tir si c'est la même frappe")
                    else:
                        out.append(f"{VER}tir puis but de deux joueurs différents en moins de 2 s : {LZ._tag(t)} et {LZ._tag(b)}. "
                                   "Normal si c'est une reprise")
        # 4. passe décisive sans but
        for p in [i for i in A if i['cat'] in ('PASSE DESICIVE', 'PASSE DECISIVE')]:
            if not [b for b in buts if abs(b['t'] - p['t']) <= 4]:
                out.append(f"{COR}passe décisive sans but {eq} au même moment : {LZ._tag(p)}")
        # 5. relance difficile loupée sans perte de balle au même moment
        couvre = [i for i in A if i['cat'] == 'PASSE LOUPEE'] + [i for i in actions[adv] if i['cat'] == 'INTERCEPTION']
        for r in [i for i in A if i['cat'] == 'RELANCE DIFFICILE LOUPEE']:
            if not [c for c in couvre if c['t'] <= r['fin'] and r['t'] <= c['fin'] and abs(c['t'] - r['t']) <= 5]:
                out.append(f"{COR}relance difficile loupée sans « Passe Loupée {eq} » ni « Interception {adv} » au même moment : {LZ._tag(r)}")
        # 6. descripteur « But EQ » sur la phase de l'équipe qui marque
        lab = [p for p in PH if p['eq'] == eq and _lab(p, f'But {eq}')]
        phase_but = []
        for b in buts:
            ok = [p for p in lab if p['t'] - 1 <= _mom(b) <= p['fin'] + 6]
            if not ok:
                out.append(f"{COR}but sans phase {eq} portant le descripteur « But {eq} » : {LZ._tag(b)}")
            phase_but.append(ok[-1] if ok else None)
        if len(lab) != len(buts):
            out.append(f"{COR}{eq} : {len(buts)} tags « But » mais {len(lab)} phases avec le descripteur « But {eq} »")
        # origine du but : la base buteurs fait foi (décision de Victor), elle n'est plus comparée à la phase taguée
    return list(dict.fromkeys(out))
