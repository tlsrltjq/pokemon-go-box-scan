import SwiftUI

/// While a scan runs: what has been read so far, and the button that ends it.
struct ScanningView: View {
    @EnvironmentObject private var model: ScanModel

    var body: some View {
        ScrollView {
            VStack(spacing: 14) {
                Notice(text: "이제 포켓몬 GO로 가세요. 이 앱에서는 읽지 않고 기다립니다. 다른 앱을 열면 그 화면도 사진으로 남으니, 끝나면 중지해 주세요.", good: true)
                if model.unread > 3 {
                    Notice(text: "넘기는 속도를 아이폰이 따라가지 못해 화면 \(model.unread)장이 밀려 있습니다. 스캔이 끝난 뒤에 다 "
                           + "읽으니 그대로 계속해도 됩니다. 천천히 넘기면 작은 창과 소리가 지금 보는 포켓몬을 따라갑니다.", good: true)
                }
                if let missed = model.missed {
                    Notice(text: "\(missed.number)번째 \(missed.name ?? "포켓몬")의 "
                           + missed.missing.map(\.name).joined(separator: "·") + " 화면을 못 읽었습니다. 돌아가서 보여 주세요.")
                }
                if model.shape != .none {
                    Card(title: "게임 위에 뜨는 창") {
                        if model.shape == .side {
                            HStack(alignment: .top, spacing: 14) {
                                window.frame(width: 25)
                                VStack(alignment: .leading, spacing: 12) {
                                    Text("읽은 화면의 칸이 노랗게 차고, 다 읽으면 전체가 초록색이 됩니다. 위쪽에 갈색으로 나오는 것은 앞 "
                                         + "포켓몬에서 못 읽은 화면입니다.")
                                        .font(.subheadline)
                                    aboutWindow("처음에 한 번 화면 왼쪽 위로 끌어다 놓으세요. 다음에도 거기서 뜹니다. 창 없이 소리만 들으려면 "
                                                + "설정에서 '안 띄움'을 고르세요.")
                                }
                            }
                        } else {
                            window.frame(maxWidth: model.shape == .small ? 220 : .infinity)
                            aboutWindow("화면 위쪽에서는 CP를, 아래쪽에서는 게임의 단추를 가립니다. 화면 옆으로 밀어 접어 두면 소리로만 알려 "
                                        + "줍니다.")
                        }
                    }
                }
                Card(title: model.pokemon.isEmpty ? "아직 읽은 포켓몬이 없습니다" : "읽은 포켓몬 \(model.pokemon.count)마리") {
                    if !model.pokemon.isEmpty { PokemonList(pokemon: model.pokemon.reversed()) }
                }
            }
            .padding(16)
        }
        .background(Color.ground)
        .safeAreaInset(edge: .bottom) {
            BottomBar {
                Button("중지하고 저장", action: model.stop).buttonStyle(MainButton(colour: .danger, ink: Color.surface))
            }
        }
        .navigationTitle("스캔 중")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if let started = model.started {
                ToolbarItem(placement: .topBarTrailing) {
                    Text(started, style: .timer).monospacedDigit().font(.subheadline)
                }
                .sharedBackgroundVisibility(.hidden)
            }
        }
        .toolbarBackground(Color.bar, for: .navigationBar)
        .toolbarBackground(.visible, for: .navigationBar)
        .toolbarColorScheme(.dark, for: .navigationBar)
    }

    private var window: some View {
        StatusWindowPreview(window: model.window)
            .aspectRatio(model.shape.size, contentMode: .fit)
            .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    @ViewBuilder private func aboutWindow(_ words: String) -> some View {
        Text(words)
            .font(.footnote)
            .foregroundStyle(Color.quiet)
        Button("게임으로 가도 안 뜨면 여기서 띄우기", action: model.window.open)
            .font(.subheadline.weight(.semibold))
    }
}

/// One row per Pokémon: name, CP and which screens were read.
struct PokemonList: View {
    var pokemon: [Checklist]

    var body: some View {
        VStack(spacing: 0) {
            ForEach(Array(pokemon.enumerated()), id: \.element.number) { index, item in
                if index > 0 { Divider().overlay(Color.rule) }
                HStack(spacing: 10) {
                    Text("\(item.number)").font(.footnote).monospacedDigit().foregroundStyle(Color.quiet)
                        .frame(minWidth: 18, alignment: .trailing)
                    VStack(alignment: .leading, spacing: 1) {
                        Text(item.name ?? "이름 못 읽음").font(.body.weight(.semibold))
                        if let cp = item.cp {
                            Text("CP \(cp, format: .number.grouping(.never))").font(.footnote)
                                .foregroundStyle(Color.quiet)
                        }
                    }
                    Spacer(minLength: 8)
                    ScreenMarks(pokemon: item)
                }
                .padding(.vertical, 9)
            }
        }
    }
}
