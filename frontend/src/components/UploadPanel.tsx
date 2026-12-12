"use client";

import { useRef, useState } from "react";
import { FileUp, Loader2, Play, ShieldAlert } from "lucide-react";

import type { SampleItem } from "@/lib/api";

const MAX_FILE_BYTES = 5 * 1024 * 1024;
const ACCEPTED_TYPES = new Set([
  "image/jpeg",
  "image/jpg",
  "image/png",
  "image/webp",
  "application/pdf",
]);

interface UploadPanelProps {
  samples: SampleItem[];
  isProcessing: boolean;
  activeSampleId: string | null;
  errorMessage: string | null;
  onUploadFile: (file: File) => void;
  onRunSample: (sampleId: string) => void;
}

export function UploadPanel({
  samples,
  isProcessing,
  activeSampleId,
  errorMessage,
  onUploadFile,
  onRunSample,
}: UploadPanelProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);

  function validateAndSubmit(file: File): void {
    setLocalError(null);
    if (file.size > MAX_FILE_BYTES) {
      setLocalError("Ukuran file melebihi batas maksimal 5 MB.");
      return;
    }
    if (file.type && !ACCEPTED_TYPES.has(file.type.toLowerCase())) {
      setLocalError("Format tidak didukung. Gunakan JPEG, PNG, WEBP, atau PDF.");
      return;
    }
    onUploadFile(file);
  }

  function handleDrop(event: React.DragEvent<HTMLDivElement>): void {
    event.preventDefault();
    setIsDragging(false);
    if (isProcessing) return;
    const file = event.dataTransfer.files[0];
    if (file) {
      validateAndSubmit(file);
    }
  }

  const displayError = localError ?? errorMessage;

  return (
    <section className="grid gap-4 lg:grid-cols-12">
      <div className="lg:col-span-5">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            if (!isProcessing) setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          onClick={() => !isProcessing && inputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if ((e.key === "Enter" || e.key === " ") && !isProcessing) {
              inputRef.current?.click();
            }
          }}
          className={`flex h-full min-h-[180px] cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed p-6 text-center transition-colors ${
            isDragging
              ? "border-slate-900 bg-slate-100"
              : "border-slate-300 bg-white hover:border-slate-400"
          } ${isProcessing ? "cursor-not-allowed opacity-60" : ""}`}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".jpg,.jpeg,.png,.webp,.pdf"
            className="hidden"
            disabled={isProcessing}
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) validateAndSubmit(file);
              e.target.value = "";
            }}
          />
          {isProcessing && activeSampleId === null ? (
            <Loader2 className="mb-3 h-7 w-7 animate-spin text-slate-700" />
          ) : (
            <FileUp className="mb-3 h-7 w-7 text-slate-600" />
          )}
          <p className="text-sm font-semibold text-slate-900">
            {isProcessing && activeSampleId === null
              ? "Memproses dokumen secara lokal..."
              : "Drop dokumen di sini atau klik untuk unggah"}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            JPEG, PNG, WEBP, atau PDF (halaman 1) &middot; Maks. 5 MB &middot; Zero-Retention
          </p>
        </div>
      </div>

      <div className="rounded-lg border border-slate-200 bg-white p-4 lg:col-span-7">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-xs font-semibold tracking-wider text-slate-500 uppercase">
            3 Synthetic Demo Samples (2-Minute Verification)
          </h2>
          <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600">
            100% Data Fiktif
          </span>
        </div>

        <div className="grid gap-2.5 sm:grid-cols-3">
          {samples.map((sample) => {
            const runningThis = isProcessing && activeSampleId === sample.id;
            const isAuto = sample.expected_outcome === "AUTO_APPROVED";
            return (
              <button
                key={sample.id}
                type="button"
                disabled={isProcessing}
                onClick={() => {
                  setLocalError(null);
                  onRunSample(sample.id);
                }}
                className="flex flex-col justify-between rounded-md border border-slate-200 bg-slate-50/70 p-3 text-left transition hover:border-slate-400 hover:bg-white disabled:cursor-not-allowed disabled:opacity-60"
              >
                <div>
                  <div className="mb-1.5 flex items-center justify-between gap-1">
                    <span
                      className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                        isAuto
                          ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200"
                          : "bg-amber-50 text-amber-800 ring-1 ring-amber-200"
                      }`}
                    >
                      {sample.expected_outcome}
                    </span>
                    {runningThis ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-slate-700" />
                    ) : (
                      <Play className="h-3.5 w-3.5 text-slate-500" />
                    )}
                  </div>
                  <p className="text-xs font-semibold text-slate-900">
                    {sample.label}
                  </p>
                  <p className="mt-1 text-[11px] leading-relaxed text-slate-600">
                    {sample.description}
                  </p>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {displayError && (
        <div className="flex items-center gap-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800 lg:col-span-12">
          <ShieldAlert className="h-4 w-4 shrink-0 text-red-600" />
          <span>{displayError}</span>
        </div>
      )}
    </section>
  );
}
