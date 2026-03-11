import logging
import sqlite3
import os
from datetime import datetime

DB_PATH = "mac_logs.db"
LOG_DIR = "logs"
LOG_FILE = os.path.join(LOG_DIR, "app.log")


def setup_log_dir():
    os.makedirs(LOG_DIR, exist_ok=True)


def setup_log_table():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS app_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            level TEXT,
            source TEXT,
            message TEXT,
            logged_at TEXT
        )
    """)
    conn.commit()
    conn.close()


class DatabaseHandler(logging.Handler):
    def __init__(self, source):
        super().__init__()
        self.source = source

    def emit(self, record):
        try:
            setup_log_table()
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO app_logs (level, source, message, logged_at)
                VALUES (?, ?, ?, ?)
            """, (
                record.levelname,
                self.source,
                self.format(record),
                datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            ))
            conn.commit()
            conn.close()
        except Exception:
            pass


def get_logger(source):
    setup_log_dir()

    logger = logging.getLogger(source)
    logger.setLevel(logging.DEBUG)

    if logger.handlers:
        return logger

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # File handler
    file_handler = logging.FileHandler(LOG_FILE)
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)

    # Terminal handler
    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(logging.WARNING)
    stream_handler.setFormatter(formatter)

    # Database handler
    db_handler = DatabaseHandler(source)
    db_handler.setLevel(logging.DEBUG)
    db_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    logger.addHandler(db_handler)

    return logger
