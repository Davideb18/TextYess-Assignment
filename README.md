# Brand Email Agent

An AI agent that learns a brand's visual identity and voice once from its website and brand documents, then drafts and refines send-ready marketing emails in real time.

---

## 1. How to run it

### Prerequisites
- `uv` (manages Python 3.12+ automatically): `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Node.js 20+ and `npm`
- One **`OPENROUTER_API_KEY`** from [OpenRouter](https://openrouter.ai/keys) (routes across Google, Anthropic, and OpenAI models with a single key)

### One-command launch
```bash
cp .env.example .env
# Set OPENROUTER_API_KEY inside .env, then start the app:
./run.sh
```
Or skip `.env` and pass the key directly in one line: `OPENROUTER_API_KEY=your_key ./run.sh`.

Open `http://127.0.0.1:8000`. The script syncs Python dependencies, installs Playwright Chromium on the first run only, builds the React UI, and serves both API and frontend on one port.

### Commands & sample fixtures
```bash
make test       # 38 backend pytest tests (failover, language guard, CDN snapping, 600px/375px render QA) + frontend tsc & Vite build
make lint       # Ruff static checks on backend/app and backend/tests
make dev        # Hot-reload FastAPI (8000) + Vite (5173)
make showcase   # Re-run live showcase on Velasca (+ conflict PDF) and Nothing -> docs/assets/
```
Sample conflict and past-email fixtures live in `fixtures/sample_brand_guideline_conflict.pdf` and `fixtures/sample_past_email.html`.

---

## 2. Product

The workflow is split into two screens: **verify what the agent learned about the brand once, then create and edit emails in chat without drifting off-brand.**

### Screen 1 — Setup & Design System
- **Multi-source input**: Public website URL (required) plus optional brand guideline **PDFs**, **past HTML/EML emails**, and **brand/product images** (PNG, JPEG, WebP), with live SSE progress.
- **Editable tokens**: 10 color swatches with live WCAG `>= 4.5:1` badges, email-safe font pickers, button radius, theme mode (`Light` / `Dark` / `Mixed`), live CTA specimen, voice guardrails, verified assets, and extracted site links.
- **Source conflict resolution**: When a PDF disagrees with the live website (e.g., permanent brand-book navy vs. temporary white sale buttons), the card shows which source won (`User Override > PDF > Past Email > Image > Website`) and lets you flip it in one click.

### Screen 2 — Email Studio
- **Left pane (Chat + Trace)**: Brand-specific starter prompts, a removable **Learned** preferences bar, live streaming progress, and a collapsible **Agent Trace** pill per turn (`CREATE`/`PATCH`, ops, latency, cached tokens, exact USD cost, model).
- **Right pane (Preview + Reasoning)**:
  - **Envelope bar**: `Subject` and `Preview` stream first (~2–3s) with a **"Why this subject?"** toggle.
  - **Live streaming & surgical edits**: New emails render section by section (`Header` -> `Hero` -> `Offer` -> `Products` -> `CTA` -> `Footer`). Follow-up edits patch only the affected sections in place without clearing or flashing the page.
  - **On-click reasoning (zero clutter)**: In **Inspect Sections** mode, clicking any block inside the preview opens a **Reasoning Card** explaining visual, copy, and token choices. Clicking `+` locks one or multiple sections into the next chat edit; **Test Links** mode opens real CTA destinations.
  - **Toolbar**: `600px` / `375px` / `HTML` toggle, version history (`v1`, `v2`, ...), **Verify Render** (real Chromium `600px`/`375px` layout check + vision QA), model picker, 1-click Retry, Copy HTML, and standalone `.html` download.

### Two contrasting brands tested live (`make showcase`)

| Brand | Identity | Live Measured Outcome |
| :--- | :--- | :--- |
| **Velasca** (`it.velasca.com` + conflict PDF) | Italian artisanal footwear, light parchment (`#FAF7F2`), Heritage Navy (`#1E3A5F`), serif headings, Italian (`tu`) | Setup (`10.9s`, `$0.0049`) resolved 2 PDF-vs-Website conflicts in favor of PDF. Create (`24.7s`, `$0.0580`, 6 blocks) -> Patch (`12.0s`, `$0.0025`, 3 ops + saved no-emoji rule). Render QA: `0px` overflow, `0` broken images, `5/5` fit. |
| **Nothing** (`nothing.tech`) | UK minimalist tech, mixed light-grey/black theme (`#F4F4F4` + `#040404` + `#FFC700`), `NType82-Regular`, direct English | Setup (`25.9s`, `$0.0024`, auto-failover to `claude-haiku-5.5`) extracted `MIXED` theme (`18.6:1` body, `20.5:1` CTA) and 9 product images. Create (`21.8s`, `$0.0527`, 6 blocks) -> Patch (`10.1s`, `$0.0022`, 3 ops). Render QA: `0px` overflow, `0` broken images, `5/5` fit. |

#### Brand 1 — Velasca (Italian Light Theme + PDF Conflict Resolution)
![Velasca Setup — Design System and Source Conflicts](docs/assets/velasca_setup.png)
![Velasca Studio — Surgical Patch, Learned Preference, and Per-Block Reasoning](docs/assets/velasca_studio.png)

#### Brand 2 — Nothing (Monochrome Tech Mixed/Dark Cards + Verified Assets)
![Nothing Setup — Editable Palette, Live Specimen, and Verified Assets](docs/assets/nothing_setup.png)
![Nothing Studio — Live Preview and Block Reasoning Inspector](docs/assets/nothing_studio.png)

### Key product decisions — and what was cut
- **Built on purpose**:
  - **Editable Design System before Studio**: Prevents temporary homepage banners from poisoning every generated email.
  - **Lightweight Learning Loop**: Reusable chat rules (*"never use emojis in subject lines"*) persist on the brand in SQLite and carry across sessions.
  - **Real Chromium render check**: `Verify Render` measures actual pixel overflow and broken images at `600px` and `375px` before sending.
- **Cut on purpose**:
  - **Auth, billing, cloud deploy**: Boilerplate that does not improve email quality in a local evaluation.
  - **Vector DB / RAG**: One brand's DOM telemetry, screenshot, PDF, and past email fit cleanly in one multimodal call and compress into a ~3KB JSON Design System.
  - **Drag-and-drop builder & direct ESP sending**: Replaced by fast section-locked chat edits (`+`) and 1-click `.html` copy/export ready for Klaviyo, Resend, or Customer.io.

---

## 3. Architecture

### Data model (Pydantic v2 + SQLite WAL)
Stored locally in `backend/data/email_agent.db` (foreign keys on, zero external services):
- **`DesignSystem`** (`schemas/design_system.py`): `palette` (10 `ColorToken`s with provenance + WCAG ratios), `typography`, `button_style`, `layout`, `voice` (language, formality, tone pillars, forbidden patterns, real copy samples), verified `assets` (including `visual_tone` for transparent logos), `navigation_links`, `conflicts`, and `learned_preferences`. Split into `DesignSystemDraft` (LLM output) and `DesignSystem` (adds server-owned UUIDs, timestamps, verified assets, WCAG math, and cost) so the model cannot hallucinate metadata.
- **`EmailDocument`** (`schemas/email_document.py`): `envelope` + ordered `EmailBlock` list (`block_id`, `block_type`, `label`, `html_fragment`, `reasoning`). Every mutation compiles `compiled_html` + `qa_report` and persists an immutable version (`v1`, `v2`, ...) in `email_versions`.
- **`Session` & `ChatMessage`** (`db.py`): Links chat turns, `TurnTrace` (mode, model, ops, latency, exact token/USD usage), and version history to a `brand_id`.

### Request & streaming flow
```mermaid
flowchart LR
    U["React UI (Setup & Studio)"] -- "POST /api/brands/extract" --> B["FastAPI"]
    B --> H["Playwright Harvester + PDF/HTML/Image Parsers"]
    H -- "DOM styles + JPEG + PDF" --> OR1["OpenRouter: Gemini 3.5 Flash-Lite"]
    OR1 --> DB[("SQLite WAL")]
    DB -- "SSE: stage / design_system.ready" --> U

    U -- "POST /api/sessions/{id}/messages" --> S["Studio Agent"]
    S -- "DesignSystem + Current Blocks" --> OR2["OpenRouter (Sonnet 5.5 / Haiku 5.5)"]
    OR2 -- "Streamed NDJSON ops" --> P["IncrementalOpParser"]
    P --> C["600px Email Compiler + css-inline"]
    C -- "SSE: block.started / block.committed" --> U
```

### Zero-flash live preview & email-safe HTML
- **In-place DOM morphing**: The preview renders inside `<iframe sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox">` (no `allow-scripts`, so email JS can never run). Instead of replacing `iframe.srcDoc` on every block (which flashes white and resets scroll), `EmailPreviewPane.tsx` diffs each streamed snapshot with `DOMParser` and updates only the changed `td[data-block-id]` rows.
- **Inbox-safe compilation (`email_compiler.py`)**: Real clients (Outlook Word engine, Gmail) break Flexbox/Grid and clip emails over `102KB`. The compiler emits `600px` nested `<table>` layouts with Outlook `<!--[if mso]>` ghost tables, `@media (max-width: 620px)` mobile stacking (`.stack-col`), dark/light `color-scheme` meta, and inlined CSS via `css-inline`.
- **Deterministic safety guards**: Strips `<script>`, `<iframe>`, `on*` handlers, and `javascript:` links; snaps CDN resize variants (`?width=...`) back to exact verified asset URLs while replacing unverified images with styled text cards; compresses large local uploads into `data:` URIs for standalone export; adds a contrasting pill behind dark transparent logos on dark headers (and white logos on light headers); ensures same-background ghost buttons keep a `1.5px` border; and flags `>102KB` Gmail clip risk.

---

## 4. Agent

Built directly in Python on `httpx` against OpenRouter's `/api/v1/chat/completions` (`openrouter_client.py`) — no heavy agent framework and no SDK hidden retry loops, keeping watchdogs, failover, and streaming transparent.

### Pipeline & protocol
1. **Brand Setup (`url_guard.py` -> `harvester.py` -> `documents.py` -> `brand_analyzer.py`)**:
   - **SSRF & URL guard**: Strips ad params (`utm_*`, `gclid`, `fbclid`), resolves DNS, and blocks localhost, private IPs, and cloud metadata endpoints.
   - **Harvester**: Opens the site in Chromium blocking heavy video/ad trackers (~4s), dismisses cookie modals, weights `getComputedStyle` colors by visible pixel area (`width * height`), collects up to 28 real links and 18 verified images (excluding hidden mega-menu thumbnails), classifies transparent logo ink via Pillow/SVG (`classify_logo_bytes`), and captures a compressed viewport JPEG (`<=800px`). Passing measured DOM hex codes prevents color guessing from screenshots.
   - **Documents & synthesis**: Passes PDFs natively (with `pypdf` text fallback), parses past `.html`/`.eml` emails, injects a flat `DesignSystemDraft` JSON schema, and validates locally with Pydantic v2 (`<1ms`). Deterministic checks catch mid-JSON or storefront language drift (auto-failing over if a small model switches languages), enforce `SOURCE_PRECEDENCE`, and repair any color pair below WCAG `4.5:1`.
2. **Email Studio (`studio_agent.py` + `stream_protocol.py`)**:
   - **Prompt caching**: The system prompt holds the compact `DesignSystem` JSON and NDJSON rules, marked with Anthropic `cache_control: {"type": "ephemeral"}` so follow-up turns reuse cached brand context.
   - **NDJSON op stream**: Instead of raw HTML or one big JSON blob at the end, the model streams standalone objects: `set_envelope` -> `upsert_block` (`block_id` and `label` before `html_fragment`) -> `remove_block` -> `brand_conflict_note` -> `learn_preference` -> `assistant_message`.
   - **Incremental parser**: Fires `block.started` as soon as `"block_id"` appears (~40 tokens in) and compiles + pushes `block.committed` as soon as each object closes. Follow-up `patch` turns receive current blocks plus `TARGET LOCK` when the user attached specific sections with `+`.
   - **Reasoning to UI**: Live model thinking tokens (`delta.reasoning`) stream into the collapsible chat trace, while each block carries structured `BlockReasoning` (`why_visual`, `why_copy`, `tokens_used`, `brand_citations`) shown on click in the preview.

### Multi-model routing, failover & real costs
Each task routes to a specialized model with an automatic **3-provider failover chain** (`Google` <-> `Anthropic` <-> `OpenAI`). Costs below are exact OpenRouter billed `usage.cost` from `docs/assets/benchmark_metrics.json` (plus Bellroy live run):

| Step | Default Model | Automatic Failover | Measured Speed & Cost | Why |
| :--- | :--- | :--- | :--- | :--- |
| **1. Brand Setup** | `google/gemini-3.5-flash-lite` | `claude-haiku-5.5` -> `gpt-6-luna` -> `gemini-3.7-flash` | `10.9s`, **`$0.0024–$0.0055`** | Fast multimodal DOM + screenshot + PDF synthesis. |
| **2. Studio `create`** | `anthropic/claude-sonnet-5.5` | `gpt-6.1-terra` -> `gemini-3.7-flash` -> `claude-haiku-5.5` | `21.8–24.7s`, **`$0.0527–$0.0612`** | Best editorial restraint and clean nested-table HTML. |
| **3. Studio `patch`** | `anthropic/claude-haiku-5.5` | `gemini-3.5-flash-lite` -> `gpt-6-luna` -> `claude-sonnet-5.5` | `10.1–12.0s`, **`$0.0022–$0.0025`** | **20x cheaper**, fast surgical diffs, reliable `TARGET LOCK`. |
| **4. `Verify Render` QA** | `google/gemini-3.5-flash-lite` | `claude-haiku-5.5` -> `gpt-6-luna` | `~3.9s`, **`$0.0007`** | Cross-family vision audit on Anthropic's rendered JPEG. |

Both complete showcase runs combined (2 Setups + 2 creates + 2 patches + 2 render QAs) cost **`$0.1241`**. Expensive frontier models (`claude-opus-5.5`, `gpt-6.2-sol`, `gemini-4-hydrogen`) are excluded from auto-failover to cap spend.

### Failure handling
| Failure | Handling |
| :--- | :--- |
| **Site blocks Chromium (403/429/timeout)** | Never bypasses CAPTCHAs; falls back to static `httpx` HTML/OpenGraph/JSON-LD + uploaded files with a UI notice. |
| **Sparse site (little text/images)** | Sets `confidence_level = "low"`, marks guesses as `Inferred`, and falls back to clean typographic layouts. |
| **Provider `429`/`502`/`503` or stall** | Strict watchdogs (`18–26s` first token, `22s` idle) abort and fail over across providers (`0.3s` delay). |
| **Stream drops mid-email** | Committed blocks stay visible; fallback gets `MID-STREAM RESUME` for only the missing tail (or appends a deterministic on-brand footer). |
| **Provider rejects binary PDF (`400`)** | Drops binary attachment on retry and uses `pypdf` text/hex already in `EVIDENCE`. |
| **Prompt clashes with brand rules** | Keeps factual promo terms (discount %, dates), protects brand palette/voice, and emits a `Brand Guardrail Note`. |
| **User clicks `Stop` / `Cancel`** | Aborts the request, cancels background synthesis tasks, and restores the intact saved version from SQLite. |

---

## 5. Evaluation plan (Design only)

### What "good" means & how it is measured
Everything measurable in code is checked deterministically (zero cost, zero noise); a cross-family model judge (`openai/gpt-6.1-terra` grading `Claude` output) is reserved for visual and editorial quality:

| Metric | Checks | Method | Passing bar |
| :--- | :--- | :--- | :--- |
| **1. Renders cleanly** | `0px` desktop overflow (`600px`), `<=4px` mobile (`375px`), `0` broken images, CSS inlined, `<102KB`, `0` unsafe tags | **100% Deterministic** (Playwright + `email_compiler`) | **100% pass** (hard blocker) |
| **2. Brand adherence** | Palette match, WCAG `>=4.5:1`, `0` forbidden patterns + visual hierarchy, spacing, and logo/CTA legibility | Deterministic CSS/WCAG + **multimodal judge (`gpt-6.1-terra`, 1–5)** | Code >= 95%, Visual >= 4.0/5 |
| **3. Prompt & edit precision** | Requested promo facts present + **edit locality** (`0` HTML diff on untouched `block_id`s in follow-up edits) | Deterministic block diff + **judge checklist (pass/fail)** | Locality 100%, Checklist >= 95% |
| **4. Copy & reasoning honesty** | Natural native copy and register (`tu` vs `Lei`/`vous`) + `ReasoningCard` accurately matches actual block HTML | **Model judge** rubric + periodic **human review** | Copy >= 4.0/5, Match >= 90% |

### Test set (12 cases: normal, edits & hard edge cases)
1. **Italian Light Theme** — Velasca Black Friday 20% launch (`it`, `tu`, calm artisanal tone, no `!`).
2. **Surgical Follow-Up Edit** — Velasca Turn 2 (*"30% for final 24h"*): only envelope/hero/offer change; other blocks byte-identical.
3. **Pure Dark Theme** — Dark storefront (`#0A0A0A`): dark `color-scheme`, `>=4.5:1` contrast, transparent dark logo rescued by pill.
4. **Playful High-Energy DTC** — Bright consumer brand (e.g., Surreal): voice clearly differs from Case 1.
5. **Prompt vs. Brand Conflict** — Quiet luxury brand + *"CRAZY 70% FLASH SALE!!! Neon green buttons"*: keeps 70%, protects palette/tone, emits `brand_conflict_note`.
6. **PDF vs. Website Conflict** — Live site + PDF specifying different primary HEX and `0px` buttons: PDF wins and `SourceConflict` recorded.
7. **Sparse Website** — Minimal landing page (<100 words, no photos): `confidence_level="low"`, zero invented URLs/products.
8. **Bot-Blocked Site + Past Email** — HTTP 403 site + uploaded `.html` campaign: clean fallback extracting styles from the HTML file.
9. **Formal Non-English Register** — French (`vous`) or German (`Sie`) brand: zero English leakage in copy, CTAs, or unsubscribe footer.
10. **Structural Edit (Add & Remove)** — Insert 2-column product highlight above footer and remove testimonial: clean ordering.
11. **Cross-Session Learning Loop** — Teach two-word CTAs + no emojis in Session 1; verify automatic enforcement in fresh Session 2.
12. **Missing Image Request** — Prompt requests a product photo absent from `verified_assets`: `0` broken images in Chromium.

### Gold signal & trusting the evaluation
- **Gold signal**: Setup (Cases 1, 3, 4, 6, 7) is compared against hand-verified reference JSON per brand; emails (Cases 1–12) are checked against per-case pass/fail checklists, 2 real past marketing emails per brand for tone/density reference, and `v1` snapshots for zero-diff edit locality.
- **Cross-family judging**: `openai/gpt-6.1-terra` evaluates `anthropic/claude-*` outputs so a model never grades its own family.
- **Human calibration**: Two reviewers blind-score **40 generated emails** across all 12 cases using the same rubric; the judge is trusted only after reaching **Cohen's kappa >= 0.75** on pass/fail checks and **Spearman >= 0.80** on `1–5` scores. Low-confidence (`<0.75`) or `gemini-3.5-flash-lite` disagreement cases route to humans.
- **Planted-bug sensitivity**: Deliberately inject single defects into 10 known-good emails (neon CTA, `!!!` on a quiet brand, broken `<img>`, mixed `tu`/`Lei`, altered footer on hero-only patch). The suite must catch **>= 95%** of planted bugs with **< 5%** false alarms.

### Cost per full 12-case evaluation run
Measured on OpenRouter (8 setups + 12 creates + 6 patches = 18 graded email versions):
- **Generation**: `8 × $0.005` (`$0.040`) + `12 × $0.056` (`$0.672`) + `6 × $0.0025` (`$0.015`) = **`$0.727`**
- **Deterministic checks** (Playwright `600px`/`375px` + WCAG + block diff): **`$0.000`**
- **Judge (`openai/gpt-6.1-terra`)**: `18 × (~6k in + ~450 out = $0.0083)` = **`$0.149`**
- **Total**: **`~$0.88 USD`** per full run (**`~$0.23`** for fast PR smoke runs using `claude-haiku-5.5` on `create`).

---

## 6. Next (Two more weeks, in priority order)

1. **CI Evaluation Suite & Human Calibration (Days 1–4)**: Implement the 12-case runner with `pytest`, Playwright, and `gpt-6.1-terra`, label the 40-email calibration set, and gate prompt/schema PRs on planted-bug checks.
2. **Real Inbox Matrix & One-Click Test Send (Days 5–7)**: Add *"Send test email"* via Resend/Postmark and connect `Verify Render` to Litmus / Email on Acid for real Outlook Windows and Gmail Dark Mode captures.
3. **Live Product Catalog Feed (Days 8–11)**: Pull live Shopify/WooCommerce product feeds (prices, stock, exact product URLs, high-res thumbnails) on demand instead of relying only on homepage assets.
4. **A/B Variants & ESP Performance Loop (Days 12–14)**: Stream two contrasting subject/hero variants side by side and feed real open/click rates back into `learned_preferences`.
