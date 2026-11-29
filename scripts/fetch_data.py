#!/usr/bin/env python3
"""Zero-cost ($0) cloud portfolio, RSS news, Telegram alert, and AES encryption engine."""

from __future__ import annotations

import argparse
import base64
import html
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

# GEMINI.md içinde tanımlı takip sembolleri
SYMBOL_CATALOG: list[dict[str, str]] = [
    # ABD
    {"symbol": "NVDA", "name": "NVIDIA", "category": "ABD", "currency": "USD"},
    {"symbol": "GOOGL", "name": "Alphabet Google", "category": "ABD", "currency": "USD"},
    {"symbol": "AVGO", "name": "Broadcom", "category": "ABD", "currency": "USD"},
    {"symbol": "NVTS", "name": "Navitas Semiconductor", "category": "ABD", "currency": "USD"},
    {"symbol": "VRT", "name": "Vertiv", "category": "ABD", "currency": "USD"},
    {"symbol": "SKHY", "name": "SK Hynix", "category": "ABD", "currency": "USD"},
    {"symbol": "QXO", "name": "QXO", "category": "ABD", "currency": "USD"},
    {"symbol": "AMZN", "name": "Amazon", "category": "ABD", "currency": "USD"},
    {"symbol": "AAPL", "name": "Apple", "category": "ABD", "currency": "USD"},
    {"symbol": "SPCX", "name": "SPCX", "category": "ABD", "currency": "USD"},
    {"symbol": "MU", "name": "Micron Technology", "category": "ABD", "currency": "USD"},
    {"symbol": "ALAB", "name": "Astera Labs", "category": "ABD", "currency": "USD"},
    {"symbol": "LSCC", "name": "Lattice Semiconductor", "category": "ABD", "currency": "USD"},
    {"symbol": "NBIS", "name": "Nebius Group", "category": "ABD", "currency": "USD"},
    {"symbol": "TSLA", "name": "Tesla", "category": "ABD", "currency": "USD"},
    {"symbol": "CRWV", "name": "CoreWeave", "category": "ABD", "currency": "USD"},
    {"symbol": "ASTS", "name": "AST SpaceMobile", "category": "ABD", "currency": "USD"},
    {"symbol": "IONQ", "name": "IonQ", "category": "ABD", "currency": "USD"},
    {"symbol": "UUUU", "name": "Energy Fuels", "category": "ABD", "currency": "USD"},
    {"symbol": "UAMY", "name": "United States Antimony", "category": "ABD", "currency": "USD"},
    {"symbol": "NB", "name": "NioCorp", "category": "ABD", "currency": "USD"},
    {"symbol": "IREN", "name": "IREN Limited", "category": "ABD", "currency": "USD"},
    {"symbol": "CGNX", "name": "Cognex", "category": "ABD", "currency": "USD"},
    {"symbol": "ANT", "name": "ANT", "category": "ABD", "currency": "USD"},
    {"symbol": "GLW", "name": "Corning", "category": "ABD", "currency": "USD"},
    # BIST
    {"symbol": "SASA.IS", "name": "SASA Polyester", "category": "BIST", "currency": "TRY"},
    {"symbol": "BINHO.IS", "name": "1000 Yatırımlar Holding", "category": "BIST", "currency": "TRY"},
    {"symbol": "CANTE.IS", "name": "Çan2 Termik", "category": "BIST", "currency": "TRY"},
    {"symbol": "MARTI.IS", "name": "Martı Otel", "category": "BIST", "currency": "TRY"},
    # Kripto & Kur
    {"symbol": "BTC-USD", "name": "Bitcoin", "category": "Kripto & Kur", "currency": "USD"},
    {"symbol": "ETH-USD", "name": "Ethereum", "category": "Kripto & Kur", "currency": "USD"},
    {"symbol": "USDTRY=X", "name": "USD/TRY Kuru", "category": "Kripto & Kur", "currency": "TRY"},
]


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


def load_portfolio_config() -> dict[str, dict[str, float]]:
    """Parse PORTFOLIO_CONFIG_JSON from environment without hardcoding personal values."""
    raw = os.getenv("PORTFOLIO_CONFIG_JSON", "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return {}
        normalized: dict[str, dict[str, float]] = {}
        for sym, cfg in parsed.items():
            if not isinstance(cfg, dict):
                continue
            normalized[str(sym).upper()] = {
                "shares": float(cfg.get("shares", 0) or 0),
                "avg_cost": float(cfg.get("avg_cost", 0) or 0),
                "target_buy": float(cfg.get("target_buy", 0) or 0),
            }
        return normalized
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        print(f"[WARN] PORTFOLIO_CONFIG_JSON parse edilemedi: {exc}", file=sys.stderr)
        return {}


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
    """Fetch latest and previous close prices from Yahoo Finance."""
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
            threads=True,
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

    # Eksik kalan semboller için tekil fallback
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


def build_mock_quotes() -> dict[str, dict[str, float | None]]:
    """Provide deterministic sample quotes for local offline/CI validation."""
    sample_prices = {
        "NVDA": (132.40, 135.10),
        "GOOGL": (176.20, 174.80),
        "AVGO": (181.50, 179.90),
        "NVTS": (2.95, 3.05),
        "VRT": (118.40, 115.20),
        "SKHY": (142.00, 141.50),
        "QXO": (15.40, 15.10),
        "AMZN": (208.30, 206.00),
        "AAPL": (231.10, 229.80),
        "SPCX": (32.40, 32.10),
        "MU": (101.20, 103.50),
        "ALAB": (94.80, 91.20),
        "LSCC": (54.60, 55.10),
        "NBIS": (28.90, 27.40),
        "TSLA": (338.50, 330.00),
        "CRWV": (41.20, 40.50),
        "ASTS": (24.10, 24.80),
        "IONQ": (31.60, 29.90),
        "UUUU": (6.45, 6.60),
        "UAMY": (1.82, 1.75),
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
        "USDTRY=X": (34.65, 34.58),
    }
    return {
        sym: {"price": vals[0], "prev_close": vals[1]}
        for sym, vals in sample_prices.items()
    }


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

    # 1. Yahoo Finance RSS (10'arlı gruplar halinde)
    yahoo_symbols = [item["symbol"] for item in catalog if item["symbol"] != "USDTRY=X"]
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

    # 2. Google News RSS (BIST + öne çıkan ABD/Kripto grupları)
    bist_query = " OR ".join(f'"{c["name"].split()[0]}"' for c in catalog if c["category"] == "BIST")
    us_highlight = " OR ".join(
        f'"{c["symbol"]}"' for c in catalog if c["category"] in ("ABD", "Kripto & Kur")
    )
    google_feeds = [
        (
            f"https://news.google.com/rss/search?q={quote_plus(bist_query + ' hisse OR KAP')}&hl=tr&gl=TR&ceid=TR:tr",
            "Google Haberler (TR)",
        ),
        (
            f"https://news.google.com/rss/search?q={quote_plus(us_highlight)}&hl=en-US&gl=US&ceid=US:en",
            "Google News (US)",
        ),
    ]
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
            "category": "Kripto & Kur",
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
    alarm_state: dict[str, str],
    cooldown_hours: int,
) -> dict[str, str]:
    """Send Telegram notifications for assets at or below their target buy price."""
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
        if last_sent_raw:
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

    if not triggered_lines:
        return updated_state

    if not token or not chat_id:
        print("[INFO] Hedef alış alarmı tetiklendi ancak TELEGRAM_BOT_TOKEN/CHAT_ID tanımlı değil.")
        return updated_state

    text = "📉 <b>Hedef Alış Alarmı Tetiklendi</b>\n\n" + "\n".join(triggered_lines)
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
        print(f"[OK] {len(triggered_lines)} hisse için Telegram bildirimi gönderildi.")
    except Exception as exc:
        print(f"[WARN] Telegram bildirimi gönderilemedi: {type(exc).__name__}", file=sys.stderr)

    return updated_state


def build_portfolio_records(
    quotes: dict[str, dict[str, float | None]],
    config: dict[str, dict[str, float]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Merge live quotes with private portfolio holdings and compute P/L summary."""
    usdtry = (quotes.get("USDTRY=X") or {}).get("price") or 1.0
    records: list[dict[str, Any]] = []

    total_value_usd = 0.0
    total_cost_usd = 0.0
    active_alerts = 0

    for item in SYMBOL_CATALOG:
        sym = item["symbol"]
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

        if sym != "USDTRY=X" and shares > 0 and price is not None:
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
    parser.add_argument("--output", type=Path, default=OUTPUT_FILE, help="Şifreli JSON çıktı yolu")
    args = parser.parse_args()

    password = os.getenv("DASHBOARD_PASSWORD", "").strip()
    if not password:
        print("[ERROR] DASHBOARD_PASSWORD ortam değişkeni tanımlı olmalıdır.", file=sys.stderr)
        return 1

    cooldown_hours = int(os.getenv("ALARM_COOLDOWN_HOURS", "12") or "12")
    portfolio_config = load_portfolio_config()
    symbols = [item["symbol"] for item in SYMBOL_CATALOG]

    if args.mock:
        print("[INFO] Test (--mock) modu çalışıyor...")
        quotes = build_mock_quotes()
        news = build_mock_news()
    else:
        print(f"[INFO] {len(symbols)} sembol için canlı veriler çekiliyor...")
        quotes = fetch_live_quotes(symbols)
        print("[INFO] RSS haber başlıkları toplanıyor...")
        news = fetch_rss_news(SYMBOL_CATALOG)

    records, summary = build_portfolio_records(quotes, portfolio_config)
    previous_alarm_state = decrypt_existing_state(args.output, password)
    updated_alarm_state = send_telegram_alerts(records, previous_alarm_state, cooldown_hours)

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
