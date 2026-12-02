const VERSION = "gasolineras-v1";
const CAPA = ["./", "index.html", "manifest.webmanifest", "icon-192.png", "icon-512.png"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(CAPA)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys()
    .then(ks => Promise.all(ks.filter(k => k !== VERSION).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

async function redPrimero(req) {            // datos: red primero, caché si no hay conexión
  const c = await caches.open(VERSION);
  try {
    const r = await fetch(req, { cache: "no-cache" });
    if (r.ok) c.put(req, r.clone());
    return r;
  } catch (_) {
    const guardado = await c.match(req);
    if (guardado) return guardado;
    throw _;
  }
}
async function cachePrimero(req) {          // Leaflet: no cambia (versión fija)
  const c = await caches.open(VERSION);
  const guardado = await c.match(req);
  if (guardado) return guardado;
  const r = await fetch(req);
  if (r.ok) c.put(req, r.clone());
  return r;
}
async function revalidar(req) {             // resto de la app: rápido y se actualiza detrás
  const c = await caches.open(VERSION);
  const guardado = await c.match(req);
  const red = fetch(req).then(r => { if (r.ok) c.put(req, r.clone()); return r; }).catch(() => guardado);
  return guardado || red;
}

self.addEventListener("fetch", e => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin === location.origin) {
    e.respondWith(url.pathname.endsWith("/data/gasolineras.json") ? redPrimero(req) : revalidar(req));
  } else if (url.hostname === "unpkg.com") {
    e.respondWith(cachePrimero(req));
  }
  // teselas, rutas y buscador: sin interceptar
});
