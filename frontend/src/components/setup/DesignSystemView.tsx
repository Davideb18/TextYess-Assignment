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

function cleanPrimaryFontFamily(fontName: string): string {
  return (fontName || "").split(",")[0].replace(/["']/g, "").trim();
}

function stackForFont(fontName: string, fallbackStack: string): string {
  const primary = cleanPrimaryFontFamily(fontName);
  if (!primary) return fallbackStack;
  const preset = FONT_PRESETS.find((p) => p.name.toLowerCase() === primary.toLowerCase());
  if (preset) return preset.stack;
  if (["sans-serif", "serif", "monospace", "system-ui"].includes(primary.toLowerCase())) {
    return fallbackStack;
  }
  return `'${primary}', ${fallbackStack}`;
}

const SOURCE_PRECEDENCE_RANK: Record<SourceType, number> = {
  user_override: 100,
  brand_guideline_pdf: 80,
  past_email_html: 60,
  uploaded_image: 50,
  live_website: 40,
  inferred: 10,
};

const NAMED_CSS_COLORS: Record<string, string> = {
  white: "#FFFFFF",
  black: "#000000",
  navy: "#000080",
  charcoal: "#313332",
  ivory: "#FFFFF0",
  cream: "#FAF7F2",
  gray: "#808080",
  grey: "#808080",
  red: "#DC2626",
  blue: "#2563EB",
};

function expandHexIfValid(raw: string): string | null {
  const cleaned = raw.trim();
  if (/^#[0-9a-fA-F]{6}$/.test(cleaned)) return cleaned.toUpperCase();
  if (/^#[0-9a-fA-F]{3}$/.test(cleaned)) {
    const [, r, g, b] = cleaned;
    return `#${r}${r}${g}${g}${b}${b}`.toUpperCase();
  }
  return null;
}

function resolveCssColorForPalette(rawVal: string, fallbackBgHex: string): string | null {
  const trimmed = (rawVal || "").trim();
  if (!trimmed) return null;

  const hex6 = trimmed.match(/#[0-9a-fA-F]{6}\b/)?.[0];
  if (hex6) return hex6.toUpperCase();

  const hex3 = trimmed.match(/#[0-9a-fA-F]{3}\b/)?.[0];
  if (hex3) return expandHexIfValid(hex3);

  const rgbMatch = trimmed.match(
    /rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*([0-9.]+))?\s*\)/i
  );
  if (rgbMatch) {
    const alpha = rgbMatch[4] !== undefined ? parseFloat(rgbMatch[4]) : 1;
    if (alpha < 0.15) return fallbackBgHex.toUpperCase();
    const clamp = (n: number) => Math.max(0, Math.min(255, n));
    const [r, g, b] = [
      clamp(parseInt(rgbMatch[1], 10)),
      clamp(parseInt(rgbMatch[2], 10)),
      clamp(parseInt(rgbMatch[3], 10)),
    ];
    return `#${[r, g, b].map((c) => c.toString(16).padStart(2, "0")).join("")}`.toUpperCase();
  }

  const lower = trimmed.toLowerCase();
  if (
    lower.includes("transparent") ||
    lower.includes("ghost") ||
    lower.includes("outline") ||
    lower === "none"
  ) {
    return fallbackBgHex.toUpperCase();
  }

  for (const [name, hex] of Object.entries(NAMED_CSS_COLORS)) {
    if (new RegExp(`\\b${name}\\b`, "i").test(lower)) {
      return hex;
    }
  }
  return null;
}

function hexLuminance(hex: string): number {
  const expanded = expandHexIfValid(hex);
  if (!expanded) return 0.5;
  const clean = expanded.slice(1);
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

function pickReadableColor(bgHex: string, preferredCandidates: string[]): string {
  const pool = [...preferredCandidates, "#111111", "#FFFFFF", "#000000"];
  for (const cand of pool) {
    const valid = cand ? expandHexIfValid(cand) : null;
    if (valid && contrastBetween(valid, bgHex) >= 4.5) {
      return valid;
    }
  }
  return contrastBetween("#000000", bgHex) >= contrastBetween("#FFFFFF", bgHex)
    ? "#000000"
    : "#FFFFFF";
}

function enforceReadableContrast(
  palette: PaletteSpec,
  changedKey: keyof Omit<PaletteSpec, "theme_mode">,
  companionSource: SourceType = "user_override"
): PaletteSpec {
  const next: PaletteSpec = { ...palette };
  if (changedKey === "cta_background") {
    if (contrastBetween(next.cta_text.hex, next.cta_background.hex) < 4.5) {
      const ctaIsDark = hexLuminance(next.cta_background.hex) < 0.25;
      const fixed = pickReadableColor(
        next.cta_background.hex,
        ctaIsDark
          ? ["#FFFFFF", "#F5F5F7", next.primary.hex, next.text_primary.hex, "#000000"]
          : [next.primary.hex, next.text_primary.hex, "#111111", "#000000", "#FFFFFF"]
      );
      next.cta_text = { ...next.cta_text, hex: fixed, source: companionSource };
    }
  } else if (changedKey === "cta_text") {
    if (contrastBetween(next.cta_text.hex, next.cta_background.hex) < 4.5) {
      const fgIsDark = hexLuminance(next.cta_text.hex) < 0.25;
      const fixedBg = pickReadableColor(
        next.cta_text.hex,
        fgIsDark
          ? [next.background.hex, "#FFFFFF", "#F5F5F7", next.primary.hex]
          : [next.primary.hex, "#111111", "#000000", next.background.hex]
      );
      next.cta_background = { ...next.cta_background, hex: fixedBg, source: companionSource };
    }
  } else if (changedKey === "background") {
    if (contrastBetween(next.text_primary.hex, next.background.hex) < 4.5) {
      const bgIsDark = hexLuminance(next.background.hex) < 0.25;
      const fixedPrimary = pickReadableColor(
        next.background.hex,
        bgIsDark ? ["#F5F5F7", "#FFFFFF", "#141414"] : ["#141414", "#111111", "#FFFFFF"]
      );
      next.text_primary = { ...next.text_primary, hex: fixedPrimary, source: companionSource };
    }
    if (contrastBetween(next.text_muted.hex, next.background.hex) < 3.5) {
      next.text_muted = {
        ...next.text_muted,
        hex: hexLuminance(next.background.hex) > 0.35 ? "#5E626A" : "#A1A6B3",
        source: companionSource,
      };
    }
    if (contrastBetween(next.cta_text.hex, next.cta_background.hex) < 4.5) {
      const ctaIsDark = hexLuminance(next.cta_background.hex) < 0.25;
      const fixedCtaText = pickReadableColor(
        next.cta_background.hex,
        ctaIsDark
          ? ["#FFFFFF", "#F5F5F7", next.primary.hex, next.text_primary.hex]
          : [next.primary.hex, next.text_primary.hex, "#111111", "#FFFFFF"]
      );
      next.cta_text = { ...next.cta_text, hex: fixedCtaText, source: companionSource };
    }
  } else if (changedKey === "text_primary") {
    if (contrastBetween(next.text_primary.hex, next.background.hex) < 4.5) {
      const fixedBg = pickReadableColor(next.text_primary.hex, ["#FFFFFF", "#0E0F12"]);
      next.background = { ...next.background, hex: fixedBg, source: companionSource };
    }
  }
  return next;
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
    if (contrastBetween(palette.cta_background.hex, "#0E0F12") < 2.2) {
      const nextCtaBg =
        contrastBetween(palette.accent.hex, "#0E0F12") >= 2.5 ? palette.accent.hex : "#FFFFFF";
      updated.cta_background = { ...palette.cta_background, hex: nextCtaBg, source: "user_override" };
    }
    updated.cta_text = {
      ...palette.cta_text,
      hex: pickReadableColor(updated.cta_background.hex, [
        updated.cta_text.hex,
        "#0E0F12",
        "#FFFFFF",
        "#000000",
      ]),
      source: "user_override",
    };
  } else if (nextMode === "light" && bgLum < 0.35) {
    updated.background = { ...palette.background, hex: "#FFFFFF", source: "user_override" };
    updated.surface = { ...palette.surface, hex: "#F6F6F4", source: "user_override" };
    updated.text_primary = { ...palette.text_primary, hex: "#141414", source: "user_override" };
    updated.text_muted = { ...palette.text_muted, hex: "#5E626A", source: "user_override" };
    updated.border = { ...palette.border, hex: "#E2E4E8", source: "user_override" };
    if (contrastBetween(palette.cta_background.hex, "#FFFFFF") < 2.2) {
      const nextCtaBg =
        contrastBetween(palette.primary.hex, "#FFFFFF") >= 3.0
          ? palette.primary.hex
          : contrastBetween(palette.accent.hex, "#FFFFFF") >= 3.0
            ? palette.accent.hex
            : "#141414";
      updated.cta_background = { ...palette.cta_background, hex: nextCtaBg, source: "user_override" };
    }
    updated.cta_text = {
      ...palette.cta_text,
      hex: pickReadableColor(updated.cta_background.hex, [
        updated.cta_text.hex,
        "#FFFFFF",
        "#141414",
        "#000000",
      ]),
      source: "user_override",
    };
  } else if (nextMode === "mixed") {
    // Mixed mode pairs a clean reading canvas with a contrasting editorial surface card
    if (bgLum < 0.35) {
      updated.surface = { ...palette.surface, hex: "#22252E", source: "user_override" };
    } else {
      updated.surface = { ...palette.surface, hex: "#EAE5DC", source: "user_override" };
    }
    updated.text_primary = {
      ...updated.text_primary,
      hex: pickReadableColor(updated.background.hex, [
        updated.text_primary.hex,
        "#141414",
        "#F5F5F7",
      ]),
      source: "user_override",
    };
    updated.cta_text = {
      ...updated.cta_text,
      hex: pickReadableColor(updated.cta_background.hex, [
        updated.cta_text.hex,
        updated.primary.hex,
        "#FFFFFF",
        "#141414",
        "#000000",
      ]),
      source: "user_override",
    };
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
    return code === "it"
      ? "Informale (tu)"
      : code === "fr"
        ? "Informel (tu)"
        : code === "es"
          ? "Informal (tú)"
          : code === "de"
            ? "Informell (du)"
            : "Casual / Direct";
  }
  if (formality === "formal_lei_vous") {
    return code === "it"
      ? "Formale (Lei)"
      : code === "fr"
        ? "Formel (vous)"
        : code === "es"
          ? "Formal (usted)"
          : code === "de"
            ? "Formell (Sie)"
            : "Formal";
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
      const normalized = expandHexIfValid(hex);
      const rawPalette: PaletteSpec = {
        ...prev.palette,
        [key]: {
          ...prev.palette[key],
          hex: normalized ?? hex.toUpperCase(),
          source: "user_override" as const,
        },
      };
      // Only auto-adapt companion colors when background/cta_background is a complete valid hex
      const nextPalette =
        normalized && (key === "background" || key === "cta_background")
          ? enforceReadableContrast(rawPalette, key, "user_override")
          : rawPalette;
      return {
        ...prev,
        palette: nextPalette,
        wcag_body_contrast: normalized
          ? contrastBetween(nextPalette.text_primary.hex, nextPalette.background.hex)
          : prev.wcag_body_contrast,
        wcag_cta_contrast: normalized
          ? contrastBetween(nextPalette.cta_text.hex, nextPalette.cta_background.hex)
          : prev.wcag_cta_contrast,
      };
    });
    setDirty(true);
  };

  const handleFlipConflict = (conflictId: string) => {
    setDraft((prev) => {
      const target = prev.conflicts.find((c) => c.conflict_id === conflictId);
      if (!target) return prev;

      let updatedPalette: PaletteSpec = { ...prev.palette };
      let updatedTypography = prev.typography;
      let updatedButtonStyle = prev.button_style;
      let updatedLayout = prev.layout;

      const lowerPath = target.field_path.toLowerCase().trim();
      const segments = lowerPath.replace(/\.hex$/, "").split(/[./]/);
      const nextValRaw = target.overridden_value.trim();
      const nextSrc = target.overridden_source;

      // 1. Exact token matching for palette conflicts (never confusing cta_background with background)
      const matchedPaletteField =
        PALETTE_FIELDS.find((f) => segments.includes(f.key)) ||
        (lowerPath.startsWith("palette.") || lowerPath.startsWith("color")
          ? [...PALETTE_FIELDS]
              .sort((a, b) => b.key.length - a.key.length)
              .find((f) => lowerPath.includes(f.key))
          : undefined);

      if (matchedPaletteField) {
        const resolvedHex = resolveCssColorForPalette(nextValRaw, updatedPalette.background.hex);
        if (resolvedHex) {
          updatedPalette[matchedPaletteField.key] = {
            ...updatedPalette[matchedPaletteField.key],
            hex: resolvedHex,
            source: nextSrc,
          };
          updatedPalette = enforceReadableContrast(
            updatedPalette,
            matchedPaletteField.key,
            nextSrc
          );
        }
      } else if (
        lowerPath.startsWith("button") ||
        lowerPath.includes("border_radius") ||
        lowerPath.includes("padding_")
      ) {
        // Supports single-field conflicts (e.g. button_style.border_radius_px) AND composite
        // geometry conflicts (e.g. "padding 14px 28px, uppercase, letter-spacing 1px").
        let nextBtn = { ...prev.button_style, source: nextSrc };
        const lowVal = nextValRaw.toLowerCase();

        if (lowerPath.includes("radius")) {
          const radNum = nextValRaw.match(/(\d+)/);
          if (radNum) {
            nextBtn.border_radius_px = Math.max(0, Math.min(50, parseInt(radNum[1], 10)));
          }
        } else {
          const inlineRad = nextValRaw.match(/radius[:\s]+(\d+)/i);
          if (inlineRad) {
            nextBtn.border_radius_px = Math.max(0, Math.min(50, parseInt(inlineRad[1], 10)));
          }
        }

        const padMatch = nextValRaw.match(/padding(?:[:\s]+)(\d+)\s*px(?:\s+(\d+)\s*px)?/i);
        if (padMatch) {
          const pv = Math.max(6, Math.min(32, parseInt(padMatch[1], 10)));
          const ph = padMatch[2]
            ? Math.max(12, Math.min(64, parseInt(padMatch[2], 10)))
            : Math.max(12, Math.min(64, pv));
          nextBtn = { ...nextBtn, padding_v_px: pv, padding_h_px: ph };
        } else if (lowerPath.includes("padding_v") || lowerPath.includes("padding_h")) {
          const nums = Array.from(nextValRaw.matchAll(/(\d+)/g)).map((m) => parseInt(m[1], 10));
          if (nums.length >= 1) {
            if (lowerPath.includes("padding_h") && !lowerPath.includes("padding_v")) {
              nextBtn.padding_h_px = Math.max(12, Math.min(64, nums[0]));
            } else {
              nextBtn.padding_v_px = Math.max(6, Math.min(32, nums[0]));
              if (nums.length >= 2) {
                nextBtn.padding_h_px = Math.max(12, Math.min(64, nums[1]));
              }
            }
          }
        }

        if (
          lowerPath.includes("text_transform") ||
          lowerPath.includes("case") ||
          /\b(uppercase|capitalize|lowercase)\b/i.test(lowVal) ||
          /text-transform\s*:?\s*none/i.test(lowVal)
        ) {
          nextBtn.text_transform = lowVal.includes("uppercase")
            ? "uppercase"
            : lowVal.includes("capitalize")
              ? "capitalize"
              : "none";
        }

        const lsNum = nextValRaw.match(/(?:letter-spacing|tracking)[:\s]+([0-9.]+)\s*px/i);
        if (lsNum) {
          nextBtn.letter_spacing_px = Math.max(0, Math.min(4, parseFloat(lsNum[1])));
        } else if (/(?:letter-spacing|tracking)[:\s]+(?:normal|0\b)/i.test(lowVal)) {
          nextBtn.letter_spacing_px = 0;
        } else if (lowerPath.includes("letter_spacing")) {
          const num = nextValRaw.match(/([0-9.]+)/);
          nextBtn.letter_spacing_px = num ? Math.max(0, Math.min(4, parseFloat(num[1]))) : 0;
        }

        updatedButtonStyle = nextBtn;
      } else if (
        lowerPath.startsWith("typography") ||
        lowerPath.includes("base_size") ||
        lowerPath.includes("line_height") ||
        lowerPath.includes("heading_font") ||
        lowerPath.includes("body_font")
      ) {
        let nextTypo = { ...prev.typography, source: nextSrc };

        if (lowerPath.includes("heading_font")) {
          const cleanFont = cleanPrimaryFontFamily(nextValRaw.split("(")[0]);
          if (cleanFont) {
            nextTypo = {
              ...nextTypo,
              heading_font: cleanFont,
              email_safe_heading_stack: stackForFont(cleanFont, "Georgia, 'Times New Roman', serif"),
            };
          }
        } else if (lowerPath.includes("body_font")) {
          const cleanFont = cleanPrimaryFontFamily(nextValRaw.split("(")[0]);
          if (cleanFont) {
            nextTypo = {
              ...nextTypo,
              body_font: cleanFont,
              email_safe_body_stack: stackForFont(cleanFont, "'Helvetica Neue', Arial, sans-serif"),
            };
          }
        } else {
          // Handles single base_size_px / line_height AND composite "15px / 1.6 line-height" or "14px / 20px"
          if (lowerPath.includes("line_height") && !lowerPath.includes("base_size")) {
            const floatMatch = nextValRaw.match(/(\d+(?:\.\d+)?)/);
            if (floatMatch) {
              const rawLh = parseFloat(floatMatch[1]);
              const normalizedLh =
                rawLh > 3 ? Math.round((rawLh / nextTypo.base_size_px) * 100) / 100 : rawLh;
              nextTypo.line_height = Math.max(1.1, Math.min(2.2, normalizedLh));
            }
          } else {
            const sizeMatch = nextValRaw.match(/(\d+)\s*(?:px)?/i);
            if (sizeMatch) {
              nextTypo.base_size_px = Math.max(12, Math.min(22, parseInt(sizeMatch[1], 10)));
            }
            const slashPart = nextValRaw.split("/")[1] || "";
            const lhMatch =
              slashPart.match(/(\d+(?:\.\d+)?)\s*(px)?/i) ||
              nextValRaw.match(/line[-\s]?height[:\s]+(\d+(?:\.\d+)?)\s*(px)?/i);
            if (lhMatch) {
              const rawLh = parseFloat(lhMatch[1]);
              const isPx = Boolean(lhMatch[2]) || rawLh > 3;
              const normalizedLh = isPx
                ? Math.round((rawLh / nextTypo.base_size_px) * 100) / 100
                : rawLh;
              nextTypo.line_height = Math.max(1.1, Math.min(2.2, normalizedLh));
            }
          }
        }
        updatedTypography = nextTypo;
      } else if (lowerPath.includes("card_radius")) {
        const numMatch = nextValRaw.match(/(\d+)/);
        if (numMatch) {
          updatedLayout = {
            ...prev.layout,
            card_radius_px: Math.max(0, Math.min(32, parseInt(numMatch[1], 10))),
          };
        }
      } else if (lowerPath.includes("email_width")) {
        const numMatch = nextValRaw.match(/(\d{3})/);
        if (numMatch) {
          updatedLayout = {
            ...prev.layout,
            email_width_px: Math.max(540, Math.min(680, parseInt(numMatch[1], 10))),
          };
        }
      }

      // Preserve true provenance on both sides by swapping winning <-> overridden.
      // When the user flips back to the canonical higher-precedence source, clear resolved_by_user
      // so the original explanation and badges return cleanly without stale override text.
      const updatedConflicts = prev.conflicts.map((c) => {
        if (c.conflict_id !== conflictId) return c;
        const newWinSrc = c.overridden_source;
        const newOverSrc = c.winning_source;
        const isOverrideAgainstPrecedence =
          SOURCE_PRECEDENCE_RANK[newWinSrc] < SOURCE_PRECEDENCE_RANK[newOverSrc];
        return {
          ...c,
          winning_source: newWinSrc,
          winning_value: c.overridden_value,
          overridden_source: newOverSrc,
          overridden_value: c.winning_value,
          resolved_by_user: isOverrideAgainstPrecedence,
        };
      });

      return {
        ...prev,
        palette: updatedPalette,
        typography: updatedTypography,
        button_style: updatedButtonStyle,
        layout: updatedLayout,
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
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Palette className="h-4 w-4 shrink-0 text-slate-700" />
              <h3 className="whitespace-nowrap text-sm font-semibold text-slate-900">
                Color Palette (Editable)
              </h3>
            </div>
            <div className="flex items-center gap-1.5 text-xs">
              <span
                className={`whitespace-nowrap rounded-md px-2 py-0.5 font-medium ${
                  draft.wcag_body_contrast >= 4.5
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-amber-50 text-amber-700"
                }`}
              >
                Body {draft.wcag_body_contrast}:1
              </span>
              <span
                className={`whitespace-nowrap rounded-md px-2 py-0.5 font-medium ${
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
                      value={expandHexIfValid(token.hex) ?? "#000000"}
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
            <div className="mb-2.5 flex items-center justify-between gap-2">
              <span
                className="inline-block rounded border px-2 py-0.5 font-mono text-[10px] font-medium uppercase tracking-wider transition-colors"
                style={{
                  backgroundColor: draft.palette.surface.hex,
                  borderColor: draft.palette.border.hex,
                  color: pickReadableColor(draft.palette.surface.hex, [
                    draft.palette.text_muted.hex,
                    draft.palette.text_primary.hex,
                  ]),
                }}
              >
                {draft.palette.theme_mode} · surface {draft.palette.surface.hex}
              </span>
              <span
                className="font-mono text-[10px]"
                style={{ color: draft.palette.text_muted.hex }}
              >
                {draft.typography.base_size_px}px / {draft.typography.line_height}
              </span>
            </div>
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
              className="mt-2"
              style={{
                fontFamily: draft.typography.email_safe_body_stack,
                fontSize: `${Math.min(18, Math.max(13, draft.typography.base_size_px - 1))}px`,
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
                  border:
                    contrastBetween(
                      draft.palette.cta_background.hex,
                      draft.palette.background.hex
                    ) < 1.4
                      ? `1.5px solid ${draft.palette.cta_text.hex}`
                      : "none",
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
                  const clamped = Math.max(0, Math.min(50, Math.round(Number(e.target.value) || 0)));
                  setDraft((p) => ({
                    ...p,
                    button_style: {
                      ...p.button_style,
                      border_radius_px: clamped,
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
                  <div
                    className={`flex h-24 items-center justify-center p-2 ${
                      asset.visual_tone === "light_on_transparent" ||
                      (asset.role === "logo" &&
                        !asset.visual_tone &&
                        hexLuminance(draft.palette.background.hex) < 0.22)
                        ? "bg-slate-900"
                        : "bg-slate-100/70"
                    }`}
                  >
                    <img
                      src={asset.url}
                      alt={asset.alt_text || asset.role}
                      className="max-h-full max-w-full object-contain"
                      loading="lazy"
                    />
                  </div>
                  <div className="flex items-center justify-between gap-1.5 border-t border-slate-200 bg-white px-2 py-1 text-[10px]">
                    <span className="shrink-0 font-semibold uppercase text-slate-700">{asset.role}</span>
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
