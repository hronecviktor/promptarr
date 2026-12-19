"""Sonarr tools (TV)."""

from typing import Annotated, Any, Literal

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from promptarr.access import DESTRUCTIVE, READ, WRITE, Tool
from promptarr.arr import ArrClient, default_range, quality_name, queue_item, register_common_tools
from promptarr.config import ArrSettings

Monitor = Literal["all", "future", "missing", "existing", "pilot", "firstSeason", "lastSeason", "none"]
SeriesType = Literal["standard", "daily", "anime"]
SortBy = Literal["title", "rating", "added", "year"]


def episode_code(e: dict[str, Any]) -> str:
    return f"S{e.get('seasonNumber', 0):02d}E{e.get('episodeNumber', 0):02d}"


def series(s: dict[str, Any], *, details: bool = False) -> dict[str, Any]:
    stats = s.get("statistics", {})
    result = {
        "id": s.get("id"),
        "title": s.get("title"),
        "year": s.get("year"),
        "tvdb_id": s.get("tvdbId"),
        "imdb_id": s.get("imdbId"),
        "genres": s.get("genres"),
        "rating": (s.get("ratings") or {}).get("value") or None,
        "rating_votes": (s.get("ratings") or {}).get("votes") or None,
        "status": s.get("status"),
        "network": s.get("network"),
        "monitored": s.get("monitored"),
        "series_type": s.get("seriesType"),
        "quality_profile_id": s.get("qualityProfileId"),
        "seasons": stats.get("seasonCount", len(s.get("seasons", []))),
        "episodes_with_files": stats.get("episodeFileCount"),
        "episodes_aired": stats.get("episodeCount"),
        "size_on_disk": stats.get("sizeOnDisk"),
        "path": s.get("path"),
    }
    if details:
        result["overview"] = s.get("overview")
        result["season_details"] = [
            {
                "season": season.get("seasonNumber"),
                "monitored": season.get("monitored"),
                "episodes_with_files": season.get("statistics", {}).get("episodeFileCount"),
                "episodes_aired": season.get("statistics", {}).get("episodeCount"),
                "episodes_total": season.get("statistics", {}).get("totalEpisodeCount"),
            }
            for season in s.get("seasons", [])
        ]
    return result


def episode(e: dict[str, Any]) -> dict[str, Any]:
    result = {
        "id": e.get("id"),
        "series_id": e.get("seriesId"),
        "episode": episode_code(e),
        "title": e.get("title"),
        "air_date_utc": e.get("airDateUtc"),
        "monitored": e.get("monitored"),
        "has_file": e.get("hasFile"),
        "quality": quality_name(e.get("episodeFile")),
    }
    if s := e.get("series"):
        result["series"] = s.get("title")
    return result


def register(tool: Tool, settings: ArrSettings) -> ArrClient:
    sonarr = ArrClient("Sonarr", settings)

    def describe_queue_item(record: dict[str, Any]) -> dict[str, Any]:
        item = queue_item(record)
        item["series_id"] = record.get("seriesId")
        item["episode_id"] = record.get("episodeId")
        if s := record.get("series"):
            item["series"] = s.get("title")
        if e := record.get("episode"):
            item["episode"] = f"{episode_code(e)} {e.get('title', '')}".strip()
        return item

    register_common_tools(
        tool,
        sonarr,
        "sonarr",
        queue_params={"includeSeries": True, "includeEpisode": True},
        describe_queue_item=describe_queue_item,
        missing_command="MissingEpisodeSearch",
    )

    @tool(
        name="sonarr_lookup",
        annotations=READ,
        description=(
            "Search through Sonarr for series to add, by title, 'tvdb:<id>' or 'tmdb:<id>'. "
            "Each result has a rating, genres and in_library."
        ),
    )
    async def lookup(term: str, limit: Annotated[int, Field(ge=1, le=50)] = 10) -> list[dict[str, Any]]:
        results = await sonarr.get("/series/lookup", term=term)
        return [series(s) | {"overview": s.get("overview"), "in_library": bool(s.get("id"))} for s in results[:limit]]

    @tool(
        name="sonarr_add",
        annotations=WRITE,
        description=(
            "Add a series to Sonarr by TVDB id. Without root_folder it goes to the configured default "
            "root folder. When Sonarr has only one quality profile or root folder, that one is used; otherwise pick "
            "with sonarr_add_options."
        ),
    )
    async def add(
        tvdb_id: int,
        quality_profile_id: int | None = None,
        root_folder: str | None = None,
        monitor: Annotated[Monitor, Field(description="Which episodes to monitor")] = "all",
        series_type: SeriesType = "standard",
        season_folder: bool = True,
        search: Annotated[bool, Field(description="Start searching for missing episodes right away")] = True,
    ) -> dict[str, Any]:
        found = await sonarr.get("/series/lookup", term=f"tvdb:{tvdb_id}")
        if not found:
            raise ToolError(f"Sonarr found no series with TVDB id {tvdb_id}")
        body = found[0] | {
            "qualityProfileId": await sonarr.resolve_profile(quality_profile_id),
            "rootFolderPath": await sonarr.resolve_root_folder(root_folder),
            "seriesType": series_type,
            "seasonFolder": season_folder,
            "monitored": monitor != "none",
            "addOptions": {"monitor": monitor, "searchForMissingEpisodes": search},
        }
        return series(await sonarr.post("/series", body))

    @tool(
        name="sonarr_list",
        annotations=READ,
        description=(
            "Series in the Sonarr library. Sort by title, rating (highest first), added (newest first) "
            "or year (newest first)."
        ),
    )
    async def list_series(
        query: Annotated[str | None, Field(description="Only titles containing this text")] = None,
        genre: Annotated[str | None, Field(description="Only series with this genre, e.g. Comedy")] = None,
        sort_by: SortBy = "title",
        limit: Annotated[int, Field(ge=1, le=1000)] = 50,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> dict[str, Any]:
        all_series = await sonarr.get("/series")
        if query:
            all_series = [s for s in all_series if query.casefold() in s.get("title", "").casefold()]
        if genre:
            all_series = [s for s in all_series if genre.casefold() in (g.casefold() for g in s.get("genres", []))]
        match sort_by:
            case "title":
                all_series.sort(key=lambda s: s.get("sortTitle") or s.get("title", ""))
            case "rating":
                all_series.sort(key=lambda s: (s.get("ratings") or {}).get("value") or 0, reverse=True)
            case "added":
                all_series.sort(key=lambda s: s.get("added") or "", reverse=True)
            case "year":
                all_series.sort(key=lambda s: s.get("year") or 0, reverse=True)
        return {"total": len(all_series), "series": [series(s) for s in all_series[offset : offset + limit]]}

    @tool(name="sonarr_get", annotations=READ, description="One series in Sonarr, with its seasons, by its Sonarr id.")
    async def get(series_id: int) -> dict[str, Any]:
        return series(await sonarr.get(f"/series/{series_id}"), details=True)

    @tool(name="sonarr_episodes", annotations=READ, description="Episodes of a series in Sonarr.")
    async def episodes(series_id: int, season: int | None = None) -> list[dict[str, Any]]:
        found = await sonarr.get("/episode", seriesId=series_id, seasonNumber=season, includeEpisodeFile=True)
        return [episode(e) for e in found]

    @tool(
        name="sonarr_edit",
        annotations=WRITE,
        description="Change whether a series or some of its seasons are monitored, or its quality profile.",
    )
    async def edit(
        series_id: int,
        monitored: bool | None = None,
        quality_profile_id: int | None = None,
        seasons_monitored: Annotated[
            dict[int, bool] | None, Field(description="Season number to monitored, e.g. {1: false, 2: true}")
        ] = None,
    ) -> dict[str, Any]:
        body = await sonarr.get(f"/series/{series_id}")
        if monitored is not None:
            body["monitored"] = monitored
        if quality_profile_id is not None:
            body["qualityProfileId"] = quality_profile_id
        if seasons_monitored:
            unknown = set(seasons_monitored) - {s["seasonNumber"] for s in body.get("seasons", [])}
            if unknown:
                raise ToolError(f"Series {series_id} has no season {', '.join(map(str, sorted(unknown)))}")
            for season in body["seasons"]:
                if season["seasonNumber"] in seasons_monitored:
                    season["monitored"] = seasons_monitored[season["seasonNumber"]]
        return series(await sonarr.put(f"/series/{series_id}", body), details=True)

    @tool(name="sonarr_monitor_episodes", annotations=WRITE, description="Monitor or unmonitor episodes.")
    async def monitor_episodes(episode_ids: list[int], monitored: bool) -> dict[str, Any]:
        await sonarr.put("/episode/monitor", {"episodeIds": episode_ids, "monitored": monitored})
        return {"episode_ids": episode_ids, "monitored": monitored}

    @tool(
        name="sonarr_delete",
        annotations=DESTRUCTIVE,
        description="Remove a series from Sonarr. delete_files=True also deletes it from disk.",
    )
    async def delete(
        series_id: int,
        delete_files: bool = False,
        add_exclusion: Annotated[bool, Field(description="Stop import lists from adding it again")] = False,
    ) -> dict[str, Any]:
        await sonarr.delete(f"/series/{series_id}", deleteFiles=delete_files, addImportListExclusion=add_exclusion)
        return {"deleted": series_id, "files_deleted": delete_files}

    @tool(
        name="sonarr_search",
        annotations=WRITE,
        description=(
            "Start a release search in Sonarr: give episode_ids for those episodes, or series_id for the whole "
            "series, with season to limit it to one season."
        ),
    )
    async def search(
        series_id: int | None = None, season: int | None = None, episode_ids: list[int] | None = None
    ) -> dict[str, Any]:
        if episode_ids:
            return await sonarr.command("EpisodeSearch", episodeIds=episode_ids)
        if series_id is None:
            raise ToolError("Give episode_ids, or series_id (with season for one season)")
        if season is not None:
            return await sonarr.command("SeasonSearch", seriesId=series_id, seasonNumber=season)
        return await sonarr.command("SeriesSearch", seriesId=series_id)

    @tool(
        name="sonarr_missing",
        annotations=READ,
        description="Monitored episodes that have aired but have no file, newest first.",
    )
    async def missing(limit: Annotated[int, Field(ge=1, le=500)] = 50) -> dict[str, Any]:
        page = await sonarr.get(
            "/wanted/missing",
            page=1,
            pageSize=limit,
            sortKey="airDateUtc",
            sortDirection="descending",
            includeSeries=True,
            monitored=True,
        )
        return {"total": page.get("totalRecords"), "episodes": [episode(e) for e in page.get("records", [])]}

    @tool(
        name="sonarr_calendar",
        annotations=READ,
        description="Episodes airing between two dates (YYYY-MM-DD). Default: the next 7 days.",
    )
    async def calendar(start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        first, last = default_range(start, end)
        return [episode(e) for e in await sonarr.get("/calendar", start=first, end=last, includeSeries=True)]

    return sonarr
