import AVKit
import CoreMedia
import SwiftUI
import UIKit

/// The small window over the game: a Picture in Picture "video" of what has been read. The system decides its place and
/// size; the user can drag it to another corner, pinch it, or push it off the edge. A new window opens in the corner
/// where the last one was; before that, at the top right.
///
/// The window is part of the captured screen, so its words must not look like the game's: no CP, no HP, no numbers.
final class StatusWindow: NSObject {
    enum Shape: String, CaseIterable, Identifiable {
        case side, small, strip, none
        var id: String { rawValue }
        var name: String {
            switch self {
            case .side: "세로 띠"
            case .small: "작은 창"
            case .strip: "가는 띠"
            case .none: "안 띄움"
            }
        }
        /// Only the proportions count. On a screen 390 points wide iOS 27 makes of them 36×368 for `side`, 269×103 for
        /// `small` and 366×36 for `strip`: no side is shorter than 96 unless the other would then be longer than some
        /// 368. So every wide window lies over the CP at the top or over the buttons at the bottom, and so does a square
        /// one. At the top left `side` ends before the names of the moves begin (some 53 points from the edge).
        var size: CGSize {
            switch self {
            case .side: CGSize(width: 36, height: 368)
            case .small, .none: CGSize(width: 220, height: 84)
            case .strip: CGSize(width: 480, height: 48)
            }
        }
    }

    /// Must be on the app's screen when the window opens.
    let view = LayerView()
    /// How it went, for the measurements: whether it opened and how large it was.
    var noted: ((_ state: String, _ size: String?) -> Void)?

    private var controller: AVPictureInPictureController?
    private var shape = Shape.none
    /// The system has said that it opened or why it could not.
    private var told = false
    private let queue = DispatchQueue(label: "boxscan.window", qos: .userInitiated)
    private var timer: DispatchSourceTimer?
    private var picture: CVPixelBuffer?  // on `queue`

    /// Called when a scan starts, while the app is in front: the window opens by itself when the user leaves the app.
    func prepare(_ shape: Shape) {
        close()
        self.shape = shape
        told = false
        guard shape != .none else { return }
        if AVPictureInPictureController.isPictureInPictureSupported() {
            let source = AVPictureInPictureController.ContentSource(sampleBufferDisplayLayer: view.display,
                                                                    playbackDelegate: self)
            let controller = AVPictureInPictureController(contentSource: source)
            controller.delegate = self
            controller.requiresLinearPlayback = true
            controller.canStartPictureInPictureAutomaticallyFromInline = true
            self.controller = controller
        } else {  // the simulator
            noted?("이 기기에서 지원하지 않음", nil)
        }

        // The window closes when its video stands still, so the same picture is sent again and again.
        let renderer = view.display.sampleBufferRenderer
        let timer = DispatchSource.makeTimerSource(queue: queue)
        timer.schedule(deadline: .now(), repeating: .milliseconds(200), leeway: .milliseconds(20))
        timer.setEventHandler { [weak self] in
            guard let sample = self?.picture.flatMap(Self.sample) else { return }
            if renderer.status == .failed || renderer.requiresFlushToResumeDecoding { renderer.flush() }
            renderer.enqueue(sample)
        }
        timer.resume()
        self.timer = timer
    }

    func show(_ state: ScanActivity.ContentState) {
        guard shape != .none else { return }
        let picture = StatusPicture.draw(state, shape)
        queue.async { self.picture = picture }
    }

    /// For when it does not open by itself. The app must be in front.
    func open() {
        controller?.startPictureInPicture()
        check()
    }

    /// Called when the window should have opened: notes it if the system does not say anything.
    func check() {
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in
            guard let self, let controller = self.controller, !self.told, !controller.isPictureInPictureActive
            else { return }
            let answer = controller.isPictureInPicturePossible ? "열 수 있다고 함" : "지금은 열 수 없다고 함"
            self.noted?("\(self.shape.name) 안 열림(\(answer))", nil)
        }
    }

    func close() {
        controller?.stopPictureInPicture()
        controller = nil
        timer?.cancel()
        timer = nil
        queue.async { self.picture = nil }
    }

    private static func sample(_ picture: CVPixelBuffer) -> CMSampleBuffer? {
        var format: CMVideoFormatDescription?
        CMVideoFormatDescriptionCreateForImageBuffer(allocator: nil, imageBuffer: picture, formatDescriptionOut: &format)
        guard let format else { return nil }
        var timing = CMSampleTimingInfo(duration: .invalid,
                                        presentationTimeStamp: CMClockGetTime(CMClockGetHostTimeClock()),
                                        decodeTimeStamp: .invalid)
        var sample: CMSampleBuffer?
        CMSampleBufferCreateReadyWithImageBuffer(allocator: nil, imageBuffer: picture, formatDescription: format,
                                                 sampleTiming: &timing, sampleBufferOut: &sample)
        guard let sample, let list = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: true),
              CFArrayGetCount(list) > 0 else { return sample }
        let first = unsafeBitCast(CFArrayGetValueAtIndex(list, 0), to: CFMutableDictionary.self)
        CFDictionarySetValue(first, Unmanaged.passUnretained(kCMSampleAttachmentKey_DisplayImmediately).toOpaque(),
                             Unmanaged.passUnretained(kCFBooleanTrue).toOpaque())
        return sample
    }

    final class LayerView: UIView {
        override class var layerClass: AnyClass { AVSampleBufferDisplayLayer.self }
        var display: AVSampleBufferDisplayLayer { layer as! AVSampleBufferDisplayLayer }
    }
}

extension StatusWindow: AVPictureInPictureControllerDelegate, AVPictureInPictureSampleBufferPlaybackDelegate {
    func pictureInPictureControllerDidStartPictureInPicture(_ controller: AVPictureInPictureController) {
        told = true
        noted?("\(shape.name) 열림", nil)
    }

    func pictureInPictureController(_ controller: AVPictureInPictureController,
                                    failedToStartPictureInPictureWithError error: any Error) {
        told = true
        noted?("\(shape.name) 열지 못함: \(error.described)", nil)
    }

    func pictureInPictureController(_ controller: AVPictureInPictureController,
                                    restoreUserInterfaceForPictureInPictureStopWithCompletionHandler
                                    completionHandler: @escaping (Bool) -> Void) {
        completionHandler(true)
    }

    // A live picture: no length, always playing, nothing to skip.
    func pictureInPictureController(_ controller: AVPictureInPictureController, setPlaying playing: Bool) {}

    func pictureInPictureControllerTimeRangeForPlayback(_ controller: AVPictureInPictureController) -> CMTimeRange {
        CMTimeRange(start: .negativeInfinity, duration: .positiveInfinity)
    }

    func pictureInPictureControllerIsPlaybackPaused(_ controller: AVPictureInPictureController) -> Bool { false }

    func pictureInPictureController(_ controller: AVPictureInPictureController,
                                    didTransitionToRenderSize newRenderSize: CMVideoDimensions) {
        noted?("\(shape.name) 열림", "\(newRenderSize.width)×\(newRenderSize.height)")
    }

    func pictureInPictureController(_ controller: AVPictureInPictureController, skipByInterval skipInterval: CMTime,
                                    completion completionHandler: @escaping () -> Void) {
        completionHandler()
    }
}

/// Draws the window's picture on the processor.
enum StatusPicture {
    private static let brown = UIColor(red: 0.56, green: 0.30, blue: 0, alpha: 1)
    private static let green = UIColor(red: 0.11, green: 0.48, blue: 0.25, alpha: 1)
    private static let ink = UIColor(red: 0.09, green: 0.13, blue: 0.15, alpha: 1)

    static func draw(_ state: ScanActivity.ContentState, _ shape: StatusWindow.Shape) -> CVPixelBuffer? {
        let scale: CGFloat = 3, size = shape.size
        let width = Int(size.width * scale), height = Int(size.height * scale)
        var buffer: CVPixelBuffer?
        CVPixelBufferCreate(nil, width, height, kCVPixelFormatType_32BGRA,
                            [kCVPixelBufferIOSurfacePropertiesKey: [:] as [String: Any]] as CFDictionary, &buffer)
        guard let buffer else { return nil }
        CVPixelBufferLockBaseAddress(buffer, [])
        defer { CVPixelBufferUnlockBaseAddress(buffer, []) }
        guard let context = CGContext(
            data: CVPixelBufferGetBaseAddress(buffer), width: width, height: height, bitsPerComponent: 8,
            bytesPerRow: CVPixelBufferGetBytesPerRow(buffer), space: CGColorSpace(name: CGColorSpace.sRGB)!,
            bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)
        else { return nil }
        context.translateBy(x: 0, y: CGFloat(height))
        context.scaleBy(x: scale, y: -scale)
        UIGraphicsPushContext(context)
        defer { UIGraphicsPopContext() }

        let ground = state.missed != nil ? brown : state.complete ? green : UIColor(Palette.teal)
        if shape == .side {
            side(state, size)
            return buffer
        }
        ground.setFill()
        UIRectFill(CGRect(origin: .zero, size: size))
        let strip = shape == .strip
        // The strip has room for some eleven letters beside its marks.
        let warning = strip ? state.missed.map { "앞: \($0) 빠짐" } : state.warning
        let late = strip ? "나중에 읽음" : ScanActivity.ContentState.lateWords
        let known = warning ?? state.name.map { state.complete ? "\($0) 다 읽음" : $0 }
            ?? (strip ? "상세 화면 열기" : "상세 화면을 열어 주세요")
        let title = state.late ? late : known
        let marks = CGRect(x: 10, y: strip ? 8 : 42, width: strip ? 240 : size.width - 20, height: strip ? 32 : 32)
        let line = strip ? CGRect(x: 264, y: 11, width: size.width - 274, height: 26)
            : CGRect(x: 12, y: 10, width: size.width - 24, height: 24)
        text(title, fitting(title, strip ? 20 : 18, line.width), .white, .left, line)
        let gap: CGFloat = 6, count = CGFloat(state.screens.count)
        let piece = (marks.width - gap * (count - 1)) / count
        for (index, screen) in state.screens.enumerated() {
            let box = CGRect(x: marks.minX + CGFloat(index) * (piece + gap), y: marks.minY, width: piece,
                             height: marks.height)
            let path = UIBezierPath(roundedRect: box.insetBy(dx: 1, dy: 1), cornerRadius: 6)
            if screen.read {
                UIColor(Palette.sun).setFill()
                path.fill()
            } else {
                UIColor.white.withAlphaComponent(0.55).setStroke()
                path.lineWidth = 1.5
                path.stroke()
            }
            text(screen.name, UIFont.systemFont(ofSize: 17, weight: screen.read ? .bold : .medium),
                 screen.read ? ink : .white, .center,
                 CGRect(x: box.minX, y: box.midY - 11, width: box.width, height: 22))
        }
        return buffer
    }

    /// The upright strip: a cell for each screen, from the top in the order in which they are looked at. It turns green as
    /// a whole when all are read. What the Pokémon before this one lacks stands above them on brown.
    ///
    /// It has no other words than the names of the screens, and signs: the moves of the game are right beside it, and
    /// these four words are the ones that are never taken for a move (fields.WINDOW_MARKS).
    private static func side(_ state: ScanActivity.ContentState, _ size: CGSize) {
        let all = CGRect(origin: .zero, size: size), end: CGFloat = 26  // the system cuts the ends to a point
        let ground = state.late ? UIColor(white: 0.32, alpha: 1) : state.complete ? green : UIColor(Palette.teal)
        ground.setFill()
        UIRectFill(all)
        if state.late { return sign("hourglass", 20, CGPoint(x: all.midX, y: all.midY)) }

        var room = all.insetBy(dx: 2, dy: end)
        if let missed = state.missed {
            let names = missed.split(separator: "·"), line: CGFloat = 19
            let block = CGRect(x: 0, y: 0, width: size.width, height: end + 24 + line * CGFloat(names.count) + 6)
            brown.setFill()
            UIRectFill(block)
            sign("arrow.uturn.backward", 15, CGPoint(x: all.midX, y: end + 9))
            for (index, name) in names.enumerated() {
                text(String(name), .systemFont(ofSize: 14, weight: .bold), .white, .center,
                     CGRect(x: 0, y: end + 24 + line * CGFloat(index), width: size.width, height: line))
            }
            room = CGRect(x: room.minX, y: block.maxY + 5, width: room.width, height: room.maxY - block.maxY - 5)
        }
        if state.complete { return sign("checkmark", 22, CGPoint(x: room.midX, y: room.midY)) }
        let gap: CGFloat = 4, count = CGFloat(state.screens.count)
        let piece = (room.height - gap * (count - 1)) / count
        for (index, screen) in state.screens.enumerated() {
            let box = CGRect(x: room.minX, y: room.minY + CGFloat(index) * (piece + gap), width: room.width,
                             height: piece)
            let path = UIBezierPath(roundedRect: box.insetBy(dx: 0.75, dy: 0.75), cornerRadius: 6)
            if screen.read {
                UIColor(Palette.sun).setFill()
                path.fill()
            } else {
                UIColor.white.withAlphaComponent(0.55).setStroke()
                path.lineWidth = 1.5
                path.stroke()
            }
            text(screen.name, .systemFont(ofSize: 14, weight: screen.read ? .bold : .medium),
                 screen.read ? ink : .white, .center, CGRect(x: 0, y: box.midY - 9, width: size.width, height: 18))
        }
    }

    private static func sign(_ name: String, _ size: CGFloat, _ middle: CGPoint) {
        let shape = UIImage.SymbolConfiguration(pointSize: size, weight: .bold)
        guard let image = UIImage(systemName: name, withConfiguration: shape)?
            .withTintColor(.white, renderingMode: .alwaysOriginal) else { return }
        image.draw(at: CGPoint(x: middle.x - image.size.width / 2, y: middle.y - image.size.height / 2))
    }

    /// A bold font of this size, or a smaller one when the words need more than this width.
    private static func fitting(_ words: String, _ size: CGFloat, _ width: CGFloat) -> UIFont {
        let font = UIFont.systemFont(ofSize: size, weight: .bold)
        let needed = (words as NSString).size(withAttributes: [.font: font]).width
        return needed <= width ? font : font.withSize(max(13, (size * width / needed).rounded(.down)))
    }

    private static func text(_ text: String, _ font: UIFont, _ colour: UIColor, _ alignment: NSTextAlignment,
                             _ box: CGRect) {
        let style = NSMutableParagraphStyle()
        style.alignment = alignment
        style.lineBreakMode = .byTruncatingTail
        (text as NSString).draw(in: box, withAttributes: [.font: font, .foregroundColor: colour,
                                                          .paragraphStyle: style])
    }
}

/// The window's picture inside the app: a preview, and what the system lifts out of the app.
struct StatusWindowPreview: UIViewRepresentable {
    let window: StatusWindow

    func makeUIView(context: Context) -> StatusWindow.LayerView { window.view }
    func updateUIView(_ view: StatusWindow.LayerView, context: Context) {}
}
