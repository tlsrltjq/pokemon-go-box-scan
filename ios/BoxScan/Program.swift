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
    struct Scan: Codable, Identifiable, Hashable, Sendable {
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

    /// What the user waits for, and how far that is.
    struct Work: Equatable {
        var what: String, progress = Engine.Progress()
        /// The user has just stopped it, and can go on with it.
        var stopped = false

        var words: String { progress.of > 0 ? "\(what) · \(progress.done)/\(progress.of)" : what }
    }

    /// Whether the user has the app before them, and whether it reads a screen or a recording.
    struct Attention: Equatable {
        var shown: Bool, scanning: Bool
    }

    /// A screen over the first one of the scan tab. A scan goes by the name of its file.
    enum Screen: Hashable {
        case review(String), record(String), settings, trial, privacy, licences

        /// It shows a scan, and that is of one box only.
        var ofAScan: Bool {
            switch self {
            case .review, .record: true
            case .settings, .trial, .privacy, .licences: false
            }
        }
    }

    @Published private(set) var state = State.off
    @Published private(set) var profiles: [Profile] = []
    /// The id of the profile whose box is shown.
    @Published private(set) var profile = ""
    @Published private(set) var scans: [Scan] = []
    /// Whether the program has said which scans it knows, for the shown profile.
    private(set) var listed = false
    @Published private(set) var part = Part.scan { didSet { showWork() } }
    @Published var way: [Screen] = []
    @Published var searching = false
    /// A picture that a scan was read from, shown over everything.
    @Published var picture: URL?
    /// Something takes a while that the user has asked for on the screen that is shown.
    @Published private(set) var work: Work?
    /// What did not work, for the user to read.
    @Published var problem: String?

    let model: ScanModel
    let pages = Pages(engine: .shared)
    /// Where a scan is looked at and saved.
    private(set) lazy var review = WebTab(.scan, of: self)
    private var tabs: [Part: WebTab] = [:]
    private var looking = false, lookAgain = false
    /// What Python was told last; nil before it has started.
    private(set) var attention: Attention?
    private var shown = true
    /// One after the other: what is told last is what counts.
    private let telling = DispatchQueue(label: "boxscan.attention")
    /// The names of the scans that are just being deleted.
    private var leaving = Set<String>()
    /// The file that the user waits for, by the id of the request for it.
    private var wanted: String?
    /// How far that file is, once it takes a while: one with a party against every boss in it, say.
    private var making: Engine.Progress? { didSet { showWork() } }
    /// The tab whose list of bosses the user has just stopped.
    private var stopped: Part? { didSet { showWork() } }

    init(_ model: ScanModel) {
        self.model = model
        pages.changed = { [weak self] view in self?.changed(in: view) }
        model.ended = { [weak self] scan in self?.scanEnded(scan) }
        model.loaded = { [weak self] in self?.look() }
        model.turned = { [weak self] in self?.attend() }
        for (name, front) in [(UIApplication.didEnterBackgroundNotification, false),
                              (UIApplication.willEnterForegroundNotification, true)] {
            NotificationCenter.default.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated {
                    self?.shown = front
                    self?.attend()
                }
            }
        }
    }

    // MARK: - Starting

    /// Starts Python, once. It takes a second or a few, away from the screen.
    func start() {
        guard case .off = state else { return }
        state = .starting
        shown = UIApplication.shared.applicationState != .background
        Task {
            switch await away({ Engine.shared.start() }) {
            case .success(let started):
                await loadProfiles()
                state = .on(started)
                attend()
                look()
                // The first web view takes a second or more to begin. The box is what is opened most: it is ready then.
                if model.phase == .home { tab(.box).begin() }
            case .failure(let error): state = .failed(error.plain)
            }
        }
    }

    var started: Engine.Started? {
        if case .on(let started) = state { return started }
        return nil
    }

    /// Tells Python when this has changed: new lists and recommendations ahead, which nobody has asked for, it sees to
    /// only while the user looks at the app and no scan needs the processor.
    private func attend() {
        let now = Attention(shown: shown, scanning: model.phase != .home)
        guard started != nil, now != attention else { return }
        attention = now
        telling.async {
            let working = Engine.shared.attend(shown: now.shown, scanning: now.scanning)
            #if SELFTEST
            fputs("SELFTEST attention shown \(now.shown) scanning \(now.scanning): Python works unasked \(working)\n", stderr)
            #else
            _ = working
            #endif
        }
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
        guard var list = try? await ask(List.self, "/api/profiles").profiles else { return }
        if list.isEmpty {  // an app that came without a box: it begins with an empty one
            let first = try? await ask(Profile.self, "/api/profiles", method: "POST", sending: ["name": "내 박스"])
            list = first.map { [$0] } ?? []
        }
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
        (scans, listed) = ([], false)
        way = way.filter { !$0.ofAScan }  // an open scan is of the other box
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
            let answer = await away { Engine.shared.request(method: "GET", target: Pages.target(of: url)) }
            guard answer.status == 200 else { return problem = answer.refusal }
            picture = try? Self.file("판독 근거.jpg", answer.body, in: "shown")
        }
    }

    /// Hands something that a page offers as a download to the iPhone's own sheet: save it to Files, send it. One at a
    /// time, since the next one would take the place of the file that is being shared.
    func share(_ url: URL) {
        guard wanted == nil else { return }
        let this = UUID().uuidString
        wanted = this
        Task {
            while true {
                try? await Task.sleep(for: .milliseconds(400))
                let progress = await away { Engine.shared.progress(of: this) }
                guard wanted == this else { return }
                if making != progress { making = progress }
            }
        }
        Task {
            let answer = await away { Engine.shared.request(method: "GET", target: Pages.target(of: url), id: this) }
            guard wanted == this else { return }  // given up
            (wanted, making) = (nil, nil)
            guard answer.status == 200 else { return problem = answer.refusal }
            do {
                let file = try Self.file(answer.name ?? url.lastPathComponent, answer.body, in: "shared")
                let sheet = UIActivityViewController(activityItems: [file], applicationActivities: nil)
                UIApplication.shared.front?.present(sheet, animated: true)
            } catch {
                problem = "파일을 만들지 못했습니다: \(error.plain)"
            }
        }
    }

    /// The user does not want to wait. Python ends what it calculates, and keeps the parties it has worked out.
    func stopWork() {
        guard making != nil, let given = wanted else {
            let part = part
            guard tabs[part]?.stopCalculating() == true else { return }
            stopped = part
            Task {
                try? await Task.sleep(for: .seconds(8))
                if stopped == part { stopped = nil }
            }
            return
        }
        (wanted, making) = (nil, nil)
        Task { await away { Engine.shared.giveUp(given) } }
    }

    /// The user wants the rest of the list after all: its page is read again, and goes on with what is missing.
    func goOn() {
        stopped = nil
        tabs[part]?.freshen()
    }

    /// Called when anything of it has changed. A file comes before the recommendations of the page that is shown.
    func showWork() {
        let now = making.map { Work(what: "파일을 만드는 중입니다", progress: $0) }
            ?? tabs[part]?.view.calculations.seen.map { Work(what: "추천을 계산하는 중입니다", progress: $0) }
            ?? (stopped == part ? Work(what: "추천 계산을 멈췄습니다", stopped: true) : nil)
        if now != work { work = now }
    }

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
                (scans, listed) = (list, true)
                model.note(list, of: whose)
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
        // Until the program has started, this is the profile that was shown last. Without one there has only been one.
        let shown = profiles.isEmpty ? UserDefaults.standard.string(forKey: "profile") : profile
        let files = model.saved.filter { file in
            guard let shown, let whose = model.notes[file.id]?.profile else { return true }
            return whose == shown || !profiles.isEmpty && !profiles.contains { $0.id == whose }
        }
        let known = Dictionary(scans.map { ($0.filename, $0) }, uniquingKeysWith: { first, _ in first })
        let withFile = files.map { file in
            let note = model.notes[file.id]
            return ScanRow(file: file, read: listed ? known[file.id] : note?.known, done: note?.done == true)
        }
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
