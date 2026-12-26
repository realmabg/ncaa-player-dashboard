# Personal dashboard feeds

Daily player ratings runs at 3 a.m. and 8:17 a.m. Pacific and publishes player-ratings.csv to the ratings-data branch. The personal workflow calculates its own ratings. It reads previously accepted game inputs from Supabase only when local inputs are missing. See daily/README.md and history/index.ts. The initial December 24 snapshot and December 23 forecasts came from the shared dashboard.

Daily projections checks for a newer game cutoff after successful ratings runs and again at 4:17 p.m. Pacific. It publishes validated player_projections.json on main. A manual verify_workspace run rebuilds without publishing. The personal-projection-model function signs a 90-second download for one fixed private archive. Only the forecast job receives the download credential. The archive checksum is pinned in PROJECTION_WORKSPACE_SHA256. Only the AES-256-GCM encrypted archive is cached, keyed by the pinned checksum. Keep plaintext out of commits, caches and artifacts. When rotating PROJECTION_CACHE_KEY, delete the old encrypted cache or increment the cache key version.

The page folder holds the staging integration for later promotion. Both feeds load at runtime with bundled fallbacks. The current personal Pages build is unchanged. Supabase checks the feed at 8:45 a.m. Pacific and requests a stale-only GitHub refresh if needed. See the backup folder.

## Forecast availability

The 2027 conference map contains the team and conf columns from the December 25 Torvik team results. Torvik sometimes returns HTTP 403 for game downloads from GitHub runners. The workflow downloads and validates the public roster and game data before requesting the private model from Supabase. If the game archive cannot be fetched, the workflow fails before publication and the previous projections remain visible. The 4:17 p.m. check retries when a newer cutoff is due.

With a fitted local workspace and a current Torvik game archive, run `bash ratings/projections/local_refresh.sh "/path/to/workspace" "/path/to/2027_all_advgames.json.gz"` from the repository root. This verifies the full game count, runs the model and updates only the public forecast file when newer. Review and commit that file to main to publish. This manual option runs no background service.
