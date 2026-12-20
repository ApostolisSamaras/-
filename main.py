"""Object-oriented SQLite-backed tennis court reservations."""

from __future__ import annotations

import os
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path


DATABASE_PATH = Path(os.environ.get("RESERVATIONS_DB", "reservations.db"))
OPENING_TIME = time(10, 0)
CLOSING_TIME = time(22, 0)
SLOT_DURATION_MINUTES = 60
DATE_FORMAT = "%d/%m/%Y"
MENU_COLOR = "\033[96m"
INPUT_PROMPT_COLOR = "\033[93m"
APP_TITLE_COLOR = "\033[95m"
SUCCESS_COLOR = "\033[92m"
ERROR_COLOR = "\033[91m"
COLOR_RESET = "\033[0m"


def _to_minutes(value: time) -> int:
    return value.hour * 60 + value.minute


@dataclass(frozen=True)
class Customer:
    id: int
    name: str


@dataclass(frozen=True)
class Reservation:
    id: int
    reservation_date: date
    reservation_time: str
    customer_id: int
    customer_name: str


class ReservationDatabase:
    """Owns the SQLite connection lifecycle and creates the application schema."""

    def __init__(self, path: str | Path = DATABASE_PATH):
        self.path = Path(path)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def initialize(self) -> None:
        with closing(self.connect()) as connection, connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS customers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL CHECK (length(trim(name)) > 0)
                );

                CREATE TABLE IF NOT EXISTS reservations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    customer_id INTEGER NOT NULL REFERENCES customers(id),
                    reservation_date TEXT NOT NULL,
                    reservation_time TEXT NOT NULL,
                    UNIQUE (reservation_date, reservation_time)
                );
                """
            )


class ReservationManager:
    """Provides customer and court reservation operations."""

    def __init__(self, database: ReservationDatabase | str | Path = DATABASE_PATH):
        self.database = (
            database
            if isinstance(database, ReservationDatabase)
            else ReservationDatabase(database)
        )

    @staticmethod
    def parse_date(value: str) -> date:
        """Parse a real date in DD/MM/YYYY form."""
        if not isinstance(value, str) or not re.fullmatch(
            r"\d{1,2}/\d{1,2}/\d{4}", value.strip()
        ):
            raise ValueError(
                "Date must use slashes in D/M/YYYY format (for example, 5/5/2027)"
            )
        try:
            day, month, year = (int(part) for part in value.strip().split("/"))
            return date(year, month, day)
        except ValueError as error:
            raise ValueError("Enter a real date in DD/MM/YYYY format") from error

    @staticmethod
    def _parse_time(value: str) -> time:
        if not isinstance(value, str) or not re.fullmatch(r"\d{2}:\d{2}", value.strip()):
            raise ValueError("Time must use HH:MM format (for example, 15:00)")
        try:
            return time.fromisoformat(value.strip())
        except ValueError as error:
            raise ValueError("Enter a real time in HH:MM format") from error

    @staticmethod
    def _reservation_from_row(row: sqlite3.Row) -> Reservation:
        return Reservation(
            id=row["id"],
            reservation_date=date.fromisoformat(row["reservation_date"]),
            reservation_time=row["reservation_time"],
            customer_id=row["customer_id"],
            customer_name=row["customer_name"],
        )

    @staticmethod
    def _reservation_query() -> str:
        return """
            SELECT r.id, r.reservation_date, r.reservation_time,
                   c.id AS customer_id, c.name AS customer_name
            FROM reservations AS r
            JOIN customers AS c ON c.id = r.customer_id
        """

    def register_customer(self, name: str) -> Customer:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Customer name is required")
        clean_name = name.strip()

        with closing(self.database.connect()) as connection, connection:
            cursor = connection.execute(
                "INSERT INTO customers (name) VALUES (?)", (clean_name,)
            )
            return Customer(id=cursor.lastrowid, name=clean_name)

    def add_reservation(
        self, customer_id: int, reservation_date: str, reservation_time: str
    ) -> Reservation:
        day = self.parse_date(reservation_date)
        slot = self._parse_time(reservation_time)
        start_minutes = _to_minutes(slot)
        end_minutes = start_minutes + SLOT_DURATION_MINUTES

        if (
            start_minutes < _to_minutes(OPENING_TIME)
            or end_minutes > _to_minutes(CLOSING_TIME)
        ):
            raise ValueError("Reservations must start between 10:00 and 21:00")

        timestamp = datetime.combine(day, slot)
        if timestamp <= datetime.now():
            raise ValueError("Reservations must be in the future")

        normalized_date = day.isoformat()
        normalized_time = slot.strftime("%H:%M")
        conflict_end = (timestamp + timedelta(minutes=SLOT_DURATION_MINUTES)).strftime(
            "%H:%M"
        )
        conflict_start = (timestamp - timedelta(minutes=SLOT_DURATION_MINUTES)).strftime(
            "%H:%M"
        )

        with closing(self.database.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            customer = connection.execute(
                "SELECT id FROM customers WHERE id = ?", (customer_id,)
            ).fetchone()
            if customer is None:
                raise ValueError("Customer not found")

            conflict = connection.execute(
                """
                SELECT 1 FROM reservations
                WHERE reservation_date = ?
                  AND reservation_time < ?
                  AND reservation_time > ?
                LIMIT 1
                """,
                (normalized_date, conflict_end, conflict_start),
            ).fetchone()
            if conflict is not None:
                raise ValueError("Already reserved for that timestamp")

            try:
                cursor = connection.execute(
                    """
                    INSERT INTO reservations
                        (customer_id, reservation_date, reservation_time)
                    VALUES (?, ?, ?)
                    """,
                    (customer_id, normalized_date, normalized_time),
                )
            except sqlite3.IntegrityError as error:
                if "reservations.reservation_date, reservations.reservation_time" in str(
                    error
                ):
                    raise ValueError(
                        "Already reserved for that timestamp"
                    ) from error
                raise

            row = connection.execute(
                self._reservation_query() + " WHERE r.id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        return self._reservation_from_row(row)

    def view_reservations(self, reservation_date: str) -> list[Reservation]:
        day = self.parse_date(reservation_date)
        with closing(self.database.connect()) as connection:
            rows = connection.execute(
                self._reservation_query()
                + " WHERE r.reservation_date = ? ORDER BY r.reservation_time",
                (day.isoformat(),),
            ).fetchall()
        return [self._reservation_from_row(row) for row in rows]

    def view_all_reservations(self) -> list[Reservation]:
        """Return every reservation, ordered by date and start time."""
        with closing(self.database.connect()) as connection:
            rows = connection.execute(
                self._reservation_query()
                + " ORDER BY r.reservation_date, r.reservation_time"
            ).fetchall()
        return [self._reservation_from_row(row) for row in rows]

    def cancel_reservation(self, reservation_id: int) -> bool:
        with closing(self.database.connect()) as connection, connection:
            cursor = connection.execute(
                "DELETE FROM reservations WHERE id = ?", (reservation_id,)
            )
            return cursor.rowcount > 0

    def search_reservations(
        self, reservation_id: int | None = None, customer: int | str | None = None
    ) -> list[Reservation]:
        if (reservation_id is None) == (customer is None):
            raise ValueError("Provide exactly one of reservation_id or customer")

        query = self._reservation_query()
        if reservation_id is not None:
            query += " WHERE r.id = ?"
            parameters: tuple[int | str, ...] = (reservation_id,)
        elif isinstance(customer, int):
            query += " WHERE c.id = ?"
            parameters = (customer,)
        else:
            if not isinstance(customer, str) or not customer.strip():
                raise ValueError("Customer name is required")
            query += " WHERE c.name = ? COLLATE NOCASE"
            parameters = (customer.strip(),)
        query += " ORDER BY r.reservation_date, r.reservation_time"

        with closing(self.database.connect()) as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [self._reservation_from_row(row) for row in rows]

    def _remove_customer(self, customer_id: int) -> bool:
        with closing(self.database.connect()) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            customer = connection.execute(
                "SELECT id FROM customers WHERE id = ?", (customer_id,)
            ).fetchone()
            if customer is None:
                return False

            existing_reservation = connection.execute(
                "SELECT 1 FROM reservations WHERE customer_id = ? LIMIT 1",
                (customer_id,),
            ).fetchone()
            if existing_reservation is not None:
                raise ValueError(
                    "Cannot remove customer while reservations exist under their account"
                )

            cursor = connection.execute(
                "DELETE FROM customers WHERE id = ?", (customer_id,)
            )
            return cursor.rowcount > 0


class ReservationCLI:
    """Interactive terminal interface for the reservation manager."""

    def __init__(self, manager: ReservationManager | None = None):
        self.manager = manager or ReservationManager()

    @staticmethod
    def _input(prompt: str) -> str:
        return input(f"{INPUT_PROMPT_COLOR}{prompt}{COLOR_RESET}")

    @staticmethod
    def _print_error(message: str) -> None:
        print(f"{ERROR_COLOR}{message}{COLOR_RESET}")

    @staticmethod
    def _print_success(message: str) -> None:
        print(f"{SUCCESS_COLOR}{message}{COLOR_RESET}")

    @staticmethod
    def _print_reservations(reservations: list[Reservation]) -> None:
        if not reservations:
            ReservationCLI._print_success("No reservations found.")
            return
        for reservation in reservations:
            ReservationCLI._print_success(
                f"Reservation #{reservation.id}: "
                f"{reservation.reservation_date.strftime(DATE_FORMAT)} at "
                f"{reservation.reservation_time} - {reservation.customer_name} "
                f"(customer #{reservation.customer_id})"
            )

    def _register_customer(self) -> None:
        customer = self.manager.register_customer(self._input("Customer name: "))
        self._print_success(
            f"Customer registered. Use customer ID {customer.id} to book."
        )

    def _add_reservation(self) -> None:
        self._print_success(
            "A booking requires a registered customer, a date, and a start time."
        )
        customer_id = int(self._input("Customer ID (from registration): "))
        reservation_date = self._input(
            "Reservation date (D/M/YYYY or DD/MM/YYYY): "
        )
        reservation_time = self._input("Start time (HH:MM, between 10:00 and 21:00): ")
        reservation = self.manager.add_reservation(
            customer_id, reservation_date, reservation_time
        )
        self._print_success("Reservation created:")
        self._print_reservations([reservation])

    def _cancel_reservation(self) -> None:
        reservation_id = int(self._input("Reservation ID: "))
        if self.manager.cancel_reservation(reservation_id):
            self._print_success("Reservation cancelled.")
        else:
            self._print_error("Reservation not found.")

    def _search_reservations(self) -> None:
        print(f"{MENU_COLOR}1. Search by reservation ID{COLOR_RESET}")
        print(f"{MENU_COLOR}2. Search by customer{COLOR_RESET}")
        search_type = self._input("Choose a search option: ").strip()
        if search_type == "1":
            results = self.manager.search_reservations(
                reservation_id=int(self._input("Reservation ID: "))
            )
        elif search_type == "2":
            customer = self._input("Customer name or ID: ").strip()
            results = self.manager.search_reservations(
                customer=int(customer) if customer.isdecimal() else customer
            )
        else:
            raise ValueError("Choose 1 for reservation ID or 2 for customer")
        self._print_reservations(results)

    def _remove_customer(self) -> None:
        customer_id = int(self._input("Customer ID: "))
        if self.manager._remove_customer(customer_id):
            self._print_success("Customer removed.")
        else:
            self._print_error("Customer not found.")

    def run(self) -> None:
        actions = {
            "1": self._register_customer,
            "2": lambda: self._print_reservations(
                self.manager.view_reservations(
                    self._input("Date (DD/MM/YYYY): ")
                )
            ),
            "3": self._add_reservation,
            "4": self._cancel_reservation,
            "5": self._search_reservations,
            "6": lambda: self._print_reservations(
                self.manager.view_all_reservations()
            ),
            "7": self._remove_customer,
        }

        print(f"{APP_TITLE_COLOR}Tennis Court Reservations{COLOR_RESET}")
        menu = (
            "1. Register customer",
            "2. View reservations for a day",
            "3. Add reservation",
            "4. Cancel reservation",
            "5. Search reservations",
            "6. View all reservations",
            "7. Remove customer",
            "0. Exit",
        )
        while True:
            print()
            for option in menu:
                print(f"{MENU_COLOR}{option}{COLOR_RESET}")
            choice = self._input("Choose an option: ").strip()
            if choice == "0":
                print(f"{APP_TITLE_COLOR}Goodbye.{COLOR_RESET}")
                return
            action = actions.get(choice)
            if action is None:
                self._print_error("Choose a number from 0 to 6.")
                continue
            try:
                action()
            except ValueError as error:
                self._print_error(f"Error: {error}")


def main() -> None:
    ReservationCLI().run()


if __name__ == "__main__":
    main()
