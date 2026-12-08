export type SourceType =
  | "user_override"
  | "brand_guideline_pdf"
  | "past_email_html"
  | "uploaded_image"
  | "live_website"
  | "inferred";

export interface ColorToken {
  hex: string;
  usage_note: string;
  source: SourceType;
}

export interface PaletteSpec {
  theme_mode: "light" | "dark" | "mixed";
  background: ColorToken;
  surface: ColorToken;
  primary: ColorToken;
  secondary: ColorToken;
  accent: ColorToken;
  text_primary: ColorToken;
  text_muted: ColorToken;
  cta_background: ColorToken;
  cta_text: ColorToken;
  border: ColorToken;
}

export interface TypographySpec {
  heading_font: string;
  body_font: string;
  web_font_import_url: string | null;
  email_safe_heading_stack: string;
  email_safe_body_stack: string;
  heading_weight: string;
  heading_case: "none" | "uppercase" | "capitalize";
  base_size_px: number;
  line_height: number;
  source: SourceType;
}

export interface ButtonStyleSpec {
  border_radius_px: number;
  padding_v_px: number;
  padding_h_px: number;
  text_transform: "none" | "uppercase" | "capitalize";
  font_weight: string;
  letter_spacing_px: number;
  border_width_px: number;
  source: SourceType;
}

export interface LayoutStyleSpec {
  email_width_px: number;
  density: "airy" | "balanced" | "compact";
  card_radius_px: number;
  visual_style_summary: string;
  header_style: "centered_logo" | "left_logo_nav" | "minimal_wordmark";
  footer_notes: string;
}

export interface VoiceProfile {
  primary_language: string;
  formality: "informal_tu" | "formal_lei_vous" | "neutral";
  persona_summary: string;
  tone_pillars: string[];
  preferred_vocabulary: string[];
  forbidden_patterns: string[];
  real_copy_examples: string[];
  cta_style_examples: string[];
  emoji_policy: "never" | "sparingly" | "frequent";
  exclamation_policy: "never" | "sparingly" | "frequent";
  source: SourceType;
}

export interface SourceConflict {
  conflict_id: string;
  field_path: string;
  winning_source: SourceType;
  winning_value: string;
  overridden_source: SourceType;
  overridden_value: string;
  explanation: string;
  resolved_by_user: boolean;
}

export interface BrandAsset {
  asset_id: string;
  role: "logo" | "hero" | "product" | "lifestyle" | "other";
  url: string;
  alt_text: string;
  width: number | null;
  height: number | null;
  visual_tone?: "dark_on_transparent" | "light_on_transparent" | "opaque_or_mixed" | null;
  source: SourceType;
  verified: boolean;
}

export interface LearnedPreference {
  pref_id: string;
  rule: string;
  category: "copy" | "visual" | "structure" | "subject" | "cta";
  learned_from_prompt: string;
  created_at: string;
}

export interface SourceDocumentSummary {
  filename: string;
  doc_type: "brand_guideline_pdf" | "past_email_html" | "uploaded_image";
  size_bytes: number;
  summary: string;
}

export interface DesignSystem {
  brand_id: string;
  website_url: string;
  brand_name: string;
  tagline: string;
  industry: string;
  brand_summary: string;
  palette: PaletteSpec;
  typography: TypographySpec;
  button_style: ButtonStyleSpec;
  layout: LayoutStyleSpec;
  voice: VoiceProfile;
  conflicts: SourceConflict[];
  confidence_level: "high" | "medium" | "low";
  confidence_notes: string;
  suggested_prompts: string[];
  assets: BrandAsset[];
  navigation_links: Array<{ label: string; url: string }>;
  source_documents: SourceDocumentSummary[];
  learned_preferences: LearnedPreference[];
  warnings: string[];
  wcag_body_contrast: number;
  wcag_cta_contrast: number;
  extraction_cost_usd: number;
  extraction_tokens: number;
  extraction_model: string;
  created_at: string;
  updated_at: string;
}

export interface TokenUsage {
  model: string;
  input_tokens: number;
  cached_tokens: number;
  output_tokens: number;
  thought_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
}

export interface EmailEnvelope {
  subject_line: string;
  preheader_text: string;
  from_name_suggestion: string;
  reasoning: string;
  design_rules_applied: string[];
}

export interface BlockReasoning {
  why_visual: string;
  why_copy: string;
  tokens_used: string[];
  brand_citations: string[];
}

export type BlockType =
  | "header"
  | "hero"
  | "body_copy"
  | "offer_banner"
  | "product_grid"
  | "feature_list"
  | "testimonial"
  | "cta_band"
  | "divider"
  | "footer";

export interface EmailBlock {
  block_id: string;
  block_type: BlockType;
  label: string;
  html_fragment: string;
  reasoning: BlockReasoning;
}

export interface QAIssue {
  severity: "error" | "warning" | "info";
  code: string;
  block_id: string | null;
  message: string;
}

export interface QAReport {
  passed: boolean;
  email_width_px: number;
  inline_css_applied: boolean;
  broken_images_replaced: number;
  min_contrast_ratio: number | null;
  horizontal_overflow_px: number | null;
  issues: QAIssue[];
}

export interface EmailDocument {
  version: number;
  envelope: EmailEnvelope;
  blocks: EmailBlock[];
  compiled_html: string;
  qa_report: QAReport;
  updated_at: string;
}

export interface TurnTrace {
  mode: "create" | "patch";
  model: string;
  thought_summary: string;
  ops_applied: string[];
  brand_conflict_notes: string[];
  learned_preferences: string[];
  latency_ms: number;
  usage: TokenUsage;
}

export interface ChatMessage {
  id: string;
  session_id: string;
  role: "user" | "assistant";
  content: string;
  email_version: number | null;
  trace: TurnTrace | null;
  created_at: string;
}

export interface SessionSummary {
  session_id: string;
  brand_id: string;
  title: string;
  current_version: number;
  created_at: string;
  updated_at: string;
}

export interface SessionStateResponse {
  session: SessionSummary;
  brand: DesignSystem;
  messages: ChatMessage[];
  current_document: EmailDocument | null;
  versions: number[];
}

export interface VisualAuditFeedback {
  visual_score_1_to_5: number;
  on_brand: boolean;
  summary: string;
  suggested_fix_prompt: string | null;
  issues: string[];
}

export interface RenderVerificationResult {
  qa_report: QAReport;
  desktop_overflow_px: number;
  mobile_overflow_px: number;
  broken_image_count: number;
  rendered_height_px: number;
  screenshot_data_uri: string | null;
  visual_audit: VisualAuditFeedback | null;
  audit_usage: TokenUsage | null;
}

export interface HealthStatus {
  status: string;
  openrouter_key_configured: boolean;
  brand_model: string;
  create_model: string;
  patch_model: string;
  studio_model: string;
}
