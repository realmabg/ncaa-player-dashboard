# Personal dashboard feeds

Daily player ratings runs at 3 a.m. and 8:17 a.m. Pacific and publishes player-ratings.csv to the ratings-data branch. The initial December 24 snapshot and December 23 forecasts came from the shared dashboard.

Daily projections checks for a newer game cutoff after successful ratings runs and again at 4:17 p.m. Pacific. It publishes validated player_projections.json on main. A manual verify_workspace run rebuilds without publishing. The personal-projection-model function signs a 90-second download for one fixed private archive. Only the forecast job receives the download credential. The archive checksum is pinned in PROJECTION_WORKSPACE_SHA256. Keep the private model out of commits, caches and artifacts.

The page folder holds the staging integration for later promotion. Both feeds load at runtime with bundled fallbacks. The current personal Pages build is unchanged. The backup folder is inactive.

## Forecast availability

The 2027 conference map contains the team and conf columns from the December 25 Torvik team results. On December 25 Torvik returned HTTP 403 for game downloads from GitHub runners. If the game archive cannot be fetched, the workflow fails before publication and the previous projections remain visible. The 4:17 p.m. check retries when a newer cutoff is due.

With a fitted local workspace and a current Torvik game archive, run `bash ratings/projections/local_refresh.sh "/path/to/workspace" "/path/to/2027_all_advgames.json.gz"` from the repository root. This verifies the full game count, runs the model and updates only the public forecast file when newer. Review and commit that file to main to publish. This manual option runs no background service.
