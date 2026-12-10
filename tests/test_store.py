import pytest

from watchbot.config import SeedHost
from watchbot.store import Card, GuildSettings, Store


@pytest.fixture
async def store(tmp_path):
    s = await Store.open(tmp_path / "sub" / "w.db")
    yield s
    await s.close()


async def test_new_database_is_flagged(tmp_path):
    first = await Store.open(tmp_path / "w.db")
    assert first.is_new
    await first.close()
    second = await Store.open(tmp_path / "w.db")
    assert not second.is_new
    await second.close()


async def test_hosts_seed_only_once(store):
    assert await store.seed_hosts([SeedHost("76561199653748651", "Sev")]) == 1
    await store.remove_host("76561199653748651")
    assert await store.seed_hosts([SeedHost("76561199653748651", "Sev")]) == 0
    assert await store.host_ids() == set()


async def test_add_rename_remove_host(store):
    assert await store.add_host("76561190000000001", "Alice")
    assert not await store.add_host("76561190000000001", "Alicia")
    assert await store.list_hosts() == [("76561190000000001", "Alicia")]
    assert await store.remove_host("76561190000000001")
    assert not await store.remove_host("76561190000000001")


async def test_settings_round_trip(store):
    await store.save_settings(GuildSettings(1, 10, role_id=5, threads=False, restart_notice=True))
    assert await store.get_settings(1) == GuildSettings(1, 10, 5, False, True)
    assert await store.get_settings(2) is None


async def test_round_records_sync_and_survive_reopen(tmp_path):
    first = await Store.open(tmp_path / "w.db")
    await first.sync_round_records({"S1": {"peak": 3}, "S2": {"peak": 1}})
    await first.sync_round_records({"S1": {"peak": 4}})  # S2 ended, S1 changed
    await first.close()
    second = await Store.open(tmp_path / "w.db")
    assert await second.load_round_records() == {"S1": {"peak": 4}}
    await second.sync_round_records({})
    assert await second.load_round_records() == {}
    await second.close()


async def test_cards_and_forget_guild(store):
    await store.save_settings(GuildSettings(1, 10))
    await store.save_card(Card("S1", 1, 10, 100, 100, 2))
    await store.save_card(Card("S1", 2, 20, 200))
    assert await store.get_card("S1", 1) == Card("S1", 1, 10, 100, 100, 2)
    assert len(await store.cards_for_session("S1")) == 2
    await store.forget_guild(1)
    assert await store.get_settings(1) is None
    assert [c.guild_id for c in await store.all_cards()] == [2]
    await store.delete_card("S1", 2)
    assert await store.all_cards() == []
