"""The daily player ratings leaderboard in the Shiny dashboard."""
import asyncio
import base64
import binascii
import csv
import gzip
import html
import json
from collections import Counter
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from urllib.request import Request, urlopen

import pandas as pd
from shiny import reactive, render, ui

from ratings.daily.efficiency import EFFICIENCY_METHOD, GAME_AVERAGE_KEYS, PROFILE_KEYS, STAT_SPECS
from ratings.projections.player_projections import (
    STAT_HEADERS, format_projection, projection_values, projections_for_season,
)
from ratings.projections.projection_keys import name_key

from ratings.projections.validate import validate as validate_forecast

PROJECTIONS_URL = (
    "https://raw.githubusercontent.com/realmabg/ncaa-player-dashboard/"
    "main/ratings/projections/player_projections.json"
)
CSV_URL = (
    "https://raw.githubusercontent.com/realmabg/ncaa-player-dashboard/"
    "ratings-data/player-ratings.csv"
)
IDENTITY_COLUMNS = (("player_name", "Player"), ("team", "Team"))
GAME_AVERAGE_COLUMNS = dict(zip(GAME_AVERAGE_KEYS, ("PPG", "RPG", "APG"), strict=True))
GAME_AVERAGE_DEFINITIONS = {
    "ppg": "Points per game played in accepted Division I box scores",
    "rpg": "Rebounds per game played in accepted Division I box scores",
    "apg": "Assists per game played in accepted Division I box scores",
}
RATING_COLUMNS = (
    ("epm", "EPM"),
    ("rapm", "RAPM"),
    ("bpm", "BPM"),
)
PLAYER_COLUMNS = IDENTITY_COLUMNS + RATING_COLUMNS
RATING_BOUNDARIES = {"epm", "bpm"}
RATING_DEFINITIONS = {
    "bpm": (
        "BPM (box plus-minus)",
        "Estimating plus-minus through a player's box score stats, does not use actual plus-minus as an input. "
        "Flaw: does not see non box score impact, such as off ball defense, etc.",
    ),
    "rapm": (
        "RAPM (Regularized adjusted plus-minus)",
        "Plus minus accounting for the teammates and opponents when the player is in a game, "
        "uses only plus-minus as input. Flaw: if two teammates play together a lot, will spread the impact evenly",
    ),
    "epm": (
        "EPM (Estimated Plus-Minus)",
        "Combines BPM with the RAPM model to estimate a player's impact from box-score stats "
        "and on-court plus-minus while accounting for teammates and opponents.",
    ),
}
RATINGS_WATCHLIST_PREFIX = "ratings-"
LOWER_IS_BETTER = {"tov", "personal_tov", "foul"}
SAMPLE_COLUMNS = ("bpm_minutes", "rapm_possessions")
GAMES_DEFINITION = "Tracked Division I games for the team, including games the player did not play."
BOARD_LENGTHS = {"100": "100", "250": "250", "500": "500", "0": "All"}
COVERAGE_COLUMNS = {
    "season", "through_date", "bpm_through_date", "rapm_through_date", "expected_games",
    "bpm_games_included", "rapm_games_included", "rapm_excluded_possessions",
}
DEFAULT_BPM_MINUTES = 25
DEFAULT_RAPM_POSSESSIONS = 25


def ratings_filter(control):
    return ui.div({"class": "triton-filter-field"}, control)


def ratings_tab_ui(*, selected=False):
    return ui.div(
        {"id": "ratings-tab", "class": "tab-panel active" if selected else "tab-panel"},
        ui.include_js(str(Path(__file__).with_name("tooltips.js")), method="inline"),
        ui.div(
            {"class": "triton-shell"},
            ui.div(
                {"class": "triton-header-card"},
                ui.div("Player Ratings", class_="triton-title"),
                ui.div(ui.output_ui("ratings_status"), class_="triton-lede"),
                ui.div(
                    {"class": "triton-filter-row"},
                    ratings_filter(ui.input_text("ratings_search", "Search player",
                                                 placeholder="Search a player...")),
                    ratings_filter(ui.input_selectize(
                        "ratings_conference", "Conference", choices=[], remove_button=True,
                        options={"placeholder": "Search conferences…"},
                    )),
                    ratings_filter(ui.input_selectize(
                        "ratings_team", "Team", choices=[], remove_button=True,
                        options={"placeholder": "Search teams…"},
                    )),
                    ratings_filter(ui.input_select("ratings_limit", "Board length",
                                                   choices=BOARD_LENGTHS, selected="100")),
                    ratings_filter(ui.input_checkbox("ratings_watchlist_only", "Watchlist only")),
                ),
                ui.div(
                    {"class": "triton-filter-row triton-filter-row--second"},
                    ratings_filter(ui.input_numeric("ratings_bpm_min", "Min. minutes played",
                                                     DEFAULT_BPM_MINUTES, min=0, step="any")),
                    ratings_filter(ui.input_numeric("ratings_bpm_max", "Max. minutes played",
                                                     None, min=0, step="any")),
                    ratings_filter(ui.input_numeric("ratings_rapm_min", "Min. RAPM possessions",
                                                     DEFAULT_RAPM_POSSESSIONS, min=0, step=1)),
                    ui.div("Minutes are season totals from BPM box scores. Leave the maximum blank for no cap.",
                           class_="triton-results-note"),
                ),
            ),
            ui.div(
                {"class": "triton-results-head"},
                ui.output_text("ratings_results_count"),
                ui.download_link("ratings_csv", "Download CSV",
                     class_="triton-results-note ratings-csv-link"),
            ),
            ui.div({"class": "triton-table-card", "role": "region", "tabindex": "0",
                    "aria-label": "Ratings leaderboard"}, ui.output_ui("ratings_table")),
        ),
    )


async def fetch_feed(url):
    try:
        return await asyncio.wait_for(fetch_bytes(url, {}), timeout=10)
    except (OSError, asyncio.TimeoutError):
        ref, path = url.split("/ncaa-player-dashboard/", 1)[1].split("/", 1)
        api = f"https://api.github.com/repos/realmabg/ncaa-player-dashboard/contents/{path}?ref={ref}"
        return await fetch_bytes(api, {"Accept": "application/vnd.github.raw+json"})


async def fetch_bytes(url, headers):
    try:
        from pyodide.http import pyfetch
    except ModuleNotFoundError:
        def fetch():
            with urlopen(Request(url, headers={"Cache-Control": "no-cache", **headers}), timeout=15) as response:
                return response.read()

        return await asyncio.to_thread(fetch)

    response = await pyfetch(url, cache="no-cache", headers=headers)
    if not response.ok:
        raise OSError(f"Dashboard feed returned HTTP {response.status}")
    return await response.bytes()


def read_ratings(raw):
    frame = pd.read_csv(BytesIO(raw), keep_default_na=False, na_values=[""])
    required = ({key for key, _ in PLAYER_COLUMNS} - {"epm"}) | set(SAMPLE_COLUMNS) | COVERAGE_COLUMNS
    if frame.empty or not required.issubset(frame.columns):
        raise ValueError("Ratings CSV is empty or has missing columns")
    for column in ("bpm", "rapm", "bpm_minutes", "rapm_possessions"):
        frame[column] = pd.to_numeric(frame[column])
    if "team_games" in frame:
        frame["games"] = pd.to_numeric(frame["team_games"])
    for column in (*GAME_AVERAGE_COLUMNS, *PROFILE_KEYS):
        frame[column] = pd.to_numeric(frame[column], errors="coerce") if column in frame else float("nan")
    if "epm" in frame:
        frame["epm"] = pd.to_numeric(frame["epm"], errors="coerce")
        if not frame["epm"].notna().any():
            frame = frame.drop(columns="epm")
    # The 2026–27 Torvik conference list is keyed by the NCAA team names used in the CSV.
    conference_path = Path(__file__).with_name("ratings_conferences.json")
    by_season = json.loads(conference_path.read_text(encoding="utf-8"))
    conferences = by_season.get(str(int(frame.iloc[0]["season"])), {})
    frame["conference"] = frame["team"].map(conferences)
    return frame


def bundled_ratings():
    return gzip.decompress(Path(__file__).with_name("player-ratings.csv.gz").read_bytes())


def checked_snapshot(raw, previous=None):
    frame = read_ratings(raw)
    if any(frame[key].isna().all() for key in PROFILE_KEYS) or not daily_efficiency(frame):
        raise ValueError("Ratings feed lacks profile statistics")
    meta = frame.iloc[0]
    through = pd.Timestamp(meta["through_date"])
    if pd.isna(through) or int(meta["season"]) != 2027 or frame["through_date"].nunique() != 1:
        raise ValueError("Unexpected ratings season or coverage date")
    if previous is not None:
        if through < pd.Timestamp(previous.iloc[0]["through_date"]) or len(frame) < .9 * len(previous):
            raise ValueError("Ignoring an older or incomplete ratings feed")
    return frame


def ratings_tab_server(input, session, *, watchlist, roster, team_key, open_profile):
    initial = bundled_ratings()
    snapshot = reactive.Value(checked_snapshot(initial))
    csv_bytes = reactive.Value(initial)
    sort = reactive.Value(("epm", False))

    @render.download(filename="player-ratings.csv", media_type="text/csv")
    def ratings_csv():
        yield csv_bytes.get()

    @reactive.extended_task
    async def download_ratings(previous):
        raw = await asyncio.wait_for(fetch_feed(CSV_URL), timeout=20)
        return raw, checked_snapshot(raw, previous)

    forecasts = reactive.Value(projections_for_season(2027))

    @reactive.extended_task
    async def download_forecast():
        raw = await asyncio.wait_for(fetch_feed(PROJECTIONS_URL), timeout=25)
        candidate = json.loads(raw)
        validate_forecast(candidate)
        return candidate

    @reactive.effect
    def apply_forecast():
        if download_forecast.status() == "success":
            candidate = download_forecast.result()
            with reactive.isolate():
                current = forecasts.get()
                if not current or candidate["updated_through"] > current["updated_through"]:
                    forecasts.set(candidate)

    @reactive.effect
    def preload_ratings():
        download_forecast()
        with reactive.isolate():
            download_ratings(snapshot.get())

    @reactive.effect
    @reactive.event(input.ratings_sort_click)
    def update_sort():
        column = input.ratings_sort_click()
        frame = stats_board()
        if frame is None or column not in frame:
            return
        if (column not in dict(PLAYER_COLUMNS) and column != "games"
                and column not in GAME_AVERAGE_COLUMNS and column not in skill_columns(frame)):
            return
        current, ascending = sort.get()
        sort.set((column, not ascending if column == current else column in {"player_name", "team"}))

    @reactive.effect
    @reactive.event(input.active_tab)
    def retry_ratings():
        if input.active_tab() == "ratings" and download_ratings.status() == "error":
            download_ratings(snapshot.get())

    @reactive.effect
    def apply_ratings():
        if download_ratings.status() != "success":
            return
        raw, frame = download_ratings.result()
        if raw != csv_bytes.get():
            csv_bytes.set(raw)
            snapshot.set(frame)

    @reactive.effect
    def update_choices():
        frame = snapshot.get()
        teams = sorted(frame["team"].dropna().unique())
        conferences = sorted(frame["conference"].dropna().unique())
        with reactive.isolate():
            team = input.ratings_team()
            conference = input.ratings_conference()
        ui.update_selectize("ratings_team", choices=teams,
                            selected=team if team in teams else [], session=session)
        ui.update_selectize("ratings_conference", choices=conferences,
                            selected=conference if conference in conferences else [], session=session)

    @render.ui
    def ratings_last_updated():
        current = snapshot.get()
        meta = current.iloc[0]
        timestamp = pd.to_datetime(meta.get("calculated_at"), utc=True, errors="coerce")
        through = meta.get("efficiency_through_date") if daily_efficiency(current) else None
        efficiency = f" · Efficiency through {through}" if through else " · Daily efficiency unavailable"
        if pd.notna(timestamp):
            local = timestamp.tz_convert("America/Los_Angeles")
            return ui.TagList(
                "Ratings and efficiency last updated ",
                ui.tags.time(local.strftime("%b %d, %Y, %I:%M %p PT"), datetime=timestamp.isoformat()),
                efficiency,
            )
        return f"Ratings games through {meta['through_date']}{efficiency}"

    @render.ui
    def ratings_status():
        current = snapshot.get()
        status = download_ratings.status()
        source = ""
        if status == "error":
            source = " · Showing saved ratings. Select Ratings to retry the live update."
        elif status != "success":
            source = " · Checking for newer ratings…"
        meta = current.iloc[0]
        season = int(meta["season"])
        projections = forecasts.get() if season == 2027 else projections_for_season(season)
        date = projections.get("updated_through") if projections else None
        note = f" · Projections through {date}" if date else ""
        return ui.p(f"{season - 1}–{str(season)[-2:]} season · Games through {meta['through_date']}{note}{source}")

    @reactive.calc
    def stats_board():
        frame = snapshot.get()
        if frame is None:
            return None
        board = with_stat_percentiles(frame, forecasts.get())
        season = int(frame["season"].iloc[0])
        projections = forecasts.get() if season == 2027 else projections_for_season(season)
        crosswalk = projections["names"] if projections else {}
        identities = list(frame[["player_name", "team"]].fillna("").itertuples(index=False, name=None))
        return board.assign(
            profile_id=linked_profile_ids(identities, season, roster, team_key, crosswalk),
            ratings_id=[ratings_watchlist_id(player, team) if player and team else None
                        for player, team in identities],
        )

    @reactive.effect
    @reactive.event(input.ratings_open_profile)
    def open_ratings_profile():
        player_id = input.ratings_open_profile()
        frame = stats_board()
        if frame is None or not isinstance(player_id, str) or not player_id:
            return
        matches = frame.loc[frame["ratings_id"].eq(player_id)]
        if len(matches) != 1:
            return
        player = matches.iloc[0]
        if player["profile_id"]:
            open_profile(player["profile_id"])
            return
        detail = ratings_detail(frame, player)
        ui.modal_show(ui.modal(
            ui.div(ui.p(str(player["team"])), ui.p(detail["source"]),
                   ui.p(f"BPM {detail['bpm']} · RAPM {detail['rapm']} · EPM {detail['epm']}"),
                   ui.h5("Season"),
                   ui.div(*detail["season"], stat_box("AST'D FG%", None, None), class_="statline"),
                   ui.h5("Efficiency"),
                   ui.div(*detail["efficiency"], class_="statline"),
                   ui.p("No verified Torvik match for shot tracking."), class_="p-3"),
            title=ui.TagList(
                str(player["player_name"]),
                ui.tags.button(type="button", class_="btn-close ms-3",
                               **{"data-bs-dismiss": "modal", "aria-label": "Close"}),
            ),
            easy_close=True, footer=None,
        ))

    @reactive.calc
    def ratings_rows():
        frame = stats_board()
        if frame is None:
            return None, 0

        if input.ratings_watchlist_only():
            saved = watchlist.get()
            frame = frame.loc[frame["profile_id"].isin(saved) | frame["ratings_id"].isin(saved)]

        bpm_min = input.ratings_bpm_min()
        bpm_max = input.ratings_bpm_max()
        rapm_min = input.ratings_rapm_min()
        bpm_min = DEFAULT_BPM_MINUTES if bpm_min is None else max(0, bpm_min)
        rapm_min = DEFAULT_RAPM_POSSESSIONS if rapm_min is None else max(0, rapm_min)
        minutes = frame["bpm_minutes"]
        eligible = minutes.fillna(0).ge(bpm_min) & frame["rapm_possessions"].fillna(0).ge(rapm_min)
        if bpm_max is not None:
            eligible &= minutes.le(max(0, bpm_max))
        conference = input.ratings_conference()
        if conference:
            eligible &= frame["conference"].eq(conference)
        frame = frame.loc[eligible]
        team = input.ratings_team()
        if team:
            frame = frame.loc[frame["team"].eq(team)]

        search = input.ratings_search().strip()
        if search:
            matches = frame["player_name"].str.contains(search, case=False, regex=False, na=False)
            frame = frame.loc[matches]

        column, ascending = sort.get()
        if column not in frame:
            column, ascending = "rapm", False
        tie_breakers = [key for key in ("player_name", "team") if key != column]
        ranked = frame.sort_values([column, *tie_breakers], ascending=[ascending] + [True] * len(tie_breakers))
        limit = int(input.ratings_limit() or "100")
        return (ranked.head(limit) if limit else ranked), len(ranked)

    @render.text
    def ratings_results_count():
        rows, total = ratings_rows()
        return "" if rows is None else f"{len(rows):,} of {total:,} matching players"

    @render.ui
    def ratings_table():
        rows, _ = ratings_rows()
        if rows is None:
            return None
        if rows.empty:
            message = ("No watchlisted players match those filters." if input.ratings_watchlist_only()
                       else "No players match those filters.")
            return ui.div(message, class_="triton-empty")
        column, ascending = sort.get()
        if column not in rows:
            column, ascending = "rapm", False
        return ui.HTML(render_ratings_board(rows, column, ascending, watchlist.get(), forecasts.get()))

    return stats_board


def unique_player_ids(keys, player_ids):
    index = pd.Series(list(keys), dtype=object)
    unique = index.notna() & ~index.duplicated(keep=False)
    return dict(zip(index[unique], player_ids.to_numpy()[unique]))


@lru_cache(maxsize=1)
def profile_aliases():
    folder = Path(__file__).parent
    teams = json.loads((folder / "profile_team_aliases.json").read_text(encoding="utf-8"))
    with (folder / "profile_player_aliases.csv").open(newline="", encoding="utf-8") as file:
        players = tuple(csv.DictReader(file))
    return teams, players


def linked_profile_ids(identities, season, roster, team_key, crosswalk):
    """Resolve one current D-I profile per Ratings identity."""
    team_aliases, player_aliases = profile_aliases()
    aliases = {team_key(short): team_key(full) for short, full in team_aliases.items()}

    def profile_team_key(team):
        key = team_key(team)
        return aliases.get(key, key)

    roster_teams = roster["team"].fillna("").map(profile_team_key)
    roster_by_name = unique_player_ids(
        zip(roster["name"].fillna("").map(name_key), roster_teams), roster["id"],
    )
    by_torvik, roster_torvik = {}, {}
    if "torvik_player_id" in roster:
        verified = roster.dropna(subset=["torvik_player_id"])
        by_torvik = unique_player_ids(verified["torvik_player_id"], verified["id"])
        roster_torvik = dict(zip(verified["id"], verified["torvik_player_id"]))
    teams_by_profile = dict(zip(roster["id"], roster_teams))
    reviewed = {
        (name_key(row["ratings_name"]), profile_team_key(row["ratings_team"])):
            (int(row["torvik_player_id"]), name_key(row["profile_name"]))
        for row in player_aliases if int(row["season"]) == season
    }
    normalized = [(name_key(name), profile_team_key(team)) for name, team in identities]
    counts = Counter(normalized)
    matches = []
    for (_, team), key in zip(identities, normalized, strict=True):
        name, school = key
        unique_identity = bool(name and school and counts[key] == 1)
        torvik_id = crosswalk.get(team, {}).get(name)
        exact = roster_by_name.get(key) if unique_identity else None
        exact_torvik = roster_torvik.get(exact)
        alias = reviewed.get(key) if unique_identity else None
        if alias:
            alias_id, alias_name = alias
            candidate = by_torvik.get(alias_id)
            if candidate is None:
                # A Division I profile can lack an ID when its shooting rows failed to join.
                named = roster_by_name.get((alias_name, school))
                if roster_torvik.get(named) in (None, alias_id):
                    candidate = named
            if teams_by_profile.get(candidate) == school:
                matches.append(candidate if torvik_id in (None, alias_id) and exact in (None, candidate) else None)
                continue
        if torvik_id and exact_torvik and torvik_id != exact_torvik:
            exact = None
        candidate = by_torvik.get(torvik_id)
        if candidate and teams_by_profile.get(candidate) != school:
            candidate = None
        matches.append((candidate or exact) if unique_identity else None)
    return matches


def ratings_watchlist_id(player, team):
    identity = json.dumps([player, team], ensure_ascii=False, separators=(",", ":"))
    return RATINGS_WATCHLIST_PREFIX + base64.urlsafe_b64encode(identity.encode()).decode()


def ratings_watchlist_player(player_id):
    if not isinstance(player_id, str) or not player_id.startswith(RATINGS_WATCHLIST_PREFIX):
        return None
    try:
        identity = json.loads(base64.urlsafe_b64decode(player_id[len(RATINGS_WATCHLIST_PREFIX):]))
    except (binascii.Error, ValueError):
        return None
    if (isinstance(identity, list) and len(identity) == 2
            and all(isinstance(part, str) and part for part in identity)
            and ratings_watchlist_id(*identity) == player_id):
        return identity
    return None


def skill_columns(frame):
    return [column for column in frame.columns if column.startswith("skill_")]


def daily_efficiency(frame):
    return ("efficiency_through_date" in frame
            and pd.notna(frame["efficiency_through_date"].iloc[0])
            and all(f"actual_{stat['key']}" in frame for stat in STAT_SPECS))


def skill_specs(frame, projections):
    if projections:
        return projections["stats"]
    return STAT_SPECS if daily_efficiency(frame) else []


def with_stat_percentiles(frame, projections=None):
    projections = projections or projections_for_season(int(frame.iloc[0]["season"]))
    directions = {column: True for column, _ in RATING_COLUMNS if column in frame}
    stats = skill_specs(frame, projections)
    if stats:
        live = daily_efficiency(frame)
        keys = [f"skill_{i}" for i in range(len(stats))]
        names_and_teams = list(frame[["player_name", "team"]].itertuples(index=False, name=None))
        stat_columns = []
        for mode, columns in (
            ("actual", keys),
            ("updated", [f"proj_{key}" for key in keys]),
            ("fallback", [f"est_{key}" for key in keys]),
        ):
            if mode == "actual" and live:
                actual = frame[[f"actual_{stat['key']}" for stat in stats]]
                stat_columns.append(actual.apply(pd.to_numeric).set_axis(columns, axis=1))
                continue
            values = [
                projection_values(projections, name, team, mode)
                if projections and pd.notna(name) and pd.notna(team) else [None] * len(keys)
                for name, team in names_and_teams
            ]
            stat_columns.append(pd.DataFrame(values, columns=columns, index=frame.index, dtype=float))
        frame = pd.concat([frame, *stat_columns], axis=1)
        directions.update({key: stat["key"] not in LOWER_IS_BETTER
                           for key, stat in zip(keys, stats, strict=True)})
    percentiles = {}
    for column, higher_is_better in directions.items():
        values = frame[column]
        ranks = values.rank(ascending=higher_is_better)
        size = values.count()
        percentiles[f"pct_{column}"] = (ranks - 1) * 100 / (size - 1) if size > 1 else ranks * 0 + 50
    return frame.assign(**percentiles)


def stat_cell(value, percentile, *, projection=None, estimated=False, rating=None):
    cell_class = "ratings-stat-cell"
    if rating:
        cell_class += f" {impact_classes(rating)}"
    if not value and projection is None:
        return f'<td class="{cell_class}"></td>'
    number = (f'<span class="ratings-stat-value">{value}</span>' if value else
              '<span class="ratings-stat-value ratings-stat-missing" title="Actual unavailable">—</span>')
    rank = ""
    if pd.notna(percentile):
        rounded = round(percentile)
        tone = "high" if rounded >= 75 else "low" if rounded < 25 else "mid"
        suffix = "th" if 11 <= rounded % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(rounded % 10, "th")
        ordinal = f"{rounded}{suffix}"
        label = f"{rounded}%" if projection is None else ordinal
        rank = f'<span class="ratings-percentile {tone}" title="{ordinal} percentile">{label}</span>'
    if projection is None:
        return f'<td class="{cell_class}">{number}{rank}</td>'
    label = "Est." if estimated else "Proj."
    forecast = (
        '<span class="ratings-projection">'
        f'<span class="ratings-projection-label">{label}</span> {projection}</span>' if projection else ""
    )
    return (f'<td class="ratings-stat-cell ratings-skill-cell">{number}'
            f'<div class="ratings-stat-details">{forecast}{rank}</div></td>')


def impact_classes(column):
    boundary = " ratings-impact-border" if column in RATING_BOUNDARIES else ""
    return f"ratings-impact-column{boundary}"


def sort_header(column, label, sort_column, ascending, *, definition=None):
    sort_attr = marker = ""
    if column == sort_column:
        direction = "ascending" if ascending else "descending"
        sort_attr = f' aria-sort="{direction}"'
        marker = " ↑" if ascending else " ↓"
    cell_class = ""
    if column in dict(RATING_COLUMNS):
        cell_class = f' class="{impact_classes(column)}"'
    elif column in GAME_AVERAGE_COLUMNS:
        cell_class = ' class="ratings-games-column ratings-average-header"'
    elif column == "games":
        cell_class = ' class="ratings-games-column"'
    click = f"Shiny.setInputValue('ratings_sort_click','{column}',{{priority:'event'}})"
    title = f' title="{html.escape(definition, quote=True)}"' if definition else ""
    tooltip = f' aria-describedby="ratings-tip-{column}"' if column in RATING_DEFINITIONS else ""
    return (f'<th scope="col"{cell_class}{sort_attr}{title}>'
            f'<button type="button" onclick="{click}"{tooltip}>'
            f'{label}{marker}</button></th>')


def watchlist_cell(player_id, player, team, saved):
    if not player_id:
        return '<td class="ratings-watchlist-column"></td>'
    pressed = str(saved).lower()
    star = "★" if saved else "☆"
    action = "Remove from Watchlist" if saved else "Add to Watchlist"
    return (
        '<td class="ratings-watchlist-column">'
        f'<button type="button" class="ratings-watchlist-star" aria-pressed="{pressed}" '
        f'aria-label="Watchlist: {player}, {team}" title="{action}" '
        f'data-player-id="{html.escape(player_id, quote=True)}" '
        'onclick="Shiny.setInputValue(\'ratings_watchlist_toggle\',this.dataset.playerId,{priority:\'event\'})">'
        f'{star}</button></td>'
    )


def stat_box(lbl, val, avg):
    display = f"{val:.1f}" if pd.notna(val) else "—"
    comparison = None
    if pd.notna(val) and pd.notna(avg):
        delta = round(float(val) - float(avg), 1) or 0.0
        cls = "up" if delta > 0 else ("down" if delta < 0 else "")
        comparison = ui.div(f"{delta:+.1f} vs avg", class_=f"delta {cls}")
    return ui.div(ui.div(display, class_="num"), ui.div(lbl, class_="lbl"),
                  comparison, class_="stat-cell")


def ratings_detail(frame, player):
    """Populate the original profile panels from the unfiltered daily board."""
    def number(key, fmt):
        value = player.get(key)
        return format(value, fmt) if pd.notna(value) else "—"

    games = frame["bpm_games"].replace(0, float("nan"))
    mpg = frame["bpm_minutes"] / games
    derived = {"mpg": mpg, "pf40": 40 * frame["pfpg"] / mpg.replace(0, float("nan"))}

    def values(key):
        if key in derived:
            series = derived[key]
            return series.loc[player.name], series.mean()
        if key not in frame:
            return None, None
        return player.get(key), frame[key].mean()

    def cell(label, key):
        value, avg = values(key)
        scale = 100 if label.endswith("%") else 1
        scaled = value * scale if pd.notna(value) else None
        return stat_box(label, scaled, avg * scale if pd.notna(avg) else None)

    season = [
        cell("MIN", "mpg"), cell("PTS", "ppg"), cell("REB", "rpg"), cell("AST", "apg"),
        cell("TOV", "topg"), cell("FOUL", "pfpg"), cell("STL", "spg"), cell("BLK", "bpg"),
        cell("FG%", "fg"), cell("3P%", "actual_three"), cell("FT%", "actual_ft"),
    ]
    efficiency = [
        cell("eFG%", "efg"), cell("ORB%", "actual_orb"), cell("DRB%", "actual_drb"),
        cell("AST%", "actual_ast"), cell("STL%", "actual_stl"), cell("BLK%", "actual_blk"),
        cell("3P%", "actual_three"), cell("USG%", "actual_usage"), cell("FT%", "actual_ft"),
        cell("FTR", "actual_ftr"), cell("TOV%", "actual_personal_tov"), cell("PF/40", "pf40"),
    ]
    bars = []
    for label, key, maximum, fmt in (
        ("PPG", "ppg", 30, ".1f"), ("RPG", "rpg", 14, ".1f"), ("APG", "apg", 12, ".1f"),
        ("SPG", "spg", 4, ".1f"), ("BPG", "bpg", 4, ".1f"),
        ("3P%", "actual_three", .55, ".1%"), ("TS%", "ts", .75, ".1%"),
    ):
        value, avg = values(key)
        if pd.notna(value):
            bars.append((label, value, avg, maximum, lambda v, f=fmt: format(v, f)))
    source = (f"Ratings through {player['through_date']} · "
              f"Box scores through {player['efficiency_through_date']}")
    return dict(season=season, efficiency=efficiency, bars=bars, source=source,
                games=number("bpm_games", ".0f"), mpg=f"{mpg.loc[player.name]:.1f}" if pd.notna(mpg.loc[player.name]) else "—",
                epm=number("epm", "+.1f"), bpm=number("bpm", "+.1f"), rapm=number("rapm", "+.1f"))


def render_ratings_board(rows, sort_column, ascending, watchlist, projections=None):
    projections = projections or projections_for_season(int(rows.iloc[0]["season"]))
    stats = skill_specs(rows, projections)
    live = daily_efficiency(rows)
    matched_efficiency = str(rows.iloc[0].get("model_version", "")).endswith(f"+{EFFICIENCY_METHOD}")
    keys = skill_columns(rows)
    table_class = "triton-table ratings-table--frozen" if "epm" in rows else "triton-table"
    parts = [f'<table class="{table_class}" aria-label="Player Ratings"><thead><tr>',
             '<th scope="col" class="triton-col-rank">#</th>',
             '<th scope="col" class="ratings-watchlist-column" aria-label="Watchlist">☆</th>']
    rating_columns = [(column, label) for column, label in RATING_COLUMNS if column in rows]
    for column, label in (*IDENTITY_COLUMNS, *rating_columns):
        parts.append(sort_header(column, label, sort_column, ascending))
    show_games = "games" in rows
    if show_games:
        parts.append(sort_header("games", "Team Games", sort_column, ascending, definition=GAMES_DEFINITION))
    for column, label in GAME_AVERAGE_COLUMNS.items():
        if column in rows:
            parts.append(sort_header(column, label, sort_column, ascending,
                                     definition=GAME_AVERAGE_DEFINITIONS[column]))
    for key, stat in zip(keys, stats, strict=True):
        label, definition = STAT_HEADERS[stat["key"]]
        if stat["key"] == "personal_tov" and live:
            label = "TO%"
            definition = ("Turnovers ÷ Dean Oliver estimated player possessions" if matched_efficiency
                          else "Turnovers ÷ (field goal attempts + 0.44 × free throw attempts + turnovers)")
        elif stat["key"] == "usage" and matched_efficiency:
            definition = "Dean Oliver player possessions ÷ estimated team offensive possessions while on court"
        elif stat["key"] == "stl" and matched_efficiency:
            definition = "Steals ÷ estimated game possessions at the player's season share of minutes"
        parts.append(sort_header(key, label, sort_column, ascending, definition=definition))
    parts.append("</tr></thead><tbody>")
    for rank, record in enumerate(rows.itertuples(index=False), start=1):
        player = html.escape(str(record.player_name)) if pd.notna(record.player_name) else "—"
        team = html.escape(str(record.team)) if pd.notna(record.team) else "—"
        minutes = f"{record.bpm_minutes:,.1f}" if pd.notna(record.bpm_minutes) else "—"
        possessions = f"{record.rapm_possessions:,.0f}" if pd.notna(record.rapm_possessions) else "—"
        player_id = (record.ratings_id if record.ratings_id in watchlist
                     else record.profile_id or record.ratings_id)
        star_cell = watchlist_cell(player_id, player, team, player_id in watchlist)
        player_name = player
        if record.ratings_id:
            player_name = (
                '<button type="button" class="ratings-player-link" '
                f'data-player-id="{html.escape(record.ratings_id, quote=True)}" '
                'onclick="Shiny.setInputValue(\'ratings_open_profile\',this.dataset.playerId,{priority:\'event\'})">'
                f'{player}</button>'
            )
        parts.append(f'<tr><td class="triton-col-rank">{rank}</td>{star_cell}'
                     f'<td><div class="triton-table-player" title="{player}">{player_name}</div>'
                     '<div class="ratings-player-sample">'
                     f'<span title="Total minutes from BPM box scores">{minutes} min.</span> · '
                     f'<span title="Total possessions tracked for RAPM">{possessions} poss.</span></div></td>'
                     f'<td class="ratings-team-column" title="{team}">{team}</td>')
        for column, _ in rating_columns:
            value = getattr(record, column)
            parts.append(stat_cell(f"{value:+.2f}" if pd.notna(value) else "",
                                   getattr(record, f"pct_{column}"), rating=column))
        if show_games:
            games = f"{int(record.games):,}" if pd.notna(record.games) else "—"
            parts.append(f'<td class="ratings-games-column">{games}</td>')
        for column in GAME_AVERAGE_COLUMNS:
            if column in rows:
                value = getattr(record, column)
                formatted = f"{value:.1f}" if pd.notna(value) else "—"
                parts.append(f'<td class="ratings-games-column">{formatted}</td>')
        for key, stat in zip(keys, stats, strict=True):
            value = format_projection(getattr(record, key), stat)
            projection = format_projection(getattr(record, f"proj_{key}"), stat)
            estimate = "" if projection else format_projection(getattr(record, f"est_{key}"), stat)
            parts.append(stat_cell(value, getattr(record, f"pct_{key}"),
                                   projection=projection or estimate, estimated=bool(estimate)))
        parts.append("</tr>")
    parts.append("</tbody></table>")
    for column, _ in rating_columns:
        name, description = RATING_DEFINITIONS[column]
        parts.append(f'<div id="ratings-tip-{column}" class="ratings-tooltip" role="tooltip" '
                     f'popover="manual"><strong>{html.escape(name)}</strong>{html.escape(description)}</div>')
    return "".join(parts)
