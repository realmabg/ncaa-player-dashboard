# Optional recovery at 8:45 a.m. Pacific

Pending. Nothing in this folder is deployed automatically. The existing shared watchdog is separate.

Before activation, create a repository-scoped Actions read/write token for realmabg/ncaa-player-dashboard and save it in Vault as `personal_ratings_watchdog_github_token`. Provide a separate random 32-byte hexadecimal authentication key in `personal_ratings_watchdog_http_secret`, and verify the project URL entry used in pending.sql. Replace the placeholder in the deployment copy of index.ts with the SHA-256 digest of the key. Deploy as personal-ratings-watchdog with its built-in request authentication. Test the authenticated endpoint and only then schedule pending.sql.

When the personal CSV is current the check exits. Otherwise it checks for an active GitHub run before requesting a stale-only run. This covers missed schedules. It still depends on GitHub Actions execution being available.
