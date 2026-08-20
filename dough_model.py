"""
Математична модель сходження тіста.

Модель базується на двох принципах:
1. Активність дріжджів описується гаусовою залежністю від температури
   з оптимумом близько 32 °C (305 K) — це емпіричне узагальнення
   правила Q10 для біохімічних реакцій бродіння.
2. Зміна об'єму тіста описується логістичним зростанням з насиченням,
   що обмежене максимальним об'ємом V_max (приблизно 2.5–3 × V0).
3. Вологість впливає мультиплікативно через сигмоїдний фактор
   з оптимумом близько 75 %.

Диференціальне рівняння:
    dV/dt = k0 · activity(T) · humidity_factor(H) · (V_max − V)

де:
    activity(T) = exp(−((T − T_opt)^2) / (2σ^2))
    humidity_factor(H) = 1 / (1 + exp(−α(H − H_min)))

Для сталих T і H розв'язок має вигляд:
    V(t) = V_max − (V_max − V0) · exp(−k_eff · t)
    k_eff = k0 · activity(T) · humidity_factor(H)

Цей модуль використовується симулятором ESP32 для генерації
правдоподібних даних і backend-сервером для прогнозування часу,
коли тісто буде готове до випікання.
"""

import math
from dataclasses import dataclass


# ---- Константи моделі (підбираються емпірично за літературою) ----

T_OPT_C = 32.0          # оптимальна температура бродіння, °C
T_OPT_K = T_OPT_C + 273.15
T_SIGMA = 8.0           # стандартне відхилення для гаусової активності, °C
H_MIN = 60.0            # мінімально комфортна вологість, %
H_ALPHA = 0.15          # крутість сигмоїди для вологості
K0 = 0.025              # базова константа швидкості (1/хв)
V_MAX_RATIO = 3.2       # коефіцієнт максимального об'єму (V_max / V0)


@dataclass
class DoughState:
    """Стан тіста в певний момент часу."""
    volume: float       # поточний об'єм, см³
    initial_volume: float  # початковий об'єм, см³
    weight: float       # вага, г
    elapsed_min: float  # минулий час від початку сходження, хв
    temperature: float  # поточна температура середовища, °C
    humidity: float     # поточна вологість, %


def yeast_activity(temperature_c: float) -> float:
    """
    Відносна активність дріжджів як функція температури.
    Повертає значення в діапазоні [0, 1], де 1 — це оптимум.

    Модель: гаусова крива з центром у T_OPT_C і шириною T_SIGMA.
    При T < 4 °C активність майже нульова (дріжджі сплять),
    при T > 50 °C — близька до нуля (дріжджі гинуть).
    """
    if temperature_c < 4.0:
        return 0.0
    if temperature_c > 55.0:
        return 0.0
    return math.exp(-((temperature_c - T_OPT_C) ** 2) / (2 * T_SIGMA ** 2))


def humidity_factor(humidity_pct: float) -> float:
    """
    Вплив вологості на сходження тіста.
    При низькій вологості утворюється кірочка, що блокує підйом.
    Модель — сигмоїда з порогом близько H_MIN.
    """
    return 1.0 / (1.0 + math.exp(-H_ALPHA * (humidity_pct - H_MIN)))


def effective_rate(temperature_c: float, humidity_pct: float) -> float:
    """Ефективна константа швидкості k_eff для заданих умов (1/хв)."""
    return K0 * yeast_activity(temperature_c) * humidity_factor(humidity_pct)


def predict_volume(
    initial_volume: float,
    elapsed_min: float,
    temperature_c: float,
    humidity_pct: float,
) -> float:
    """
    Прогноз об'єму тіста через elapsed_min хвилин при сталих T і H.
    Аналітичний розв'язок логістичного рівняння з насиченням.
    """
    v_max = initial_volume * V_MAX_RATIO
    k_eff = effective_rate(temperature_c, humidity_pct)
    if k_eff <= 1e-9:
        return initial_volume
    return v_max - (v_max - initial_volume) * math.exp(-k_eff * elapsed_min)


def predict_ready_time(
    initial_volume: float,
    current_volume: float,
    target_ratio: float,
    temperature_c: float,
    humidity_pct: float,
) -> float:
    """
    Прогнозує, через скільки хвилин тісто досягне об'єму
    target_ratio × initial_volume (зазвичай 2.0 — подвоєння).
    Повертає float('inf'), якщо ціль недосяжна за поточних умов.
    """
    target_volume = initial_volume * target_ratio
    v_max = initial_volume * V_MAX_RATIO
    if target_volume >= v_max:
        return float("inf")
    if current_volume >= target_volume:
        return 0.0
    k_eff = effective_rate(temperature_c, humidity_pct)
    if k_eff <= 1e-9:
        return float("inf")
    # розв'язуємо V(t) = target → t = -1/k * ln((v_max - target)/(v_max - V0))
    numerator = v_max - target_volume
    denominator = v_max - current_volume
    if denominator <= 0:
        return 0.0
    return -math.log(numerator / denominator) / k_eff


def step_volume(state: DoughState, dt_min: float) -> float:
    """
    Чисельний крок інтегрування об'єму на dt_min хвилин уперед
    (метод Ейлера). Використовується симулятором.
    """
    v_max = state.initial_volume * V_MAX_RATIO
    k_eff = effective_rate(state.temperature, state.humidity)
    dV = k_eff * (v_max - state.volume) * dt_min
    return min(state.volume + dV, v_max)


def should_mix(state: DoughState, mix_threshold_ratio: float = 2.0) -> bool:
    """
    Алгоритм автоматичного перемішування (обтискання, punch-down).
    У хлібопекарській практиці тісто обтискають, коли воно
    подвоюється в об'ємі — це усуває надлишок CO2 і вирівнює
    структуру.
    """
    return state.volume >= mix_threshold_ratio * state.initial_volume


def is_overproofed(state: DoughState) -> bool:
    """
    Перевірка на перебродіння: коли об'єм наближається до V_max
    і подальше сходження неможливе — тісто втрачає структуру.
    """
    v_max = state.initial_volume * V_MAX_RATIO
    return state.volume >= 0.95 * v_max


# ---- Демонстрація моделі ----
if __name__ == "__main__":
    # Приклад: 500 г тіста, початковий об'єм 500 см³, T=32°C, H=75%
    print("Активність дріжджів за температурою:")
    for t in [10, 20, 25, 30, 32, 35, 40, 50]:
        print(f"  T={t:5.1f}°C → activity = {yeast_activity(t):.3f}")

    print("\nПрогноз сходження (V0=500 см³, T=32°C, H=75%):")
    for minutes in [0, 15, 30, 45, 60, 90, 120, 180]:
        v = predict_volume(500.0, minutes, 32.0, 75.0)
        ratio = v / 500.0
        print(f"  t={minutes:3d} хв → V={v:7.1f} см³ (×{ratio:.2f})")

    print("\nЧас до подвоєння об'єму:")
    for t in [20, 25, 30, 32, 35]:
        time_needed = predict_ready_time(500.0, 500.0, 2.0, t, 75.0)
        print(f"  T={t}°C → {time_needed:.1f} хв")
