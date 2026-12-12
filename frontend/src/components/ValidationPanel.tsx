"use client";

import { useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Copy,
  XCircle,
} from "lucide-react";

import type { DocumentJob } from "@/lib/api";

interface ValidationPanelProps {
  job: DocumentJob;
  onOpenInReviewQueue?: (jobId: string) => void;
}

function statusBadgeClass(status: DocumentJob["status"]): string {
  switch (status) {
    case "AUTO_APPROVED":
    case "HUMAN_APPROVED":
      return "bg-emerald-50 text-emerald-800 ring-emerald-200";
    case "NEEDS_REVIEW":
      return "bg-amber-50 text-amber-900 ring-amber-200";
    case "HUMAN_REJECTED":
      return "bg-red-50 text-red-800 ring-red-200";
  }
}

export function ValidationPanel({
  job,
  onOpenInReviewQueue,
}: ValidationPanelProps) {
  const [copied, setCopied] = useState(false);

  const taxScheme = job.validation_results
    .map((item) => item.metadata["tax_scheme"])
    .find((val): val is string => typeof val === "string");

  async function handleCopyJson(): Promise<void> {
    try {
      await navigator.clipboard.writeText(
        JSON.stringify(job.extracted_json, null, 2),
      );
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // ignore clipboard errors
    }
  }

  return (
    <div className="flex flex-col rounded-lg border border-slate-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-semibold text-slate-900">
            Validation &amp; Structured Output
          </h3>
          <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-medium text-slate-700">
            {job.doc_type}
          </span>
          {taxScheme && (
            <span className="rounded bg-blue-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-blue-800 ring-1 ring-blue-200">
              {taxScheme}
            </span>
          )}
        </div>
        <span
          className={`rounded-full px-2.5 py-0.5 font-mono text-[11px] font-semibold ring-1 ${statusBadgeClass(job.status)}`}
        >
          {job.status}
        </span>
      </div>

      {job.triage_reasons.length > 0 && (
        <div className="border-b border-amber-200 bg-amber-50/80 px-4 py-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-900">
              <AlertTriangle className="h-4 w-4 text-amber-700" />
              Escalated to Human Review
            </div>
            {job.status === "NEEDS_REVIEW" && onOpenInReviewQueue && (
              <button
                type="button"
                onClick={() => onOpenInReviewQueue(job.id)}
                className="inline-flex items-center gap-1 rounded bg-amber-900 px-2 py-1 text-[11px] font-medium text-white hover:bg-amber-800"
              >
                Review in Queue
                <ArrowRight className="h-3 w-3" />
              </button>
            )}
          </div>
          <ul className="mt-1.5 list-disc space-y-0.5 pl-5 font-mono text-[11px] text-amber-900">
            {job.triage_reasons.map((reason, idx) => (
              <li key={idx}>{reason}</li>
            ))}
          </ul>
        </div>
      )}

      <div className="border-b border-slate-100 px-4 py-3">
        <div className="mb-2 text-[11px] font-semibold tracking-wider text-slate-500 uppercase">
          Deterministic Checks ({job.validation_results.length})
        </div>
        {job.validation_results.length === 0 ? (
          <p className="text-xs text-slate-500">
            Tidak ada aturan validasi deterministik yang dijalankan.
          </p>
        ) : (
          <div className="space-y-1.5">
            {job.validation_results.map((item, idx) => (
              <div
                key={`${item.rule_name}-${idx}`}
                className={`flex items-start gap-2 rounded border px-2.5 py-2 text-xs ${
                  item.passed
                    ? "border-emerald-200 bg-emerald-50/50 text-emerald-950"
                    : "border-red-200 bg-red-50/60 text-red-950"
                }`}
              >
                {item.passed ? (
                  <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                ) : (
                  <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
                )}
                <div className="min-w-0">
                  <div className="font-mono text-[11px] font-semibold">
                    {item.rule_name}
                  </div>
                  <div className="text-[11px] opacity-90">{item.detail}</div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="border-b border-slate-100 p-4">
        <div className="mb-2 flex items-center justify-between">
          <span className="text-[11px] font-semibold tracking-wider text-slate-500 uppercase">
            Extracted JSON
          </span>
          <button
            type="button"
            onClick={handleCopyJson}
            className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-0.5 text-[11px] font-medium text-slate-600 hover:bg-slate-50"
          >
            <Copy className="h-3 w-3" />
            {copied ? "Copied" : "Copy"}
          </button>
        </div>
        <pre className="max-h-60 overflow-auto rounded-md border border-slate-200 bg-slate-900 p-3 font-mono text-xs leading-5 text-slate-100">
          {JSON.stringify(job.extracted_json, null, 2)}
        </pre>
      </div>

      <div className="px-4 py-3">
        <div className="mb-2 text-[11px] font-semibold tracking-wider text-slate-500 uppercase">
          Zero-Retention Audit Trail
        </div>
        <div className="flex flex-wrap gap-1.5">
          {job.audit_logs.map((log) => (
            <span
              key={log.id}
              className={`rounded px-2 py-0.5 font-mono text-[10px] font-medium ring-1 ${
                log.event_type === "RAW_FILE_PURGED"
                  ? "bg-emerald-50 text-emerald-800 ring-emerald-200"
                  : "bg-slate-50 text-slate-700 ring-slate-200"
              }`}
            >
              {log.event_type}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}
