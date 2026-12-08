import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Code2,
  Copy,
  Download,
  ExternalLink,
  Eye,
  Loader2,
  Monitor,
  Plus,
  ShieldCheck,
  Smartphone,
  Sparkles,
  X,
} from "lucide-react";
import { getExportHtmlUrl } from "../../api/client";
import type {
  DesignSystem,
  EmailBlock,
  EmailEnvelope,
  QAReport,
  RenderVerificationResult,
} from "../../types/models";
import { ReasoningCard, type ReasoningSelection } from "./ReasoningCard";

interface EmailPreviewPaneProps {
  sessionId: string;
  brand: DesignSystem;
  envelope: EmailEnvelope | null;
  blocks: EmailBlock[];
  compiledHtml: string;
  qaReport: QAReport | null;
  activeBlock: { blockId: string; label: string } | null;
  recentlyUpdatedBlockIds: string[];
  envelopePulsing: boolean;
  isStreaming: boolean;
  versions: number[];
  selectedVersion: number | null;
  onSelectVersion: (version: number) => void;
  verification: RenderVerificationResult | null;
  verifying: boolean;
  verifyError: string | null;
  onVerifyRender: () => void;
  onDismissVerification: () => void;
  onApplyFixPrompt: (prompt: string) => void;
  onEditInChat: (target: { blockId: string; label: string }) => void;
}

const OVERLAY_STYLE = `
  .email-block-cell {
    position: relative;
    transition: outline-color 0.2s ease, background-color 0.2s ease;
    cursor: pointer;
  }
  body.inspect-mode .email-block-cell {
    outline: 1px dashed rgba(99, 102, 241, 0.45);
    outline-offset: -1px;
  }
  .email-block-cell:hover {
    outline: 2px solid rgba(79, 70, 229, 0.7) !important;
    outline-offset: -2px;
  }
  .email-block-cell.studio-selected {
    outline: 2px solid #4f46e5 !important;
    outline-offset: -2px;
  }
  .email-block-cell.studio-updating {
    outline: 2px solid #4f46e5 !important;
    outline-offset: -2px;
    opacity: 0.72;
  }
  .email-block-cell.studio-just-updated {
    outline: 2px solid #10b981 !important;
    outline-offset: -2px;
  }
`;

export function EmailPreviewPane({
  sessionId,
  brand,
  envelope,
  blocks,
  compiledHtml,
  qaReport,
  activeBlock,
  recentlyUpdatedBlockIds,
  envelopePulsing,
  isStreaming,
  versions,
  selectedVersion,
  onSelectVersion,
  verification,
  verifying,
  verifyError,
  onVerifyRender,
  onDismissVerification,
  onApplyFixPrompt,
  onEditInChat,
}: EmailPreviewPaneProps) {
  const [viewMode, setViewMode] = useState<"desktop" | "mobile" | "html">("desktop");
  const [inspectMode, setInspectMode] = useState(true);
  const [selection, setSelection] = useState<ReasoningSelection>(null);
  const [copied, setCopied] = useState(false);
  const [showQaDetails, setShowQaDetails] = useState(false);
  const [showVerifyShot, setShowVerifyShot] = useState(false);
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const reasoningContainerRef = useRef<HTMLDivElement | null>(null);
  const iframeInitializedRef = useRef(false);
  const compiledHtmlRef = useRef(compiledHtml);
  compiledHtmlRef.current = compiledHtml;
  const inspectModeRef = useRef(inspectMode);
  inspectModeRef.current = inspectMode;

  const iframeClickHandlerRef = useRef<(ev: Event) => void>(() => {});
  iframeClickHandlerRef.current = (ev: Event) => {
    const mouseEv = ev as MouseEvent;
    // NOTE: Do NOT use `ev.target instanceof Element` across an iframe boundary —
    // `Element` here belongs to the parent window realm and evaluates to false!
    const rawNode = ev.target as Node | null;
    const el: Element | null =
      rawNode?.nodeType === 1
        ? (rawNode as Element)
        : rawNode?.parentElement ||
          (rawNode?.parentNode && rawNode.parentNode.nodeType === 1
            ? (rawNode.parentNode as Element)
            : null);
    const anchor = el?.closest?.("a") as HTMLAnchorElement | null;
    const rawHref = (anchor?.getAttribute("href") || "").trim();
    const cell = el?.closest?.("[data-block-id]") as HTMLElement | null;
    const blockId = cell?.getAttribute("data-block-id") || "";

    // Placeholder hash anchors (e.g. #unsubscribe) should never pop open a duplicate SPA tab
    if (anchor && rawHref.startsWith("#")) {
      ev.preventDefault();
      ev.stopPropagation();
      if (blockId) {
        setSelection({ kind: "block", blockId });
      }
      return;
    }

    // In Test Links mode (inspectMode=false) or Cmd/Ctrl+click, let real links open in a new tab
    if (anchor && anchor.href && (!inspectModeRef.current || mouseEv.metaKey || mouseEv.ctrlKey)) {
      if (blockId) {
        setSelection({ kind: "block", blockId });
      }
      return;
    }

    if (blockId) {
      ev.preventDefault();
      ev.stopPropagation();
      setSelection({ kind: "block", blockId });
    }
  };
  const stableIframeClickListenerRef = useRef<EventListener>((ev: Event) => {
    iframeClickHandlerRef.current(ev);
  });

  useEffect(() => {
    iframeInitializedRef.current = false;
    setSelection(null);
  }, [sessionId, brand.brand_id]);

  useEffect(() => {
    if (selection?.kind === "block") {
      requestAnimationFrame(() => {
        reasoningContainerRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });
    }
  }, [selection]);

  const syncIframeHeight = (doc: Document) => {
    const iframe = iframeRef.current;
    if (!iframe) return;
    const h = Math.max(480, (doc.body?.scrollHeight || 480) + 28);
    iframe.style.height = `${h}px`;
  };

  const bindOverlayAndListeners = (targetDoc: Document) => {
    if (!targetDoc.getElementById("__studio_overlay_css")) {
      const st = targetDoc.createElement("style");
      st.id = "__studio_overlay_css";
      st.textContent = OVERLAY_STYLE;
      targetDoc.head?.appendChild(st);
    }
    targetDoc.body?.classList.toggle("inspect-mode", inspectModeRef.current);

    // Always re-attach using a single stable listener ref (idempotent; immune to doc.open/about:blank resets)
    const listener = stableIframeClickListenerRef.current;
    targetDoc.removeEventListener("click", listener, true);
    targetDoc.addEventListener("click", listener, true);
  };

  // Incrementally patch iframe DOM per [data-block-id] so streaming & edits NEVER flash white
  useEffect(() => {
    if (viewMode === "html") {
      iframeInitializedRef.current = false;
      return;
    }
    const iframe = iframeRef.current;
    if (!iframe) return;
    const doc = iframe.contentDocument;
    if (!doc) return;

    if (!compiledHtml) {
      iframeInitializedRef.current = false;
      return;
    }

    const existingContainer = doc.querySelector("table.email-container > tbody, table.email-container");
    if (!iframeInitializedRef.current || !existingContainer) {
      doc.open();
      doc.write(compiledHtml);
      doc.close();
      iframeInitializedRef.current = true;
      bindOverlayAndListeners(doc);
      requestAnimationFrame(() => syncIframeHeight(doc));
      setTimeout(() => syncIframeHeight(doc), 350);
      return;
    }

    // Surgical block-by-block DOM morph inside existing iframe
    const parsed = new DOMParser().parseFromString(compiledHtml, "text/html");
    const newCells = Array.from(parsed.querySelectorAll("td[data-block-id]"));
    const liveContainer =
      doc.querySelector("table.email-container > tbody") ||
      doc.querySelector("table.email-container");

    if (!liveContainer) return;

    // Remove temporary skeleton row if present
    liveContainer.querySelectorAll("tr[data-skeleton-row]").forEach((n) => n.remove());

    const liveRowsById = new Map<string, HTMLTableRowElement>();
    liveContainer.querySelectorAll("td[data-block-id]").forEach((td) => {
      const id = td.getAttribute("data-block-id");
      const tr = td.closest("tr");
      if (id && tr) liveRowsById.set(id, tr);
    });

    const wantedIds = new Set<string>();
    newCells.forEach((newTd, idx) => {
      const id = newTd.getAttribute("data-block-id") || "";
      wantedIds.add(id);
      const existingRow = liveRowsById.get(id);
      if (existingRow) {
        const liveTd = existingRow.querySelector("td[data-block-id]");
        if (liveTd) {
          if (liveTd.innerHTML !== newTd.innerHTML) {
            liveTd.innerHTML = newTd.innerHTML;
          }
          const nextLabel = newTd.getAttribute("data-block-label");
          if (nextLabel && liveTd.getAttribute("data-block-label") !== nextLabel) {
            liveTd.setAttribute("data-block-label", nextLabel);
          }
        }
        // Keep ordering aligned
        const currentAtIdx = liveContainer.children[idx];
        if (currentAtIdx !== existingRow) {
          liveContainer.insertBefore(existingRow, currentAtIdx || null);
        }
      } else {
        const importedTr = doc.importNode(newTd.closest("tr")!, true);
        const currentAtIdx = liveContainer.children[idx];
        liveContainer.insertBefore(importedTr, currentAtIdx || null);
      }
    });

    // Remove deleted blocks
    liveRowsById.forEach((tr, id) => {
      if (!wantedIds.has(id)) tr.remove();
    });

    bindOverlayAndListeners(doc);
    requestAnimationFrame(() => syncIframeHeight(doc));
    setTimeout(() => syncIframeHeight(doc), 300);
  }, [compiledHtml, viewMode]);

  // Apply live visual highlights (active streaming block, selected block, recently updated block)
  useEffect(() => {
    if (viewMode === "html") return;
    const doc = iframeRef.current?.contentDocument;
    if (!doc || !doc.body) return;

    doc.body.classList.toggle("inspect-mode", inspectMode);

    const liveContainer =
      doc.querySelector("table.email-container > tbody") ||
      doc.querySelector("table.email-container");

    if (liveContainer) {
      liveContainer.querySelectorAll("tr[data-skeleton-row]").forEach((n) => n.remove());
    }

    let matchedActive = false;
    doc.querySelectorAll("td[data-block-id]").forEach((td) => {
      const id = td.getAttribute("data-block-id") || "";
      const isSelected = selection?.kind === "block" && selection.blockId === id;
      const isActive = Boolean(activeBlock && activeBlock.blockId === id);
      const isJustUpdated = recentlyUpdatedBlockIds.includes(id);

      td.classList.toggle("studio-selected", isSelected);
      td.classList.toggle("studio-updating", isActive);
      td.classList.toggle("studio-just-updated", !isActive && isJustUpdated);

      if (isActive) {
        matchedActive = true;
        td.scrollIntoView({ behavior: "smooth", block: "nearest" });
      }
    });

    // If streaming a brand-new section not yet committed, append a clean inline skeleton card
    if (activeBlock && !matchedActive && liveContainer) {
      const tr = doc.createElement("tr");
      tr.setAttribute("data-skeleton-row", "1");
      const td = doc.createElement("td");
      td.style.cssText = `padding:24px;background:${brand.palette.surface.hex};color:${brand.palette.text_muted.hex};font-family:-apple-system,sans-serif;font-size:13px;border:1px dashed ${brand.palette.primary.hex};text-align:center;`;
      td.textContent = `Building ${activeBlock.label}...`;
      tr.appendChild(td);
      liveContainer.appendChild(tr);
      syncIframeHeight(doc);
    }
  }, [activeBlock, selection, recentlyUpdatedBlockIds, inspectMode, viewMode, brand.palette]);

  const handleCopyHtml = async () => {
    if (!compiledHtml) return;
    await navigator.clipboard.writeText(compiledHtml);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden bg-slate-100/70">
      {/* Top Preview Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-white px-4 py-2.5">
        <div className="flex items-center gap-1.5">
          <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setViewMode("desktop")}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium transition ${
                viewMode === "desktop"
                  ? "bg-white text-slate-900 shadow-2xs"
                  : "text-slate-500 hover:text-slate-800"
              }`}
            >
              <Monitor className="h-3.5 w-3.5" /> 600px
            </button>
            <button
              type="button"
              onClick={() => setViewMode("mobile")}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium transition ${
                viewMode === "mobile"
                  ? "bg-white text-slate-900 shadow-2xs"
                  : "text-slate-500 hover:text-slate-800"
              }`}
            >
              <Smartphone className="h-3.5 w-3.5" /> 375px
            </button>
            <button
              type="button"
              onClick={() => setViewMode("html")}
              className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium transition ${
                viewMode === "html"
                  ? "bg-white text-slate-900 shadow-2xs"
                  : "text-slate-500 hover:text-slate-800"
              }`}
            >
              <Code2 className="h-3.5 w-3.5" /> HTML
            </button>
          </div>

          {versions.length > 0 && (
            <select
              value={selectedVersion ?? versions[versions.length - 1]}
              onChange={(e) => onSelectVersion(Number(e.target.value))}
              disabled={isStreaming}
              className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs font-medium text-slate-700 focus:border-indigo-400 focus:outline-none"
              title="Email version history"
            >
              {versions.map((v) => (
                <option key={v} value={v}>
                  v{v}
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setInspectMode((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition ${
              inspectMode
                ? "border-indigo-300 bg-indigo-50 text-indigo-700"
                : "border-emerald-300 bg-emerald-50 text-emerald-800"
            }`}
            title={
              inspectMode
                ? "Clicking any email section opens its Reasoning & Edit card (switch to Test Links to open CTA links)"
                : "Clicking any link or CTA button opens the real URL in a new tab"
            }
          >
            {inspectMode ? (
              <>
                <Eye className="h-3.5 w-3.5" />
                Inspect Sections
              </>
            ) : (
              <>
                <ExternalLink className="h-3.5 w-3.5" />
                Test Links
              </>
            )}
          </button>

          {compiledHtml && (
            <>
              <button
                type="button"
                onClick={onVerifyRender}
                disabled={verifying || isStreaming}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                title="Renders the compiled HTML in real Chromium at 600px desktop and 375px mobile to check layout overflow, broken images, and visual brand alignment"
              >
                {verifying ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-600" />
                ) : (
                  <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
                )}
                {verifying ? "Checking..." : "Verify Render"}
              </button>

              <button
                type="button"
                onClick={handleCopyHtml}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? "Copied" : "Copy"}
              </button>

              <a
                href={getExportHtmlUrl(sessionId, selectedVersion ?? undefined)}
                download
                className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-800"
              >
                <Download className="h-3.5 w-3.5" />
                .html
              </a>
            </>
          )}
        </div>
      </div>

      {/* Inbox Envelope Bar */}
      {envelope && (
        <div
          className={`flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-2.5 transition-colors ${
            envelopePulsing ? "bg-indigo-50" : "bg-white"
          }`}
        >
          <div className="min-w-0 flex-1 space-y-0.5">
            <div className="flex items-center gap-2 text-xs">
              <span className="font-semibold text-slate-400">Subject:</span>
              <span className="truncate font-semibold text-slate-900">{envelope.subject_line}</span>
            </div>
            {envelope.preheader_text && (
              <div className="flex items-center gap-2 text-xs">
                <span className="font-semibold text-slate-400">Preview:</span>
                <span className="truncate text-slate-500">{envelope.preheader_text}</span>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() =>
              setSelection((prev) =>
                prev?.kind === "envelope" ? null : { kind: "envelope" }
              )
            }
            className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition ${
              selection?.kind === "envelope"
                ? "border-indigo-400 bg-indigo-600 text-white"
                : "border-indigo-200 bg-indigo-50 text-indigo-700 hover:bg-indigo-100"
            }`}
          >
            Why this subject?
          </button>
        </div>
      )}

      {/* Subject Reasoning expands immediately below the Subject bar so it is never missed */}
      {selection?.kind === "envelope" && (
        <ReasoningCard
          selection={selection}
          envelope={envelope}
          blocks={blocks}
          onEditInChat={onEditInChat}
          onClose={() => setSelection(null)}
        />
      )}

      {/* Active Streaming Banner & Section Pills */}
      {(activeBlock || blocks.length > 0) && (
        <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-200 bg-slate-50/90 px-4 py-1.5">
          <span className="text-[11px] font-medium text-slate-500">Sections:</span>
          {blocks.map((b) => {
            const isSelected = selection?.kind === "block" && selection.blockId === b.block_id;
            const isUpdating = activeBlock?.blockId === b.block_id;
            const isUpdated = recentlyUpdatedBlockIds.includes(b.block_id);
            return (
              <div
                key={b.block_id}
                className={`inline-flex items-center overflow-hidden rounded-full border text-[11px] font-medium transition ${
                  isUpdating
                    ? "animate-pulse border-indigo-400 bg-indigo-100 text-indigo-800"
                    : isSelected
                      ? "border-indigo-500 bg-indigo-600 text-white"
                      : isUpdated
                        ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                        : "border-slate-200 bg-white text-slate-600 hover:border-indigo-300"
                }`}
              >
                <button
                  type="button"
                  onClick={() =>
                    setSelection(isSelected ? null : { kind: "block", blockId: b.block_id })
                  }
                  className="inline-flex items-center gap-1 px-2 py-0.5"
                >
                  {isUpdating && <Loader2 className="h-2.5 w-2.5 animate-spin" />}
                  {b.label}
                </button>
                <button
                  type="button"
                  onClick={() => onEditInChat({ blockId: b.block_id, label: b.label })}
                  className={`border-l px-1.5 py-0.5 transition ${
                    isSelected
                      ? "border-indigo-400 hover:bg-indigo-700"
                      : "border-slate-200 text-slate-400 hover:bg-indigo-50 hover:text-indigo-700"
                  }`}
                  title={`Attach "${b.label}" to chat edit (supports multiple sections)`}
                >
                  <Plus className="h-2.5 w-2.5" />
                </button>
              </div>
            );
          })}
          {activeBlock && !blocks.some((b) => b.block_id === activeBlock.blockId) && (
            <span className="inline-flex items-center gap-1 rounded-full border border-indigo-300 bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700">
              <Loader2 className="h-2.5 w-2.5 animate-spin" />
              Building {activeBlock.label}...
            </span>
          )}
        </div>
      )}

      {/* Visual Verification Feedback Banner (when run) */}
      {verifyError && (
        <div className="flex items-center justify-between gap-2 border-b border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-800">
          <span>Render verification failed: {verifyError}</span>
          <button type="button" onClick={onDismissVerification} className="text-rose-500 hover:text-rose-800">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {verification && (
        <div className="border-b border-emerald-200 bg-emerald-50/40 px-4 py-2.5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {verification.qa_report.passed ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />
              ) : (
                <AlertTriangle className="h-4 w-4 text-amber-600" />
              )}
              <span className="font-semibold text-slate-900">Chromium Render QA:</span>
              <span className="rounded border border-slate-200 bg-white px-2 py-0.5 font-medium text-slate-700">
                Desktop 600px: {verification.desktop_overflow_px === 0 ? "OK (0px overflow)" : `${verification.desktop_overflow_px}px overflow`}
              </span>
              <span className="rounded border border-slate-200 bg-white px-2 py-0.5 font-medium text-slate-700">
                Mobile 375px: {verification.mobile_overflow_px <= 4 ? "OK" : `${verification.mobile_overflow_px}px overflow`}
              </span>
              <span className="rounded border border-slate-200 bg-white px-2 py-0.5 font-medium text-slate-700">
                Broken images: {verification.broken_image_count}
              </span>
              {verification.visual_audit && (
                <span className="rounded-full bg-indigo-100 px-2 py-0.5 font-semibold text-indigo-800">
                  Visual Brand Fit: {verification.visual_audit.visual_score_1_to_5}/5
                </span>
              )}
            </div>
            <div className="flex items-center gap-1.5">
              {verification.visual_audit?.suggested_fix_prompt && (
                <button
                  type="button"
                  onClick={() => onApplyFixPrompt(verification.visual_audit!.suggested_fix_prompt!)}
                  className="inline-flex items-center gap-1 rounded-md bg-indigo-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-indigo-700"
                >
                  <Sparkles className="h-3 w-3" />
                  Apply Visual Fix
                </button>
              )}
              <button
                type="button"
                onClick={onDismissVerification}
                className="rounded p-0.5 text-slate-400 hover:bg-white hover:text-slate-700"
                title="Close render QA report"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
          <p className="mt-1 text-[11px] text-slate-600">
            Rendered the compiled HTML in real headless Chromium at 600px Desktop and 375px Mobile to check layout overflow, image loading, and visual alignment to the brand Design System.
          </p>
          {verification.visual_audit?.summary && (
            <p className="mt-1 font-medium text-slate-800">{verification.visual_audit.summary}</p>
          )}
          {verification.screenshot_data_uri && (
            <div className="mt-2">
              <button
                type="button"
                onClick={() => setShowVerifyShot((v) => !v)}
                className="text-[11px] font-medium text-indigo-700 hover:underline"
              >
                {showVerifyShot ? "Hide Chromium render capture ▲" : "View Chromium render capture ▼"}
              </button>
              {showVerifyShot && (
                <div className="mt-2 max-h-64 overflow-y-auto rounded-lg border border-slate-200 bg-white p-2">
                  <img
                    src={verification.screenshot_data_uri}
                    alt="Headless Chromium email render capture"
                    className="mx-auto max-w-[340px] rounded border border-slate-200"
                  />
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Main Preview Canvas or Raw HTML */}
      <div className="flex-1 overflow-y-auto p-4">
        {!compiledHtml && !activeBlock ? (
          <div className="flex h-full flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white/70 p-8 text-center">
            <div
              className="mb-3 flex h-12 w-12 items-center justify-center rounded-full border border-slate-200 shadow-2xs"
              style={{
                backgroundColor: brand.palette.background.hex,
                color: brand.palette.primary.hex,
              }}
            >
              <Sparkles className="h-5 w-5" />
            </div>
            <h3 className="text-sm font-semibold text-slate-800">
              {brand.brand_name} Email Canvas
            </h3>
            <p className="mt-1 max-w-sm text-xs leading-relaxed text-slate-500">
              Describe a campaign in the chat on the left. Each section will stream into this canvas
              in real time using {brand.brand_name}&apos;s Design System.
            </p>
          </div>
        ) : viewMode === "html" ? (
          <div className="overflow-hidden rounded-xl border border-slate-200 bg-slate-950">
            <pre className="max-h-[70vh] overflow-auto p-4 font-mono text-xs leading-relaxed text-slate-200">
              {compiledHtml}
            </pre>
          </div>
        ) : (
          <div className="flex justify-center">
            <div
              className={`overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm transition-all duration-200 ${
                viewMode === "mobile" ? "w-[375px]" : "w-full max-w-[660px]"
              }`}
            >
              <iframe
                ref={iframeRef}
                title="Live email preview"
                sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"
                onLoad={() => {
                  const doc = iframeRef.current?.contentDocument;
                  if (!doc) return;
                  if (!doc.querySelector("table.email-container") && compiledHtmlRef.current) {
                    doc.open();
                    doc.write(compiledHtmlRef.current);
                    doc.close();
                    iframeInitializedRef.current = true;
                  }
                  if (doc.querySelector("table.email-container")) {
                    bindOverlayAndListeners(doc);
                    syncIframeHeight(doc);
                  }
                }}
                className="block w-full border-0 bg-white"
                style={{ minHeight: "480px" }}
              />
            </div>
          </div>
        )}
      </div>

      {/* Selected Section Reasoning Drawer */}
      {selection?.kind === "block" && (
        <div
          ref={reasoningContainerRef}
          className="max-h-[45%] shrink-0 overflow-y-auto"
        >
          <ReasoningCard
            selection={selection}
            envelope={envelope}
            blocks={blocks}
            onEditInChat={onEditInChat}
            onClose={() => setSelection(null)}
          />
        </div>
      )}

      {/* Compact Deterministic QA Footer Bar */}
      {qaReport && (
        <div className="border-t border-slate-200 bg-white px-4 py-1.5 text-[11px] text-slate-500">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-3">
              <span>Table HTML {qaReport.email_width_px}px</span>
              <span>Inline CSS: {qaReport.inline_css_applied ? "Yes" : "Fallback"}</span>
              {qaReport.min_contrast_ratio !== null && (
                <span>Min inline contrast: {qaReport.min_contrast_ratio}:1</span>
              )}
              {qaReport.broken_images_replaced > 0 && (
                <span className="text-amber-700">
                  {qaReport.broken_images_replaced} unverified image(s) replaced
                </span>
              )}
            </div>
            {qaReport.issues.length > 0 && (
              <button
                type="button"
                onClick={() => setShowQaDetails((v) => !v)}
                className="font-medium text-amber-700 hover:underline"
              >
                {qaReport.issues.length} QA note{qaReport.issues.length !== 1 ? "s" : ""}{" "}
                {showQaDetails ? "▲" : "▼"}
              </button>
            )}
          </div>
          {showQaDetails && qaReport.issues.length > 0 && (
            <ul className="mt-1.5 space-y-1 border-t border-slate-100 pt-1.5 text-amber-800">
              {qaReport.issues.map((issue, idx) => (
                <li key={idx}>
                  [{issue.code}] {issue.message}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
