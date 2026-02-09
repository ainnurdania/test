import datetime
import polars as pl
from sqlalchemy import create_engine, text

from app.db.db_manager import DBTableManager
from app.processor.alleviate_processor import AlleviateProcessor

target_engine = create_engine("postgresql+psycopg2://postgres:jh1jdXWh4ou6EburOoyFa6mhlg9uPEHVtGtjmQcQRVEpV3qUgzpqMVoBXmhvVsMs@54.251.131.232:5432/myttem-analytics-db")

# --------------------------------------------------
# Generic loader
# --------------------------------------------------
def load(df, table, engine):
    if df.is_empty():
        print(f"[SKIP] {table} empty")
        return

    with engine.begin() as conn:
        conn.execute(text(f'DROP TABLE IF EXISTS "{table}"'))

    df.write_database(
        table_name=table,
        connection=engine,
    )

    print(f"[OK] Loaded {df.height} rows → {table}")


# --------------------------------------------------
# ETL runners per processor
# --------------------------------------------------
def run_alleviate(db):
    p = AlleviateProcessor(db_table_manager=db)

    load(
        p.get_dashboard_invoice_master(),
        "etl_alleviate_invoice_master",
        target_engine,
    )


# --------------------------------------------------
# SINGLE ENTRYPOINT
# --------------------------------------------------
def main():
    # One DB manager per company (or reuse if same DB)
    alleviate_db = DBTableManager(company_name="Alleviate")

    run_alleviate(alleviate_db)

    print("All ETL processes completed.")


if __name__ == "__main__":
    main()
