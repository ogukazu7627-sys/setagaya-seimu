#!/usr/bin/env python3
"""OCR結果(JSON) を読み、サイト用データ site/data/seimu-r5.json を作る。

考え方:
  - 会計帳簿は「受・払・残」の3列があり、残 = 前行の残 + 受 - 払 が必ず成り立つ。
    これを検算に使い、OCRの読み違いを見つけて直す。
  - OCRは解像度などを変えた複数パス(data/ocr-*)を用意し、セルごとに多数決を取る。
  - 最後に、帳簿の項目別合計を収支報告書の金額と突き合わせる。

標準ライブラリのみで動く:  python3 scripts/parse.py --year r5 [--report] [-v] [--build]
年度は r5 / r6 / r7（下の YEARS を参照）。--year all で全年度。
"""
import difflib
import glob
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import receipts  # noqa: E402  領収書PDFのページの対応づけ

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASSES = ["5x", "5xc", "4x", "3x"]  # 同票のときは先頭を優先
# 年度ごとの設定。pageId は世田谷区公式サイトのページID。
# grantMonths は交付された月数（令和5年度は5月〜翌3月の11か月ぶん）。
YEARS = {
    "r5": {"label": "令和5年度", "ad": 2023, "pageId": 9997, "grantMonths": 11, "firstMonth": 5},
    "r6": {"label": "令和6年度", "ad": 2024, "pageId": 27840, "grantMonths": 12, "firstMonth": 4},
    "r7": {"label": "令和7年度", "ad": 2025, "pageId": 35642, "grantMonths": 12, "firstMonth": 4},
}
YEAR = "r5"


def cfg():
    return YEARS[YEAR]


def data_dir(*parts):
    return os.path.join(ROOT, "data", YEAR, *parts)


def doc_base():
    return f"https://www.city.setagaya.lg.jp/documents/{cfg()['pageId']}/"


def source_page():
    return f"https://www.city.setagaya.lg.jp/02030/{cfg()['pageId']}.html"


CATS = ["調査費", "研究研修費", "資料作成費", "資料購入費", "広報広聴費",
        "要請・陳情活動費", "会議費", "事務費", "人件費"]
CAT_KEYS = [c.replace("・", "") for c in CATS]

NEG_SIGNS = "-−–—=~_ー一▲△‐"


def norm(t):
    t = unicodedata.normalize("NFKC", t)
    return re.sub(r"\s+", " ", t).strip()


# ---------- 金額 ----------

def amount_candidates(raw):
    """OCR文字列から金額候補を返す（確からしい順）。読めなければ空。"""
    s = norm(raw).replace(" ", "")
    if not s or not re.search(r"\d", s):
        return []
    neg = s[0] in NEG_SIGNS or s[0] in "(（"
    body = s.lstrip(NEG_SIGNS + "(（¥\\円")
    body = body.rstrip(")）円|｜lI:：;.,、")
    body = body.replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1").replace("|", "1")
    digits = re.sub(r"[,.，．、・:：;'`’\"]", "", body)
    if not re.fullmatch(r"\d+", digits):
        return []
    out = []
    grouped = re.sub(r"[.，．、・:：;]", ",", body)
    well_formed = re.fullmatch(r"\d{1,3}(,\d{3})*", grouped) or "," not in grouped

    def add(v):
        v = -v if neg else v
        if v not in out:
            out.append(v)

    add(int(digits))
    if not well_formed and len(digits) > 1:
        # 罫線を 1 と読むなどで桁が増えた場合に備え、端を落とした候補も持つ
        parts = grouped.split(",")
        if len(parts[-1]) == 4:
            add(int(digits[:-1]))
        if len(parts[0]) > 3:
            add(int(digits[1:]))
    return out


def split_merged(raw):
    """2つの金額が1つに読まれた文字列を、金額として成り立つ2つに分ける候補を返す。"""
    s = norm(raw).replace(" ", "")
    ok = re.compile(r"^-?(?:[1-9]\d{0,2}(?:[,.]\d{3})+|[1-9]\d*|0)$")
    out = []
    for k in range(1, len(s)):
        a, b = s[:k], s[k:]
        if ok.match(a) and ok.match(b):
            out.append((a, b))
    return out


# ---------- 支出項目 ----------

def match_cat(text, floor=0.6):
    s = re.sub(r"[・•･. ]", "", norm(text)).replace("賽", "費")
    if not s:
        return None, 0.0
    best, br = None, 0.0
    for cat, key in zip(CATS, CAT_KEYS):
        r = difflib.SequenceMatcher(None, s, key).ratio()
        if r > br:
            best, br = cat, r
    return (best, br) if br >= floor else (None, br)


def cat_of(pieces):
    """項目列に入った文字の断片（複数あり得る）から支出項目を決める。"""
    if not pieces:
        return None
    for p in pieces:
        c, r = match_cat(p)
        if c and r >= 0.99:
            return c
    return match_cat("".join(pieces))[0]


def split_cat_prefix(text):
    """「調査費区民意見聴取タクシー代」のように項目と内容がくっついた文字列を分ける。"""
    s = norm(text).replace(" ", "")
    best = (None, 0.0, 0)
    for n in range(2, min(len(s), 9) + 1):
        cat, r = match_cat(s[:n], floor=0.74)
        if cat and (r > best[1] or (r == best[1] and n > best[2])):
            best = (cat, r, n)
    if best[0]:
        return best[0], s[best[2]:]
    return None, norm(text)


# ---------- 会計帳簿: 1パス分の行抽出 ----------

def find_headers(items):
    h = {}
    for i in items:
        if i["y"] > 0.2:
            continue
        t = norm(i["t"]).replace(" ", "")
        if t in ("受", "払", "残") and t not in h:
            h[t] = i
        elif "支出項目" in t and "支出項目" not in h:
            h["支出項目"] = i
        elif t == "月" and "月" not in h:
            h["月"] = i
        elif t == "日" and "日" not in h:
            h["日"] = i
        elif t == "月日" and "月日" not in h:
            h["月日"] = i
    return h


def file_geometry(pages):
    """ページごとの見出し位置の中央値から、そのファイルの列の位置を決める。"""
    acc = defaultdict(list)
    for p in pages:
        h = find_headers(p["items"])
        for k in ("受", "払", "残"):
            if k in h:
                acc[k].append(h[k]["x"] + h[k]["w"] / 2)
                acc["hy"].append(h[k]["y"] + h[k]["h"])
        if "支出項目" in h:
            acc["cat"].append(h["支出項目"]["x"] + h["支出項目"]["w"] / 2)
        if "月" in h and "日" in h:
            acc["xm"].append(h["月"]["x"])
            acc["xd"].append(h["日"]["x"])
        elif "月日" in h:
            acc["xm"].append(h["月日"]["x"])
            acc["xd"].append(h["月日"]["x"] + h["月日"]["w"] - 0.013)

    def med(k, default=None):
        v = sorted(acc[k])
        return v[len(v) // 2] if v else default

    g = {"xr": med("受", 0.749), "xp": med("払", 0.837), "xz": med("残", 0.927),
         "cat": med("cat", 0.334), "xm": med("xm", 0.083), "xd": med("xd", 0.109),
         "hy": med("hy", 0.13)}
    d = g["xp"] - g["xr"]
    g["recv_l"] = g["xr"] - d / 2
    g["pay_l"] = (g["xr"] + g["xp"]) / 2
    g["bal_l"] = (g["xp"] + g["xz"]) / 2
    g["cat_l"] = g["cat"] - 0.045
    g["cat_r"] = g["cat"] + 0.04
    g["b1"] = g["xm"] - 0.006          # 領収書No. と 月 の境
    g["b2"] = (g["xm"] + 0.013 + g["xd"]) / 2  # 月 と 日 の境
    return g


def find_cat_inside(text, x, w, g):
    """列をまたいで1つに読まれた文字列の中から、支出項目名の位置を探す。"""
    n = len(text)
    best = None
    for cat, key in zip(CATS, CAT_KEYS):
        short = len(key) <= 3
        # 短い項目名は「事 務 費」のように字間が空くことがあるので、その長さも試す
        lengths = (len(key), 2 * len(key) - 1) if short else (len(key), len(key) + 1, len(key) - 1)
        for L in lengths:
            for st in range(0, n - L + 1):
                sub = re.sub(r"[・•･. ]", "", text[st:st + L]).replace("賽", "費")
                r = difflib.SequenceMatcher(None, sub, key).ratio()
                xc = x + w * (st + L / 2) / n
                off = abs(xc - g["cat"])
                if short:
                    ok = (r >= 0.99 and off < 0.1) or (r >= 0.66 and len(sub) == len(key) and off < 0.035)
                else:
                    ok = r >= 0.8 and off < 0.1
                if not ok:
                    continue
                score = r - off * 2
                if best is None or score > best[0]:
                    best = (score, cat, st, st + L)
    return best


def split_left(text, x, w, row):
    """左側（領収書No.・月・日・任意の項目メモ）の文字列を数字とメモに分ける。"""
    t = text
    m = re.match(r"^([\d\s.,|/\-]*)(.*)$", t)
    lead, rest = m.group(1), m.group(2)
    n = max(len(t), 1)
    for k, ch in enumerate(lead):
        if ch.isdigit():
            row["left"].append((ch, x + w * (k + 0.5) / n))
    return rest.strip()


def extract_rows(page, g):
    items = []
    for i in page["items"]:
        cy = i["y"] + i["h"] / 2
        if cy < g["hy"] + 0.012 or cy > 0.955:
            continue
        j = dict(i)
        j["cx"] = i["x"] + i["w"] / 2
        j["cy"] = cy
        items.append(j)

    def is_amount(i):
        return i["cx"] >= g["recv_l"] and bool(re.search(r"\d", i["t"]))

    anchors = sorted([i for i in items if is_amount(i)], key=lambda i: i["cy"])
    rows = []
    for a in anchors:
        if rows and abs(a["cy"] - rows[-1]["cy"]) < 0.012:
            r = rows[-1]
            r["n"] += 1
            r["cy"] += (a["cy"] - r["cy"]) / r["n"]
        else:
            rows.append({"cy": a["cy"], "n": 1, "items": []})
    if not rows:
        return []
    gaps = sorted(b["cy"] - a["cy"] for a, b in zip(rows, rows[1:]))
    pitch = gaps[len(gaps) // 2] if gaps else 0.039
    # 金額は各行の下端にそろえて書かれ、2行に折り返した内容はその上に載る。
    # そこで「前の行の金額の位置」から「この行の金額の位置」までを、この行の帯とみなす。
    delta = min(0.012, pitch * 0.3)
    for i in items:
        if is_amount(i):
            r = min(rows, key=lambda r: abs(r["cy"] - i["cy"]))
            if abs(r["cy"] - i["cy"]) < 0.012:
                r["items"].append(i)
            continue
        for k, r in enumerate(rows):
            lo = rows[k - 1]["cy"] + delta if k else r["cy"] - pitch + delta
            if lo < i["cy"] <= r["cy"] + delta:
                r["items"].append(i)
                break

    out = []
    for r in rows:
        row = {"cy": r["cy"], "recv": [], "pay": [], "bal": [], "left": [], "theme": [], "cat": [], "text": []}
        texts = []  # (cy, x, 文字列)
        for i in sorted(r["items"], key=lambda i: i["x"]):
            x0, x1 = i["x"], i["x"] + i["w"]
            t = norm(i["t"])
            if is_amount(i):
                def col_of(x):
                    return "bal" if x >= g["bal_l"] else "pay" if x >= g["pay_l"] else "recv"
                toks = [m for m in re.finditer(r"[^\s_]+", t)]
                spans = col_of(x0 + 0.01) != col_of(x1 - 0.01)
                if len(toks) >= 2 and spans:
                    for m in toks:  # 「18,070 1,071,106」のように2列ぶんが1つに読まれた
                        xc = x0 + i["w"] * (m.start() + m.end()) / 2 / max(len(t), 1)
                        row[col_of(xc)].append(m.group())
                elif spans and split_merged(t):
                    # 「94012,325,124」(=940 と 12,325,124) のように空白なしでくっついた。
                    # 切れ目の候補をすべて残し、残高の検算で正しいものを選ぶ
                    lc, rc = col_of(x0 + 0.01), col_of(x1 - 0.01)
                    for a, b in split_merged(t):
                        row.setdefault("alt_" + lc, []).append(a)
                        row.setdefault("alt_" + rc, []).append(b)
                else:
                    row[col_of(i["cx"])].append(i["t"])
                continue
            if i["cx"] >= g["recv_l"] or x0 >= g["cat"] + 0.02:
                texts.append((i["cy"], x0, t))
                continue
            starts_left = x0 < g["cat_l"] - 0.004
            if starts_left and x1 <= g["cat_l"] + 0.01:
                rest = split_left(t, x0, i["w"], row)
                if rest:
                    row["theme"].append(rest)
                continue
            if not starts_left and x1 <= g["cat_r"] + 0.015:
                row["cat"].append(t)
                continue
            # 複数の列にまたがって1つに読まれた文字列
            hit = find_cat_inside(t, x0, i["w"], g)
            if hit:
                _, cat, st, en = hit
                row["cat"].append(cat)
                before, after = t[:st], t[en:]
                if starts_left and before.strip():
                    rest = split_left(before, x0, i["w"] * len(before) / max(len(t), 1), row)
                    if rest:
                        row["theme"].append(rest)
                if after.strip():
                    texts.append((i["cy"], x0 + i["w"] * en / max(len(t), 1), after.strip()))
            elif starts_left:
                rest = split_left(t, x0, i["w"], row)
                if rest:
                    (texts.append((i["cy"], x0, rest)) if x1 > g["cat_r"] + 0.015 else row["theme"].append(rest))
            else:
                cat, rest = split_cat_prefix(t)
                if cat:
                    row["cat"].append(cat)
                if rest:
                    texts.append((i["cy"], x0, rest))
        # 1つのセルに2行で書かれた内容は、上の行→下の行の順につなぐ
        texts.sort(key=lambda v: v[0])
        lines = []
        for v in texts:
            if lines and v[0] - lines[-1][0][0] <= 0.007:
                lines[-1].append(v)
            else:
                lines.append([v])
        for ln in lines:
            row["text"] += [v[2] for v in sorted(ln, key=lambda v: v[1])]
        out.append(row)
    return out


def left_by_position(left, g):
    no = "".join(c for c, x in left if x < g["b1"])
    mo = "".join(c for c, x in left if g["b1"] <= x < g["b2"])
    da = "".join(c for c, x in left if x >= g["b2"])
    return no, mo, da


FISCAL = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]


def left_splits(digits):
    """数字列を (No, 月, 日) に分ける全候補。(no, 月, 日, 減点) のリスト。"""
    out = []
    variants = [(digits, 0.0)]
    if len(digits) > 2:
        variants += [(digits[:-1], 0.6), (digits[1:], 0.6)]
    for ds, pen in variants:
        for nl in range(0, len(ds) - 1):
            for ml in (1, 2):
                dl = len(ds) - nl - ml
                if dl not in (1, 2):
                    continue
                no, mo, da = ds[:nl], ds[nl:nl + ml], ds[nl + ml:]
                if mo.startswith("0") or da.startswith("0") or no.startswith("0"):
                    continue
                m, d = int(mo), int(da)
                if 1 <= m <= 12 and 1 <= d <= 31:
                    out.append((no, m, d, pen))
    return out


def fiscal_index(m, d, late=False):
    k = FISCAL.index(m) + (12 if late else 0)
    return k * 31 + d


def solve_dates(rows):
    """各行の日付候補から、帳簿全体としてもっとも自然な並びを選ぶ（動的計画法）。

    rows: [{"cands": {(m, d): 重み}, ...}]  戻り値: [(m, d, late) or None]
    会計帳簿は日付順に書かれるので、後戻りや大きな飛びには減点を与える。
    """
    def trans(a, b):
        if a is None or b is None:
            return 0.0
        dlt = b - a
        if 0 <= dlt <= 31:
            return 0.0
        if 31 < dlt <= 62:
            return 0.6
        if dlt > 62:
            return 2.0
        return 1.5 if dlt >= -31 else 4.0

    prev = {None: (0.0, [])}
    for r in rows:
        states = {}
        for (m, d), wgt in r["cands"].items():
            for late in ((False, True) if m in (4, 5) else (False,)):
                states[(m, d, late)] = -wgt + (0.05 if late else 0)
        cur = {}
        if not states:
            # 候補なし: 直前の日付の位置を保ったまま通過
            for pk, (pc, path) in prev.items():
                cur[pk] = (pc + 1.0, path + [None])
        else:
            for st, emit in states.items():
                t = fiscal_index(*st)
                best = None
                for pk, (pc, path) in prev.items():
                    c = pc + emit + trans(pk, t)
                    if best is None or c < best[0]:
                        best = (c, path + [st])
                if t not in cur or best[0] < cur[t][0]:
                    cur[t] = best
        prev = cur
    return min(prev.values(), key=lambda v: v[0])[1]


# ---------- 複数パスの統合 ----------

def vote(cands):
    cands = [c for c in cands if c not in (None, "")]
    if not cands:
        return None
    cnt = Counter(cands)
    top = max(cnt.values())
    for c in cands:
        if cnt[c] == top:
            return c


def text_key(t):
    return re.sub(r"[\s　]", "", t).replace("x", "×").replace("X", "×").replace("・", "").replace(":", "").replace("-", "")


def vote_text_idx(cands):
    """(採用した候補の位置, 読みが割れたか) を返す。候補が無ければ (None, False)。"""
    idx = [i for i, c in enumerate(cands) if c]
    if not idx:
        return None, False
    keys = {i: text_key(cands[i]) for i in idx}
    cnt = Counter(keys.values())
    top = max(cnt.values())
    if top >= 2 or len(idx) == 1:
        for i in idx:
            if cnt[keys[i]] == top:
                return i, False
    best = max(idx, key=lambda i: sum(
        difflib.SequenceMatcher(None, keys[i], keys[j]).ratio() for j in idx if j != i))
    return best, True


def vote_text(cands):
    """(採用する文字列, 読みが割れたか) を返す。"""
    i, weak = vote_text_idx(cands)
    return (cands[i] if i is not None else ""), weak


def load_pass(name, fname):
    p = data_dir(f"ocr-{name}", fname.replace(".pdf", ".json"))
    return json.load(open(p)) if os.path.exists(p) else None


FIX_TEXT = [("晝", "書"), ("％", "%"), ("~", "〜"), ("～", "〜"), ("牣", "物"), ("新開", "新聞"), ("新闘", "新聞"),
            ("通情費", "通信費"), ("通言費", "通信費"), ("ガリリン", "ガソリン"), ("✕", "×")]


# 原本で小さな半角カナで書かれ、OCRが崩しやすい語の補正。
# いずれも原本画像を目で確認した表記で、崩れた側の文字列は日本語として成立しないものだけを対象にしている。
FIX_PHRASES = [
    (r"[「]?[ホボバパ]ーム[ヘハペベバ]?[ーソツ]*\s*[連運][宮呂写営]経[費資]", "ホームページ運営経費"),
    (r"伴つ", "伴う"),
    (r"[事手]務機器リー[人ス]料", "事務機器リース料"),
    (r"父通費", "交通費"),
    (r"[茶糸][果菓]子代", "茶菓子代"),
    (r"通[店后]費?", "通信費"),
    (r"通信費?\s*\(FAX・携帯[電聖]?話・[ルフ][レッ]?ッツ[先荒光発]使用料", "通信費(FAX・携帯電話・フレッツ光使用料"),
    (r"[ホポ]ス[ケテ][イィ][ツソン][リグ]?|爪人テイソリ", "ポスティング"),
    (r"ノ[リ山レロ]ハイタ[ーー]?\s*接[統続]料", "プロバイダ接続料"),
    (r"トメイン", "ドメイン"),
    (r"レソタルソーハー|[Uレ]ンタルサーハー", "レンタルサーバー"),
    (r"サーハー", "サーバー"),
    (r"ハリコン", "パソコン"),
    (r"ノリンター", "プリンター"),
    (r"貸料作成", "資料作成"),
    (r"[凶XＸ×以]政報告", "区政報告"),
    (r"凶民", "区民"), (r"凶議会", "区議会"),
    (r"振込[字芋]数料", "振込手数料"), (r"振込手数\s+料", "振込手数料"), (r"振\s+込手数料", "振込手数料"),
    (r"振込手数料[念弐][^)]{0,2}$", "振込手数料含む"), (r"振込手数料含$", "振込手数料含む"),
    (r"配[仲巾]代", "配布代"),
    (r"購人費", "購入費"), (r"視祭", "視察"), (r"聴寺に", "聴等に"), (r"作成寺に", "作成等に"),
    (r"[ボホポ]ス[ケテ]?[ィイ]ン\s*[グクリ]", "ポスティング"),
    (r"[XＸ×凶〆]議団", "区議団"), (r"[×X]民", "区民"), (r"レボート", "レポート"), (r"買金\(", "賃金("),
    (r"透料", "送料"), (r"携帯話", "携帯電話"), (r"含\s+む", "含む"),
    (r"[〆文]政報告", "区政報告"), (r"〆議団", "区議団"), (r"〆民", "区民"),
    (r"伴\s+う", "伴う"), (r"振込\s+手数料", "振込手数料"), (r"振込手\s+数料", "振込手数料"),
]


def clean_text(t, phrases=True):
    """表示用に整える。phrases=False なら語の補正（FIX_PHRASES）をかけず、読み取ったままに近い形を返す。"""
    t = norm(t)
    for a, b in FIX_TEXT:
        t = t.replace(a, b)
    if phrases:
        for a, b in FIX_PHRASES:
            t = re.sub(a, b, t)
    return t.lstrip(":;.,、。|｜「 ").strip()


def merge_ledger(fname):
    docs = [(n, load_pass(n, fname)) for n in PASSES]
    docs = [(n, d) for n, d in docs if d]
    geoms = {n: file_geometry(d["pages"]) for n, d in docs}
    npages = max(len(d["pages"]) for _, d in docs)
    merged = []
    for pi in range(npages):
        per = []
        for n, d in docs:
            if pi < len(d["pages"]):
                per.append((n, extract_rows(d["pages"][pi], geoms[n])))
        slots = []  # 行の位置(cy)でパス間を対応づける
        for n, rows in per:
            for r in rows:
                s = next((s for s in slots if abs(s["cy"] - r["cy"]) < 0.013), None)
                if not s:
                    s = {"cy": r["cy"], "by": {}}
                    slots.append(s)
                s["by"].setdefault(n, r)
        slots.sort(key=lambda s: s["cy"])
        for s in slots:
            s["page"] = pi + 1
            s["geoms"] = geoms
            merged.append(s)
    return merged, npages


def collect_amounts(slot, col):
    """各パスの読みを集めて (値, 票数) を票の多い順に返す。"""
    votes = Counter()
    order = []
    for n in PASSES:
        r = slot["by"].get(n)
        if not r or not r[col]:
            continue
        for k, v in enumerate(amount_candidates(" ".join(r[col]))):
            votes[v] += 1 if k == 0 else 0.4
            if v not in order:
                order.append(v)
    for n in PASSES:
        r = slot["by"].get(n)
        for alt in (r or {}).get("alt_" + col, []):
            for v in amount_candidates(alt)[:1]:
                votes[v] += 0.3
                if v not in order:
                    order.append(v)
    return sorted(order, key=lambda v: -votes[v]), votes


ROUND_TOL = 2  # 原本側の端数処理（按分の小数を持ったまま表示だけ丸めたExcel）で生じるずれ


def resolve_ledger(fname):
    slots, npages = merge_ledger(fname)
    rows = []
    for s in slots:
        R, rv = collect_amounts(s, "recv")
        P, pv = collect_amounts(s, "pay")
        B, bv = collect_amounts(s, "bal")
        rows.append({"slot": s, "R": R, "P": P, "B": B, "rv": rv, "pv": pv, "bv": bv})

    def combos(row, b0, tol=0):
        out = []
        bs = list(row["B"])
        for b in list(bs):
            if -b not in bs:
                bs.append(-b)
        for r in row["R"] + [0]:
            for p in row["P"] + [0]:
                if r == 0 and p == 0 and (row["R"] or row["P"]):
                    continue
                for b in bs:
                    err = abs(b0 + abs(r) - abs(p) - b)
                    if err <= tol:
                        score = row["rv"].get(r, 0) + row["pv"].get(p, 0) + row["bv"].get(b, 0.5) - err
                        out.append((score, abs(r), abs(p), b, err))
        return sorted(out, reverse=True)

    def strong(row):
        """受・払・残の読みが複数パスで揃っているか。"""
        ok = bool(row["B"]) and row["bv"][row["B"][0]] >= 2
        for col, v in (("R", "rv"), ("P", "pv")):
            if row[col] and row[v][row[col][0]] < 2:
                ok = False
        return ok

    entries = []
    b0 = 0
    for k, row in enumerate(rows):
        flags = []
        nxt = rows[k + 1] if k + 1 < len(rows) else None
        c = combos(row, b0)
        if c:
            _, r, p, b, _ = c[0]
        elif strong(row) and combos(row, b0, ROUND_TOL):
            _, r, p, b, _ = combos(row, b0, ROUND_TOL)[0]
            flags.append("source_rounding")
        else:
            r0 = abs(row["R"][0]) if row["R"] else 0
            p0 = abs(row["P"][0]) if row["P"] else 0
            chosen = None
            # A: 残を信じ、金額を差し引きから求める
            for b in row["B"] + [-x for x in row["B"]]:
                if nxt is None or combos(nxt, b, ROUND_TOL):
                    diff = b - b0
                    if diff == 0 and not (row["R"] or row["P"]):
                        chosen = (0, 0, b, None)
                        break
                    if diff < 0 and (row["P"] or not row["R"]):
                        chosen = (0, -diff, b, "amount_from_balance")
                        break
                    if diff > 0 and (row["R"] or not row["P"]):
                        chosen = (diff, 0, b, "amount_from_balance")
                        break
            # B: 受・払を信じ、残を計算し直す（読みが割れているときは、次の行とつながる候補を選ぶ）
            if not chosen and (r0 or p0):
                pairs = [(abs(r), abs(p)) for r in (row["R"] or [0]) for p in (row["P"] or [0])]
                for r1, p1 in pairs:
                    b = b0 + r1 - p1
                    if (r1 or p1) and (nxt is None or combos(nxt, b, ROUND_TOL)):
                        chosen = (r1, p1, b, "balance_recomputed")
                        break
            if not chosen:
                b = row["B"][0] if row["B"] else b0 + r0 - p0
                chosen = (r0, p0, b, "unverified")
            r, p, b, f = chosen
            if f:
                flags.append(f)
        entries.append({"row": row, "recv": r, "pay": p, "bal": b, "flags": flags})
        b0 = b
    return entries, npages


LEFT_PASSES = ["left-5x", "left-3x"]


def load_left(fname):
    """左3列専用パス（縦罫線の位置 + 1文字ごとの位置）を読み、ページごとに整える。"""
    out = []
    for name in LEFT_PASSES:
        d = load_pass(name, fname)
        if not d:
            continue
        good = []
        for p in d["pages"]:
            L = p.get("lines", [])
            if len(L) >= 4 and 0.03 < L[1] - L[0] < 0.06 and 0.015 < L[2] - L[1] < 0.04 and 0.015 < L[3] - L[2] < 0.04:
                good.append(L[:4])
        if not good:
            continue
        med = [sorted(g[k] for g in good)[len(good) // 2] for k in range(4)]
        pages = {}
        for p in d["pages"]:
            L = p.get("lines", [])
            ok = len(L) >= 4 and all(abs(L[k] - med[k]) < 0.01 for k in range(4))
            pages[p["page"]] = {"lines": L[:4] if ok else med, "chars": p.get("chars", [])}
        out.append(pages)
    return out


def left_columns(chars, lines):
    """1文字ごとの位置を罫線と照合し、(No, 月, 日) の数字列を返す。"""
    cols = ["", "", ""]
    for c in sorted(chars, key=lambda c: c["x0"]):
        ch = unicodedata.normalize("NFKC", c["c"])
        if not ch.isdigit():
            continue
        xc = (c["x0"] + c["x1"]) / 2
        if xc < lines[0] - 0.004 or xc > lines[3] + 0.002:
            continue
        k = 0 if xc < lines[1] else 1 if xc < lines[2] else 2
        cols[k] += ch
    return cols


def valid_md(mo, da):
    """月・日の数字列を検証する。罫線を「1」と読んだ余分な1文字は落として試す。"""
    def pick(sv, hi):
        for v in (sv, sv[:-1], sv[1:]) if len(sv) > 1 else (sv,):
            if v and not v.startswith("0") and len(v) <= 2 and 1 <= int(v) <= hi:
                return int(v)
        return None
    return (pick(mo, 12) if mo else None), (pick(da, 31) if da else None)


JP = r"[ぁ-んァ-ヶー一-龥々]"


def clean_theme(t):
    """「項目」欄（メモ）から、罫線や月日の数字を文字として読んだ雑音を除く。(除いた後, 元の読み) を返す。

    原本と見比べて確かめた型だけを対象にする:
      "m 請願・陳情" → "請願・陳情"（二重罫線が m / i / l / _ などに読まれる）
      "10 広報と区民意見の聴取等" → "広報と…"（日の数字が入りこむ）
      "_" "g" "_12" ")V" → 空欄（原本は空欄）
    "DV" "AI" "HP関連" のような略語は原本どおりなので残す。
    """
    s = (t or "").strip()
    while True:
        m = re.match(r"^(\S{1,4})\s+(?=\S)", s)
        if not m:
            break
        tok = m.group(1)
        if re.search(JP, tok):
            break
        if len(tok) == 1 or re.fullmatch(r"[a-z\d_|()\[\]'\".,:;・\-]+", tok) or (len(tok) <= 3 and re.search(r"[\d_|()\[\]'\".,:;]", tok)):
            s = s[m.end():]
        else:
            break
    s = re.sub(r"^[_|)\]'\".,:;・]+\s*\d{0,3}\s*(?=" + JP + ")", "", s)
    if s and not re.search(JP, s) and not (re.fullmatch(r"[A-Z]{2,6}", s) or re.fullmatch(r"[A-Za-z][A-Za-z ]{2,}", s)):
        s = ""
    return s, ((t or "").strip() if s != (t or "").strip() else "")


def text_suspicious(text):
    """「内容」欄の読みに、機械の読み違いとみられる形が残っているか（直さずに印を付けるための判定）"""
    t = (text or "").strip()
    return bool(
        len(t) <= 1                                     # 空、または1文字だけ
        or re.search(r"[_|\\]", t)                      # 罫線やカギ括弧を記号として読んだもの
        or re.match(r"^費\S", t)                        # 支出項目の欄の「費」がくっついたもの
        or re.match(r"^(務活動|務調査|査研究|議団)", t)  # 先頭の1文字が欠けたもの（政務… 調査… 区議団…）
        or re.search(r"\s[A-Za-z]$", t) or re.match(r"^[A-Za-z]\s+" + JP, t)
        or re.search(r"[A-Za-z]!" + JP + r"|\d{1,2}/\d{3,}", t))


def repair_nos(out):
    """領収書等No. の読み違いを、前後の並びから直す。

    帳簿は番号順に1ずつ増える。前後の行の番号が「行の数だけ」増えているのに、あいだの行だけ
    番号が外れている（または読めていない）ときに限り、あいだの番号を埋める。番号が飛ぶ・重なる帳簿には手を付けない。
    """
    rows = [e for e in out if e["kind"] == "expense"]
    nums = [int(e["no"]) if str(e["no"]).isdigit() else None for e in rows]
    fixed = 0
    for i, e in enumerate(rows):
        prev = [j for j in range(i - 1, max(-1, i - 9), -1) if nums[j] is not None][:4]
        nxt = [k for k in range(i + 1, min(len(rows), i + 9)) if nums[k] is not None][:4]
        want = None
        for j in prev:
            for k in nxt:
                if nums[k] - nums[j] == k - j:
                    want = nums[j] + (i - j)
                    break
            if want is not None:
                break
        if want is not None and nums[i] != want:
            e["noRaw"] = e["no"]
            e["no"] = str(want)
            e["flags"] = e["flags"] + ["no_inferred"]
            fixed += 1
    return fixed


def build_ledger(fname):
    entries, npages = resolve_ledger(fname)
    pre = []
    for e in entries:
        s = e["row"]["slot"]
        by = s["by"]
        cats, texts, raws, themes, lefts = [], [], [], [], []
        for n in PASSES:
            r = by.get(n)
            if not r:
                continue
            cats.append(cat_of(r["cat"]))
            texts.append(clean_text(" ".join(r["text"])))
            raws.append(clean_text(" ".join(r["text"]), phrases=False))
            themes.append(clean_text(" ".join(r["theme"])))
            lefts.append((sorted(r["left"], key=lambda t: t[1]), s["geoms"][n]))
        cat = vote(cats)
        ti, weak = vote_text_idx(texts)
        text = texts[ti] if ti is not None else ""
        raw = raws[ti] if ti is not None else ""
        theme, _ = vote_text(themes)
        if weak:
            e["flags"] = e["flags"] + ["text_uncertain"]
        if e["recv"] == 0 and e["pay"] == 0:
            continue  # 繰越などの金額のない行
        if re.search(r"(合計|累計|小計|総計)", text + theme) and not cat:
            continue
        is_income = e["recv"] > 0 and e["pay"] == 0

        # 月日の候補を全パスから集める
        cands = Counter()
        splits = []
        for left, g in lefts:
            if not left:
                continue
            no, mo, da = left_by_position(left, g)
            pos_ok = (mo.isdigit() and da.isdigit() and len(mo) <= 2 and len(da) <= 2
                      and not mo.startswith("0") and not da.startswith("0")
                      and 1 <= int(mo) <= 12 and 1 <= int(da) <= 31)
            if pos_ok:
                cands[(int(mo), int(da))] += 0.5
                splits.append((no, int(mo), int(da)))
            digits = "".join(c for c, _ in left)
            for no2, m2, d2, pen in left_splits(digits):
                if pos_ok and (m2, d2) == (int(mo), int(da)):
                    continue
                w = 0.2 - pen * 0.2
                if is_income and no2:
                    w -= 0.2  # 受入れの行には領収書No.が無い
                cands[(m2, d2)] += max(w, 0.05)
                splits.append((no2, m2, d2))
        pre.append({"e": e, "cat": cat, "text": text, "raw": raw if raw != text else "", "theme": theme, "is_income": is_income,
                    "cands": dict(cands), "splits": splits, "page": s["page"]})

    # 左3列専用パスの読み（罫線で列を確定できるので、こちらを強い根拠にする）
    left_docs = load_left(fname)
    by_page = defaultdict(list)
    for row in pre:
        by_page[row["page"]].append(row)
    for page, prow in by_page.items():
        cys = sorted(r["e"]["row"]["slot"]["cy"] for r in prow)
        gaps = sorted(b - a for a, b in zip(cys, cys[1:]) if b - a > 0.01)
        tol = max(0.012, min((gaps[len(gaps) // 2] if gaps else 0.039) * 0.5, 0.022))
        for row in prow:
            cy = row["e"]["row"]["slot"]["cy"]
            row["strong"] = Counter()
            row["nos"] = []
            for doc in left_docs:
                pg = doc.get(page)
                if not pg:
                    continue
                chars = [c for c in pg["chars"] if abs(c["y"] - cy) < tol]
                no, mo, da = left_columns(chars, pg["lines"])
                m, d = valid_md(mo, da)
                if m and d:
                    row["cands"][(m, d)] = row["cands"].get((m, d), 0) + 1.5
                    row["strong"][(m, d)] += 1
                elif d:
                    for mm in range(1, 13):  # 月が読めていない: 前後の並びから決める
                        row["cands"][(mm, d)] = row["cands"].get((mm, d), 0) + 0.35
                elif m:
                    row["cands"].setdefault((m, 0), 0.3)  # 日が読めていない
                if no and len(no) <= 4 and not no.startswith("0"):
                    row["nos"].append(no)

    path = solve_dates(pre)
    out = []
    for row, st in zip(pre, path):
        e = row["e"]
        flags = list(e["flags"])
        date, no = None, ""
        if st is None:
            flags.append("date_missing")
        else:
            m, d, late = st
            year = cfg()["ad"] + (1 if (m in (1, 2, 3) or late) else 0)
            date = f"{year}-{m:02d}-{max(d, 1):02d}"
            if d == 0:
                flags.append("day_unknown")
            elif not row["strong"].get((m, d)) and row["cands"][(m, d)] < 2.0:
                flags.append("date_uncertain")
            no = vote(row["nos"]) or vote([n for n, m2, d2 in row["splits"] if (m2, d2) == (m, d)]) or ""
        kind = "income" if row["is_income"] else "expense"
        if kind == "expense" and not row["cat"]:
            flags.append("category_missing")
        # 欄の外から入りこんだ文字を除く（元の読みは残す）
        theme, theme_raw = clean_theme(row["theme"])
        text, edge_raw = row["text"], ""
        if kind == "expense" and re.match(r"^費\s+\S", text):  # 支出項目の欄（「事 務 費」など）の最後の字
            edge_raw, text = text, re.sub(r"^費\s+", "", text)
        if theme_raw or edge_raw:
            flags.append("edge_noise")
        if (text_suspicious(text) or re.search(r"[\u3400-\u4dbf]", text + theme)) and "text_uncertain" not in flags:
            flags.append("text_uncertain")
        out.append({
            "no": "" if kind == "income" else no, "date": date,
            "kind": kind, "cat": row["cat"] if kind == "expense" else None,
            "theme": theme, "text": text, "raw": row["raw"],
            "themeRaw": theme_raw, "edgeRaw": edge_raw,
            "amount": e["pay"] if kind == "expense" else e["recv"],
            "bal": e["bal"], "page": row["page"], "flags": flags + (["phrase_fixed"] if row["raw"] else []),
        })
    # メモ欄の先頭に残った雑音: その帳簿でくり返し使われている言葉（3回以上）の前に、記号・数字・かな1文字が付いているもの。
    # 「教育・福祉政策」のように、前に付いているのが言葉である場合は原本どおりなので触らない。
    common = {t for t, n in Counter(e["theme"] for e in out if e["theme"]).items() if n >= 3 and len(t) >= 2}
    noise = re.compile(r"^(?:[^ぁ-んァ-ヶー一-龥々\u3400-\u4dbf]{1,3}|[ぁ-ん]\s+|\S?\d{1,2})$")
    for e in out:
        t = e["theme"]
        if not t or t in common:
            continue
        hit = max((c for c in common if t.endswith(c) and noise.match(t[:len(t) - len(c)])), key=len, default=None)
        if hit:
            e["themeRaw"] = e["themeRaw"] or t
            e["theme"] = hit
            if "edge_noise" not in e["flags"]:
                e["flags"] = e["flags"] + ["edge_noise"]
    repair_nos(out)
    return out, npages


# ---------- 収支報告書 ----------

def lead_amount(t):
    """「986,980 調査に伴う交通費等」→ (986980, '調査に伴う交通費等')"""
    m = re.match(r"^\s*([\d][\d,.:\s]*)(.*)$", t)
    if not m:
        return None, t
    a = amount_candidates(m.group(1))
    return (abs(a[0]) if a else None), m.group(2).strip()


def parse_report_pass(doc):
    items = []
    for p in doc["pages"][:1]:
        for i in p["items"]:
            j = dict(i)
            j["t"] = norm(i["t"])
            j["cx"] = i["x"] + i["w"] / 2
            j["cy"] = i["y"] + i["h"] / 2
            items.append(j)
    res = {"cats": {}, "notes": {}}

    y_in = next((i["cy"] for i in items if "収入" in i["t"] and i["x"] < 0.3), None)
    y_out = next((i["cy"] for i in items if re.search(r"2\s*支出", i["t"]) and i["x"] < 0.3), None)
    lab = [i for i in items if i["t"].replace(" ", "") == "政務活動費" and i["x"] < 0.35]
    if y_in is not None:
        lab = [i for i in lab if y_in - 0.005 < i["cy"] < (y_out or 1)]
    if lab:
        for i in sorted(items, key=lambda i: i["x"]):
            if abs(i["cy"] - lab[0]["cy"]) < 0.014 and i["x"] > 0.25 and re.match(r"\d", i["t"]):
                res["income"], _ = lead_amount(re.sub(r"円.*$", "", i["t"]))
                break

    rows = {}
    for i in items:
        if i["x"] > 0.34 or i["cy"] < (y_out or 0.3):
            continue
        t = i["t"].replace(" ", "")
        if t in ("合計", "計", "合"):
            rows.setdefault("合計", i["cy"])
            continue
        cat, r = match_cat(re.sub(r"[•･.]", "", t), floor=0.66)
        if cat and cat not in rows:
            rows[cat] = i["cy"]
    ys = sorted(rows.values())
    pitch = min((b - a for a, b in zip(ys, ys[1:]) if b - a > 0.02), default=0.04)
    for k, cy in rows.items():
        cell = [i for i in items if abs(i["cy"] - cy) < pitch * 0.48 and i["x"] > 0.34]
        amount, notes = None, []
        for i in sorted(cell, key=lambda i: i["x"]):
            if amount is None and i["x"] < 0.56 and re.match(r"\d", i["t"]) and abs(i["cy"] - cy) < 0.016:
                amount, rest = lead_amount(i["t"])
                if rest:
                    notes.append((i["cy"], i["x"] + i["w"], rest))
            else:
                notes.append((i["cy"], i["x"], i["t"]))
        if k == "合計":
            res["total"] = amount
            continue
        res["cats"][k] = amount
        notes.sort(key=lambda v: v[0])
        lines = []
        for v in notes:
            if lines and v[0] - lines[-1][0][0] <= 0.007:
                lines[-1].append(v)
            else:
                lines.append([v])
        txt = "".join("".join(v[2] for v in sorted(ln, key=lambda v: v[1])) for ln in lines)
        res["notes"][k] = clean_text(txt).lstrip(")）:：;. !！【#[").rstrip(".。 ")

    y_rem = next((i["cy"] for i in items if "残余" in i["t"] and i["x"] < 0.3), None)
    if y_rem is not None:
        c = [i for i in items if y_rem - 0.005 < i["cy"] < y_rem + 0.05 and re.search(r"\d", i["t"]) and "残余" not in i["t"]]
        for i in sorted(c, key=lambda i: i["cy"]):
            a = amount_candidates(re.sub(r"円.*$", "", i["t"]))
            if a:
                res["remainder"] = abs(a[0])
                break
    d = next((i["t"] for i in items if re.search(r"令和\s*\d+\s*年\s*\d+\s*月\s*\d+\s*日", i["t"]) and i["cy"] < 0.2), None)
    if d:
        m = re.search(r"令和\s*(\d+)\s*年\s*(\d+)\s*月\s*(\d+)\s*日", d)
        res["submitted"] = f"{2018 + int(m.group(1))}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return res


def build_report(fname):
    per = [parse_report_pass(d) for d in (load_pass(n, fname) for n in PASSES) if d]
    out = {"cats": {}, "notes": {}, "noteWeak": {}}
    for k in ("income", "total", "remainder", "submitted"):
        out[k] = vote([p.get(k) for p in per])
    for c in CATS:
        out["cats"][c] = vote([p["cats"].get(c) for p in per])
        cands = [p["notes"].get(c) or "" for p in per]
        cands = [n if re.search(r"[ぁ-んァ-ヶ一-龥]{2}", n) else "" for n in cands]  # 記号や1文字だけの読みは捨てる
        note, _ = vote_text(cands)
        out["notes"][c] = note
        out["noteWeak"][c] = bool(note) and len({text_key(n) for n in cands if n}) > 1
    # 検算: 項目の合計 = 合計欄。合わなければ、各パスの別候補で合うものを探す
    if out["total"] is not None and sum(v or 0 for v in out["cats"].values()) != out["total"]:
        for c in CATS:
            alts = {p["cats"].get(c) for p in per} - {None}
            for a in alts:
                trial = dict(out["cats"], **{c: a})
                if sum(v or 0 for v in trial.values()) == out["total"]:
                    out["cats"] = trial
                    break
    # 「0」は小さく薄いため読み落としやすい。他の合計が合計欄と一致していれば 0 とみなす
    if out["total"] is not None and sum(v or 0 for v in out["cats"].values()) == out["total"]:
        for c in CATS:
            if out["cats"][c] is None:
                out["cats"][c] = 0
    out["sum_ok"] = out["total"] is not None and None not in out["cats"].values() \
        and sum(out["cats"].values()) == out["total"]
    return out


# ---------- 全体 ----------

def load_members():
    members = []
    for line in open(data_dir("raw", "meta", "links.txt"), encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        name, *links = line.split("|")
        files = {"receipts": []}
        for l in links:
            label, f = l.split("=")
            if "syuusi" in f:
                files["report"] = f
            elif "tyoubo" in f:
                files["ledger"] = f
            else:
                files["receipts"].append({"label": label, "file": f})
        mid = re.match(r"r\d+_(\d+)_", files["report"]).group(1)
        members.append({"id": mid, "name": name, "kind": "会派" if int(mid) <= 3 else "議員", "files": files})
    return members


PDF_NUM = r"-?[\d,]+"


def pdf_text_rows(fname):
    """会計帳簿のPDFに正確な文字データが入っている場合（スキャンではなく、表計算ソフトから作られたPDF）、
    data/<年度>/pdftext/<名前>.json（scripts/pdftext.swift で書き出す）から行を組み立てる。無ければ None。
    1行は {no, m, d, cat, theme, text, amount, bal, income}。内容欄の折り返しは空白なしでつなぐ。"""
    p = data_dir("pdftext", fname.replace(".pdf", ".json"))
    if not os.path.exists(p):
        return None
    clean = lambda t: re.sub(r"\s+", " ", unicodedata.normalize("NFKC", t).replace("~", "〜")).strip()
    out = []
    for pg in json.load(open(p, encoding="utf-8"))["pages"]:
        buf, started = [], False
        for line in pg["text"].split("\n"):
            s = line.strip()
            if not started:  # 見出しの行を飛ばす
                if not re.match(r"^(\d+ )?\d{1,2} \d{1,2} ", s):
                    continue
                started = True
            if re.fullmatch(r"\d+", s) and not buf:  # ページ番号
                continue
            buf.append(s)
            if not re.search(rf"(?:^| ){PDF_NUM} {PDF_NUM}$", s):
                continue
            rec, buf = "\x01".join(buf), []
            mm = re.match(rf"^(?:(\d+) )?(\d{{1,2}}) (\d{{1,2}}) (.*) ({PDF_NUM}) ({PDF_NUM})$", rec, re.S)
            no, mo, dy, body, amt, bal = mm.groups()
            cat, theme, text = None, "", body
            for c in CATS:  # 支出項目（「事 務 費」のように字のあいだに空白があることがある）
                cm = re.search(r"[\s\x01]*".join(map(re.escape, c)) + r"(?=[\s\x01]|$)", body)
                if cm:
                    cat, theme, text = c, body[:cm.start()], body[cm.end():]
                    break
            join = lambda t: re.sub(r" ?\x01 ?", "", t).strip()
            out.append({"no": no or "", "m": int(mo), "d": int(dy), "cat": cat, "theme": clean(join(theme)), "text": clean(join(text)),
                        "amount": int(amt.replace(",", "")), "bal": int(bal.replace(",", "")),
                        "income": cat is None and "受け入れ" in body})
    return out


def apply_pdf_text(led, fname):
    """PDFの文字データがあれば、OCRで組み立てた行と1行ずつ突き合わせ、日付・支出項目・内容・メモ欄を文字データに合わせる。
    行数・金額・残高・No. がすべて一致したときだけ使う（どこかが合わなければ何もしない）。使ったら True。"""
    rows = pdf_text_rows(fname)
    if rows is None:
        return False
    bal = 0
    for r in rows:  # 文字データ自身の検算
        bal += r["amount"] if r["income"] else -r["amount"]
        if bal != r["bal"]:
            print(f"!! {fname}: PDFの文字データの残高が合いません（{r}）。文字データは使いません。")
            return False
    ok = len(rows) == len(led) and all(
        r["amount"] == e["amount"] and r["bal"] == e["bal"] and r["income"] == (e["kind"] == "income")
        and (r["income"] or r["no"] == str(e["no"])) for r, e in zip(rows, led))
    if not ok:
        print(f"!! {fname}: PDFの文字データとOCRの行が合いません（{len(rows)}行 / {len(led)}行）。文字データは使いません。")
        return False
    ad = cfg()["ad"]
    for r, e in zip(rows, led):
        if r["income"]:
            continue
        date = f"{ad + (1 if r['m'] in (1, 2, 3) else 0)}-{r['m']:02d}-{r['d']:02d}"
        changed = date != e["date"] or r["cat"] != e["cat"] or r["text"] != e["text"]
        if r["text"] != e["text"]:
            e["raw"] = e.get("raw") or e["text"]  # OCRの読みも残す
        e["date"], e["cat"], e["text"], e["theme"] = date, r["cat"], r["text"], r["theme"]
        for k in ("themeRaw", "edgeRaw", "noRaw"):  # 文字データで確かめられたので、OCRの補正の記録は外す
            e.pop(k, None)
        # 読み取りの不安・推定の印は、文字データで確かめられたので外す
        e["flags"] = [f for f in e["flags"] if f not in ("text_uncertain", "phrase_fixed", "edge_noise", "no_inferred", "category_missing",
                                                         "category_inferred", "date_missing", "day_unknown", "date_uncertain",
                                                         "amount_from_balance", "balance_recomputed", "unverified")]
        if changed:
            e["flags"].append("pdf_text")
    return True


def main():
    members = load_members()
    overrides_path = data_dir("overrides.json")
    overrides = json.load(open(overrides_path, encoding="utf-8")) if os.path.exists(overrides_path) else {}
    summary = []
    for m in members:
        rep = build_report(m["files"]["report"])
        led, npages = build_ledger(m["files"]["ledger"])
        # OCRが丸ごと失敗していると「0円どうしで一致」に見えてしまうので、空の結果は不一致として扱う
        ocr_empty = not led and rep.get("income") is None and rep.get("total") is None
        if ocr_empty:
            print(f"!! {m['id']} {m['name']}: OCR結果が空です。OCRをやり直してください。")
        ov = overrides.get(m["id"], {})
        pdf_ok = m["pdfText"] = apply_pdf_text(led, m["files"]["ledger"])
        if pdf_ok:
            print(f"   {m['id']} {m['name']}: 会計帳簿はPDFの文字データで照合しました（目で見て直した記録は使いません）")
        for k, v in ov.get("report", {}).items():
            if k == "cats":
                rep["cats"].update(v)
            else:
                rep[k] = v
        if "report" in ov:
            rep["sum_ok"] = sum(v or 0 for v in rep["cats"].values()) == rep["total"]
        for e in ([] if pdf_ok else led):
            fix = ov.get("text", {}).get(str(e["bal"]))
            if fix is not None and e["kind"] == "expense":
                e["raw"] = e.get("raw") or e["text"]  # 直す前の読みも残す
                e["text"] = fix
                e["flags"] = [f for f in e["flags"] if f != "text_uncertain"] + ["manual_fix"]
            # 日付を読み違えた行を、原本の画像で確かめた日付にする（キーは同じく「残」の金額）
            dfix = ov.get("date", {}).get(str(e["bal"]))
            if dfix is not None:
                assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", dfix), dfix
                e["date"] = dfix
                e["flags"] = [f for f in e["flags"] if f not in ("date_missing", "day_unknown", "date_uncertain")] + (["manual_fix"] if "manual_fix" not in e["flags"] else [])
            # 支出項目の欄が読めなかった行を、原本の画像で確かめた項目にする（キーは同じく「残」の金額）
            cfix = ov.get("cat", {}).get(str(e["bal"]))
            if cfix is not None and e["kind"] == "expense":
                assert cfix in CATS, cfix
                e["cat"] = cfix
                e["flags"] = [f for f in e["flags"] if f not in ("category_missing", "category_inferred")] + (["manual_fix"] if "manual_fix" not in e["flags"] else [])

        ledger_by_cat = Counter()
        income = 0
        for e in led:
            if e["kind"] == "expense":
                ledger_by_cat[e["cat"] or "不明"] += e["amount"]
            else:
                income += e["amount"]
        # 収支報告書の読み違いを、会計帳簿の集計で裏づけが取れる場合に限って補正する。
        # 補正した欄は fixedFromLedger / totalFixed / incomeFixed に記録し、画面にも表示する。
        rep["fixedFromLedger"] = []
        rep["totalFixed"] = rep["incomeFixed"] = False
        ledger_total = sum(v for k, v in ledger_by_cat.items() if k != "不明")
        n_round0 = sum(1 for e in led if "source_rounding" in e["flags"])
        tol = max(3, n_round0)
        # (a) 読めなかった欄（多くは「0」）: 帳簿の集計を入れる
        for c in CATS:
            if rep["cats"].get(c) is None:
                rep["cats"][c] = ledger_by_cat.get(c, 0)
                if ledger_by_cat.get(c, 0):
                    rep["fixedFromLedger"].append(c)
        cat_sum = sum(rep["cats"].values())
        # (b) 内訳の合計が合計欄と合わないとき
        if rep["total"] != cat_sum:
            if abs(cat_sum - ledger_total) <= tol:
                rep["total"] = cat_sum  # 合計欄の読み違い（余分な桁など）。内訳と帳簿が一致している
                rep["totalFixed"] = True
            elif rep["total"] is not None:
                trial = {c: ledger_by_cat.get(c, 0) if rep["cats"][c] != ledger_by_cat.get(c, 0) else rep["cats"][c] for c in CATS}
                if sum(trial.values()) == rep["total"]:
                    rep["fixedFromLedger"] += [c for c in CATS if trial[c] != rep["cats"][c]]
                    rep["cats"] = trial
        rep["sum_ok"] = rep["total"] is not None and sum(rep["cats"].values()) == rep["total"]
        # (c) 収入欄: 帳簿の受入れ合計が月24万円の倍数で、報告書の読みと違うとき
        if income and income % 240000 == 0 and rep["income"] != income:
            rep["income"] = income
            rep["incomeFixed"] = True
        # (d) 残余欄: 収入 − 支出 と合わないとき（支出が収入を超えると 0）
        if rep["income"] is not None and rep["total"] is not None:
            expect = max(rep["income"] - rep["total"], 0)
            if rep["remainder"] != expect:
                rep["remainderRead"] = rep["remainder"]
                rep["remainder"] = expect
        cat_check = {c: {"report": rep["cats"].get(c), "ledger": ledger_by_cat.get(c, 0)} for c in CATS}
        mism = [c for c in CATS if cat_check[c]["report"] != cat_check[c]["ledger"]]
        diff = {c: ledger_by_cat.get(c, 0) - (rep["cats"].get(c) or 0) for c in mism}
        n_round = sum(1 for e in led if "source_rounding" in e["flags"])
        flagged = [e for e in led if any(f in ("amount_from_balance", "balance_recomputed", "unverified",
                                              "category_missing", "date_missing") for f in e["flags"])]
        exact = rep["sum_ok"] and not mism and ledger_by_cat.get("不明", 0) == 0 and not ocr_empty
        rounding = (not exact and rep["sum_ok"] and ledger_by_cat.get("不明", 0) == 0 and not ocr_empty
                    and all(abs(v) <= max(3, n_round) for v in diff.values()))
        m["report"] = rep
        m["note"] = ov.get("note")
        m["ledger"] = {"pages": npages, "entries": led}
        m["checks"] = {
            "status": "exact" if exact else "rounding" if rounding else "mismatch",
            "reportSumOk": rep["sum_ok"],
            "ledgerExpense": sum(ledger_by_cat.values()),
            "ledgerIncome": income,
            "categoryMismatch": mism,
            "categoryDiff": diff,
            "sourceRoundingRows": n_round,
            "unknownCategory": ledger_by_cat.get("不明", 0),
            "flaggedRows": len(flagged),
            "allMatch": exact or rounding,
        }
        summary.append((m, cat_check, flagged))

    if "--report" in sys.argv:
        okc = 0
        for m, cc, flagged in summary:
            c, r = m["checks"], m["report"]
            okc += c["allMatch"]
            print(f"{m['id']} {m['name']:<10} 行{len(m['ledger']['entries']):>4} 収入 報告{r['income']} 帳簿{c['ledgerIncome']} | "
                  f"支出 報告{r['total']} 帳簿{c['ledgerExpense']} 残余{r['remainder']} | "
                  f"{'OK ' if c['status'] == 'exact' else '端数 ' if c['status'] == 'rounding' else 'NG '} 報告内訳{'○' if c['reportSumOk'] else '×'} "
                  f"不一致{c['categoryMismatch']} 要確認行{c['flaggedRows']}"
                  + (" [合計欄補正]" if r.get("totalFixed") else "") + (" [収入欄補正]" if r.get("incomeFixed") else "")
                  + (f" [残余 読み{r['remainderRead']}→計算{r['remainder']}]" if "remainderRead" in r else "")
                  + (f" [内訳補正{r['fixedFromLedger']}]" if r.get("fixedFromLedger") else ""))
            if "-v" in sys.argv and (c["status"] != "exact" or flagged):
                for k in c["categoryMismatch"]:
                    print(f"      {k}: 報告{cc[k]['report']} 帳簿{cc[k]['ledger']} 差{(cc[k]['ledger'] or 0) - (cc[k]['report'] or 0)}")
                for e in flagged[:40]:
                    print(f"      p{e['page']} {e['date']} {e['cat']} {e['amount']} 残{e['bal']} {e['flags']} {e['text'][:30]}")
        print(f"一致 {okc}/{len(summary)}  明細 {sum(len(m['ledger']['entries']) for m, _, _ in summary)} 行")
    if "--build" in sys.argv:
        export(summary)
    return summary


# ---------- サイト用データの書き出し ----------

CAT_DESC = {
    # 世田谷区政務活動費の交付に関する条例 別表（第9条関係）より
    "調査費": "会派又は議員が行う区政に関する調査研究及び調査委託に要する経費（調査委託料、交通費、宿泊費等）",
    "研究研修費": "会派又は議員が行う研究会、研修会等の実施に要する経費及び会派の所属議員等又は議員等が団体等が開催する研究会、研修会等に参加するために要する経費（会場費、機材借上費、講師謝礼、会費、交通費、宿泊費等）",
    "資料作成費": "会派又は議員が行う活動のために必要な資料の作成に要する経費（印刷費、翻訳料等）",
    "資料購入費": "会派又は議員が行う活動のために必要な図書、資料等の購入に要する経費（書籍購入費、新聞雑誌購読料、DVD・CD-ROM・ビデオテープ購入費等）",
    "広報広聴費": "会派又は議員が行う活動及び区の政策等について区民に報告するために要する経費並びに会派又は議員の活動及び区の政策等に対する区民の意見、要望等の聴取、区民相談等の活動に要する経費（広報紙等印刷費、送料、ホームページ運営経費、交通費、会場費、茶菓子代等）",
    "要請・陳情活動費": "会派又は議員が要請、陳情活動を行うために必要な経費（印刷費、通信費、交通費、宿泊費等）",
    "会議費": "会派又は議員が行う各種会議に要する経費並びに団体等が開催する意見交換会等各種会議への会派としての参加及び議員の参加に要する経費（会場費、機材借上費、交通費、印刷費等）",
    "事務費": "会派又は議員が行う活動に係る事務遂行に要する経費（事務用品購入費及びリース料、事務機器購入費及びリース料（パソコンに関するものを含む。）、事務所費、通信費等）",
    "人件費": "会派又は議員が行う活動を補助する職員の雇用に要する経費（給料、手当、社会保険料、賃金等）",
}
CAT_PLAIN = {
    "調査費": "区政について調べるための費用",
    "研究研修費": "勉強会や研修に出る・開くための費用",
    "資料作成費": "活動に使う資料をつくる費用",
    "資料購入費": "本や新聞など資料を買う費用",
    "広報広聴費": "区民に報告し、区民の声を聞くための費用",
    "要請・陳情活動費": "要請や陳情に行くための費用",
    "会議費": "会議を開く・参加するための費用",
    "事務費": "事務所・通信・事務用品などの費用",
    "人件費": "活動を手伝う職員を雇う費用",
}
FLAG_CODE = {"source_rounding": "r", "amount_from_balance": "b", "balance_recomputed": "b",
             "unverified": "u", "date_uncertain": "d", "day_unknown": "y", "date_missing": "x",
             "category_inferred": "c", "manual_fix": "m", "text_uncertain": "t", "phrase_fixed": "f",
             "edge_noise": "n", "no_inferred": "k", "pdf_text": "e"}

ROMA = [("kya", "きゃ"), ("kyu", "きゅ"), ("kyo", "きょ"), ("sha", "しゃ"), ("shu", "しゅ"), ("sho", "しょ"),
        ("sya", "しゃ"), ("syu", "しゅ"), ("syo", "しょ"), ("cha", "ちゃ"), ("chu", "ちゅ"), ("cho", "ちょ"),
        ("tya", "ちゃ"), ("tyu", "ちゅ"), ("tyo", "ちょ"), ("nya", "にゃ"), ("nyu", "にゅ"), ("nyo", "にょ"),
        ("hya", "ひゃ"), ("hyu", "ひゅ"), ("hyo", "ひょ"), ("mya", "みゃ"), ("myu", "みゅ"), ("myo", "みょ"),
        ("rya", "りゃ"), ("ryu", "りゅ"), ("ryo", "りょ"), ("gya", "ぎゃ"), ("gyu", "ぎゅ"), ("gyo", "ぎょ"),
        ("zya", "じゃ"), ("zyu", "じゅ"), ("zyo", "じょ"), ("bya", "びゃ"), ("byu", "びゅ"), ("byo", "びょ"),
        ("pya", "ぴゃ"), ("pyu", "ぴゅ"), ("pyo", "ぴょ"), ("shi", "し"), ("chi", "ち"), ("tsu", "つ"),
        ("ja", "じゃ"), ("ju", "じゅ"), ("jo", "じょ"), ("ji", "じ"), ("fu", "ふ"),
        ("ka", "か"), ("ki", "き"), ("ku", "く"), ("ke", "け"), ("ko", "こ"),
        ("sa", "さ"), ("si", "し"), ("su", "す"), ("se", "せ"), ("so", "そ"),
        ("ta", "た"), ("ti", "ち"), ("tu", "つ"), ("te", "て"), ("to", "と"),
        ("na", "な"), ("ni", "に"), ("nu", "ぬ"), ("ne", "ね"), ("no", "の"),
        ("ha", "は"), ("hi", "ひ"), ("hu", "ふ"), ("he", "へ"), ("ho", "ほ"),
        ("ma", "ま"), ("mi", "み"), ("mu", "む"), ("me", "め"), ("mo", "も"),
        ("ya", "や"), ("yu", "ゆ"), ("yo", "よ"), ("ra", "ら"), ("ri", "り"), ("ru", "る"), ("re", "れ"), ("ro", "ろ"),
        ("wa", "わ"), ("wo", "を"), ("ga", "が"), ("gi", "ぎ"), ("gu", "ぐ"), ("ge", "げ"), ("go", "ご"),
        ("za", "ざ"), ("zi", "じ"), ("zu", "ず"), ("ze", "ぜ"), ("zo", "ぞ"),
        ("da", "だ"), ("di", "ぢ"), ("du", "づ"), ("de", "で"), ("do", "ど"),
        ("ba", "ば"), ("bi", "び"), ("bu", "ぶ"), ("be", "べ"), ("bo", "ぼ"),
        ("pa", "ぱ"), ("pi", "ぴ"), ("pu", "ぷ"), ("pe", "ぺ"), ("po", "ぽ"),
        ("a", "あ"), ("i", "い"), ("u", "う"), ("e", "え"), ("o", "お")]


def romaji_to_kana(r, n_as_nn):
    """ファイル名のローマ字から検索用のひらがなを作る（表示には使わない）。"""
    out, i = "", 0
    while i < len(r):
        if r[i] == "n" and (i + 1 == len(r) or r[i + 1] not in "aiueoy" or r[i + 1] == "n" or n_as_nn):
            if not (n_as_nn and i + 1 < len(r) and r[i + 1] in "aiueoy" and (i == 0 or r[i - 1] == "n")):
                out += "ん"
                i += 2 if (i + 1 < len(r) and r[i + 1] == "n") else 1
                continue
        if i + 1 < len(r) and r[i] == r[i + 1] and r[i] not in "aiueon":
            out += "っ"
            i += 1
            continue
        for k, v in ROMA:
            if r.startswith(k, i):
                out += v
                i += len(k)
                break
        else:
            i += 1
    return out


def export(summary):
    sizes = {}
    sp = data_dir("raw", "meta", "sizes.tsv")
    if os.path.exists(sp):
        for line in open(sp):
            f, n = line.rstrip("\n").split("\t")
            sizes[f] = int(n) if n.isdigit() else None
    # 収支報告書の備考: 原本の画像を目で見て写したものがあれば、そちらを載せる（機械の読みは raw に残す）
    rn_path = data_dir("report-notes.json")
    rn = json.load(open(rn_path, encoding="utf-8")) if os.path.exists(rn_path) else {}
    rn_notes = rn.get("notes", {})
    note_key = lambda t: re.sub(r"[\s　、,，・･.。「」｢｣()（）\-ー−–—~〜:：]", "", unicodedata.normalize("NFKC", t or "")).lower()

    def report_cat(m, rep, c):
        machine = rep["notes"].get(c, "") if rep["cats"][c] else ""
        if m["id"] not in rn_notes:
            return dict({"amount": rep["cats"][c], "note": machine},
                        **({"weak": True} if rep.get("noteWeak", {}).get(c) and rep["cats"][c] else {}))
        seen = rn_notes[m["id"]].get(c, "")
        text, remark = (seen.get("text", ""), seen.get("remark")) if isinstance(seen, dict) else (seen, None)
        out = {"amount": rep["cats"][c], "note": text, "checked": True}
        if note_key(text) != note_key(machine):
            out["raw"] = machine  # 機械の読み取り（空のこともある）
        if remark:
            out["remark"] = remark
        return out

    # 区のページでPDFが別の版に差し替えられた報告（差し替え前の数字を残し、画面で知らせる）
    rv_path = data_dir("revisions.json")
    revisions = json.load(open(rv_path, encoding="utf-8")).get("members", {}) if os.path.exists(rv_path) else {}

    members = []
    for m, cc, _ in summary:
        rep, chk = m["report"], m["checks"]
        romas = set()
        for f in [m["files"]["report"], m["files"]["ledger"]] + [r["file"] for r in m["files"]["receipts"]]:
            mm = re.match(r"r\d+_\d+_([a-z]+?)_(?:syuusi|tyoubo|ryousyuu)", f)
            if mm:
                romas.add(mm.group(1))
        keys = set(romas)
        for r in romas:
            keys.add(romaji_to_kana(r, False))
            keys.add(romaji_to_kana(r, True))
        rc_map, rc_stat = receipts.build_map(data_dir(), [r["file"] for r in m["files"]["receipts"]], m["ledger"]["entries"])
        entries = []
        for k, e in enumerate(m["ledger"]["entries"]):
            row = [
                e["date"], 0 if e["kind"] == "expense" else 1,
                CATS.index(e["cat"]) if e["cat"] in CATS else -1,
                e["amount"], e["text"], e["theme"], e["no"], e["page"],
                "".join(sorted({FLAG_CODE[f] for f in e["flags"] if f in FLAG_CODE}
                               | ({"t"} if re.search(r"[\u3400-\u4dbf]", e["theme"] or "") else set()))),  # メモ欄にめずらしい漢字（読み違いの疑い）
            ]
            raw, rc = e.get("raw") or "", rc_map.get(k)
            # 欄の外の文字を除いた行: [メモ欄の元の読み, 内容欄の元の読み, No.の元の読み]
            was = [e.get("themeRaw") or "", e.get("edgeRaw") or "", e.get("noRaw") if "noRaw" in e else None]
            has_was = any(w for w in was[:2]) or was[2] is not None
            if raw or rc or has_was:
                row.append(raw)
            if rc or has_was:
                row.append(rc or 0)
            if has_was:
                row.append(was)
            entries.append(row)
        members.append({
            "id": m["id"], "key": m["name"].replace(" ", "").replace("　", ""), "name": m["name"], "kind": m["kind"],
            "search": sorted(keys),
            "headcount": max(1, round(rep["income"] / (240000 * cfg()["grantMonths"]))) if rep["income"] else 1,
            "income": rep["income"], "total": rep["total"], "remainder": rep["remainder"],
            "submitted": rep.get("submitted"),
            "cats": [report_cat(m, rep, c) for c in CATS],
            "files": {
                "report": m["files"]["report"], "ledger": m["files"]["ledger"],
                "ledgerPages": m["ledger"]["pages"],
                "receipts": [dict(r, bytes=sizes.get(r["file"]), **({"pages": rc_stat["pages"][k]} if rc_stat else {}))
                             for k, r in enumerate(m["files"]["receipts"])],
                **({"receiptMap": {k: rc_stat[k] for k in ("matched", "ratio", "label", "estimated", "numbered", "pinned", "reliable", "order", "byLabel")}} if rc_stat else {}),
            },
            "check": {
                "status": chk["status"], "diff": {str(CATS.index(k)): v for k, v in chk["categoryDiff"].items()},
                "roundingRows": chk["sourceRoundingRows"], "flaggedRows": chk["flaggedRows"],
                "ledgerExpense": chk["ledgerExpense"], "ledgerIncome": chk["ledgerIncome"],
                "reportFixedFromLedger": [CATS.index(c) for c in rep.get("fixedFromLedger", [])],
                "totalFixed": rep.get("totalFixed", False), "incomeFixed": rep.get("incomeFixed", False),
                **({"remainderRead": rep["remainderRead"]} if "remainderRead" in rep else {}),
                "note": m.get("note"),
                **({"pdfText": True} if m.get("pdfText") else {}),
            },
            "entries": entries,
            **({"revision": {k: v for k, v in revisions[m["id"]].items() if k != "name"}} if m["id"] in revisions else {}),
        })
    c = cfg()
    months = []
    y, mo = c["ad"], c["firstMonth"]
    while (y, mo) <= (c["ad"] + 1, 3):
        months.append(f"{y}-{mo:02d}")
        y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
    data = {
        "meta": {
            "year": YEAR, "fiscalYear": c["label"], "fiscalYearAD": c["ad"],
            "months": months, "monthlyGrant": 240000, "grantMonths": c["grantMonths"],
            "period": f"{c['ad']}年{c['firstMonth']}月〜{c['ad'] + 1}年3月",
            "sourcePage": source_page(), "docBase": doc_base(),
            "ordinanceUrl": "https://www.city.setagaya.lg.jp/02030/9880.html",
            "overviewUrl": "https://www.city.setagaya.lg.jp/02030/9879.html",
            "sourceCheckedAt": "2026-12-15",
            **({"reportNotesCheckedAt": rn["checkedAt"]} if rn.get("checkedAt") else {}),
            "categories": [{"name": c2, "plain": CAT_PLAIN[c2], "desc": CAT_DESC[c2]} for c2 in CATS],
        },
        "members": members,
    }
    out_dir = os.path.join(ROOT, "site", "data")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"seimu-{YEAR}.json")
    json.dump(data, open(out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"wrote {out} ({os.path.getsize(out) / 1024:.0f} KB)")
    # 画面が読み込む年度の一覧
    index = [{"year": k, "label": v["label"], "ad": v["ad"], "file": f"seimu-{k}.json"}
             for k, v in YEARS.items() if os.path.exists(os.path.join(out_dir, f"seimu-{k}.json"))]
    roster_path = os.path.join(ROOT, "data", "roster.json")
    roster = json.load(open(roster_path, encoding="utf-8")) if os.path.exists(roster_path) else None
    json.dump({"years": index, "roster": roster}, open(os.path.join(out_dir, "index.json"), "w", encoding="utf-8"), ensure_ascii=False)


if __name__ == "__main__":
    sel = sys.argv[sys.argv.index("--year") + 1] if "--year" in sys.argv else "r5"
    for yk in (list(YEARS) if sel == "all" else [sel]):
        YEAR = yk
        if not os.path.isdir(data_dir("ocr-5x")):
            print(f"[{yk}] OCR結果がありません。先に OCR を実行してください。")
            continue
        print(f"===== {YEARS[yk]['label']} =====")
        main()
