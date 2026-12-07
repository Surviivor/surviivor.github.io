// Carrot — branchement Firebase (même projet et mêmes comptes que Survivor).
// Fournit à la page la même interface que la version test : db + user.
import { initializeApp } from 'https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js';
import { getAuth, onAuthStateChanged, setPersistence, browserLocalPersistence } from 'https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js';
import { getFirestore, doc, collection, onSnapshot, setDoc, getDoc, deleteDoc } from 'https://www.gstatic.com/firebasejs/10.12.2/firebase-firestore.js';

const cfg = window.SURVIVOR_FIREBASE || {};
const ADMINS = (window.SURVIVOR_ADMINS || []).map(e => String(e).toLowerCase());
const LID = new URLSearchParams(location.search).get('l') || '';
const fail = msg => window.__fbResolve({ error: msg });

if (!LID) fail('Ligue introuvable. Ouvre Carrot depuis Survivor.');
else {
  const app = initializeApp(cfg);
  const auth = getAuth(app);
  const fs = getFirestore(app);
  setPersistence(auth, browserLocalPersistence).catch(() => {});
  const wrap = d => ({ id: d.id, exists: d.exists(), data: () => d.data() });
  const ref = path => { const [c, id] = path.split('/'); return doc(fs, 'carrot', LID, c, id); };
  const docApi = path => {
    const r = ref(path);
    return {
      id: r.id,
      async get() { return wrap(await getDoc(r)); },
      async set(data) { await setDoc(r, data); },
      async update(data) { await setDoc(r, data, { merge: true }); },
      async delete() { await deleteDoc(r); },
      onSnapshot(next, err) { return onSnapshot(r, d => next(wrap(d)), err); }
    };
  };
  const db = {
    doc: docApi,
    collection: c => ({
      doc: id => docApi(`${c}/${id || doc(collection(fs, 'carrot', LID, c)).id}`),
      onSnapshot(next, err) { return onSnapshot(collection(fs, 'carrot', LID, c), s => next({ docs: s.docs.map(wrap), size: s.size, empty: s.empty }), err); }
    })
  };
  let me = null;
  const names = {}, imgs = {};
  const user = {
    id: async () => me && me.uid,
    isOwner: () => !!(me && me.email && ADMINS.includes(me.email.toLowerCase())),
    // Pseudos Survivor (collection « players » publique)
    async profiles(ids) {
      await Promise.all(ids.filter(i => !(i in names)).map(async i => {
        try { const s = await getDoc(doc(fs, 'players', i)); const x = s.exists() ? s.data() : {}; names[i] = x.pseudo || ''; const a = x.avatar || ''; imgs[i] = /^(data:|https?:)/.test(a) ? a : '../img/avatar-default.jpg'; } catch (e) { names[i] = ''; imgs[i] = '../img/avatar-default.jpg'; }
      }));
      return Object.fromEntries(ids.map(i => [i, { name: names[i] || '', img: imgs[i] || '' }]));
    }
  };
  let done = false;
  onAuthStateChanged(auth, async u => {
    if (done) return;
    if (!u) { location.href = '../'; return; }
    done = true; me = u;
    // Rejoindre la ligue Survivor automatiquement (lien d'invitation)
    try {
      const pr = doc(fs, 'players', u.uid); const s = await getDoc(pr);
      if (s.exists() && !(s.data().leagues || {})[LID]) await setDoc(pr, { leagues: { [LID]: new Date().toISOString() } }, { merge: true });
    } catch (e) { console.warn(e); }
    window.__fbResolve({ db, user, lid: LID });
  });
}
