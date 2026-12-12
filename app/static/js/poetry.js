(() => {
    'use strict';
    const $ = selector => document.querySelector(selector);
    const reader = $('.reader');
    const catalog = $('.index-list');
    const search = $('#search');
    const original = $('#original');
    const frame = $('.text-window');
    const strip = $('.strip');
    const notes = $('#notes');
    const play = $('.play');
    const progress = $('.progress');
    const mobile = matchMedia('(max-width: 880px)');
    const reduced = matchMedia('(prefers-reduced-motion: reduce)');
    const poems = JSON.parse($('#collection').textContent);
    const links = new Map([...catalog.children].map(el => [el.dataset.id, el]));
    const title = p => [p.pattern, p.title].filter(Boolean).join(' · ');
    const t = (zh, en) => document.documentElement.lang === 'en' ? en : zh;
    let matches = poems;
    let current = poems.find(p => p.id === reader.dataset.current);
    let sort = 'default';
    let pinned = '';
    let timer = null;
    let fitRequest;
    const period = 6000;

    function make(tag, text, className) {
        const element = document.createElement(tag);
        if (text) element.textContent = text;
        if (className) element.className = className;
        return element;
    }

    // Keep long poems readable. At the minimum size the frame scrolls right-to-left.
    function fit() {
        cancelAnimationFrame(fitRequest);
        fitRequest = requestAnimationFrame(() => {
            if (!current || !frame.clientWidth) return;
            const ideal = mobile.matches ? Math.min(28, Math.round(innerWidth / 14)) : 34;
            // For short works, try one complete sentence per column first.
            const lines = original.querySelector('.verse-line');
            for (const separate of lines ? [true, false] : [false]) {
                original.classList.toggle('lines', separate);
                for (let size = ideal; size >= 16; size--) {
                    original.style.fontSize = size + 'px';
                    if (original.scrollWidth <= frame.clientWidth && original.scrollHeight <= frame.clientHeight + 1) break;
                }
                if (original.scrollWidth <= frame.clientWidth && original.scrollHeight <= frame.clientHeight + 1) break;
            }
            frame.scrollLeft = 0;
            frame.scrollTop = 0;
        });
    }

    function panel(view) {
        reader.dataset.view = view;
        document.querySelectorAll('[data-panel]').forEach(button => {
            button.setAttribute('aria-expanded', String(button.dataset.panel === view));
        });
        if (view === 'catalog') search.focus({preventScroll: true});
        if (view === 'notes') notes.scrollTop = 0;
    }

    function updateLabels() {
        play.disabled = matches.length < 2;
        play.setAttribute('aria-pressed', String(timer !== null));
        play.title = timer ? t('暂停轮播', 'Pause slideshow') : t('开始轮播', 'Play slideshow');
        play.setAttribute('aria-label', play.title);
        search.placeholder = t('检索标题、作者或原文', 'Title, poet or text');
        document.title = [current && title(current), t('诗词', 'Poetry'), reader.dataset.siteName].filter(Boolean).join(' · ');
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

    function annotate(word, lock = false) {
        if (lock) pinned = word;
        const box = $('.annotation');
        box.hidden = !word;
        if (word) {
            stop();
            $('.annotation strong').textContent = '「' + word + '」';
            $('.annotation p').textContent = current.annotations[word];
            notes.scrollTop = 0;
            if (lock && mobile.matches) panel('notes');
        }
        for (const mark of original.querySelectorAll('.verse-note')) {
            mark.setAttribute('aria-pressed', String(word === mark.textContent));
        }
        for (const term of notes.querySelectorAll('dt')) {
            term.hidden = term.nextElementSibling.hidden = term.textContent === word;
        }
        $('.all-notes').hidden = !notes.querySelector('dt:not([hidden])');
    }

    function writeVerse(poem) {
        const words = Object.keys(poem.annotations).sort((a, b) => b.length - a.length);
        const list = $('.all-notes dl');
        list.replaceChildren();
        $('.all-notes').hidden = !words.length;
        $('.translation p').textContent = poem.translation;
        $('.translation').hidden = !poem.translation;
        $('.no-notes').hidden = Boolean(words.length || poem.translation);
        for (const word of words) list.append(make('dt', word), make('dd', poem.annotations[word]));

        const sentences = poem.content.split(/(?<=[。？！])/u);
        if (sentences.length >= 2 && sentences.length <= 6 && sentences.every(s => s.length <= 16)) {
            for (const sentence of sentences) {
                const line = make('span', '', 'verse-line');
                appendText(line, sentence, words);
                original.append(line);
            }
        } else {
            appendText(original, poem.content, words);
        }
    }

    function appendText(container, text, words) {
        // Match literal phrases, preferring the longest one at each position.
        let start = 0;
        for (let pos = 0; pos < text.length && words.length;) {
            const word = words.find(key => text.startsWith(key, pos));
            if (!word) { pos++; continue; }
            const mark = make('span', word, 'verse-note');
            mark.setAttribute('role', 'button');
            mark.tabIndex = 0;
            mark.setAttribute('aria-pressed', 'false');
            mark.setAttribute('aria-label', word + '，查看注释');
            mark.addEventListener('pointerenter', e => {
                if (e.pointerType === 'mouse' && !mobile.matches && !pinned) annotate(word);
            });
            mark.addEventListener('pointerleave', () => { if (!pinned) annotate(''); });
            mark.addEventListener('click', () => annotate(pinned === word && !mobile.matches ? '' : word, true));
            mark.addEventListener('keydown', e => {
                if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); mark.click(); }
            });
            container.append(text.slice(start, pos), mark);
            pos += word.length;
            start = pos;
        }
        container.append(text.slice(start));
    }

    function keyword(value) {
        const button = make('button', value);
        button.type = 'button';
        button.addEventListener('click', () => {
            search.value = value;
            filter();
            if (mobile.matches) panel('catalog');
        });
        return button;
    }

    function display(poem, direction = 0) {
        current = poem;
        stop();
        annotate('', true);
        reader.classList.toggle('single', matches.length < 2);
        reader.classList.toggle('empty-view', !poem);
        $('.no-results').hidden = Boolean(poem);
        $('.no-match').hidden = Boolean(poem);
        $('[data-panel=notes]').disabled = !poem;
        original.replaceChildren();
        strip.replaceChildren();
        $('.watermark').textContent = poem?.pattern || '';
        const previous = catalog.querySelector('[aria-current]');
        if (previous) previous.removeAttribute('aria-current');
        if (!poem) return;

        writeVerse(poem);
        const heading = $('.poem-header h1');
        heading.replaceChildren();
        if (poem.pattern) heading.append(keyword(poem.pattern));
        if (poem.pattern && poem.title) heading.append(make('span', ' · ', 'separator'));
        heading.append(make('span', poem.title, poem.pattern ? 'subtitle' : ''));
        $('.author').replaceChildren(keyword(poem.author));
        notes.scrollTop = 0;
        const active = links.get(poem.id);
        active.setAttribute('aria-current', 'page');
        active.scrollIntoView({block: 'nearest', inline: 'nearest'});
        const index = matches.indexOf(poem);
        for (let i = 1; i <= Math.min(matches.length - 1, 4); i++) {
            const next = matches[(index + i) % matches.length];
            const link = links.get(next.id).cloneNode(true);
            link.removeAttribute('class');
            link.append(make('span', next.content.slice(0, 10) + '…'));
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

    function filter() {
        const query = search.value.trim().toLowerCase();
        matches = poems.filter(poem => [poem.pattern, poem.title, poem.author, poem.content]
            .some(value => value.toLowerCase().includes(query)));
        if (sort !== 'default') matches.sort((a, b) => a[sort].localeCompare(b[sort], 'zh-CN'));
        catalog.replaceChildren(...matches.map(p => links.get(p.id)));
        catalog.scrollTop = 0;
        display(matches[0]);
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
        const {id, panel: view, sort: order} = button.dataset;
        if (id && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
            event.preventDefault();
            panel('');
            display(matches.find(poem => poem.id === id), 1);
        } else if (view) {
            panel(reader.dataset.view === view ? '' : view);
        } else if (order) {
            sort = order;
            if (order === 'default') search.value = '';
            document.querySelectorAll('[data-sort]').forEach(el => el.setAttribute('aria-pressed', String(el === button)));
            filter();
        } else if (button.matches('.reset')) {
            search.value = '';
            filter();
        } else if (button.matches('.turn')) {
            step(button.matches('.next') ? 1 : -1);
        }
    });

    document.addEventListener('keydown', event => {
        if (event.isComposing || event.altKey || event.metaKey || event.ctrlKey) return;
        if (event.key === 'Escape') {
            if (reader.dataset.view) { panel(''); return; }
            if (pinned) { annotate('', true); return; }
            if (event.target !== search) $('.home').click();
        }
        if (event.target === search) {
            if (event.key === 'Enter' && current) { panel(''); search.blur(); }
            return;
        }
        if (!reader.dataset.view && ['ArrowLeft', 'ArrowRight'].includes(event.key)) {
            event.preventDefault();
            step(event.key === 'ArrowLeft' ? -1 : 1);
        }
    });
    let touch;
    frame.addEventListener('touchstart', e => {
        touch = e.touches.length === 1 && frame.scrollWidth <= frame.clientWidth ? e.touches[0] : null;
    }, {passive: true});
    frame.addEventListener('touchend', e => {
        if (!touch) return;
        const dx = e.changedTouches[0].clientX - touch.clientX;
        const dy = e.changedTouches[0].clientY - touch.clientY;
        if (Math.abs(dx) > Math.max(48, Math.abs(dy) * 1.6)) step(dx < 0 ? 1 : -1);
        touch = null;
    }, {passive: true});
    reader.addEventListener('pointerdown', e => { if (!e.target.closest('.play')) stop(); });
    reader.addEventListener('wheel', stop, {passive: true});
    search.addEventListener('input', filter);
    search.addEventListener('focus', stop);
    mobile.addEventListener('change', () => panel(''));
    document.addEventListener('languagechange', updateLabels);
    document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); });
    new ResizeObserver(fit).observe(frame);
    document.fonts.ready.then(fit);
    display(current);
})();
