import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Check,
  ExternalLink,
  GitCompare,
  Globe,
  Image as ImageIcon,
  Palette,
  Save,
  Sparkles,
  Trash2,
  Type,
  Volume2,
  X,
} from "lucide-react";
import type { ColorToken, DesignSystem, PaletteSpec, SourceType } from "../../types/models";

interface DesignSystemViewProps {
  brand: DesignSystem;
  onSave: (updated: Partial<DesignSystem>) => Promise<void>;
  onDeletePreference: (prefId: string) => Promise<void>;
  onOpenStudio: () => void;
}

const FONT_PRESETS: Array<{ label: string; name: string; stack: string }> = [
  { label: "Georgia (Editorial Serif)", name: "Georgia", stack: "Georgia, 'Times New Roman', serif" },
  { label: "Times New Roman (Classic Serif)", name: "Times New Roman", stack: "'Times New Roman', Georgia, serif" },
  { label: "Palatino (Luxury Serif)", name: "Palatino", stack: "'Palatino Linotype', Palatino, Georgia, serif" },
  { label: "Helvetica Neue (Clean Sans)", name: "Helvetica Neue", stack: "'Helvetica Neue', Helvetica, Arial, sans-serif" },
  { label: "Arial (Universal Sans)", name: "Arial", stack: "Arial, Helvetica, sans-serif" },
  { label: "Verdana (Wide Legible Sans)", name: "Verdana", stack: "Verdana, Geneva, sans-serif" },
  { label: "Trebuchet MS (Modern Sans)", name: "Trebuchet MS", stack: "'Trebuchet MS', Helvetica, sans-serif" },
  { label: "Courier New (Tech Monospace)", name: "Courier New", stack: "'Courier New', Courier, monospace" },
];

function stackForFont(fontName: string, fallbackStack: string): string {
  const preset = FONT_PRESETS.find((p) => p.name.toLowerCase() === fontName.trim().toLowerCase());
  if (preset) return preset.stack;
  const cleaned = fontName.trim();
  if (!cleaned) return fallbackStack;
  return `'${cleaned}', ${fallbackStack}`;
}

function hexLuminance(hex: string): number {
  const clean = hex.replace("#", "").trim();
  if (clean.length !== 6) return 0.5;
  const [r, g, b] = [0, 2, 4].map((i) => {
    const c = parseInt(clean.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrastBetween(hexA: string, hexB: string): number {
  const l1 = hexLuminance(hexA);
  const l2 = hexLuminance(hexB);
  const lighter = Math.max(l1, l2);
  const darker = Math.min(l1, l2);
  return Math.round(((lighter + 0.05) / (darker + 0.05)) * 100) / 100;
}

function adaptPaletteForThemeMode(
  palette: PaletteSpec,
  nextMode: PaletteSpec["theme_mode"]
): PaletteSpec {
  const bgLum = hexLuminance(palette.background.hex);
  const updated: PaletteSpec = { ...palette, theme_mode: nextMode };

  if (nextMode === "dark" && bgLum > 0.35) {
    updated.background = { ...palette.background, hex: "#0E0F12", source: "user_override" };
    updated.surface = { ...palette.surface, hex: "#181A1F", source: "user_override" };
    updated.text_primary = { ...palette.text_primary, hex: "#F5F5F7", source: "user_override" };
    updated.text_muted = { ...palette.text_muted, hex: "#A1A6B3", source: "user_override" };
    updated.border = { ...palette.border, hex: "#2B2E36", source: "user_override" };
    if (hexLuminance(palette.cta_background.hex) < 0.08) {
      const nextCtaBg = hexLuminance(palette.accent.hex) > 0.15 ? palette.accent.hex : "#FFFFFF";
      updated.cta_background = { ...palette.cta_background, hex: nextCtaBg, source: "user_override" };
      updated.cta_text = {
        ...palette.cta_text,
        hex: hexLuminance(nextCtaBg) > 0.4 ? "#0E0F12" : "#FFFFFF",
        source: "user_override",
      };
    }
  } else if (nextMode === "light" && bgLum < 0.35) {
    updated.background = { ...palette.background, hex: "#FFFFFF", source: "user_override" };
    updated.surface = { ...palette.surface, hex: "#F6F6F4", source: "user_override" };
    updated.text_primary = { ...palette.text_primary, hex: "#141414", source: "user_override" };
    updated.text_muted = { ...palette.text_muted, hex: "#5E626A", source: "user_override" };
    updated.border = { ...palette.border, hex: "#E2E4E8", source: "user_override" };
    if (hexLuminance(palette.cta_background.hex) > 0.85) {
      const nextCtaBg = hexLuminance(palette.accent.hex) < 0.6 ? palette.accent.hex : "#141414";
      updated.cta_background = { ...palette.cta_background, hex: nextCtaBg, source: "user_override" };
      updated.cta_text = {
        ...palette.cta_text,
        hex: hexLuminance(nextCtaBg) > 0.4 ? "#141414" : "#FFFFFF",
        source: "user_override",
      };
    }
  }
  return updated;
}

const PALETTE_FIELDS: Array<{ key: keyof Omit<PaletteSpec, "theme_mode">; label: string }> = [
  { key: "background", label: "Background" },
  { key: "surface", label: "Surface" },
  { key: "primary", label: "Primary" },
  { key: "secondary", label: "Secondary" },
  { key: "accent", label: "Accent" },
  { key: "text_primary", label: "Text Primary" },
  { key: "text_muted", label: "Text Muted" },
  { key: "cta_background", label: "CTA Background" },
  { key: "cta_text", label: "CTA Text" },
  { key: "border", label: "Border" },
];

function sourceLabel(src: SourceType): string {
  switch (src) {
    case "user_override":
      return "Edited";
    case "brand_guideline_pdf":
      return "PDF";
    case "past_email_html":
      return "Past Email";
    case "uploaded_image":
      return "Image";
    case "live_website":
      return "Website";
    case "inferred":
      return "Inferred";
  }
}

function formalityLabel(lang: string, formality: DesignSystem["voice"]["formality"]): string {
  const code = (lang || "en").toLowerCase();
  if (formality === "informal_tu") {
    return code === "it" ? "Informale (tu)" : code === "fr" ? "Informel (tu)" : "Casual / Direct";
  }
  if (formality === "formal_lei_vous") {
    return code === "it" ? "Formale (Lei)" : code === "fr" ? "Formel (vous)" : "Formal";
  }
  return "Neutral";
}

function sourceBadgeClass(src: SourceType): string {
  switch (src) {
    case "user_override":
      return "bg-indigo-50 text-indigo-700 border-indigo-200";
    case "brand_guideline_pdf":
      return "bg-emerald-50 text-emerald-700 border-emerald-200";
    case "past_email_html":
      return "bg-sky-50 text-sky-700 border-sky-200";
    case "inferred":
      return "bg-amber-50 text-amber-700 border-amber-200";
    default:
      return "bg-slate-100 text-slate-600 border-slate-200";
  }
}

export function DesignSystemView({
  brand,
  onSave,
  onDeletePreference,
  onOpenStudio,
}: DesignSystemViewProps) {
  const [draft, setDraft] = useState<DesignSystem>(brand);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [savedFeedback, setSavedFeedback] = useState(false);
  const [newForbidden, setNewForbidden] = useState("");
  const [showAllLinks, setShowAllLinks] = useState(false);

  useEffect(() => {
    setDraft(brand);
    setDirty(false);
    setSaveError(null);
  }, [brand]);

  const updateColor = (key: keyof Omit<PaletteSpec, "theme_mode">, hex: string) => {
    setDraft((prev) => {
      const nextPalette: PaletteSpec = {
        ...prev.palette,
        [key]: {
          ...prev.palette[key],
          hex: hex.toUpperCase(),
          source: "user_override" as const,
        },
      };
      return {
        ...prev,
        palette: nextPalette,
        wcag_body_contrast: contrastBetween(
          nextPalette.text_primary.hex,
          nextPalette.background.hex
        ),
        wcag_cta_contrast: contrastBetween(
          nextPalette.cta_text.hex,
          nextPalette.cta_background.hex
        ),
      };
    });
    setDirty(true);
  };

  const handleFlipConflict = (conflictId: string) => {
    setDraft((prev) => {
      const target = prev.conflicts.find((c) => c.conflict_id === conflictId);
      if (!target) return prev;

      const updatedPalette: PaletteSpec = { ...prev.palette };
      const maybeHex = target.overridden_value.match(/#[0-9a-fA-F]{6}/)?.[0];
      if (maybeHex) {
        // Match exact token segment (e.g. "palette.cta_background" -> "cta_background", never "background")
        const segments = target.field_path
          .toLowerCase()
          .replace(/\.hex$/, "")
          .split(".");
        const matchedField =
          PALETTE_FIELDS.find((f) => segments.includes(f.key)) ||
          [...PALETTE_FIELDS]
            .sort((a, b) => b.key.length - a.key.length)
            .find((f) => target.field_path.toLowerCase().includes(f.key));

        if (matchedField) {
          updatedPalette[matchedField.key] = {
            ...updatedPalette[matchedField.key],
            hex: maybeHex.toUpperCase(),
            source: target.overridden_source,
          };
        }
      }

      // Preserve true provenance on both sides by swapping winning <-> overridden
      const updatedConflicts = prev.conflicts.map((c) =>
        c.conflict_id === conflictId
          ? {
              ...c,
              winning_source: c.overridden_source,
              winning_value: c.overridden_value,
              overridden_source: c.winning_source,
              overridden_value: c.winning_value,
              resolved_by_user: true,
            }
          : c
      );

      return {
        ...prev,
        palette: updatedPalette,
        conflicts: updatedConflicts,
        wcag_body_contrast: contrastBetween(
          updatedPalette.text_primary.hex,
          updatedPalette.background.hex
        ),
        wcag_cta_contrast: contrastBetween(
          updatedPalette.cta_text.hex,
          updatedPalette.cta_background.hex
        ),
      };
    });
    setDirty(true);
  };

  const handleAddForbidden = () => {
    const cleaned = newForbidden.trim();
    if (!cleaned) return;
    setDraft((prev) => ({
      ...prev,
      voice: {
        ...prev.voice,
        forbidden_patterns: [...prev.voice.forbidden_patterns, cleaned],
        source: "user_override",
      },
    }));
    setNewForbidden("");
    setDirty(true);
  };

  const handleRemoveForbidden = (idx: number) => {
    setDraft((prev) => ({
      ...prev,
      voice: {
        ...prev.voice,
        forbidden_patterns: prev.voice.forbidden_patterns.filter((_, i) => i !== idx),
        source: "user_override",
      },
    }));
    setDirty(true);
  };

  const handleSave = async (): Promise<boolean> => {
    setSaving(true);
    setSaveError(null);
    try {
      await onSave({
        brand_name: draft.brand_name,
        tagline: draft.tagline,
        brand_summary: draft.brand_summary,
        palette: draft.palette,
        typography: draft.typography,
        button_style: draft.button_style,
        layout: draft.layout,
        voice: draft.voice,
        conflicts: draft.conflicts,
      });
      setDirty(false);
      setSavedFeedback(true);
      setTimeout(() => setSavedFeedback(false), 2000);
      return true;
    } catch (err) {
      setSaveError((err as Error).message || "Could not save edits.");
      return false;
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header Summary Card */}
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 flex-1 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-xl font-semibold tracking-tight text-slate-900">
                {draft.brand_name}
              </h2>
              <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium uppercase text-slate-600">
                {draft.palette.theme_mode} theme
              </span>
              <span className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-600">
                {draft.voice.primary_language.toUpperCase()} ·{" "}
                {formalityLabel(draft.voice.primary_language, draft.voice.formality)}
              </span>
              <span
                className={`rounded-full border px-2.5 py-0.5 text-xs font-medium ${
                  draft.confidence_level === "high"
                    ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                    : draft.confidence_level === "medium"
                      ? "border-amber-200 bg-amber-50 text-amber-700"
                      : "border-rose-200 bg-rose-50 text-rose-700"
                }`}
              >
                {draft.confidence_level} confidence
              </span>
            </div>

            {draft.tagline && (
              <p className="text-sm font-medium text-slate-700">{draft.tagline}</p>
            )}
            <p className="text-sm leading-relaxed text-slate-600">{draft.brand_summary}</p>

            <div className="flex flex-wrap items-center gap-4 pt-1 text-xs text-slate-500">
              <a
                href={draft.website_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex max-w-full items-center gap-1 break-all text-indigo-600 hover:underline"
              >
                <Globe className="h-3.5 w-3.5 shrink-0" />
                <span className="truncate max-w-[340px]">{draft.website_url}</span>
                <ExternalLink className="h-3 w-3 shrink-0" />
              </a>
              <span>
                Extracted with <strong>{draft.extraction_model}</strong> ·{" "}
                {draft.extraction_tokens.toLocaleString()} tok · $
                {draft.extraction_cost_usd.toFixed(4)}
              </span>
              {draft.source_documents.length > 0 && (
                <span>
                  Sources: Website +{" "}
                  {draft.source_documents.map((d) => d.filename).join(", ")}
                </span>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {dirty && (
              <button
                type="button"
                onClick={handleSave}
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50 px-3.5 py-2 text-sm font-medium text-indigo-700 transition hover:bg-indigo-100 disabled:opacity-50"
              >
                <Save className="h-4 w-4" />
                {saving ? "Saving..." : "Save edits"}
              </button>
            )}
            {savedFeedback && (
              <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700">
                <Check className="h-3.5 w-3.5" /> Saved
              </span>
            )}
            <button
              type="button"
              disabled={saving}
              onClick={async () => {
                if (dirty) {
                  const ok = await handleSave();
                  if (!ok) return;
                }
                onOpenStudio();
              }}
              className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white shadow-xs transition hover:bg-slate-800 disabled:opacity-50"
            >
              Open in Email Studio
              <ArrowRight className="h-4 w-4" />
            </button>
          </div>
        </div>

        {saveError && (
          <div className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-800">
            Save failed: {saveError}
          </div>
        )}

        {/* Warnings */}
        {draft.warnings.length > 0 && (
          <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50/70 p-3.5">
            <div className="flex items-center gap-2 text-xs font-semibold text-amber-900">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              Extraction Notes
            </div>
            <ul className="mt-1.5 list-disc space-y-1 pl-5 text-xs text-amber-800">
              {draft.warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* Source Conflicts Panel (Website vs PDF / Past Email) */}
      {draft.conflicts.length > 0 && (
        <div className="rounded-xl border border-amber-200 bg-white p-5 shadow-xs">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <GitCompare className="h-4 w-4 text-amber-600" />
              <h3 className="text-sm font-semibold text-slate-900">
                Source Conflicts Resolved ({draft.conflicts.length})
              </h3>
            </div>
            <span className="text-xs text-slate-500">
              Precedence: User Override &gt; Brand PDF &gt; Past Email &gt; Website
            </span>
          </div>
          <div className="space-y-3">
            {draft.conflicts.map((conflict) => (
              <div
                key={conflict.conflict_id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50/70 p-3.5"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <code className="rounded bg-white px-1.5 py-0.5 font-mono text-slate-700 border border-slate-200">
                      {conflict.field_path}
                    </code>
                    <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-medium text-emerald-700">
                      Winner: {sourceLabel(conflict.winning_source)} ({conflict.winning_value})
                    </span>
                    {conflict.resolved_by_user && (
                      <span className="rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 font-medium text-indigo-700">
                        User choice
                      </span>
                    )}
                    <span className="text-slate-400">vs</span>
                    <span className="rounded-full border border-slate-200 bg-white px-2 py-0.5 text-slate-600">
                      {sourceLabel(conflict.overridden_source)} ({conflict.overridden_value})
                    </span>
                  </div>
                  {conflict.resolved_by_user ? (
                    <p className="text-xs text-slate-700">
                      <span className="font-medium text-indigo-700">
                        Switched to {sourceLabel(conflict.winning_source)} ({conflict.winning_value}).
                      </span>{" "}
                      <span className="text-slate-500">Original extraction note: {conflict.explanation}</span>
                    </p>
                  ) : (
                    <p className="text-xs text-slate-600">{conflict.explanation}</p>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => handleFlipConflict(conflict.conflict_id)}
                  className="shrink-0 rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-100"
                >
                  Use {sourceLabel(conflict.overridden_source)} value
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Main 2-column Inspector Grid */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Editable Color Palette */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Palette className="h-4 w-4 text-slate-700" />
              <h3 className="text-sm font-semibold text-slate-900">Color Palette (Editable)</h3>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <span
                className={`rounded-md px-2 py-0.5 font-medium ${
                  draft.wcag_body_contrast >= 4.5
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-amber-50 text-amber-700"
                }`}
              >
                Body {draft.wcag_body_contrast}:1
              </span>
              <span
                className={`rounded-md px-2 py-0.5 font-medium ${
                  draft.wcag_cta_contrast >= 4.5
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-amber-50 text-amber-700"
                }`}
              >
                CTA {draft.wcag_cta_contrast}:1
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {PALETTE_FIELDS.map(({ key, label }) => {
              const token: ColorToken = draft.palette[key];
              return (
                <div
                  key={key}
                  className="flex items-center gap-2.5 rounded-lg border border-slate-200 bg-slate-50/50 p-2.5"
                >
                  <label className="relative h-9 w-9 shrink-0 cursor-pointer overflow-hidden rounded-md border border-slate-300 shadow-2xs">
                    <input
                      type="color"
                      value={token.hex}
                      onChange={(e) => updateColor(key, e.target.value)}
                      className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
                    />
                    <span
                      className="block h-full w-full"
                      style={{ backgroundColor: token.hex }}
                    />
                  </label>
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-medium text-slate-800">{label}</div>
                    <div className="mt-0.5 flex items-center justify-between gap-1">
                      <input
                        type="text"
                        value={token.hex}
                        onChange={(e) => updateColor(key, e.target.value)}
                        className="min-w-0 flex-1 bg-transparent font-mono text-[11px] text-slate-600 focus:text-slate-900 focus:outline-none"
                      />
                      <span
                        className={`shrink-0 rounded border px-1 py-0.2 text-[9px] font-medium ${sourceBadgeClass(
                          token.source
                        )}`}
                      >
                        {sourceLabel(token.source)}
                      </span>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Typography & CTA Specimen */}
        <div className="space-y-5 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Type className="h-4 w-4 text-slate-700" />
              <h3 className="text-sm font-semibold text-slate-900">Typography & CTA Specimen</h3>
            </div>
            <span className="text-xs text-slate-500">
              Width {draft.layout.email_width_px}px · {draft.layout.density}
            </span>
          </div>

          {/* Live rendered card using the exact extracted brand tokens */}
          <div
            className="rounded-lg border p-5 transition-colors"
            style={{
              backgroundColor: draft.palette.background.hex,
              borderColor: draft.palette.border.hex,
              color: draft.palette.text_primary.hex,
            }}
          >
            <div
              className="text-xl leading-tight"
              style={{
                fontFamily: draft.typography.email_safe_heading_stack,
                fontWeight: draft.typography.heading_weight,
                textTransform: draft.typography.heading_case,
              }}
            >
              {draft.brand_name} — Live Specimen
            </div>
            <p
              className="mt-2 text-sm"
              style={{
                fontFamily: draft.typography.email_safe_body_stack,
                lineHeight: draft.typography.line_height,
                color: draft.palette.text_muted.hex,
              }}
            >
              {draft.voice.real_copy_examples[0] || draft.brand_summary}
            </p>
            <div className="mt-4">
              <span
                className="inline-block text-xs"
                style={{
                  backgroundColor: draft.palette.cta_background.hex,
                  color: draft.palette.cta_text.hex,
                  borderRadius: `${draft.button_style.border_radius_px}px`,
                  padding: `${Math.min(draft.button_style.padding_v_px, 14)}px ${Math.min(
                    draft.button_style.padding_h_px,
                    28
                  )}px`,
                  textTransform: draft.button_style.text_transform,
                  fontWeight: draft.button_style.font_weight,
                  letterSpacing: `${draft.button_style.letter_spacing_px}px`,
                  fontFamily: draft.typography.email_safe_body_stack,
                }}
              >
                {draft.voice.cta_style_examples[0] || "Explore Collection"}
              </span>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 text-xs">
            <label className="space-y-1">
              <span className="font-medium text-slate-600">Heading Font</span>
              <select
                value={draft.typography.heading_font}
                onChange={(e) => {
                  const chosen = e.target.value;
                  setDraft((p) => ({
                    ...p,
                    typography: {
                      ...p.typography,
                      heading_font: chosen,
                      email_safe_heading_stack: stackForFont(
                        chosen,
                        "Georgia, 'Times New Roman', serif"
                      ),
                      source: "user_override",
                    },
                  }));
                  setDirty(true);
                }}
                className="w-full rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-slate-800 focus:border-indigo-400 focus:outline-none"
              >
                {!FONT_PRESETS.some(
                  (p) => p.name.toLowerCase() === draft.typography.heading_font.toLowerCase()
                ) && (
                  <option value={draft.typography.heading_font}>
                    {draft.typography.heading_font} (Extracted)
                  </option>
                )}
                {FONT_PRESETS.map((p) => (
                  <option key={p.name} value={p.name}>
                    {p.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="font-medium text-slate-600">Body Font</span>
              <select
                value={draft.typography.body_font}
                onChange={(e) => {
                  const chosen = e.target.value;
                  setDraft((p) => ({
                    ...p,
                    typography: {
                      ...p.typography,
                      body_font: chosen,
                      email_safe_body_stack: stackForFont(
                        chosen,
                        "'Helvetica Neue', Arial, sans-serif"
                      ),
                      source: "user_override",
                    },
                  }));
                  setDirty(true);
                }}
                className="w-full rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-slate-800 focus:border-indigo-400 focus:outline-none"
              >
                {!FONT_PRESETS.some(
                  (p) => p.name.toLowerCase() === draft.typography.body_font.toLowerCase()
                ) && (
                  <option value={draft.typography.body_font}>
                    {draft.typography.body_font} (Extracted)
                  </option>
                )}
                {FONT_PRESETS.map((p) => (
                  <option key={p.name} value={p.name}>
                    {p.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="font-medium text-slate-600">Button Radius (px)</span>
              <input
                type="number"
                min={0}
                max={50}
                value={draft.button_style.border_radius_px}
                onChange={(e) => {
                  setDraft((p) => ({
                    ...p,
                    button_style: {
                      ...p.button_style,
                      border_radius_px: Number(e.target.value) || 0,
                      source: "user_override",
                    },
                  }));
                  setDirty(true);
                }}
                className="w-full rounded-md border border-slate-200 px-2.5 py-1.5 text-slate-800 focus:border-indigo-400 focus:outline-none"
              />
            </label>
            <label className="space-y-1">
              <span className="font-medium text-slate-600">Theme Mode</span>
              <select
                value={draft.palette.theme_mode}
                onChange={(e) => {
                  const nextMode = e.target.value as PaletteSpec["theme_mode"];
                  setDraft((p) => {
                    const nextPalette = adaptPaletteForThemeMode(p.palette, nextMode);
                    return {
                      ...p,
                      palette: nextPalette,
                      wcag_body_contrast: contrastBetween(
                        nextPalette.text_primary.hex,
                        nextPalette.background.hex
                      ),
                      wcag_cta_contrast: contrastBetween(
                        nextPalette.cta_text.hex,
                        nextPalette.cta_background.hex
                      ),
                    };
                  });
                  setDirty(true);
                }}
                className="w-full rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-slate-800 focus:border-indigo-400 focus:outline-none"
              >
                <option value="light">Light</option>
                <option value="dark">Dark</option>
                <option value="mixed">Mixed</option>
              </select>
            </label>
          </div>
        </div>

        {/* Voice, Guardrails & Learned Preferences */}
        <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Volume2 className="h-4 w-4 text-slate-700" />
              <h3 className="text-sm font-semibold text-slate-900">Voice & Copy Guardrails</h3>
            </div>
            <div className="flex gap-1.5 text-[11px] text-slate-500">
              <span>Emoji: {draft.voice.emoji_policy}</span>
              <span>·</span>
              <span>Exclamations: {draft.voice.exclamation_policy}</span>
            </div>
          </div>

          <p className="text-xs leading-relaxed text-slate-600">{draft.voice.persona_summary}</p>

          <div>
            <div className="mb-1.5 text-xs font-medium text-slate-700">Tone Pillars</div>
            <div className="flex flex-wrap gap-1.5">
              {draft.voice.tone_pillars.map((pillar, i) => (
                <span
                  key={i}
                  className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs text-slate-700"
                >
                  {pillar}
                </span>
              ))}
            </div>
          </div>

          <div>
            <div className="mb-1.5 text-xs font-medium text-slate-700">Forbidden Patterns</div>
            <div className="flex flex-wrap gap-1.5">
              {draft.voice.forbidden_patterns.map((rule, i) => (
                <span
                  key={i}
                  className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-xs text-rose-700"
                >
                  {rule}
                  <button
                    type="button"
                    onClick={() => handleRemoveForbidden(i)}
                    className="hover:text-rose-900"
                    title="Remove rule"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              ))}
            </div>
            <div className="mt-2 flex gap-2">
              <input
                type="text"
                value={newForbidden}
                onChange={(e) => setNewForbidden(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    handleAddForbidden();
                  }
                }}
                placeholder="Add forbidden phrase or rule..."
                className="flex-1 rounded-md border border-slate-200 px-2.5 py-1 text-xs focus:border-indigo-400 focus:outline-none"
              />
              <button
                type="button"
                onClick={handleAddForbidden}
                className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                Add
              </button>
            </div>
          </div>

          {draft.learned_preferences.length > 0 && (
            <div className="rounded-lg border border-indigo-200 bg-indigo-50/50 p-3">
              <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-indigo-900">
                <Sparkles className="h-3.5 w-3.5" />
                Learned Preferences from Studio ({draft.learned_preferences.length})
              </div>
              <ul className="space-y-1.5">
                {draft.learned_preferences.map((pref) => (
                  <li
                    key={pref.pref_id}
                    className="flex items-center justify-between gap-2 text-xs text-indigo-900"
                  >
                    <span>
                      <span className="mr-1.5 rounded bg-white px-1.5 py-0.5 text-[10px] font-semibold uppercase text-indigo-700">
                        {pref.category}
                      </span>
                      {pref.rule}
                    </span>
                    <button
                      type="button"
                      onClick={() => onDeletePreference(pref.pref_id)}
                      className="text-indigo-400 hover:text-rose-600"
                      title="Delete learned preference"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {/* Verified Asset Catalog */}
        <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <ImageIcon className="h-4 w-4 text-slate-700" />
              <h3 className="text-sm font-semibold text-slate-900">
                Verified Assets ({draft.assets.length})
              </h3>
            </div>
            <span className="text-xs text-slate-500">Only verified URLs are allowed in emails</span>
          </div>

          {draft.assets.length === 0 ? (
            <p className="rounded-lg border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
              No high-resolution images detected. The agent will craft clean editorial typographic layouts.
            </p>
          ) : (
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
              {draft.assets.slice(0, 9).map((asset) => (
                <div
                  key={asset.asset_id}
                  className="overflow-hidden rounded-lg border border-slate-200 bg-slate-50"
                >
                  <div className="flex h-24 items-center justify-center bg-slate-100/70 p-2">
                    <img
                      src={asset.url}
                      alt={asset.alt_text || asset.role}
                      className="max-h-full max-w-full object-contain"
                      loading="lazy"
                    />
                  </div>
                  <div className="flex items-center justify-between border-t border-slate-200 bg-white px-2 py-1 text-[10px]">
                    <span className="font-semibold uppercase text-slate-700">{asset.role}</span>
                    <span className="truncate text-slate-400">
                      {asset.width && asset.height ? `${asset.width}x${asset.height}` : asset.source}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          )}

          {draft.navigation_links.length > 0 && (
            <div className="pt-1">
              <div className="mb-1 flex items-center justify-between text-xs font-medium text-slate-600">
                <span>Extracted Brand Links ({draft.navigation_links.length})</span>
                {draft.navigation_links.length > 10 && (
                  <button
                    type="button"
                    onClick={() => setShowAllLinks((v) => !v)}
                    className="text-[11px] font-medium text-indigo-600 hover:underline"
                  >
                    {showAllLinks ? "Show less" : `Show all (${draft.navigation_links.length})`}
                  </button>
                )}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {(showAllLinks ? draft.navigation_links : draft.navigation_links.slice(0, 10)).map((nav, i) => (
                  <a
                    key={i}
                    href={nav.url}
                    target="_blank"
                    rel="noreferrer"
                    className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] text-slate-600 hover:border-indigo-300 hover:text-indigo-700"
                    title={nav.url}
                  >
                    {nav.label}
                  </a>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
