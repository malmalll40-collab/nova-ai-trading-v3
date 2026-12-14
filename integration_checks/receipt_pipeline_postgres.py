"""Temporary tables in the disposable CI PostgreSQL instance only."""
from unittest.mock import patch
import psycopg
import nova_research_receipts as r


def main():
    # Bind exclusively to loopback. No remote credentials or real evidence.
    with psycopg.connect(host="127.0.0.1", port=5432, user="nova_ci",
                         password="local_ci_only", dbname="nova_research") as conn:
        lanes = tuple((k, "pg_temp.sample_" + k, d) for k, _, d in r.LANES)
        for _, table, d in lanes:
            conn.execute(f"CREATE TEMP TABLE {table} ({d} date, digest text, packed bytea)")
        conn.execute("""
            WITH src AS (SELECT convert_to(jsonb_build_object('reports',
                jsonb_object_agg(m,jsonb_build_object('eligible_history_count',230,
                  'panel_count',400,'rows',jsonb_build_array())))::text,'UTF8') AS packed
                FROM unnest(ARRAY['KOSPI','KOSDAQ']) AS markets(m))
            INSERT INTO pg_temp.sample_atr SELECT current_date-1,encode(sha256(packed),'hex'),packed FROM src
        """)
        conn.commit()
        with patch.object(r, "LANES", lanes):
            with patch.object(r, "_batch", wraps=r._batch) as batch:
                result = r.inventory(conn)
                assert batch.call_count == 1
                assert conn.execute("SHOW transaction_read_only").fetchone() == ("on",)
            assert result["lanes"][0]["eligible"] == 460
            assert all(row["state"] == "EMPTY" for row in result["lanes"][1:])
            # Assert that the fast path itself completes, even if fallback works.
            assert r._batch(conn)["atr"][1] == (True, 460, 800, 0)
            conn.rollback()
            with patch.object(r, "LANES", lanes[:-1] + (("rre","pg_temp.absent","entry_day"),)):
                other = r.inventory(conn)
            assert other["lanes"][:-1] == result["lanes"][:-1]
            assert other["lanes"][-1]["state"] == "UNAVAILABLE"
            assert other["lanes"][-1]["count"] is None
            assert conn.execute("SHOW transaction_read_only").fetchone() == ("on",)
    print("RECEIPT_PIPELINE_OK")


if __name__ == "__main__":
    main()
