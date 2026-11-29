-- RECOMMENDED PATTERN, not a description of the production service:
-- claim a token with one conditional UPDATE instead of read-then-write.
-- Zero returned rows means the caller must not create an order.
--
-- Under snapshot isolation, two sessions claiming *different* tokens of the
-- same PO can both pass the NOT EXISTS test (write skew). A complete solution
-- also needs a unique key on the active claim per PO, or serialisation.

UPDATE approval_token AS t
SET status = 'APPROVED', decided_by = $actor
WHERE t.token = $token
  AND t.status = 'PENDING'
  AND NOT EXISTS (
      SELECT 1 FROM approval_token AS other
      WHERE other.po_number = t.po_number
        AND other.token <> t.token
        AND other.status IN ('APPROVED', 'PUNCHED')
  )
RETURNING t.token, t.po_number;
