/* eslint-disable */
if (LOGS && LOGS.length) {
    const ctx = document.getElementById('hist-chart').getContext('2d');
    new Chart(ctx, {
        type: 'line',
        data: {
            labels: LOGS.map((l, i) => i),
            datasets: [
                { label: 'T, °C', data: LOGS.map(l => l.temperature), borderColor: '#d96846', yAxisID: 'y1', tension: .2 },
                { label: 'H, %', data: LOGS.map(l => l.humidity), borderColor: '#3d8db5', yAxisID: 'y1', tension: .2 },
                { label: 'V, см³', data: LOGS.map(l => l.volume), borderColor: '#b8732a', yAxisID: 'y2', borderWidth: 2.5, tension: .2 },
            ],
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            scales: { y1: { position: 'left' }, y2: { position: 'right', grid: { drawOnChartArea: false } } },
        },
    });
}
