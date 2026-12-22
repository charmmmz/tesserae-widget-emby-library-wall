# Changelog

All notable changes to this widget are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [0.4.0] - 2026-12-22

### Added

- Show Jellyfin watch history, resume progress, upcoming episodes, and artwork for the selected user. Existing Emby settings remain supported.

### Changed

- The widget is now **Jellyfin / Emby, Library Wall**. Existing dashboards keep
  their widget ID and settings.

### Fixed

- Connection errors now show the full widget name and use the same layout and
  colours as the rest of the widget.

## [0.3.13] - 2026-08-26

### Added

- Initial standalone Community Widgets release with full, compact, watched,
  and queue fragments.
- A self-contained sample poster for Studio and catalog previews.

### Changed

- Emby credentials are read only from this widget's secret settings; the
  standalone package no longer depends on the Emby Poster widget.
- Emby API keys are sent in the `X-Emby-Token` header instead of JSON request
  URLs.

### Fixed

- Episode cards now use portrait season artwork when available and fall back to
  the series poster when the season has no Primary image.
- Failed poster requests now show the designed media placeholder instead of a
  browser broken-image icon.

[Unreleased]: https://github.com/charmmmz/tesserae-widget-emby-library-wall/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/charmmmz/tesserae-widget-emby-library-wall/compare/v0.3.13...v0.4.0
[0.3.13]: https://github.com/charmmmz/tesserae-widget-emby-library-wall/releases/tag/v0.3.13
