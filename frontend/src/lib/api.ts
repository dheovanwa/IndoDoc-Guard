export type DocType =
  | "KTP"
  | "NPWP"
  | "FAKTUR_PAJAK"
  | "VENDOR_INVOICE"
  | "UNKNOWN";

export type JobStatus =
  | "AUTO_APPROVED"
  | "NEEDS_REVIEW"
  | "HUMAN_APPROVED"
  | "HUMAN_REJECTED";

export type QueueFilterStatus = JobStatus | "ALL";

export interface SampleItem {
  id: string;
  label: string;
  description: string;
  expected_outcome: string;
}

export interface RedactedOCRLine {
  line_no: number;
  text: string;
  confidence: number;
}

export interface ValidationResultItem {
  rule_name: string;
  passed: boolean;
  detail: string;
  metadata: Record<string, unknown>;
}

export interface AuditLogItem {
  id: string;
  job_id: string;
  event_type: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface DocumentJob {
  id: string;
  doc_type: DocType;
  status: JobStatus;
  ocr_mean_confidence: number;
  blur_score: number;
  skew_angle: number;
  redacted_text: string;
  redacted_ocr_lines: RedactedOCRLine[];
  pii_entities_detected: Record<string, number>;
  extracted_json: Record<string, unknown>;
  validation_results: ValidationResultItem[];
  triage_reasons: string[];
  reviewed_json: Record<string, unknown> | null;
  reviewer_notes: string | null;
  langfuse_trace_id: string | null;
  processing_ms: number;
  created_at: string;
  reviewed_at: string | null;
  audit_logs: AuditLogItem[];
}

export interface ReviewActionPayload {
  action: "APPROVE" | "REJECT";
  reviewed_json?: Record<string, unknown> | null;
  reviewer_notes?: string | null;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  database: "ok" | "error";
  ocr_ready: boolean;
}

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    cache: "no-store",
  });

  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") {
        message = body.detail;
      }
    } catch {
      // keep fallback HTTP status message
    }
    throw new ApiError(response.status, message);
  }

  return (await response.json()) as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/health");
}

export function listSamples(): Promise<SampleItem[]> {
  return requestJson<SampleItem[]>("/api/v1/documents/samples");
}

export function extractFile(file: File): Promise<DocumentJob> {
  const formData = new FormData();
  formData.append("file", file);
  return requestJson<DocumentJob>("/api/v1/documents/extract", {
    method: "POST",
    body: formData,
  });
}

export function extractSample(sampleId: string): Promise<DocumentJob> {
  return requestJson<DocumentJob>(
    `/api/v1/documents/samples/${encodeURIComponent(sampleId)}/extract`,
    { method: "POST" },
  );
}

export function fetchReviewQueue(
  status: QueueFilterStatus = "NEEDS_REVIEW",
): Promise<DocumentJob[]> {
  return requestJson<DocumentJob[]>(
    `/api/v1/review/queue?status=${encodeURIComponent(status)}`,
  );
}

export function fetchReviewJob(jobId: string): Promise<DocumentJob> {
  return requestJson<DocumentJob>(
    `/api/v1/review/${encodeURIComponent(jobId)}`,
  );
}

export function submitReviewAction(
  jobId: string,
  payload: ReviewActionPayload,
): Promise<DocumentJob> {
  return requestJson<DocumentJob>(
    `/api/v1/review/${encodeURIComponent(jobId)}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}
