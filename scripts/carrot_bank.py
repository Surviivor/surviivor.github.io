"""Deals de la banque Carrot : 3 deals par jour de match, ouverts à tous (1 fois par joueur).
Usage : python scripts/carrot_bank.py data
Montants tirés des cotes : le joueur gagne 1 à 3 carottes si le favori gagne, en perd 1 à 3 sinon,
avec une petite marge pour la banque (gain moyen légèrement négatif pour le joueur)."""
import json, os, sys, time, glob, datetime
from zoneinfo import ZoneInfo

DATA = sys.argv[1] if len(sys.argv) > 1 else 'data'
PARIS = ZoneInfo('Europe/Paris')
PRIO = ['fra.1', 'uefa.champions', 'eng.1', 'esp.1', 'ita.1', 'ger.1', 'uefa.europa', 'fra.2']
PER_DAY = 3
JOURS = ['lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.', 'dim.']

def code(tm):
    b = os.path.splitext(os.path.basename(tm.get('logo') or ''))[0].lower()
    return 't' + ''.join(ch if ch.isalnum() or ch == '_' else '_' for ch in b)

def amounts(p):
    """(gain, perte) entre 1 et 3 : espérance du joueur un peu négative (~ -10 % de la mise)."""
    best = None
    for w in (1, 2, 3):
        for lo in (1, 2, 3):
            ev = p * w - (1 - p) * lo
            if ev > 0: continue
            score = abs(ev / max(w, lo) + 0.08)
            if best is None or score < best[0]: best = (score, w, lo)
    return best[1:] if best else None

def candidates(now, horizon=48, only=None):
    out = []
    for key in PRIO:
        path = os.path.join(DATA, 'feeds', key + '.json')
        if not os.path.exists(path): continue
        f = json.load(open(path, encoding='utf-8'))
        T, od = f.get('teams') or {}, f.get('odds') or {}
        for eid, e in (f.get('events') or {}).items():
            if e.get('st') != 'pre': continue
            if only is not None and str(eid) not in only: continue
            d = datetime.datetime.fromisoformat(e['d'].replace('Z', '+00:00'))
            if not (now + datetime.timedelta(hours=2) <= d <= now + datetime.timedelta(hours=horizon)): continue
            o = od.get(f"{e['h']}_{e['a']}") or {}
            oh, on, oa = o.get('h'), o.get('n'), o.get('a')
            if not (oh and on and oa): continue
            fav = 'h' if oh <= oa else 'a'; of = min(oh, oa)
            if only is None and not (1.2 <= of <= 2.3): continue          # ni match déséquilibré, ni pile ou face
            inv = 1 / oh + 1 / on + 1 / oa; p = (1 / of) / inv
            ab = amounts(p)
            if not ab: continue
            h, a = T.get(str(e['h'])), T.get(str(e['a']))
            if not h or not a: continue
            loc = d.astimezone(PARIS)
            out.append({'key': key, 'eid': eid, 'd': d, 'day': loc.date().isoformat(), 'fav': fav, 'h': h, 'a': a, 'o': [oh, on, oa],
                        'w': f"{JOURS[loc.weekday()]} {loc.strftime('%H:%M')}", 'gain': ab[0], 'perte': ab[1], 'lg': f.get('name', ''), 'prio': PRIO.index(key), 'of': of})
    return out

MIN_OPEN = 3

def put(ref, lg, c, day, did):
    fs, us = (c['h'], c['a']) if c['fav'] == 'h' else (c['a'], c['h'])
    fn = fs.get('sn') or fs['n']
    body = {'by': '__bank__', 'bank': True, 'bankInv': True, 'day': day, 'm': 'e' + c['eid'],
            'mt': {'h': code(c['h']), 'a': code(c['a']), 'hn': c['h'].get('sn') or c['h']['n'], 'an': c['a'].get('sn') or c['a']['n'],
                   'w': c['w'], 'o': c['o'], 'sp': 'foot', 'lg': c['lg'], 'd': int(c['d'].timestamp() * 1000)},
            't': 'win', 'side': c['fav'], 'n': None, 'pl': None,
            # condition de la banque (créateur) / condition du joueur
            'cg': {'k': code(us), 'l': f'{fn} ne gagne pas'}, 'cb': {'k': code(fs), 'l': f'{fn} gagne'},
            'want': c['perte'], 'give': c['gain'], 'st': 'open', 'at': int(time.time() * 1000)}
    if not os.environ.get('DRY'): ref.document(did).set(body)
    print(f"{lg.id} : {did} {fn} gagne +{c['gain']} / -{c['perte']} ({c['lg']}, {c['w']})")

def main():
    sa = os.environ.get('FIREBASE_SERVICE_ACCOUNT')
    if not sa: print('FIREBASE_SERVICE_ACCOUNT absent : rien à faire.'); return
    if not os.path.exists(os.path.join(os.path.dirname(__file__), 'bank.on')):
        print('Banque désactivée (scripts/bank.on absent).'); return
    # quota Firestore : un seul passage par jour, à partir de 8 h
    sys.path.insert(0, os.path.dirname(__file__)); import rate
    data = sys.argv[1] if len(sys.argv) > 1 else 'data'
    if not os.environ.get('FORCE'):
        if not rate.once_a_day(data, 'bank', 8): print('Banque : déjà passée aujourd\'hui.'); return
        rate.mark(data, 'bank')
    import firebase_admin
    from firebase_admin import credentials, firestore
    if not firebase_admin._apps: firebase_admin.initialize_app(credentials.Certificate(json.loads(sa)))
    db = firestore.client()
    now = datetime.datetime.now(datetime.timezone.utc)
    # scripts/bank_plan.json : {"eids": [...]} = la banque ne propose que ces matchs (choisis à la main)
    plan = os.path.join(os.path.dirname(__file__), 'bank_plan.json')
    only = set(str(x) for x in json.load(open(plan)).get('eids', [])) if os.path.exists(plan) else None
    cands = candidates(now, 24 * 8, only) if only is not None else candidates(now)
    for lg in db.collection('leagues').where('scoring', '==', 'carrot').stream():
        ref = db.collection('carrot').document(lg.id).collection('deals')
        have = {}
        for sn in ref.where('bank', '==', True).stream():
            x = sn.to_dict() or {}; dd = x.get('day')
            if dd: have.setdefault(dd, set()).add(sn.id)
        made = 0
        for day in sorted({c['day'] for c in cands}):
            left = (99 if only is not None else PER_DAY) - len(have.get(day, ()))
            if left <= 0: continue
            pool = sorted([c for c in cands if c['day'] == day], key=lambda c: (c['prio'], c['of']))
            for c in pool:
                if left <= 0: break
                did = 'bank_' + c['eid']
                if did in have.get(day, ()): continue
                put(ref, lg, c, day, did); have.setdefault(day, set()).add(did); left -= 1; made += 1
        # toujours au moins MIN_OPEN deals de la banque ouverts (match pas encore commencé)
        nowms = int(time.time() * 1000)
        opened = {sn.id for sn in ref.where('bank', '==', True).stream() if ((sn.to_dict() or {}).get('mt') or {}).get('d', 0) > nowms + 30 * 60000}
        opened |= {d for v in have.values() for d in v if d not in opened and any(c['eid'] == d[5:] and c['d'] > now + datetime.timedelta(minutes=30) for c in cands)}
        print(lg.id, ': deals de la banque encore ouverts :', len(opened), sorted(opened)[:6])
        if only is None and len(opened) < MIN_OPEN:
            pool = sorted(candidates(now, 24 * 7), key=lambda c: (c['d'], c['prio'], c['of']))
            for c in pool:
                if len(opened) >= MIN_OPEN: break
                did = 'bank_' + c['eid']
                if did in opened or c['d'] < now + datetime.timedelta(hours=2): continue
                put(ref, lg, c, c['day'], did); opened.add(did); made += 1
        print(lg.id, made, 'deal(s) de la banque créé(s)')

if __name__ == '__main__':
    main()
