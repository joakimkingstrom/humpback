// The Mac widget (a first try: small and medium). The app (src/widget.ts) writes what's playing
// into the folder the two share; the widget draws it, and its buttons write what they ask into
// the same folder and tell the app to look.
import AppIntents
import os
import SwiftUI
import WidgetKit

/// What the widget shares with the app. The same names are in src/widget.ts.
enum Shared {
    static let group = "NMZYQ23YQ8.com.humpback.desktop"
    /// The signal that a button asked for something (in `request.json`).
    static let request = "com.humpback.desktop.widget.request"
    static var folder: URL? {
        FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group)
    }
}

let log = Logger(subsystem: "com.humpback.desktop.widget", category: "widget")

/// What's playing, as the app wrote it (`now-playing.json`).
struct Playing: Codable {
    var key: String
    var title: String
    var artist: String?
    var album: String?
    var playing: Bool
    var rating: Double?
    /// The cover's file in the folder, if there is one.
    var cover: String?
}

struct Entry: TimelineEntry {
    let date: Date
    let now: Playing?
    let cover: NSImage?
}

struct Provider: TimelineProvider {
    func placeholder(in context: Context) -> Entry {
        Entry(date: .now, now: Playing(key: "", title: "Monday Evening", artist: "Satin Tube", album: "Grate Slowly and See", playing: false), cover: nil)
    }

    func getSnapshot(in context: Context, completion: @escaping (Entry) -> Void) {
        completion(read())
    }

    // (The app asks for a redraw whenever something changes, so there's nothing to schedule.)
    func getTimeline(in context: Context, completion: @escaping (Timeline<Entry>) -> Void) {
        completion(Timeline(entries: [read()], policy: .never))
    }

    func read() -> Entry {
        guard let folder = Shared.folder else {
            log.error("No shared folder")
            return Entry(date: .now, now: nil, cover: nil)
        }
        guard let data = try? Data(contentsOf: folder.appendingPathComponent("now-playing.json")),
              let now = try? JSONDecoder().decode(Playing.self, from: data)
        else {
            log.info("Nothing playing (no now-playing.json)")
            return Entry(date: .now, now: nil, cover: nil)
        }
        let cover = now.cover.flatMap { NSImage(contentsOf: folder.appendingPathComponent($0)) }
        log.info("Read \(now.title, privacy: .public), playing: \(now.playing), cover: \(cover != nil)")
        return Entry(date: .now, now: now, cover: cover)
    }
}

/// A button's request to the app: written into the folder, then signalled. (A widget can't put
/// anything in the signal itself.)
struct Ask: AppIntent {
    static let title: LocalizedStringResource = "Ask Humpback"
    static let isDiscoverable = false

    @Parameter(title: "What")
    var what: String

    init() {}
    init(_ what: String) { self.what = what }

    func perform() async throws -> some IntentResult {
        guard let folder = Shared.folder else { return .result() }
        let request: [String: String] = ["do": what, "at": ISO8601DateFormatter().string(from: .now)]
        let data = try JSONSerialization.data(withJSONObject: request)
        try data.write(to: folder.appendingPathComponent("request.json"), options: .atomic)
        DistributedNotificationCenter.default().postNotificationName(
            Notification.Name(Shared.request), object: nil, userInfo: nil, deliverImmediately: true)
        log.info("Asked: \(what, privacy: .public)")
        return .result()
    }
}

// MARK: - The views

struct Cover: View {
    let image: NSImage?
    var body: some View {
        if let image {
            Image(nsImage: image).resizable().aspectRatio(contentMode: .fill)
        } else {
            Rectangle().fill(.gray.opacity(0.3))
        }
    }
}

/// Artist, then the track in bold, at the same size.
struct Names: View {
    let now: Playing?
    let size: CGFloat
    let lines: Int
    var body: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(now?.artist ?? "Humpback").font(.system(size: size)).lineLimit(1)
            Text(now?.title ?? "Nothing playing").font(.system(size: size, weight: .bold)).lineLimit(lines)
        }
    }
}

struct PlayPause: View {
    let playing: Bool
    let size: CGFloat
    var body: some View {
        Button(intent: Ask("play-pause")) {
            Image(systemName: playing ? "pause.fill" : "play.fill")
                .font(.system(size: size))
                .frame(width: size * 2.1, height: size * 2.1)
                .background(Circle().fill(Color(red: 0.31, green: 0.82, blue: 0.77)))
                .foregroundStyle(Color(red: 0.04, green: 0.11, blue: 0.17))
        }
        .buttonStyle(.plain)
    }
}

/// Small: the cover edge to edge, play/pause in the middle, the names at the foot.
struct SmallView: View {
    let entry: Entry
    var body: some View {
        ZStack(alignment: .bottomLeading) {
            LinearGradient(colors: [.clear, .black.opacity(0.7)], startPoint: .center, endPoint: .bottom)
                .padding(-20)
            Names(now: entry.now, size: 12, lines: 2).foregroundStyle(.white)
            Button(intent: Ask("play-pause")) {
                Image(systemName: entry.now?.playing == true ? "pause.fill" : "play.fill")
                    .font(.system(size: 20))
                    .frame(width: 44, height: 44)
                    .background(.ultraThinMaterial, in: Circle())
            }
            .buttonStyle(.plain)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .containerBackground(for: .widget) { Cover(image: entry.cover) }
    }
}

/// Medium: the cover on the left, the names beside it, the buttons at the foot.
struct MediumView: View {
    let entry: Entry
    var body: some View {
        HStack(alignment: .top, spacing: 14) {
            Cover(image: entry.cover)
                .frame(width: 142, height: 142)
                .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
            VStack(alignment: .leading, spacing: 6) {
                Names(now: entry.now, size: 13, lines: 2)
                if let album = entry.now?.album {
                    Text(album).font(.system(size: 12)).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer(minLength: 0)
                HStack(spacing: 8) {
                    Button(intent: Ask("previous")) { Image(systemName: "backward.end.fill").font(.system(size: 15)) }
                        .buttonStyle(.plain)
                    PlayPause(playing: entry.now?.playing == true, size: 15)
                    Button(intent: Ask("next")) { Image(systemName: "forward.end.fill").font(.system(size: 15)) }
                        .buttonStyle(.plain)
                    Spacer(minLength: 0)
                    Button(intent: Ask("moar")) {
                        Text("MOAR!").font(.system(size: 11, weight: .heavy))
                            .lineLimit(1)
                            .fixedSize()
                            .padding(.horizontal, 10).padding(.vertical, 6)
                            .background(Capsule().fill(Color(red: 0.31, green: 0.82, blue: 0.77)))
                            .foregroundStyle(Color(red: 0.04, green: 0.11, blue: 0.17))
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        // (The system's own background, glass where macOS draws it so: the text follows it, light
        // or dark.)
        .containerBackground(.background, for: .widget)
    }
}

struct WidgetView: View {
    @Environment(\.widgetFamily) var family
    let entry: Entry
    var body: some View {
        switch family {
        case .systemSmall: SmallView(entry: entry)
        default: MediumView(entry: entry)
        }
    }
}

struct NowPlayingWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "now-playing", provider: Provider()) { entry in
            WidgetView(entry: entry)
        }
        .configurationDisplayName("Now playing")
        .description("What's playing in Humpback, with its buttons.")
        .supportedFamilies([.systemSmall, .systemMedium])
    }
}

@main
struct HumpbackWidgets: WidgetBundle {
    var body: some Widget {
        NowPlayingWidget()
    }
}
