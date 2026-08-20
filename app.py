"""
Головний сервер IoT-системи управління сходженням тіста.

Архітектура:
    - Flask  : REST API + рендеринг HTML-сторінок
    - SocketIO : real-time потік сенсорних даних до клієнта
    - SQLite : зберігання рецептів, сесій, логів, подій
    - HTTP POST /api/sensor_data : ендпоінт для ESP32 / симулятора

Запуск:
    python app.py
Потім окремо в іншому терміналі:
    python sensor_simulator.py
"""

from flask import Flask, render_template, request, jsonify, redirect, url_for, session
from flask_socketio import SocketIO, emit
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from datetime import datetime
import threading
import json
import os

import database as db
from dough_model import (
    predict_volume, predict_ready_time, yeast_activity,
    humidity_factor, effective_rate,
)

# ==================== Авторизація ====================

CONFIG_FILE = os.path.join(os.path.dirname(__file__), "config.json")
DEFAULT_PASSWORD = "dough2025"


def _load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, encoding="utf-8") as f:
            return json.load(f)
    cfg = {"password_hash": generate_password_hash(DEFAULT_PASSWORD)}
    _save_config(cfg)
    return cfg


def _save_config(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f)


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("auth"):
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("DOUGH_IOT_SECRET_KEY", os.urandom(24).hex())
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")


# Глобальний стан активної сесії (в реальній системі — окремий сервіс)
class AppState:
    def __init__(self):
        self.active_session_id = None
        self.active_recipe = None
        self.initial_volume = 500.0
        self.last_reading = None
        self.mix_count = 0
        self.is_paused = False
        self.awaiting_deflation = False  # True між авто-міксом і підтвердженням deflation
        self.lock = threading.Lock()


state = AppState()


# ==================== HTML маршрути ====================

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        pwd = request.form.get("password", "")
        cfg = _load_config()
        if check_password_hash(cfg["password_hash"], pwd):
            session["auth"] = True
            return redirect(url_for("index"))
        error = "Невірний пароль"
    changed = request.args.get("changed")
    return render_template("login.html", error=error, changed=changed)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/settings", methods=["GET", "POST"])
@login_required
def settings_page():
    error = None
    if request.method == "POST":
        current = request.form.get("current_password", "")
        new_pwd = request.form.get("new_password", "")
        confirm = request.form.get("confirm_password", "")
        cfg = _load_config()
        if not check_password_hash(cfg["password_hash"], current):
            error = "Поточний пароль невірний"
        elif len(new_pwd) < 4:
            error = "Мінімальна довжина пароля — 4 символи"
        elif new_pwd != confirm:
            error = "Паролі не збігаються"
        else:
            cfg["password_hash"] = generate_password_hash(new_pwd)
            _save_config(cfg)
            session.clear()
            return redirect(url_for("login", changed=1))
    return render_template("settings.html", error=error)


@app.route("/")
@login_required
def index():
    recipes = db.list_recipes()
    return render_template("index.html", recipes=recipes)


@app.route("/recipes")
@login_required
def recipes_page():
    recipes = db.list_recipes()
    detailed = [db.get_recipe(r["id"]) for r in recipes]
    ingredients = db.list_ingredients()
    return render_template("recipes.html", recipes=detailed, ingredients=ingredients)


@app.route("/history")
@login_required
def history_page():
    sessions = db.list_sessions()
    return render_template("history.html", sessions=sessions)


@app.route("/history/<int:session_id>")
@login_required
def session_detail(session_id):
    logs = db.get_session_logs(session_id)
    events = db.get_session_events(session_id)
    return render_template("session_detail.html",
                           session_id=session_id, logs=logs, events=events)


# ==================== REST API: рецепти ====================

@app.route("/api/recipes", methods=["GET"])
def api_list_recipes():
    return jsonify(db.list_recipes())


@app.route("/api/recipes/<int:recipe_id>", methods=["GET"])
def api_get_recipe(recipe_id):
    r = db.get_recipe(recipe_id)
    if not r:
        return jsonify({"error": "not found"}), 404
    return jsonify(r)


@app.route("/api/recipes", methods=["POST"])
def api_create_recipe():
    data = request.json
    rid = db.create_recipe(
        data["name"],
        data.get("description", ""),
        data.get("target_temperature", 32.0),
        data.get("target_humidity", 75.0),
        data.get("target_volume_ratio", 2.0),
        data.get("ingredients", []),
    )
    return jsonify({"id": rid}), 201


@app.route("/api/recipes/<int:recipe_id>", methods=["PUT"])
def api_update_recipe(recipe_id):
    data = request.json
    db.update_recipe(
        recipe_id,
        data["name"],
        data.get("description", ""),
        data.get("target_temperature", 32.0),
        data.get("target_humidity", 75.0),
        data.get("target_volume_ratio", 2.0),
        data.get("ingredients", []),
    )
    return jsonify({"ok": True})


@app.route("/api/recipes/<int:recipe_id>", methods=["DELETE"])
def api_delete_recipe(recipe_id):
    db.delete_recipe(recipe_id)
    return jsonify({"ok": True})


@app.route("/api/ingredients", methods=["GET"])
def api_list_ingredients():
    return jsonify(db.list_ingredients())


# ==================== REST API: керування процесом ====================

@app.route("/api/start", methods=["POST"])
def api_start():
    data = request.json
    recipe_id = data.get("recipe_id")
    recipe = db.get_recipe(recipe_id)
    if not recipe:
        return jsonify({"error": "recipe not found"}), 404

    with state.lock:
        if state.active_session_id is not None:
            return jsonify({"error": "session already running"}), 400

        state.active_session_id = db.start_session(recipe_id)
        state.active_recipe = recipe
        state.initial_volume = max(50.0, recipe["total_weight"])
        state.mix_count = 0
        state.is_paused = False
        state.awaiting_deflation = False
        state.last_reading = None  # скидаємо, щоб перший реальний v став базою

        db.log_event(state.active_session_id, "start",
                     f"Розпочато сесію за рецептом '{recipe['name']}'")

    socketio.emit("session_started", {
        "session_id": state.active_session_id,
        "recipe": recipe,
        "initial_volume": state.initial_volume,
    })
    return jsonify({"session_id": state.active_session_id})


@app.route("/api/stop", methods=["POST"])
def api_stop():
    with state.lock:
        if state.active_session_id is None or state.is_paused:
            return jsonify({"error": "no active session"}), 400
        sid = state.active_session_id
        state.is_paused = True
        db.log_event(sid, "pause", "Сесію призупинено користувачем")

    socketio.emit("session_paused", {"session_id": sid})
    return jsonify({"ok": True})


@app.route("/api/resume", methods=["POST"])
def api_resume():
    with state.lock:
        if state.active_session_id is None or not state.is_paused:
            return jsonify({"error": "no paused session"}), 400
        sid = state.active_session_id
        state.is_paused = False
        db.log_event(sid, "resume", "Сесію відновлено")

    socketio.emit("session_resumed", {"session_id": sid})
    return jsonify({"ok": True})


@app.route("/api/finish", methods=["POST"])
def api_finish():
    with state.lock:
        if state.active_session_id is None:
            return jsonify({"error": "no active session"}), 400
        sid = state.active_session_id
        last = state.last_reading or {}
        db.finish_session(
            sid,
            weight=last.get("weight", 0),
            volume=last.get("volume", 0),
            status="finished",
        )
        db.log_event(sid, "finish",
                     f"Тісто готове. W={last.get('weight',0):.1f} г, "
                     f"V={last.get('volume',0):.1f} см³")
        state.active_session_id = None
        state.active_recipe = None
        state.last_reading = None
        state.is_paused = False

    socketio.emit("session_finished", {"session_id": sid})
    return jsonify({"ok": True})


@app.route("/api/manual_mix", methods=["POST"])
def api_manual_mix():
    with state.lock:
        if state.active_session_id is None:
            return jsonify({"error": "no active session"}), 400
        sid = state.active_session_id
        state.mix_count += 1
        # Після перемішування об'єм падає — скидаємо базовий об'єм,
        # щоб прогноз і відношення V/V₀ рахувались від нової точки.
        if state.last_reading and state.last_reading.get("volume"):
            state.initial_volume = state.last_reading["volume"]
        db.log_event(sid, "manual_mix",
                     f"Ручне перемішування #{state.mix_count}")
    socketio.emit("manual_mix", {"count": state.mix_count})
    return jsonify({"ok": True, "count": state.mix_count})


# ==================== Ендпоінт для IoT-пристроїв ====================

@app.route("/api/sensor_data", methods=["POST"])
def api_sensor_data():
    """
    Цей ендпоінт викликається ESP32-симулятором або реальним залізом.
    Дані зберігаються в БД та одразу транслюються в браузер через SocketIO.
    """
    data = request.json or {}
    t = data.get("temperature_air") or data.get("temperature_dough") or data.get("temperature")
    h = data.get("humidity")
    w = data.get("weight")
    v = data.get("volume")

    with state.lock:
        sid = state.active_session_id
        if sid is not None:
            # Перший показник після старту — встановлюємо реальний початковий об'єм
            if state.last_reading is None and v is not None and v > 0:
                state.initial_volume = v

            db.log_sensor_reading(sid, t, h, w, v)

            # Авто-перемішування: при досягненні цільового об'єму
            if state.active_recipe and v is not None and v > 0:
                ratio = v / state.initial_volume if state.initial_volume else 0
                target_ratio = state.active_recipe["target_volume_ratio"]

                # Після міксу чекаємо deflation — коли v впаде нижче 80% від
                # поточного initial_volume, встановлюємо новий baseline
                if state.awaiting_deflation and v < state.initial_volume * 0.8:
                    state.initial_volume = v
                    state.awaiting_deflation = False

                if not state.awaiting_deflation and ratio >= target_ratio:
                    state.mix_count += 1
                    state.awaiting_deflation = True  # блокуємо повторний тригер
                    db.log_event(sid, "auto_mix",
                                 f"Автоматичне перемішування (V/V0={ratio:.2f})")
                    socketio.emit("auto_mix",
                                  {"count": state.mix_count, "ratio": ratio})

        state.last_reading = data

    # Real-time для UI: додаємо прогнози
    prediction = {}
    if state.active_recipe:
        recipe = state.active_recipe
        # ETA рахуємо за цільовими умовами рецепту, а не поточними —
        # інакше під час прогріву піч показує 300+ хв, що вводить в оману.
        prediction["time_to_ready_min"] = predict_ready_time(
            state.initial_volume, v or state.initial_volume,
            recipe["target_volume_ratio"],
            recipe["target_temperature"], recipe["target_humidity"],
        )
        prediction["yeast_activity"] = yeast_activity(t or 32.0)
        prediction["k_eff"] = effective_rate(t or 32.0, h or 75.0)

    socketio.emit("sensor_update", {**data, "prediction": prediction})
    return jsonify({"ok": True, "session_id": state.active_session_id, "mix_count": state.mix_count})


@app.route("/api/state", methods=["GET"])
def api_state():
    with state.lock:
        return jsonify({
            "active_session_id": state.active_session_id,
            "active_recipe": state.active_recipe,
            "initial_volume": state.initial_volume,
            "mix_count": state.mix_count,
            "last_reading": state.last_reading,
            "is_paused": state.is_paused,
        })


# ==================== Прогнози / аналітика ====================

@app.route("/api/predict_curve", methods=["POST"])
def api_predict_curve():
    """
    Будує криву прогнозного об'єму V(t) для заданих параметрів.
    Використовується клієнтом для відображення «ідеальної» кривої
    поруч з фактичною.
    """
    data = request.json
    v0 = data.get("initial_volume", 500.0)
    t = data.get("temperature", 32.0)
    h = data.get("humidity", 75.0)
    duration_min = data.get("duration_min", 120)

    points = []
    for minute in range(0, int(duration_min) + 1, 5):
        v = predict_volume(v0, minute, t, h)
        points.append({"minute": minute, "volume": v})

    return jsonify({
        "points": points,
        "k_eff": effective_rate(t, h),
        "activity": yeast_activity(t),
    })


# ==================== SocketIO ====================

@socketio.on("connect")
def on_connect():
    emit("hello", {"msg": "З'єднано з сервером IoT-пекарні"})


@socketio.on("disconnect")
def on_disconnect():
    pass


# ==================== Точка входу ====================

if __name__ == "__main__":
    db.init_db()
    print("=" * 60)
    print("  IoT-система управління сходженням тіста")
    print("  Сервер запущено на http://127.0.0.1:5000")
    print("  Запустіть симулятор: python sensor_simulator.py")
    print("=" * 60)
    socketio.run(app, host="0.0.0.0", port=5000, debug=False, allow_unsafe_werkzeug=True)
