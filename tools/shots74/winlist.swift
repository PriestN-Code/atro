// 列出 Electron 視窗（id、標題、位置大小），給 shoot.py 用 screencapture -l 截視窗
import CoreGraphics
import Foundation
let l = CGWindowListCopyWindowInfo([.optionOnScreenOnly], kCGNullWindowID) as! [[String:Any]]
for w in l { let o = w["kCGWindowOwnerName"] as? String ?? ""; if o.contains("lectron") || o.contains("Atro") {
  let b = w["kCGWindowBounds"] as! [String:Any]
  print("\(w["kCGWindowNumber"]!)\t\(w["kCGWindowName"] ?? "")\t\(b["X"]!)\t\(b["Y"]!)\t\(b["Width"]!)\t\(b["Height"]!)") } }
