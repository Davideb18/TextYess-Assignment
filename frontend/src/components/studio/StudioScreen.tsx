import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Loader2,
  Plus,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  X,
} from "lucide-react";
import {
  createSession,
  deleteBrandPreference,
  getEmailVersion,
  getSessionState,
  listBrandSessions,
  streamStudioMessage,
  verifySessionEmail,
} from "../../api/client";
import type {
  ChatMessage,
  DesignSystem,
  EmailBlock,
  EmailDocument,
  EmailEnvelope,
  LearnedPreference,
  QAReport,
  RenderVerificationResult,
  SessionSummary,
  TurnTrace,
} from "../../types/models";
import { EmailPreviewPane } from "./EmailPreviewPane";

interface StudioScreenProps {
  brand: DesignSystem;
  initialSessionId: string | null;
  onBrandUpdated: (brand: DesignSystem) => void;
  onBackToSetup: () => void;
}

function TracePill({ trace }: { trace: TurnTrace }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-2 rounded-lg border border-slate-200 bg-slate-50 text-[11px] text-slate-600">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between gap-2 px-2.5 py-1.5 text-left hover:bg-slate-100/70"
      >
        <span className="flex items-center gap-1.5 font-medium text-slate-700">
          {open ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
          <span className="rounded bg-slate-200/80 px-1.5 py-0.2 text-[10px] font-semibold uppercase text-slate-700">
            {trace.mode}
          </span>
          {trace.ops_applied.length} ops · {(trace.latency_ms / 1000).toFixed(1)}s · $
          {trace.usage.estimated_cost_usd.toFixed(4)}
          {trace.usage.cached_tokens > 0 && (
            <span className="text-emerald-700">
              · {trace.usage.cached_tokens.toLocaleString()} cached
            </span>
          )}
        </span>
        <span className="text-[10px] text-slate-400">{trace.model}</span>
      </button>

      {open && (
        <div className="space-y-2 border-t border-slate-200 px-2.5 py-2">
          {trace.thought_summary && (
            <div>
              <div className="font-semibold text-slate-700">Agent Reasoning Summary</div>
              <p className="mt-0.5 whitespace-pre-wrap text-slate-600">{trace.thought_summary}</p>
            </div>
          )}
          {trace.ops_applied.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {trace.ops_applied.map((op, i) => (
                <code
                  key={i}
                  className="rounded border border-slate-200 bg-white px-1.5 py-0.5 font-mono text-[10px] text-slate-700"
                >
                  {op}
                </code>
              ))}
            </div>
          )}
          <div className="text-[10px] text-slate-500">
            Tokens: {trace.usage.input_tokens.toLocaleString()} in (
            {trace.usage.cached_tokens.toLocaleString()} cached) /{" "}
            {trace.usage.output_tokens.toLocaleString()} out
            {trace.usage.thought_tokens > 0
              ? ` / ${trace.usage.thought_tokens.toLocaleString()} thought`
              : ""}
          </div>
        </div>
      )}
    </div>
  );
}

export function StudioScreen({
  brand,
  initialSessionId,
  onBrandUpdated,
  onBackToSetup,
}: StudioScreenProps) {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(initialSessionId);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [envelope, setEnvelope] = useState<EmailEnvelope | null>(null);
  const [blocks, setBlocks] = useState<EmailBlock[]>([]);
  const [compiledHtml, setCompiledHtml] = useState("");
  const [qaReport, setQaReport] = useState<QAReport | null>(null);
  const [versions, setVersions] = useState<number[]>([]);
  const [selectedVersion, setSelectedVersion] = useState<number | null>(null);

  const [prompt, setPrompt] = useState("");
  const [selectedModel, setSelectedModel] = useState("auto");
  const [chatTargets, setChatTargets] = useState<Array<{ blockId: string; label: string }>>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamElapsedSec, setStreamElapsedSec] = useState(0);
  const [liveThought, setLiveThought] = useState("");
  const [liveStatus, setLiveStatus] = useState("");
  const [liveCompletedSteps, setLiveCompletedSteps] = useState<string[]>([]);
  const [lastFailedTurn, setLastFailedTurn] = useState<{
    text: string;
    targets: Array<{ blockId: string; label: string }>;
  } | null>(null);
  const [activeBlock, setActiveBlock] = useState<{ blockId: string; label: string } | null>(null);
  const [recentlyUpdatedBlockIds, setRecentlyUpdatedBlockIds] = useState<string[]>([]);
  const [envelopePulsing, setEnvelopePulsing] = useState(false);
  const [liveConflictNotes, setLiveConflictNotes] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  const [verification, setVerification] = useState<RenderVerificationResult | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [verifyError, setVerifyError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const brandRef = useRef<DesignSystem>(brand);
  brandRef.current = brand;

  // Load sessions for the brand
  useEffect(() => {
    let active = true;
    (async () => {
      const list = await listBrandSessions(brand.brand_id);
      if (!active) return;
      if (list.length === 0) {
        const created = await createSession(brand.brand_id, `${brand.brand_name} — Campaign 1`);
        if (!active) return;
        setSessions([created]);
        setSessionId(created.session_id);
      } else {
        setSessions(list);
        const preferred =
          initialSessionId && list.some((s) => s.session_id === initialSessionId)
            ? initialSessionId
            : list[0].session_id;
        setSessionId(preferred);
      }
    })();
    return () => {
      active = false;
    };
  }, [brand.brand_id, brand.brand_name, initialSessionId]);

  // Load selected session state
  useEffect(() => {
    if (!sessionId) return;
    let active = true;
    setChatTargets([]);
    setError(null);
    setVerifyError(null);
    setLastFailedTurn(null);
    setLiveConflictNotes([]);
    (async () => {
      const state = await getSessionState(sessionId);
      if (!active) return;
      setMessages(state.messages);
      setVersions(state.versions);
      setVerification(null);
      if (state.current_document) {
        setEnvelope(state.current_document.envelope);
        setBlocks(state.current_document.blocks);
        setCompiledHtml(state.current_document.compiled_html);
        setQaReport(state.current_document.qa_report);
        setSelectedVersion(state.current_document.version);
      } else {
        setEnvelope(null);
        setBlocks([]);
        setCompiledHtml("");
        setQaReport(null);
        setSelectedVersion(null);
      }
    })();
    return () => {
      active = false;
    };
  }, [sessionId]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, liveThought, liveStatus]);

  useEffect(() => {
    if (!isStreaming) return;
    setStreamElapsedSec(0);
    const id = window.setInterval(() => {
      setStreamElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(id);
  }, [isStreaming]);

  const handleNewCampaign = async () => {
    const created = await createSession(
      brand.brand_id,
      `${brand.brand_name} — Campaign ${sessions.length + 1}`
    );
    setSessions((prev) => [created, ...prev]);
    setSessionId(created.session_id);
  };

  const handleSelectVersion = async (v: number) => {
    if (!sessionId) return;
    const doc = await getEmailVersion(sessionId, v);
    setEnvelope(doc.envelope);
    setBlocks(doc.blocks);
    setCompiledHtml(doc.compiled_html);
    setQaReport(doc.qa_report);
    setSelectedVersion(doc.version);
    setVerification(null);
  };

  const handleSend = async (
    textOverride?: string,
    targetsOverride?: Array<{ blockId: string; label: string }>
  ) => {
    const content = (textOverride ?? prompt).trim();
    if (!content || !sessionId || isStreaming) return;

    const activeTargets = targetsOverride ?? (textOverride ? [] : chatTargets);
    const displayContent =
      activeTargets.length > 0
        ? `[Only ${activeTargets.map((t) => t.label).join(" + ")}] ${content}`
        : content;

    setPrompt("");
    setChatTargets([]);
    setError(null);
    setLastFailedTurn(null);
    setLiveCompletedSteps([]);
    setIsStreaming(true);
    setLiveThought("");
    setLiveStatus(
      activeTargets.length > 0
        ? `Updating ${activeTargets.map((t) => t.label).join(", ")}...`
        : "Connecting to AI..."
    );
    setActiveBlock(null);
    setRecentlyUpdatedBlockIds([]);
    setLiveConflictNotes([]);
    setVerification(null);
    setVerifyError(null);

    const optimisticUserMsg: ChatMessage = {
      id: `temp_${Date.now()}`,
      session_id: sessionId,
      role: "user",
      content: displayContent,
      email_version: null,
      trace: null,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUserMsg]);

    const controller = new AbortController();
    abortRef.current = controller;
    const updatedIdsThisTurn: string[] = [];

    try {
      await streamStudioMessage(
        sessionId,
        displayContent,
        selectedModel,
        (eventName, data) => {
          if (eventName === "turn.started") {
            const mode = String(data.mode || "create");
            setLiveStatus(
              mode === "patch"
                ? "Planning surgical edit..."
                : "Planning on-brand email structure..."
            );
          } else if (eventName === "thought.delta") {
            setLiveThought((prev) => prev + String(data.text || ""));
          } else if (eventName === "agent.status") {
            setLiveStatus(String(data.message || "Working..."));
          } else if (eventName === "envelope.updated") {
            const nextEnv = data.envelope as unknown as EmailEnvelope;
            setEnvelope(nextEnv);
            if (typeof data.compiled_html === "string" && data.compiled_html) {
              setCompiledHtml(data.compiled_html);
            }
            setLiveCompletedSteps((prev) =>
              prev.includes("Subject & Preheader") ? prev : [...prev, "Subject & Preheader"]
            );
            setLiveStatus("Subject ready — building email sections...");
            setEnvelopePulsing(true);
            setTimeout(() => setEnvelopePulsing(false), 1600);
          } else if (eventName === "block.started") {
            const bid = String(data.block_id || "");
            const lbl = String(data.label || bid);
            const mode = String(data.mode || "create");
            setActiveBlock({ blockId: bid, label: lbl });
            setLiveStatus(`${mode === "patch" ? "Updating" : "Building"} ${lbl}...`);
          } else if (eventName === "block.committed") {
            const committedBlock = data.block as unknown as EmailBlock;
            const nextBlocks = data.blocks as unknown as EmailBlock[];
            setBlocks(nextBlocks);
            setCompiledHtml(String(data.compiled_html || ""));
            setQaReport(data.qa_report as unknown as QAReport);
            setActiveBlock(null);
            updatedIdsThisTurn.push(committedBlock.block_id);
            setRecentlyUpdatedBlockIds([...updatedIdsThisTurn]);
            setLiveCompletedSteps((prev) =>
              prev.includes(committedBlock.label) ? prev : [...prev, committedBlock.label]
            );
          } else if (eventName === "block.removed") {
            const nextBlocks = data.blocks as unknown as EmailBlock[];
            setBlocks(nextBlocks);
            setCompiledHtml(String(data.compiled_html || ""));
            setQaReport(data.qa_report as unknown as QAReport);
            setActiveBlock(null);
          } else if (eventName === "brand.conflict_note") {
            setLiveConflictNotes((prev) => [...prev, String(data.note || "")]);
          } else if (eventName === "preference.learned") {
            const pref = data.preference as unknown as LearnedPreference;
            const norm = pref.rule.trim().toLowerCase();
            const latestBrand = brandRef.current;
            if (!latestBrand.learned_preferences.some((p) => p.rule.trim().toLowerCase() === norm)) {
              const nextBrand: DesignSystem = {
                ...latestBrand,
                learned_preferences: [...latestBrand.learned_preferences, pref],
              };
              brandRef.current = nextBrand;
              onBrandUpdated(nextBrand);
            }
          } else if (eventName === "turn.completed") {
            const assistantMsg = data.message as unknown as ChatMessage;
            const finalDoc = data.document as unknown as EmailDocument | null;
            const nextVersions = (data.versions as number[]) || [];
            setMessages((prev) => [...prev, assistantMsg]);
            if (finalDoc) {
              setEnvelope(finalDoc.envelope);
              setBlocks(finalDoc.blocks);
              setCompiledHtml(finalDoc.compiled_html);
              setQaReport(finalDoc.qa_report);
              setSelectedVersion(finalDoc.version);
            }
            setVersions(nextVersions);
            setActiveBlock(null);
            setLiveThought("");
            setLiveStatus("");
            // Refresh session titles in sidebar dropdown
            listBrandSessions(brand.brand_id).then(setSessions).catch(() => {});
          } else if (eventName === "error") {
            setError(String(data.message || "Streaming error occurred."));
            setLastFailedTurn({ text: content, targets: activeTargets });
          }
        },
        controller.signal,
        activeTargets.map((t) => t.blockId),
        selectedVersion
      );
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        // Restore persisted SQLite state so partially streamed blocks never drift from saved versions
        try {
          const restored = await getSessionState(sessionId, selectedVersion ?? undefined);
          setMessages(restored.messages);
          setVersions(restored.versions);
          if (restored.current_document) {
            setEnvelope(restored.current_document.envelope);
            setBlocks(restored.current_document.blocks);
            setCompiledHtml(restored.current_document.compiled_html);
            setQaReport(restored.current_document.qa_report);
            setSelectedVersion(restored.current_document.version);
          } else {
            setEnvelope(null);
            setBlocks([]);
            setCompiledHtml("");
            setQaReport(null);
            setSelectedVersion(null);
          }
        } catch {
          // keep current view if reload fails
        }
      } else {
        setError((err as Error).message || "Connection lost while streaming.");
        setLastFailedTurn({ text: content, targets: activeTargets });
      }
    } finally {
      setIsStreaming(false);
      setActiveBlock(null);
      setLiveStatus("");
      setLiveCompletedSteps([]);
      abortRef.current = null;
      setTimeout(() => setRecentlyUpdatedBlockIds([]), 2400);
    }
  };

  const handleRemovePref = async (prefId: string) => {
    const updated = await deleteBrandPreference(brand.brand_id, prefId);
    onBrandUpdated(updated);
  };

  const handleVerifyRender = async () => {
    if (!sessionId) return;
    setVerifying(true);
    setVerifyError(null);
    try {
      const res = await verifySessionEmail(sessionId, selectedVersion ?? undefined, true);
      setVerification(res);
      setQaReport(res.qa_report);
    } catch (err) {
      setVerifyError((err as Error).message || "Render verification failed.");
    } finally {
      setVerifying(false);
    }
  };

  const handleEditSectionInChat = (target: { blockId: string; label: string }) => {
    setChatTargets((prev) =>
      prev.some((t) => t.blockId === target.blockId) ? prev : [...prev, target]
    );
    requestAnimationFrame(() => textareaRef.current?.focus());
  };

  const handleRemoveChatTarget = (blockId: string) => {
    setChatTargets((prev) => prev.filter((t) => t.blockId !== blockId));
  };

  return (
    <div className="flex h-[calc(100vh-53px)] flex-col lg:flex-row">
      {/* LEFT PANE: Conversational Agent */}
      <div className="flex h-1/2 w-full flex-col border-b border-slate-200 bg-white lg:h-full lg:w-[42%] lg:border-b-0 lg:border-r">
        {/* Session & Brand Header */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-2.5">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onBackToSetup}
              className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2 py-1 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Design System
            </button>
            <div className="flex items-center gap-1.5">
              <span
                className="h-3.5 w-3.5 rounded-full border border-slate-300"
                style={{ backgroundColor: brand.palette.primary.hex }}
              />
              <span className="text-xs font-semibold text-slate-900">{brand.brand_name}</span>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <select
              value={sessionId || ""}
              onChange={(e) => setSessionId(e.target.value)}
              disabled={isStreaming}
              className="max-w-[155px] truncate rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-xs text-slate-700 focus:border-indigo-400 focus:outline-none"
            >
              {sessions.map((s) => (
                <option key={s.session_id} value={s.session_id}>
                  {s.title}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={handleNewCampaign}
              disabled={isStreaming}
              className="rounded-md border border-slate-200 p-1 text-slate-600 hover:bg-slate-50"
              title="New email campaign"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {/* Learned Preferences Strip (Learning Loop) */}
        {brand.learned_preferences.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 border-b border-indigo-100 bg-indigo-50/50 px-4 py-2">
            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-800">
              <Sparkles className="h-3 w-3" /> Learned:
            </span>
            {brand.learned_preferences.map((pref) => (
              <span
                key={pref.pref_id}
                className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-white px-2 py-0.5 text-[11px] text-indigo-900"
              >
                {pref.rule}
                <button
                  type="button"
                  onClick={() => handleRemovePref(pref.pref_id)}
                  className="text-indigo-400 hover:text-rose-600"
                  title="Forget this preference"
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            ))}
          </div>
        )}

        {/* Chat History */}
        <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4">
          {messages.length === 0 && !isStreaming && (
            <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
              <div className="text-xs font-semibold text-slate-800">
                Start a campaign for {brand.brand_name}
              </div>
              <p className="text-xs leading-relaxed text-slate-600">
                Ask for any marketing email. Follow-up messages edit only the affected blocks in
                place, and recurring style instructions are remembered automatically for future
                campaigns.
              </p>
              {brand.suggested_prompts.length > 0 && (
                <div className="space-y-1.5 pt-1">
                  <div className="text-[11px] font-medium text-slate-500">
                    Suggested from {brand.brand_name}&apos;s profile:
                  </div>
                  {brand.suggested_prompts.map((sp, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => handleSend(sp)}
                      className="block w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-left text-xs text-slate-700 transition hover:border-indigo-300 hover:bg-indigo-50/40"
                    >
                      {sp}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex flex-col ${msg.role === "user" ? "items-end" : "items-start"}`}
            >
              <div
                className={`max-w-[92%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
                  msg.role === "user"
                    ? "bg-slate-900 text-white"
                    : "border border-slate-200 bg-white text-slate-800 shadow-2xs"
                }`}
              >
                <p className="whitespace-pre-wrap">{msg.content}</p>
                {msg.trace && msg.trace.brand_conflict_notes.length > 0 && (
                  <div className="mt-2 rounded-lg border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">
                    <div className="flex items-center gap-1 font-semibold">
                      <AlertTriangle className="h-3.5 w-3.5" /> Brand Guardrail Note
                    </div>
                    {msg.trace.brand_conflict_notes.map((n, i) => (
                      <p key={i} className="mt-0.5">
                        {n}
                      </p>
                    ))}
                  </div>
                )}
                {msg.trace && msg.trace.learned_preferences.length > 0 && (
                  <div className="mt-2 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1.5 text-xs text-indigo-800">
                    Saved preference for future emails: {msg.trace.learned_preferences.join("; ")}
                  </div>
                )}
                {msg.trace && <TracePill trace={msg.trace} />}
              </div>
            </div>
          ))}

          {/* Live Streaming Status Card */}
          {isStreaming && (
            <div className="space-y-2 rounded-xl border border-indigo-200 bg-indigo-50/50 p-3 text-xs text-indigo-950">
              <div className="flex items-center justify-between gap-2 font-medium">
                <span className="flex items-center gap-2">
                  <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-indigo-600" />
                  <span>{liveStatus || "Streaming..."}</span>
                </span>
                <span className="shrink-0 font-mono text-[11px] font-semibold text-indigo-600">
                  {streamElapsedSec}s
                </span>
              </div>
              {liveCompletedSteps.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-0.5">
                  {liveCompletedSteps.map((stepName, i) => (
                    <span
                      key={i}
                      className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-800"
                    >
                      <CheckCircle2 className="h-3 w-3" />
                      {stepName}
                    </span>
                  ))}
                </div>
              )}
              {liveThought && (
                <p className="whitespace-pre-wrap border-l-2 border-indigo-300 pl-2.5 text-[11px] leading-relaxed text-slate-600">
                  {liveThought}
                </p>
              )}
              {liveConflictNotes.map((note, i) => (
                <div
                  key={i}
                  className="rounded border border-amber-200 bg-amber-50 p-2 text-[11px] text-amber-900"
                >
                  {note}
                </div>
              ))}
            </div>
          )}

          {error && (
            <div className="flex items-start justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
              <span>{error}</span>
              {lastFailedTurn && (
                <button
                  type="button"
                  onClick={() => handleSend(lastFailedTurn.text, lastFailedTurn.targets)}
                  className="inline-flex shrink-0 items-center gap-1 rounded-md border border-rose-300 bg-white px-2.5 py-1 text-[11px] font-medium text-rose-700 hover:bg-rose-100"
                >
                  <RotateCcw className="h-3 w-3" />
                  Retry
                </button>
              )}
            </div>
          )}
          <div ref={chatEndRef} />
        </div>

        {/* Composer */}
        <div className="border-t border-slate-200 bg-white p-3">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              handleSend();
            }}
            className="space-y-2"
          >
            {chatTargets.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1.5 text-xs text-indigo-900">
                <span className="font-medium text-indigo-700">Editing only:</span>
                {chatTargets.map((t) => (
                  <span
                    key={t.blockId}
                    className="inline-flex items-center gap-1 rounded-full border border-indigo-200 bg-white px-2 py-0.5 text-[11px] font-semibold text-indigo-900"
                  >
                    {t.label}
                    <button
                      type="button"
                      onClick={() => handleRemoveChatTarget(t.blockId)}
                      className="text-indigo-400 hover:text-rose-600"
                      title={`Remove ${t.label}`}
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </span>
                ))}
                {chatTargets.length > 1 && (
                  <button
                    type="button"
                    onClick={() => setChatTargets([])}
                    className="ml-auto text-[11px] text-indigo-500 hover:text-indigo-900"
                  >
                    Clear all
                  </button>
                )}
              </div>
            )}
            <textarea
              ref={textareaRef}
              rows={2}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleSend();
                }
              }}
              placeholder={
                chatTargets.length > 0
                  ? `Describe how to edit ${chatTargets.map((t) => `"${t.label}"`).join(" + ")}...`
                  : blocks.length === 0
                    ? `Describe an email for ${brand.brand_name}...`
                    : "Ask for a surgical edit (e.g. 'Make it 30% and add urgency')..."
              }
              disabled={isStreaming}
              className="w-full resize-none rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none disabled:bg-slate-50"
            />
            <div className="flex items-center justify-between">
              <select
                value={selectedModel}
                onChange={(e) => setSelectedModel(e.target.value)}
                disabled={isStreaming}
                className="rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] text-slate-600 focus:outline-none"
                title="Auto Router uses Claude Sonnet 5.5 for full email creation and Claude Haiku 5.5 for fast surgical edits, with 3-provider OpenRouter failover"
              >
                <option value="auto">Auto Router · Sonnet 5.5 (create) / Haiku 5.5 (edit)</option>
                <option value="anthropic/claude-sonnet-5.5">Claude Sonnet 5.5 (best copy &amp; HTML craft)</option>
                <option value="anthropic/claude-haiku-5.5">Claude Haiku 5.5 (ultra-fast · $0.10/1M)</option>
                <option value="google/gemini-3.5-flash-lite">Gemini 3.5 Flash-Lite (fast Google)</option>
                <option value="openai/gpt-6.1-terra">GPT-6.1 Terra (balanced OpenAI)</option>
                <option value="google/gemini-4-hydrogen">Gemini 4 Hydrogen (deep Google reasoning)</option>
              </select>

              {isStreaming ? (
                <button
                  type="button"
                  onClick={() => abortRef.current?.abort()}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-rose-50 px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-100"
                >
                  <Square className="h-3 w-3 fill-current" />
                  Stop
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={!prompt.trim()}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-40"
                >
                  <Send className="h-3.5 w-3.5" />
                  Send
                </button>
              )}
            </div>
          </form>
        </div>
      </div>

      {/* RIGHT PANE: Live Preview & Per-Block Reasoning */}
      <div className="h-1/2 min-h-0 w-full lg:h-full lg:w-[58%]">
        {sessionId && (
          <EmailPreviewPane
            sessionId={sessionId}
            brand={brand}
            envelope={envelope}
            blocks={blocks}
            compiledHtml={compiledHtml}
            qaReport={qaReport}
            activeBlock={activeBlock}
            recentlyUpdatedBlockIds={recentlyUpdatedBlockIds}
            envelopePulsing={envelopePulsing}
            isStreaming={isStreaming}
            versions={versions}
            selectedVersion={selectedVersion}
            onSelectVersion={handleSelectVersion}
            verification={verification}
            verifying={verifying}
            verifyError={verifyError}
            onVerifyRender={handleVerifyRender}
            onDismissVerification={() => {
              setVerification(null);
              setVerifyError(null);
            }}
            onApplyFixPrompt={(fixPrompt) => handleSend(fixPrompt)}
            onEditInChat={handleEditSectionInChat}
          />
        )}
      </div>
    </div>
  );
}
