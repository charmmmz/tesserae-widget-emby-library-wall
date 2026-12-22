# Jellyfin / Emby, Library Wall

A colour poster-wall widget for Tesserae that separates recently watched or
replayed media from first-time continue watching and recently added titles.
It supports full, compact, watched-only, and queue-only fragments, including
season-aware episode grouping, progress, ratings, and monthly activity totals.

![Jellyfin / Emby, Library Wall](screenshots/lg.png)

## Requirements

- Tesserae 1.x.
- A Jellyfin or Emby server reachable from Tesserae.
- An API key with read access to users, library metadata, and Primary images.

Enter the base URL and API key for your media server in the widget settings.
When you enter a Jellyfin base URL, the widget uses the Jellyfin API key.
Select the media server user in the widget options. If you switch servers,
select the user again to save the new server's account ID.

## Privacy and network access

The widget contacts the media server you configure. Tesserae stores the API key
as a plugin secret and sends it in request headers. The browser loads posters
from Tesserae's in-memory cache.

Displayed media titles, progress, ratings, and watch activity come from the
selected user's library. Jellyfin's monthly watched count uses the last playback
dates of recently watched titles.

## Installation

Install **Jellyfin / Emby, Library Wall** from Tesserae's Community Widgets catalog, or
place this repository's release files in `plugins/emby_library_wall` and
restart Tesserae. Existing dashboards keep the same `emby_library_wall` ID.

## License and trademarks

Code is licensed under AGPL-3.0-or-later. See [LICENSE](LICENSE). Jellyfin, Emby, IMDb,
and Rotten Tomatoes names and marks belong to their respective owners. This
project is not affiliated with or endorsed by Jellyfin, Emby, IMDb, Rotten Tomatoes, or
Tesserae.
