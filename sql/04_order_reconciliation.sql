-- Reconcile PO quantities with synced orders, respecting dataset grain:
-- retrievals repeat per invoice, and one order may carry several invoices.

CREATE TABLE ordered_qty (po_number VARCHAR, sku VARCHAR, quantity BIGINT);
CREATE TABLE invoice_pull (
    invoice_ref VARCHAR, retrieved_at TIMESTAMP, order_ref VARCHAR,
    po_number VARCHAR, order_total_minor BIGINT
);
CREATE TABLE invoice_line (
    invoice_ref VARCHAR, retrieved_at TIMESTAMP, sku VARCHAR,
    shipped BIGINT, cancelled BIGINT
);

CREATE VIEW latest_invoice AS
SELECT * FROM invoice_pull
QUALIFY row_number() OVER (PARTITION BY invoice_ref ORDER BY retrieved_at DESC) = 1;

-- The order total repeats on each invoice, so take it once per order.
CREATE VIEW po_order_summary AS
WITH per_order AS (
    SELECT po_number, order_ref, max(order_total_minor) AS order_total_minor,
           count(*) AS invoices
    FROM latest_invoice
    GROUP BY po_number, order_ref
)
SELECT po_number, count(*) AS orders, sum(invoices) AS invoices,
       sum(order_total_minor) AS total_minor
FROM per_order
GROUP BY po_number;

CREATE VIEW sku_reconciliation AS
WITH punched AS (
    SELECT i.po_number, l.sku, sum(l.shipped + l.cancelled) AS units
    FROM latest_invoice AS i
    JOIN invoice_line AS l USING (invoice_ref, retrieved_at)
    GROUP BY i.po_number, l.sku
), ordered AS (
    SELECT po_number, sku, sum(quantity) AS units
    FROM ordered_qty
    GROUP BY po_number, sku
)
SELECT po_number, sku,
       o.units AS ordered_units, p.units AS punched_units,
       CASE
           WHEN o.units IS NULL THEN 'UNEXPECTED_SKU'
           WHEN p.units IS NULL THEN 'NOT_PUNCHED'
           WHEN p.units = o.units THEN 'MATCHED'
           ELSE 'QUANTITY_MISMATCH'
       END AS status
FROM ordered AS o
FULL OUTER JOIN punched AS p USING (po_number, sku);
