-- Independently written demonstration schema (DuckDB). All names are generic.
-- Money is stored in integer minor units; percentages in basis points.

CREATE TABLE channel_profile (channel VARCHAR PRIMARY KEY, price_basis VARCHAR);

CREATE TABLE po_header (
    po_number VARCHAR PRIMARY KEY, channel VARCHAR, po_date DATE,
    ship_to VARCHAR, tax_registration_on_po VARCHAR, customer_id VARCHAR
);

CREATE TABLE po_line (
    po_number VARCHAR, line_no INTEGER, channel_sku VARCHAR, quantity BIGINT,
    mrp_minor BIGINT, source_price_minor BIGINT, is_excess BOOLEAN,
    PRIMARY KEY (po_number, line_no)
);

CREATE TABLE sku_mapping (
    channel VARCHAR, channel_sku VARCHAR, internal_sku VARCHAR,
    margin_bp BIGINT, tax_bp BIGINT, valid_from DATE, valid_to DATE,
    preferred BOOLEAN
);

CREATE TABLE product_master (internal_sku VARCHAR PRIMARY KEY, mrp_minor BIGINT);
CREATE TABLE zone_directory (location VARCHAR, zone VARCHAR);
CREATE TABLE zone_profile (zone VARCHAR PRIMARY KEY, warehouse VARCHAR, registration_id VARCHAR);

CREATE TABLE validation_policy (
    line_tolerance_minor BIGINT, max_over_bp BIGINT, max_short_bp BIGINT,
    max_short_minor BIGINT, minimum_order_minor BIGINT
);
