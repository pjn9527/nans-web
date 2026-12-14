(() => {
    'use strict';
    const $ = selector => document.querySelector(selector);
    const reader = $('.reader');
    const catalog = $('.index-list');
    const search = $('#search');
    const authors = $('#author-filter');
    const sort = $('#sort');
    const languages = document.querySelectorAll('[data-lang]');
    const original = $('#original');
    const frame = $('.text-window');
    const strip = $('.strip');
    const translation = $('#translation');
    const toggle = $('[data-panel=translation]');
    const pull = $('.translation-pull');
    const shade = $('.translation-shade');
    const behindSheet = reader.querySelectorAll('.stage, .poem-header, .strip');
    const layout = $('[data-action=layout]');
    const play = $('.play');
    const progress = $('.progress');
    const mobile = matchMedia('(max-width: 880px)');
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const poems = JSON.parse($('#collection').textContent);
    const links = new Map([...catalog.children].map(el => [el.dataset.id, el]));
    const title = p => [p.pattern, p.title].filter(Boolean).join(' · ');
    const t = (zh, en) => document.documentElement.lang === 'en' ? en : zh;
    const compare = new Intl.Collator('zh-CN').compare;
    const normalize = value => value.toLowerCase().replace(/[\s·]/gu, '');
    const text = new Map(poems.map(p => [p.id, [title(p), p.author, p.content, p.translation].map(normalize)]));
    let matches = poems;
    let current = poems.find(p => p.id === reader.dataset.current);
    let language = '';
    let sideBySide = true;
    let vertical = false;
    try { vertical = localStorage.getItem('jiannan.verseLayout') === 'vertical-lr'; } catch { /* Storage disabled */ }
    let timer = null;
    let fitRequest;
    let opener;
    let touch;
    let gesture;
    let holdTimer;
    let dragged = false;
    const period = 6000;
    const pullDistance = 24;
    const holdTime = 400;

    function make(tag, text, className) {
        const element = document.createElement(tag);
        element.textContent = text;
        if (className) element.className = className;
        return element;
    }

    function updateLayout() {
        const chinese = current?.language === 'zh';
        reader.classList.toggle('vertical', chinese && vertical);
        layout.hidden = !chinese || (mobile.matches && Boolean(reader.dataset.view));
        layout.textContent = vertical ? t('横排', 'Horizontal') : t('竖排', 'Vertical');
        layout.title = vertical ? t('切换为横排', 'Switch to horizontal text') :
            t('切换为竖排，从左向右读', 'Switch to vertical columns, left to right');
        layout.setAttribute('aria-label', layout.title);
    }

    // Keep complete lines where possible. Long horizontal poems can scroll naturally.
    function fitChinese() {
        const ideal = mobile.matches ? Math.min(28, Math.round(innerWidth / 14)) : 34;
        const fits = () => original.scrollWidth <= frame.clientWidth + 1 &&
            original.scrollHeight <= frame.clientHeight + 1;
        const verse = current.content;
        if (!vertical || verse.length <= 120) {
            for (const boundary of [/(?<=[。？！\n])(?=\S)/u, /(?<=[，；。？！\n])(?=\S)/u]) {
                const lines = verse.split(boundary);
                const long = lines.length > 10;
                if (lines.length < 2 || (long && vertical) || lines.some(s => s.trim().length > 18)) continue;
                original.replaceChildren(...lines.map(s => make('span', s, s.endsWith('\n\n') ? 'verse-line end' : 'verse-line')));
                for (let size = long ? Math.min(ideal, 26) : ideal; size >= 16; size--) {
                    original.style.fontSize = size + 'px';
                    if (long ? original.scrollWidth <= frame.clientWidth : fits()) return;
                }
            }
        }
        original.textContent = verse;
        if (!vertical) {
            original.style.removeProperty('font-size');
            return;
        }
        for (let size = ideal; size >= 16; size--) {
            original.style.fontSize = size + 'px';
            if (fits()) return;
        }
    }

    function scrollEdges() {
        const columns = reader.classList.contains('vertical');
        const distance = columns ? frame.scrollWidth - frame.clientWidth : frame.scrollHeight - frame.clientHeight;
        const at = columns ? frame.scrollLeft : frame.scrollTop;
        frame.classList.toggle('has-start', at > 1);
        frame.classList.toggle('has-end', distance - at > 1);
        if (gesture && distance - at > 1) cancelPull();
    }

    function fit(reset = true) {
        // Resizing the mobile viewport (e.g. browser controls) is not a new poem.
        if (!reset && fitRequest) return;
        cancelAnimationFrame(fitRequest);
        fitRequest = requestAnimationFrame(() => {
            fitRequest = null;
            if (!current || !frame.clientWidth) return;
            if (current.language === 'zh') fitChinese();
            if (reset || !mobile.matches) frame.scrollTo(0, 0);
            scrollEdges();
        });
    }

    function updatePanel() {
        cancelPull();
        updateLayout();
        const view = reader.dataset.view;
        const shown = Boolean(current?.translation) && (mobile.matches ? view === 'translation' : sideBySide);
        const sheetOpen = mobile.matches && shown;
        toggle.hidden = !current?.translation;
        pull.hidden = !mobile.matches || !current?.translation;
        // On phones CSS keeps the sheet mounted for its exit animation.
        translation.hidden = mobile.matches ? !current?.translation : !shown;
        translation.inert = !shown;
        shade.inert = !sheetOpen;
        for (const el of behindSheet) el.inert = sheetOpen;
        toggle.setAttribute('aria-expanded', String(shown));
        pull.setAttribute('aria-expanded', String(sheetOpen));
        pull.setAttribute('aria-label', t('上拉稍停或轻点查看译文', 'Pull up and hold or tap to read the translation'));
        toggle.textContent = mobile.matches && shown ? t('原文', 'Original') : t('译文', 'Translation');
        toggle.title = shown ? t('收起译文', 'Hide translation') : t('查看译文', 'Show translation');
        reader.classList.toggle('wide', !shown);
        $('[data-panel=catalog]').setAttribute('aria-expanded', String(view === 'catalog'));
    }

    function panel(view, source = toggle) {
        const wasOpen = reader.dataset.view === 'translation';
        touch = null;
        reader.dataset.view = view;
        updatePanel();
        if (view === 'catalog') {
            catalog.querySelector('[aria-current]')?.scrollIntoView({block: 'nearest'});
        }
        if (view === 'translation') {
            opener = source;
            translation.scrollTop = 0;
            translation.focus({preventScroll:true});
        } else if (wasOpen && !view && mobile.matches) {
            opener?.focus({preventScroll:true});
        }
    }

    function updateLabels() {
        play.disabled = matches.length < 2;
        play.setAttribute('aria-pressed', String(timer !== null));
        play.title = timer ? t('暂停轮播', 'Pause slideshow') : t('开始轮播', 'Play slideshow');
        play.setAttribute('aria-label', play.title);
        document.title = [current && title(current), t('诗词', 'Poetry'), reader.dataset.siteName].filter(Boolean).join(' · ');
    }

    function localize() {
        search.placeholder = t('搜索题目、作者或诗句', 'Title, poet or text');
        authors.options[0].textContent = t('全部作者', 'All poets');
        sort.options[0].textContent = t('默认排序', 'Default');
        sort.options[1].textContent = t('按作者', 'Poet');
        sort.options[2].textContent = t('按词牌', 'Tune');
        updatePanel();
        updateLabels();
    }

    function stop() {
        clearTimeout(timer);
        timer = null;
        progress.classList.remove('running');
        updateLabels();
    }

    function schedule() {
        if (matches.length < 2) return;
        progress.style.setProperty('--duration', period + 'ms');
        void progress.offsetWidth;
        progress.classList.add('running');
        timer = setTimeout(() => {
            step(1);
            schedule();
        }, period);
        updateLabels();
    }

    function writeVerse(poem) {
        original.lang = poem.language;
        original.style.removeProperty('font-size');
        if (poem.language === 'en') {
            // Keep explicit breaks and indent wrapped continuations on narrow screens.
            const lines = poem.content.split('\n');
            lines.forEach((line, index) => {
                if (index) original.append('\n');
                original.append(make('span', line, 'english-line'));
            });
            return;
        }
        original.textContent = poem.content;
    }

    function keyword(value, byAuthor = false) {
        const button = make('button', value);
        button.type = 'button';
        button.addEventListener('click', () => {
            search.value = byAuthor ? '' : value;
            authors.value = byAuthor ? value : '';
            filter();
            if (mobile.matches) panel('catalog');
        });
        return button;
    }

    function display(poem, direction = 0) {
        links.get(current?.id)?.removeAttribute('aria-current');
        current = poem;
        stop();
        reader.classList.toggle('single', matches.length < 2);
        reader.classList.toggle('empty-view', !poem);
        reader.dataset.current = poem?.id || '';
        reader.dataset.language = poem?.language || '';
        $('.no-results').hidden = Boolean(poem);
        $('.no-match').hidden = Boolean(poem);
        original.replaceChildren();
        strip.replaceChildren();
        $('.watermark').textContent = poem?.pattern || '';
        $('#translation p').textContent = poem?.translation || '';
        translation.scrollTop = 0;
        updatePanel();
        if (!poem) return;

        writeVerse(poem);
        $('.poem-header').lang = poem.language;
        const heading = $('.poem-header h1');
        heading.replaceChildren();
        if (poem.pattern) heading.append(keyword(poem.pattern));
        if (poem.pattern && poem.title) heading.append(make('span', ' · ', 'separator'));
        heading.append(make('span', poem.title, poem.pattern ? 'subtitle' : ''));
        $('.author').replaceChildren(keyword(poem.author, true));
        const active = links.get(poem.id);
        active.setAttribute('aria-current', 'page');
        active.scrollIntoView({block: 'nearest', inline: 'nearest'});
        const index = matches.indexOf(poem);
        for (let i = 1; i <= Math.min(matches.length - 1, 4); i++) {
            const next = matches[(index + i) % matches.length];
            const link = links.get(next.id).cloneNode(true);
            link.removeAttribute('class');
            const first = next.content.split('\n', 1)[0];
            const limit = next.language === 'en' ? 42 : 10;
            link.append(make('span', first.length > limit ? first.slice(0, limit) + '…' : first));
            strip.append(link);
        }
        strip.scrollLeft = 0;
        if (direction && !reduced.matches) {
            original.animate([{opacity: 0, transform: 'translateX(' + direction * 18 + 'px)'}, {opacity: 1}], {duration: 300});
        }
        fit();
        if (location.pathname !== poem.url) history.replaceState(null, '', poem.url);
    }

    function step(delta) {
        if (matches.length < 2) return;
        panel('');
        display(matches[(matches.indexOf(current) + delta + matches.length) % matches.length], delta);
    }

    function setLanguage(value) {
        language = value;
        for (const button of languages) button.setAttribute('aria-pressed', String(button.dataset.lang === language));
        const names = new Set(poems.filter(p => !language || p.language === language).map(p => p.author));
        const selected = authors.value;
        authors.replaceChildren(authors.options[0], ...[...names].sort(compare).map(name => new Option(name, name)));
        authors.value = names.has(selected) ? selected : '';
        sort.options[2].disabled = language === 'en';
        if (sort.selectedOptions[0].disabled) sort.value = 'default';
    }

    function filter() {
        const query = normalize(search.value);
        matches = poems.filter(p => (!language || p.language === language) &&
            (!authors.value || p.author === authors.value) && text.get(p.id).some(value => value.includes(query)));
        const key = sort.value;
        if (key !== 'default') matches.sort((a, b) => compare(a[key] || a.title, b[key] || b.title));
        catalog.replaceChildren(...matches.map(p => links.get(p.id)));
        $('#match-count').textContent = matches.length;
        catalog.scrollTop = 0;
        display(matches.includes(current) ? current : matches[0]);
    }

    reader.addEventListener('click', event => {
        const button = event.target.closest('button,a');
        if (!button) return;
        if (button === play) {
            if (timer) stop();
            else { panel(''); schedule(); }
            return;
        }
        stop();
        const {id, panel: view, lang} = button.dataset;
        if (id && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
            event.preventDefault();
            panel('');
            display(matches.find(poem => poem.id === id), 1);
        } else if (button === layout) {
            vertical = !vertical;
            try { localStorage.setItem('jiannan.verseLayout', vertical ? 'vertical-lr' : 'horizontal-tb'); } catch { /* Storage disabled */ }
            updateLayout();
            fit();
        } else if (button === shade) {
            panel('');
        } else if (button === pull) {
            // Browsers may synthesize a click after an interrupted drag.
            if (!reader.dataset.view && (!dragged || event.detail === 0)) panel('translation', pull);
        } else if (view === 'translation' && !mobile.matches) {
            sideBySide = !sideBySide;
            updatePanel();
        } else if (view) {
            panel(reader.dataset.view === view ? '' : view);
        } else if (lang !== undefined) {
            setLanguage(lang);
            filter();
        } else if (button.matches('.reset')) {
            search.value = '';
            authors.value = '';
            sort.value = 'default';
            setLanguage('');
            filter();
        } else if (button.matches('.turn')) {
            step(button.matches('.next') ? 1 : -1);
        }
    });

    document.addEventListener('keydown', event => {
        if (event.isComposing || event.altKey || event.metaKey || event.ctrlKey) return;
        if (event.key === 'Escape') {
            if (reader.dataset.view) { panel(''); return; }
            if (!event.target.matches('input,select')) $('.home').click();
        }
        if (event.target.matches('input,select')) {
            if (event.target === search && event.key === 'Enter' && current) { panel(''); search.blur(); }
            return;
        }
        if (!reader.dataset.view && ['ArrowLeft', 'ArrowRight'].includes(event.key)) {
            event.preventDefault();
            step(event.key === 'ArrowLeft' ? -1 : 1);
        }
    });
    // A tap during momentum scrolling can stop the scroll without firing click.
    // Consume it on the backdrop so it cannot also tap the poem underneath.
    shade.addEventListener('touchstart', e => {
        touch = e.touches.length === 1 ? e.touches[0] : null;
    }, {passive: true});
    shade.addEventListener('touchend', e => {
        if (!touch) return;
        const end = e.changedTouches[0];
        const distance = Math.hypot(end.clientX - touch.clientX, end.clientY - touch.clientY);
        touch = null;
        e.preventDefault();
        if (distance < 10) panel('');
    }, {passive: false});

    function cancelPull() {
        clearTimeout(holdTimer);
        holdTimer = null;
        gesture = null;
        pull.classList.remove('holding');
    }

    // Only a fresh upward pull at the end can open the sheet. Scrolling to the
    // last line, selecting text or holding still on a word must not open it.
    function startPull(point) {
        cancelPull();
        dragged = false;
        if (pull.hidden || reader.dataset.view || frame.classList.contains('has-end')) return;
        gesture = {x:point.clientX, y:point.clientY};
    }

    function movePull(point) {
        if (!gesture) return;
        const up = gesture.y - point.clientY;
        const side = Math.abs(point.clientX - gesture.x);
        if (side > 8 || Math.abs(up) > 8) dragged = true;
        if (up < -8 || (side > 12 && side > up)) return cancelPull();
        if (up < pullDistance || up < side * 1.6) {
            if (holdTimer) cancelPull();
            return;
        }
        if (holdTimer) return;
        pull.classList.add('holding');
        holdTimer = setTimeout(() => {
            stop();
            panel('translation', pull);
        }, holdTime);
    }

    // The hint owns its drag. The poem itself keeps native scrolling and selection.
    pull.addEventListener('pointerdown', e => {
        if (!e.isPrimary || e.button !== 0) return cancelPull();
        startPull(e);
        pull.setPointerCapture(e.pointerId);
    });
    pull.addEventListener('pointermove', e => {
        if (pull.hasPointerCapture(e.pointerId)) movePull(e);
    });
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
        pull.addEventListener(type, cancelPull);
    }

    function swipeDirection(point, threshold) {
        if (!touch) return 0;
        const dx = point.clientX - touch.clientX;
        const dy = point.clientY - touch.clientY;
        if (Math.abs(dx) <= Math.max(threshold, Math.abs(dy) * 1.6)) return 0;
        return dx < 0 ? 1 : -1;
    }

    frame.addEventListener('touchstart', e => {
        touch = null;
        if (e.touches.length !== 1 || window.getSelection()?.isCollapsed === false) return cancelPull();
        if (frame.scrollWidth <= frame.clientWidth + 1) touch = e.touches[0];
        startPull(e.touches[0]);
    }, {passive: true});
    frame.addEventListener('touchmove', e => {
        if (e.touches.length !== 1) { touch = null; return cancelPull(); }
        const point = e.touches[0];
        // A browser fling competing with a page turn can swallow the next tap.
        if (mobile.matches && e.cancelable && swipeDirection(point, 12)) e.preventDefault();
        movePull(point);
    }, {passive: false});
    frame.addEventListener('touchend', e => {
        cancelPull();
        const direction = swipeDirection(e.changedTouches[0], 48);
        touch = null;
        if (direction) step(direction);
    }, {passive: true});
    frame.addEventListener('touchcancel', () => { touch = null; cancelPull(); }, {passive:true});
    window.addEventListener('blur', cancelPull);
    frame.addEventListener('scroll', scrollEdges, {passive: true});
    frame.addEventListener('wheel', event => {
        if (!reader.classList.contains('vertical') || event.ctrlKey || event.deltaX || frame.scrollWidth <= frame.clientWidth) return;
        event.preventDefault();
        frame.scrollLeft += event.deltaY * (event.deltaMode === 1 ? 16 : 1);
    }, {passive: false});
    reader.addEventListener('pointerdown', e => {
        if (!e.isPrimary) { touch = null; cancelPull(); }
        if (!e.target.closest('.play')) stop();
    });
    reader.addEventListener('wheel', stop, {passive: true});
    search.addEventListener('input', filter);
    search.addEventListener('focus', stop);
    authors.addEventListener('change', filter);
    sort.addEventListener('change', filter);
    mobile.addEventListener('change', () => panel(''));
    document.addEventListener('languagechange', localize);
    document.addEventListener('visibilitychange', () => { if (document.hidden) { cancelPull(); stop(); } });
    const refit = () => fit(false);
    new ResizeObserver(refit).observe(frame);
    document.fonts.ready.then(refit);
    setLanguage('');
    localize();
    display(current);
})();
