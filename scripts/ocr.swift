// 政務活動費PDF（スキャン画像）を macOS の Vision で OCR し、
// 文字列と位置（ページ左上原点・0〜1の比率）を JSON で書き出す。
//
// 使い方:
//   swiftc -O scripts/ocr.swift -o .build/ocr
//   .build/ocr <出力ディレクトリ> <PDF>...            # OCR結果を <出力>/<名前>.json に保存
//   .build/ocr --png <出力ディレクトリ> <PDF> <ページ番号(1始まり)>   # 目視確認用にPNGを書き出す

import AppKit
import Foundation
import PDFKit
import Vision

let env = ProcessInfo.processInfo.environment
// 72dpi × 倍率。既定 3.0 = 216dpi 相当（OCR_SCALE で変更可）
let scale: CGFloat = CGFloat(Double(env["OCR_SCALE"] ?? "") ?? 3.0)
let langCorrection = env["OCR_LANG_CORRECTION"] == "1"

func render(_ page: PDFPage) -> CGImage? {
  let box = page.bounds(for: .mediaBox)
  let rot = page.rotation % 180 != 0
  let w = Int((rot ? box.height : box.width) * scale)
  let h = Int((rot ? box.width : box.height) * scale)
  guard
    let ctx = CGContext(
      data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
      space: CGColorSpaceCreateDeviceRGB(),
      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
  else { return nil }
  ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
  ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
  ctx.scaleBy(x: scale, y: scale)
  page.draw(with: .mediaBox, to: ctx)
  return ctx.makeImage()
}

func ocr(_ image: CGImage) -> [[String: Any]] {
  let req = VNRecognizeTextRequest()
  req.recognitionLevel = .accurate
  req.recognitionLanguages = ["ja-JP", "en-US"]
  req.usesLanguageCorrection = langCorrection
  let handler = VNImageRequestHandler(cgImage: image, options: [:])
  do { try handler.perform([req]) } catch { return [] }
  var out: [[String: Any]] = []
  for obs in req.results ?? [] {
    guard let cand = obs.topCandidates(1).first else { continue }
    let b = obs.boundingBox  // 左下原点
    out.append([
      "t": cand.string,
      "x": (b.minX * 10000).rounded() / 10000,
      "y": ((1 - b.maxY) * 10000).rounded() / 10000,
      "w": (b.width * 10000).rounded() / 10000,
      "h": (b.height * 10000).rounded() / 10000,
      "c": (Double(cand.confidence) * 100).rounded() / 100,
    ])
  }
  return out
}

var args = Array(CommandLine.arguments.dropFirst())
if args.first == "--png" {
  let outDir = args[1]
  let url = URL(fileURLWithPath: args[2])
  let n = Int(args[3]) ?? 1
  guard let doc = PDFDocument(url: url), let page = doc.page(at: n - 1), let img = render(page)
  else {
    FileHandle.standardError.write("render failed\n".data(using: .utf8)!)
    exit(1)
  }
  let rep = NSBitmapImageRep(cgImage: img)
  let name = url.deletingPathExtension().lastPathComponent + "_p\(n).png"
  try rep.representation(using: .png, properties: [:])!.write(
    to: URL(fileURLWithPath: outDir).appendingPathComponent(name))
  print(name)
  exit(0)
}

let outDir = URL(fileURLWithPath: args.removeFirst())
try FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)
for path in args {
  let url = URL(fileURLWithPath: path)
  let name = url.deletingPathExtension().lastPathComponent
  let dest = outDir.appendingPathComponent(name + ".json")
  if FileManager.default.fileExists(atPath: dest.path) { continue }
  guard let doc = PDFDocument(url: url) else {
    FileHandle.standardError.write("open failed: \(path)\n".data(using: .utf8)!)
    continue
  }
  var pages: [[String: Any]] = []
  for i in 0..<doc.pageCount {
    // ページごとに解放しないと、画像のメモリが溜まり続ける
    autoreleasepool {
      guard let page = doc.page(at: i), let img = render(page) else { return }
      pages.append([
        "page": i + 1, "width": img.width, "height": img.height,
        "embeddedText": (page.string ?? "").count,
        "items": ocr(img),
      ])
    }
  }
  let data = try JSONSerialization.data(
    withJSONObject: ["file": name + ".pdf", "pages": pages], options: [.sortedKeys])
  try data.write(to: dest)
  print("\(name)\t\(doc.pageCount)p")
}
