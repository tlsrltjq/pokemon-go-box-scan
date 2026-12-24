import SwiftUI
import UIKit
import WebKit

/// Answers a web view's requests for the app's own pages with the app's own Python. The pages have an address of
/// a kind of their own (boxscan://localhost/…) that only this web view can open: nothing listens on the phone, and
/// no other app or site can ask.
@MainActor
final class Pages: NSObject, WKURLSchemeHandler, WKNavigationDelegate, WKUIDelegate {
    nonisolated static let scheme = "boxscan"
    /// Where the pages come from, as the web view names it. Python takes requests from here as its own pages'.
    nonisolated static let origin = "boxscan://localhost"

    /// The most that a page may send with a request. A screen recording is far more, and nothing in the app reads
    /// one: it would only fill the phone's memory.
    nonisolated static let limit = 16 * 1024 * 1024

    private let engine: Engine
    /// The requests that the web view still waits for.
    private var waiting = Set<ObjectIdentifier>()

    init(engine: Engine) {
        self.engine = engine
    }

    // MARK: - Requests

    func webView(_ webView: WKWebView, start urlSchemeTask: any WKURLSchemeTask) {
        let request = urlSchemeTask.request, id = ObjectIdentifier(urlSchemeTask), engine = engine
        guard let body = Self.sent(with: request) else {
            let said = Data(#"{"detail":"휴대폰 앱의 시험판은 이렇게 큰 파일을 받지 않습니다."}"#.utf8)
            urlSchemeTask.didReceive(Self.response(to: request.url ?? URL(string: Self.origin + "/")!, 413,
                                                   ["content-type": "application/json"]))
            urlSchemeTask.didReceive(said)
            urlSchemeTask.didFinish()
            return
        }
        waiting.insert(id)
        Task {
            let (response, data) = await away { Self.answer(to: request, body: body, from: engine) }
            guard self.waiting.remove(id) != nil else { return }  // the web view gave it up meanwhile
            urlSchemeTask.didReceive(response)
            urlSchemeTask.didReceive(data)
            urlSchemeTask.didFinish()
        }
    }

    func webView(_ webView: WKWebView, stop urlSchemeTask: any WKURLSchemeTask) {
        waiting.remove(ObjectIdentifier(urlSchemeTask))
    }

    nonisolated private static func answer(to request: URLRequest, body: Data, from engine: Engine)
        -> (URLResponse, Data) {
        let url = request.url ?? URL(string: origin + "/")!
        let parts = URLComponents(url: url, resolvingAgainstBaseURL: true)
        var target = parts?.percentEncodedPath ?? "/"
        if target.isEmpty { target = "/" }
        if let query = parts?.percentEncodedQuery { target += "?" + query }
        let answer = engine.request(method: request.httpMethod ?? "GET", target: target,
                                    headers: (request.allHTTPHeaderFields ?? [:]).map { ($0.key, $0.value) },
                                    body: body)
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
        return (response(to: url, answer.status, fields), answer.body)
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

    // MARK: - Leaving the app's pages

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction) async
        -> WKNavigationActionPolicy {
        guard let url = navigationAction.request.url else { return .cancel }
        if url.scheme == Self.scheme || url.scheme == "about" { return .allow }
        // A link out to the web (where the game data comes from) opens in the phone's browser, when it was tapped.
        if navigationAction.navigationType == .linkActivated, url.scheme == "https" || url.scheme == "http" {
            _ = await UIApplication.shared.open(url)
        }
        return .cancel
    }

    // MARK: - What a page asks the user (alert, confirm, prompt): a web view shows none by itself

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo) async {
        _ = await ask(in: webView, message, cancel: false)
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo) async -> Bool {
        await ask(in: webView, message, cancel: true).agreed
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?,
                 initiatedByFrame frame: WKFrameInfo) async -> String? {
        let answer = await ask(in: webView, prompt, text: defaultText ?? "", cancel: true)
        return answer.agreed ? answer.text : nil
    }

    private func ask(in webView: WKWebView, _ message: String, text: String? = nil, cancel: Bool) async
        -> (agreed: Bool, text: String?) {
        guard var top = webView.window?.rootViewController else { return (false, nil) }
        while let next = top.presentedViewController { top = next }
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
            top.present(alert, animated: true)
        }
    }
}

/// One of the computer's web screens, drawn by the app's own Python.
struct WebScreen: UIViewRepresentable {
    let pages: Pages
    /// The page as the computer's browser would name it after the host: "/p/p-12ab34/raid".
    let target: String
    var made: (WKWebView) -> Void = { _ in }

    func makeUIView(context: Context) -> WKWebView {
        let settings = WKWebViewConfiguration()
        settings.setURLSchemeHandler(pages, forURLScheme: Pages.scheme)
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
        let view = WKWebView(frame: .zero, configuration: settings)
        view.navigationDelegate = pages
        view.uiDelegate = pages
        view.allowsBackForwardNavigationGestures = true
        view.isOpaque = false
        view.backgroundColor = UIColor(Color.ground)
        view.scrollView.backgroundColor = UIColor(Color.ground)
        #if DEBUG
        view.isInspectable = true
        #endif
        if let url = URL(string: Pages.origin + target) { view.load(URLRequest(url: url)) }
        made(view)
        return view
    }

    func updateUIView(_ view: WKWebView, context: Context) {}
}
