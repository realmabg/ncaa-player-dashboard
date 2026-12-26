"""Fill missing accepted inputs in the runner's local database from Supabase."""
from datetime import date
import json
import os
from urllib.request import Request, urlopen
from urllib.parse import urlsplit

import ratings_store as store

ENDPOINT = "https://fqmhkkjlihxnsbfhrljo.supabase.co/functions/v1/personal-ratings-history"


def fetch_history(keys):
    url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"]
    url += ("&" if "?" in url else "?") + "audience=personal-ratings-history"
    with urlopen(Request(url, headers={
            "Authorization": "Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]
    }), timeout=15) as response:
        token = json.load(response)["value"]
    request = Request(ENDPOINT, data=json.dumps(keys).encode(), headers={
        "Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urlopen(request, timeout=35) as response:
        return json.load(response)


def identity(game):
    return (str(game["game_date"]).removesuffix("T00:00:00.000Z"),
            sorted(str(game[field]) for field in ("home_team_id", "away_team_id")))


def same_result(a, b):
    def result(g):
        return {str(g[side + "_team_id"]): g.get(side + "_score") for side in ("home", "away")}
    scores = result(a)
    return len(scores) == 2 and all(type(v) is int and v >= 0 for v in scores.values()) and scores == result(b)


def accepted_rows(gaps, history):
    accepted = {}
    for item in history:
        key = item["game_key"], item["metric"]
        if key not in gaps:
            continue
        game = gaps[key]
        if identity(item) != identity(game):
            # A late ESPN tip can land on adjacent dates in different feeds.
            delta = date.fromisoformat(identity(game)[0]) - date.fromisoformat(identity(item)[0])
            if not (key[0].startswith("espn:") and abs(delta.days) == 1 and same_result(game, item)):
                raise ValueError(f"History game mismatch: {key}, local={identity(game)}, history={identity(item)}")
            print(f"Matched {key} by ESPN ID, teams and final score across adjacent dates")
            item = dict(item, game_date=game["game_date"])
        if (key in accepted or not item["revision"] or
                not isinstance(item["rows"], list) or not item["rows"]):
            raise ValueError(f"Invalid accepted input: {key}")
        accepted[key] = item
    return list(accepted.values())


def recover(season, cutoff):
    if season != 2027:
        return
    if urlsplit(os.environ["RATINGS_DATABASE_URL"]).hostname != "localhost":
        raise ValueError("History imports require the runner's local PostgreSQL database")
    gaps = {}
    for line in store.query(f"""
        select jsonb_build_object('game_key',g.game_key,'game_date',g.game_date,
               'home_team_id',g.home_team_id,'away_team_id',g.away_team_id,
               'home_score',g.home_score,'away_score',g.away_score,'metric',s.metric)
        from ratings.games g join ratings.game_metric_status s using(season,game_key)
        where g.season=2027 and g.game_date<='{cutoff}' and s.accepted_revision is null
        order by g.game_key,s.metric;
    """).splitlines():
        row = json.loads(line)
        gaps[row["game_key"], row["metric"]] = row
    games = sorted({key for key, metric in gaps})
    recovered = []
    for start in range(0, len(games), 20):
        batch = games[start:start+20]
        inputs = accepted_rows({k: v for k, v in gaps.items() if k[0] in batch}, fetch_history(batch))
        if inputs:
            keys = [{k: row[k] for k in ("game_key", "metric", "revision", "excluded_rows")}
                    for row in inputs]
            store.query(f"""
                begin;
                insert into ratings.game_inputs
                    (season,game_key,metric,revision,game_date,rows,evidence,accepted_at)
                select 2027,game_key,metric,revision,game_date,rows,evidence,accepted_at
                from jsonb_populate_recordset(null::ratings.game_inputs,{store.payload(inputs)})
                on conflict do nothing;
                update ratings.game_metric_status s set accepted_revision=i.revision,
                    accepted_rows=jsonb_array_length(i.rows), excluded_rows=h.excluded_rows
                from jsonb_to_recordset({store.payload(keys)})
                  as h(game_key text,metric text,revision text,excluded_rows integer)
                join ratings.game_inputs i using(game_key,metric,revision)
                where i.season=2027 and (s.season,s.game_key,s.metric)=(i.season,i.game_key,i.metric)
                  and s.accepted_revision is null;
                commit;
            """)
            recovered.extend((r["game_key"], r["metric"]) for r in inputs)
    print(f"Supabase history: recovered {len(recovered)} of {len(gaps)} missing inputs "
          f"across {len(set(key for key, _ in recovered))} games")
