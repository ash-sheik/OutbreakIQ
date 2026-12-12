
import logging
import os

import mysql.connector
from dotenv import load_dotenv

load_dotenv()


logger = logging.getLogger(__name__)


def check_database_connection() -> dict:
    """Probe MySQL with a minimal query and report the result.

    Returns a status dictionary instead of raising: the health
    endpoint's job is to report state, not to crash on it. Any
    failure is logged and reported as ``down``.
    """

    try:
        connection = get_db_connection()
    except mysql.connector.Error as error:
        logger.warning("Database health probe failed to connect: %s", error)
        return {
            "status": "down",
            "error": "Unable to connect to the database.",
        }

    cursor = None

    try:
        cursor = connection.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()

        return {"status": "up", "error": None}

    except mysql.connector.Error as error:
        logger.warning("Database health probe query failed: %s", error)
        return {
            "status": "down",
            "error": "The database connection is not responding.",
        }

    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def get_db_connection():
    connection = mysql.connector.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        database=os.getenv("DB_NAME")
    )

    return connection
