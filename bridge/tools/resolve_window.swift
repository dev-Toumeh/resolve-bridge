// Prints the window number of DaVinci Resolve's main window (the largest normal one).
// Build: swiftc -O tools/resolve_window.swift -o tools/resolve_window
import CoreGraphics
let all = (CGWindowListCopyWindowInfo([.optionAll, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]]) ?? []
let best = all.filter {
  ($0[kCGWindowOwnerName as String] as? String ?? "").contains("DaVinci Resolve") && ($0[kCGWindowLayer as String] as? Int ?? 1) == 0
}.max { a, b in
  func area(_ w: [String: Any]) -> Double {
    let r = w[kCGWindowBounds as String] as? [String: Double] ?? [:]
    return (r["Width"] ?? 0) * (r["Height"] ?? 0)
  }
  return area(a) < area(b)
}
if let n = best?[kCGWindowNumber as String] { print(n) } else { exit(1) }
