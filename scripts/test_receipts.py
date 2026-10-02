"""領収書のページの対応づけを、原本と見比べて確かめた行（data/receipt-checks.json）と照合する。

使い方（リポジトリ直下で、parse.py --build のあとに）: python3 scripts/test_receipts.py
  合=確かめたページを指している / 推定=範囲で示していて、確かめたページがその中にある / 無=ページを示していない
  誤=別のページを指している（直すべきもの）
"""
import json
import os
import sys
from collections import Counter

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
checks = json.load(open(os.path.join(ROOT, "data", "receipt-checks.json"), encoding="utf-8"))
data, total, bad = {}, Counter(), []


def rows_of(y, name):
    if y not in data:
        data[y] = json.load(open(os.path.join(ROOT, "site", "data", f"seimu-{y}.json"), encoding="utf-8"))
    m = next(m for m in data[y]["members"] if m["name"] == name)
    return {str(e[6]): (e[10] if len(e) > 10 and e[10] else None) for e in m["entries"] if e[1] == 0}


for y, name, fi, page, nos in checks["is"]:
    rc = rows_of(y, name)
    for no in nos:
        r = rc.get(str(no))
        if not r:
            total["無"] += 1
        elif r[3] == 0:
            inside = r[0] == fi and r[1] <= page <= r[2]
            total["推定" if inside else "推定（範囲の外）"] += 1
        elif (r[0], r[1]) == (fi, page):
            total["合"] += 1
        else:
            total["誤"] += 1
            bad.append(f"{y} {name} No.{no}: 確かめたページ p.{page}（{fi}）→ いまの結果 p.{r[1]}（{r[0]}）")
for y, name, fi, page, nos in checks["not"]:
    rc = rows_of(y, name)
    for no in nos:
        r = rc.get(str(no))
        if r and r[3] != 0 and (r[0], r[1]) == (fi, page):
            total["誤"] += 1
            bad.append(f"{y} {name} No.{no}: p.{page} ではないと確かめたのに、p.{page} を指している")
        else:
            total["合（ちがうページを指していない）"] += 1
print(dict(total))
for b in bad:
    print("  誤:", b)
sys.exit(1 if bad else 0)
