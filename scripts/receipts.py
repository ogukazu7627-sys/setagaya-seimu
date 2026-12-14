"""領収書PDFのどのページに、会計帳簿の各行の領収書があるかを割り出す。

手がかりは4つ。領収書PDFの各ページを OCR した結果（scripts/ocr.swift の出力）から取り出す。
  1. 金額    … ページに印字された金額が、帳簿の金額と一致する（「¥」「円」や桁区切りのある数字は強く見る）
  2. 按分    … 「領収書の金額 × 割合 ＝ 帳簿の金額」になる。割合や元の金額は帳簿の「内容」に書かれたものを使う
  3. 日付    … ページに印字された日付が、帳簿の日付と1日以内で一致する
  4. 番号    … 領収書に書かれた番号（領収書等No.）。機械で読めて、番号順にページが並んでいる綴りだけ

決め方:
  a. 「金額（または按分）と日付の両方が合うページが1つだけ」の行を、まず確定する（綴じ方によらない手がかり）
  b. 確定した行の並びから綴じ方を見分ける（全体が番号順／支出項目ごとに番号順／どちらでもない）
  c. 番号順の綴りは「ページは後戻りしない」として残りの行を対応づける（動的計画法）
  d. その結果のうち、裏づけ（日付・番号・めずらしい金額・前後の行にはさまれている）がある行だけを採用する
     毎月同じ金額が出る支出は、別の月の明細に同じ金額が載っていることがあるので、金額だけでは採用しない
  e. 採用できなかった行は、前後の行のページから範囲を示す（範囲が広いときは示さない）

OCR結果は data/<年度>/ocr-receipts/<ファイル名>.json。無ければ何もしない。
"""
import bisect
import datetime
import json
import os
import re
import unicodedata
from collections import Counter


# ---------- ページから手がかりを取り出す ----------

def is_footer(it):
    """ページ下の中央にあるページ番号（「— 160 —」）か。領収書の番号や金額と取り違えないように除く。"""
    if it["y"] < 0.93 or not 0.3 < it["x"] + it["w"] / 2 < 0.7:
        return False
    return bool(re.fullmatch(r"[\s\-ー—–―~〜_.・|]*\d{1,3}[\s\-ー—–―~〜_.・|]*", unicodedata.normalize("NFKC", it["t"])))


LABEL_RE = re.compile(r"[\(\[〔【<]?\s*(0*)(\d{1,4})\s*[\)\]〕】>]?\s*(?:[-‐ー—–~]\s*\d{1,2}|\s+\d\s*/\s*\d)?")
D_FULL = re.compile(r"(?<!\d)(20[2-3]\d)\s*[年/.\-]\s*(\d{1,2})\s*[月/.\-]\s*(\d{1,2})(?!\d)")
D_REIWA = re.compile(r"(?:令和|R)\s*(\d{1,2})\s*[年.]\s*(\d{1,2})\s*[月.]\s*(\d{1,2})")
D_SHORT = re.compile(r"(?<![\d/.])'?(2[2-7])\s*[年/.]\s*(\d{1,2})\s*[月/.]\s*(\d{1,2})(?!\d)")
D_MD = re.compile(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*日")
D_MD_TIME = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})\s+\d{1,2}:\d{2}")
PAY_WORDS = re.compile(r"支払日|お支払|引落|引き落|振替日|ご請求|請求日")


def _date(y, m, d):
    try:
        return datetime.date(y, m, d)
    except ValueError:
        return None


def page_clues(page, fy):
    """1ページの手がかり。fy は年度の西暦（4月〜翌3月）。
    戻り値: money=金額らしい数字 / bare=そのほかの数字 / dates=日付
            labels=単独で書かれた数字（番号の候補）/ labels_z=そのうち「0141」のように0で桁をそろえたもの
            （0でそろえた数字は、領収書の番号のことも、画像の通し番号のこともある。使う前に確かめる）"""
    money, bare, labels, labels_z, dates = set(), set(), set(), set(), set()
    pos, date_pos = {}, []   # 数字・日付が書かれている位置（同じ領収書の中にあるかを見るため）
    pay_words = []           # 「お支払日」などの語がある位置（明細の見出しの日付を見つけるため）
    date_left = []           # 日付が書かれた行の左端（縦1列に並んでいるかを見るため）
    lo, hi = datetime.date(fy - 1, 10, 1), datetime.date(fy + 1, 9, 30)
    for it in page["items"]:
        if is_footer(it):
            continue
        raw = unicodedata.normalize("NFKC", it["t"])
        m = LABEL_RE.fullmatch(raw.strip())
        if m and "," not in raw and int(m.group(2)):
            (labels_z if m.group(1) else labels).add(int(m.group(2)))
        # 手書きの番号の「1」が斜線に読まれることがある（「1513」→「15/3」）。数字が3つだけのときに限り、斜線を1として番号の候補にする
        m = re.fullmatch(r"(\d{1,2})\s*/\s*(\d{1,2})", raw.strip())
        if m and len(m.group(1) + m.group(2)) == 3:
            labels.add(int(m.group(1) + "1" + m.group(2)))
        # 日付を先に取り出す（年のない日付は、その年度の日付として読む）
        own, used = [], []
        for rx, conv in ((D_FULL, lambda g: (int(g[0]), int(g[1]), int(g[2]))),
                         (D_REIWA, lambda g: (2018 + int(g[0]), int(g[1]), int(g[2]))),
                         (D_SHORT, lambda g: (2000 + int(g[0]), int(g[1]), int(g[2])))):
            for mm in rx.finditer(raw):
                d = _date(*conv(mm.groups()))
                if d and lo <= d <= hi:
                    own.append(d)
                    used.append(mm.span())
        for rx in (D_MD, D_MD_TIME):
            for mm in rx.finditer(raw):
                if any(a <= mm.start() < b for a, b in used):
                    continue
                mo = int(mm.group(1))
                d = _date(fy + (1 if mo <= 3 else 0), mo, int(mm.group(2)))
                if d:
                    own.append(d)
                    used.append(mm.span())
        rest = raw
        for a, b in sorted(used, reverse=True):
            rest = rest[:a] + " " * (b - a) + rest[b:]
        cx, cy = it["x"] + it["w"] / 2, it["y"] + it["h"] / 2
        if PAY_WORDS.search(raw):
            pay_words.append((cx, cy))
        # 明細の1行（日付と金額が同じ行にある）か。その日付は、その行の金額だけのものとして扱う
        is_line = bool(own) and bool(re.search(r"\d[\d,，.]{2,}", rest))
        for d in own:
            dates.add(d)
            date_pos.append((d, cx, cy, is_line))
        if own:
            date_left.append(it["x"])
        t = re.sub(r"(?<=\d)\s*[,，.]\s*(?=\d{3}(?!\d))", "\x01", raw)  # 桁区切り「4, 800」「4.800」
        for mm in re.finditer(r"\d+(?:\x01\d{3})*", t):
            v = mm.group().replace("\x01", "")
            if len(v) > 9:
                continue
            before, after = t[max(0, mm.start() - 2):mm.start()], t[mm.end():mm.end() + 2]
            is_money = "\x01" in mm.group() or re.search(r"[¥￥\\Y*]\s?$", before) or re.match(r"\s?(円|-|ー|―)", after)
            (money if is_money else bare).add(int(v))
            pos.setdefault(int(v), []).append((cx, cy, tuple(own) if is_line else ()))
    # カード明細や通帳のように、日付が縦1列に3つ以上並び、見出しに支払日が書かれているページ。
    # 各行の日付は利用日で、帳簿の日付（支払日）とは別の月の行とたまたま合うことがあるので、見出しの支払日だけを使う
    header = {d for d, x, y, _ in date_pos if any(abs(y - wy) <= 0.012 for _, wy in pay_words)}
    column = any(sum(1 for x in date_left if abs(x - x0) <= 0.02) >= 3 for x0 in date_left)
    return {"money": money, "bare": bare - money, "all": money | bare, "labels": labels, "labels_z": labels_z, "dates": dates,
            "pos": pos, "date_pos": date_pos, "statement": header if header and column else None}


# ---------- 帳簿の行から手がかりを取り出す ----------

def weight(amount):
    # 小さい金額は、たまたま同じ数字がページにあることが多いので軽く扱う
    return 1.0 if amount >= 1000 else 0.6 if amount >= 100 else 0.3


# 按分でよく使われる割合。帳簿の金額 = 領収書の金額 × 割合（端数は切り捨て・四捨五入・切り上げのどれか）
COMMON_RATIOS = [0.5, 0.8, 0.9, 0.7, 0.6, 2 / 3, 1 / 3, 0.75, 0.25, 0.4, 0.3]
RATIO_HINT = re.compile(r"按分|計上|負担|[割%％]|分の")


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
    for m in re.finditer(r"(\d)\s*/\s*(\d)", t):
        if int(m.group(1)) < int(m.group(2)):
            out.append(int(m.group(1)) / int(m.group(2)))
    for m in re.finditer(r"[x×X✕]\s*(0?\.\d+)", t):
        out.append(float(m.group(1)))
    return [r for r in out if 0.05 < r < 1]


def stated_originals(text, amount):
    """帳簿の「内容」に書かれた、按分する前の金額（「按分1690円x0.8」「¥13893×8割負担」の 1690 や 13893）。"""
    t = unicodedata.normalize("NFKC", text or "")
    t = re.sub(r"(?<=\d),(?=\d{3})", "", t)
    return {int(s) for s in re.findall(r"\d{3,8}", t) if amount < int(s) <= amount * 20}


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
    m = re.match(r"\d+", str(no or ""))
    return int(m.group()) if m else None


# ---------- 手がかりの強さ ----------

KIND_AMOUNT, KIND_RATIO, KIND_LABEL, KIND_DATE = 1, 2, 3, 4
LABEL_MAX_PAGES = 3   # 番号として信頼するのは、PDFの中でこのページ数以下にしか出てこない数字だけ
LABEL_SPREAD = 30     # これより多くのページに出てくる数字は、番号の手がかりにしない


def date_gap(row, pg):
    """帳簿の日付と、ページの日付のうちいちばん近いものとの差（日）。どちらかが無ければ None"""
    if row["date"] is None or not pg["dates"]:
        return None
    return min(abs((x - row["date"]).days) for x in pg["dates"])


NEAR_DATES, NEAR_RADIUS = 2, 0.3


def same_receipt_date(row, pg, values, tol=1):
    """金額と同じ領収書の中に書かれた日付が、帳簿の日付と1日以内で合うか。
    1ページに何枚も領収書が貼ってあったり、明細が何行も並んでいたりするので、ページのどこかに日付があるだけでは足りない。
      ・見出しに支払日がある明細のページ … 見出しの支払日（各行の利用日は見ない）
      ・明細の行（日付と金額が同じ行）にある金額 … その行の日付か、どの行にも属さない日付
      ・それ以外の金額 … すぐ近く（近いほうから2つ、ページの3割以内）か、同じ高さに書かれた日付"""
    if row["date"] is None or not pg["date_pos"]:
        return False
    ok = lambda d: abs((d - row["date"]).days) <= tol
    if pg["statement"]:
        return any(ok(d) for d in pg["statement"])  # 明細のページ: 見出しの支払日と合うか
    if len(pg["dates"]) <= 2:
        return True  # 日付が1〜2種類しかないページは、ページ全体で1件とみてよい
    for v in values:
        for (x, y, own) in pg["pos"].get(v, ()):
            if own:
                if any(ok(d) for d in own) or any(ok(d) for d, _, _, is_line in pg["date_pos"] if not is_line):
                    return True
                continue
            near = sorted(((dx - x) ** 2 + (dy - y) ** 2, d) for d, dx, dy, _ in pg["date_pos"])[:NEAR_DATES]
            if any(dist <= NEAR_RADIUS ** 2 and ok(d) for dist, d in near):
                return True
            if any(ok(d) and abs(dy - y) <= 0.012 for d, dx, dy, _ in pg["date_pos"]):
                return True
    return False


def clues_for(rows, pages, labels):
    """cand[i] = {ページ位置: [重み, 種類, 日付の差, 同じ領収書の中で日付も合うか]}"""
    common = [derived(pg["all"], COMMON_RATIOS) for pg in pages]
    cand = []
    for row in rows:
        amt, w, c = row["amount"], weight(row["amount"]), {}
        for pi, pg in enumerate(pages):
            a, kind, src = 0.0, 0, ()
            if amt in pg["money"]:
                a, kind, src = 1.0 * w, KIND_AMOUNT, (amt,)
            elif amt in pg["bare"]:
                a, kind, src = 0.7 * w, KIND_AMOUNT, (amt,)
            elif row["originals"] & pg["all"]:
                a, kind, src = 1.0 * w, KIND_RATIO, tuple(row["originals"] & pg["all"])  # 「内容」に書かれた按分前の金額がある
            elif amt >= 100 and row["ratios"] and amt in derived(pg["all"], row["ratios"]):
                a, kind = 0.8 * w, KIND_RATIO          # 「内容」に書かれた割合で一致
                src = tuple(v for v in pg["all"] if amt in derived((v,), row["ratios"]))
            elif amt >= 100 and row["hint"] and not row["ratios"] and amt in common[pi]:
                a, kind = 0.45 * w, KIND_RATIO         # 按分とだけ書かれている: よくある割合で一致
                src = tuple(v for v in pg["all"] if amt in derived((v,), COMMON_RATIOS))
            gap = date_gap(row, pg)
            local = False
            if gap is not None:
                if a and gap <= 1:
                    local = same_receipt_date(row, pg, src)
                    # 帳簿の日付が推定でも、金額と日付がそろって合うなら手がかりになる。同じ領収書の日付が1日ずれより同じ日のほうを少し重く
                    a *= (2.2 if same_receipt_date(row, pg, src, tol=0) else 2.0) if local else 1.4
                elif a and row["date_ok"]:
                    a *= 1.0 if gap <= 35 else 0.6 if gap <= 62 else 0.15
                elif not a and gap <= 1 and row["date_ok"]:
                    a, kind = 0.25, KIND_DATE          # 金額は読めないが、日付は合う
            elif a and not pg["dates"]:
                a *= 0.9
            if a:
                c[pi] = [a, kind, gap, local]
        if labels is not None and row["no"] in labels:
            lp, lw = labels[row["no"]]
            for pi in lp:
                if pi in c:
                    c[pi][0] += lw
                    if c[pi][1] == KIND_DATE:
                        c[pi][1] = KIND_LABEL  # 番号と日付が合う
                else:
                    c[pi] = [lw, KIND_LABEL, date_gap(row, pages[pi]), False]
        cand.append(c)
    return cand


# ---------- 対応づけ ----------

def align(cand, P):
    """ページが後戻りしない対応づけのうち、重みの合計が最大のもの。同じ結果なら手前のページ。{行: ページ位置}"""
    n = len(cand)
    prev = [0.0] * (P + 1)
    table = [prev]
    for c in cand:
        cur = [0.0] * (P + 1)
        for p in range(1, P + 1):
            best = cur[p - 1] if cur[p - 1] > prev[p] else prev[p]
            w = c.get(p - 1)
            if w and prev[p] + w[0] > best:
                best = prev[p] + w[0]  # 同じページに複数の領収書があってよい
            cur[p] = best
        table.append(cur)
        prev = cur
    match, i, p = {}, n, P
    while i > 0 and p > 0:
        if table[i][p] == table[i][p - 1]:
            p -= 1
            continue
        w = cand[i - 1].get(p - 1)
        if w and abs(table[i][p] - (table[i - 1][p] + w[0])) < 1e-9:
            match[i - 1] = p - 1
        i -= 1
    return match


def expected_pages(m, anchors):
    """確定した行 [(並びの中の位置, ページ位置)] のあいだを等間隔に見こむ。戻り値: 位置ごとの (見こみのページ, 幅) か None"""
    out = [None] * m
    anchors = sorted(anchors)
    for (a, pa), (b, pb) in zip(anchors, anchors[1:]):
        if pb < pa or b == a:
            continue
        for j in range(a, b + 1):
            out[j] = (pa + (pb - pa) * (j - a) / (b - a), max(1.5, 0.25 * (pb - pa)))
    return out


def monotone_rate(points):
    """(番号順の位置, ページ位置) の並びのうち、ページが後戻りしない最長の並びが占める割合"""
    tails = []
    for _, p in sorted(points):
        k = bisect.bisect_right(tails, p)
        if k == len(tails):
            tails.append(p)
        else:
            tails[k] = p
    return len(tails) / len(points) if points else 0.0


def label_order(groups, labels):
    """領収書の番号が、番号の順にページに並んでいる割合（0〜1）と、調べた行の数。"""
    total = ok = 0
    for rows in groups:
        tails = []
        for r in rows:
            cands = labels.get(r["no"])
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


def build_map(year_dir, files, entries, use_labels=True, detail=False):
    """戻り値: ({行の位置: [ファイル番号, 開始ページ, 終了ページ, 種類]}, 集計 or None)
    種類: 1=金額が一致 / 2=按分前の金額で一致 / 3=領収書の番号が書かれている / 0=前後の行や日付から推定"""
    # 年度（4月〜翌3月）は帳簿の日付から決める
    fys = Counter()
    for e in entries:
        try:
            d = datetime.date.fromisoformat(e.get("date") or "")
            fys[d.year if d.month >= 4 else d.year - 1] += 1
        except ValueError:
            pass
    fy = fys.most_common(1)[0][0] if fys else 2000
    pages, counts = [], []
    for fi, f in enumerate(files):
        p = os.path.join(year_dir, "ocr-receipts", f.replace(".pdf", ".json"))
        if not os.path.exists(p):
            return {}, None
        doc = json.load(open(p))
        counts.append(len(doc["pages"]))
        for pg in doc["pages"]:
            pages.append(dict(page_clues(pg, fy), fi=fi, page=pg["page"]))
    if not pages:
        return {}, None
    P = len(pages)
    rows = []
    for k, e in enumerate(entries):
        if e["kind"] != "expense" or no_key(e["no"]) is None:
            continue
        try:
            dt = datetime.date.fromisoformat(e.get("date") or "")
        except ValueError:
            dt = None
        flags = e.get("flags") or []
        text = e.get("text", "")
        rows.append({"no": no_key(e["no"]), "k": k, "amount": e["amount"], "cat": e.get("cat"),
                     "date": dt, "date_ok": dt is not None and not ({"date_uncertain", "day_unknown", "date_missing"} & set(flags)),
                     "ratios": stated_ratios(text), "originals": stated_originals(text, e["amount"]) if RATIO_HINT.search(unicodedata.normalize("NFKC", text)) else set(),
                     "hint": bool(RATIO_HINT.search(unicodedata.normalize("NFKC", text)))})
    rows.sort(key=lambda r: (r["no"], r["k"]))
    n = len(rows)
    if not n:
        return {}, None
    seen = {}
    for pi, pg in enumerate(pages):
        for v in pg["all"]:
            seen.setdefault(v, []).append(pi)
    amount_rows = Counter(r["amount"] for r in rows)
    by_cat = {}
    for i, r in enumerate(rows):
        by_cat.setdefault(r["cat"], []).append(i)
    nos = {r["no"] for r in rows}

    # a. 金額（または按分）と日付の両方が合うページが1つだけの行（綴じ方にも番号にもよらない手がかり）
    cand = clues_for(rows, pages, None)
    def both(i):
        return [p for p, (a, kind, gap, local) in cand[i].items() if kind in (KIND_AMOUNT, KIND_RATIO) and local]
    def near_pins(i, p, pins, span=8, dp=2):
        return sum(1 for j in range(max(0, i - span), min(n, i + span + 1)) if j != i and j in pins and abs(pins[j] - p) <= dp)
    pin = {}
    for i in range(n):
        ps = both(i)
        if len(ps) == 1:
            pin[i] = ps[0]
    # 近い番号の行が近いページに確定していない行は、たまたまの一致かもしれないので外す（めずらしい金額は残す）
    pin = {i: p for i, p in pin.items() if near_pins(i, p, pin) or len(seen.get(rows[i]["amount"], [])) <= 2}

    # 領収書の番号: 「番号順にページが並んでいる」「上で確定した行と合っている」の両方を確かめられた書き方だけ使う
    lab_seen, lab_stats = {}, {}
    for key in ("labels", "labels_z"):
        found = {}
        for pi, pg in enumerate(pages):
            for v in pg[key]:
                found.setdefault(v, []).append(pi)
        st = {no: set(found[no]) for no in nos if no in found and len(found[no]) <= LABEL_MAX_PAGES}
        r_all, cnt = label_order([rows], st)
        r_cat, _ = label_order([[rows[i] for i in idx] for idx in by_cat.values()], st)
        both_have = [i for i in pin if rows[i]["no"] >= 100 and rows[i]["no"] in st]
        agree = sum(1 for i in both_have if pin[i] in st[rows[i]["no"]]) / len(both_have) if both_have else None
        ok = cnt >= 20 and max(r_all, r_cat) >= 0.8 and (agree >= 0.8 if len(both_have) >= 10 else max(r_all, r_cat) >= 0.9)
        lab_stats[key] = {"rows": cnt, "order": round(max(r_all, r_cat), 3), "agree": None if agree is None else round(agree, 3), "ok": ok, "all": r_all, "cat": r_cat}
        if ok:
            for no, ps in found.items():
                lab_seen.setdefault(no, [])
                lab_seen[no] = sorted(set(lab_seen[no]) | set(ps))
    strict = {no: set(lab_seen[no]) for no in nos if no in lab_seen and len(lab_seen[no]) <= LABEL_MAX_PAGES}
    lab_all, lab_n = label_order([rows], strict)
    lab_cat, _ = label_order([[rows[i] for i in idx] for idx in by_cat.values()], strict)
    lab_rate = max(lab_all, lab_cat)
    by_label = bool(use_labels and strict and lab_n >= 20)
    if by_label:
        labels = {no: (set(lab_seen[no]), (1.0 if no >= 100 else 0.5 if no >= 10 else 0.3) * min(1.0, LABEL_MAX_PAGES / len(lab_seen[no])))
                  for no in nos if no in lab_seen and len(lab_seen[no]) <= LABEL_SPREAD}
        cand = clues_for(rows, pages, labels)
        for i in range(n):
            if i not in pin and rows[i]["no"] >= 100 and len(strict.get(rows[i]["no"], ())) == 1:
                p = next(iter(strict[rows[i]["no"]]))
                if p in cand[i] and (cand[i][p][1] != KIND_LABEL or (cand[i][p][2] is not None and cand[i][p][2] <= 1)):
                    pin[i] = p  # 番号があり、金額か日付も合う

    # b. 綴じ方を見分ける
    pts = [(i, p) for i, p in pin.items()]
    rate_all = monotone_rate(pts)
    cats = [idx for idx in by_cat.values()]
    cat_pts = [[(i, pin[i]) for i in idx if i in pin] for idx in cats]
    n_cat = sum(len(x) for x in cat_pts)
    rate_cat = sum(monotone_rate(x) * len(x) for x in cat_pts) / n_cat if n_cat else 0.0
    if len(pts) >= 8:
        order = "all" if rate_all >= 0.9 else "category" if rate_cat >= 0.9 and rate_cat > rate_all + 0.05 else "mixed"
        if by_label and order == "mixed":
            order = "all" if lab_all >= lab_cat - 0.02 else "category"
    else:
        # 確定できる行が少ない綴り: 1ページにしか出てこない金額が、番号順に並ぶかで見る
        uniq = [(i, seen[r["amount"]][0]) for i, r in enumerate(rows) if r["amount"] >= 1000 and len(seen.get(r["amount"], [])) == 1]
        u_all = monotone_rate(uniq)
        u_cat_pts = [[(i, p) for i, p in uniq if rows[i]["cat"] == c] for c in by_cat]
        u_cat = sum(monotone_rate(x) * len(x) for x in u_cat_pts) / len(uniq) if uniq else 0.0
        order = "all" if len(uniq) >= 5 and u_all >= 0.8 else "category" if len(uniq) >= 5 and u_cat >= 0.8 else "mixed"
        if by_label:
            order = "all" if lab_all >= lab_cat - 0.02 else "category"

    # c. 番号順の綴りは、ページが後戻りしないように対応づける
    match = {}
    if order != "mixed":
        for idx in ([list(range(n))] if order == "all" else cats):
            sub = []
            for i in idx:
                if i in pin and (order == "all" or True):
                    sub.append({pin[i]: [cand[i][pin[i]][0] * 1.5] + cand[i][pin[i]][1:]})
                else:
                    sub.append(cand[i])
            first = align(sub, P)
            # 同じ日付・同じ金額のページが続くところで手前に寄らないよう、確定した行のあいだを等間隔に見こんで解き直す
            anchors = [(j, first[j]) for j, i in enumerate(idx) if j in first and (i in pin or (by_label and first[j] in strict.get(rows[i]["no"], ())))]
            expect = expected_pages(len(idx), anchors) if len(anchors) >= 2 else None
            if expect:
                sub2 = []
                for j, c in enumerate(sub):
                    if expect[j] is None:
                        sub2.append(c)
                        continue
                    e, span = expect[j]
                    sub2.append({p: [v[0] * (1.0 + 0.5 * max(0.0, 1.0 - abs(p - e) / span))] + v[1:] for p, v in c.items()})
                first = align(sub2, P)
            for j, p in first.items():
                match[idx[j]] = p
        if by_label:
            # 番号がはっきり読めている行は、となりのページに番号があればそちらを取る（綴じた順が1〜2枚前後していることがある）
            for i in range(n):
                lp = strict.get(rows[i]["no"]) if rows[i]["no"] >= 100 else None
                if not lp or match.get(i) in lp:
                    continue
                ref = match.get(i)
                around = [match[j] for j in (i - 1, i + 1) if j in match]
                q = next((q for q in sorted(lp) if (abs(q - ref) <= 1 if ref is not None else around and all(abs(q - a) <= 1 for a in around))), None)
                if q is not None:
                    match[i] = q
                    cand[i].setdefault(q, [labels[rows[i]["no"]][1], KIND_LABEL, date_gap(rows[i], pages[q]), False])
    else:
        # 番号順でない綴り: 並びを手がかりにできないので、行ごとに確かな手がかりがあるものだけを拾う
        match = dict(pin)
        for i in range(n):
            if i in pin:
                continue
            local = [p for p, (a, kind, gap, loc) in cand[i].items() if loc and kind in (KIND_AMOUNT, KIND_RATIO)]
            if local:
                # 金額と日付が同じ領収書の中で合うページが複数ある: 近い番号の行が確定しているページを取る
                best = max(local, key=lambda p: (near_pins(i, p, pin, span=6, dp=1), -p))
                if near_pins(i, best, pin, span=6, dp=1):
                    match[i] = best

    # d. 裏づけのある行だけを採用する
    def kind_of(i):
        return cand[i][match[i]][1]
    def recurring(i):
        """毎月同じ金額が出る支出（帳簿に同じ金額の行が3つ以上ある）"""
        return amount_rows[rows[i]["amount"]] >= 3
    def unique_amount(i):
        """その金額が、PDFの中で1ページにしか出てこない（1,000円以上で、毎月同じ金額の支出ではない）"""
        return rows[i]["amount"] >= 1000 and len(seen.get(rows[i]["amount"], [])) == 1 and not recurring(i)
    accepted = {}
    for i, p in match.items():
        a, kind, gap, local = cand[i][p]
        if kind == KIND_DATE:
            continue
        if i in pin and pin[i] == p:
            accepted[i] = p
        elif by_label and rows[i]["no"] >= 100 and p in strict.get(rows[i]["no"], ()):
            accepted[i] = p
        elif local and kind in (KIND_AMOUNT, KIND_RATIO):
            accepted[i] = p  # 金額と日付が同じ領収書の中で合うページが複数あり、並びで1つに決まったもの
    # （番号順の対応づけから外れた「確定した行」は採用しない。試したところ、たまたまの一致が多く、2ページ以上の誤りが倍になった）
    if order == "mixed":
        for i in range(n):
            if i in accepted or not unique_amount(i):
                continue
            p = seen[rows[i]["amount"]][0]
            c = cand[i].get(p)
            if c and c[1] == KIND_AMOUNT and (c[2] is None or c[2] <= 35 or not rows[i]["date_ok"]):
                match[i] = accepted[i] = p
    def bracket(i, acc, span=12):
        """前後それぞれ span 行以内（支出項目ごとの綴りなら同じ項目の中）で、いちばん近い採用ずみの行のページ"""
        group = None if order != "category" else rows[i]["cat"]
        def side(step):
            j, cnt = i + step, 0
            while 0 <= j < n and cnt < span:
                if group is None or rows[j]["cat"] == group:
                    cnt += 1
                    if j in acc:
                        return acc[j]
                j += step
            return None
        return side(-1), side(1)
    for _ in range(4 if order != "mixed" else 0):
        added = False
        for i, p in match.items():
            if i in accepted:
                continue
            a, kind, gap, local = cand[i][p]
            if kind == KIND_DATE or (rows[i]["date_ok"] and gap is not None and gap > 62):
                continue
            ok = False
            if len(seen.get(rows[i]["amount"], [])) <= 2 and kind == KIND_AMOUNT and not recurring(i):
                ok = True   # めずらしい金額
            else:
                pa, pb = bracket(i, accepted)
                if pa is not None and pb is not None and pa - 1 <= p <= pb + 1:
                    inside = [q for q, (_, k2, g2, _l2) in cand[i].items() if k2 != KIND_DATE and pa - 1 <= q <= pb + 1 and not (rows[i]["date_ok"] and g2 is not None and g2 > 62)]
                    # 前後の採用ずみの行にはさまれた範囲に、手がかりのあるページが1つしかない（または範囲がとなりのページまで）
                    # （毎月同じ金額の支出は、読めないページの代わりに別の月の明細を拾いやすいので、となりのページまでに限る）
                    ok = pb - pa <= 1 or (len(inside) == 1 and not recurring(i))
                if not ok and len(pin) < 8 and not recurring(i):
                    ok = True  # 日付の読めない綴り: 番号順が確かめられていれば、毎月同じ金額でない行は採用する
            if ok:
                accepted[i] = p
                added = True
        if not added:
            break

    # e. 採用できなかった行は、前後の行のページから範囲を示す
    out, st = {}, Counter()
    for i, p in accepted.items():
        kind = kind_of(i)
        if kind == KIND_LABEL and rows[i]["no"] < 100:
            kind = 0  # 1〜2けたの番号だけで決めた行は、日付などと紛れやすいので「このあたり」として示す
        out[rows[i]["k"]] = [pages[p]["fi"], pages[p]["page"], pages[p]["page"], kind]
        st[{1: "matched", 2: "ratio", 3: "label", 0: "estimated"}[kind]] += 1
    if order != "mixed":
        for idx in ([list(range(n))] if order == "all" else cats):
            acc_pos = [(j, accepted[i]) for j, i in enumerate(idx) if i in accepted]
            keys = [j for j, _ in acc_pos]
            for j, i in enumerate(idx):
                if i in accepted:
                    continue
                k = bisect.bisect_left(keys, j)
                if k == 0 or k == len(keys):
                    continue
                (ja, pa), (jb, pb) = acc_pos[k - 1], acc_pos[k]
                if pb < pa or j - ja > 12 or jb - j > 12:
                    continue
                dated = [p for p, (a, kind, gap, _l) in cand[i].items() if pa <= p <= pb and gap is not None and gap <= 1]
                if len(dated) == 1:
                    pa = pb = dated[0]  # 範囲の中で、日付が合うページが1つだけ
                elif pb - pa > 4:
                    continue
                fa, fb = pages[pa], pages[pb]
                out[rows[i]["k"]] = [fa["fi"], fa["page"], fb["page"] if fb["fi"] == fa["fi"] else counts[fa["fi"]], 0]
                st["estimated"] += 1
    # 番号順でない綴りでは、前後の行から推定はしない（前後の行が同じページにあるとは限らない）

    stats = {"pages": counts, "matched": st["matched"], "ratio": st["ratio"], "label": st["label"], "estimated": st["estimated"],
             "numbered": n, "pinned": len(pin), "order": order, "reliable": order != "mixed", "byLabel": by_label,
             "pinRate": round(rate_all, 3), "labelRate": round(lab_rate, 3), "labelCheck": lab_stats}
    if detail:
        return out, stats, {"rows": rows, "pages": pages, "cand": cand, "pin": pin, "match": match, "accepted": accepted, "strict": strict}
    return out, stats
