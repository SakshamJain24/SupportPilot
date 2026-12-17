import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.database import get_db_connection

with get_db_connection() as conn:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS total FROM users;")
        result = cur.fetchone()

        print("Database connection successful!")
        print("Total users:", result["total"])
