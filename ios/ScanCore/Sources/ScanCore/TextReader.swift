#if canImport(Vision)
import CoreML
import Foundation
import ImageIO
import Vision

/// The lines on one saved screen, a line of ocr.jsonl.
struct TextFrame: Codable, Equatable {
    var frame: Int
    var width: Int
    var height: Int
    var lines: [TextLine]
}

/// What reads the text of a saved screen. The tests also use one of their own.
protocol ScreenReader: AnyObject {
    var version: String { get }
    /// Why the chip that Vision chose could not read. Since then only the processor is used.
    var chipError: String? { get }
    func read(_ url: URL, frame: Int) throws -> TextFrame
}

/// Apple Vision on this device with the same settings as boxscan/platforms/mac/vision_ocr.swift. No network access.
final class TextReader: ScreenReader {
    private let request = VNRecognizeTextRequest()
    private(set) var chipError: String?

    init() {
        request.recognitionLevel = .accurate
        request.usesLanguageCorrection = false
        request.recognitionLanguages = ["ko-KR", "en-US"]
    }

    var version: String { "apple-vision-ko-en/rev\(request.revision)" }

    func read(_ url: URL, frame: Int) throws -> TextFrame {
        guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
              let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
            throw CocoaError(.fileReadCorruptFile)
        }
        do {
            try VNImageRequestHandler(cgImage: image, options: [:]).perform([request])
        } catch where chipError == nil {
            // Behind another app a chip can be closed to us; the processor never is.
            chipError = error.described
            for (stage, devices) in try request.supportedComputeStageDevices {
                let processor = devices.first { if case .cpu = $0 { true } else { false } }
                if let processor { request.setComputeDevice(processor, for: stage) }
            }
            try VNImageRequestHandler(cgImage: image, options: [:]).perform([request])
        }
        let width = Double(image.width), height = Double(image.height)
        let lines = (request.results ?? []).compactMap { found -> TextLine? in
            guard let text = found.topCandidates(1).first else { return nil }
            let box = found.boundingBox
            return TextLine(text: text.string, confidence: Double(text.confidence),
                            box: [Int(box.minX * width), Int((1 - box.maxY) * height),
                                  Int(box.width * width), Int(box.height * height)])
        }
        return TextFrame(frame: frame, width: image.width, height: image.height,
                         lines: lines.sorted { $0.box[1] < $1.box[1] })
    }
}

extension Error {
    /// With the names and numbers that a search for the cause needs.
    var described: String {
        let error = self as NSError
        let inner = (error.userInfo[NSUnderlyingErrorKey] as? NSError).map { " ← \($0.domain) \($0.code)" } ?? ""
        return "\(error.localizedDescription) (\(error.domain) \(error.code)\(inner))"
    }
}
#endif
