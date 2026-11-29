#!/usr/bin/env python3
"""Zero-cost ($0) cloud portfolio, RSS news, Telegram alert, and AES encryption engine."""

from __future__ import annotations

import argparse
import base64
import csv
import html
import io
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

import feedparser
import requests
import yfinance as yf
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_FILE = ROOT_DIR / "docs" / "data.enc.json"
PBKDF2_ITERATIONS = 200_000
REQUEST_TIMEOUT = 12
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

KNOWN_BIST_TICKERS = {
    "SASA", "BINHO", "CANTE", "MARTI", "THYAO", "PGSUS", "ASELS", "KCHOL",
    "AKBNK", "GARAN", "YKBNK", "ISCTR", "SAHOL", "TUPRS", "EREGL", "BIMAS",
    "MGROS", "TCELL", "TTKOM", "SISE", "FROTO", "TOASO", "ENKAI", "EKGYO",
    "KOZAL", "PETKM", "ASTOR", "KONTR", "GESAN", "EUPWR", "SMRTG", "MIATK",
    "REEDR", "HEKTS", "GUBRF", "OYAKC", "CIMSA", "AKSEN", "ODAS", "ZOREN",
    "ANSGR", "RAYSG", "BRKO",
}

KNOWN_CRYPTO_TICKERS = {
    "BTC", "ETH", "SOL", "AVAX", "XRP", "ADA", "DOGE", "DOT", "LINK",
    "MATIC", "POL", "ARB", "OP", "SUI", "APT", "NEAR", "ATOM", "LTC",
    "BCH", "UNI", "AAVE", "RENDER", "FET", "INJ", "TIA", "SEI", "PEPE",
    "SHIB", "BNB", "TON", "TRX", "XLM", "GRT", "CHZ",
}

SYMBOL_CATALOG: list[dict[str, str]] = [
    # Kripto
    {"symbol": "BTC-USD", "name": "Bitcoin", "category": "Kripto", "currency": "USD"},
    {"symbol": "ETH-USD", "name": "Ethereum", "category": "Kripto", "currency": "USD"},
    # BIST
    {"symbol": "SASA.IS", "name": "SASA Polyester", "category": "BIST", "currency": "TRY"},
    {"symbol": "BINHO.IS", "name": "1000 Yatırımlar Holding", "category": "BIST", "currency": "TRY"},
    {"symbol": "CANTE.IS", "name": "Çan2 Termik", "category": "BIST", "currency": "TRY"},
    {"symbol": "MARTI.IS", "name": "Martı Otel", "category": "BIST", "currency": "TRY"},
    # ABD
    {"symbol": "UUUU", "name": "Energy Fuels", "category": "ABD", "currency": "USD"},
    {"symbol": "SPCX", "name": "SpaceX / SPCX", "category": "ABD", "currency": "USD"},
    {"symbol": "UAMY", "name": "United States Antimony", "category": "ABD", "currency": "USD"},
    {"symbol": "NVDA", "name": "NVIDIA", "category": "ABD", "currency": "USD"},
    {"symbol": "NVTS", "name": "Navitas Semiconductor", "category": "ABD", "currency": "USD"},
    {"symbol": "QXO", "name": "QXO", "category": "ABD", "currency": "USD"},
    {"symbol": "CRWV", "name": "CoreWeave", "category": "ABD", "currency": "USD"},
    {"symbol": "TSLA", "name": "Tesla", "category": "ABD", "currency": "USD"},
    {"symbol": "NB", "name": "NioCorp Developments", "category": "ABD", "currency": "USD"},
    {"symbol": "LSCC", "name": "Lattice Semiconductor", "category": "ABD", "currency": "USD"},
    {"symbol": "ASTS", "name": "AST SpaceMobile", "category": "ABD", "currency": "USD"},
    {"symbol": "IONQ", "name": "IonQ", "category": "ABD", "currency": "USD"},
    {"symbol": "VRT", "name": "Vertiv", "category": "ABD", "currency": "USD"},
    {"symbol": "CGNX", "name": "Cognex", "category": "ABD", "currency": "USD"},
    {"symbol": "AVGO", "name": "Broadcom", "category": "ABD", "currency": "USD"},
    {"symbol": "ALAB", "name": "Astera Labs", "category": "ABD", "currency": "USD"},
    {"symbol": "GOOGL", "name": "Alphabet Google", "category": "ABD", "currency": "USD"},
    {"symbol": "IREN", "name": "IREN Limited", "category": "ABD", "currency": "USD"},
    {"symbol": "MU", "name": "Micron Technology", "category": "ABD", "currency": "USD"},
    {"symbol": "NBIS", "name": "Nebius Group", "category": "ABD", "currency": "USD"},
    {"symbol": "AMZN", "name": "Amazon", "category": "ABD", "currency": "USD"},
    {"symbol": "SKHY", "name": "SK Hynix", "category": "ABD", "currency": "USD"},
    {"symbol": "AAPL", "name": "Apple", "category": "ABD", "currency": "USD"},
    {"symbol": "GLW", "name": "Corning", "category": "ABD", "currency": "USD"},
    {"symbol": "ANT", "name": "ANT", "category": "ABD", "currency": "USD"},
]


def normalize_symbol_and_category(raw_sym: str, hint_cat: str | None = None) -> tuple[str, str]:
    """Normalize ticker suffix (.IS / -USD) and infer market category."""
    sym = raw_sym.strip().upper()
    base = sym.split(".")[0].split("-")[0]

    if hint_cat in ("ABD", "BIST", "Kripto"):
        cat = hint_cat
    elif sym.endswith(".IS") or base in KNOWN_BIST_TICKERS:
        cat = "BIST"
    elif sym.endswith("-USD") or sym.endswith("-USDT") or base in KNOWN_CRYPTO_TICKERS:
        cat = "Kripto"
    else:
        cat = "ABD"

    if cat == "BIST" and not sym.endswith(".IS"):
        sym = f"{base}.IS"
    elif cat == "Kripto" and "-USD" not in sym and "-USDT" not in sym:
        sym = f"{base}-USD"

    return sym, cat


def infer_asset_meta(symbol: str, custom_name: str | None = None, custom_cat: str | None = None) -> dict[str, str]:
    """Infer market category and currency for any dynamically added ticker."""
    norm_sym, category = normalize_symbol_and_category(symbol, custom_cat)
    currency = "TRY" if category == "BIST" else "USD"
    return {
        "symbol": norm_sym,
        "name": (custom_name or norm_sym.split(".")[0].split("-")[0]).strip(),
        "category": category,
        "currency": currency,
    }


def derive_key(password: str, salt: bytes, iterations: int = PBKDF2_ITERATIONS) -> bytes:
    """Derive a 256-bit AES key from password and salt using PBKDF2-HMAC-SHA256."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=iterations,
    )
    return kdf.derive(password.encode("utf-8"))


def encrypt_payload(payload: dict[str, Any], password: str) -> dict[str, Any]:
    """Encrypt JSON payload using AES-256-GCM compatible with Web Crypto API."""
    salt = os.urandom(16)
    iv = os.urandom(12)
    key = derive_key(password, salt, PBKDF2_ITERATIONS)
    plaintext = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    ciphertext = AESGCM(key).encrypt(iv, plaintext, None)
    return {
        "version": 1,
        "kdf": "PBKDF2-SHA256",
        "iterations": PBKDF2_ITERATIONS,
        "cipher": "AES-256-GCM",
        "salt": base64.b64encode(salt).decode("ascii"),
        "iv": base64.b64encode(iv).decode("ascii"),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        "updated_at": payload.get("generated_at"),
    }


def decrypt_existing_state(path: Path, password: str) -> dict[str, str]:
    """Recover encrypted alarm cooldown timestamps if existing output matches password."""
    if not path.exists():
        return {}
    try:
        envelope = json.loads(path.read_text(encoding="utf-8"))
        salt = base64.b64decode(envelope["salt"])
        iv = base64.b64decode(envelope["iv"])
        ciphertext = base64.b64decode(envelope["ciphertext"])
        iterations = int(envelope.get("iterations", PBKDF2_ITERATIONS))
        key = derive_key(password, salt, iterations)
        plaintext = AESGCM(key).decrypt(iv, ciphertext, None)
        data = json.loads(plaintext.decode("utf-8"))
        state = data.get("alarm_state", {})
        return state if isinstance(state, dict) else {}
    except Exception:
        return {}


def _to_float(val: Any) -> float:
    """Parse numeric string supporting currency symbols ($, ₺) and Turkish/US decimals."""
    if val is None or val == "":
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    cleaned = (
        str(val)
        .strip()
        .replace("$", "")
        .replace("₺", "")
        .replace("TRY", "")
        .replace("USD", "")
        .replace(" ", "")
    )
    if not cleaned:
        return 0.0
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def load_portfolio_from_sheets() -> dict[str, dict[str, Any]]:
    """Parse user's Google Sheets CSV (A2:M32 stocks, A29:A32 BIST, A34:A35 coins)."""
    csv_url = os.getenv("GOOGLE_SHEETS_CSV_URL", "").strip()
    if not csv_url:
        return {}
    try:
        resp = requests.get(csv_url, headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        resp.encoding = "utf-8"
        rows = list(csv.reader(io.StringIO(resp.text)))
        if len(rows) < 3:
            return {}

        result: dict[str, dict[str, Any]] = {}

        # Detect header row (Row 2 in user's sheet: Şirket Adı | Hisse Kodu | Yatırılan Tutar | Adet | Maliyet ...)
        header_idx = 0
        for idx in range(min(4, len(rows))):
            joined = " ".join(c.strip().lower() for c in rows[idx])
            if "hisse kodu" in joined or "symbol" in joined or "sembol" in joined:
                header_idx = idx
                break

        headers = [c.strip().lower() for c in rows[header_idx]]

        def find_col(candidates: tuple[str, ...], default_idx: int) -> int:
            for c_name in candidates:
                for i, h in enumerate(headers):
                    if c_name in h:
                        return i
            return default_idx

        col_name = find_col(("şirket", "sirket", "name", "ad"), 0)
        col_sym = find_col(("hisse kodu", "symbol", "sembol", "ticker"), 1)
        col_shares = find_col(("adet", "shares", "miktar"), 3)
        col_cost = find_col(("maliyet", "avg_cost", "ort"), 4)
        col_target = find_col(("hedef", "target"), -1)

        for r_idx in range(header_idx + 1, len(rows)):
            row = rows[r_idx]
            if len(row) <= col_sym:
                continue
            raw_sym = row[col_sym].strip().upper()
            if not raw_sym or raw_sym in ("HİSSE KODU", "HISSE KODU", "TOPLAM"):
                continue

            # Excel 1-based row number
            sheet_row_num = r_idx + 1
            hint_cat: str | None = None
            if 29 <= sheet_row_num <= 32:
                hint_cat = "BIST"
            elif 34 <= sheet_row_num <= 40:
                hint_cat = "Kripto"
            elif 3 <= sheet_row_num <= 28:
                hint_cat = "ABD"

            norm_sym, category = normalize_symbol_and_category(raw_sym, hint_cat)
            name = row[col_name].strip() if len(row) > col_name and row[col_name].strip() else raw_sym
            shares = _to_float(row[col_shares]) if len(row) > col_shares else 0.0
            avg_cost = _to_float(row[col_cost]) if len(row) > col_cost else 0.0
            target_buy = _to_float(row[col_target]) if (col_target >= 0 and len(row) > col_target) else 0.0

            result[norm_sym] = {
                "shares": shares,
                "avg_cost": avg_cost,
                "target_buy": target_buy,
                "name": name,
                "category": category,
            }

        print(f"[INFO] Google Sheets üzerinden {len(result)} varlık okundu.")
        return result
    except Exception as exc:
        print(f"[WARN] Google Sheets CSV okunamadı: {exc}", file=sys.stderr)
        return {}


def load_portfolio_config() -> dict[str, dict[str, Any]]:
    """Parse GOOGLE_SHEETS_CSV_URL and optional PORTFOLIO_CONFIG_JSON overrides."""
    config = load_portfolio_from_sheets()
    raw = os.getenv("PORTFOLIO_CONFIG_JSON", "").strip()
    if not raw:
        return config
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return config
        for sym, cfg in parsed.items():
            if not isinstance(cfg, dict):
                continue
            norm_sym, cat = normalize_symbol_and_category(str(sym), cfg.get("category"))
            existing = config.get(norm_sym, {})
            config[norm_sym] = {
                "shares": _to_float(cfg.get("shares", existing.get("shares", 0))),
                "avg_cost": _to_float(cfg.get("avg_cost", existing.get("avg_cost", 0))),
                "target_buy": _to_float(cfg.get("target_buy", existing.get("target_buy", 0))),
                "name": str(cfg.get("name") or existing.get("name") or "").strip(),
                "category": cat,
            }
        return config
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        print(f"[WARN] PORTFOLIO_CONFIG_JSON parse edilemedi: {exc}", file=sys.stderr)
        return config


def build_active_catalog(config: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """Combine default catalog with any custom symbols defined in portfolio config."""
    by_sym: dict[str, dict[str, str]] = {item["symbol"]: dict(item) for item in SYMBOL_CATALOG}
    for sym, cfg in config.items():
        if sym == "USDTRY=X":
            continue
        if sym in by_sym:
            if cfg.get("name"):
                by_sym[sym]["name"] = cfg["name"]
            if cfg.get("category") in ("ABD", "BIST", "Kripto"):
                by_sym[sym]["category"] = cfg["category"]
                by_sym[sym]["currency"] = "TRY" if cfg["category"] == "BIST" else "USD"
        else:
            by_sym[sym] = infer_asset_meta(sym, cfg.get("name"), cfg.get("category"))
    return list(by_sym.values())


def _extract_series_prices(series: Any) -> tuple[float | None, float | None]:
    """Return (latest_price, previous_close) from a pandas Series of close prices."""
    if series is None:
        return None, None
    clean = series.dropna()
    if clean.empty:
        return None, None
    latest = float(clean.iloc[-1])
    prev = float(clean.iloc[-2]) if len(clean) >= 2 else latest
    return latest, prev


def fetch_live_quotes(symbols: list[str]) -> dict[str, dict[str, float | None]]:
    """Fetch latest and previous close prices from Yahoo Finance safely."""
    quotes: dict[str, dict[str, float | None]] = {}
    if not symbols:
        return quotes

    try:
        df = yf.download(
            tickers=symbols,
            period="5d",
            interval="1d",
            group_by="ticker",
            auto_adjust=False,
            progress=False,
            threads=False,
        )
        if df is not None and not df.empty:
            is_multi = hasattr(df.columns, "levels") and len(df.columns.levels) > 1
            for sym in symbols:
                try:
                    if is_multi and sym in df.columns.get_level_values(0):
                        close_series = df[sym]["Close"]
                    elif not is_multi and len(symbols) == 1 and "Close" in df.columns:
                        close_series = df["Close"]
                    else:
                        continue
                    price, prev = _extract_series_prices(close_series)
                    if price is not None:
                        quotes[sym] = {"price": price, "prev_close": prev}
                except Exception:
                    continue
    except Exception as exc:
        print(f"[WARN] Toplu yfinance indirme hatası: {exc}", file=sys.stderr)

    for sym in symbols:
        if sym in quotes:
            continue
        try:
            ticker = yf.Ticker(sym)
            info = ticker.fast_info
            price = getattr(info, "last_price", None)
            prev = getattr(info, "previous_close", None) or price
            if price is not None:
                quotes[sym] = {"price": float(price), "prev_close": float(prev)}
        except Exception:
            quotes[sym] = {"price": None, "prev_close": None}

    return quotes


def build_mock_quotes(catalog: list[dict[str, str]]) -> dict[str, dict[str, float | None]]:
    """Provide deterministic sample quotes for local offline/CI validation."""
    sample_prices: dict[str, tuple[float, float]] = {
        "NVDA": (150.49, 147.20),
        "GOOGL": (274.96, 273.10),
        "AVGO": (312.34, 300.85),
        "NVTS": (7.26, 7.15),
        "VRT": (176.71, 171.40),
        "SKHY": (118.50, 110.20),
        "QXO": (12.17, 11.97),
        "AMZN": (234.12, 225.20),
        "AAPL": (258.54, 256.40),
        "SPCX": (133.59, 127.40),
        "MU": (246.95, 229.50),
        "ALAB": (205.84, 191.15),
        "LSCC": (102.62, 101.15),
        "NBIS": (89.46, 84.95),
        "TSLA": (400.00, 380.15),
        "CRWV": (44.15, 42.55),
        "ASTS": (26.35, 25.55),
        "IONQ": (24.37, 23.19),
        "UUUU": (5.71, 5.41),
        "UAMY": (2.26, 2.18),
        "NB": (2.15, 2.18),
        "IREN": (11.30, 10.90),
        "CGNX": (39.40, 39.10),
        "ANT": (12.80, 12.60),
        "GLW": (48.20, 47.90),
        "SASA.IS": (4.05, 4.18),
        "BINHO.IS": (312.50, 308.00),
        "CANTE.IS": (1.68, 1.72),
        "MARTI.IS": (3.42, 3.38),
        "BTC-USD": (96450.0, 95100.0),
        "ETH-USD": (3420.0, 3380.0),
        "USDTRY=X": (50.74, 50.60),
    }
    quotes = {
        sym: {"price": vals[0], "prev_close": vals[1]}
        for sym, vals in sample_prices.items()
    }
    for item in catalog:
        if item["symbol"] not in quotes:
            quotes[item["symbol"]] = {"price": 25.00, "prev_close": 24.50}
    return quotes


def _parse_rss_date(entry: Any) -> str:
    """Parse RSS entry timestamp to ISO-8601 UTC string."""
    for field in ("published", "updated"):
        raw = getattr(entry, field, None)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc).isoformat()
            except Exception:
                pass
    return datetime.now(timezone.utc).isoformat()


def _fetch_feed(url: str) -> list[Any]:
    """Fetch and parse an RSS feed safely with timeout."""
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)
        return list(parsed.entries or [])
    except Exception:
        return []


def fetch_rss_news(catalog: list[dict[str, str]], max_items: int = 80) -> list[dict[str, str]]:
    """Collect and filter free RSS news from Yahoo Finance and Google News."""
    items: list[dict[str, str]] = []
    seen_links: set[str] = set()

    yahoo_symbols = [item["symbol"] for item in catalog]
    for idx in range(0, len(yahoo_symbols), 10):
        chunk = yahoo_symbols[idx : idx + 10]
        url = (
            "https://feeds.finance.yahoo.com/rss/2.0/headline"
            f"?s={quote_plus(','.join(chunk))}&region=US&lang=en-US"
        )
        for entry in _fetch_feed(url):
            link = str(getattr(entry, "link", "")).strip()
            title = str(getattr(entry, "title", "")).strip()
            if not link or not title or link in seen_links:
                continue
            matched = _match_symbol(title, catalog)
            if not matched:
                continue
            seen_links.add(link)
            items.append(
                {
                    "symbol": matched["symbol"],
                    "category": matched["category"],
                    "title": title,
                    "link": link,
                    "source": "Yahoo Finance",
                    "published_at": _parse_rss_date(entry),
                }
            )

    bist_terms = [f'"{c["name"].split()[0]}"' for c in catalog if c["category"] == "BIST"]
    us_terms = [f'"{c["symbol"]}"' for c in catalog if c["category"] in ("ABD", "Kripto")]
    google_feeds: list[tuple[str, str]] = []
    if bist_terms:
        google_feeds.append(
            (
                f"https://news.google.com/rss/search?q={quote_plus(' OR '.join(bist_terms) + ' hisse OR KAP')}&hl=tr&gl=TR&ceid=TR:tr",
                "Google Haberler (TR)",
            )
        )
    if us_terms:
        google_feeds.append(
            (
                f"https://news.google.com/rss/search?q={quote_plus(' OR '.join(us_terms[:25]))}&hl=en-US&gl=US&ceid=US:en",
                "Google News (US)",
            )
        )

    for feed_url, source_label in google_feeds:
        for entry in _fetch_feed(feed_url):
            link = str(getattr(entry, "link", "")).strip()
            title = str(getattr(entry, "title", "")).strip()
            if not link or not title or link in seen_links:
                continue
            matched = _match_symbol(title, catalog)
            if not matched:
                continue
            seen_links.add(link)
            source_obj = getattr(entry, "source", None)
            publisher = getattr(source_obj, "title", None) or source_label
            items.append(
                {
                    "symbol": matched["symbol"],
                    "category": matched["category"],
                    "title": title,
                    "link": link,
                    "source": str(publisher),
                    "published_at": _parse_rss_date(entry),
                }
            )

    items.sort(key=lambda x: x["published_at"], reverse=True)
    return items[:max_items]


def build_mock_news() -> list[dict[str, str]]:
    """Provide deterministic sample news items for local validation."""
    now = datetime.now(timezone.utc)
    return [
        {
            "symbol": "NVDA",
            "category": "ABD",
            "title": "NVIDIA expands AI data center infrastructure partnerships",
            "link": "https://finance.yahoo.com/quote/NVDA",
            "source": "Test RSS Feed",
            "published_at": (now - timedelta(minutes=25)).isoformat(),
        },
        {
            "symbol": "SASA.IS",
            "category": "BIST",
            "title": "SASA Polyester üretim ve yatırım faaliyet raporu yayımlandı",
            "link": "https://finance.yahoo.com/quote/SASA.IS",
            "source": "Test RSS TR",
            "published_at": (now - timedelta(hours=1)).isoformat(),
        },
        {
            "symbol": "BTC-USD",
            "category": "Kripto",
            "title": "Bitcoin spot ETF inflows remain steady amid macro focus",
            "link": "https://finance.yahoo.com/quote/BTC-USD",
            "source": "Test RSS Crypto",
            "published_at": (now - timedelta(hours=2)).isoformat(),
        },
    ]


def _match_symbol(text: str, catalog: list[dict[str, str]]) -> dict[str, str] | None:
    """Match a news headline to one of the tracked portfolio assets."""
    upper_text = text.upper()
    for item in catalog:
        base_sym = item["symbol"].split(".")[0].split("-")[0].split("=")[0].upper()
        name_token = item["name"].split()[0].upper()
        if len(base_sym) >= 2 and f" {base_sym} " in f" {upper_text} ":
            return item
        if len(name_token) >= 4 and name_token in upper_text:
            return item
    return None


def send_telegram_alerts(
    assets: list[dict[str, Any]],
    summary: dict[str, Any],
    alarm_state: dict[str, str],
    cooldown_hours: int,
    force_summary: bool = False,
) -> dict[str, str]:
    """Send Telegram notifications for target buy prices or manual test confirmation."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    now = datetime.now(timezone.utc)
    updated_state = dict(alarm_state)

    triggered_lines: list[str] = []
    pending_symbols: list[str] = []
    for asset in assets:
        if not asset.get("target_triggered"):
            continue
        sym = asset["symbol"]
        last_sent_raw = updated_state.get(sym)
        if last_sent_raw and not force_summary:
            try:
                last_sent = datetime.fromisoformat(last_sent_raw)
                if now - last_sent < timedelta(hours=cooldown_hours):
                    continue
            except ValueError:
                pass

        currency = html.escape(str(asset["currency"]))
        sym_esc = html.escape(str(sym))
        name_esc = html.escape(str(asset["name"]))
        triggered_lines.append(
            f"• <b>{sym_esc}</b> ({name_esc}): Güncel <code>{asset['price']:.2f} {currency}</code> "
            f"≤ Hedef <code>{asset['target_buy']:.2f} {currency}</code>"
        )
        pending_symbols.append(sym)

    if not triggered_lines and not force_summary:
        return updated_state

    if not token or not chat_id:
        print("[INFO] Telegram bildirimi hazır ancak TELEGRAM_BOT_TOKEN/CHAT_ID eksik.")
        return updated_state

    if triggered_lines:
        text = "📉 <b>Hedef Alış Alarmı Tetiklendi</b>\n\n" + "\n".join(triggered_lines)
    else:
        text = (
            "✅ <b>Portföy Botu Bağlantı Özeti</b>\n\n"
            f"• İzlenen varlık: <b>{summary.get('tracked_count', 0)}</b>\n"
            f"• Toplam değer: <b>${summary.get('total_value_usd', 0):,.2f}</b> "
            f"(₺{summary.get('total_value_try', 0):,.2f})\n"
            f"• USD/TRY: <code>₺{summary.get('usdtry', 0):.2f}</code>\n"
            "• Aktif hedef alış alarmı bulunmuyor."
        )

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
            timeout=REQUEST_TIMEOUT,
        )
        if not resp.ok:
            print(
                f"[WARN] Telegram API hatası ({resp.status_code}): {resp.text}",
                file=sys.stderr,
            )
            return updated_state
        for sym in pending_symbols:
            updated_state[sym] = now.isoformat()
        print("[OK] Telegram mesajı başarıyla gönderildi.")
    except Exception as exc:
        print(f"[WARN] Telegram bildirimi gönderilemedi: {type(exc).__name__}", file=sys.stderr)

    return updated_state


def build_portfolio_records(
    catalog: list[dict[str, str]],
    quotes: dict[str, dict[str, float | None]],
    config: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Merge live quotes with private portfolio holdings and compute USD/TRY P/L summary."""
    usdtry = (quotes.get("USDTRY=X") or {}).get("price") or 1.0
    records: list[dict[str, Any]] = []

    total_value_usd = 0.0
    total_cost_usd = 0.0
    active_alerts = 0

    for item in catalog:
        sym = item["symbol"]
        if sym == "USDTRY=X":
            continue
        q = quotes.get(sym, {})
        price = q.get("price")
        prev_close = q.get("prev_close")
        change_pct = (
            ((price - prev_close) / prev_close) * 100.0
            if price is not None and prev_close not in (None, 0)
            else None
        )

        cfg = config.get(sym.upper(), {})
        shares = float(cfg.get("shares", 0.0))
        avg_cost = float(cfg.get("avg_cost", 0.0))
        target_buy = float(cfg.get("target_buy", 0.0))

        market_value = (price * shares) if (price is not None and shares > 0) else 0.0
        cost_basis = (avg_cost * shares) if (avg_cost > 0 and shares > 0) else 0.0
        pnl = market_value - cost_basis if cost_basis > 0 else 0.0
        pnl_pct = ((pnl / cost_basis) * 100.0) if cost_basis > 0 else None

        target_triggered = bool(price is not None and target_buy > 0 and price <= target_buy)
        if target_triggered:
            active_alerts += 1

        if shares > 0 and price is not None:
            factor = (1.0 / usdtry) if item["currency"] == "TRY" else 1.0
            total_value_usd += market_value * factor
            total_cost_usd += cost_basis * factor

        records.append(
            {
                "symbol": sym,
                "name": item["name"],
                "category": item["category"],
                "currency": item["currency"],
                "price": round(price, 4) if price is not None else None,
                "change_pct": round(change_pct, 2) if change_pct is not None else None,
                "shares": shares,
                "avg_cost": avg_cost,
                "target_buy": target_buy,
                "market_value": round(market_value, 2),
                "cost_basis": round(cost_basis, 2),
                "pnl": round(pnl, 2),
                "pnl_pct": round(pnl_pct, 2) if pnl_pct is not None else None,
                "target_triggered": target_triggered,
            }
        )

    total_pnl_usd = total_value_usd - total_cost_usd
    total_pnl_pct = ((total_pnl_usd / total_cost_usd) * 100.0) if total_cost_usd > 0 else 0.0

    summary = {
        "usdtry": round(float(usdtry), 4),
        "total_value_usd": round(total_value_usd, 2),
        "total_value_try": round(total_value_usd * float(usdtry), 2),
        "total_cost_usd": round(total_cost_usd, 2),
        "total_pnl_usd": round(total_pnl_usd, 2),
        "total_pnl_try": round(total_pnl_usd * float(usdtry), 2),
        "total_pnl_pct": round(total_pnl_pct, 2),
        "active_alerts": active_alerts,
        "tracked_count": len(records),
    }
    return records, summary


def main() -> int:
    load_dotenv(ROOT_DIR / ".env")

    parser = argparse.ArgumentParser(description="Portföy veri çekme ve şifreleme motoru")
    parser.add_argument("--mock", action="store_true", help="Canlı API yerine test verisi kullan")
    parser.add_argument("--test-telegram", action="store_true", help="Telegram bağlantı özeti gönder")
    parser.add_argument("--output", type=Path, default=OUTPUT_FILE, help="Şifreli JSON çıktı yolu")
    args = parser.parse_args()

    password = os.getenv("DASHBOARD_PASSWORD", "").strip()
    if not password:
        print("[ERROR] DASHBOARD_PASSWORD ortam değişkeni tanımlı olmalıdır.", file=sys.stderr)
        return 1

    cooldown_hours = int(os.getenv("ALARM_COOLDOWN_HOURS", "12") or "12")
    force_summary = args.test_telegram or (
        os.getenv("TELEGRAM_NOTIFY_ALWAYS", "").strip().lower() in ("1", "true", "yes")
    )

    portfolio_config = load_portfolio_config()
    active_catalog = build_active_catalog(portfolio_config)
    symbols_to_fetch = [item["symbol"] for item in active_catalog] + ["USDTRY=X"]

    if args.mock:
        print("[INFO] Test (--mock) modu çalışıyor...")
        quotes = build_mock_quotes(active_catalog)
        news = build_mock_news()
    else:
        print(f"[INFO] {len(active_catalog)} sembol + USD/TRY kuru için canlı veriler çekiliyor...")
        quotes = fetch_live_quotes(symbols_to_fetch)
        print("[INFO] RSS haber başlıkları toplanıyor...")
        news = fetch_rss_news(active_catalog)

    records, summary = build_portfolio_records(active_catalog, quotes, portfolio_config)
    previous_alarm_state = decrypt_existing_state(args.output, password)
    updated_alarm_state = send_telegram_alerts(
        records, summary, previous_alarm_state, cooldown_hours, force_summary=force_summary
    )

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "mock" if args.mock else "live",
        "summary": summary,
        "assets": records,
        "news": news,
        "alarm_state": updated_alarm_state,
    }

    encrypted = encrypt_payload(payload, password)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(encrypted, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Şifreli veri yazıldı: {args.output} ({len(records)} varlık, {len(news)} haber)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
