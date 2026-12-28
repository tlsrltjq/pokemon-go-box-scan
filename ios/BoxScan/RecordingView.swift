import PhotosUI
import SwiftUI

/// A video out of Photos. The app copies it, because the one that Photos hands over goes right away.
struct Movie: Transferable {
    var file: URL

    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(importedContentType: .movie) { received in
            let kind = received.file.pathExtension
            let copy = URL.temporaryDirectory.appendingPathComponent("recording")
                .appendingPathExtension(kind.isEmpty ? "mov" : kind)
            try? FileManager.default.removeItem(at: copy)
            try FileManager.default.copyItem(at: received.file, to: copy)
            return Movie(file: copy)
        }
    }
}

/// The way to choose a recording, as a row of a card.
struct RecordingPicker: View {
    @EnvironmentObject private var model: ScanModel
    @EnvironmentObject private var program: Program
    @State private var chosen: PhotosPickerItem?

    var body: some View {
        // As it is: Photos would otherwise make a smaller copy first, which takes long.
        PhotosPicker(selection: $chosen, matching: .videos, preferredItemEncoding: .current) {
            HStack(spacing: 10) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("녹화한 영상에서 읽기").foregroundStyle(Color.words)
                    Text("아이폰의 화면 기록으로 찍어 둔 영상을 고릅니다").font(.caption).foregroundStyle(Color.quiet)
                }
                Spacer()
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Color.quiet)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(model.phase != .home)
        .onChange(of: chosen) {
            guard let chosen else { return }
            model.read(chosen, for: program.profile.isEmpty ? nil : program.profile)
            self.chosen = nil
        }
    }
}

/// While a recording is read: how far, what was found, and the button that ends it.
struct RecordingView: View {
    @EnvironmentObject private var model: ScanModel
    @State private var asking = false

    var body: some View {
        ScrollView {
            VStack(spacing: 14) {
                Card(title: model.leftOver ? "지난번에 읽던 영상을 이어서 읽습니다" : "영상을 읽습니다") {
                    let progress = model.progress
                    if progress.all > 0 {
                        ProgressView(value: min(progress.seconds, progress.all), total: progress.all).tint(Color.accent)
                        Text("\(progress.all.spelled) 가운데 \(progress.seconds.spelled)까지 읽음")
                            .font(.subheadline.weight(.semibold)).monospacedDigit()
                    } else {
                        HStack(spacing: 10) {
                            ProgressView()
                            Text("영상을 가져오는 중입니다").font(.subheadline.weight(.semibold))
                        }
                    }
                    Text("다른 앱으로 가면 쉬었다가 돌아왔을 때 이어서 읽습니다. 읽는 동안 화면은 저절로 꺼지지 않습니다. 다 읽으면 확인 화면이 열립니다.")
                        .font(.footnote)
                        .foregroundStyle(Color.quiet)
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
                Button("그만두기") { asking = true }.buttonStyle(MainButton(colour: .danger, ink: Color.surface))
            }
        }
        .confirmationDialog(model.pokemon.isEmpty ? "영상 읽기를 그만둘까요? 사진 앱의 영상은 그대로 있습니다."
                            : "여기까지 읽은 \(model.pokemon.count)마리를 저장할까요? 사진 앱의 영상은 그대로 있습니다.",
                            isPresented: $asking, titleVisibility: .visible) {
            if !model.pokemon.isEmpty { Button("여기까지 저장") { model.stopRecording(keeping: true) } }
            Button(model.pokemon.isEmpty ? "그만두기" : "저장하지 않고 그만두기", role: .destructive) {
                model.stopRecording(keeping: false)
            }
            Button("계속 읽기", role: .cancel) {}
        }
        .navigationTitle("영상 읽는 중")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarBackground(Color.bar, for: .navigationBar)
        .toolbarBackground(.visible, for: .navigationBar)
        .toolbarColorScheme(.dark, for: .navigationBar)
    }
}
