"""Validate the complete run matrix before summarizing."""
import json
import sys
from collections import defaultdict
from statistics import median

with open(sys.argv[1]) as stream:
    meta = json.loads(next(stream))
    rows = [json.loads(line) for line in stream]

levels = (1, 4) if meta["smoke"] else (1, 8, 32, 100)
matrix = [(c, w) for c in ("hot", "spread") for w in levels]
matrix.extend((c, levels[-1]) for c in ("overdraw", "replay", "reverse", "fx"))
expected = {(case, w, i+1) for case, w in matrix for i in range(meta["repeat"])}
seen = {(r["case"], r["workers"], r["round"]) for r in rows}
if seen != expected or len(rows) != len(expected) or not all(
    r["ok"] and all(r["checks"].values()) and
    r["attempts"] == sum(r["outcomes"].values()) == (8 if meta["smoke"] else 100)
    for r in rows
):
    raise SystemExit("FAIL: incomplete, duplicated or failed cases")
groups = defaultdict(list)
for row in rows:
    groups[row["case"], row["workers"]].append(row)
print("# PayPulse · PostgreSQL 實驗結果\n")
print(meta["utc"], "· Python", meta["python"], "· Django", meta["django"],
      "· PostgreSQL", meta["postgres"], "·", meta["platform"])
print("\n共", len(rows), "組通過，總嘗試", sum(r["attempts"] for r in rows),
      "筆，成功入帳", sum(r["outcomes"]["paid"] for r in rows), "筆。")
print("\n下表取各輪中位數。延遲涵蓋所有嘗試，包含預期拒絕。\n")
print("|場景|並行數|每輪入帳|嘗試/s|入帳/s|p50 ms|p95 ms|p99 ms|")
print("|---|---:|---:|---:|---:|---:|---:|---:|")
for (case, w), group in groups.items():
    values = [case, w, group[0]["outcomes"]["paid"]]
    values.extend(median(r[k] for r in group) for k in ("attempts_s", "commits_s"))
    values.extend(median(r["latency_ms"][k] for r in group) for k in ("50", "95", "99"))
    print("|" + "|".join(map(str, values)) + "|")
