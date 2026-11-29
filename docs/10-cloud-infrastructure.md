# Cloud infrastructure

No project, account, service, secret or location identifiers are published.

## Components and roles

| Component | Architectural role |
|---|---|
| Python services | Collectors, notification jobs, sync jobs, approval web services, dashboard |
| Google Cloud Run jobs | Run batch work to completion: collect, notify, sync, check |
| Google Cloud Run services | Serve approval pages and a Streamlit dashboard |
| Cloud Scheduler | Triggers jobs on local-time cron schedules |
| Secret Manager | Holds warehouse keys, spreadsheet service identity, API credentials and sign-in secrets, injected at runtime |
| Cloud Build and image registry | Build and store job images from source deploys |
| Cloud Logging | Job execution logs |
| Snowflake | Storage, transformation, validation views, scheduled tasks and snapshots |
| Google Sheets | Human-maintained reference data and operational outputs |
| Data ingestion integrations | A managed pipeline service, mailbox scripts and portal collectors |
| External order-management API (EasyEcom) | Order creation and the source of punched-order data |
| Mail server | Notification delivery |

## Three schedulers

Work was triggered from three places:

1. **Cloud Scheduler** for Cloud Run jobs.
2. **Snowflake tasks** for snapshots, history capture, token-cache maintenance and some change capture.
3. **Apps Script triggers** for some email and portal ingestion.

An operator must check the right one when something did not run. Consoles also display different time zones, so run times need converting to local time before concluding that a schedule failed.

## Authentication and secrets

- Services reach Snowflake with key-pair authentication.
- Order API tokens are short-lived. Jobs share one cached token, and a scheduled task shortens the stored expiry so no job picks up a token that is about to lapse.
- Interactive dashboard access uses Google sign-in restricted to the organisation.
- Secrets are referenced by the runtime and never written into documentation.

## Deployment and change safety

| Practice | Purpose |
|---|---|
| Source deploys built in the cloud | Reproducible job images |
| Record the running image digest before deploying | A known rollback target |
| Guarded patch scripts for code and SQL views | Require anchor text to match exactly once, back up, compile or test-read, restore on failure |
| Preserve grants and keep a backup view | Schema changes do not silently remove access |
| Job settings through environment variables | Change recipients, live channels or lookback without code edits |
| Parallel run when migrating a checker from a script to a cloud job | Compare old and new behaviour before retiring the script |

## Recommended improvements (not documented as implemented)

- Infrastructure and schedules defined as code, with review.
- Automated tests and a deployment pipeline for jobs and views.
- Least-privilege service identities per workload.
- Consolidated orchestration with dependency awareness across the three schedulers.
