import UIKit
import Capacitor
import LocalAuthentication
import WebKit

class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession, options connectionOptions: UIScene.ConnectionOptions) {
        guard let windowScene = scene as? UIWindowScene else { return }

        window = UIWindow(windowScene: windowScene)
        window?.rootViewController = CAPBridgeViewController()
        window?.makeKeyAndVisible()

        SceneDelegateProxy.shared.scene(scene, willConnectTo: session, options: connectionOptions)

        if let window = window {
            AppLock.shared.attach(to: window)
            if let bridge = window.rootViewController as? CAPBridgeViewController, let webView = bridge.webView {
                WidgetBridge.shared.attach(to: webView)
            }
        }
        // Opened by tapping the home-screen widget.
        for context in connectionOptions.urlContexts {
            WidgetBridge.shared.handle(context.url)
        }
    }

    func scene(_ scene: UIScene, openURLContexts URLContexts: Set<UIOpenURLContext>) {
        for context in URLContexts {
            WidgetBridge.shared.handle(context.url)
        }
        SceneDelegateProxy.shared.scene(scene, openURLContexts: URLContexts)
    }

    func scene(_ scene: UIScene, continue userActivity: NSUserActivity) {
        SceneDelegateProxy.shared.scene(scene, continue: userActivity)
    }

    func sceneDidEnterBackground(_ scene: UIScene) {
        AppLock.shared.didEnterBackground()
    }

    func sceneWillEnterForeground(_ scene: UIScene) {
        AppLock.shared.willEnterForeground()
    }

    func sceneDidBecomeActive(_ scene: UIScene) {
        AppLock.shared.didBecomeActive()
    }
}

/// App lock: the app asks for Face ID, Touch ID or the iPhone passcode when it opens and when it
/// comes back after `grace` seconds away. On by default; members can switch it off on their Profile
/// page (which asks for Face ID first). iPhones without a passcode are never locked.
///
/// The church's pages talk to it with
/// `window.webkit.messageHandlers.ecclesiaApp.postMessage({action: "status" | "enable" | "disable"})`;
/// the answer arrives as an "ecclesia-app-lock" event.
final class AppLock: NSObject, WKScriptMessageHandler {
    static let shared = AppLock()

    private let enabledKey = "ecclesiaAppLockEnabled"
    private let grace: TimeInterval = 30

    private weak var window: UIWindow?
    private weak var webView: WKWebView?
    private var cover: UIView?
    private var locked = false
    private var prompting = false
    private var dismissed = false
    private var backgroundedAt: Date?

    var isEnabled: Bool {
        return UserDefaults.standard.object(forKey: enabledKey) as? Bool ?? true
    }

    var isAvailable: Bool {
        var error: NSError?
        return LAContext().canEvaluatePolicy(.deviceOwnerAuthentication, error: &error)
    }

    private var isActive: Bool {
        return isEnabled && isAvailable
    }

    // MARK: - Scene lifecycle

    func attach(to window: UIWindow) {
        self.window = window
        if let bridge = window.rootViewController as? CAPBridgeViewController, let webView = bridge.webView {
            self.webView = webView
            let controller = webView.configuration.userContentController
            controller.removeScriptMessageHandler(forName: "ecclesiaApp")
            controller.add(self, name: "ecclesiaApp")
        }
        if isActive {
            lock()
        }
    }

    func didEnterBackground() {
        guard !prompting else { return }
        backgroundedAt = Date()
        dismissed = false
        if isActive {
            // Hide the church's information from the app switcher straight away.
            showCover()
        }
    }

    func willEnterForeground() {
        guard let since = backgroundedAt else { return }
        backgroundedAt = nil
        if locked {
            return
        }
        if isActive && Date().timeIntervalSince(since) >= grace {
            lock()
        } else {
            hideCover()
        }
    }

    func didBecomeActive() {
        if locked && !prompting && !dismissed {
            authenticateToUnlock()
        }
    }

    // MARK: - Locking

    private func lock() {
        locked = true
        showCover()
    }

    private func unlock() {
        locked = false
        dismissed = false
        hideCover()
    }

    private func authenticateToUnlock() {
        guard isAvailable else {
            // The passcode was removed: never trap the member outside the app.
            unlock()
            return
        }
        authenticate(reason: "Unlock Ecclesia Connect") { [weak self] ok in
            if ok {
                self?.unlock()
            } else {
                self?.dismissed = true
            }
        }
    }

    private func authenticate(reason: String, completion: @escaping (Bool) -> Void) {
        guard !prompting else { return }
        prompting = true
        let context = LAContext()
        context.localizedCancelTitle = "Not now"
        context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: reason) { [weak self] success, _ in
            DispatchQueue.main.async {
                self?.prompting = false
                completion(success)
            }
        }
    }

    // MARK: - The church's pages

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.name == "ecclesiaApp" else { return }
        let action = (message.body as? [String: Any])?["action"] as? String ?? ""
        switch action {
        case "enable":
            UserDefaults.standard.set(true, forKey: enabledKey)
            report(ok: true)
        case "disable":
            if !isEnabled || !isAvailable {
                UserDefaults.standard.set(false, forKey: enabledKey)
                report(ok: true)
            } else {
                authenticate(reason: "Turn off the app lock") { [weak self] ok in
                    guard let self = self else { return }
                    if ok {
                        UserDefaults.standard.set(false, forKey: self.enabledKey)
                        self.report(ok: true)
                    } else {
                        self.report(ok: false, message: "The app lock is still on.")
                    }
                }
            }
        default:
            report(ok: true)
        }
    }

    private func report(ok: Bool, message: String = "") {
        let status: [String: Any] = [
            "available": isAvailable, "enabled": isEnabled, "ok": ok, "message": message, "graceSeconds": Int(grace),
        ]
        guard let data = try? JSONSerialization.data(withJSONObject: status),
              let json = String(data: data, encoding: .utf8) else { return }
        webView?.evaluateJavaScript("window.dispatchEvent(new CustomEvent('ecclesia-app-lock', {detail: \(json)}));",
                                    completionHandler: nil)
    }

    // MARK: - The lock screen

    private func showCover() {
        guard let window = window else { return }
        if cover == nil {
            cover = buildCover()
        }
        guard let cover = cover else { return }
        cover.frame = window.bounds
        if cover.superview == nil {
            window.addSubview(cover)
        }
        window.bringSubviewToFront(cover)
        cover.isHidden = false
    }

    private func hideCover() {
        cover?.isHidden = true
    }

    private func buildCover() -> UIView {
        let root = UIView()
        root.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        root.backgroundColor = UIColor(red: 0x0b / 255.0, green: 0x1d / 255.0, blue: 0x51 / 255.0, alpha: 1)

        let title = UILabel()
        title.text = "Ecclesia Connect is locked"
        title.textColor = .white
        title.font = .systemFont(ofSize: 22, weight: .semibold)
        title.textAlignment = .center
        title.numberOfLines = 0

        let hint = UILabel()
        hint.text = "Use Face ID, Touch ID or your passcode to open it."
        hint.textColor = UIColor(red: 0xc9 / 255.0, green: 0xd3 / 255.0, blue: 0xef / 255.0, alpha: 1)
        hint.font = .systemFont(ofSize: 16)
        hint.textAlignment = .center
        hint.numberOfLines = 0

        let button = UIButton(type: .system)
        button.setTitle("Unlock", for: .normal)
        button.setTitleColor(UIColor(red: 0x07 / 255.0, green: 0x15 / 255.0, blue: 0x41 / 255.0, alpha: 1), for: .normal)
        button.titleLabel?.font = .systemFont(ofSize: 17, weight: .semibold)
        button.backgroundColor = UIColor(red: 0xe2 / 255.0, green: 0xb4 / 255.0, blue: 0x3f / 255.0, alpha: 1)
        button.layer.cornerRadius = 22
        button.contentEdgeInsets = UIEdgeInsets(top: 12, left: 32, bottom: 12, right: 32)
        button.addTarget(self, action: #selector(unlockTapped), for: .touchUpInside)

        let stack = UIStackView(arrangedSubviews: [title, hint, button])
        stack.axis = .vertical
        stack.alignment = .center
        stack.spacing = 14
        stack.setCustomSpacing(28, after: hint)
        stack.translatesAutoresizingMaskIntoConstraints = false
        root.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.centerYAnchor.constraint(equalTo: root.centerYAnchor),
            stack.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 32),
            stack.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -32),
        ])
        return root
    }

    @objc private func unlockTapped() {
        dismissed = false
        authenticateToUnlock()
    }
}
