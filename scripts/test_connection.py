import os
import psycopg2
from pathlib import Path
from dotenv import load_dotenv
from getpass import getpass

# Load database configuration
env_path = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(env_path)

# Request password without displaying it in the terminal
password = getpass("Enter PostgreSQL password: ")

connection = None

try:
    # Establish database connection
    connection = psycopg2.connect(
        host=os.environ["DB_HOST"],
        port=os.environ["DB_PORT"],
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=password,
        connect_timeout=10
    )

    print("Database connection successful!")

    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT current_database(), current_user;
        """)

        database, user = cursor.fetchone()

        print("Connected database:", database)
        print("Connected user:", user)

        # Verify schema permissions
        schema = os.environ["DB_SCHEMA"]

        cursor.execute("""
            SELECT
                has_schema_privilege(current_user, %s, 'USAGE'),
                has_schema_privilege(current_user, %s, 'CREATE');
        """, (schema, schema))

        usage, create = cursor.fetchone()

        print("Schema:", schema)
        print("USAGE permission:", usage)
        print("CREATE permission:", create)

except psycopg2.Error as error:
    print("Database connection or query failed:", error)
    raise SystemExit(1)

finally:
    if connection is not None:
        connection.close()
        print("Database connection closed.")