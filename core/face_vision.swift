// face_vision.swift — Apple Vision 臉部偵測（Reels 人臉置中用，由 core/face_detect.py 呼叫）
// 用法：face_vision <圖片路徑>…        或   face_vision -    （從 stdin 一行一個路徑）
// 輸出（stdout 一行 JSON）：{"ok":true,"engine":"vision","images":[{"path":…,"w":…,"h":…,"faces":[{"box":[x1,y1,x2,y2],"score":…}]}]}
//   box 是 0～1、左上原點、已依 EXIF 方向轉正後的座標（ImageIO 縮圖時套 transform）。
// 編譯：swiftc -O core/face_vision.swift -o runtime/bin/face_vision（face_detect.py 第一次用時自動編；編不了就 `swift core/face_vision.swift …` 直譯）
// 0.5.87 磨皮 BETA：環境變數 FACE_VISION_LM=1＝改用 VNDetectFaceLandmarksRequest（rev3，76 點），每張臉多 "lm"：
//   {contour, leftEye, rightEye, leftEyebrow, rightEyebrow, nose, outerLips}（每組 [[x,y],…]，0～1、左上原點，同 box）與 roll／yaw（弧度）。
//   core/skin.py 用它算臉橢圓與五官排除橢圓；沒設＝照舊只抓臉框（人臉置中、faces.json 不變）。
import Foundation
import Vision
import ImageIO
import CoreGraphics
import CoreML

func loadUpright(_ path: String, maxPx: Int = 1280) -> CGImage? {
    guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: path) as CFURL, nil) else { return nil }
    let opts: [CFString: Any] = [
        kCGImageSourceCreateThumbnailFromImageAlways: true,
        kCGImageSourceCreateThumbnailWithTransform: true,      // 套 EXIF 方向 → 轉正
        kCGImageSourceThumbnailMaxPixelSize: maxPx,
    ]
    return CGImageSourceCreateThumbnailAtIndex(src, 0, opts as CFDictionary)
}

// 2026-11-03 實測（macOS 26／M5）：預設走神經引擎（ANE）會報「Could not build inference plan - ANECF error」→ 失敗一次後整批改用 CPU
var forceCPU = ProcessInfo.processInfo.environment["FACE_VISION_CPU"] == "1"
func useCPU(_ r: VNRequest) {
    if #available(macOS 14.0, *) {
        if let devs = try? r.supportedComputeStageDevices, let c = devs[.main]?.first(where: { if case .cpu = $0 { return true }; return false }) { r.setComputeDevice(c, for: .main); return }
    }
    r.usesCPUOnly = true
}
let wantLM = ProcessInfo.processInfo.environment["FACE_VISION_LM"] == "1"
func newReq() -> VNImageBasedRequest {
    if wantLM { let q = VNDetectFaceLandmarksRequest(); q.revision = VNDetectFaceLandmarksRequestRevision3; return q }
    return VNDetectFaceRectanglesRequest()
}
func detect(_ img: CGImage) throws -> VNImageBasedRequest {
    let req = newReq()
    if forceCPU { useCPU(req) }
    do { try VNImageRequestHandler(cgImage: img, options: [:]).perform([req]); return req }
    catch {
        if forceCPU { throw error }
        forceCPU = true
        let r2 = newReq(); useCPU(r2)
        try VNImageRequestHandler(cgImage: img, options: [:]).perform([r2]); return r2
    }
}

var paths = Array(CommandLine.arguments.dropFirst())
if paths == ["-"] {
    paths = []
    while let line = readLine() { let t = line.trimmingCharacters(in: .whitespacesAndNewlines); if !t.isEmpty { paths.append(t) } }
}

var images: [[String: Any]] = []
for p in paths {
    autoreleasepool {
        var rec: [String: Any] = ["path": p]
        guard let img = loadUpright(p) else { rec["error"] = "cannot read"; rec["faces"] = []; images.append(rec); return }
        rec["w"] = img.width; rec["h"] = img.height
        var faces: [[String: Any]] = []
        do {
            let req = try detect(img)
            for o in (req.results as? [VNFaceObservation] ?? []) {
                let b = o.boundingBox            // 正規化、左下原點
                let x1 = max(0, Double(b.minX)), x2 = min(1, Double(b.maxX))
                let y1 = max(0, 1 - Double(b.maxY)), y2 = min(1, 1 - Double(b.minY))
                let r = { (v: Double) in (v * 10000).rounded() / 10000 }
                var fc: [String: Any] = ["box": [r(x1), r(y1), r(x2), r(y2)], "score": r(Double(o.confidence))]
                if wantLM, let l = o.landmarks {
                    func pts(_ g: VNFaceLandmarkRegion2D?) -> [[Double]] {
                        guard let g = g else { return [] }
                        return g.normalizedPoints.map { [r(Double(b.minX) + Double($0.x) * Double(b.width)), r(1 - (Double(b.minY) + Double($0.y) * Double(b.height)))] }
                    }
                    fc["lm"] = ["contour": pts(l.faceContour), "leftEye": pts(l.leftEye), "rightEye": pts(l.rightEye), "leftEyebrow": pts(l.leftEyebrow),
                                "rightEyebrow": pts(l.rightEyebrow), "nose": pts(l.nose), "outerLips": pts(l.outerLips)]
                    fc["roll"] = r(o.roll?.doubleValue ?? 0); fc["yaw"] = r(o.yaw?.doubleValue ?? 0)
                }
                faces.append(fc)
            }
        } catch { rec["error"] = "\(error)" }
        rec["faces"] = faces
        images.append(rec)
    }
}
let out: [String: Any] = ["ok": true, "engine": "vision", "images": images]
if let d = try? JSONSerialization.data(withJSONObject: out, options: []), let s = String(data: d, encoding: .utf8) { print(s) }
else { print("{\"ok\":false,\"error\":\"json\"}") }
