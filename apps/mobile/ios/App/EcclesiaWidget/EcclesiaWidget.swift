import SwiftUI
import WidgetKit

// The "Church events" home-screen widget: the church's gathering that is on now or next, and the one
// after. The members app hands the coming four weeks of gatherings to the app on every page (see
// portal/widget.py); the app keeps them in the App Group, and the widget works out what is on from those
// times by itself, refreshing when a gathering starts or ends and at midnight.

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
                    day: "Sun", date: "", where: "", online: false),
        ChurchEvent(title: "Tuesday Prayers", start: (Date().addingTimeInterval(3600 * 80).timeIntervalSince1970) * 1000,
                    end: (Date().addingTimeInterval(3600 * 81).timeIntervalSince1970) * 1000, at: "8:00 pm", until: "9:00 pm",
                    day: "Tue", date: "", where: "Online · Google Meet", online: true),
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
}

struct Provider: TimelineProvider {
    func placeholder(in context: Context) -> NextEventEntry {
        NextEventEntry(date: Date(), display: Display.make(.sample, at: Date()))
    }

    func getSnapshot(in context: Context, completion: @escaping (NextEventEntry) -> Void) {
        let payload: WidgetPayload? = WidgetPayload.load() ?? (context.isPreview ? WidgetPayload.sample : nil)
        completion(NextEventEntry(date: Date(), display: Display.make(payload, at: Date())))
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
        let entries = times.map { NextEventEntry(date: $0, display: Display.make(payload, at: $0)) }
        let refresh = times.last.map { max($0, now.addingTimeInterval(3600)) } ?? now.addingTimeInterval(3600)
        completion(Timeline(entries: entries, policy: .after(refresh)))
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
                Text(d.then).font(.caption).foregroundColor(softText).lineLimit(1).padding(.top, 4)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .widgetBackground(widgetGradient(live: d.live))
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
            return [.systemSmall, .systemMedium, .accessoryRectangular, .accessoryInline]
        }
        return [.systemSmall, .systemMedium]
    }
}

@main
struct EcclesiaWidgets: WidgetBundle {
    var body: some Widget {
        NextEventWidget()
    }
}
