# Flow B: marketplaces

**Channels:** six marketplace channel programmes live (referred to here as Marketplace A to F)
**Order creation:** API-driven, after human approval
**State on 23 November 2026:** live

```mermaid
flowchart TB
    accTitle: Flow B architecture
    accDescr: Flow B normalises marketplace purchase orders, validates them, requests human approval and punches approved orders through the EasyEcom API.

    MK["Marketplace sources<br/>Marketplace A to F"]:::external
    ING["Collectors and feeds"]
    OPS(["Approver"]):::human
    EE["EasyEcom API"]:::external

    subgraph SF["Snowflake"]
        LAND[("Per-channel landing tables")]
        RAW["PO_RAW<br/>one row per PO line"]
        REF[("SKU mapper, product master,<br/>zone and customer references,<br/>tax registration check log")]
        LIVE["Validation Engine<br/>live view"]
        SNAP[("Validation snapshot<br/>refreshed every 15 minutes<br/>in operating hours")]
        TOK[("Approval tokens")]
        ORD[("Order copy from API")]
    end

    NOTIFY["Notify job<br/>four runs a day"]
    SVC["Approval service<br/>confirmation page"]
    CHECK["Punch alert job<br/>quantities and line items"]
    TRACK["Dashboard and PO tracking sheet"]

    MK --> ING --> LAND --> RAW --> LIVE
    REF --> LIVE
    LIVE --> SNAP --> NOTIFY
    NOTIFY <-->|"skip tokened POs,<br/>create PENDING token"| TOK
    NOTIFY -->|"Ready or Exception email"| OPS
    OPS -->|"open link, confirm"| SVC
    SVC <-->|"check and resolve token"| TOK
    SNAP --> SVC
    SVC -->|"Punch: create order"| EE
    EE -->|"hourly order sync"| ORD
    ORD --> CHECK
    RAW --> CHECK
    ORD --> TRACK
    SNAP --> TRACK
    CHECK -->|"on difference"| ALERT["Alert email to operations"]

    classDef external fill:#f4f4f4,stroke:#666,stroke-dasharray:5 3,color:#111
    classDef human fill:#fff3cd,stroke:#8a6d1d,color:#111
```

## The life of one PO

1. A collector or feed writes PO lines to the channel's landing table.
2. `PO_RAW` derives comparable figures for every line: cost before tax, price with tax and total value.
3. The Validation Engine runs checks and resolves zone, warehouse and customer. A snapshot is refreshed every 15 minutes during operating hours.
4. At one of four daily runs, the notify job emails the PO once, with a token.
5. An approver opens Punch or Reject and confirms.
6. On Punch, the approval service creates the order through the EasyEcom API.
7. A scheduled sync brings the order back, and a punch alert job compares it with the PO.

## Marketplace ingestion

| Source type | Handling |
|---|---|
| Seller or vendor portals | Browser-based collectors as cloud jobs, on channel-specific schedules |
| Email feed | Messages selected by subject, parsed into a feed table |
| Pipeline-loaded shipments and files | Loaded by the managed pipeline service |

Eligibility rules apply before a PO can be announced. For example, draft shipments without items or scheduled collection and delivery dates are held back, so they never reach an approver. The channel must also be enabled in configuration.

## Normalisation into `PO_RAW`

`PO_RAW` is a view that gives every channel the same line shape: channel, PO identity and date, channel SKU and mapped SKU, quantity, MRP, pre-tax unit cost, tax rate, landing price, value, location, relevant dates and an excess-line marker.

The central rule is that **source prices mean different things per channel**:

| What the source price represents | Pre-tax unit cost | Landing price |
|---|---|---|
| Tax-inclusive PO price | price ÷ (1 + tax rate) | the PO price |
| Pre-tax price (whatever the column is called) | the source value | source value × (1 + tax rate) |
| Transfer price on a stock movement | as sourced | as sourced |

```text
landing price = round(unit cost × (1 + g), 2)
line value    = round(quantity × unit cost × (1 + g), 2)
```

`g` is the tax rate, taken from the SKU mapper. The order API receives the **pre-tax** unit cost and adds tax itself.

## SKU mapping

Channel SKU codes are matched to internal SKUs through a validity-dated mapper, with a preferred-row marker and a secondary join on the brand's own SKU. An unmatched line is marked `NOT_MAPPED`.

## Business validation

MRP, line price, PO tolerance, tax registration, minimum order value, warehouse and customer resolution are covered in [the Validation Engine](07-validation-engine.md). Some stock-transfer and hub-style channels are exempt from specific checks.

## Scheduled notifications

Each notify run:

1. reads the validation snapshot over a short lookback window,
2. drops every PO that already has an approval token for its channel,
3. groups the remaining orders as **Ready to Punch** or **Exceptions**,
4. creates a `PENDING` token with Punch and Reject links for each PO,
5. sends one email per channel and category to a configured recipient list.

Exception cards state why the PO is an exception and show actual against expected values. Ready emails also offer Punch All and Reject All; each PO is still processed on its own, so one failure does not block the others.

## Punch, reject and verification

| Step | Behaviour |
|---|---|
| Link opened | Confirmation page only |
| Punch confirmed | Token is looked up; PO lines, zone, warehouse and customer are read from the snapshot; an authenticated API call creates the order; the token becomes `PUNCHED`; recipients are told who punched |
| Same token used again | Refused as already resolved |
| Reject confirmed | The token is marked rejected and no order is created from it |
| After punch | Orders sync back on a schedule; quantities and line items are compared with the PO and differences are alerted |

Automated post-punch verification compares quantities and line items. The first order on any new channel or changed price rule is also checked by hand.

## First punch on a new path

Punch the smallest PO first; confirm warehouse, billing and shipping customer and order count; compare the total with the PO value; confirm the unit price is pre-tax; only then process the rest.

Details: [Human approval](08-human-in-the-loop-approval.md)
