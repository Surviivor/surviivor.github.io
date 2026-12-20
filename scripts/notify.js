// Notifications Survivor (lancé par GitHub Actions une fois par jour, 9 h 37 à Paris).
//  1. Rappel (heure limite dans les 24 h) : « Valide tes paris pour la ligue X » aux joueurs qui n'ont pas encore parié.
//  2. Fin de journée : Survivor → éliminé / vie perdue / qualifié / vainqueur ; Race et Grill → points + classement.
// Secrets nécessaires : FIREBASE_SERVICE_ACCOUNT (JSON) et VAPID_PRIVATE_KEY.
'use strict';
const path = require('path');
const fs = require('fs');
const { load } = require('./applogic');

const VAPID_PUBLIC = 'BATv-o3aylzcB3kk6ELJYo1PFgxmvkxi6Bm4YjupdPgNBQ1H4UY1xaRAtQzy4Zh9rLJbALpK4SUBlLTYKkTIgM0';
const SITE = 'https://surviivor.github.io/';
const REMIND_H = 24;           // une seule passe par jour : rappel pour les heures limites des 24 h à venir
const RESULT_MAX_AGE = 36e5 * 36; // on n'annonce pas une journée terminée depuis plus de 36 h

async function main() {
  const key = (process.env.FIREBASE_SERVICE_ACCOUNT || '').trim();
  const vapid = (process.env.VAPID_PRIVATE_KEY || '').trim();
  if (!key || !vapid) { console.log('Secrets manquants (FIREBASE_SERVICE_ACCOUNT / VAPID_PRIVATE_KEY) : notifications ignorées.'); return; }
  const admin = require('firebase-admin'); const webpush = require('web-push');
  admin.initializeApp({ credential: admin.credential.cert(JSON.parse(key)) });
  webpush.setVapidDetails('mailto:remy.wannebroucq@gmail.com', VAPID_PUBLIC, vapid);
  const db = admin.firestore();

  const all = async col => (await db.collection(col).get()).docs;
  const [lDocs, pDocs, kDocs, sDocs, logDocs] = await Promise.all([all('leagues'), all('players'), all('picks'), all('push'), all('notifLog')]);

  const subs = {}; sDocs.forEach(d => { const x = d.data(); if (x && x.uid && x.sub && x.sub.endpoint) (subs[x.uid] = subs[x.uid] || []).push({ id: d.id, sub: x.sub }); });
  console.log('Appareils abonnés :', sDocs.length, '· joueurs :', Object.keys(subs).length);
  // Test manuel : TEST_PSEUDO=Rémy → envoie une notification de test à ce joueur
  const testP = (process.env.TEST_PSEUDO || '').trim();
  if (testP) {
    const tp = pDocs.find(d => String((d.data() || {}).pseudo || '').toLowerCase() === testP.toLowerCase());
    if (!tp) { console.log('Joueur introuvable :', testP); return; }
    const list = subs[tp.id] || []; console.log('Appareils de', testP, ':', list.length);
    for (const s of list) {
      try { await webpush.sendNotification(s.sub, JSON.stringify({ title: '🔔 Test Survivor', body: 'Les notifications marchent ! Tu seras prévenu si tu oublies de parier.', url: SITE, tag: 'test' }), { TTL: 3600 }); console.log('Envoyée ✓'); }
      catch (e) { console.log('Échec', e.statusCode || e.message); if (e.statusCode === 404 || e.statusCode === 410) await db.doc('push/' + s.id).delete(); }
    }
    return;
  }
  if (!Object.keys(subs).length) { console.log('Aucun joueur abonné.'); return; }
  const sent = new Set(logDocs.map(d => d.id));

  const app = load(path.join(__dirname, '..', 'app.js'));
  const { S } = app;
  S.mode = 'firebase';
  lDocs.forEach(d => { S.leagues[d.id] = { ...d.data(), id: d.id }; });
  pDocs.forEach(d => { S.players[d.id] = { ...d.data(), id: d.id, picks: {} }; });
  kDocs.forEach(d => { const x = d.data(); const p = S.players[x.uid]; if (!p) return;
    (p.picks[x.league] = p.picks[x.league] || {})[x.round] = { m: x.m, p: x.p, at: x.at, ...(x.j ? { m2: x.m2, p2: x.p2, j: true } : {}), ...(Array.isArray(x.g) ? { g: x.g } : {}) }; });
  const comps = new Set(); Object.values(S.leagues).forEach(l => { if (l.comp) comps.add(l.comp); Object.values(l.rounds || {}).forEach(r => Object.values(r.matches || {}).forEach(m => m.comp && comps.add(m.comp))); });
  comps.forEach(c => { const f = path.join(__dirname, '..', 'data', 'feeds', c + '.json'); if (fs.existsSync(f)) S.feeds[c] = JSON.parse(fs.readFileSync(f, 'utf8')); });

  const out = build(app, Date.now());
  let ok = 0, ko = 0;
  for (const n of out) {
    if (sent.has(n.key) || !subs[n.uid]) continue;
    for (const s of subs[n.uid]) {
      try { await webpush.sendNotification(s.sub, JSON.stringify({ title: n.title, body: n.body, url: n.url, tag: n.tag }), { TTL: 6 * 3600 }); ok++; }
      catch (e) { if (e.statusCode === 404 || e.statusCode === 410) { ko++; await db.doc('push/' + s.id).delete(); } else console.log('Envoi échoué', n.uid, e.statusCode || e.message); }
    }
    await db.doc('notifLog/' + n.key).set({ at: new Date().toISOString(), uid: n.uid });
    sent.add(n.key);
  }
  console.log(`Notifications envoyées : ${ok} · abonnements expirés retirés : ${ko}`);
}

function build(app, now) {
  const { S, C, pickOf, matchesOf, isPickMode, grillPicks, grillN } = app;
  const t = x => (x ? Date.parse(x) : 0);
  const out = []; // {uid, key, title, body, url, tag}
  const nm = lg => String(lg.name || 'ta ligue');

  for (const lid of Object.keys(S.leagues)) {
    const lg = S.leagues[lid]; if (!isPickMode(lg)) continue;
    let c; try { c = C(lid); } catch (e) { console.log('Calcul impossible', lid, e.message); continue; }
    if (!c || !c.mem.length) continue;
    const url = SITE + '?l=' + lid;

    // 1. Rappel avant l'heure limite
    if (c.status !== 'finished' && lg.scoring !== 'carrot') { // Carrot : jamais de rappel « valide tes paris »
      for (const r of c.rounds) {
        const left = t(r.deadline) - now; if (left <= 0 || left > REMIND_H * 36e5) continue;
        const who = c.points ? c.mem : c.alive;
        const h = Math.max(1, Math.round(left / 36e5));
        who.forEach(u => {
          const p = pickOf(u, lid, r.k);
          const todo = c.grill ? grillPicks(p).length < grillN(lg, r) : !p;
          if (todo) out.push({ uid: u, key: `rem_${lid}_${r.k}_${u}`, title: `⏰ Plus que ${h} h`, body: `Valide tes paris pour la ligue ${nm(lg)}.`, url, tag: 'rem_' + lid });
        });
      }
    }

    // 2. Journée terminée
    for (const r of c.rounds) {
      const ri = c.info[r.k] || {}; if (!['done', 'cancelled'].includes(ri.state)) continue;
      const lastKick = Math.max(t(r.deadline), ...matchesOf(r).map(m => t(m.d)));
      if (now - lastKick > RESULT_MAX_AGE) continue;
      const n = ri.n || (c.rounds.indexOf(r) + 1);
      const doneRs = c.rounds.filter(x => ['done', 'cancelled'].includes((c.info[x.k] || {}).state));
      const fin = c.status === 'finished' && doneRs[doneRs.length - 1] === r;
      if (c.points) {
        const winners = fin ? (c.firsts || []) : [];
        c.mem.forEach(u => {
          const pts = (ri.pts || {})[u] || 0, rk = (c.rankOf || {})[u] || {};
          let title = `📊 Journée ${n} terminée`, body = `${nm(lg)} : +${pts} pt${pts > 1 ? 's' : ''} · tu es ${rk.pos || '–'}${rk.pos === 1 ? 'er' : 'e'}. Va voir le classement.`;
          if (winners.includes(u)) { title = '🏆 Tu as gagné !'; body = `Tu remportes la ligue ${nm(lg)}. Bravo !`; }
          else if (winners.length) { title = '🏁 Ligue terminée'; body = `${winners.map(app.nameOf).join(' et ')} remporte ${nm(lg)}. Va voir le classement.`; }
          out.push({ uid: u, key: `res_${lid}_${r.k}_${u}`, title, body, url, tag: 'res_' + lid });
        });
      } else {
        const before = ri.aliveBefore || [];
        const winners = fin ? (c.winners || []) : [];
        before.forEach(u => {
          let title, body;
          if (winners.includes(u)) { title = '🏆 Tu as gagné !'; body = `Tu es le dernier survivant de ${nm(lg)}. Bravo !`; }
          else if ((ri.out || []).includes(u)) { title = '💀 Tu es éliminé'; body = pickOf(u, lid, r.k) ? `${nm(lg)} · J${n} : ton équipe n'est pas passée.` : `${nm(lg)} · J${n} : tu n'as pas parié.`; }
          else if ((ri.saved || []).includes(u)) { title = '💔 Tu perds une vie'; body = `${nm(lg)} · J${n} : mauvais pari, mais tu restes en jeu.`; }
          else if (ri.state === 'cancelled') { title = '😮 Journée annulée'; body = `${nm(lg)} · J${n} : personne n'est éliminé, tu restes en jeu.`; }
          else if (winners.length) { title = '🏁 Ligue terminée'; body = `${winners.map(app.nameOf).join(' et ')} remporte ${nm(lg)}.`; }
          else { title = '✅ Tu es qualifié'; body = `${nm(lg)} : tu passes la J${n}. Prochain pari bientôt !`; }
          out.push({ uid: u, key: `res_${lid}_${r.k}_${u}`, title, body, url, tag: 'res_' + lid });
        });
      }
    }
  }

  return out;
}

module.exports = { build };
if (require.main === module) main().catch(e => { console.error(e); process.exit(1); });
