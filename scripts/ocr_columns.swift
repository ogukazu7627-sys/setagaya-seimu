// 会計帳簿の左端3列（領収書No.・月・日）を正しく切り分けるための専用パス。
// 画像から縦罫線の位置を検出し、OCR した文字を1文字ずつの位置つきで書き出す。
// 3列がくっついて「3510」(=No.3, 5月, 10日) のように読まれても、罫線との位置関係で列を決められる。
//
// 使い方:
//   swiftc -O scripts/ocr_columns.swift -o .build/ocr_columns
//   .build/ocr_columns <出力ディレクトリ> <会計帳簿PDF>...

import AppKit
import Foundation
import PDFKit
import Vision

let scale: CGFloat = CGFloat(Double(ProcessInfo.processInfo.environment["OCR_SCALE"] ?? "") ?? 5.0)

func render(_ page: PDFPage) -> CGImage? {
  let box = page.bounds(for: .mediaBox)
  let rot = page.rotation % 180 != 0
  let w = Int((rot ? box.height : box.width) * scale)
  let h = Int((rot ? box.width : box.height) * scale)
  guard
    let ctx = CGContext(
      data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
      space: CGColorSpaceCreateDeviceRGB(),
      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
  else { return nil }
  ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
  ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
  ctx.scaleBy(x: scale, y: scale)
  page.draw(with: .mediaBox, to: ctx)
  return ctx.makeImage()
}

/// 画像の左側(2%〜17%)で、縦方向に暗い画素が続く x 位置（=縦罫線）を探す。戻り値は 0〜1 の比率。
func verticalLines(_ img: CGImage) -> [Double] {
  let w = img.width, h = img.height
  guard let data = img.dataProvider?.data, let p = CFDataGetBytePtr(data) else { return [] }
  let bpr = img.bytesPerRow
  let x0 = Int(Double(w) * 0.02), x1 = Int(Double(w) * 0.17)
  let y0 = Int(Double(h) * 0.20), y1 = Int(Double(h) * 0.85)
  var dark = [Double](repeating: 0, count: x1 - x0)
  for x in x0..<x1 {
    var n = 0
    var y = y0
    while y < y1 {
      let o = y * bpr + x * 4
      if Int(p[o]) + Int(p[o + 1]) + Int(p[o + 2]) < 380 { n += 1 }
      y += 2
    }
    dark[x - x0] = Double(n) / Double((y1 - y0) / 2)
  }
  var lines: [Double] = []
  var i = 0
  while i < dark.count {
    if dark[i] > 0.55 {
      var j = i
      while j + 1 < dark.count && dark[j + 1] > 0.55 { j += 1 }
      lines.append(Double(x0 + (i + j) / 2) / Double(w))
      i = j + 1
    } else {
      i += 1
    }
  }
  // 二重線など近接する線はまとめる
  var merged: [Double] = []
  for l in lines {
    if let last = merged.last, l - last < 0.006 { merged[merged.count - 1] = (last + l) / 2 } else { merged.append(l) }
  }
  return merged
}

/// ページ全体を OCR し、左側（日の列の右端まで）にある文字を1文字ずつの位置つきで返す。
func leftChars(_ img: CGImage, right: Double) -> [[String: Any]] {
  let req = VNRecognizeTextRequest()
  req.recognitionLevel = .accurate
  req.recognitionLanguages = ["ja-JP", "en-US"]
  req.usesLanguageCorrection = false
  do { try VNImageRequestHandler(cgImage: img, options: [:]).perform([req]) } catch { return [] }
  var out: [[String: Any]] = []
  var n = 0
  for obs in req.results ?? [] {
    guard let c = obs.topCandidates(1).first else { continue }
    let b = obs.boundingBox
    if b.minX > right { continue }
    n += 1
    var idx = c.string.startIndex
    while idx < c.string.endIndex {
      let next = c.string.index(after: idx)
      let ch = c.string[idx]
      if !ch.isWhitespace, let bb = try? c.boundingBox(for: idx..<next) {
        let r = bb.boundingBox
        out.append([
          "c": String(ch), "i": n,
          "x0": (r.minX * 10000).rounded() / 10000, "x1": (r.maxX * 10000).rounded() / 10000,
          "y": ((1 - (r.minY + r.maxY) / 2) * 10000).rounded() / 10000,
        ])
      }
      idx = next
    }
  }
  return out
}

var args = Array(CommandLine.arguments.dropFirst())
let outDir = URL(fileURLWithPath: args.removeFirst())
try FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)
for path in args {
  let url = URL(fileURLWithPath: path)
  let name = url.deletingPathExtension().lastPathComponent
  let dest = outDir.appendingPathComponent(name + ".json")
  if FileManager.default.fileExists(atPath: dest.path) { continue }
  guard let doc = PDFDocument(url: url) else { continue }
  var pages: [[String: Any]] = []
  for i in 0..<doc.pageCount {
    autoreleasepool {
      guard let page = doc.page(at: i), let img = render(page) else { return }
      let lines = verticalLines(img)
      var entry: [String: Any] = ["page": i + 1, "lines": lines.map { ($0 * 10000).rounded() / 10000 }]
      // 左端から 4本の線 = [表の左端, No|月, 月|日, 日|項目]
      entry["chars"] = leftChars(img, right: lines.count >= 4 ? lines[3] + 0.004 : 0.14)
      pages.append(entry)
    }
  }
  let data = try JSONSerialization.data(
    withJSONObject: ["file": name + ".pdf", "pages": pages], options: [.sortedKeys])
  try data.write(to: dest)
  print("\(name)\t\(doc.pageCount)p")
}
