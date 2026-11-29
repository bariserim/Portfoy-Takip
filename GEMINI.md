# Proje Kuralları: Sıfır Maliyetli ($0) Bulut Portföy ve Haber Sistemi

## Temel Mimari İlkeler
- Tüm sistem %100 ücretsiz ($0) altyapılar üzerinde çalışmalıdır: GitHub Actions (otomasyon), GitHub Pages (barındırma), Yahoo Finance / RSS (veri), Telegram Bot API (bildirim).
- Sistem kullanıcının yerel bilgisayarına bağımlı olmamalı, bulutta 7/24 kesintisiz çalışmalıdır.
- Ücretli hiçbir API veya abonelik kullanılmayacaktır.

## Teknoloji Yığını ve Güvenlik
- Backend otomasyonu: Python 3.11+ (`requests`, `yfinance`, `feedparser`).
- Frontend: Tek sayfalık (SPA), mobil uyumlu, karanlık temalı (Dark Mode), 2 sekmeli statik HTML/CSS/JS uygulaması.
- Güvenlik: Portföy verileri kaynak kodda açık metin olarak durmamalı; tarayıcı tarafında kullanıcının belirlediği şifre ile çözülen AES/SHA-256 tabanlı istemci taraflı şifreleme kullanılmalıdır.
- API anahtarları ve Telegram Token bilgileri yalnızca GitHub Secrets üzerinden okunacaktır.

## Takip Edilecek Portföy Sembolleri
- ABD: NVDA, GOOGL, AVGO, NVTS, VRT, SKHY, QXO, AMZN, AAPL, SPCX, MU, ALAB, LSCC, NBIS, TSLA, CRWV, ASTS, IONQ, UUUU, UAMY, NB, IREN, CGNX, ANT, GLW
- BIST: SASA.IS, BINHO.IS, CANTE.IS, MARTI.IS
- Kripto & Kur: BTC-USD, ETH-USD, USDTRY=X