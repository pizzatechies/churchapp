import CryptoKit
import SwiftUI
import UIKit
import WidgetKit

// The "Church events" home-screen widget: the church's gathering that is on now or next, and the one
// after. The members app hands the coming four weeks of gatherings to the app on every page (see
// portal/widget.py); the app keeps them in the App Group, and the widget works out what is on from those
// times by itself, refreshing when a gathering starts or ends and at midnight. The medium and large sizes
// also show the event's poster: the data links to a small copy that opens without the app's sign-in, and
// the widget keeps the posters it has downloaded.

// MARK: - Data

struct ChurchEvent: Decodable {
    let title: String
    let start: Double  // milliseconds
    let end: Double
    let at: String     // "8:00 pm", in the church's time
    let until: String
    let day: String    // "Tue"
    let date: String   // "8 Dec"
    let `where`: String?
    let online: Bool?
    let poster: String?

    var startDate: Date { Date(timeIntervalSince1970: start / 1000) }
    var endDate: Date { Date(timeIntervalSince1970: end / 1000) }
}

struct WidgetPayload: Decodable {
    let signedOut: Bool?
    let church: String?
    let url: String?
    let events: [ChurchEvent]?

    static func load() -> WidgetPayload? {
        guard let json = AppGroup.defaults.string(forKey: AppGroup.widgetDataKey),
              let data = json.data(using: .utf8) else { return nil }
        return try? JSONDecoder().decode(WidgetPayload.self, from: data)
    }

    static let sample = WidgetPayload(signedOut: false, church: "Your church", url: nil, events: [
        ChurchEvent(title: "Sunday Service", start: (Date().addingTimeInterval(3600 * 20).timeIntervalSince1970) * 1000,
                    end: (Date().addingTimeInterval(3600 * 23).timeIntervalSince1970) * 1000, at: "9:30 am", until: "12:30 pm",
                    day: "Sun", date: "", where: "", online: false, poster: nil),
        ChurchEvent(title: "Tuesday Prayers", start: (Date().addingTimeInterval(3600 * 80).timeIntervalSince1970) * 1000,
                    end: (Date().addingTimeInterval(3600 * 81).timeIntervalSince1970) * 1000, at: "8:00 pm", until: "9:00 pm",
                    day: "Tue", date: "", where: "Online · Google Meet", online: true, poster: nil),
    ])
}

struct Display {
    var church = ""
    var kicker = ""
    var title = ""
    var when = ""
    var whereText = ""
    var then = ""
    var inline = ""
    var posterURL = ""
    var live = false

    static func make(_ payload: WidgetPayload?, at now: Date) -> Display {
        var d = Display()
        d.church = payload?.church ?? ""
        guard let payload = payload else {
            d.title = "Open the app to see your church's events"
            return d
        }
        if payload.signedOut == true {
            d.title = "Sign in to see your church's events"
            return d
        }
        let all = payload.events ?? []
        let coming = all.filter { $0.endDate > now }
        guard let first = coming.first else {
            d.title = all.isEmpty ? "No events coming up" : "Open the app to see what's next"
            return d
        }
        d.live = first.startDate <= now
        d.kicker = d.live ? "HAPPENING NOW" : "UP NEXT"
        d.title = first.title
        d.when = d.live ? "Until \(first.until)" : relative(first, now: now)
        d.whereText = first.where ?? ""
        d.posterURL = first.poster ?? ""
        d.inline = d.live ? "Now: \(first.title)" : "\(first.day) \(first.at) · \(first.title)"
        if coming.count > 1 {
            let next = coming[1]
            let sameDay = Calendar.current.isDate(next.startDate, inSameDayAs: first.startDate)
            d.then = "Then: \(next.title) · \(sameDay ? "" : next.day + " ")\(next.at)"
        }
        return d
    }

    private static func relative(_ event: ChurchEvent, now: Date) -> String {
        let calendar = Calendar.current
        let days = calendar.dateComponents([.day], from: calendar.startOfDay(for: now), to: calendar.startOfDay(for: event.startDate)).day ?? 0
        if days == 0 {
            return (calendar.component(.hour, from: event.startDate) >= 17 ? "Tonight" : "Today") + " at \(event.at)"
        }
        if days == 1 {
            return "Tomorrow at \(event.at)"
        }
        if days < 7 {
            let formatter = DateFormatter()
            formatter.locale = Locale(identifier: "en_US_POSIX")
            formatter.dateFormat = "EEEE"
            return "\(formatter.string(from: event.startDate)) at \(event.at)"
        }
        return "\(event.day) \(event.date) at \(event.at)"
    }
}

// MARK: - Timeline

struct NextEventEntry: TimelineEntry {
    let date: Date
    let display: Display
    var poster: UIImage? = nil
}

/// The posters the widget has downloaded, kept in its caches folder by link.
enum PosterStore {
    static let maxBytes = 3 * 1024 * 1024

    static var directory: URL {
        let caches = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0]
        return caches.appendingPathComponent("widget-posters", isDirectory: true)
    }

    static func file(for link: String) -> URL {
        let hash = Insecure.SHA1.hash(data: Data(link.utf8)).map { String(format: "%02x", $0) }.joined()
        return directory.appendingPathComponent(hash + ".jpg")
    }

    static func cached(_ link: String) -> UIImage? {
        guard !link.isEmpty else { return nil }
        return UIImage(contentsOfFile: file(for: link).path)
    }

    /// Downloads the posters not kept yet and forgets the ones no longer linked, then calls back.
    static func fetch(_ links: Set<String>, completion: @escaping () -> Void) {
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let keep = Set(links.map { file(for: $0).lastPathComponent })
        let existing = (try? FileManager.default.contentsOfDirectory(atPath: directory.path)) ?? []
        for name in existing where !keep.contains(name) {
            try? FileManager.default.removeItem(at: directory.appendingPathComponent(name))
        }
        let group = DispatchGroup()
        for link in links {
            guard let url = URL(string: link), url.scheme == "https" || url.scheme == "http",
                  !FileManager.default.fileExists(atPath: file(for: link).path) else { continue }
            group.enter()
            var request = URLRequest(url: url)
            request.timeoutInterval = 15
            URLSession.shared.dataTask(with: request) { data, response, _ in
                defer { group.leave() }
                guard (response as? HTTPURLResponse)?.statusCode == 200, let data = data, data.count < maxBytes,
                      let image = UIImage(data: data), let small = shrink(image, maxSide: 600).jpegData(compressionQuality: 0.85)
                else { return }
                try? small.write(to: file(for: link), options: .atomic)
            }.resume()
        }
        group.notify(queue: .global()) { completion() }
    }

    private static func shrink(_ image: UIImage, maxSide: CGFloat) -> UIImage {
        let side = max(image.size.width, image.size.height)
        guard side > maxSide else { return image }
        let scale = maxSide / side
        let size = CGSize(width: (image.size.width * scale).rounded(), height: (image.size.height * scale).rounded())
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        return UIGraphicsImageRenderer(size: size, format: format).image { _ in image.draw(in: CGRect(origin: .zero, size: size)) }
    }
}

struct Provider: TimelineProvider {
    func placeholder(in context: Context) -> NextEventEntry {
        NextEventEntry(date: Date(), display: Display.make(.sample, at: Date()))
    }

    func getSnapshot(in context: Context, completion: @escaping (NextEventEntry) -> Void) {
        let payload: WidgetPayload? = WidgetPayload.load() ?? (context.isPreview ? WidgetPayload.sample : nil)
        let display = Display.make(payload, at: Date())
        completion(NextEventEntry(date: Date(), display: display, poster: PosterStore.cached(display.posterURL)))
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<NextEventEntry>) -> Void) {
        let now = Date()
        let payload = WidgetPayload.load()
        // What the widget shows changes when a gathering starts or ends, and at midnight ("Today", "Tomorrow").
        let week = now.addingTimeInterval(7 * 86400)
        var moments = Set<Date>()
        for event in payload?.events ?? [] {
            for moment in [event.startDate, event.endDate] where moment > now && moment < week {
                moments.insert(moment)
            }
        }
        var midnight = Calendar.current.startOfDay(for: now)
        for _ in 0..<7 {
            midnight = Calendar.current.date(byAdding: .day, value: 1, to: midnight) ?? midnight.addingTimeInterval(86400)
            moments.insert(midnight)
        }
        let times = [now] + moments.sorted().prefix(60)
        let displays = times.map { Display.make(payload, at: $0) }
        let refresh = times.last.map { max($0, now.addingTimeInterval(3600)) } ?? now.addingTimeInterval(3600)
        let links = Set((payload?.events ?? []).compactMap { $0.poster }.filter { !$0.isEmpty })
        PosterStore.fetch(links) {
            var pictures = [String: UIImage]()
            for link in Set(displays.map { $0.posterURL }) where !link.isEmpty {
                pictures[link] = PosterStore.cached(link)
            }
            let entries = zip(times, displays).map { NextEventEntry(date: $0.0, display: $0.1, poster: pictures[$0.1.posterURL]) }
            completion(Timeline(entries: entries, policy: .after(refresh)))
        }
    }
}

// MARK: - Views

private let gold = Color(red: 0xf0 / 255, green: 0xcd / 255, blue: 0x72 / 255)
private let softText = Color(red: 0xc9 / 255, green: 0xd4 / 255, blue: 0xf5 / 255)

private func widgetGradient(live: Bool) -> LinearGradient {
    let colors = live
        ? [Color(red: 0x0f / 255, green: 0x51 / 255, blue: 0x32 / 255), Color(red: 0x19 / 255, green: 0x87 / 255, blue: 0x54 / 255)]
        : [Color(red: 0x10 / 255, green: 0x28 / 255, blue: 0x6e / 255), Color(red: 0x1e / 255, green: 0x43 / 255, blue: 0xb5 / 255)]
    return LinearGradient(colors: colors, startPoint: .topLeading, endPoint: .bottomTrailing)
}

extension View {
    /// iOS 17 and later want the widget's background through containerBackground; earlier versions
    /// draw it behind the content and need the padding the system adds on 17.
    @ViewBuilder
    func widgetBackground<B: View>(_ background: B) -> some View {
        if #available(iOSApplicationExtension 17.0, *) {
            self.containerBackground(for: .widget) { background }
        } else {
            self.padding(14).background(background)
        }
    }

    /// The lock screen widgets: no background of their own.
    @ViewBuilder
    func accessoryBackground() -> some View {
        if #available(iOSApplicationExtension 17.0, *) {
            self.containerBackground(for: .widget) { Color.clear }
        } else {
            self
        }
    }
}

struct NextEventView: View {
    @Environment(\.widgetFamily) private var family
    let entry: NextEventEntry

    var body: some View {
        content.widgetURL(URL(string: "ecclesiaconnect://events"))
    }

    private var content: AnyView {
        if #available(iOSApplicationExtension 16.0, *) {
            if family == .accessoryInline {
                return AnyView(Text(entry.display.inline.isEmpty ? entry.display.title : entry.display.inline).accessoryBackground())
            }
            if family == .accessoryRectangular {
                return AnyView(rectangular)
            }
        }
        return AnyView(homeScreen)
    }

    private var rectangular: some View {
        let d = entry.display
        return VStack(alignment: .leading, spacing: 1) {
            if !d.kicker.isEmpty {
                Text(d.kicker).font(.caption2).fontWeight(.bold)
            }
            Text(d.title).font(.headline).lineLimit(1)
            if !d.when.isEmpty {
                Text(d.when).font(.caption).lineLimit(1)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessoryBackground()
    }

    private var homeScreen: some View {
        let d = entry.display
        return HStack(alignment: .top, spacing: 12) {
            details
            if family != .systemSmall, let poster = entry.poster {
                Image(uiImage: poster)
                    .resizable()
                    .aspectRatio(contentMode: .fit)
                    .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                    .shadow(color: .black.opacity(0.3), radius: 4, y: 2)
                    .frame(maxWidth: family == .systemLarge ? 170 : 92, maxHeight: .infinity, alignment: .topTrailing)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .widgetBackground(widgetGradient(live: d.live))
    }

    private var details: some View {
        let d = entry.display
        return VStack(alignment: .leading, spacing: 2) {
            Text(d.church.isEmpty ? "Ecclesia Connect" : d.church)
                .font(.caption).fontWeight(.bold).foregroundColor(gold).lineLimit(1)
            Spacer(minLength: 4)
            if !d.kicker.isEmpty {
                Text(d.kicker)
                    .font(.system(size: 10, weight: .bold)).tracking(1.2)
                    .foregroundColor(d.live ? Color(red: 0xd1 / 255, green: 0xf5 / 255, blue: 0xe0 / 255) : gold)
            }
            Text(d.title)
                .font(.headline).foregroundColor(.white).lineLimit(2).minimumScaleFactor(0.85)
            if !d.when.isEmpty {
                Text(d.when).font(.subheadline).fontWeight(.semibold)
                    .foregroundColor(Color(red: 0xe3 / 255, green: 0xe9 / 255, blue: 0xfb / 255)).lineLimit(1)
            }
            if !d.whereText.isEmpty {
                Text(d.whereText).font(.caption).foregroundColor(softText).lineLimit(1)
            }
            if family != .systemSmall && !d.then.isEmpty {
                Text(d.then).font(.caption).foregroundColor(softText).lineLimit(family == .systemLarge ? 2 : 1).padding(.top, 4)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }
}

// MARK: - The widget

struct NextEventWidget: Widget {
    let kind = "NextEventWidget"

    var body: some WidgetConfiguration {
        StaticConfiguration(kind: kind, provider: Provider()) { entry in
            NextEventView(entry: entry)
        }
        .configurationDisplayName("Church events")
        .description("Your church's next gathering: when it is and how to join.")
        .supportedFamilies(Self.families)
    }

    private static var families: [WidgetFamily] {
        if #available(iOSApplicationExtension 16.0, *) {
            return [.systemSmall, .systemMedium, .systemLarge, .accessoryRectangular, .accessoryInline]
        }
        return [.systemSmall, .systemMedium, .systemLarge]
    }
}

@main
struct EcclesiaWidgets: WidgetBundle {
    var body: some Widget {
        NextEventWidget()
    }
}
