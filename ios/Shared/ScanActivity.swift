import ActivityKit
import SwiftUI

/// What the Dynamic Island shows while the game is in front. It covers nothing of the game.
struct ScanActivity: ActivityAttributes {
    struct ContentState: Codable, Hashable {
        var name: String?
        var screens: [ScreenMark] = ScreenMark.none
        var complete = false
        var missed: String?  // the screens that the Pokémon before this one lacks
        var count = 0
        var late = false  // the reading is too far behind to say anything about the Pokémon on the screen
    }
}

/// One screen of the Pokémon and whether it has been read.
struct ScreenMark: Codable, Hashable, Identifiable {
    var name: String
    var read: Bool
    var id: String { name }

    static let none = ["상세", "기술", "조사"].map { ScreenMark(name: $0, read: false) }
}

/// The web app's colours (boxscan/server/web/style.css).
enum Palette {
    static let teal = Color(red: 0x17 / 255, green: 0x56 / 255, blue: 0x6B / 255)
    static let sun = Color(red: 0xF6 / 255, green: 0xC9 / 255, blue: 0x45 / 255)
    static let grass = Color(red: 0x5F / 255, green: 0xB4 / 255, blue: 0x6E / 255)
    static let amber = Color(red: 0xF2 / 255, green: 0xA3 / 255, blue: 0x3A / 255)
}

/// A ring with a piece for every screen. The system may leave the app only one small circle beside the recording sign.
struct ScreenRing: View {
    var state: ScanActivity.ContentState
    var width: CGFloat = 4

    var body: some View {
        ZStack {
            ForEach(Array(state.screens.enumerated()), id: \.offset) { index, screen in
                let piece = 1 / CGFloat(state.screens.count)
                Circle()
                    .inset(by: width / 2)
                    .trim(from: piece * CGFloat(index) + 0.02, to: piece * CGFloat(index + 1) - 0.02)
                    .stroke(screen.read ? (state.complete ? Palette.grass : Palette.sun) : Color.white.opacity(0.28),
                            style: StrokeStyle(lineWidth: width))
                    .rotationEffect(.degrees(-90))
            }
            if state.missed != nil {
                Image(systemName: "exclamationmark").font(.caption2.weight(.black)).foregroundStyle(Palette.amber)
            } else if state.complete {
                Image(systemName: "checkmark").font(.caption2.weight(.black)).foregroundStyle(Palette.grass)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(state.spoken)
    }
}

extension ScanActivity.ContentState {
    static let lateWords = "밀린 화면은 나중에 읽음"

    var warning: String? { missed.map { "앞 포켓몬: \($0) 못 읽음" } }

    var spoken: String {
        if late { return Self.lateWords }
        if let warning { return warning }
        if complete { return "다 읽음" }
        return screens.map { "\($0.name) \($0.read ? "읽음" : "아직")" }.joined(separator: ", ")
    }
}
