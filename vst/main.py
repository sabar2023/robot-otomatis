import argparse
import datetime as dt
import logging
import sys
import time

import config
import database
import reporting
import executor
import filters
import market_data
import pnl
import risk
import telegram_bot
import watchlist

log = logging.getLogger("brandbisnis_vst")


def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )


def _one_line(exc):
    return str(exc).splitlines()[0][:200]


def owner_user():
    return {
        "id": None,
        "email": "owner",
        "nama": "Owner",
        "nama_akun": "owner",
        "role": "admin",
        "kyc_status": "verified",
        "is_blocked": False,
        "plan": "premium",
        "trial_ends_at": None,
        "api_key": database.bingx_credentials()[0],
        "secret_key": database.bingx_credentials()[1],
        "mode_otomatis": True,
        "mode_manual": False,
        "coins": [],
        "margin_pct": None,
        "leverage": None,
        "tp_pct": None,
        "sl_pct": None,
        "tg_chat_id": None,
    }


def resolve_users(only_email=None):
    users = database.fetch_users()
    if only_email:
        wanted = only_email.lower()
        users = [u for u in users if (u["email"] or "").lower() == wanted]
        if not users:
            log.warning("User %s tidak ditemukan di user_settings.", only_email)
        return users
    if not users:
        log.info("Belum ada user di Supabase - pakai akun owner (env BINGX_*).")
        return [owner_user()]
    return users


def log_evaluation(symbol, result):
    status = f"SINYAL {result['direction']}" if result["passed"] else "STANDBY"
    log.info("%s | %s | harga=%s ATR=%s", symbol, status, f"{result['price']:,.4f}", f"{result['atr']:,.4f}")
    for layer in result["layers"]:
        mark = "PASS" if layer["passed"] else "FAIL"
        detail = " ".join(f"{k}={v:,.4f}" if isinstance(v, float) else f"{k}={v}" for k, v in layer["detail"].items())
        log.info("    %-26s %s | %s", layer["name"], mark, detail)
    if not result["passed"]:
        log.info("    Dibatalkan: %s", ", ".join(result["failed_layers"]))


def _daily_frame(fetch, symbol):
    raw, _src = fetch(symbol, "1d", config.DAILY_CANDLE_LIMIT)
    return market_data.closed_candles(raw)


def scan_symbol(live, fetch, user, symbol, auto_global, daily_cache=None, send_alerts=True, settings=None, sent_chats=None, trading=None):
    now = dt.datetime.now(dt.timezone.utc)
    log.info("Memindai %s ...", symbol)
    raw, src = fetch(symbol, config.TIMEFRAME, config.CANDLE_LIMIT)
    base = market_data.closed_candles(raw)
    log.debug("Sumber data: %s | %d candle close", src, len(base))

    candle_open = base["ts"].iloc[-1]
    candle_close = candle_open + dt.timedelta(minutes=config.TIMEFRAME_MINUTES)
    age_minutes = (now - candle_close).total_seconds() / 60.0
    fresh = age_minutes <= config.FRESH_CANDLE_MAX_AGE_MINUTES

    daily_cache = daily_cache if daily_cache is not None else {}
    try:
        daily = _daily_frame(fetch, symbol)
    except Exception as exc:
        daily = None
        log.warning("Data harian %s gagal: %s", symbol, _one_line(exc))
    btc_daily = daily_cache.get("frame")
    if btc_daily is None:
        try:
            btc_daily = _daily_frame(fetch, config.BTC_TREND_SYMBOL)
            daily_cache["frame"] = btc_daily
        except Exception as exc:
            btc_daily = None
            log.warning("Data harian %s gagal: %s", config.BTC_TREND_SYMBOL, _one_line(exc))
    result = filters.evaluate(symbol, base, daily, btc_daily)
    log_evaluation(symbol, result)
    database.log_scan(symbol, "live" if live else "dry-run", result, src)

    if not result["passed"]:
        log.info("Tidak ada sinyal - %d layer filter tidak tercapai.", len(result["layers"]))
        return {"symbol": symbol, "signal": False, "direction": None, "failed_layers": len(result["layers"])}
    if not fresh:
        log.info(
            "Sinyal %s berbasis candle tutup %s UTC (umur %.1f menit) - basi, dilewati.",
            symbol,
            candle_close.strftime("%Y-%m-%d %H:%M"),
            age_minutes,
        )
        return {"symbol": symbol, "signal": False, "direction": None, "skip": "basi"}

    auto = auto_global and bool(user["mode_otomatis"])
    execute_live = live and auto
    if live and not auto:
        log.info("Mode otomatis user / ro_config.auto_trading nonaktif - eksekusi live dilewati (simulasi).")
    if execute_live and not database.can_execute_live(user, settings):
        log.info("Akses live dibatasi (paket %s) - eksekusi live dilewati (simulasi, sinyal saja).", user.get("plan"))
        execute_live = False

    manual = bool(user.get("mode_manual"))
    trading = trading or {}
    if manual:
        margin_mode = (user.get("margin_mode") or "fixed").strip().lower()
        leverage = user.get("leverage")
        margin_pct = user.get("margin_pct")
        sl_pct = user.get("sl_pct")
        tp_pct = user.get("tp_pct")
        max_open = None
        base_balance = None
        margin_usdt = None
    else:
        margin_mode = trading.get("margin_mode") or (user.get("margin_mode") or "fixed").strip().lower()
        leverage = trading.get("leverage") or user.get("leverage")
        margin_pct = trading.get("margin_pct") or user.get("margin_pct")
        sl_pct = trading.get("sl_pct")
        tp_pct = trading.get("tp_pct")
        max_open = trading.get("max_open")
        base_balance = trading.get("base_balance")
        margin_usdt = trading.get("margin_usdt")
    use_margin_pct = margin_pct if (manual or margin_mode == "pct" or base_balance) else None
    levels = risk.compute_levels(
        result["direction"],
        result["price"],
        result["atr"],
        sl_pct=sl_pct,
        tp_pct=tp_pct,
        leverage=leverage,
        margin_pct=use_margin_pct,
        base_balance=base_balance,
        margin_usdt=margin_usdt,
    )
    levels["margin_mode"] = margin_mode
    credentials = {"api_key": user["api_key"], "secret_key": user["secret_key"]}
    exec_mode = (user.get("exec_mode") or "demo").strip().lower()
    execution = executor.execute(levels, live=execute_live, data_source_id=src, symbol=symbol, credentials=credentials, exec_mode=exec_mode, max_open=max_open)
    database.log_execution(symbol, execution["mode"], levels, execution)
    database.log_trade(user["id"], symbol, levels, execution)
    log.info("Eksekusi [%s]: %s", execution["mode"], execution["detail"])

    if send_alerts:
        skipped_entry = (not execution.get("executed")) and ("dilewati" in str(execution.get("detail", "")).lower())
        html = telegram_bot.build_alert_html(result, levels, execution, user)
        user_chat = (user.get("tg_chat_id") or "").strip()
        sent_chats = sent_chats if sent_chats is not None else set()
        try:
            sent_any = False
            targets = []
            if user_chat and user_chat != config.TELEGRAM_CHAT_ID:
                targets.append(user_chat)
            if user.get("role") == "admin" and not skipped_entry:
                targets.append(config.TELEGRAM_CHAT_ID)
            if skipped_entry and not targets:
                log.info("Entry dilewati untuk %s - alert grup tidak dikirim.", symbol)
            for chat_id in targets:
                key = (chat_id.split("@")[0], symbol)
                if key in sent_chats:
                    continue
                if telegram_bot.send_message(html, chat_id=chat_id) is not None:
                    sent_chats.add(key)
                    sent_any = True
                    if chat_id == config.TELEGRAM_CHAT_ID:
                        log.info("Sinyal admin dikirim ke grup utama (monitoring).")
                    else:
                        log.info("Sinyal dikirim ke chat pribadi %s.", user["email"])
            if targets and not sent_any:
                log.info("Deduplikasi/personal tidak tersedia - sinyal hanya dicatat (in-app).")
        except Exception as exc:
            log.error("Gagal kirim alert Telegram: %s", _one_line(exc))
    return {
        "symbol": symbol,
        "signal": True,
        "direction": result["direction"],
        "levels": levels,
        "execution": execution,
    }


def simulate_once(email):
    chain = market_data.build_chain()
    fetch = market_data.make_fetcher(chain)
    users = resolve_users(email)
    user = users[0] if users else None
    if not user:
        log.info("User %s tidak ditemukan - simulasi digagalkan.", email)
        telegram_bot.send_message(telegram_bot.build_error_html(f"User {email} tidak ditemukan.", "dry-run"))
        return 0

    settings = database.fetch_settings()
    access = database.signal_access(user, settings)
    if access not in ("premium", "trial"):
        log.info("User %s tidak punya akses sinyal (%s) - simulasi digagalkan.", email, access)
        user_chat = (user.get("tg_chat_id") or "").strip()
        err = telegram_bot.build_error_html("Akses sinyal berakhir. Upgrade ke Premium untuk melanjutkan.", "dry-run")
        if user_chat:
            telegram_bot.send_message(err, chat_id=user_chat)
        return 0

    auto_global = database.auto_enabled()
    trading = database.trading_defaults()
    daily_cache = {}
    mode_label = "manual" if user.get("mode_manual") else "otomatis"
    if user.get("mode_manual") and user["coins"]:
        coins = user["coins"]
    else:
        coins, _ = watchlist.default_watchlist(chain)

    log.info("=== Simulasi test: %s (%s) | mode: %s ===", user["nama"], user["email"], mode_label)
    results = []
    for symbol in coins:
        try:
            r = scan_symbol(False, fetch, user, symbol, auto_global, daily_cache, send_alerts=False, trading=trading)
            if r:
                results.append(r)
        except Exception as exc:
            log.error("Gagal memindai %s untuk %s: %s", symbol, user["email"], _one_line(exc))
            results.append({"symbol": symbol, "signal": False, "direction": None, "error": _one_line(exc)})

    html = telegram_bot.build_simulation_html(user, mode_label, results)
    sent = None
    if user.get("role") == "admin":
        sent = telegram_bot.send_message(html)
    user_chat = (user.get("tg_chat_id") or "").strip()
    if user_chat and user_chat != config.TELEGRAM_CHAT_ID:
        telegram_bot.send_message(html, chat_id=user_chat)
    return 1 if sent else 0


def scan_once(live, only_email=None):
    chain = market_data.build_chain()
    fetch = market_data.make_fetcher(chain)
    users = resolve_users(only_email)
    if not users:
        log.info("Tidak ada user untuk dipindai.")
        return 0

    auto_global = database.auto_enabled()
    settings = database.fetch_settings()
    trading = database.trading_defaults()
    watch_cache = {}
    daily_cache = {}
    sent_chats = set()
    users = sorted(users, key=lambda u: 0 if u.get("role") == "admin" else 1)
    try:
        for user in users:
            access = database.signal_access(user, settings)
            if access in ("blocked", "disabled", "expired"):
                log.info("=== User: %s (%s) | akses %s - dilewati (sinyal dikunci) ===", user["nama"], user["email"], access)
                continue
            mode_label = "manual" if user.get("mode_manual") else "otomatis"
            log.info("=== User: %s (%s) | akses: %s | otomatis: %s | mode: %s ===", user["nama"], user["email"], access, user["mode_otomatis"], mode_label)
            if user.get("mode_manual") and user["coins"]:
                coins = user["coins"]
                log.info("Watchlist manual: %s", ", ".join(coins))
            else:
                if "default" not in watch_cache:
                    watch_cache["default"], watch_src = watchlist.default_watchlist(chain)
                    log.info(
                        "Watchlist default (top %d volume + %d koin meme/tambahan, %s): %s",
                        config.WATCHLIST_SIZE,
                        len(config.WATCHLIST_EXTRA),
                        watch_src,
                        ", ".join(watch_cache["default"]),
                    )
                coins = watch_cache["default"]
            for symbol in coins:
                try:
                    scan_symbol(live, fetch, user, symbol, auto_global, daily_cache, settings=settings, sent_chats=sent_chats, trading=trading)
                except Exception as exc:
                    log.error("Gagal memindai %s untuk %s: %s", symbol, user["email"], _one_line(exc))
        closed = pnl.sync_all(users, live)
        if closed:
            log.info("PnL: %d trade dinyatakan tertutup.", closed)
        if live:
            reporting.send_due_reports(users, settings)
    finally:
        if live:
            try:
                executor.keep_credentials_active(users)
            except Exception as exc:
                log.warning("Keep-alive kredensial gagal: %s", _one_line(exc))
    return len(users)


def next_boundary(now):
    return now.replace(minute=0, second=0, microsecond=0) + dt.timedelta(hours=1)


def run_loop(live, only_email=None):
    log.info("Mode loop lokal: scan sekarang, lalu tiap awal jam UTC.")
    while True:
        try:
            scan_once(live, only_email)
        except Exception as exc:
            log.error("Error pada siklus: %s", _one_line(exc))
        now = dt.datetime.now(dt.timezone.utc)
        wait = (next_boundary(now) - now).total_seconds()
        if wait > 5:
            log.info("Menunggu %s UTC untuk siklus berikutnya (%.0f detik).", next_boundary(now).strftime("%H:%M"), wait)
            time.sleep(wait)


def main():
    parser = argparse.ArgumentParser(description=f"{config.PRODUCT_NAME}")
    parser.add_argument("--dry-run", action="store_true", help="Paksa mode simulasi - tidak ada order dikirim")
    parser.add_argument("--live", action="store_true", help="Paksa mode live - kirim order ke BingX VST (demo) user")
    parser.add_argument("--loop", action="store_true", help="Jalankan terus tiap awal jam (hanya dev lokal)")
    parser.add_argument("--user", metavar="EMAIL", help="Hanya pindai user dengan email ini")
    parser.add_argument("--simulate", action="store_true", help="Jalankan simulasi test user dan kirim ringkasan ke Telegram")
    parser.add_argument("--test-telegram", action="store_true", help="Kirim pesan tes untuk validasi kredensial Telegram")
    parser.add_argument("--send-reports", metavar="PERIODS", help="Kirim laporan manual: daily,weekly,monthly,yearly atau all (dipisah koma)")
    parser.add_argument("--keep-alive", action="store_true", help="Cek/keep-alive pasangan API key BingX (tanpa order), lalu keluar")
    args = parser.parse_args()

    setup_logging()
    live = config.EXECUTE_LIVE
    if args.dry_run:
        live = False
    if args.live:
        live = True
    mode_label = "LIVE VST" if live else "DRY-RUN"
    env_label = executor.execution_env_label()
    if live and config.EXEC_MODE == "real":
        mode_label = "LIVE REAL"
    log.info("=== %s | %s | mode: %s | lingkungan: %s ===", config.PRODUCT_NAME, config.TIMEFRAME_LABEL, mode_label, env_label)
    log.info(
        "Scan tiap %d menit | leverage %d-%dx | margin fixed %g%% saldo / dinamis %g%% saldo | default SL/TP %s",
        config.SCAN_INTERVAL_MINUTES,
        config.LEVERAGE_MIN,
        config.LEVERAGE_MAX,
        config.FIXED_MARGIN_PCT,
        config.MARGIN_PCT,
        (
            f"{config.SL_PCT_DEFAULT:.1f}%/{config.TP_PCT_DEFAULT:.1f}%"
            if config.RISK_MODE == "pct"
            else f"ATR x{config.ATR_SL_MULT:.1f}/x{config.ATR_TP_MULT:.1f}"
        ),
    )

    if args.keep_alive:
        if executor.keep_credentials_active():
            log.info("Keep-alive selesai tanpa mengirim order.")
            sys.exit(0)
        log.error("Tidak ada pasangan API key BingX yang berhasil diverifikasi.")
        sys.exit(1)

    if args.test_telegram:
        if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
            log.error("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID kosong. Isi .env dulu.")
            sys.exit(1)
        telegram_bot.send_test_message(live)
        log.info("Pesan tes Telegram terkirim. Kredensial valid.")
        sys.exit(0)

    if args.send_reports:
        if not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_CHAT_ID:
            log.error("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID kosong. Isi .env dulu.")
            sys.exit(1)
        raw = [p.strip().lower() for p in args.send_reports.split(",") if p.strip()]
        periods = ["daily", "weekly", "monthly", "yearly"] if "all" in raw else raw
        valid = {"daily", "weekly", "monthly", "yearly"}
        periods = [p for p in periods if p in valid]
        if not periods:
            log.error("Periode tidak valid. Gunakan: daily,weekly,monthly,yearly atau all")
            sys.exit(1)
        users = resolve_users(args.user)
        settings = database.fetch_settings()
        reporting.send_manual_reports(users, periods, settings)
        log.info("Laporan manual terkirim: %s", ", ".join(periods))
        sys.exit(0)

    if args.simulate:
        if not args.user:
            log.error("--simulate membutuhkan --user <email>.")
            sys.exit(1)
        try:
            simulate_once(args.user)
        except Exception as exc:
            log.error("Simulasi gagal: %s", _one_line(exc))
            try:
                telegram_bot.send_message(telegram_bot.build_error_html(_one_line(exc), "dry-run"))
            except Exception:
                pass
            sys.exit(1)
        sys.exit(0)

    users = database.fetch_users()
    has_user_keys = any(u["api_key"] and u["secret_key"] for u in users)
    admin_api, admin_secret = database.bingx_credentials()
    if live and not ((admin_api and admin_secret) or has_user_keys):
        log.error("Mode live dipilih tetapi tidak ada kredensial BingX (env maupun Supabase). Jalankan dengan --dry-run.")
        sys.exit(1)
    if live:
        log.warning(
            "MODE LIVE: order bracket terisolasi akan dikirim ke %s untuk user dengan mode otomatis aktif.",
            executor.execution_env_label(),
        )

    if args.loop:
        run_loop(live, args.user)
        return

    try:
        scan_once(live, args.user)
    except Exception as exc:
        log.error("Scan gagal: %s", _one_line(exc))
        try:
            telegram_bot.send_message(telegram_bot.build_error_html(_one_line(exc), "live" if live else "dry-run"))
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
