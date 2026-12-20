"""Where a play of Humpback's own library was heard: the player's name from what the browser
says of itself."""

from __future__ import annotations

from humpback.own_plays import app_name, player_of


def test_the_player_is_named_from_the_browser() -> None:
    chrome = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/140.0.0.0 Safari/537.36"
    )
    assert player_of(chrome) == "Chrome · Windows"
    assert player_of(chrome + " Edg/140.0.0.0") == "Edge · Windows"
    safari = (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/19.0 Mobile/15E148 Safari/604.1"
    )
    assert player_of(safari) == "Safari · iPhone"
    desktop = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like "
        "Gecko) Humpback/1.0.0 Chrome/140.0.0.0 Electron/40.0.0 Safari/537.36 "
        "HumpbackDesktop/1.0.0"
    )
    assert player_of(desktop) == "Humpback · macOS"
    assert player_of("HumpbackiOS/0.1 (iPhone; iOS 26.2)") == "Humpback iOS v. 0.1"
    assert player_of("python-httpx/0.28") is None
    assert player_of(None) is None


def test_an_apps_name_is_kept_plain() -> None:
    assert app_name("Symfonium") == "Symfonium"
    assert app_name(" <b>play:Sub</b> ") == "bplaySubb"
    assert app_name("") is None and app_name(None) is None
