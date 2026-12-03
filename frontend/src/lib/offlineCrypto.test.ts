import { describe, expect, it } from "vitest";
import { verifyQrOffline } from "./offlineCrypto";
import type { OrderOut, UserOut } from "../types";

function toBase64Url(bytes: Uint8Array): string {
  const bin = String.fromCharCode(...bytes);
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function encodeJsonB64(obj: unknown): string {
  return toBase64Url(new TextEncoder().encode(JSON.stringify(obj)));
}

describe("verifyQrOffline WebCrypto verifier", () => {
  it("verifies authentic ES256 QR token offline and rejects tampered or duplicate scans", async () => {
    const keyPair = await crypto.subtle.generateKey(
      { name: "ECDSA", namedCurve: "P-256" },
      true,
      ["sign", "verify"]
    );
    const publicJwk = await crypto.subtle.exportKey("jwk", keyPair.publicKey);

    const tokenUuid = "912f1a10-4b4e-4b67-9c12-111111111111";
    const nowSec = Math.floor(Date.now() / 1000);
    const header = encodeJsonB64({ alg: "ES256", typ: "INDQR+JWT", kid: "test-kid" });
    const payload = encodeJsonB64({
      v: 1,
      tid: tokenUuid,
      jti: "nonce-123",
      oid: 42,
      onum: "ORD-2026-00042",
      comp_id: 7,
      cid: "IND-5400561",
      cname: "Pierce Bushing",
      qty: 5,
      uid: 10,
      wid: 2,
      iat: nowSec,
      exp: nowSec + 3600,
    });

    const sigBuf = await crypto.subtle.sign(
      { name: "ECDSA", hash: "SHA-256" },
      keyPair.privateKey,
      new TextEncoder().encode(`${header}.${payload}`)
    );
    const signedToken = `${header}.${payload}.${toBase64Url(new Uint8Array(sigBuf))}`;

    const clientUser: UserOut = {
      id: 10,
      full_name: "Anand Verma",
      email: "client@indus-inventory.com",
      role: "client",
      employee_code: "CLT-201",
      department: "Finpress",
      is_active: true,
      last_login_at: null,
      created_at: new Date().toISOString(),
    };

    const cachedOrder: OrderOut = {
      id: 42,
      order_number: "ORD-2026-00042",
      request_id: 42,
      request_number: "REQ-2026-00042",
      request_type: "ISSUE",
      return_of_order_id: null,
      return_of_order_number: null,
      client_id: 10,
      client_name: "Anand Verma",
      worker_id: 2,
      worker_name: "Suresh Nair",
      component_id: 7,
      component_code: "IND-5400561",
      component_name: "Pierce Bushing",
      unit_of_measurement: "PCS",
      storage_location: "W1 -R6-E-Box No-1",
      requested_quantity: 5,
      approved_quantity: 5,
      dispatched_quantity: 5,
      order_status: "DISPATCHED",
      dispatch_status: "DISPATCHED",
      confirmation_status: "PENDING",
      purpose: "Finpress overhaul",
      project_name: "mc101",
      created_at: new Date().toISOString(),
      approved_at: new Date().toISOString(),
      dispatched_at: new Date().toISOString(),
      completed_at: null,
      cancelled_at: null,
      active_qr_token: {
        id: 1,
        token_uuid: tokenUuid,
        order_id: 42,
        signed_token: signedToken,
        issued_at: new Date().toISOString(),
        expires_at: new Date(Date.now() + 3600 * 1000).toISOString(),
        is_active: true,
        is_revoked: false,
        dispatch_scanned_at: null,
        delivery_scanned_at: null,
      },
      dispatch_record: null,
      delivery_confirmation: null,
    };

    const ok = await verifyQrOffline({
      qrToken: signedToken,
      publicJwk,
      cachedOrder,
      currentUser: clientUser,
      pendingEvents: [],
    });
    expect(ok.valid).toBe(true);
    expect(ok.can_confirm_delivery).toBe(true);

    // Tampered token must fail offline signature check
    const tampered = `${header}.${payload}.${toBase64Url(new Uint8Array(64))}`;
    const bad = await verifyQrOffline({
      qrToken: tampered,
      publicJwk,
      cachedOrder,
      currentUser: clientUser,
      pendingEvents: [],
    });
    expect(bad.valid).toBe(false);

    // Queued duplicate delivery confirmation prevents double offline confirm
    const dupBlocked = await verifyQrOffline({
      qrToken: signedToken,
      publicJwk,
      cachedOrder,
      currentUser: clientUser,
      pendingEvents: [
        {
          client_transaction_uuid: "uuid-already-queued",
          event_type: "DELIVERY_CONFIRM",
          order_id: 42,
          order_number: "ORD-2026-00042",
          component_name: "Pierce Bushing",
          qr_token: signedToken,
          quantity: 5,
          device_id: "pwa-test",
          client_timestamp: new Date().toISOString(),
          user_id: 10,
        },
      ],
    });
    expect(dupBlocked.valid).toBe(true);
    expect(dupBlocked.can_confirm_delivery).toBe(false);
  });
});
