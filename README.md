# promptarr

An MCP server that lets an AI assistant run your *arr stack: add and search for movies and shows in Radarr and Sonarr, look at queues and calendars, pause, resume or remove downloads in qBittorrent, SABnzbd and Transmission, and find new things to watch through TMDB.

> "Add Severance, only future episodes." · "Why is Dune stuck in the queue?" · "What's airing this week?" ·
> "What's the best-rated Ana de Armas movie I don't have?" · "Movies like Heat that I'm missing"

## Setup

Configure each service you have with environment variables. Only configured services get tools.

| Variable | |
|---|---|
| `RADARR_URL`, `RADARR_API_KEY` | e.g. `http://radarr:7878`. The key is under Settings → General. |
| `SONARR_URL`, `SONARR_API_KEY` | e.g. `http://sonarr:8989` |
| `RADARR_ROOT_FOLDER`, `SONARR_ROOT_FOLDER` | Optional. Where new movies and series go unless asked otherwise, e.g. `/data/movies`. |
| `QBITTORRENT_URL`, `QBITTORRENT_USERNAME`, `QBITTORRENT_PASSWORD` | Web UI address. Leave out the login if the Web UI skips auth for your network. |
| `SABNZBD_URL`, `SABNZBD_API_KEY` | |
| `TRANSMISSION_URL`, `TRANSMISSION_USERNAME`, `TRANSMISSION_PASSWORD` | e.g. `http://transmission:9091` (`/transmission/rpc` is added unless the URL ends in `/rpc`) |
| `TMDB_TOKEN` | Optional. Turns on the `tmdb_*` tools. Use the API Read Access Token from [themoviedb.org/settings/api](https://www.themoviedb.org/settings/api) (free for personal use). |
| `PROMPTARR_READ_ONLY` | `true` to only expose tools that don't change anything. Same as `--read-only`. |
| `PROMPTARR_TOKEN` | Required for the HTTP transport: clients send `Authorization: Bearer <token>`. |
| `PROMPTARR_TRANSPORT`, `PROMPTARR_HOST`, `PROMPTARR_PORT` | Defaults for `--transport` (`stdio` or `http`), `--host` (`127.0.0.1`) and `--port` (`8000`). |

### stdio (Claude Code, Claude Desktop)

The client starts promptarr itself with [uv](https://docs.astral.sh/uv/).

Claude Code:

```sh
claude mcp add promptarr --scope user \
  -e RADARR_URL=http://192.168.1.10:7878 -e RADARR_API_KEY=... \
  -e SONARR_URL=http://192.168.1.10:8989 -e SONARR_API_KEY=... \
  -e QBITTORRENT_URL=http://192.168.1.10:8080 -e QBITTORRENT_USERNAME=admin -e QBITTORRENT_PASSWORD=... \
  -- uvx --from git+https://github.com/hronecviktor/promptarr promptarr
```

Leave out the services you don't have. `--scope user` makes it available in every project; without it, it's added to the current project only. Add `--read-only` at the end to only allow tools that look.

Claude Desktop, in `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "promptarr": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/hronecviktor/promptarr", "promptarr"],
      "env": {
        "RADARR_URL": "http://192.168.1.10:7878",
        "RADARR_API_KEY": "...",
        "SONARR_URL": "http://192.168.1.10:8989",
        "SONARR_API_KEY": "..."
      }
    }
  }
}
```

### HTTP (next to the stack, in Docker)

```yaml
services:
  promptarr:
    build: https://github.com/hronecviktor/promptarr.git
    environment:
      PROMPTARR_TOKEN: change-me
      RADARR_URL: http://radarr:7878
      RADARR_API_KEY: ...
      QBITTORRENT_URL: http://qbittorrent:8080
    ports:
      - "8000:8000"
```

Clients connect to `http://<host>:8000/mcp` with the bearer token. In Claude Code:

```sh
claude mcp add --transport http promptarr http://<host>:8000/mcp --scope user \
  --header "Authorization: Bearer change-me"
```

Anyone who has the token can delete your library, so don't expose the port to the internet without TLS in front of it, or run it with `PROMPTARR_READ_ONLY=true`.

## Tools

Read-only mode leaves out every tool marked ✏️ (changes things) or 🗑️ (deletes). The 🗑️ tools are also marked destructive, so clients that support it ask before running them.

| Radarr | Sonarr | Download clients | TMDB |
|---|---|---|---|
| `radarr_status` | `sonarr_status` | `downloads_list` | `tmdb_search` |
| `radarr_lookup` | `sonarr_lookup` | `downloads_pause` ✏️ | `tmdb_person_credits` |
| `radarr_list` | `sonarr_list` | `downloads_resume` ✏️ | `tmdb_recommendations` |
| `radarr_get` | `sonarr_get` | `downloads_remove` 🗑️ | `tmdb_trending` |
| `radarr_calendar` | `sonarr_episodes` | | |
| `radarr_queue` | `sonarr_missing` | | |
| `radarr_add_options` | `sonarr_calendar` | | |
| `radarr_add` ✏️ | `sonarr_queue` | | |
| `radarr_edit` ✏️ | `sonarr_add_options` | | |
| `radarr_search` ✏️ | `sonarr_add` ✏️ | | |
| `radarr_search_missing` ✏️ | `sonarr_edit` ✏️ | | |
| `radarr_delete` 🗑️ | `sonarr_monitor_episodes` ✏️ | | |
| `radarr_queue_remove` 🗑️ | `sonarr_search` ✏️ | | |
| | `sonarr_search_missing` ✏️ | | |
| | `sonarr_delete` 🗑️ | | |
| | `sonarr_queue_remove` 🗑️ | | |

Radarr and Sonarr are used through their v3 API (Radarr 4+, Sonarr 4). qBittorrent 4.x and 5.x both work.

Lookups and lists include ratings (IMDb, TMDB, Rotten Tomatoes, Metacritic and Trakt in Radarr), and lists can be sorted by rating. The TMDB tools mark every result with whether it's already in Radarr or Sonarr, and give TV shows the TVDB id Sonarr adds them by.

This product uses the TMDB API but is not endorsed or certified by TMDB.

## Development

```sh
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```
