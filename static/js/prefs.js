/* ============================================================
   prefs.js — тема (light/dark) та мова (uk/en) через localStorage
   Підключається у <head> до решти скриптів.
   ============================================================ */

// ---- Переклади ----
const TRANSLATIONS = {
    uk: {
        nav_panel:        'Панель',
        nav_recipes:      'Рецепти',
        nav_history:      'Історія',
        nav_settings:     'Налаштування',
        conn_waiting:     'Очікування…',
        conn_ok:          "З'єднано · ESP32 в мережі",
        conn_no_sensor:   'Сервер OK · ESP32 відключений',
        conn_no_server:   "Немає з'єднання з сервером",
        recipe_label:     'Рецепт',
        recipe_select:    '— оберіть рецепт —',
        recipe_target_t:  'Цільова T',
        recipe_target_h:  'Цільова H',
        recipe_doubling:  'Подвоєння',
        recipe_weight:    'Загальна вага',
        btn_start:        '▶ Запустити',
        btn_resume:       '▶ Продовжити',
        btn_stop:         '⏸ Зупинити',
        btn_mix:          '↻ Перемішати',
        btn_finish:       '✓ Завершити',
        metric_temp:      'Температура',
        metric_hum:       'Вологість',
        metric_weight:    'Вага',
        metric_volume:    "Об'єм",
        metric_activity:  'Активність дріжджів',
        metric_eta:       'До готовності',
        metric_eta_sub:   'прогноз за моделлю',
        metric_weight_sub:'тензодатчик HX711',
        chart_title:      'Динаміка параметрів',
        chart_all:        'Вся сесія',
        chart_30:         '30 хв',
        chart_15:         '15 хв',
        chart_5:          '5 хв',
        log_title:        'Журнал подій',
        eta_ready:        'готове',
        logout_title:     'Вийти',
        s_title:          'Налаштування',
        s_pwd_section:    'Зміна пароля',
        s_pwd_hint:       'Після збереження вас буде автоматично виведено із системи.',
        s_cur_pwd:        'Поточний пароль',
        s_new_pwd:        'Новий пароль',
        s_confirm_pwd:    'Підтвердження нового пароля',
        s_save:           'Зберегти та вийти',
        s_cancel:         'Скасувати',
        s_theme:          'Тема',
        s_theme_light:    'Світла',
        s_theme_dark:     'Темна',
        s_lang:           'Мова',
        s_lang_uk:        'Українська',
        s_lang_en:        'English',
    },
    en: {
        nav_panel:        'Dashboard',
        nav_recipes:      'Recipes',
        nav_history:      'History',
        nav_settings:     'Settings',
        conn_waiting:     'Waiting…',
        conn_ok:          'Connected · ESP32 online',
        conn_no_sensor:   'Server OK · ESP32 offline',
        conn_no_server:   'No server connection',
        recipe_label:     'Recipe',
        recipe_select:    '— select a recipe —',
        recipe_target_t:  'Target T',
        recipe_target_h:  'Target H',
        recipe_doubling:  'Doubling',
        recipe_weight:    'Total weight',
        btn_start:        '▶ Start',
        btn_resume:       '▶ Resume',
        btn_stop:         '⏸ Pause',
        btn_mix:          '↻ Mix',
        btn_finish:       '✓ Finish',
        metric_temp:      'Temperature',
        metric_hum:       'Humidity',
        metric_weight:    'Weight',
        metric_volume:    'Volume',
        metric_activity:  'Yeast Activity',
        metric_eta:       'Time to Ready',
        metric_eta_sub:   'model prediction',
        metric_weight_sub:'HX711 load cell',
        chart_title:      'Parameter Dynamics',
        chart_all:        'Full session',
        chart_30:         '30 min',
        chart_15:         '15 min',
        chart_5:          '5 min',
        log_title:        'Event Log',
        eta_ready:        'ready',
        logout_title:     'Sign out',
        s_title:          'Settings',
        s_pwd_section:    'Change Password',
        s_pwd_hint:       'You will be signed out automatically after saving.',
        s_cur_pwd:        'Current password',
        s_new_pwd:        'New password',
        s_confirm_pwd:    'Confirm new password',
        s_save:           'Save and sign out',
        s_cancel:         'Cancel',
        s_theme:          'Theme',
        s_theme_light:    'Light',
        s_theme_dark:     'Dark',
        s_lang:           'Language',
        s_lang_uk:        'Ukrainian',
        s_lang_en:        'English',
    },
};

// ---- Ініціалізація ----
(function () {
    // Тема: застосовуємо одразу, щоб уникнути спалаху
    var theme = localStorage.getItem('theme') || 'light';
    document.documentElement.setAttribute('data-theme', theme);

    // Мова
    window.LANG = localStorage.getItem('lang') || 'uk';
    window.T    = TRANSLATIONS[window.LANG];

    // ---- Тема ----
    window.setTheme = function (t) {
        document.documentElement.setAttribute('data-theme', t);
        localStorage.setItem('theme', t);
        document.querySelectorAll('[data-theme-btn]').forEach(function (btn) {
            btn.classList.toggle('pref-active', btn.dataset.themeBtn === t);
        });
    };

    // ---- Мова ----
    function applyTranslations() {
        document.querySelectorAll('[data-i18n]').forEach(function (el) {
            var key = el.dataset.i18n;
            if (window.T[key] !== undefined) el.textContent = window.T[key];
        });
        document.querySelectorAll('[data-i18n-title]').forEach(function (el) {
            var key = el.dataset.i18nTitle;
            if (window.T[key] !== undefined) el.title = window.T[key];
        });
        document.querySelectorAll('[data-i18n-placeholder]').forEach(function (el) {
            var key = el.dataset.i18nPlaceholder;
            if (window.T[key] !== undefined) el.setAttribute('placeholder', window.T[key]);
        });
    }

    window.setLang = function (lang) {
        window.LANG = lang;
        window.T    = TRANSLATIONS[lang];
        localStorage.setItem('lang', lang);
        applyTranslations();
        document.querySelectorAll('[data-lang-btn]').forEach(function (btn) {
            btn.classList.toggle('pref-active', btn.dataset.langBtn === lang);
        });
        document.dispatchEvent(new CustomEvent('langchange', { detail: { lang: lang } }));
    };

    document.addEventListener('DOMContentLoaded', function () {
        applyTranslations();
        // Активні кнопки на сторінці налаштувань
        var curTheme = localStorage.getItem('theme') || 'light';
        document.querySelectorAll('[data-theme-btn]').forEach(function (btn) {
            btn.classList.toggle('pref-active', btn.dataset.themeBtn === curTheme);
        });
        document.querySelectorAll('[data-lang-btn]').forEach(function (btn) {
            btn.classList.toggle('pref-active', btn.dataset.langBtn === window.LANG);
        });
    });
})();
