import Foundation

/// The App Group the app and its home-screen widget share: the app saves the church's coming gatherings
/// there, and the widget reads them.
///
/// Tools that install the app with a personal Apple ID (AltStore, Sideloadly) sign it again with their
/// own group name, so the name is read from the installed provisioning profile when there is one.
enum AppGroup {
    static let defaultIdentifier = "group.com.pizzatechnologies.ecclesia.connect"
    static let widgetDataKey = "widgetData"

    static let identifier: String = {
        guard let url = Bundle.main.url(forResource: "embedded", withExtension: "mobileprovision"),
              let data = try? Data(contentsOf: url),
              let text = String(data: data, encoding: .isoLatin1),
              let start = text.range(of: "<?xml"),
              let end = text.range(of: "</plist>", range: start.upperBound..<text.endIndex),
              let plistData = String(text[start.lowerBound..<end.upperBound]).data(using: .isoLatin1),
              let plist = (try? PropertyListSerialization.propertyList(from: plistData, format: nil)) as? [String: Any],
              let entitlements = plist["Entitlements"] as? [String: Any],
              let groups = entitlements["com.apple.security.application-groups"] as? [String],
              !groups.isEmpty
        else { return defaultIdentifier }
        return groups.first(where: { $0.lowercased().contains("ecclesia") }) ?? groups[0]
    }()

    static var defaults: UserDefaults {
        return UserDefaults(suiteName: identifier) ?? .standard
    }
}
