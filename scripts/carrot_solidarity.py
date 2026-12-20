"""Carrot : coup de pouce du lundi.

Chaque lundi matin (heure de Paris), dans chaque ligue Carrot, les 5 derniers du
classement gagnent 5 carottes chacun.
- seuls les joueurs qui ont joué au moins un duel comptent ;
- en cas d'égalité avec le 5e en partant du bas, tous les ex aequo reçoivent le bonus ;
- le classement est celui du lundi 6 h (duels réglés avant cette heure).

Le bonus est enregistré comme un duel déjà réglé contre la banque
(duels/gift_<date>_<uid>, a='__bank__', res='b', give=5, gift=True) : les soldes
existants le comptent tout seuls. Un même lundi n'est jamais versé deux fois.

Usage : python scripts/carrot_solidarity.py data [AAAA-MM-JJ]   (date d'un lundi à rattraper)
"""
import json, os, sys, time, datetime
from zoneinfo import ZoneInfo

PARIS = ZoneInfo('Europe/Paris')
N_LAST, GIFT, START = 5, 5, 50


def monday_cutoff(day):
    return int(datetime.datetime(day.year, day.month, day.day, 6, 0, tzinfo=PARIS).timestamp() * 1000)


def main():
    sa = os.environ.get('FIREBASE_SERVICE_ACCOUNT')
    if not sa: print('FIREBASE_SERVICE_ACCOUNT absent : rien à faire.'); return
    nowp = datetime.datetime.now(PARIS)
    days = []
    if len(sys.argv) > 2: days.append(datetime.date.fromisoformat(sys.argv[2]))
    # lundis à rattraper (un par ligne) : déjà versés = ignorés
    cf = os.path.join(os.path.dirname(__file__), 'solidarity_catchup.txt')
    if os.path.exists(cf): days += [datetime.date.fromisoformat(l.strip()) for l in open(cf) if l.strip()]
    sys.path.insert(0, os.path.dirname(__file__)); import rate
    data = sys.argv[1] if len(sys.argv) > 1 else 'data'
    if nowp.weekday() == 0 and rate.once_a_day(data, 'solidarity', 6):
        rate.mark(data, 'solidarity'); days.append(nowp.date())
    if not days: print('Coup de pouce : pas lundi matin.'); return
    for day in sorted(set(days)):
        if day.weekday() != 0: print('Coup de pouce :', day, "n'est pas un lundi."); continue
        run(sa, day)


def run(sa, day):
    cut = monday_cutoff(day)
    import firebase_admin
    from firebase_admin import credentials, firestore
    if not firebase_admin._apps: firebase_admin.initialize_app(credentials.Certificate(json.loads(sa)))
    db = firestore.client()
    for lg in db.collection('leagues').where('scoring', '==', 'carrot').stream():
        ref = db.collection('carrot').document(lg.id).collection('duels')
        tag = 'gift_' + day.isoformat() + '_'
        # quota Firestore : un marqueur (1 lecture) évite de relire tous les duels à chaque passage
        mark = db.collection('carrot').document(lg.id).collection('meta').document(tag[:-1])
        if mark.get().exists:
            print(lg.id, ': coup de pouce du', day, 'déjà versé'); continue
        docs = [(sn.id, sn.to_dict() or {}) for sn in ref.stream()]
        if any(i.startswith(tag) for i, _ in docs):
            if not os.environ.get('DRY'): mark.set({'at': int(time.time() * 1000)})
            print(lg.id, ': coup de pouce du', day, 'déjà versé'); continue
        bal, active = {}, set()
        for _, x in docs:
            a, b = x.get('a'), x.get('b')
            if not x.get('gift'):
                for u in (a, b):
                    if u and u != '__bank__' and (x.get('at') or 0) < cut: active.add(u)
            r = x.get('res')
            if not r: continue
            when = x.get('settledAt') or x.get('at') or 0
            if when >= cut: continue
            def add(u, v): bal[u] = bal.get(u, 0) + v
            if r == 'g': add(a, +(x.get('want') or 0)); add(b, -(x.get('want') or 0))
            elif r == 'b': add(a, -(x.get('give') or 0)); add(b, +(x.get('give') or 0))
            elif r == 'r':
                _, n, buyer = (str(x.get('score') or '') + '||').split('|')[:3]
                n = int(float(n or 0)); add(buyer, -n); add(b if buyer == a else a, +n)
        rank = sorted(((START + bal.get(u, 0), u) for u in active), key=lambda t: t[0])
        if not rank: print(lg.id, ': aucun joueur actif'); continue
        k = min(N_LAST, len(rank)); lim = rank[k - 1][0]
        got = [u for s, u in rank if s <= lim]
        for u in got:
            body = {'a': '__bank__', 'b': u, 'res': 'b', 'give': GIFT, 'want': 0, 'gift': True, 'bank': True,
                    'st': 'done', 'at': cut, 'settledAt': cut, 'settledBy': 'gift', 'day': day.isoformat(),
                    'cg': {'k': '', 'l': 'Coup de pouce du lundi'}, 'cb': {'k': '', 'l': 'Coup de pouce du lundi'}}
            if not os.environ.get('DRY'): ref.document(tag + u).set(body)
        if not os.environ.get('DRY'): mark.set({'at': int(time.time() * 1000), 'n': len(got)})
        print(lg.id, ': coup de pouce du', day, '->', ', '.join(f'{u} ({s})' for s, u in rank if u in got))


if __name__ == '__main__':
    main()
