"""Export the latest published Supabase snapshot as one dashboard CSV."""
import argparse
import csv
import io
from pathlib import Path

from efficiency import GAME_AVERAGE_KEYS, PROFILE_KEYS, STAT_KEYS
from ratings_store import query

EFFICIENCY_COLUMNS = ",\n           ".join(
    f"p.details #>> '{{efficiency,{key}}}' as actual_{key}" for key in STAT_KEYS
)
GAME_AVERAGE_COLUMNS = ",\n           ".join(
    f"p.details #>> '{{game_averages,{key}}}' as {key}" for key in GAME_AVERAGE_KEYS + PROFILE_KEYS
)
TEAM_GAMES_CTE = """
    team_games as (
        select side.team_id, count(distinct g.game_key) as games
        from latest s
        cross join lateral jsonb_array_elements(s.input_manifest) as item(entry)
        join ratings.games g on g.season = s.season and g.game_key = item.entry->>0
        cross join lateral (values (g.home_team_id), (g.away_team_id)) as side(team_id)
        group by side.team_id
    )
"""
EXPORT_SQL = f"""
copy (
    with latest as (
        select season, through_date, coverage, input_manifest, model_version
        from ratings.snapshots
        order by season desc, through_date desc
        limit 1
    ), {TEAM_GAMES_CTE}
    select p.player_name, p.team, p.bpm, p.rapm,
           p.details->>'bpm_minutes' as bpm_minutes,
           p.details->>'rapm_possessions' as rapm_possessions,
           p.details->>'bpm_games' as bpm_games,
           p.details->>'rapm_games' as rapm_games,
           t.games as team_games,
           {GAME_AVERAGE_COLUMNS},
           p.season, p.through_date,
           s.coverage #>> '{{bpm,through_date}}' as bpm_through_date,
           s.coverage #>> '{{rapm,through_date}}' as rapm_through_date,
           s.coverage #>> '{{bpm,expected_games}}' as expected_games,
           s.coverage #>> '{{bpm,included_games}}' as bpm_games_included,
           s.coverage #>> '{{rapm,included_games}}' as rapm_games_included,
           s.coverage #>> '{{rapm,excluded_input_rows}}' as rapm_excluded_possessions,
           p.details->>'epm' as epm,
           s.coverage->>'calculated_at' as calculated_at,
           s.model_version,
           s.coverage #>> '{{efficiency,through_date}}' as efficiency_through_date,
           {EFFICIENCY_COLUMNS}
    from latest s join ratings.player_ratings p using (season, through_date)
    left join team_games t on t.team_id = split_part(p.player_key, ':', 1)
    where p.bpm is not null or p.rapm is not null
    order by p.team, p.player_name, p.player_key
) to stdout with (format csv, header true);
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = query(EXPORT_SQL)
    rows = csv.DictReader(io.StringIO(result))
    if next(rows, None) is None:
        raise SystemExit("No published player ratings to export")
    args.output.write_text(result, encoding="utf-8")


if __name__ == "__main__":
    main()
