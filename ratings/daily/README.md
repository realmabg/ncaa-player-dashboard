# Daily BPM, RAPM and EPM

The personal repo runs at 3 a.m. and 8:17 a.m. Pacific, targeting the previous Pacific calendar day. Both triggers skip a complete snapshot. A manual dispatch can bypass the freshness check. Runs are serialized. GitHub Actions uses a short-lived identity token for history recovery. It needs no Supabase database password.

The runner starts PostgreSQL on a local-only socket. GitHub Actions caches a data-only dump for incremental updates. A missing cache causes a season rebuild. The cache holds public basketball inputs and derived ratings, so never put credentials or confidential information in it. Only the separate publish job can update the ratings-data branch. The coverage check rejects exports with fewer than 300 teams, 1,000 player rows or 98% game coverage for either metric. Partial coverage above that floor still triggers a retry.

When RECOVER_SUPABASE_HISTORY is true, recover_history.py checks for missing BPM or RAPM inputs after collection. For the 2026–27 season it requests up to 20 game IDs at a time from the read-only personal-ratings-history function. The function accepts GitHub identity tokens only from the personal daily workflow on main. Recovery checks dates and team IDs, fills only missing inputs in local PostgreSQL and preserves review flags. It never imports another dashboard’s calculated ratings. A complete local season makes no history requests. Losing the cache can increase downloads during the rebuild. A failed history request stops publication and leaves the last feed in place.

Adapted from Siddhu-S/ncaa-player-dashboard at e595c61899b50213dc9852c84c9f04368ca83cbd.

The first run discovers completed Division I games from the NCAA schedule
and ESPN scoreboards. Subsequent runs check the latest three game dates,
any missed calendar days since the last published run, and dates with due
retries. The recent window also discovers games posted late by both sources. The job
validates SportsDataverse and ESPN box scores separately, compares the
fields BPM uses, and logs disagreements for review. When a full-name
match fails, BPM and the RAPM replay can match a shortened roster name
uniquely by team and jersey. They also check unique surname and first-initial
matches on the same team and jersey. Previously verified name variants require the
audited ESPN and NCAA jerseys. When reported minutes conflict or a box
fails validation, the job can use playing time reconstructed from ESPN
substitutions after checking every period, lineup, and player point total.
If both boxes provide counting stats, those stats must agree for the
replay to resolve the game. When an audited school box provides a
third value for every disputed field, the job uses the value supported
by two sources, validates the resulting box, and records the votes.
When two complete boxes pass validation and the available evidence does
not settle the disagreement, the job includes the NCAA box in BPM. The
audit records the default and disputed fields and keeps the game open
for review and retry. When the records agree on a matched player's points
but leave a minutes gap of at least five unresolved, the snapshot omits that
player's BPM, BPM minutes, and EPM until the dispute is resolved. Games
still need a validated box and resolved final
score to count. RAPM can fall back
to replaying ESPN starters and substitutions when the NCAA lineup feed
has no valid game. The replay keeps an and-one free throw with its basket
when ESPN places them at different clock times. If ESPN's box minutes
disagree with the replay, a validated NCAA box can corroborate the
replayed time when the player ID and points also agree. The audit records
the corroborating NCAA source. Verified school substitution times can
also corroborate a replay, and historical corrections ship with the code.

When an identified ESPN box fails to download, an NCAA-only box is
retried before it can enter a new rating snapshot. A failed retry keeps
the last accepted revision, and an audited school box can resolve the
playing time while the ESPN download is unavailable.

`bpm_school_boxes_2027.csv` contains audited official box scores for the
2026–27 season, including the November 11 backfill and the follow-up
minutes audit through November 17. The job checks team scores, player IDs,
playing time, and counting stats before accepting a school box. When
both feeds agree on counting stats, verified school minutes can resolve
a timing dispute while preserving those counts. The job can also use school
minutes with a validated feed box when the active roster and individual
scorers agree, keeping any remaining counting-stat disagreement open.
Rows with an appearance
rounded to zero in the school box include a play-by-play source for
the measured seconds. The live fallback can also recover a rounded-zero
bench appearance when its complete substitution pairs establish a
positive stint of less than a minute and the completed box passes validation.
A team basket can enter coverage when ESPN and the school play-by-play
agree on the period, time, scoring team, and points. BPM uses the final
score for the team margin and leaves individual points as credited.

The RAPM replay ignores a redundant substitution only when its effect is
already reflected in the lineup at that clock, or when an adjacent
check-in and check-out with no elapsed time are the unlisted player's
only actions. When school box minutes disagree with school play-by-play,
the same player's scoring and replayed time can be corroborated by ESPN
before the school lineup is accepted. Rebounds without a preceding live
attempt and turnovers attached to a technical foul are checked against
possession control. Remaining lineup conflicts stay in the retry queue.
See the [November 22 coverage review](coverage_review_2026-11-22.md) for
the original gaps, evidence, and decisions.
Increment `INPUT_RULES_VERSION` when changing validation or source
selection rules or shipping historical corrections. The first daily run
after a version change revalidates previously processed games, including
accepted games and open reviews. The workflow's **Recheck all dates** option can also force a replay.

`ratings.game_sources` identifies the evidence attached to each game.
`ratings.game_metric_status` tracks each metric, its next retry, and its last
accepted input revision. A failed retry preserves that revision.
`ratings.open_review_queue` lists open issues with evidence, source URLs,
and affected player or possession details when available. A reviewer can
record a resolution and timestamp in `ratings.review_issues`. To reprocess a
reviewed game, set its metric's `next_retry_at` to `now()`. The pipeline can
close an issue automatically after a successful recheck.

Each run downloads the season roster and matches listed positions to the
validated BPM boxes by team and NCAA player ID. BPM blends the position
estimated from box scores with 50 minutes at the listed default: 1.5 for
guards, 3.5 for forwards, and 5 for centers. Missing or unsupported labels
use position 3. The offensive-role default is 4. The snapshot and Actions
summary report how many BPM players used a roster position or the fallback.

RAPM uses the ten players on the floor and a 90-day half-life for game
weights. It fits observed scoring with ridge regularization centered at
zero. The output reports actual possession counts.

EPM runs the same lineup regression with a BPM prior. The net BPM prior is
split evenly between offense and defense for the fit, and the two fitted
effects are summed and reported in points per 100 possessions. Players are
matched by team and NCAA player ID. Lineup players without a BPM match use
a zero prior in the regression. Published EPM requires both inputs for the
player. The player value is stored in snapshot details and the coverage
records how many players received a rating. The first version uses the
existing RAPM penalty and recency weights. The use of a statistical prior
follows the general approach described in the
[Dunks & Threes methodology](https://dunksandthrees.com/about/epm).

The model reads accepted revisions from PostgreSQL and publishes the snapshot
and player rows together in one transaction. The snapshot includes the
input revisions, coverage counts, model version, and each metric's cutoff.
Publication fails if a game previously included in the latest snapshot for
that cutoff or earlier would disappear from either metric. Revision updates
and newly validated games can still publish. The Actions summary lists
coverage and each missing game with its reason. The workflow warns about
gaps even when it can publish the validated data.

```sql
select game_date, game_key, metric, evidence
from ratings.open_review_queue
order by game_date desc, game_key, metric;

select through_date, coverage
from ratings.snapshots
order by through_date desc
limit 1;
```

## Fallback source review

When the SportsDataverse box or possessions are missing or unusable, the daily
job can publish independently validated ESPN or official athletics game-book
inputs. School game books must match the game date, teams and final score.
If a player is absent from the NCAA roster, the updater accepts an ESPN ID
when the official game book and ESPN agree on team, full name, points and
starter status. The jersey must also agree whenever ESPN supplies it.
The input evidence records the match and retains the ESPN ID until the NCAA
roster confirms the player's team, name and jersey. School play-by-play must
also reconcile individual scoring, playing time and possession counts before
it can enter RAPM.

When the official play-by-play shows a bench player's fouls happened entirely
during complete substitutions at stopped clocks, the updater keeps the
fouls in the game evidence and omits that zero-time row from BPM.

Game-book URLs can be supplied by ESPN event ID in
`school_gamebooks_<season>.csv`. The job also looks on both teams' official
men's basketball schedules when a box score or lineup cannot be validated.
`school_gamebook_sites.csv` covers the 365 teams in the 2026–27 input feed.
Its source column records the NCAA profile or current official URL used to
verify each site. Update the registry when a program changes sites or joins
Division I. Season-specific URL paths are expanded for the requested season.
Lookup uses schedule dates when available and opponent slugs as a fallback.
The reader accepts structured and classic SIDEARM game books. Games whose
school sites publish another format can still use either team's supported
game book or an accepted provider revision. An audited
school name variant can be recorded in `school_player_aliases_<season>.csv`
with its roster ID, jersey and source. The variant is used while the current
NCAA roster confirms the team, ID and jersey.

For a player verified in the official game book and absent from the current
NCAA roster, a reviewed source ID can be recorded in `rapm_repairs.py`. When
the NCAA roster later identifies that player by a unique same-team name, the
daily job uses the NCAA ID for both source comparison and the season fit.

The daily workflow fetches the current SportsDataverse
exports and revisits due fallback games every day. Accepted fallback rows
have `sportsdataverse_review=pending` in their evidence. Review compares
player IDs, playing time and box counts for BPM, and period, offensive and
defensive lineups, points and possession counts for RAPM. Agreement records a
verified primary revision. Missing inputs or disagreements retain the
accepted fallback and keep the review open. The review evidence identifies
the box-score fields or example possessions that differed.

Use `ratings.open_review_queue` to see per-game status:

```sql
select game_date, game_key, metric, evidence->>'sportsdataverse_review' as source_review,
       evidence->'sportsdataverse_differences' as differences
from ratings.open_review_queue
where evidence->>'sportsdataverse_review' in ('pending', 'conflict')
order by game_date desc, game_key, metric;
```

## Dashboard CSV

After publishing the PostgreSQL snapshot, the daily workflow exports
`player-ratings.csv` to the `ratings-data` branch. The GitHub Pages Ratings
tab loads the CSV in the background, so daily ratings updates do not require a site rebuild.
The CSV contains the player ratings, their sample sizes, snapshot coverage,
and 18 season-to-date efficiency stats from the same validated player and
opponent boxes used by BPM. Shooting percentages use total makes and
attempts. For ORB%, the estimated opportunities are the player's estimated
share of the game on court times the sum of team offensive rebounds and
opponent defensive rebounds.
DRB% uses team defensive plus opponent offensive rebounds. The per-100 stats
use the BPM box-score possession estimate. Personal-usage TO% uses turnovers
divided by field goal attempts plus weighted free throw attempts and turnovers.
The snapshot pools each numerator and its eligible denominator before dividing.
Blank rates indicate unavailable data or zero opportunities.

The Ratings tab shows the efficiency cutoff separately from the bundled
rest-of-season forecast cutoff. The actuals fallback is the bundled forecast's
historical snapshot when the CSV predates the daily efficiency export.
The CSV is accessible from the public GitHub repository.
