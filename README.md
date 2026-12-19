# promptarr

An MCP server that lets an AI assistant run your *arr stack: add and search for movies and shows in Radarr and Sonarr, look at queues and calendars, and pause, resume or remove downloads in qBittorrent, SABnzbd and Transmission.

> "Add Severance, only future episodes." · "Why is Dune stuck in the queue?" · "What's airing this week?"

## Setup

Configure each service you have with environment variables. Only configured services get tools.

| Variable | |
|---|---|
| `RADARR_URL`, `RADARR_API_KEY` | e.g. `http://radarr:7878`. The key is under Settings → General. |
| `SONARR_URL`, `SONARR_API_KEY` | e.g. `http://sonarr:8989` |
| `QBITTORRENT_URL`, `QBITTORRENT_USERNAME`, `QBITTORRENT_PASSWORD` | Web UI address. Leave out the login if the Web UI skips auth for your network. |
| `SABNZBD_URL`, `SABNZBD_API_KEY` | |
| `TRANSMISSION_URL`, `TRANSMISSION_USERNAME`, `TRANSMISSION_PASSWORD` | e.g. `http://transmission:9091` (`/transmission/rpc` is added unless the URL ends in `/rpc`) |
| `PROMPTARR_READ_ONLY` | `true` to only expose tools that don't change anything. Same as `--read-only`. |
| `PROMPTARR_TOKEN` | Required for the HTTP transport: clients send `Authorization: Bearer <token>`. |
| `PROMPTARR_TRANSPORT`, `PROMPTARR_HOST`, `PROMPTARR_PORT` | Defaults for `--transport` (`stdio` or `http`), `--host` (`127.0.0.1`) and `--port` (`8000`). |

### stdio (Claude Desktop, Claude Code)

The client starts promptarr itself with [uv](https://docs.astral.sh/uv/):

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

For Claude Code: `claude mcp add promptarr -e RADARR_URL=... -e RADARR_API_KEY=... -- uvx --from git+https://github.com/hronecviktor/promptarr promptarr`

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

Clients connect to `http://<host>:8000/mcp` with the bearer token. Anyone who has the token can delete your library, so don't expose the port to the internet without TLS in front of it, or run it with `PROMPTARR_READ_ONLY=true`.

## Tools

Read-only mode leaves out every tool marked ✏️ (changes things) or 🗑️ (deletes). The 🗑️ tools are also marked destructive, so clients that support it ask before running them.

| Radarr | Sonarr | Download clients |
|---|---|---|
| `radarr_status` | `sonarr_status` | `downloads_list` |
| `radarr_lookup` | `sonarr_lookup` | `downloads_pause` ✏️ |
| `radarr_list` | `sonarr_list` | `downloads_resume` ✏️ |
| `radarr_get` | `sonarr_get` | `downloads_remove` 🗑️ |
| `radarr_calendar` | `sonarr_episodes` | |
| `radarr_queue` | `sonarr_missing` | |
| `radarr_add_options` | `sonarr_calendar` | |
| `radarr_add` ✏️ | `sonarr_queue` | |
| `radarr_edit` ✏️ | `sonarr_add_options` | |
| `radarr_search` ✏️ | `sonarr_add` ✏️ | |
| `radarr_search_missing` ✏️ | `sonarr_edit` ✏️ | |
| `radarr_delete` 🗑️ | `sonarr_monitor_episodes` ✏️ | |
| `radarr_queue_remove` 🗑️ | `sonarr_search` ✏️ | |
| | `sonarr_search_missing` ✏️ | |
| | `sonarr_delete` 🗑️ | |
| | `sonarr_queue_remove` 🗑️ | |

Radarr and Sonarr are used through their v3 API (Radarr 4+, Sonarr 4). qBittorrent 4.x and 5.x both work.

## Development

```sh
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```
