import CoreVideo
import Foundation

/// Why a capture ended, in words for the user.
struct CaptureEnd: Error, Equatable {
    var message: String
    /// The user pressed stop, here or in the Dynamic Island.
    var byUser = false
}

#if canImport(ScreenCaptureKit)
import ScreenCaptureKit

/// The phone's whole screen, after the user allowed it in the system's own window. It only receives pictures: nothing
/// is sent and the game is not touched. Callbacks come from any thread.
final class ScreenCapture: NSObject {
    /// With what was chosen, for the measurements.
    var started: ((_ source: String) -> Void)?
    var screen: ((CVPixelBuffer) -> Void)?
    var ended: ((CaptureEnd) -> Void)?

    private var running: SCStream?
    private var finished = false
    private let queue = DispatchQueue(label: "boxscan.screen", qos: .userInitiated)

    static var unavailable: String? {
        SCContentSharingPicker.shared.isAvailable ? nil : "이 아이폰에서는 화면을 읽을 수 없습니다."
    }

    /// Opens the system's window for choosing what to share.
    func choose() {
        let picker = SCContentSharingPicker.shared
        var configuration = SCContentSharingPickerConfiguration()
        configuration.showsMicrophoneControl = false
        picker.defaultConfiguration = configuration
        picker.add(self)
        picker.isActive = true
        picker.present(using: .display)
    }

    func stop() {
        let stream = running
        end(CaptureEnd(message: "중지했습니다.", byUser: true))
        Task { try? await stream?.stopCapture() }
    }

    private func start(_ filter: SCContentFilter) {
        guard filter.style != .window else {
            end(CaptureEnd(message: "‘이 앱만’으로 시작해서 게임 화면이 오지 않습니다. 다시 시작해서 ‘전체 화면 공유’를 골라 주세요."))
            return
        }
        let configuration = SCStreamConfiguration()
        let size = filter.contentRect.size
        let kind = filter.style == .display ? "전체 화면" : "종류 \(filter.style.rawValue)"
        let source = "\(kind) \(Int(size.width))×\(Int(size.height))"
        if size.width > 0, size.height > size.width {
            configuration.width = ScanLimits.frameWidth
            configuration.height = Int(Double(ScanLimits.frameWidth) * size.height / size.width / 2) * 2
        }
        let stream = SCStream(filter: filter, configuration: configuration, delegate: self)
        running = stream
        Task {
            do {
                try stream.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
                try await stream.startCapture()
                started?(source)
            } catch {
                end(Self.reason(error))
            }
        }
    }

    private func end(_ reason: CaptureEnd) {
        DispatchQueue.main.async { [self] in
            guard !finished else { return }
            finished = true
            running = nil
            let picker = SCContentSharingPicker.shared
            picker.remove(self)
            picker.isActive = false
            ended?(reason)
        }
    }

    private static func reason(_ error: Error) -> CaptureEnd {
        guard let error = error as? SCStreamError else { return CaptureEnd(message: error.localizedDescription) }
        switch error.code {
        case .userDeclined:
            return CaptureEnd(message: "화면을 읽도록 허용하지 않았습니다.")
        case .userStopped:  // the red recording sign, or the side button: locking ends it too
            return CaptureEnd(message: "화면 공유가 끝났습니다(중지했거나 화면이 잠겼습니다).", byUser: true)
        default:
            return CaptureEnd(message: "화면 읽기가 멈췄습니다: \(error.localizedDescription) (\(error.code.rawValue))")
        }
    }
}

extension ScreenCapture: SCContentSharingPickerObserver {
    func contentSharingPicker(_ picker: SCContentSharingPicker, didUpdateWith filter: SCContentFilter,
                              for stream: SCStream?) {
        DispatchQueue.main.async { [self] in
            if running == nil, !finished { start(filter) }
        }
    }

    func contentSharingPicker(_ picker: SCContentSharingPicker, didCancelFor stream: SCStream?) {
        end(CaptureEnd(message: "시작하지 않았습니다.", byUser: true))
    }

    func contentSharingPickerStartDidFailWithError(_ error: any Error) {
        end(Self.reason(error))
    }
}

extension ScreenCapture: SCStreamOutput, SCStreamDelegate {
    func stream(_ stream: SCStream, didOutputSampleBuffer buffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, buffer.isValid, let picture = buffer.imageBuffer else { return }
        if let list = CMSampleBufferGetSampleAttachmentsArray(buffer, createIfNecessary: false)
            as? [[SCStreamFrameInfo: Any]],
           let raw = list.first?[.status] as? Int, let status = SCFrameStatus(rawValue: raw),
           status != .complete, status != .started { return }
        screen?(picture)
    }

    func stream(_ stream: SCStream, didStopWithError error: any Error) {
        end(Self.reason(error))
    }
}

#else

/// The simulator has no screen capture; the app opens there so that its screens can be looked at.
final class ScreenCapture {
    var started: ((_ source: String) -> Void)?
    var screen: ((CVPixelBuffer) -> Void)?
    var ended: ((CaptureEnd) -> Void)?

    static let unavailable: String? = "시뮬레이터에서는 화면을 읽을 수 없습니다. 아이폰에서 실행해 주세요."

    func choose() { ended?(CaptureEnd(message: Self.unavailable!)) }
    func stop() {}
}
#endif
