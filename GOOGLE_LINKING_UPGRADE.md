# Hemet Axis — link Google to an existing account

## Apply the upgrade

This is a replacement-file package for the existing GitHub repository `Seshadri-369/Hemet_axis_web_application`. It contains four changed source/test files plus this guide. The source baseline was verified against the GitHub blobs before editing. Do not upload this ZIP itself. Extract it and overlay these files onto your repository working tree, preserving paths:

- `server.py`
- `google_integration.py`
- `src/GooglePanel.jsx`
- `tests/google_flow.py`
- `GOOGLE_LINKING_UPGRADE.md` (this guide, optional in Git)

Do not replace the existing Dockerfile, delete the `src` directory, create a new service, change the volume, or reset the database. Never upload credentials, private backups or database files. If using the GitHub web interface, upload all changed files in a single commit with their original paths (not a new enclosing directory). A local Git checkout is preferable for a single atomic commit. If uploading via the browser, drag the root-level files and the two folders into the repository's root upload page, check the paths and commit together.

Before deployment, export your private workspace backup using Settings. For a full database backup including credentials and share metadata, use a Railway volume backup if available on your plan, or arrange a consistent SQLite backup via the operator; don't copy only the active WAL database. Verify the backup can be restored. The code does not modify the schema or clear existing data. The pre-existing `google_accounts` table already has a unique owner and subject. Linking inserts one mapping to the existing account ID in a transaction. It never creates an additional workspace, merges by email, changes a password, or overwrites records.

Deploy the latest GitHub commit to the existing Railway `hemet-axis` service in HEMET. Keep the `axis-data` volume mounted at `/data`, the existing `AXIS_DB=/data/axis.sqlite3`, `AXIS_SECURE_COOKIE=1`, `PORT=8080`, `AXIS_PUBLIC_URL=https://hemet-axis-production.up.railway.app`, and existing OAuth credentials. The existing Railway runtime UID workaround remains unchanged. Retain `/health` as the health check. If Railway does not automatically deploy on push, deploy the latest source, not an old build. Verify SUCCESS and health before use.

## How to connect

1. Sign in using the existing Axis username/password, not Google sign-in first.
2. Go to Settings → Google connections → Link Google account.
3. Enter the current Axis password and explicitly authorize linking. Choose the intended Google account on Google's consent page.
4. On return to Settings, verify the linked email and existing workspace data.
5. Connect Calendar and Gmail separately. Gmail requires the operator to enable it and satisfy Google's testing/verification requirements. Review and select records for import. Access grants are read-only, in memory, session-scoped and expire; reconnect after expiry, logout or restart. Disconnecting an import does not unlink the Google sign-in identity or delete data.
6. Sign out and use Google sign-in to check it opens the same workspace. Then verify password login remains available.

If the selected Google identity already owns another Axis workspace (including one created by a prior Google sign-in), linking rejects it. Do not delete either account to bypass this protection. A safe manual reconciliation/merge is outside this release. No automatic account merging or unlink-sign-in feature is supplied.

The existing Google OAuth client and callback URI are unchanged. A real Google OAuth error from earlier tests may persist if credentials, audience, test-user configuration, provider consent or state/session validation are incorrect; read the callback error shown by Axis. Do not share secrets, OAuth codes, cookies or query strings. The update does not claim to fix an unidentified upstream OAuth error.

## Verification performed on the patched source

- `python -m py_compile server.py google_integration.py`: passed.
- `python tests/google_flow.py`: passed. Uses a real local HTTP server and temporary SQLite with mocked Google responses. Covers legacy account linking with password and confirmation, verified Google identity, unauthenticated request rejection, duplicate identity rejection, state/cookie/session binding and replay rejection, logout invalidation, reinitialization of existing DB, unchanged owner/credentials/workspace revision and contents/shares, both login methods, separate read-only grants and scoped disconnect. Existing OAuth regression tests also pass.
- `python tests/smoke.py`: passed. Includes password auth, storage, revision conflict, attachments, share isolation and account deletion.
- `npm test`: six tests passed (contrast, finance, calendar/recurrence).
- GooglePanel.jsx syntax/transpilation using TypeScript: passed.
- Full Vite production build and actual browser UI tests: not completed locally because the npm registry DNS resolution failed. Run on GitHub CI/Railway and test with a synthetic account before use with real records. Live Google consent and production DB preservation have not been tested; backup and verify after deployment.

## Rollback

If the new version fails, redeploy the last known good deployment in Railway or revert the source commit. Keep the same volume. Rollback does not undo a successfully inserted Google identity mapping; the old version can still read it because it uses the same schema. Do not restore an old backup unless necessary, since this could overwrite subsequent user edits. No changes were applied to the live service by preparing this package.
