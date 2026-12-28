import SwiftUI
import UIKit

/// The program inside the app as the screens see it: whether it is ready, whose box is shown, what it has read of the
/// scans, and which screen is open. Its pages are the web app's, one web view per tab (WebScreen.swift).
@MainActor
final class Program: ObservableObject {
    enum State {
        case off, starting
        case on(Engine.Started)
        case failed(String)
    }

    /// Whose box it is: a game account's (boxscan/box/profiles.py). A name on this phone, not a login.
    struct Profile: Decodable, Identifiable, Hashable, Sendable {
        var id: String, name: String, color: String
    }

    /// A scan that the program has taken in (api/scans).
    struct Scan: Decodable, Identifiable, Hashable, Sendable {
        var id: String
        /// The scan file's name.
        var filename: String
        var createdAt: Double
        var status: String
        var analysisStatus: String?
        /// How many Pokémon were read, and how many of them are saved to the box.
        var individuals: Int?
        var saved: Int
        var busy: Bool

        var failed: Bool { status == "failed" || analysisStatus == "failed" }
    }

    /// A screen over the first one of the scan tab. A scan goes by the name of its file.
    enum Screen: Hashable {
        case review(String), record(String), settings, trial
    }

    @Published private(set) var state = State.off
    @Published private(set) var profiles: [Profile] = []
    /// The id of the profile whose box is shown.
    @Published private(set) var profile = ""
    @Published private(set) var scans: [Scan] = []
    @Published private(set) var part = Part.scan
    @Published var way: [Screen] = []
    @Published var searching = false
    /// A picture that a scan was read from, shown over everything.
    @Published var picture: URL?
    /// A file that a page offers is being made, and it takes a while: one with a party against every boss in it, say.
    @Published private(set) var making = false
    /// What did not work, for the user to read.
    @Published var problem: String?

    let model: ScanModel
    let pages = Pages(engine: .shared)
    /// Where a scan is looked at and saved.
    private(set) lazy var review = WebTab(.scan, of: self)
    private var tabs: [Part: WebTab] = [:]
    private var looking = false, lookAgain = false
    /// The names of the scans that are just being deleted.
    private var leaving = Set<String>()
    /// The file that the user waits for.
    private var wanted: UUID?

    init(_ model: ScanModel) {
        self.model = model
        pages.changed = { [weak self] view in self?.changed(in: view) }
        model.ended = { [weak self] scan in self?.scanEnded(scan) }
        model.loaded = { [weak self] in self?.look() }
    }

    // MARK: - Starting

    /// Starts Python, once. It takes a second or a few, away from the screen.
    func start() {
        guard case .off = state else { return }
        state = .starting
        Task {
            switch await away({ Engine.shared.start() }) {
            case .success(let started):
                await loadProfiles()
                state = .on(started)
                look()
                // The first web view takes a second or more to begin. The box is what is opened most: it is ready then.
                if model.phase == .home { tab(.box).begin() }
            case .failure(let error): state = .failed(error.localizedDescription)
            }
        }
    }

    var started: Engine.Started? {
        if case .on(let started) = state { return started }
        return nil
    }

    /// Asks the program something, away from the screen.
    func ask<T: Decodable & Sendable>(_ kind: T.Type, _ target: String, method: String = "GET",
                                      sending: [String: String]? = nil) async throws -> T {
        try await away { Result { try Engine.shared.ask(kind, target, method: method, sending: sending) } }.get()
    }

    // MARK: - Whose box

    /// Where the pages of the shown profile are: "/p/p-12ab34/".
    var home: String { "/p/\(profile)/" }

    func loadProfiles() async {
        struct List: Decodable, Sendable { var profiles: [Profile] }
        guard let list = try? await ask(List.self, "/api/profiles").profiles else { return }
        profiles = list
        let kept = UserDefaults.standard.string(forKey: "profile")
        if !list.contains(where: { $0.id == profile }) {
            profile = (list.first { $0.id == kept } ?? list.first)?.id ?? ""
        }
    }

    /// Shows another account's box, in every tab.
    func use(_ id: String) {
        guard id != profile, profiles.contains(where: { $0.id == id }) else { return }
        profile = id
        UserDefaults.standard.set(id, forKey: "profile")
        scans = []
        way = way.filter { [.settings, .trial].contains($0) }  // an open scan is of the other box
        for tab in tabs.values { tab.home() }
        look()
    }

    func add(_ name: String) async {
        await change { try await self.ask(Profile.self, "/api/profiles", method: "POST", sending: ["name": name]).id }
    }

    func rename(_ profile: Profile, to name: String) async {
        await change {
            _ = try await self.ask(Profile.self, "/api/profiles/" + profile.id, method: "PATCH",
                                   sending: ["name": name])
            return nil
        }
    }

    func remove(_ profile: Profile) async {
        struct Removed: Decodable, Sendable { var removed: String }
        await change {
            _ = try await self.ask(Removed.self, "/api/profiles/" + profile.id, method: "DELETE")
            return nil
        }
    }

    /// Changes the profiles and reads them again; the one that comes back is shown from now on.
    private func change(_ work: @escaping () async throws -> String?) async {
        do {
            let before = profile, new = try await work()
            await loadProfiles()
            if let new { use(new) }
            if profile != before, new == nil {  // the one that was shown is gone
                for tab in tabs.values { tab.home() }
                scans = []
                look()
            }
        } catch {
            problem = error.localizedDescription
        }
    }

    // MARK: - Going somewhere

    /// The web view of a tab. It stays, so a tab is where the user left it when another one was open.
    func tab(_ part: Part) -> WebTab {
        if let tab = tabs[part] { return tab }
        let made = WebTab(part, of: self)
        tabs[part] = made
        return made
    }

    /// A press on the tab bar; on the tab that is open already it goes back to the beginning of that one.
    func choose(_ chosen: Part) {
        if chosen == part {
            if chosen == .scan { way = [] } else { tabs[chosen]?.backToTheStart() }
        }
        show(chosen)
    }

    private func show(_ shown: Part) {
        part = shown
        if shown == .scan { look() } else { tabs[shown]?.freshen() }
    }

    /// Opens a page of the program where it belongs: "raid?species=…", "box#0b3d915d-…".
    func open(_ address: String) {
        guard let url = URL(string: Pages.origin + home + address) else { return }
        _ = follow(url, from: nil)
    }

    /// Where a link on a page leads. False when it stays in the tab that it was tapped in.
    func follow(_ url: URL, from tab: WebTab?) -> Bool {
        let place = Place(url)
        switch place.kind {
        case .page(let part, _):
            if tab?.part == part { return false }
            if let profile = place.profile { use(profile) }
            self.tab(part).load(url)
            show(part)
        case .scan(let id):
            if tab?.part == .scan { return false }
            guard let scan = scans.first(where: { $0.id == id }) else { return false }
            way = [.review(scan.filename)]
            show(.scan)
        case .start:
            way = []
            show(.scan)
        case .picture: look(at: url)
        case .other: return false
        }
        return true
    }

    private func look(at url: URL) {
        Task {
            let answer = await away { Engine.shared.request(method: "GET", target: Pages.target(of: url), headers: [],
                                                            body: Data()) }
            guard answer.status == 200 else { return problem = answer.refusal }
            picture = try? Self.file("판독 근거.jpg", answer.body, in: "shown")
        }
    }

    /// Hands something that a page offers as a download to the iPhone's own sheet: save it to Files, send it. One at a
    /// time, since the next one would take the place of the file that is being shared.
    func share(_ url: URL) {
        guard wanted == nil else { return }
        let this = UUID()
        wanted = this
        Task {
            try? await Task.sleep(for: .milliseconds(400))
            if wanted == this { making = true }
        }
        Task {
            let answer = await away { Engine.shared.request(method: "GET", target: Pages.target(of: url), headers: [],
                                                            body: Data()) }
            guard wanted == this else { return }  // given up
            giveUpFile()
            guard answer.status == 200 else { return problem = answer.refusal }
            do {
                let file = try Self.file(answer.name ?? url.lastPathComponent, answer.body, in: "shared")
                let sheet = UIActivityViewController(activityItems: [file], applicationActivities: nil)
                UIApplication.shared.front?.present(sheet, animated: true)
            } catch {
                problem = "파일을 만들지 못했습니다: \(error.localizedDescription)"
            }
        }
    }

    /// Nobody waits for the file any more. Python ends what it has begun, and keeps the parties it worked out.
    func giveUpFile() { (wanted, making) = (nil, false) }

    /// A file for the iPhone to show or to send; the one before it is not needed any more.
    private static func file(_ name: String, _ data: Data, in place: String) throws -> URL {
        let files = FileManager.default, folder = files.temporaryDirectory.appendingPathComponent(place)
        try? files.removeItem(at: folder)
        try files.createDirectory(at: folder, withIntermediateDirectories: true)
        let file = folder.appendingPathComponent(name)
        try data.write(to: file)
        return file
    }

    /// Something was saved or changed on a page: the other tabs show it when they are opened next.
    func changed(in view: UIView?) {
        for tab in tabs.values where tab.view !== view { tab.stale = true }
        look()
    }

    // MARK: - Scans

    /// Looks at what the program has read, and again as long as it is reading. A scan of this profile that it does not
    /// know yet is given to it: the app was ended before that, say.
    func look() {
        guard started != nil else { return }
        lookAgain = true
        guard !looking else { return }
        looking = true
        Task {
            defer { looking = false }
            struct List: Decodable, Sendable { var scans: [Scan] }
            var asked = Set<String>()
            while lookAgain {
                lookAgain = false
                let whose = profile
                let list = try? await ask(List.self, home + "api/scans").scans
                guard whose == profile else {  // it is another box by now
                    lookAgain = true
                    continue
                }
                guard let list else { continue }
                scans = list
                let new = model.saved.first { file in
                    model.notes[file.id]?.profile == whose && !asked.contains(file.id) && !leaving.contains(file.id)
                        && !file.manifest.pokemon.isEmpty && !list.contains { $0.filename == file.id }
                }
                if let new {
                    asked.insert(new.id)
                    _ = try? await take(new)  // why it is not taken is told when the user opens it
                    lookAgain = true
                } else if list.contains(where: \.busy) {
                    try? await Task.sleep(for: .milliseconds(500))
                    lookAgain = true
                }
            }
        }
    }

    /// Gives the file to the program, and gets the scan's id in it.
    private func take(_ scan: SavedScan) async throws -> String {
        let whose = model.notes[scan.id]?.profile.flatMap { id in profiles.contains { $0.id == id } ? id : nil } ?? profile
        let id = try await away { Result { try Engine.shared.take(scan.url, profile: whose) } }.get()
        model.note(scan.id) { $0.profile = whose }
        return id
    }

    /// The scan is saved: what was read of it opens, to be looked at and put into the box. A recording takes a while
    /// to be read, and whoever does something else meanwhile stays there: the scan tab shows that one is waiting.
    private func scanEnded(_ scan: SavedScan) {
        if scan.manifest.measured.recording != nil, part != .scan || !way.isEmpty { return look() }
        part = .scan
        way = scan.manifest.pokemon.isEmpty ? [.record(scan.id)] : [.review(scan.id)]
    }

    /// Opens a scan from the list. One in which nothing was read has no page, only the record of how it went.
    func open(_ row: ScanRow) {
        way = [row.file?.manifest.pokemon.isEmpty == true ? .record(row.id) : .review(row.id)]
    }

    /// Shows a scan's page in the web view for it, once the program has started. It may not know the scan yet. False
    /// when there is nothing to show; what went wrong is told.
    func openReview(of name: String) async -> Bool {
        review.empty = true  // the page is of the scan before
        var id = scans.first { $0.filename == name && !$0.failed }?.id
        if id == nil, let file = model.saved.first(where: { $0.id == name }) {
            do { id = try await take(file) } catch { problem = error.localizedDescription }
        }
        guard let id, let url = URL(string: Pages.origin + home + "?scan=" + id) else { return false }
        review.load(url)
        look()
        return true
    }

    /// Takes a scan off this phone: the file and the pictures that were read. What was saved stays in the box.
    func delete(_ row: ScanRow, staying: Bool = false) async {
        struct Freed: Decodable, Sendable { var freed: Int }
        // The program forgets the scan before its file is gone: meanwhile it must not be taken for a new one.
        leaving.insert(row.id)
        defer { leaving.remove(row.id) }
        // As it is now: the program may have read the scan since the row was drawn.
        if let read = scans.first(where: { $0.filename == row.id }) {
            do {
                _ = try await ask(Freed.self, home + "api/scans/" + read.id, method: "DELETE")
            } catch {
                return problem = error.localizedDescription
            }
        }
        if let file = model.saved.first(where: { $0.id == row.id }) { model.delete(file) }
        scans.removeAll { $0.filename == row.id }
        if !staying { way = [] }
        look()
    }

    /// The scans of the shown profile, newest first.
    var rows: [ScanRow] {
        let files = model.saved.filter { file in
            guard let whose = model.notes[file.id]?.profile else { return true }
            return whose == profile || !profiles.contains { $0.id == whose }
        }
        let known = Dictionary(scans.map { ($0.filename, $0) }, uniquingKeysWith: { first, _ in first })
        let withFile = files.map { ScanRow(file: $0, read: known[$0.id], done: model.notes[$0.id]?.done == true) }
        let without = scans.filter { scan in !model.saved.contains { $0.id == scan.filename } }
            .map { ScanRow(file: nil, read: $0, done: model.notes[$0.filename]?.done == true) }
        return (withFile + without).sorted { $0.created > $1.created }
    }

    /// How many scans wait for the user, for the mark on the tab.
    var waiting: Int { rows.filter(\.waits).count }
}

/// A scan as the scan tab lists it: the file that this app wrote, what the program has read of it, and whether the user
/// is done with it.
struct ScanRow: Identifiable, Hashable {
    var file: SavedScan?
    var read: Program.Scan?
    var done: Bool

    var id: String { file?.id ?? read?.filename ?? "" }
    var created: Date { file?.manifest.created ?? Date(timeIntervalSince1970: read?.createdAt ?? 0) }
    var title: String { created.formatted(SavedScan.day) }

    /// Something of it is not in the box yet, and the user has not said that this is all.
    var waits: Bool {
        guard !done else { return false }
        guard let read else { return file?.manifest.pokemon.isEmpty == false }
        return read.busy || read.failed || (read.individuals ?? 0) > read.saved
    }

    var summary: String {
        guard let read else {
            guard let file, !file.manifest.pokemon.isEmpty else { return "읽은 포켓몬 없음" }
            return "\(file.manifest.pokemon.count)마리 · 아직 박스에 넣지 않음"
        }
        if read.busy { return "읽은 것을 정리하는 중" }
        if read.failed { return "정리하지 못했습니다. 열면 다시 읽습니다" }
        let all = read.individuals ?? 0
        if all == 0 { return "읽은 포켓몬 없음" }
        return read.saved == 0 ? "\(all)마리 읽음" : read.saved >= all ? "\(all)마리 모두 저장"
            : "\(all)마리 중 \(read.saved)마리 저장"
    }
}

extension Engine.Answer {
    /// The name of the file that the answer is: attachment; filename*=UTF-8''…
    var name: String? {
        guard let told = headers.first(where: { $0.0.lowercased() == "content-disposition" })?.1 else { return nil }
        let parts = told.split(separator: ";").map { $0.trimmingCharacters(in: .whitespaces) }
        if let wide = parts.first(where: { $0.lowercased().hasPrefix("filename*=utf-8''") }) {
            return String(wide.dropFirst("filename*=utf-8''".count)).removingPercentEncoding
        }
        return parts.first { $0.lowercased().hasPrefix("filename=") }
            .map { $0.dropFirst("filename=".count).trimmingCharacters(in: CharacterSet(charactersIn: "\"")) }
    }
}

extension UIApplication {
    /// What is shown on top of everything else, for what only UIKit can present.
    var front: UIViewController? {
        var top = connectedScenes.compactMap { ($0 as? UIWindowScene)?.keyWindow }.first?.rootViewController
        while let next = top?.presentedViewController { top = next }
        return top
    }
}
