import os
import mysql.connector
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class MySQLHandler:
    def __init__(self):
        self.config = {
            'user': 'root',
            'password': 'root',
            'host': 'database' if os.environ.get('DOCKER') else 'localhost',
            'port': '3306' if os.environ.get('DOCKER') else '52020',
            'database': 'db',
            'raise_on_warnings': True,
        }
        self.conn = None
        self.cursor = None

    def connect_to_mysql(self):
        try:
            self.conn = mysql.connector.connect(**self.config)
            self.cursor = self.conn.cursor(buffered=True, dictionary=True)
        except mysql.connector.Error as err:
            logger.error("Error connecting to MySQL: %s", err)
            raise

    def execute_query(
        self,
        query: str,
        data=(),
        single: bool = False
    ):
        try:
            self.connect_to_mysql()
            self.cursor.execute(query, data)

            if (single):
                return self.cursor.fetchone()
            return self.cursor.fetchall()

        except mysql.connector.Error as err:
            logger.error("Error querying MySQL: %s", err)
            raise

        finally:
            self.disconnect_from_mysql()

    # update table data
    def update_table_data(
        self,
        query: str,
        data=()
    ):
        try:
            self.connect_to_mysql()
            self.cursor.execute(query, data)
            affected_rows = self.cursor.rowcount
            self.conn.commit()
            print(f"Data updated successfully.")
            return affected_rows

        except mysql.connector.Error as err:
            self._rollback()
            logger.error("Error updating MySQL: %s", err)
            raise

        finally:
            self.disconnect_from_mysql()

    # insert table data
    def insert_table_data(
        self,
        query,
        data=()
    ):
        try:
            self.connect_to_mysql()
            self.cursor.execute(query, data)
            self.conn.commit()
            print("New data inserted successfully.")
            inserted_id = self.cursor.lastrowid
            return inserted_id

        except mysql.connector.Error as err:
            self._rollback()
            logger.error("Error inserting into MySQL: %s", err)
            raise

        finally:
            self.disconnect_from_mysql()

    # delete table data by id
    def delete_table_data(self, query, data=()):
        try:
            self.connect_to_mysql()
            self.cursor.execute(query, data)
            self.conn.commit()
            print("Data deleted successfully.")

        except mysql.connector.Error as err:
            self._rollback()
            logger.error("Error deleting from MySQL: %s", err)
            raise

        finally:
            self.disconnect_from_mysql()

    def _rollback(self):
        if self.conn is not None:
            try:
                self.conn.rollback()
            except mysql.connector.Error as err:
                logger.error("Error rolling back MySQL: %s", err)

    # disconnect
    def disconnect_from_mysql(self):
        try:
            if self.cursor is not None:
                self.cursor.close()
        except mysql.connector.Error as err:
            logger.error("Error closing MySQL cursor: %s", err)
        finally:
            self.cursor = None

        try:
            if self.conn is not None and self.conn.is_connected():
                self.conn.close()
        except mysql.connector.Error as err:
            logger.error("Error closing MySQL connection: %s", err)
        finally:
            self.conn = None
