-- Line checks, order-level aggregates and routing.

CREATE VIEW order_totals AS
SELECT po_number,
       coalesce(sum(value_minor) FILTER (WHERE NOT is_excess), 0) AS order_value_minor,
       coalesce(sum(landing_minor * quantity) FILTER (
           WHERE NOT is_excess AND expected_minor IS NOT NULL), 0) AS actual_minor,
       coalesce(sum(expected_minor * quantity) FILTER (
           WHERE NOT is_excess AND expected_minor IS NOT NULL), 0) AS expected_total_minor
FROM priced_line
GROUP BY po_number;

CREATE VIEW order_tolerance AS
SELECT t.po_number, t.order_value_minor,
       CASE
           WHEN t.expected_total_minor = 0 THEN 'NOT_CHECKED'
           -- Cross-multiplied so percentages never need division.
           WHEN t.actual_minor >= t.expected_total_minor THEN
               CASE WHEN (t.actual_minor - t.expected_total_minor) * 10000
                         <= p.max_over_bp * t.expected_total_minor
                    THEN 'PASS' ELSE 'FAIL' END
           WHEN (t.expected_total_minor - t.actual_minor) * 10000
                    <= p.max_short_bp * t.expected_total_minor
                AND t.expected_total_minor - t.actual_minor <= p.max_short_minor
               THEN 'PASS'
           ELSE 'FAIL'
       END AS tolerance_status,
       if(t.order_value_minor < p.minimum_order_minor, 'FAIL', 'PASS') AS mov_status
FROM order_totals AS t
CROSS JOIN validation_policy AS p;

CREATE VIEW line_validation AS
SELECT l.po_number, l.line_no, l.channel_sku,
       CASE WHEN l.internal_sku IS NULL THEN 'NOT_MAPPED' ELSE 'MAPPED' END AS mapping_status,
       CASE
           WHEN l.internal_sku IS NULL OR l.mrp_minor IS NULL THEN 'NOT_CHECKED'
           WHEN l.mrp_minor IS DISTINCT FROM l.master_mrp_minor THEN 'FAIL'
           ELSE 'PASS'
       END AS mrp_status,
       CASE
           WHEN l.is_excess THEN 'PASS'
           WHEN l.expected_minor IS NULL OR l.landing_minor IS NULL THEN 'NOT_CHECKED'
           WHEN abs(l.landing_minor - l.expected_minor) <= p.line_tolerance_minor THEN 'PASS'
           WHEN t.tolerance_status = 'PASS' THEN 'PASS'
           ELSE 'FAIL'
       END AS price_status,
       l.landing_minor, l.expected_minor
FROM priced_line AS l
JOIN order_tolerance AS t USING (po_number)
CROSS JOIN validation_policy AS p;

-- A location resolves only when every directory row agrees on one zone.
CREATE VIEW unambiguous_zone AS
SELECT upper(location) AS location, min(upper(zone)) AS zone
FROM zone_directory
GROUP BY upper(location)
HAVING count(DISTINCT upper(zone)) = 1;

CREATE VIEW order_validation AS
WITH line_flags AS (
    SELECT po_number,
           bool_or(mapping_status = 'NOT_MAPPED') AS has_unmapped,
           bool_or(mrp_status = 'FAIL') AS has_mrp_fail,
           bool_or(price_status = 'FAIL') AS has_price_fail
    FROM line_validation
    GROUP BY po_number
), checks AS (
    SELECT h.po_number, t.order_value_minor, t.tolerance_status, t.mov_status,
           CASE
               WHEN h.tax_registration_on_po IS NULL OR z.registration_id IS NULL
                   THEN 'NOT_CHECKED'
               WHEN h.tax_registration_on_po = z.registration_id THEN 'PASS'
               ELSE 'FAIL'
           END AS registration_status,
           z.warehouse, h.customer_id,
           f.has_unmapped, f.has_mrp_fail, f.has_price_fail
    FROM po_header AS h
    JOIN order_tolerance AS t USING (po_number)
    JOIN line_flags AS f USING (po_number)
    LEFT JOIN unambiguous_zone AS u ON u.location = upper(h.ship_to)
    LEFT JOIN zone_profile AS z ON z.zone = u.zone
)
SELECT po_number, order_value_minor, tolerance_status, mov_status,
       registration_status, warehouse,
       CASE WHEN has_unmapped OR has_mrp_fail OR has_price_fail
                 OR tolerance_status = 'FAIL' OR mov_status = 'FAIL'
                 OR registration_status = 'FAIL'
                 OR warehouse IS NULL OR coalesce(customer_id, '') = ''
            THEN 'EXCEPTION' ELSE 'READY' END AS route
FROM checks;
