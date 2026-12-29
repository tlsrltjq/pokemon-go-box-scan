#if canImport(Vision)
import CoreVideo
import Foundation

/// Keeps the time of a scan. The capture sends up to 60 frames a second while something moves and none while nothing
/// does, so the newest one is looked at ten times a second and the others are let go at once.
final class ScanRunner {
    /// Called on the scan's own queue when the longest scan is reached.
    var limit: (() -> Void)?
    /// Called on the scan's own queue when a Pokémon's checklist or the number of pictures to be read changed.
    var changed: ((ScanState) -> Void)? {
        get { writer.changed }
        set { writer.changed = newValue }
    }
    /// Called on the scan's own queue when the screens can no longer be written: the phone's storage is full, say.
    var broken: (() -> Void)? {
        get { writer.broken }
        set { writer.broken = newValue }
    }

    private static let step: UInt64 = 1_000_000_000 / UInt64(ScanLimits.ticksPerSecond)
    /// A tick that comes late is made up for up to this many; after that the time in between is a gap.
    private static let catchUp = 3
    /// The game slides in over this app for a moment. Only what is on the screen after that is looked at.
    private static let settle: UInt64 = 400_000_000

    private let queue: DispatchQueue
    private let writer: ScanWriter
    private let timer: DispatchSourceTimer
    private let lock = NSLock()
    private var newest: CVPixelBuffer?
    private var received = 0
    private var reading = false
    private var resume: UInt64 = 0
    private var origin: UInt64?  // when tick 0 was, or would have been before the last break
    private var tick = 0
    private var unreadable = 0  // frames in a row

    init(folder: URL, manifest: Manifest, reader: ScreenReader = TextReader()) throws {
        queue = DispatchQueue(label: "boxscan.scan", qos: .userInitiated)
        writer = try ScanWriter(folder: folder, manifest: manifest, queue: queue, reader: reader)
        timer = DispatchSource.makeTimerSource(queue: queue)
        timer.schedule(deadline: .now(), repeating: .milliseconds(1000 / ScanLimits.ticksPerSecond),
                       leeway: .milliseconds(5))
        timer.setEventHandler { [weak self] in self?.look() }
        timer.resume()
    }

    /// Every captured frame, from any thread.
    func offer(_ buffer: CVPixelBuffer) {
        lock.lock()
        newest = buffer
        received += 1
        lock.unlock()
    }

    /// Read only while the game is in front. This app's own screens name the same values as the game's.
    func read(_ on: Bool) {
        queue.async { [self] in
            guard on != reading else { return }
            reading = on
            writer.behind = on
            writer.forget()
            if origin != nil { tick += ScanLimits.ticksPerSecond }  // keeps the stretches apart
            origin = nil
            resume = DispatchTime.now().uptimeNanoseconds + Self.settle
        }
    }

    func measure(_ change: @escaping (inout Measurements) -> Void) {
        queue.async { [self] in
            writer.measure(change)
            writer.saveManifest()
        }
    }

    func finish(to file: URL, completion: @escaping (Result<Manifest, Error>) -> Void) {
        timer.cancel()
        queue.async { [self] in
            reading = false
            lock.lock()
            let screens = received
            lock.unlock()
            writer.measure { $0.screens = screens }
            writer.finish(to: file, completion: completion)
        }
    }

    private func take() -> CVPixelBuffer? {
        lock.lock()
        defer { lock.unlock() }
        defer { newest = nil }
        return newest
    }

    private func look() {
        let now = DispatchTime.now().uptimeNanoseconds
        guard reading, now >= resume else { return }
        if let origin, now < origin + UInt64(tick) * Self.step { return }
        let buffer = take()
        if origin == nil {  // time starts with the first frame
            guard buffer != nil else { return }
            origin = now - UInt64(tick) * Self.step
        }
        let due = Int((now - origin!) / Self.step)
        if due - tick > Self.catchUp {
            let seconds = Double(due - tick) / Double(ScanLimits.ticksPerSecond)
            writer.measure {
                $0.pauses += 1
                $0.longestPause = max($0.longestPause, seconds)
            }
            tick = due
        }
        var screen: Screen?
        if let buffer {
            screen = Screen(buffer)
            let type = CVPixelBufferGetPixelFormatType(buffer)
            let code = String(decoding: [24, 16, 8, 0].map { UInt8(type >> $0 & 255) }, as: UTF8.self)
            let format = "\(CVPixelBufferGetWidth(buffer))×\(CVPixelBufferGetHeight(buffer)) \(code)"
            unreadable = screen == nil ? unreadable + 1 : 0
            let failed = unreadable > 1  // a single one: the capture was just closed
            writer.measure {
                $0.screenFormat = format
                if failed { $0.textError = "읽을 수 없는 화면 형식: \(format)" }
            }
        }
        while tick <= due {
            guard tick < ScanLimits.maxSeconds * ScanLimits.ticksPerSecond else {
                reading = false
                limit?()
                return
            }
            writer.tick(tick, screen)
            screen = nil
            tick += 1
        }
    }
}
#endif
