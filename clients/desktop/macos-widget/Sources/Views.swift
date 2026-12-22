// The widget's three sizes, as decided (private plan, 22 Dec): small, the cover edge to edge;
// medium and large, the cover inset on the system's background (glass, where macOS draws it so).
import AppIntents
import SwiftUI
import WidgetKit

/// The links the app answers (src/widget.ts): Now playing, or just the app.
enum Links {
    static let nowPlaying = URL(string: "humpback://now-playing")!
    static let open = URL(string: "humpback://open")!
}

// MARK: - The parts

struct Cover: View {
    let image: NSImage?
    var body: some View {
        if let image {
            Image(nsImage: image).resizable().aspectRatio(contentMode: .fill)
        } else {
            Rectangle().fill(.quaternary)
                .overlay(Image(systemName: "music.note").font(.title).foregroundStyle(.tertiary))
        }
    }
}

/// The artist, then the track in bold, at the same size; the album 2pt smaller.
struct Names: View {
    let now: Playing
    let size: CGFloat
    let lines: Int
    var album = true
    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let artist = now.artist {
                Text(artist).font(.system(size: size)).foregroundStyle(.primary.opacity(0.85)).lineLimit(1)
            }
            Text(now.title).font(.system(size: size, weight: .bold)).lineLimit(lines)
            if album, let name = now.album {
                Text(name).font(.system(size: size - 2)).foregroundStyle(.secondary).lineLimit(1)
            }
        }
        // (The names keep their lines before anything else gives up room.)
        .layoutPriority(1)
    }
}

/// The rating, as the person rates: five stars (halves shown; a tap gives whole stars, halves are
/// the app's), or a thumb down and up.
struct Rating: View {
    let now: Playing
    let size: CGFloat
    var body: some View {
        let rating = Int((now.rating ?? 0).rounded())
        if now.scale == "thumbs" {
            HStack(spacing: size * 0.5) {
                let disliked = rating > 0 && rating <= 5
                let liked = rating > 5
                Button(intent: Ask("rate", number: 2)) {
                    Image(systemName: disliked ? "hand.thumbsdown.fill" : "hand.thumbsdown")
                }
                .help("Dislike")
                Button(intent: Ask("rate", number: now.like)) {
                    Image(systemName: liked ? "hand.thumbsup.fill" : "hand.thumbsup")
                }
                .help("Like")
            }
            .font(.system(size: size * 0.85))
            .buttonStyle(.plain)
        } else {
            HStack(spacing: 1) {
                ForEach(1...5, id: \.self) { star in
                    let symbol = rating >= star * 2 ? "star.fill" : rating == star * 2 - 1 ? "star.leadinghalf.filled" : "star"
                    Button(intent: Ask("rate", number: star * 2)) {
                        Image(systemName: symbol)
                            .foregroundStyle(rating >= star * 2 - 1 ? .primary : .tertiary)
                    }
                    .help(star == 1 ? "1 star" : "\(star) stars")
                }
            }
            .font(.system(size: size * 0.8))
            .buttonStyle(.plain)
        }
    }
}

/// Play/pause: filled, in the accent.
struct PlayPause: View {
    let playing: Bool
    let size: CGFloat
    var glassy = false
    var body: some View {
        Button(intent: Ask("play-pause")) {
            Image(systemName: playing ? "pause.fill" : "play.fill")
                .font(.system(size: size))
                .frame(width: size * 2.1, height: size * 2.1)
                .background {
                    if glassy {
                        Circle().fill(.ultraThinMaterial)
                    } else {
                        Circle().fill(Theme.accent).widgetAccentable()
                    }
                }
                .foregroundStyle(glassy ? Color.white : Theme.onAccent)
        }
        .buttonStyle(.plain)
        .help(playing ? "Pause" : "Play")
    }
}

/// Previous, play/pause, and next (each only while it works: a station can stop skipping).
struct Transport: View {
    let now: Playing
    let size: CGFloat
    var body: some View {
        HStack(spacing: (size * 0.8).rounded()) {
            Skip(what: "previous", symbol: "backward.end.fill", works: now.can.previous, size: size)
            PlayPause(playing: now.playing, size: size)
            Skip(what: "next", symbol: "forward.end.fill", works: now.can.next, size: size)
        }
    }
}

struct Skip: View {
    let what: String
    let symbol: String
    let works: Bool
    let size: CGFloat
    var body: some View {
        let icon = Image(systemName: symbol).font(.system(size: size))
        if works {
            Button(intent: Ask(what)) { icon }.buttonStyle(.plain).help(what == "next" ? "Next" : "Previous")
        } else {
            icon.foregroundStyle(.tertiary)
        }
    }
}

struct Moar: View {
    let size: CGFloat
    var body: some View {
        Button(intent: Ask("moar")) {
            Text("MOAR!")
                .font(.system(size: max(10, (size * 0.55).rounded()), weight: .heavy))
                .lineLimit(1)
                .fixedSize()
                .padding(.horizontal, 10)
                .padding(.vertical, 6)
                .background(Capsule().fill(Theme.accent).widgetAccentable())
                .foregroundStyle(Theme.onAccent)
        }
        .buttonStyle(.plain)
        .help("Another track that sounds like this one, next")
    }
}

/// The DJ: just its logo. On, in full, and a tap turns it off; off, dimmed, showing the one a
/// tap turns on (the widget's own choice, else the last one on). Left out for an older Play.
struct DjButton: View {
    let now: Playing
    let chosen: ChosenDj
    let size: CGFloat
    var body: some View {
        if let dj = now.dj {
            if let on = dj.on {
                Button(intent: Ask("dj")) { DjLogo(dj: on).frame(width: size, height: size) }
                    .buttonStyle(.plain)
                    .help("Turn the DJ off")
            } else if let next = chosen == .last ? dj.last : chosen.rawValue {
                Button(intent: Ask("dj", name: next)) { DjLogo(dj: next).frame(width: size, height: size).opacity(0.4) }
                    .buttonStyle(.plain)
                    .help("Turn the DJ on")
            } else {
                DjLogo(dj: "radio").frame(width: size, height: size).opacity(0.4)
            }
        }
    }
}

/// The progress bar and its times: they run by themselves while it plays.
struct Progress: View {
    let now: Playing
    var body: some View {
        if let span = now.span, let time = now.time {
            VStack(spacing: 3) {
                if now.playing {
                    ProgressView(timerInterval: span, countsDown: false) { EmptyView() } currentValueLabel: { EmptyView() }
                } else {
                    ProgressView(value: min(time.position, time.duration), total: time.duration)
                }
                HStack {
                    if now.playing {
                        Text(span.lowerBound, style: .timer)
                        Spacer(minLength: 0)
                        // (The time left.)
                        HStack(spacing: 0) {
                            Text("-")
                            Text(timerInterval: span, countsDown: true)
                        }
                        .fixedSize()
                    } else {
                        Text(clock(time.position))
                        Spacer(minLength: 0)
                        Text("-" + clock(time.duration - time.position))
                    }
                }
                .font(.system(size: 10).monospacedDigit())
                .foregroundStyle(.secondary)
            }
            .progressViewStyle(.linear)
            .tint(.primary)
        }
    }

    func clock(_ seconds: Double) -> String {
        let s = max(0, Int(seconds.rounded()))
        return String(format: "%d:%02d", s / 60, s % 60)
    }
}

/// Up next: tapping one plays it.
struct UpNext: View {
    let entry: Entry
    let now: Playing
    var body: some View {
        if !now.upNext.isEmpty {
            VStack(alignment: .leading, spacing: 6) {
                Text("UP NEXT").font(.system(size: 10, weight: .semibold)).kerning(0.6).foregroundStyle(.secondary)
                ForEach(Array(now.upNext.prefix(3).enumerated()), id: \.element.id) { i, next in
                    Button(intent: Ask("play-item", number: next.id)) {
                        HStack(spacing: 8) {
                            Cover(image: i < entry.upNext.count ? entry.upNext[i] : nil)
                                .frame(width: 28, height: 28)
                                .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                            VStack(alignment: .leading, spacing: 0) {
                                if let artist = next.artist {
                                    Text(artist).foregroundStyle(.secondary).lineLimit(1)
                                }
                                Text(next.title).fontWeight(.semibold).lineLimit(1)
                            }
                            .font(.system(size: 11))
                            Spacer(minLength: 0)
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .help("Play it now")
                }
            }
        }
    }
}

// MARK: - The sizes
//
// A tap anywhere but a button opens the app: at Now playing, or (with nothing playing) as it is.

/// Nothing playing (or the app isn't running): a way to open the app.
struct NothingView: View {
    let small: Bool
    var body: some View {
        VStack(spacing: small ? 8 : 10) {
            Image(systemName: "music.note").font(.system(size: small ? 22 : 26)).foregroundStyle(.secondary)
            Text("Nothing playing").font(.system(size: small ? 13 : 14, weight: .semibold))
            // (The whole widget opens the app: this says so.)
            Text("Open Humpback")
                .font(.system(size: 11, weight: .semibold))
                .padding(.horizontal, 10)
                .padding(.vertical, 5)
                .background(Capsule().fill(Theme.accent).widgetAccentable())
                .foregroundStyle(Theme.onAccent)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .padding(12)
        .widgetURL(Links.open)
        .containerBackground(.background, for: .widget)
    }
}

/// Small: the cover edge to edge, play/pause in the centre, the artist and track at the foot
/// over a shade.
struct SmallView: View {
    let entry: Entry
    let now: Playing
    var body: some View {
        ZStack(alignment: .bottomLeading) {
            LinearGradient(
                stops: [.init(color: .black.opacity(0.7), location: 0), .init(color: .black.opacity(0.25), location: 0.45), .init(color: .clear, location: 0.75)],
                startPoint: .bottom, endPoint: .top)
                .padding(-20)
            Names(now: now, size: 12, lines: 2, album: false)
                .foregroundStyle(.white)
                .padding(.horizontal, 13)
                .padding(.vertical, 12)
            PlayPause(playing: now.playing, size: 20, glassy: true)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .offset(y: -10)
        }
        .widgetURL(Links.nowPlaying)
        .containerBackground(for: .widget) { Cover(image: entry.cover) }
    }
}

/// Medium: the cover on the left; beside it the names and rating, then the progress, and the
/// buttons with the DJ and MOAR! at the end.
struct MediumView: View {
    let entry: Entry
    let now: Playing
    var body: some View {
        HStack(alignment: .top, spacing: 14) {
            Cover(image: entry.cover)
                .frame(width: 142, height: 142)
                .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
            // (Close together: two lines of the track's name only just fit.)
            VStack(alignment: .leading, spacing: 4) {
                Names(now: now, size: 13, lines: 2)
                Rating(now: now, size: 18)
                Spacer(minLength: 0)
                Progress(now: now)
                HStack(spacing: 12) {
                    Transport(now: now, size: 15)
                    Spacer(minLength: 0)
                    DjButton(now: now, chosen: entry.chosen, size: 18).padding(.trailing, 4)
                    Moar(size: 15)
                }
            }
        }
        .padding(14)
        .widgetURL(Links.nowPlaying)
        .containerBackground(.background, for: .widget)
    }
}

/// Large: the cover at the top left, the names and rating beside it; Up next and the progress
/// across; the DJ in the corner, the buttons in the middle, and MOAR! on the right.
struct LargeView: View {
    let entry: Entry
    let now: Playing
    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .center, spacing: 14) {
                Cover(image: entry.cover)
                    .frame(width: 128, height: 128)
                    .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
                VStack(alignment: .leading, spacing: 6) {
                    Names(now: now, size: 15, lines: 3)
                    Rating(now: now, size: 18)
                }
                Spacer(minLength: 0)
            }
            UpNext(entry: entry, now: now)
            Spacer(minLength: 0)
            Progress(now: now)
            ZStack {
                HStack {
                    DjButton(now: now, chosen: entry.chosen, size: 22)
                    Spacer(minLength: 0)
                    Moar(size: 22)
                }
                // (Left of centre: it evens out the room on either side.)
                Transport(now: now, size: 22).offset(x: -16)
            }
        }
        .padding(16)
        .widgetURL(Links.nowPlaying)
        .containerBackground(.background, for: .widget)
    }
}

struct WidgetView: View {
    @Environment(\.widgetFamily) var family
    let entry: Entry
    var body: some View {
        if let now = entry.now {
            switch family {
            case .systemSmall: SmallView(entry: entry, now: now)
            case .systemLarge, .systemExtraLarge: LargeView(entry: entry, now: now)
            default: MediumView(entry: entry, now: now)
            }
        } else {
            NothingView(small: family == .systemSmall)
        }
    }
}
