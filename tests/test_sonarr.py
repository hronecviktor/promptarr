import pytest

from tests.conftest import ToolFailed, body

pytestmark = pytest.mark.anyio

SONARR = "http://sonarr:8989/api/v3"
SEVERANCE = {
    "title": "Severance",
    "year": 2022,
    "tvdbId": 371980,
    "seasons": [{"seasonNumber": 1, "monitored": True}, {"seasonNumber": 2, "monitored": True}],
}


async def test_add_series(call, api):
    api.get(f"{SONARR}/series/lookup", params={"term": "tvdb:371980"}).respond(json=[SEVERANCE])
    api.get(f"{SONARR}/qualityprofile").respond(json=[{"id": 1, "name": "Any"}])
    add = api.post(f"{SONARR}/series").respond(json=SEVERANCE | {"id": 3})

    await call("sonarr_add", tvdb_id=371980, root_folder="/tv", monitor="future", search=False)

    sent = body(add)
    assert sent["rootFolderPath"] == "/tv"
    assert sent["qualityProfileId"] == 1
    assert sent["monitored"] is True
    assert sent["addOptions"] == {"monitor": "future", "searchForMissingEpisodes": False}


async def test_add_unknown_tvdb_id(call, api):
    api.get(f"{SONARR}/series/lookup").respond(json=[])

    with pytest.raises(ToolFailed, match="no series with TVDB id 1"):
        await call("sonarr_add", tvdb_id=1)


async def test_edit_season_monitoring(call, api):
    api.get(f"{SONARR}/series/3").respond(json=SEVERANCE | {"id": 3})
    put = api.put(f"{SONARR}/series/3").respond(json=SEVERANCE | {"id": 3})

    await call("sonarr_edit", series_id=3, seasons_monitored={"1": False})

    assert body(put)["seasons"] == [{"seasonNumber": 1, "monitored": False}, {"seasonNumber": 2, "monitored": True}]


async def test_edit_unknown_season(call, api):
    api.get(f"{SONARR}/series/3").respond(json=SEVERANCE | {"id": 3})
    put = api.put(f"{SONARR}/series/3")

    with pytest.raises(ToolFailed, match="has no season 9"):
        await call("sonarr_edit", series_id=3, seasons_monitored={"9": True})
    assert not put.called


@pytest.mark.parametrize(
    ("arguments", "command"),
    [
        ({"episode_ids": [5, 6]}, {"name": "EpisodeSearch", "episodeIds": [5, 6]}),
        ({"series_id": 3, "season": 2}, {"name": "SeasonSearch", "seriesId": 3, "seasonNumber": 2}),
        ({"series_id": 3}, {"name": "SeriesSearch", "seriesId": 3}),
    ],
)
async def test_search(call, api, arguments, command):
    route = api.post(f"{SONARR}/command").respond(json={"id": 1, "status": "queued"})

    await call("sonarr_search", **arguments)

    assert body(route) == command


async def test_search_needs_a_target(call, api):
    with pytest.raises(ToolFailed, match="Give episode_ids"):
        await call("sonarr_search")


async def test_monitor_episodes(call, api):
    route = api.put(f"{SONARR}/episode/monitor").respond(json=[])

    await call("sonarr_monitor_episodes", episode_ids=[5], monitored=False)

    assert body(route) == {"episodeIds": [5], "monitored": False}


async def test_missing_and_queue_formatting(call, api):
    api.get(f"{SONARR}/wanted/missing").respond(
        json={
            "totalRecords": 1,
            "records": [
                {
                    "id": 5,
                    "seriesId": 3,
                    "seasonNumber": 2,
                    "episodeNumber": 1,
                    "title": "Hello, Ms. Cobel",
                    "series": {"title": "Severance"},
                },
            ],
        }
    )
    api.get(f"{SONARR}/queue").respond(
        json={
            "records": [
                {
                    "id": 8,
                    "seriesId": 3,
                    "episodeId": 5,
                    "series": {"title": "Severance"},
                    "episode": {"seasonNumber": 2, "episodeNumber": 1, "title": "Hello, Ms. Cobel"},
                },
            ]
        }
    )

    missing = await call("sonarr_missing")
    queue = await call("sonarr_queue")

    assert missing["episodes"][0]["episode"] == "S02E01"
    assert missing["episodes"][0]["series"] == "Severance"
    assert queue["items"][0]["episode"] == "S02E01 Hello, Ms. Cobel"


async def test_list_by_rating(call, api):
    api.get(f"{SONARR}/series").respond(
        json=[
            {"id": 1, "title": "Blackadder", "ratings": {"value": 8.0, "votes": 44381}, "genres": ["Comedy"]},
            {"id": 2, "title": "Severance", "ratings": {"value": 8.6, "votes": 418154}, "genres": ["Drama"]},
        ]
    )

    result = await call("sonarr_list", sort_by="rating")

    assert [(s["title"], s["rating"], s["rating_votes"]) for s in result["series"]] == [
        ("Severance", 8.6, 418154),
        ("Blackadder", 8.0, 44381),
    ]
