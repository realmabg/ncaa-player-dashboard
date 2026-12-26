# Personal dashboard feeds

Daily player ratings runs at 3 a.m. and 8:17 a.m. Pacific and publishes player-ratings.csv to the ratings-data branch. The initial December 24 snapshot and December 23 forecasts came from the shared dashboard.

Daily projections checks for a newer game cutoff after successful ratings runs and again at 4:17 p.m. Pacific. It publishes validated player_projections.json on main. A manual verify_workspace run rebuilds without publishing. The personal-projection-model function signs a 90-second download for one fixed private archive. Only the forecast job receives the download credential. The archive checksum is pinned in PROJECTION_WORKSPACE_SHA256. Keep the private model out of commits, caches and artifacts.

The page folder holds the staging integration for later promotion. Both feeds load at runtime with bundled fallbacks. The current personal Pages build is unchanged. The backup folder is inactive.
