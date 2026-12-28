import ActivityKit
import SwiftUI
import WidgetKit

@main
struct ScanLive: WidgetBundle {
    var body: some Widget { ScanLiveActivity() }
}

struct ScanLiveActivity: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: ScanActivity.self) { context in
            HStack(spacing: 14) {
                ScreenRing(state: context.state, width: 5).frame(width: 36, height: 36)
                ScanLines(state: context.state)
                Spacer(minLength: 0)
            }
            .padding(16)
            .foregroundStyle(.white)
            .activityBackgroundTint(Palette.teal)
        } dynamicIsland: { context in
            DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    ScreenRing(state: context.state, width: 5).frame(width: 36, height: 36).padding(.leading, 4)
                }
                DynamicIslandExpandedRegion(.center) { ScanLines(state: context.state) }
            } compactLeading: {
                ScreenRing(state: context.state).frame(width: 22, height: 22)
            } compactTrailing: {
                Text(context.state.late ? "…" : "\(context.state.count)").font(.callout.weight(.bold)).monospacedDigit()
                    .foregroundStyle(context.state.complete ? Palette.grass : Palette.sun)
            } minimal: {
                ScreenRing(state: context.state).frame(width: 22, height: 22)
            }
            .keylineTint(context.state.complete ? Palette.grass : Palette.sun)
        }
    }
}

private struct ScanLines: View {
    var state: ScanActivity.ContentState

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(state.late ? ScanActivity.ContentState.lateWords : state.name ?? "포켓몬 상세 화면을 열어 주세요")
                .font(.headline)
            if let warning = state.warning {
                Text(warning).font(.subheadline).foregroundStyle(Palette.amber)
            } else {
                HStack(spacing: 8) {
                    ForEach(state.screens) { screen in
                        Text(screen.name).font(.subheadline.weight(screen.read ? .bold : .regular))
                            .foregroundStyle(screen.read ? Palette.sun : Color.white.opacity(0.6))
                    }
                }
            }
        }
    }
}
