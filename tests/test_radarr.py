import pytest
from mcp.client import Client

from promptarr.config import load_settings
from promptarr.server import build_server
from tests.conftest import ENV, ToolFailed, body

pytestmark = pytest.mark.anyio

RADARR = "http://radarr:7878/api/v3"
MATRIX = {"title": "The Matrix", "year": 1999, "tmdbId": 603, "images": [], "overview": "Neo..."}


async def test_add_uses_the_only_profile_and_root_folder(call, api):
    api.get(f"{RADARR}/movie/lookup/tmdb", params={"tmdbId": "603"}).respond(json=MATRIX)
    api.get(f"{RADARR}/qualityprofile").respond(json=[{"id": 4, "name": "HD-1080p"}])
    api.get(f"{RADARR}/rootfolder").respond(json=[{"path": "/movies", "freeSpace": 1}])
    add = api.post(f"{RADARR}/movie").respond(json=MATRIX | {"id": 12, "monitored": True})

    result = await call("radarr_add", tmdb_id=603)

    assert result["id"] == 12
    sent = body(add)
    assert sent["tmdbId"] == 603
    assert sent["qualityProfileId"] == 4
    assert sent["rootFolderPath"] == "/movies"
    assert sent["addOptions"] == {"searchForMovie": True, "monitor": "movieOnly"}
    assert add.calls.last.request.headers["X-Api-Key"] == "radarr-key"


async def test_add_asks_for_a_profile_when_there_are_several(call, api):
    api.get(f"{RADARR}/movie/lookup/tmdb").respond(json=MATRIX)
    api.get(f"{RADARR}/qualityprofile").respond(json=[{"id": 4, "name": "HD"}, {"id": 5, "name": "4K"}])
    add = api.post(f"{RADARR}/movie")

    with pytest.raises(ToolFailed, match=r"quality_profile_id as one of: 4 \(HD\), 5 \(4K\)"):
        await call("radarr_add", tmdb_id=603)
    assert not add.called


async def test_api_errors_reach_the_model(call, api):
    api.get(f"{RADARR}/movie/99").respond(404, json={"message": "NotFound"})

    with pytest.raises(ToolFailed, match="Radarr: GET /api/v3/movie/99 returned 404"):
        await call("radarr_get", movie_id=99)


async def test_list_filters_missing_movies_and_pages(call, api):
    api.get(f"{RADARR}/movie").respond(
        json=[
            {"id": 1, "title": "Zodiac", "monitored": True, "hasFile": False},
            {"id": 2, "title": "Alien", "monitored": True, "hasFile": False},
            {"id": 3, "title": "Heat", "monitored": True, "hasFile": True},
            {"id": 4, "title": "Brazil", "monitored": False, "hasFile": False},
        ]
    )

    result = await call("radarr_list", missing_only=True, limit=1)

    assert result["total"] == 2
    assert [m["title"] for m in result["movies"]] == ["Alien"]


async def test_edit_changes_only_given_fields(call, api):
    api.get(f"{RADARR}/movie/12").respond(json=MATRIX | {"id": 12, "monitored": True, "qualityProfileId": 4})
    put = api.put(f"{RADARR}/movie/12").respond(json=MATRIX | {"id": 12, "monitored": False})

    await call("radarr_edit", movie_id=12, monitored=False)

    assert body(put) == MATRIX | {"id": 12, "monitored": False, "qualityProfileId": 4}


async def test_delete_passes_options(call, api):
    delete = api.delete(f"{RADARR}/movie/12").respond(200)

    await call("radarr_delete", movie_id=12, delete_files=True)

    assert dict(delete.calls.last.request.url.params) == {"deleteFiles": "true", "addImportExclusion": "false"}


async def test_queue_and_remove(call, api):
    api.get(f"{RADARR}/queue").respond(
        json={
            "totalRecords": 1,
            "records": [
                {
                    "id": 7,
                    "movieId": 12,
                    "title": "The.Matrix.1999.1080p",
                    "status": "warning",
                    "trackedDownloadState": "importPending",
                    "statusMessages": [{"messages": ["No files found"]}],
                    "quality": {"quality": {"name": "Bluray-1080p"}},
                    "movie": MATRIX,
                }
            ],
        }
    )
    remove = api.delete(f"{RADARR}/queue/7").respond(200)

    queue = await call("radarr_queue")
    await call("radarr_queue_remove", queue_id=7, blocklist=True)

    item = queue["items"][0]
    assert item["movie"] == "The Matrix (1999)"
    assert item["quality"] == "Bluray-1080p"
    assert item["messages"] == ["No files found"]
    assert dict(remove.calls.last.request.url.params) == {"removeFromClient": "true", "blocklist": "true"}


async def test_search_starts_a_command(call, api):
    command = api.post(f"{RADARR}/command").respond(json={"id": 55, "status": "queued"})

    result = await call("radarr_search", movie_ids=[12])

    assert body(command) == {"name": "MoviesSearch", "movieIds": [12]}
    assert result == {"command": "MoviesSearch", "command_id": 55, "status": "queued"}


async def test_add_uses_the_configured_root_folder(api):
    api.get(f"{RADARR}/movie/lookup/tmdb").respond(json=MATRIX)
    api.get(f"{RADARR}/qualityprofile").respond(json=[{"id": 4, "name": "HD-1080p"}])
    folders = api.get(f"{RADARR}/rootfolder").respond(json=[{"path": "/movies"}, {"path": "/movies2"}])
    add = api.post(f"{RADARR}/movie").respond(json=MATRIX | {"id": 12})
    server = build_server(load_settings(ENV | {"RADARR_ROOT_FOLDER": "/movies2"}))

    async with Client(server) as client:
        await client.call_tool("radarr_add", {"tmdb_id": 603})
        await client.call_tool("radarr_add", {"tmdb_id": 603, "root_folder": "/movies"})

    assert [body(add, i)["rootFolderPath"] for i in range(2)] == ["/movies2", "/movies"]
    assert not folders.called


async def test_lookup_has_ratings_and_library_status(call, api):
    api.get(f"{RADARR}/movie/lookup").respond(
        json=[
            MATRIX
            | {
                "id": 12,
                "genres": ["Action"],
                "ratings": {
                    "imdb": {"value": 8.7, "votes": 2000000},
                    "tmdb": {"value": 8.2, "votes": 25000},
                    "rottenTomatoes": {"value": 83, "votes": 0},
                    "metacritic": {"value": 0, "votes": 0},
                },
            },
            {"title": "The Matrix Resurrections", "year": 2021, "tmdbId": 624860},
        ]
    )

    result = await call("radarr_lookup", term="matrix")

    assert result[0]["ratings"] == {
        "imdb": 8.7,
        "imdb_votes": 2000000,
        "tmdb": 8.2,
        "tmdb_votes": 25000,
        "rotten_tomatoes": 83,
    }
    assert result[0]["genres"] == ["Action"]
    assert [r["in_library"] for r in result] == [True, False]
    assert result[1]["ratings"] is None


async def test_list_by_rating_and_genre(call, api):
    def m(id, title, imdb, tmdb, genres):
        return {
            "id": id,
            "title": title,
            "genres": genres,
            "ratings": {"imdb": {"value": imdb}, "tmdb": {"value": tmdb}},
        }

    api.get(f"{RADARR}/movie").respond(
        json=[
            m(1, "Heat", 8.3, 7.9, ["Crime"]),
            m(2, "Ronin", 7.2, 6.9, ["Crime"]),
            m(3, "No IMDb", 0, 9.0, ["Crime"]),
            m(4, "Up", 8.3, 7.9, ["Animation"]),
        ]
    )

    result = await call("radarr_list", genre="crime", sort_by="rating")

    assert [x["title"] for x in result["movies"]] == ["No IMDb", "Heat", "Ronin"]
