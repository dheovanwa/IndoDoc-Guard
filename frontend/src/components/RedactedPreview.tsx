"use client";

import { Lock, ShieldCheck } from "lucide-react";

import type { DocumentJob } from "@/lib/api";

interface RedactedPreviewProps {
  job: DocumentJob;
}

const TOKEN_RE = /(<(?:ID_[A-Z_]+|PERSON)_\d+>)/g;

function tokenStyle(token: string): string {
  if (token.startsWith("<ID_NIK_")) {
    return "bg-rose-100 text-rose-900 ring-rose-300";
  }
  if (token.startsWith("<ID_NPWP_")) {
    return "bg-amber-100 text-amber-900 ring-amber-300";
  }
  if (token.startsWith("<ID_NAME_") || token.startsWith("<PERSON_")) {
    return "bg-indigo-100 text-indigo-900 ring-indigo-300";
  }
  if (token.startsWith("<ID_DOB_")) {
    return "bg-purple-100 text-purple-900 ring-purple-300";
  }
  return "bg-sky-100 text-sky-900 ring-sky-300";
}

function renderHighlightedText(text: string): React.ReactNode[] {
  return text.split(TOKEN_RE).map((part, index) => {
    if (part.startsWith("<") && part.endsWith(">")) {
      return (
        <span
          key={`${index}-${part}`}
          className={`mx-0.5 inline-block rounded px-1.5 py-0.5 font-mono text-[11px] font-semibold ring-1 ${tokenStyle(part)}`}
        >
          {part}
        </span>
      );
    }
    return <span key={index}>{part}</span>;
  });
}

export function RedactedPreview({ job }: RedactedPreviewProps) {
  const entityEntries = Object.entries(job.pii_entities_detected);
  const isBlurry = job.blur_score < 100;
  const isSkewed = Math.abs(job.skew_angle) > 10;
  const isLowOcr = job.ocr_mean_confidence < 0.75;

  return (
    <div className="flex flex-col rounded-lg border border-slate-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
        <div className="flex items-center gap-2">
          <Lock className="h-4 w-4 text-emerald-700" />
          <h3 className="text-sm font-semibold text-slate-900">
            Redacted PII Preview
          </h3>
        </div>
        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-medium text-emerald-800 ring-1 ring-emerald-200">
          <ShieldCheck className="h-3.5 w-3.5" />
          Zero Raw PII Sent to LLM
        </span>
      </div>

      <div className="grid grid-cols-2 gap-2 border-b border-slate-100 bg-slate-50/70 px-4 py-3 sm:grid-cols-4">
        <div className="rounded border border-slate-200 bg-white px-2.5 py-1.5">
          <div className="text-[10px] font-medium text-slate-500 uppercase">
            OCR Confidence
          </div>
          <div
            className={`font-mono text-sm font-semibold ${
              isLowOcr ? "text-amber-700" : "text-slate-900"
            }`}
          >
            {(job.ocr_mean_confidence * 100).toFixed(1)}%
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-white px-2.5 py-1.5">
          <div className="text-[10px] font-medium text-slate-500 uppercase">
            Blur Score
          </div>
          <div
            className={`font-mono text-sm font-semibold ${
              isBlurry ? "text-amber-700" : "text-slate-900"
            }`}
          >
            {job.blur_score.toFixed(1)}
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-white px-2.5 py-1.5">
          <div className="text-[10px] font-medium text-slate-500 uppercase">
            Skew Angle
          </div>
          <div
            className={`font-mono text-sm font-semibold ${
              isSkewed ? "text-amber-700" : "text-slate-900"
            }`}
          >
            {job.skew_angle.toFixed(1)}&deg;
          </div>
        </div>
        <div className="rounded border border-slate-200 bg-white px-2.5 py-1.5">
          <div className="text-[10px] font-medium text-slate-500 uppercase">
            Latency
          </div>
          <div className="font-mono text-sm font-semibold text-slate-900">
            {job.processing_ms} ms
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-100 px-4 py-2.5">
        <span className="text-[11px] font-medium text-slate-500">
          Masked Entities:
        </span>
        {entityEntries.length === 0 ? (
          <span className="font-mono text-[11px] text-slate-400">none</span>
        ) : (
          entityEntries.map(([entityType, count]) => (
            <span
              key={entityType}
              className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-700"
            >
              {entityType}: {count}
            </span>
          ))
        )}
      </div>

      <div className="p-4">
        <pre className="max-h-[420px] overflow-auto rounded-md border border-slate-200 bg-slate-50 p-3 font-mono text-xs leading-6 whitespace-pre-wrap text-slate-800">
          {job.redacted_text
            ? renderHighlightedText(job.redacted_text)
            : "(empty OCR output)"}
        </pre>
      </div>
    </div>
  );
}
