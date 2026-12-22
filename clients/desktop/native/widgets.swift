// widgets.node: what Electron can't do itself for the Mac widget. `reload()` asks macOS to draw
// the app's widgets again (WidgetCenter, which only Swift can call). `folder()` is the folder the
// app shares with the widget, as macOS gives it to an app entitled to it (and makes it, the first
// time): making it or finding it any other way, macOS asks the person whether to allow it, or
// refuses. Built by build.sh.
import Foundation
import WidgetKit

/// The app group the app and the widget share (as in their entitlements, and widget.ts).
let group = "NMZYQ23YQ8.com.humpback.desktop"

@_cdecl("napi_register_module_v1")
public func registerModule(_ env: napi_env?, _ exports: napi_value?) -> napi_value? {
    var reload: napi_value?
    napi_create_function(env, "reload", 6, { env, _ in
        WidgetCenter.shared.reloadAllTimelines()
        var nothing: napi_value?
        napi_get_undefined(env, &nothing)
        return nothing
    }, nil, &reload)
    napi_set_named_property(env, exports, "reload", reload)

    var folder: napi_value?
    napi_create_function(env, "folder", 6, { env, _ in
        var out: napi_value?
        if let url = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group) {
            let path = url.path
            napi_create_string_utf8(env, path, path.utf8.count, &out)
        } else {
            napi_get_undefined(env, &out)
        }
        return out
    }, nil, &folder)
    napi_set_named_property(env, exports, "folder", folder)
    return exports
}
