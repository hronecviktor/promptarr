import httpx
import pytest
from mcp.client import Client

from promptarr.config import load_settings
from promptarr.server import build_server

pytestmark = pytest.mark.anyio

TMDB = "https://api.themoviedb.org/3"
RADARR = "http://radarr:7878/api/v3"
SONARR = "http://sonarr:8989/api/v3"


def credit(id, title, *, media_type="movie", votes=500, rating=7.0, popularity=10.0, year=2020, **extra):
    date_key = "release_date" if media_type == "movie" else "first_air_date"
    name_key = "title" if media_type == "movie" else "name"
    return {
        "id": id,
        name_key: title,
        "media_type": media_type,
        date_key: f"{year}-05-01",
        "vote_average": rating,
        "vote_count": votes,
        "popularity": popularity,
        **extra,
    }


PERSON = {
    "id": 224513,
    "name": "Ana de Armas",
    "combined_credits": {
        "cast": [
            credit(1, "Knives Out", rating=7.8, popularity=30, year=2019, character="Marta Cabrera"),
            credit(2, "Ballerina", rating=7.2, popularity=50, year=2025, character="Eve"),
            credit(3, "Tiny Indie", rating=9.5, votes=4, popularity=1, character="Ana"),
            credit(4, "Making Of", rating=8.0, character="Herself"),
            credit(5, "El Internado", media_type="tv", year=2007, character="Carolina"),
            credit(6, "Her Own Film", rating=6.0, character="Lead"),
        ],
        "crew": [credit(6, "Her Own Film", rating=6.0, job="Director", department="Directing")],
    },
}


@pytest.fixture
def tmdb(api):
    api.get(f"{RADARR}/movie").respond(json=[{"id": 9, "tmdbId": 1}])
    api.get(f"{SONARR}/series").respond(json=[{"id": 4, "tvdbId": 80000}])
    api.get(f"{TMDB}/person/224513").respond(json=PERSON)
    return api


async def test_filmography_marks_what_is_in_the_library(call, tmdb):
    result = await call("tmdb_person_credits", person_id=224513)

    assert result["person"] == "Ana de Armas"
    by_title = {c["title"]: c for c in result["credits"]}
    assert set(by_title) == {"Knives Out", "Ballerina", "Tiny Indie", "Her Own Film"}  # no TV, no "Herself"
    assert [c["title"] for c in result["credits"]][:2] == ["Ballerina", "Knives Out"]  # by popularity
    assert by_title["Knives Out"]["in_library"] is True
    assert by_title["Ballerina"]["in_library"] is False
    assert by_title["Ballerina"]["tmdb_rating"] == 7.2
    assert by_title["Her Own Film"]["roles"] == ["Lead", "Director"]


async def test_best_rated_skips_titles_with_few_votes(call, tmdb):
    result = await call("tmdb_person_credits", person_id=224513, sort_by="rating", min_votes=100)

    assert [c["title"] for c in result["credits"]] == ["Knives Out", "Ballerina", "Her Own Film"]


async def test_crew_job_filter(call, tmdb):
    result = await call("tmdb_person_credits", person_id=224513, job="director")

    assert [(c["title"], c["roles"]) for c in result["credits"]] == [("Her Own Film", ["Director"])]


async def test_tv_shows_are_matched_by_tvdb_id(call, tmdb):
    tmdb.get(f"{TMDB}/tv/5/external_ids").respond(json={"tvdb_id": 80000})

    result = await call("tmdb_person_credits", person_id=224513, media_type="tv")

    assert result["credits"] == [
        {
            "tmdb_id": 5,
            "media_type": "tv",
            "title": "El Internado",
            "year": 2007,
            "tmdb_rating": 7.0,
            "votes": 500,
            "roles": ["Carolina"],
            "tvdb_id": 80000,
            "in_library": True,
        }
    ]


async def test_recommendations(call, tmdb):
    route = tmdb.get(f"{TMDB}/movie/949/similar").respond(
        json={"results": [credit(1, "Knives Out"), credit(7, "Ronin")]}
    )

    result = await call("tmdb_recommendations", tmdb_id=949, kind="similar")

    assert [(r["title"], r["in_library"]) for r in result] == [("Knives Out", True), ("Ronin", False)]
    assert route.calls.last.request.headers["Authorization"] == "Bearer tmdb-token"


async def test_trending_leaves_out_people(call, tmdb):
    tmdb.get(f"{TMDB}/trending/all/week").respond(
        json={
            "results": [
                credit(2, "Ballerina"),
                {"id": 10, "name": "Someone", "media_type": "person"},
            ]
        }
    )

    result = await call("tmdb_trending", media_type="all")

    assert [r["title"] for r in result] == ["Ballerina"]


async def test_search_people(call, tmdb):
    tmdb.get(f"{TMDB}/search/person", params={"query": "ana de armas"}).respond(
        json={
            "results": [
                {
                    "id": 224513,
                    "name": "Ana de Armas",
                    "known_for_department": "Acting",
                    "known_for": [{"title": "Knives Out"}, {"name": "El Internado"}],
                }
            ]
        }
    )

    result = await call("tmdb_search", query="ana de armas", type="person")

    assert result == [
        {
            "person_id": 224513,
            "name": "Ana de Armas",
            "known_for_department": "Acting",
            "known_for": ["Knives Out", "El Internado"],
        }
    ]


async def test_retries_after_rate_limit(call, tmdb):
    route = tmdb.get(f"{TMDB}/trending/movie/week").mock(
        side_effect=[httpx.Response(429, headers={"Retry-After": "0"}), httpx.Response(200, json={"results": []})]
    )

    assert await call("tmdb_trending") == []
    assert route.call_count == 2


async def test_in_library_is_unknown_without_radarr(api):
    api.get(f"{TMDB}/movie/949/recommendations").respond(json={"results": [credit(1, "Knives Out")]})

    async with Client(build_server(load_settings({"TMDB_TOKEN": "t"}))) as client:
        result = await client.call_tool("tmdb_recommendations", {"tmdb_id": 949})

    assert result.structured_content["result"][0]["in_library"] is None
