// swift-tools-version: 6.0
import PackageDescription

// The reading rules and the scan file, without anything of the phone itself, so that they can be tested on a Mac
// (and the rules on Linux too): `swift test`. The app compiles the same files directly (ios/BoxScan.xcodeproj).
let package = Package(
    name: "ScanCore",
    platforms: [.macOS(.v14), .iOS(.v17)],
    targets: [
        .target(name: "ScanCore", swiftSettings: [.swiftLanguageMode(.v5)]),
        .testTarget(name: "ScanCoreTests", dependencies: ["ScanCore"], resources: [.copy("cases.json")],
                    swiftSettings: [.swiftLanguageMode(.v5)]),
    ]
)
