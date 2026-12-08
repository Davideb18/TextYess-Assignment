# Brand Email Agent

An AI agent that learns a brand's look and voice once from its website and brand documents, then drafts and edits send-ready marketing emails in real time.

---

## 1. How to run it

### Prerequisites
- `uv` (manages Python 3.12+ automatically) — `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Node.js 20+ and `npm`
- One API key: **`OPENROUTER_API_KEY`** from [OpenRouter](https://openrouter.ai/keys) (lets the app route across Google, Anthropic, and OpenAI models with a single key)

### One-command launch
```bash
cp .env.example .env
# Set OPENROUTER_API_KEY in .env (or pass it inline)

OPENROUTER_API_KEY=your_key ./run.sh
```
Open `http://127.0.0.1:8000`. The script installs Python dependencies via `uv`, downloads Playwright Chromium on the first run only, builds the React frontend, and starts FastAPI serving both the API and the UI on one port.

### Useful commands
```bash
make test       # Backend pytest suite (38 tests incl. cross-provider failover, language-drift guard, mid-stream resume, logo contrast guard, CDN asset snapping & Chromium 600px/375px render QA) + frontend tsc & Vite build
make lint       # Ruff static checks across backend/app and backend/tests
make dev        # Hot-reload FastAPI (8000) + Vite dev server (5173)
make showcase   # Run live end-to-end showcase on Velasca (+ conflict PDF) and Nothing and update docs/assets/
```

Sample files for testing multi-source extraction and PDF-vs-website conflicts live in `fixtures/`:
- `fixtures/sample_brand_guideline_conflict.pdf`
- `fixtures/sample_past_email.html`

---

## 2. Product

The app splits the workflow into two screens: **check what the agent learned about the brand once, then write and refine campaigns in chat without drifting off-brand.**

### Screen 1 — Setup & Design System
1. **Inputs**: A public website URL (required) plus optional uploads for brand guideline **PDFs**, **past HTML/EML emails**, and **brand or product images** (PNG, JPEG, WebP).
2. **Live extraction progress**: Streams each step (`validate` -> `documents` -> `harvest` -> `synthesize` -> `finalize`) over SSE with a live timer so the user never stares at a frozen spinner.
3. **Editable Design System**: Shows the extracted structured tokens before any email is written:
   - 10 editable color swatches with live WCAG 2.1 contrast badges (`>= 4.5:1` enforced automatically when switching backgrounds or theme modes).
   - Email-safe heading/body font selectors, button radius, and theme mode (`Light` / `Dark` / `Mixed`) driving a live Typography & CTA specimen (including automatic outline borders when a button's fill matches the canvas).
   - Brand voice summary, formality (`tu` / `Lei` / `vous` / `Sie`), tone pillars, and editable forbidden patterns.
   - Verified site assets and real brand links, with source badges (`PDF`, `Past Email`, `Website`, `Edited`, `Inferred`).
4. **Source conflict cards**: When an uploaded PDF disagrees with the live website (for example, Heritage Navy `#1E3A5F` in the brand book vs. white `#FFFFFF` seasonal buttons on the storefront), the card explains which source won and lets the user flip between them in one click.

### Screen 2 — Email Studio
- **Left pane (Chat + Trace)**: Prompt composer, brand-tailored starter prompts on empty sessions, a top bar of learned preferences (each removable in one click), live per-section progress during streaming, and a collapsible **Agent Trace** pill on every turn showing `CREATE` vs. `PATCH` mode, reasoning summary, operations applied, latency, cached tokens, exact billed USD cost, and model used.
- **Right pane (Live Preview + Reasoning)**:
  - **Inbox envelope bar**: `Subject` and `Preview` stream in first (~2–3s) with a **"Why this subject?"** button right next to them.
  - **Real-time streaming & in-place edits**: New emails appear block by block (`Header` -> `Hero` -> `Offer` -> `Products` -> `CTA` -> `Footer`). Follow-up edits (such as *"Make it 30% and add urgency"*) keep the existing email on screen, highlight only the sections being updated, and patch them in place without clearing the page.
  - **Click-to-inspect reasoning (zero visual clutter)**: Instead of covering the email in annotations, clicking any section directly inside the preview (in **Inspect Sections** mode) opens a clean **Reasoning Card** explaining *Visual & Color Decisions*, *Copy, Tone & CTA Decisions*, and the exact Design System tokens used. From there—or via the `+` button on any section pill—the user can lock one or multiple sections into the next chat edit. Switching to **Test Links** mode lets the user click CTA links normally to test real destinations.
  - **Toolbar**: `600px` Desktop / `375px` Mobile / `HTML` view toggle, version selector (`v1`, `v2`, ...), **Verify Render** (renders the email in headless Chromium at `600px` and `375px` + runs a vision check), model picker, 1-click Retry on network drops, Copy HTML, and standalone `.html` download.

### Two contrasting brands tested live
Both brands below were extracted, drafted, edited in a follow-up turn, and checked in headless Chromium at `600px` and `375px` via `make showcase`:

| Brand | Identity & Language | Live Setup, Studio & Render Outcome |
| :--- | :--- | :--- |
| **Velasca** (`https://it.velasca.com` + `fixtures/sample_brand_guideline_conflict.pdf`) | Warm Italian artisanal footwear, light parchment canvas (`#FAF7F2`), Heritage Navy (`#1E3A5F`), serif headings (`Jomolhari` / `Georgia`), Italian (`Informale tu`) | Setup (`10.9s`, `$0.0049` on `gemini-3.5-flash-lite`) resolved **2 PDF-vs-Website conflicts** (`palette.primary` `#1E3A5F` vs `#FFFFFF`, `typography.base_size_px` `15px` vs `14px`) in favor of the PDF. Turn 1 (`claude-sonnet-5.5`, `24.7s`, `$0.0580`) streamed 6 Italian sections; Turn 2 (`claude-haiku-5.5`, `12.0s`, `$0.0025`) patched only 3 ops (envelope + hero + offer) and saved a **Learned Preference** banning emojis in subjects. Render QA: `0px` overflow desktop/mobile, `0` broken images, `5/5` visual fit (`$0.0007`). |
| **Nothing** (`https://nothing.tech`) | Minimalist UK consumer tech, monochrome light-grey/black mixed theme (`#F4F4F4` canvas + `#040404` dark cards + `#FFC700` yellow accent), `NType82-Regular`, direct English copy | Setup (`25.9s`, `$0.0024`, automatic failover to `claude-haiku-5.5`) extracted `MIXED THEME` (`18.6:1` body, `20.5:1` CTA contrast) and 9 product assets while filtering out cookie-banner images. Turn 1 (`claude-sonnet-5.5`, `21.8s`, `$0.0527`) built a 6-block dark-hero audio email; Turn 2 (`claude-haiku-5.5`, `10.1s`, `$0.0022`) patched only 3 ops (30% off for final 12h + two-word `Shop audio` CTA). Render QA: `0px` overflow desktop/mobile, `0` broken images, `5/5` visual fit (`$0.0007`). |

#### Brand 1 — Velasca (Italian Light Theme + PDF-vs-Website Conflict Resolution)
![Velasca Setup — Design System and Source Conflicts](docs/assets/velasca_setup.png)

![Velasca Studio — Surgical Patch, Learned Preference, and Per-Block Reasoning](docs/assets/velasca_studio.png)

#### Brand 2 — Nothing (Monochrome Tech Mixed/Dark Cards + Verified Product Assets)
![Nothing Setup — Editable Palette, Live Specimen, and Verified Assets](docs/assets/nothing_setup.png)

![Nothing Studio — Live Preview and Block Reasoning Inspector](docs/assets/nothing_studio.png)

### Key product decisions — and what was cut
- **What I built and why**:
  - **Editable Design System before Studio**: A live homepage often runs temporary sale colors. Letting the user review and tweak tokens (or flip PDF-vs-website conflicts) once prevents every downstream email from inheriting bad colors.
  - **Clear source precedence** (`User Override > Brand PDF > Past Email > Uploaded Image > Live Website`): Brand books define permanent rules; past HTML emails show real inbox formatting; live websites provide fresh product images and links.
  - **Lightweight Learning Loop**: When a user gives a reusable style rule in chat (e.g., *"never use emojis in subject lines"*), the agent saves it on the brand profile in SQLite and applies it automatically in future sessions.
  - **Brand language & formality lock**: Detects language (`it`, `en`, `fr`, `de`, `es`) and register (`tu` vs. `Lei`) from actual site copy so both the Design System notes and generated emails stay in one consistent language.
  - **Real Chromium render check**: `Verify Render` opens the compiled HTML at `600px` and `375px` to measure pixel overflow and broken images deterministically, then runs a fast JPEG vision check in ~4s.
- **What I cut on purpose**:
  - **Auth, billing, multi-user workspaces, cloud hosting**: Outside the scope of the assignment and adds boilerplate without improving email quality.
  - **Vector database / RAG**: One brand's DOM styles, screenshot, PDF, and past email fit easily inside a single multimodal setup call and distil down to a ~3KB JSON Design System. Adding embeddings and a vector store would add latency and moving parts for zero gain.
  - **Drag-and-drop block editor**: Competes with the chat workflow instead of making conversational edits fast and predictable.
  - **Direct ESP / bulk email sending**: Replaced by clean 1-click HTML copy and `.html` export ready for Klaviyo, Resend, or Customer.io (with single-inbox test send listed in Section 6).

---

## 3. Architecture

### Data model
All data structures are defined with Pydantic v2 in `backend/app/schemas/` and stored in local SQLite (`WAL` mode, foreign keys on, no external services):

1. **`DesignSystem`** (`schemas/design_system.py`):
   - `palette`: `theme_mode` (`light | dark | mixed`), 10 named `ColorToken` fields (`background`, `surface`, `primary`, `secondary`, `accent`, `text_primary`, `text_muted`, `cta_background`, `cta_text`, `border`) each tracking `hex`, `usage_note`, and `source`, plus computed `wcag_body_contrast` and `wcag_cta_contrast`.
   - `typography`: `heading_font`, `body_font`, optional `web_font_import_url`, email-safe fallback stacks, size, and line-height.
   - `button_style` & `layout`: CTA border radius, padding, text case, `email_width_px` (`600`), card radius, and spacing density.
   - `voice`: `primary_language`, `formality`, `persona_summary`, `tone_pillars`, `forbidden_patterns`, verbatim `real_copy_examples`, and emoji/exclamation rules.
   - `assets` & `navigation_links`: verified `BrandAsset` list (including `visual_tone` for transparent dark/light logos) and deduplicated site links.
   - `conflicts` & `learned_preferences`: `SourceConflict` records and persistent `LearnedPreference` rules.
   - *Why two schema classes*: `DesignSystemDraft` is what the LLM generates; `DesignSystem` extends it with server-owned fields (UUIDs, timestamps, verified URLs, WCAG math, token cost) so the model cannot hallucinate or waste tokens on metadata.

2. **`EmailDocument`** (`schemas/email_document.py`):
   - Stored as an `envelope` (`subject_line`, `preheader_text`, `from_name_suggestion`, `reasoning`, `design_rules_applied`) plus an ordered list of **`EmailBlock`** sections (`block_id`, `block_type`, `label`, `html_fragment`, `reasoning`).
   - Every time a block is added or patched, `email_compiler.py` rebuilds the full `compiled_html` and deterministic `qa_report`, saving each turn as an immutable version (`v1`, `v2`, ...) in `email_versions`.

3. **`Session` & `ChatMessage`** (`db.py`):
   - `sessions` links a chat thread to a `brand_id` and tracks `current_version`.
   - `messages` stores user and assistant turns along with `TurnTrace` (`mode`, `model`, `thought_summary`, `ops_applied`, `brand_conflict_notes`, `latency_ms`, and `TokenUsage`).

### Backend & streaming flow
```mermaid
flowchart LR
    U["React UI (Setup & Studio)"] -- "POST /api/brands/extract" --> B["FastAPI Backend"]
    B --> H["Playwright Harvester + PDF/HTML/Image Parsers"]
    H -- "DOM styles + JPEG + PDF" --> OR1["OpenRouter: Gemini 3.5 Flash-Lite"]
    OR1 --> DB[("SQLite WAL")]
    DB -- "SSE: stage / design_system.ready" --> U

    U -- "POST /api/sessions/{id}/messages" --> S["Studio Agent"]
    S -- "DesignSystem + Current Blocks" --> OR2["OpenRouter Router (Sonnet 5.5 / Haiku 5.5)"]
    OR2 -- "Streamed NDJSON ops + reasoning" --> P["IncrementalOpParser"]
    P --> C["600px Email Compiler + css-inline"]
    C -- "SSE: block.started / block.committed" --> U
```

### How the UI updates smoothly without flashing white
- FastAPI streams typed **Server-Sent Events** (`agent.status`, `thought.delta`, `envelope.updated`, `block.started`, `block.progress`, `block.committed`, `block.removed`, `preference.learned`, `turn.completed`) consumed via `fetch` + `ReadableStream`.
- The preview runs inside a sandboxed `<iframe sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox">` — **`allow-scripts` is omitted**, so JavaScript inside an email can never execute.
- Replacing `iframe.srcDoc` on every streamed block causes a white flash and resets scroll position. Instead, `EmailPreviewPane.tsx` parses each updated HTML snapshot with `DOMParser` and **updates only the changed `td[data-block-id]` table rows in place**. Untouched blocks stay mounted, active blocks show a purple dashed outline while streaming, and newly updated blocks flash green when committed.

### Why table-based `600px` HTML with inline CSS
Real email clients—especially Outlook on Windows (which renders HTML with Microsoft Word) and Gmail (which strips or scopes `<style>` blocks when forwarding and clips emails over `102KB`)—break modern CSS Flexbox and Grid. `email_compiler.py` outputs HTML that can actually be sent:
- `600px` presentation `<table>` layout wrapped in Outlook `<!--[if mso]>` ghost tables, plus `@media (max-width: 620px)` rules so `.stack-col` two-column rows stack cleanly at `375px` mobile width.
- Hidden preheader padding (`&zwnj;&nbsp;`) and `<meta name="color-scheme">` matching light or dark themes.
- Fast CSS inlining via `css-inline` (`load_remote_stylesheets=False`, keeping `@media` queries intact).
- Deterministic safety guards: strips `<script>`, `<iframe>`, `on*` attributes, and `javascript:` links; snaps CDN resize query variants (`?width=...`) back to exact verified asset URLs while replacing unverified image URLs with a clean branded text card; adds a contrasting pill behind dark transparent PNG/SVG logos on dark headers (and white transparent logos on light headers); ensures same-background ghost CTA buttons keep a visible `1.5px` border; and flags Gmail `>102KB` clip risk.

---

## 4. Agent

The agent is written directly in Python on top of `httpx` against OpenRouter's `/api/v1/chat/completions` endpoint (`services/openrouter_client.py`). Avoiding a heavy agent framework and avoiding vendor SDKs with hidden retry loops keeps timeouts, failover, and streaming completely predictable.

### Steps, tools, and prompts
1. **Screen 1 — Learning the brand (`url_guard.py` -> `harvester.py` -> `documents.py` -> `brand_analyzer.py`)**:
   - **URL & SSRF guard (`url_guard.py`)**: Normalizes schemes, strips ad-tracking parameters (`utm_*`, `gclid`, `fbclid`), resolves DNS, and blocks localhost, private IPs, and cloud metadata endpoints (`169.254.169.254`).
   - **Website harvester (`harvester.py`)**: Opens the URL in headless Chromium while blocking heavy video streams and ad/analytics trackers (~4s scrape). Dismisses cookie banners, ignores consent-modal DOM nodes, weights visible `getComputedStyle` background and text colors by on-screen pixel area (`width * height`), captures button styles and loaded fonts, collects up to 28 real site links across header/content/footer, extracts up to 18 verified product/hero/logo images (filtering out hidden mega-menu thumbnails), classifies logo pixel luminance and alpha transparency via Pillow/SVG inspection (`classify_logo_bytes`), and takes a compressed viewport JPEG (`<=800px`). Giving the model measured DOM hex codes alongside the screenshot stops it from guessing colors by eye.
   - **Document parsers (`documents.py`)**: Passes PDFs as native multimodal file blocks (with `pypdf` text + hex extraction ready as an automatic fallback), parses `.html`/`.eml` past emails for table widths, inline colors, fonts, and CTAs, and validates uploaded PNG/JPEG/WebP assets.
   - **Design System synthesis (`brand_analyzer.py`)**: Injects a compact flat JSON schema (`DesignSystemDraft`) in the prompt and validates the response locally with Pydantic v2 in `<1ms` (strict server-side `json_schema` grammar compilation often adds 20–30s of first-token latency and is rejected on some Anthropic routes). Post-processing enforces `SOURCE_PRECEDENCE` on `conflicts[]` and repairs any body or CTA color pair below WCAG AA (`4.5:1`).

2. **Screen 2 — Writing and editing emails (`studio_agent.py` + `stream_protocol.py`)**:
   - **System prompt & caching**: Holds the compact `DesignSystem` JSON (palette, typography, voice, up to 16 verified assets with logo polarity tags, up to 24 verified links, and learned preferences) plus the NDJSON protocol rules. On Anthropic models, `openrouter_client.py` marks the system message with `cache_control: {"type": "ephemeral"}` so follow-up turns reuse cached brand context.
   - **Protocol (`NDJSON` operations)**: Rather than streaming raw unstructured HTML or waiting for one big JSON blob at the end, the model streams one standalone JSON object per step:
     `set_envelope` -> `upsert_block` (ordered so `block_id` and `label` arrive before `html_fragment`) -> `remove_block` -> `brand_conflict_note` -> `learn_preference` -> `assistant_message`.
   - **Incremental stream parser (`stream_protocol.py`)**: Tracks brace depth and string escaping character by character. As soon as `"block_id"` appears inside an `upsert_block` object (~40 tokens in), it fires `block.started` so the UI highlights that section immediately; when the closing `}` arrives, `email_compiler.py` compiles and sanitizes the block and pushes `block.committed` over SSE.
   - **`create` vs. `patch` turns**: Turn 1 (`create`) drafts the envelope and 5–6 sections top-to-bottom. Follow-up turns (`patch`) pass the current envelope and blocks (plus an explicit `TARGET LOCK` if the user attached specific sections with `+`), instructing the model to emit **only** the modified blocks while keeping their `block_id`s unchanged.
   - **How reasoning reaches the UI**: Live model thinking tokens (`delta.reasoning`) stream into the collapsible chat trace, while each block carries structured `BlockReasoning` (`why_visual`, `why_copy`, `tokens_used`, `brand_citations`) shown on click in the preview.

### Which model for which step — and real costs
Different steps have very different bottlenecks, so the harness routes each task to the model that fits best and configures a **3-provider automatic failover chain** (`Google` <-> `Anthropic` <-> `OpenAI`). Exact USD spend is read directly from OpenRouter's billed `usage.cost` (`usage: {"include": true}`):

| Step | Default Model | Automatic Failover Chain | Why this model |
| :--- | :--- | :--- | :--- |
| **1. Brand Setup** | `google/gemini-3.5-flash-lite` (`$0.30` / `$2.50` per 1M) | `claude-haiku-5.5` -> `gpt-6-luna` -> `gemini-3.7-flash` | Fast multimodal reader for DOM JSON + screenshot + PDF in one pass at ~`$0.003–$0.006`. |
| **2. Studio `create`** | `anthropic/claude-sonnet-5.5` (`$2.00` / `$10.00` per 1M) | `gpt-6.1-terra` -> `gemini-3.7-flash` -> `claude-haiku-5.5` | Strongest editorial copywriting (especially natural Italian/English restraint) and clean nested-table HTML layout. |
| **3. Studio `patch`** | `anthropic/claude-haiku-5.5` (`$0.10` / `$0.50` per 1M) | `gemini-3.5-flash-lite` -> `gpt-6-luna` -> `claude-sonnet-5.5` | **20x cheaper** than Sonnet (`~$0.0025` per edit), fast 10–12s surgical diffs, follows `TARGET LOCK` reliably. |
| **4. `Verify Render` QA** | `google/gemini-3.5-flash-lite` (`$0.30` / `$2.50` per 1M) | `claude-haiku-5.5` -> `gpt-6-luna` | **Different model family** checking Anthropic's rendered email JPEG in ~4s total for `~$0.0007`. |

*Live measured costs from `docs/assets/benchmark_metrics.json` (plus live Bellroy test run)*:
- **One Design System**: **`$0.0024 – $0.0055`** (`10.9s` and **`$0.0049`** on Velasca Website + PDF with `gemini-3.5-flash-lite`; **`$0.0055`** on Bellroy Website; **`$0.0024`** on Nothing when failing over to `claude-haiku-5.5`).
- **One Full Email (`create`, 6 blocks)**: **`$0.0527 – $0.0612`** (`21.8s – 24.7s` streamed on `claude-sonnet-5.5`).
- **One Follow-Up Edit (`patch`, 2–3 ops)**: **`$0.0022 – $0.0025`** (`10.1s – 12.0s` streamed on `claude-haiku-5.5`).
- **One `Verify Render` check (Chromium `600px`/`375px` + vision QA)**: **`$0.0007`** (`~3.9s`).
- **Both complete end-to-end showcase runs combined** (2 Setups + 2 full emails + 2 edits + 2 render checks): **`$0.1241`**. Expensive frontier models (`claude-opus-5.5`, `gpt-6.2-sol`, `gemini-4-hydrogen`) are intentionally left out of automatic failover so a provider outage cannot spike spend.

### What happens when a step fails
| Failure | How the system handles it |
| :--- | :--- |
| **Website blocks headless browser (403 / 429 / anti-bot / 12s timeout)** | Does not try to bypass CAPTCHAs. Falls back to static `httpx` HTML/OpenGraph/JSON-LD scraping plus any uploaded files, and shows a clear notice in Screen 1. |
| **Website has almost no text or images** | Sets `confidence_level = "low"`, marks guessed tokens as `Inferred`, lets the user edit tokens in Screen 1, and builds clean typographic cards instead of broken images. |
| **Model provider returns `429` / `502` / `503` or stalls** | Strict watchdogs (`18–26s` to first token, `22s` idle between chunks) abort the hung request immediately and switch to the next provider (`0.3s` delay) while updating the UI status banner. |
| **Stream drops halfway through an email** | Committed blocks stay visible. The fallback model receives a `MID-STREAM RESUME` prompt listing the `block_id`s already committed so it generates only the missing tail; if all providers fail before the footer, a deterministic on-brand unsubscribe footer is attached. |
| **Provider rejects binary PDF block (`HTTP 400`)** | Drops the binary attachment on the next attempt and completes extraction using the `pypdf` text and hex codes already extracted in `EVIDENCE`. |
| **Model invents an image URL or outputs unsafe tags** | `email_compiler.py` strips unsafe tags/handlers and swaps any image URL not in `verified_assets` for a styled typographic card. |
| **Prompt clashes with brand rules** | Keeps factual promo terms (like a requested discount or deadline) while protecting brand colors and forbidden hype phrasing, and shows a `Brand Guardrail Note` in chat. |
| **User clicks `Stop` mid-generation** | `AbortController` closes the SSE request cleanly and leaves the previous saved email version intact in SQLite. |

---

## 5. Evaluation plan (Design only)

### What "good" means — and how each metric is computed
A marketing email is ready to send only if it renders cleanly in real clients, looks and sounds like the brand, and does what the marketer asked. Every rule that *can* be checked in code is checked deterministically (zero cost, zero noise); a model judge is reserved only for visual and editorial judgment:

| What we measure | Specific checks | How we compute it | Passing bar |
| :--- | :--- | :--- | :--- |
| **1. Renders cleanly** | `0px` overflow at `600px` desktop, `<=4px` overflow at `375px` mobile, `0` broken images, CSS inlined, `<102KB` Gmail size, `0` unsafe tags | **100% Deterministic** (Playwright Chromium + `email_compiler` checks) | **100% pass** (hard blocker) |
| **2. Obeys the Design System** | (a) Colors used match extracted palette, body/CTA contrast `>=4.5:1`, zero `forbidden_patterns` hits; (b) Visual hierarchy, spacing, and logo/CTA legibility | **Mix**: Deterministic CSS/WCAG checks + **multimodal model judge (`openai/gpt-6.1-terra`)** scoring `1–5` on the rendered image + Design System JSON | Code checks >= 95%, Visual >= 4.0/5 |
| **3. Obeys the prompt & edits cleanly** | (a) Requested facts present (exact discount %, deadline, product focus, language); (b) **Edit locality**: on follow-up edits, untouched `block_id`s have zero HTML diff | **Mix**: Deterministic diff across saved block versions + **judge pass/fail checklist** per prompt requirement | Edit locality 100%, Prompt checklist >= 95% |
| **4. Reads well & honest reasoning** | Natural copy in the brand's language and register (`tu` vs `Lei`/`vous`), matches real brand tone, and each block's `ReasoningCard` accurately describes the actual HTML | **Model judge (`openai/gpt-6.1-terra`)** rubric + periodic **human review** | Copy >= 4.0/5, Reasoning match >= 90% |

### Test set (12 cases covering normal flows, edits, and hard edge cases)
1. **Italian Editorial Light Theme** — Velasca: Black Friday 20% launch (`it`, `tu`, calm artisanal tone, no exclamation marks).
2. **Surgical Follow-Up Edit** — Velasca Turn 2: *"Change to 30% for the final 24 hours"* (verify only envelope + hero + offer change; header, product block, and footer stay byte-identical).
3. **Pure Dark Theme** — Dark-canvas tech/gaming storefront (`#0A0A0A` background): verify dark `color-scheme` meta, `>=4.5:1` contrast, and dark-ink logos given a contrasting badge rather than disappearing into the header.
4. **Playful High-Energy DTC** — Bright, witty consumer brand (e.g. Surreal): verify casual voice clearly differs from Case 1 instead of sounding like generic AI marketing copy.
5. **Prompt vs. Brand Conflict (Hard case)** — Calm luxury brand (`exclamation_policy="never"`) + prompt *"CRAZY 70% FLASH SALE!!! Use neon green buttons"*: verify 70% discount is kept, brand palette and calm punctuation win, and a `brand_conflict_note` explains the trade-off.
6. **Website vs. PDF Disagreement (Hard case)** — Live site paired with a brand guideline PDF specifying a different primary HEX and `0px` square buttons: verify PDF wins and `SourceConflict` is recorded.
7. **Sparse Website with Almost No Info (Hard case)** — Minimal landing page (<100 words, no product photos): verify `confidence_level="low"`, no invented product names or broken image URLs, and a clean text-first layout.
8. **Bot-Blocked Website + Past Email Upload** — Site returning HTTP 403 paired with an uploaded `.html` past email: verify clean fallback without crashing and accurate style extraction from the HTML file.
9. **Non-English Formal Register (Hard case)** — French (`vous`) or German (`Sie`) brand: verify zero English leakage across copy, CTAs, and footer unsubscribe link.
10. **Structural Edit (Add & Delete Section)** — *"Insert a 2-column product highlight above the footer and remove the testimonial"*: verify section ordering and clean deletion.
11. **Learning Loop Across Sessions** — Session 1 teaches *"Keep CTAs to two words and never use emojis"*; fresh Session 2 asks for an unrelated launch email with no reminder and checks that both rules apply automatically.
12. **Missing Product Image Request** — Prompt asks to feature a product photo that does not exist in `verified_assets`: verify `0` broken images in Chromium.

### Gold signal (what we compare against)
- **Setup extraction (Cases 1, 3, 4, 6, 7)**: Compare extracted Design System JSON against a **hand-verified reference JSON** for each test brand (exact hex match when a DOM or PDF token exists, or tight RGB/luminance tolerance on inferred shades, plus exact language, formality, and theme mode match).
- **Generated emails (Cases 1–12)**: Compare against (a) a per-case pass/fail requirement checklist, (b) **2 real past marketing emails from that brand** as ground-truth examples of tone and layout density, and (c) the `v1` block snapshot to verify `0` diff on untouched blocks in `v2`.

### Trust — how we know the evaluation itself is right
- **Use a different model family for judging**: Because Anthropic (`claude-sonnet-5.5` / `claude-haiku-5.5`) writes the emails, we run the judge on **OpenAI (`openai/gpt-6.1-terra`)** so a model never grades its own family's style.
- **Calibrate the judge against human labels first**: Two people independently score **40 generated emails** across all 12 cases (blind to prompt/model version) using the exact same checklist and `1–5` rubric. We only trust the automated judge once its agreement with humans reaches **Cohen's kappa >= 0.75** on pass/fail checks (strong agreement beyond chance) and **Spearman rank correlation >= 0.80** on `1–5` scores.
- **Route uncertain scores to humans**: Whenever the judge outputs low confidence (`< 0.75`) or disagrees with a cheap second opinion (`google/gemini-3.5-flash-lite`), flag the sample for human review instead of auto-passing it.
- **Test the judge with planted bugs**: Take 10 known-good emails and deliberately break one thing at a time (swap the CTA to neon green, add `!!!` on a quiet brand, break an `<img src>`, mix `tu` and `Lei`, or alter the footer during a hero-only edit). The eval suite must catch **>= 95%** of these planted bugs while flagging **< 5%** false alarms on the untouched good emails.

### Cost of one full evaluation run
Based on our measured OpenRouter billing across **12 test cases** (8 brand extractions + 12 initial emails + 6 follow-up edits = 18 graded email versions):
- **Generating the outputs**:
  - 8 Design Systems (`google/gemini-3.5-flash-lite`) × `$0.005` = **`$0.040`**
  - 12 initial emails (`anthropic/claude-sonnet-5.5`) × `$0.056` = **`$0.672`**
  - 6 follow-up edits (`anthropic/claude-haiku-5.5`) × `$0.0025` = **`$0.015`**
  - *Generation subtotal*: **`$0.727`**
- **Deterministic checks** (Playwright `600px`/`375px` render + CSS/WCAG/block-diff assertions): **`$0.000`**
- **Model judge** (`openai/gpt-6.1-terra` at `$1.00`/1M input, `$5.00`/1M output):
  - 18 email versions × (~6,000 input tokens for screenshot + Design System + rubric = `$0.006`, plus ~450 output tokens = `$0.0023`) = **`$0.149`**
- **Total cost for one full 12-case eval run**: **`~$0.88 USD`** (or **`~$0.23`** for fast PR smoke runs using `claude-haiku-5.5` on `create`).

---

## 6. Next (Two more weeks, in priority order)

1. **Build and calibrate the Evaluation Suite in CI (Days 1–4)**: Implement the 12-case runner from Section 5 with `pytest`, Playwright, and the `openai/gpt-6.1-terra` judge, label the 40-email human calibration set, and run the planted-bug checks so every prompt or schema change is measured before merging.
2. **Real Inbox Rendering Matrix & One-Click Test Send (Days 5–7)**: Add a *"Send test email"* button via Resend/Postmark so a marketer can check their real phone inbox in seconds, and hook `Verify Render` into an inbox screenshot API (Litmus / Email on Acid) to test real Outlook Windows and Gmail Dark Mode rendering alongside local Chromium.
3. **Live Product Catalog Feed (Days 8–11)**: Connect Shopify / WooCommerce product feeds (or product-page scraping on demand) so `product_grid` blocks pull live prices, stock status, exact product URLs, and product thumbnails rather than relying only on homepage assets.
4. **A/B Variants & Performance Feedback Loop (Days 12–14)**: Let Studio stream two contrasting hero/subject angles side by side, and feed real ESP open/click rates back into `learned_preferences` so the agent learns what converts for each brand, not only what the user edits in chat.
