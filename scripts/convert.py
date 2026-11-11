#!/usr/bin/env python3
import json
import urllib.request
from urllib.parse import parse_qs, quote, urlencode, urlparse

import click

PLAYER = "https://s.cympfh.cc/video"


def extract_video_id(url: str) -> str | None:
    if not url:
        return None
    try:
        p = urlparse(url)
        if "youtube.com" in p.netloc or "youtu.be" in p.netloc:
            qs = parse_qs(p.query)
            if "v" in qs and qs["v"]:
                return qs["v"][0]
            if p.netloc.endswith("youtu.be") and p.path:
                return p.path.lstrip("/")
        return None
    except Exception:
        return None


def is_player_url(url: str) -> bool:
    """s.cympfh.cc/video の URL かを返す。

    Parameters
    ----------
    url
        判定する URL。

    Returns
    -------
    bool
        ホストが s.cympfh.cc でパスが /video なら True。
    """
    try:
        p = urlparse(url)
    except Exception:
        return False
    host = p.netloc.lower().removeprefix("www.")
    return host == "s.cympfh.cc" and p.path.rstrip("/") == "/video"


def soundcloud_canonical(url: str) -> str | None:
    """SoundCloud のトラック URL を正規化する。

    ユーザとトラックの2段が無いパス、SoundCloud 以外の URL は対象外。
    ``s.cympfh.cc`` の URL はこの関数では正規化しない。タイトル取得は
    ``soundcloud_from_player`` を使う。

    Parameters
    ----------
    url
        生の SoundCloud URL。

    Returns
    -------
    str | None
        ``https://soundcloud.com/{user}/{track}``。対象外なら None。
    """
    if not url:
        return None
    try:
        p = urlparse(url)
    except Exception:
        return None
    host = p.netloc.lower().removeprefix("www.")
    if host != "soundcloud.com":
        return None
    parts = [seg for seg in p.path.split("/") if seg]
    if len(parts) < 2:
        return None
    return f"https://soundcloud.com/{parts[0]}/{parts[1]}"


def soundcloud_from_player(url: str) -> str | None:
    """プレイヤー URL の内側から SoundCloud の正規 URL を取り出す。

    URL 自体は書き換えない。タイトル補完のためだけに使う。
    ``effect`` など url 以外のクエリは見ない。

    Parameters
    ----------
    url
        ``https://s.cympfh.cc/video?url=...``。

    Returns
    -------
    str | None
        内側が SoundCloud トラックならその正規 URL。それ以外は None。
    """
    if not is_player_url(url):
        return None
    inner = parse_qs(urlparse(url).query).get("url", [""])[0]
    return soundcloud_canonical(inner)


def player_url(inner: str) -> str:
    """内側の URL を s.cympfh.cc/video の url クエリに包む。

    Parameters
    ----------
    inner
        再生対象の URL。クエリ値として percent-encode する。

    Returns
    -------
    str
        ``https://s.cympfh.cc/video?url=...``
    """
    return f"{PLAYER}?{urlencode({'url': inner}, quote_via=quote)}"


def normalize_url(url: str) -> str:
    """YouTube と生の SoundCloud URL を正規化する。

    ``s.cympfh.cc`` の URL は ``effect`` などのクエリを残すため、書き換えない。

    Parameters
    ----------
    url
        トラックの Url。

    Returns
    -------
    str
        正規化後の URL。対象外なら入力をそのまま返す。
    """
    if is_player_url(url):
        return url
    vid = extract_video_id(url)
    if vid:
        return f"https://www.youtube.com/watch?v={vid}"
    sc = soundcloud_canonical(url)
    if sc:
        return player_url(sc)
    return url


def fetch_oembed_title(oembed: str) -> str:
    """oEmbed の JSON から title を取る。

    Parameters
    ----------
    oembed
        oEmbed エンドポイントの URL。

    Returns
    -------
    str
        title。取得できないときは空文字。
    """
    try:
        req = urllib.request.Request(oembed, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("title", "") or ""
    except Exception:
        return ""


def fetch_youtube_title(vid: str) -> str:
    """YouTube の動画 ID からタイトルを取る。

    Parameters
    ----------
    vid
        YouTube の動画 ID。

    Returns
    -------
    str
        oEmbed の title。取得できないときは空文字。
    """
    oembed = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={vid}&format=json"
    return fetch_oembed_title(oembed)


def fetch_soundcloud_title(canonical: str) -> str:
    """SoundCloud の正規 URL からタイトルを取る。

    Parameters
    ----------
    canonical
        ``https://soundcloud.com/{user}/{track}``。

    Returns
    -------
    str
        oEmbed の title。取得できないときは空文字。
    """
    oembed = "https://soundcloud.com/oembed?" + urlencode({"format": "json", "url": canonical})
    return fetch_oembed_title(oembed)


@click.command()
@click.option(
    "--input",
    "-i",
    default="playlists.json",
    type=click.Path(exists=True, dir_okay=False),
    help="input json",
)
@click.option(
    "--output",
    "-o",
    default="playlists.norm.json",
    type=click.Path(dir_okay=False),
    help="output json",
)
def main(input: str, output: str) -> None:
    with open(input, encoding="utf-8") as f:
        data = json.load(f)

    filled = 0
    for playlist in data.get("playlists", []):
        for track in playlist.get("Tracks", []):
            mode = track.get("Mode", 1)
            track["Mode"] = mode

            url = track.get("Url", "")
            new_url = normalize_url(url)
            track["Url"] = new_url

            title = (track.get("Title") or "").strip()
            if not title:
                new_title = ""
                vid = extract_video_id(new_url)
                if vid:
                    new_title = fetch_youtube_title(vid)
                else:
                    sc = soundcloud_canonical(new_url) or soundcloud_from_player(new_url)
                    if sc:
                        new_title = fetch_soundcloud_title(sc)
                if new_title:
                    track["Title"] = new_title
                    filled += 1
                    click.echo(f"filled: {new_title}")

    with open(output, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

    click.echo(f"done: {filled} titles filled -> {output}")


if __name__ == "__main__":
    main()
