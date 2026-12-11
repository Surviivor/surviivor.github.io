"""Effectifs des équipes de foot et de NBA qui jouent dans les 8 prochains jours (pour les paris « buteur » de Carrot).
Usage : python scripts/fetch_rosters.py data
Écrit data/rosters/<id équipe>.json = {"n": nom, "p": [joueurs, attaquants d'abord], "at": date}.
Un effectif est rafraîchi au plus une fois tous les 5 jours."""
import json, os, sys, time, glob, datetime, urllib.request

DATA = sys.argv[1] if len(sys.argv) > 1 else 'data'
OUT = os.path.join(DATA, 'rosters'); os.makedirs(OUT, exist_ok=True)
UA = {'User-Agent': 'Mozilla/5.0 (survivor-league rosters)'}
ORDER = {'F': 0, 'M': 1, 'D': 2, 'G': 9}

def get(url):
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                return json.loads(r.read())
        except Exception:
            time.sleep(2)
    return None

now = datetime.datetime.now(datetime.timezone.utc)
todo = {}
for path in glob.glob(os.path.join(DATA, 'feeds', '*.json')):
    key = os.path.basename(path)[:-5]
    if key == 'index': continue
    f = json.load(open(path, encoding='utf-8'))
    sp = f.get('sport', 'soccer')
    if sp not in ('soccer', 'basketball'): continue
    for e in (f.get('events') or {}).values():
        if e.get('st') != 'pre': continue
        try: d = datetime.datetime.fromisoformat(e['d'].replace('Z', '+00:00'))
        except Exception: continue
        if now <= d <= now + datetime.timedelta(days=8):
            for tid in (e['h'], e['a']): todo.setdefault(str(tid), (sp, key))

n = 0
for tid, (sp, key) in sorted(todo.items()):
    p = os.path.join(OUT, tid + '.json')
    if os.path.exists(p):
        try:
            if time.time() - json.load(open(p)).get('at', 0) < 5 * 86400: continue
        except Exception: pass
    j = get(f'https://site.api.espn.com/apis/site/v2/sports/{sp}/{key}/teams/{tid}/roster'); time.sleep(0.4)
    ath = (j or {}).get('athletes') or []
    if ath and isinstance(ath[0], dict) and 'items' in ath[0]:  # format groupé par poste
        ath = [a for g in ath for a in (g.get('items') or [])]
    pl = []
    for a in ath:
        nm = a.get('displayName') or a.get('fullName')
        pos = ((a.get('position') or {}).get('abbreviation') or 'M')[:1].upper()
        if sp == 'basketball':  # NBA : les mieux payés (les stars) d'abord
            if nm: pl.append((-float(((a.get('contract') or {}).get('salary')) or 0), nm))
        elif nm and pos != 'G': pl.append((ORDER.get(pos, 5), nm))
    if not pl: continue
    pl.sort(key=lambda x: x[0])
    json.dump({'n': (j.get('team') or {}).get('displayName', ''), 'p': [x[1] for x in pl], 'at': int(time.time())},
              open(p, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    n += 1
print(len(todo), 'équipes à venir,', n, 'effectifs mis à jour')
