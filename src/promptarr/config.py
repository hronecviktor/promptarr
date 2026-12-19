"""Settings read from environment variables.

A service is enabled when its URL is set. Its tools are only registered then,
so the model never sees tools for services that aren't there.
"""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ArrSettings:
    url: str
    api_key: str
    root_folder: str | None = None


@dataclass(frozen=True)
class QBittorrentSettings:
    url: str
    username: str | None
    password: str | None


@dataclass(frozen=True)
class SabnzbdSettings:
    url: str
    api_key: str


@dataclass(frozen=True)
class TransmissionSettings:
    url: str
    username: str | None
    password: str | None


@dataclass(frozen=True)
class Settings:
    radarr: ArrSettings | None = None
    sonarr: ArrSettings | None = None
    qbittorrent: QBittorrentSettings | None = None
    sabnzbd: SabnzbdSettings | None = None
    transmission: TransmissionSettings | None = None
    tmdb_token: str | None = None
    token: str | None = None
    read_only: bool = False


class ConfigError(Exception):
    pass


def _get(env: dict[str, str], name: str) -> str | None:
    value = env.get(name, "").strip()
    return value or None


def _require(env: dict[str, str], name: str, because: str) -> str:
    value = _get(env, name)
    if value is None:
        raise ConfigError(f"{name} is required when {because} is set")
    return value


def load_settings(env: dict[str, str] | None = None) -> Settings:
    env = dict(os.environ) if env is None else env

    def arr(prefix: str) -> ArrSettings | None:
        url = _get(env, f"{prefix}_URL")
        if url is None:
            return None
        return ArrSettings(
            url.rstrip("/"),
            _require(env, f"{prefix}_API_KEY", f"{prefix}_URL"),
            _get(env, f"{prefix}_ROOT_FOLDER"),
        )

    qbittorrent = None
    if url := _get(env, "QBITTORRENT_URL"):
        qbittorrent = QBittorrentSettings(
            url.rstrip("/"), _get(env, "QBITTORRENT_USERNAME"), _get(env, "QBITTORRENT_PASSWORD")
        )

    sabnzbd = None
    if url := _get(env, "SABNZBD_URL"):
        sabnzbd = SabnzbdSettings(url.rstrip("/"), _require(env, "SABNZBD_API_KEY", "SABNZBD_URL"))

    transmission = None
    if url := _get(env, "TRANSMISSION_URL"):
        url = url.rstrip("/")
        if not url.endswith("/rpc"):
            url += "/transmission/rpc"
        transmission = TransmissionSettings(url, _get(env, "TRANSMISSION_USERNAME"), _get(env, "TRANSMISSION_PASSWORD"))

    return Settings(
        radarr=arr("RADARR"),
        sonarr=arr("SONARR"),
        qbittorrent=qbittorrent,
        sabnzbd=sabnzbd,
        transmission=transmission,
        tmdb_token=_get(env, "TMDB_TOKEN"),
        token=_get(env, "PROMPTARR_TOKEN"),
        read_only=_flag(env, "PROMPTARR_READ_ONLY"),
    )


def _flag(env: dict[str, str], name: str) -> bool:
    value = (_get(env, name) or "false").lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{name} must be true or false, not {value!r}")
