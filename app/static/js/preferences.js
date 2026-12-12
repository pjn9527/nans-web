// Apply preferences before the first paint, including on deep links into the reader.
(() => {
    const root = document.documentElement;
    const scheme = matchMedia('(prefers-color-scheme: dark)');
    function load(key) {
        try { return localStorage.getItem('jiannan.' + key); } catch { return null; }
    }
    function save(key, value) {
        try { localStorage.setItem('jiannan.' + key, value); } catch { /* Private browsing */ }
    }
    root.lang = load('lang') === 'en' ? 'en' : 'zh-CN';
    let theme = load('theme');
    function applyTheme() {
        root.dataset.theme = theme || (scheme.matches ? 'dark' : 'light');
    }
    applyTheme();

    function update() {
        const en = root.lang === 'en';
        const dark = root.dataset.theme === 'dark';
        const language = document.querySelector('[data-action=language]');
        const mode = document.querySelector('[data-action=theme]');
        language.setAttribute('aria-label', en ? '切换为中文' : 'Switch to English');
        mode.setAttribute('aria-label', dark ? (en ? 'Light theme' : '切换浅色') : (en ? 'Dark theme' : '切换深色'));
        for (const el of document.querySelectorAll('[data-label-en]')) {
            el.dataset.labelZh ??= el.getAttribute('aria-label');
            el.setAttribute('aria-label', en ? el.dataset.labelEn : el.dataset.labelZh);
        }
    }
    document.addEventListener('DOMContentLoaded', () => {
        update();
        document.querySelector('[data-action=language]').addEventListener('click', () => {
            root.lang = root.lang === 'en' ? 'zh-CN' : 'en';
            save('lang', root.lang);
            update();
            document.dispatchEvent(new Event('languagechange'));
        });
        document.querySelector('[data-action=theme]').addEventListener('click', () => {
            theme = root.dataset.theme === 'dark' ? 'light' : 'dark';
            save('theme', theme);
            applyTheme();
            update();
        });
        scheme.addEventListener('change', () => { applyTheme(); update(); });
    });
})();
