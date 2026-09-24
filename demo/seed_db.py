"""Create the demo SQLite database for the 30% valuation presentation.

Run standalone:  python demo/seed_db.py
Or imported by run.py before the server starts.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "demo.sqlite"


_SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS airlines (
    airline_id   INTEGER PRIMARY KEY,
    name         TEXT    NOT NULL,
    iata_code    TEXT    NOT NULL UNIQUE,
    country      TEXT    NOT NULL,
    founded_year INTEGER
);

CREATE TABLE IF NOT EXISTS airports (
    airport_id  INTEGER PRIMARY KEY,
    iata_code   TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    city        TEXT NOT NULL,
    country     TEXT NOT NULL,
    timezone    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS routes (
    route_id       INTEGER PRIMARY KEY,
    airline_id     INTEGER NOT NULL REFERENCES airlines(airline_id),
    origin_id      INTEGER NOT NULL REFERENCES airports(airport_id),
    destination_id INTEGER NOT NULL REFERENCES airports(airport_id),
    distance_km    INTEGER,
    avg_duration_min INTEGER
);

CREATE TABLE IF NOT EXISTS aircraft (
    aircraft_id  INTEGER PRIMARY KEY,
    model        TEXT    NOT NULL,
    manufacturer TEXT    NOT NULL,
    capacity     INTEGER NOT NULL,
    range_km     INTEGER
);

CREATE TABLE IF NOT EXISTS flights (
    flight_id        INTEGER PRIMARY KEY,
    route_id         INTEGER NOT NULL REFERENCES routes(route_id),
    aircraft_id      INTEGER NOT NULL REFERENCES aircraft(aircraft_id),
    flight_number    TEXT    NOT NULL,
    scheduled_dep    TEXT    NOT NULL,
    scheduled_arr    TEXT    NOT NULL,
    status           TEXT    NOT NULL DEFAULT 'scheduled'
);

CREATE TABLE IF NOT EXISTS passengers (
    passenger_id INTEGER PRIMARY KEY,
    first_name   TEXT NOT NULL,
    last_name    TEXT NOT NULL,
    email        TEXT NOT NULL UNIQUE,
    passport_no  TEXT,
    nationality  TEXT,
    date_of_birth TEXT
);

CREATE TABLE IF NOT EXISTS bookings (
    booking_id   INTEGER PRIMARY KEY,
    flight_id    INTEGER NOT NULL REFERENCES flights(flight_id),
    passenger_id INTEGER NOT NULL REFERENCES passengers(passenger_id),
    seat_class   TEXT    NOT NULL DEFAULT 'economy',
    price_usd    REAL    NOT NULL,
    booked_at    TEXT    NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'confirmed'
);

CREATE TABLE IF NOT EXISTS seat_assignments (
    assignment_id INTEGER PRIMARY KEY,
    booking_id    INTEGER NOT NULL REFERENCES bookings(booking_id),
    seat_number   TEXT    NOT NULL,
    assigned_at   TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS staff (
    staff_id   INTEGER PRIMARY KEY,
    first_name TEXT    NOT NULL,
    last_name  TEXT    NOT NULL,
    role       TEXT    NOT NULL,
    airline_id INTEGER NOT NULL REFERENCES airlines(airline_id),
    hire_date  TEXT
);

CREATE TABLE IF NOT EXISTS crew_assignments (
    crew_id    INTEGER PRIMARY KEY,
    flight_id  INTEGER NOT NULL REFERENCES flights(flight_id),
    staff_id   INTEGER NOT NULL REFERENCES staff(staff_id),
    duty_role  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS loyalty_tiers (
    tier_id     INTEGER PRIMARY KEY,
    name        TEXT    NOT NULL,
    min_miles   INTEGER NOT NULL,
    benefits    TEXT
);

CREATE TABLE IF NOT EXISTS loyalty_accounts (
    account_id   INTEGER PRIMARY KEY,
    passenger_id INTEGER NOT NULL REFERENCES passengers(passenger_id),
    airline_id   INTEGER NOT NULL REFERENCES airlines(airline_id),
    tier_id      INTEGER REFERENCES loyalty_tiers(tier_id),
    miles_balance INTEGER NOT NULL DEFAULT 0,
    joined_at    TEXT NOT NULL
);
"""

_DATA = """
INSERT OR IGNORE INTO airlines VALUES
 (1, 'Delta Air Lines',     'DL', 'USA',    1924),
 (2, 'Lufthansa',           'LH', 'Germany',1953),
 (3, 'Emirates',            'EK', 'UAE',    1985),
 (4, 'Singapore Airlines',  'SQ', 'Singapore',1947),
 (5, 'British Airways',     'BA', 'UK',     1974);

INSERT OR IGNORE INTO airports VALUES
 (1,  'JFK', 'John F. Kennedy Intl',       'New York',    'USA',       'America/New_York'),
 (2,  'LHR', 'Heathrow',                   'London',      'UK',        'Europe/London'),
 (3,  'FRA', 'Frankfurt Airport',           'Frankfurt',   'Germany',   'Europe/Berlin'),
 (4,  'DXB', 'Dubai Intl',                 'Dubai',       'UAE',       'Asia/Dubai'),
 (5,  'SIN', 'Changi Airport',             'Singapore',   'Singapore', 'Asia/Singapore'),
 (6,  'LAX', 'Los Angeles Intl',           'Los Angeles', 'USA',       'America/Los_Angeles'),
 (7,  'CDG', 'Charles de Gaulle',          'Paris',       'France',    'Europe/Paris'),
 (8,  'NRT', 'Narita Intl',               'Tokyo',       'Japan',     'Asia/Tokyo'),
 (9,  'ORD', 'O''Hare Intl',              'Chicago',     'USA',       'America/Chicago'),
 (10, 'SYD', 'Sydney Kingsford Smith',    'Sydney',      'Australia', 'Australia/Sydney');

INSERT OR IGNORE INTO aircraft VALUES
 (1, 'Boeing 737-800',   'Boeing',   162, 5765),
 (2, 'Airbus A320',      'Airbus',   150, 6150),
 (3, 'Boeing 777-300ER', 'Boeing',   396, 13650),
 (4, 'Airbus A380-800',  'Airbus',   555, 15200),
 (5, 'Boeing 787-9',     'Boeing',   296, 14140);

INSERT OR IGNORE INTO routes VALUES
 (1,  1, 1,  2,  5576, 420),
 (2,  1, 1,  9,   1185,  95),
 (3,  2, 3,  1,  6200, 480),
 (4,  2, 3,  4,  4840, 360),
 (5,  3, 4,  1,  11036,830),
 (6,  3, 4,  5,   5843,420),
 (7,  4, 5,  2,  10841,780),
 (8,  4, 5,  8,   5321,390),
 (9,  5, 2,  1,   5576,420),
 (10, 5, 2,  7,    344, 60),
 (11, 1, 6,  1,   3940,310),
 (12, 3, 4,  2,  5500, 430);

INSERT OR IGNORE INTO flights VALUES
 (1,  1, 3, 'DL401',  '2025-03-15 08:00', '2025-03-15 20:00', 'completed'),
 (2,  1, 3, 'DL403',  '2025-03-16 09:00', '2025-03-16 21:00', 'completed'),
 (3,  2, 1, 'DL1201', '2025-03-15 07:30', '2025-03-15 09:05', 'completed'),
 (4,  3, 5, 'LH400',  '2025-03-15 10:00', '2025-03-15 22:00', 'completed'),
 (5,  4, 3, 'LH630',  '2025-03-16 14:00', '2025-03-17 00:00', 'scheduled'),
 (6,  5, 4, 'EK201',  '2025-03-15 02:30', '2025-03-15 16:00', 'completed'),
 (7,  6, 3, 'EK404',  '2025-03-16 01:30', '2025-03-16 13:30', 'scheduled'),
 (8,  7, 4, 'SQ317',  '2025-03-15 23:55', '2025-03-16 05:30', 'completed'),
 (9,  9, 2, 'BA175',  '2025-03-15 11:00', '2025-03-15 13:30', 'completed'),
 (10, 9, 1, 'BA178',  '2025-03-16 11:00', '2025-03-16 13:30', 'scheduled');

INSERT OR IGNORE INTO passengers VALUES
 (1,  'Alice',   'Chen',     'alice@example.com',   'P1001', 'USA',       '1990-04-12'),
 (2,  'Bob',     'Martinez', 'bob@example.com',     'P1002', 'Mexico',    '1985-08-23'),
 (3,  'Chloe',   'Williams', 'chloe@example.com',   'P1003', 'UK',        '1992-01-30'),
 (4,  'David',   'Kim',      'david@example.com',   'P1004', 'South Korea','1988-11-05'),
 (5,  'Emma',    'Tanaka',   'emma@example.com',    'P1005', 'Japan',     '1995-07-18'),
 (6,  'Frank',   'Müller',   'frank@example.com',   'P1006', 'Germany',   '1980-03-27'),
 (7,  'Grace',   'Obi',      'grace@example.com',   'P1007', 'Nigeria',   '1993-09-14'),
 (8,  'Henry',   'Patel',    'henry@example.com',   'P1008', 'India',     '1987-06-02'),
 (9,  'Isla',    'Roy',      'isla@example.com',    'P1009', 'Canada',    '1991-12-20'),
 (10, 'James',   'Nwosu',    'james@example.com',   'P1010', 'UK',        '1983-05-16'),
 (11, 'Kenji',   'Sato',     'kenji@example.com',   'P1011', 'Japan',     '1996-02-08'),
 (12, 'Laura',   'Fischer',  'laura@example.com',   'P1012', 'Germany',   '1989-10-31');

INSERT OR IGNORE INTO bookings VALUES
 (1,  1, 1,  'business', 2850.00, '2025-01-10 09:12', 'confirmed'),
 (2,  1, 2,  'economy',   680.00, '2025-01-15 14:05', 'confirmed'),
 (3,  2, 3,  'economy',   695.00, '2025-01-18 11:30', 'confirmed'),
 (4,  3, 4,  'economy',   120.00, '2025-02-01 08:45', 'confirmed'),
 (5,  4, 5,  'business', 3200.00, '2025-01-22 16:20', 'confirmed'),
 (6,  5, 6,  'first',    7500.00, '2025-01-05 10:00', 'confirmed'),
 (7,  6, 7,  'economy',   890.00, '2025-02-10 13:15', 'confirmed'),
 (8,  7, 8,  'economy',   920.00, '2025-02-12 09:00', 'confirmed'),
 (9,  8, 9,  'business', 4100.00, '2025-01-30 17:45', 'confirmed'),
 (10, 9, 10, 'economy',   350.00, '2025-02-20 12:00', 'confirmed'),
 (11, 9, 11, 'economy',   365.00, '2025-02-21 08:30', 'confirmed'),
 (12, 10, 12,'business', 1200.00, '2025-02-25 15:00', 'confirmed');

INSERT OR IGNORE INTO seat_assignments VALUES
 (1,  1,  '2A', '2025-03-14 12:00'),
 (2,  2,  '24F','2025-03-14 14:00'),
 (3,  3,  '28C','2025-03-15 10:00'),
 (4,  4,  '15D','2025-03-15 06:00'),
 (5,  5,  '4B', '2025-03-14 18:00'),
 (6,  6,  '1K', '2025-03-14 20:00'),
 (7,  7,  '33E','2025-03-15 11:00'),
 (8,  8,  '31A','2025-03-15 07:00'),
 (9,  9,  '3C', '2025-03-14 16:00'),
 (10, 10, '22B','2025-03-15 09:00');

INSERT OR IGNORE INTO staff VALUES
 (1,  'Michael', 'Jordan',  'captain',        1, '2005-06-01'),
 (2,  'Sarah',   'Lee',     'first_officer',  1, '2010-09-15'),
 (3,  'Hans',    'Bauer',   'captain',        2, '2000-03-20'),
 (4,  'Fatima',  'Al-Hassan','cabin_crew',    3, '2015-01-10'),
 (5,  'Yuki',    'Nakamura','cabin_crew',     4, '2018-07-25'),
 (6,  'Sophie',  'Brown',   'first_officer',  5, '2012-11-30');

INSERT OR IGNORE INTO crew_assignments VALUES
 (1, 1, 1, 'captain'),
 (2, 1, 2, 'first_officer'),
 (3, 4, 3, 'captain'),
 (4, 6, 4, 'cabin_crew'),
 (5, 8, 5, 'cabin_crew'),
 (6, 9, 6, 'first_officer');

INSERT OR IGNORE INTO loyalty_tiers VALUES
 (1, 'Silver', 25000,  'Priority boarding, lounge access on international'),
 (2, 'Gold',   50000,  'All Silver benefits + free upgrades'),
 (3, 'Platinum',100000,'All Gold benefits + dedicated concierge');

INSERT OR IGNORE INTO loyalty_accounts VALUES
 (1, 1, 1, 2, 87500,  '2018-03-01'),
 (2, 2, 1, 1, 32000,  '2020-06-15'),
 (3, 5, 4, 3, 145000, '2015-01-10'),
 (4, 6, 2, 2, 63000,  '2017-08-20'),
 (5, 9, 5, 1, 28000,  '2021-02-14');
"""


def seed(path: Path = DB_PATH) -> Path:
    """Create or reset the demo database. Returns the path."""
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(_SCHEMA)
        conn.executescript(_DATA)
        conn.commit()
    finally:
        conn.close()
    return path


if __name__ == "__main__":
    p = seed()
    print(f"Demo database created: {p}")
