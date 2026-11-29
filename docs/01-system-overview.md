# System overview

> Historical snapshot: this case study describes the system as documented on **23 November 2026**. It does not describe the system's current state.

## What the platform does

The platform takes purchase orders (POs) that arrive from many sales channels, brings them into Snowflake, checks them against business reference data, tells the operations team what needs attention and, for marketplace channels, creates the order in the order-management system (EasyEcom) after a person approves it.

## Objectives

| Objective | How the design addresses it |
|---|---|
| One place to see POs from different sources | Each channel has its own ingestion route that ends in a Snowflake landing table |
| Consistent checks before an order is created | A SQL Validation Engine computes every check side by side per PO line |
| People stay in control of order creation | Email actions only take effect after a second, explicit confirmation by a person |
| Avoid repeated notifications | Token and notification logs record what has already been sent |
| Know what was actually punched | Orders are synced back from the EasyEcom API and compared with the PO |

## Workflows

| Workflow | Channels | Who creates the order | State on 23 November 2026 |
|---|---|---|---|
| [Flow A](04-flow-a.md) | Quick commerce: Blinkit, Zepto, Swiggy Instamart, BigBasket | Operations, by hand | Running on schedule |
| [Flow B](05-flow-b.md) | Marketplaces | The system, after human approval | Live for six marketplace channel programmes |
| [Amended PO](06-amended-po-workflow.md) | Revised POs from the four quick-commerce channels | The system, after human approval | Running on schedule |
| [Customer Master](09-customer-master-resolution.md) | Cross-cutting | Does not create orders or customers | Python process in shadow mode |

The platform covers **eleven procurement channels**. Separate programmes of one retailer are tracked as distinct channel values, so a count of values can differ from the channel count. Two marketplace channel values are handled by the data layer and were not enabled for notifications at the snapshot.

## Major components

| Component | Responsibility |
|---|---|
| Collectors | Python jobs and scripts that fetch POs from portals, APIs, email and files |
| Landing tables | Raw data, one area per channel |
| `PO_RAW` | Flow B's unified view: one row per PO line with comparable price, tax and value |
| Expected-line views | Flow A's picture of what each channel ordered |
| Validation Engine | SQL views that produce check statuses, warehouse routing and customer lookup |
| Validation snapshot | A scheduled copy of validation results, read by notifications and approval pages |
| Notification jobs | Email Ready and Exception POs, mismatches, unpunched POs and summaries |
| Approval services | Web pages that confirm a decision and call the order API |
| Order sync | Brings EasyEcom orders back into Snowflake |
| Operational Tracking | Dashboard, PO tracking sheet, punch alerts and logs |

## How the workflows interact

- Flow A and Flow B share reference data, validation concepts, Snowflake and cloud scheduling, but they are **different architectures**. In Flow B, validated lines from `PO_RAW` lead to API order creation. Flow A is built on order data synced from EasyEcom plus the channels' expected lines, and its original POs are punched by people.
- The amended PO workflow reruns the ingest, validate, notify and approve chain on versioned revisions.
- The Customer Master resolver sits beside the Validation Engine. It writes answers to a shadow table that no live workflow reads. Live flows still use a manually maintained customer directory.

Next: [Business problem](02-business-problem.md)
