/* eslint-disable */
// ============================================================
//  Dashboard logic: real-time SocketIO + Chart.js
// ============================================================

const socket = io();

const els = {
    connStatus: document.getElementById('connection-status'),
    connText:   document.getElementById('conn-text'),
    select:     document.getElementById('recipe-select'),
    info:       document.getElementById('recipe-info'),
    btnStart:   document.getElementById('btn-start'),
    btnStop:    document.getElementById('btn-stop'),
    btnMix:     document.getElementById('btn-mix'),
    btnFinish:  document.getElementById('btn-finish'),
    mTemp:      document.getElementById('m-temp'),
    mHum:       document.getElementById('m-hum'),
    mWeight:    document.getElementById('m-weight'),
    mVolume:    document.getElementById('m-volume'),
    mActivity:  document.getElementById('m-activity'),
    mActivityBar: document.getElementById('m-activity-bar'),
    mEta:       document.getElementById('m-eta'),
    mTempTarget:document.getElementById('m-temp-target'),
    mHumTarget: document.getElementById('m-hum-target'),
    mVolRatio:  document.getElementById('m-volume-ratio'),
    eventLog:   document.getElementById('event-log'),
};

let activeRecipe = null;
let initialVolume = 500;
let sessionActive = false;
let sessionPaused = false;
let chartBuffer = [];   // всі точки поточної сесії
let activeRange = null; // null = вся сесія, число = хвилини

// ============================================================
//  Підключення
// ============================================================
let esp32Timer = null;

socket.on('connect', () => {
    els.connStatus.classList.remove('live', 'error');
    els.connStatus.classList.add('warn');
    els.connText.textContent = 'Сервер OK · ESP32 відключений';
});
socket.on('disconnect', () => {
    clearTimeout(esp32Timer);
    els.connStatus.classList.remove('live', 'warn');
    els.connStatus.classList.add('error');
    els.connText.textContent = 'Немає з\'єднання з сервером';
});

function markEsp32Online() {
    clearTimeout(esp32Timer);
    els.connStatus.classList.remove('warn', 'error');
    els.connStatus.classList.add('live');
    els.connText.textContent = 'З\'єднано · ESP32 в мережі';
    // 6 секунд без даних → вважаємо датчик відключеним
    esp32Timer = setTimeout(() => {
        els.connStatus.classList.remove('live');
        els.connStatus.classList.add('warn');
        els.connText.textContent = 'Сервер OK · ESP32 відключений';
    }, 6000);
}

// ============================================================
//  Графік
// ============================================================
const ctx = document.getElementById('main-chart').getContext('2d');
const chart = new Chart(ctx, {
    type: 'line',
    data: {
        labels: [],
        datasets: [
            { label: 'T, °C',   data: [], borderColor: '#d96846', backgroundColor: 'rgba(217,104,70,.08)', yAxisID: 'y1', tension: .25, key: 'temp' },
            { label: 'H, %',    data: [], borderColor: '#3d8db5', backgroundColor: 'rgba(61,141,181,.08)', yAxisID: 'y1', tension: .25, key: 'hum' },
            { label: 'V, см³',  data: [], borderColor: '#b8732a', backgroundColor: 'rgba(184,115,42,.12)',  yAxisID: 'y2', tension: .25, key: 'vol', borderWidth: 2.5 },
            { label: 'Прогноз V, см³', data: [], borderColor: '#b8732a', borderDash: [6, 4], borderWidth: 1.5, backgroundColor: 'transparent', yAxisID: 'y2', tension: .15, pointRadius: 0, key: 'pred' },
        ],
    },
    options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: { legend: { display: false } },
        scales: {
            x: { grid: { display: false }, title: { display: true, text: 'Час, хв' } },
            y1: { type: 'linear', position: 'left', title: { display: true, text: 'T / H' } },
            y2: { type: 'linear', position: 'right', grid: { drawOnChartArea: false }, title: { display: true, text: 'Об\'єм, см³' } },
        },
    },
});

document.querySelectorAll('.legend-toggle input').forEach(inp => {
    inp.addEventListener('change', () => {
        const ds = chart.data.datasets.find(d => d.key === inp.dataset.series);
        if (ds) ds.hidden = !inp.checked;
        chart.update();
    });
});

document.querySelectorAll('.range-btn').forEach(btn => {
    btn.addEventListener('click', () => {
        document.querySelectorAll('.range-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        activeRange = btn.dataset.range === 'all' ? null : parseInt(btn.dataset.range);
        applyTimeRange();
    });
});

function applyTimeRange() {
    let pts = chartBuffer;
    if (activeRange !== null && chartBuffer.length > 0) {
        const latest = chartBuffer[chartBuffer.length - 1].elapsed;
        const cutoff = latest - activeRange;
        pts = chartBuffer.filter(p => p.elapsed >= cutoff);
    }
    chart.data.labels            = pts.map(p => p.elapsed.toFixed(1));
    chart.data.datasets[0].data  = pts.map(p => p.temp);
    chart.data.datasets[1].data  = pts.map(p => p.hum);
    chart.data.datasets[2].data  = pts.map(p => ({ x: p.elapsed, y: p.vol }));
    chart.update('none');
}

// ============================================================
//  Вибір рецепту
// ============================================================
function renderRecipeInfo(r) {
    els.info.classList.remove('hidden');
    els.info.querySelector('.recipe-desc').textContent = r.description || '';
    els.info.querySelector('.target-temp').textContent = r.target_temperature;
    els.info.querySelector('.target-hum').textContent  = r.target_humidity;
    els.info.querySelector('.target-ratio').textContent = r.target_volume_ratio;
    els.info.querySelector('.total-weight .val').textContent = r.total_weight;

    const ul = els.info.querySelector('.ingredient-list');
    ul.textContent = '';
    (r.ingredients || []).forEach(i => {
        const li  = document.createElement('li');
        const nm  = document.createElement('span');
        nm.textContent = i.name;
        const amt = document.createElement('em');
        amt.textContent = `${i.amount} ${i.unit}`;
        li.appendChild(nm);
        li.appendChild(amt);
        ul.appendChild(li);
    });

    els.mTempTarget.textContent = `ціль: ${r.target_temperature} °C`;
    els.mHumTarget.textContent  = `ціль: ${r.target_humidity} %`;
}

els.select.addEventListener('change', async (e) => {
    const id = e.target.value;
    if (!id) { els.info.classList.add('hidden'); activeRecipe = null; return; }
    const resp = await fetch(`/api/recipes/${id}`);
    const r = await resp.json();
    activeRecipe = r;
    initialVolume = Math.max(50, r.total_weight);
    renderRecipeInfo(r);
    drawPredictionCurve();
});

async function drawPredictionCurve() {
    if (!activeRecipe) return;
    const resp = await fetch('/api/predict_curve', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            initial_volume: initialVolume,
            temperature: activeRecipe.target_temperature,
            humidity: activeRecipe.target_humidity,
            duration_min: 120,
        }),
    });
    const data = await resp.json();
    const pred = chart.data.datasets.find(d => d.key === 'pred');
    pred.data = data.points.map(p => ({ x: p.minute, y: p.volume }));
    chart.update();
}

// ============================================================
//  Керування процесом
// ============================================================
els.btnStart.addEventListener('click', async () => {
    if (sessionPaused) {
        const r = await fetch('/api/resume', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
        if (r.ok) {
            sessionPaused = false;
            toggleControls();
            logLine('▶ Сесію відновлено', 'success');
        } else {
            const e = await r.json().catch(() => ({}));
            logLine(`⚠ Не вдалося відновити: ${e.error ?? r.status}`, 'warn');
        }
        return;
    }
    if (!activeRecipe) { logLine('Оберіть рецепт спочатку!', 'warn'); return; }
    const r = await fetch('/api/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ recipe_id: activeRecipe.id }),
    });
    if (r.ok) {
        sessionActive = true;
        sessionPaused = false;
        toggleControls();
        logLine(`▶ Сесію розпочато: ${activeRecipe.name}`, 'success');
        chartBuffer = [];
        chart.data.datasets.forEach(d => { if (d.key !== 'pred') d.data = []; });
        chart.data.labels = [];
        chart.update();
    } else {
        const e = await r.json();
        logLine(`⚠ Помилка: ${e.error}`, 'warn');
    }
});

els.btnStop.addEventListener('click', async () => {
    const r = await fetch('/api/stop', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    if (r.ok) {
        sessionPaused = true;
        toggleControls();
        logLine('⏸ Сесію призупинено — рецепт заблоковано до завершення', 'warn');
    } else {
        const e = await r.json().catch(() => ({}));
        logLine(`⚠ Помилка зупинки: ${e.error ?? r.status}`, 'warn');
    }
});

els.btnMix.addEventListener('click', async () => {
    const r = await fetch('/api/manual_mix', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    const d = await r.json();
    logLine(`↻ Ручне перемішування #${d.count}`, 'info');
});

els.btnFinish.addEventListener('click', async () => {
    await fetch('/api/finish', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    sessionActive = false;
    sessionPaused = false;
    toggleControls();
    logLine('✓ Тісто готове, дані збережено в БД', 'success');
});

function toggleControls() {
    const running = sessionActive && !sessionPaused;
    els.btnStart.disabled = running;
    els.btnStart.textContent = sessionPaused ? '▶ Продовжити' : '▶ Запустити';
    els.btnStop.disabled = !running;
    els.btnMix.disabled = !running;
    els.btnFinish.disabled = !sessionActive;
    els.select.disabled = sessionActive;  // заблоковано і під час паузи
}

// ============================================================
//  Real-time потік сенсорів
// ============================================================
socket.on('sensor_update', (data) => {
    markEsp32Online();
    const t = data.temperature_air ?? data.temperature_dough ?? 0;
    const h = data.humidity ?? 0;
    const w = data.weight ?? 0;
    const v = data.volume ?? 0;
    const elapsed = data.elapsed_min ?? 0;

    els.mTemp.innerHTML   = `${t.toFixed(1)} <small>°C</small>`;
    els.mHum.innerHTML    = `${h.toFixed(1)} <small>%</small>`;
    els.mWeight.innerHTML = `${w.toFixed(1)} <small>г</small>`;
    els.mVolume.innerHTML = `${v.toFixed(0)} <small>см³</small>`;

    const ratio = initialVolume ? (v / initialVolume) : 0;
    els.mVolRatio.textContent = `× ${ratio.toFixed(2)}`;

    if (activeRecipe) {
        const tDiff = t - activeRecipe.target_temperature;
        const hDiff = h - activeRecipe.target_humidity;

        if (Math.abs(tDiff) < 0.4) {
            els.mTempTarget.textContent = `✓ норма · ціль: ${activeRecipe.target_temperature} °C`;
            els.mTempTarget.style.color = 'var(--success)';
        } else if (tDiff > 0) {
            els.mTempTarget.textContent = `↓ охолодження −${tDiff.toFixed(1)}° · ціль: ${activeRecipe.target_temperature} °C`;
            els.mTempTarget.style.color = '#3d8db5';
        } else {
            els.mTempTarget.textContent = `↑ нагрів +${Math.abs(tDiff).toFixed(1)}° · ціль: ${activeRecipe.target_temperature} °C`;
            els.mTempTarget.style.color = '#d96846';
        }

        if (Math.abs(hDiff) < 2) {
            els.mHumTarget.textContent = `✓ норма · ціль: ${activeRecipe.target_humidity} %`;
            els.mHumTarget.style.color = 'var(--success)';
        } else if (hDiff > 0) {
            els.mHumTarget.textContent = `↓ осушення −${hDiff.toFixed(0)}% · ціль: ${activeRecipe.target_humidity} %`;
            els.mHumTarget.style.color = '#3d8db5';
        } else {
            els.mHumTarget.textContent = `↑ зволоження +${Math.abs(hDiff).toFixed(0)}% · ціль: ${activeRecipe.target_humidity} %`;
            els.mHumTarget.style.color = '#6c5b8b';
        }
    }

    if (data.prediction) {
        const act = data.prediction.yeast_activity ?? 0;
        els.mActivity.textContent = (act * 100).toFixed(0) + '%';
        els.mActivityBar.style.width = (act * 100) + '%';

        const eta = data.prediction.time_to_ready_min;
        if (eta === null || eta === undefined || !isFinite(eta)) {
            els.mEta.innerHTML = '∞ <small>хв</small>';
        } else if (eta <= 0.1) {
            els.mEta.innerHTML = `<span style="color:var(--success)">готове</span>`;
        } else {
            els.mEta.innerHTML = `${eta.toFixed(0)} <small>хв</small>`;
        }
    }

    chartBuffer.push({ elapsed, temp: t, hum: h, vol: v });
    applyTimeRange();
});

socket.on('auto_mix', (d) => {
    logLine(`↻↻ Автоматичне перемішування #${d.count} (V/V₀ = ${d.ratio.toFixed(2)})`, 'info');
});

socket.on('session_started',  () => logLine('Сесія активна, дані надходять', 'success'));
socket.on('session_paused',   () => logLine('Сесію призупинено', 'warn'));
socket.on('session_resumed',  () => logLine('Сесію відновлено', 'success'));
socket.on('session_finished', () => logLine('Сесія завершена успішно', 'success'));

// ============================================================
//  Лог
// ============================================================
function logLine(msg, level = 'info') {
    const div = document.createElement('div');
    div.className = 'line';
    const t = new Date();
    const time = `${String(t.getHours()).padStart(2,'0')}:${String(t.getMinutes()).padStart(2,'0')}:${String(t.getSeconds()).padStart(2,'0')}`;
    div.innerHTML = `<span class="time">${time}</span><span class="${level}">${msg}</span>`;
    els.eventLog.appendChild(div);
    els.eventLog.scrollTop = els.eventLog.scrollHeight;
}

// Синхронізація стану при завантаженні сторінки
(async () => {
    try {
        const r = await fetch('/api/state');
        const s = await r.json();
        if (s.active_session_id) {
            sessionActive = true;
            sessionPaused = s.is_paused ?? false;
            activeRecipe = s.active_recipe;
            initialVolume = s.initial_volume ?? 500;
            if (s.active_recipe) {
                els.select.value = s.active_recipe.id;
                renderRecipeInfo(s.active_recipe);
            }
            toggleControls();
            const recipeName = s.active_recipe?.name ?? `#${s.active_session_id}`;
            logLine(`↺ Відновлено активну сесію: ${recipeName}`, 'info');
        } else {
            logLine('Система готова. Оберіть рецепт і натисніть «Запустити».', 'info');
        }
    } catch {
        logLine('Система готова. Оберіть рецепт і натисніть «Запустити».', 'info');
    }
})();
