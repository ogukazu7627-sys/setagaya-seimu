// オープニング（約5秒）: このサイトで何ができるかを、3つの手順で見せる。
// - 出すのは、ホームを開いたときだけ。同じタブでは1回だけ（個別ページへの直リンクや、読み込み直しでは出さない）
// - 「動きを減らす」設定の人には出さない
// - 出ているあいだはスクロールを止める。「スキップ」・Esc でいつでも閉じられる
// - URL の末尾に ?opening=1 を付けると、いつでも出る（確認用）
(function () {
  var root = document.documentElement, KEY = "seimu-opening";
  var SHOW_MS = 4500, LEAVE_MS = 550;
  var home = /^(#\/?(r\d+\/?)?)?$/.test(location.hash);
  var force = /[?&]opening=1(&|$)/.test(location.search);
  var calm = !!window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var seen = false;
  try { seen = sessionStorage.getItem(KEY) === "1"; } catch (e) { /* 保存できない環境では毎回出る */ }
  if (!force && (!home || seen || calm)) return;

  root.classList.add("opening");
  try { sessionStorage.setItem(KEY, "1"); } catch (e) { /* 同上 */ }

  var done = false, behind = [];
  function finish() {
    if (done) return;
    done = true;
    clearTimeout(timer);
    document.removeEventListener("keydown", onKey);
    root.classList.add("opening-leave");
    setTimeout(function () {
      root.classList.remove("opening", "opening-leave");
      behind.forEach(function (el) { el.inert = false; });
      var el = document.getElementById("opening");
      if (el) el.remove();
    }, LEAVE_MS);
  }
  function onKey(e) { if (e.key === "Escape") finish(); }
  var timer = setTimeout(finish, SHOW_MS);
  document.addEventListener("keydown", onKey);
  document.addEventListener("DOMContentLoaded", function () {
    var el = document.getElementById("opening");
    if (!el) { finish(); return; }
    // うしろのページへ Tab キーで入れないようにする
    behind = [].slice.call(document.body.children).filter(function (n) { return n !== el && n.tagName !== "SCRIPT"; });
    if (!done) behind.forEach(function (n) { n.inert = true; });
    var skip = el.querySelector(".op-skip");
    if (skip) skip.addEventListener("click", finish);
  });
})();
