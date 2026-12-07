"""Mise à jour rapide des scores (quelques secondes) : relit les matchs d'hier,
d'aujourd'hui et de demain sur ESPN et corrige les scores / statuts dans data/feeds.
Usage : python scripts/quick_scores.py data
Lancé toutes les 15 minutes par GitHub Actions (voir .github/workflows/quick-scores.yml)."""
import json, sys, os, time, datetime, urllib.request

DST = sys.argv[1] if len(sys.argv) > 1 else 'data'
COMPS = {
    'fra.1': ('soccer', 'fra.1'), 'fra.2': ('soccer', 'fra.2'), 'eng.1': ('soccer', 'eng.1'),
    'esp.1': ('soccer', 'esp.1'), 'ita.1': ('soccer', 'ita.1'), 'ger.1': ('soccer', 'ger.1'),
    'uefa.champions': ('soccer', 'uefa.champions'), 'nba': ('basketball', 'nba'),
    'top14': ('rugby', '270559'),
    'uefa.europa': ('soccer', 'uefa.europa'), 'fra.coupe_de_france': ('soccer', 'fra.coupe_de_france'),
    'rugby.champions': ('rugby', '271937'),
}
UA = {'User-Agent': 'Mozilla/5.0 (survivor-league score updater)'}

def get(url):
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                return json.loads(r.read())
        except Exception as e:
            print('erreur', url, e); time.sleep(2)
    return None

def sc(c):
    s = c.get('score')
    if isinstance(s, dict): s = s.get('value') or s.get('displayValue')
    try: return int(float(s))
    except Exception: return None

now = datetime.datetime.utcnow()
days = [(now + datetime.timedelta(days=i)).strftime('%Y%m%d') for i in (-1, 0, 1)]
changed_any = False
for key, (sport, lg) in COMPS.items():
    path = f'{DST}/feeds/{key}.json'
    if not os.path.exists(path): continue
    feed = json.load(open(path))
    events = feed.get('events') or {}
    n = 0
    for d in days:
        j = get(f'https://site.api.espn.com/apis/site/v2/sports/{sport}/{lg}/scoreboard?dates={d}')
        time.sleep(0.5)
        for e in (j or {}).get('events', []):
            ev = events.get(str(e['id']))
            if not ev: continue
            comp = e['competitions'][0]; cs = comp.get('competitors', [])
            h = next((c for c in cs if c.get('homeAway') == 'home'), None)
            a = next((c for c in cs if c.get('homeAway') == 'away'), None)
            if not h or not a: continue
            stt = (e.get('status') or comp.get('status') or {}).get('type', {})
            state = stt.get('state', 'pre'); name = stt.get('name', '')
            if 'POSTPONED' in name or 'CANCELED' in name or 'CANCELLED' in name: state = 'canc'
            new = dict(ev); new['st'] = state; new['d'] = e.get('date') or ev['d']
            if state in ('in', 'post'): new['hs'] = sc(h); new['as'] = sc(a)
            for k in ('mn', 'pd', 'dt', 'ct'): new.pop(k, None)
            if state == 'in':
                st0 = e.get('status') or comp.get('status') or {}
                clk = st0.get('displayClock') or ''
                new['mn'] = clk.split("'")[0].split('+')[0].split(':')[0] if clk else ''
                new['pd'] = st0.get('period') or 0
                new['dt'] = stt.get('shortDetail') or ''
                new['ct'] = int(time.time())
            if new != ev: events[str(e['id'])] = new; n += 1
    if n:
        feed['updatedAt'] = now.strftime('%Y-%m-%dT%H:%M:%SZ')
        json.dump(feed, open(path, 'w'), separators=(',', ':'), ensure_ascii=False)
        changed_any = True
    print(key, n, 'match(s) mis à jour')
print('changements' if changed_any else 'rien de nouveau')
