"""Cutoff-aware retrieval. Every record returned here was published on or before as_of."""
import csv, sqlite3
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "dataset"

def q(db, sql, *args):
    con = sqlite3.connect(f"file:{DATA / (db + '.sqlite')}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(sql, args)]
    finally:
        con.close()

def requests(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

@lru_cache(None)
def ads():
    return {a["ad_id"]: a for a in q("ads", "select * from ads")}

def brief(campaign_id):
    for p in sorted((DATA / "campaign_briefs").glob("*.md")):
        text = p.read_text(encoding="utf-8")
        if f"`{campaign_id}`" in text:
            return text
    return ""

def latest(rows, key):
    """Newest snapshot per key."""
    out = {}
    for r in sorted(rows, key=lambda r: r["reported_on"]):
        out[key(r)] = r
    return out

def scopes(case_id):
    return q("case_scopes", "select * from case_scopes where case_id=? order by scope_id", case_id)

def limit_for(scope_id, ad_id, as_of):
    rows = q("ad_limits", "select * from ad_limits where scope_id=? and ad_id=? and reported_on<=? "
             "and effective_on<=? order by reported_on, effective_on, limit_id", scope_id, ad_id, as_of, as_of)
    return rows[-1] if rows else None

def delivery(d, req):
    as_of, did = req["as_of"], d["delivery_id"]
    outcomes = latest(q("outcome_reports", "select * from outcome_reports where delivery_id=? and reported_on<=?",
                        did, as_of), lambda r: r["event"])
    signed = latest(q("outcome_reports", "select * from outcome_reports where delivery_id=? and reported_on<=? "
                      "and measurement_definition like 'Signed%'", did, as_of), lambda r: r["event"])
    for event, row in signed.items():
        if (outcomes[event]["measurement_definition"] or "").startswith("Operational"):
            outcomes[event] = row
    seconds = latest(q("secondary_reports", "select * from secondary_reports where delivery_id=? and reported_on<=?",
                       did, as_of), lambda r: r["metric"])
    return {**d, "outcome": outcomes.get(req["success_event"]),
            "secondary": seconds.get(req["secondary_metric"]),
            "funnel": [r for r in outcomes.values() if r["stage"] == "funnel"],
            "segments": q("video_segment_metrics", "select * from video_segment_metrics where delivery_id=? "
                          "and reported_on<=? order by segment_start_ms", did, as_of)}

def cell(req, scope, ad_id, deliveries):
    """Pooled evidence for one ad in one scope."""
    spend = sum(d["spend_usd"] for d in deliveries)
    settled = [d for d in deliveries if d["outcome"] and d["outcome"]["count"] is not None]
    count = sum(d["outcome"]["count"] for d in settled) if settled else None
    settled_spend = sum(d["spend_usd"] for d in settled)
    cost = round(settled_spend / count, 2) if count else None
    pstatus = ("unavailable" if not count else "confirmed") if len(settled) == len(deliveries) else (
        "partial_window" if settled else "pending" if any(d["outcome"] for d in deliveries) else "unavailable")
    sec = [d["secondary"] for d in deliveries]
    ready = [s for s in sec if s and s["numerator"] is not None]
    num, den = sum(s["numerator"] for s in ready), sum(s["denominator"] for s in ready)
    rate = round(100 * num / den, 2) if den else None
    if len(ready) == len(sec) and den:
        sstatus = "confirmed"
    elif any(s and s["settles_on"] for s in sec):
        sstatus = "pending"
    else:
        sstatus = "partial_window" if ready and den else "unavailable"
    meets = None
    if sstatus == "confirmed":
        lim, raw = float(req["secondary_limit_pct"]), 100 * num / den
        meets = raw <= lim + 1e-9 if req["secondary_operator"] == "<=" else raw >= lim - 1e-9
    return {"ad_id": ad_id, "scope_id": scope["scope_id"], "spend_usd": spend, "outcomes": count,
            "cost_per_outcome": cost, "primary_status": pstatus, "secondary_num": num if den else None,
            "secondary_den": den or None, "secondary_pct": rate if sstatus != "pending" else None,
            "secondary_status": sstatus, "meets_limit": meets,
            "pending_until": sorted({s["settles_on"] for s in sec if s and s["settles_on"]}),
            "ad_limit": limit_for(scope["scope_id"], ad_id, req["as_of"]),
            "scope_cap": scope["max_spend_usd"], "eligible": bool(scope["eligible"]),
            "deliveries": [d["delivery_id"] for d in deliveries],
            "report_ids": [r["report_id"] for d in deliveries for r in (d["outcome"], d["secondary"]) if r]}

@lru_cache(None)
def _deliveries(scope_id, as_of):
    return q("delivery_report", "select * from delivery_report where scope_id=? and delivery_date<=? "
             "order by delivery_id", scope_id, as_of)

def evidence(req):
    sc, cells, raw = scopes(req["case_id"]), [], {}
    for s in sc:
        grouped = {}
        for d in _deliveries(s["scope_id"], req["as_of"]):
            full = delivery(d, req)
            raw[d["delivery_id"]] = full
            grouped.setdefault(d["ad_id"], []).append(full)
        cells += [cell(req, s, a, ds) for a, ds in sorted(grouped.items())]
    return {"scopes": sc, "cells": cells, "deliveries": raw}

def ab_tests(req, ev):
    ids = list(ev["deliveries"])
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    comps = q("ab_tests", f"select distinct comparison_id from ab_tests where delivery_id in ({marks}) "
              "and reported_on<=? order by 1", *ids, req["as_of"])
    out = []
    for c in comps:
        rows = q("ab_tests", "select * from ab_tests where comparison_id=? and reported_on<=? order by arm_id",
                 c["comparison_id"], req["as_of"])
        for r in rows:
            d = ev["deliveries"].get(r["delivery_id"])
            if d:
                r["ad_id"], r["scope_id"], r["spend_usd"] = d["ad_id"], d["scope_id"], d["spend_usd"]
                r["outcomes"] = (d["outcome"] or {}).get("count")
                r["secondary_counts"] = [(d["secondary"] or {}).get(k) for k in ("numerator", "denominator")]
        out.append({"comparison_id": c["comparison_id"], "rows": rows})
    return out
