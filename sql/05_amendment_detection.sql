-- Classify each revision against the one before it.

CREATE TABLE po_revision_line (
    po_number VARCHAR, version INTEGER, sku VARCHAR, quantity BIGINT,
    price_minor BIGINT, mrp_minor BIGINT, expiry DATE
);

CREATE VIEW revision_change AS
WITH fingerprint AS (
    -- One canonical string per version, so added or removed lines also count.
    SELECT po_number, version,
           string_agg(concat_ws(':', sku, quantity, price_minor, mrp_minor), '|'
                      ORDER BY sku, quantity, price_minor, mrp_minor) AS content,
           max(expiry) AS expiry
    FROM po_revision_line
    GROUP BY po_number, version
), compared AS (
    SELECT *,
           lag(content) OVER w AS previous_content,
           lag(expiry) OVER w AS previous_expiry
    FROM fingerprint
    WINDOW w AS (PARTITION BY po_number ORDER BY version)
)
SELECT po_number, version,
       CASE
           WHEN version = 0 THEN 'BASELINE'
           WHEN previous_content IS NULL THEN 'NO_BASELINE'
           WHEN content <> previous_content THEN 'MATERIAL'
           WHEN expiry IS DISTINCT FROM previous_expiry THEN 'EXPIRY_ONLY'
           ELSE 'UNCHANGED'
       END AS change_type
FROM compared;
