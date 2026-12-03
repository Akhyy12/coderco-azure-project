// Spårets service worker: gör appen installerbar och visar en sida när nätet är borta.
// Sidor hämtas alltid från servern först (så att datan är färsk). Bara statiska filer cachas.
const CACHE = "sparet-v4";
const STATIC = ["/static/style.css", "/static/app.js", "/static/theme.js", "/static/favicon.svg"];

const OFFLINE = `<!doctype html><html lang="sv"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Ingen anslutning – Spåret</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0f151b;color:#e3e9ee;
font:16px/1.5 system-ui,sans-serif;text-align:center;padding:2rem}h1{font-size:1.5rem;margin:0 0 .5rem}
p{color:#94a2af;margin:0 0 1.5rem}button{font:inherit;font-weight:700;padding:.7rem 1.2rem;border:0;border-radius:8px;
background:#f2b300;color:#1f2a36;cursor:pointer}</style>
<div><h1>Ingen anslutning</h1><p>Spåret behöver internet för att hämta dina ansökningar.</p>
<button onclick="location.reload()">Försök igen</button></div></html>`;

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(STATIC)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET" || new URL(request.url).origin !== location.origin) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(() => new Response(OFFLINE, { headers: { "Content-Type": "text/html; charset=utf-8" } }))
    );
    return;
  }

  if (new URL(request.url).pathname.startsWith("/static/")) {
    // Visa cachad fil direkt, men hämta en ny i bakgrunden till nästa gång.
    event.respondWith(
      caches.open(CACHE).then(async (cache) => {
        const cached = await cache.match(request);
        const fresh = fetch(request).then((response) => {
          if (response.ok) cache.put(request, response.clone());
          return response;
        }).catch(() => cached);
        return cached || fresh;
      })
    );
  }
});
