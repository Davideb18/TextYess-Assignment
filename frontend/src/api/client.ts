import type {
  DesignSystem,
  EmailDocument,
  HealthStatus,
  RenderVerificationResult,
  SessionStateResponse,
  SessionSummary,
} from "../types/models";

async function jsonRequest<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, init);
  if (!resp.ok) {
    let msg = `Request failed (${resp.status})`;
    try {
      const data = (await resp.json()) as { detail?: string };
      if (data?.detail) msg = data.detail;
    } catch {
      // keep status error
    }
    throw new Error(msg);
  }
  return (await resp.json()) as T;
}

export function getHealth(): Promise<HealthStatus> {
  return jsonRequest<HealthStatus>("/api/health");
}

export function listBrands(): Promise<DesignSystem[]> {
  return jsonRequest<DesignSystem[]>("/api/brands");
}

export function getBrand(brandId: string): Promise<DesignSystem> {
  return jsonRequest<DesignSystem>(`/api/brands/${encodeURIComponent(brandId)}`);
}

export function updateBrand(
  brandId: string,
  patch: Partial<DesignSystem>
): Promise<DesignSystem> {
  return jsonRequest<DesignSystem>(`/api/brands/${encodeURIComponent(brandId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
}

export function deleteBrand(brandId: string): Promise<{ deleted: boolean }> {
  return jsonRequest<{ deleted: boolean }>(
    `/api/brands/${encodeURIComponent(brandId)}`,
    { method: "DELETE" }
  );
}

export function deleteBrandPreference(
  brandId: string,
  prefId: string
): Promise<DesignSystem> {
  return jsonRequest<DesignSystem>(
    `/api/brands/${encodeURIComponent(brandId)}/preferences/${encodeURIComponent(prefId)}`,
    { method: "DELETE" }
  );
}

export function listBrandSessions(brandId: string): Promise<SessionSummary[]> {
  return jsonRequest<SessionSummary[]>(
    `/api/brands/${encodeURIComponent(brandId)}/sessions`
  );
}

export function createSession(
  brandId: string,
  title = "New Email Campaign"
): Promise<SessionSummary> {
  return jsonRequest<SessionSummary>("/api/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ brand_id: brandId, title }),
  });
}

export function getSessionState(
  sessionId: string,
  version?: number
): Promise<SessionStateResponse> {
  const qs = version ? `?version=${version}` : "";
  return jsonRequest<SessionStateResponse>(
    `/api/sessions/${encodeURIComponent(sessionId)}${qs}`
  );
}

export function getEmailVersion(
  sessionId: string,
  version: number
): Promise<EmailDocument> {
  return jsonRequest<EmailDocument>(
    `/api/sessions/${encodeURIComponent(sessionId)}/versions/${version}`
  );
}

export function verifySessionEmail(
  sessionId: string,
  version?: number,
  includeVisualAudit = true
): Promise<RenderVerificationResult> {
  const params = new URLSearchParams();
  if (version !== undefined) params.set("version", String(version));
  params.set("include_visual_audit", String(includeVisualAudit));
  return jsonRequest<RenderVerificationResult>(
    `/api/sessions/${encodeURIComponent(sessionId)}/verify?${params.toString()}`,
    { method: "POST" }
  );
}

export function getExportHtmlUrl(sessionId: string, version?: number): string {
  const qs = version ? `?version=${version}` : "";
  return `/api/sessions/${encodeURIComponent(sessionId)}/export${qs}`;
}

export type SseHandler = (eventName: string, data: Record<string, unknown>) => void;

export async function consumeSseStream(
  url: string,
  init: RequestInit,
  onEvent: SseHandler
): Promise<void> {
  const resp = await fetch(url, init);
  if (!resp.ok) {
    let msg = `Stream request failed (${resp.status})`;
    try {
      const err = (await resp.json()) as { detail?: string };
      if (err?.detail) msg = err.detail;
    } catch {
      // fallback
    }
    throw new Error(msg);
  }

  const reader = resp.body?.getReader();
  if (!reader) {
    throw new Error("Streaming response body is unavailable.");
  }

  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const flushFrame = (rawFrame: string) => {
    const trimmed = rawFrame.trim();
    if (!trimmed) return;
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of trimmed.split(/\r?\n/)) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;
    const rawData = dataLines.join("\n");
    try {
      const parsed = JSON.parse(rawData) as Record<string, unknown>;
      onEvent(eventName, parsed);
    } catch {
      onEvent(eventName, { raw: rawData });
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sepIdx = buffer.indexOf("\n\n");
    while (sepIdx !== -1) {
      const frame = buffer.slice(0, sepIdx);
      buffer = buffer.slice(sepIdx + 2);
      flushFrame(frame);
      sepIdx = buffer.indexOf("\n\n");
    }
  }
  if (buffer.trim()) {
    flushFrame(buffer);
  }
}

export async function extractBrandStream(
  websiteUrl: string,
  files: File[],
  onEvent: SseHandler,
  signal?: AbortSignal
): Promise<void> {
  const form = new FormData();
  form.append("website_url", websiteUrl);
  for (const f of files) {
    form.append("files", f);
  }
  await consumeSseStream(
    "/api/brands/extract",
    { method: "POST", body: form, signal },
    onEvent
  );
}

export async function streamStudioMessage(
  sessionId: string,
  message: string,
  model: string | undefined,
  onEvent: SseHandler,
  signal?: AbortSignal,
  targetBlockIds?: string[],
  baseVersion?: number | null
): Promise<void> {
  await consumeSseStream(
    `/api/sessions/${encodeURIComponent(sessionId)}/messages`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message,
        model,
        target_block_ids: targetBlockIds && targetBlockIds.length > 0 ? targetBlockIds : null,
        base_version: baseVersion ?? null,
      }),
      signal,
    },
    onEvent
  );
}
