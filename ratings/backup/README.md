# Daily recovery at 8:45 a.m. Pacific

Active since December 25, 2026. Supabase Cron job personal-ratings-watchdog uses schedule.sql. Two UTC slots and a Pacific hour check keep one daily call across daylight saving changes. The endpoint checks a separate Vault key before accessing GitHub. The existing shared watchdog is separate.

To recreate the installation, create a repository-scoped Actions read/write token for realmabg/ncaa-player-dashboard and save it in Vault as `personal_ratings_watchdog_github_token`. Provide a separate random 32-byte hexadecimal authentication key in `personal_ratings_watchdog_http_secret`, and verify the project URL entry used in schedule.sql. Replace the placeholder in the deployment copy of index.ts with the SHA-256 digest of the key. Deploy as personal-ratings-watchdog with its built-in request authentication. Test the authenticated endpoint and only then schedule schedule.sql.

When the personal CSV is current the check exits. Otherwise it checks for an active GitHub run before requesting a stale-only run. This covers missed schedules. It still depends on GitHub Actions execution being available.
