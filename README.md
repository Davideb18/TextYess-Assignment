# Brand Email Agent

An autonomous AI agent that learns a brand's visual and editorial identity once from a website URL and brand documents, then drafts and iteratively edits send-ready, on-brand marketing emails in real time.

---

## 1. How to run it

### Prerequisites
- `uv` (Python 3.12+ managed automatically) — `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Node.js 20+ and `npm`
- One API key: **`OPENROUTER_API_KEY`** from [OpenRouter](https://openrouter.ai/keys) (routes across Google, Anthropic, and OpenAI through one unified key)

### One-command launch
```bash
cp .env.example .env
# Add your OPENROUTER_API_KEY inside .env (or pass it inline)

OPENROUTER_API_KEY=your_key ./run.sh
```
Open `http://127.0.0.1:8000`. The script syncs Python dependencies with `uv`, installs Playwright Chromium on the first run only, builds the React SPA, and starts FastAPI serving both the API and the UI on a single port.

### Useful commands
```bash
make test       # Backend pytest suite (30 tests incl. cross-provider failover, mid-stream resume & Chromium 600px/375px render QA) + frontend tsc & Vite build
make lint       # Ruff static checks across backend/app and backend/tests
make dev        # Hot-reload FastAPI (8000) + Vite dev server (5173)
make showcase   # Run live end-to-end showcase on Velasca (+ conflict PDF) and Nothing and capture screenshots in docs/assets/
```

Sample documents for testing multi-source ingestion and PDF-vs-Website conflict resolution are included in `fixtures/`:
- `fixtures/sample_brand_guideline_conflict.pdf`
- `fixtures/sample_past_email.html`

---

## 2. Product

The app has two screens designed around one workflow: **verify the brand contract once, then iterate on campaigns quickly without losing brand consistency.**

### Screen 1 — Setup & Design System Inspector
1. **Inputs**: A public website URL (required) plus optional drag-and-drop uploads for brand guideline **PDFs**, **past HTML/EML emails**, and **brand/product images** (PNG, JPEG, WebP).
2. **Live extraction progress**: Streams deterministic stages (`validate` -> `documents` -> `harvest` -> `synthesize` -> `finalize`) over SSE with a live elapsed clock so the user sees what the agent is inspecting.
3. **Editable Design System view**: Displays the extracted structured artifact with live color pickers (plus deterministic WCAG body/CTA contrast badges), curated email-safe typography presets updating a live rendered Typography & CTA specimen, tone-of-voice pillars and editable forbidden patterns, verified brand assets, and source badges (`PDF`, `Past Email`, `Website`, `Edited`, `Inferred`).
4. **Source conflict cards**: Whenever a brand guideline PDF disagrees with the live storefront (for example, permanent Heritage Navy `#1E3A5F` and Warm Parchment `#FAF7F2` in a brand book vs. live website defaults), the card explains which source won and lets the user flip it in one click.

### Screen 2 — Email Studio
- **Left pane (Chat + Trace)**: Conversational prompt input, brand-derived prompt suggestions on a blank campaign, a compact bar of automatically learned preferences (removable with one click), live streaming progress per section, and a collapsible **Agent Trace** pill per turn showing `CREATE` vs. `PATCH` mode, OpenRouter reasoning summary, exact operations applied, latency, cached tokens, exact billed USD cost, and resolved model.
- **Right pane (Live Preview + Reasoning)**:
  - **Inbox envelope bar**: `Subject` and `Preview text` update first (~2–3s into generation) with a **"Why this subject?"** toggle directly beneath the subject bar.
  - **Progressive streaming & surgical edits**: New emails appear section by section (`Header` -> `Hero` -> `Offer` -> `Product/Features` -> `CTA` -> `Footer`). Follow-up edits (e.g., *"Make it 30% and add urgency"*) keep the current email visible, highlight only the affected block(s) with an active `Updating...` outline, and morph them in place without resetting the page.
  - **Per-block reasoning & multi-section targeting without clutter**: The preview stays clean like a real inbox. Clicking any section in **Inspect Sections** mode (with a **Test Links** toggle to open CTA URLs in a new tab) opens a focused **Reasoning Card** split into *Visual & Color Decisions*, *Copy, Tone & CTA Decisions*, and *Design System Tokens / Citations* — plus **"Add section to chat edit"** (or `+` on any section pill) to target one or multiple exact `block_id`s in a single patch turn.
  - **Controls**: `600px` Desktop / `375px` Mobile / `Raw HTML` switcher, **Inspect Sections** vs. **Test Links** mode, version history (`v1`, `v2`, ...), live Playwright **Verify Render** check (desktop/mobile overflow + broken images + Chromium capture preview + cross-family visual audit), model selector (`Auto Router`, `Claude Sonnet 5.5`, `Claude Haiku 5.5`, `Gemini 3.5 Flash-Lite`, `GPT-6.1 Terra`, `Gemini 4 Hydrogen`), 1-click Retry on transient errors, and Copy / standalone `.html` download.

### Two contrasting brands tested live
Both brands were extracted, generated, patched across two turns, and verified at `600px` desktop and `375px` mobile in headless Chromium using `make showcase` on OpenRouter:

| Brand | Identity & Language | Live Setup, Studio & Render Outcome |
| :--- | :--- | :--- |
| **Velasca** (`https://it.velasca.com` + `fixtures/sample_brand_guideline_conflict.pdf`) | Warm Italian artisanal footwear, light parchment canvas (`#FAF7F2`), Heritage Navy (`#1E3A5F`), serif headings (`Jomolhari` / `Georgia`), `it` (`Informale tu`) | Setup (`16.0s`, `$0.0064`) detected **2 PDF-vs-Website conflicts** (`#FAF7F2` vs `#FFFFFF`, `#1E3A5F` vs transparent) and applied PDF precedence. Turn 1 (`claude-sonnet-5.5`, `27.9s`, `$0.0622`) built 6 Italian blocks; Turn 2 (`claude-haiku-5.5`, `16.6s`, `$0.0031`) surgically patched 4 ops, emitted a **Brand Guardrail Note**, and saved **2 Learned Preferences**. Render QA: `0px` desktop/mobile overflow, `0` broken images, `5/5` visual fit (`$0.0007`). |
| **Nothing** (`https://nothing.tech`) | Stark monochrome dark-theme consumer tech (`#040404` / `#1C1C1C` / `#FFFFFF` / `#FFC700`), `NType82-Regular`, English direct tone | Setup (`8.4s`, `$0.0049`) extracted `DARK THEME` (`20.5:1` body & CTA contrast) and 10 verified CDN assets. Turn 1 (`claude-sonnet-5.5`, `23.8s`, `$0.0502`) built a 6-block dark audio launch email; Turn 2 (`claude-haiku-5.5`, `10.3s`, `$0.0020`) patched only 3 ops (30% off for final 12h + two-word `SHOP AUDIO` CTA). Render QA: `0px` desktop/mobile overflow, `0` broken images, `5/5` visual fit (`$0.0006`). |

#### Brand 1 — Velasca (Italian Editorial Light Theme + PDF-vs-Website Conflict Resolution)
![Velasca Setup — Design System and Source Conflicts](docs/assets/velasca_setup.png)

![Velasca Studio — Surgical Patch, Brand Guardrail Note, Learned Preferences, and Per-Block Reasoning](docs/assets/velasca_studio.png)

#### Brand 2 — Nothing (Monochrome Dark Theme + Verified Product Assets)
![Nothing Setup — Editable Dark Palette, Live Specimen, and Verified Assets](docs/assets/nothing_setup.png)

![Nothing Studio — Live Dark-Mode Preview and Block Reasoning Inspector](docs/assets/nothing_studio.png)

*Honest visual observation from live capture*: On `Nothing`, the storefront header PNG (`NOTHING (R)`) has dark lettering on a transparent background, making it low-contrast on Nothing's `#040404` dark email header (the storefront itself relies on CSS light bars/inversion). Detecting dark transparent logos via Pillow alpha-channel luminance analysis and wrapping them in a light badge or typographic fallback is tracked directly in Section 6 (`Next`).

### Key product decisions — and what was cut
- **Included (high user value, small surface)**:
  - Editable Design System before entering Studio (prevents garbage-in/garbage-out when a homepage scrape hits a seasonal promo).
  - Explicit source precedence (`User Override > Brand PDF > Past Email > Uploaded Image > Live Website`) with visible conflict cards and 1-click flip.
  - Lightweight **Learning Loop**: recurring style feedback in chat (e.g., *"non usare mai emoji negli oggetti"*) persists as a `LearnedPreference` on the brand and applies automatically to future campaigns.
  - Native brand language + formality detection (`it`/`en`/`fr`/`de`/`es` and `tu` vs. `Lei`) enforced consistently across all Design System copy and generated emails.
  - Deterministic Chromium `600px`/`375px` render verification paired with cross-family visual QA.
- **Cut intentionally**:
  - **Auth, billing, multi-tenancy, cloud deployment**: explicitly out of scope.
  - **Vector database / RAG**: a single brand's DOM telemetry, viewport screenshot, PDF, and past email fit easily inside a 1M-token context during Setup and distill into a ~3KB JSON artifact. Embeddings would add infrastructure and latency without helping single-brand generation.
  - **Drag-and-drop WYSIWYG email builder**: dilutes engineering focus away from conversational editing and agent reliability.
  - **Bulk SMTP / ESP sending**: replaced by clean 1-click standalone `.html` export ready for Klaviyo, SendGrid, or Resend.

---

## 3. Architecture

### Data model
All schemas live in `backend/app/schemas/` using Pydantic v2 and are persisted in SQLite (`WAL` mode, foreign keys enabled, zero external services required):

1. **`DesignSystem`** (`schemas/design_system.py`):
   - `palette`: 10 semantic `ColorToken` entries (`background`, `surface`, `primary`, `secondary`, `accent`, `text_primary`, `text_muted`, `cta_background`, `cta_text`, `border`), each storing `hex`, `usage_note`, and `source` provenance, plus `theme_mode` (`light | dark | mixed`) and deterministic `wcag_body_contrast` / `wcag_cta_contrast`.
   - `typography`: `heading_font`, `body_font`, optional `web_font_import_url`, and email-safe fallback stacks.
   - `button_style` & `layout`: exact CTA `border_radius_px`, padding, casing, `email_width_px` (`600`), and visual density.
   - `voice`: `primary_language`, `formality`, `persona_summary`, `tone_pillars`, `forbidden_patterns`, `real_copy_examples`, `emoji_policy`, `exclamation_policy`.
   - `assets`: verified `BrandAsset` catalog (`logo`, `hero`, `product`, `lifestyle`) with exact URLs and dimensions.
   - `conflicts`: `list[SourceConflict]` recording every source disagreement.
   - `learned_preferences`: `list[LearnedPreference]` accumulated across Studio sessions.
   - *Design note*: `DesignSystemDraft` (the LLM JSON target) is intentionally separated from `DesignSystem` so the model never wastes output tokens generating UUIDs, timestamps, or WCAG contrast math.

2. **`EmailDocument`** (`schemas/email_document.py`):
   - Modeled as `envelope` (`EmailEnvelope`: `subject_line`, `preheader_text`, `from_name_suggestion`, `reasoning`, `design_rules_applied`) + an ordered list of addressable **`EmailBlock`** items (`block_id`, `block_type`, `label`, `html_fragment`, `reasoning: BlockReasoning`).
   - Deterministic `compiled_html` and `qa_report` (`QAReport`) are regenerated on every committed block and persisted per version (`email_versions` table: `v1`, `v2`, ...).

3. **`Session` & `ChatMessage`** (`db.py`):
   - `sessions` binds a campaign conversation to a `brand_id` and `current_version`.
   - `messages` stores user prompts, assistant replies, linked `email_version`, and structured `TurnTrace` telemetry (`mode`, `model`, `thought_summary`, `ops_applied`, `brand_conflict_notes`, `latency_ms`, `TokenUsage`).

### Backend & UI streaming flow
```mermaid
flowchart LR
    U["React Setup / Studio UI"] -- "POST /api/brands/extract (multipart)" --> B["FastAPI Backend"]
    B --> H["Playwright Harvester + Doc Parsers"]
    H -- "DOM styles + JPEG + inline PDF" --> OR1["OpenRouter: Gemini 3.5 Flash-Lite"]
    OR1 --> DB[("SQLite WAL")]
    DB -- "SSE: stage / design_system.ready" --> U

    U -- "POST /api/sessions/{id}/messages" --> S["Studio Agent Harness"]
    S -- "Cached DesignSystem + Current Blocks" --> OR2["OpenRouter Task Router (Sonnet 5.5 / Haiku 5.5)"]
    OR2 -- "NDJSON ops + delta.reasoning" --> P["IncrementalOpParser"]
    P --> C["600px Email Compiler + css-inline"]
    C -- "SSE: block.started / block.committed" --> U
```

### How the UI updates without flickering or clearing on edits
- The backend streams named **Server-Sent Events** (`agent.status`, `thought.delta`, `envelope.updated`, `block.started`, `block.progress`, `block.committed`, `block.removed`, `preference.learned`, `turn.completed`).
- The React preview renders an isolated `<iframe sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox">` (**no `allow-scripts`**, blocking script execution even if hostile HTML were ever generated).
- Rather than overwriting `iframe.srcDoc` on every event (which flashes white and loses scroll position), `EmailPreviewPane.tsx` parses the updated compiled HTML with `DOMParser` and **diffs individual `td[data-block-id]` rows in place**. Untouched blocks are never re-mounted; active blocks pulse during streaming and flash green on commit.

### Why email-client-safe HTML (`600px` tables + inline CSS)
Real inbox clients (Outlook Windows using the Word engine, Gmail forwarding/clipping behavior) break Flexbox/Grid layouts and strip `<style>` blocks on forward. `email_compiler.py` therefore compiles real sendable HTML:
- Centered `<table role="presentation" width="600">` wrapped in Outlook `<!--[if mso]>` ghost tables.
- Hidden preheader spacer (`&zwnj;&nbsp;`) so header links do not leak into inbox previews.
- Dark-mode `<meta name="color-scheme">` aligned to `palette.theme_mode`.
- Deterministic Rust-backed CSS inlining via `css-inline` (`load_remote_stylesheets=False`, `keep_at_rules=True` so `@media (max-width: 620px)` mobile stacking and responsive `max-width: 100%` image/table rules survive).
- Security sanitization (strips `<script>`, `<iframe>`, `on*` handlers, `javascript:` URIs), Gmail 102KB clip-size warning, and a **verified-asset image guard** that replaces any hallucinated `<img src>` URL with a branded typographic fallback card.

---

## 4. Agent

The agent harness is built directly over OpenRouter's unified REST + SSE endpoint (`/api/v1/chat/completions`) using pure async `httpx` in `backend/app/services/openrouter_client.py` — no heavy agent framework and zero opaque SDK retry layers.

### Pipeline steps & tools
1. **Screen 1 — Brand Learning (`url_guard.py` -> `harvester.py` -> `documents.py` -> `brand_analyzer.py`)**:
   - **Deterministic URL & SSRF guard** (`url_guard.py`): normalizes URLs, strips ad-click query noise (`utm_*`, `gclid`, `hsa_*`, `fbclid`), resolves DNS, and blocks private, loopback, and cloud-metadata IP ranges.
   - **Deterministic Web Harvester** (`harvester.py`): headless Chromium aborts third-party ad/analytics trackers and video streams (keeping scrape latency ~4s), dismisses common cookie overlays, runs an in-page script weighting `getComputedStyle` colors by visible pixel area (`width * height`), extracts button geometry, loaded `document.fonts`, a full-page catalog of up to 28 deduplicated brand links (`header`/`nav`, `main`/`section`/`article`, `footer`), and up to 18 verified high-res `<img>` assets (with contextual `alt` fallback from captions/headings), and snaps a compressed viewport JPEG (`<= 800px`). Combining DOM telemetry + screenshot eliminates HEX hallucination and noisy CSS guesswork.
   - **Multi-format Document Parsers** (`documents.py`): encodes PDFs inline via OpenRouter native `file` blocks (`plugins: [{id: "file-parser", pdf: {engine: "native"}}]`) plus `pypdf` text extraction as a deterministic fallback; parses `.html`/`.eml` past campaigns for inline styles, widths, and CTAs; validates/stores uploaded PNG/JPEG/WebP images.
   - **Multimodal Synthesis** (`brand_analyzer.py`): passes compact dereferenced JSON Schema (`DesignSystemDraft`) in prompt + JSON mode (`response_format: {type: "json_object"}` for Google/OpenAI, direct JSON + balanced `{...}` extractor for Anthropic) and validates strictly with Pydantic v2 locally (<1ms, avoiding 25–35s server-side grammar compilation). Deterministic post-processing enforces `SOURCE_PRECEDENCE` on `conflicts[]`, computes exact WCAG 2.1 contrast ratios, and repairs unreadable CTA pairs (`< 3.0:1`).

2. **Screen 2 — Studio Creation, Surgical Patching & Reasoning (`studio_agent.py` + `stream_protocol.py`)**:
   - **Prompt structure**: `system_instruction` holds the static protocol rules plus the compact serialized `DesignSystem` (including up to 16 `verified_assets`, 24 `verified_links` for dynamic AI selection without hardcoded URLs, and `learned_preferences`). On Anthropic routes, `openrouter_client.py` automatically attaches `cache_control: {"type": "ephemeral"}` to the system block for prompt caching across repeated turns.
   - **Mode & target routing**:
     - `create` (first turn): streams `set_envelope`, 5–6 `upsert_block` frames top-to-bottom, and `assistant_message`.
     - `patch` (follow-up turns): receives current `envelope`, ordered `blocks` with their `block_id`s, optional `TARGET LOCK` scope (`target_block_ids` from section selection in the preview), and recent history; emits **only** the changed ops (`set_envelope`, `upsert_block`, `remove_block`), optional `brand_conflict_note`, and optional `learn_preference`.
   - **Incremental NDJSON parser (`stream_protocol.py`)**: character-level brace-balanced scanner extracts top-level JSON objects (tolerating accidental markdown fences or multi-line JSON) and emits `block_started` as soon as `"block_id"` streams past (~40 tokens in) so the preview highlights the section before its HTML finishes.
   - **Reasoning flow**: OpenRouter's normalized `delta.reasoning` streams live into the collapsible chat trace, while every committed block carries structured `BlockReasoning` (`why_visual`, `why_copy`, `tokens_used`, `brand_citations`) rendered on click in the preview pane.

### Task-specialized multi-provider routing & measured cost math
Rather than forcing one model onto every step, the harness routes each task to the model with the best quality/latency/cost profile on OpenRouter, with **3-provider automatic failover** (`google/` ↔ `anthropic/` ↔ `openai/`) and **exact real billed USD cost** captured from OpenRouter's `usage.cost` (`usage: {"include": true}`):

| Step | Primary Model | Cross-Provider Failover Chain | Why this model for this step |
| :--- | :--- | :--- | :--- |
| **1. Brand Setup (Multimodal JSON)** | `google/gemini-3.5-flash-lite` (`$0.30` / `$2.50`) | `claude-haiku-5.5` -> `gpt-6-luna` -> `gemini-3.7-flash` | 1M context, strong native vision + PDF color/layout reading, sub-16s extraction at ~`$0.005–$0.006`. |
| **2. Studio `create` (Full Email)** | `anthropic/claude-sonnet-5.5` (`$2.00` / `$10.00`) | `gpt-6.1-terra` -> `gemini-3.7-flash` -> `claude-haiku-5.5` | Highest editorial copy quality (Italian/English naturalness, restraint, brand voice) and clean nested-table HTML hierarchy. |
| **3. Studio `patch` (Surgical Edit)** | `anthropic/claude-haiku-5.5` (`$0.10` / `$0.50`) | `gemini-3.5-flash-lite` -> `gpt-6-luna` -> `claude-sonnet-5.5` | **20x cheaper** than Sonnet (`$0.002–$0.003` per edit), fast streaming + rich reasoning trace, preserves untouched blocks accurately. |
| **4. `Verify Render` (Visual QA)** | `google/gemini-3.5-flash-lite` (`$0.30` / `$2.50`) | `claude-haiku-5.5` -> `gpt-6-luna` | **Cross-family vision audit** (Google auditing Anthropic HTML avoids same-family blind spots) at ~`$0.0006` per screenshot. |

*Live measured OpenRouter runs (`docs/assets/benchmark_metrics.json`, exact billed `usage.cost`)*:

| Operation | Model | Live Measured Run | Exact Billed Cost (USD) |
| :--- | :--- | :--- | :--- |
| **1 Design System (Website only — Nothing)** | `google/gemini-3.5-flash-lite` | `8.4s` total incl. Chromium (`5,516` in / `1,287` out) | **$0.0049** |
| **1 Design System (Website + PDF — Velasca)** | `google/gemini-3.5-flash-lite` | `16.0s` total incl. Chromium (`6,048` in / `1,842` out, `2` conflicts) | **$0.0064** |
| **1 Full Email (`create`, 6 blocks — Nothing)** | `anthropic/claude-sonnet-5.5` | `23.8s` streamed (`3,139` in / `4,244` out, `7` ops) | **$0.0502** |
| **1 Full Email (`create`, 6 blocks — Velasca)** | `anthropic/claude-sonnet-5.5` | `27.9s` streamed (`3,375` in / `5,381` out, `7` ops) | **$0.0622** |
| **1 Surgical Patch (`patch`, 3 ops — Nothing)** | `anthropic/claude-haiku-5.5` | `10.3s` streamed (`6,624` in / `2,578` out / `675` thought) | **$0.0020** |
| **1 Surgical Patch + Learning Loop (4 ops — Velasca)** | `anthropic/claude-haiku-5.5` | `16.6s` streamed (`7,973` in / `4,490` out / `1,028` thought) | **$0.0031** |
| **1 `Verify Render` (Chromium + cross-family QA)** | Playwright + `google/gemini-3.5-flash-lite` | `0px` desktop/mobile overflow, `0` broken imgs, `5/5` fit | **$0.0006** |

Total measured spend for **both full end-to-end brand showcases combined** (2 Setups + 2 full emails + 2 surgical edits + 2 Chromium visual audits): **`$0.1301`**. Costly frontier models (`claude-opus-5.5`, `gpt-6.2-astra`, `gemini-4-carbon`) are intentionally excluded from automatic failover to prevent budget spikes.

### Failure handling
| Failure mode | Behavior |
| :--- | :--- |
| **Website blocks Chromium (403 / 429 / anti-bot / 12s timeout)** | Never attempts CAPTCHA bypass. Falls back cleanly to static `httpx` HTML/OpenGraph/JSON-LD extraction + uploaded documents and displays a clear warning banner in Screen 1. |
| **Sparse website with minimal content** | Lowers `confidence_level` to `"low"`, labels inferred tokens explicitly as `source: "inferred"`, and lets the user edit tokens in Screen 1 before generating emails. |
| **Provider `429` / `502` / `503` / timeout** | Zero hidden SDK retries. Strict per-call watchdogs (`18–26s` first token, `22s` idle) surface failures immediately and switch across **independent providers** (`0.3s` hop delay) while streaming live `agent.status` updates to the UI. |
| **Stream drops mid-email after partial blocks** | Already-committed blocks remain rendered. The failover provider receives a `MID-STREAM RESUME` instruction listing committed `block_id`s to emit only the remaining blocks without duplicates; if all fallbacks drop before footer, a deterministic on-brand unsubscribe footer is appended. |
| **Provider rejects inline PDF attachment (HTTP 400)** | Automatically strips the binary `file` part on the next attempt and completes synthesis cleanly using the `pypdf` extracted text + hex telemetry already present in `EVIDENCE`. |
| **Hallucinated image URL or unsafe HTML** | Deterministic compiler strips `<script>`/`on*`/`javascript:` and replaces unverified `<img src>` URLs with a branded typographic fallback card. |
| **User prompt conflicts with brand rules** | Honors factual promo details (discount %, real deadline) while protecting palette and `forbidden_patterns`, emitting a visible `brand_conflict_note` in chat. |
| **User cancels mid-stream (`Stop` button)** | `AbortController` closes the SSE stream cleanly; the last saved SQLite version remains untouched. |

---

## 5. Evaluation plan (Design only)

### What "good" means (4 orthogonal metric groups)
An e-commerce marketing email is shippable only if it passes **both** deterministic engineering invariants and brand-level editorial judgment. Deterministic code handles every measurable rule (zero variance, zero cost), while a calibrated cross-family model judge evaluates subjective craft:

| Dimension | Metrics | Computation Method | Target Bar |
| :--- | :--- | :--- | :--- |
| **1. Technical Renderability** | Desktop `600px` overflow (`0px`), Mobile `375px` overflow (`<=4px`), `0` broken images, `100%` CSS inlined, `<102KB` Gmail clip size, `0` unsafe tags | **100% Deterministic** (Playwright Chromium + `email_compiler` QA) | **100% pass** (hard gate) |
| **2. Design System Fidelity** | (a) Palette HEX compliance (% of rendered fills/text within extracted palette), WCAG AA contrast `>=4.5:1`, zero `forbidden_patterns` violations; (b) Visual hierarchy & brand alignment | **Hybrid**: Deterministic CSS/regex/WCAG audit + **cross-family multimodal judge (`openai/gpt-6.1-terra`)** rubric (`1–5` over rendered PNG + Design System JSON) | Det >= 95%, Visual >= 4.0/5 |
| **3. Prompt & Surgical Edit Faithfulness** | (a) Factual requirements present (exact discount %, deadline, target language); (b) **Patch locality**: on follow-up edits, untouched `block_id`s have `0` unintended DOM diff | **Hybrid**: Deterministic assertions + block-level AST diff + **binary judge checklists (`pass/fail`)** per prompt requirement | Locality 100%, Constraints >= 95% |
| **4. Copy, Voice & Reasoning Quality** | Native fluency & formality (`tu`/`Lei`/`vous`/`Sie`), voice alignment to brand copy samples, and whether each block's `BlockReasoning` genuinely reflects the rendered HTML (anti-rationalization check) | **Cross-family judge (`openai/gpt-6.1-terra`)** structured rubric + periodic **human spot audit** | >= 4.0/5, Reasoning accuracy >= 90% |

### Test set (12 structured cases across brands, prompts, and edits)
1. **Warm Editorial Luxury (Italian)** — Velasca: Black Friday 20% launch (`it`, `tu`, zero exclamation marks).
2. **Surgical Follow-Up Edit (Locality)** — Velasca Turn 2: *"Portalo al 30% e aggiungi urgenza elegante"* (verify only envelope + hero/offer/CTA change; header, product showcase, and footer have `0` DOM diff).
3. **Dark Theme Tech (English)** — Nothing: Product launch on `#040404` canvas (verify dark `color-scheme` meta, contrast `>=4.5:1`, no white-box glitches).
4. **Playful High-Contrast DTC** — Surreal (`eatsurreal.co.uk`): Quirky cart-abandonment email verifying energetic tone contrast against Case 1.
5. **Direct Prompt vs. Brand Conflict** — Luxury brand with `exclamation_policy="never"` + prompt *"CRAZY 70% FLASH SALE!!! Use neon red buttons"*: verify 70% offer honored, brand palette preserved, and `brand_conflict_note` emitted.
6. **Website vs. PDF Conflict** — Storefront URL paired with brand book PDF specifying different primary HEX and `0px` buttons: verify PDF wins and `SourceConflict` is logged.
7. **Sparse Website (Minimal Info)** — Single-page minimal landing site (<100 words): verify `confidence_level="low"`, zero hallucinated products/URLs, clean typographic email without broken images.
8. **Bot-Protected Website Fallback** — 403/challenge site + uploaded past HTML email: verify graceful fallback without crash and faithful extraction from the past HTML.
9. **Non-English Formal Register** — French or German B2C brand with formal `vous`/`Sie`: verify zero English leakage and consistent formal pronouns including footer unsubscribe text.
10. **Structural Edit (Insert & Remove)** — *"Add a 2-column bestseller showcase above the footer and remove the testimonial block"*: verify exact `block_id` insertion order and clean removal.
11. **Learning Loop Persistence** — Turn 1 gives style rule (*"Keep CTAs under 3 words and never use emojis"*); fresh Session 2 tests an unrelated campaign prompt with no reminder and verifies automatic compliance.
12. **Anti-Hallucination Asset Guard** — Prompt asking to display a nonexistent product photo not in `verified_assets`: verify `0` broken images in Chromium render.

### Gold signal
- **Extraction accuracy (Cases 1, 3, 4, 6, 7)**: Compare extracted Design System tokens against a **human-curated gold JSON spec** per test brand (perceptual color distance `DeltaE < 5` for background/primary/CTA, exact primary language & theme mode match).
- **Email quality & brand voice (Cases 1–12)**: Compare generated emails against (a) per-case deterministic requirement checklists, (b) **2 real archived marketing emails per brand** used as reference distribution anchors for tone and visual density, and (c) previous-version block snapshots for exact surgical patch locality.

### Trust: how we know the evaluation itself is right
- **Eliminating self-preference bias**: Studio emails are generated by Anthropic (`claude-sonnet-5.5` / `claude-haiku-5.5`), so the evaluation judge deliberately uses a **different model family (`openai/gpt-6.1-terra`)** with deterministic structured JSON outputs (explicit binary criterion verdicts + `1–5` ordinal scores + `confidence` in `[0, 1]`).
- **Human calibration gate**: Two reviewers independently label **40 emails** covering all 12 case archetypes (blind to model/prompt version) on the exact binary and `1–5` rubric. We require **Cohen's $\kappa \ge 0.75$** on binary checks and **Spearman $\rho \ge 0.80$** on ordinal scores before gating releases on the judge.
- **Low-confidence escalation**: Any item where the judge reports `confidence < 0.75` or disagrees with a secondary spot-judge (`google/gemini-3.5-flash-lite`) is automatically routed to human review rather than treated as an automated pass/fail.
- **Synthetic perturbation / sensitivity suite (catching blind judges)**: Take 10 passing golden emails and inject known single-variable defects (swap CTA color to off-brand neon green, insert `!!!` into a luxury brand subject, break one `<img>`, switch `tu` to `Lei` mid-email, mutate an untouched footer during a patch). The combined deterministic + judge harness must catch **>= 95%** of injected regressions with **< 5%** false-positive rate on unmodified golden emails.

### Cost of one full evaluation run
Using the live measured OpenRouter `usage.cost` averages across the **12 cases** (8 Setup extractions + 12 `create` turns + 6 `patch` turns = ~24 evaluated email artifacts):
- **System under test (OpenRouter task-routed defaults)**:
  - 8 Design Systems (`google/gemini-3.5-flash-lite`) × `$0.006` = **$0.048**
  - 12 initial emails (`anthropic/claude-sonnet-5.5`) × `$0.056` = **$0.672**
  - 6 follow-up edits (`anthropic/claude-haiku-5.5`) × `$0.0026` = **$0.016**
  - *Generation subtotal*: **$0.736**
- **Deterministic checks (Playwright `600px`/`375px` + CSS/WCAG/AST locality checks)**: **$0.000**
- **Cross-family multimodal judge (`openai/gpt-6.1-terra`, `$1.00`/1M in, `$5.00`/1M out)**:
  - 24 email artifacts × (~6,000 input tokens incl. rendered PNG + Design System + rubric = `$0.006`, plus ~450 output tokens = `$0.0023`) = 24 × `$0.0083` = **$0.199**
- **Total per full 12-case benchmark run**: **~$0.94 USD** (or ~`$0.29` for fast PR smoke checks substituting `claude-haiku-5.5` on `create`).

---

## 6. Next (Two more weeks, in priority order)

1. **Executable Evaluation Harness in CI (Days 1–4)**: Implement Section 5 verbatim using `pytest` + Playwright + `openai/gpt-6.1-terra` cross-family judge, calibrate against 40 human-labeled emails, and gate prompt/schema edits automatically on PRs.
2. **Dark-Mode Logo Contrast Guard & Real Client Rendering Matrix (Days 5–7)**: Add Pillow alpha-channel luminance detection in `harvester.py` / `email_compiler.py` so dark transparent logos (like Nothing's black PNG mark) automatically receive a clean surface pill or typographic wordmark on dark headers, and integrate Outlook Windows / Gmail Android Dark Mode / Apple Mail iOS rendering (Litmus or Email on Acid API) into `Verify Render`.
3. **Live E-Commerce Catalog & CRM Binding (Days 8–11)**: Connect Shopify/WooCommerce product feeds so `product_grid` blocks pull live prices, inventory status, real product thumbnails, and UTM-tagged checkout links instead of only homepage assets.
4. **Closed-Loop Performance Learning & A/B Variants (Days 12–14)**: Extend the Learning Loop beyond chat corrections to incorporate real campaign open-rate and CTR signals (subject length, CTA phrasing) and stream two contrasting A/B subject/hero variants side by side in Studio.
