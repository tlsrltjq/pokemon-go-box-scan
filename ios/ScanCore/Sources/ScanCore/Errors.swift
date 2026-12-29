import Foundation

extension Error {
    /// The phone's storage is full. The error may say so itself, or one that lies under it.
    var isFullStorage: Bool {
        var next: NSError? = self as NSError
        for _ in 0..<8 {
            guard let error = next else { return false }
            switch (error.domain, error.code) {
            case (NSCocoaErrorDomain, CocoaError.fileWriteOutOfSpace.rawValue), (NSPOSIXErrorDomain, Int(ENOSPC)),
                 (NSPOSIXErrorDomain, Int(EDQUOT)): return true
            default: next = error.userInfo[NSUnderlyingErrorKey] as? NSError
            }
        }
        return false
    }

    /// For the user: a full phone in words, as its user can mend that, else what the system says.
    var plain: String { isFullStorage ? "저장 공간이 모자랍니다." : localizedDescription }

    /// With the names and numbers that a search for the cause needs.
    var described: String {
        if isFullStorage { return "저장 공간이 모자랍니다" }
        let error = self as NSError
        let inner = (error.userInfo[NSUnderlyingErrorKey] as? NSError).map { " ← \($0.domain) \($0.code)" } ?? ""
        return "\(error.localizedDescription) (\(error.domain) \(error.code)\(inner))"
    }
}
