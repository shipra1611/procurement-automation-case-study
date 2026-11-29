-- Temporal ("as of PO date") mapping join and price derivation.

-- Exact round-half-up division for non-negative integers: no floating point.
CREATE MACRO half_up(num, den) AS (2 * (num) + (den)) // (2 * (den));

CREATE VIEW mapped_line AS
SELECT h.po_number, h.channel, h.po_date, p.price_basis,
       l.line_no, l.channel_sku, l.quantity, l.mrp_minor,
       l.source_price_minor, l.is_excess,
       m.internal_sku, m.margin_bp, m.tax_bp
FROM po_line AS l
JOIN po_header AS h USING (po_number)
JOIN channel_profile AS p USING (channel)
LEFT JOIN sku_mapping AS m
       ON m.channel = h.channel
      AND m.channel_sku = l.channel_sku
      AND h.po_date >= m.valid_from
      AND (m.valid_to IS NULL OR h.po_date <= m.valid_to)
-- Validity is filtered in the join, then candidates are ranked per PO line.
QUALIFY row_number() OVER (
    PARTITION BY h.po_number, l.line_no
    ORDER BY m.preferred DESC NULLS LAST, m.valid_from DESC NULLS LAST, m.internal_sku
) = 1;

CREATE VIEW priced_line AS
WITH costed AS (
    SELECT *,
           CASE price_basis
               WHEN 'TAX_INCLUSIVE' THEN half_up(source_price_minor * 10000, 10000 + tax_bp)
               ELSE CASE WHEN tax_bp IS NOT NULL THEN source_price_minor END
           END AS unit_cost_minor
    FROM mapped_line
)
SELECT c.*,
       half_up(c.unit_cost_minor * (10000 + c.tax_bp), 10000) AS landing_minor,
       half_up(c.quantity * c.unit_cost_minor * (10000 + c.tax_bp), 10000) AS value_minor,
       half_up(pm.mrp_minor * (10000 - c.margin_bp), 10000) AS expected_minor,
       pm.mrp_minor AS master_mrp_minor
FROM costed AS c
LEFT JOIN product_master AS pm USING (internal_sku);
