# Human-in-the-loop approval

Flow B and the amended PO workflow create orders through an API, but only after a person decides. Validation informs the decision; it does not replace it.

```mermaid
sequenceDiagram
    accTitle: Human approval sequence for Flow B
    accDescr: A PO is emailed once with a token, confirmed by a person, punched through the API and checked after order sync.
    autonumber
    participant S as Validation snapshot
    participant N as Notify job
    participant T as Token store
    actor A as Approver
    participant V as Approval service
    participant E as EasyEcom API (external)

    N->>S: Read recent validated POs
    N->>T: Exclude POs that already have a token
    N->>T: Create PENDING token
    N->>A: Email checks with Punch and Reject links
    A->>V: Open link
    V-->>A: Confirmation page (nothing changes yet)
    A->>V: Confirm
    V->>T: Look up token
    alt Token already PUNCHED
        V-->>A: Already resolved, no action taken
    else Confirmed Punch
        V->>S: Read lines, zone, warehouse and customer
        V->>E: Create order with pre-tax unit cost
        E-->>V: Order accepted
        V->>T: Mark PUNCHED
        V-->>A: Email all recipients the result and who punched
    else Confirmed Reject
        V->>T: Mark rejected
    end
    Note over E,N: Later, scheduled jobs sync orders and compare quantities and line items
```

## Notification workflow

- Scheduled jobs email Ready and Exception POs to a configured set of recipients.
- Each Flow B PO gets one token row recording channel, PO, status and creation time.
- A PO with a token is not emailed again, even if its data is corrected later.
- Exception cards explain the failing check with actual and expected values.

## Approval tokens

The Punch and Reject links carry the token. Documented statuses are `PENDING`, `PUNCHED` and rejected.

| Behaviour | Documented detail |
|---|---|
| Confirmation | Opening a link changes nothing; the person must confirm |
| Punch | Reads the PO and routing from the snapshot, calls the order API, marks the token `PUNCHED`, notifies all recipients with who punched |
| Reject | Resolves the token as rejected without creating an order from it |
| Repeat click | A `PUNCHED` token answers that it is already resolved and takes no action |
| Batch | Punch All processes each PO independently |

## Duplicate-action protection and its scope

The guard is **scoped to the token, not the PO**. Re-sending a notification therefore follows a runbook:

1. Refresh the snapshot and confirm the data is correct.
2. Confirm the PO has no punched token and no existing order.
3. Delete only the `PENDING` tokens, which disables the old links.
4. Run the notify job again and tell recipients the earlier email is dead.

The dashboard can also initiate a punch. Enforcing uniqueness per PO across every entry point is listed under recommended hardening.

## What the demonstration does differently

[`approval_workflow.py`](../examples/approval_workflow.py) is a teaching model. It is **not** the production service.

| Demo behaviour | In the documented system? |
|---|---|
| `PENDING`, `PUNCHED`, `REJECTED` | Yes |
| Explicit `APPROVED` state between decision and confirmed order | No, a modelling addition |
| Same token cannot punch twice | Yes |
| Order-level guard across different tokens | No, recommended improvement |
| Check for an existing order before retrying | Related to a manual runbook step; automating it is a recommendation |
| Lock around state transitions | No claim about production; added so the demo is safe under concurrent clicks |

```python
flow = ApprovalWorkflow(InMemoryOrderGateway())
token = flow.issue("DEMO-PO-0001").token
flow.approve(token, "approver-1")   # PENDING  -> APPROVED
flow.punch(token)                   # APPROVED -> PUNCHED
flow.punch(token)                   # raises DuplicateActionError
```

## Recommended hardening (not documented as implemented)

- Enforce one live order per PO at the service and data layers.
- Reserve the token atomically before calling the order API.
- Give links an expiry and bind actions to a signed-in approver.
- Reconcile automatically when an API response is lost.
