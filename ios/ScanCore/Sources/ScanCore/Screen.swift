#if canImport(Vision)
import Accelerate
import CoreVideo
import Foundation
import ImageIO
import UniformTypeIdentifiers

/// A captured screen, ScanLimits.frameWidth wide. Everything here runs on the processor: an app behind another one may
/// not use the graphics chip.
struct Screen {
    let pixels: Pixels
    let space: CGColorSpace

    init(pixels: Pixels, space: CGColorSpace = CGColorSpace(name: CGColorSpace.sRGB)!) {
        self.pixels = pixels
        self.space = space
    }

    /// The phone gives "420f", a brightness plane with a colour plane half its size.
    init?(_ buffer: CVPixelBuffer) {
        guard let full = Pixels(buffer) else { return nil }
        pixels = full.width == ScanLimits.frameWidth
            ? full : full.scaled(rows: 0..<full.height, toWidth: ScanLimits.frameWidth)
        let primaries = CVBufferCopyAttachment(buffer, kCVImageBufferColorPrimariesKey, nil) as? String
        let wide = primaries == kCVImageBufferColorPrimaries_P3_D65 as String
        space = CGColorSpace(name: wide ? CGColorSpace.displayP3 : CGColorSpace.sRGB)!
    }

    var bars: [Bars.Bar]? {
        let rows = Int(Double(pixels.height) * Bars.searchTop)..<Int(Double(pixels.height) * Bars.searchBottom)
        return Bars.read(pixels.scaled(rows: rows, toWidth: Bars.referenceWidth))
    }

    /// Saved in sRGB, because the computer reads the colours of the mega level icons from the picture.
    func save(to url: URL) throws {
        guard let image = pixels.image(in: space),
              let context = CGContext(data: nil, width: image.width, height: image.height, bitsPerComponent: 8,
                                      bytesPerRow: image.width * 4, space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                      bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else {
            throw CocoaError(.fileWriteUnknown)
        }
        context.draw(image, in: CGRect(x: 0, y: 0, width: image.width, height: image.height))
        let jpeg = NSMutableData()  // first in memory: only writing it as a whole tells why it cannot be written
        guard let copy = context.makeImage(),
              let made = CGImageDestinationCreateWithData(jpeg, UTType.jpeg.identifier as CFString, 1, nil)
        else { throw CocoaError(.fileWriteUnknown) }
        CGImageDestinationAddImage(made, copy, [kCGImageDestinationLossyCompressionQuality: 0.75] as CFDictionary)
        guard CGImageDestinationFinalize(made) else { throw CocoaError(.fileWriteUnknown) }
        try (jpeg as Data).write(to: url)
    }

    /// A small copy in grey, to tell whether the screen changed (platforms/mac/window_capture.swift).
    var thumbnail: [UInt8] {
        let step = max(1, pixels.width / 90), columns = pixels.width / step
        return pixels.bytes.withUnsafeBufferPointer { bytes in
            (0..<pixels.height / step).flatMap { row in
                (0..<columns).map { column in
                    var sum = 0
                    for y in stride(from: row * step, to: (row + 1) * step, by: 2) {
                        for x in stride(from: column * step, to: (column + 1) * step, by: 2) {
                            let i = (y * pixels.width + x) * 4
                            sum += Int(bytes[i]) + 2 * Int(bytes[i + 1]) + Int(bytes[i + 2])
                        }
                    }
                    let samples = ((step + 1) / 2) * ((step + 1) / 2)
                    return UInt8(sum / (4 * samples))
                }
            }
        }
    }

    /// Fewer than 0.2 % of the small copy's pixels moved by more than 24 levels. Bars filling in move about 1 %.
    static func same(_ a: [UInt8], _ b: [UInt8]) -> Bool {
        guard a.count == b.count, !a.isEmpty else { return false }
        return zip(a, b).filter { abs(Int($0) - Int($1)) > 24 }.count * 500 < a.count
    }
}

extension Pixels {
    init?(_ buffer: CVPixelBuffer) {
        CVPixelBufferLockBaseAddress(buffer, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(buffer, .readOnly) }
        self.init(width: CVPixelBufferGetWidth(buffer), height: CVPixelBufferGetHeight(buffer))
        let none = vImage_Flags(kvImageNoFlags)

        func plane(_ index: Int) -> vImage_Buffer {
            vImage_Buffer(data: CVPixelBufferGetBaseAddressOfPlane(buffer, index),
                          height: vImagePixelCount(CVPixelBufferGetHeightOfPlane(buffer, index)),
                          width: vImagePixelCount(CVPixelBufferGetWidthOfPlane(buffer, index)),
                          rowBytes: CVPixelBufferGetBytesPerRowOfPlane(buffer, index))
        }

        var done = false
        switch CVPixelBufferGetPixelFormatType(buffer) {
        case kCVPixelFormatType_32BGRA:
            withBuffer { target in
                var source = vImage_Buffer(data: CVPixelBufferGetBaseAddress(buffer), height: target.height,
                                           width: target.width, rowBytes: CVPixelBufferGetBytesPerRow(buffer))
                done = vImagePermuteChannels_ARGB8888(&source, &target, [2, 1, 0, 3], none) == kvImageNoError
            }
        case kCVPixelFormatType_420YpCbCr8BiPlanarFullRange:
            done = convert(plane(0), plane(1), buffer, vImage_YpCbCrPixelRange(
                Yp_bias: 0, CbCr_bias: 128, YpRangeMax: 255, CbCrRangeMax: 255, YpMax: 255, YpMin: 0,
                CbCrMax: 255, CbCrMin: 0))
        case kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange:
            done = convert(plane(0), plane(1), buffer, vImage_YpCbCrPixelRange(
                Yp_bias: 16, CbCr_bias: 128, YpRangeMax: 235, CbCrRangeMax: 240, YpMax: 255, YpMin: 0,
                CbCrMax: 255, CbCrMin: 0))
        default:
            break
        }
        if !done { return nil }
    }

    private mutating func convert(_ luma: vImage_Buffer, _ chroma: vImage_Buffer, _ buffer: CVPixelBuffer,
                                  _ range: vImage_YpCbCrPixelRange) -> Bool {
        let matrix = CVBufferCopyAttachment(buffer, kCVImageBufferYCbCrMatrixKey, nil) as? String
        let old = matrix == kCVImageBufferYCbCrMatrix_ITU_R_601_4 as String
        var (luma, chroma, range, rule) = (luma, chroma, range, vImage_YpCbCrToARGB())
        let none = vImage_Flags(kvImageNoFlags)
        guard vImageConvert_YpCbCrToARGB_GenerateConversion(
            old ? kvImage_YpCbCrToARGBMatrix_ITU_R_601_4 : kvImage_YpCbCrToARGBMatrix_ITU_R_709_2,
            &range, &rule, kvImage420Yp8_CbCr8, kvImageARGB8888, none) == kvImageNoError else { return false }
        var done = false
        withBuffer { target in  // alpha last: red, green, blue, alpha
            done = vImageConvert_420Yp8_CbCr8ToARGB8888(&luma, &chroma, &target, &rule, [1, 2, 3, 0], 255, none)
                == kvImageNoError
        }
        return done
    }

    private mutating func withBuffer(_ body: (inout vImage_Buffer) -> Void) {
        let (width, height) = (self.width, self.height)
        bytes.withUnsafeMutableBufferPointer { bytes in
            var buffer = vImage_Buffer(data: bytes.baseAddress, height: vImagePixelCount(height),
                                       width: vImagePixelCount(width), rowBytes: width * 4)
            body(&buffer)
        }
    }

    /// Some rows of the image, scaled to a width with their height in proportion.
    func scaled(rows: Range<Int>, toWidth newWidth: Int) -> Pixels {
        let newHeight = max(1, Int((Double(rows.count) * Double(newWidth) / Double(width)).rounded()))
        var scaled = Pixels(width: newWidth, height: newHeight)
        bytes.withUnsafeBufferPointer { bytes in
            var source = vImage_Buffer(
                data: UnsafeMutableRawPointer(mutating: bytes.baseAddress! + rows.lowerBound * width * 4),
                height: vImagePixelCount(rows.count), width: vImagePixelCount(width), rowBytes: width * 4)
            scaled.withBuffer { _ = vImageScale_ARGB8888(&source, &$0, nil, vImage_Flags(kvImageNoFlags)) }
        }
        return scaled
    }

    func image(in space: CGColorSpace) -> CGImage? {
        guard let provider = CGDataProvider(data: Data(bytes) as CFData) else { return nil }
        return CGImage(width: width, height: height, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: width * 4,
                       space: space, bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipLast.rawValue),
                       provider: provider, decode: nil, shouldInterpolate: false, intent: .defaultIntent)
    }
}
#endif
