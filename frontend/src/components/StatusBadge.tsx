import React from "react";

const STYLE_MAP: Record<string, string> = {
  PENDING: "bg-amber-50 text-amber-800 border-amber-200",
  PENDING_SYNC: "bg-amber-50 text-amber-800 border-amber-200",
  APPROVED: "bg-sky-50 text-sky-800 border-sky-200",
  DISPATCHED: "bg-indigo-50 text-indigo-800 border-indigo-200",
  PARTIAL_DISPATCHED: "bg-violet-50 text-violet-800 border-violet-200",
  COMPLETED: "bg-emerald-50 text-emerald-800 border-emerald-200",
  CONFIRMED: "bg-emerald-50 text-emerald-800 border-emerald-200",
  REJECTED: "bg-rose-50 text-rose-800 border-rose-200",
  CANCELLED: "bg-slate-100 text-slate-700 border-slate-300",
  RETURNED: "bg-orange-50 text-orange-800 border-orange-200",
  LOW_STOCK: "bg-orange-50 text-orange-800 border-orange-200",
  OUT_OF_STOCK: "bg-rose-50 text-rose-800 border-rose-200",
  OK: "bg-emerald-50 text-emerald-800 border-emerald-200",
  INSERT: "bg-emerald-50 text-emerald-800 border-emerald-200",
  UPDATE: "bg-sky-50 text-sky-800 border-sky-200",
  DUPLICATE: "bg-amber-50 text-amber-800 border-amber-200",
  INVALID: "bg-rose-50 text-rose-800 border-rose-200",
  SKIP_EXISTS: "bg-slate-100 text-slate-600 border-slate-200",
  SKIP_NOT_FOUND: "bg-slate-100 text-slate-600 border-slate-200",
  APPLIED: "bg-emerald-50 text-emerald-800 border-emerald-200",
  DUPLICATE_IGNORED: "bg-slate-100 text-slate-700 border-slate-300",
  CONFLICT: "bg-orange-50 text-orange-800 border-orange-200",
};

interface StatusBadgeProps {
  status: string;
  label?: string;
}

export const StatusBadge: React.FC<StatusBadgeProps> = ({ status, label }) => {
  const key = status.toUpperCase();
  const styles = STYLE_MAP[key] ?? "bg-slate-100 text-slate-700 border-slate-200";
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium border ${styles}`}
    >
      {label ?? status.replace(/_/g, " ")}
    </span>
  );
};
