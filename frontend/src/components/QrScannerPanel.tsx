import React, { useEffect, useId, useRef, useState } from "react";
import { Html5Qrcode } from "html5-qrcode";
import {
  Camera,
  CameraOff,
  CheckCircle2,
  FileUp,
  KeyRound,
  ShieldAlert,
  ShieldCheck,
  WifiOff,
} from "lucide-react";
import type { OrderOut, QRVerifyResponse, UserOut } from "../types";
import { ApiError } from "../lib/api";
import { verifyQrSmart } from "../lib/syncEngine";
import { StatusBadge } from "./StatusBadge";

interface QrScannerPanelProps {
  currentUser: UserOut;
  forceOfflineMode: boolean;
  isOnline: boolean;
  cachedOrders: OrderOut[];
  mode: "worker_dispatch" | "client_receipt";
  onSubmitAction: (params: {
    actionType: "DISPATCH" | "DELIVERY_CONFIRM";
    order: OrderOut;
    qrToken: string;
    quantity: number;
    notes: string;
  }) => Promise<void>;
}

export const QrScannerPanel: React.FC<QrScannerPanelProps> = ({
  currentUser,
  forceOfflineMode,
  isOnline,
  cachedOrders,
  mode,
  onSubmitAction,
}) => {
  const scannerRegionId = useId().replace(/:/g, "-");
  const scannerRef = useRef<Html5Qrcode | null>(null);
  const [cameraActive, setCameraActive] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);

  const [manualToken, setManualToken] = useState("");
  const [verifying, setVerifying] = useState(false);
  const [verifyOutcome, setVerifyOutcome] = useState<{
    result: QRVerifyResponse;
    verifiedOffline: boolean;
  } | null>(null);

  const [quantity, setQuantity] = useState<number>(1);
  const [notes, setNotes] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [actionFeedback, setActionFeedback] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  const stopCamera = async () => {
    if (scannerRef.current) {
      try {
        await scannerRef.current.stop();
        scannerRef.current.clear();
      } catch {
        // Ignore stop errors if already idle
      }
      scannerRef.current = null;
    }
    setCameraActive(false);
  };

  useEffect(() => {
    return () => {
      void stopCamera();
    };
  }, []);

  const handleVerifyToken = async (tokenStr: string) => {
    const trimmed = tokenStr.trim();
    if (!trimmed) return;
    setVerifying(true);
    setActionFeedback(null);
    setVerifyOutcome(null);
    try {
      const outcome = await verifyQrSmart({
        qrToken: trimmed,
        currentUser,
        forceOfflineMode,
      });
      setVerifyOutcome(outcome);
      if (outcome.result.order) {
        const defaultQty =
          mode === "worker_dispatch"
            ? outcome.result.order.approved_quantity
            : outcome.result.order.dispatched_quantity ?? outcome.result.order.approved_quantity;
        setQuantity(defaultQty);
      }
    } catch (err) {
      const reason =
        err instanceof ApiError && err.status === 401
          ? "Your sign-in session is invalid or expired. Sign out, sign in again, then scan the QR. The QR code was read successfully."
          : err instanceof Error
            ? err.message
            : "Verification error.";
      setVerifyOutcome({
        verifiedOffline: forceOfflineMode || !isOnline,
        result: {
          valid: false,
          reason,
          order: null,
          can_dispatch: false,
          can_confirm_delivery: false,
        },
      });
    } finally {
      setVerifying(false);
    }
  };

  const startCamera = async () => {
    setCameraError(null);
    try {
      const scanner = new Html5Qrcode(scannerRegionId);
      scannerRef.current = scanner;
      setCameraActive(true);
      await scanner.start(
        { facingMode: "environment" },
        { fps: 10, qrbox: { width: 220, height: 220 } },
        async (decodedText) => {
          setManualToken(decodedText);
          await stopCamera();
          await handleVerifyToken(decodedText);
        },
        () => {
          // Ignore per-frame decode misses
        }
      );
    } catch (err) {
      setCameraActive(false);
      setCameraError(
        err instanceof Error
          ? `Camera unavailable (${err.message}). Use QR image upload or signed token paste below.`
          : "Camera permission denied. Use QR image upload or token paste."
      );
    }
  };

  const handleImageFileScan = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setCameraError(null);
    try {
      const fileScanner = new Html5Qrcode(scannerRegionId);
      const decoded = await fileScanner.scanFile(file, true);
      fileScanner.clear();
      setManualToken(decoded);
      await handleVerifyToken(decoded);
    } catch {
      setCameraError("Could not decode a QR code from the uploaded image.");
    } finally {
      e.target.value = "";
    }
  };

  const relevantOrders = cachedOrders.filter((o) =>
    mode === "worker_dispatch"
      ? o.order_status === "APPROVED" && Boolean(o.active_qr_token)
      : (o.order_status === "APPROVED" || o.order_status === "DISPATCHED") &&
        Boolean(o.active_qr_token)
  );

  const handleExecute = async () => {
    if (!verifyOutcome?.result.order) return;
    const actionType = mode === "worker_dispatch" ? "DISPATCH" : "DELIVERY_CONFIRM";
    const actionLabel =
      actionType === "DISPATCH"
        ? "Dispatch"
        : verifyOutcome.result.order.request_type === "RETURN"
          ? "Return confirmation"
          : "Delivery confirmation";
    setSubmitting(true);
    setActionFeedback(null);
    try {
      await onSubmitAction({
        actionType,
        order: verifyOutcome.result.order,
        qrToken: manualToken.trim(),
        quantity,
        notes,
      });
      setActionFeedback({
        kind: "success",
        text:
          forceOfflineMode || !isOnline
            ? actionLabel + " recorded offline into IndexedDB queue. Ready for sync."
            : actionLabel + " recorded successfully.",
      });
      setVerifyOutcome(null);
      setManualToken("");
      setNotes("");
    } catch (err) {
      setActionFeedback({
        kind: "error",
        text: err instanceof Error ? err.message : "Action failed.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  const isEligible =
    verifyOutcome?.result.valid &&
    verifyOutcome.result.order &&
    (mode === "worker_dispatch"
      ? verifyOutcome.result.can_dispatch
      : verifyOutcome.result.can_confirm_delivery);

  return (
    <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold text-slate-900">
            {mode === "worker_dispatch"
              ? "QR Dispatch Scanner & Verification"
              : "Scan Worker QR & Confirm Handover"}
          </h3>
          <p className="text-xs text-slate-500 mt-0.5">
            {forceOfflineMode || !isOnline
              ? "Scan the worker’s QR to confirm receipt or a component return. Offline confirmations sync when online."
              : "Scan the worker’s QR to confirm the handover and update stock."}
          </p>
        </div>
        {(forceOfflineMode || !isOnline) && (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-amber-50 text-amber-800 border border-amber-200">
            <WifiOff className="w-3.5 h-3.5" /> Offline Verifier Ready
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            {!cameraActive ? (
              <button
                type="button"
                onClick={startCamera}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-medium bg-slate-900 text-white hover:bg-slate-800"
              >
                <Camera className="w-4 h-4" /> Start Camera Scan
              </button>
            ) : (
              <button
                type="button"
                onClick={() => void stopCamera()}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-medium bg-rose-600 text-white hover:bg-rose-700"
              >
                <CameraOff className="w-4 h-4" /> Stop Camera
              </button>
            )}

            <label className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-medium border border-slate-300 text-slate-700 hover:bg-slate-50 cursor-pointer">
              <FileUp className="w-4 h-4" />
              Scan QR Image
              <input type="file" accept="image/*" onChange={handleImageFileScan} className="hidden" />
            </label>
          </div>

          <div
            id={scannerRegionId}
            className={`w-full rounded-lg border border-dashed border-slate-300 bg-slate-50 overflow-hidden ${
              cameraActive ? "min-h-[240px]" : "h-0 border-0"
            }`}
          />

          {cameraError && (
            <div className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-2.5">
              {cameraError}
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">
              Signed QR Payload (JWS)
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={manualToken}
                onChange={(e) => setManualToken(e.target.value)}
                placeholder="Scan QR or paste eyJhbGciOiJFUzI1NiIs..."
                className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-xs font-mono focus:ring-2 focus:ring-brand-500 focus:border-brand-500 outline-none"
              />
              <button
                type="button"
                disabled={verifying || !manualToken.trim()}
                onClick={() => void handleVerifyToken(manualToken)}
                className="px-3.5 py-2 rounded-lg text-sm font-medium bg-brand-600 text-white hover:bg-brand-700 disabled:opacity-50"
              >
                {verifying ? "Checking..." : "Verify QR"}
              </button>
            </div>
          </div>

          {relevantOrders.length > 0 && (
            <div className="bg-slate-50 border border-slate-200 rounded-lg p-3">
              <span className="text-xs font-medium text-slate-600 block mb-2">
                Cached Local Order QRs Available ({relevantOrders.length}):
              </span>
              <div className="flex flex-wrap gap-1.5">
                {relevantOrders.map((ord) => (
                  <button
                    key={ord.id}
                    type="button"
                    onClick={() => {
                      const tok = ord.active_qr_token?.signed_token ?? "";
                      setManualToken(tok);
                      void handleVerifyToken(tok);
                    }}
                    className="inline-flex items-center gap-1 px-2.5 py-1 text-xs rounded-md bg-white border border-slate-300 hover:border-brand-500 hover:text-brand-700 font-medium"
                  >
                    <KeyRound className="w-3 h-3" />
                    {ord.order_number} ({ord.component_code})
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="space-y-3">
          {!verifyOutcome && !actionFeedback && (
            <div className="h-full min-h-[200px] flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 bg-slate-50/70 p-6 text-center text-slate-500 text-sm">
              <ShieldCheck className="w-8 h-8 text-slate-400 mb-2" />
              Scan an approved order QR code or select a cached order token to validate signature and confirm{" "}
              {mode === "worker_dispatch" ? "dispatch handover." : "component delivery receipt."}
            </div>
          )}

          {actionFeedback && (
            <div
              className={`rounded-xl border p-4 text-sm flex items-start gap-2.5 ${
                actionFeedback.kind === "success"
                  ? "bg-emerald-50 border-emerald-200 text-emerald-900"
                  : "bg-rose-50 border-rose-200 text-rose-900"
              }`}
            >
              {actionFeedback.kind === "success" ? (
                <CheckCircle2 className="w-5 h-5 text-emerald-600 shrink-0 mt-0.5" />
              ) : (
                <ShieldAlert className="w-5 h-5 text-rose-600 shrink-0 mt-0.5" />
              )}
              <span>{actionFeedback.text}</span>
            </div>
          )}

          {verifyOutcome && !verifyOutcome.result.valid && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900 flex items-start gap-2.5">
              <ShieldAlert className="w-5 h-5 text-rose-600 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold">QR Validation Failed</p>
                <p className="text-xs mt-1">{verifyOutcome.result.reason}</p>
              </div>
            </div>
          )}

          {verifyOutcome?.result.valid && verifyOutcome.result.order && (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-emerald-800">
                  <ShieldCheck className="w-5 h-5 text-emerald-600" />
                  <span className="text-sm font-semibold">
                    {verifyOutcome.verifiedOffline
                      ? "Verified Offline (ECDSA P-256 + IndexedDB)"
                      : "Verified Online Against Server"}
                  </span>
                </div>
                <StatusBadge status={verifyOutcome.result.order.order_status} />
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs bg-white p-3 rounded-lg border border-slate-200">
                <div>
                  <span className="text-slate-500">Order ID:</span>{" "}
                  <span className="font-mono font-semibold text-slate-900">
                    {verifyOutcome.result.order.order_number}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500">Action:</span>{" "}
                  <span className="font-semibold text-slate-900">
                    {verifyOutcome.result.order.request_type === "RETURN" ? "Component return" : "Component issue"}
                  </span>
                </div>
                {verifyOutcome.result.order.return_of_order_number && (
                  <div>
                    <span className="text-slate-500">Returning against:</span>{" "}
                    <span className="font-mono font-semibold text-slate-900">
                      {verifyOutcome.result.order.return_of_order_number}
                    </span>
                  </div>
                )}
                <div>
                  <span className="text-slate-500">Approved Qty:</span>{" "}
                  <span className="font-semibold text-slate-900">
                    {verifyOutcome.result.order.approved_quantity}{" "}
                    {verifyOutcome.result.order.unit_of_measurement}
                  </span>
                </div>
                <div className="col-span-2">
                  <span className="text-slate-500">Component:</span>{" "}
                  <span className="font-medium text-slate-900">
                    {verifyOutcome.result.order.component_name} ({verifyOutcome.result.order.component_code})
                  </span>
                </div>
                <div>
                  <span className="text-slate-500">Client:</span>{" "}
                  <span className="font-medium">{verifyOutcome.result.order.client_name}</span>
                </div>
                <div>
                  <span className="text-slate-500">Location:</span>{" "}
                  <span className="font-medium">
                    {verifyOutcome.result.order.storage_location ?? "Main Store"}
                  </span>
                </div>
              </div>

              {isEligible ? (
                <div className="space-y-3 pt-1">
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        {mode === "worker_dispatch"
                          ? "Actual Dispatched Qty"
                          : verifyOutcome.result.order.request_type === "RETURN"
                            ? "Returned Qty"
                            : "Received Qty"}
                      </label>
                      <input
                        type="number"
                        min={1}
                        max={verifyOutcome.result.order.approved_quantity}
                        value={quantity}
                        onChange={(e) => setQuantity(Math.max(1, Number(e.target.value)))}
                        className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm bg-white"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700 mb-1">
                        Handover Remarks
                      </label>
                      <input
                        type="text"
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                        placeholder="Optional inspection note"
                        className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm bg-white"
                      />
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => void handleExecute()}
                    className="w-full py-2.5 px-4 rounded-lg text-sm font-semibold bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-50"
                  >
                    {submitting
                      ? "Processing..."
                      : mode === "worker_dispatch"
                        ? "Confirm Dispatch & Deduct Stock"
                        : verifyOutcome.result.order.request_type === "RETURN"
                          ? "Confirm Return & Add Stock"
                          : "Confirm Receipt & Deduct Stock"}
                  </button>
                </div>
              ) : (
                <div className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-2.5">
                  This QR code cannot currently be processed for{" "}
                  {mode === "worker_dispatch" ? "dispatch" : "delivery receipt"} (current status:{" "}
                  <strong>{verifyOutcome.result.order.order_status}</strong>).
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
