// 顔写真（縦長）から、顔がまんなかに来る正方形の画像を作る。丸いアイコン用。
//
//   swiftc -O scripts/avatar.swift -o .build/avatar
//   .build/avatar <入力の画像> <出力の.jpg> [一辺のピクセル数=96]
//
// - 顔の位置は macOS の Vision（顔の四角を見つける機能）で求める。だれの顔かは調べない
// - 顔の四角を中心に、頭ぜんたいが入る大きさの正方形を切り出す
// - 正方形が写真の外にはみ出すぶんは、写真のふちの色を引きのばして埋める（背景をのばす）
// - 顔が見つからないときは、写真の上がわを正方形に切る
// 標準出力に、結果を1行のJSONで出す（顔が見つかったか、切り出した位置、はみ出したピクセル数）
import CoreGraphics
import Foundation
import ImageIO
import Vision

func fail(_ msg: String) -> Never {
  FileHandle.standardError.write((msg + "\n").data(using: .utf8)!)
  exit(1)
}

let args = CommandLine.arguments
guard args.count >= 3 else { fail("usage: avatar <in> <out.jpg> [size]") }
let outSize = args.count > 3 ? (Int(args[3]) ?? 96) : 96

guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: args[1]) as CFURL, nil),
      let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else { fail("cannot read \(args[1])") }
let w = img.width, h = img.height
let rgb = CGColorSpaceCreateDeviceRGB()
let info = CGImageAlphaInfo.premultipliedLast.rawValue

// 元の画像を RGBA の配列にする（先頭が上の行）。透明な部分は白の上に重ねる
guard let sctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4, space: rgb, bitmapInfo: info) else { fail("context") }
sctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
sctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
sctx.draw(img, in: CGRect(x: 0, y: 0, width: w, height: h))
guard let sdata = sctx.data else { fail("data") }
let sp = sdata.bindMemory(to: UInt8.self, capacity: w * h * 4)

// 顔の四角をさがす（小さい写真でも見つかるよう、4倍に引きのばしてからさがす）
let k = 4
guard let big = CGContext(data: nil, width: w * k, height: h * k, bitsPerComponent: 8, bytesPerRow: w * k * 4, space: rgb, bitmapInfo: info) else { fail("context") }
big.interpolationQuality = .high
big.draw(sctx.makeImage()!, in: CGRect(x: 0, y: 0, width: w * k, height: h * k))
let req = VNDetectFaceRectanglesRequest()
try? VNImageRequestHandler(cgImage: big.makeImage()!, options: [:]).perform([req])
let faces = (req.results ?? []).sorted { $0.boundingBox.width * $0.boundingBox.height > $1.boundingBox.width * $1.boundingBox.height }

var cx = Double(w) / 2, cy = Double(w) / 2, side = Double(w)
var found = false
if let f = faces.first {
  let b = f.boundingBox // 0〜1、原点は左下
  let fw = Double(b.width) * Double(w), fh = Double(b.height) * Double(h)
  found = true
  cx = Double(b.midX) * Double(w)
  cy = (1 - Double(b.midY)) * Double(h) - fh * 0.10 // 髪のぶん、少し上へ寄せる
  side = max(fw, fh) * 1.70 // 頭ぜんたいと、まわりの少しの余白
}
let S = max(8, Int(side.rounded()))
let left = Int((cx - Double(S) / 2).rounded()), top = Int((cy - Double(S) / 2).rounded())

// 正方形に切り出す。写真の外は、いちばん近いふちの色でうめる
var buf = [UInt8](repeating: 255, count: S * S * 4)
for oy in 0..<S {
  let sy = min(max(top + oy, 0), h - 1)
  for ox in 0..<S {
    let sx = min(max(left + ox, 0), w - 1)
    let si = (sy * w + sx) * 4, di = (oy * S + ox) * 4
    buf[di] = sp[si]; buf[di + 1] = sp[si + 1]; buf[di + 2] = sp[si + 2]; buf[di + 3] = 255
  }
}
let crop: CGImage = buf.withUnsafeMutableBytes { p in
  CGContext(data: p.baseAddress, width: S, height: S, bitsPerComponent: 8, bytesPerRow: S * 4, space: rgb, bitmapInfo: info)!.makeImage()!
}

// 決まった大きさにそろえて JPEG で書き出す
guard let octx = CGContext(data: nil, width: outSize, height: outSize, bitsPerComponent: 8, bytesPerRow: outSize * 4, space: rgb, bitmapInfo: info) else { fail("context") }
octx.interpolationQuality = .high
octx.draw(crop, in: CGRect(x: 0, y: 0, width: outSize, height: outSize))
guard let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: args[2]) as CFURL, "public.jpeg" as CFString, 1, nil) else { fail("cannot write \(args[2])") }
CGImageDestinationAddImage(dest, octx.makeImage()!, [kCGImageDestinationLossyCompressionQuality: 0.9] as CFDictionary)
guard CGImageDestinationFinalize(dest) else { fail("cannot write \(args[2])") }

let pad = [max(0, -left), max(0, -top), max(0, left + S - w), max(0, top + S - h)]
print("{\"face\": \(found), \"faces\": \(faces.count), \"src\": [\(w), \(h)], \"square\": [\(left), \(top), \(S)], \"pad_ltrb\": \(pad)}")
