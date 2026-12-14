// Quanta service worker: makes the app installable and opens it even without the server (or the lab's hub).
// - pages: the server first, the last copy of the app if it can't be reached;
// - /assets/* (file names carry a content hash): the copy first; /offline.json lists the ones kept ahead of time;
// - pictures and drawings of the notebook (their address carries a content hash too): the copy first, when this device keeps one (src/offline/);
// - the rest of /api: never from here.
const CACHE = 'quanta-v2', FILES = 'quanta-files'

self.addEventListener('install', (e) => {
  // The last save of a page being closed was lost on its way through here: what is written goes straight to the server.
  if (e.addRoutes) e.addRoutes(['POST', 'PUT', 'PATCH', 'DELETE'].map((requestMethod) => ({ condition: { requestMethod }, source: 'network' }))).catch(() => {})
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(['/', '/manifest.webmanifest', '/icon-192.png'])).then(() => self.skipWaiting()))
})

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE && k !== FILES).map((k) => caches.delete(k)))).then(() => self.clients.claim()))
})

// the page is open and quiet: keep everything the app needs to open alone, and forget the files of older versions
self.addEventListener('message', (e) => { if (e.data === 'keep') e.waitUntil(keep().catch(() => {})) })
async function keep() {
  const r = await fetch('/offline.json', { cache: 'no-store' })
  if (!r.ok) return
  const want = await r.json(), box = await caches.open(CACHE)
  const have = (await box.keys()).map((k) => new URL(k.url).pathname)
  for (const path of want) if (!have.includes(path)) await box.add(path)
  for (const path of have) if (path.startsWith('/assets/') && !want.includes(path)) await box.delete(path)
}

const away = (r) => !r.ok && r.headers.get('X-Quanta-Hub') === 'away'
async function page(req) {
  try {
    const r = await fetch(req)
    if (!away(r)) {
      if (r.ok && (r.headers.get('Content-Type') || '').startsWith('text/html')) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put('/', copy)) }
      return r
    }
    return (await caches.match('/')) || r
  } catch (e) {
    const kept = await caches.match('/')
    if (kept) return kept
    throw e
  }
}
async function asset(req) {
  const hit = await caches.match(req)
  if (hit) return hit
  const r = await fetch(req)
  if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(req, copy)) }
  return r
}

self.addEventListener('fetch', (e) => {
  const req = e.request
  const url = new URL(req.url)
  if (req.keepalive && req.method !== 'GET') { e.respondWith(fetch(req)); return } // the same, for browsers without addRoutes
  if (req.method !== 'GET' || url.origin !== location.origin) return
  if (url.pathname.startsWith('/api/notebook-files/')) { if (!req.headers.has('range')) e.respondWith(caches.match(url.pathname, { cacheName: FILES }).then((hit) => hit || fetch(req))); return }
  if (url.pathname.startsWith('/api/')) return
  if (req.mode === 'navigate') e.respondWith(page(req))
  else if (url.pathname.startsWith('/assets/')) e.respondWith(asset(req))
})
