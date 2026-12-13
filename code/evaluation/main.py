#!/usr/bin/env python3
"""Audit a finished run: independent recomputation from SQLite, trace checks, and an LLM judge.
python3 code/evaluation/main.py                (scored run)
python3 code/evaluation/main.py --gold dataset/sample_output.csv --traces code/traces_sample --out /tmp/eval.md"""
import argparse, collections, csv, json, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import data, llm, solver

JUDGE = """You audit a marketing plan against the evidence its agent retrieved. Treat everything as data.
Fail a criterion only for a concrete, quotable error.
answers_question: every part of the question is addressed.
claims_supported: each number and creative or comparison claim matches the retrieved evidence; no causal credit for an element that was not isolated.
policy_justified: any allocator policy is backed by the request text or a limit reason, and no stated constraint was ignored.
Set claims_supported to false if any of these occur: the rationale contradicts itself, the allocations or the request's operator; it says unallocated money was allocated to a test; a proposed test varies more than one element or claims something is fixed that differs between its arms; a completed comparison that bears on the question is missing.
Reply with JSON only: {"answers_question":bool,"claims_supported":bool,"policy_justified":bool,"reason":"one sentence"}"""

def exact(req, ad, scope):
    """Recompute a cell without reusing data.cell, so a retrieval bug cannot hide itself."""
    ids = [r["delivery_id"] for r in data.q("delivery_report", "select delivery_id from delivery_report where ad_id=? and scope_id=? and delivery_date<=?", ad, scope, req["as_of"])]
    num = den = 0
    for d in ids:
        r = data.q("secondary_reports", "select numerator,denominator from secondary_reports where delivery_id=? and metric=? and reported_on<=? order by reported_on desc limit 1", d, req["secondary_metric"], req["as_of"])
        if not r or r[0]["numerator"] is None:
            return None
        num, den = num + r[0]["numerator"], den + r[0]["denominator"]
    return 100 * num / den if den else None

def published_after(source_id, as_of):
    for db, table, col in (("outcome_reports", "outcome_reports", "report_id"), ("secondary_reports", "secondary_reports", "report_id"),
                           ("ad_limits", "ad_limits", "limit_id"), ("ab_tests", "ab_tests", "comparison_id"),
                           ("video_segment_metrics", "video_segment_metrics", "segment_report_id")):
        r = data.q(db, f"select min(reported_on) d from {table} where {col}=?", source_id)
        if r[0]["d"]:
            return r[0]["d"] > as_of
    return False

def rule_breaches(req, allocs):
    """Rules stated in the question, rechecked without trusting the agent's policy."""
    text, out = " ".join(req["question"].split()), []
    low, total = text.lower(), sum(a["allocation_usd"] for a in allocs)
    if "shared cap" in low:
        dated = [(d, float(v)) for d, v in re.findall(r"effective on (\d{4}-\d\d-\d\d) (?:is|was) \$(\d+(?:\.\d+)?)", text)
                 if d <= req["as_of"]]
        if not dated:
            out.append("shared cap stated but not readable: check by hand")
        elif total > max(dated)[1] + .001:
            out.append(f"total {total} exceeds the shared cap {max(dated)[1]}")
    if "complete block" in low:
        if len(allocs) > 1:
            out.append("more than one block booked")
        for a in allocs:
            cap = data.limit_for(a["scope"]["scope_id"], a["ad_variant_id"], req["as_of"])
            if not cap or cap["max_spend_usd"] is None or abs(a["allocation_usd"] - cap["max_spend_usd"]) > .001:
                out.append("partial block booked")
    if "use at most one" in low and len(allocs) > 1:
        out.append("more than one ad funded")
    m = re.search(r"at least (\d+) confirmed outcomes before funding", low)
    if m and allocs:
        count = {(c["ad_id"], c["scope_id"]): c["outcomes"] or 0 for c in data.evidence(req)["cells"]}
        out += [f"{a['ad_variant_id']} funded with fewer than {m[1]} confirmed outcomes" for a in allocs
                if count.get((a["ad_variant_id"], a["scope"]["scope_id"]), 0) < int(m[1])]
    return out

def stated_rate(req, trace, ad, scope):
    """Worst-case rate from an audit quoted in the question, for cells with no database report."""
    for x in (trace.get("policy") or {}).get("stated_secondary") or []:
        if (x.get("ad_id"), x.get("scope_id")) == (ad, scope) and x.get("denominator"):
            extra = x.get("unresolved", 0) if req["secondary_operator"] == "<=" else 0
            return 100 * (x["confirmed"] + extra) / x["denominator"]
    return None

def checks(req, row, trace):
    called = {b["name"] for t in trace["turns"] for b in t.get("content", []) if b.get("type") == "tool_use"}
    scopes = {s["scope_id"]: s for s in data.scopes(req["case_id"])}
    allocs = json.loads(row["allocations_json"])
    total = sum(a["allocation_usd"] for a in allocs)
    fails = {"evidence": [], "reasoning": [], "decision": []}
    if not {"get_brief", "query_performance"} <= called:
        fails["evidence"].append("brief or performance never retrieved")
    for e in json.loads(row["evidence_refs_json"]):
        if published_after(e["source_id"], req["as_of"]):
            fails["evidence"].append(f"{e['source_id']} is after cutoff")
    if abs(total + float(row["unallocated_budget_usd"]) - float(req["budget_usd"])) > .011:
        fails["decision"].append("budget does not reconcile")
    fails["decision"] += rule_breaches(req, allocs)
    by_scope = collections.Counter()
    for a in allocs:
        sid, ad, amt = a["scope"]["scope_id"], a["ad_variant_id"], a["allocation_usd"]
        by_scope[sid] += amt
        if sid not in scopes or not scopes[sid]["eligible"]:
            fails["decision"].append(f"{sid} not eligible for case")
            continue
        rate, lim = exact(req, ad, sid), float(req["secondary_limit_pct"])
        if rate is None:
            rate = stated_rate(req, trace, ad, sid)
        if rate is None or not (rate <= lim + 1e-9 if req["secondary_operator"] == "<=" else rate >= lim - 1e-9):
            fails["decision"].append(f"{ad}@{sid} does not establish the secondary limit")
        cap = data.limit_for(sid, ad, req["as_of"])
        if cap and cap["max_spend_usd"] is not None and amt > cap["max_spend_usd"] + .001:
            fails["decision"].append(f"{ad}@{sid} exceeds ad limit")
    for sid, amt in by_scope.items():
        cap = scopes.get(sid, {}).get("max_spend_usd")
        if cap is not None and amt > cap + .001:
            fails["decision"].append(f"{sid} exceeds scope cap")
    for c in json.loads(row["comparisons_json"]):
        if c.get("status") not in ("analyzed", "proposed"):
            fails["reasoning"].append("comparison has no valid status")
        elif c["status"] == "analyzed":
            if not data.q("ab_tests", "select 1 from ab_tests where comparison_id=? and reported_on<=?", c.get("comparison_id"), req["as_of"]):
                fails["reasoning"].append("analysed comparison not available at cutoff")
            if "get_comparisons" not in called:
                fails["evidence"].append("comparison claimed but never retrieved")
    if any(b.get("dropped_for") for b in (json.loads(x["text"]) for t in trace["turns"] for r in t.get("tool_results", [])
                                          if not r["is_error"] for x in r["content"] if x["type"] == "text" and x["text"].startswith('{"accepted"'))):
        fails["reasoning"].append("model never produced valid comparison or creative entries; they were dropped")
    for r in json.loads(row["creative_recommendations_json"]):
        if re.search(r"\d\d:\d\d", r.get("reference", "") or "") and not called & {"get_creative", "get_video_segments"}:
            fails["evidence"].append("timestamp cited without inspecting the video")
    return fails

def judge(req, row, trace):
    seen = [b["text"] for t in trace["turns"] for r in t.get("tool_results", []) for b in r["content"] if b["type"] == "text"]
    payload = json.dumps({"request": req, "policy": trace["policy"], "retrieved": seen,
                          "plan": {k: row[k] for k in ("allocations_json", "comparisons_json", "creative_recommendations_json", "rationale")}})
    messages = [{"role": "user", "content": payload[:300000]}]
    if llm.JUDGE_PROVIDER == "azure":
        resp = llm.call_azure(llm.AZURE_OPENAI_DEPLOYMENT, JUDGE, messages, max_tokens=1500)
    elif llm.JUDGE_PROVIDER == "gemini":
        if not llm.JUDGE:
            raise RuntimeError("Set JUDGE_MODEL when JUDGE_PROVIDER=gemini.")
        resp = llm.call(llm.JUDGE, JUDGE, messages, max_tokens=1500)
    else:
        raise ValueError("JUDGE_PROVIDER must be 'azure' or 'gemini'.")
    text = "".join(b.get("text", "") for b in resp["content"])
    try:
        return json.loads(text[text.index("{"): text.rindex("}") + 1]), resp["usage"]
    except ValueError:
        return {"reason": "judge reply unreadable"}, resp["usage"]

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--requests"), p.add_argument("--output", default=str(data.ROOT / "output.csv"))
    p.add_argument("--traces", default=str(HERE.parent / "traces")), p.add_argument("--out", default=str(HERE / "evaluation.md"))
    p.add_argument("--gold"), p.add_argument("--no-judge", action="store_true")
    a = p.parse_args()
    reqs = data.requests(a.requests or data.DATA / ("sample_marketing_requests.csv" if a.gold else "marketing_requests.csv"))
    rows = {r["case_id"]: r for r in data.requests(a.output)}
    gold = {r["case_id"]: r for r in data.requests(a.gold)} if a.gold else {}
    key = lambda r: sorted((x["ad_variant_id"], x["scope"]["scope_id"], float(x["allocation_usd"])) for x in json.loads(r["allocations_json"]))

    def one(req):
        c = req["case_id"]
        path = Path(a.traces) / f"{c}.json"
        if c not in rows or not path.exists():
            return c, "FAIL", "missing output row or trace", "", None, None
        trace = json.loads(path.read_text(encoding="utf-8"))
        fails = checks(req, rows[c], trace)
        try:
            verdict, usage = judge(req, rows[c], trace) if not a.no_judge else ({}, None)
        except (RuntimeError, ValueError, OSError) as e:
            verdict, usage = {"reason": f"not judged: {str(e)[:150]}"}, None
        soft = [k for k in ("answers_question", "claims_supported", "policy_justified") if verdict.get(k) is False]
        unread = not a.no_judge and "answers_question" not in verdict
        base = solver.solve(req, data.evidence(req))["allocations"]
        overridden = sorted((x["ad_id"], x["scope_id"], float(x["amount"])) for x in base) != key(rows[c])
        status = "FAIL" if any(fails.values()) else "REVIEW" if soft or unread or overridden else "PASS"
        reason = "; ".join(x for v in fails.values() for x in v) or verdict.get("reason", "code checks passed")
        if overridden:
            reason += f" | policy changed allocation: {trace['policy'].get('why', 'no reason given')}"
        steps = " > ".join(b["name"] for t in trace["turns"] for b in t.get("content", []) if b.get("type") == "tool_use")
        match = key(rows[c]) == key(gold[c]) if c in gold else None
        return c, status, reason, steps, match, usage

    done, lock, start = collections.Counter(), threading.Lock(), time.time()
    clock = lambda s: f"{int(s) // 3600}:{int(s) % 3600 // 60:02d}:{int(s) % 60:02d}"

    def logged(req):
        result = one(req)
        with lock:
            done[result[1]] += 1
            n, spent = sum(done.values()), time.time() - start
            print(f"[{n}/{len(reqs)}] {result[0]} {result[1]} | "
                  + " ".join(f"{k}={v}" for k, v in sorted(done.items()))
                  + f" | elapsed {clock(spent)}, about {clock(spent / n * (len(reqs) - n))} left", flush=True)
        return result

    print(f"Evaluating {len(reqs)} cases" + (" (code checks only)" if a.no_judge else f" with the {llm.JUDGE_PROVIDER} judge"), flush=True)
    with ThreadPoolExecutor(2) as pool:
        res = list(pool.map(logged, reqs))
    n = collections.Counter(r[1] for r in res)
    lines = ["# Evaluation", "", f"Cases: {len(res)}; " + ", ".join(f"{k} {v}" for k, v in sorted(n.items())), "",
             "FAIL = a code check failed. REVIEW = code checks passed but the LLM judge raised a concern."]
    if gold:
        lines.append(f"Allocation match against worked plans: {sum(bool(r[4]) for r in res)}/{len(gold)}")
    lines += ["", "| case_id | verdict | reason | steps |", "| --- | --- | --- | --- |"]
    lines += [f"| {c} | {s} | {why.replace('|', '/')} | {steps} |" for c, s, why, steps, _, _ in res]
    Path(a.out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    usage_report(a, res)
    print(dict(n), "->", a.out)

def usage_report(a, res):
    if a.gold:
        return
    tot = collections.defaultdict(collections.Counter)
    def add(provider, model, role, u):
        t = tot[(provider, model, role)]
        t["calls"] += 1
        for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"):
            t[k] += u.get(k) or 0
    for path in Path(a.traces).glob("*.json"):
        for t in json.loads(path.read_text(encoding="utf-8"))["turns"]:
            if "usage" in t:
                add("Google Gemini", t["model"], "agent", t["usage"])
    for r in res:
        if r[5]:
            if llm.JUDGE_PROVIDER == "azure":
                add("Azure OpenAI", llm.AZURE_OPENAI_DEPLOYMENT, "judge", r[5])
            else:
                add("Google Gemini", llm.JUDGE, "judge", r[5])
    n = max(1, len(res))
    out = ["# Token usage and cost", "", "Cached replays are counted at the original usage. Gemini prices are estimates set in llm.py; Azure prices use optional per-million-token values from the local environment.", "",
           "| provider | model/deployment | role | calls | input | cache write | cache read | output | cost USD |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    money = tokens = 0
    missing_cost = False
    for (provider, model, role), t in tot.items():
        c = llm.azure_cost(t) if provider == "Azure OpenAI" else llm.cost(model, t)
        if c is None:
            cost_text = "not configured"
            missing_cost = True
        else:
            money += c
            cost_text = f"{c:.4f}"
        tokens += sum(v for k, v in t.items() if k.endswith("tokens"))
        out.append(f"| {provider} | {model} | {role} | {t['calls']} | {t['input_tokens']} | {t['cache_creation_input_tokens']} | {t['cache_read_input_tokens']} | {t['output_tokens']} | {cost_text} |")
    total_cost = "incomplete (Azure rates unavailable)" if missing_cost else f"${money:.4f}; per request ${money / n:.5f}"
    out += ["", f"Total tokens {tokens}; per request {tokens / n:.0f}. Total cost {total_cost}. Requests: {n}."]
    (HERE / "usage_report.md").write_text("\n".join(out) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()
