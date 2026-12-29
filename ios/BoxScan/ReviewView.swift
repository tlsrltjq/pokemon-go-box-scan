import SwiftUI

/// What was read of a scan, to look at and to put into the box: the web app's page of that scan.
struct ReviewView: View {
    let name: String
    @EnvironmentObject private var model: ScanModel
    @EnvironmentObject private var program: Program
    @State private var deleting = false
    /// The program did not take the scan.
    @State private var refused = false
    /// The scan whose page was opened. After a look at another tab or at the record it is as the user left it, with
    /// what was typed into it.
    @State private var opened: String?

    /// What the page waits for: which scan it is, and that the program has started.
    private struct Wanted: Equatable { var name: String, ready: Bool }

    private var row: ScanRow? { program.rows.first { $0.id == name } }

    var body: some View {
        VStack(spacing: 0) {
            if let message = model.message {
                Notice(text: message).padding(EdgeInsets(top: 8, leading: 16, bottom: 0, trailing: 16))
            }
            if refused {
                ScrollView {
                    Card(title: "이 스캔을 열지 못했습니다") {
                        Text("스캔 파일은 이 아이폰에 그대로 있습니다. 오른쪽 위의 ‘더 보기’에서 컴퓨터로 보내거나 시험 기록을 볼 수 있습니다.")
                            .font(.subheadline)
                        Button("다시 열기") { Task { await open() } }.font(.body.weight(.semibold))
                    }
                    .padding(16)
                }
            } else if program.started != nil {
                WebTabView(tab: program.review)
            } else {
                StartingView()
            }
        }
        .background(Color.ground)
        .navigationTitle(row?.created.formatted(SavedScan.short) ?? "스캔")
        .navigationSubtitle(row?.summary ?? "")
        .toolbarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Menu("더 보기", systemImage: "ellipsis") {
                    if let file = row?.file {
                        ShareLink("컴퓨터로 보내기", item: file.url)
                        Button("시험 기록", systemImage: "doc.text") { program.way.append(.record(name)) }
                    }
                    Button("이 스캔 지우기", systemImage: "trash", role: .destructive) { deleting = true }
                }
            }
            ToolbarItem(placement: .confirmationAction) {
                Button("완료") {
                    model.note(name) { $0.done = true }
                    program.way = []
                }
            }
        }
        .toolbarBackground(Color.ground, for: .navigationBar)
        .toolbarBackground(.visible, for: .navigationBar)
        .confirmationDialog("이 스캔을 지울까요? 되돌릴 수 없습니다. 박스에 저장한 포켓몬은 그대로 남습니다.",
                            isPresented: $deleting, titleVisibility: .visible) {
            Button("지우기", role: .destructive) { if let row { Task { await program.delete(row) } } }
        }
        .task(id: Wanted(name: name, ready: program.started != nil)) {
            if opened == name { program.review.freshen() } else if program.started != nil { await open() }
        }
        .onDisappear { model.message = nil }
    }

    private func open() async {
        refused = await !program.openReview(of: name)
        opened = refused ? nil : name
    }
}
