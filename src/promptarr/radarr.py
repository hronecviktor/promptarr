"""Radarr tools (movies)."""

from typing import Annotated, Any, Literal

from pydantic import Field

from promptarr.access import DESTRUCTIVE, READ, WRITE, Tool
from promptarr.arr import ArrClient, default_range, quality_name, queue_item, register_common_tools
from promptarr.config import ArrSettings

Availability = Literal["announced", "inCinemas", "released"]


def movie(m: dict[str, Any], *, overview: bool = False) -> dict[str, Any]:
    result = {
        "id": m.get("id"),
        "title": m.get("title"),
        "year": m.get("year"),
        "tmdb_id": m.get("tmdbId"),
        "imdb_id": m.get("imdbId"),
        "status": m.get("status"),
        "monitored": m.get("monitored"),
        "has_file": m.get("hasFile"),
        "quality": quality_name(m.get("movieFile")),
        "quality_profile_id": m.get("qualityProfileId"),
        "minimum_availability": m.get("minimumAvailability"),
        "size_on_disk": m.get("sizeOnDisk"),
        "path": m.get("path"),
        "in_cinemas": m.get("inCinemas"),
        "digital_release": m.get("digitalRelease"),
        "physical_release": m.get("physicalRelease"),
    }
    if overview:
        result["overview"] = m.get("overview")
    return result


def register(tool: Tool, settings: ArrSettings) -> ArrClient:
    radarr = ArrClient("Radarr", settings)

    def describe_queue_item(record: dict[str, Any]) -> dict[str, Any]:
        item = queue_item(record)
        item["movie_id"] = record.get("movieId")
        if m := record.get("movie"):
            item["movie"] = f"{m.get('title')} ({m.get('year')})"
        return item

    register_common_tools(
        tool,
        radarr,
        "radarr",
        queue_params={"includeMovie": True},
        describe_queue_item=describe_queue_item,
        missing_command="MissingMoviesSearch",
    )

    @tool(
        name="radarr_lookup",
        annotations=READ,
        description=(
            "Search TMDB through Radarr for movies to add. Accepts a title, 'tmdb:<id>' or 'imdb:<id>'. "
            "Results with an id are already in the library."
        ),
    )
    async def lookup(term: str, limit: Annotated[int, Field(ge=1, le=50)] = 10) -> list[dict[str, Any]]:
        results = await radarr.get("/movie/lookup", term=term)
        return [movie(m, overview=True) for m in results[:limit]]

    @tool(
        name="radarr_add",
        annotations=WRITE,
        description=(
            "Add a movie to Radarr by TMDB id. Without root_folder it goes to the configured default "
            "root folder. When Radarr has only one quality profile or root folder, that one is used; otherwise pick "
            "with radarr_add_options."
        ),
    )
    async def add(
        tmdb_id: int,
        quality_profile_id: int | None = None,
        root_folder: str | None = None,
        minimum_availability: Availability = "released",
        monitored: bool = True,
        search: Annotated[bool, Field(description="Start searching for a release right away")] = True,
    ) -> dict[str, Any]:
        found = await radarr.get("/movie/lookup/tmdb", tmdbId=tmdb_id)
        body = found | {
            "qualityProfileId": await radarr.resolve_profile(quality_profile_id),
            "rootFolderPath": await radarr.resolve_root_folder(root_folder),
            "minimumAvailability": minimum_availability,
            "monitored": monitored,
            "addOptions": {"searchForMovie": search, "monitor": "movieOnly" if monitored else "none"},
        }
        return movie(await radarr.post("/movie", body))

    @tool(name="radarr_list", annotations=READ, description="Movies in the Radarr library, sorted by title.")
    async def list_movies(
        query: Annotated[str | None, Field(description="Only titles containing this text")] = None,
        missing_only: Annotated[bool, Field(description="Only monitored movies without a file")] = False,
        limit: Annotated[int, Field(ge=1, le=1000)] = 50,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> dict[str, Any]:
        movies = await radarr.get("/movie")
        if query:
            movies = [m for m in movies if query.casefold() in m.get("title", "").casefold()]
        if missing_only:
            movies = [m for m in movies if m.get("monitored") and not m.get("hasFile")]
        movies.sort(key=lambda m: m.get("sortTitle") or m.get("title", ""))
        return {"total": len(movies), "movies": [movie(m) for m in movies[offset : offset + limit]]}

    @tool(name="radarr_get", annotations=READ, description="One movie in the Radarr library, by its Radarr id.")
    async def get(movie_id: int) -> dict[str, Any]:
        return movie(await radarr.get(f"/movie/{movie_id}"), overview=True)

    @tool(
        name="radarr_edit",
        annotations=WRITE,
        description="Change whether a movie is monitored, its quality profile or minimum availability.",
    )
    async def edit(
        movie_id: int,
        monitored: bool | None = None,
        quality_profile_id: int | None = None,
        minimum_availability: Availability | None = None,
    ) -> dict[str, Any]:
        body = await radarr.get(f"/movie/{movie_id}")
        changes = {
            "monitored": monitored,
            "qualityProfileId": quality_profile_id,
            "minimumAvailability": minimum_availability,
        }
        body |= {k: v for k, v in changes.items() if v is not None}
        return movie(await radarr.put(f"/movie/{movie_id}", body))

    @tool(
        name="radarr_delete",
        annotations=DESTRUCTIVE,
        description="Remove a movie from Radarr. delete_files=True also deletes it from disk.",
    )
    async def delete(
        movie_id: int,
        delete_files: bool = False,
        add_exclusion: Annotated[bool, Field(description="Stop import lists from adding it again")] = False,
    ) -> dict[str, Any]:
        await radarr.delete(f"/movie/{movie_id}", deleteFiles=delete_files, addImportExclusion=add_exclusion)
        return {"deleted": movie_id, "files_deleted": delete_files}

    @tool(name="radarr_search", annotations=WRITE, description="Start a release search for movies in Radarr.")
    async def search(movie_ids: list[int]) -> dict[str, Any]:
        return await radarr.command("MoviesSearch", movieIds=movie_ids)

    @tool(
        name="radarr_calendar",
        annotations=READ,
        description=(
            "Movies with a cinema, digital or physical release between two dates (YYYY-MM-DD). "
            "Default: the next 7 days."
        ),
    )
    async def calendar(start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        first, last = default_range(start, end)
        return [movie(m) for m in await radarr.get("/calendar", start=first, end=last)]

    return radarr
