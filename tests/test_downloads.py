import json
import logging

import httpx
import pytest

from tests.conftest import ToolFailed, body

pytestmark = pytest.mark.anyio

QBIT = "http://qbittorrent:8080/api/v2"
SAB = "http://sabnzbd:8080/api"
TRANSMISSION = "http://transmission:9091/transmission/rpc"

TORRENT = {
    "hash": "abc",
    "name": "Severance.S02",
    "state": "downloading",
    "progress": 0.5,
    "size": 100,
    "amount_left": 50,
    "eta": 8640000,
    "dlspeed": 10,
    "upspeed": 1,
    "category": "tv-sonarr",
}


def only(api, *clients):
    """Make every client except the given ones unreachable, so tests don't depend on each other's mocks."""
    urls = {"qbittorrent": QBIT, "sabnzbd": SAB, "transmission": TRANSMISSION}
    for name, url in urls.items():
        if name not in clients:
            api.route(url__startswith=url).mock(side_effect=httpx.ConnectError("down"))


async def test_qbittorrent_logs_in_when_asked_to(call, api):
    only(api, "qbittorrent")
    login = api.post(f"{QBIT}/auth/login").respond(text="Ok.", headers={"set-cookie": "SID=s1; path=/"})
    info = api.get(f"{QBIT}/torrents/info").mock(side_effect=[httpx.Response(403), httpx.Response(200, json=[TORRENT])])
    api.get(f"{QBIT}/transfer/info").respond(json={"dl_info_speed": 10, "up_info_speed": 1})

    result = await call("downloads_list", client="qbittorrent")

    assert login.calls.last.request.content == b"username=admin&password=secret"
    assert info.calls.last.request.headers["cookie"] == "SID=s1"
    assert result["qbittorrent"]["items"] == [
        {
            "id": "abc",
            "name": "Severance.S02",
            "state": "downloading",
            "progress": 50.0,
            "size": 100,
            "size_left": 50,
            "eta_seconds": None,
            "download_speed": 10,
            "upload_speed": 1,
            "category": "tv-sonarr",
        }
    ]


async def test_qbittorrent_bad_password(call, api):
    stop = api.post(f"{QBIT}/torrents/stop").respond(403)
    api.post(f"{QBIT}/auth/login").respond(text="Fails.")

    with pytest.raises(ToolFailed, match="login failed"):
        await call("downloads_pause", client="qbittorrent", ids=["abc"])
    assert stop.call_count == 1


async def test_qbittorrent_falls_back_to_pause_before_v5(call, api):
    api.post(f"{QBIT}/torrents/stop").respond(404)
    pause = api.post(f"{QBIT}/torrents/pause").respond(200)

    await call("downloads_pause", client="qbittorrent", ids=["abc", "def"])

    assert pause.calls.last.request.content == b"hashes=abc%7Cdef"


async def test_qbittorrent_remove(call, api):
    delete = api.post(f"{QBIT}/torrents/delete").respond(200)

    await call("downloads_remove", client="qbittorrent", ids=["abc"], delete_files=True)

    assert delete.calls.last.request.content == b"hashes=abc&deleteFiles=true"


async def test_transmission_session_handshake(call, api):
    only(api, "transmission")
    torrent = {
        "hashString": "abc",
        "name": "Dune",
        "status": 4,
        "percentDone": 0.25,
        "totalSize": 400,
        "leftUntilDone": 300,
        "eta": -1,
        "rateDownload": 5,
        "rateUpload": 0,
        "labels": ["radarr"],
        "error": 0,
        "errorString": "",
    }

    def rpc(request: httpx.Request) -> httpx.Response:
        if request.headers.get("X-Transmission-Session-Id") != "sid":
            return httpx.Response(409, headers={"X-Transmission-Session-Id": "sid"})
        method = json.loads(request.content)["method"]
        arguments = {"torrents": [torrent]} if method == "torrent-get" else {"downloadSpeed": 5, "uploadSpeed": 0}
        return httpx.Response(200, json={"result": "success", "arguments": arguments})

    api.post(TRANSMISSION).mock(side_effect=rpc)

    result = await call("downloads_list")

    assert result["transmission"]["download_speed"] == 5
    item = result["transmission"]["items"][0]
    assert (item["state"], item["progress"], item["eta_seconds"], item["category"]) == (
        "downloading",
        25.0,
        None,
        "radarr",
    )
    assert "error" in result["qbittorrent"] and "error" in result["sabnzbd"]


async def test_transmission_remove(call, api):
    route = api.post(TRANSMISSION).respond(json={"result": "success", "arguments": {}})

    await call("downloads_remove", client="transmission", ids=["abc"], delete_files=True)

    assert body(route) == {"method": "torrent-remove", "arguments": {"ids": ["abc"], "delete-local-data": True}}


async def test_sabnzbd_queue(call, api):
    queue = api.get(SAB, params={"mode": "queue"}).respond(
        json={
            "queue": {
                "kbpersec": "2.0",
                "paused": False,
                "slots": [
                    {
                        "nzo_id": "SABnzbd_nzo_1",
                        "filename": "Dune.2021",
                        "status": "Downloading",
                        "percentage": "40",
                        "mb": "1000",
                        "mbleft": "600",
                        "timeleft": "1:02:03:04",
                        "cat": "movies",
                    },
                    {
                        "nzo_id": "SABnzbd_nzo_2",
                        "filename": "Heat.1995",
                        "status": "Paused",
                        "percentage": "0",
                        "mb": "1000",
                        "mbleft": "1000",
                        "timeleft": "0:00:00",
                        "cat": "movies",
                    },
                ],
            }
        }
    )

    result = await call("downloads_list", client="sabnzbd")

    assert dict(queue.calls.last.request.url.params) == {"apikey": "sab-key", "output": "json", "mode": "queue"}
    sab = result["sabnzbd"]
    assert sab["download_speed"] == 2048
    assert sab["items"][0]["eta_seconds"] == 93784
    assert sab["items"][0]["size_left"] == 600 * 1024**2
    assert sab["items"][1]["eta_seconds"] is None


async def test_sabnzbd_error_status(call, api):
    api.get(SAB).respond(json={"status": False, "error": "API Key Incorrect"})

    with pytest.raises(ToolFailed, match="SABnzbd: API Key Incorrect"):
        await call("downloads_resume", client="sabnzbd", ids=["SABnzbd_nzo_1"])


async def test_unknown_client(call, api):
    with pytest.raises(ToolFailed, match="Unknown download client 'deluge'"):
        await call("downloads_pause", client="deluge", ids=["abc"])


async def test_api_keys_stay_out_of_the_logs(call, api, caplog):
    caplog.set_level(logging.DEBUG)
    api.get(SAB).respond(json={"queue": {"slots": []}})

    await call("downloads_list", client="sabnzbd")

    assert "sab-key" not in caplog.text
