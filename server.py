"""Jellyfin and Emby library poster wall with watched, replay and discovery states."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any

from flask import Blueprint, Response, abort, current_app, request


PLUGIN_ID = "emby_library_wall"
MAX_POSTER_BYTES = 8 * 1024 * 1024
QUERY_LIMIT = 100
MAX_SEASON_PROBES = 12
TICKS_PER_SECOND = 10_000_000
SETTINGS_SPEC = [
    {"name": "emby_base_url"},
    {"name": "emby_api_key", "secret": True},
    {"name": "jellyfin_base_url"},
    {"name": "jellyfin_api_key", "secret": True},
]
ITEM_FIELDS = (
    "DateCreated,DatePlayed,PrimaryImageAspectRatio,ProviderIds,ProductionYear,"
    "CommunityRating,CriticRating,OfficialRating,RunTimeTicks,Type,"
    "ParentId,SeasonId,SeriesId,SeriesName,ParentIndexNumber,IndexNumber,"
    "Genres,Studios,ImageTags"
)
JELLYFIN_ITEM_FIELDS = (
    "DateCreated,PrimaryImageAspectRatio,ProviderIds,ParentId,Genres,Studios"
)
QUEUE_LABELS = {
    "continue": "CONTINUE",
    "recently_added": "RECENTLY ADDED",
}
_POSTER_CACHE: dict[tuple[str, str, str], tuple[bytes, str]] = {}


def _clean(value: Any) -> str:
    if value in (None, "", "unknown", "unavailable"):
        return ""
    return str(value).strip()


def _setting(settings: dict[str, Any], name: str) -> str:
    return _clean(settings.get(f"{name}_secret") or settings.get(name))


def _clamp_limit(value: Any, default: int = 3) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(1, min(6, parsed))


def _runtime_settings() -> dict[str, Any]:
    store = current_app.config.get("SETTINGS_STORE")
    if store is None:
        return {}
    return dict(store.get_for_runtime("plugins", PLUGIN_ID, SETTINGS_SPEC))


def _media_settings(settings: dict[str, Any]) -> tuple[str, str, bool]:
    jellyfin = bool(_setting(settings, "jellyfin_base_url"))
    provider = "jellyfin" if jellyfin else "emby"
    return (
        _setting(settings, f"{provider}_base_url"),
        _setting(settings, f"{provider}_api_key"),
        jellyfin,
    )


def _media_url(
    base_url: str,
    path: str,
    *,
    jellyfin: bool = False,
    user_id: str = "",
    **params: Any,
) -> str:
    base = base_url.rstrip("/")
    prefix = "" if jellyfin else "/emby"
    if user_id:
        if jellyfin:
            params["UserId"] = user_id
        else:
            prefix += f"/Users/{urllib.parse.quote(user_id, safe='')}"
    query = {
        key: str(value) for key, value in params.items() if value not in (None, "")
    }
    url = f"{base}{prefix}{path}"
    return f"{url}?{urllib.parse.urlencode(query)}" if query else url


def _auth_headers(api_key: str, jellyfin: bool) -> dict[str, str]:
    if jellyfin:
        return {"Authorization": f'MediaBrowser Token="{api_key}"'}
    return {"X-Emby-Token": api_key}


def _json_value(
    url: str, *, api_key: str, jellyfin: bool = False, timeout: int = 10
) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "tesserae-emby-library-wall/0.4",
            **_auth_headers(api_key, jellyfin),
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _items(value: Any) -> list[dict[str, Any]]:
    raw = value.get("Items") if isinstance(value, dict) else value
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _fetch_users(
    base_url: str, api_key: str, *, jellyfin: bool = False
) -> list[dict[str, Any]]:
    url = _media_url(base_url, "/Users", jellyfin=jellyfin)
    return _items(_json_value(url, api_key=api_key, jellyfin=jellyfin))


def choices(name: str) -> list[dict[str, str]]:
    if name != "users":
        return []
    try:
        base_url, api_key, jellyfin = _media_settings(_runtime_settings())
        if not base_url or not api_key:
            return []
        users = _fetch_users(base_url, api_key, jellyfin=jellyfin)
    except Exception:
        return []
    return [
        {"value": _clean(user.get("Id")), "label": _clean(user.get("Name"))}
        for user in users
        if _clean(user.get("Id")) and _clean(user.get("Name"))
    ]


def _fetch_completed(
    base_url: str, api_key: str, user_id: str, *, jellyfin: bool = False
) -> list[dict[str, Any]]:
    url = _media_url(
        base_url,
        "/Items",
        jellyfin=jellyfin,
        user_id=user_id,
        Recursive="true",
        IncludeItemTypes="Movie,Episode",
        Filters="IsPlayed",
        SortBy="DatePlayed",
        SortOrder="Descending",
        EnableUserData="true",
        Fields=JELLYFIN_ITEM_FIELDS if jellyfin else ITEM_FIELDS,
        Limit=QUERY_LIMIT,
    )
    return _items(_json_value(url, api_key=api_key, jellyfin=jellyfin))


def _fetch_resumable(
    base_url: str, api_key: str, user_id: str, *, jellyfin: bool = False
) -> list[dict[str, Any]]:
    url = _media_url(
        base_url,
        "/UserItems/Resume" if jellyfin else "/Items",
        jellyfin=jellyfin,
        user_id=user_id,
        Recursive="" if jellyfin else "true",
        IncludeItemTypes="Movie,Episode",
        MediaTypes="Video" if jellyfin else "",
        Filters="" if jellyfin else "IsResumable",
        SortBy="" if jellyfin else "DatePlayed",
        SortOrder="" if jellyfin else "Descending",
        EnableUserData="true",
        Fields=JELLYFIN_ITEM_FIELDS if jellyfin else ITEM_FIELDS,
        Limit=QUERY_LIMIT,
    )
    return _items(_json_value(url, api_key=api_key, jellyfin=jellyfin))


def _fetch_next_up(
    base_url: str,
    api_key: str,
    user_id: str,
    completed: list[dict[str, Any]],
    limit: int,
    *,
    jellyfin: bool = False,
) -> list[dict[str, Any]]:
    """Find the first unplayed episode in each recently watched season.

    Some Emby installations return an empty global ``Shows/NextUp`` view even
    while a season still has unplayed episodes. Querying the season directly
    is both more reliable and matches this widget's season-level grouping.
    """
    selected: list[dict[str, Any]] = []
    seen_seasons: set[str] = set()
    probes = 0
    for item in completed:
        if _clean(item.get("Type")).casefold() != "episode":
            continue
        season_id = _clean(item.get("SeasonId"))
        if not season_id or season_id in seen_seasons:
            continue
        seen_seasons.add(season_id)
        probes += 1
        url = _media_url(
            base_url,
            "/Items",
            jellyfin=jellyfin,
            user_id=user_id,
            ParentId=season_id,
            Recursive="true",
            IncludeItemTypes="Episode",
            SortBy="IndexNumber",
            SortOrder="Ascending",
            EnableUserData="true",
            Fields=JELLYFIN_ITEM_FIELDS if jellyfin else ITEM_FIELDS,
            Limit=QUERY_LIMIT,
        )
        episodes = _items(_json_value(url, api_key=api_key, jellyfin=jellyfin))
        played = sum(1 for episode in episodes if _was_watched(episode))
        total = len(episodes)
        for completed_item in completed:
            if _clean(completed_item.get("SeasonId")) == season_id:
                completed_item["_SeasonPlayed"] = played
                completed_item["_SeasonTotal"] = total
        candidates = [episode for episode in episodes if not _was_watched(episode)]
        if candidates:
            candidate = dict(candidates[0])
            candidate["_SeasonPlayed"] = played
            candidate["_SeasonTotal"] = total
            selected.append(candidate)
            if len(selected) >= limit:
                break
        if probes >= MAX_SEASON_PROBES:
            break
    return selected


def _fetch_latest_media(
    base_url: str, api_key: str, user_id: str, *, jellyfin: bool = False
) -> list[dict[str, Any]]:
    url = _media_url(
        base_url,
        "/Items/Latest",
        jellyfin=jellyfin,
        user_id=user_id,
        IncludeItemTypes="Movie,Series",
        IsPlayed="false",
        GroupItems="false",
        EnableUserData="true",
        Fields=JELLYFIN_ITEM_FIELDS if jellyfin else ITEM_FIELDS,
        Limit=QUERY_LIMIT,
    )
    return _items(_json_value(url, api_key=api_key, jellyfin=jellyfin))


def _fetch_series_metadata(
    base_url: str,
    api_key: str,
    groups: list[list[dict[str, Any]]],
    *,
    jellyfin: bool = False,
) -> dict[str, dict[str, Any]]:
    parent_ids = sorted(
        {
            parent_id
            for group in groups
            for item in group
            if _clean(item.get("Type")).casefold() == "episode"
            for parent_id in (
                _clean(item.get("SeasonId")),
                _clean(item.get("SeriesId")),
            )
            if parent_id
        }
    )
    if not parent_ids:
        return {}
    url = _media_url(
        base_url,
        "/Items",
        jellyfin=jellyfin,
        Ids=",".join(parent_ids),
        Fields=JELLYFIN_ITEM_FIELDS if jellyfin else ITEM_FIELDS,
        Limit=len(parent_ids),
    )
    return {
        _clean(item.get("Id")): item
        for item in _items(_json_value(url, api_key=api_key, jellyfin=jellyfin))
        if _clean(item.get("Id"))
    }


def _apply_series_metadata(
    groups: list[list[dict[str, Any]]], metadata: dict[str, dict[str, Any]]
) -> None:
    inherited_fields = (
        "Genres",
        "Studios",
        "OfficialRating",
        "CommunityRating",
        "CriticRating",
        "ProductionYear",
    )
    for group in groups:
        for item in group:
            if _clean(item.get("Type")).casefold() != "episode":
                continue
            series = metadata.get(_clean(item.get("SeriesId")))
            if series:
                for field in inherited_fields:
                    value = series.get(field)
                    if value not in (None, "", [], {}):
                        item[field] = value

            season = metadata.get(_clean(item.get("SeasonId")))
            for candidate in (season, series):
                if not candidate:
                    continue
                tags = candidate.get("ImageTags")
                primary_tag = (
                    _clean(tags.get("Primary")) if isinstance(tags, dict) else ""
                )
                if not primary_tag:
                    continue
                try:
                    aspect_ratio = float(candidate.get("PrimaryImageAspectRatio") or 0)
                except (TypeError, ValueError):
                    aspect_ratio = 0
                if aspect_ratio >= 1:
                    continue
                item["_PosterId"] = _clean(candidate.get("Id"))
                item["_PosterTag"] = primary_tag
                break


def _fetch_activity_log(
    base_url: str, api_key: str, month_start: str
) -> list[dict[str, Any]]:
    url = _media_url(
        base_url,
        "/System/ActivityLog/Entries",
        MinDate=month_start,
        Limit=500,
    )
    return _items(_json_value(url, api_key=api_key))


def _format_index(value: Any) -> str:
    text = _clean(value)
    if not text:
        return ""
    try:
        number = float(text)
    except ValueError:
        return text
    return str(int(number)) if number.is_integer() else text


def _format_runtime(ticks: Any) -> str:
    try:
        seconds = int(ticks) / TICKS_PER_SECOND
    except (TypeError, ValueError):
        return ""
    minutes = int(round(seconds / 60))
    if minutes <= 0:
        return ""
    hours, mins = divmod(minutes, 60)
    if hours and mins:
        return f"{hours}h {mins}m"
    if hours:
        return f"{hours}h"
    return f"{mins}m"


def _format_rating(value: Any, *, percent: bool = False) -> str:
    if value in (None, "", "unknown", "unavailable"):
        return ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    if percent:
        return f"{int(round(number))}%"
    return f"{number:.1f}".rstrip("0").rstrip(".")


def _first_list_label(value: Any) -> str:
    if not isinstance(value, list):
        return ""
    for item in value:
        if isinstance(item, dict):
            label = _clean(item.get("Name") or item.get("name"))
        else:
            label = _clean(item)
        if label:
            return label
    return ""


def _episode_label(item: dict[str, Any]) -> str:
    if _clean(item.get("Type")).casefold() != "episode":
        return ""
    season = _format_index(item.get("ParentIndexNumber"))
    episode = _format_index(item.get("IndexNumber"))
    return " ".join(
        part
        for part in (f"S{season}" if season else "", f"E{episode}" if episode else "")
        if part
    )


def _user_data(item: dict[str, Any]) -> dict[str, Any]:
    value = item.get("UserData")
    return value if isinstance(value, dict) else {}


def _progress(item: dict[str, Any]) -> int:
    value = _user_data(item).get("PlayedPercentage")
    try:
        return max(0, min(100, int(round(float(value)))))
    except (TypeError, ValueError):
        return 0


def _was_watched(item: dict[str, Any]) -> bool:
    user_data = _user_data(item)
    try:
        if int(user_data.get("PlayCount") or 0) > 0:
            return True
    except (TypeError, ValueError):
        pass
    return user_data.get("Played") is True


def _poster_identity(item: dict[str, Any]) -> tuple[str, str]:
    item_type = _clean(item.get("Type")).casefold()
    if item_type == "episode":
        poster_id = _clean(item.get("_PosterId"))
        if poster_id:
            return poster_id, _clean(item.get("_PosterTag"))
        # Series artwork is the safest unenriched fallback: season records do
        # not always have a Primary image, while episode Primary images are
        # commonly landscape stills rather than portrait posters.
        poster_id = _clean(
            item.get("SeriesId") or item.get("SeasonId") or item.get("ParentId")
        )
        return poster_id or _clean(item.get("Id")), ""
    tags = item.get("ImageTags")
    primary_tag = _clean(tags.get("Primary")) if isinstance(tags, dict) else ""
    return _clean(item.get("Id")), primary_tag


def _dedupe_key(item: dict[str, Any]) -> str:
    if _clean(item.get("Type")).casefold() == "episode":
        season_id = _clean(item.get("SeasonId"))
        if season_id:
            return f"season:{season_id}"
        series_id = _clean(item.get("SeriesId"))
        season = _format_index(item.get("ParentIndexNumber"))
        if series_id and season:
            return f"season:{series_id}:s{season}"
        if series_id:
            return f"series:{series_id}"
    return f"item:{_clean(item.get('Id'))}"


def _completed_label(value: Any) -> str:
    text = _clean(value)
    if not text:
        return "WATCHED"
    date = text.split("T", 1)[0]
    parts = date.split("-")
    if len(parts) == 3:
        try:
            month = int(parts[1])
            day = int(parts[2])
            return f"{month}/{day}"
        except ValueError:
            pass
    return "WATCHED"


def _poster_url(item: dict[str, Any]) -> str:
    poster_id, tag = _poster_identity(item)
    if not poster_id:
        return ""
    encoded_id = urllib.parse.quote(poster_id, safe="")
    query = f"?tag={urllib.parse.quote(tag, safe='')}" if tag else ""
    return f"/plugins/{PLUGIN_ID}/image/{encoded_id}{query}"


def shape_item(item: dict[str, Any], *, queue_source: str = "") -> dict[str, Any]:
    item_type = _clean(item.get("Type"))
    episode_label = _episode_label(item)
    season_number = _format_index(item.get("ParentIndexNumber"))
    season_label = f"S{season_number}" if season_number else ""
    series_name = _clean(item.get("SeriesName"))
    raw_title = _clean(item.get("Name")) or "Untitled"
    title = (
        series_name if item_type.casefold() == "episode" and series_name else raw_title
    )
    year = _clean(item.get("ProductionYear"))
    genre = _first_list_label(item.get("Genres"))
    if not genre:
        genre = (
            "TV" if item_type.casefold() in {"episode", "series"} else item_type.upper()
        )
    official_rating = _clean(item.get("OfficialRating"))
    runtime = _format_runtime(item.get("RunTimeTicks"))
    studio = _first_list_label(item.get("Studios"))
    subtitle = " · ".join(
        part for part in (genre, year, official_rating, runtime) if part
    )
    ratings = []
    imdb = _format_rating(item.get("CommunityRating"))
    tomato = _format_rating(item.get("CriticRating"), percent=True)
    if imdb:
        ratings.append({"source": "imdb", "label": "IMDb", "value": imdb})
    if tomato:
        ratings.append({"source": "tomato", "label": "Tomato", "value": tomato})

    progress = _progress(item)
    try:
        season_played = max(0, int(item.get("_SeasonPlayed") or 0))
        season_total = max(0, int(item.get("_SeasonTotal") or 0))
    except (TypeError, ValueError):
        season_played = 0
        season_total = 0
    season_progress = (
        max(0, min(100, int(round(season_played / season_total * 100))))
        if season_total
        else 0
    )
    queue_label = QUEUE_LABELS.get(queue_source, "")
    if queue_source == "continue" and progress:
        queue_label = f"{queue_label} · {progress}%"
    user_data = _user_data(item)
    completed_at = _clean(user_data.get("LastPlayedDate") or item.get("DatePlayed"))

    return {
        "id": _clean(item.get("Id")),
        "title": title,
        "subtitle": subtitle,
        "genre": genre,
        "year": year,
        "official_rating": official_rating,
        "runtime": runtime,
        "studio": studio,
        "ratings": ratings,
        "imdb_rating": imdb,
        "tomato_rating": tomato,
        "item_type": item_type,
        "series_name": series_name,
        "episode_label": episode_label,
        "season_label": season_label,
        "season_played_episodes": season_played,
        "season_total_episodes": season_total,
        "season_progress": season_progress,
        "poster_url": _poster_url(item),
        "completed_at": completed_at,
        "completed_label": _completed_label(completed_at),
        "queue_source": queue_source,
        "queue_label": queue_label,
        "progress": progress,
        "was_watched": _was_watched(item),
    }


def select_recent(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    return [shape_item(item) for item in _select_unique(items, limit)]


def _select_unique(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        key = _dedupe_key(item)
        if not _clean(item.get("Id")) or key in seen:
            continue
        seen.add(key)
        selected.append(item)
        if len(selected) >= limit:
            break
    return selected


def _played_at(item: dict[str, Any]) -> str:
    """Return the best available playback timestamp for recent-first sorting."""
    return _clean(
        item.get("_QueueDate")
        or item.get("DatePlayed")
        or _user_data(item).get("LastPlayedDate")
    )


def prepare_next_up(
    next_up: list[dict[str, Any]], completed: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Order next episodes by the most recent completed episode in that season."""
    latest_by_season: dict[str, str] = {}
    for item in completed:
        key = _dedupe_key(item)
        if not key.startswith(("season:", "series:")):
            continue
        played_at = _played_at(item)
        if played_at > latest_by_season.get(key, ""):
            latest_by_season[key] = played_at

    prepared: list[dict[str, Any]] = []
    for item in next_up:
        shaped = dict(item)
        shaped["_QueueDate"] = latest_by_season.get(_dedupe_key(item), "")
        prepared.append(shaped)
    return sorted(prepared, key=_played_at, reverse=True)


def build_continue_watching(
    resumable: list[dict[str, Any]],
    latest_media: list[dict[str, Any]],
    limit: int,
    *,
    exclude_keys: set[str] | None = None,
) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    seen: set[str] = set(exclude_keys or ())

    def add(source: str, items: list[dict[str, Any]], target: int) -> None:
        if len(selected) >= target:
            return
        for item in items:
            if len(selected) >= target:
                return
            key = _dedupe_key(item)
            if not _clean(item.get("Id")) or key in seen:
                continue
            seen.add(key)
            selected.append(shape_item(item, queue_source=source))
            if len(selected) >= target:
                return

    # Split a full wall evenly between active playback and discovery,
    # then backfill either side if the other source has fewer items.
    continue_target = (limit + 1) // 2 if latest_media and limit > 1 else limit
    add("continue", resumable, continue_target)
    add("recently_added", latest_media, limit)
    add("continue", resumable, limit)
    return selected


def build_watched(
    resumable: list[dict[str, Any]],
    completed: list[dict[str, Any]],
    limit: int,
    *,
    continue_keys: set[str] | None = None,
) -> tuple[list[dict[str, Any]], set[str]]:
    """Merge completed media and active rewatches in recent playback order."""
    replaying = [
        item for item in resumable if _was_watched(item) and _progress(item) > 0
    ]
    continuing = continue_keys or set()
    completed_without_next = [
        item for item in completed if _dedupe_key(item) not in continuing
    ]
    # Python's sort is stable: putting replaying first lets its progress-bearing
    # representation win when the same item has an identical playback timestamp
    # in both Emby views, without giving every rewatch absolute priority.
    ordered = sorted(
        [*replaying, *completed_without_next], key=_played_at, reverse=True
    )
    selected = _select_unique(ordered, limit)
    return [shape_item(item) for item in selected], {
        _dedupe_key(item) for item in selected
    }


def _month_count(items: list[dict[str, Any]], field: str, month: str) -> int:
    seen: set[str] = set()
    for item in items:
        value = (
            _user_data(item).get(field) or item.get("DatePlayed")
            if field == "LastPlayedDate"
            else item.get(field)
        )
        if _clean(value).startswith(month):
            seen.add(_dedupe_key(item))
    return len(seen)


def _activity_completion_dates(
    activity_items: list[dict[str, Any]],
    user_name: str,
    eligible_ids: set[str],
) -> dict[str, str]:
    """Map each watched item to its latest core playback-stop event."""
    dates: dict[str, str] = {}
    user_prefix = f"{user_name} ".casefold()
    for event in activity_items:
        if _clean(event.get("Type")).casefold() != "playback.stop":
            continue
        if user_prefix and not _clean(event.get("Name")).casefold().startswith(
            user_prefix
        ):
            continue
        item_id = _clean(event.get("ItemId"))
        date = _clean(event.get("Date"))
        if item_id in eligible_ids and date and date > dates.get(item_id, ""):
            dates[item_id] = date
    return dates


def _resolve_user(
    base_url: str, api_key: str, configured_user_id: str, *, jellyfin: bool = False
) -> tuple[str, str]:
    users = _fetch_users(base_url, api_key, jellyfin=jellyfin)
    provider = "Jellyfin" if jellyfin else "Emby"
    if configured_user_id:
        for user in users:
            if _clean(user.get("Id")) == configured_user_id:
                return configured_user_id, _clean(user.get("Name")) or provider
        return ("", "") if jellyfin else (configured_user_id, provider)
    if len(users) == 1:
        return _clean(users[0].get("Id")), _clean(users[0].get("Name")) or provider
    return "", ""


def fetch(
    options: dict[str, Any], settings: dict[str, Any], *, ctx: dict[str, Any]
) -> dict[str, Any]:
    del ctx
    base_url, api_key, jellyfin = _media_settings(settings)
    provider = "Jellyfin" if jellyfin else "Emby"
    if not base_url or not api_key:
        return {
            "error": "Configure the Jellyfin or Emby URL and API key in plugin settings."
        }

    try:
        user_id, user_name = _resolve_user(
            base_url, api_key, _clean(options.get("user_id")), jellyfin=jellyfin
        )
    except Exception as err:
        return {"error": f"{provider} users unavailable: {err}"}
    if not user_id:
        return {"error": f"Select a {provider} user for the library wall."}

    recent_limit = _clamp_limit(options.get("recent_limit"))
    queue_limit = _clamp_limit(options.get("queue_limit"))
    recent_error = ""
    queue_errors: list[str] = []
    recent_keys: set[str] = set()
    completed_items: list[dict[str, Any]] = []
    resumable_items: list[dict[str, Any]] = []
    next_up_items: list[dict[str, Any]] = []
    latest_media: list[dict[str, Any]] = []
    activity_items: list[dict[str, Any]] = []

    try:
        completed_items = _fetch_completed(
            base_url, api_key, user_id, jellyfin=jellyfin
        )
    except Exception as err:
        recent_error = str(err)

    for label, loader in (
        ("Continue Watching", _fetch_resumable),
        ("Recently Added", _fetch_latest_media),
    ):
        try:
            loaded = loader(base_url, api_key, user_id, jellyfin=jellyfin)
            if loader is _fetch_resumable:
                resumable_items = loaded
            else:
                latest_media = loaded
        except Exception as err:
            queue_errors.append(f"{label}: {err}")

    try:
        next_up_items = _fetch_next_up(
            base_url, api_key, user_id, completed_items, queue_limit, jellyfin=jellyfin
        )
    except Exception as err:
        queue_errors.append(f"Next Up: {err}")

    metadata_groups = [completed_items, resumable_items, next_up_items, latest_media]
    try:
        _apply_series_metadata(
            metadata_groups,
            _fetch_series_metadata(
                base_url, api_key, metadata_groups, jellyfin=jellyfin
            ),
        )
    except Exception:
        # Parent enrichment is optional; preserve the episode's own metadata
        # when a server cannot return series records.
        pass

    month = datetime.now().strftime("%Y-%m")
    if not jellyfin:
        try:
            activity_items = _fetch_activity_log(
                base_url, api_key, f"{month}-01T00:00:00Z"
            )
        except Exception:
            pass
    completed_ids = {
        _clean(item.get("Id")) for item in completed_items if _clean(item.get("Id"))
    }
    eligible_ids = completed_ids | {
        _clean(item.get("Id"))
        for item in resumable_items
        if _clean(item.get("Id")) and _was_watched(item)
    }
    completion_dates = _activity_completion_dates(
        activity_items, user_name, eligible_ids
    )
    for item in [*completed_items, *resumable_items]:
        item_id = _clean(item.get("Id"))
        if item_id in completion_dates and not _clean(item.get("DatePlayed")):
            item["DatePlayed"] = completion_dates[item_id]

    next_up_items = prepare_next_up(next_up_items, completed_items)
    next_up_keys = {_dedupe_key(item) for item in next_up_items}
    recent, recent_keys = build_watched(
        resumable_items,
        completed_items,
        recent_limit,
        continue_keys=next_up_keys,
    )
    first_watch_resumable = [item for item in resumable_items if not _was_watched(item)]
    continue_items = _select_unique(
        sorted([*first_watch_resumable, *next_up_items], key=_played_at, reverse=True),
        QUERY_LIMIT,
    )
    queue = build_continue_watching(
        continue_items,
        latest_media,
        limit=queue_limit,
        exclude_keys=recent_keys,
    )
    return {
        "user_id": user_id,
        "user_name": user_name,
        "recently_completed": recent,
        "automatic_queue": queue,
        "recent_count": len(recent),
        "queue_count": len(queue),
        "month_label": datetime.now().strftime("%b").upper(),
        "monthly_watched_count": (
            sum(_played_at(item).startswith(month) for item in completed_items)
            if jellyfin
            else len(completion_dates)
        ),
        "monthly_added_count": _month_count(latest_media, "DateCreated", month),
        "recent_error": recent_error,
        "queue_error": "; ".join(queue_errors) if len(queue_errors) == 3 else "",
    }


def _fetch_poster_blob(item_id: str, tag: str) -> tuple[bytes, str] | None:
    base_url, api_key, jellyfin = _media_settings(_runtime_settings())
    if not base_url or not api_key:
        return None
    key = (base_url, item_id, tag)
    cached = _POSTER_CACHE.get(key)
    if cached is not None:
        return cached

    url = _media_url(
        base_url,
        f"/Items/{urllib.parse.quote(item_id, safe='')}/Images/Primary",
        jellyfin=jellyfin,
    )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "tesserae-emby-library-wall/0.4",
            **_auth_headers(api_key, jellyfin),
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        blob = resp.read(MAX_POSTER_BYTES + 1)
        content_type = resp.headers.get_content_type() or "image/jpeg"
    if len(blob) > MAX_POSTER_BYTES:
        return None
    result = (blob, content_type)
    if len(_POSTER_CACHE) >= 64:
        _POSTER_CACHE.pop(next(iter(_POSTER_CACHE)))
    _POSTER_CACHE[key] = result
    return result


def blueprint() -> Blueprint:
    bp = Blueprint("emby_library_wall_admin", __name__)

    @bp.get("/image/<item_id>")
    def image(item_id: str) -> Response:
        tag = _clean(request.args.get("tag"))
        try:
            poster = _fetch_poster_blob(item_id, tag)
        except Exception:
            abort(404)
        if poster is None:
            abort(404)
        blob, content_type = poster
        return Response(
            blob,
            content_type=content_type,
            headers={"Cache-Control": "public, max-age=86400"},
        )

    return bp
