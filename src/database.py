import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

# Load .env from the project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def get_db_connection():
    """Create a read-only PostgreSQL connection."""

    conn = psycopg.connect(
        host="localhost",
        port=5432,
        dbname="supportpilot",
        user=os.getenv("SUPPORTPILOT_READER_USER"),
        password=os.getenv("SUPPORTPILOT_READER_PASSWORD"),
        row_factory=dict_row,
    )

    return conn

def get_writer_connection():
    """Creating a write-only PostgreSQL connection."""

    conn = psycopg.connect(
        host="localhost",
        port=5432,
        dbname="supportpilot",
        user=os.getenv("SUPPORTPILOT_WRITER_USER"),
        password=os.getenv("SUPPORTPILOT_WRITER_PASSWORD"),
        row_factory=dict_row,
    ) 

    return conn