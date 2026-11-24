// Phase 10에서 Web Push 수신 처리를 추가한다.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
