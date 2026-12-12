"""Which servers count as unrelated, for agreement over the open network."""

from __future__ import annotations

import pytest

from humpback.db.models import OpenServer
from humpback.federation import standing


def test_whose_name_an_address_is_under() -> None:
    assert standing.site_of("https://music.example.org") == "example.org"
    assert standing.site_of("https://example.org:8443/x") == "example.org"
    assert standing.site_of("https://anna.humpback.network") == "anna.humpback.network"
    assert standing.site_of("https://a.b.co.uk") == "b.co.uk"
    assert standing.site_of("https://203.0.113.7") is None
    assert standing.site_of("https://[2001:db8::1]") is None


async def test_servers_on_one_network_or_under_one_name_are_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    nets = {
        "https://one.example.org": "10.1.0.0/16",
        "https://two.example.org": "10.2.0.0/16",  # another network, the same name
        "https://other.example.net": "10.2.0.0/16",  # another name, the same network as two
        "https://far.example.com": "10.4.0.0/16",
        "https://lost.example.io": None,
    }

    async def network_of(address: str) -> str | None:
        return nets[address]

    monkeypatch.setattr(standing, "network_of", network_of)
    servers = [
        OpenServer(key_id=address[8:11], public_key="", address=address, name="")
        for address in nets
    ]
    groups = await standing.unrelated(servers)
    assert groups["one"] == groups["two"] == groups["oth"]  # (linked through two)
    assert groups["far"] not in (None, groups["one"])
    assert groups["los"] is None
