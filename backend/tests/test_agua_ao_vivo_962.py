"""V9.6.2: água registrada no celular fora de casa (modo nuvem) avisa as telas do PC na hora (water_updated)."""
import asyncio

from core import runtime
from modules import cloud_sync, water


def test_cloud_changes_announce_the_new_water(monkeypatch):
    events = []

    async def fake_broadcast(msg):
        events.append(msg)

    async def fake_shopping():
        return None

    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(cloud_sync.shopping, "announce", fake_shopping)
    water.add_intake(300, "copo de água (celular)")
    asyncio.run(cloud_sync._announce_changes())
    sent = [e for e in events if e["type"] == "water_updated"]
    assert len(sent) == 1 and sent[0]["data"]["total_ml"] == water.get_status()["total_ml"] >= 300


def test_a_broken_broadcast_does_not_stop_the_sync(monkeypatch):
    async def boom(msg):
        raise RuntimeError("tela caiu")

    async def fake_shopping():
        return None

    monkeypatch.setattr(runtime.manager, "broadcast", boom)
    monkeypatch.setattr(cloud_sync.shopping, "announce", fake_shopping)
    asyncio.run(cloud_sync._announce_changes())  # não levanta
