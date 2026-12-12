import re

import config

SWAP_USDT = re.compile(r"^[A-Z0-9]+/USDT:USDT$")


def _normalize(symbol):
    text = (symbol or "").strip().upper()
    if not text:
        return ""
    if ":" in text:
        return text
    if "/" in text:
        return f"{text}:USDT"
    return f"{text}/USDT:USDT"


def default_watchlist(chain, limit=None):
    limit = limit or config.WATCHLIST_SIZE
    extras = [s for s in (_normalize(item) for item in config.WATCHLIST_EXTRA) if s]
    errors = []
    for exchange in chain:
        try:
            tickers = exchange.fetch_tickers()
            rows = []
            for symbol, ticker in (tickers or {}).items():
                if not SWAP_USDT.match(symbol):
                    continue
                quote_volume = float((ticker or {}).get("quoteVolume") or 0)
                if quote_volume > 0:
                    rows.append((symbol, quote_volume))
            if not rows:
                raise RuntimeError("tidak ada ticker USDT swap")
            rows.sort(key=lambda item: item[1], reverse=True)
            picked = [symbol for symbol, _ in rows[:limit]]
            available = set(tickers or {})
            for symbol in extras:
                if symbol in available and symbol not in picked:
                    picked.append(symbol)
            return picked, exchange.id
        except Exception as exc:
            errors.append(f"{exchange.id}: {str(exc).splitlines()[0][:80]}")
    raise RuntimeError("Gagal memuat watchlist default:\n  " + "\n  ".join(errors))
