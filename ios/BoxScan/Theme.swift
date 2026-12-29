import SwiftUI
import UIKit

/// The web app's colours, by day and by night (boxscan/server/web/style.css).
extension Color {
    static let ground = Color(0xF1F5F3, 0x10191D)
    static let surface = Color(0xFFFFFF, 0x18242A)
    static let words = Color(0x172126, 0xE9EFF0)
    static let quiet = Color(0x5B6A71, 0x9BACB2)
    static let edge = Color(0xC5D1D4, 0x3B4D55)
    static let rule = Color(0xDCE5E5, 0x283940)
    static let accent = Color(0x17566B, 0x86C6D6)
    static let onAccent = Color(0xFFFFFF, 0x0D1C22)
    static let bar = Color(0x17566B, 0x0E2B36)
    static let doneSoft = Color(0xE1F2E4, 0x16361F)
    static let doneText = Color(0x1D7A3F, 0x74D492)
    static let warnSoft = Color(0xFFF0CF, 0x3B2C12)
    static let warnText = Color(0x8F4D00, 0xFFC26B)
    static let danger = Color(0xC23A28, 0xFF8A78)
    static let sky = Color(0xCDE6EE, 0x13242E)

    private init(_ day: UInt32, _ night: UInt32) {
        self.init(uiColor: UIColor { traits in
            let value = traits.userInterfaceStyle == .dark ? night : day
            return UIColor(red: CGFloat(value >> 16 & 255) / 255, green: CGFloat(value >> 8 & 255) / 255,
                           blue: CGFloat(value & 255) / 255, alpha: 1)
        })
    }
}

/// A white sheet with a thin edge, as the web's cards.
struct Card<Content: View>: View {
    var title: String?
    @ViewBuilder var content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let title { Text(title).font(.headline).accessibilityAddTraits(.isHeader) }
            content
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(16)
        .background(Color.surface, in: RoundedRectangle(cornerRadius: 10))
        .overlay { RoundedRectangle(cornerRadius: 10).strokeBorder(Color.edge, lineWidth: 1) }
    }
}

/// What stays at the bottom of a screen while the rest scrolls, so that it is in reach however long the page is. It
/// leaves room for the page, so its text does not grow as far as the page's.
struct BottomBar<Content: View>: View {
    @ViewBuilder var content: Content

    var body: some View {
        VStack(spacing: 6) { content }
            .multilineTextAlignment(.center)
            .dynamicTypeSize(...DynamicTypeSize.accessibility1)
            .frame(maxWidth: .infinity)
            .padding(EdgeInsets(top: 10, leading: 16, bottom: 8, trailing: 16))
            .background(Color.ground)
            .overlay(alignment: .top) { Color.rule.frame(height: 1) }  // the page goes on behind this line
    }
}

struct MainButton: ButtonStyle {
    var colour = Color.accent
    var ink = Color.onAccent
    @Environment(\.isEnabled) private var enabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.headline)
            .foregroundStyle(ink)
            .frame(maxWidth: .infinity, minHeight: 52)
            .background(colour.opacity(configuration.isPressed ? 0.8 : 1), in: RoundedRectangle(cornerRadius: 10))
            .opacity(enabled ? 1 : 0.5)
    }
}

/// One line that needs attention or says that something is fine.
struct Notice: View {
    var text: String
    var good = false

    var body: some View {
        Text(text)
            .font(.subheadline)
            .foregroundStyle(good ? Color.doneText : .warnText)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(12)
            .background(good ? Color.doneSoft : .warnSoft, in: RoundedRectangle(cornerRadius: 10))
    }
}

/// Which screens of a Pokémon were read, as small labels.
struct ScreenMarks: View {
    var pokemon: Checklist

    var body: some View {
        HStack(spacing: 5) {
            ForEach(Checklist.Screen.allCases.filter { pokemon.wanted.contains($0) }, id: \.self) { screen in
                let read = pokemon.read.contains(screen)
                // Its pictures are not all read yet, so nothing is known to be missing.
                let waiting = !read && pokemon.unread
                let ink: Color = read ? .doneText : waiting ? .quiet : .warnText
                let ground: Color = read ? .doneSoft : waiting ? .ground : .warnSoft
                Text(screen.name)
                    .fixedSize()
                    .font(.caption.weight(read || waiting ? .semibold : .bold))
                    .foregroundStyle(ink)
                    .padding(.horizontal, 7)
                    .padding(.vertical, 3)
                    .background(ground, in: RoundedRectangle(cornerRadius: 5))
                    .accessibilityLabel("\(screen.name) \(read ? "읽음" : waiting ? "아직 안 읽음" : "못 읽음")")
            }
        }
    }
}

/// The pixel landscape behind a heading; it goes over into the page's colour at the bottom like the web's.
struct Landscape: View {
    var body: some View {
        Color.sky.overlay(alignment: .bottom) {
            Image("Landscape").interpolation(.none).resizable().frame(width: 1280, height: 88)
        }
        .clipped()
        .accessibilityHidden(true)
    }
}
