# Business problem

This page frames the problem from the responsibilities the documented system carries. It does not claim measurements of how the process performed before automation.

## Fragmented PO sources

A brand selling through many channels receives POs in many forms:

- seller portals that must be read with a browser-based collector,
- channel APIs,
- emails, some identified only by subject line, some carrying PDF attachments,
- exports delivered through a managed data pipeline,
- a manually prepared periodic file for one programme.

Each source has its own column names, identifiers, schedule and failure modes. Some days a low-volume channel has no POs at all, which a monitor must not mistake for an outage.

## Validation that depends on shared reference data

Before an order is created, someone needs to know:

| Question | Reference needed |
|---|---|
| Which internal product is this channel SKU? | A dated SKU mapping |
| Is the printed MRP right? | Product master |
| Is the unit price consistent with the agreed margin and tax? | Mapping margin and tax rate |
| Does the tax registration on the PO match the shipping zone? | Registration record per zone |
| Is the order large enough to ship? | Minimum order value rule |
| Which warehouse and which customer record should the order use? | Location, zone and customer references |

When these checks are manual, each is a separate lookup, and a stale or missing reference row is easy to miss.

## Operational coordination

- Several people receive the same notification, so the system must stop the same email link from creating an order twice and must report who acted.
- Rule inputs change over time (a SKU is renamed, a warehouse is renamed). Old POs should not be re-judged or re-announced because today's reference data differs.
- Exceptions need an explanation, not only a flag.

## Fulfilment tracking

Creating an order is not the end of the process. The team needs to know whether an order exists for each PO, whether its quantities and SKUs match, and whether a revision arrived afterwards. The order system's data returns with delay, can be split across several invoices, and can differ between copies loaded by different routes.

Fulfilment itself happens in the order-management system and warehouses. This platform observes it through synced order data; it does not run warehouse operations.

Next: [System architecture](03-system-architecture.md)
