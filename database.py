"""
Модуль роботи з базою даних SQLite.

Схема:
    Ingredients (id, name, unit, default_quantity)
    Recipes (id, name, description, target_temperature, target_humidity)
    RecipeIngredients (id, recipe_id, ingredient_id, amount)  -- M:N зв'язок
    SensorLogs (id, timestamp, temperature, humidity, weight, volume, session_id)
    Sessions (id, recipe_id, started_at, finished_at, status, ready_dough_weight, ready_dough_volume)
    Events (id, session_id, timestamp, event_type, message)
"""

import sqlite3
import os
from contextlib import contextmanager
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "bakery.db")


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    """Створює всі таблиці та наповнює стартовими даними."""
    with get_conn() as conn:
        c = conn.cursor()
        c.executescript("""
        CREATE TABLE IF NOT EXISTS Ingredients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            unit TEXT NOT NULL DEFAULT 'г',
            default_quantity REAL NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS Recipes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            description TEXT,
            target_temperature REAL NOT NULL DEFAULT 32.0,
            target_humidity REAL NOT NULL DEFAULT 75.0,
            target_volume_ratio REAL NOT NULL DEFAULT 2.0
        );

        CREATE TABLE IF NOT EXISTS RecipeIngredients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recipe_id INTEGER NOT NULL,
            ingredient_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            FOREIGN KEY (recipe_id) REFERENCES Recipes(id) ON DELETE CASCADE,
            FOREIGN KEY (ingredient_id) REFERENCES Ingredients(id)
        );

        CREATE TABLE IF NOT EXISTS Sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recipe_id INTEGER,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL DEFAULT 'running',
            ready_dough_weight REAL,
            ready_dough_volume REAL,
            FOREIGN KEY (recipe_id) REFERENCES Recipes(id)
        );

        CREATE TABLE IF NOT EXISTS SensorLogs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            session_id INTEGER,
            temperature REAL,
            humidity REAL,
            weight REAL,
            volume REAL,
            FOREIGN KEY (session_id) REFERENCES Sessions(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS Events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER,
            timestamp TEXT NOT NULL,
            event_type TEXT NOT NULL,
            message TEXT,
            FOREIGN KEY (session_id) REFERENCES Sessions(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_logs_session ON SensorLogs(session_id);
        CREATE INDEX IF NOT EXISTS idx_logs_time ON SensorLogs(timestamp);
        CREATE INDEX IF NOT EXISTS idx_events_session ON Events(session_id);
        """)

        # Стартові інгредієнти
        c.execute("SELECT COUNT(*) FROM Ingredients")
        if c.fetchone()[0] == 0:
            ingredients = [
                ("Борошно пшеничне", "г", 1000),
                ("Цукор", "г", 500),
                ("Дріжджі сухі", "г", 50),
                ("Сіль", "г", 200),
                ("Вершкове масло", "г", 200),
                ("Яйця", "шт", 10),
                ("Молоко", "мл", 1000),
                ("Вода", "мл", 1000),
                ("Шоколад", "г", 300),
                ("Ванільний цукор", "г", 100),
            ]
            c.executemany(
                "INSERT INTO Ingredients (name, unit, default_quantity) VALUES (?, ?, ?)",
                ingredients,
            )

        # Стартові рецепти
        c.execute("SELECT COUNT(*) FROM Recipes")
        if c.fetchone()[0] == 0:
            recipes = [
                ("Тісто для булочки",
                 "Класичне дріжджове тісто, T=32°C, ~45 хв",
                 32.0, 75.0, 2.0),
                ("Тісто для піци",
                 "Тонке тісто, T=28°C, повільне сходження ~60 хв",
                 28.0, 70.0, 1.8),
                ("Тісто для хліба",
                 "Опарне тісто, T=30°C, ~50 хв",
                 30.0, 75.0, 2.2),
                ("Тісто для млинців",
                 "Рідке тісто без сходження",
                 22.0, 60.0, 1.1),
                ("Тісто для ванільного печива",
                 "Пісочне тісто, мінімальне сходження",
                 25.0, 65.0, 1.3),
            ]
            c.executemany(
                """INSERT INTO Recipes
                (name, description, target_temperature, target_humidity, target_volume_ratio)
                VALUES (?, ?, ?, ?, ?)""",
                recipes,
            )

            # Інгредієнти для рецептів (рецепт_id, інгредієнт_id, кількість)
            recipe_ingredients = [
                # Булочка
                (1, 1, 500), (1, 2, 100), (1, 3, 10), (1, 4, 5), (1, 8, 250),
                # Піца
                (2, 1, 400), (2, 3, 7), (2, 4, 8), (2, 8, 240),
                # Хліб
                (3, 1, 600), (3, 3, 12), (3, 4, 10), (3, 8, 360),
                # Млинці
                (4, 1, 200), (4, 5, 50), (4, 6, 2), (4, 7, 500), (4, 2, 30),
                # Печиво
                (5, 1, 400), (5, 2, 150), (5, 10, 10), (5, 5, 100), (5, 6, 1),
            ]
            c.executemany(
                "INSERT INTO RecipeIngredients (recipe_id, ingredient_id, amount) VALUES (?, ?, ?)",
                recipe_ingredients,
            )


# ---- Recipes CRUD ----

def list_recipes():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM Recipes ORDER BY name"
        ).fetchall()
        return [dict(r) for r in rows]


def get_recipe(recipe_id: int):
    with get_conn() as conn:
        recipe = conn.execute(
            "SELECT * FROM Recipes WHERE id = ?", (recipe_id,)
        ).fetchone()
        if not recipe:
            return None
        ingredients = conn.execute(
            """SELECT i.id, i.name, i.unit, ri.amount
               FROM RecipeIngredients ri
               JOIN Ingredients i ON i.id = ri.ingredient_id
               WHERE ri.recipe_id = ?
               ORDER BY i.name""",
            (recipe_id,),
        ).fetchall()
        d = dict(recipe)
        d["ingredients"] = [dict(r) for r in ingredients]
        d["total_weight"] = sum(r["amount"] for r in ingredients if r["unit"] == "г")
        return d


def create_recipe(name, description, t, h, ratio, ingredients):
    """ingredients: list of dicts {ingredient_id, amount}"""
    with get_conn() as conn:
        c = conn.cursor()
        c.execute(
            """INSERT INTO Recipes (name, description, target_temperature,
               target_humidity, target_volume_ratio) VALUES (?, ?, ?, ?, ?)""",
            (name, description, t, h, ratio),
        )
        recipe_id = c.lastrowid
        for item in ingredients:
            c.execute(
                "INSERT INTO RecipeIngredients (recipe_id, ingredient_id, amount) VALUES (?, ?, ?)",
                (recipe_id, item["ingredient_id"], item["amount"]),
            )
        return recipe_id


def update_recipe(recipe_id, name, description, t, h, ratio, ingredients):
    with get_conn() as conn:
        c = conn.cursor()
        c.execute(
            """UPDATE Recipes SET name=?, description=?, target_temperature=?,
               target_humidity=?, target_volume_ratio=? WHERE id=?""",
            (name, description, t, h, ratio, recipe_id),
        )
        c.execute("DELETE FROM RecipeIngredients WHERE recipe_id = ?", (recipe_id,))
        for item in ingredients:
            c.execute(
                "INSERT INTO RecipeIngredients (recipe_id, ingredient_id, amount) VALUES (?, ?, ?)",
                (recipe_id, item["ingredient_id"], item["amount"]),
            )


def delete_recipe(recipe_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM Recipes WHERE id = ?", (recipe_id,))


# ---- Ingredients ----

def list_ingredients():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM Ingredients ORDER BY name"
        ).fetchall()
        return [dict(r) for r in rows]


# ---- Sessions ----

def start_session(recipe_id):
    with get_conn() as conn:
        c = conn.cursor()
        c.execute(
            "INSERT INTO Sessions (recipe_id, started_at, status) VALUES (?, ?, 'running')",
            (recipe_id, datetime.utcnow().isoformat()),
        )
        return c.lastrowid


def finish_session(session_id, weight, volume, status="finished"):
    with get_conn() as conn:
        conn.execute(
            """UPDATE Sessions SET finished_at=?, status=?,
               ready_dough_weight=?, ready_dough_volume=? WHERE id=?""",
            (datetime.utcnow().isoformat(), status, weight, volume, session_id),
        )


def list_sessions(limit=50):
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT s.*, r.name as recipe_name
               FROM Sessions s LEFT JOIN Recipes r ON r.id = s.recipe_id
               ORDER BY s.started_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_session_logs(session_id):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM SensorLogs WHERE session_id = ? ORDER BY timestamp",
            (session_id,),
        ).fetchall()
        return [dict(r) for r in rows]


# ---- Sensor logs ----

def log_sensor_reading(session_id, temperature, humidity, weight, volume):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO SensorLogs
               (timestamp, session_id, temperature, humidity, weight, volume)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (datetime.utcnow().isoformat(), session_id,
             temperature, humidity, weight, volume),
        )


# ---- Events ----

def log_event(session_id, event_type, message):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO Events (session_id, timestamp, event_type, message) VALUES (?, ?, ?, ?)",
            (session_id, datetime.utcnow().isoformat(), event_type, message),
        )


def get_session_events(session_id):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM Events WHERE session_id = ? ORDER BY timestamp",
            (session_id,),
        ).fetchall()
        return [dict(r) for r in rows]


if __name__ == "__main__":
    init_db()
    print(f"База даних створена: {DB_PATH}")
    print(f"Рецептів: {len(list_recipes())}")
    print(f"Інгредієнтів: {len(list_ingredients())}")
