// What the widget shares with the app (src/widget.ts): the folder macOS gives them both, what's
// playing as the app writes it, and the requests the widget's buttons write for the app.
import AppIntents
import AppKit
import os
import SwiftUI
import WidgetKit

/// The names the app uses too (src/widget.ts).
enum Shared {
    static let group = "NMZYQ23YQ8.com.humpback.desktop"
    /// The signal that a button asked for something (in `requests/`).
    static let request = "com.humpback.desktop.widget.request"
    static let state = "now-playing.json"
    static let requests = "requests"
    static var folder: URL? {
        FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group)
    }
}

let log = Logger(subsystem: "com.humpback.desktop.widget", category: "widget")

/// Humpback's colours: Play's accent, and what's written on it.
enum Theme {
    static let accent = Color(red: 0x4F / 255, green: 0xD1 / 255, blue: 0xC5 / 255)
    static let onAccent = Color(red: 0x0B / 255, green: 0x1C / 255, blue: 0x2C / 255)
}

/// What's playing, as the app wrote it (`now-playing.json`; src/widget.ts's WidgetState).
struct Playing: Codable {
    struct Time: Codable {
        /// Seconds into the track at `at` (ms since 1970), of `duration`.
        var position: Double
        var duration: Double
        var at: Double
    }

    struct Dj: Codable {
        /// The DJ on now (Play's name for it; nil: none).
        var on: String?
        /// The one turning it on brings back.
        var last: String?
        var station: Bool
    }

    struct Can: Codable {
        var previous: Bool
        var next: Bool
    }

    struct Next: Codable {
        /// The queue item, for playing it.
        var id: Int
        var title: String
        var artist: String?
        /// Its cover's file in the folder.
        var cover: String?
    }

    var key: String
    var title: String
    var artist: String?
    var album: String?
    var playing: Bool
    /// 0 to 10 (half stars), or nil.
    var rating: Double?
    /// "half", "whole" or "thumbs"; and what a like is kept as.
    var scale: String
    var like: Int
    var cover: String?
    var time: Time?
    /// Nil: an older Play, which can't change the DJ from here.
    var dj: Dj?
    var can: Can
    var upNext: [Next]

    /// When the track would have started, had it played without a pause, and when it ends.
    var span: ClosedRange<Date>? {
        guard let time, time.duration > 0 else { return nil }
        let start = Date(timeIntervalSince1970: time.at / 1000 - time.position)
        return start...start.addingTimeInterval(time.duration)
    }
}

/// What a widget draws: what's playing (nil: nothing, or the app isn't running), its pictures,
/// and the widget's own choice of DJ.
struct Entry: TimelineEntry {
    let date: Date
    let now: Playing?
    let cover: NSImage?
    let upNext: [NSImage?]
    let chosen: ChosenDj

    static func read(chosen: ChosenDj) -> Entry {
        guard let folder = Shared.folder else {
            log.error("No shared folder")
            return Entry(date: .now, now: nil, cover: nil, upNext: [], chosen: chosen)
        }
        guard let data = try? Data(contentsOf: folder.appendingPathComponent(Shared.state)),
              let now = try? JSONDecoder().decode(Playing.self, from: data)
        else {
            return Entry(date: .now, now: nil, cover: nil, upNext: [], chosen: chosen)
        }
        func image(_ file: String?) -> NSImage? {
            file.flatMap { NSImage(contentsOf: folder.appendingPathComponent($0)) }
        }
        return Entry(date: .now, now: now, cover: image(now.cover), upNext: now.upNext.map { image($0.cover) }, chosen: chosen)
    }
}

/// A button's request to the app: a file in `requests/`, then the signal. (A widget can't put
/// anything in the signal itself.) The app reads them in order and takes them away.
struct Ask: AppIntent {
    static let title: LocalizedStringResource = "Ask Humpback"
    static let isDiscoverable = false

    /// "play-pause", "next", "previous", "moar", "rate", "dj", or "play-item".
    @Parameter(title: "What")
    var what: String
    /// A rating (1 to 10), or a queue item.
    @Parameter(title: "Number")
    var number: Int?
    /// A DJ (for "dj": none turns it off).
    @Parameter(title: "Name")
    var name: String?

    init() {}
    init(_ what: String, number: Int? = nil, name: String? = nil) {
        self.what = what
        self.number = number
        self.name = name
    }

    func perform() async throws -> some IntentResult {
        guard let folder = Shared.folder?.appendingPathComponent(Shared.requests) else { return .result() }
        let at = Int(Date.now.timeIntervalSince1970 * 1000)
        var request: [String: Any] = ["do": what, "at": at]
        switch what {
        case "rate": request["rating"] = number
        case "play-item": request["id"] = number
        case "dj": request["dj"] = name ?? NSNull()
        default: break
        }
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let data = try JSONSerialization.data(withJSONObject: request)
        // (Named so they sort in the order asked.)
        try data.write(to: folder.appendingPathComponent("\(at)-\(UUID().uuidString).json"), options: .atomic)
        DistributedNotificationCenter.default().postNotificationName(
            Notification.Name(Shared.request), object: nil, userInfo: nil, deliverImmediately: true)
        return .result()
    }
}

/// Which DJ the button turns on when none is: each widget's own (Edit Widget).
enum ChosenDj: String, AppEnum {
    case last, bridge, stretch, freeze, contempo, twofer, groupie, friends

    static let typeDisplayRepresentation: TypeDisplayRepresentation = "DJ"
    // (Play's names for them: frontend/src/player/stations.ts.)
    static let caseDisplayRepresentations: [ChosenDj: DisplayRepresentation] = [
        .last: "The last one",
        .bridge: "The Roadie",
        .stretch: "The Stagehand",
        .freeze: "The Residency",
        .contempo: "The Revival Night",
        .twofer: "The Encore",
        .groupie: "The Groupie",
        .friends: "The Plus One",
    ]
}

struct WidgetChoices: WidgetConfigurationIntent {
    static let title: LocalizedStringResource = "Now playing"
    static let description = IntentDescription("The DJ button turns on the DJ you choose, or the last one you had on.")

    @Parameter(title: "The DJ button turns on", default: .last)
    var dj: ChosenDj
}
