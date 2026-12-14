// PDF に埋め込まれた文字（テキストレイヤー）を、ページごとに JSON で書き出す。
// スキャン画像ではなく、表計算ソフトなどから直接作られたPDF（文字データが正確）に使う。
//
// 使い方:
//   swiftc -O scripts/pdftext.swift -o .build/pdftext
//   .build/pdftext <出力ディレクトリ> <PDF>...     # <出力>/<名前>.json に {"file", "pages": [{"page", "text"}]} を保存
import Foundation
import PDFKit

var args = Array(CommandLine.arguments.dropFirst())
let outDir = URL(fileURLWithPath: args.removeFirst())
try FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)
for path in args {
  let url = URL(fileURLWithPath: path)
  let name = url.deletingPathExtension().lastPathComponent
  guard let doc = PDFDocument(url: url) else {
    FileHandle.standardError.write("open failed: \(path)\n".data(using: .utf8)!)
    continue
  }
  var pages: [[String: Any]] = []
  for i in 0..<doc.pageCount {
    pages.append(["page": i + 1, "text": doc.page(at: i)?.string ?? ""])
  }
  let data = try JSONSerialization.data(withJSONObject: ["file": name + ".pdf", "pages": pages], options: [.sortedKeys])
  try data.write(to: outDir.appendingPathComponent(name + ".json"))
  print("\(name)\t\(doc.pageCount)p")
}
