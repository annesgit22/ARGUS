"""Replicas of real Spider benchmark databases.

These reproduce the schemas and representative data of four Spider databases,
built *without* FOREIGN KEY declarations -- which is the hard case the
inference algorithm exists for. ``network_1`` in particular is the adversarial
one: its key column is called ``ID`` and the columns that reference it are
called ``student_id`` and ``friend_id``, so there is no exact naming match to
lean on.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path


def _build(path: Path | str, statements: list[str], data: dict[str, list[tuple]]) -> Path:
    path = Path(path)
    if path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    try:
        for statement in statements:
            conn.execute(statement)
        for table, rows in data.items():
            if not rows:
                continue
            placeholders = ",".join("?" for _ in rows[0])
            conn.executemany(f"INSERT INTO {table} VALUES ({placeholders})", rows)
        conn.commit()
    finally:
        conn.close()
    return path


# --------------------------------------------------------------- concert_singer

CONCERT_SINGER_DDL = [
    """CREATE TABLE stadium (
        Stadium_ID INTEGER PRIMARY KEY, Location TEXT, Name TEXT,
        Capacity INTEGER, Highest INTEGER, Lowest INTEGER, Average INTEGER)""",
    """CREATE TABLE singer (
        Singer_ID INTEGER PRIMARY KEY, Name TEXT, Country TEXT, Song_Name TEXT,
        Song_release_year TEXT, Age INTEGER, Is_male TEXT)""",
    """CREATE TABLE concert (
        concert_ID INTEGER PRIMARY KEY, concert_Name TEXT, Theme TEXT,
        Stadium_ID TEXT, Year TEXT)""",
    """CREATE TABLE singer_in_concert (
        concert_ID INTEGER, Singer_ID TEXT, PRIMARY KEY (concert_ID, Singer_ID))""",
]

CONCERT_SINGER_DATA = {
    "stadium": [
        (1, "Raith Rovers", "Stark's Park", 10104, 4812, 1294, 2106),
        (2, "Ayr United", "Somerset Park", 11998, 2363, 1057, 1477),
        (3, "East Fife", "Bayview Stadium", 2000, 1980, 533, 864),
        (4, "Queen's Park", "Hampden Park", 52500, 1763, 466, 730),
        (5, "Stirling Albion", "Forthbank Stadium", 3808, 1125, 404, 642),
        (6, "Arbroath", "Gayfield Park", 4125, 921, 411, 638),
        (7, "Alloa Athletic", "Recreation Park", 3100, 1057, 331, 637),
        (9, "Peterhead", "Balmoor", 4000, 837, 400, 615),
        (10, "Brechin City", "Glebe Park", 3960, 780, 315, 552),
    ],
    "singer": [
        (1, "Joe Sharp", "Netherlands", "You", "1992", 52, "F"),
        (2, "Timbaland", "United States", "Dangerous", "2008", 32, "T"),
        (3, "Justin Brown", "France", "Hey Oh", "2013", 29, "T"),
        (4, "Rose White", "France", "Sun", "2003", 41, "F"),
        (5, "John Nizinik", "France", "Gentleman", "2014", 43, "T"),
        (6, "Tribal King", "France", "Love", "2016", 25, "T"),
    ],
    "concert": [
        (1, "Auditions", "Free choice", "1", "2014"),
        (2, "Super bootcamp", "Free choice 2", "2", "2014"),
        (3, "Home Visits", "Bleeding Love", "2", "2015"),
        (4, "Week 1", "Wide Awake", "10", "2014"),
        (5, "Week 1", "Happy Tonight", "9", "2015"),
        (6, "Week 2", "Party All Night", "7", "2015"),
    ],
    "singer_in_concert": [
        (1, "2"), (1, "3"), (1, "5"), (2, "3"), (2, "6"),
        (3, "5"), (4, "4"), (5, "6"), (5, "3"), (6, "2"),
    ],
}

CONCERT_SINGER_EXPECTED = {
    "concert.Stadium_ID->stadium.Stadium_ID",
    "singer_in_concert.concert_ID->concert.concert_ID",
    "singer_in_concert.Singer_ID->singer.Singer_ID",
}


# ---------------------------------------------------------------------- pets_1

PETS_DDL = [
    """CREATE TABLE Student (
        StuID INTEGER PRIMARY KEY, LName TEXT, Fname TEXT, Age INTEGER,
        Sex TEXT, Major INTEGER, Advisor INTEGER, city_code TEXT)""",
    """CREATE TABLE Pets (
        PetID INTEGER PRIMARY KEY, PetType TEXT, pet_age INTEGER, weight REAL)""",
    """CREATE TABLE Has_Pet (StuID INTEGER, PetID INTEGER)""",
]

PETS_DATA = {
    "Student": [
        (1001, "Smith", "Linda", 18, "F", 600, 1121, "BAL"),
        (1002, "Kim", "Tracy", 19, "F", 600, 7712, "HKG"),
        (1003, "Jones", "Shiela", 21, "F", 600, 7792, "WAS"),
        (1004, "Kumar", "Dinesh", 20, "M", 600, 8423, "CHI"),
        (1005, "Gompers", "Paul", 26, "M", 600, 1121, "YYZ"),
        (1006, "Schultz", "Andy", 18, "M", 600, 1148, "BAL"),
        (1007, "Apap", "Lisa", 18, "F", 600, 8918, "PIT"),
        (1008, "Nelson", "Jandy", 20, "F", 600, 9172, "BAL"),
    ],
    "Pets": [
        (2001, "cat", 3, 12.0),
        (2002, "dog", 2, 13.4),
        (2003, "dog", 1, 9.3),
        (2004, "cat", 5, 7.1),
        (2005, "hamster", 1, 0.6),
    ],
    "Has_Pet": [
        (1001, 2001), (1002, 2002), (1002, 2003),
        (1003, 2004), (1005, 2005), (1007, 2001),
    ],
}

PETS_EXPECTED = {
    "Has_Pet.StuID->Student.StuID",
    "Has_Pet.PetID->Pets.PetID",
}


# ------------------------------------------------------------------- network_1
# The adversarial case: the referenced key is called "ID", and the columns
# referencing it are called "student_id", "friend_id", and "liked_id".

NETWORK_DDL = [
    """CREATE TABLE Highschooler (ID INTEGER PRIMARY KEY, name TEXT, grade INTEGER)""",
    """CREATE TABLE Friend (student_id INTEGER, friend_id INTEGER,
        PRIMARY KEY (student_id, friend_id))""",
    """CREATE TABLE Likes (student_id INTEGER, liked_id INTEGER,
        PRIMARY KEY (student_id, liked_id))""",
]

NETWORK_DATA = {
    "Highschooler": [
        (1510, "Jordan", 9), (1689, "Gabriel", 9), (1381, "Tiffany", 9),
        (1709, "Cassandra", 9), (1101, "Haley", 10), (1782, "Andrew", 10),
        (1468, "Kris", 10), (1641, "Brittany", 10), (1247, "Alexis", 11),
        (1316, "Austin", 11), (1911, "Gabriel", 11), (1501, "Jessica", 11),
        (1304, "Jordan", 12), (1025, "John", 12), (1934, "Kyle", 12),
        (1661, "Logan", 12),
    ],
    "Friend": [
        (1510, 1381), (1510, 1689), (1689, 1709), (1381, 1247),
        (1709, 1247), (1689, 1782), (1782, 1468), (1782, 1316),
        (1782, 1304), (1468, 1101), (1468, 1641), (1101, 1641),
        (1247, 1911), (1247, 1501), (1911, 1501), (1501, 1934),
        (1934, 1304), (1304, 1661), (1661, 1025), (1025, 1934),
    ],
    "Likes": [
        (1689, 1709), (1709, 1689), (1782, 1709), (1911, 1247),
        (1247, 1468), (1641, 1468), (1316, 1304), (1501, 1934),
        (1934, 1501), (1025, 1101),
    ],
}

NETWORK_EXPECTED = {
    "Friend.student_id->Highschooler.ID",
    "Friend.friend_id->Highschooler.ID",
    "Likes.student_id->Highschooler.ID",
    "Likes.liked_id->Highschooler.ID",
}


# -------------------------------------------------------------- employee_hire
# Three-way schema with a shop/employee/evaluation shape.

HIRE_DDL = [
    """CREATE TABLE employee (
        Employee_ID INTEGER PRIMARY KEY, Name TEXT, Age INTEGER, City TEXT)""",
    """CREATE TABLE shop (
        Shop_ID INTEGER PRIMARY KEY, Name TEXT, Location TEXT,
        District TEXT, Number_products INTEGER, Manager_name TEXT)""",
    """CREATE TABLE hiring (
        Shop_ID INTEGER, Employee_ID INTEGER PRIMARY KEY,
        Start_from TEXT, Is_full_time TEXT)""",
    """CREATE TABLE evaluation (
        Employee_ID TEXT, Year_awarded TEXT, Bonus REAL,
        PRIMARY KEY (Employee_ID, Year_awarded))""",
]

HIRE_DATA = {
    "employee": [
        (1, "George Chuter", 23, "Bristol"), (2, "Lee Mears", 29, "Bath"),
        (3, "Mark Regan", 43, "Bristol"), (4, "Jason Hobson", 30, "Bristol"),
        (5, "Tim Payne", 29, "Wasps"), (6, "Andrew Sheridan", 28, "Sale"),
        (7, "Matt Stevens", 29, "Bath"), (8, "Phil Vickery", 40, "Wasps"),
        (9, "Steve Borthwick", 32, "Bath"), (10, "Louis Deacon", 36, "Leicester"),
    ],
    "shop": [
        (1, "FC Haka", "Valkeakoski", "Tehtaan kentta", 3516, "Olli Huttunen"),
        (2, "HJK", "Helsinki", "Finnair Stadium", 10770, "Antti Muurinen"),
        (3, "FC Honka", "Espoo", "Tapiolan Urheilupuisto", 6000, "Mika Lehkosuo"),
        (4, "FC Inter", "Turku", "Veritas Stadion", 10000, "Job Dragtsma"),
        (5, "FF Jaro", "Pietarsaari", "Jakobstads Centralplan", 5000, "Mika Laurikainen"),
        (6, "FC KooTeePee", "Kotka", "Arto Tolsa Areena", 4780, "Tommi Kautonen"),
        (7, "KuPS", "Kuopio", "Magnum Areena", 3500, "Kai Nyyssonen"),
        (8, "FC Lahti", "Lahti", "Lahden Stadion", 15000, "Ilkka Makela"),
    ],
    "hiring": [
        (1, 1, "2009", "T"), (1, 2, "2003", "T"), (8, 3, "2011", "F"),
        (4, 4, "2012", "T"), (5, 5, "2013", "T"), (2, 6, "2010", "F"),
        (6, 7, "2008", "T"),
    ],
    "evaluation": [
        ("1", "2011", 3000.0), ("2", "2015", 3200.0), ("1", "2016", 2900.0),
        ("4", "2017", 3200.0), ("10", "2018", 3200.0),
    ],
}

HIRE_EXPECTED = {
    "hiring.Shop_ID->shop.Shop_ID",
    "hiring.Employee_ID->employee.Employee_ID",
    "evaluation.Employee_ID->employee.Employee_ID",
}


SPIDER_DATABASES = {
    "concert_singer": (CONCERT_SINGER_DDL, CONCERT_SINGER_DATA, CONCERT_SINGER_EXPECTED),
    "pets_1": (PETS_DDL, PETS_DATA, PETS_EXPECTED),
    "network_1": (NETWORK_DDL, NETWORK_DATA, NETWORK_EXPECTED),
    "employee_hire": (HIRE_DDL, HIRE_DATA, HIRE_EXPECTED),
}


def build_spider_db(name: str, directory: Path | str) -> Path:
    """Create one Spider replica inside ``directory`` and return its path."""
    ddl, data, _ = SPIDER_DATABASES[name]
    return _build(Path(directory) / f"{name}.sqlite", ddl, data)


def build_all(directory: Path | str) -> dict[str, Path]:
    return {name: build_spider_db(name, directory) for name in SPIDER_DATABASES}
