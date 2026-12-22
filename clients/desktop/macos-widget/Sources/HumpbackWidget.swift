// The Mac widget: what's playing in Humpback for desktop, with its buttons. The app (src/widget.ts)
// writes what's playing into the folder the two share and asks macOS to draw the widget again;
// the buttons write what they ask into the same folder and tell the app to look (Shared.swift).
import AppIntents
import SwiftUI
import WidgetKit

struct Provider: AppIntentTimelineProvider {
    func placeholder(in context: Context) -> Entry {
        Entry(date: .now, now: .sample, cover: nil, upNext: [], chosen: .last)
    }

    func snapshot(for choices: WidgetChoices, in context: Context) async -> Entry {
        let entry = Entry.read(chosen: choices.dj)
        // (In the gallery, with nothing playing: how it looks with something.)
        return context.isPreview && entry.now == nil ? placeholder(in: context) : entry
    }

    // (The app asks for a redraw whenever something changes, and the progress runs by itself:
    // there's nothing to schedule.)
    func timeline(for choices: WidgetChoices, in context: Context) async -> Timeline<Entry> {
        Timeline(entries: [Entry.read(chosen: choices.dj)], policy: .never)
    }
}

struct NowPlayingWidget: Widget {
    var body: some WidgetConfiguration {
        AppIntentConfiguration(kind: "now-playing", intent: WidgetChoices.self, provider: Provider()) { entry in
            WidgetView(entry: entry)
        }
        .configurationDisplayName("Now playing")
        .description("What's playing in Humpback, with its buttons.")
        .supportedFamilies([.systemSmall, .systemMedium, .systemLarge])
        // (Each size keeps its own room to the edges, as decided.)
        .contentMarginsDisabled()
    }
}

@main
struct HumpbackWidgets: WidgetBundle {
    var body: some Widget {
        NowPlayingWidget()
    }
}

extension Playing {
    /// For the gallery and the previews.
    static let sample = Playing(
        key: "1", title: "Monday Evening", artist: "Satin Tube", album: "Grate Slowly and See", playing: true, rating: 7,
        scale: "half", like: 6, cover: nil,
        time: Playing.Time(position: 62, duration: 214, at: Date.now.timeIntervalSince1970 * 1000),
        dj: Playing.Dj(on: "bridge", last: "bridge", station: false),
        can: Playing.Can(previous: true, next: true),
        upNext: [
            Playing.Next(id: 2, title: "Paper Lanterns", artist: "Satin Tube", cover: nil),
            Playing.Next(id: 3, title: "Slow Tide", artist: "The Quiet Rooms", cover: nil),
            Playing.Next(id: 4, title: "Glass Harbour", artist: "Mira Vale", cover: nil),
        ])
}

#Preview("Small", as: .systemSmall) {
    NowPlayingWidget()
} timeline: {
    Entry(date: .now, now: .sample, cover: nil, upNext: [], chosen: .last)
    Entry(date: .now, now: nil, cover: nil, upNext: [], chosen: .last)
}

#Preview("Medium", as: .systemMedium) {
    NowPlayingWidget()
} timeline: {
    Entry(date: .now, now: .sample, cover: nil, upNext: [], chosen: .last)
    Entry(date: .now, now: { var p = Playing.sample; p.scale = "thumbs"; p.rating = 8; p.playing = false; p.dj?.on = nil; return p }(), cover: nil, upNext: [], chosen: .freeze)
}

#Preview("Large", as: .systemLarge) {
    NowPlayingWidget()
} timeline: {
    Entry(date: .now, now: .sample, cover: nil, upNext: [], chosen: .last)
}
