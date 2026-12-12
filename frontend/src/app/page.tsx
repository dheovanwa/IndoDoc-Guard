"use client";

import { useCallback, useEffect, useState } from "react";
import { FileSearch, Inbox, Shield } from "lucide-react";

import { RedactedPreview } from "@/components/RedactedPreview";
import { ReviewQueueTab } from "@/components/ReviewQueueTab";
import { UploadPanel } from "@/components/UploadPanel";
import { ValidationPanel } from "@/components/ValidationPanel";
import {
  ApiError,
  type DocumentJob,
  type HealthResponse,
  type SampleItem,
  extractFile,
  extractSample,
  fetchHealth,
  fetchReviewQueue,
  listSamples,
} from "@/lib/api";

type ActiveTab = "extract" | "review";

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("extract");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [samples, setSamples] = useState<SampleItem[]>([]);
  const [currentJob, setCurrentJob] = useState<DocumentJob | null>(null);
  const [isProcessing, setIsProcessing] = useState<boolean>(false);
  const [activeSampleId, setActiveSampleId] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [needsReviewCount, setNeedsReviewCount] = useState<number>(0);
  const [reviewTargetJobId, setReviewTargetJobId] = useState<string | null>(
    null,
  );

  const refreshCounts = useCallback(async () => {
    try {
      const queue = await fetchReviewQueue("NEEDS_REVIEW");
      setNeedsReviewCount(queue.length);
    } catch {
      // ignore initial count errors when backend is starting
    }
  }, []);

  useEffect(() => {
    void (async () => {
      try {
        const [h, s] = await Promise.all([fetchHealth(), listSamples()]);
        setHealth(h);
        setSamples(s);
      } catch {
        setHealth(null);
      }
      await refreshCounts();
    })();
  }, [refreshCounts]);

  async function handleUploadFile(file: File): Promise<void> {
    setIsProcessing(true);
    setActiveSampleId(null);
    setErrorMessage(null);
    try {
      const job = await extractFile(file);
      setCurrentJob(job);
      await refreshCounts();
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError ? err.message : "Gagal memproses dokumen.",
      );
    } finally {
      setIsProcessing(false);
    }
  }

  async function handleRunSample(sampleId: string): Promise<void> {
    setIsProcessing(true);
    setActiveSampleId(sampleId);
    setErrorMessage(null);
    try {
      const job = await extractSample(sampleId);
      setCurrentJob(job);
      await refreshCounts();
    } catch (err) {
      setErrorMessage(
        err instanceof ApiError
          ? err.message
          : "Gagal menjalankan sampel sintetis.",
      );
    } finally {
      setIsProcessing(false);
      setActiveSampleId(null);
    }
  }

  function handleOpenInReviewQueue(jobId: string): void {
    setReviewTargetJobId(jobId);
    setActiveTab("review");
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-slate-900 text-white">
              <Shield className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-sm font-bold tracking-tight text-slate-900">
                IndoDoc-Guard
              </h1>
              <p className="text-[11px] text-slate-500">
                UU PDP Local PII Redaction &amp; Deterministic Financial Guardrail
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="hidden items-center gap-2 rounded-full border border-slate-200 bg-slate-50 px-3 py-1 font-mono text-[11px] sm:flex">
              <span
                className={`h-2 w-2 rounded-full ${
                  health?.status === "ok" ? "bg-emerald-500" : "bg-red-500"
                }`}
              />
              <span className="text-slate-700">
                DB: {health?.database ?? "offline"} &middot; OCR:{" "}
                {health?.ocr_ready ? "ready" : "wait"}
              </span>
            </div>

            <nav className="flex rounded-md border border-slate-200 bg-slate-100 p-0.5">
              <button
                type="button"
                onClick={() => setActiveTab("extract")}
                className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-semibold transition ${
                  activeTab === "extract"
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <FileSearch className="h-3.5 w-3.5" />
                Document Extraction
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("review")}
                className={`inline-flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-semibold transition ${
                  activeTab === "review"
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                <Inbox className="h-3.5 w-3.5" />
                Human Review Queue
                <span className="rounded-full bg-amber-100 px-1.5 py-0.2 font-mono text-[10px] font-bold text-amber-900">
                  {needsReviewCount}
                </span>
              </button>
            </nav>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        {activeTab === "extract" ? (
          <div className="space-y-6">
            <UploadPanel
              samples={samples}
              isProcessing={isProcessing}
              activeSampleId={activeSampleId}
              errorMessage={errorMessage}
              onUploadFile={(f) => void handleUploadFile(f)}
              onRunSample={(id) => void handleRunSample(id)}
            />

            {currentJob && (
              <div className="grid gap-4 lg:grid-cols-2">
                <RedactedPreview job={currentJob} />
                <ValidationPanel
                  job={currentJob}
                  onOpenInReviewQueue={handleOpenInReviewQueue}
                />
              </div>
            )}
          </div>
        ) : (
          <ReviewQueueTab
            initialSelectedJobId={reviewTargetJobId}
            onQueueCountChange={setNeedsReviewCount}
          />
        )}
      </main>
    </div>
  );
}
