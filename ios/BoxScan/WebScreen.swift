import SwiftUI
import UIKit
import WebKit

/// Answers a web view's requests for the app's own pages with the app's own Python. The pages have an address of
/// a kind of their own (boxscan://localhost/…) that only the app's web views can open: nothing listens on the phone,
/// and no other app or site can ask.
@MainActor
final class Pages: NSObject, WKURLSchemeHandler {
    nonisolated static let scheme = "boxscan"
    /// Where the pages come from, as the web view names it. Python takes requests from here as its own pages'.
    nonisolated static let origin = "boxscan://localhost"

    /// The most that a page may send with a request: a backup of the boxes has room. A screen recording is far more,
    /// and nothing in the app reads one: it would only fill the phone's memory.
    nonisolated static let limit = 64 * 1024 * 1024

    /// Called when a page has changed something that is saved, with the web view that it is in.
    var changed: (WKWebView) -> Void = { _ in }

    private let engine: Engine
    /// The requests that a web view still waits for, each with the id that Python knows it by.
    private var waiting: [ObjectIdentifier: String] = [:]

    init(engine: Engine) {
        self.engine = engine
    }

    /// All that a page has comes from the program: nothing in it is fetched from the internet.
    static func keepInside(_ pages: WKUserContentController) {
        let rules = ["^http", "^ws"].map { #"{"trigger": {"url-filter": "\#($0)"}, "action": {"type": "block"}}"# }
        WKContentRuleListStore.default().compileContentRuleList(
            forIdentifier: "inside", encodedContentRuleList: "[\(rules.joined(separator: ", "))]") { list, error in
            guard let list else { return assertionFailure("\(String(describing: error))") }
            pages.add(list)
        }
    }

    // MARK: - Requests

    func webView(_ webView: WKWebView, start urlSchemeTask: any WKURLSchemeTask) {
        let request = urlSchemeTask.request, url = request.url ?? URL(string: Self.origin + "/")!
        let target = Self.target(of: url), id = UUID().uuidString, engine = engine
        let calculations = (webView as? PageView)?.calculations, width = (webView as? PageView)?.width
        waiting[ObjectIdentifier(urlSchemeTask)] = id
        func refuse(_ answer: Engine.Answer) {
            finish(urlSchemeTask, Self.response(to: url, answer.status, Dictionary(uniqueKeysWithValues: answer.headers)),
                   answer.body)
        }
        guard let body = Self.sent(with: request) else {
            return refuse(.refused(413, "휴대폰 앱은 이렇게 큰 파일을 받지 않습니다."))
        }
        if let refused = calculations?.refusal(target) { return refuse(refused) }
        if Place.calculates(url) { calculations?.begin(id, target, answer: refuse) }
        Task {
            let (response, data) = await away {
                Self.answer(to: request, id, body: body, from: engine, width: width)
            }
            if Place.changes(request.httpMethod ?? "GET", url),
               (response as? HTTPURLResponse)?.statusCode ?? 500 < 300 {
                self.changed(webView)
            }
            calculations?.end(id)
            self.finish(urlSchemeTask, response, data)
        }
    }

    /// Gives the web view what it waits for, unless it has given that up or was told something else meanwhile.
    private func finish(_ task: any WKURLSchemeTask, _ response: URLResponse, _ data: Data) {
        guard waiting.removeValue(forKey: ObjectIdentifier(task)) != nil else { return }
        task.didReceive(response)
        task.didReceive(data)
        task.didFinish()
    }

    /// The page that waited for it is gone, say.
    func webView(_ webView: WKWebView, stop urlSchemeTask: any WKURLSchemeTask) {
        guard let id = waiting.removeValue(forKey: ObjectIdentifier(urlSchemeTask)) else { return }
        (webView as? PageView)?.calculations.leave(id)
    }

    /// The address as a server hears it: without where the server is.
    nonisolated static func target(of url: URL) -> String {
        let parts = URLComponents(url: url, resolvingAgainstBaseURL: true)
        let path = parts?.percentEncodedPath ?? ""
        return (path.isEmpty ? "/" : path) + (parts?.percentEncodedQuery.map { "?" + $0 } ?? "")
    }

    /// What a page says about its width: that of the screen, as it is written (server/phone.py), or another one.
    nonisolated static func viewport(_ width: Int?) -> String {
        (width.map { "width=\($0)" } ?? "width=device-width, initial-scale=1") + ", viewport-fit=cover"
    }

    nonisolated private static func answer(to request: URLRequest, _ id: String, body: Data, from engine: Engine,
                                           width: Int?) -> (URLResponse, Data) {
        let url = request.url ?? URL(string: origin + "/")!, target = target(of: url)
        let answer = engine.request(method: request.httpMethod ?? "GET", target: target,
                                    headers: (request.allHTTPHeaderFields ?? [:]).map { ($0.key, $0.value) },
                                    body: body, id: id)
        #if SELFTEST
        if ProcessInfo.processInfo.environment["BOXSCAN_SELFTEST"] != nil {  // ios/simulator-test.sh reads these
            let method = request.httpMethod ?? "GET", origin = request.value(forHTTPHeaderField: "Origin") ?? "-"
            fputs("SELFTEST request \(method) \(target) body \(body.count) origin \(origin)"
                  + " -> \(answer.status) \(answer.body.count)\n", stderr)
        }
        #endif
        var fields: [String: String] = [:]
        for (name, value) in answer.headers {
            fields[name] = fields[name].map { $0 + ", " + value } ?? value
        }
        // A web view does not follow a redirect that it gets here, so a small page goes on to the new address.
        if (300..<400).contains(answer.status), (request.httpMethod ?? "GET") == "GET",
           let location = fields["location"], let moved = URL(string: location, relativeTo: url),
           var next = URLComponents(url: moved, resolvingAgainstBaseURL: true) {
            next.scheme = scheme
            next.host = "localhost"
            next.port = nil
            let address = (try? JSONSerialization.data(withJSONObject: [next.string ?? origin + "/"])) ?? Data("[]".utf8)
            let page = "<!doctype html><meta charset=\"utf-8\"><script>location.replace("
                + String(decoding: address, as: UTF8.self) + "[0])</script>"
            return (response(to: url, 200, ["content-type": "text/html; charset=utf-8"]), Data(page.utf8))
        }
        var sent = answer.body
        if let width, fields["content-type"]?.hasPrefix("text/html") == true,
           let written = sent.range(of: Data(viewport(nil).utf8)) {
            sent.replaceSubrange(written, with: Data(viewport(width).utf8))
            fields["content-length"] = String(sent.count)
        }
        return (response(to: url, answer.status, fields), sent)
    }

    nonisolated private static func response(to url: URL, _ status: Int, _ fields: [String: String]) -> URLResponse {
        if let made = HTTPURLResponse(url: url, statusCode: status, httpVersion: "HTTP/1.1", headerFields: fields) {
            return made
        }
        return URLResponse(url: url, mimeType: nil, expectedContentLength: -1, textEncodingName: nil)
    }

    /// What a page sent with its request; nil when that is more than the app takes.
    nonisolated private static func sent(with request: URLRequest) -> Data? {
        if let body = request.httpBody { return body.count > limit ? nil : body }
        if let stream = request.httpBodyStream { return whole(stream) }
        return Data()
    }

    /// A request's body that comes as a stream (a file that a page sends), read to its end; nil as soon as it is
    /// more than the app takes.
    nonisolated private static func whole(_ stream: InputStream) -> Data? {
        var data = Data(), buffer = [UInt8](repeating: 0, count: 65_536)
        stream.open()
        defer { stream.close() }
        while true {
            let count = stream.read(&buffer, maxLength: buffer.count)
            guard count > 0 else { break }
            data.append(buffer, count: count)
            if data.count > limit { return nil }
        }
        return data
    }
}

final class PageView: WKWebView {
    /// How wide its page lays itself out; nil: as wide as the screen. See WebTab.fit.
    fileprivate(set) var width: Int?
    /// The recommendations that its page waits for.
    let calculations = Calculations(engine: .shared)
    /// The user has put a finger on the page.
    fileprivate var touched: () -> Void = {}

    override func hitTest(_ point: CGPoint, with event: UIEvent?) -> UIView? {
        if event?.type == .touches { touched() }
        return super.hitTest(point, with: event)
    }
}

/// One web view with a page of the program in it. Its links may lead to another tab, to the phone's browser or to a
/// file; what a page asks the user is asked by the app, since a web view shows no window by itself.
@MainActor
final class WebTab: NSObject, ObservableObject, WKNavigationDelegate, WKUIDelegate {
    let part: Part
    let view: PageView
    /// The page that is shown, as in Part.pages: a link on a page leads to its neighbour too.
    @Published private(set) var page = ""
    /// The page's own heading is out of sight, so the bar above has to say what this is.
    @Published private(set) var scrolled = false
    /// There is no page to see yet: the first one is on its way.
    @Published var empty = true { didSet { view.isHidden = empty } }
    /// Something was changed elsewhere since this page was read.
    var stale = false

    private weak var program: Program?
    private var watches: [NSKeyValueObservation] = []
    /// The address of the page that is there, unlike view.url, which is ahead while a page is on its way.
    private var there: URL?
    private var asked = false
    /// How far down the user has the page, or had it when iOS took its memory.
    private var down = 0.0
    /// The user has stopped the list of today's bosses on this page.
    private var halted = false
    /// The page that is on its way is the one that is there, read again (freshen).
    private var again = false
    /// Where such a page is kept until all of it is there. See settle.
    private var place: (down: Double, until: Date)?
    /// From here on the heading of a page is behind the bar.
    private static let heading = 56.0
    /// The pages are laid out for a width from here on.
    private static let narrowest = 300.0

    init(_ part: Part, of program: Program) {
        (self.part, self.program) = (part, program)
        let settings = WKWebViewConfiguration()
        settings.setURLSchemeHandler(program.pages, forURLScheme: Pages.scheme)
        Pages.keepInside(settings.userContentController)
        // WebKit's own way back to where a page was left can end with an empty screen (iOS 27.3): when the page is too
        // short at first it stays at its top, but only the part that was seen before is drawn. The app does it: settle.
        settings.userContentController.addUserScript(
            WKUserScript(source: "history.scrollRestoration = 'manual'", injectionTime: .atDocumentStart,
                         forMainFrameOnly: true))
        #if SELFTEST
        if ProcessInfo.processInfo.environment["BOXSCAN_SELFTEST"] != nil {
            // What goes wrong in a page's script is kept for the app's own test to report.
            let keep = "window.boxscanProblems = [];"
                + "addEventListener('error', e => boxscanProblems.push(String(e.message)));"
                + "addEventListener('unhandledrejection', e => boxscanProblems.push(String(e.reason)));"
            settings.userContentController.addUserScript(
                WKUserScript(source: keep, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        }
        #endif
        // About the size that it gets on the screen: a page may be there before its tab is opened.
        view = PageView(frame: CGRect(x: 0, y: 0, width: 390, height: 700), configuration: settings)
        super.init()
        view.calculations.changed = { [weak program] in program?.showWork() }
        view.touched = { [weak self] in self?.place = nil }
        view.navigationDelegate = self
        view.uiDelegate = self
        view.isOpaque = false
        view.backgroundColor = UIColor(Color.ground)
        view.scrollView.backgroundColor = UIColor(Color.ground)
        view.allowsLinkPreview = false  // a preview would load the page of another tab in here
        fit(view.bounds.width)
        view.registerForTraitChanges([UITraitPreferredContentSizeCategory.self]) { [weak self] (view: PageView, _) in
            self?.fit(view.bounds.width)
        }
        #if DEBUG
        view.isInspectable = true
        #endif
        watches = [
            view.observe(\.url) { [weak self] _, _ in MainActor.assumeIsolated { self?.moved() } },
            view.scrollView.observe(\.contentOffset) { [weak self] _, _ in MainActor.assumeIsolated { self?.slid() } },
            // A moment later: the web view goes to the top of a new page after it has told how long that is.
            view.scrollView.observe(\.contentSize) { [weak self] _, _ in DispatchQueue.main.async { self?.settle() } },
        ]
        // A page whose memory iOS took while the game was in front is read again as soon as the user is back.
        NotificationCenter.default.addObserver(forName: UIApplication.didBecomeActiveNotification, object: nil,
                                               queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { if let self, self.view.window != nil { self.freshen() } }
        }
    }

    /// The page is shown as large as the user has set the text for the iPhone, as far as it has room for that: it lays
    /// itself out for a narrower screen, and the web view fills this one with it. (The web view's own pageZoom makes
    /// it larger too, but leaves it as wide as it was, so the end of every line is out of sight.) Never smaller than it
    /// is written: a field whose letters are too small makes iOS zoom in when it is tapped.
    func fit(_ screen: Double) {
        guard screen > 0 else { return }
        let letters = UIFontMetrics(forTextStyle: .body).scaledValue(for: 100, compatibleWith: view.traitCollection)
        let scale = min(letters / 100, screen / Self.narrowest)
        let fitting = scale < 1.01 ? nil : Int((screen / scale).rounded())
        guard fitting != view.width else { return }
        view.width = fitting
        tell()
    }

    /// Tells the page that is open how wide it is to be; one that is read later says so itself (Pages).
    private func tell() {
        view.evaluateJavaScript("(() => { const said = document.querySelector('meta[name=viewport]'), wanted = '"
            + Pages.viewport(view.width) + "'; if (said && said.content !== wanted) said.content = wanted; })()")
    }

    /// Opens the first page, unless the tab was opened for another one.
    func begin() { if !asked { home() } }

    private func moved() {
        guard let url = view.url, case .page(_, let path) = Place(url).kind, path != page else { return }
        page = path
    }

    private func slid() {
        // Told a moment later: a page that is laid out anew moves too, while SwiftUI is drawing. It may be back by then.
        DispatchQueue.main.async {
            if self.there != nil { self.down = self.view.scrollView.contentOffset.y }
            if self.past != self.scrolled { self.scrolled = self.past }
            self.settle()
        }
    }

    /// The page has been moved so far that its heading is behind the bar.
    private var past: Bool {
        let scroll = view.scrollView
        return scroll.contentOffset.y + scroll.adjustedContentInset.top > Self.heading * scroll.zoomScale
    }

    /// Opens the tab's first page, of the profile that is shown now.
    func home() { go(part.pages[0].path) }

    /// One of the tab's pages.
    func go(_ path: String) {
        guard let program, let url = URL(string: Pages.origin + program.home + path) else { return }
        load(url)
    }

    func load(_ url: URL) {
        (asked, stale, halted, again) = (true, false, false, false)
        // Another place on the page that is open already is no new page for a web view, but the box opens the Pokémon
        // that its address names when it is read.
        if let there, Pages.target(of: there) == Pages.target(of: url), let fragment = url.fragment() {
            view.evaluateJavaScript("location.hash = \(Self.quoted(fragment)); location.reload()")
        } else {
            view.load(URLRequest(url: url))
        }
    }

    /// The first press goes up to the top of the page, one there goes to the tab's first page.
    func backToTheStart() {
        let scroll = view.scrollView, top = -scroll.adjustedContentInset.top
        place = nil
        if scroll.contentOffset.y > top + 1 {
            down = top
            scroll.setContentOffset(CGPoint(x: scroll.contentOffset.x, y: top), animated: true)
        } else if page != part.pages[0].path {
            home()
        }
    }

    /// The user does not want to wait for a recommendation. True when it was the list of today's bosses: that is gone
    /// on with when the tab is chosen, or when the user says so (Program.goOn).
    func stopCalculating() -> Bool {
        let list = view.calculations.stop()
        if list { halted = true }
        return list
    }

    /// Reads the page again when something was changed elsewhere meanwhile. The user finds it where they left it. For
    /// the rest of a list that was stopped the page that is there asks: a new one would not know the weather and the
    /// other things that the user has chosen for it.
    func freshen() {
        if stale {
            (stale, halted, again) = (false, false, true)
            view.reload()
        } else if halted {
            halted = false
            place = (down, .now + 5)  // its cards are short until their parties are there again
            view.evaluateJavaScript("document.querySelector('#raids-form')?.requestSubmit()")
        }
    }

    /// Keeps a page that was read again where the user had left it, or as far down as it reaches: what is in it comes bit
    /// by bit, and meanwhile WebKit stays with something that was further down or up before. Not once the user touches it.
    private func settle() {
        guard let place, place.until > .now else { return }
        let scroll = view.scrollView, top = -scroll.adjustedContentInset.top
        let last = scroll.contentSize.height + scroll.adjustedContentInset.bottom - scroll.bounds.height
        let there = max(top, min(place.down, last))
        if abs(scroll.contentOffset.y - there) > 1 { scroll.contentOffset.y = there }
    }

    private static func quoted(_ text: String) -> String {
        let packed = (try? JSONSerialization.data(withJSONObject: [text])) ?? Data("[\"\"]".utf8)
        return String(decoding: packed, as: UTF8.self) + "[0]"
    }

    func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
        view.calculations.leave()  // what the page before this one was waiting for
        place = again ? (down, .distantFuture) : nil
        (again, halted) = (false, false)
        there = view.url
        empty = false
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        tell()  // the user has set other letters while it was on its way
        place?.until = .now + 5  // its lists are there by then
    }

    // MARK: - Links

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction) async -> WKNavigationActionPolicy {
        guard let url = action.request.url else { return .cancel }
        guard url.scheme == Pages.scheme else {
            if url.scheme == "about" { return .allow }
            // A link out to the web (where the game data comes from) opens in the phone's browser, when it was tapped.
            if action.navigationType == .linkActivated, url.scheme == "https" || url.scheme == "http" {
                _ = await UIApplication.shared.open(url)
            }
            return .cancel
        }
        if action.shouldPerformDownload {
            program?.share(url)
            return .cancel
        }
        if program?.follow(url, from: self) == true { return .cancel }
        if action.targetFrame == nil {  // it asks for a window of its own, and there is only this one
            load(url)
            return .cancel
        }
        return .allow
    }

    /// iOS takes the memory of a page that has been out of sight for long. It comes back when it is looked at.
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        view.calculations.leave()
        (stale, there) = (true, nil)
        if webView.window != nil, UIApplication.shared.applicationState == .active { freshen() }
    }

    // MARK: - What a page asks the user (alert, confirm, prompt)

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo) async {
        _ = await ask(message, cancel: false)
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo) async -> Bool {
        await ask(message, cancel: true).agreed
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?,
                 initiatedByFrame frame: WKFrameInfo) async -> String? {
        let answer = await ask(prompt, text: defaultText ?? "", cancel: true)
        return answer.agreed ? answer.text : nil
    }

    private func ask(_ message: String, text: String? = nil, cancel: Bool) async -> (agreed: Bool, text: String?) {
        guard let front = UIApplication.shared.front else { return (false, nil) }
        return await withCheckedContinuation { done in
            let alert = UIAlertController(title: nil, message: message, preferredStyle: .alert)
            if let text { alert.addTextField { $0.text = text } }
            if cancel {
                alert.addAction(UIAlertAction(title: "취소", style: .cancel) { _ in
                    done.resume(returning: (false, nil))
                })
            }
            alert.addAction(UIAlertAction(title: "확인", style: .default) { [weak alert] _ in
                done.resume(returning: (true, alert?.textFields?.first?.text))
            })
            front.present(alert, animated: true)
        }
    }
}

/// The web view of a tab on the screen. It goes on under the tab bar, which floats over it.
struct WebTabView: View {
    @ObservedObject var tab: WebTab

    var body: some View {
        Kept(view: tab.view)
            .ignoresSafeArea(edges: .bottom)
            .onGeometryChange(for: Double.self) { $0.size.width } action: { tab.fit($0) }
            .overlay { if tab.empty { ProgressView() } }
    }

    private struct Kept: UIViewRepresentable {
        let view: WKWebView

        func makeUIView(context: Context) -> WKWebView { view }
        func updateUIView(_ view: WKWebView, context: Context) {}
    }
}
