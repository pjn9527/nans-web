// Remote apps are contacted only after an explicit click. Never fetch or proxy their data here.
(() => {
    'use strict';
    for (const panel of document.querySelectorAll('.viz')) {
        const link = panel.querySelector('.viz-link');
        const upload = panel.querySelector('.viz-upload');
        if (upload) {
            for (const anchor of panel.querySelectorAll('a')) {
                anchor.onclick = event => {
                    event.preventDefault();
                    upload.action = link.href;
                    upload.target = '_blank';
                    upload.submit();
                };
            }
        }
        if (panel.dataset.mode !== 'embed') continue;
        const stage = panel.querySelector('.viz-stage');
        const still = panel.querySelector('.viz-still');
        const image = still.querySelector('img');
        const start = panel.querySelector('.viz-start');
        const close = panel.querySelector('.viz-static');
        const size = panel.querySelector('.viz-size');
        const destination = new URL(link.href);
        if (panel.hasAttribute('data-embed-param')) destination.searchParams.set('embed', '1');
        const ownOrigin = destination.origin === new URL(document.baseURI).origin;
        let frame, timeout, native = false;

        function screen(expand) {
            panel.classList.toggle('expanded', expand);
            size?.setAttribute('aria-pressed', String(expand));
            if (!expand) {
                native = false;
                if (document.fullscreenElement === panel) document.exitFullscreen().catch(() => {});
            }
        }
        if (size) {
            size.onclick = async () => {
                if (panel.classList.contains('expanded')) return screen(false);
                screen(true);
                if (document.fullscreenEnabled && panel.requestFullscreen) {
                    try {
                        await panel.requestFullscreen();
                        native = true;
                    } catch { /* The full-window layout also works without the fullscreen API. */ }
                }
            };
            document.addEventListener('fullscreenchange', () => {
                if (native && document.fullscreenElement !== panel) screen(false);
            });
            document.addEventListener('keydown', e => {
                if (e.key === 'Escape' && panel.classList.contains('expanded')) screen(false);
            });
        }

        function display(state) {
            const loading = state === 'loading', live = state === 'live';
            stage.toggleAttribute('data-active', loading || live);
            still.hidden = live;
            start.hidden = loading || live;
            close.hidden = !live && !loading;
            if (size) size.hidden = !live;
            for (const el of panel.querySelectorAll('[data-msg]')) {
                el.hidden = el.dataset.msg !== state && !(state === 'error' && el.dataset.msg === 'retry');
            }
        }
        function stop(failed) {
            clearTimeout(timeout);
            screen(false);
            frame?.remove();
            frame = null;
            if (panel.dataset.fallback) {
                image.src = panel.dataset.fallback;
                image.hidden = false;
            }
            display(failed ? 'error' : 'start');
            if (!failed) start.focus({preventScroll: true});
        }
        function ready() {
            clearTimeout(timeout);
            display('live');
        }
        function load() {
            if (frame) return;
            display('loading');
            const child = document.createElement('iframe');
            frame = child;
            child.title = panel.querySelector('h3').innerText;
            child.referrerPolicy = 'no-referrer';
            child.sandbox = ownOrigin ? 'allow-scripts' : 'allow-scripts allow-same-origin';
            if (upload) {
                child.name = 'preview-' + crypto.randomUUID();
                stage.appendChild(child);
                upload.action = destination.href;
                upload.target = child.name;
            } else child.src = destination.href;
            child.addEventListener('load', () => {
                // Cross-origin load alone cannot distinguish an error page from a working app.
                if (child === frame && !panel.hasAttribute('data-wait')) ready();
            });
            child.addEventListener('error', () => { if (child === frame) stop(true); });
            timeout = setTimeout(() => stop(true), 12000);
            if (upload) upload.submit();
            else stage.appendChild(child);
        }
        window.addEventListener('message', event => {
            if (!frame || event.source !== frame.contentWindow ||
                event.origin !== (ownOrigin ? 'null' : destination.origin)) return;
            if (event.data === 'jiannan:ready') ready();
            if (event.data === 'jiannan:error') stop(true);
        });
        image.addEventListener('error', () => { image.hidden = true; });
        start.onclick = load;
        close.onclick = () => stop(false);
        display('start');
        if (panel.hasAttribute('data-file') && !image.getAttribute('src')) load();
    }
})();
