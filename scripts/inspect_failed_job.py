
from sqlalchemy import text

from app.db.session import engine


RUN_ID = "83793f15-9e4a-4cde-b2be-9f587bbc3130"
JOB_ID = "1f2b6d3b-ce5c-4e5d-8766-d9aa28301163"


with engine.connect() as connection:
    print("\n===== DATABASE =====")

    result = connection.execute(
        text("""
            SELECT current_database(), current_schema()
        """)
    )
    print(result.fetchone())

    queries = {
        "PROCESSING RUN": (
            """
            SELECT id, paper_id, status, attempt_number
            FROM paper_processing_runs
            WHERE id = :run_id
            """,
            {"run_id": RUN_ID},
        ),
        "EXTRACTION FOR FAILED RUN": (
            """
            SELECT id, processing_run_id, status, extraction_method
            FROM paper_extractions
            WHERE processing_run_id = :run_id
            """,
            {"run_id": RUN_ID},
        ),
        "PROCESSING JOB": (
            """
            SELECT id, processing_run_id, status, attempt_count,
                   max_attempts, last_error
            FROM processing_jobs
            WHERE id = :job_id
            """,
            {"job_id": JOB_ID},
        ),
        "EXTRACTION TABLE COUNT": (
            """
            SELECT COUNT(*) FROM paper_extractions
            """,
            {},
        ),
        "RECENT EXTRACTION RECORDS": (
            """
            SELECT id, processing_run_id, status, extraction_method, created_at
            FROM paper_extractions
            ORDER BY created_at DESC
            LIMIT 10
            """,
            {},
        ),
        "RUNS WITHOUT EXTRACTION RECORDS": (
            """
            SELECT r.id, r.paper_id, r.status
            FROM paper_processing_runs r
            LEFT JOIN paper_extractions e
                ON e.processing_run_id = r.id
            WHERE e.id IS NULL
            ORDER BY r.created_at DESC
            LIMIT 10
            """,
            {},
        ),
    }

    for label, (query, params) in queries.items():
        print(f"\n===== {label} =====")

        result = connection.execute(text(query), params)

        if label == "EXTRACTION TABLE COUNT":
            print("Total:", result.scalar_one())
            continue

        rows = result.mappings().all()

        if not rows:
            print("NO RECORD FOUND")
        else:
            for row in rows:
                print(dict(row))
