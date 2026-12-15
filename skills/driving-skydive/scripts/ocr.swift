import AppKit
import Foundation
import Vision

// usage: ocr <image.png> <originX> <originY> <widthPts> <heightPts>
// Prints one line per recognized text: x<TAB>y<TAB>confidence<TAB>text, with x,y the text center in screen points.
let args = CommandLine.arguments
guard args.count == 6, let ox = Double(args[2]), let oy = Double(args[3]), let w = Double(args[4]), let h = Double(args[5]) else {
    FileHandle.standardError.write("usage: ocr <image.png> <originX> <originY> <widthPts> <heightPts>\n".data(using: .utf8)!)
    exit(64)
}
guard let src = NSImage(contentsOf: URL(fileURLWithPath: args[1])),
      let cg = src.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    FileHandle.standardError.write("ocr: cannot load image \(args[1])\n".data(using: .utf8)!)
    exit(1)
}

// Skydive draws on a transparent overlay in either white or black text, so recognize the image
// composited on both backgrounds. The same string within 12pt of an earlier hit is a duplicate.
var seen: [(String, Int, Int)] = []
for bg in [CGColor(gray: 1, alpha: 1), CGColor(gray: 0, alpha: 1)] {
    let ctx = CGContext(data: nil, width: cg.width, height: cg.height, bitsPerComponent: 8, bytesPerRow: 0,
                        space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    let rect = CGRect(x: 0, y: 0, width: cg.width, height: cg.height)
    ctx.setFillColor(bg)
    ctx.fill(rect)
    ctx.draw(cg, in: rect)
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    try VNImageRequestHandler(cgImage: ctx.makeImage()!).perform([req])
    for obs in req.results ?? [] {
        guard let c = obs.topCandidates(1).first else { continue }
        let b = obs.boundingBox
        let x = Int(ox + b.midX * w), y = Int(oy + (1 - b.midY) * h)
        if seen.contains(where: { $0.0 == c.string && abs($0.1 - x) <= 12 && abs($0.2 - y) <= 12 }) { continue }
        seen.append((c.string, x, y))
        print("\(x)\t\(y)\t\(String(format: "%.2f", c.confidence))\t\(c.string)")
    }
}
