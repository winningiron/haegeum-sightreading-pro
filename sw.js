/* 해금 초견 프로 Service Worker (PWA).
   악보 파일(scores/*)·마디 박스·피아노 샘플과 앱 껍데기(index/app.js/styles.css)를
   캐싱해 오프라인에서도 연다. 등록에 실패해도 사이트는 정상 동작한다(app.js에서
   register 실패를 무시한다). 캐시 버전은 pieces.json version과 맞춘다.
   - 200곡 격상: pieces.json version 5 → hspro-v6
   - 4단계(슬러 재조판·피아노 샘플·헤어핀·혼합 묶음): version 6 → hspro-v7
   - 2026-11-29 결함 수정(타이·장식음 타임라인, 마디 박스 x0, 실전 테스트):
     version 7 → hspro-v8. 마디 박스·피아노 샘플도 캐시 대상에 넣었다. */
const CACHE_NAME = "hspro-v8";
const PIANO = [
  "A3", "C4", "Ds4", "Fs4", "A4", "C5", "Ds5", "Fs5", "A5", "C6"
].map(function (n) { return "./assets/piano/" + n + ".mp3"; });
const CORE = [
  "./",
  "./index.html",
  "./app.js",
  "./styles.css",
  "./manifest.json",
  "./favicon.ico",
  "./scores/pieces.json"
].concat(PIANO);

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(CACHE_NAME).then(function (cache) {
      return cache.addAll(CORE);
    }).catch(function () {})
  );
  self.skipWaiting();
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.filter(function (k) { return k !== CACHE_NAME; })
        .map(function (k) { return caches.delete(k); }));
    })
  );
  self.clients.claim();
});

self.addEventListener("fetch", function (event) {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return; // 외부 요청은 건드리지 않는다
  const isScore = url.pathname.indexOf("/scores/") !== -1;
  const isBoxes = url.pathname.indexOf("/measure-boxes/") !== -1;
  const isSample = url.pathname.indexOf("/assets/") !== -1;
  const isCore = CORE.some(function (p) { return url.pathname.endsWith(p.replace("./", "/")) || url.pathname === "/" && p === "./"; });
  if (isScore || isBoxes || isSample || isCore) {
    // 악보·마디 박스·샘플·껍데기: 캐시 우선, 없으면 네트워크에서 받아 캐시에 저장
    event.respondWith(
      caches.match(req, { ignoreSearch: true }).then(function (hit) {
        if (hit) return hit;
        return fetch(req).then(function (res) {
          if (res && res.ok) {
            const copy = res.clone();
            caches.open(CACHE_NAME).then(function (cache) { cache.put(req, copy); }).catch(function () {});
          }
          return res;
        }).catch(function () { return caches.match("./index.html"); });
      })
    );
    return;
  }
  // 그 외 같은 출처 요청: 네트워크 우선, 실패 시 캐시
  event.respondWith(
    fetch(req).catch(function () { return caches.match(req, { ignoreSearch: true }); })
  );
});
