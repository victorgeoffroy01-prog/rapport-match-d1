"""Rapport d'équipe sans joueurs (sélections, matchs sans boutons joueurs) : tout vient du XML Nacsport.
Codes « Catégorie EQ » (ex. « Tir HC NC », « Tir HC ADV »). Le moment d'une action = start + 5 s
(tags d'action ouverts 5 s avant le clic). Minutes des buts estimées sur le temps de jeu effectif :
union des phases de jeu de la mi-temps, recalée sur 20:00 (même méthode que le temps de jeu Nacsport)."""
import unicodedata, xml.etree.ElementTree as ET, collections, sys
PH=['ATT 1-2-1','ATT 4-0','ATT','Trans OFF','Touche OFF','Touche DEF','Corner','Coup Franc','Penalty','Jet Franc']
def lire(xml):
    I=[]
    for i in ET.parse(xml).getroot().find('ALL_INSTANCES').findall('instance'):
        # sans accents ni espaces doublés : « Tir Contré » et « Tir Contre » sont le même bouton
        c=' '.join(unicodedata.normalize('NFKD',i.findtext('code')).encode('ascii','ignore').decode().split())
        lab=[l.findtext('text') for l in i.findall('label')]
        I.append(dict(c=c,s=float(i.findtext('start')),e=float(i.findtext('end')),lab=lab))
    return I
EQ=('NC','ADV')
def eq_ph(c):
    for p in sorted(PH,key=len,reverse=True):
        for t in EQ:
            if c==f'{p} {t}': return p,t
    return None
from zones import ZONE


def calc(xml, eq='NC', adv='ADV', seule_mt=None):
    """seule_mt : 1 ou 2 quand le XML ne couvre qu'une mi-temps (pas de tags Debut)."""
    global EQ
    EQ=(eq,adv)
    I=lire(xml); n=collections.Counter(i['c'] for i in I); T=lambda c:n.get(c,0)
    mt2=next((i['s'] for i in I if i['c']=='Debut 2eme MT'),None)
    fin0=max(i['e'] for i in I)
    if mt2 is not None: PER=[('mt1',0,mt2),('mt2',mt2,fin0)]
    elif seule_mt: PER=[('mt%d'%seule_mt,0,fin0)]
    else: raise ValueError("Pas de tag « Debut 2eme MT » : indique si le XML ne couvre qu'une mi-temps")
    S={}
    for t,a in ((eq,adv),(adv,eq)):
        b=T(f'But {t}'); cad=T(f'Tir Cadre {t}')+b; hc=T(f'Tir HC {t}')+T(f'Poteau {t}'); co=T(f'Tir Contre {t}')
        dg=T(f'Duel Gagne OFF {t}')+T(f'Duel Perdu OFF {a}'); dt=dg+T(f'Duel Perdu OFF {t}')+T(f'Duel Gagne OFF {a}')
        S[t]=dict(buts=b,tirs=cad+hc+co,cadres=cad,hc=hc,contres=co,duels=(dg,dt),
          pertes=T(f'Perte de balle {t}')+T(f'Ballon Rendu {t}')+T(f'Recuperation {a}'),
          pl=T(f'Passe Loupee {t}')+T(f'Interception {a}'),recup=T(f'Recuperation {t}'),inter=T(f'Interception {t}'),
          fs=T(f'Faute Subie {t}'),fc=T(f'Faute Subie {a}'),corners=T(f'Corner {t}'),cf=T(f'Coup Franc {t}'),
          pd=T(f'Passe Desicive {t}'),rel=(T(f'Relance Facile Reussi {t}'),T(f'Relance Difficile Reussi {t}'),T(f'Relance Difficile Loupee {t}')),
          types={p:T(f'{p} {t}') for p in PH})
        # même définition que le rapport club : penalty et jet franc ne sont pas des possessions
        S[t]['poss']=sum(v for k,v in S[t]['types'].items() if k not in ('Penalty','Jet Franc'))
    phases=[dict(i,p=eq_ph(i['c'])[0],t=eq_ph(i['c'])[1]) for i in I if eq_ph(i['c'])]
    # temps avec le ballon, par mi-temps
    def union(iv):
        iv=sorted(iv); tot=0; cs=ce=None
        for s,e in iv:
            if cs is None or s>ce:
                if cs is not None: tot+=ce-cs
                cs,ce=s,e
            else: ce=max(ce,e)
        return tot+(ce-cs if cs is not None else 0)
    def clip(s,e,a,b): return (max(s,a),min(e,b)) if min(e,b)>max(s,a) else None
    fin=max(i['e'] for i in I)
    poss={}
    for t in (eq,adv):
        for k,a,b in PER:
            poss[(t,k)]=union([x for p in phases if p['t']==t for x in [clip(p['s'],p['e'],a,b)] if x])
    # minute estimée : jeu brut (union de toutes les phases) recalé sur 20:00 par mi-temps
    brut={k:union([x for p in phases for x in [clip(p['s'],p['e'],a,b)] if x]) for k,a,b in PER}
    def minute(tv):
        k,a,_=next((p for p in PER if p[1]<=tv<p[2]),PER[-1])
        jb=union([x for p in phases for x in [clip(p['s'],p['e'],a,tv)] if x])
        m=jb*1200/brut[k]/60+(0 if k=='mt1' else 20)
        return min(int(m)+1,20 if k=='mt1' else 40)
    def phase_de(tv,t):
        c=[p for p in phases if p['t']==t and p['s']-0.5<=tv<=p['e']+3]
        return c[-1] if c else None
    ORI={'ATT 1-2-1':'Attaque placée 1-2-1','ATT 4-0':'Attaque placée 4-0','ATT':'Attaque placée','Trans OFF':'Transition offensive',
         'Touche OFF':'Touche offensive','Touche DEF':'Touche défensive','Corner':'Corner','Coup Franc':'Coup franc'}
    buts=[]
    for i in I:
        if i['c'] in ('But '+eq,'But '+adv):
            t=i['c'].split()[1]; tv=i['s']+5
            ph=next((p for p in phases if p['t']==t and 'But '+t in p['lab'] and p['s']-1<=tv<=p['e']+6),None)
            pd=any(j['c']=='Passe Desicive '+t and abs(j['s']-i['s'])<2 for j in I)
            pp=bool(ph and 'Power Play' in ph['lab'])
            buts.append(dict(t=t,v=tv,min=minute(tv),ori=ORI.get(ph['p'],'?') if ph else '?',pd=pd,pp=pp))
    buts.sort(key=lambda b:b['v']); sc=[0,0]
    for b in buts: sc[0 if b['t']==eq else 1]+=1; b['score']=tuple(sc)
    # rendement des possessions : tirs et buts rattachés à la phase en cours
    rend={t:{p:[0,0,0] for p in PH} for t in (eq,adv)}
    for p in phases: rend[p['t']][p['p']][0]+=1
    for i in I:
        w=i['c'].split()
        if w[0] in ('Tir','But','Poteau') and w[-1] in (eq,adv):
            # même règle que le contrôle « tir hors phase » (controles_tags) : phase de l'équipe qui chevauche [début du tag, +6 s]
            c=[p for p in phases if p['t']==w[-1] and p['s']<=i['s']+6 and i['s']<=p['e']]
            ph=max(c,key=lambda p:p['s']) if c else None
            if ph: rend[w[-1]][ph['p']][1]+=1; rend[w[-1]][ph['p']][2]+= w[0]=='But'
    # tranches de 5 min
    tr={t:{k:[0]*8 for k in ('tirs','buts','pertes')} for t in (eq,adv)}
    for i in I:
        w=i['c'].split(); t=w[-1]
        if t not in (eq,adv): continue
        a=adv if t==eq else eq
        k=(minute(i['s']+5)-1)//5
        if w[0] in ('Tir','But','Poteau'): tr[t]['tirs'][k]+=1
        if w[0]=='But': tr[t]['buts'][k]+=1
        if i['c'].startswith(('Perte de balle','Ballon Rendu')): tr[t]['pertes'][k]+=1
        if i['c'].startswith('Recuperation'): tr[a]['pertes'][k]+=1
    # enchaînements : récup/interception -> tir en moins de 10 s ; perte -> tir adverse en moins de 10 s
    ev=[(i['s']+5,i['c']) for i in I]
    def suite(dep,arr,t,ta,dep_adv=()):
        # dep_adv : actions de l'adversaire qui sont un ballon perdu par t (récupération, interception adverses),
        # comme dans le tableau (pertes = pertes + ballons rendus + récupérations adverses ; passes loupées + interceptions adverses)
        D=[v for v,c in ev if any(c==f'{d} {t}' for d in dep) or any(c==f'{d} {ta}' for d in dep_adv)]
        A=[v for v,c in ev if c.split()[0] in arr and c.split()[-1]==ta]
        # le rapport écrit « N tirs moins de 10 s après » : on compte les TIRS (pas les ballons suivis d'un tir)
        return len(D),sum(1 for a in A if any(0<a-d<=10 for d in D))
    ench={}
    for t,a in ((eq,adv),(adv,eq)):
        ench[t]=dict(gain=suite(['Recuperation','Interception'],('Tir','But','Poteau'),t,t),
                     perte=suite(['Perte de balle','Ballon Rendu','Passe Loupee'],('Tir','But','Poteau'),t,a,['Recuperation','Interception']))
    pp=sum(1 for i in I if 'Power Play' in i['lab']); gv=sum(1 for i in I if 'Gardien Volant' in i['lab'])
    # zones de perte (descripteurs Zone 1/2/3 dans le sens de l'équipe qui perd le ballon), si taguées
    zones={t:[0,0,0] for t in (eq,adv)}
    for i in I:
        # même règle que les rapports club (zones.py) : « Zone 1 », « Z1 » ou « 1 »
        z=[ZONE.match(l).group(1) for l in i['lab'] if l and ZONE.match(l)]
        if not z: continue
        k=int(z[0])-1
        if k not in (0,1,2): continue
        if i['c'] in (f'Perte de balle {eq}',f'Ballon Rendu {eq}',f'Passe Loupee {eq}') or i['c'] in (f'Recuperation {adv}',f'Interception {adv}'): zones[eq][k]+=1
        if i['c'] in (f'Perte de balle {adv}',f'Ballon Rendu {adv}',f'Passe Loupee {adv}') or i['c'] in (f'Recuperation {eq}',f'Interception {eq}'): zones[adv][k]+=1
    return dict(_minute=minute,_I=I,zones=zones,eq=eq,adv=adv,S=S,poss=poss,buts=buts,rend=rend,tr=tr,ench=ench,pp=pp,gv=gv,brut=brut,mt2=mt2,seule=seule_mt if mt2 is None else None)
if __name__=='__main__':
    import json,pprint; r=calc(sys.argv[1]); pprint.pprint({k:v for k,v in r.items()},width=160)
