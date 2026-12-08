from watchbot import maps


def test_map_list_loads():
    assert len(maps.all_maps()) > 100


def test_lookup_by_file_and_name():
    dune = maps.by_file("VSR4POOL")
    assert dune and dune.name == "DuneNight"
    assert dune.url == "https://vsr.bz/map/vsr4pool/"
    assert maps.find("dunenight") == dune


def test_search_prefers_prefix_matches():
    results = maps.search("dune")
    assert results and results[0].name.lower().startswith("dune")


def test_descriptions_are_plain_text():
    assert all("<br" not in m.description for m in maps.all_maps())
