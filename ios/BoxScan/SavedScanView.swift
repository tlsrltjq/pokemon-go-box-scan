import SwiftUI
import UIKit

/// A saved scan: what is in it, how to bring it to the computer, and how the phone held up.
struct SavedScanView: View {
    @EnvironmentObject private var model: ScanModel
    let scan: SavedScan
    @State private var asking = false
    @State private var copied = false

    var body: some View {
        ScrollView {
            VStack(spacing: 14) {
                if let message = model.message { Notice(text: message) }
                Card(title: scan.summary) {
                    PokemonList(pokemon: scan.manifest.pokemon)
                    ShareLink(item: scan.url) { Text("컴퓨터로 보내기") }
                        .buttonStyle(MainButton())
                    Text("Mac에는 AirDrop으로 보내세요. Windows는 아이폰 Safari에서 박스 스캔 웹을 열고 ‘녹화 영상 올리기’에서 파일 앱의 ‘박스 스캔’ 폴더를 고르세요. 박스에는 컴퓨터에서 확인한 뒤 저장됩니다.")
                        .font(.footnote)
                        .foregroundStyle(Color.quiet)
                }
                Card(title: "시험 기록") {
                    ForEach(Report(scan.manifest).items) { item in
                        VStack(alignment: .leading, spacing: 3) {
                            HStack(alignment: .firstTextBaseline, spacing: 6) {
                                Image(systemName: item.good ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                                    .foregroundStyle(item.good ? Color.doneText : .warnText)
                                    .accessibilityLabel(item.good ? "좋음" : "확인 필요")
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
                Button("이 스캔 지우기", role: .destructive) { asking = true }
                    .foregroundStyle(Color.danger)
                    .padding(.vertical, 8)
            }
            .padding(16)
        }
        .background(Color.ground)
        .navigationTitle(scan.title)
        .navigationBarTitleDisplayMode(.inline)
        .confirmationDialog("이 스캔을 지울까요? 되돌릴 수 없습니다.", isPresented: $asking, titleVisibility: .visible) {
            Button("지우기", role: .destructive) { model.delete(scan) }
        }
        .onDisappear { model.message = nil }
    }
}

/// The measurements as answers to the four things the first version has to find out.
struct Report {
    struct Item: Identifiable {
        var question: String, answer: String, good: Bool
        var id: String { question }
    }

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
        if m.textWaiting > 2 { text.append("가장 밀렸을 때 \(m.textWaiting)장") }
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
                    + (m.processorBusiest > 60 ? "(80%쯤이면 iOS가 앱을 끕니다)" : ""))
        heat.append("메모리 최대 \(m.memoryMegabytes)MB")

        let covered = [m.window.map { $0 + (m.windowSize.map { " (\($0))" } ?? "") } ?? "창 기록 없음",
                       "상세 화면 \(m.details)장 중 CP를 못 읽은 것 \(m.detailsUnread)장",
                       "조사 화면 \(m.appraised)마리 중 이름을 못 읽은 것 \(m.appraisedUnread)마리"]
        items = [
            Item(question: "게임 뒤에서 글자를 읽었나", answer: text.joined(separator: " · "),
                 good: m.textRunsBehind > 0 && m.textFailures == 0),
            Item(question: "끊기지 않았나", answer: capture.joined(separator: " · "), good: m.pauses == 0 && m.screens > 0),
            Item(question: "뜨거워지거나 배터리가 많이 닳았나", answer: heat.joined(separator: " · "),
                 good: !m.heat.contains { $0.hasSuffix(" 뜨거움") } && m.processorBusiest <= 60),
            Item(question: "작은 창이 글자를 가렸나", answer: covered.joined(separator: " · "),
                 good: m.details > 0 && m.detailsUnread * 10 <= m.details && m.appraisedUnread * 10 <= m.appraised),
        ]
    }

    var text: String {
        (["박스 스캔 \(manifest.app) · \(manifest.system) · \(manifest.recognizer)"]
            + items.map { "[\($0.good ? "좋음" : "확인")] \($0.question): \($0.answer)" }).joined(separator: "\n")
    }
}

private extension Double {
    var short: String { formatted(.number.precision(.fractionLength(0...2))) }
}
