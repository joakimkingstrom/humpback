// widgets.node: what Electron can't do itself for the Mac widget. `reload()` asks macOS to draw
// the app's widgets again (WidgetCenter, which only Swift can call). Built by build.sh.
import WidgetKit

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
    return exports
}
