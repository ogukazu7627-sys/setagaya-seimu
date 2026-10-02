#!/usr/bin/env python3
"""サイトのアイコン類（favicon・ホーム画面のアイコン・OGP画像）を作る。

    python3 scripts/brand.py

絵はこのファイルの中の SVG / HTML で決めていて、Google Chrome（画面なしで動かす）で PNG に書き出す。
小さい大きさのアイコンは、512×512 で書き出したものを macOS の sips で縮めて作る。
作るもの（すべて site/ の下）:

    favicon.svg / favicon.ico        ブラウザのタブ
    apple-touch-icon.png             iPhone の「ホーム画面に追加」（180×180、角は iOS が丸める）
    img/icons/icon-192.png, icon-512.png                    Android などのアイコン
    img/icons/icon-maskable-192.png, icon-maskable-512.png  丸や角丸に切り抜かれる場面用（絵を内がわに寄せてある）
    manifest.webmanifest             アプリとして追加するときの名前・色・アイコンの指定
    ogp.png                          SNS などにリンクを貼ったときの画像（1200×630）

index.html の <head> にある指定（<link rel="icon"> や og:image など）と組で使う。
"""
import json
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
WORK = ROOT / ".build" / "brand"
BROWSERS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
]
SITE_URL = "https://seimu.civictech-setagaya.org/"
NAME = "せたがや 政務活動費まる見え"
SHORT = "政務活動費まる見え"
DESC = "世田谷区議会の政務活動費を、区が公開している収支報告書と会計帳簿から1件ずつ見られるようにした非公式の可視化サイトです。"
YELLOW, INK, PAPER, PLANE = "#ffd84a", "#0b0b0b", "#fcfcfb", "#f4f0e6"

# しるし: 書類を虫めがねでのぞく（ヘッダーのロゴと同じ絵を、小さくても見えるよう線を太くしたもの）。64×64 の枠に描く
MARK = f"""
<rect x="9" y="6" width="31" height="42" rx="5" fill="{PAPER}" stroke="{INK}" stroke-width="4"/>
<path d="M17 18h15M17 27h10" fill="none" stroke="{INK}" stroke-width="4" stroke-linecap="round"/>
<circle cx="39" cy="40" r="12" fill="{YELLOW}" stroke="{INK}" stroke-width="4"/>
<path d="M48.500 49.500l8.500 8.500" fill="none" stroke="{INK}" stroke-width="7" stroke-linecap="round"/>
"""


def icon_svg(pad: float, rounded: bool) -> str:
    """黄色い四角にしるしを置いたアイコン。pad はふちからの余白（0〜0.5）、rounded は角を丸めるか"""
    scale = 100 * (1 - 2 * pad) / 64
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="100%" height="100%">'
            f'<rect width="100" height="100" rx="{22 if rounded else 0}" fill="{YELLOW}"/>'
            f'<g transform="translate({pad * 100:.3f} {pad * 100:.3f}) scale({scale:.5f})">{MARK}</g></svg>')


# ヒーローと同じ線画（領収書と虫めがね）
ART = f"""
<svg viewBox="0 0 440 360" xmlns="http://www.w3.org/2000/svg">
  <circle cx="64" cy="62" r="20" fill="{PAPER}" stroke="{INK}" stroke-width="2.500"/>
  <path d="M57 54l7 9 7-9M64 63v11M57 65h14M57 70h14" fill="none" stroke="{INK}" stroke-width="2.500" stroke-linecap="round" stroke-linejoin="round"/>
  <g transform="rotate(-6 210 180)">
    <path d="M118 44h170a8 8 0 0 1 8 8v236l-14-10-14 10-14-10-14 10-14-10-14 10-14-10-14 10-14-10-14 10-14-10-14 10V52a8 8 0 0 1 8-8z" fill="{PAPER}" stroke="{INK}" stroke-width="2.500" stroke-linejoin="round"/>
    <path d="M138 78h76M138 104h118M138 126h118M138 148h96M138 170h118M138 192h70" stroke="{INK}" stroke-width="2.500" stroke-linecap="round"/>
    <path d="M232 78h36" stroke="{INK}" stroke-width="6" stroke-linecap="round"/>
    <path d="M138 226h130" stroke="{INK}" stroke-width="2.500" stroke-dasharray="2 7" stroke-linecap="round"/>
    <path d="M138 248h44M214 248h54" stroke="{INK}" stroke-width="5" stroke-linecap="round"/>
  </g>
  <circle cx="296" cy="214" r="62" fill="{PAPER}" fill-opacity=".55" stroke="{INK}" stroke-width="5"/>
  <path d="M262 196c8-16 26-24 44-20" fill="none" stroke="{INK}" stroke-width="2.500" stroke-linecap="round"/>
  <path d="M342 260l44 46" stroke="{INK}" stroke-width="14" stroke-linecap="round"/>
  <path d="M342 260l44 46" stroke="{YELLOW}" stroke-width="6" stroke-linecap="round"/>
</svg>"""

OGP_HTML = f"""<!doctype html><html lang="ja"><meta charset="utf-8"><style>
* {{ margin: 0; box-sizing: border-box; }}
html, body {{ width: 1200px; height: 630px; overflow: hidden; }}
body {{ background: {YELLOW}; color: {INK}; font-family: "Hiragino Sans", "Hiragino Kaku Gothic ProN", sans-serif; position: relative; }}
.brand {{ position: absolute; left: 72px; top: 60px; display: flex; align-items: center; gap: 16px; font-size: 30px; font-weight: 800; letter-spacing: .03em; }}
.brand svg {{ width: 56px; height: 56px; }}
h1 {{ position: absolute; left: 72px; top: 146px; font-size: 84px; font-weight: 800; line-height: 1.24; letter-spacing: .01em; }}
h1 span {{ background: linear-gradient(transparent 60%, {PAPER} 60%); }}
.sub {{ position: absolute; left: 72px; bottom: 54px; font-size: 28px; font-weight: 700; line-height: 1.5; }}
.sub small {{ display: block; font-size: 21px; font-weight: 600; color: #3a3a37; }}
.art {{ position: absolute; right: 8px; top: 96px; width: 520px; }}
.art svg {{ width: 100%; height: auto; display: block; }}
</style>
<div class="brand"><svg viewBox="0 0 64 64">{MARK}</svg>{NAME}</div>
<h1>区議会議員の<br><span>政務活動費</span>、<br>何に使われた？</h1>
<p class="sub">世田谷区議会の政務活動費を、領収書まで1件ずつ。<small>非公式サイト｜seimu.civictech-setagaya.org</small></p>
<div class="art">{ART}</div>
</html>"""


def browser() -> str:
    for b in BROWSERS:
        if Path(b).exists():
            return b
    sys.exit("Google Chrome が見つかりません（PNG の書き出しに使います）")


def shot(src: Path, out: Path, w: int, h: int, transparent: bool = False) -> None:
    """ページを w×h の PNG に書き出す"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    cmd = [browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
           "--no-first-run", "--no-default-browser-check", "--disable-extensions",
           f"--window-size={w},{h}", f"--screenshot={out}", f"--user-data-dir={WORK / 'profile'}"]
    if transparent:
        cmd.append("--default-background-color=00000000")
    try:
        subprocess.run(cmd + [src.as_uri()], check=True, capture_output=True, timeout=40)
    except subprocess.TimeoutExpired:
        pass  # 画像を書いたあと、Chrome が終了しないまま止まることがある（そのときは打ち切られる）。画像ができていればよい
    if not out.exists() or png_size(out) != (w, h):
        sys.exit(f"{out.name}: 書き出せませんでした（{w}×{h} のはず）")


def shrink(src: Path, out: Path, size: int) -> None:
    """512×512 の PNG を、小さい正方形に縮める（透明な部分はそのまま）"""
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["sips", "-z", str(size), str(size), str(src), "--out", str(out)], check=True, capture_output=True)
    if png_size(out) != (size, size):
        sys.exit(f"{out.name}: 大きさが {png_size(out)} になりました")


def png_size(p: Path) -> tuple[int, int]:
    b = p.read_bytes()
    return struct.unpack(">II", b[16:24])


def write_ico(out: Path, pngs: list[Path]) -> None:
    """PNG をそのまま入れた .ico を作る（16・32・48）"""
    blobs = [p.read_bytes() for p in pngs]
    head = struct.pack("<HHH", 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    entries = b""
    for p, blob in zip(pngs, blobs):
        w, h = png_size(p)
        entries += struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    out.write_bytes(head + entries + b"".join(blobs))


def main() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    icons = SITE / "img" / "icons"

    def render_icon(name: str, pad: float, rounded: bool) -> Path:
        src, out = WORK / f"{name}.html", WORK / f"{name}-512.png"
        src.write_text(f'<!doctype html><meta charset="utf-8"><style>html,body{{margin:0;width:100%;height:100%;background:transparent;overflow:hidden}}svg{{display:block}}</style>{icon_svg(pad, rounded)}', encoding="utf-8")
        shot(src, out, 512, 512, transparent=rounded)
        return out

    rounded = render_icon("rounded", 0.13, True)    # 角丸・まわりは透明（タブ、Android の通常のアイコン）
    square = render_icon("square", 0.15, False)     # 黄色いっぱい（iPhone のホーム画面。角は iOS が丸める）
    maskable = render_icon("maskable", 0.22, False)  # 丸や角丸に切り抜かれてもしるしが欠けないよう、内がわに寄せたもの
    # タブのアイコン
    (SITE / "favicon.svg").write_text(icon_svg(0.13, True).replace(' width="100%" height="100%"', ""), encoding="utf-8")
    small = []
    for s in (16, 32, 48):
        shrink(rounded, WORK / f"fav-{s}.png", s)
        small.append(WORK / f"fav-{s}.png")
    write_ico(SITE / "favicon.ico", small)
    # ホーム画面のアイコン
    shrink(square, SITE / "apple-touch-icon.png", 180)
    for s in (192, 512):
        shrink(rounded, icons / f"icon-{s}.png", s)
        shrink(maskable, icons / f"icon-maskable-{s}.png", s)
    (SITE / "manifest.webmanifest").write_text(json.dumps({
        "name": NAME, "short_name": SHORT, "description": DESC, "lang": "ja",
        "start_url": "./", "scope": "./", "display": "standalone",
        "background_color": YELLOW, "theme_color": PLANE,
        "icons": [
            {"src": "img/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "img/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "img/icons/icon-maskable-192.png", "sizes": "192x192", "type": "image/png", "purpose": "maskable"},
            {"src": "img/icons/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # リンクを貼ったときの画像
    (WORK / "ogp.html").write_text(OGP_HTML, encoding="utf-8")
    shot(WORK / "ogp.html", SITE / "ogp.png", 1200, 630)

    for p in [SITE / "favicon.svg", SITE / "favicon.ico", SITE / "apple-touch-icon.png", *sorted(icons.glob("*.png")), SITE / "manifest.webmanifest", SITE / "ogp.png"]:
        print(f"{p.relative_to(SITE)}  {p.stat().st_size:,} bytes" + (f"  {png_size(p)[0]}×{png_size(p)[1]}" if p.suffix == ".png" else ""))


if __name__ == "__main__":
    main()
