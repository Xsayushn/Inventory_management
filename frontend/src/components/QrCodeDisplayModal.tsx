import React, { useEffect, useState } from "react";
import QRCode from "qrcode";
import { Download, Printer, ShieldCheck, X, Copy, Check } from "lucide-react";
import type { OrderOut } from "../types";
import { StatusBadge } from "./StatusBadge";

interface QrCodeDisplayModalProps {
  order: OrderOut | null;
  onClose: () => void;
}

export const QrCodeDisplayModal: React.FC<QrCodeDisplayModalProps> = ({ order, onClose }) => {
  const [dataUrl, setDataUrl] = useState<string>("");
  const [copied, setCopied] = useState(false);

  const signedToken = order?.active_qr_token?.signed_token ?? "";

  useEffect(() => {
    if (!signedToken) {
      setDataUrl("");
      return;
    }
    let cancelled = false;
    QRCode.toDataURL(signedToken, {
      errorCorrectionLevel: "M",
      margin: 2,
      width: 320,
      color: { dark: "#0f172a", light: "#ffffff" },
    })
      .then((url) => {
        if (!cancelled) setDataUrl(url);
      })
      .catch(() => {
        if (!cancelled) setDataUrl("");
      });
    return () => {
      cancelled = true;
    };
  }, [signedToken]);

  if (!order) {
    return null;
  }

  const handleDownloadPng = () => {
    if (!dataUrl) return;
    const link = document.createElement("a");
    link.href = dataUrl;
    link.download = `${order.order_number}_QR.png`;
    link.click();
  };

  const handleCopyToken = async () => {
    if (!signedToken) return;
    await navigator.clipboard.writeText(signedToken);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-xl shadow-2xl max-w-lg w-full border border-slate-200 overflow-hidden">
        <div className="no-print flex items-center justify-between px-5 py-4 border-b border-slate-200 bg-slate-50">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-sky-600" />
            <h3 className="font-semibold text-slate-900">
              Signed Order QR Slip — {order.order_number}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-200 hover:text-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-6 space-y-5">
          <div className="flex flex-col items-center bg-slate-50 border border-slate-200 rounded-xl p-5">
            {dataUrl ? (
              <img
                src={dataUrl}
                alt={`QR Code for ${order.order_number}`}
                className="w-60 h-60 rounded-lg border border-slate-200 bg-white p-2 shadow-sm"
              />
            ) : (
              <div className="w-60 h-60 flex items-center justify-center text-sm text-slate-400">
                No active QR token
              </div>
            )}
            <p className="mt-3 text-xs font-mono text-slate-500">
              Token UUID: {order.active_qr_token?.token_uuid ?? "N/A"}
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3 text-sm bg-white border border-slate-200 rounded-lg p-4">
            <div>
              <span className="text-xs text-slate-500 block">Component</span>
              <span className="font-medium text-slate-900">{order.component_name}</span>
              <span className="block text-xs font-mono text-slate-500">{order.component_code}</span>
            </div>
            <div>
              <span className="text-xs text-slate-500 block">Quantity / Unit</span>
              <span className="font-semibold text-slate-900">
                {order.approved_quantity} {order.unit_of_measurement}
              </span>
              <span className="block text-xs text-slate-500">
                Bin: {order.storage_location ?? "Main Store"}
              </span>
            </div>
            <div>
              <span className="text-xs text-slate-500 block">Client / Recipient</span>
              <span className="font-medium text-slate-800">{order.client_name}</span>
            </div>
            <div>
              <span className="text-xs text-slate-500 block">Current Status</span>
              <div className="mt-0.5">
                <StatusBadge status={order.order_status} />
              </div>
            </div>
          </div>

          <div className="no-print flex flex-wrap gap-2 justify-between items-center pt-1">
            <button
              type="button"
              onClick={handleCopyToken}
              className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-100"
            >
              {copied ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
              {copied ? "Signed Token Copied" : "Copy Signed JWS"}
            </button>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={handleDownloadPng}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-sm font-medium rounded-lg bg-slate-800 text-white hover:bg-slate-900"
              >
                <Download className="w-4 h-4" />
                Download PNG
              </button>
              <button
                type="button"
                onClick={() => window.print()}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-sm font-medium rounded-lg bg-brand-600 text-white hover:bg-brand-700"
              >
                <Printer className="w-4 h-4" />
                Print Slip
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
