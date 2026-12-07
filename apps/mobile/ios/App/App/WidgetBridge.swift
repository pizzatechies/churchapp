import UIKit
import WebKit
import WidgetKit

/// The app's side of the "Church events" home-screen widget.
///
/// The members app's pages send the church's coming gatherings with
/// `window.webkit.messageHandlers.ecclesiaWidget.postMessage(json)` (see portal/base.html); they are kept
/// in the App Group for the widget. Tapping the widget opens ecclesiaconnect://events, which shows the
/// Events page of the church the app is connected to.
final class WidgetBridge: NSObject, WKScriptMessageHandler {
    static let shared = WidgetBridge()

    private weak var webView: WKWebView?
    private var urlObservation: NSKeyValueObservation?
    private var pendingURL: URL?

    func attach(to webView: WKWebView) {
        self.webView = webView
        let controller = webView.configuration.userContentController
        controller.removeScriptMessageHandler(forName: "ecclesiaWidget")
        controller.add(self, name: "ecclesiaWidget")
        // Once the church's site is showing, open the page the widget asked for.
        urlObservation = webView.observe(\.url, options: [.new]) { [weak self] view, _ in
            self?.openPendingURL(in: view)
        }
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.name == "ecclesiaWidget", let json = message.body as? String, json.count < 200_000 else { return }
        let defaults = AppGroup.defaults
        guard defaults.string(forKey: AppGroup.widgetDataKey) != json else { return }
        defaults.set(json, forKey: AppGroup.widgetDataKey)
        WidgetCenter.shared.reloadAllTimelines()
    }

    /// Handles ecclesiaconnect:// links; returns false for anything else.
    @discardableResult
    func handle(_ url: URL) -> Bool {
        guard url.scheme?.lowercased() == "ecclesiaconnect" else { return false }
        guard let json = AppGroup.defaults.string(forKey: AppGroup.widgetDataKey),
              let data = json.data(using: .utf8),
              let object = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let page = object["url"] as? String,
              let target = URL(string: page)
        else { return true }
        pendingURL = target
        if let webView = webView {
            openPendingURL(in: webView)
        }
        return true
    }

    /// Only on the church site the app is already showing: never somewhere else.
    private func openPendingURL(in webView: WKWebView) {
        guard let target = pendingURL, let host = target.host?.lowercased(),
              webView.url?.host?.lowercased() == host else { return }
        pendingURL = nil
        if webView.url != target {
            webView.load(URLRequest(url: target))
        }
    }
}
