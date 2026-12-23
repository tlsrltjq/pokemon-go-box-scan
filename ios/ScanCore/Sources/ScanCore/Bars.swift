import Foundation

/// An image in memory: RGBA, 4 bytes a pixel, rows from the top without padding.
struct Pixels {
    let width: Int
    let height: Int
    var bytes: [UInt8]

    init(width: Int, height: Int, bytes: [UInt8]? = nil) {
        self.width = width
        self.height = height
        self.bytes = bytes ?? [UInt8](repeating: 255, count: width * height * 4)
    }
}

/// The three bars of an appraisal on one frame, or the values that a tenth of a second is remembered by.
struct BarReading: Codable, Equatable {
    var tick: Int  // tenths of a second from the start of the scan
    var iv: [Int]  // attack, defense, stamina
    var distance: [Double]  // how far each bar's end is from the place of that value, in pixels
}

/// Reads the appraisal's IV bars, the same way and with the same numbers as boxscan/scan/ivbars.py. The computer
/// groups the readings again, so only the bars themselves have to agree (ScanCoreTests, cases.json).
enum Bars {
    static let referenceWidth = 332
    static let searchTop = 0.62, searchBottom = 0.92  // the part of the screen's height that holds the bars
    private static let barLeft = 34..<44, barRight = 150..<161
    private static let probes = [60, 96, 136]  // one place inside each of the three segments

    struct Bar: Equatable {
        var iv: Int
        var distance: Double
        var fillEnd: Int
    }

    private typealias Colour = (r: Int, g: Int, b: Int)

    /// The three bars, or nil when no appraisal is on this image (the bar part of a screen, referenceWidth wide).
    static func read(_ image: Pixels) -> [Bar]? {
        guard image.width == referenceWidth, image.height > 0 else { return nil }
        return image.bytes.withUnsafeBufferPointer { bytes in
            func pixel(_ x: Int, _ y: Int) -> Colour {
                let i = (y * image.width + x) * 4
                return (Int(bytes[i]), Int(bytes[i + 1]), Int(bytes[i + 2]))
            }
            var bands: [[(row: Int, span: Range<Int>)]] = []
            for y in 0..<image.height {
                guard probes.allSatisfy({ isFill(pixel($0, y)) || isTrack(pixel($0, y)) }),
                      let span = barSpan(image.width, { pixel($0, y) }) else { continue }
                if let last = bands.last?.last?.row, y - last <= 1 {
                    bands[bands.count - 1].append((y, span))
                } else {
                    bands.append([(y, span)])
                }
            }
            bands = bands.filter { $0.count >= 2 }
            guard bands.count == 3 else { return nil }
            return bands.map { band in
                let middle = band[band.count / 2]
                return readRow(middle.span) { pixel($0, middle.row) }
            }
        }
    }

    private static func isFill(_ p: Colour) -> Bool {
        let high = max(p.r, p.g, p.b)
        return high - min(p.r, p.g, p.b) > 70 && high > 150
    }

    private static func isTrack(_ p: Colour) -> Bool {
        let low = min(p.r, p.g, p.b)
        return max(p.r, p.g, p.b) - low < 20 && 195 <= low && low <= 232
    }

    private static func barSpan(_ width: Int, _ pixel: (Int) -> Colour) -> Range<Int>? {
        var runs: [Range<Int>] = []
        var start: Int?
        for x in 0...width {
            var dark = false
            if x < width {
                let p = pixel(x)
                dark = min(p.r, p.g, p.b) < 236
            }
            if dark, start == nil {
                start = x
            } else if !dark, var from = start {
                // Dividers on the empty track can be nearly white; bridge gaps of up to 2 px.
                if let last = runs.last, from - last.upperBound <= 2 { from = runs.removeLast().lowerBound }
                runs.append(from..<x)
                start = nil
            }
        }
        // The trainer figure and screen edges form other runs; keep the one in the bar's place.
        let spans = runs.filter { barLeft.contains($0.lowerBound) && barRight.contains($0.upperBound) }
        guard spans.count == 1 else { return nil }
        let coloured = spans[0].filter { isFill(pixel($0)) || isTrack(pixel($0)) }.count
        return Double(coloured) >= 0.8 * Double(spans[0].count) ? spans[0] : nil
    }

    private static func readRow(_ span: Range<Int>, _ pixel: (Int) -> Colour) -> Bar {
        let left = span.lowerBound, right = span.upperBound
        let third = Double(right - left) / 3

        func divider(near: Double) -> Int {
            var best = Int(near) - 4, brightest = -1
            for x in (Int(near) - 4)..<(Int(near) + 5) {
                let p = pixel(x), light = p.r + p.g + p.b
                if light > brightest { (best, brightest) = (x, light) }
            }
            return best
        }

        let first = divider(near: Double(left) + third), second = divider(near: Double(left) + 2 * third)
        let segments = [(left, first), (first + 1, second), (second + 1, right)]
        let fillEnd = (span.last { isFill(pixel($0)) }).map { $0 + 1 } ?? left
        var places = [Double(left)]
        for value in 1...15 {
            let (start, end) = segments[(value - 1) / 5]
            places.append(Double(start) + Double((value - 1) % 5 + 1) / 5 * Double(end - start))
        }
        var iv = 0
        for value in 1...15 where abs(places[value] - Double(fillEnd)) < abs(places[iv] - Double(fillEnd)) {
            iv = value
        }
        return Bar(iv: iv, distance: (abs(places[iv] - Double(fillEnd)) * 10).rounded() / 10, fillEnd: fillEnd)
    }
}

/// One stretch of an open appraisal with its settled values (boxscan/scan/ivbars.py group_windows).
struct Appraisal: Equatable {
    var start: Double
    var end: Double
    var iv: [Int]?

    private static let minStableSeconds = 0.5, maxGapSeconds = 0.5

    static func group(_ readings: [BarReading],
                      ticksPerSecond ticks: Double = Double(ScanLimits.ticksPerSecond)) -> [Appraisal] {
        var windows: [[BarReading]] = []
        for reading in readings {
            if let last = windows.last?.last, Double(reading.tick - last.tick) / ticks <= maxGapSeconds {
                windows[windows.count - 1].append(reading)
            } else {
                windows.append([reading])
            }
        }
        return windows.flatMap { split($0, ticks) }.map { settle($0, ticks) }
    }

    /// Swiping to the next Pokémon with the appraisal open changes the bars without closing them: every value that
    /// stays long enough is its own stretch.
    private static func split(_ window: [BarReading], _ ticks: Double) -> [[BarReading]] {
        var runs: [Range<Int>] = []
        var start = 0
        for i in 1...window.count
        where i == window.count || window[i].iv != window[i - 1].iv || window[i].tick - window[i - 1].tick != 1 {
            runs.append(start..<i)
            start = i
        }
        let stable = runs.filter { Double($0.count) >= minStableSeconds * ticks }
        let cuts = zip(stable, stable.dropFirst())
            .filter { window[$0.lowerBound].iv != window[$1.lowerBound].iv }.map(\.0.upperBound)
        return zip([0] + cuts, cuts + [window.count]).map { Array(window[$0..<$1]) }
    }

    private static func settle(_ window: [BarReading], _ ticks: Double) -> Appraisal {
        var best = 0..<0
        var start = 0
        for i in window.indices {
            if i > start, window[i].tick - window[i - 1].tick != 1 || window[i].iv != window[i - 1].iv { start = i }
            if i + 1 - start > best.count { best = start..<(i + 1) }
        }
        let settled = Double(best.count) / ticks >= minStableSeconds
        return Appraisal(start: Double(window[0].tick) / ticks, end: Double(window.last!.tick + 1) / ticks,
                         iv: settled ? window[best.lowerBound].iv : nil)
    }
}

/// The same sampling as the Mac's live capture (boxscan/scan/live.py).
enum ScanLimits {
    static let ticksPerSecond = 10
    static let maxSeconds = 600
    static let frameWidth = 720
}
