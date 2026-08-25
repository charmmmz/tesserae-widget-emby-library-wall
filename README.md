# Emby, Library Wall

A colour poster-wall widget for Tesserae that separates recently watched or
replayed media from first-time continue watching and recently added titles.
It supports full, compact, watched-only, and queue-only fragments, including
season-aware episode grouping, progress, ratings, and monthly activity totals.

![Emby Library Wall widget](screenshots/lg.png)

## Requirements

- Tesserae 1.x.
- An Emby server reachable from Tesserae.
- An Emby API key with read access to users, library metadata, activity logs,
  and Primary images.

Configure the Emby base URL and API key under this widget's plugin settings,
then select the Emby user in the widget options.

## Privacy and network access

The server-side widget contacts only the Emby base URL configured by the
operator. It reads the `emby_base_url` and secret `emby_api_key` settings from
its own plugin namespace. The API key is sent to Emby in the `X-Emby-Token`
header and is never included in browser-facing poster URLs. Poster bytes are
held in a bounded in-memory cache and are not written to the filesystem.

Displayed media titles, progress, ratings, and watch activity come from the
selected Emby user's library. No data is sent to a third-party analytics or
metadata service.

## Installation

Install **Emby, Library Wall** from Tesserae's Community Widgets catalog, or
place this repository's release files in `plugins/emby_library_wall` and
restart Tesserae.

## License and trademarks

Code is licensed under AGPL-3.0-or-later; see [LICENSE](LICENSE). Emby, IMDb,
and Rotten Tomatoes names and marks belong to their respective owners. This
project is not affiliated with or endorsed by Emby, IMDb, Rotten Tomatoes, or
Tesserae.
