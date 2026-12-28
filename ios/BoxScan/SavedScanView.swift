import SwiftUI
import UIKit

/// A scan's file: what is in it, how to bring it to a computer, and how the phone held up.
struct SavedScanView: View {
    let name: String
    @EnvironmentObject private var model: ScanModel
    @EnvironmentObject private var program: Program
    @State private var copied = false

    var body: some View {
        ScrollView {
            if let scan = model.saved.first(where: { $0.id == name }) {
                VStack(spacing: 14) { parts(of: scan) }.padding(16)
            }
        }
        .frame(maxWidth: .infinity)
        .background(Color.ground)
        .navigationTitle(program.rows.first { $0.id == name }?.title ?? "스캔")
        .toolbarTitleDisplayMode(.inline)
        .onDisappear { model.message = nil }
    }

    @ViewBuilder private func parts(of scan: SavedScan) -> some View {
        if let message = model.message { Notice(text: message) }
        if scan.manifest.pokemon.isEmpty {
            Notice(text: scan.manifest.measured.recording == nil
                   ? "포켓몬 화면을 하나도 읽지 못했습니다. 스캔하는 동안 포켓몬 GO가 앞에 있었는지, "
                   + "포켓몬마다 상세 화면을 1~2초 보여 주었는지 보고 다시 스캔해 주세요."
                   : "이 영상에서 포켓몬 화면을 하나도 읽지 못했습니다. 포켓몬 GO를 찍은 화면 기록인지, "
                   + "포켓몬마다 상세 화면을 1~2초 보여 주었는지 봐 주세요.")
        }
        Card(title: scan.summary) {
            PokemonList(pokemon: scan.manifest.pokemon)
            ShareLink(item: scan.url) { Text("컴퓨터로 보내기") }
                .buttonStyle(MainButton())
            Text("컴퓨터의 박스에도 넣을 때만 보내면 됩니다. 이 아이폰의 박스와 컴퓨터의 박스는 따로입니다. Mac에는 AirDrop으로 보내세요. Windows는 아이폰 Safari에서 박스 스캔 웹을 열고 ‘녹화 영상 올리기’에서 파일 앱의 ‘박스 스캔’ 폴더를 고르세요.")
                .font(.footnote)
                .foregroundStyle(Color.quiet)
        }
        Card(title: "시험 기록") {
            ForEach(Report(scan.manifest).items) { item in
                VStack(alignment: .leading, spacing: 3) {
                    HStack(alignment: .firstTextBaseline, spacing: 6) {
                        if let good = item.good {
                            Image(systemName: good ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                                .foregroundStyle(good ? Color.doneText : .warnText)
                                .accessibilityLabel(good ? "좋음" : "확인 필요")
                        }
                        Text(item.question).font(.body.weight(.semibold))
                    }
                    Text(item.answer).font(.subheadline).foregroundStyle(Color.quiet)
                }
            }
            Button(copied ? "복사했습니다" : "기록 복사") {
                UIPasteboard.general.string = Report(scan.manifest).text
                copied = true
            }
            .font(.body.weight(.semibold))
        }
    }
}

/// The measurements as answers to the four things the first version has to find out. Of a recording there are others.
struct Report {
    struct Item: Identifiable {
        var question: String, answer: String
        var good: Bool?  // nil when there was nothing to judge
        var id: String { question }

        var verdict: String { good.map { $0 ? "좋음" : "확인" } ?? "해당 없음" }
    }

    /// With more pictures waiting than this the phone did not keep up, and saving took a while.
    private static let behind = 10

    private let manifest: Manifest
    let items: [Item]

    init(_ manifest: Manifest) {
        self.manifest = manifest
        let m = manifest.measured
        var text = ["게임 뒤에서 \(m.textRunsBehind)번 읽음"]
        if m.textRuns > 0 {
            text.append("한 번에 평균 \((m.textSeconds / Double(m.textRuns)).short)초, 가장 느릴 때 \(m.textSlowest.short)초")
        }
        text.append("실패 \(m.textFailures)번")
        if m.recording == nil, m.textWaiting > 2 { text.append("가장 밀렸을 때 \(m.textWaiting)장") }
        if let error = m.textChipError { text.append("CPU로만 읽음: \(error)") }
        if let error = m.textError { text.append("오류: \(error)") }

        var capture = ["받은 화면 \(m.screens)장"]
        capture.append(m.pauses == 0 ? "멈춘 적 없음" : "\(m.pauses)번 멈춤, 가장 길게 \(m.longestPause.short)초")
        capture.append("끝난 까닭: \(m.stopped ?? "모름")")
        capture += [m.source, m.screenFormat].compactMap { $0 }

        var heat = [m.heat.isEmpty ? "발열 기록 없음" : "발열 " + m.heat.joined(separator: " → ")]
        if let start = m.batteryStart, let end = m.batteryEnd {
            heat.append("배터리 \(Int((start * 100).rounded()))% → \(Int((end * 100).rounded()))%"
                        + (m.charging ? "(충전 중)" : "") + ", \(manifest.seconds.spelled) 동안")
        }
        heat.append("CPU 평균 \(m.processorAverage)%"
                    + (m.processorBusiest > 0 ? ", 가장 바쁜 1분 \(m.processorBusiest)%" : "")
                    + (m.processorBusiest > 60 && m.recording == nil ? "(80%쯤이면 iOS가 앱을 끕니다)" : ""))
        heat.append("메모리 최대 \(m.memoryMegabytes)MB")

        if let recording = m.recording {
            text[0] = "\(m.textRuns)번 읽음"
            var film = ["\(recording.size), \(recording.length.spelled)", "\(manifest.seconds.spelled)까지 읽음"]
            film.append(recording.took.map { "읽는 데 \($0.spelled)" } ?? "도중에 앱이 꺼져 걸린 시간은 모름")
            film.append("끝난 까닭: \(m.stopped ?? "모름")")
            items = [
                Item(question: "글자를 읽었나", answer: text.joined(separator: " · "),
                     good: m.textRuns > 0 && m.textFailures == 0),
                Item(question: "영상을 얼마나 빨리 읽었나", answer: film.joined(separator: " · "),
                     good: recording.took.map { $0 <= manifest.seconds }),
                Item(question: "뜨거워지거나 배터리가 많이 닳았나", answer: heat.joined(separator: " · "),
                     good: !m.heat.contains { $0.hasSuffix(" 뜨거움") }),
            ]
            return
        }

        // A single picture without the CP is common: the Pokémon moves in front of it. Covered is a CP that was not on
        // any of a Pokémon's pictures.
        let all = manifest.pokemon.count, withoutCP = manifest.pokemon.filter { $0.cp == nil }.count
        let screens = "상세 화면 \(m.details)장 중 \(m.detailsUnread)장에서 못 읽음"
        let covered = [m.window.map { $0 + (m.windowSize.map { " (\($0))" } ?? "") } ?? "창 기록 없음",
                       "CP를 끝내 못 읽은 포켓몬 \(all)마리 중 \(withoutCP)마리(\(screens))",
                       "조사 화면 \(m.appraised)마리 중 이름을 못 읽은 것 \(m.appraisedUnread)마리"]
        // A window that did not open covers nothing, and without a Pokémon there was nothing to cover.
        let judged = m.windowSize != nil && all > 0
        let clear = withoutCP * 10 <= all && m.appraisedUnread * 10 <= m.appraised
        items = [
            Item(question: "게임 뒤에서 글자를 읽었나", answer: text.joined(separator: " · "),
                 good: m.textRunsBehind > 0 && m.textFailures == 0 && m.textWaiting <= Self.behind),
            // A screen is on for one or two seconds, so none is lost in a pause shorter than that.
            Item(question: "끊기지 않았나", answer: capture.joined(separator: " · "), good: m.longestPause < 1 && m.screens > 0),
            Item(question: "뜨거워지거나 배터리가 많이 닳았나", answer: heat.joined(separator: " · "),
                 good: !m.heat.contains { $0.hasSuffix(" 뜨거움") } && m.processorBusiest <= 60),
            Item(question: "작은 창이 글자를 가렸나", answer: covered.joined(separator: " · "),
                 good: judged ? clear : nil),
        ]
    }

    var text: String {
        (["박스 스캔 \(manifest.app) · \(manifest.system) · \(manifest.recognizer)"]
            + items.map { "[\($0.verdict)] \($0.question): \($0.answer)" }).joined(separator: "\n")
    }
}

private extension Double {
    var short: String { formatted(.number.precision(.fractionLength(0...2))) }
}
