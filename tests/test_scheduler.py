import pytest

from vie_bot import scheduler, storage


@pytest.mark.asyncio
async def test_first_run_is_silent_then_notifies_only_new(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "db.sqlite")
    monkeypatch.setattr(storage, "HEARTBEAT_PATH", tmp_path / "heartbeat")
    offers = [({"id": 1}, "it")]
    posted, alerts = [], []

    async def fetch(_client):
        return list(offers)

    async def send(_client, items):
        posted.extend(o["id"] for o, _ in items)
        return [o["id"] for o, _ in items]

    async def alert(title, *_a, **_k):
        alerts.append(title)

    monkeypatch.setattr(scheduler, "fetch_matching", fetch)
    monkeypatch.setattr(scheduler, "send_offers", send)
    monkeypatch.setattr(scheduler, "send_error_alert", alert)

    await scheduler.check_new_offers()
    assert posted == [] and len(alerts) == 1 and storage.heartbeat_age() is not None

    offers.append(({"id": 2}, "hr"))
    await scheduler.check_new_offers()
    assert posted == [2]
    assert storage.get_seen_ids() == {1, 2}


@pytest.mark.asyncio
async def test_fetch_matching_dedupes_and_fails_on_empty_criterion(monkeypatch):
    calls = []

    async def fetch(_client, filters):
        calls.append(filters)
        return [{"id": 1}] if filters["specializationsIds"] != ["100"] else [{"id": 1}, {"id": 2}]

    monkeypatch.setattr(scheduler, "fetch_all_offers", fetch)
    assert await scheduler.fetch_matching(None) == [({"id": 1}, "it"), ({"id": 2}, "hr")]
    assert calls[0] == {"specializationsIds": ["24", "212"], "geographicZones": ["2", "4"]}
    assert calls[1]["geographicZones"] == []

    async def empty(_client, _filters):
        return []

    monkeypatch.setattr(scheduler, "fetch_all_offers", empty)
    with pytest.raises(RuntimeError, match="0 offre"):
        await scheduler.fetch_matching(None)
