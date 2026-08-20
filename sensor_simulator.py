"""
Симулятор IoT-пристрою.

Імітує поведінку реального ESP32-вузла з підключеними датчиками:
    - DHT22 (температура повітря + вологість)
    - DS18B20 (температура тіста — продубльовано, для крос-валідації)
    - HX711 + тензодатчик (вага тіста)
    - HC-SR04 (ультразвуковий датчик відстані для розрахунку об'єму)

Запускається ОКРЕМИМ процесом і надсилає дані до Flask-сервера
через HTTP POST /api/sensor_data. Це повністю імітує реальну роботу
IoT-системи: на стороні ESP32 — Wi-Fi + HTTPClient.

В Wokwi (firmware/esp32_main.ino) той самий протокол реалізовано
на Arduino C++ — для демонстрації, що симулятор замінюється на
справжнє залізо без зміни серверної частини.
"""

import time
import random
import math
import requests
import argparse

from dough_model import (
    DoughState, step_volume, should_mix, is_overproofed,
    yeast_activity, predict_volume,
)


class Sensor:
    """Базовий клас сенсора з шумом і похибкою."""

    def __init__(self, noise_std=0.0, bias=0.0):
        self.noise_std = noise_std
        self.bias = bias

    def measure(self, true_value: float) -> float:
        return true_value + random.gauss(self.bias, self.noise_std)


class DHT22(Sensor):
    """Температура ±0.2°C, вологість ±1.5%."""
    def __init__(self):
        super().__init__(noise_std=0.2)
        self.humidity_sensor = Sensor(noise_std=1.5)

    def read(self, true_temp, true_humidity):
        return self.measure(true_temp), self.humidity_sensor.measure(true_humidity)


class DS18B20(Sensor):
    """Точніший термометр, ±0.2°C."""
    def __init__(self):
        super().__init__(noise_std=0.2)

    def read(self, true_temp):
        return self.measure(true_temp)


class HX711(Sensor):
    """Тензодатчик, ±0.5 г (для тіста це достатня точність)."""
    def __init__(self):
        super().__init__(noise_std=0.5)

    def read(self, true_weight):
        return max(0.0, self.measure(true_weight))


class HCSR04(Sensor):
    """Ультразвуковий датчик. Вимірює відстань до поверхні тіста.
    Об'єм обчислюється: V = base_area * (H_max - distance)."""
    def __init__(self, base_area_cm2=78.5, h_max_cm=20.0):
        # за замовчуванням ємність діаметром 10 см і висотою 20 см
        super().__init__(noise_std=0.3)
        self.base_area = base_area_cm2
        self.h_max = h_max_cm

    def read(self, true_volume):
        true_height = true_volume / self.base_area
        distance = self.h_max - true_height
        measured_distance = max(0.0, self.measure(distance))
        measured_height = self.h_max - measured_distance
        return max(0.0, measured_height * self.base_area)


def post_to_server(server_url, payload, verbose=True):
    try:
        r = requests.post(server_url, json=payload, timeout=2)
        if r.status_code == 200:
            data = r.json()
            return True, data.get("session_id"), data.get("mix_count", 0)
        if verbose:
            print(f"⚠ Сервер відповів {r.status_code}: {r.text}")
        return False, None, None
    except requests.exceptions.RequestException as e:
        if verbose:
            print(f"⚠ Помилка з'єднання: {e}")
        return False, None, None


def simulation_loop(
    server_url: str,
    initial_volume: float,
    weight: float,
    target_temperature: float,
    target_humidity: float,
    interval_s: float = 2.0,
    time_scale: float = 30.0,   # 1 реальна секунда = 30 модельних
    verbose: bool = True,
):
    """
    Головний цикл симуляції.
    Кожні interval_s секунд:
        1) робить крок моделі (з urахуванням time_scale)
        2) знімає показання з усіх сенсорів (з шумом)
        3) надсилає JSON-пакет на сервер
    """
    state = DoughState(
        volume=initial_volume,
        initial_volume=initial_volume,
        weight=weight,
        elapsed_min=0.0,
        temperature=20.0,   # стартова кімнатна
        humidity=55.0,      # стартова кімнатна
    )

    dht = DHT22()
    ds = DS18B20()
    hx = HX711()
    us = HCSR04()

    if verbose:
        print(f"▶ Симулятор запущено. V0={initial_volume} см³, W={weight} г")
        print(f"  Цільова температура: {target_temperature}°C, вологість: {target_humidity}%")
        print(f"  Час симуляції прискорений у {time_scale} разів.")

    current_session_id = None
    current_mix_count = 0

    while True:
        # Симетричний PID-подібний регулятор: нагрів і охолодження однаково швидкі
        state.temperature += (target_temperature - state.temperature) * 0.15 + random.gauss(0, 0.05)
        state.humidity += (target_humidity - state.humidity) * 0.12 + random.gauss(0, 0.3)
        state.humidity = max(20.0, min(95.0, state.humidity))

        # Крок моделі сходження
        dt_min = (interval_s * time_scale) / 60.0
        state.volume = step_volume(state, dt_min)
        state.elapsed_min += dt_min

        # Невелика втрата ваги через випаровування
        state.weight = max(0.0, state.weight - 0.0001 * weight * dt_min)

        # Зчитуємо сенсори
        t_air, h_air = dht.read(state.temperature, state.humidity)
        t_dough = ds.read(state.temperature - 1.0)  # тісто трохи холодніше за повітря
        w = hx.read(state.weight)
        v = us.read(state.volume)

        payload = {
            "device_id": "esp32-dough-01",
            "temperature_air": round(t_air, 2),
            "temperature_dough": round(t_dough, 2),
            "humidity": round(h_air, 1),
            "weight": round(w, 1),
            "volume": round(v, 1),
            "elapsed_min": round(state.elapsed_min, 2),
            "activity": round(yeast_activity(state.temperature), 3),
        }

        ok, session_id, mix_count = post_to_server(server_url, payload, verbose=verbose)
        # Нова сесія — повний скид
        if session_id is not None and session_id != current_session_id:
            current_session_id = session_id
            current_mix_count = mix_count or 0
            state.volume = initial_volume
            state.weight = weight
            state.elapsed_min = 0.0
            if verbose:
                print(f"  ↺ Нова сесія #{session_id} — об'єм скинуто до {initial_volume} см³")
        # Перемішування — об'єм падає назад до початкового
        elif mix_count is not None and mix_count != current_mix_count:
            current_mix_count = mix_count
            state.volume = initial_volume
            if verbose:
                print(f"  ↻ Перемішування #{mix_count} — об'єм скинуто до {initial_volume} см³")
        if verbose:
            mix_flag = "MIX!" if should_mix(state) else "    "
            over_flag = "OVER!" if is_overproofed(state) else "     "
            print(
                f"t={state.elapsed_min:6.1f} хв | "
                f"T={t_air:5.1f}°C | H={h_air:4.1f}% | "
                f"W={w:6.1f} г | V={v:7.1f} см³ "
                f"(×{v/initial_volume:.2f}) {mix_flag} {over_flag} "
                f"{'✓' if ok else '✗'}"
            )

        time.sleep(interval_s)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="IoT sensor simulator for dough rising")
    parser.add_argument("--server", default="http://127.0.0.1:5000/api/sensor_data")
    parser.add_argument("--volume", type=float, default=500.0, help="Initial volume, cm³")
    parser.add_argument("--weight", type=float, default=500.0, help="Initial weight, g")
    parser.add_argument("--temp", type=float, default=32.0, help="Target temperature, °C")
    parser.add_argument("--humidity", type=float, default=75.0, help="Target humidity, %%")
    parser.add_argument("--interval", type=float, default=2.0, help="Send interval, seconds")
    parser.add_argument("--scale", type=float, default=30.0, help="Time scale factor")
    args = parser.parse_args()

    simulation_loop(
        server_url=args.server,
        initial_volume=args.volume,
        weight=args.weight,
        target_temperature=args.temp,
        target_humidity=args.humidity,
        interval_s=args.interval,
        time_scale=args.scale,
    )
