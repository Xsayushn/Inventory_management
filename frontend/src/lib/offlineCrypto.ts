import type { OfflinePendingEvent, OrderOut, QRVerifyResponse, UserOut } from "../types";

export interface DecodedQrPayload {
  v: number;
  tid: string;
  jti: string;
  oid: number;
  onum: string;
  comp_id: number;
  cid: string;
  cname: string;
  qty: number;
  uid: number;
  wid: number;
  iat: number;
  exp: number;
}

function decodeBase64UrlToBytes(input: string): Uint8Array<ArrayBuffer> {
  const padded = input.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (input.length % 4)) % 4);
  const bin = atob(padded);
  const buffer = new ArrayBuffer(bin.length);
  const bytes = new Uint8Array(buffer);
  for (let i = 0; i < bin.length; i++) {
    bytes[i] = bin.charCodeAt(i);
  }
  return bytes;
}

function decodeBase64UrlJson<T>(segment: string): T {
  const bytes = decodeBase64UrlToBytes(segment);
  const jsonText = new TextDecoder().decode(bytes);
  return JSON.parse(jsonText) as T;
}

/**
 * Cryptographically verifies an ES256 JWS QR token completely offline using WebCrypto
 * AND cross-checks it against the locally cached order records & pending offline events.
 */
export async function verifyQrOffline(params: {
  qrToken: string;
  publicJwk: JsonWebKey | null;
  cachedOrder: OrderOut | null;
  currentUser: UserOut;
  pendingEvents: OfflinePendingEvent[];
}): Promise<QRVerifyResponse> {
  const raw = params.qrToken.trim();
  const segments = raw.split(".");
  if (segments.length !== 3) {
    return {
      valid: false,
      reason: "Malformed QR token format.",
      order: null,
      can_dispatch: false,
      can_confirm_delivery: false,
    };
  }

  const [headerSeg, payloadSeg, sigSeg] = segments as [string, string, string];
  let header: { alg?: string };
  let payload: DecodedQrPayload;

  try {
    header = decodeBase64UrlJson<{ alg?: string }>(headerSeg);
    payload = decodeBase64UrlJson<DecodedQrPayload>(payloadSeg);
  } catch {
    return {
      valid: false,
      reason: "Unable to parse QR token payload.",
      order: null,
      can_dispatch: false,
      can_confirm_delivery: false,
    };
  }

  if (header.alg !== "ES256") {
    return {
      valid: false,
      reason: "Unsupported QR signature algorithm.",
      order: null,
      can_dispatch: false,
      can_confirm_delivery: false,
    };
  }

  if (!params.publicJwk) {
    return {
      valid: false,
      reason: "Public verification key not cached yet. Connect once online to synchronize keys.",
      order: null,
      can_dispatch: false,
      can_confirm_delivery: false,
    };
  }

  try {
    const key = await crypto.subtle.importKey(
      "jwk",
      params.publicJwk,
      { name: "ECDSA", namedCurve: "P-256" },
      false,
      ["verify"]
    );
    const signingBytes = new TextEncoder().encode(`${headerSeg}.${payloadSeg}`);
    const sigBytes = decodeBase64UrlToBytes(sigSeg);

    const verified = await crypto.subtle.verify(
      { name: "ECDSA", hash: "SHA-256" },
      key,
      sigBytes,
      signingBytes
    );
    if (!verified) {
      return {
        valid: false,
        reason: "Cryptographic signature check failed: QR code is invalid or tampered.",
        order: null,
        can_dispatch: false,
        can_confirm_delivery: false,
      };
    }
  } catch {
    return {
      valid: false,
      reason: "Offline cryptographic verification error.",
      order: null,
      can_dispatch: false,
      can_confirm_delivery: false,
    };
  }

  if (!payload.exp || payload.exp * 1000 < Date.now()) {
    return {
      valid: false,
      reason: "QR code token has expired.",
      order: null,
      can_dispatch: false,
      can_confirm_delivery: false,
    };
  }

  // Never trust QR payload alone: enforce match against locally cached order in IndexedDB!
  const cached = params.cachedOrder;
  if (!cached) {
    return {
      valid: false,
      reason:
        "Signature verified, but order is not in local offline cache. " +
        "Ensure you are assigned to this order and refresh while online.",
      order: null,
      can_dispatch: false,
      can_confirm_delivery: false,
    };
  }

  if (
    cached.id !== payload.oid ||
    cached.component_code !== payload.cid ||
    cached.approved_quantity !== payload.qty ||
    !cached.active_qr_token ||
    cached.active_qr_token.token_uuid !== payload.tid ||
    cached.active_qr_token.is_revoked
  ) {
    return {
      valid: false,
      reason: "QR metadata does not match cached active order token (or token was revoked).",
      order: null,
      can_dispatch: false,
      can_confirm_delivery: false,
    };
  }

  const role = params.currentUser.role;
  if (role === "client" && cached.client_id !== params.currentUser.id) {
    return {
      valid: false,
      reason: "Permission denied: this QR belongs to another client account.",
      order: null,
      can_dispatch: false,
      can_confirm_delivery: false,
    };
  }

  const hasPendingDispatch = params.pendingEvents.some(
    (e) => e.order_id === cached.id && e.event_type === "DISPATCH"
  );
  const hasPendingConfirm = params.pendingEvents.some(
    (e) => e.order_id === cached.id && e.event_type === "DELIVERY_CONFIRM"
  );

  const effectiveStatus = hasPendingConfirm
    ? "COMPLETED"
    : hasPendingDispatch
      ? "DISPATCHED"
      : cached.order_status;

  const canDispatch = (role === "worker" || role === "admin") && effectiveStatus === "APPROVED";
  const canConfirm =
    (role === "client" && cached.client_id === params.currentUser.id) ||
    role === "worker" ||
    role === "admin"
      ? effectiveStatus === "DISPATCHED" && !cached.delivery_confirmation && !hasPendingConfirm
      : false;

  return {
    valid: true,
    reason: null,
    order: {
      ...cached,
      order_status: effectiveStatus,
    },
    can_dispatch: canDispatch,
    can_confirm_delivery: canConfirm,
  };
}
