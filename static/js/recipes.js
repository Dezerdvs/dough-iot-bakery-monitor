/* eslint-disable */
const modal = document.getElementById('recipe-modal');
const ingRows = document.getElementById('ing-rows');

function openModal(recipe = null) {
    document.getElementById('modal-title').textContent = recipe ? 'Редагувати рецепт' : 'Новий рецепт';
    document.getElementById('r-id').value = recipe ? recipe.id : '';
    document.getElementById('r-name').value = recipe ? recipe.name : '';
    document.getElementById('r-desc').value = recipe ? (recipe.description || '') : '';
    document.getElementById('r-temp').value = recipe ? recipe.target_temperature : 32;
    document.getElementById('r-hum').value = recipe ? recipe.target_humidity : 75;
    document.getElementById('r-ratio').value = recipe ? recipe.target_volume_ratio : 2.0;

    ingRows.innerHTML = '';
    if (recipe && recipe.ingredients) {
        recipe.ingredients.forEach(i => addIngRow(i.id, i.amount));
    } else {
        addIngRow();
    }

    modal.classList.remove('hidden');
}

function closeModal() { modal.classList.add('hidden'); }

function addIngRow(ingId = '', amount = '') {
    const row = document.createElement('div');
    row.className = 'ing-row';
    const sel = document.createElement('select');
    sel.innerHTML = ALL_INGREDIENTS.map(i =>
        `<option value="${i.id}" ${i.id == ingId ? 'selected' : ''}>${i.name} (${i.unit})</option>`
    ).join('');
    const amt = document.createElement('input');
    amt.type = 'number'; amt.step = '0.1'; amt.placeholder = 'к-сть'; amt.value = amount;
    const del = document.createElement('button');
    del.className = 'icon-btn'; del.textContent = '✕'; del.type = 'button';
    del.onclick = () => row.remove();
    row.appendChild(sel); row.appendChild(amt); row.appendChild(del);
    ingRows.appendChild(row);
}

document.getElementById('btn-new-recipe').addEventListener('click', () => openModal());
document.getElementById('btn-add-ing').addEventListener('click', () => addIngRow());
document.getElementById('btn-cancel').addEventListener('click', closeModal);

document.getElementById('btn-save').addEventListener('click', async () => {
    const id = document.getElementById('r-id').value;
    const body = {
        name: document.getElementById('r-name').value,
        description: document.getElementById('r-desc').value,
        target_temperature: parseFloat(document.getElementById('r-temp').value),
        target_humidity: parseFloat(document.getElementById('r-hum').value),
        target_volume_ratio: parseFloat(document.getElementById('r-ratio').value),
        ingredients: [...ingRows.querySelectorAll('.ing-row')].map(row => ({
            ingredient_id: parseInt(row.querySelector('select').value),
            amount: parseFloat(row.querySelector('input').value || 0),
        })).filter(i => i.amount > 0),
    };
    if (!body.name) { alert('Введіть назву рецепту'); return; }
    const url = id ? `/api/recipes/${id}` : '/api/recipes';
    const method = id ? 'PUT' : 'POST';
    const r = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    if (r.ok) location.reload();
    else alert('Помилка збереження');
});

document.querySelectorAll('.recipe-tile .edit').forEach(btn => {
    btn.addEventListener('click', async (e) => {
        const id = e.target.closest('.recipe-tile').dataset.id;
        const r = await fetch(`/api/recipes/${id}`).then(x => x.json());
        openModal(r);
    });
});

document.querySelectorAll('.recipe-tile .del').forEach(btn => {
    btn.addEventListener('click', async (e) => {
        const tile = e.target.closest('.recipe-tile');
        if (!confirm('Видалити рецепт?')) return;
        const r = await fetch(`/api/recipes/${tile.dataset.id}`, { method: 'DELETE' });
        if (r.ok) tile.remove();
    });
});
