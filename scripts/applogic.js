// Charge la logique de jeu de app.js dans Node (sans navigateur) pour calculer
// l'état des ligues exactement comme le site : C(lid) -> info des journées, éliminés, classement…
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

function stub() {
  // objet « bouche-trou » : toute propriété / tout appel renvoie un autre bouche-trou
  const f = function () { return p; };
  const p = new Proxy(f, {
    get: (t, k) => (k === Symbol.toPrimitive ? () => '' : k === 'length' ? 0 : k === 'then' ? undefined : p),
    set: () => true,
    apply: () => p,
    construct: () => p,
  });
  return p;
}

function load(appPath) {
  let src = fs.readFileSync(appPath || path.join(__dirname, '..', 'app.js'), 'utf8');
  // on ne démarre pas l'appli : on expose ses fonctions de calcul
  src = src.replace(/\nboot\(\);\n\}\)\(\);\s*$/, '\nglobalThis.__APP={S,C,pickOf,matchesOf,pendR,openR,aliveNow,isPickMode,isPoints,isGrill,isMerguez,grillPicks,grillN,nameOf,fullName,stripPrefix,lateJoin:typeof lateJoin!=="undefined"?lateJoin:null,startDemo};\n})();');
  src = src.replace(/\nfunction render\(\)\{/, '\nfunction render(){ if(globalThis.__NORENDER) return;');
  if (!src.includes('__NORENDER')) throw new Error('app.js : render() introuvable');
  if (!src.includes('globalThis.__APP')) throw new Error('app.js : fin de fichier inattendue');
  const s = stub();
  const store = {};
  const ctx = {
    console, Date, Math, JSON, Promise, setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
    URL, URLSearchParams, Intl, Set, Map, Object, Array, String, Number, Boolean, RegExp, Error, Symbol, Proxy, Reflect, parseInt, parseFloat, isNaN, encodeURIComponent, decodeURIComponent,
    document: s, navigator: s, location: { search: '', hash: '', href: 'https://surviivor.github.io/', origin: 'https://surviivor.github.io' },
    localStorage: { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    addEventListener() {}, removeEventListener() {}, scrollTo() {}, matchMedia: () => ({ matches: false, addEventListener() {} }),
    MutationObserver: function () { return { observe() {}, disconnect() {} }; }, IntersectionObserver: function () { return { observe() {}, disconnect() {} }; },
    fetch: () => Promise.reject(new Error('offline')), Image: function () { return s; }, Blob: function () {}, FileReader: function () { return s; },
    requestAnimationFrame: () => 0, getComputedStyle: () => s, innerWidth: 400, innerHeight: 800, devicePixelRatio: 1, scrollY: 0,
    NodeFilter: { SHOW_TEXT: 4, FILTER_ACCEPT: 1, FILTER_REJECT: 2, FILTER_SKIP: 3 }, SURVIVOR_FIREBASE: null, SURVIVOR_ADMINS: [], survivorBackend: null,
  };
  ctx.__NORENDER = true;
  ctx.window = ctx; ctx.self = ctx; ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(src, ctx, { filename: 'app.js' });
  return ctx.__APP;
}

module.exports = { load };
