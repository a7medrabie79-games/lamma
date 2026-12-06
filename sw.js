const C='lamma-v22';
const CDN='https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2';
self.addEventListener('install',e=>{self.skipWaiting();e.waitUntil(caches.open(C).then(async c=>{await c.addAll(['./','icon.svg','manifest.webmanifest']);try{await c.put(CDN,await fetch(CDN))}catch(x){}}))});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==C).map(x=>caches.delete(x)))).then(()=>clients.claim()))});
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);
 const ok=e.request.method==='GET'&&(u.origin===location.origin||u.hostname==='cdn.jsdelivr.net');if(!ok)return;
 e.respondWith(fetch(e.request).then(r=>{if(r.ok){const c=r.clone();caches.open(C).then(x=>x.put(e.request,c))}return r}).catch(()=>caches.match(e.request,{ignoreSearch:true}).then(m=>m||caches.match(e.request.mode==='navigate'?'./':CDN))))});
