"""領収書PDFのどのページに、会計帳簿の各行の領収書があるかを割り出す。

領収書の番号は手書き（丸囲みの数字など）で機械では読みにくい。そこで、
  1. 領収書PDFの各ページを OCR し、ページに出てくる数字（金額）を集める
  2. 会計帳簿の行を「領収書等No.」の順に並べ、金額が一致するページを
     「ページは後戻りしない」という条件で対応づける（動的計画法）
  3. 按分（8割計上など）した行は領収書の金額と一致しないので、「領収書の金額 × 割合」でも照合する
  4. それでも見つからなかった行は、前後の行のページの間にあるものとして範囲で示す
という方法を取る。

領収書の番号がはっきり書かれていて機械でも読める綴り（公明党など）では、番号そのものも手がかりにする。
その番号がPDFの中で3ページ以下にしか出てこないときだけ使い（「300」のように金額としてあちこちに出る数字は使わない）、
番号の順にページが並んでいることを確かめられた綴りに限る（label_order）。

OCR結果は data/<年度>/ocr-receipts/<ファイル名>.json（scripts/ocr.swift の出力）。無ければ何もしない。
"""
import json
import os
import re
import unicodedata


def page_numbers(page):
    """1ページに出てくる数字の集合（桁区切りを外した整数）。"""
    out = set()
    for it in page["items"]:
        t = unicodedata.normalize("NFKC", it["t"])
        t = re.sub(r"(?<=\d)\s*[,，.]\s*(?=\d{3}(?!\d))", "", t)  # 「4, 800」「4.800」→ 4800
        for m in re.finditer(r"\d+", t):
            if len(m.group()) <= 9:
                out.add(int(m.group()))
    return out


def weight(amount):
    # 小さい金額は、たまたま同じ数字がページにあることが多いので軽く扱う
    return 1.0 if amount >= 1000 else 0.6 if amount >= 100 else 0.3


# 按分でよく使われる割合。帳簿の金額 = 領収書の金額 × 割合（端数は切り捨て・四捨五入・切り上げのどれか）
COMMON_RATIOS = [0.5, 0.8, 0.9, 0.7, 0.6, 2 / 3, 1 / 3, 0.75, 0.25, 0.4, 0.3]


def stated_ratios(text):
    """帳簿の「内容」に書かれた按分の割合（8割、50%、3分の2、×0.9 など）を取り出す。"""
    t = unicodedata.normalize("NFKC", text or "")
    out = []
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*割", t):
        out.append(float(m.group(1)) / 10)
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%", t):
        out.append(float(m.group(1)) / 100)
    for m in re.finditer(r"(\d)\s*分の\s*(\d)", t):
        out.append(int(m.group(2)) / int(m.group(1)))
    for m in re.finditer(r"[x×X✕]\s*(0?\.\d+)", t):
        out.append(float(m.group(1)))
    return [r for r in out if 0.05 < r < 1]


def derived(numbers, ratios):
    """ページの数字に割合を掛けた金額の集合（按分後の金額の候補）。"""
    out = set()
    for n in numbers:
        if n < 100:
            continue
        for r in ratios:
            v = n * r
            out.update((int(v), int(v + 0.5), int(v) + (1 if v != int(v) else 0)))
    return out


def no_key(no):
    m = re.match(r"\d+", no or "")
    return int(m.group()) if m else None


LABEL_MAX_PAGES = 3   # 領収書の番号として使うのは、PDFの中でこのページ数以下にしか出てこない数字だけ
LABEL_WEIGHT = 0.8


def align(rows, pages, common, labels=None):
    """rows（領収書等No.の順）を、ページが後戻りしないように対応づける。戻り値 {rows内の位置: (ページ位置, 種類)}
    labels: {領収書の番号: そのページ位置の集合}。渡したときは、番号が書かれているページも手がかりにする。"""
    n, P = len(rows), len(pages)

    def score(i, p):
        """行 i がページ p にあるとみなせる強さ。
        (重み, 種類 1=金額一致 / 2=按分前の金額で一致 / 3=領収書の番号が書かれている)。0 なら一致なし"""
        amt, ratios = rows[i][2], rows[i][3]
        nums = pages[p][2]
        lab = LABEL_WEIGHT if labels and p in labels.get(rows[i][0], ()) else 0.0
        if amt in nums:
            return weight(amt) + lab, 1
        if amt >= 100 and ratios and amt in derived(nums, ratios):
            return 0.8 * weight(amt) + lab, 2  # 帳簿に書かれた割合で一致
        if amt >= 100 and amt in common[p]:
            return 0.45 * weight(amt) + lab, 2  # よくある割合で一致（偶然の一致もあり得るので軽く）
        return (lab, 3) if lab else (0.0, 0)

    sc = [[score(i, p) for p in range(P)] for i in range(n)]
    # dp[i][p]: 先頭 i 行を、ページ p まで使って対応づけたときの最大の重み
    dp = [[0.0] * (P + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        di, dprev, si = dp[i], dp[i - 1], sc[i - 1]
        for p in range(1, P + 1):
            best = di[p - 1] if di[p - 1] > dprev[p] else dprev[p]
            w = si[p - 1][0]
            if w and dprev[p] + w > best:
                best = dprev[p] + w  # 同じページに複数の領収書があってよい
            di[p] = best
    match = {}
    i, p = n, P
    while i > 0 and p > 0:
        if dp[i][p] == dp[i][p - 1]:
            p -= 1  # もっと手前のページでも同じ結果になるなら、手前を選ぶ
            continue
        w, kind = sc[i - 1][p - 1]
        if w and abs(dp[i][p] - (dp[i - 1][p] + w)) < 1e-9:
            match[i - 1] = (p - 1, kind)
        i -= 1
    return match


def label_order(groups, labels):
    """領収書の番号が、番号の順にページに並んでいる割合（0〜1）と、調べた行の数。
    行ごとに、番号が書かれているページの候補から1つ選び、ページが後戻りしない最長の並びを数える。"""
    import bisect
    total = ok = 0
    for rows in groups:
        tails = []
        for r in sorted(rows, key=lambda r: (r[0], r[1])):
            cands = labels.get(r[0])
            if not cands:
                continue
            total += 1
            for c in sorted(cands, reverse=True):
                k = bisect.bisect_right(tails, c)
                if k == len(tails):
                    tails.append(c)
                else:
                    tails[k] = c
        ok += len(tails)
    return (ok / total if total else 0.0), total


def build_map(year_dir, files, entries):
    """戻り値: ({行の位置: [ファイル番号, 開始ページ, 終了ページ, 種類]}, 集計 or None)
    種類: 1=金額が一致 / 2=按分前の金額（領収書の金額×割合）で一致 / 3=領収書の番号が書かれている / 0=前後の行から推定

    領収書の綴じ方は人によって違い、全体が番号順の人と、支出項目ごとにまとめてその中が番号順の人がいる。
    どちらにも当てはまるよう、支出項目ごとに「ページは後戻りしない」として対応づける。
    最後に、金額がPDFの中で1ページにしか出てこない行を使って、この前提が成り立っているかを確かめる（reliable）。"""
    pages = []  # (ファイル番号, ページ, 数字の集合)
    counts = []
    for fi, f in enumerate(files):
        p = os.path.join(year_dir, "ocr-receipts", f.replace(".pdf", ".json"))
        if not os.path.exists(p):
            return {}, None
        doc = json.load(open(p))
        counts.append(len(doc["pages"]))
        for pg in doc["pages"]:
            pages.append((fi, pg["page"], page_numbers(pg)))
    if not pages:
        return {}, None
    P = len(pages)
    common = [derived(nums, COMMON_RATIOS) for _, _, nums in pages]
    seen = {}
    for pi, (_, _, nums) in enumerate(pages):
        for v in nums:
            seen.setdefault(v, []).append(pi)
    all_rows = [(no_key(e["no"]), k, e["amount"], stated_ratios(e.get("text", "")), e.get("cat"))
                for k, e in enumerate(entries) if e["kind"] == "expense" and no_key(e["no"]) is not None]
    by_cat = {}
    for r in all_rows:
        by_cat.setdefault(r[4], []).append(r)

    # 領収書の番号として使える数字: 帳簿に出てくる番号のうち、PDFの中で3ページ以下にしか出てこないもの
    labels = {no: set(seen[no]) for no in {r[0] for r in all_rows} if no in seen and len(seen[no]) <= LABEL_MAX_PAGES}

    def solve(groups, use_labels=False):
        out, st = {}, {"matched": 0, "ratio": 0, "label": 0, "uniqueOk": 0, "uniqueAll": 0}
        for rows in groups:
            rows = sorted(rows, key=lambda r: (r[0], r[1]))
            n = len(rows)
            match = align(rows, pages, common, labels if use_labels else None)
            nxt = [None] * n
            last = None
            for i in range(n - 1, -1, -1):
                if i in match:
                    last = match[i][0]
                nxt[i] = last
            prev_p = None
            for i in range(n):
                k, amt = rows[i][1], rows[i][2]
                if amt >= 1000 and len(seen.get(amt, [])) == 1:  # このPDFで1ページにしか出てこない金額
                    st["uniqueAll"] += 1
                    st["uniqueOk"] += i in match and match[i][0] == seen[amt][0]
                if i in match:
                    fi, pg, _ = pages[match[i][0]]
                    out[k] = [fi, pg, pg, match[i][1]]
                    prev_p = match[i][0]
                    st[{1: "matched", 2: "ratio", 3: "label"}[match[i][1]]] += 1
                elif prev_p is not None and nxt[i] is not None:
                    fa, pa, _ = pages[prev_p]
                    fb, pb, _ = pages[max(prev_p, nxt[i])]
                    out[k] = [fa, pa, pb if fb == fa else counts[fa], 0]
        return out, st

    rate = lambda st: st["uniqueOk"] / st["uniqueAll"] if st["uniqueAll"] else 0
    out, st = solve([all_rows])                 # 全体が番号順
    out2, st2 = solve(list(by_cat.values()))    # 支出項目ごとに番号順
    order = "all"
    if rate(st2) > rate(st) + 0.05:
        out, st, order = out2, st2, "category"
    # 領収書の番号が読めて、番号の順にページが並んでいる綴りでは、番号も手がかりにして解き直す
    by_label = False
    lab_rate, lab_n = max(label_order([all_rows], labels), label_order(list(by_cat.values()), labels))
    if lab_n >= 20 and lab_rate >= 0.8:
        by_label = True
        groups_l = [all_rows] if label_order([all_rows], labels)[0] >= label_order(list(by_cat.values()), labels)[0] - 0.02 else list(by_cat.values())
        order = "all" if len(groups_l) == 1 else "category"
        out, st = solve(groups_l, use_labels=True)
    exact, ratio, numbered, uniq_ok, uniq_all = st["matched"], st["ratio"], len(all_rows), st["uniqueOk"], st["uniqueAll"]
    groups = {None: all_rows}
    reliable = by_label or (uniq_all >= 5 and uniq_ok / uniq_all >= 0.7)
    if not reliable:
        # 順番の前提が確かめられないときは、推定や按分での一致は出さない。
        # 金額がそのまま印字されていて、その金額が出てくるページが3ページ以下の行だけ残す
        amount_of = {r[1]: r[2] for rows in groups.values() for r in rows}
        out = {k: v for k, v in out.items() if v[3] == 1 and len(seen.get(amount_of[k], [])) <= 3}
        exact, ratio = len(out), 0
    return out, {"pages": counts, "matched": exact, "ratio": ratio, "label": st["label"] if reliable else 0, "numbered": numbered,
                 "uniqueOk": uniq_ok, "uniqueAll": uniq_all, "reliable": reliable, "order": order,
                 "byLabel": by_label, "labelRate": round(lab_rate, 3), "labelRows": lab_n}
