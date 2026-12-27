"""
Script: database.py

Project:
    Healthcare FHIR Data Engineering Pipeline

Purpose:
    Provide reusable PostgreSQL database connectivity
    and transaction management.

Responsibilities:
    1. Load database configuration.
    2. Protect database credentials.
    3. Establish PostgreSQL connections.
    4. Manage transactions.
    5. Commit successful transactions.
    6. Roll back failed transactions.
    7. Close database connections.
"""

# ==========================================================
# 1. IMPORT REQUIRED LIBRARIES
# ==========================================================

import os
import psycopg2

from pathlib import Path
from getpass import getpass
from dotenv import load_dotenv
from contextlib import contextmanager

# ==========================================================
# 2. CONFIGURE PROJECT PATHS
# ==========================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

ENV_PATH = PROJECT_ROOT / ".env"

# Load database configuration from the local .env file.

load_dotenv(ENV_PATH)

# ==========================================================
# 3. LOAD AND VALIDATE DATABASE CONFIGURATION
# ==========================================================

def get_database_config():
    """
    Retrieve and validate required database settings.

    Returns:
        dict: Database connection configuration.
    """

    required_variables = [
        "DB_HOST",
        "DB_PORT",
        "DB_NAME",
        "DB_USER",
        "DB_SCHEMA"
    ]

    # Identify missing configuration variables.

    missing_variables = [
        variable
        for variable in required_variables
        if not os.getenv(variable)
    ]

    if missing_variables:

        raise ValueError(
            f"Missing database configuration: "
            f"{missing_variables}"
        )

    # Validate the database port.

    port = int(os.environ["DB_PORT"])

    if not 1 <= port <= 65535:

        raise ValueError("Invalid database port")

    return {
        "host": os.environ["DB_HOST"],
        "port": port,
        "database": os.environ["DB_NAME"],
        "user": os.environ["DB_USER"],
        "schema": os.environ["DB_SCHEMA"]
    }

# ==========================================================
# 4. ESTABLISH POSTGRESQL CONNECTION
# ==========================================================

def get_connection(password=None, read_only=False):
    """
    Establish a PostgreSQL database connection.

    Parameters:
        password (str):
            Optional database password. If not supplied,
            securely prompt the user.

        read_only (bool):
            Prevent database modifications when enabled.

    Returns:
        psycopg2 connection object.
    """

    config = get_database_config()

    # Request credentials without displaying them
    # in the terminal.

    if password is None:

        password = getpass(
            "Enter PostgreSQL password: "
        )

    connection = psycopg2.connect(
        host=config["host"],
        port=config["port"],
        database=config["database"],
        user=config["user"],
        password=password,
        connect_timeout=10
    )

    try:

        # Disable autocommit to support transactions.

        connection.autocommit = False

        # Apply read-only mode for verification operations.

        connection.set_session(
            readonly=read_only
        )

    except Exception:

        connection.close()

        raise

    return connection

# ==========================================================
# 5. IMPLEMENT TRANSACTION MANAGEMENT
# ==========================================================

@contextmanager
def database_transaction(password=None, read_only=False):
    """
    Manage the complete database transaction lifecycle.

    Successful operations:
        Commit the transaction.

    Failed operations:
        Roll back the transaction.

    Finally:
        Always close the database connection.
    """

    connection = get_connection(
        password=password,
        read_only=read_only
    )

    try:

        # Psycopg2 commits when the context exits
        # successfully and rolls back if an exception
        # escapes the context.

        with connection:

            yield connection

    finally:

        # Closing the connection releases database
        # and application resources.

        connection.close()

# ==========================================================
# 6. VERIFY REUSABLE DATABASE CONNECTIVITY
# ==========================================================

def main():
    """
    Verify the reusable database connection module
    without modifying database records.
    """

    config = get_database_config()

    print("--- Database Configuration ---")

    print("Host:", config["host"])
    print("Port:", config["port"])
    print("Database:", config["database"])
    print("User:", config["user"])
    print("Schema:", config["schema"])

    # Open a read-only database transaction.

    with database_transaction(read_only=True) as connection:

        with connection.cursor() as cursor:

            cursor.execute("""
                SELECT
                    current_database(),
                    current_user;
            """)

            database, user = cursor.fetchone()

            print("\n--- Database Connection Verification ---")

            print("Connected database:", database)
            print("Connected user:", user)

            # Verify transaction read-only status.

            cursor.execute(
                "SHOW transaction_read_only;"
            )

            read_only_status = cursor.fetchone()[0]

            print("Read-only transaction:", read_only_status)

            if read_only_status != "on":

                raise RuntimeError(
                    "Read-only transaction verification failed"
                )

    print("Database connection closed.")

    print("Database connectivity verification: PASSED")

# ==========================================================
# 7. SCRIPT ENTRY POINT
# ==========================================================

if __name__ == "__main__":

    main()