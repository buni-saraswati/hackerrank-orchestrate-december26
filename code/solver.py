"""Deterministic allocator. The model chooses the policy; this module does every sum."""
import math

def value_of(req, policy, ad_id):
    v = (policy.get("value_per_outcome") or {}).get(ad_id)
    if v is None:
        v = float(req["outcome_value_usd"] or 0)
    return v - float(req["incentive_cost_usd"] or 0)

def with_stated(req, cells, stated):
    """Worst-case secondary rate from an audit quoted in the request. Never replaces a confirmed report."""
    by = {(x["ad_id"], x["scope_id"]): x for x in stated or []}
    out = []
    for c in cells:
        x = by.get((c["ad_id"], c["scope_id"]))
        if x and c["secondary_status"] != "confirmed" and x["denominator"] > 0:
            at_most = req["secondary_operator"] == "<="
            num = x["confirmed"] + (x.get("unresolved", 0) if at_most else 0)
            raw, lim = 100 * num / x["denominator"], float(req["secondary_limit_pct"])
            c = {**c, "secondary_pct": round(raw, 2), "secondary_status": "partial_window",
                 "meets_limit": raw <= lim + 1e-9 if at_most else raw >= lim - 1e-9}
        out.append(c)
    return out

def solve(req, ev, policy=None):
    policy = policy or {}
    budget = float(req["budget_usd"] or 0)
    remaining = max(0.0, budget - float(policy.get("reserve_usd") or 0))
    bad_s, bad_a = set(policy.get("excluded_scope_ids") or []), set(policy.get("excluded_ad_ids") or [])
    bad_pairs = {(p["ad_id"], p["scope_id"]) for p in policy.get("excluded_pairs") or []}
    if policy.get("total_cap_usd") is not None:
        remaining = min(remaining, float(policy["total_cap_usd"]))
    min_n = policy.get("min_outcomes") or 0
    cands, skipped = [], []
    for c in with_stated(req, ev["cells"], policy.get("stated_secondary")):
        a, s = c["ad_id"], c["scope_id"]
        why = ("scope not eligible" if not c["eligible"] else
               "excluded by request" if s in bad_s or a in bad_a or (a, s) in bad_pairs else
               "no settled outcomes" if not c["outcomes"] or c["primary_status"] != "confirmed" else
               f"fewer than {min_n} confirmed outcomes" if c["outcomes"] < min_n else
               f"secondary {c['secondary_status']}" if c["meets_limit"] is None else
               "fails secondary limit" if not c["meets_limit"] else None)
        score = None
        if not why:
            if req["objective"] == "net_value":
                score = -(c["outcomes"] * value_of(req, policy, a) - c["spend_usd"]) / c["spend_usd"]
                why = None if score < 0 else "no positive net value"
            elif req["objective"] == "max_confirmed_outcomes":
                score = c["spend_usd"] / c["outcomes"]
            else:
                score = c["cost_per_outcome"]
        if why:
            skipped.append({"ad_id": a, "scope_id": s, "reason": why})
        else:
            cands.append((score, -c["outcomes"], s, a, c))
    order = {(p["ad_id"], p["scope_id"]): i for i, p in enumerate(policy.get("priority_pairs") or [])}
    cands.sort(key=lambda x: (order.get((x[3], x[2]), len(order)), x[:4]))
    if policy.get("single_block"):
        # one indivisible booking: most projected outcomes, then lowest price
        blocks = []
        for _, _, s, a, c in cands:
            price = (c["ad_limit"] or {}).get("max_spend_usd")
            cap = c["scope_cap"] if c["scope_cap"] is not None else budget
            if price and price <= min(remaining, cap) + 1e-9:
                blocks.append((-math.floor(price * c["outcomes"] / c["spend_usd"]), price, s, a))
        allocs = [{"ad_id": a, "scope_id": s, "amount": p} for _, p, s, a in sorted(blocks)[:1]]
        return {"allocations": allocs, "unallocated": round(budget - sum(x["amount"] for x in allocs), 2),
                "skipped": skipped, "projected_outcomes": [{"ad_id": a, "scope_id": s, "price": p, "outcomes": -n}
                                                          for n, p, s, a in sorted(blocks)]}
    used, allocs = {}, []
    max_n = policy.get("max_bookings") or math.inf
    for _, _, s, a, c in cands:
        room = (c["scope_cap"] if c["scope_cap"] is not None else budget) - used.get(s, 0)
        lim = c["ad_limit"]
        if lim:
            if lim["max_spend_usd"] is not None:
                room = min(room, lim["max_spend_usd"])
            if lim["remaining_capacity"] is not None:
                room = min(room, lim["remaining_capacity"] * c["spend_usd"] / c["outcomes"])
        amt = math.floor(min(room, remaining) * 100) / 100
        if amt <= 0 or len(allocs) >= max_n:
            continue
        allocs.append({"ad_id": a, "scope_id": s, "amount": amt})
        used[s] = used.get(s, 0) + amt
        remaining -= amt
    return {"allocations": allocs, "unallocated": round(budget - sum(x["amount"] for x in allocs), 2),
            "skipped": skipped, "ranked": [{"ad_id": c[3], "scope_id": c[2]} for c in cands]}
