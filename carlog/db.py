import sqlite3
import sys
from pathlib import Path

# Keep the database in a data/ folder next to the program, wherever it was started from.
if getattr(sys, "frozen", False):                        # running as a packaged .exe (feature 5)
    APP_FOLDER = Path(sys.executable).parent             # the folder the .exe is in
else:                                                    # running from source code
    APP_FOLDER = Path(__file__).resolve().parent.parent  # db.py is in carlog/; go up one

DATA_FOLDER = APP_FOLDER / "data"   # "/" joins path parts
DATA_FOLDER.mkdir(exist_ok=True)    # create data/ if it isn't there yet
DB_FILE = DATA_FOLDER / "carlog.db"

# The starting "Services" checklist. It is copied into the service_options
# table the first time the app runs; after that the list lives in the database
# and is changed from the app (Add to checklist / right-click > Remove).
DEFAULT_SERVICE_OPTIONS = [
    "Oil change",
    "Oil filter",
    "Brake job",
    "Coolant flush",
    "Wiper fluid",
    "Tire rotation",
    "Air filter",
    "Cabin filter",
    "Battery",
    "Transmission fluid",
    "Spark plugs",
    "Inspection",
]


def get_connection():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def column_names(conn, table):
    # PRAGMA table_info gives one row per column; the column name is item [1].
    # This is a list comprehension: build a list from a loop in one line.
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]


def drop_old_services_table(conn):
    """Remove the first version of the services table (it had a single
    service_type column and no time). Only done while it is still empty."""
    columns = column_names(conn, "services")
    if not columns or "service_time" in columns:
        return  # table doesn't exist yet, or is already the new version
    count = conn.execute("SELECT COUNT(*) FROM services").fetchone()[0]
    if count > 0:
        raise RuntimeError(
            "The old services table has data in it; it needs a manual migration."
        )
    conn.execute("DROP TABLE IF EXISTS service_parts")  # it points at services
    conn.execute("DROP TABLE services")


def init_db():
    with get_connection() as conn:
        drop_old_services_table(conn)
        # Remember whether the checklist table is new, so it is filled only once.
        first_checklist = not column_names(conn, "service_options")
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS cars (
            id INTEGER PRIMARY KEY,
            nickname TEXT NOT NULL,
            make TEXT,
            model TEXT,
            year INTEGER,
            vin TEXT
        );
        CREATE TABLE IF NOT EXISTS services (
            id INTEGER PRIMARY KEY,
            car_id INTEGER NOT NULL REFERENCES cars(id),
            service_date TEXT NOT NULL,
            service_time TEXT,
            mileage INTEGER NOT NULL,
            location TEXT,
            notes TEXT
        );
        CREATE TABLE IF NOT EXISTS service_items (
            id INTEGER PRIMARY KEY,
            service_id INTEGER NOT NULL REFERENCES services(id),
            item_name TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS service_parts (
            id INTEGER PRIMARY KEY,
            service_id INTEGER NOT NULL REFERENCES services(id),
            part_name TEXT NOT NULL
        );
        -- The "Services" checklist. car_id NULL = shown for every car,
        -- otherwise only for that one car.
        CREATE TABLE IF NOT EXISTS service_options (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            car_id INTEGER REFERENCES cars(id)
        );
        """)
        # Older databases were created before the vin column existed.
        if "vin" not in column_names(conn, "cars"):
            conn.execute("ALTER TABLE cars ADD COLUMN vin TEXT")
        if first_checklist:
            conn.executemany(
                "INSERT INTO service_options (name) VALUES (?)",
                [(name,) for name in DEFAULT_SERVICE_OPTIONS],  # (name,) is a 1-item tuple
            )


def add_car(nickname, make, model, year, vin=None):
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO cars (nickname, make, model, year, vin) VALUES (?, ?, ?, ?, ?)",
            (nickname, make, model, year, vin or None),  # blank VIN -> NULL
        )


def get_cars():
    with get_connection() as conn:
        return conn.execute(
            "SELECT id, nickname, year, make, model, vin FROM cars ORDER BY nickname"
        ).fetchall()


def get_car(car_id):
    """Return (nickname, make, model, year, vin) for one car."""
    with get_connection() as conn:
        return conn.execute(
            "SELECT nickname, make, model, year, vin FROM cars WHERE id = ?", (car_id,)
        ).fetchone()


def update_car(car_id, nickname, make, model, year, vin=None):
    with get_connection() as conn:
        conn.execute(
            "UPDATE cars SET nickname = ?, make = ?, model = ?, year = ?, vin = ?"
            " WHERE id = ?",
            (nickname, make, model, year, vin or None, car_id),
        )


def delete_car(car_id):
    """Delete a car and everything that belongs to it, in one transaction.
    Children go first: with foreign keys on, SQLite won't delete a row
    that other rows still point at."""
    car_services = "SELECT id FROM services WHERE car_id = ?"
    with get_connection() as conn:
        conn.execute(f"DELETE FROM service_items WHERE service_id IN ({car_services})", (car_id,))
        conn.execute(f"DELETE FROM service_parts WHERE service_id IN ({car_services})", (car_id,))
        conn.execute("DELETE FROM services WHERE car_id = ?", (car_id,))
        conn.execute("DELETE FROM service_options WHERE car_id = ?", (car_id,))
        conn.execute("DELETE FROM cars WHERE id = ?", (car_id,))


def get_service_options(car_id):
    """The checklist for one car: [(id, name, car_id), ...].
    Items for every car come first (in the order added), then this car's own."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT id, name, car_id FROM service_options
            WHERE car_id IS NULL OR car_id = ?
            ORDER BY car_id IS NOT NULL, id
            """,
            (car_id,),
        ).fetchall()


def add_service_option(name, car_id=None):
    """Add a checklist item. car_id=None means "all cars". Returns the new id."""
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO service_options (name, car_id) VALUES (?, ?)", (name, car_id)
        )
        return cursor.lastrowid


def delete_service_option(option_id):
    """Remove an item from the checklist. Past service records keep it,
    because they store the item's name, not a link to this table."""
    with get_connection() as conn:
        conn.execute("DELETE FROM service_options WHERE id = ?", (option_id,))


def add_service(car_id, service_date, service_time, mileage, items):
    """Save one service entry and the list of services done in it.
    Everything happens in one transaction: all of it is saved, or none."""
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO services (car_id, service_date, service_time, mileage)"
            " VALUES (?, ?, ?, ?)",
            (car_id, service_date, service_time, mileage),
        )
        service_id = cursor.lastrowid  # id of the row just inserted
        conn.executemany(
            "INSERT INTO service_items (service_id, item_name) VALUES (?, ?)",
            [(service_id, item) for item in items],
        )


def get_services(car_id):
    """Return (id, date, time, mileage, "item, item, ...") for a car, newest first."""
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT s.id, s.service_date, s.service_time, s.mileage,
                   GROUP_CONCAT(i.item_name, ', ')
            FROM services s
            LEFT JOIN service_items i ON i.service_id = s.id
            WHERE s.car_id = ?
            GROUP BY s.id
            ORDER BY s.service_date DESC, s.service_time DESC
            """,
            (car_id,),
        ).fetchall()


def get_service(service_id):
    """Return (date, time, mileage, [item, item, ...]) for one service entry."""
    with get_connection() as conn:
        service_date, service_time, mileage = conn.execute(
            "SELECT service_date, service_time, mileage FROM services WHERE id = ?",
            (service_id,),
        ).fetchone()
        items = [
            row[0]
            for row in conn.execute(
                "SELECT item_name FROM service_items WHERE service_id = ? ORDER BY id",
                (service_id,),
            )
        ]
        return service_date, service_time, mileage, items


def update_service(service_id, service_date, service_time, mileage, items):
    """Save changes to an entry. The checklist is replaced as a whole:
    delete the old items, insert the new ones."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE services SET service_date = ?, service_time = ?, mileage = ?"
            " WHERE id = ?",
            (service_date, service_time, mileage, service_id),
        )
        conn.execute("DELETE FROM service_items WHERE service_id = ?", (service_id,))
        conn.executemany(
            "INSERT INTO service_items (service_id, item_name) VALUES (?, ?)",
            [(service_id, item) for item in items],
        )


def delete_service(service_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM service_items WHERE service_id = ?", (service_id,))
        conn.execute("DELETE FROM service_parts WHERE service_id = ?", (service_id,))
        conn.execute("DELETE FROM services WHERE id = ?", (service_id,))


def get_last_mileage(car_id):
    with get_connection() as conn:
        row = conn.execute(
            "SELECT MAX(mileage) FROM services WHERE car_id = ?", (car_id,)
        ).fetchone()
        return row[0] or 0  # MAX returns None when there are no services
