"""Rythme des tâches qui lisent Firestore (quota gratuit : 50 000 lectures/jour).

Garde dans data/carrot_state.json l'heure du dernier passage de chaque tâche,
pour ne pas relire la base à chaque tour de la boucle des scores (toutes les 7 min).
"""
import json, os, time, datetime
from zoneinfo import ZoneInfo

PARIS = ZoneInfo('Europe/Paris')


def _path(data):
    return os.path.join(data, 'carrot_state.json')


def _load(data):
    try: return json.load(open(_path(data)))
    except Exception: return {}


def last(data, key):
    return _load(data).get(key, 0)


def mark(data, key):
    st = _load(data); st[key] = int(time.time())
    with open(_path(data), 'w') as f: json.dump(st, f, indent=1, sort_keys=True)


def once_a_day(data, key, from_hour):
    """Vrai une fois par jour (heure de Paris), à partir de from_hour."""
    now = datetime.datetime.now(PARIS)
    if now.hour < from_hour: return False
    t = last(data, key)
    return not t or datetime.datetime.fromtimestamp(t, PARIS).date() < now.date()


def every(data, key, hours):
    return time.time() - last(data, key) >= hours * 3600 - 300
