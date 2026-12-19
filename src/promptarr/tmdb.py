"""TMDB tools for finding things to add: people's credits, recommendations and what's trending.

Results are marked with whether they're already in Radarr or Sonarr, so "that I don't have" needs no extra step.
"""

import re
from typing import Annotated, Any, Literal

import anyio
import httpx
from pydantic import Field

from promptarr.access import READ, Tool
from promptarr.api import TIMEOUT, check, send
from promptarr.arr import ArrClient

MediaType = Literal["movie", "tv"]
SELF = re.compile(r"^(self|himself|herself|themselves)\b", re.IGNORECASE)
ADDING = (
    "in_library says whether it's already in Radarr (movies) or Sonarr (tv); null when that service isn't set up. "
    "Add movies with radarr_add(tmdb_id) and shows with sonarr_add(tvdb_id)."
)


class Tmdb:
    def __init__(self, token: str):
        self.http = httpx.AsyncClient(
            base_url="https://api.themoviedb.org/3",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=TIMEOUT,
        )

    async def get(self, path: str, **params: Any) -> Any:
        params = {k: v for k, v in params.items() if v is not None}
        response = await send(self.http, "TMDB", "GET", path, params=params)
        if response.status_code == 429:  # Over the per-second limit: wait as asked, then try once more.
            await anyio.sleep(min(float(response.headers.get("Retry-After", "1")), 10))
            response = await send(self.http, "TMDB", "GET", path, params=params)
        return check(response, "TMDB").json()


def title(r: dict[str, Any], media_type: str | None = None) -> dict[str, Any]:
    date = r.get("release_date") or r.get("first_air_date") or ""
    return {
        "tmdb_id": r["id"],
        "media_type": media_type or r.get("media_type"),
        "title": r.get("title") or r.get("name"),
        "year": int(date[:4]) if date[:4].isdigit() else None,
        "tmdb_rating": round(r["vote_average"], 1) if r.get("vote_average") else None,
        "votes": r.get("vote_count") or 0,
    }


class Library:
    """Marks TMDB results with in_library, and TV results with the TVDB id that Sonarr adds by."""

    def __init__(self, tmdb: Tmdb, radarr: ArrClient | None, sonarr: ArrClient | None):
        self.tmdb, self.radarr, self.sonarr = tmdb, radarr, sonarr

    async def mark(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        movies = [i for i in items if i["media_type"] == "movie"]
        shows = [i for i in items if i["media_type"] == "tv"]
        if movies:
            owned = {m.get("tmdbId") for m in await self.radarr.get("/movie")} if self.radarr else None
            for i in movies:
                i["in_library"] = None if owned is None else i["tmdb_id"] in owned
        if shows:
            # Sonarr doesn't reliably know TMDB ids, so match on TVDB ids, which TMDB has per show.
            await self._add_tvdb_ids(shows)
            owned = {s.get("tvdbId") for s in await self.sonarr.get("/series")} if self.sonarr else None
            for i in shows:
                i["in_library"] = None if owned is None or i["tvdb_id"] is None else i["tvdb_id"] in owned
        return items

    async def _add_tvdb_ids(self, shows: list[dict[str, Any]]) -> None:
        limiter = anyio.CapacityLimiter(8)

        async def one(show: dict[str, Any]) -> None:
            async with limiter:
                ids = await self.tmdb.get(f"/tv/{show['tmdb_id']}/external_ids")
            show["tvdb_id"] = ids.get("tvdb_id")

        async with anyio.create_task_group() as tg:
            for show in shows:
                tg.start_soon(one, show)


def register(tool: Tool, token: str, radarr: ArrClient | None, sonarr: ArrClient | None) -> Tmdb:
    tmdb = Tmdb(token)
    library = Library(tmdb, radarr, sonarr)

    @tool(
        name="tmdb_search",
        annotations=READ,
        description=(
            "Search TMDB for movies, TV shows or people by name. Use type=person to get the person_id for "
            f"tmdb_person_credits. {ADDING}"
        ),
    )
    async def search(
        query: str,
        type: Literal["movie", "tv", "person"] = "movie",
        year: int | None = None,
        limit: Annotated[int, Field(ge=1, le=20)] = 10,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"query": query}
        if year and type == "movie":
            params["year"] = year
        elif year and type == "tv":
            params["first_air_date_year"] = year
        results = (await tmdb.get(f"/search/{type}", **params))["results"][:limit]
        if type == "person":
            return [
                {
                    "person_id": p["id"],
                    "name": p.get("name"),
                    "known_for_department": p.get("known_for_department"),
                    "known_for": [k.get("title") or k.get("name") for k in p.get("known_for", [])],
                }
                for p in results
            ]
        return await library.mark([title(r, type) for r in results])

    @tool(
        name="tmdb_person_credits",
        annotations=READ,
        description=(
            "Everything a person acted in or worked on, from TMDB: a filmography for actors, directors, writers "
            "and so on. Filter with role and job (e.g. job='Director'). To rank by rating, also set min_votes "
            "(e.g. 100) so titles with a handful of votes don't come first. "
            f"{ADDING}"
        ),
    )
    async def person_credits(
        person_id: Annotated[int, Field(description="From tmdb_search with type=person")],
        media_type: Literal["movie", "tv", "all"] = "movie",
        role: Literal["any", "cast", "crew"] = "any",
        job: Annotated[str | None, Field(description="Only crew credits with this job, e.g. Director")] = None,
        include_self: Annotated[bool, Field(description="Include appearances as themselves")] = False,
        min_votes: Annotated[int, Field(ge=0)] = 0,
        sort_by: Literal["popularity", "rating", "newest"] = "popularity",
        limit: Annotated[int, Field(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        person = await tmdb.get(f"/person/{person_id}", append_to_response="combined_credits")
        credits = person.get("combined_credits", {})
        entries: list[tuple[dict[str, Any], str]] = []
        if role in ("any", "cast") and not job:
            for c in credits.get("cast", []):
                character = c.get("character") or ""
                if include_self or not SELF.match(character):
                    entries.append((c, character or "actor"))
        if role in ("any", "crew") or job:
            for c in credits.get("crew", []):
                if not job or (c.get("job") or "").casefold() == job.casefold():
                    entries.append((c, c.get("job") or c.get("department") or "crew"))

        merged: dict[tuple[str, int], tuple[dict[str, Any], dict[str, Any]]] = {}
        for c, credit in entries:
            if media_type != "all" and c.get("media_type") != media_type:
                continue
            if (c.get("vote_count") or 0) < min_votes:
                continue
            key = (c["media_type"], c["id"])
            if key not in merged:
                merged[key] = (title(c), c)
                merged[key][0]["roles"] = []
            if credit not in merged[key][0]["roles"]:
                merged[key][0]["roles"].append(credit)

        found = list(merged.values())
        match sort_by:
            case "popularity":
                found.sort(key=lambda f: f[1].get("popularity") or 0, reverse=True)
            case "rating":
                found.sort(key=lambda f: f[1].get("vote_average") or 0, reverse=True)
            case "newest":
                found.sort(key=lambda f: f[0]["year"] or 9999, reverse=True)
        items = await library.mark([item for item, _ in found[:limit]])
        return {"person": person.get("name"), "total": len(found), "credits": items}

    @tool(
        name="tmdb_recommendations",
        annotations=READ,
        description=(
            "Movies or shows like a given one, from TMDB. kind=recommendations is what people who liked it also "
            f"liked; kind=similar matches genres and keywords. {ADDING}"
        ),
    )
    async def recommendations(
        tmdb_id: int,
        media_type: MediaType = "movie",
        kind: Literal["recommendations", "similar"] = "recommendations",
        limit: Annotated[int, Field(ge=1, le=20)] = 20,
    ) -> list[dict[str, Any]]:
        results = (await tmdb.get(f"/{media_type}/{tmdb_id}/{kind}"))["results"][:limit]
        return await library.mark([title(r, media_type) for r in results])

    @tool(
        name="tmdb_trending",
        annotations=READ,
        description=f"What's trending on TMDB today or this week. {ADDING}",
    )
    async def trending(
        media_type: Literal["movie", "tv", "all"] = "movie",
        window: Literal["day", "week"] = "week",
        limit: Annotated[int, Field(ge=1, le=20)] = 20,
    ) -> list[dict[str, Any]]:
        results = (await tmdb.get(f"/trending/{media_type}/{window}"))["results"]
        titles = [title(r) | {"media_type": r.get("media_type", media_type)} for r in results]
        return await library.mark([t for t in titles if t["media_type"] in ("movie", "tv")][:limit])

    return tmdb
