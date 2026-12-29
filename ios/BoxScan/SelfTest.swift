#if SELFTEST
import UIKit
import WebKit

/// The app's own test in a simulator, only in a build with the SELFTEST condition, which ios/simulator-test.sh asks
/// for: the app that Xcode builds has none of it. With BOXSCAN_SELFTEST set it goes through the app the way a user
/// does, says each result in a line that begins with SELFTEST, and ends the app. "SELFTEST SHOT name" asks for a
/// picture of the screen; the app goes on when the file "shot-name" appears in its temporary folder, or after a
/// minute. Set to "start", it ends as soon as Python is ready.
@MainActor
struct SelfTest {
    let model: ScanModel, program: Program, trial: Trial

    func runIfAsked() async {
        guard let kind = ProcessInfo.processInfo.environment["BOXSCAN_SELFTEST"] else { return }
        let started = await start()
        if kind != "start" {
            await picture("home")
            await times(started)
            await battle(started)
            await limits()
            await share()
            await scan()
            await recording()
            await profiles()
            await pages()
            say("memory \(DeviceWatch.memory())MB with every tab open")
        }
        say("DONE")
        exit(0)
    }

    // MARK: - What it goes through

    private func start() async -> Engine.Started {
        while program.started == nil {
            if case .failed(let why) = program.state { fail("python: \(why)") }
            await pause(0.1)
        }
        let started = program.started!
        say("python \(started.info.python) loading \(started.loading.two) preparing \(started.preparing.two)"
            + " compiled \(started.compiled) home \(started.info.home) made-up \(started.seed.madeUp)"
            + " seed \(started.seed.box) box \(await box())")
        return started
    }

    private func times(_ started: Engine.Started) async {
        program.way = [.settings, .trial]
        trial.time()
        while trial.timing { await pause(0.1) }
        say("runs " + trial.runs.map { "\($0.status):\($0.seconds.two)" }.joined(separator: " ")
            + " party \(trial.party.count) memory \(DeviceWatch.memory())MB")
        if let problem = trial.problem { fail("measure: \(problem)") }
        guard trial.runs.count == Trial.rounds, trial.runs.allSatisfy({ $0.status == 200 }), !trial.party.isEmpty
        else { fail("measure: not every run gave a party") }
        for line in trial.record.split(separator: "\n") { say("record \(line)") }
        await picture("trial")
        program.way = []
    }

    /// The battle screen calculates a party by itself when its address names the boss.
    private func battle(_ started: Engine.Started) async {
        program.open(Trial.raid(started.seed))
        let tab = program.tab(.battle)
        var seen: [String: Any] = [:]
        let ready = await wait(120) {
            seen = await object("""
                (() => { const result = document.querySelector("#result"), status = document.querySelector("#status");
                return { origin: location.origin, shown: !!result && !result.hidden, address: location.href,
                status: status ? status.textContent : "", members: document.querySelectorAll("#party > *").length };
                })()
                """, in: tab)
            let status = seen["status"] as? String ?? ""
            return seen["shown"] as? Bool == true || !(status.isEmpty || status.hasPrefix("계산하고"))
        }
        say("battle origin \(seen["origin"] ?? "?") shown \(seen["shown"] ?? "?") members \(seen["members"] ?? "?")"
            + " status [\(seen["status"] ?? "?")] address \(seen["address"] ?? "?")")
        guard ready, program.part == .battle, seen["shown"] as? Bool == true, (seen["members"] as? Int ?? 0) > 0,
              seen["origin"] as? String == Pages.origin
        else { fail("the battle screen did not show a party") }
        await picture("battle")
        // The party is further down the page than the first picture reaches.
        _ = await text("(() => { document.querySelector('#party').scrollIntoView({ block: 'center' }); return ''; })()",
                       in: tab)
        await picture("party")

        // An address that the server moves, twice (/raids, to the profile's, to its raid page): a web view follows no
        // redirect of a scheme like this one, so each answer is a small page that goes on. The page it ends on is
        // the one that is open now, without the boss in its address.
        tab.view.load(URLRequest(url: URL(string: Pages.origin + "/raids")!))
        var arrived = ""
        _ = await wait(30) {
            arrived = await text("document.querySelector('#boss-list') && !location.search ? location.pathname : ''",
                                 in: tab)
            return !arrived.isEmpty
        }
        say("moved /raids -> \(arrived)")
        guard arrived == program.home + "raid" else { fail("a moved address did not arrive") }
    }

    /// What the app does not do: go to another computer, and take more from a page than there is room for.
    private func limits() async {
        let refused = await answer(to: "'api/raids/current/refresh', { method: 'POST' }")
        say("refresh \(refused)")
        guard refused.hasPrefix("502 "), refused.contains("받지 않습니다") else { fail("a download was not refused") }
        let large = await answer(to: "'api/raid/recommend', { method: 'POST', headers: { 'Content-Type': "
                                 + "'application/json' }, body: 'x'.repeat(\(Pages.limit) + 1) }")
        say("large \(large)")
        guard large.hasPrefix("413 ") else { fail("a body that is too large was not refused") }
    }

    /// A file that a page offers goes to the iPhone's own sheet.
    private func share() async {
        program.choose(.box)
        program.share(URL(string: Pages.origin + program.home + "api/exports/box.xlsx")!)
        guard await wait(60, { UIApplication.shared.front is UIActivityViewController }), !program.making
        else { fail("no sheet for a file: \(program.problem ?? "?")") }
        say("the box as a file is offered to be shared")
        await picture("share")
        UIApplication.shared.front?.dismiss(animated: false)
        guard await wait(10, { !(UIApplication.shared.front is UIActivityViewController) })
        else { fail("the sheet does not go away") }
    }

    /// The scan file that the script has put into the app's folder: it is read, one Pokémon is saved from its page,
    /// the box has it, and then the scan is deleted. The next build must leave a box with something in it alone.
    private func scan() async {
        program.choose(.scan)
        model.load()
        guard let row = program.rows.first, let file = row.file, row.waits, program.waiting == 1
        else { fail("the scan file is not in the list") }
        let all = file.manifest.pokemon.count, before = await box()
        await picture("waiting")
        program.open(row)
        let cards = "String(document.querySelectorAll('article.cand').length)"
        guard await wait(60, { await text(cards, in: program.review) == String(all) })
        else { fail("the scan's page shows \(await text(cards, in: program.review)) of \(all)") }
        // The icons of the first one's mega level are read from the picture, which the iPhone opens for Python.
        let mega = await text("document.querySelector('article.cand [name=mega_level]')?.value ?? 'none'",
                              in: program.review)
        say("mega level of the first one: \(mega)")
        guard mega == "2" else { fail("the mega level icons were not read") }
        let beyond = await text("String(\(Self.beyond))", in: program.review)
        guard beyond == "0" else { fail("the scan's page is wider than the screen by \(beyond)") }
        await picture("review")
        // The page is as the user left it after a look at another tab.
        let field = "[...document.querySelectorAll('article.cand [name=nickname]')].at(-1)"
        _ = await text("(() => { \(field).value = '잠깐'; return ''; })()", in: program.review)
        program.choose(.box)
        await pause(1.5)
        program.choose(.scan)
        await pause(1.5)
        let typed = await text("\(field).value", in: program.review)
        guard typed == "잠깐" else { fail("what was typed on the scan's page is gone: [\(typed)]") }
        _ = await text("(() => { document.querySelector('article.cand form button[type=submit]').click(); return ''; })()",
                       in: program.review)
        guard await wait(20, { await text("String(document.querySelectorAll('article.cand.saved').length)",
                                          in: program.review) == "1" })
        else { fail("the first card was not saved") }
        let after = await box()
        guard after == before + 1, await wait(10, { program.rows.first?.read?.saved == 1 })
        else { fail("the box had \(before) and has \(after)") }
        say("scan of \(all): box \(before) -> \(after), \(program.rows.first?.summary ?? "?")")
        await picture("saved")

        // The box's page was read before that: it is read again when its tab is opened.
        program.choose(.box)
        guard await wait(20, { await text("document.querySelector('#box-count').textContent", in: program.tab(.box))
            .contains(String(after)) })
        else { fail("the box's page does not count the new one") }
        await program.delete(row)
        await pause(1)  // what still looks for scans has looked
        guard program.rows.isEmpty, !FileManager.default.fileExists(atPath: file.url.path)
        else { fail("the scan was not deleted: \(program.rows.map(\.summary))") }
        say("deleted, box \(await box())")
    }

    /// The recording of the same two Pokémon, which the script has put into the temporary folder. The iPhone's own
    /// functions decode it and read its text here, so this is the way of a real one, but for choosing it in Photos.
    private func recording() async {
        let movie = URL.temporaryDirectory.appendingPathComponent("made-up.mov")
        guard FileManager.default.fileExists(atPath: movie.path) else { fail("there is no recording to read") }
        // Whoever looks at another tab meanwhile stays there. The scan waits in the list then, with a mark on its tab.
        model.read(movie, for: program.profile)
        guard model.phase == .recording, program.part == .box
        else { fail("the recording is not read: \(model.message ?? "?")") }
        guard await wait(300, { model.phase == .home && program.waiting == 1 }), program.part == .box, program.way.isEmpty
        else { fail("the end of the recording took the user away from the box, or it does not wait in the list") }
        program.choose(.scan)
        await picture("recorded")
        guard let row = program.rows.first, let manifest = row.file?.manifest,
              let read = manifest.measured.recording
        else { fail("no scan came of the recording: \(model.message ?? "?")") }
        let measured = manifest.measured, all = manifest.pokemon.count
        say("record " + Report(manifest).text.replacingOccurrences(of: "\n", with: " / "))
        say("recording \(read.size) of \(read.length.two) s read in \(read.took?.two ?? "?") s: \(measured.textRuns)"
            + " pictures, \(measured.textFailures) not read, \(all) Pokémon, \(measured.stopped ?? "?")")
        if measured.textFailures > 0, measured.textFailures == measured.textRuns {
            say("Apple Vision cannot read here: \(measured.textError ?? "?")")  // GitHub's virtual Macs
        } else {
            let values = """
                [...document.querySelectorAll('article.cand form')].map(form => ['cp', 'max_hp', 'iv_attack', 'iv_defense',
                'iv_stamina', 'fast_move', 'mega_level'].map(name => form.querySelector(`[name=${name}]`)?.value).join(' ')).join(' | ')
                """
            let wanted = "3818 187 15 14 13 물기 2 | 3104 158 1 12 0 애교부리기 "
            program.open(row)
            guard await wait(60, { await text(values, in: program.review) == wanted })
            else { fail("the recording was read as [\(await text(values, in: program.review))]") }
        }
        let left = (try? FileManager.default.contentsOfDirectory(
            atPath: URL.applicationSupportDirectory.appendingPathComponent("scans").path)) ?? []
        guard left.isEmpty, !FileManager.default.fileExists(atPath: movie.path) else { fail("the recording is still here") }
        await program.delete(row)
        await pause(1)
        guard program.rows.isEmpty else { fail("the recording's scan was not deleted") }
    }

    /// A second profile has a box of its own, and goes again.
    private func profiles() async {
        let first = program.profile, full = await box()
        await program.add("둘째")
        guard program.problem == nil, program.profiles.count == 2, program.profile != first,
              let second = program.profiles.first(where: { $0.id == program.profile })
        else { fail("no second profile: \(program.problem ?? "?")") }
        let empty = await box()
        program.choose(.scan)
        await picture("profiles")
        await program.rename(second, to: "부계정")
        let name = program.profiles.last?.name ?? "?"
        await program.remove(second)
        let left = await box()
        say("profiles: box of the second \(empty), renamed \(name), after its removal \(left)")
        guard empty == 0, name == "부계정", program.profile == first, left == full, program.rows.isEmpty
        else { fail("the profiles are mixed up") }
    }

    /// Every page of every tab opens without a problem in its script, and says something.
    private func pages() async {
        for part in Part.allCases where part != .scan {
            program.choose(part)
            let tab = program.tab(part)
            for page in part.pages {
                tab.go(page.path)
                var seen: [String: Any] = [:], before = ""
                let ready = await wait(60) {
                    seen = await object("""
                        ({ path: location.pathname, state: document.readyState, app: document.documentElement.className,
                        text: document.body.innerText, problems: (window.boxscanProblems || []).join(" | "),
                        beyond: \(Self.beyond) })
                        """, in: tab)
                    let now = seen["text"] as? String ?? "", same = now == before
                    before = now
                    await pause(0.4)
                    return same && now.count > 15 && !now.contains("불러오는 중")
                        && seen["state"] as? String == "complete" && seen["path"] as? String == program.home + page.path
                }
                let problems = seen["problems"] as? String ?? "?", beyond = seen["beyond"] as? Int ?? -1
                say("page \(page.path) letters \((seen["text"] as? String ?? "").count) shown at \(Double(tab.view.scrollView.zoomScale).two)"
                    + " beyond the screen \(beyond) problems [\(problems)]")
                guard ready, problems.isEmpty, beyond == 0, seen["app"] as? String == "in-app"
                else { fail("the page \(page.path) did not open as it should") }
                await picture(page.path)
            }
        }
    }

    // MARK: - Tools

    /// How much wider a page is than it was laid out for: whoever moves it up would move it sideways too.
    private static let beyond =
        "Math.max(0, document.documentElement.scrollWidth - document.documentElement.clientWidth)"

    private func say(_ words: String) { fputs("SELFTEST \(words)\n", stderr) }

    private func fail(_ why: String) -> Never {
        say("FAILED \(why)")
        exit(1)
    }

    private func pause(_ seconds: Double) async { try? await Task.sleep(for: .seconds(seconds)) }

    private func wait(_ seconds: Double, _ done: () async -> Bool) async -> Bool {
        let end = Date(timeIntervalSinceNow: seconds)
        while Date() < end {
            if await done() { return true }
            await pause(0.25)
        }
        return false
    }

    /// A picture of a simulator can take many seconds on a busy Mac, so the screen stays until it is taken.
    private func picture(_ name: String) async {
        let taken = FileManager.default.temporaryDirectory.appendingPathComponent("shot-\(name)")
        try? FileManager.default.removeItem(at: taken)
        await pause(0.8)  // what moves on the screen has come to rest
        say("SHOT \(name)")
        _ = await wait(60) { FileManager.default.fileExists(atPath: taken.path) }
    }

    private func text(_ script: String, in tab: WebTab) async -> String {
        (try? await tab.view.evaluateJavaScript(script)) as? String ?? ""
    }

    private func object(_ script: String, in tab: WebTab) async -> [String: Any] {
        (try? await tab.view.evaluateJavaScript(script)) as? [String: Any] ?? [:]
    }

    /// What a request of a page is answered: "200 …", with what the answer says when it is refused.
    private func answer(to request: String) async -> String {
        let ask = "const answer = await fetch(\(request)); return answer.status + ' ' + (await answer.json()).detail;"
        return (try? await program.tab(.battle).view.callAsyncJavaScript(ask, arguments: [:], in: nil,
                                                                         contentWorld: .page)) as? String ?? "?"
    }

    private func box() async -> Int {
        struct Box: Decodable, Sendable {
            struct One: Decodable, Sendable {}
            var pokemon: [One]
        }
        return (try? await program.ask(Box.self, program.home + "api/pokemon").pokemon.count) ?? -1
    }
}

private extension Double {
    var two: String { formatted(.number.precision(.fractionLength(2))) }
}
#endif
