"""Tests for reconciliation, amendment detection and the atomic claim."""

from __future__ import annotations

from sql_demo import SQL_DIR, connect


def test_reconciliation_respects_grain():
    con = connect("04_order_reconciliation.sql")
    con.execute("INSERT INTO ordered_qty VALUES"
                " ('PO1','A',40), ('PO1','B',60), ('PO1','C',5)")
    # Invoice I1 retrieved twice; one order carries two invoices.
    con.execute("""INSERT INTO invoice_pull VALUES
        ('I1','2030-01-01 10:00','O1','PO1',10000),
        ('I1','2030-01-01 11:00','O1','PO1',10000),
        ('I2','2030-01-01 11:00','O1','PO1',10000)""")
    con.execute("""INSERT INTO invoice_line VALUES
        ('I1','2030-01-01 10:00','A',10,0),
        ('I1','2030-01-01 11:00','A',30,0),
        ('I2','2030-01-01 11:00','A',6,4),
        ('I2','2030-01-01 11:00','B',48,0),
        ('I2','2030-01-01 11:00','Z',1,0)""")
    assert con.execute(
        "SELECT orders, invoices, total_minor FROM po_order_summary"
    ).fetchone() == (1, 2, 10000)
    status = dict(con.execute("SELECT sku, status FROM sku_reconciliation").fetchall())
    assert status == {
        "A": "MATCHED",
        "B": "QUANTITY_MISMATCH",
        "C": "NOT_PUNCHED",
        "Z": "UNEXPECTED_SKU",
    }


def test_amendment_classification():
    con = connect("05_amendment_detection.sql")
    con.execute("""INSERT INTO po_revision_line VALUES
        ('PO1',0,'A',40,37500,50000,'2030-02-01'),
        ('PO1',1,'A',40,37500,50000,'2030-02-08'),
        ('PO1',2,'A',36,37500,50000,'2030-02-08'),
        ('PO1',3,'A',36,37500,50000,'2030-02-08'),
        ('PO1',4,'A',36,37500,50000,'2030-02-08'),
        ('PO1',4,'B',1,100,200,'2030-02-08'),
        ('PO2',2,'A',1,100,200,'2030-02-08')""")
    rows = con.execute("SELECT po_number, version, change_type FROM revision_change").fetchall()
    assert {(po, version): kind for po, version, kind in rows} == {
        ("PO1", 0): "BASELINE",
        ("PO1", 1): "EXPIRY_ONLY",
        ("PO1", 2): "MATERIAL",
        ("PO1", 3): "UNCHANGED",
        ("PO1", 4): "MATERIAL",
        ("PO2", 2): "NO_BASELINE",
    }


def test_claim_succeeds_once_per_order():
    con = connect()
    con.execute("CREATE TABLE approval_token"
                " (token VARCHAR, po_number VARCHAR, status VARCHAR, decided_by VARCHAR)")
    con.execute("INSERT INTO approval_token VALUES"
                " ('t1','PO1','PENDING',NULL), ('t2','PO1','PENDING',NULL)")
    claim = (SQL_DIR / "06_approval_claim.sql").read_text(encoding="utf-8")

    def run(token: str) -> list[tuple]:
        return con.execute(claim, {"token": token, "actor": "approver-1"}).fetchall()

    assert run("t1") == [("t1", "PO1")]
    assert run("t1") == []
    assert run("t2") == []
