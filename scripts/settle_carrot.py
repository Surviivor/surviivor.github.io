"""Règle automatiquement les duels Carrot à partir des données ESPN.
Usage : python scripts/settle_carrot.py data
Lancé par GitHub Actions (voir .github/workflows/quick-scores.yml), toutes les 15 minutes.

Pour chaque ligue Carrot, on lit les duels pas encore réglés (res vide). Quand tous les matchs
d'un duel sont terminés, on évalue la condition du créateur du deal :
  res = 'g' si elle s'est réalisée (le créateur gagne « want »), 'b' sinon (il perd « give »),
  res = 'x' si un match est annulé ou reporté (personne ne gagne ni ne perd).
Si la condition ne peut pas être tranchée avec les données ESPN, le duel reste en attente.
"""
import json, os, sys, glob, re, time, calendar, unicodedata, urllib.request

DATA = sys.argv[1] if len(sys.argv) > 1 else 'data'
UA = {'User-Agent': 'Mozilla/5.0 (survivor-league carrot settler)'}
# ligue du flux -> (sport ESPN, ligue ESPN) : mêmes valeurs que scripts/fetch_espn.py
ESPN = {
    'fra.1': ('soccer', 'fra.1'), 'fra.2': ('soccer', 'fra.2'), 'eng.1': ('soccer', 'eng.1'), 'esp.1': ('soccer', 'esp.1'),
    'ita.1': ('soccer', 'ita.1'), 'ger.1': ('soccer', 'ger.1'), 'uefa.champions': ('soccer', 'uefa.champions'),
    'nba': ('basketball', 'nba'), 'top14': ('rugby', '270559'),
    'uefa.europa': ('soccer', 'uefa.europa'), 'fra.coupe_de_france': ('soccer', 'fra.coupe_de_france'),
    'rugby.champions': ('rugby', '271937'),
}

def get(url):
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
                return json.loads(r.read())
        except Exception:
            time.sleep(3)
    return None

def norm(s):
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z ]', '', s).strip()

# --- index des matchs : 'e'+id -> (sport, ligue ESPN, coup d'envoi en ms)
NEW_FIRST = 1796659785000   # deals « ouvre le score » créés après cette date (ms)
EV = {}
MTS = {}   # 'e'+id -> codes logo domicile / extérieur (comme dans la page Carrot)
for f in glob.glob(os.path.join(DATA, 'feeds', '*.json')):
    key = os.path.basename(f)[:-5]
    if key not in ESPN: continue
    try: d = json.load(open(f))
    except Exception: continue
    for eid, e in (d.get('events') or {}).items():
        try: ko = calendar.timegm(time.strptime(e['d'].replace('Z', ''), '%Y-%m-%dT%H:%M')) * 1000
        except Exception: ko = 0
        EV['e' + eid] = (ESPN[key][0], ESPN[key][1], ko)
        T = d.get('teams') or {}
        code = lambda tid: 't' + re.sub(r'[^a-z0-9_]', '_', os.path.basename((T.get(tid) or {}).get('logo', '')).rsplit('.', 1)[0].lower())
        MTS['e' + eid] = {'h': code(e.get('h')), 'a': code(e.get('a'))}

SUM = {}
def summary(m):
    """Résumé d'un match terminé, ou 'void' (annulé/reporté), ou None (pas fini / inconnu)."""
    if m in SUM: return SUM[m]
    SUM[m] = None
    if m not in EV: return None
    sport, lg, ko = EV[m]
    if ko and time.time() * 1000 < ko + 100 * 60 * 1000: return None   # pas la peine avant la fin probable
    j = get(f'https://site.api.espn.com/apis/site/v2/sports/{sport}/{lg}/summary?event={m[1:]}')
    if not j: return None
    try:
        comp = j['header']['competitions'][0]; st = comp['status']['type']
    except Exception: return None
    name = st.get('name', '')
    if 'POSTPONED' in name or 'CANCELED' in name or 'CANCELLED' in name or 'ABANDONED' in name:
        SUM[m] = 'void'; return 'void'
    if not st.get('completed'): return None
    side = {}
    for c in comp['competitors']:
        ls = []
        for x in c.get('linescores') or []:
            try: ls.append(int(float(x.get('displayValue') or x.get('value') or 0)))
            except Exception: ls.append(0)
        side['h' if c.get('homeAway') == 'home' else 'a'] = {'id': str(c['team']['id']), 'score': int(float(c.get('score') or 0)), 'ls': ls}
    stats = {}
    for t in (j.get('boxscore') or {}).get('teams') or []:
        stats[str(t['team']['id'])] = {s.get('name'): s.get('displayValue') for s in t.get('statistics') or []}
    players = []   # basket : (équipe, nom, {PTS, REB, ...})
    for t in (j.get('boxscore') or {}).get('players') or []:
        for blk in t.get('statistics') or []:
            names = blk.get('names') or blk.get('labels') or []
            for a in blk.get('athletes') or []:
                vals = dict(zip(names, a.get('stats') or []))
                players.append((str(t['team']['id']), (a.get('athlete') or {}).get('displayName', ''), vals))
    S = {'sport': sport, 'h': side.get('h'), 'a': side.get('a'), 'ke': j.get('keyEvents') or [], 'stats': stats, 'players': players}
    SUM[m] = S
    return S

def num(v):
    try: return float(str(v).split('-')[0])
    except Exception: return 0.0

def team_stat(S, name):
    return sum(num((S['stats'].get(S[x]['id']) or {}).get(name)) for x in ('h', 'a'))

def goals(S):
    return [k for k in S['ke'] if k.get('scoringPlay')]

def evaluate(c, S):
    """True / False si la condition (positive) du créateur s'est réalisée, None si on ne sait pas."""
    t, sd, n = c.get('t'), c.get('side') or 'h', c.get('n')
    me, ot = (S['h'], S['a']) if sd == 'h' else (S['a'], S['h'])
    hs, as_ = S['h']['score'], S['a']['score']
    diff = me['score'] - ot['score']
    n = 0 if n is None else int(n)
    if t == 'win': return diff > 0
    if t == 'lose': return diff < 0
    if t == 'nwin': return diff <= 0
    if t == 'dnb': return 'void' if diff == 0 else diff > 0
    if t == 'ldnb': return 'void' if diff == 0 else diff < 0
    if t in ('big', 'ecr'): return diff >= n
    if t == 'ht':
        if S['sport'] != 'soccer' or not me['ls'] or not ot['ls']: return None
        return me['ls'][0] > ot['ls'][0]
    if t == 'zero':
        if not S['h']['ls'] or not S['a']['ls']: return None
        return S['h']['ls'][0] == 0 and S['a']['ls'][0] == 0
    if t == 'btts': return hs > 0 and as_ > 0
    if t in ('o25', 'pts'): return hs + as_ > n
    if t == 'cl7': return abs(hs - as_) < 7
    if t == 'first':
        g = goals(S)
        # depuis le 07/12 17h : « X ouvre le score » contre « Y ouvre le score », 0-0 = chacun reprend sa mise
        if hs + as_ == 0: return 'void' if (c.get('at') or 0) >= NEW_FIRST else False
        if not g: return None
        return str((g[0].get('team') or {}).get('id')) == me['id']
    if t == 'late':
        g = goals(S)
        if hs + as_ == 0: return False
        if not g: return None
        return any(((k.get('clock') or {}).get('value') or 0) >= 85 * 60 for k in g)
    if t == 'ot': return len(S['h']['ls']) > 4
    if t == 'red':
        return team_stat(S, 'redCards') > 0 or any('red' in ((k.get('type') or {}).get('type') or '') for k in S['ke'])
    if t == 'pen':
        if not S['stats']: return None
        return team_stat(S, 'penaltyKickShots') > 0
    if t == 'yel':
        if not S['stats']: return None
        return team_stat(S, 'yellowCards') > n
    if t == 'cor':
        if not S['stats']: return None
        return team_stat(S, 'wonCorners') > n
    if t == 'nsc':
        c = dict(c, t='sc', n=0); t = 'sc'; n = 0
    if t in ('sc', 'cd'):
        pl = norm(c.get('pl'))
        if not pl: return None
        if t == 'sc':
            cnt = sum(1 for k in goals(S) if 'own' not in ((k.get('type') or {}).get('type') or '')
                      and k.get('participants') and pl in norm((k['participants'][0].get('athlete') or {}).get('displayName')))
            return cnt == 0 if n == 0 else cnt >= max(1, n)
        return any('card' in ((k.get('type') or {}).get('type') or '') and k.get('participants')
                   and pl in norm((k['participants'][0].get('athlete') or {}).get('displayName')) for k in S['ke'])
    if S['sport'] == 'basketball' and S['players']:
        if t == 'top':
            best = max(S['players'], key=lambda p: num(p[2].get('PTS')))
            return best[0] == me['id']
        pl = norm(c.get('pl'))
        P = [p for p in S['players'] if pl and pl in norm(p[1])]
        if t in ('ppts', 'preb', 'past', 'tdbl', 'ddbl'):
            # joueur absent de la feuille de match ou qui n'a pas joué : pas de vainqueur
            if not P or not any(v not in (None, '', '0', 0) for v in (P[0][2] or {}).values()): return 'void'
            st = P[0][2]
            if t == 'ppts': return num(st.get('PTS')) > n
            if t == 'preb': return num(st.get('REB')) > n
            if t == 'past': return num(st.get('AST')) > n
            k = sum(1 for x in ('PTS', 'REB', 'AST', 'STL', 'BLK') if num(st.get(x)) >= 10)
            return k >= (3 if t == 'tdbl' else 2)
    return None

# Anciens deals : type et seuil retrouvés à partir du libellé
def from_label(c, mt):
    l = c.get('l') or ''
    ic = c.get('ic') or ''
    side = 'h' if mt and ic == mt.get('h') else 'a' if mt and ic == mt.get('a') else None
    m = re.search(r'(\d+)', l); n = int(m.group(1)) if m else None
    rules = [(r'gagne (par|avec) .* buts? d', 'big'), (r'gagne (par|avec) .* points? d', 'ecr'), (r'mène à la mi-temps', 'ht'),
             (r'Les 2 équipes marquent', 'btts'), (r'Plus de .* buts', 'o25'), (r'ouvre le score', 'first'),
             (r'0 – 0 à la mi-temps', 'zero'), (r'après la 85', 'late'), (r'Plus de .* points', 'pts'),
             (r'prolongation', 'ot'), (r'Plus de .* corners', 'cor'), (r'carton rouge', 'red'),
             (r'penalty', 'pen'), (r'Plus de .* cartons jaunes', 'yel'), (r'écart final est de moins de 7', 'cl7'),
             (r' gagne$', 'win')]
    for rx, t in rules:
        if re.search(rx, l):
            return {'t': t, 'side': side or 'h', 'n': n}
    return None

def conditions(d):
    if d.get('combo'):
        out = []
        for c in d['combo']:
            mt = c.get('mt') or ((d.get('mt') or {}) if c.get('m') == d.get('m') else MTS.get(c.get('m')) or {})
            cc = {'m': c.get('m'), 't': c.get('t'), 'side': c.get('side'), 'n': c.get('n'), 'pl': c.get('pl'), 'at': d.get('at')}
            if not cc['t']:
                fl = from_label(c, mt)
                if not fl: return None
                cc.update(fl)
            out.append(cc)
        return out
    cg = d.get('cg') or {}
    cc = {'m': d.get('m'), 't': d.get('t'), 'side': d.get('side'), 'n': d.get('n'), 'pl': d.get('pl'), 'at': d.get('at')}
    if cc['n'] is None:
        fl = from_label({'l': cg.get('l'), 'ic': cg.get('k')}, d.get('mt'))
        if fl and fl['t'] == cc['t']: cc['n'] = fl['n']
    return [cc]

def settle(d):
    conds = conditions(d)
    if not conds: return None
    if len(conds) > 1:
        # Combiné : dès qu'une condition est perdue, le duel est réglé (le créateur avait besoin de tout)
        pend = void = False
        for c in conds:
            S = summary(c['m'])
            if S == 'void': void = True; continue
            if S is None: pend = True; continue
            v = evaluate(c, S)
            if v == 'void': void = True; continue
            if v is None: print('  condition non tranchable :', c); pend = True; continue
            if not v: return ('g' if d.get('cneg') else 'b', '')  # cneg : le créateur pariait qu'au moins un raterait
        if pend: return None
        return ('x', '') if void else ('b' if d.get('cneg') else 'g', '')
    res = []
    for c in conds:
        S = summary(c['m'])
        if S == 'void': return ('x', '')
        if S is None: return None
        v = evaluate(c, S)
        if v == 'void': return ('x', f"{S['h']['score']} – {S['a']['score']}" if len(conds) == 1 else '')
        if v is None:
            print('  condition non tranchable :', c); return None
        res.append(v)
    r = 'g' if all(res) else 'b'
    sc = ''
    if len(conds) == 1:
        S = summary(conds[0]['m']); sc = f"{S['h']['score']} – {S['a']['score']}"
    return (r, sc)

def recent_ends(since):
    """Vrai si un match a pu se terminer depuis `since` (d'après les feeds, sans lecture Firestore)."""
    now = time.time(); since = since or now - 6 * 3600
    for path in glob.glob(os.path.join(DATA, 'feeds', '*.json')):
        try: f = json.load(open(path))
        except Exception: continue
        for e in (f.get('events') or {}).values():
            try: t = calendar.timegm(time.strptime(e['d'][:16], '%Y-%m-%dT%H:%M'))
            except Exception: continue
            if since - 3 * 3600 <= t <= now - 80 * 60: return True
    return False


def main():
    sa = os.environ.get('FIREBASE_SERVICE_ACCOUNT')
    if not sa:
        print('FIREBASE_SERVICE_ACCOUNT absent : rien à faire.'); return
    # quota Firestore : un passage toutes les 6 h au plus, et seulement si un match s'est fini depuis le dernier
    sys.path.insert(0, os.path.dirname(__file__)); import rate
    if not os.environ.get('FORCE'):
        if not rate.every(DATA, 'settle', 6): print('Règlement : prochain passage dans moins de 6 h.'); return
        if not recent_ends(rate.last(DATA, 'settle')): print('Règlement : aucun match terminé depuis le dernier passage.'); return
    rate.mark(DATA, 'settle')
    import firebase_admin
    from firebase_admin import credentials, firestore
    firebase_admin.initialize_app(credentials.Certificate(json.loads(sa)))
    db = firestore.client()
    n = 0
    for lg in db.collection('leagues').where('scoring', '==', 'carrot').stream():
        DREF = db.collection('carrot').document(lg.id).collection('deals')
        DEALS = {}
        def fill(d):
            # les duels ne copiaient pas l'équipe choisie, le seuil ni le joueur : on les reprend du deal
            if d.get('combo') or not d.get('deal'): return d
            if d['deal'] not in DEALS:
                sn = DREF.document(d['deal']).get(); DEALS[d['deal']] = sn.to_dict() if sn.exists else {}
            dd = DEALS[d['deal']] or {}
            for k in ('side', 'n', 'pl', 'inv'):
                if d.get(k) is None and dd.get(k) is not None: d[k] = dd[k]
            # joueur absent (deal créé avec le joueur proposé par défaut) : on le lit dans le libellé
            if not d.get('pl') and d.get('t') in ('sc', 'nsc', 'cd', 'ppts', 'preb', 'past', 'tdbl', 'ddbl'):
                l = ((d.get('cg') or {}).get('l') or '')
                m_ = re.match(r"^(.+?) (?:ne marque|marque|prend|fait|:)", l) or re.search(r"pour (.+)$", l)
                if m_: d['pl'] = m_.group(1).strip()
            return d
        for doc in db.collection('carrot').document(lg.id).collection('duels').stream():
            d = doc.to_dict() or {}
            if d.get('res') in ('g', 'b') and d.get('settledBy') == 'auto' and not d.get('combo') and d.get('side') is None and not d.get('audited'):
                fill(d)
                if d.get('side') == 'a' or d.get('t') in ('big', 'o25', 'pts', 'ecr', 'cor', 'yel', 'sc', 'nsc', 'cd'):
                    chk = settle(d)
                    if chk and chk[0] != d['res']:
                        print(f"AUDIT {lg.id}/{doc.id} : réglé {d['res']} mais devrait être {chk[0]} ({d.get('t')} {(d.get('cg') or {}).get('l')}) a={d.get('a')} b={d.get('b')} want={d.get('want')} give={d.get('give')}")
                continue
            if d.get('res'): continue
            fill(d)
            print(f'{lg.id}/{doc.id} : {d.get("t")} {(d.get("cg") or {}).get("l")} combo={bool(d.get("combo"))}')
            out = settle(d)
            if not out: continue
            r, sc = out
            if (d.get('bankInv') or d.get('inv')) and r in ('g', 'b'): r = 'b' if r == 'g' else 'g'  # deal de la banque : condition du joueur
            if not os.environ.get('DRY'): doc.reference.update({'res': r, 'score': sc, 'settledBy': 'auto', 'settledAt': int(time.time() * 1000)})
            n += 1
            print(f'{lg.id}/{doc.id} -> {r} {sc}')
    print(n, 'duel(s) réglé(s)')

if __name__ == '__main__':
    main()
