# Flow A: quick commerce

**Channels:** Blinkit, Zepto, Swiggy Instamart, BigBasket
**Order creation:** operations staff punch original POs by hand
**State on 23 November 2026:** running on schedule

Flow A's job is not to create the original order. It checks what the channel ordered against what EasyEcom holds, and emails what is wrong.

```mermaid
flowchart TB
    accTitle: Flow A architecture
    accDescr: Flow A compares quick-commerce purchase orders with orders punched manually in EasyEcom and emails exceptions.

    QC["Blinkit, Zepto,<br/>Swiggy Instamart, BigBasket"]:::external
    PUNCH(["Operations team<br/>punches by hand"]):::human
    ING["Channel ingestion"]
    EE["EasyEcom"]:::external

    subgraph SF["Snowflake"]
        EXPECTED[("Expected lines<br/>what the channel ordered")]
        PUNCHED[("Punched lines<br/>API copy first,<br/>pipeline copy as fallback")]
        MAP[("Dated SKU mapper")]
        CMP["Expected vs punched<br/>comparison"]
        VALID["Validation of new POs"]
    end

    subgraph MAIL["Notification jobs, with logs that suppress repeats"]
        M2["Mismatch"]
        M3["Not punched"]
        M1["Exceptions"]
        M4["All-PO summary"]
    end

    INBOX(["Operations inbox"]):::human

    QC --> ING --> EXPECTED
    PUNCH --> EE -->|"order sync"| PUNCHED
    EXPECTED --> CMP
    PUNCHED --> CMP
    PUNCHED --> VALID
    MAP --> CMP
    MAP --> VALID
    CMP --> M2
    CMP --> M3
    VALID --> M1
    VALID --> M4
    M2 --> INBOX
    M3 --> INBOX
    M1 --> INBOX
    M4 --> INBOX

    classDef external fill:#f4f4f4,stroke:#666,stroke-dasharray:5 3,color:#111
    classDef human fill:#fff3cd,stroke:#8a6d1d,color:#111
```

## Sources and data processing

| Input | Role |
|---|---|
| Channel PO data (portal exports, portal API, mails) | Source of the **expected lines**, the channel's own record of every order |
| EasyEcom order data | Builds the **punched lines**. The API copy is primary and the pipeline-loaded copy is only a fallback |
| Dated SKU mapper | Judges each PO with the mapping in force on its own date |

Flow A does not use Flow B's `PO_RAW`. Channel-specific preparation includes excluding POs that a channel marks as internal references, treating spelling variants of a channel name as one channel, and using channel-supplied facility data instead of free-text addresses where available.

## Expected against punched

The comparison produces one result per PO line and a PO-level roll-up.

- To count as matched, the **units shipped and cancelled must together account for the ordered quantity**.
- Matching is judged SKU by SKU, so an excess on one SKU cannot hide a shortfall on another.
- An order that appears in both open and shipped states is not double counted.
- If the whole PO shows up twice, it is reported as over-punched.
- Some orders must be located by PO number because they are recorded differently in the order system.

```text
expected:  SKU-DEMO-001 x 40   SKU-DEMO-002 x 60
punched :  SKU-DEMO-001 x 40   SKU-DEMO-002 x 48 shipped + 0 cancelled
result  :  SKU-DEMO-002 mismatch (12 units unaccounted for)
```

## Exception detection and notification

| Email | Raised when |
|---|---|
| Exceptions | A new PO has an MRP, price, tax registration, SKU mapping or minimum order value problem |
| Mismatch | Quantity or SKU differs between expected and punched lines, or a SKU is not in the mapper |
| Not punched | A PO is in the channel's data but absent from EasyEcom |
| All-PO summary | Clean POs of the day |

The exceptions email also carries Punch and Cancel actions served by a separate Flow A approval service. Original Flow A POs are punched by operations.

## Rules that protect the inbox

| Rule | Reason |
|---|---|
| Only new POs are announced; earlier records are baselined at rollout | Keeps notifications limited to new work |
| Notification and summary logs are checked before sending | Prevents repeat emails |
| A later change to a rule input must not re-raise an already-mailed PO | A mapper edit should not rewrite history |
| A load guard holds the mismatch email when source data looks half loaded | Prevents false alarms from partial loads |
| Stock is mentioned only when it is below the PO quantity | Keeps the email actionable |

## Amended POs

Revisions from these channels leave the manual path and go through the [amended PO workflow](06-amended-po-workflow.md), which does punch from the system after approval. For one channel, appearing in a Flow A exception is also the trigger that saves the baseline version used to detect later amendments.
