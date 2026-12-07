import json, urllib.request
UA={'User-Agent':'Mozilla/5.0'}
def get(u): return json.loads(urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=25).read())
for sp,lg,eid in [('soccer','eng.1','401879209'),('basketball','nba','401937102'),('rugby','270559','604436')]:
    j=get(f'https://site.api.espn.com/apis/site/v2/sports/{sp}/{lg}/summary?event={eid}')
    print('=====',sp,eid,'keys',list(j.keys()))
    c=j['header']['competitions'][0]; print('status',json.dumps(c.get('status'))[:300])
    for t in c['competitors']: print('comp',t.get('homeAway'),t.get('score'),t['team']['id'],t['team'].get('displayName'),'ls',json.dumps(t.get('linescores'))[:200])
    for k in (j.get('keyEvents') or [])[:40]:
        print('KE',json.dumps({'type':k.get('type'),'clock':k.get('clock'),'team':(k.get('team') or {}).get('id'),'scoring':k.get('scoringPlay'),'text':(k.get('text') or '')[:80],'part':[(p.get('athlete') or {}).get('displayName') for p in k.get('participants') or []]})[:400])
    bs=j.get('boxscore') or {}
    for t in bs.get('teams') or []:
        print('BT',t['team']['id'],[(s.get('name'),s.get('displayValue')) for s in t.get('statistics') or []][:40])
    print('plays?', len(j.get('plays') or []), 'scoringPlays', len(j.get('scoringPlays') or []))
    for sp_ in (j.get('scoringPlays') or [])[:6]: print('SP',json.dumps({'type':sp_.get('type'),'period':sp_.get('period'),'clock':sp_.get('clock'),'team':(sp_.get('team') or {}).get('id'),'text':(sp_.get('text') or '')[:80]})[:300])
    if sp=='basketball':
        for t in (bs.get('players') or [])[:1]:
            st=t['statistics'][0]; print('PL keys',st.get('names') or st.get('keys')); print('PL ex',st['athletes'][0]['athlete']['displayName'],st['athletes'][0]['stats'])
    if sp=='soccer':
        r=j.get('rosters') or []; print('rosters',len(r), [ (x.get('team') or {}).get('id') for x in r])
        if r: a=r[0]['roster'][0]; print('RA',json.dumps({k:a.get(k) for k in ['starter','subbedIn','subbedOut','athlete']})[:300]); print('RA stats',json.dumps(a.get('stats'))[:400])
