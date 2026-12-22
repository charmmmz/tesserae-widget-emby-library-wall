function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, function (char) {
    return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[char];
  });
}

function ratingBadge(rating) {
  var source = String((rating && rating.source) || "").replace(/[^a-z0-9_-]/gi, "");
  var icon = source === "tomato" ? "rotten-tomatoes-brand.svg" : "imdb-brand.svg";
  var sourceClass = source ? " rating-" + source : "";
  return '<span class="poster-rating' + sourceClass + '"><img src="/plugins/emby_library_wall/static/' + icon + '" alt=""><b>' + esc((rating && rating.value) || "") + "</b></span>";
}

function items(value) {
  return Array.isArray(value) ? value.filter(function (item) { return item && typeof item === "object"; }) : [];
}

function fragment(ctx) {
  return String((ctx && (ctx.fragment || (ctx.cell && ctx.cell.fragment))) || "full");
}

var STUDIO_SAMPLE = {
  user_name: "DEMO USER",
  month_label: "JUL",
  monthly_watched_count: 12,
  monthly_added_count: 8,
  recently_completed: [
    {title: "The Drama", subtitle: "Drama · 2026 · PG-13 · 2h 8m", studio: "North Star Pictures", ratings: [{source: "imdb", value: "8.4"}, {source: "tomato", value: "94%"}], poster_url: "/plugins/emby_library_wall/static/sample-poster.svg", completed_label: "7/18", progress: 0},
    {title: "Severance", poster_url: "", completed_label: "7/17", progress: 63, was_watched: true},
    {title: "Sinners", poster_url: "", completed_label: "7/15", progress: 0}
  ],
  automatic_queue: [
    {title: "Andor", poster_url: "", queue_source: "continue", queue_label: "CONTINUE · 42%", progress: 42},
    {title: "Mickey 17", poster_url: "", queue_source: "recently_added", queue_label: "RECENTLY ADDED", progress: 0},
    {title: "Companion", poster_url: "", queue_source: "recently_added", queue_label: "RECENTLY ADDED", progress: 0}
  ]
};

function renderData(ctx) {
  return ctx && ctx.cell && ctx.cell.options && ctx.cell.options._studio_sample === true
    ? STUDIO_SAMPLE : ((ctx && ctx.data) || {});
}

function fallback(item) {
  var title = String(item.title || "MEDIA").split(/\s+/).slice(0, 3).join(" ");
  return '<div class="poster-fallback"><i class="ph-bold ph-film-strip"></i><strong>' + esc(title) + "</strong></div>";
}

function armPosterFallbacks(shadow) {
  Array.prototype.forEach.call(shadow.querySelectorAll("img[data-poster]"), function (image) {
    var replaceBrokenPoster = function () {
      var holder = image.parentElement;
      var template = holder && holder.querySelector("template[data-poster-fallback]");
      if (holder && template) holder.innerHTML = template.innerHTML;
    };
    image.addEventListener("error", replaceBrokenPoster, {once: true});
    if (image.complete && image.naturalWidth === 0) replaceBrokenPoster();
  });
}

function card(item, kind, showTitles) {
  var watched = kind === "watched";
  var playbackProgress = Math.max(0, Math.min(100, Number(item.progress || 0)));
  var seasonPlayed = Math.max(0, Number(item.season_played_episodes || 0));
  var seasonTotal = Math.max(0, Number(item.season_total_episodes || 0));
  var hasSeasonProgress = seasonTotal > 0;
  var progress = hasSeasonProgress
    ? Math.max(0, Math.min(100, Number(item.season_progress || 0)))
    : playbackProgress;
  var added = item.queue_source === "recently_added";
  if (watched && !hasSeasonProgress && progress <= 0) progress = 100;
  if (added) progress = 0;
  var state = watched ? "watched" : (added ? "added" : "continue");
  var title = String(item.title || "Untitled");
  var poster = String(item.poster_url || "").trim();
  var ratings = items(item.ratings);
  var studio = String(item.studio || "").trim();
  var art = poster
    ? '<img data-poster src="' + esc(poster) + '" alt="' + esc(title) + '"><template data-poster-fallback>' + fallback(item) + "</template>"
    : fallback(item);
  var copy = showTitles
    ? '<div class="poster-copy"><strong>' + esc(title) + '</strong>' + (ratings.length ? '<div class="poster-ratings">' + ratings.map(ratingBadge).join("") + "</div>" : '<div class="poster-ratings is-empty"></div>') + '<span class="poster-meta">' + esc(item.subtitle || "") + '</span>' + (studio ? '<span class="poster-studio">' + esc(studio) + "</span>" : '<span class="poster-studio is-empty"></span>') + "</div>"
    : "";
  var bar = '<span class="progress progress-' + state + " " + (progress > 0 ? "" : "is-empty") + '"><i style="width:' + progress + '%"></i></span>';
  return [
    '<article class="poster-card ', watched ? "is-watched" : "is-continue", '">',
      '<div class="poster-art">', art, "</div>",
      bar, copy,
    "</article>"
  ].join("");
}

function section(kind, title, list, error, showTitles) {
  var watched = kind === "watched";
  var icon = watched ? "ph-check-circle" : "ph-play-circle";
  var empty = watched ? "NO WATCHED TITLES" : "NOTHING TO CONTINUE";
  var body = list.length
    ? list.map(function (item) { return card(item, kind, showTitles); }).join("")
    : '<div class="section-empty"><i class="ph-bold ' + (error ? "ph-warning-circle" : icon) + '"></i><strong>' + esc(error || empty) + "</strong></div>";
  return [
    '<section class="media-section ', kind, '">',
      '<header><span><i class="ph-bold ', icon, '"></i>', esc(title), "</span></header>",
      '<div class="poster-grid">', body, "</div>",
    "</section>"
  ].join("");
}

var CSS = [
  ":host{display:block;width:100%;height:100%;container-type:size}*{box-sizing:border-box}",
  ".library-wall{--section-accent:#1b1a16;width:100%;height:100%;overflow:hidden;color:var(--text-primary,#171717);background:var(--surface,#f7f2e8);font-family:var(--font-family,system-ui,sans-serif);display:flex;flex-direction:column}",
  ".wall-head{--header-accent:var(--section-accent);flex:0 0 42px;height:42px;padding:0 14px 0 10px;display:flex;align-items:center;justify-content:space-between;gap:16px;color:var(--text-primary,#191815);background:var(--surface,#f7f2e8);border-left:6px solid var(--header-accent);border-bottom:2px solid color-mix(in oklab,var(--header-accent) 34%,var(--edge-soft,#c9c1b4));text-transform:uppercase;line-height:1;font-weight:900}",
  ".wall-title{min-width:0;display:flex;align-items:center;gap:8px;white-space:nowrap}.wall-title i{width:28px;height:28px;display:grid;place-items:center;background:color-mix(in oklab,var(--header-accent) 14%,var(--surface,#f7f2e8));color:var(--header-accent);font-size:17px}.wall-title b{font-size:20px;letter-spacing:.075em}.wall-title em{color:var(--text-muted,#6e675d);font-size:15px;font-style:normal;letter-spacing:.055em}.wall-head small{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--text-muted,#6e675d);font-size:12px;font-weight:800;letter-spacing:.07em}",
  ".sections{flex:1;min-height:0;padding:clamp(8px,1.5cqh,13px);display:grid;gap:clamp(14px,2cqw,26px)}",
  ".media-section{min-width:0;min-height:0;display:flex;flex-direction:column;gap:clamp(7px,1.4cqh,11px)}.media-section+.media-section{border-left:2px solid color-mix(in oklab,var(--section-accent) 46%,var(--edge-soft,#c9c1b4));padding-left:clamp(14px,2cqw,26px)}",
  ".media-section header{flex:0 0 auto;min-height:clamp(26px,6cqh,34px);padding-bottom:3px;display:flex;align-items:center;color:color-mix(in oklab,var(--section-accent) 82%,var(--text-primary,#171717));border-bottom:1px solid color-mix(in oklab,var(--section-accent) 30%,var(--surface,#f7f2e8));font-size:clamp(14px,1.9cqh,21px);font-weight:900;letter-spacing:.07em}.media-section header span{display:flex;align-items:center;gap:7px;white-space:nowrap}.watched header i{color:#17984f}.continue header i{color:#d7a900}",
  ".poster-grid{flex:1;min-height:0;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));grid-template-rows:repeat(2,minmax(0,1fr));gap:clamp(8px,1.4cqh,14px) clamp(8px,1cqw,13px)}",
  ".poster-card{width:min(100%,160px);height:100%;min-width:0;min-height:0;justify-self:center;display:grid;grid-template-rows:minmax(0,1fr) 3px auto;align-items:stretch;overflow:hidden}",
  ".poster-art{position:relative;min-width:0;min-height:0;width:100%;overflow:hidden;background:var(--surface-sunken,#e7e0d4);box-shadow:0 9px 16px -13px rgba(20,20,20,.82)}.poster-art img{display:block;width:100%;height:100%;object-fit:contain;object-position:center}",
  ".poster-fallback{width:100%;height:100%;padding:12%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8%;color:#fff;background:linear-gradient(145deg,#304f75,#782d42);text-align:center}.poster-fallback i{font-size:clamp(22px,7cqh,46px);opacity:.8}.poster-fallback strong{max-width:100%;font-size:clamp(8px,1.2cqh,13px);line-height:1.05;text-transform:uppercase}",
  ".progress{display:block;width:100%;height:3px;background:rgba(20,20,20,.12)}.progress i{display:block;height:100%}.progress-watched i{background:#148849}.progress-continue i{background:#d7a900}.progress-added i{background:#d7a900}.progress.is-empty{background:transparent}",
  ".poster-copy{width:100%;min-width:0;display:flex;flex-direction:column;gap:1px;line-height:1}.poster-copy strong,.poster-meta,.poster-studio{overflow:hidden;white-space:nowrap;text-overflow:ellipsis}.poster-copy strong{font-size:clamp(8px,1.2cqh,13px)}.poster-meta,.poster-studio{color:var(--text-secondary,#555);font-size:clamp(7px,1cqh,10px);font-weight:700;text-transform:uppercase}.poster-ratings{min-height:16px;display:flex;align-items:center;gap:8px}.poster-ratings.is-empty{visibility:hidden}.poster-rating{display:inline-flex;align-items:center;gap:3px;color:var(--text-primary,#171717);font-size:10px;font-weight:900;line-height:1}.poster-rating img{display:block;width:auto;height:11px}.poster-rating.rating-imdb img{height:14px}.poster-studio.is-empty{visibility:hidden}",
  ".section-empty{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;color:var(--text-muted,#777);text-align:center}.section-empty i{font-size:clamp(32px,8cqh,62px)}.section-empty strong{font-size:clamp(12px,1.8cqh,19px);letter-spacing:.06em}",
  ".library-error{width:100%;height:100%;padding:8%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;color:var(--text-primary,#222);background:var(--surface,#f7f2e8);font-family:var(--font-family,system-ui,sans-serif);text-align:center}.library-error i{color:#d7262e;font-size:clamp(42px,12cqh,96px)}.library-error strong{font-size:clamp(20px,4cqh,38px);letter-spacing:.1em}",
  ".library-wall[data-layout=\"focus\"] .sections{grid-template-columns:1fr!important;grid-template-rows:repeat(2,minmax(0,1fr));gap:clamp(14px,1.8cqh,22px)}",
  ".library-wall[data-layout=\"focus\"] .media-section+.media-section{border-left:0;padding-left:0;border-top:2px solid color-mix(in oklab,var(--section-accent) 46%,var(--edge-soft,#c9c1b4));padding-top:clamp(12px,1.5cqh,18px)}",
  ".library-wall[data-layout=\"focus\"] .poster-grid{grid-template-columns:repeat(3,minmax(0,1fr));grid-template-rows:1fr;align-items:center;gap:clamp(18px,3cqw,38px)}",
  ".library-wall[data-layout=\"focus\"] .poster-card{width:min(100%,300px);height:auto;justify-self:center;grid-template-rows:auto 4px auto}",
  ".library-wall[data-layout=\"focus\"] .poster-art{width:100%;aspect-ratio:2/3}",
  ".library-wall[data-layout=\"focus\"] .poster-copy{gap:3px}.library-wall[data-layout=\"focus\"] .poster-copy strong{font-size:clamp(15px,1.7cqh,20px)}.library-wall[data-layout=\"focus\"] .poster-meta{font-size:12px}.library-wall[data-layout=\"focus\"] .poster-ratings{min-height:24px;gap:16px}.library-wall[data-layout=\"focus\"] .poster-rating{gap:6px;font-size:16px}.library-wall[data-layout=\"focus\"] .poster-rating img{height:18px}.library-wall[data-layout=\"focus\"] .poster-rating.rating-imdb img{height:22px}.library-wall[data-layout=\"focus\"] .poster-studio{font-size:11px;color:var(--text-muted,#6e675d)}",
  '.library-wall[data-fragment="compact"] .sections{padding:clamp(8px,1.5cqh,13px)}.library-wall[data-fragment="recent"] .wall-head,.library-wall[data-fragment="queue"] .wall-head{display:none}'
].join("");

export default function render(shadow, ctx) {
  var data = renderData(ctx);
  var options = (ctx && ctx.cell && ctx.cell.options) || {};
  var frag = fragment(ctx);
  var layout = options.layout === "focus" ? "focus" : "standard";
  var showTitles = options.show_titles !== false;
  var watched = items(data.recently_completed);
  var queue = items(data.automatic_queue);
  var css = '<link rel="stylesheet" href="/static/style/spectra-widgets.css">';
  if (data.error) {
    shadow.innerHTML = css + "<style>" + CSS + '</style><div class="library-error"><i class="ph-bold ph-warning-circle"></i><strong>Jellyfin / Emby, Library Wall</strong><span>' + esc(data.error) + "</span></div>";
    return;
  }
  var showWatched = frag !== "queue";
  var showQueue = frag !== "recent";
  var columns = Number(showWatched) + Number(showQueue);
  var month = esc(data.month_label || "");
  var stats = month + (month ? " · " : "") + Number(data.monthly_watched_count || 0) + " WATCHED · " + Number(data.monthly_added_count || 0) + " ADDED";
  shadow.innerHTML = [
    css, "<style>", CSS, ".sections{grid-template-columns:repeat(", columns, ",minmax(0,1fr))}</style>",
    '<div class="library-wall" data-widget="emby_library_wall" data-fragment="', esc(frag), '" data-layout="', layout, '">',
      '<div class="wall-head"><span class="wall-title"><i class="ph-bold ph-film-strip"></i><b>MEDIA</b><em>/ LIBRARY</em></span><small>', stats, "</small></div>",
      '<div class="sections">',
        showWatched ? section("watched", "RECENTLY WATCHED", watched, data.recent_error, showTitles) : "",
        showQueue ? section("continue", "UP NEXT", queue, data.queue_error, showTitles) : "",
      "</div>",
    "</div>"
  ].join("");
  armPosterFallbacks(shadow);
}
