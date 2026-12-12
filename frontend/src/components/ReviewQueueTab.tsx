"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, Loader2, RefreshCw, X } from "lucide-react";

import {
  ApiError,
  type DocumentJob,
  type QueueFilterStatus,
  fetchReviewJob,
  fetchReviewQueue,
  submitReviewAction,
} from "@/lib/api";

const FILTER_OPTIONS: QueueFilterStatus[] = [
  "NEEDS_REVIEW",
  "AUTO_APPROVED",
  "HUMAN_APPROVED",
  "HUMAN_REJECTED",
  "ALL",
];

interface ReviewQueueTabProps {
  initialSelectedJobId: string | null;
  onQueueCountChange: (needsReviewCount: number) => void;
}

export function ReviewQueueTab({
  initialSelectedJobId,
  onQueueCountChange,
}: ReviewQueueTabProps) {
  const [filter, setFilter] = useState<QueueFilterStatus>("NEEDS_REVIEW");
  const [jobs, setJobs] = useState<DocumentJob[]>([]);
  const [selectedJob, setSelectedJob] = useState<DocumentJob | null>(null);
  const [jsonDraft, setJsonDraft] = useState<string>("{}");
  const [notes, setNotes] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const selectJob = useCallback((job: DocumentJob) => {
    setSelectedJob(job);
    const initialJson = job.reviewed_json ?? job.extracted_json;
    setJsonDraft(JSON.stringify(initialJson, null, 2));
    setNotes(job.reviewer_notes ?? "");
    setError(null);
  }, []);

  const loadQueue = useCallback(
    async (activeFilter: QueueFilterStatus, targetId?: string | null) => {
      setLoading(true);
      setError(null);
      try {
        const list = await fetchReviewQueue(activeFilter);
        setJobs(list);
        if (activeFilter === "NEEDS_REVIEW") {
          onQueueCountChange(list.length);
        } else {
          const pending = await fetchReviewQueue("NEEDS_REVIEW");
          onQueueCountChange(pending.length);
        }

        if (targetId) {
          const detail = await fetchReviewJob(targetId);
          selectJob(detail);
        } else if (list[0]) {
          selectJob(list[0]);
        } else {
          setSelectedJob(null);
        }
      } catch (err) {
        setError(
          err instanceof ApiError ? err.message : "Gagal memuat review queue.",
        );
      } finally {
        setLoading(false);
      }
    },
    [onQueueCountChange, selectJob],
  );

  useEffect(() => {
    void loadQueue(filter, initialSelectedJobId);
  }, [filter, initialSelectedJobId, loadQueue]);

  async function handleAction(action: "APPROVE" | "REJECT"): Promise<void> {
    if (!selectedJob) return;
    let parsedJson: Record<string, unknown>;
    try {
      const candidate = JSON.parse(jsonDraft) as unknown;
      if (
        typeof candidate !== "object" ||
        candidate === null ||
        Array.isArray(candidate)
      ) {
        setError("JSON harus berupa objek key-value yang valid.");
        return;
      }
      parsedJson = candidate as Record<string, unknown>;
    } catch {
      setError("Sintaks JSON tidak valid. Periksa koma atau tanda kutip.");
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      await submitReviewAction(selectedJob.id, {
        action,
        reviewed_json: parsedJson,
        reviewer_notes: notes.trim() || null,
      });
      await loadQueue(filter);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Gagal menyimpan review.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-4 py-3">
        <div className="flex flex-wrap gap-1.5">
          {FILTER_OPTIONS.map((statusOpt) => (
            <button
              key={statusOpt}
              type="button"
              onClick={() => setFilter(statusOpt)}
              className={`rounded-md px-2.5 py-1 font-mono text-xs font-medium transition ${
                filter === statusOpt
                  ? "bg-slate-900 text-white"
                  : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              {statusOpt}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={() => void loadQueue(filter)}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
          {error}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-12">
        <div className="rounded-lg border border-slate-200 bg-white lg:col-span-4">
          <div className="border-b border-slate-200 px-4 py-2.5 text-xs font-semibold tracking-wider text-slate-500 uppercase">
            Jobs ({jobs.length})
          </div>
          <div className="max-h-[600px] divide-y divide-slate-100 overflow-auto">
            {jobs.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">
                Tidak ada dokumen pada status {filter}.
              </div>
            ) : (
              jobs.map((job) => {
                const isSelected = selectedJob?.id === job.id;
                return (
                  <button
                    key={job.id}
                    type="button"
                    onClick={() => selectJob(job)}
                    className={`w-full px-4 py-3 text-left transition ${
                      isSelected ? "bg-slate-100" : "hover:bg-slate-50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-slate-900">
                        {job.doc_type}
                      </span>
                      <span className="rounded bg-slate-200/80 px-1.5 py-0.5 font-mono text-[10px] text-slate-700">
                        {job.status}
                      </span>
                    </div>
                    <div className="mt-1 truncate font-mono text-[11px] text-slate-500">
                      {job.id}
                    </div>
                    <div className="mt-1 text-[11px] text-slate-600">
                      OCR {(job.ocr_mean_confidence * 100).toFixed(0)}% &middot;{" "}
                      {job.triage_reasons.length} reason(s)
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        <div className="rounded-lg border border-slate-200 bg-white lg:col-span-8">
          {!selectedJob ? (
            <div className="flex h-64 items-center justify-center text-xs text-slate-500">
              Pilih dokumen di sebelah kiri untuk meninjau konteks ter-redaksi.
            </div>
          ) : (
            <div className="space-y-4 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                <div>
                  <div className="font-mono text-xs font-semibold text-slate-900">
                    {selectedJob.doc_type} &middot; {selectedJob.status}
                  </div>
                  <div className="font-mono text-[11px] text-slate-500">
                    Job ID: {selectedJob.id}
                  </div>
                </div>
                <span className="rounded bg-emerald-50 px-2 py-0.5 font-mono text-[11px] text-emerald-800 ring-1 ring-emerald-200">
                  Zero Raw Image Stored
                </span>
              </div>

              {selectedJob.triage_reasons.length > 0 && (
                <div className="rounded border border-amber-200 bg-amber-50 p-3">
                  <div className="text-xs font-semibold text-amber-900">
                    Triage Reasons
                  </div>
                  <ul className="mt-1 list-disc pl-5 font-mono text-[11px] text-amber-900">
                    {selectedJob.triage_reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div>
                <div className="mb-1.5 text-[11px] font-semibold tracking-wider text-slate-500 uppercase">
                  Redacted OCR Lines (Per-Line Confidence)
                </div>
                <div className="max-h-52 overflow-auto rounded border border-slate-200 bg-slate-50 font-mono text-xs">
                  {selectedJob.redacted_ocr_lines.map((line) => (
                    <div
                      key={line.line_no}
                      className="flex items-start justify-between gap-3 border-b border-slate-200/60 px-3 py-1.5 last:border-b-0"
                    >
                      <div className="min-w-0 text-slate-800">
                        <span className="mr-2 text-slate-400">
                          {String(line.line_no).padStart(2, "0")}
                        </span>
                        {line.text}
                      </div>
                      <span
                        className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] ${
                          line.confidence < 0.75
                            ? "bg-amber-100 text-amber-900"
                            : "bg-slate-200 text-slate-700"
                        }`}
                      >
                        {(line.confidence * 100).toFixed(0)}%
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <label
                  htmlFor="json-editor"
                  className="mb-1.5 block text-[11px] font-semibold tracking-wider text-slate-500 uppercase"
                >
                  Reviewed JSON
                </label>
                <textarea
                  id="json-editor"
                  rows={10}
                  value={jsonDraft}
                  onChange={(e) => setJsonDraft(e.target.value)}
                  className="w-full rounded-md border border-slate-300 bg-slate-900 p-3 font-mono text-xs text-slate-100 focus:border-slate-500 focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="reviewer-notes"
                  className="mb-1.5 block text-[11px] font-semibold tracking-wider text-slate-500 uppercase"
                >
                  Reviewer Notes
                </label>
                <input
                  id="reviewer-notes"
                  type="text"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Catatan koreksi atau alasan penolakan (tanpa raw PII)..."
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-xs text-slate-900 focus:border-slate-500 focus:outline-none"
                />
              </div>

              <div className="flex flex-wrap justify-end gap-2 pt-1">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => void handleAction("REJECT")}
                  className="inline-flex items-center gap-1.5 rounded-md border border-red-300 bg-red-50 px-4 py-2 text-xs font-semibold text-red-800 hover:bg-red-100 disabled:opacity-60"
                >
                  {submitting ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <X className="h-3.5 w-3.5" />
                  )}
                  Reject
                </button>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => void handleAction("APPROVE")}
                  className="inline-flex items-center gap-1.5 rounded-md bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
                >
                  {submitting ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Check className="h-3.5 w-3.5" />
                  )}
                  Approve
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
