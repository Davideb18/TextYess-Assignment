"""Website Brand Harvester using Playwright computed styles + viewport screenshot with httpx fallback."""

from __future__ import annotations

import base64
import io
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from PIL import Image

from app.config import settings
from app.schemas.design_system import BrandAsset
from app.services.color_math import classify_logo_bytes, rgb_string_to_hex
from app.services.url_guard import strip_tracking_params, validate_and_normalize_url

BOT_CHALLENGE_MARKERS = (
    "just a moment...",
    "verify you are human",
    "attention required! | cloudflare",
    "access denied",
    "enable javascript and cookies to continue",
    "pardon our interruption",
    "please verify you are a human",
)

# Executed inside Chromium to extract exact visual-area-weighted CSS telemetry.
DOM_EXTRACTION_JS = r"""
() => {
  const MAX_Y = 3200;
  const bgWeights = {};
  const textWeights = {};
  const addWeight = (map, val, w) => {
    if (!val || w <= 0) return;
    map[val] = (map[val] || 0) + w;
  };

  const isConsentBanner = (el) =>
    Boolean(
      el.closest(
        '[id*="onetrust"], [class*="onetrust"], [id*="cookiebot"], [class*="cookiebot"], [id*="cookie-banner"], [class*="cookie-banner"], [class*="consent-banner"]'
      )
    );

  const isVisible = (el) => {
    if (isConsentBanner(el)) return false;
    const cs = window.getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity || '1') < 0.1) return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1 && r.top < MAX_Y;
  };

  const bodyCS = window.getComputedStyle(document.body);
  const htmlCS = window.getComputedStyle(document.documentElement);

  const headings = [];
  const paragraphs = [];
  const buttons = [];
  const allEls = Array.from(document.querySelectorAll('body, header, nav, main, section, article, div, h1, h2, h3, p, a, button, footer'));

  for (const el of allEls.slice(0, 700)) {
    if (!isVisible(el)) continue;
    const cs = window.getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    const area = Math.min(rect.width, 1440) * Math.min(rect.height, 900);
    if (cs.backgroundColor && cs.backgroundColor !== 'rgba(0, 0, 0, 0)' && cs.backgroundColor !== 'transparent') {
      addWeight(bgWeights, cs.backgroundColor, area);
    }

    const tag = el.tagName.toLowerCase();
    const ownText = (el.innerText || '').trim();
    if (ownText && cs.color) {
      addWeight(textWeights, cs.color, Math.min(ownText.length, 200) * parseFloat(cs.fontSize || '14'));
    }

    if ((tag === 'h1' || tag === 'h2') && ownText.length > 1 && headings.length < 8) {
      headings.push({
        tag,
        text: ownText.slice(0, 140),
        fontFamily: cs.fontFamily,
        fontWeight: cs.fontWeight,
        fontSize: cs.fontSize,
        color: cs.color,
        textTransform: cs.textTransform,
        letterSpacing: cs.letterSpacing,
      });
    }

    if (tag === 'p' && ownText.length >= 25 && paragraphs.length < 10) {
      paragraphs.push({
        text: ownText.slice(0, 260),
        fontFamily: cs.fontFamily,
        fontSize: cs.fontSize,
        lineHeight: cs.lineHeight,
        color: cs.color,
      });
    }

    const cls = String(el.className || '').toLowerCase();
    const looksLikeButton =
      tag === 'button' ||
      (tag === 'a' && (
        cls.includes('btn') || cls.includes('button') || cls.includes('cta') ||
        (cs.backgroundColor !== 'rgba(0, 0, 0, 0)' && parseFloat(cs.paddingLeft || '0') >= 12)
      ));
    if (looksLikeButton && ownText.length >= 2 && ownText.length <= 42 && buttons.length < 10) {
      const lowerText = ownText.toLowerCase();
      if (!lowerText.includes('cookie') && !lowerText.includes('accept') && !lowerText.includes('privacy')) {
        buttons.push({
          label: ownText,
          backgroundColor: cs.backgroundColor,
          color: cs.color,
          borderRadius: cs.borderRadius,
          paddingTop: cs.paddingTop,
          paddingLeft: cs.paddingLeft,
          fontWeight: cs.fontWeight,
          textTransform: cs.textTransform,
          letterSpacing: cs.letterSpacing,
          borderWidth: cs.borderWidth,
          borderColor: cs.borderColor,
          fontFamily: cs.fontFamily,
        });
      }
    }
  }

  // Fonts loaded via Google Fonts / stylesheets
  const fontLinks = Array.from(document.querySelectorAll('link[rel="stylesheet"]'))
    .map(l => l.href)
    .filter(h => h && (h.includes('fonts.googleapis.com') || h.includes('use.typekit.net') || h.includes('fonts.bunny.net')))
    .slice(0, 5);

  const loadedFonts = [];
  if (document.fonts) {
    for (const f of document.fonts) {
      if (f.status === 'loaded' && !loadedFonts.includes(f.family)) {
        loadedFonts.push(f.family);
      }
    }
  }

  // Verified site links across nav, main content cards, and footer so the AI can pick contextually
  const navLinks = [];
  const seenNav = new Set();
  const skipLinkWords = ['cookie', 'privacy', 'terms', 'gdpr', 'login', 'log in', 'sign in', 'sign up', 'cart', 'checkout', 'skip to', 'accedi', 'carrello'];
  const collectLinks = (selector, area, maxTotal) => {
    for (const a of document.querySelectorAll(selector)) {
      if (navLinks.length >= maxTotal) break;
      const rawLabel = (a.innerText || a.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ');
      const href = a.href || '';
      if (!rawLabel || rawLabel.length < 2 || rawLabel.length > 52) continue;
      if (!href.startsWith('http')) continue;
      const cleanHref = href.split('#')[0].replace(/\/+$/, '');
      if (!cleanHref || seenNav.has(cleanHref)) continue;
      const lower = (rawLabel + ' ' + cleanHref).toLowerCase();
      if (skipLinkWords.some(w => lower.includes(w))) continue;
      seenNav.add(cleanHref);
      navLinks.push({ label: rawLabel.slice(0, 48), url: href.split('#')[0], area });
    }
  };
  collectLinks('header a[href], nav a[href]', 'nav', 12);
  collectLinks('main a[href], section a[href], article a[href]', 'content', 26);
  collectLinks('footer a[href]', 'footer', 30);

  // Candidate logos and product/hero images with contextual alt fallback
  const images = [];
  const seenSrc = new Set();
  let headerLogoCount = 0;
  for (const img of document.querySelectorAll('img')) {
    if (isConsentBanner(img)) continue;
    const src = img.currentSrc || img.src || '';
    if (!src || !src.startsWith('http') || seenSrc.has(src)) continue;
    if (src.toLowerCase().includes('cookie-banner') || src.toLowerCase().includes('onetrust')) continue;
    const r = img.getBoundingClientRect();
    const w = img.naturalWidth || Math.round(r.width);
    const h = img.naturalHeight || Math.round(r.height);
    let alt = (img.alt || '').trim();
    if (!alt) {
      const fig = img.closest('figure')?.querySelector('figcaption')?.innerText || '';
      const linkTxt = img.closest('a')?.innerText || '';
      const cardHeading = img.closest('article, section, li, div')?.querySelector('h1, h2, h3, h4')?.innerText || '';
      alt = (fig || linkTxt || cardHeading || '').trim().replace(/\s+/g, ' ');
    }
    const inHeader = Boolean(img.closest('header, nav, [class*="logo"], [id*="logo"]'));
    const inMegaMenu = Boolean(
      img.closest('nav ul, nav li, [role="menu"], [class*="megamenu"], [class*="mega-menu"], [class*="dropdown"], [class*="drawer"]')
    );
    const parentLink = img.closest('a');
    let linksToHome = false;
    if (parentLink && parentLink.href) {
      try {
        const u = new URL(parentLink.href, window.location.href);
        linksToHome =
          u.origin === window.location.origin &&
          /^\/([a-z]{2}(?:-[a-z]{2})?\/?)?$/i.test(u.pathname);
      } catch {}
    }
    const logoSignals = (
      src + ' ' + (img.alt || '') + ' ' + String(img.className || '') + ' ' + String(img.id || '') + ' ' +
      String(parentLink?.className || '') + ' ' + String(parentLink?.getAttribute('aria-label') || '')
    ).toLowerCase();
    const hasExplicitLogoWord =
      logoSignals.includes('logo') || logoSignals.includes('brandmark') || logoSignals.includes('wordmark');
    const renderedH = r.height > 0 ? r.height : h;
    const aspect = w / Math.max(h, 1);
    const isLogo =
      headerLogoCount < 2 &&
      inHeader &&
      (hasExplicitLogoWord || (!inMegaMenu && linksToHome && w >= 36 && renderedH >= 10 && renderedH <= 110 && aspect >= 1.15));

    if (isLogo) {
      headerLogoCount += 1;
    } else {
      // Never treat non-logo <header>/<nav> thumbnails (e.g. mega-menu category icons)
      // or collapsed 0x0 drawer images as main storefront hero/product photography.
      if (inHeader) continue;
      if (r.width < 32 || r.height < 32) continue;
      if (w < 240 || h < 150) continue;
    }
    const lowerAll = (src + ' ' + alt + ' ' + String(img.className || '')).toLowerCase();
    if (lowerAll.includes('pixel') || lowerAll.includes('tracker') || lowerAll.includes('sprite')) continue;
    seenSrc.add(src);
    images.push({
      url: src,
      alt: alt.slice(0, 120),
      width: w,
      height: h,
      role: isLogo ? 'logo' : (r.top >= 0 && r.top < 850 && w >= 600 ? 'hero' : 'product'),
      top: Math.round(r.top),
    });
    if (images.length >= 18) break;
  }

  // Meta and JSON-LD
  const getMeta = (sel) => document.querySelector(sel)?.getAttribute('content') || '';
  const jsonLd = Array.from(document.querySelectorAll('script[type="application/ld+json"]'))
    .map(s => (s.textContent || '').trim().slice(0, 1500))
    .slice(0, 3);

  const footerText = (document.querySelector('footer')?.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 500);

  return {
    finalUrl: window.location.href,
    title: document.title || '',
    lang: document.documentElement.lang || '',
    metaDescription: getMeta('meta[name="description"]') || getMeta('meta[property="og:description"]'),
    ogSiteName: getMeta('meta[property="og:site_name"]'),
    ogImage: getMeta('meta[property="og:image"]'),
    themeColor: getMeta('meta[name="theme-color"]'),
    bodyBg: bodyCS.backgroundColor,
    htmlBg: htmlCS.backgroundColor,
    bodyColor: bodyCS.color,
    bodyFont: bodyCS.fontFamily,
    bodyFontSize: bodyCS.fontSize,
    bodyLineHeight: bodyCS.lineHeight,
    bgWeights,
    textWeights,
    headings,
    paragraphs,
    buttons,
    fontLinks,
    loadedFonts: loadedFonts.slice(0, 10),
    navLinks,
    images,
    jsonLd,
    footerText,
    bodyTextLength: (document.body.innerText || '').trim().length,
  };
}
"""

COOKIE_DISMISS_SELECTORS = [
    "#onetrust-accept-btn-handler",
    "#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll",
    "button[id*='accept']",
    "button[class*='cookie'][class*='accept']",
    "button[aria-label*='Accept']",
    "button:has-text('Accept All')",
    "button:has-text('Accept all')",
    "button:has-text('Accetta tutti')",
    "button:has-text('Accetta')",
]

BLOCKED_TRACKER_DOMAINS = (
    "googletagmanager.com",
    "google-analytics.com",
    "doubleclick.net",
    "connect.facebook.net",
    "analytics.tiktok.com",
    "static.hotjar.com",
    "clarity.ms",
    "widget.intercom.io",
    "js.hs-scripts.com",
    "criteo.com",
    "sc-static.net",
)


@dataclass
class WebsiteHarvestResult:
    url: str
    final_url: str
    scrape_method: str  # "playwright" | "httpx_fallback" | "minimal_fallback"
    telemetry: dict[str, Any] = field(default_factory=dict)
    assets: list[BrandAsset] = field(default_factory=list)
    navigation_links: list[dict[str, str]] = field(default_factory=list)
    screenshot_b64: str | None = None
    warnings: list[str] = field(default_factory=list)


def _normalize_color_histogram(raw_map: dict[str, float]) -> list[dict[str, Any]]:
    merged: dict[str, float] = {}
    for color_str, weight in (raw_map or {}).items():
        hx = rgb_string_to_hex(color_str)
        if not hx:
            continue
        merged[hx] = merged.get(hx, 0.0) + float(weight)
    total = sum(merged.values()) or 1.0
    ranked = sorted(merged.items(), key=lambda kv: kv[1], reverse=True)[:10]
    return [{"hex": hx, "share_pct": round((w / total) * 100, 1)} for hx, w in ranked]


def _normalize_buttons(raw_buttons: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for btn in raw_buttons or []:
        bg_hex = rgb_string_to_hex(btn.get("backgroundColor", ""))
        fg_hex = rgb_string_to_hex(btn.get("color", ""))
        cleaned.append(
            {
                "label": btn.get("label", ""),
                "bg_hex": bg_hex,
                "text_hex": fg_hex,
                "border_radius": btn.get("borderRadius", "0px"),
                "padding_v": btn.get("paddingTop", "12px"),
                "padding_h": btn.get("paddingLeft", "24px"),
                "font_weight": btn.get("fontWeight", "600"),
                "text_transform": btn.get("textTransform", "none"),
                "letter_spacing": btn.get("letterSpacing", "normal"),
                "border_width": btn.get("borderWidth", "0px"),
                "border_hex": rgb_string_to_hex(btn.get("borderColor", "")),
                "font_family": btn.get("fontFamily", ""),
            }
        )
    return cleaned


def _compress_screenshot(png_bytes: bytes) -> str:
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    if img.width > 800:
        img.thumbnail((800, 1000), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=68, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _looks_like_bot_challenge(title: str, body_text: str, status_code: int | None) -> bool:
    if status_code in (403, 429, 503):
        return True
    combined = f"{title} {body_text[:1000]}".lower()
    return any(marker in combined for marker in BOT_CHALLENGE_MARKERS)


async def _harvest_with_playwright(url: str) -> WebsiteHarvestResult:
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError
    from playwright.async_api import async_playwright

    warnings: list[str] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
        )
        context = await browser.new_context(
            viewport={"width": 1280, "height": 960},
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="en-US",
        )
        page = await context.new_page()

        # Skip heavy video streams and third-party ad/analytics scripts that stall networkidle
        async def _filter_noise(route: Any) -> None:
            req = route.request
            if req.resource_type == "media" or any(
                d in req.url for d in BLOCKED_TRACKER_DOMAINS
            ):
                await route.abort()
            else:
                await route.continue_()

        await page.route("**/*", _filter_noise)

        status_code: int | None = None
        try:
            response = await page.goto(
                url, wait_until="domcontentloaded", timeout=settings.scrape_timeout_ms
            )
            status_code = response.status if response else None
            try:
                await page.wait_for_load_state("networkidle", timeout=2200)
            except PlaywrightTimeoutError:
                pass
            await page.wait_for_timeout(350)

            # Best-effort dismissal of cookie modals so screenshots reflect the actual site
            for sel in COOKIE_DISMISS_SELECTORS:
                try:
                    loc = page.locator(sel).first
                    if await loc.is_visible(timeout=250):
                        await loc.click(timeout=500)
                        await page.wait_for_timeout(300)
                        break
                except Exception:
                    continue

            raw = await page.evaluate(DOM_EXTRACTION_JS)
            body_preview = await page.evaluate("() => (document.body?.innerText || '').slice(0, 1200)")

            if _looks_like_bot_challenge(raw.get("title", ""), body_preview, status_code):
                raise RuntimeError(f"Bot challenge or HTTP {status_code} encountered.")

            png_bytes = await page.screenshot(full_page=False, type="png")
            screenshot_b64 = _compress_screenshot(png_bytes)

            assets: list[BrandAsset] = []
            seen_urls: set[str] = set()
            for idx, item in enumerate(raw.get("images", [])):
                img_url = item.get("url", "")
                if not img_url or img_url in seen_urls:
                    continue
                seen_urls.add(img_url)
                assets.append(
                    BrandAsset(
                        asset_id=f"web_{idx + 1}",
                        role=item.get("role", "product"),
                        url=img_url,
                        alt_text=item.get("alt", ""),
                        width=item.get("width"),
                        height=item.get("height"),
                        source="live_website",
                        verified=True,
                    )
                )

            og_img = raw.get("ogImage", "")
            if og_img and og_img.startswith("http") and og_img not in seen_urls:
                assets.append(
                    BrandAsset(
                        asset_id="web_og",
                        role="hero",
                        url=og_img,
                        alt_text=raw.get("ogSiteName") or raw.get("title") or "Brand hero",
                        source="live_website",
                        verified=True,
                    )
                )

            # Classify foreground ink vs. transparency on harvested logo assets so dark/light
            # transparent logos are never placed invisibly on same-polarity email headers.
            for logo_asset in [a for a in assets if a.role == "logo"][:3]:
                try:
                    safe_logo_url = validate_and_normalize_url(logo_asset.url, resolve_dns=True)
                    logo_resp = await context.request.get(safe_logo_url, timeout=3000)
                    if logo_resp.ok:
                        logo_bytes = await logo_resp.body()
                        if len(logo_bytes) <= 2 * 1024 * 1024:
                            logo_asset.visual_tone = classify_logo_bytes(logo_bytes, logo_asset.url)
                except Exception:
                    continue

            clean_final_url = strip_tracking_params(raw.get("finalUrl", url))
            body_bg_hex = rgb_string_to_hex(raw.get("bodyBg", "")) or rgb_string_to_hex(
                raw.get("htmlBg", "")
            )
            telemetry = {
                "final_url": clean_final_url,
                "title": raw.get("title", ""),
                "lang": raw.get("lang", ""),
                "meta_description": raw.get("metaDescription", ""),
                "og_site_name": raw.get("ogSiteName", ""),
                "theme_color_meta": raw.get("themeColor", ""),
                "body_bg_hex": body_bg_hex,
                "body_text_hex": rgb_string_to_hex(raw.get("bodyColor", "")),
                "body_font": raw.get("bodyFont", ""),
                "body_font_size": raw.get("bodyFontSize", ""),
                "body_line_height": raw.get("bodyLineHeight", ""),
                "dominant_backgrounds": _normalize_color_histogram(raw.get("bgWeights", {})),
                "dominant_text_colors": _normalize_color_histogram(raw.get("textWeights", {})),
                "headings": [
                    {
                        **h,
                        "color_hex": rgb_string_to_hex(h.get("color", "")),
                    }
                    for h in raw.get("headings", [])
                ],
                "paragraphs": raw.get("paragraphs", []),
                "buttons": _normalize_buttons(raw.get("buttons", [])),
                "font_links": raw.get("fontLinks", []),
                "loaded_fonts": raw.get("loadedFonts", []),
                "json_ld_snippets": raw.get("jsonLd", []),
                "footer_text": raw.get("footerText", ""),
                "body_text_length": raw.get("bodyTextLength", 0),
            }

            if telemetry["body_text_length"] < 120:
                warnings.append(
                    "Website contains very little readable copy; voice and layout tokens may have lower confidence."
                )

            return WebsiteHarvestResult(
                url=url,
                final_url=clean_final_url,
                scrape_method="playwright",
                telemetry=telemetry,
                assets=assets[:18],
                navigation_links=raw.get("navLinks", [])[:28],
                screenshot_b64=screenshot_b64,
                warnings=warnings,
            )
        finally:
            await context.close()
            await browser.close()


async def _harvest_with_httpx(url: str, prior_error: str) -> WebsiteHarvestResult:
    warnings = [
        f"Headless browser render was unavailable ({prior_error}); fell back to static HTML metadata extraction."
    ]
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml",
    }

    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=10.0) as client:
            resp = await client.get(url, headers=headers)
            html = resp.text
            final_url = strip_tracking_params(str(resp.url))
            if _looks_like_bot_challenge("", html[:2000], resp.status_code):
                warnings.append(
                    f"Target website returned HTTP {resp.status_code} or bot protection. "
                    "Upload a brand guideline PDF, past HTML email, or site screenshot for complete accuracy."
                )
                return WebsiteHarvestResult(
                    url=url,
                    final_url=final_url,
                    scrape_method="minimal_fallback",
                    telemetry={"final_url": final_url, "domain": urlparse(final_url).netloc},
                    warnings=warnings,
                )
    except Exception as exc:
        warnings.append(f"HTTP fallback also failed ({exc}). Relying on URL domain and any uploaded documents.")
        return WebsiteHarvestResult(
            url=url,
            final_url=url,
            scrape_method="minimal_fallback",
            telemetry={"final_url": url, "domain": urlparse(url).netloc},
            warnings=warnings,
        )

    soup = BeautifulSoup(html, "lxml")
    title = soup.title.get_text(strip=True) if soup.title else ""
    lang = soup.html.get("lang", "") if soup.html else ""

    def _meta(name_or_prop: str) -> str:
        tag = soup.find("meta", attrs={"name": name_or_prop}) or soup.find(
            "meta", attrs={"property": name_or_prop}
        )
        return str(tag.get("content", "")).strip() if tag else ""

    hex_found = list(dict.fromkeys(re.findall(r"#[0-9a-fA-F]{6}\b", html)))[:12]
    font_links = [
        urljoin(final_url, str(link.get("href")))
        for link in soup.find_all("link", rel="stylesheet")
        if link.get("href") and "fonts.googleapis.com" in str(link.get("href"))
    ][:4]

    headings = [
        {"tag": h.name, "text": h.get_text(" ", strip=True)[:140]}
        for h in soup.find_all(["h1", "h2"])[:8]
        if h.get_text(strip=True)
    ]
    paragraphs = [
        {"text": p.get_text(" ", strip=True)[:240]}
        for p in soup.find_all("p")[:8]
        if len(p.get_text(strip=True)) >= 25
    ]

    assets: list[BrandAsset] = []
    og_image = _meta("og:image")
    if og_image:
        assets.append(
            BrandAsset(
                asset_id="web_og",
                role="hero",
                url=urljoin(final_url, og_image),
                alt_text=_meta("og:site_name") or title,
                source="live_website",
                verified=True,
            )
        )

    nav_links: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for a in soup.select("header a[href], nav a[href], main a[href], footer a[href]"):
        label = a.get_text(" ", strip=True)
        href = a.get("href")
        if label and 2 <= len(label) <= 48 and href and not str(href).startswith(("#", "mailto:", "tel:", "javascript:")):
            full_href = urljoin(final_url, str(href)).split("#")[0]
            if full_href not in seen_urls:
                seen_urls.add(full_href)
                nav_links.append({"label": label[:48], "url": full_href})
                if len(nav_links) >= 24:
                    break

    json_ld = [
        (s.string or "").strip()[:1200]
        for s in soup.find_all("script", attrs={"type": "application/ld+json"})[:2]
        if s.string
    ]

    return WebsiteHarvestResult(
        url=url,
        final_url=final_url,
        scrape_method="httpx_fallback",
        telemetry={
            "final_url": final_url,
            "title": title,
            "lang": lang,
            "meta_description": _meta("description") or _meta("og:description"),
            "og_site_name": _meta("og:site_name"),
            "theme_color_meta": _meta("theme-color"),
            "css_hex_candidates": hex_found,
            "font_links": font_links,
            "headings": headings,
            "paragraphs": paragraphs,
            "json_ld_snippets": json_ld,
        },
        assets=assets,
        navigation_links=nav_links,
        warnings=warnings,
    )


async def harvest_website(raw_url: str) -> WebsiteHarvestResult:
    """Validate URL, attempt Playwright visual+CSS extraction, fall back cleanly on failure."""
    normalized_url = validate_and_normalize_url(raw_url, resolve_dns=True)
    try:
        return await _harvest_with_playwright(normalized_url)
    except Exception as exc:
        return await _harvest_with_httpx(normalized_url, str(exc))
