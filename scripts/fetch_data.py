#!/usr/bin/env python3
"""Zero-cost ($0) cloud portfolio, RSS news, Telegram scheduler, PNG snapshot, and AES engine."""

from __future__ import annotations

import argparse
import base64
import csv
import html
import io
import json
import os
import re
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
from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_FILE = ROOT_DIR / "docs" / "data.enc.json"
SETTINGS_FILE = ROOT_DIR / "config" / "telegram_settings.json"
PBKDF2_ITERATIONS = 200_000
REQUEST_TIMEOUT = 15
TR_TZ = timezone(timedelta(hours=3))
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

DEFAULT_TELEGRAM_SETTINGS: dict[str, Any] = {
    "enabled": True,
    "quiet_hours": {"enabled": True, "start": "00:30", "end": "08:30"},
    "markets": {
        "ABD": {"enabled": True, "interval_minutes": 180, "skip_if_no_news": True, "instant_on_new": False},
        "BIST": {"enabled": True, "interval_minutes": 120, "skip_if_no_news": True, "instant_on_new": True},
        "Kripto": {"enabled": True, "interval_minutes": 360, "skip_if_no_news": True, "instant_on_new": False},
    },
    "snapshot": {
        "enabled": True,
        "mode": "times",
        "interval_hours": 6,
        "times_tr": ["18:15", "23:15"],
    },
    "big_move_alert": {"enabled": True, "threshold_pct": 5.0},
}

CATALOG_META: dict[str, dict[str, str]] = {
    "BTC-USD": {"name": "Bitcoin", "category": "Kripto", "currency": "USD"},
    "ETH-USD": {"name": "Ethereum", "category": "Kripto", "currency": "USD"},
    "SASA.IS": {"name": "SASA Polyester", "category": "BIST", "currency": "TRY"},
    "BINHO.IS": {"name": "1000 Yatırımlar Holding", "category": "BIST", "currency": "TRY"},
    "CANTE.IS": {"name": "Çan2 Termik", "category": "BIST", "currency": "TRY"},
    "MARTI.IS": {"name": "Martı Otel", "category": "BIST", "currency": "TRY"},
    "UAMY": {"name": "United States Antimony", "category": "ABD", "currency": "USD"},
    "UUUU": {"name": "Energy Fuels Inc", "category": "ABD", "currency": "USD"},
    "QXO": {"name": "QXO Inc", "category": "ABD", "currency": "USD"},
    "SPCX": {"name": "Space Exploration Tech", "category": "ABD", "currency": "USD"},
    "NVDA": {"name": "NVIDIA Corp", "category": "ABD", "currency": "USD"},
    "VRT": {"name": "Vertiv Holdings", "category": "ABD", "currency": "USD"},
    "NVTS": {"name": "Navitas Semiconductor", "category": "ABD", "currency": "USD"},
    "CRWV": {"name": "CoreWeave Inc", "category": "ABD", "currency": "USD"},
    "AVGO": {"name": "Broadcom Inc", "category": "ABD", "currency": "USD"},
    "TSLA": {"name": "Tesla Inc", "category": "ABD", "currency": "USD"},
    "NB": {"name": "NioCorp Developments", "category": "ABD", "currency": "USD"},
    "SKHY": {"name": "SK Hynix", "category": "ABD", "currency": "USD"},
    "LSCC": {"name": "Lattice Semiconductor", "category": "ABD", "currency": "USD"},
    "ASTS": {"name": "AST SpaceMobile", "category": "ABD", "currency": "USD"},
    "IONQ": {"name": "IonQ Inc", "category": "ABD", "currency": "USD"},
    "AAPL": {"name": "Apple Inc", "category": "ABD", "currency": "USD"},
    "CGNX": {"name": "Cognex Corp", "category": "ABD", "currency": "USD"},
    "ALAB": {"name": "Astera Labs", "category": "ABD", "currency": "USD"},
    "GOOGL": {"name": "Alphabet Inc", "category": "ABD", "currency": "USD"},
    "IREN": {"name": "IREN Limited", "category": "ABD", "currency": "USD"},
    "MU": {"name": "Micron Technology", "category": "ABD", "currency": "USD"},
    "NBIS": {"name": "Nebius Group", "category": "ABD", "currency": "USD"},
    "AMZN": {"name": "Amazon.com Inc", "category": "ABD", "currency": "USD"},
    "GLW": {"name": "Corning Inc", "category": "ABD", "currency": "USD"},
    "VOO": {"name": "Vanguard S&P 500 ETF", "category": "ABD", "currency": "USD"},
    "SCHD": {"name": "Schwab US Dividend ETF", "category": "ABD", "currency": "USD"},
    "GLDM": {"name": "SPDR Gold MiniShares", "category": "ABD", "currency": "USD"},
}


def _upper_tr(text: str) -> str:
    return text.replace("ı", "I").replace("İ", "I").upper()


def normalize_symbol_and_category(raw_sym: str, hint_cat: str | None = None) -> tuple[str, str]:
    """Normalize ticker suffix (.IS / -USD) and infer market category."""
    sym = _upper_tr(raw_sym.strip())
    has_slash_usd = "/$" in sym or "/USD" in sym or "/USDT" in sym
    base = sym.split("/")[0].split(".")[0].split("-")[0].strip()

    if hint_cat in ("ABD", "BIST", "Kripto"):
        cat = hint_cat
    elif sym.endswith(".IS") or base in KNOWN_BIST_TICKERS:
        cat = "BIST"
    elif has_slash_usd or sym.endswith("-USD") or sym.endswith("-USDT") or base in KNOWN_CRYPTO_TICKERS:
        cat = "Kripto"
    else:
        cat = "ABD"

    if cat == "BIST":
        sym = f"{base}.IS"
    elif cat == "Kripto":
        sym = f"{base}-USD"
    else:
        sym = base

    return sym, cat


def infer_asset_meta(symbol: str, custom_name: str | None = None, custom_cat: str | None = None) -> dict[str, str]:
    """Infer market category, description, and currency for an active asset."""
    norm_sym, category = normalize_symbol_and_category(symbol, custom_cat)
    ref = CATALOG_META.get(norm_sym, {})
    currency = "TRY" if category == "BIST" else "USD"
    base_name = norm_sym.split(".")[0].split("-")[0]
    cleaned_custom = (custom_name or "").strip()
    if cleaned_custom and _upper_tr(cleaned_custom) != base_name:
        final_name = cleaned_custom
    else:
        final_name = ref.get("name") or base_name
    return {
        "symbol": norm_sym,
        "name": final_name,
        "category": category,
        "currency": currency,
    }


def derive_key(password: str, salt: bytes, iterations: int = PBKDF2_ITERATIONS) -> bytes:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations)
    return kdf.derive(password.encode("utf-8"))


def encrypt_payload(payload: dict[str, Any], password: str) -> dict[str, Any]:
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


def decrypt_existing_state(path: Path, password: str) -> dict[str, Any]:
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
        .replace("%", "")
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
    elif re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+", cleaned):
        cleaned = cleaned.replace(".", "")
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def load_portfolio_from_sheets() -> dict[str, dict[str, Any]]:
    """Parse ONLY 1. Tablo (A1:K38) dynamically regardless of A1 or B3 CSV origin, stopping at 2. Tablo."""
    csv_url = os.getenv("GOOGLE_SHEETS_CSV_URL", "").strip()
    if not csv_url:
        print("[INFO] GOOGLE_SHEETS_CSV_URL ortam değişkeni boş.")
        return {}
    try:
        resp = requests.get(csv_url, headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        resp.encoding = "utf-8"
        rows = list(csv.reader(io.StringIO(resp.text)))
        if len(rows) < 2:
            return {}

        header_row_idx = -1
        for r_i in range(min(10, len(rows))):
            lowered = [c.strip().lower() for c in rows[r_i]]
            if any(k in lowered for k in ("hisse kodu", "sembol", "symbol", "ticker")):
                header_row_idx = r_i
                break

        if header_row_idx == -1:
            print("[WARN] CSV içinde başlık satırı (Hisse Kodu) bulunamadı.", file=sys.stderr)
            return {}

        headers = [c.strip().lower() for c in rows[header_row_idx]]

        def find_col(exact_terms: tuple[str, ...], partial_terms: tuple[str, ...], fallback: int) -> int:
            for idx, h in enumerate(headers):
                if h in exact_terms:
                    return idx
            for idx, h in enumerate(headers):
                if any(p in h for p in partial_terms):
                    return idx
            return fallback

        col_sym = find_col(("hisse kodu", "sembol", "symbol", "ticker"), ("hisse kodu", "sembol", "kod"), 1)
        col_name = find_col(("şirket adı", "şirket", "sirket"), ("şirket", "sirket", "firma", "açıklama"), max(0, col_sym - 1))
        col_invested = find_col(("yatırılan tutar", "yatırılan"), ("yatırılan", "yatirilan"), col_sym + 1)
        col_shares = find_col(("adet", "shares", "lot"), ("adet", "miktar"), col_sym + 2)
        col_cost = find_col(("maliyet", "ortalama maliyet"), ("maliyet", "avg_cost"), col_sym + 3)

        result: dict[str, dict[str, Any]] = {}
        active_section_cat: str | None = None

        end_row_idx = min(len(rows), header_row_idx + 60)
        for r_idx in range(header_row_idx + 1, end_row_idx):
            row = rows[r_idx]
            row_joined = " ".join(c.strip().lower() for c in row if c.strip())

            if "2. tablo" in row_joined or "2.tablo" in row_joined or "ikinci tablo" in row_joined:
                break

            if len(row) <= col_sym:
                continue

            col_b = row[col_name].strip() if len(row) > col_name else ""
            raw_sym = row[col_sym].strip() if len(row) > col_sym else ""
            b_upper = _upper_tr(col_b)
            sym_upper = _upper_tr(raw_sym)

            if b_upper in ("BIST", "BIST HİSSELERİ") or sym_upper == "BIST":
                active_section_cat = "BIST"
                continue
            if b_upper in ("KRİPTO", "KRIPTO", "COIN") or sym_upper in ("KRİPTO", "KRIPTO", "COIN"):
                active_section_cat = "Kripto"
                continue
            if b_upper in ("ABD", "ABD BORSASI") or sym_upper == "ABD":
                active_section_cat = "ABD"
                continue

            if (
                b_upper in ("GENEL TOPLAM", "TOPLAM")
                or sym_upper in ("GENEL TOPLAM", "TOPLAM", "HİSSE KODU", "HISSE KODU")
            ):
                break

            if (
                not sym_upper
                or sym_upper in ("HİSSE", "1. ÖDEME")
                or sym_upper.startswith(("$", "₺"))
                or "%" in sym_upper
                or "TRY" in sym_upper
            ):
                continue

            invested_raw = row[col_invested] if len(row) > col_invested else ""
            cost_raw = row[col_cost] if len(row) > col_cost else ""
            invested = _to_float(invested_raw)
            shares = _to_float(row[col_shares]) if len(row) > col_shares else 0.0
            avg_cost = _to_float(cost_raw)

            if (invested <= 0.0 and avg_cost <= 0.0) or sym_upper == "ANT":
                continue

            if shares > 0 and invested > 0:
                avg_cost = invested / shares

            hint_cat: str | None = active_section_cat
            inv_str, cost_str = str(invested_raw).upper(), str(cost_raw).upper()
            if "TRY" in inv_str or "TRY" in cost_str or "₺" in inv_str or "₺" in cost_str:
                hint_cat = "BIST"
            elif "/$" in sym_upper or "/USD" in sym_upper:
                hint_cat = "Kripto"

            norm_sym, category = normalize_symbol_and_category(raw_sym, hint_cat)

            result[norm_sym] = {
                "shares": shares,
                "avg_cost": avg_cost,
                "name": col_b,
                "category": category,
            }

        print(f"[OK] Google Sheets 1. Tablo'dan {len(result)} adet aktif varlık okundu.")
        return result
    except Exception as exc:
        print(f"[WARN] Google Sheets CSV okunamadı: {exc}", file=sys.stderr)
        return {}


def load_portfolio_config() -> dict[str, dict[str, Any]]:
    """Load 1. Tablo from Google Sheets; fall back to PORTFOLIO_CONFIG_JSON only if Sheets is empty."""
    sheets_cfg = load_portfolio_from_sheets()
    if sheets_cfg:
        return sheets_cfg

    raw = os.getenv("PORTFOLIO_CONFIG_JSON", "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return {}
        fallback: dict[str, dict[str, Any]] = {}
        for sym, cfg in parsed.items():
            if not isinstance(cfg, dict):
                continue
            norm_sym, cat = normalize_symbol_and_category(str(sym), cfg.get("category"))
            shares = _to_float(cfg.get("shares", 0))
            avg_cost = _to_float(cfg.get("avg_cost", 0))
            if norm_sym == "ANT" or (shares <= 0 and avg_cost <= 0):
                continue
            fallback[norm_sym] = {
                "shares": shares,
                "avg_cost": avg_cost,
                "name": str(cfg.get("name", "")).strip(),
                "category": cat,
            }
        return fallback
    except Exception as exc:
        print(f"[WARN] PORTFOLIO_CONFIG_JSON parse edilemedi: {exc}", file=sys.stderr)
        return {}


def load_telegram_settings() -> dict[str, Any]:
    """Load Telegram scheduler settings from file or TELEGRAM_SETTINGS_JSON secret."""
    settings = json.loads(json.dumps(DEFAULT_TELEGRAM_SETTINGS))
    if SETTINGS_FILE.exists():
        try:
            file_cfg = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(file_cfg, dict):
                settings.update(file_cfg)
        except Exception as exc:
            print(f"[WARN] config/telegram_settings.json okunamadı: {exc}", file=sys.stderr)

    env_raw = os.getenv("TELEGRAM_SETTINGS_JSON", "").strip()
    if env_raw:
        try:
            env_cfg = json.loads(env_raw)
            if isinstance(env_cfg, dict):
                settings.update(env_cfg)
        except Exception as exc:
            print(f"[WARN] TELEGRAM_SETTINGS_JSON okunamadı: {exc}", file=sys.stderr)
    return settings


def build_active_catalog(config: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """Build active catalog STRICTLY from 1. Tablo portfolio config."""
    items: list[dict[str, str]] = []
    for sym, cfg in config.items():
        if sym in ("USDTRY=X", "EURTRY=X", "EURUSD=X", "ANT"):
            continue
        items.append(infer_asset_meta(sym, cfg.get("name"), cfg.get("category")))
    return items


def _extract_series_prices(series: Any) -> tuple[float | None, float | None]:
    if series is None:
        return None, None
    clean = series.dropna()
    if clean.empty:
        return None, None
    latest = float(clean.iloc[-1])
    prev = float(clean.iloc[-2]) if len(clean) >= 2 else latest
    return latest, prev


def fetch_live_quotes(symbols: list[str]) -> dict[str, dict[str, float | None]]:
    quotes: dict[str, dict[str, float | None]] = {}
    if not symbols:
        return quotes

    try:
        df = yf.download(
            tickers=symbols,
            period="7d",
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
        q = quotes.get(sym)
        if q and q.get("price") is not None and q.get("prev_close") is not None:
            continue
        try:
            hist = yf.Ticker(sym).history(period="7d", interval="1d")
            if hist is not None and not hist.empty and "Close" in hist.columns:
                price, prev = _extract_series_prices(hist["Close"])
                if price is not None:
                    quotes[sym] = {"price": price, "prev_close": prev}
                    continue
            info = yf.Ticker(sym).fast_info
            price = getattr(info, "last_price", None)
            prev = getattr(info, "previous_close", None) or price
            if price is not None:
                quotes[sym] = {"price": float(price), "prev_close": float(prev)}
        except Exception:
            quotes[sym] = {"price": None, "prev_close": None}

    eur_q = quotes.get("EURTRY=X") or {}
    if eur_q.get("price") is None:
        usd_q = quotes.get("USDTRY=X") or {}
        eu_usd_q = quotes.get("EURUSD=X") or {}
        if usd_q.get("price") and eu_usd_q.get("price"):
            eur_price = float(usd_q["price"]) * float(eu_usd_q["price"])
            eur_prev = (
                float(usd_q["prev_close"]) * float(eu_usd_q["prev_close"])
                if (usd_q.get("prev_close") and eu_usd_q.get("prev_close"))
                else eur_price
            )
            quotes["EURTRY=X"] = {"price": eur_price, "prev_close": eur_prev}

    return quotes


def build_mock_quotes(catalog: list[dict[str, str]]) -> dict[str, dict[str, float | None]]:
    sample_prices: dict[str, tuple[float, float]] = {
        "NVDA": (150.49, 147.20),
        "GOOGL": (274.96, 273.10),
        "AVGO": (312.34, 300.85),
        "TSLA": (400.00, 380.15),
        "SASA.IS": (4.05, 4.18),
        "BINHO.IS": (312.50, 308.00),
        "BTC-USD": (96450.0, 95100.0),
        "ETH-USD": (3420.0, 3380.0),
        "USDTRY=X": (50.98, 50.85),
        "EURTRY=X": (54.12, 54.20),
    }
    quotes = {sym: {"price": vals[0], "prev_close": vals[1]} for sym, vals in sample_prices.items()}
    for item in catalog:
        if item["symbol"] not in quotes:
            quotes[item["symbol"]] = {"price": 25.00, "prev_close": 24.50}
    return quotes


def _parse_rss_date(entry: Any) -> str:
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
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        parsed = feedparser.parse(resp.content)
        return list(parsed.entries or [])
    except Exception:
        return []


def fetch_rss_news(catalog: list[dict[str, str]], max_items: int = 80) -> list[dict[str, str]]:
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
    ]


def _match_symbol(text: str, catalog: list[dict[str, str]]) -> dict[str, str] | None:
    upper_text = _upper_tr(text)
    for item in catalog:
        base_sym = item["symbol"].split(".")[0].split("-")[0].split("=")[0].upper()
        name_token = _upper_tr(item["name"].split()[0])
        if len(base_sym) >= 2 and f" {base_sym} " in f" {upper_text} ":
            return item
        if len(name_token) >= 4 and name_token in upper_text:
            return item
    return None


def _is_in_quiet_hours(now_tr: datetime, quiet_cfg: dict[str, Any]) -> bool:
    if not quiet_cfg.get("enabled"):
        return False
    try:
        sh, sm = map(int, str(quiet_cfg.get("start", "00:30")).split(":"))
        eh, em = map(int, str(quiet_cfg.get("end", "08:30")).split(":"))
        cur = now_tr.hour * 60 + now_tr.minute
        start = sh * 60 + sm
        end = eh * 60 + em
        if start <= end:
            return start <= cur < end
        return cur >= start or cur < end
    except Exception:
        return False


def render_portfolio_snapshot_png(assets: list[dict[str, Any]], summary: dict[str, Any], now_tr: datetime) -> bytes:
    """Render a high-contrast dark-mode PNG summary card of the portfolio."""
    holdings = [a for a in assets if a.get("shares", 0) > 0]
    display_rows = holdings[:20] if holdings else assets[:15]

    width = 1040
    header_h = 225
    row_h = 38
    footer_h = 46
    height = header_h + 44 + max(1, len(display_rows)) * row_h + footer_h

    img = Image.new("RGB", (width, height), "#0b0f17")
    draw = ImageDraw.Draw(img)

    try:
        font_title = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 24)
        font_kpi = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
        font_bold = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 14)
        font_reg = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 14)
        font_sm = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 12)
    except Exception:
        font_title = font_kpi = font_bold = font_reg = font_sm = ImageFont.load_default()

    draw.text((28, 24), "KİŞİSEL PORTFÖY ANLIK ÖZETİ", fill="#e6edf7", font=font_title)
    draw.text(
        (28, 58),
        f"Tarih: {now_tr.strftime('%d.%m.%Y %H:%M')} (TR)  •  USD/TRY: ₺{summary.get('usdtry', 0):.2f}",
        fill="#93a4bf",
        font=font_reg,
    )

    cards = [
        (
            "TOPLAM DEĞER",
            f"${summary.get('total_value_usd', 0):,.2f}",
            f"₺{summary.get('total_value_try', 0):,.2f}",
            "#e6edf7",
        ),
        (
            "TOPLAM MALİYET",
            f"${summary.get('total_cost_usd', 0):,.2f}",
            f"{summary.get('tracked_count', 0)} varlık izleniyor",
            "#e6edf7",
        ),
        (
            "NET KÂR / ZARAR",
            f"${summary.get('total_pnl_usd', 0):+,.2f}",
            f"%{summary.get('total_pnl_pct', 0):+.2f} (₺{summary.get('total_pnl_try', 0):+,.2f})",
            "#22c55e" if summary.get("total_pnl_usd", 0) >= 0 else "#ef4444",
        ),
    ]
    card_w = 315
    for idx, (lbl, val, sub, color) in enumerate(cards):
        x0 = 28 + idx * (card_w + 19)
        y0 = 96
        draw.rounded_rectangle([x0, y0, x0 + card_w, y0 + 106], radius=12, fill="#121826", outline="#26324a", width=2)
        draw.text((x0 + 16, y0 + 14), lbl, fill="#93a4bf", font=font_sm)
        draw.text((x0 + 16, y0 + 40), val, fill=color, font=font_kpi)
        draw.text((x0 + 16, y0 + 74), sub, fill=color if idx == 2 else "#93a4bf", font=font_sm)

    y_tbl = header_h
    draw.rectangle([28, y_tbl, width - 28, y_tbl + 38], fill="#192235")
    cols = [
        (42, "SEMBOL"),
        (170, "PİYASA"),
        (265, "FİYAT"),
        (395, "GÜNLÜK"),
        (495, "ADET"),
        (595, "DEĞER"),
        (745, "KÂR / ZARAR"),
    ]
    for cx, title in cols:
        draw.text((cx, y_tbl + 11), title, fill="#93a4bf", font=font_sm)

    for r_i, a in enumerate(display_rows):
        ry = y_tbl + 42 + r_i * row_h
        bg_col = "#121826" if r_i % 2 == 0 else "#0f1522"
        draw.rectangle([28, ry, width - 28, ry + row_h - 2], fill=bg_col)

        curr = "₺" if a.get("currency") == "TRY" else "$"
        price_str = f"{curr}{a['price']:,.2f}" if a.get("price") is not None else "—"
        chg = a.get("change_pct")
        chg_str = f"{chg:+.2f}%" if chg is not None else "—"
        chg_col = "#22c55e" if (chg or 0) > 0 else ("#ef4444" if (chg or 0) < 0 else "#93a4bf")

        shares = a.get("shares", 0)
        sh_str = f"{shares:g}" if shares > 0 else "—"
        val_str = f"{curr}{a['market_value']:,.2f}" if shares > 0 else "—"

        pnl = a.get("pnl", 0)
        pnl_pct = a.get("pnl_pct")
        if shares > 0 and a.get("avg_cost", 0) > 0:
            pnl_str = f"{curr}{pnl:+,.2f} ({pnl_pct:+.1f}%)"
            pnl_col = "#22c55e" if pnl >= 0 else "#ef4444"
        else:
            pnl_str = "—"
            pnl_col = "#93a4bf"

        draw.text((42, ry + 10), str(a["symbol"]), fill="#e6edf7", font=font_bold)
        draw.text((170, ry + 10), str(a["category"]), fill="#93a4bf", font=font_reg)
        draw.text((265, ry + 10), price_str, fill="#e6edf7", font=font_reg)
        draw.text((395, ry + 10), chg_str, fill=chg_col, font=font_bold)
        draw.text((495, ry + 10), sh_str, fill="#e6edf7", font=font_reg)
        draw.text((595, ry + 10), val_str, fill="#e6edf7", font=font_reg)
        draw.text((745, ry + 10), pnl_str, fill=pnl_col, font=font_bold)

    if len(holdings) > len(display_rows):
        draw.text(
            (42, height - 30),
            f"+ {len(holdings) - len(display_rows)} varlık daha panoda görüntüleniyor...",
            fill="#93a4bf",
            font=font_sm,
        )

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _tg_send_message(token: str, chat_id: str, text: str) -> bool:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        resp = requests.post(
            url,
            json={"chat_id": chat_id, "text": text, "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=REQUEST_TIMEOUT,
        )
        if not resp.ok:
            print(f"[WARN] Telegram sendMessage hatası ({resp.status_code}): {resp.text}", file=sys.stderr)
            return False
        return True
    except Exception as exc:
        print(f"[WARN] Telegram mesaj hatası: {type(exc).__name__}", file=sys.stderr)
        return False


def _tg_send_photo(token: str, chat_id: str, png_bytes: bytes, caption: str) -> bool:
    url = f"https://api.telegram.org/bot{token}/sendPhoto"
    try:
        resp = requests.post(
            url,
            data={"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"},
            files={"photo": ("portfoy_ozet.png", png_bytes, "image/png")},
            timeout=REQUEST_TIMEOUT,
        )
        if not resp.ok:
            print(f"[WARN] Telegram sendPhoto hatası ({resp.status_code}): {resp.text}", file=sys.stderr)
            return False
        return True
    except Exception as exc:
        print(f"[WARN] Telegram fotoğraf hatası: {type(exc).__name__}", file=sys.stderr)
        return False


def process_telegram_notifications(
    assets: list[dict[str, Any]],
    summary: dict[str, Any],
    news: list[dict[str, str]],
    alarm_state: dict[str, Any],
    settings: dict[str, Any],
    force_test: bool = False,
) -> dict[str, Any]:
    """Handle market news schedules, deduplication, big move alerts, and PNG snapshots."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    now_utc = datetime.now(timezone.utc)
    now_tr = now_utc.astimezone(TR_TZ)

    state = dict(alarm_state)
    sent_links: list[str] = list(state.get("sent_news_links", []))
    sent_links_set = set(sent_links)
    last_news_sent: dict[str, str] = dict(state.get("last_news_sent", {}))
    last_big_move: dict[str, str] = dict(state.get("last_big_move", {}))

    if not token or not chat_id:
        print("[INFO] TELEGRAM_BOT_TOKEN veya TELEGRAM_CHAT_ID eksik, bildirim atlandı.")
        return state

    if not settings.get("enabled", True) and not force_test:
        return state

    in_quiet = _is_in_quiet_hours(now_tr, settings.get("quiet_hours", {}))

    markets_cfg = settings.get("markets", {})
    for market in ("ABD", "BIST", "Kripto"):
        m_cfg = markets_cfg.get(market, {})
        if not m_cfg.get("enabled", True) and not force_test:
            continue
        if in_quiet and not force_test:
            continue

        market_news = [n for n in news if n.get("category") == market and n.get("link") not in sent_links_set]
        skip_if_no_news = m_cfg.get("skip_if_no_news", True)
        instant_on_new = m_cfg.get("instant_on_new", False)
        interval_min = int(m_cfg.get("interval_minutes", 180))

        last_raw = last_news_sent.get(market)
        elapsed_ok = True
        if last_raw:
            try:
                last_dt = datetime.fromisoformat(last_raw)
                elapsed_ok = (now_utc - last_dt) >= timedelta(minutes=interval_min)
            except ValueError:
                elapsed_ok = True

        should_send = False
        if instant_on_new and market_news:
            should_send = True
        elif elapsed_ok:
            if market_news or not skip_if_no_news:
                should_send = True

        if should_send:
            if market_news:
                lines = [f"📰 <b>{html.escape(market)} Piyasası — Yeni Haberler</b>\n"]
                for item in market_news[:8]:
                    sym = html.escape(item["symbol"])
                    title = html.escape(item["title"])
                    link = html.escape(item["link"], quote=True)
                    lines.append(f"• <b>[{sym}]</b> <a href=\"{link}\">{title}</a>")
                if _tg_send_message(token, chat_id, "\n".join(lines)):
                    last_news_sent[market] = now_utc.isoformat()
                    for item in market_news:
                        sent_links.append(item["link"])
                        sent_links_set.add(item["link"])
            elif not skip_if_no_news:
                msg = f"ℹ️ <b>{html.escape(market)} Piyasası:</b> Son {interval_min} dakikada yeni haber bulunamadı."
                if _tg_send_message(token, chat_id, msg):
                    last_news_sent[market] = now_utc.isoformat()

    bm_cfg = settings.get("big_move_alert", {})
    if bm_cfg.get("enabled", True) and not in_quiet:
        threshold = float(bm_cfg.get("threshold_pct", 5.0))
        move_lines: list[str] = []
        moved_syms: list[str] = []
        today_str = now_tr.strftime("%Y-%m-%d")

        for a in assets:
            chg = a.get("change_pct")
            if chg is None or abs(chg) < threshold:
                continue
            sym = a["symbol"]
            if last_big_move.get(sym) == today_str:
                continue
            icon = "🚀" if chg > 0 else "🔻"
            curr = "₺" if a["currency"] == "TRY" else "$"
            move_lines.append(
                f"{icon} <b>{html.escape(sym)}</b> ({html.escape(a['name'])}): "
                f"<code>{curr}{a['price']:.2f}</code> (<b>{chg:+.2f}%</b>)"
            )
            moved_syms.append(sym)

        if move_lines:
            header = f"⚡ <b>Günlük Sert Hareket Uyarısı (±%{threshold:g} Üzeri)</b>\n\n"
            if _tg_send_message(token, chat_id, header + "\n".join(move_lines)):
                for s in moved_syms:
                    last_big_move[s] = today_str

    snap_cfg = settings.get("snapshot", {})
    should_snap = force_test
    snap_slot_key = ""

    if not should_snap and snap_cfg.get("enabled", True):
        mode = snap_cfg.get("mode", "times")
        if mode == "times":
            times_list = snap_cfg.get("times_tr", ["18:15", "23:15"])
            cur_min = now_tr.hour * 60 + now_tr.minute
            for t_str in times_list:
                try:
                    th, tm = map(int, str(t_str).split(":"))
                    target_min = th * 60 + tm
                    if 0 <= (cur_min - target_min) <= 35:
                        slot = f"{now_tr.strftime('%Y-%m-%d')}_{t_str}"
                        if state.get("last_snapshot_slot") != slot:
                            should_snap = True
                            snap_slot_key = slot
                            break
                except Exception:
                    continue
        else:
            interval_h = int(snap_cfg.get("interval_hours", 6))
            last_snap_raw = state.get("last_snapshot_at")
            if not last_snap_raw:
                should_snap = True
            else:
                try:
                    last_snap_dt = datetime.fromisoformat(last_snap_raw)
                    if (now_utc - last_snap_dt) >= timedelta(hours=interval_h):
                        should_snap = True
                except ValueError:
                    should_snap = True

    if should_snap:
        png_bytes = render_portfolio_snapshot_png(assets, summary, now_tr)
        caption = (
            f"📊 <b>Portföy Anlık Özeti</b> ({now_tr.strftime('%d.%m.%Y %H:%M')})\n"
            f"Toplam: <b>${summary.get('total_value_usd', 0):,.2f}</b> / <b>₺{summary.get('total_value_try', 0):,.2f}</b>\n"
            f"Net K/Z: <b>${summary.get('total_pnl_usd', 0):+,.2f} (%{summary.get('total_pnl_pct', 0):+.2f})</b>"
        )
        if _tg_send_photo(token, chat_id, png_bytes, caption):
            state["last_snapshot_at"] = now_utc.isoformat()
            if snap_slot_key:
                state["last_snapshot_slot"] = snap_slot_key

    state["sent_news_links"] = sent_links[-500:]
    state["last_news_sent"] = last_news_sent
    state["last_big_move"] = last_big_move
    return state


def _quote_snapshot(quotes: dict[str, dict[str, float | None]], sym: str) -> dict[str, float | None]:
    q = quotes.get(sym) or {}
    price = q.get("price")
    prev = q.get("prev_close")
    chg = ((price - prev) / prev) * 100.0 if (price is not None and prev not in (None, 0)) else None
    return {
        "price": round(float(price), 4) if price is not None else None,
        "change_pct": round(float(chg), 2) if chg is not None else None,
    }


def build_portfolio_records(
    catalog: list[dict[str, str]],
    quotes: dict[str, dict[str, float | None]],
    config: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    usdtry_info = _quote_snapshot(quotes, "USDTRY=X")
    eurtry_info = _quote_snapshot(quotes, "EURTRY=X")
    btc_info = _quote_snapshot(quotes, "BTC-USD")
    eth_info = _quote_snapshot(quotes, "ETH-USD")

    usdtry = usdtry_info["price"] or 1.0
    records: list[dict[str, Any]] = []

    total_value_usd = 0.0
    total_cost_usd = 0.0

    for item in catalog:
        sym = item["symbol"]
        if sym in ("USDTRY=X", "EURTRY=X", "EURUSD=X", "ANT"):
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

        market_value = (price * shares) if (price is not None and shares > 0) else 0.0
        cost_basis = (avg_cost * shares) if (avg_cost > 0 and shares > 0) else 0.0
        pnl = market_value - cost_basis if cost_basis > 0 else 0.0
        pnl_pct = ((pnl / cost_basis) * 100.0) if cost_basis > 0 else None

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
                "market_value": round(market_value, 2),
                "cost_basis": round(cost_basis, 2),
                "pnl": round(pnl, 2),
                "pnl_pct": round(pnl_pct, 2) if pnl_pct is not None else None,
            }
        )

    total_pnl_usd = total_value_usd - total_cost_usd
    total_pnl_pct = ((total_pnl_usd / total_cost_usd) * 100.0) if total_cost_usd > 0 else 0.0

    summary = {
        "usdtry": round(float(usdtry), 4),
        "total_value_usd": round(total_value_usd, 2),
        "total_value_try": round(total_value_usd * float(usdtry), 2),
        "total_cost_usd": round(total_cost_usd, 2),
        "total_cost_try": round(total_cost_usd * float(usdtry), 2),
        "total_pnl_usd": round(total_pnl_usd, 2),
        "total_pnl_try": round(total_pnl_usd * float(usdtry), 2),
        "total_pnl_pct": round(total_pnl_pct, 2),
        "tracked_count": len(records),
        "rates": {
            "usdtry": usdtry_info,
            "eurtry": eurtry_info,
            "btcusdt": btc_info,
            "ethusdt": eth_info,
        },
    }
    return records, summary


def main() -> int:
    load_dotenv(ROOT_DIR / ".env")

    parser = argparse.ArgumentParser(description="Portföy veri çekme ve şifreleme motoru")
    parser.add_argument("--mock", action="store_true", help="Canlı API yerine test verisi kullan")
    parser.add_argument("--test-telegram", action="store_true", help="Telegram test ekran görüntüsü gönder")
    parser.add_argument("--output", type=Path, default=OUTPUT_FILE, help="Şifreli JSON çıktı yolu")
    args = parser.parse_args()

    password = os.getenv("DASHBOARD_PASSWORD", "").strip()
    if not password:
        print("[ERROR] DASHBOARD_PASSWORD ortam değişkeni tanımlı olmalıdır.", file=sys.stderr)
        return 1

    portfolio_config = load_portfolio_config()
    tg_settings = load_telegram_settings()
    active_catalog = build_active_catalog(portfolio_config)
    symbols_to_fetch = list(
        dict.fromkeys([item["symbol"] for item in active_catalog] + ["USDTRY=X", "EURTRY=X", "EURUSD=X", "BTC-USD", "ETH-USD"])
    )

    if args.mock:
        quotes = build_mock_quotes(active_catalog)
        news = build_mock_news()
    else:
        print(f"[INFO] {len(symbols_to_fetch)} sembol + döviz/kripto kurları çekiliyor...")
        quotes = fetch_live_quotes(symbols_to_fetch)
        print("[INFO] RSS haber başlıkları toplanıyor...")
        news = fetch_rss_news(active_catalog)

    records, summary = build_portfolio_records(active_catalog, quotes, portfolio_config)
    previous_state = decrypt_existing_state(args.output, password)
    updated_state = process_telegram_notifications(
        records, summary, news, previous_state, tg_settings, force_test=args.test_telegram
    )

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "mock" if args.mock else "live",
        "summary": summary,
        "assets": records,
        "news": news,
        "alarm_state": updated_state,
    }

    encrypted = encrypt_payload(payload, password)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(encrypted, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Şifreli veri yazıldı: {args.output} ({len(records)} varlık, {len(news)} haber)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
