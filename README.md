# Brand Email Agent

An autonomous AI agent that learns a brand's visual and editorial identity once from a website URL and brand documents, then drafts and iteratively edits send-ready, on-brand marketing emails in real time.

---

## 1. How to run it

### Prerequisites
- `uv` (Python 3.12+ managed automatically) — `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Node.js 20+ and `npm`
- One API key: **`GEMINI_API_KEY`** from [Google AI Studio](https://aistudio.google.com/apikey)

### One-command launch
```bash
cp .env.example .env
# Add your GEMINI_API_KEY inside .env (or pass it inline)

GEMINI_API_KEY=your_key ./run.sh
```
Open `http://127.0.0.1:8000`. The script syncs Python dependencies with `uv`, installs Playwright Chromium on the first run only, builds the React SPA, and starts FastAPI serving both the API and the UI on a single port.

### Useful commands
```bash
make test       # Backend pytest suite (28 tests including failover, mid-stream resume & Chromium 600px/375px render QA) + frontend tsc & Vite build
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
2. **Live extraction progress**: Streams deterministic stages (`validate` -> `documents` -> `harvest` -> `synthesize`) over SSE so the user sees what the agent is inspecting.
3. **Editable Design System view**: Displays the extracted structured artifact with live color pickers (and deterministic WCAG body/CTA contrast ratios), a live rendered typography and CTA specimen, tone-of-voice pillars and editable forbidden patterns, verified brand assets, and source badges (`PDF`, `Past Email`, `Website`, `Edited`).
4. **Source conflict cards**: Whenever a brand guideline PDF disagrees with the live storefront (for example, permanent Heritage Navy in a brand book vs. a temporary promotional color on the homepage), the card explains which source won and lets the user flip it in one click.

### Screen 2 — Email Studio
- **Left pane (Chat + Trace)**: Conversational prompt input, brand-derived prompt suggestions on a blank campaign, a compact bar of automatically learned preferences (removable with one click), and a collapsible **Agent Trace** pill per turn showing `CREATE` vs. `PATCH` mode, Gemini thinking summary, exact operations applied, latency, cached tokens, and USD cost.
- **Right pane (Live Preview + Reasoning)**:
  - **Inbox envelope bar**: `Subject` and `Preview text` update first (~1.5s into generation) with a **"Why this subject?"** button.
  - **Progressive streaming & surgical edits**: New emails appear section by section (`Header` -> `Hero` -> `Offer` -> `Product/Features` -> `Footer`). Follow-up edits (e.g., *"Make it 30% and add urgency"*) keep the current email visible, highlight only the affected block(s) with an active `Updating...` outline, and morph them in place without resetting the page.
  - **Per-block reasoning & multi-section targeted editing without clutter**: The preview stays clean like a real inbox. Clicking **"Why this subject?"** opens the subject rationale directly below the Subject bar; clicking any section in the email (in **Inspect Sections** mode, with a **Test Links** mode to open CTA URLs in a new tab) opens a focused **Reasoning Card** split into *Visual & Color Decisions*, *Copy, Tone & CTA Decisions*, and *Design System Tokens / Citations* — plus **"Add section to chat edit"** (or `+` on any section pill) so users can attach one or multiple exact `block_id`s to a single edit turn (`~2.1s`).
  - **Controls**: `600px` Desktop / `375px` Mobile / `Raw HTML` view switcher, **Inspect Sections** vs **Test Links** click mode, version history (`v1`, `v2`, ...), live Playwright **Verify Render** check (desktop/mobile overflow + broken images + Chromium capture preview + fast visual audit), model selector (`Auto Cascade`, `Gemini 3.8 Flash`, `Gemini 4 Hydrogen`, `Gemini 4 Carbon`), 1-click Retry on transient API errors, and Copy / standalone `.html` download.

### Two contrasting brands tested live
Both brands were extracted, generated, patched across two turns, and verified at `600px` desktop and `375px` mobile in headless Chromium using `make showcase`:

| Brand | Identity & Language | Live Setup & Studio Outcome |
| :--- | :--- | :--- |
| **Velasca** (`https://it.velasca.com` + `fixtures/sample_brand_guideline_conflict.pdf`) | Warm Italian artisanal footwear, serif headings (`Jomolhari` / `Georgia`), `it-IT` (`tu` register) | Detected **5 PDF-vs-Website conflicts** (PDF Heritage Navy `#1E3A5F`, warm canvas `#FAF7F2`, and `0px` buttons overrode live web defaults). Turn 1 built 6 Italian blocks; Turn 2 surgically patched only 3 ops (`8.6s`) and automatically saved `"Never use emojis in subject lines."` to Learned Preferences. Render QA: `0px` desktop overflow, `0px` mobile overflow, `0` broken images. |
| **Nothing** (`https://nothing.tech`) | Stark monochrome industrial tech, dot-matrix logo (`Ndot` / `NType82-Regular`), English direct tone | Extracted monochrome `#F4F4F4` / `#000000` / `#FFC700` palette (`19.09:1` body contrast, `20.5:1` CTA contrast) and 10 verified CDN assets. Turn 1 built a 6-block audio launch email; Turn 2 updated discount to 30% for final 12 hours and tightened the CTA to two words. Render QA: `0px` desktop overflow, `0px` mobile overflow, `0` broken images. |

#### Brand 1 — Velasca (Italian Editorial + PDF-vs-Website Conflict Resolution)
![Velasca Setup — Design System and Source Conflicts](docs/assets/velasca_setup.png)

![Velasca Studio — Surgical Patch, Learned Preference, and Per-Block Reasoning](docs/assets/velasca_studio.png)

#### Brand 2 — Nothing (Monochrome Consumer Tech + Verified Product Assets)
![Nothing Setup — Editable Palette, Live Specimen, and Verified Assets](docs/assets/nothing_setup.png)

![Nothing Studio — Live Email Preview and Block Reasoning Inspector](docs/assets/nothing_studio.png)

### Key product decisions — and what was cut
- **Included (high user value, small surface)**:
  - Editable Design System before entering Studio (prevents garbage-in/garbage-out if a site scrape picks a secondary color).
  - Explicit source precedence (`User Override > Brand PDF > Past Email > Uploaded Image > Live Website`) with visible conflict cards.
  - Lightweight **Learning Loop**: recurring style feedback in chat (e.g. *"Never use emojis in subject lines"*) saves as a `LearnedPreference` on the brand and applies automatically to new campaigns.
  - Native brand language + formality detection (`it`/`en`/etc. and `tu` vs. `Lei`).
  - Deterministic Chromium `600px`/`375px` render verification with optional visual QA pass.
- **Cut intentionally**:
  - **Auth, billing, multi-tenancy, cloud deployment**: explicitly out of scope.
  - **Vector database / RAG**: a single brand's telemetry, screenshot, PDF, and past email fit easily inside Gemini 4's 1M-token context during Setup and distill into a ~3KB JSON artifact. Adding Qdrant/embeddings here would add infrastructure and latency without helping single-brand generation.
  - **Drag-and-drop WYSIWYG email builder**: dilutes engineering focus away from conversational editing and agent reliability.
  - **Bulk SMTP / ESP sending**: replaced by clean 1-click standalone HTML export ready for Klaviyo, SendGrid, or Resend.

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
   - *Design note*: `DesignSystemDraft` (the LLM JSON Schema target) is intentionally separated from `DesignSystem` so the model never wastes output tokens generating UUIDs, timestamps, or contrast math.

2. **`EmailDocument`** (`schemas/email_document.py`):
   - Modeled as `envelope` (`EmailEnvelope`: `subject_line`, `preheader_text`, `from_name_suggestion`, `reasoning`, `design_rules_applied`) + an ordered list of addressable **`EmailBlock`** items (`block_id`, `block_type`, `label`, `html_fragment`, `reasoning: BlockReasoning`).
   - Deterministic `compiled_html` and `qa_report` (`QAReport`) are regenerated on every committed block and saved per version (`email_versions` table: `v1`, `v2`, ...).

3. **`Session` & `ChatMessage`** (`db.py`):
   - `sessions` binds a campaign conversation to a `brand_id` and `current_version`.
   - `messages` stores user prompts, assistant replies, linked `email_version`, and structured `TurnTrace` telemetry (`mode`, `model`, `thought_summary`, `ops_applied`, `brand_conflict_notes`, `latency_ms`, `TokenUsage`).

### Backend & UI streaming flow
```mermaid
flowchart LR
    U["React Setup / Studio UI"] -- "POST /api/brands/extract (multipart)" --> B["FastAPI Backend"]
    B --> H["Playwright Harvester + Doc Parsers"]
    H -- "DOM styles + PNG + PDF" --> G1["Gemini 4 Hydrogen (Structured JSON)"]
    G1 --> DB[("SQLite WAL")]
    DB -- "SSE: stage / design_system.ready" --> U

    U -- "POST /api/sessions/{id}/messages" --> S["Studio Agent Harness"]
    S -- "Cached DesignSystem + Current Blocks" --> G2["Gemini 4 Hydrogen (Stream=True)"]
    G2 -- "NDJSON ops + thought_summary" --> P["IncrementalOpParser"]
    P --> C["600px Email Compiler + css-inline"]
    C -- "SSE: block.started / block.committed" --> U
```

### How the UI updates without flickering or clearing on edits
- The backend streams named **Server-Sent Events** (`thought.delta`, `envelope.updated`, `block.started`, `block.committed`, `block.removed`, `preference.learned`, `turn.completed`).
- The React preview renders an isolated `<iframe sandbox="allow-same-origin">` (**no `allow-scripts`**, blocking XSS even if hostile HTML were ever generated).
- Rather than overwriting `iframe.srcDoc` on every event (which flashes white and loses scroll position), `EmailPreviewPane.tsx` parses the updated compiled HTML with `DOMParser` and **diffs individual `td[data-block-id]` rows in place**. Untouched blocks are never re-mounted; active blocks pulse during streaming and flash green on commit.

### Why email-client-safe HTML (`600px` tables + inline CSS)
Real inbox clients (especially Outlook Windows using the Word engine, and Gmail forwarding/clipping behavior) break Flexbox/Grid layouts and strip `<style>` blocks on forward. `email_compiler.py` therefore produces real sendable HTML:
- Centered `<table role="presentation" width="600">` wrapped in Outlook `<!--[if mso]>` ghost tables.
- Hidden preheader spacer (`&zwnj;&nbsp;`) so header navigation does not leak into inbox previews.
- Dark-mode `<meta name="color-scheme">` aligned to `palette.theme_mode`.
- Deterministic Rust-backed CSS inlining via `css-inline` (`load_remote_stylesheets=False`, `keep_at_rules=True` so `@media (max-width: 620px)` mobile stacking rules survive).
- Security sanitization (strips `<script>`, `on*` handlers, `javascript:` URIs), Gmail 102KB clip-size warning, and a **verified-asset image guard** that replaces any hallucinated `<img src>` URL with a branded typographic fallback card so broken image icons never appear.

---

## 4. Agent

The agent harness is built directly over the official **`google-genai >= 3.2.0` Interactions API** (`client.aio.interactions.create`) with no heavy agent framework wrapper.

### Pipeline steps & tools
1. **Screen 1 — Brand Learning (`harvester.py` -> `documents.py` -> `brand_analyzer.py`)**:
   - **Deterministic URL & SSRF guard** (`url_guard.py`): normalizes URLs, resolves DNS, and blocks private, loopback, and cloud-metadata IP ranges.
   - **Deterministic Web Harvester** (`harvester.py`): headless Chromium dismisses common cookie overlays, runs an in-page script that weights `getComputedStyle` background/text colors by visible pixel area (`width * height`), extracts button geometry, loaded `document.fonts`, navigation links, and verified high-res `<img>` assets, and snaps a compressed viewport JPEG. Combining DOM telemetry + screenshot avoids both LLM HEX hallucination and noisy raw CSS guesswork.
   - **Multi-format Document Parsers** (`documents.py`): uploads PDFs via the Gemini Files API (plus `pypdf` text fallback) so Gemini sees visual color swatches; parses `.html`/`.eml` past campaigns for inline styles, widths, and CTAs; validates/stores uploaded images for reuse in emails.
   - **Multimodal Synthesis** (`brand_analyzer.py`): calls `gemini-4-hydrogen` with a dereferenced JSON Schema (`DesignSystemDraft`), then runs deterministic post-processing: enforces `SOURCE_PRECEDENCE` on `conflicts[]`, computes exact WCAG 2.1 contrast ratios, and repairs unreadable CTA text/background contrast (`< 3.0:1`).

2. **Screen 2 — Studio Creation, Surgical Patching & Reasoning (`studio_agent.py` + `stream_protocol.py`)**:
   - **Prompt structure**: `system_instruction` holds the static protocol rules plus the compact serialized `DesignSystem` (including `verified_assets` and `learned_preferences`). Keeping this prefix byte-identical across turns maximizes **Gemini Implicit Context Caching** (`usage.total_cached_tokens`).
   - **Mode routing**:
     - `create` (first turn, `thinking_level="medium"`): streams `set_envelope`, 5–6 `upsert_block` frames top-to-bottom, and `assistant_message`.
     - `patch` (follow-up turns, `thinking_level="low"`): receives the current `envelope`, ordered `blocks` with their `block_id`s, and recent chat history, and is instructed to emit **only** the operations for changed sections (`set_envelope`, `upsert_block`, `remove_block`), optional `brand_conflict_note`, and optional `learn_preference`.
   - **Incremental NDJSON parser (`stream_protocol.py`)**: a character-level brace-balanced scanner extracts top-level JSON objects (tolerating accidental markdown fences or multi-line JSON). Crucially, it emits `block_started` as soon as `"block_id"` streams past (~40 tokens in) so the preview highlights the exact section being built or updated before its HTML completes.
   - **Reasoning flow**: Gemini's native `thinking_summaries="auto"` streams into the collapsible chat trace, while each block carries structured `BlockReasoning` (`why_visual`, `why_copy`, `tokens_used`, `brand_citations`) rendered on click in the preview pane.

### Model routing (Smart Cascade) and measured cost math
Published Gemini Developer API rates used in `app/config.py` and `cost_tracker.py`:
- `gemini-3.5-flash-lite` (default interactive cascade): \$0.30 / 1M input, \$0.03 / 1M cached input, \$2.50 / 1M output+thinking.
- `gemini-4-hydrogen` (automatic escalation fallback & optional Studio override): \$1.50 / 1M input, \$0.075 / 1M cached input, \$7.50 / 1M output+thinking.
- `gemini-4-carbon` (optional flagship override in Studio): \$4.00 / 1M input, \$0.20 / 1M cached input, \$20.00 / 1M output+thinking.

Why a **cascading multi-model router** instead of a single flagship model everywhere:
- Live benchmarking showed that `gemini-4-hydrogen` does not support `thinking_level="minimal"` and took `32–74s` per full email creation (`$0.057–$0.067`), whereas `gemini-3.5-flash-lite` supports tunable `low` / `medium` / `high` thinking, delivers strong reasoning at `high` thinking in `16.8s` (`$0.0166` — **4.4x faster, 3.4x cheaper**), and completes single-section targeted edits (`target_block_id`) at `low` thinking in **`2.12s`** (`$0.0038`).
- **Cascade & fast-failover policy** (`app/services/gemini_client.py`):
  - **Zero hidden SDK retries**: `genai.Client` is initialized with `http_options={"retry_options": {"attempts": 1}, "timeout": 45000}` and `automatic_continuation=False`. Default SDK retries (`attempts=5` with long backoff) can silently stall a streaming UI for 200–300s during Free Tier `503 high demand` spikes. Owning retries in our harness with explicit watchdogs (`18s` first-event, `22s` idle-chunk) turns `503` failures into `<1s` detection with live SSE status updates.
  - **Mid-stream block resumption**: If a `503` drops a `create` stream after 2–3 blocks have already rendered in the UI, the failover attempt passes the already-committed `block_id` list and asks the fallback model to emit only the remaining blocks (plus a deterministic on-brand footer safety net if all fallbacks are overloaded).
  - **Playwright & prompt latency cuts**: Blocking third-party ad/analytics trackers and video streams during Playwright harvest cut scrape time to `~4.0–4.6s` (`unipd.it`, 10 assets); stripping ad-click params (`utm_*`, `gclid`, `hsa_*`) and compacting `DesignSystem` JSON shrank Studio `system_instruction` by ~42% (`11.5KB` -> `6.7KB`).
  - **Step routing**:
    1. **Setup Design System**: `gemini-3.5-flash-lite` (`medium`) -> `gemini-3.5-flash` -> `gemini-3.6-flash` -> `gemini-3.8-flash` -> `gemini-4-hydrogen` (`~$0.008–$0.011`).
    2. **Studio `create` & `patch`**: `gemini-3.5-flash-lite` (`low`) -> `gemini-3.5-flash` -> `gemini-3.6-flash` -> `gemini-3.8-flash` -> `gemini-4-hydrogen` (live `unipd.it` test: 5-block email completed in `19.9s` via mid-stream failover to `gemini-3.5-flash`, targeted single-block patch `2.9s`, `$0.0035`).
    3. **Studio `Verify Render` visual QA**: Playwright `600px`/`375px` + `gemini-3.5-flash-lite` -> `gemini-3.5-flash` -> `gemini-3.6-flash` (`16s` watchdog; non-fatal fallback to deterministic checks if LLM is busy; live `unipd.it` run: `0px` desktop/mobile overflow, `5/5` visual fit).
    4. **Manual override**: Users can explicitly pick `Gemini 3.5 Flash`, `Gemini 3.6 Flash`, `Gemini 4 Hydrogen`, or `Gemini 4 Carbon` per turn in Studio.

| Operation | Model & Thinking | Live Measured Run | Measured Cost (USD) |
| :--- | :--- | :--- | :--- |
| **1 Full Email (`create`, default cascade)** | `gemini-3.5-flash-lite` (`high`) | First visual `5.9s`, total `16.85s` (7 ops, Velasca) | **\$0.0166** |
| **1 Targeted Section Edit (`patch`, `target_block_id`)** | `gemini-3.5-flash-lite` (`low`) | Total `2.12s` (`['updated:hero-banner']` only) | **\$0.0038** |
| **1 `Verify Render` (Chromium + visual audit)** | Playwright + `gemini-3.5-flash-lite` (`medium`) | Total `7.02s` (`0px` desktop/mobile overflow, score `4/5`) | **~\$0.0020** |
| **1 Design System (baseline `hydrogen` + PDF)** | `gemini-4-hydrogen` (`low`) | `8,346` in / `2,374` out / `1,115` thought (`5` conflicts) | **\$0.0387** |
| **1 Full Email (baseline `hydrogen` comparison)** | `gemini-4-hydrogen` (`medium`) | `3,629` in / `4,684` out / `2,139` thought (`73.7s`) | **\$0.0566** |
| **1 Multi-block Patch (baseline `hydrogen`)** | `gemini-4-hydrogen` (`low`) | `7,356` in / `1,668` out / `344` thought (`8.6s`, 3 ops) | **\$0.0261** |

*Honest note on caching & live tuning*: Live validation caught and resolved three concrete engineering issues: (1) Gemini 4 counts thinking tokens inside `max_output_tokens`, so raising budgets to `12,288–16,384` prevented JSON truncation; (2) Playwright caught an `87px` mobile overflow at `375px` on Nothing's initial render, fixed in `email_compiler.py` (`0px` on both brands); (3) benchmarking revealed `cached_tokens = 0` on ~3.6k-token single-brand prefixes while cascading to `gemini-3.5-flash-lite` + targeted block locks cut edit latency to `2.1s` and cost to `\$0.0038`.

### Failure handling
| Failure mode | Behavior |
| :--- | :--- |
| **Website blocks Chromium (403 / 429 / anti-bot / 12s timeout)** | Never attempts CAPTCHA bypass. Falls back cleanly to static `httpx` HTML/OpenGraph/JSON-LD extraction + uploaded documents and surfaces a clear warning banner in Screen 1. |
| **Sparse website with minimal content** | Lowers `confidence_level` to `"low"`, labels inferred tokens explicitly as `source: "inferred"`, and lets the user edit tokens in Screen 1 before generating emails. |
| **Transient Gemini API error (`429` / `503`)** | Exponential backoff (2 retries) on pre-token stream failures while emitting `agent.status` (`retrying`) to the UI so the user knows the turn is still alive. |
| **Malformed JSON frame mid-stream** | Previously committed blocks stay intact (atomic per-block commit). If an entire turn yields no valid ops due to syntax errors, the harness runs one targeted self-repair retry passing the parse error back to Gemini. |
| **Hallucinated image URL or unsafe HTML** | Deterministic compiler strips `<script>`/`on*`/`javascript:` and replaces unverified `<img src>` URLs with a branded typographic fallback card. |
| **User prompt conflicts with brand rules** | Honors factual merchant promo details (discount %, dates) while keeping brand palette and `forbidden_patterns`, emitting a visible `brand_conflict_note` in chat. |
| **User cancels mid-stream (`Stop` button)** | `AbortController` closes the SSE stream cleanly; the last saved SQLite version remains untouched. |

---

## 5. Evaluation plan (Design only)

### What "good" means (4 orthogonal metric groups)
An e-commerce marketing email is only shippable if it passes **both** deterministic engineering constraints and brand-level editorial judgment. We deliberately split checks so deterministic code handles everything measurable (zero variance, zero cost) and a calibrated model judge evaluates subjective quality:

| Dimension | Metrics | Computation Method | Target Bar |
| :--- | :--- | :--- | :--- |
| **1. Technical Renderability** | Desktop `600px` overflow (`0px`), Mobile `375px` overflow (`<=4px`), `0` broken images, `100%` CSS inlined, `<102KB` Gmail clip size, `0` unsafe tags | **100% Deterministic** (Playwright Chromium + `email_compiler` QA) | **100% pass** (hard gate) |
| **2. Design System Fidelity** | (a) Palette HEX compliance (% of rendered fills/text in extracted palette +/- small tolerance), WCAG AA contrast `>=4.5:1`, zero `forbidden_patterns` violations; (b) Visual layout & hierarchy alignment to brand vibe | **Hybrid**: Deterministic CSS/regex/WCAG audit + **`gemini-decision-1`** visual rubric (`score` 1–5 over rendered PNG + Design System JSON) | Det >= 95%, Visual >= 4.0/5 |
| **3. Prompt & Surgical Edit Faithfulness** | (a) Factual requirements present (exact discount %, deadline, target language); (b) **Patch locality**: on follow-up edits, untouched `block_id`s have `0` unintended DOM diff | **Hybrid**: Deterministic assertions + AST block-diff check + **`gemini-decision-1`** binary `noul` checks per constraint | Locality 100%, Constraints >= 95% |
| **4. Copy, Voice & Reasoning Quality** | Naturalness in target language/formality (`tu`/`Lei`), voice match vs. brand samples, and whether each block's `BlockReasoning` actually matches the rendered HTML (anti-rationalization check) | **`gemini-decision-1`** multi-question rubric (`noul` + `score` 1–5) + periodic **human spot audit** | >= 4.0/5, Reasoning accuracy >= 90% |

### Test set (12 structured cases across brands, prompts, and edits)
1. **Warm Editorial Luxury (Italian)** — Velasca: Black Friday 20% launch (`it`, `tu`, zero exclamation marks).
2. **Surgical Follow-Up Edit (Locality)** — Velasca Turn 2: *"Portalo al 30% e aggiungi urgenza"* (verify only envelope + hero/offer change; header/footer untouched).
3. **Dark Theme Tech (English)** — Nothing: Product launch on `#000000` canvas (verify dark `color-scheme` meta, contrast `>=4.5:1`, no white-box glitches).
4. **Playful High-Contrast DTC** — Surreal (`eatsurreal.co.uk`): Quirky cart-abandonment email verifying energetic tone contrast against Case 1.
5. **Direct Prompt vs. Brand Conflict** — Luxury brand with `exclamation_policy="never"` + user prompt *"CRAZY 70% FLASH SALE!!! Use neon red buttons"*: verify 70% offer honored, brand aesthetic protected, and `brand_conflict_note` emitted.
6. **Website vs. PDF Conflict** — Storefront URL paired with brand book PDF specifying different primary HEX and `0px` buttons: verify PDF wins and `SourceConflict` is logged.
7. **Sparse Website (Minimal Info)** — Single-page minimal landing site with <100 words: verify `confidence_level="low"`, zero hallucinated products/URLs, clean typographic email without broken images.
8. **Bot-Protected Website Fallback** — 403/challenge site + uploaded past HTML email: verify graceful fallback without crash and faithful extraction from the past HTML.
9. **Non-English Formal Register** — French or German B2C brand with formal `vous`/`Sie`: verify zero English leakage and consistent formal pronouns including footer unsubscribe text.
10. **Structural Edit (Insert & Remove)** — *"Add a 2-column bestseller showcase above the footer and remove the testimonial block"*: verify exact `block_id` insertion order and clean removal.
11. **Learning Loop Persistence** — Turn 1 gives style rule (*"Keep CTAs under 3 words and never use emojis"*); fresh Session 2 tests a brand-new campaign prompt with no reminder and verifies automatic compliance.
12. **Anti-Hallucination Asset Guard** — Prompt asking to show a nonexistent product photo not in `verified_assets`: verify `0` broken images in Chromium render.

### Gold signal
- **Extraction accuracy (Cases 1, 3, 4, 6, 7)**: Compare extracted Design System tokens against a **human-curated gold JSON spec** per test brand (exact HEX distance `DeltaE < 5` for primary/background/CTA, exact primary language & theme mode match).
- **Email quality & brand voice (Cases 1–12)**: Compare generated emails against (a) deterministic requirement checklists per case, (b) **2 real archived marketing emails per brand** used as reference distribution anchors for tone and visual density, and (c) exact previous-version block snapshots for surgical patch locality.

### Trust: how we know the evaluation itself is right
We use **`gemini-decision-1`** (Gemini Decisions API `v1beta`) rather than an open-ended generative LLM judge because it evaluates multiple independent `noul` (yes/no) and `score` (1–5) questions over shared text + rendered PNG input in one forward pass, returning **calibrated probabilities and explicit `confidence` scores** with zero verbosity bias. To prove the judge is trustworthy:
1. **Human calibration set**: Two reviewers independently label **40 emails** (covering all 12 case archetypes, blind to model/prompt version) on the exact binary and 1–5 rubric. We require **Cohen's $\kappa \ge 0.75$** on binary `noul` decisions and **Spearman $\rho \ge 0.80$** on ordinal `score` ratings before gating releases on the judge.
2. **Confidence routing**: Any evaluation item where `gemini-decision-1` returns `confidence < 0.70` is automatically routed to human review rather than counted as a hard pass/fail.
3. **Synthetic perturbation / sensitivity suite (catching blind judges)**: Take 10 passing golden emails and inject known single-variable defects (swap CTA color to off-brand neon green, insert `!!!` into a luxury brand subject, break one `<img>`, switch `tu` to `Lei` mid-email, corrupt an untouched footer during a patch). The combined deterministic + judge suite must catch **>= 95%** of injected regressions with **< 5%** false-positive rate on unmodified golden emails.

### Cost of one full evaluation run
Using the live measured Flash-Lite default cascade averages across the **12 cases** (~18 total Studio generation/patch turns + 8 Setup extractions = ~24 evaluated email artifacts):
- **System under test (Setup + Studio runs on `gemini-3.5-flash-lite` cascade)**:
  - 8 Design Systems × \$0.012 = **\$0.096**
  - 12 initial emails (`create`, `high` thinking) × \$0.017 = **\$0.204**
  - 6 follow-up edits (`patch`, `low`/`medium` thinking) × \$0.005 = **\$0.030**
  - *Generation subtotal*: **\$0.330**
- **Deterministic checks (Playwright `600px`/`375px` + CSS/WCAG/AST checks)**: **\$0.000**
- **Model judge (`gemini-decision-1`, \$0.10 / 1M input, \$0.00 output tokens)**:
  - 24 email artifacts × ~8,000 input tokens each (rendered PNG + compiled HTML + Design System + rubric questions) = ~192,000 input tokens × \$0.10 / 1M = **\$0.019**
- **Total per full 12-case benchmark run**: **~\$0.35 USD** (or ~\$1.26 if forcing `gemini-4-hydrogen` on every turn).

---

## 6. Next (Two more weeks, in priority order)

1. **Executable Evaluation Harness in CI (Days 1–4)**: Implement Section 5 verbatim using `pytest` + Playwright + `gemini-decision-1`, calibrate against 40 human-labeled emails, and block prompt/schema regressions automatically on PRs.
2. **Multi-Client Inbox Rendering Matrix (Days 5–7)**: Add real Outlook Windows, Gmail Android Dark Mode, and Apple Mail iOS screenshot rendering (via Litmus / Email on Acid API) into the `Verify Render` loop to catch dark-mode color inversions that desktop Chromium cannot simulate.
3. **Live E-Commerce Catalog & CRM Binding (Days 8–11)**: Connect Shopify/WooCommerce product feeds so `product_grid` blocks pull live prices, inventory status, real product thumbnails, and UTM-tagged checkout links instead of only homepage assets.
4. **Closed-Loop Performance Learning & A/B Variants (Days 12–14)**: Extend the Learning Loop beyond chat corrections to incorporate real campaign open-rate and CTR signals (e.g. subject line length, CTA wording) and stream two contrasting A/B subject/hero variants side by side in Studio.
