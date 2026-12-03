import CoreGraphics
import Foundation

let pid = Int(CommandLine.arguments[1])!
let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
let overlay = windows.first { window in
    guard window[kCGWindowOwnerPID as String] as? Int == pid,
          let bounds = window[kCGWindowBounds as String] as? [String: Any],
          let width = bounds["Width"] as? Double,
          let height = bounds["Height"] as? Double else { return false }
    return width >= 150 && height >= 150
}
if let overlay,
   let id = overlay[kCGWindowNumber as String] as? Int,
   let alpha = overlay[kCGWindowAlpha as String] as? Double, alpha > 0 {
    print(id)
}
