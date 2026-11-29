# Impact and contribution

## Documented impact

These statements describe the system as of 23 November 2026.

| Fact | Detail |
|---|---|
| Channel coverage | Eleven procurement channels |
| Marketplace automation | Flow B live for six marketplace channel programmes |
| Quick-commerce control | Flow A and the amended PO workflow running on schedule |
| Validation availability | Scheduled validation snapshots |
| Order execution | API-driven order creation after human approval |
| Human oversight | Confirmation step, token tracking and who-punched notifications |
| Next-generation resolver | Customer Master running in shadow mode |

No figures for time saved, error reduction, uptime, latency or money are claimed.

## My contribution

I worked on **building and operating** the workflows, integrations, validation logic, automation and supporting infrastructure described here.

| Area | Examples of the work involved |
|---|---|
| Workflows | Flow A, Flow B, amended PO processing, approval flow |
| Integrations | Channel ingestion, EasyEcom order creation and sync, spreadsheet and mail integration |
| Validation | SQL checks for price, tax, mapping, order value and routing |
| Automation | Scheduled jobs, notifications, tracking and alerts |
| Infrastructure | Cloud Run jobs and services, schedules, secrets usage, Snowflake tasks |
| Operations | Troubleshooting, safe change patterns and runbooks |

## Boundaries of that contribution

- Pipeline ownership and business decisions sat with others in the company. Rules such as margins, tolerances, exemptions and routing are business decisions.
- Operations staff received notifications, made punch decisions and punched Flow A orders.
- Snowflake, Google Cloud, EasyEcom, the data-pipeline service and channel platforms are third-party systems that I integrated with and did not build.
- This was one part of the company's technology, not its whole stack, and not every component was mine alone.

## About this repository

The diagrams and documents are an independently written, sanitised description. The code in `examples/` was written for this case study with fictional data and is **not** the production implementation.
