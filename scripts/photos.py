#!/usr/bin/env python3
"""議員の顔写真を、サイトで使う形にそろえる。

    python3 scripts/photos.py [写真のフォルダ]     # 省略時は ~/Downloads

写真のフォルダにある「<名前>.jpg / .jpeg / .png / .webp」（名前の空白はあってもなくてもよい）を、
サイトに出てくる議員（個人で報告している議員と、会派の所属議員）の名前と突き合わせ、
site/img/members/pNN.<拡張子> に写して、名前との対応を site/data/photos.json に書く。

- 顔を見て人を当てることはしない。ファイル名が名前と一致したものだけを使う
- 写真が見つからない人は一覧に出す（サイトでは、名前の1文字目を入れた枠になる）
- 画像そのものは加工しない（白黒にするなどの見た目は CSS 側で行う）
"""
import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
OUT = SITE / "img" / "members"
EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def key(name: str) -> str:
    """サイト側（app.js の photoKey）と同じ作り方: 全角半角をそろえ、空白を取る"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", name))


def names() -> list[str]:
    idx = json.loads((SITE / "data" / "index.json").read_text(encoding="utf-8"))
    found = {}
    for y in idx["years"]:
        d = json.loads((SITE / "data" / y["file"]).read_text(encoding="utf-8"))
        for m in d["members"]:
            if m["kind"] != "会派":
                found.setdefault(key(m["name"]), m["name"])
    for g in (idx.get("roster") or {}).get("groups", []):
        for n in g["members"]:
            found.setdefault(key(n), n)
    return sorted(found)


def main() -> None:
    src = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else Path.home() / "Downloads"
    files = {}
    for f in sorted(src.iterdir()):
        if f.is_file() and f.suffix.lower() in EXTS:
            files.setdefault(key(f.stem), f)
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    photos, missing = {}, []
    for i, k in enumerate(names(), 1):
        f = files.get(k)
        if not f:
            missing.append(k)
            continue
        ext = ".jpg" if f.suffix.lower() == ".jpeg" else f.suffix.lower()
        dst = OUT / f"p{i:02d}{ext}"
        shutil.copyfile(f, dst)
        photos[k] = dst.name
    (SITE / "data" / "photos.json").write_text(
        json.dumps({"base": "img/members/", "photos": photos}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"写真あり {len(photos)}人 / 写真なし {len(missing)}人（{src}）")
    for k in missing:
        print("  写真なし:", k)


if __name__ == "__main__":
    main()
