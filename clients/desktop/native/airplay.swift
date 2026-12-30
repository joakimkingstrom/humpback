// airplay.node: what Electron can't do itself for AirPlay. Apple's own player, with Apple's own
// picker of speakers and TVs: what's played by it goes where the picker says. `send` takes what
// to do (JSON; to show the picker, with the window's view), `state` tells how it's going (JSON).
// src/cast/airplay.ts asks for it a few times a second while it's in use: nothing here calls back.
// Everything's on the main thread, Electron's own. Built by build.sh.
import AVKit
import AppKit

private final class AirPlay: NSObject, AVRoutePickerViewDelegate {
    static let shared = AirPlay()
    private var player = AVPlayer()
    private var picker: AVRoutePickerView?
    private var picking = false
    private var closed = 0
    private var load = 0
    private var finished = false
    private var ending: NSObjectProtocol?

    func send(_ ask: [String: Any], _ view: NSView?) {
        let number = { (key: String) in (ask[key] as? NSNumber)?.doubleValue ?? 0 }
        switch ask["do"] as? String {
        case "pick":
            if let view { pick(in: view, x: number("x"), y: number("y"), width: number("width"), height: number("height")) }
        case "load":
            guard let url = URL(string: ask["url"] as? String ?? "") else { return }
            play(AVPlayerItem(asset: asset(url, type: ask["type"] as? String)), number: Int(number("load")))
            if number("at") > 0 { seek(number("at")) }
            if ask["play"] as? Bool == true { player.play() }
        case "play": player.play()
        case "pause": player.pause()
        case "seek":
            finished = false
            seek(number("to"))
        case "volume":
            player.volume = Float(number("level"))
            player.isMuted = ask["muted"] as? Bool == true
        case "stop":
            // (Another player: this Mac is where it plays again.)
            player.pause()
            player.replaceCurrentItem(with: nil)
            player = AVPlayer()
            picker?.player = player
            finished = false
        default: break
        }
    }

    func state() -> [String: Any] {
        let item = player.currentItem
        var out: [String: Any] = [
            "picking": picking, "closed": closed, "load": load, "finished": finished,
            "ready": item?.status == .readyToPlay,
            "failed": item?.status == .failed,
            "status": ["paused", "buffering", "playing"][player.timeControlStatus.rawValue],
        ]
        let time = player.currentTime().seconds
        out["time"] = time.isFinite ? time : 0
        // Where it plays. Apple's player doesn't say so in public (its isExternalPlaybackActive is
        // about pictures: false with sound alone), but it knows, as Safari does. Asked with care:
        // without an answer there's no "device" at all, and airplay.ts goes by the picker.
        // (A stereo pair or a group is several devices, and may have no single one.)
        let place = value(player, "outputContext") as? NSObject
        if place == nil, player.responds(to: NSSelectorFromString("outputContext")) {
            out["device"] = "" // (It has none until something's played or chosen: this Mac.)
        } else if let place, place.responds(to: NSSelectorFromString("outputDevice")) {
            let one = value(place, "outputDevice") as? NSObject
            let all = value(place, "outputDevices") as? [NSObject] ?? []
            out["device"] = one == nil && all.isEmpty ? "" : (value(place, "deviceName") as? String ?? "AirPlay")
            out["names"] = (all.isEmpty ? [one].compactMap { $0 } : all).compactMap { value($0, "name") as? String }
        }
        return out
    }

    /// A value it has, if it still has it.
    private func value(_ of: NSObject, _ key: String) -> Any? {
        of.responds(to: NSSelectorFromString(key)) ? of.value(forKey: key) : nil
    }

    /// The server's links don't end in .flac or the like: what's in them is told.
    private func asset(_ url: URL, type: String?) -> AVURLAsset {
        if #available(macOS 14, *), let type { return AVURLAsset(url: url, options: [AVURLAssetOverrideMIMETypeKey: type]) }
        return AVURLAsset(url: url)
    }

    private func play(_ item: AVPlayerItem, number: Int) {
        if let ending { NotificationCenter.default.removeObserver(ending) }
        finished = false
        load = number
        ending = NotificationCenter.default.addObserver(forName: .AVPlayerItemDidPlayToEndTime, object: item, queue: .main) { [weak self] _ in
            self?.finished = true
        }
        player.replaceCurrentItem(with: item)
    }

    private func seek(_ to: Double) {
        player.seek(to: CMTime(seconds: to, preferredTimescale: 1000), toleranceBefore: .zero, toleranceAfter: .zero)
    }

    /// Show Apple's picker at the button: its own button is put there, unseen, and pressed.
    private func pick(in view: NSView, x: Double, y: Double, width: Double, height: Double) {
        let picker = self.picker ?? AVRoutePickerView()
        self.picker = picker
        picker.player = player
        picker.delegate = self
        picker.alphaValue = 0
        picker.frame = NSRect(x: x, y: view.isFlipped ? y : view.bounds.height - y - height, width: width, height: height)
        view.addSubview(picker)
        picker.layoutSubtreeIfNeeded()
        button(in: picker)?.performClick(nil)
    }

    private func button(in view: NSView) -> NSButton? {
        for each in view.subviews {
            if let found = each as? NSButton ?? button(in: each) { return found }
        }
        return nil
    }

    func routePickerViewWillBeginPresentingRoutes(_: AVRoutePickerView) { picking = true }
    func routePickerViewDidEndPresentingRoutes(_: AVRoutePickerView) {
        picking = false
        closed += 1
        // (Out of the way of the page's own button.)
        picker?.removeFromSuperview()
    }
}

private func string(_ env: napi_env?, _ value: napi_value?) -> String? {
    var length = 0
    guard napi_get_value_string_utf8(env, value, nil, 0, &length) == 0 else { return nil }
    var bytes = [CChar](repeating: 0, count: length + 1)
    guard napi_get_value_string_utf8(env, value, &bytes, length + 1, &length) == 0 else { return nil }
    return String(cString: bytes)
}

@_cdecl("napi_register_module_v1")
public func registerModule(_ env: napi_env?, _ exports: napi_value?) -> napi_value? {
    var send: napi_value?
    napi_create_function(env, "send", 4, { env, info in
        var count = 2
        var given: [napi_value?] = [nil, nil]
        napi_get_cb_info(env, info, &count, &given, nil, nil)
        var view: NSView?
        if count > 1 {
            // (Electron's handle: a buffer with the view's address in it.)
            var data: UnsafeMutableRawPointer?
            var length = 0
            if napi_get_buffer_info(env, given[1], &data, &length) == 0, let data, length == MemoryLayout<UnsafeRawPointer>.size,
                let address = data.loadUnaligned(as: UnsafeRawPointer?.self)
            {
                view = Unmanaged<NSView>.fromOpaque(address).takeUnretainedValue()
            }
        }
        if let text = string(env, given[0]), let ask = try? JSONSerialization.jsonObject(with: Data(text.utf8)) as? [String: Any] {
            AirPlay.shared.send(ask, view)
        }
        var nothing: napi_value?
        napi_get_undefined(env, &nothing)
        return nothing
    }, nil, &send)
    napi_set_named_property(env, exports, "send", send)

    var state: napi_value?
    napi_create_function(env, "state", 5, { env, _ in
        var out: napi_value?
        let data = (try? JSONSerialization.data(withJSONObject: AirPlay.shared.state())) ?? Data("{}".utf8)
        let text = String(decoding: data, as: UTF8.self)
        napi_create_string_utf8(env, text, text.utf8.count, &out)
        return out
    }, nil, &state)
    napi_set_named_property(env, exports, "state", state)
    return exports
}
