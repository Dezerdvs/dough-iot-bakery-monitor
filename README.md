# DoughIoT — IoT Bakery Fermentation Monitor

![CI](https://github.com/Dezerdvs/dough-iot-bakery-monitor/actions/workflows/ci.yml/badge.svg)

A full-stack IoT web application that monitors bread dough fermentation in real time, predicts when the dough will be ready, and automatically signals a "punch down" (knead) event. Built as a Bachelor's thesis project (Taras Shevchenko National University of Kyiv, IoT Software Technologies program, 2025).

## What it does

- Reads live sensor data (temperature, humidity, weight, volume) from an ESP32 device (or a built-in simulator when no hardware is available)
- Runs a custom mathematical fermentation model (logistic growth + Gaussian yeast-activity curve) to predict dough volume over time and estimate the "ready to bake" moment
- Streams live readings to the browser dashboard via WebSockets (no page refresh needed)
- Stores recipes, sessions, and sensor logs in a local database
- Has user login and a session history view with charts

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python, Flask, Flask-SocketIO |
| Frontend | HTML, CSS, vanilla JS, Chart.js |
| Database | SQLite |
| IoT device | ESP32 firmware (C++, Arduino/Wokwi-compatible) + Python sensor simulator |

## Architecture

```
ESP32 device (or Python simulator)
        │  HTTP POST /api/sensor_data
        ▼
   Flask backend  ──────────►  SQLite (recipes, sessions, logs)
        │
        │  WebSocket (Socket.IO)
        ▼
   Browser dashboard (live charts, history, recipes)
```

## Running it locally

```bash
pip install -r requirements.txt

# terminal 1 — start the server
python app.py          # http://127.0.0.1:5000

# terminal 2 — start the simulated IoT sensor
python sensor_simulator.py --temp 30 --humidity 75 --scale 60
```

Default login password is set in `config.json` (`dough2025` out of the box).

## Project layout

```
app.py                 Flask server: REST API, WebSocket events, auth
dough_model.py          Fermentation math model (the scientific core)
sensor_simulator.py     Simulates an ESP32 sending sensor readings
database.py              SQLite access layer
firmware/esp32_main.ino  Real ESP32 firmware for physical sensors
templates/               Dashboard, login, recipes, session history pages
static/                  CSS + JS for the dashboard
```

## Background

This is a diploma (thesis) project applying IoT sensing and a physics-based fermentation model to a practical kitchen problem: knowing exactly when dough is ready without guesswork.
