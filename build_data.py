#!/usr/bin/env python3
"""Assemble the public paper-trading dashboard from read-only sources."""

import csv
import json
import math
import os
import re
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")
OUTPUT = Path(__file__).resolve().parent / "data" / "dashboard.json"
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[{}\[\],:]|[^\s{}\[\],:"]+')
PRIVATE = re.compile(
    r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b"
    r"|\b(?:[A-Z][A-Z0-9]*-)+\d{4}(?:-\d+)+(?:-[A-Z0-9]+)*\b"
    r"|\b(?:token|api[_ -]?key|authorization)\s*[:=]\s*(?:Bearer\s+)?[^\s,，；）]+",
    re.IGNORECASE,
)
AMD_ID = re.compile(r"AMD-\d{4}-\d{2}-\d{2}-\d{3}", re.IGNORECASE)


def public(value):
    if isinstance(value, str):
        return PRIVATE.sub(lambda match: match[0] if AMD_ID.fullmatch(match[0])
                           else "〔識別資訊省略〕", value)
    if isinstance(value, list):
        return [public(item) for item in value]
    if isinstance(value, dict):
        return {key: public(item) for key, item in value.items()}
    return value


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path else {}


def read_rows(path, csv_format=False):
    try:
        with path.open(encoding="utf-8", newline="") as file:
            if csv_format:
                return list(csv.DictReader(file))
            return [json.loads(line) for line in file if line.strip()]
    except FileNotFoundError:
        return None


def scorecard_fields(path):
    """Decode only the selected top-level values and skip other JSON tokens."""
    if path is None:
        return {}
    source = path.read_text(encoding="utf-8")
    tokens = iter(TOKEN.finditer(source))
    next(tokens)  # Opening object
    result = {}
    for key in tokens:
        if key.group() == "}":
            break
        next(tokens)  # Colon
        first = last = next(tokens)
        if first.group() in ("[", "{"):
            depth = 1
            while depth:
                last = next(tokens)
                depth += (last.group() in ("[", "{")) - (last.group() in ("]", "}"))
        name = json.loads(key.group())
        if name in {"nav_vs_taiex", "today", "opportunity_cost", "as_of"}:
            result[name] = json.loads(source[first.start():last.end()])
        if next(tokens).group() == "}":
            break
    return result


def dated(root, directory, pattern):
    matches = []
    for path in (root / directory).iterdir() if (root / directory).is_dir() else ():
        match = re.fullmatch(pattern, path.name)
        if match and path.is_file():
            day, *revision = match.groups()
            matches.append((day, int((revision or [None])[0] or 0), path))
    return [(day, path) for day, _, path in sorted(matches)]


def latest(files):
    return files[-1][1] if files else None


def field(row, *keys):
    for key in keys:
        value = row.get(key)
        if value is not None and value != "":
            return value
    return None


def number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
        if result.is_finite():
            converted = int(result) if result == result.to_integral_value() else float(result)
            return converted if math.isfinite(converted) else None
    except (ArithmeticError, ValueError):
        pass
    return None


def difference(a, b):
    if a is not None and b is not None:
        return number(Decimal(str(a)) - Decimal(str(b)))
    return None


def taipei(value, *, utc=False, seconds=False):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo("UTC") if utc else TAIPEI)
    return parsed.astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M:%S" if seconds else "%Y-%m-%d %H:%M")


def time_from(row, local, utc, *, seconds=False):
    return taipei(row.get(local), seconds=seconds) or taipei(row.get(utc), utc=True, seconds=seconds)


def status(count, halted):
    if halted is True:
        return "暫停"
    if count is not None and count > 0:
        return "持倉中"
    return "空手" if count == 0 and halted is False else None


def count(rows):
    return len(rows) if rows is not None else None


def direction(side):
    return {"long": "多", "short": "空", "buy": "買", "sell": "賣",
            "買": "買", "賣": "賣", "多": "多", "空": "空"}.get(str(side).lower())


def position(row):
    return {
        "symbol": field(row, "symbol", "coin"),
        "side": direction(row.get("side")),
        "qty": number(field(row, "qty", "shares")),
        "cost": number(field(row, "cost", "entry")),
        "price": number(field(row, "price", "current_price")),
        "unrealized": number(field(row, "unrealized_usd", "unrealized_twd", "unrealized")),
        "stop": number(field(row, "stop_next", "stop")),
        "take": number(field(row, "take", "target")),
    }


def prelim_decision(root, cycle):
    prelim = (cycle.get("received_post_close") or {}).get("prelim") or {}
    path_name = prelim.get("path")
    if not path_name or not re.fullmatch(r"decisions/PRELIM-TW-PAPER-\d{4}-\d{2}-\d{2}-v1\.md", path_name):
        return None
    path = root / path_name
    try:
        source = path.read_text(encoding="utf-8") if path.resolve().is_relative_to(root.resolve()) else ""
    except FileNotFoundError:
        source = ""
    date = re.search(r"對象交易日[：:]\s*(\d{4}-\d{2}-\d{2})", source)
    conclusion = re.search(r"^## 結論[^\n]*\n+([^\n#]+)", source, re.M)
    reason = conclusion[1].strip() if conclusion else None
    actions = " ".join(str(value) for key, value in prelim.items() if key.startswith("lean_"))
    action = re.search(r"\b(?:HOLD|BUY)\b", actions or (reason or ""))
    return {"date": date[1] if date else None, "action": action[0] if action else None,
            "reason": reason, "formal": False}


def tw_gate(review, cycle):
    orders = (review.get("gate_checks") or {}).get("order_gates")
    observations = review.get("observations") or []
    gaps = (cycle.get("received") or {}).get("gaps") or []
    orders_text = json.dumps(orders, ensure_ascii=False) if not isinstance(orders, str) else orders
    engine = next((line for line in observations if "成交引擎" in line), None)
    anchor = any("FREEZE_ANCHOR_SOURCE=None" in line for line in gaps)
    if "fail-closed" in orders_text.lower():
        details = [orders if isinstance(orders, str) else None, engine, "等待公開錨點可取回" if anchor else None]
        return {"blocked": True, "label": "BUY 閘門 fail-closed",
                "detail": "。".join(item.rstrip("。") for item in details if item) or None}
    return {"blocked": None, "label": None, "detail": orders if isinstance(orders, str) else engine}


def tw_fill(event):
    payload = event.get("payload") or {}
    row = {**event, **payload}
    side = direction(row.get("side"))
    realized = number(field(row, "realized_twd", "realized_pnl_twd", "realized"))
    return {
        "time_taipei": time_from(row, "fill_time_taipei", "fill_time_utc", seconds=True)
        or time_from(row, "recorded_at_taipei", "recorded_at_utc", seconds=True),
        "symbol": row.get("symbol"), "side": side if side in {"買", "賣"} else None,
        "price": number(field(row, "price_twd", "fill_price", "price")),
        "realized": realized, "realized_unit": "TWD" if realized is not None else None, "kind": None,
    }


def build_tw(root, cached=None):
    snapshot_path = latest(dated(root, "snapshots", r"(\d{4}-\d{2}-\d{2})(?:\.r(\d+))?\.json"))
    snapshot = read_json(snapshot_path)
    decision_files = dated(root, "decisions", r"TW-PAPER-(\d{4}-\d{2}-\d{2})-HEAD-001\.json")
    decision = {}
    decisions = [] if decision_files else None
    for day, path in decision_files:
        decision = read_json(path)
        decisions.append({"date": decision.get("target_session") or day, "action": decision.get("action"),
                          "reason": decision.get("thesis"), "formal": True})
    cycle_path = latest(dated(root, "cycles", r"TW-PAPER-(\d{4}-\d{2}-\d{2})-v1\.json"))
    cycle = read_json(cycle_path)
    prelim = prelim_decision(root, cycle)
    if prelim:
        decisions = (decisions or []) + [prelim]
    if decisions:
        decisions.sort(key=lambda row: (row["date"] or "", row["formal"]), reverse=True)
    review_path = latest(dated(root, "risk", r"TW-PAPER-(\d{4}-\d{2}-\d{2})-HEAD-001-review\.json"))
    structural_path = latest(dated(root, "eval", r"STRUCTURAL-EXCLUSION-(\d{4}-\d{2}-\d{2})\.json"))
    structural = read_json(structural_path).get("rows")
    candidates = decision.get("candidate_classification")
    verdicts = {(row.get("target_session"), row.get("symbol")): row.get("verdict") for row in structural or []}
    exclusion_day = decision.get("target_session") or (decision_files[-1][0] if decision_files else None)
    exclusions = None
    if candidates is not None or structural is not None:
        exclusions = [
            {"symbol": row.get("symbol"), "name": row.get("name"),
             "reason": field(row, "reason", "tradable_class", "verdict"),
             "verdict": verdicts.get((exclusion_day, row.get("symbol"))) if candidates is not None else row.get("verdict")}
            for row in (candidates if candidates is not None else structural)
            if row.get("verdict") or row.get("tradable_class") != "可買"
        ]
    nav_report = {}
    if cached is None:
        score_path = latest(dated(root, "eval", r"SCORECARD-(\d{4}-\d{2}-\d{2})\.json"))
        nav_report = scorecard_fields(score_path).get("nav_vs_taiex") or {}
    rows = nav_report.get("rows")
    ledger_path = root / "ledger/events.jsonl"
    ledger = read_rows(ledger_path)
    allocation = next((event["payload"].get("amount") for event in ledger or []
                       if event.get("kind") == "ALLOCATION" and (event.get("payload") or {}).get("currency") == "TWD"), None)
    holdings = snapshot.get("positions")
    snapshot_status = str(snapshot.get("status") or "").upper()
    halted = any(mark in snapshot_status for mark in ("PAUSED", "HALTED", "暫停")) if snapshot else None
    system = {
        "id": "tw", "name": "台股模擬部門", "currency": "TWD",
        "nav": number(snapshot.get("nav_twd")), "cash": number(snapshot.get("cash_twd")),
        "daily_pnl": number(snapshot.get("daily_pnl_twd")), "cumulative_pnl": number(snapshot.get("cumulative_pnl_twd")),
        "starting_nav": number(allocation), "position_count": count(holdings),
        "status": status(count(holdings), halted),
        "updated_at_taipei": taipei(snapshot.get("recorded_at_taipei")),
        "as_of_date": snapshot.get("as_of_date"),
        "max_drawdown_pct": nav_report.get("max_drawdown_nav_pct"),
        "today_fills_count": number(snapshot.get("fills")), "gate": tw_gate(read_json(review_path), cycle),
        "positions": [position(row) for row in holdings] if holdings is not None else None,
        "fills": [tw_fill(event) for event in ledger if event.get("kind") == "FILL"] if ledger is not None else None,
        "nav_series": [{"t": row.get("date"), "nav": number(row.get("nav_twd"))} for row in rows] if rows is not None else None,
        "decisions": decisions, "exclusions": exclusions,
    }
    benchmark = {
        "name": "加權指數", "base_date": nav_report.get("base_day"),
        "base_close": number(nav_report.get("taiex_base")),
        "series": [{"t": row.get("date"), "close": number(row.get("taiex_close"))} for row in rows] if rows is not None else None,
    }
    if cached is not None:
        previous = next(item for item in cached["systems"] if item["id"] == "tw")
        for key in ("max_drawdown_pct", "nav_series"):
            system[key] = previous.get(key)
        benchmark = cached["benchmark"]
    return system, benchmark


def crypto_fill(event):
    kind = event["type"]
    opening = kind == "OPEN"
    side = direction(event.get("side"))
    if side in {"多", "空"}:
        side = "買" if (side == "多") == opening else "賣"
    elif side in {"買", "賣"} and not opening:
        side = "賣" if side == "買" else "買"
    prefix = "entry" if opening else "exit"
    realized = unit = None
    if kind == "CLOSE":
        realized = number(field(event, "realized_pnl_usd", "realized_usd", "pnl_usd", "net_pnl_usd", "equity_impact_usd"))
        if realized is not None:
            unit = "USD"
        else:
            realized = number(field(event, "netR", "net_r"))
            unit = "R" if realized is not None else None
    return {
        "time_taipei": time_from(event, f"{prefix}_time_taipei", f"{prefix}_time_utc", seconds=True),
        "symbol": field(event, "coin", "symbol"),
        "side": side, "price": number(field(event, prefix, f"{prefix}_price", "price")),
        "realized": realized, "realized_unit": unit,
        "kind": {"OPEN": "開倉", "CLOSE": "平倉", "PARTIAL": "部分平倉"}[kind],
    }


def crypto_gate(state, scan):
    errors = field(scan, "data_errors", "error")
    if not errors:
        errors = scan.get("error")
    detail = errors if isinstance(errors, str) else json.dumps(errors, ensure_ascii=False) if errors else None
    if state.get("halted") is True:
        halt = state.get("halt")
        if isinstance(halt, dict):
            halt = halt.get("reason")
        return {"blocked": True, "label": "停止開倉",
                "detail": halt if isinstance(halt, str) else json.dumps(halt, ensure_ascii=False) if halt else None}
    if scan.get("ok") is False or detail:
        return {"blocked": True, "label": "掃描發生錯誤", "detail": detail}
    if scan.get("ok") is True and state.get("halted") is False:
        label = "掃描正常，目前沒有卡關" if scan.get("has_new_event") is False else "掃描正常"
        return {"blocked": False, "label": label, "detail": None}
    return {"blocked": None, "label": None, "detail": None}


def equity_points(rows):
    points = {}
    for row in rows or []:
        timestamp = time_from(row, "bar_close_taipei", "bar_close_utc")
        if timestamp:
            points[timestamp] = number(row.get("equity"))
    return dict(sorted(points.items()))


def equity_series(points):
    series = []
    previous = None
    step = timedelta(hours=4)
    for timestamp, nav in points.items():
        current = datetime.fromisoformat(timestamp)
        if previous is not None:
            missing = previous + step
            while missing < current:
                series.append({"t": missing.strftime("%Y-%m-%d %H:%M"), "nav": None})
                missing += step
        series.append({"t": timestamp, "nav": nav})
        previous = current
    return series


def build_crypto(root, identifier, name):
    state_dir = root / "state"
    state_path = state_dir / "state.json"
    config_path = root / "frozen_config.json"
    state = read_json(state_path if state_path.is_file() else None)
    config = read_json(config_path if config_path.is_file() else None)
    equity = read_rows(state_dir / "equity.csv", csv_format=True)
    ledger = read_rows(state_dir / "ledger.csv", csv_format=True)
    events = read_rows(state_dir / "events.jsonl")
    scans = read_rows(state_dir / "scan_runs.jsonl")
    scan = scans[-1] if scans else {}

    points = equity_points(equity)
    last_bar = time_from(state, "last_bar_close_taipei", "last_bar_close_utc") or next(reversed(points), None)
    day = last_bar[:10] if last_bar else None
    daily = {timestamp[:10]: nav for timestamp, nav in points.items()}
    prior_day = max((date for date in daily if day and date < day), default=None)
    capital = number((config.get("account") or {}).get("virtual_capital_usd"))
    nav = number(state.get("equity"))
    open_rows = state.get("open_positions")

    unfilled = {row["trade_id"] for row in ledger or []
                if row.get("trade_id") and str(row.get("taken")).lower() == "false"}
    open_ledger = {
        row["trade_id"]: row for row in ledger or []
        if row.get("trade_id") and str(row.get("taken")).lower() == "true"
        and (str(row.get("status")).lower() == "open" or not field(row, "t_out", "exit_time_utc"))
    }
    opens = {event["trade_id"]: event for event in events or [] if event.get("trade_id") and event.get("type") == "OPEN"}
    holdings = None
    if open_rows is not None:
        holdings = []
        for row in open_rows:
            trade_id = row.get("trade_id")
            event = opens.get(trade_id, {})
            merged = {**event, **open_ledger.get(trade_id, {}), **{k: v for k, v in row.items() if v is not None}}
            holding = position(merged)
            if not holding["symbol"] and isinstance(trade_id, str) and len(trade_id.split("|")) in (2, 3):
                holding["symbol"] = trade_id.split("|")[-2]
            holding["qty"] = None
            holding["risk_pct"] = number(field(merged, "risk_pct"))
            if identifier == "v2":
                holding.update(price=None, unrealized=None, take=None)
            holdings.append(holding)
    fills = None
    if events is not None:
        fills = [
            crypto_fill(event) for event in events
            if event.get("type") in {"OPEN", "CLOSE", "PARTIAL"} and event.get("trade_id") not in unfilled
        ]
    today_count = None
    if day and fills is not None:
        timestamps = [fill["time_taipei"] for fill in fills]
        if all(timestamps):
            today_count = sum(timestamp[:10] == day for timestamp in timestamps)
    return {
        "id": identifier, "name": name, "formal_name": state.get("strategy"), "currency": "USD",
        "nav": nav, "starting_nav": capital, "position_count": count(open_rows),
        "daily_pnl": difference(daily.get(day), daily.get(prior_day)), "cumulative_pnl": difference(nav, capital),
        "status": status(count(open_rows), state.get("halted")), "as_of_date": day,
        "updated_at_taipei": taipei(scan.get("run_at_taipei")) or taipei(state.get("updated_at_utc"), utc=True),
        "drawdown_pct": number(state.get("drawdown_pct")), "max_drawdown_pct": number(state.get("max_drawdown_pct")),
        "today_fills_count": today_count, "gate": crypto_gate(state, scan), "positions": holdings, "fills": fills,
        "nav_series": equity_series(points) if equity is not None else None,
    }


def main():
    tw_root = Path(os.environ.get("TW_PAPER_ROOT", "/workspace/tw-paper-dept"))
    s2_root = Path(os.environ.get("S2_PAPER_ROOT", "/workspace/crypto-dept/forward-test"))
    v2_root = Path(os.environ.get("V2_PAPER_ROOT", "/workspace/crypto-dept/forward-test-v2"))
    cached = read_json(OUTPUT) if os.environ.get("REUSE_SCORECARD") == "1" else None
    tw, benchmark = build_tw(tw_root, cached)
    dashboard = {
        "generated_at_taipei": datetime.now(TAIPEI).strftime("%Y-%m-%d %H:%M"),
        "timezone": "Asia/Taipei", "disclaimer": "模擬盤，非真實資金",
        "systems": [tw, build_crypto(s2_root, "s2", "動能壓縮破壞 S2.0"),
                    build_crypto(v2_root, "v2", "高頻組合 v2")],
        "benchmark": benchmark,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", dir=OUTPUT.parent, delete=False) as file:
            temporary = Path(file.name)
            json.dump(public(dashboard), file, ensure_ascii=False, indent=2, allow_nan=False)
            file.write("\n")
            os.fchmod(file.fileno(), 0o644)
        os.replace(temporary, OUTPUT)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
