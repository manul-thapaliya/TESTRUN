import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"

load_dotenv(ENV_FILE)

DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT")


try:
    with psycopg.connect(
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        host=DB_HOST,
        port=DB_PORT,
    ) as connection:

        # ------------------------------------------
        # 5. Execute a real SQL query
        # ------------------------------------------

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    current_database(),
                    current_user,
                    version();
                """
            )

            database_name, database_user, postgres_version = cursor.fetchone()

        # ------------------------------------------
        # 6. Connection succeeded
        # ------------------------------------------

        print("Database connection successful!")


except psycopg.OperationalError as error:
    print("Database connection failed.")
    print()
    print(f"Error: {error}")

    sys.exit(1)


except Exception as error:
    print("Unexpected error occurred.")
    print()
    print(f"{type(error).__name__}: {error}")

    sys.exit(1)