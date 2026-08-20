# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

DoughIoT is a Flask-based IoT web application for monitoring yeast dough fermentation in real time. It combines a Python backend with WebSocket-driven frontend updates and an ESP32 firmware component. A Python sensor simulator allows full testing without hardware.

## Running the Application

```bash
# Install dependencies
pip install -r requirements.txt

# Start the Flask server (initializes SQLite DB automatically, listens on http://127.0.0.1:5000)
python app.py

# In a second terminal, start the sensor simulator (posts to /api/sensor_data every 2s)
python sensor_simulator.py

# Optional simulator flags: --temp 30 --humidity 75 --scale 60 --volume 500 --weight 500
```

There is no formal test suite. Testing is done manually via the web UI and simulator.

## Architecture

### Data Flow

1. `sensor_simulator.py` (or real ESP32) POSTs JSON sensor readings to `POST /api/sensor_data`
2. `app.py` logs readings to SQLite via `database.py`, runs predictions via `dough_model.py`, then broadcasts a `sensor_update` SocketIO event
3. Browser receives SocketIO events and updates Chart.js graphs and metric cards in real time
4. User actions (start/stop/finish/mix) POST to `/api/*` REST endpoints, which update `AppState` and emit SocketIO events back to all clients

### Key Files

| File | Responsibility |
|---|---|
| `app.py` | Flask server, REST API, SocketIO events, `AppState` thread-safe global state |
| `dough_model.py` | Mathematical fermentation model (logistic volume growth, yeast activity curves) |
| `database.py` | SQLite schema + CRUD; auto-initializes with 5 starter recipes on first run |
| `sensor_simulator.py` | Realistic multi-sensor emulator; uses `dough_model.py` to compute volume growth |
| `firmware/esp32_main.ino` | Arduino/ESP32 firmware; reads DHT22, DS18B20, HX711, HC-SR04 and POSTs JSON |
| `templates/` | Jinja2 HTML; `base.html` is the master layout |
| `static/js/dashboard.js` | Primary frontend logic: SocketIO client, Chart.js, all button handlers |

### Mathematical Model (`dough_model.py`)

- Yeast activity: Gaussian centered at 32°C with σ=8°C
- Humidity factor: sigmoid centered at 60% RH
- Volume growth: logistic ODE with `V_max = 2.6 × V_initial`
- Key functions: `predict_volume()`, `predict_ready_time()`, `should_mix()`, `is_overproofed()`

### AppState (`app.py`)

`AppState` is a threading-lock-protected singleton holding active session context: `active_session_id`, `active_recipe`, `initial_volume`, `mix_count`. All API handlers that read or write session state must use `with app_state.lock:`.

### Database Schema (`database.py`)

- `Recipes` + `RecipeIngredients` + `Ingredients` — recipe catalog
- `Sessions` — fermentation run records
- `SensorLogs` — time-series readings (temperature, humidity, weight, volume)
- `Events` — process milestones (start, auto_mix, finish, overproofed)

### Sensor Simulator (`sensor_simulator.py`)

Runs a simulation loop at configurable time scale (default 30× realtime). Each sensor class (`DHT22`, `DS18B20`, `HX711`, `HCSR04`) adds realistic noise/bias. Volume is computed by integrating `dough_model.py` each tick, then noised before posting.

## Configuration Constants

- Optimal fermentation temp: `T_OPT_C = 32.0°C` (`dough_model.py`)
- Base growth rate: `K0 = 0.025 min⁻¹` (`dough_model.py`)
- Flask secret key: hardcoded `"dough-iot-secret-2025"` (`app.py`)
- Server binds to `0.0.0.0:5000`
- Simulator default time scale: `30×` realtime; post interval: `2s`
