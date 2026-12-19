<p align="center">
  <img src="assets/promptarr.svg" alt="promptarr logo" width="160">
</p>

<h1 align="center">promptarr</h1>

<p align="center">
  <strong>Talk to your *arr stack.</strong><br>
  An MCP server that lets Claude, GPT or any MCP client run Radarr, Sonarr and your download clients,<br>
  and find new things to watch through TMDB.
</p>

<p align="center">
  <img alt="Python 3.14+" src="https://img.shields.io/badge/python-3.14%2B-3776AB?logo=python&logoColor=white">
  <img alt="MCP" src="https://img.shields.io/badge/MCP-stdio%20%7C%20HTTP-A481FF">
  <img alt="Radarr" src="https://img.shields.io/badge/Radarr-supported-FFC230">
  <img alt="Sonarr" src="https://img.shields.io/badge/Sonarr-supported-35C5F4">
  <img alt="Docker" src="https://img.shields.io/badge/docker-ready-2496ED?logo=docker&logoColor=white">
</p>

<p align="center">
  <a href="#-what-you-can-ask">What you can ask</a> ·
  <a href="#-quick-start">Quick start</a> ·
  <a href="#-connect-your-ai">Connect your AI</a> ·
  <a href="#%EF%B8%8F-configuration">Configuration</a> ·
  <a href="#-tools">Tools</a> ·
  <a href="#-security">Security</a>
</p>

---

## ✨ What it does

promptarr sits between your AI assistant and your media server. You ask in plain language; it calls the right APIs.

```mermaid
flowchart LR
    A["Claude · GPT · any MCP client"] -- "MCP (stdio or HTTP)" --> P["promptarr"]
    P --> R["Radarr<br><sub>movies</sub>"]
    P --> S["Sonarr<br><sub>TV</sub>"]
    P --> D["qBittorrent · SABnzbd · Transmission<br><sub>downloads</sub>"]
    P --> T["TMDB<br><sub>discovery</sub>"]
```

| | |
|---|---|
| 🎬 **Movies and TV** | Look up, add, edit, search for and delete movies and series. Monitor whole series, single seasons or episodes. |
| ⭐ **Ratings built in** | IMDb, TMDB, Rotten Tomatoes, Metacritic and Trakt scores, so you can ask for "the best-rated…" anything. |
| 🔭 **Discovery** | Anyone's filmography, "more like this" and what's trending, each result marked with whether you already have it. |
| 📥 **Downloads** | One view of qBittorrent, SABnzbd and Transmission: speeds, progress, pause, resume, remove. |
| 🩺 **Health** | Queues, stuck imports, calendars, missing episodes and the health warnings Radarr and Sonarr raise. |
| 🔒 **Safe by design** | A read-only mode, destructive tools marked so clients ask first, and a bearer token for HTTP. |

## 💬 What you can ask

**Find something to watch**
> *What's the best-rated Ana de Armas movie I don't have?*<br>
> *Everything Denis Villeneuve directed that's missing from my library*<br>
> *Movies like Heat that I'm missing*<br>
> *What's trending this week? Add the top three movies I don't have.*

**Movies and TV**
> *Add Dune: Part Two in 4K*<br>
> *Add Severance, but only future episodes*<br>
> *Do I have the whole Lord of the Rings trilogy?*<br>
> *Stop monitoring seasons 1 to 3 of The Simpsons*<br>
> *My ten best-rated crime movies*

**Downloads and queues**
> *What's downloading right now, and how fast?*<br>
> *Why is Dune stuck in the queue?*<br>
> *That release is fake: remove it, blocklist it and grab another one*<br>
> *Pause everything in qBittorrent*

**Schedules and health**
> *What's airing this week?*<br>
> *Which episodes am I missing?*<br>
> *Is everything OK with Sonarr?*

## 🚀 Quick start

1. **Get your keys.**
   - Radarr and Sonarr: Settings → General → API Key.
   - SABnzbd: Config → General → API Key.
   - qBittorrent and Transmission: the Web UI username and password.
   - TMDB (optional, for discovery): a free [API Read Access Token](https://www.themoviedb.org/settings/api).
2. **Install [uv](https://docs.astral.sh/uv/getting-started/installation/)** on the machine where your AI client runs. promptarr runs straight from GitHub with `uvx`; there's nothing else to install.
3. **Connect your AI** using one of the setups below. Leave out any service you don't have.

## 🔌 Connect your AI

There are two ways to run promptarr:

- **stdio:** your AI client starts promptarr on the same machine. This is the simplest setup, with no port to secure. Your *arr apps only need to be reachable from that machine.
- **HTTP:** promptarr runs as a long-lived service, usually in Docker next to your stack, and clients connect over the network with a bearer token.

### Claude

<details open>
<summary><b>Claude Code: stdio</b></summary>

```sh
claude mcp add promptarr --scope user \
  -e RADARR_URL=http://192.168.1.10:7878 -e RADARR_API_KEY=... \
  -e SONARR_URL=http://192.168.1.10:8989 -e SONARR_API_KEY=... \
  -e QBITTORRENT_URL=http://192.168.1.10:8080 -e QBITTORRENT_USERNAME=admin -e QBITTORRENT_PASSWORD=... \
  -e TMDB_TOKEN=... \
  -- uvx --from git+https://github.com/hronecviktor/promptarr promptarr
```

`--scope user` makes it available in every project. Add `--read-only` at the very end to only allow tools that look.

If Claude Code can't find `uvx` (for example when it runs as a service without your login shell's `PATH`), use the full path, such as `~/.local/bin/uvx`.

</details>

<details>
<summary><b>Claude Code: HTTP</b></summary>

With promptarr running as in [Docker](#-docker-http), connect to it:

```sh
claude mcp add --transport http promptarr http://<host>:8000/mcp --scope user \
  --header "Authorization: Bearer <PROMPTARR_TOKEN>"
```

</details>

<details>
<summary><b>Claude Desktop: stdio</b></summary>

Add this to `claude_desktop_config.json` (Settings → Developer → Edit Config) and restart Claude Desktop:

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
        "SONARR_API_KEY": "...",
        "TMDB_TOKEN": "..."
      }
    }
  }
}
```

</details>

### GPT

<details open>
<summary><b>Codex CLI: stdio</b></summary>

Add this to `~/.codex/config.toml`:

```toml
[mcp_servers.promptarr]
command = "uvx"
args = ["--from", "git+https://github.com/hronecviktor/promptarr", "promptarr"]

[mcp_servers.promptarr.env]
RADARR_URL = "http://192.168.1.10:7878"
RADARR_API_KEY = "..."
SONARR_URL = "http://192.168.1.10:8989"
SONARR_API_KEY = "..."
TMDB_TOKEN = "..."
```

</details>

<details>
<summary><b>Codex CLI: HTTP</b></summary>

With promptarr running as in [Docker](#-docker-http), add this to `~/.codex/config.toml`:

```toml
[mcp_servers.promptarr]
url = "http://<host>:8000/mcp"
bearer_token_env_var = "PROMPTARR_TOKEN"
```

Codex reads the token from the `PROMPTARR_TOKEN` environment variable, so it stays out of the file.

</details>

<details>
<summary><b>ChatGPT</b></summary>

ChatGPT connects to MCP servers in developer mode, over **HTTPS** from the internet, and its custom connectors only offer **OAuth** or **no authentication**. promptarr's HTTP transport uses a bearer token, which ChatGPT can't send, so it can't connect directly.

To use it from ChatGPT anyway, put promptarr behind an HTTPS reverse proxy that handles OAuth. Never expose promptarr to the internet without authentication: anyone could then delete your library. If you only want GPT models, [Codex CLI](#gpt) works out of the box.

</details>

### Other MCP clients

Any client that can start a stdio server runs `uvx --from git+https://github.com/hronecviktor/promptarr promptarr` with the [environment variables](#%EF%B8%8F-configuration) below. HTTP clients connect to `http://<host>:8000/mcp` and send `Authorization: Bearer <PROMPTARR_TOKEN>`.

### 🐳 Docker (HTTP)

```yaml
services:
  promptarr:
    build: https://github.com/hronecviktor/promptarr.git
    restart: unless-stopped
    environment:
      PROMPTARR_TOKEN: a-long-random-string
      RADARR_URL: http://radarr:7878
      RADARR_API_KEY: ...
      SONARR_URL: http://sonarr:8989
      SONARR_API_KEY: ...
      QBITTORRENT_URL: http://qbittorrent:8080
      TMDB_TOKEN: ...
    ports:
      - "8000:8000"
```

In the same Compose network, promptarr reaches your services by container name, so they don't need ports on the host. Only promptarr's `8000` needs publishing.

## ⚙️ Configuration

All settings are environment variables. Every service is optional, and its tools only appear when it's configured.

| Variable | Description |
|---|---|
| `RADARR_URL`, `RADARR_API_KEY` | e.g. `http://radarr:7878`. Include a URL base if you set one: `http://host:7878/radarr`. |
| `SONARR_URL`, `SONARR_API_KEY` | e.g. `http://sonarr:8989` |
| `RADARR_ROOT_FOLDER`, `SONARR_ROOT_FOLDER` | Where new movies and series go unless asked otherwise, e.g. `/data/movies`. |
| `QBITTORRENT_URL`, `QBITTORRENT_USERNAME`, `QBITTORRENT_PASSWORD` | Web UI address. Leave out the login if the Web UI skips auth for your network. |
| `SABNZBD_URL`, `SABNZBD_API_KEY` | e.g. `http://sabnzbd:8080` |
| `TRANSMISSION_URL`, `TRANSMISSION_USERNAME`, `TRANSMISSION_PASSWORD` | e.g. `http://transmission:9091` (`/transmission/rpc` is added unless the URL ends in `/rpc`) |
| `TMDB_TOKEN` | Turns on the `tmdb_*` discovery tools. The **API Read Access Token** (the long one) from [themoviedb.org/settings/api](https://www.themoviedb.org/settings/api), free for personal use. |
| `PROMPTARR_READ_ONLY` | `true` to only expose tools that don't change anything. Same as `--read-only`. |
| `PROMPTARR_TOKEN` | Required for HTTP: clients send `Authorization: Bearer <token>`. |
| `PROMPTARR_TRANSPORT`, `PROMPTARR_HOST`, `PROMPTARR_PORT` | Defaults for `--transport` (`stdio` or `http`), `--host` (`127.0.0.1`) and `--port` (`8000`). |

<details>
<summary><b>Ports promptarr needs to reach</b></summary>

| Service | Default port |
|---|---|
| Radarr | 7878/TCP |
| Sonarr | 8989/TCP |
| qBittorrent Web UI | 8080/TCP |
| SABnzbd | 8080/TCP (API on the same port as the web UI) |
| Transmission RPC | 9091/TCP |
| TMDB | `api.themoviedb.org`, 443/TCP |

If SABnzbd answers "External internet access denied", add your network to Config → Special → `local_ranges`. Transmission only accepts addresses in its `rpc-whitelist`.

</details>

## 🧰 Tools

✏️ changes something · 🗑️ deletes something. Read-only mode leaves both out. The 🗑️ tools are also marked destructive, so clients that support it ask before running them.

| Radarr | Sonarr | Downloads | TMDB |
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

- Lookups and lists include ratings and genres, and `radarr_list` and `sonarr_list` sort by rating, date added or year.
- TMDB results say whether each title is already in Radarr or Sonarr, and TV results carry the TVDB id `sonarr_add` needs.
- Works with Radarr 4+ and Sonarr 4 (v3 API), qBittorrent 4.x and 5.x, SABnzbd and Transmission.

## 🔒 Security

- **API keys stay out of logs.** Request URLs aren't logged, because SABnzbd sends its key in the URL.
- **HTTP needs a token.** promptarr won't start the HTTP transport without `PROMPTARR_TOKEN`, and rejects requests without it.
- **Read-only mode** removes every tool that changes something, so the model can't even see them.
- **Don't expose it to the internet** without TLS in front of it. Anyone with the token can delete your library.

## 🛠️ Development

```sh
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

---

<p align="center">
  <sub>Movie and TV data from <a href="https://www.themoviedb.org/">TMDB</a>. This product uses the TMDB API but is not endorsed or certified by TMDB.</sub>
</p>
