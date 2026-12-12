import os


def _load_env_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key:
                    os.environ.setdefault(key, value)
    except FileNotFoundError:
        pass


_here = os.path.dirname(os.path.abspath(__file__))
_load_env_file(os.path.join(_here, ".env"))
_load_env_file(os.path.join(os.path.dirname(_here), ".env"))


def _timeframe_minutes(timeframe):
    multiplier = {"m": 1, "h": 60, "d": 1440, "w": 10080}[timeframe[-1]]
    return int(timeframe[:-1]) * multiplier


def _env_int(name, default):
    raw = os.getenv(name, "").strip()
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name, default):
    raw = os.getenv(name, "").strip()
    try:
        return float(raw)
    except ValueError:
        return default


def _env_symbols(name, default):
    raw = os.getenv(name, "").strip() or default
    return [item.strip().upper() for item in raw.split(",") if item.strip()]


PRODUCT_NAME = "Robot Trading BrandBisnis (V5.0 H1 Multi-User)"
TIMEFRAME = os.getenv("VST_TIMEFRAME", "1h").strip()
TIMEFRAME_LABEL = TIMEFRAME.upper()
TIMEFRAME_MINUTES = _timeframe_minutes(TIMEFRAME)
SYMBOL = os.getenv("VST_SYMBOL", "BTC/USDT:USDT").strip()
CANDLE_LIMIT = 300
SCAN_INTERVAL_MINUTES = 60
FRESH_CANDLE_MAX_AGE_MINUTES = float(os.getenv("VST_FRESH_MAX_AGE_MINUTES", "90"))

EMA_TREND_PERIOD = 200
SWING_LOOKBACK = 10
SUPPORT_TOLERANCE_PCT = 2.0
RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
RSI_ENTRY_LONG_LO = 40
RSI_ENTRY_SHORT_HI = 60
VOLUME_SMA_PERIOD = 20
VOLUME_MULT = _env_float("VST_VOLUME_MULT", 1.0)
ADX_PERIOD = 14
ADX_MIN = _env_int("VST_ADX_MIN", 20)
EMA_STACK_PERIODS = (7, 10, 20, 50)
EMA_STACK_TOLERANCE_PCT = float(os.getenv("VST_EMA_STACK_TOL_PCT", "0.15"))
EMA_STACK_MODE = os.getenv("VST_EMA_STACK_MODE", "med").strip().lower()

BTC_TREND_SYMBOL = os.getenv("VST_BTC_SYMBOL", "BTC/USDT:USDT").strip()
DAILY_TREND_PERIOD = 50
DAILY_SLOPE_BARS = 3
DAILY_CANDLE_LIMIT = 150
BB_PERIOD = int(os.getenv("VST_BB_PERIOD", "20"))
BB_MULT = float(os.getenv("VST_BB_MULT", "2"))
BB_TOUCH_REQUIRED = os.getenv("VST_BB_TOUCH", "1").strip().lower() in ("1", "true", "yes", "on")

RISK_MODE = os.getenv("VST_RISK_MODE", "pct").strip().lower()
SL_PCT_DEFAULT = float(os.getenv("VST_SL_PCT", "3.0"))
TP_PCT_DEFAULT = float(os.getenv("VST_TP_PCT", "6.0"))
TP1_PCT = float(os.getenv("VST_TP1_PCT", "1.5"))
TP1_FRACTION = float(os.getenv("VST_TP1_FRACTION", "0.7"))
ATR_PERIOD = 14
ATR_SL_MULT = float(os.getenv("ATR_SL_MULT", "1.5"))
ATR_TP_MULT = float(os.getenv("ATR_TP_MULT", "4.0"))
SL_PCT_MIN = 1.0
SL_PCT_MAX = 4.5
TP_PCT_MIN = 3.0
TP_PCT_MAX = 12.0
SL_PCT_USER_MIN = 0.5
SL_PCT_USER_MAX = 4.5
TP_PCT_USER_MIN = 0.5
TP_PCT_USER_MAX = 50.0

LEVERAGE_MIN = 5
LEVERAGE_MAX = int(os.getenv("VST_LEVERAGE_MAX", "20"))
LEVERAGE_DEFAULT = 5
EXEC_MODE = os.getenv("VST_EXEC_MODE", "demo").strip().lower()
MARGIN_PCT = float(os.getenv("VST_MARGIN_PCT", "10"))
FIXED_MARGIN_PCT = float(os.getenv("VST_FIXED_MARGIN_PCT", "10"))
FIXED_MARGIN_USDT = float(os.getenv("VST_FIXED_MARGIN_USDT", "0"))
MARGIN_COIN = os.getenv("VST_MARGIN_COIN", "USDT" if EXEC_MODE == "real" else "VST")
MIN_ORDER_USDT = float(os.getenv("VST_MIN_ORDER_USDT", "10"))
SIMULATED_NOTIONAL_USDT = float(os.getenv("VST_SIM_NOTIONAL_USDT", "100"))
EXECUTE_LIVE = os.getenv("VST_LIVE", "0").strip().lower() in ("1", "true", "yes", "on")


WATCHLIST_SIZE = _env_int("VST_WATCHLIST_SIZE", 10)
WATCHLIST_EXTRA = _env_symbols(
    "VST_WATCHLIST_EXTRA",
    "DOGE,1000PEPE,WIF,FLOKI,1000BONK,1000SHIB,FARTCOIN,POPCAT,MEW,PNUT,"
    "ACT,GOAT,MOODENG,CHILLGUY,TURBO,BRETT,CATI,HMSTR,NOT,DOGS",
)

BINGX_API_KEY = os.getenv("BINGX_API_KEY", "").strip()
BINGX_SECRET_KEY = os.getenv("BINGX_SECRET_KEY", "").strip()
BINGX_BACKUP_API_KEY = os.getenv("BINGX_BACKUP_API_KEY", "").strip()
BINGX_BACKUP_SECRET_KEY = os.getenv("BINGX_BACKUP_SECRET_KEY", "").strip()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

SUPABASE_URL = os.getenv("SUPABASE_URL", "https://jklbczruvbxscpwxxfud.supabase.co").strip()
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "").strip()
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "").strip()
SETTINGS_ENC_KEY = os.getenv("SETTINGS_ENC_KEY", "").strip()

DATA_EXCHANGES = [
    s.strip().lower()
    for s in os.getenv("VST_DATA_EXCHANGES", "bingx,bybit,kraken,gate,bitget,kucoin").split(",")
    if s.strip()
]
