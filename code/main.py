#!/usr/bin/env python3
"""python3 code/main.py  ->  output.csv (repo root) and code/traces/<case_id>.json"""
import argparse, csv, json, traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import agent, data

COLS = ["case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
        "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale"]

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--requests", default=str(data.DATA / "marketing_requests.csv"))
    p.add_argument("--out", default=str(data.ROOT / "output.csv"))
    p.add_argument("--traces", default=str(Path(__file__).parent / "traces"))
    p.add_argument("--limit", type=int)
    p.add_argument("--cases", help="comma-separated case_ids")
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    reqs = data.requests(a.requests)
    if a.cases:
        reqs = [r for r in reqs if r["case_id"] in a.cases.split(",")]
    reqs = reqs[: a.limit]
    traces = Path(a.traces)
    traces.mkdir(parents=True, exist_ok=True)

    def one(req):
        try:
            row, trace = agent.run(req)
            (traces / f"{req['case_id']}.json").write_text(json.dumps({**trace, "output": row}, ensure_ascii=False), encoding="utf-8")
            print("ok", req["case_id"], flush=True)
            return row
        except Exception:
            print("FAILED", req["case_id"], traceback.format_exc(limit=2), flush=True)

    with ThreadPoolExecutor(a.workers) as pool:
        rows = list(pool.map(one, reqs))
    failed = sum(r is None for r in rows)
    old = {}
    if a.cases and Path(a.out).exists():
        old = {r["case_id"]: r for r in data.requests(a.out)}
    elif failed:
        raise SystemExit(f"{failed} cases failed; rerun (finished calls are cached). {a.out} not written.")
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLS, lineterminator="\n")
        w.writeheader()
        new = {}
        for row in filter(None, rows):
            new[row["case_id"]] = {k: json.dumps(v, ensure_ascii=False, separators=(",", ":")) if k.endswith("_json") else v for k, v in row.items()}
        order = [r["case_id"] for r in data.requests(a.requests) if r["case_id"] in old or r["case_id"] in new]
        for case in order:
            w.writerow(new.get(case) or old[case])
    empty = [c for c, r in new.items() if r["allocations_json"] == "[]"]
    print(f"wrote {len(order)} rows to {a.out}: {len(new)} new, {failed} failed (old row kept). Nothing funded in: {empty}")

if __name__ == "__main__":
    main()
