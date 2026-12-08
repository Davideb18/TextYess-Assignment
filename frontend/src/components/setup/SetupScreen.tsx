import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  FileCode2,
  FileText,
  Globe,
  Image as ImageIcon,
  Loader2,
  Plus,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { extractBrandStream } from "../../api/client";
import type { DesignSystem, SessionSummary } from "../../types/models";
import { DesignSystemView } from "./DesignSystemView";

interface SetupScreenProps {
  brands: DesignSystem[];
  selectedBrand: DesignSystem | null;
  onSelectBrand: (brand: DesignSystem) => void;
  onBrandExtracted: (brand: DesignSystem, defaultSession: SessionSummary) => void;
  onSaveBrand: (brandId: string, patch: Partial<DesignSystem>) => Promise<void>;
  onDeleteBrand: (brandId: string) => Promise<void>;
  onDeletePreference: (brandId: string, prefId: string) => Promise<void>;
  onOpenStudio: (brand: DesignSystem) => void;
}

interface StageItem {
  step: string;
  label: string;
  progress: number;
}

export function SetupScreen({
  brands,
  selectedBrand,
  onSelectBrand,
  onBrandExtracted,
  onSaveBrand,
  onDeleteBrand,
  onDeletePreference,
  onOpenStudio,
}: SetupScreenProps) {
  const [url, setUrl] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [extracting, setExtracting] = useState(false);
  const [stages, setStages] = useState<StageItem[]>([]);
  const [progressPct, setProgressPct] = useState(0);
  const [stageCeiling, setStageCeiling] = useState(20);
  const stageCeilingRef = useRef(20);
  stageCeilingRef.current = stageCeiling;
  const [elapsedSec, setElapsedSec] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [showNewForm, setShowNewForm] = useState<boolean>(brands.length === 0);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (!extracting) return;
    setElapsedSec(0);
    const id = window.setInterval(() => {
      setElapsedSec((prev) => prev + 1);
      // Asymptotic ease strictly inside the active stage's range (never freezes at 92%)
      setProgressPct((prev) => {
        const ceiling = stageCeilingRef.current;
        if (prev >= ceiling) return prev;
        const remaining = ceiling - prev;
        return prev + Math.max(0.4, remaining * 0.14);
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [extracting]);

  const handleFilesSelected = (incoming: FileList | null) => {
    if (!incoming) return;
    const next = Array.from(incoming);
    setFiles((prev) => [...prev, ...next]);
  };

  const handleRemoveFile = (idx: number) => {
    setFiles((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleExtract = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = url.trim();
    if (!trimmed) {
      setError("Enter a brand website URL.");
      return;
    }

    setError(null);
    setStages([]);
    setProgressPct(6);
    setStageCeiling(20);
    setExtracting(true);
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await extractBrandStream(
        trimmed,
        files,
        (eventName, data) => {
          if (eventName === "stage") {
            const step = String(data.step || "");
            const label = String(data.label || "");
            const progress = Number(data.progress || 0);
            const ceiling = Number(data.ceiling || Math.min(95, progress + 18));
            if (progress > 0) setProgressPct((p) => Math.max(p, progress));
            if (ceiling > 0) setStageCeiling(ceiling);
            setStages((prev) => [...prev, { step, label, progress }]);
          } else if (eventName === "design_system.ready") {
            setProgressPct(100);
            setStageCeiling(100);
            const brand = data.brand as unknown as DesignSystem;
            const defaultSession = data.default_session as unknown as SessionSummary;
            onBrandExtracted(brand, defaultSession);
            setUrl("");
            setFiles([]);
            setShowNewForm(false);
          } else if (eventName === "error") {
            setError(String(data.message || "Brand extraction failed."));
          }
        },
        controller.signal
      );
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setError((err as Error).message || "Unexpected error while extracting brand.");
      }
    } finally {
      setExtracting(false);
      abortRef.current = null;
    }
  };

  const fileIcon = (name: string) => {
    const lower = name.toLowerCase();
    if (lower.endsWith(".pdf")) return <FileText className="h-3.5 w-3.5 text-rose-600" />;
    if (lower.endsWith(".html") || lower.endsWith(".htm") || lower.endsWith(".eml")) {
      return <FileCode2 className="h-3.5 w-3.5 text-sky-600" />;
    }
    return <ImageIcon className="h-3.5 w-3.5 text-emerald-600" />;
  };

  return (
    <div className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left Sidebar: Saved Brands */}
        <aside className="space-y-3 lg:col-span-3">
          <button
            type="button"
            onClick={() => {
              if (!extracting) {
                setError(null);
                setStages([]);
                setProgressPct(0);
                setElapsedSec(0);
              }
              setShowNewForm(true);
            }}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-indigo-700"
          >
            <Plus className="h-4 w-4" />
            New Brand
          </button>

          <div className="flex items-center justify-between pt-1">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Learned Brands ({brands.length})
            </h2>
          </div>

          <div className="space-y-2">
            {brands.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-300 bg-white p-4 text-xs text-slate-500">
                No brands learned yet. Enter a store URL on the right to build your first Design System.
              </div>
            ) : (
              brands.map((b) => {
                const active = !showNewForm && selectedBrand?.brand_id === b.brand_id;
                return (
                  <div
                    key={b.brand_id}
                    onClick={() => {
                      if (!extracting) {
                        setError(null);
                        setStages([]);
                        setProgressPct(0);
                        setElapsedSec(0);
                      }
                      setShowNewForm(false);
                      onSelectBrand(b);
                    }}
                    className={`group flex cursor-pointer items-center justify-between gap-2 rounded-xl border p-3 transition ${
                      active
                        ? "border-slate-900 bg-white shadow-xs"
                        : "border-slate-200 bg-white/70 hover:border-slate-300 hover:bg-white"
                    }`}
                  >
                    <div className="flex min-w-0 items-center gap-2.5">
                      <div className="flex shrink-0 -space-x-1">
                        <span
                          className="h-5 w-5 rounded-full border border-slate-300"
                          style={{ backgroundColor: b.palette.background.hex }}
                        />
                        <span
                          className="h-5 w-5 rounded-full border border-slate-300"
                          style={{ backgroundColor: b.palette.primary.hex }}
                        />
                      </div>
                      <div className="min-w-0">
                        <div className="truncate text-sm font-medium text-slate-900">
                          {b.brand_name}
                        </div>
                        <div className="truncate text-[11px] text-slate-500">
                          {b.voice.primary_language.toUpperCase()} · {b.palette.theme_mode}
                        </div>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={(ev) => {
                        ev.stopPropagation();
                        onDeleteBrand(b.brand_id);
                      }}
                      className="rounded p-1 text-slate-400 opacity-0 transition hover:bg-rose-50 hover:text-rose-600 group-hover:opacity-100"
                      title="Delete brand"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                );
              })
            )}
          </div>
        </aside>

        {/* Main Panel: Either Onboarding Form or Design System Inspector */}
        <section className="lg:col-span-9">
          {showNewForm || !selectedBrand ? (
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
              <div className="mb-5">
                <h1 className="text-lg font-semibold text-slate-900">
                  Learn a Brand Once
                </h1>
                <p className="mt-1 text-sm text-slate-600">
                  Provide a website URL and optional brand documents. The agent extracts computed styles,
                  captures visual hierarchy, resolves source conflicts, and produces an editable Design System.
                </p>
              </div>

              <form onSubmit={handleExtract} className="space-y-5">
                <div>
                  <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-600">
                    Website URL *
                  </label>
                  <div className="relative">
                    <Globe className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                    <input
                      type="text"
                      value={url}
                      onChange={(e) => setUrl(e.target.value)}
                      placeholder="https://it.velasca.com or https://nothing.tech"
                      disabled={extracting}
                      className="w-full rounded-lg border border-slate-300 bg-white py-2.5 pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-900 focus:outline-none disabled:bg-slate-50"
                    />
                  </div>
                </div>

                <div>
                  <label className="mb-1.5 block text-xs font-semibold uppercase tracking-wide text-slate-600">
                    Optional Brand Documents (PDF Guideline, Past Email HTML/EML, Brand Images)
                  </label>
                  <div
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={(e) => {
                      e.preventDefault();
                      handleFilesSelected(e.dataTransfer.files);
                    }}
                    onClick={() => fileInputRef.current?.click()}
                    className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-slate-50/70 px-4 py-7 text-center transition hover:border-slate-400 hover:bg-slate-50"
                  >
                    <Upload className="h-6 w-6 text-slate-400" />
                    <p className="mt-2 text-sm font-medium text-slate-700">
                      Drop files here or click to browse
                    </p>
                    <p className="mt-0.5 text-xs text-slate-500">
                      Supports <code>.pdf</code> (brand books), <code>.html</code>/<code>.eml</code>{" "}
                      (past campaigns), and <code>.png</code>/<code>.jpg</code>/<code>.webp</code>
                    </p>
                    <input
                      ref={fileInputRef}
                      type="file"
                      multiple
                      accept=".pdf,.html,.htm,.eml,.png,.jpg,.jpeg,.webp"
                      onChange={(e) => handleFilesSelected(e.target.files)}
                      className="hidden"
                    />
                  </div>

                  {files.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {files.map((f, idx) => (
                        <div
                          key={`${f.name}-${idx}`}
                          className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700 shadow-2xs"
                        >
                          {fileIcon(f.name)}
                          <span className="max-w-[200px] truncate font-medium">{f.name}</span>
                          <span className="text-slate-400">
                            {(f.size / 1024).toFixed(0)}KB
                          </span>
                          <button
                            type="button"
                            onClick={() => handleRemoveFile(idx)}
                            className="text-slate-400 hover:text-rose-600"
                          >
                            <X className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {error && (
                  <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                    <span>{error}</span>
                  </div>
                )}

                {/* Live SSE Extraction Progress with Percentage Bar */}
                {(extracting || stages.length > 0) && (
                  <div
                    className={`space-y-3 overflow-hidden rounded-xl border p-4 ${
                      error && !extracting
                        ? "border-rose-200 bg-rose-50/40"
                        : "border-indigo-200 bg-indigo-50/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span
                        className={`font-semibold ${
                          error && !extracting ? "text-rose-900" : "text-indigo-950"
                        }`}
                      >
                        {extracting
                          ? "Analyzing brand identity..."
                          : error
                            ? "Extraction interrupted"
                            : "Analysis complete"}
                      </span>
                      <span
                        className={`shrink-0 font-mono font-semibold ${
                          error && !extracting ? "text-rose-700" : "text-indigo-700"
                        }`}
                      >
                        {Math.round(progressPct)}% · {elapsedSec}s
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-indigo-100">
                      <div
                        className={`h-full rounded-full transition-all duration-700 ease-out ${
                          error && !extracting ? "bg-rose-500" : "bg-indigo-600"
                        }`}
                        style={{ width: `${Math.min(100, Math.max(4, progressPct))}%` }}
                      />
                    </div>
                    <div className="space-y-2">
                      {stages.map((st, idx) => {
                        const isLast = idx === stages.length - 1 && extracting;
                        return (
                          <div key={`${st.step}-${idx}`} className="flex items-start gap-2.5 text-xs">
                            {isLast ? (
                              <Loader2 className="mt-0.5 h-3.5 w-3.5 shrink-0 animate-spin text-indigo-600" />
                            ) : (
                              <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                            )}
                            <span
                              className={`min-w-0 break-all ${
                                isLast ? "font-medium text-slate-900" : "text-slate-600"
                              }`}
                            >
                              {st.label}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}

                <div className="flex items-center justify-between pt-1">
                  {selectedBrand && !extracting ? (
                    <button
                      type="button"
                      onClick={() => setShowNewForm(false)}
                      className="text-xs font-medium text-slate-500 hover:text-slate-800"
                    >
                      Back to saved brand
                    </button>
                  ) : (
                    <span className="text-xs text-slate-400">
                      PDF guidelines take precedence over live website seasonal styling.
                    </span>
                  )}
                  <div className="flex items-center gap-2">
                    {extracting && (
                      <button
                        type="button"
                        onClick={() => abortRef.current?.abort()}
                        className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Cancel
                      </button>
                    )}
                    <button
                      type="submit"
                      disabled={extracting}
                      className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-5 py-2 text-sm font-medium text-white shadow-xs transition hover:bg-slate-800 disabled:opacity-60"
                    >
                      {extracting && <Loader2 className="h-4 w-4 animate-spin" />}
                      {extracting ? "Learning brand..." : "Extract Design System"}
                    </button>
                  </div>
                </div>
              </form>
            </div>
          ) : (
            <DesignSystemView
              key={selectedBrand.brand_id}
              brand={selectedBrand}
              onSave={(patch) => onSaveBrand(selectedBrand.brand_id, patch)}
              onDeletePreference={(prefId) =>
                onDeletePreference(selectedBrand.brand_id, prefId)
              }
              onOpenStudio={() => onOpenStudio(selectedBrand)}
            />
          )}
        </section>
      </div>
    </div>
  );
}
