// Animal Radar – service worker
// Zorgt dat de app snel opent en zonder internet de laatst geladen kaart toont.
const VERSIE = 'ar-v2';
const SCHIL = [
  '/', '/index.html', '/kids.html', '/over.html', '/privacy.html',
  '/manifest.webmanifest', '/favicon.svg', '/icon-192.png', '/icon-512.png', '/apple-touch-icon.png',
];
const MAX_KAARTTEGELS = 300;

self.addEventListener('install', e => {
  e.waitUntil(caches.open(VERSIE + '-schil').then(c => c.addAll(SCHIL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => !k.startsWith(VERSIE)).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

async function netwerkEerst(req, naam) {
  const cache = await caches.open(VERSIE + '-' + naam);
  try {
    const res = await fetch(req);
    if (res && res.ok) cache.put(req, res.clone());
    return res;
  } catch (e) {
    const hit = (await cache.match(req, { ignoreSearch: naam === 'paginas' }))
             || (await caches.match(req, { ignoreSearch: naam === 'paginas' }));
    if (hit) return hit;
    if (naam === 'paginas') return (await caches.match('/index.html')) || Response.error();
    throw e;
  }
}

async function cacheEerst(req, naam, max) {
  const cache = await caches.open(VERSIE + '-' + naam);
  const hit = await cache.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res && (res.ok || res.type === 'opaque')) {
    cache.put(req, res.clone());
    if (max) cache.keys().then(keys => { if (keys.length > max) cache.delete(keys[0]); });
  }
  return res;
}

async function oudOpnieuw(req, naam) {
  const cache = await caches.open(VERSIE + '-' + naam);
  const hit = await cache.match(req);
  const vers = fetch(req).then(res => { if (res && (res.ok || res.type === 'opaque')) cache.put(req, res.clone()); return res; }).catch(() => hit);
  return hit || vers;
}

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  if (url.hostname.includes('goatcounter') || url.hostname === 'gc.zgo.at') return;      // statistiek: nooit cachen
  if (url.hostname === 'api.pdok.nl') return;                                          // zoeken: altijd live

  if (url.origin === location.origin && url.pathname.startsWith('/instagram/')) {
    e.respondWith(netwerkEerst(req, 'instagram'));                                      // Instagram-post: altijd de nieuwste
  } else if (req.mode === 'navigate' || (url.origin === location.origin && url.pathname.endsWith('.html'))) {
    e.respondWith(netwerkEerst(req, 'paginas'));                                        // pagina's: nieuwste versie, offline uit cache
  } else if (url.hostname === 'raw.githubusercontent.com') {
    e.respondWith(netwerkEerst(req, 'data'));                                           // waarnemingen: vers, offline de laatste
  } else if (url.hostname.endsWith('tile.openstreetmap.org')) {
    e.respondWith(cacheEerst(req, 'kaart', MAX_KAARTTEGELS));                           // bekeken kaartstukjes
  } else if (url.hostname.includes('inaturalist') || url.hostname.includes('amazonaws.com')) {
    e.respondWith(cacheEerst(req, 'fotos', 400));                                       // soortfoto's
  } else if (url.hostname === 'cdnjs.cloudflare.com' || url.hostname === 'cdn.tailwindcss.com' || url.origin === location.origin) {
    e.respondWith(oudOpnieuw(req, 'code'));                                             // code, iconen
  }
});
