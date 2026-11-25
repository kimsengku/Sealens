// Web Push 구독: 서비스 워커 → 알림 권한 → 서버 공개키로 구독 → 서버에 저장
import { getJSON, send } from "./api";

function b64ToBytes(b64: string): Uint8Array {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

export function pushSupported() {
  return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

export async function currentSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null;
  const reg = await navigator.serviceWorker.ready;
  return reg.pushManager.getSubscription();
}

export async function enablePush(): Promise<string> {
  if (!pushSupported()) return "이 브라우저는 Web Push를 지원하지 않습니다.";
  const perm = await Notification.requestPermission();
  if (perm !== "granted") return "알림 권한이 허용되지 않았습니다. 브라우저 주소창 왼쪽 자물쇠 → 알림 → 허용";
  const reg = await navigator.serviceWorker.ready;
  const { key } = await getJSON<{ key: string }>("/push/public-key");
  const sub = (await reg.pushManager.getSubscription()) ?? (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(key) }));
  const r = await send<{ subscriptions: number }>("/push/subscribe", "POST", sub.toJSON());
  return `알림 받기 설정 완료 (서버 구독 ${r.subscriptions}건)`;
}

export async function disablePush(): Promise<string> {
  const sub = await currentSubscription();
  if (sub) {
    await send("/push/unsubscribe", "POST", { endpoint: sub.endpoint });
    await sub.unsubscribe();
  }
  return "알림 받기를 껐습니다.";
}
