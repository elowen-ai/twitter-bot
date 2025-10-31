import os
import sqlite3
import threading
from typing import List, Tuple, Union

class DB:
    def __init__(self, db_path: str):
        """Initialize the database connection."""
        self.db_path: str = db_path
        self.connection = None
        self.lock = threading.Lock()
        self.connect()

    def connect(self) -> None:
        if not self.connection:
            # Allow using the same connection across threads
            self.connection = sqlite3.connect(self.db_path, check_same_thread=False)
            self.connection.row_factory = sqlite3.Row

    def close(self) -> None:
        """Close the database connection."""
        if self.connection:
            self.connection.close()
            self.connection = None

    def init(self) -> None:
        self.connect()
        base_dir = os.path.dirname(os.path.abspath(__file__))
        sql_path = os.path.join(base_dir, "../db/tables.sql")
        sql_path = os.path.normpath(sql_path)

        with open(sql_path, "r", encoding="utf-8") as f:
            sql_script = f.read()

        with self.lock:
            self.connection.executescript(sql_script)
            self.connection.commit()

    def execute_query(self, query: str, params: Union[Tuple, List] = ()) -> sqlite3.Cursor:
        """
        Execute a query and return the cursor.
        """
        with self.lock:
            cursor = self.connection.cursor()
            cursor.execute(query, params)
            self.connection.commit()
            return cursor

    def fetch_all(self, query: str, params: Union[Tuple, List] = ()) -> List[sqlite3.Row]:
        """Fetch all rows from the result of a SELECT query."""
        with self.lock:
            cursor = self.connection.cursor()
            cursor.execute(query, params)
            return cursor.fetchall()

    def fetch_one(self, query: str, params: Union[Tuple, List] = ()) -> Union[sqlite3.Row, None]:
        """Fetch a single row from the result of a SELECT query."""
        with self.lock:
            cursor = self.connection.cursor()
            cursor.execute(query, params)
            return cursor.fetchone()

    def insert(self, table: str, data: dict) -> int:
        """
        Insert a row into a table.
        :param table: Table name
        :param data: Dictionary of column-value pairs
        :return: The last row ID of the inserted row
        """
        keys = ", ".join(data.keys())
        placeholders = ", ".join(["?"] * len(data))
        query = f"INSERT INTO {table} ({keys}) VALUES ({placeholders})"
        cursor = self.execute_query(query, tuple(data.values()))
        return cursor.lastrowid

    def update(self, table: str, data: dict, where_clause: str, where_params: Tuple) -> int:
        """
        Update rows in a table.
        :param table: Table name
        :param data: Dictionary of column-value pairs
        :param where_clause: WHERE clause to filter rows
        :param where_params: Parameters for the WHERE clause
        :return: Number of rows updated
        """
        set_clause = ", ".join([f"{key} = ?" for key in data.keys()])
        query = f"UPDATE {table} SET {set_clause} WHERE {where_clause}"
        params = tuple(data.values()) + where_params
        cursor = self.execute_query(query, params)
        return cursor.rowcount

    def delete(self, table: str, where_clause: str, where_params: Tuple) -> int:
        """
        Delete rows from a table.
        :param table: Table name
        :param where_clause: WHERE clause to filter rows
        :param where_params: Parameters for the WHERE clause
        :return: Number of rows deleted
        """
        query = f"DELETE FROM {table} WHERE {where_clause}"
        cursor = self.execute_query(query, where_params)
        return cursor.rowcount

    def __enter__(self):
        """Support for context manager."""
        self.connect()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()