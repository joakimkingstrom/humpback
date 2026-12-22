// The DJs' logos (DjMarks, made from Play's), drawn as Play draws them. Each is two layers, its
// lines (ink) and its accent parts, so macOS's tinted styles can colour them apart; where one part
// covers another, what's under it is cut away, so a logo sits on anything.
import SwiftUI
import WidgetKit

struct DjLogo: View {
    /// The DJ's name in Play ("bridge"); one this widget doesn't know shows the radio.
    let dj: String
    var accent: Color = Theme.accent

    var body: some View {
        let layers = DjDrawing.layers(dj)
        ZStack {
            ForEach(Array(layers.ink.enumerated()), id: \.offset) { _, part in
                DjPart(path: part.path).fill(.primary).opacity(part.opacity)
            }
            ForEach(Array(layers.accent.enumerated()), id: \.offset) { _, part in
                DjPart(path: part.path).fill(accent).opacity(part.opacity)
            }
            .widgetAccentable()
        }
        .aspectRatio(1, contentMode: .fit)
        .accessibilityHidden(true)
    }
}

/// A part of a logo, drawn on 48 units, scaled to where it's put.
struct DjPart: Shape {
    let path: Path
    func path(in rect: CGRect) -> Path {
        let scale = min(rect.width, rect.height) / 48
        return path.applying(
            CGAffineTransform(scaleX: scale, y: scale)
                .concatenating(CGAffineTransform(translationX: rect.midX - 24 * scale, y: rect.midY - 24 * scale)))
    }
}

/// The logos' SVG, read into filled parts: only what DjMarks uses (g, rect, circle, ellipse and
/// path with M L H V A Q C Z; translate, scale and rotate).
enum DjDrawing {
    enum Role { case ink, accent, bg }

    struct Part {
        var path: Path
        var opacity: Double
    }

    struct Layers {
        var ink: [Part] = []
        var accent: [Part] = []
    }

    /// Each shape's paint as a filled area, in the order drawn.
    struct Painted {
        var area: CGPath
        var role: Role
        var opacity: Double
    }

    static func layers(_ dj: String) -> Layers {
        let svg = DjMarks.svg[dj] ?? DjMarks.svg["radio"] ?? "<svg></svg>"
        let painted = Reader.painted(svg)
        var out = Layers()
        for (i, paint) in painted.enumerated() where paint.role != .bg {
            // (What's drawn after covers it: cut away, as the web's paint would hide it.)
            var area = paint.area
            for later in painted[(i + 1)...] {
                area = area.subtracting(later.area)
            }
            let part = Part(path: Path(area), opacity: paint.opacity)
            if paint.role == .ink { out.ink.append(part) } else { out.accent.append(part) }
        }
        return out
    }

    private final class Reader: NSObject, XMLParserDelegate {
        var painted: [Painted] = []
        var transforms: [CGAffineTransform] = [.identity]

        static func painted(_ svg: String) -> [Painted] {
            let reader = Reader()
            let parser = XMLParser(data: Data(svg.utf8))
            parser.delegate = reader
            parser.parse()
            return reader.painted
        }

        func parser(_ parser: XMLParser, didStartElement name: String, namespaceURI: String?, qualifiedName: String?, attributes a: [String: String] = [:]) {
            let here = Self.transform(a["transform"]).concatenating(transforms.last ?? .identity)
            if name == "g" || name == "svg" {
                transforms.append(here)
                return
            }
            func n(_ key: String) -> CGFloat { CGFloat(Double(a[key] ?? "") ?? 0) }
            var path = Path()
            switch name {
            case "rect":
                let rect = CGRect(x: n("x"), y: n("y"), width: n("width"), height: n("height"))
                let r = n("rx")
                path = r > 0 ? Path(roundedRect: rect, cornerRadius: r) : Path(rect)
            case "circle":
                path = Path(ellipseIn: CGRect(x: n("cx") - n("r"), y: n("cy") - n("r"), width: 2 * n("r"), height: 2 * n("r")))
            case "ellipse":
                path = Path(ellipseIn: CGRect(x: n("cx") - n("rx"), y: n("cy") - n("ry"), width: 2 * n("rx"), height: 2 * n("ry")))
            case "path":
                path = Self.path(a["d"] ?? "")
            default:
                return
            }
            path = path.applying(here)
            let scale = sqrt(abs(here.a * here.d - here.b * here.c))
            let opacity = a["opacity"].flatMap(Double.init) ?? 1
            // (The fill first, then the line round it, as SVG paints them.)
            if let fill = Self.role(a["fill"]) {
                painted.append(Painted(area: path.cgPath, role: fill, opacity: opacity))
            }
            if let stroke = Self.role(a["stroke"]) {
                let width = (n("stroke-width") == 0 ? 1 : n("stroke-width")) * scale
                let style = StrokeStyle(lineWidth: width, lineCap: a["stroke-linecap"] == "butt" ? .butt : .round, lineJoin: .round)
                painted.append(Painted(area: path.strokedPath(style).cgPath, role: stroke, opacity: opacity))
            }
        }

        func parser(_ parser: XMLParser, didEndElement name: String, namespaceURI: String?, qualifiedName: String?) {
            if name == "g" || name == "svg" { transforms.removeLast() }
        }

        static func role(_ value: String?) -> Role? {
            switch value {
            case "ink": .ink
            case "accent": .accent
            case "bg": .bg
            default: nil
            }
        }

        /// SVG's transform list: applied right to left.
        static func transform(_ text: String?) -> CGAffineTransform {
            guard let text else { return .identity }
            var result = CGAffineTransform.identity
            let parts = text.split(separator: ")").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
            for part in parts {
                let bits = part.split(separator: "(")
                guard bits.count == 2 else { continue }
                let name = bits[0].trimmingCharacters(in: .whitespaces)
                let v = bits[1].split(whereSeparator: { $0 == " " || $0 == "," }).compactMap { Double($0) }.map { CGFloat($0) }
                var t = CGAffineTransform.identity
                switch name {
                case "translate" where !v.isEmpty:
                    t = CGAffineTransform(translationX: v[0], y: v.count > 1 ? v[1] : 0)
                case "scale" where !v.isEmpty:
                    t = CGAffineTransform(scaleX: v[0], y: v.count > 1 ? v[1] : v[0])
                case "rotate" where !v.isEmpty:
                    let (cx, cy) = v.count > 2 ? (v[1], v[2]) : (0, 0)
                    t = CGAffineTransform(translationX: -cx, y: -cy)
                        .concatenating(CGAffineTransform(rotationAngle: v[0] * .pi / 180))
                        .concatenating(CGAffineTransform(translationX: cx, y: cy))
                default: break
                }
                result = t.concatenating(result)
            }
            return result
        }

        /// SVG path data, absolute commands only (all DjMarks uses).
        static func path(_ d: String) -> Path {
            var tokens: [String] = []
            var number = ""
            for ch in d {
                if ch.isLetter, ch != "e" {
                    if !number.isEmpty { tokens.append(number); number = "" }
                    tokens.append(String(ch))
                } else if ch == " " || ch == "," {
                    if !number.isEmpty { tokens.append(number); number = "" }
                } else if ch == "-", !number.isEmpty, number.last != "e" {
                    tokens.append(number)
                    number = "-"
                } else {
                    number.append(ch)
                }
            }
            if !number.isEmpty { tokens.append(number) }

            var path = Path()
            var i = 0
            var command = "M"
            var at = CGPoint.zero
            var start = CGPoint.zero
            func next() -> CGFloat {
                defer { i += 1 }
                return i < tokens.count ? CGFloat(Double(tokens[i]) ?? 0) : 0
            }
            while i < tokens.count {
                if Double(tokens[i]) == nil {
                    command = tokens[i]
                    i += 1
                    if command == "Z" {
                        path.closeSubpath()
                        at = start
                        continue
                    }
                }
                switch command {
                case "M":
                    at = CGPoint(x: next(), y: next())
                    start = at
                    path.move(to: at)
                    command = "L"
                case "L":
                    at = CGPoint(x: next(), y: next())
                    path.addLine(to: at)
                case "H":
                    at.x = next()
                    path.addLine(to: at)
                case "V":
                    at.y = next()
                    path.addLine(to: at)
                case "Q":
                    let control = CGPoint(x: next(), y: next())
                    at = CGPoint(x: next(), y: next())
                    path.addQuadCurve(to: at, control: control)
                case "C":
                    let c1 = CGPoint(x: next(), y: next())
                    let c2 = CGPoint(x: next(), y: next())
                    at = CGPoint(x: next(), y: next())
                    path.addCurve(to: at, control1: c1, control2: c2)
                case "A":
                    let rx = next(), ry = next(), turn = next(), large = next() != 0, sweep = next() != 0
                    let to = CGPoint(x: next(), y: next())
                    arc(&path, from: at, to: to, rx: rx, ry: ry, turn: turn, large: large, sweep: sweep)
                    at = to
                default:
                    i += 1
                }
            }
            return path
        }

        /// An SVG arc, as SVG's spec turns it into a centre and angles, drawn in short lines.
        static func arc(_ path: inout Path, from p0: CGPoint, to p1: CGPoint, rx: CGFloat, ry: CGFloat, turn: CGFloat, large: Bool, sweep: Bool) {
            var rx = abs(rx), ry = abs(ry)
            guard rx > 0, ry > 0, p0 != p1 else { path.addLine(to: p1); return }
            let phi = turn * .pi / 180
            let (c, s) = (cos(phi), sin(phi))
            let dx = (p0.x - p1.x) / 2, dy = (p0.y - p1.y) / 2
            let x1 = c * dx + s * dy, y1 = -s * dx + c * dy
            let lambda = (x1 * x1) / (rx * rx) + (y1 * y1) / (ry * ry)
            if lambda > 1 { rx *= sqrt(lambda); ry *= sqrt(lambda) }
            let num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
            let den = rx * rx * y1 * y1 + ry * ry * x1 * x1
            var k = sqrt(max(0, num / den))
            if large == sweep { k = -k }
            let cx1 = k * rx * y1 / ry, cy1 = -k * ry * x1 / rx
            let cx = c * cx1 - s * cy1 + (p0.x + p1.x) / 2
            let cy = s * cx1 + c * cy1 + (p0.y + p1.y) / 2
            func angle(_ ux: CGFloat, _ uy: CGFloat, _ vx: CGFloat, _ vy: CGFloat) -> CGFloat {
                atan2(ux * vy - uy * vx, ux * vx + uy * vy)
            }
            let t1 = angle(1, 0, (x1 - cx1) / rx, (y1 - cy1) / ry)
            var dt = angle((x1 - cx1) / rx, (y1 - cy1) / ry, (-x1 - cx1) / rx, (-y1 - cy1) / ry)
            if !sweep, dt > 0 { dt -= 2 * .pi }
            if sweep, dt < 0 { dt += 2 * .pi }
            let steps = max(4, Int(abs(dt) / (.pi / 24)))
            for step in 1...steps {
                let t = t1 + dt * CGFloat(step) / CGFloat(steps)
                let x = rx * cos(t), y = ry * sin(t)
                path.addLine(to: CGPoint(x: c * x - s * y + cx, y: s * x + c * y + cy))
            }
        }
    }
}
