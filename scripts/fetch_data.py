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
    try:
        return float(cleaned)
    except ValueError:
        return 0.0


def load_portfolio_from_sheets() -> dict[str, dict[str, Any]]:
    """Parse ONLY 1. Tablo (B3:N40) dynamically regardless of A1 or B3 CSV origin, stopping at 2. Tablo."""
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

        end_row_idx = min(len(rows), header_row_idx + 38)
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
                not sym_upper
                or sym_upper in ("HİSSE KODU", "HISSE KODU", "HİSSE", "TOPLAM", "GENEL TOPLAM", "1. ÖDEME")
                or sym_upper.startswith(("$", "₺"))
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

            if avg_cost == 0.0 and shares > 0 and invested > 0:
                avg_cost = invested / shares

            hint_cat: str | None = active_section_cat
            if "TRY" in str(invested_raw).upper() or "TRY" in str(cost_raw).upper():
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
    google_feeds: list[tuple
