# Hemet Axis — Public web application

A multi-account React productivity workspace: dashboard, calendar, recurring tasks, institutions and work profiles, projects, INR financial forecasts and actual ledger, private attachments, selective expiring share links, backups, account deletion and light/dark themes. No personal schedules or demo records are bundled. Each new account starts empty. The separate private import from the earlier release is compatible (Settings → Restore backup). Never commit it.

## Run locally

Requirements: Node.js 22+, Python 3.11+ (with IANA timezone data), npm access. `npm install && npm run build` then `python3 server.py`. Open http://127.0.0.1:8080/login. Password registration remains available without Google credentials. Alternatively `bash start.command` installs and builds. Use a private test account and no real sensitive data until production validation.

To test Google locally, export these variables in the shell before starting Python:

```sh
export AXIS_PUBLIC_URL=http://127.0.0.1:8080
export GOOGLE_CLIENT_ID='your actual OAuth client ID'
export GOOGLE_CLIENT_SECRET='your actual OAuth client secret'
export AXIS_ENABLE_GMAIL=0
python3 server.py
```

Use the same exact URL in the browser and Google Cloud settings. The localhost redirect URI is `http://127.0.0.1:8080/auth/google/callback`. The application runs on its Python server after compilation, not as a static Vite-only website.

## Google Cloud configuration (operator only)

1. Create a project at https://console.cloud.google.com/. Enable Google Calendar API. Enable Gmail API only when preparing optional Gmail integration.
2. Set up Google Auth Platform Branding, Audience (External for public accounts), Data Access, support email, verified domains and links to a real homepage and privacy policy. Add your test accounts while in Testing mode.
3. Create an OAuth client of type **Web application**. Set the exact authorized redirect URI `https://YOUR-DOMAIN/auth/google/callback` (and localhost URI if testing). Copy the client ID and secret to server `.env`, never Git or browser JavaScript.
4. Identity requests `openid email profile` only. Optional Calendar requests `https://www.googleapis.com/auth/calendar.events.readonly`. Optional Gmail requests `https://www.googleapis.com/auth/gmail.metadata` (restricted). Complete all Google verification requirements and applicable security assessment before public rollout. Gmail is disabled by default; `AXIS_ENABLE_GMAIL=1` enables the feature only after approval. Do not represent the app as Google-verified until verified.
5. Test consent denial, account switching, expired consent and account deletion with real Google test accounts. Publish the consent configuration when eligible. See https://developers.google.com/identity/protocols/oauth2/web-server and https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification.

## Integration behavior

- Google sign-in uses server-side authorization code exchange, PKCE, single-use state bound to HttpOnly browser cookie and session, and Google's UserInfo endpoint over TLS. Accounts are keyed by Google's stable `sub`, not by email. Google identity is stored in SQLite. Google account deletion requires reauthentication with the same Google account. Password accounts are separate; no automatic linking or merging. Export and restore your own records to migrate.
- Settings → Google connections: consent separately to Calendar or Gmail. Each token is kept in server memory only, tied to the current Axis session and expires after up to one hour. No refresh token, background polling or unattended access. Reconnect when expired or after server restart. Sign-out, disconnect and deletion remove local session grants; revoke the OAuth grant in Google Account to withdraw provider access. No Google credentials or OAuth tokens are in browser storage.
- Calendar: choose a date range of up to 366 days and preview primary-calendar events. Up to 1,000 expanded events, including recurring instances; all-day end dates are exclusive in Google's format and converted to inclusive dates. Timed events converted to browser timezone; multi-day timed events use date ranges with first start time and no end time. Select explicit items to import. Stable IDs prevent duplicate imports while the original item exists. Existing edits are preserved; provider changes/cancellations are **not** reflected automatically. This is manual, one-way import, not two-way continuous sync. Imported events are not paid academic work by default. No event bodies, attendees or locations imported.
- Gmail: review up to 20 Inbox message subject lines and received dates. Select messages to turn into editable Axis tasks; due date defaults to today's local date. No email body, sender, attachment, send, modify or delete permission. No email search under metadata-only scope. No automatic task creation or mail access without a user's action.
- The public share-link UI and server exclude Google-derived schedule/task records, even when manually selected. Other records can be shared explicitly. Private backups include imported records; users control their own copies. Existing snapshots expire or can be revoked. A revoked link cannot erase copies already obtained by recipients.
- This starter is INR-only and uses the browser's timezone for imported data. There is no offline sync, push reminder, email password recovery or MFA for password accounts. Google account security is managed by Google.

## GitHub and VPS deployment

Create a private repository initially. From this folder:

```sh
git init
git add .
git commit -m "Hemet Axis web application"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/hemet-axis.git
git push -u origin main
```

Review `.gitignore`, `git status` and the repository contents before pushing. No user backups, databases or secrets belong in Git. GitHub Actions runs model, contrast, backend, mocked OAuth and browser tests. Wait for green checks before release. GitHub Pages alone cannot run the backend.

Use a Linux VPS with Docker Engine and Compose (e.g. Hostinger VPS), not static shared hosting. Point a domain's DNS A/AAAA records at the server, allow TCP 80/443, clone the repo, `cp .env.example .env`, fill in actual operator information and credentials, then:

```sh
chmod 600 .env
docker compose up -d --build
docker compose ps
```

Caddy automatically manages HTTPS for the configured public domain. Compose sets secure session cookies. SQLite lives in the persistent `axis-data` Docker volume; attachments are in per-account workspace JSON in SQLite, not public web assets. 5 MB per attachment, 15 MB combined per account. Single-server/single-process architecture: do not horizontally scale without a shared session/grant store and suitable database. Use encrypted disk/storage, restricted host access, database backups (SQLite online backup API, not copying a live WAL database), documented retention and restore testing. Never run `docker compose down -v` unless intentionally removing data. Check your host's disk, memory, request rate and account growth. The standard library server is an initial small-scale implementation, not a load-tested large SaaS service.

## Public launch checklist

- Confirm source and GitHub workflow builds, review dependency security, run browser tests, test real Google OAuth in staging, verify HTTPS and production backups.
- Customize operator details, support contact, retention policy, terms, privacy policy and deletion process. `/privacy` and `/delete-account` are included as operational drafts; obtain appropriate legal/privacy review. Google Limited Use obligations and consent-screen requirements must be met. Operator controls Gmail enablement.
- Run independent security review, load test and abuse protection/rate-limiting at the reverse proxy before opening public registration at scale. Monitor without logging secrets or private content. No formal security certification has been completed.
- Sign in with separate test accounts, exercise uploads, backups, share revocation, Google imports, deletion and mobile widths. Verify a fresh registration never receives other accounts' information.

## Verification in this environment

`node --test tests/*.test.js`: six passing tests (finance model, working-day rules, recurring calendar, contrast). `python tests/smoke.py`: passed storage, attachment validation, revision conflicts, auth, account isolation, sharing and deletion. `python tests/google_flow.py`: passed simulated provider OAuth state/cookie binding, replay rejection, same-account consent, imported IDs/date normalization, Gmail metadata, sharing exclusion, disconnect and deletion. These are mocked provider tests, not a real Google consent test. Production React build and end-to-end browser tests could not run because npm registry DNS resolution failed. No public deployment, credentials or OAuth approval are supplied. GitHub workflow is included but has not run here.
