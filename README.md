# Brand Email Agent

An AI agent that learns a brand's look and voice once from its website and brand files, then writes and edits send-ready marketing emails in real time.

---

## 1. How to run it

### Prerequisites

- `uv` (installs Python 3.12+ automatically): `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Node.js 20+ and `npm`
- One **`OPENROUTER_API_KEY`** from [OpenRouter](https://openrouter.ai/keys) (lets the app call Google, Anthropic, and OpenAI models with one key)

### Start the app

```bash
cp .env.example .env
# Add your OPENROUTER_API_KEY inside .env, then run:
./run.sh
```

Or skip `.env` and pass the key directly: `OPENROUTER_API_KEY=your_key ./run.sh`.

Open `http://127.0.0.1:8000`. The script installs dependencies, downloads Playwright Chromium on the first run only, builds the React frontend, and runs everything on one port.

### Commands & sample files

```bash
make test       # 38 backend pytest tests + frontend TypeScript check & Vite build
make lint       # Ruff checks on backend/app and backend/tests
make dev        # Hot-reload FastAPI (8000) + Vite (5173)
make showcase   # Re-run live showcase on Velasca & Nothing -> docs/assets/
```

Sample files to test PDF-vs-website conflicts and past HTML emails are in `fixtures/`:

- `fixtures/sample_brand_guideline_conflict.pdf`
- `fixtures/sample_past_email.html`

---

## 2. Product

The app has two screens: **check what the agent learned about the brand once, then write and refine emails in chat.**

### Screen 1 — Setup & Design System

- **Inputs**: A website URL (required) plus optional **PDF brand guidelines**, **past HTML/EML emails**, and **images** (PNG, JPEG, WebP).
- **Live progress**: Shows each step as it runs (`validate`, `documents`, `harvest`, `synthesize`, `finalize`) over SSE.
- **Editable Brand Profile**: Shows what the agent extracted before you generate any email:
  - 10 editable colors with live WCAG contrast badges (`>= 4.5:1`).
  - Email-safe fonts, button radius, theme mode (`Light` / `Dark` / `Mixed`), and a live preview box.
  - Brand voice, formality (`tu` / `Lei` / `vous` / `Sie`), tone pillars, and editable forbidden phrases.
  - Verified images and real site links, each tagged with its source (`PDF`, `Past Email`, `Website`, `Edited`, `Inferred`).
- **Source conflicts**: If a PDF disagrees with the live website (for example, brand-book navy vs. white sale buttons on the homepage), the card shows why the PDF won and lets you flip back to the website value in one click.

### Screen 2 — Email Studio

- **Left panel (Chat + Trace)**: Brand-specific starter prompts, a **Learned** bar with saved rules you can remove in one click, live progress while streaming, and a collapsible **Agent Trace** on every reply (mode, ops, time, cached tokens, exact USD cost, model).
- **Right panel (Live Preview + Reasoning)**:
  - **Subject bar**: Subject and preview text appear first (~2–3s) with a **"Why this subject?"** button.
  - **Live streaming & targeted edits**: New emails appear section by section (`Header` -> `Hero` -> `Offer` -> `Products` -> `CTA` -> `Footer`). Follow-up edits change only the sections that need updating, without clearing the preview.
  - **Click-to-inspect reasoning**: In **Inspect Sections** mode, clicking any block opens a **Reasoning Card** explaining why the agent picked those colors, copy, and tokens. Clicking `+` locks one or more sections for your next chat edit. **Test Links** mode opens real links normally.
  - **Toolbar**: `600px` desktop / `375px` mobile / `HTML` view, version selector (`v1`, `v2`, ...), **Verify Render** (real Chromium layout check + screenshot audit), model selector, Retry, Copy HTML, and `.html` download.

### Two contrasting brands tested live (`make showcase`)

| Brand | Identity | Live Results |
| :--- | :--- | :--- |
| **Velasca** (`it.velasca.com` + conflict PDF) | Italian artisanal footwear, warm cream (`#FAF7F2`), Heritage Navy (`#1E3A5F`), serif headings, Italian (`tu`) | Setup (`10.9s`, `$0.0049`) resolved 2 PDF-vs-website conflicts in favor of the PDF. Create (`24.7s`, `$0.0580`, 6 blocks) -> Patch (`12.0s`, `$0.0025`, 3 ops + saved no-emoji rule). Render check: `0px` overflow, `0` broken images, `5/5` fit. |
| **Nothing** (`nothing.tech`) | UK minimalist tech, grey/black mixed theme (`#F4F4F4` + `#040404` + `#FFC700`), `NType82-Regular`, direct English | Setup (`25.9s`, `$0.0024`, auto-failover to `claude-haiku-5.5`) extracted `MIXED` theme (`18.6:1` body, `20.5:1` CTA) and 9 product images. Create (`21.8s`, `$0.0527`, 6 blocks) -> Patch (`10.1s`, `$0.0022`, 3 ops). Render check: `0px` overflow, `0` broken images, `5/5` fit. |

#### Brand 1 — Velasca (Italian Light Theme + PDF Conflict Resolution)

![Velasca Setup — Design System and Source Conflicts](docs/assets/velasca_setup.png)

![Velasca Studio — Surgical Patch, Learned Preference, and Per-Block Reasoning](docs/assets/velasca_studio.png)

#### Brand 2 — Nothing (Monochrome Tech Mixed Theme + Verified Product Assets)

![Nothing Setup — Editable Palette, Live Specimen, and Verified Assets](docs/assets/nothing_setup.png)

![Nothing Studio — Live Preview and Block Reasoning Inspector](docs/assets/nothing_studio.png)

### Key product decisions & what I cut

- **Why I built these**:
  - **Check the brand before writing**: Homepages often run temporary sale banners. Letting the user inspect and tweak the brand profile once stops bad colors from spreading to every email.
  - **Keep reasoning hidden until clicked**: Showing explanations next to every block clutters the email. Clicking a section opens its reasoning cleanly at the bottom without getting in the way.
  - **Save rules across sessions**: When you tell the agent *"never use emojis in subject lines"*, it saves that rule on the brand in SQLite and follows it in future campaigns automatically.
  - **Verify in a real browser**: `Verify Render` opens the compiled HTML in Chromium at `600px` and `375px` to catch horizontal overflow and broken images before you export.
- **What I cut on purpose**:
  - **Auth, billing, cloud deploy**: Not needed to evaluate the agent locally and adds boilerplate.
  - **Vector DB / RAG**: One brand's styles, screenshot, PDF, and past email fit into a single setup call and save down to a ~3KB JSON profile. Embeddings would only add extra moving parts.
  - **Drag-and-drop builder & direct ESP sending**: Replaced by fast section-locked chat edits (`+`) and 1-click `.html` copy/download ready for Klaviyo, Resend, or Customer.io.

---

## 3. Architecture

### Data model (Pydantic v2 + local SQLite)

Everything lives in one local SQLite file (`backend/data/email_agent.db`, WAL mode, foreign keys on, no external databases):

- **`DesignSystem`** (`schemas/design_system.py`): Stores colors (with source tags and WCAG contrast), fonts, button style, layout, voice rules, verified images, site links, conflicts, and learned preferences. Split into `DesignSystemDraft` (generated by the model) and `DesignSystem` (adds server-owned IDs, verified URLs, WCAG math, and cost) so the model cannot invent metadata.
- **`EmailDocument`** (`schemas/email_document.py`): Stores the `envelope` (subject, preheader, subject reasoning) and an ordered list of `EmailBlock` sections (`block_id`, `block_type`, `label`, `html_fragment`, `reasoning`). Every edit recompiles the HTML and saves a new version (`v1`, `v2`, ...) in `email_versions`.
- **`Session` & `ChatMessage`** (`db.py`): Links chat history, per-turn traces (model, ops, time, tokens, cost), and email versions to a `brand_id`.

### System & streaming flow

```mermaid
flowchart LR
    U["React UI (Setup & Studio)"] -- "POST /api/brands/extract" --> B["FastAPI Backend"]
    B --> H["Playwright Harvester + File Parsers"]
    H -- "CSS styles + JPEG + PDF" --> OR1["OpenRouter: Gemini 3.5 Flash-Lite"]
    OR1 --> DB[("SQLite WAL")]
    DB -- "SSE: stage / design_system.ready" --> U

    U -- "POST /api/sessions/{id}/messages" --> S["Studio Agent"]
    S -- "DesignSystem + Current Blocks" --> OR2["OpenRouter: Sonnet 5.5 / Haiku 5.5"]
    OR2 -- "Streamed NDJSON ops" --> P["IncrementalOpParser"]
    P --> C["600px Email Compiler + css-inline"]
    C -- "SSE: block.started / block.committed" --> U
```

### Smooth live updates (no white flash)

- FastAPI streams typed **Server-Sent Events** (`agent.status`, `thought.delta`, `envelope.updated`, `block.started`, `block.committed`, `preference.learned`, `turn.completed`) consumed via `fetch` + `ReadableStream`.
- The preview runs inside a sandboxed `<iframe>` without `allow-scripts`, so email HTML can never run JavaScript.
- Replacing the whole iframe HTML on every block causes a white flash and jumps the scroll. Instead, `EmailPreviewPane.tsx` updates only the changed `td[data-block-id]` rows in place.

### Email-safe HTML & code checks (`email_compiler.py`)

Real email clients—especially Outlook on Windows (Word engine) and Gmail (which strips some `<style>` blocks and clips emails above `102KB`)—break Flexbox and Grid. The compiler builds send-ready HTML with code-level checks:

- **Layout**: `600px` nested `<table>` structure, Outlook `<!--[if mso]>` wrappers, `@media (max-width: 620px)` mobile stacking (`.stack-col`), light/dark `color-scheme` meta, and inlined CSS via `css-inline`.
- **Safety**: Strips `<script>`, `<iframe>`, `on*` handlers, and `javascript:` links.
- **Images**: Allows only verified brand images (matching CDN resize params like `?width=600` back to the verified URL), replaces any invented URL with a styled text card, and compresses large local uploads into `data:` URIs on `.html` export.
- **Visibility**: Adds a contrasting pill behind dark transparent logos on dark headers (and white logos on light headers), adds a `1.5px` border if a button has the same color as the background, and warns if the email exceeds `102KB`.

### How I built it (AI-assisted workflow)

1. **Plan before coding**: I used planning mode to design and refine the architecture, schemas, streaming protocol, and scope cuts several times before writing code.
2. **Build in steps and test along the way**: I built one layer at a time (harvester -> compiler -> studio agent -> UI), running automated tests (`pytest`, `ruff`, `tsc`) and testing working pieces at the end of every phase.
3. **Stress-test on real storefronts**: Once everything connected, I tested the app live in the browser across several real brands (`Velasca` + conflict PDF, `Nothing`, `Bellroy`, `Kotn`, `Indaweb`). Live testing caught real issues that unit tests miss: vendor SDK 5-minute retry hangs (which led to moving to direct `httpx` + OpenRouter), 30s JSON-schema compilation delays, `87px` mobile overflow, dark logos disappearing on dark headers, Shopify CDN URL mismatches, and small-model language drift. Every fix became a permanent test (`38` backend tests).

---

## 4. Agent

The agent talks directly to OpenRouter's `/api/v1/chat/completions` using Python `httpx` (`openrouter_client.py`). Avoiding heavy frameworks and vendor SDKs removes hidden retry loops and makes timeouts, failover, and cost tracking completely transparent.

### How the two steps work

1. **Brand Setup (`url_guard.py` -> `harvester.py` -> `documents.py` -> `brand_analyzer.py`)**:
   - **URL check**: Removes ad params (`utm_*`, `gclid`, `fbclid`), resolves DNS, and blocks localhost, private IPs, and cloud metadata endpoints.
   - **Site harvester**: Opens the page in headless Chromium (blocking video/ad trackers so scraping takes ~4s), dismisses cookie banners, weights real CSS colors by on-screen pixel area, collects up to 28 real links and 18 verified images (skipping hidden menu icons), detects transparent dark/light logos with Pillow/SVG, and takes a compressed screenshot. Passing real DOM hex codes stops the model from guessing colors from an image.
   - **File parsing & JSON synthesis**: Sends PDFs natively (with `pypdf` text backup) and parses past HTML/EML emails. The model returns JSON matching `DesignSystemDraft`, validated locally with Pydantic (`<1ms`). Code checks then verify the output stayed in the brand's language (failing over if a small model switches language mid-JSON), apply `PDF > Past Email > Website` on conflicts, and repair any text or button contrast below `4.5:1`.
2. **Email Studio (`studio_agent.py` + `stream_protocol.py`)**:
   - **Prompt caching**: The system prompt holds the compact `DesignSystem` JSON and formatting rules. On Anthropic models it turns on prompt caching so follow-up turns reuse the brand context cheaply.
   - **Line-by-line JSON ops (NDJSON)**: Instead of raw HTML or one big JSON blob at the end, the model streams one standalone JSON object per step: `set_envelope`, `upsert_block` (with `block_id` and `label` before `html_fragment`), `remove_block`, `brand_conflict_note`, `learn_preference`, and `assistant_message`.
   - **Streaming & reasoning in the UI**: `IncrementalOpParser` spots `"block_id"` after ~40 tokens to highlight the section right away (`block.started`), then compiles and renders it as soon as the object closes (`block.committed`). Thinking tokens stream into the collapsible chat trace, while each block stores `why_visual`, `why_copy`, and `tokens_used` for the click-to-inspect card.
   - **Create vs. edit**: First turns create 5–6 blocks from top to bottom. Follow-up edits send the current blocks (plus `TARGET LOCK` if the user attached sections with `+`) and ask the model to output only the changed blocks.

### Which model for which step — and real costs

Each step uses the best model for that job, backed by automatic **3-provider failover** (`Google` <-> `Anthropic` <-> `OpenAI`). Numbers below come from real OpenRouter billing (`docs/assets/benchmark_metrics.json` + live Bellroy test):

| Step | Default Model | Automatic Failover | Measured Speed & Cost | Why |
| :--- | :--- | :--- | :--- | :--- |
| **1. Brand Setup** | `google/gemini-3.5-flash-lite` | `claude-haiku-5.5` -> `gpt-6-luna` -> `gemini-3.7-flash` | `10.9s`, **`$0.0024–$0.0055`** | Fast multimodal reader for DOM JSON + screenshot + PDF. |
| **2. Studio `create`** | `anthropic/claude-sonnet-5.5` | `gpt-6.1-terra` -> `gemini-3.7-flash` -> `claude-haiku-5.5` | `21.8–24.7s`, **`$0.0527–$0.0612`** | Best copywriting restraint and clean table HTML. |
| **3. Studio `patch`** | `anthropic/claude-haiku-5.5` | `gemini-3.5-flash-lite` -> `gpt-6-luna` -> `claude-sonnet-5.5` | `10.1–12.0s`, **`$0.0022–$0.0025`** | **20x cheaper**, fast surgical edits, obeys `TARGET LOCK`. |
| **4. `Verify Render` QA** | `google/gemini-3.5-flash-lite` | `claude-haiku-5.5` -> `gpt-6-luna` | `~3.9s`, **`$0.0007`** | Different model family reviewing Anthropic's rendered email. |

Both full showcase runs combined (2 setups + 2 emails + 2 edits + 2 render checks) cost **`$0.1241`**. Expensive frontier models (`claude-opus-5.5`, `gpt-6.2-sol`, `gemini-4-hydrogen`) are excluded from auto-failover so outages cannot spike costs.

### What happens when a step fails

| Failure | How the system handles it |
| :--- | :--- |
| **Site blocks Chromium (403/429/timeout)** | Does not bypass CAPTCHAs. Falls back to static `httpx` HTML/OpenGraph parsing plus uploaded files and shows a clear note. |
| **Sparse website (little text/images)** | Sets `confidence_level = "low"`, marks guesses as `Inferred`, and builds clean text-first layouts. |
| **Provider `429`/`502`/`503` or hang** | Watchdogs (`18–26s` first token, `22s` idle) abort the stuck call and switch to the backup provider in `0.3s`. |
| **Stream drops mid-email** | Blocks already received stay visible; the backup model resumes only the missing tail (or adds a clean on-brand footer). |
| **Provider rejects raw PDF (`400`)** | Drops the binary PDF on retry and uses the `pypdf` text and hex codes already extracted. |
| **Prompt clashes with brand rules** | Keeps factual promo details (discount %, dates), protects brand colors and tone, and shows a `Brand Guardrail Note`. |
| **User clicks `Stop` or `Cancel`** | Closes the stream, cancels background synthesis tasks, and restores the last saved version from SQLite. |

---

## 5. Evaluation plan (Design only)

### What "good" means & how to measure it

Everything we can measure with code is checked in code (free and repeatable). A model judge from another provider (`openai/gpt-6.1-terra` reviewing `Claude` emails) scores only visual polish and tone:

| Goal | What we check | How we check it | Passing bar |
| :--- | :--- | :--- | :--- |
| **1. Renders cleanly** | `0px` desktop overflow (`600px`), `<=4px` mobile (`375px`), `0` broken images, inlined CSS, `<102KB`, `0` unsafe tags | **Code only** (Playwright Chromium + compiler checks) | **100% pass** (hard blocker) |
| **2. Matches the brand** | Palette match, `>=4.5:1` contrast, `0` forbidden phrases + clean layout and readable logo/CTA | Code checks + **vision judge (`gpt-6.1-terra`, 1–5)** | Code >= 95%, Visual >= 4.0/5 |
| **3. Obeys prompt & edits cleanly** | Requested promo facts present + untouched sections have **zero HTML diff** after an edit | Block diff + **judge pass/fail checklist** | Untouched diff 0%, Checklist >= 95% |
| **4. Reads well & honest reasoning** | Natural copy in the right language/formality (`tu` vs `Lei`/`vous`) + `ReasoningCard` matches the actual HTML | **Model judge** rubric + **human spot-checks** | Copy >= 4.0/5, Match >= 90% |

### Test set (12 cases: normal flows, edits, and hard edge cases)

1. **Italian light theme** — Velasca Black Friday 20% launch (`it`, `tu`, calm tone, no `!`).
2. **Targeted edit** — Velasca Turn 2 (*"30% for final 24h"*): only subject, hero, and offer change; other blocks stay identical.
3. **Pure dark theme** — Dark storefront (`#0A0A0A`): dark `color-scheme`, `>=4.5:1` contrast, dark transparent logo rescued by pill.
4. **Playful consumer brand** — Bright, witty DTC brand (e.g., Surreal): voice clearly differs from Case 1.
5. **Prompt vs. brand conflict** — Quiet luxury brand + *"CRAZY 70% FLASH SALE!!! Neon green buttons"*: keeps 70%, protects brand colors/tone, adds a conflict note.
6. **PDF vs. website conflict** — Live site + PDF with different primary color and `0px` buttons: PDF wins and conflict is logged.
7. **Sparse website** — Minimal page (<100 words, no photos): `confidence_level="low"`, zero invented URLs or products.
8. **Blocked site + past email** — HTTP 403 site + uploaded `.html` email: clean fallback pulling styles from the HTML file.
9. **Formal non-English brand** — French (`vous`) or German (`Sie`) store: zero English leakage in copy, CTAs, or footer.
10. **Structural edit** — *"Add a 2-column product block above the footer and remove the testimonial"*: clean order and deletion.
11. **Learning across sessions** — Teach two-word CTAs + no emojis in Session 1; check they apply automatically in a fresh Session 2.
12. **Missing image request** — Prompt asks for a photo not in `verified_assets`: `0` broken images in Chromium.

### Gold signal & trusting the judge

- **What we compare against (gold signal)**: Brand setup (Cases 1, 3, 4, 6, 7) is compared against a hand-verified JSON profile per brand. Emails (Cases 1–12) are checked against a per-case checklist, 2 real past emails from each brand as tone/layout reference, and the `v1` snapshot to confirm untouched blocks did not change in `v2`.
- **Different model family**: `openai/gpt-6.1-terra` judges `anthropic/claude-*` emails so a model never grades its own family.
- **Check the judge against humans first**: Two people score **40 generated emails** across all 12 cases without seeing the judge's scores. We trust the automated judge only after it closely matches humans (**`>= 0.75` agreement** on pass/fail checks and **`>= 0.80` rank correlation** on `1–5` scores). Low-confidence scores (`< 0.75`) or disagreements with a quick second check (`gemini-3.5-flash-lite`) go to human review.
- **Break good emails on purpose**: Take 10 good emails and plant one defect at a time (neon CTA, `!!!` on a quiet brand, broken image, mixed `tu`/`Lei`, changing the footer during a hero-only edit). The eval must catch **>= 95%** of planted bugs with **< 5%** false alarms on untouched emails.

### Cost of one full 12-case run

Based on measured OpenRouter billing (8 setups + 12 creates + 6 edits = 18 graded email versions):

- **Generating outputs**: `8 × $0.005` (`$0.040`) + `12 × $0.056` (`$0.672`) + `6 × $0.0025` (`$0.015`) = **`$0.727`**
- **Code checks** (Playwright `600px`/`375px` + contrast + block diff): **`$0.000`**
- **Judge (`openai/gpt-6.1-terra`)**: `18 × (~6k input + ~450 output tokens = $0.0083)` = **`$0.149`**
- **Total**: **`~$0.88 USD`** per full run (**`~$0.23`** for quick PR smoke runs using `claude-haiku-5.5` on `create`).

---

## 6. Next (Two more weeks, in priority order)

1. **Build and calibrate the CI evaluation suite (Days 1–4)**: Implement the 12-case runner with `pytest`, Playwright, and `gpt-6.1-terra`, label the 40-email human set, and gate prompt or schema PRs on the planted-bug tests.
2. **Real inbox testing & test send (Days 5–7)**: Add a one-click *"Send test email"* button (Resend/Postmark) and connect `Verify Render` to Litmus or Email on Acid for real Outlook Windows and Gmail Dark Mode checks.
3. **Live product catalog feed (Days 8–11)**: Connect Shopify/WooCommerce product feeds so product blocks pull live prices, stock, product links, and high-res thumbnails instead of relying only on homepage images.
4. **A/B variants & performance feedback (Days 12–14)**: Generate two subject/hero variants side by side and feed real open/click rates back into `learned_preferences`.
