/* Shared icons and the landscape are provided by project-art.js. */
(() => {
    'use strict';
    const {projects, suggestions = [], defaults, csrf} = JSON.parse($('#state').textContent);
    const shelf = $('#items'), form = $('#form-body'), sheet = $('#sheet'), search = $('#search');
    const menu = $('#menu'), showcase = $('#showcase'), modules = $('#modules');
    const labels = {cover: '封面', summary: '简介', stack: '技术栈', links: '项目链接',
        feature: '功能介绍', screenshot: '截图', visualization: '可视化', credit: '致谢', logs: '开发日志'};
    let filter = 'all', editing, pendingUpdate, menuButton, dirty = false, busy = false, toastClock;

    function notify(message) {
        clearTimeout(toastClock);
        $('#toast').textContent = message;
        $('#toast').hidden = false;
        toastClock = setTimeout(() => { $('#toast').hidden = true; }, 3500);
    }
    function error(message = '') {
        $('#errors').textContent = message;
        $('#errors').hidden = !message;
    }
    function confirmAction(title, message, action, callback, danger = false) {
        const dialog = $('#confirm');
        $('#question').textContent = title;
        $('#explain').textContent = message;
        $('#yes').textContent = action;
        $('#yes').classList.toggle('alert', danger);
        $('#no').onclick = () => dialog.close();
        $('#yes').onclick = () => { dialog.close(); callback(); };
        dialog.showModal();
        $('#no').focus();
    }
    function closeMenu(focus = false) {
        if (menuButton) {
            menuButton.setAttribute('aria-expanded', 'false');
            if (focus) menuButton.focus({preventScroll: true});
        }
        menu.hidden = true;
        menuButton = null;
    }

    function render() {
        closeMenu();
        const count = projects.filter(p => p.is_published).length;
        $('.filters').innerHTML = [['all', '全部', projects.length], ['live', '展示中', count],
            ['draft', '草稿', projects.length - count]].map(([key, label, n]) =>
            '<button type="button" data-filter="' + key + '" aria-pressed="' + (filter === key) + '">' +
            label + '<span>' + n + '</span></button>').join('');
        const query = search.value.trim().toLowerCase();
        const rows = projects.filter(p => (filter === 'all' || p.is_published === (filter === 'live')) &&
            [p.title, p.page.title_en, p.description, p.source_link, p.slug, p.page.stack.join(' ')]
                .join(' ').toLowerCase().includes(query));
        const canSort = !query && filter === 'all' && rows.length > 1;
        const offers = $('#suggestions');
        offers.hidden = Boolean(query || filter !== 'all' || !suggestions.length);
        offers.innerHTML = suggestions.map((p, i) =>
            '<div class="suggestion"><img alt="" src="' + esc(p.image_url) + '">' +
            '<div><strong>' + esc(p.title) + '</strong><p class="hint">待导入，可先预览再保存。</p></div>' +
            '<button type="button" class="btn secondary" data-load="' + i + '">载入草稿</button></div>'
        ).join('');
        if (!projects.length && !offers.hidden) {
            shelf.replaceChildren();
            return;
        }
        shelf.innerHTML = rows.map(p => {
            const title = esc(p.title);
            const status = (phone) => '<span class="status' + (phone ? ' on-phone' : '') +
                (p.is_published ? '' : ' draft') + '">' + (p.is_published ? '展示中' : '草稿') + '</span>';
            const thumb = p.image_url ? '<img alt="" src="' + esc(p.image_url) + '">' :
                '<span class="placeholder" aria-hidden="true">' + esc(p.title.slice(0, 1)) + '</span>';
            return '<article class="row" data-id="' + p.id + '">' +
                (canSort ? grip() : '') +
                '<button class="item" data-action="edit" aria-label="打开' + title + '">' + thumb +
                '<span class="copy"><strong>' + title + '</strong><span class="excerpt">' +
                esc(p.description || p.slug) + '</span><span class="stage">' +
                (p.stage === 'completed' ? '已完成' : '开发中' + (p.progress ? ' ' + p.progress + '%' : '')) +
                '<span class="phone-meta">' + status(true) + '</span></span></span></button>' + status(false) +
                '<div class="row-actions"><button class="icon edit" data-action="edit" aria-label="编辑' +
                title + '">' + ico('edit') + '</button><button class="icon" aria-expanded="false" ' +
                'aria-controls="menu" data-action="more" aria-label="' + title + '的更多操作">' +
                ico('more') + '</button></div></article>';
        }).join('') || '<div class="empty">' + (query ? '没有找到匹配的项目' :
            filter === 'draft' ? '暂无草稿' : filter === 'live' ? '暂无展示中的项目' : '还没有项目') +
            '<button class="plain" data-action="empty">' + (query ? '清除搜索' : filter === 'all' ? '新建项目' : '查看全部') +
            '</button></div>';
    }

    function openMenu(button, p) {
        if (menuButton === button) return closeMenu();
        closeMenu();
        menuButton = button;
        button.setAttribute('aria-expanded', 'true');
        const i = projects.indexOf(p);
        const option = (cmd, icon, name, disabled = false) =>
            '<button class="' + cmd + '" data-command="' + cmd + '" ' + (disabled ? 'disabled' : '') + '>' +
            ico(icon) + name + '</button>';
        menu.innerHTML = option('view', 'eye', '预览') + option('edit', 'edit', '编辑') +
            (canUpdateRepository(p) ? option('update', 'reset', '从源仓库更新') : '') +
            option('publish', p.is_published ? 'off' : 'eye', p.is_published ? '转为草稿' : '发布项目') +
            (filter === 'all' && !search.value.trim() && projects.length > 1 ?
                '<hr>' + option('up', 'up', '上移一位', !i) +
                option('down', 'down', '下移一位', i === projects.length - 1) : '') + '<hr>' +
            option('remove', 'trash', '删除项目');
        menu.hidden = false;
        const r = button.getBoundingClientRect();
        menu.style.left = Math.max(10, r.right - menu.offsetWidth) + 'px';
        menu.style.top = Math.max(8, r.bottom + menu.offsetHeight < innerHeight - 8 ?
            r.bottom + 4 : r.top - menu.offsetHeight - 4) + 'px';
        menu.querySelector('button').focus({preventScroll: true});
        menu.onclick = e => {
            const command = e.target.closest('[data-command]')?.dataset.command;
            if (!command) return;
            closeMenu(true);
            const key = {id: p.id, revision: p.revision};
            if (command === 'view') submit('preview', p);
            if (command === 'edit') edit(p);
            if (command === 'update') { edit(p); checkSource(); }
            if (command === 'up' || command === 'down') sortProjects(i, i + (command === 'up' ? -1 : 1));
            if (command === 'publish') {
                const action = p.is_published ? '转为草稿' : '发布项目';
                confirmAction(action + '？', '「' + p.title + '」' + (p.is_published ?
                    '将从首页和公开链接中隐藏。' : '将在首页和项目详情页展示。'), action,
                    () => submit('publish', {...key, is_published: !p.is_published}));
            }
            if (command === 'remove') confirmAction('删除项目？', '将永久删除「' + p.title +
                '」及其图片、开发日志和互动记录。仅需暂时隐藏时，请转为草稿。', '确认删除',
                () => submit('delete', {...key, confirm: p.title}), true);
        };
    }

    function sortProjects(from, to) {
        const before = projects.map(p => p.id), ids = before.slice();
        ids.splice(to, 0, ids.splice(from, 1)[0]);
        submit('sort', {before, ids});
    }
    function grip() {
        return '<span class="grip" title="拖动调整顺序" aria-hidden="true" draggable="true">' + ico('grip') + '</span>';
    }
    function sortable(list, selector, move) {
        let from;
        function reset() {
            for (const node of list.children) node.classList.remove('above', 'below', 'is-dragged');
        }
        list.addEventListener('dragstart', e => {
            if (!e.target.closest('.grip')) return e.preventDefault();
            from = e.target.closest(selector);
            e.dataTransfer.setData('text/plain', 'move');
            e.dataTransfer.effectAllowed = 'move';
            e.dataTransfer.setDragImage(from, 16, 25);
        });
        list.addEventListener('dragover', e => {
            const target = e.target.closest(selector);
            if (!from || !target) return;
            e.preventDefault();
            reset();
            from.classList.add('is-dragged');
            if (from !== target) target.classList.add(target.compareDocumentPosition(from) & 2 ? 'below' : 'above');
        });
        list.addEventListener('drop', e => {
            if (!from) return;
            e.preventDefault();
            const nodes = [...list.children];
            const a = nodes.indexOf(from), b = nodes.indexOf(e.target.closest(selector));
            reset();
            from = null;
            if (a >= 0 && b >= 0 && a !== b) move(a, b);
        });
        list.addEventListener('dragend', () => { from = null; reset(); });
    }

    function field(key, name, value, limit, rows = 0, hint = '') {
        const props = ' name="' + key + '" maxlength="' + limit + '" placeholder="' + esc(hint) + '"';
        return '<label class="field"><span>' + esc(name) + '</span>' + (rows ?
            '<textarea' + props + ' rows="' + rows + '">' + esc(value) + '</textarea>' :
            '<input' + props + ' value="' + esc(value) + '">') + '</label>';
    }
    function translations(key, name, values, limit, rows = 0) {
        return [0, 1].map(i => '<div data-locale="' + i + '">' +
            field(key + i, name + (i ? '（英文）' : ''), values?.[i], limit, rows, i ? '留空沿用中文' : '') + '</div>').join('');
    }
    function picture(src, cover) {
        const presets = cover ? '<div class="presets">' + ['山楼', '月夜', '秋雁'].map((title, i) =>
            '<button type="button" data-preset="/static/assets/verse-' + (i + 1) + '.svg" aria-label="使用' +
            title + '封面"><img alt="" src="/static/assets/verse-' + (i + 1) + '.svg"></button>').join('') + '</div>' : '';
        return '<div class="picture"><img class="thumb" alt="当前图片" ' + (src ? 'src="' + esc(src) + '"' : 'hidden') + '>' +
            '<div class="upload"><button type="button" data-op="choose" class="btn secondary small">上传图片</button>' +
            '<input type="file" accept="image/png,image/jpeg,image/webp" hidden>' +
            '<button type="button" data-op="clear" class="plain">清除</button></div>' +
            '<span class="hint">PNG、JPEG 或 WebP，每张不超过 4 MB</span>' + presets + '</div>';
    }
    function visualizationFields(block) {
        const external = block.mode === 'external';
        const file = block.document;
        return '<div class="source-switch tabs-mini" role="group" aria-label="页面来源">' +
            '<button type="button" data-source="url" aria-pressed="' + (!file) + '">粘贴网址</button>' +
            '<button type="button" data-source="file" aria-pressed="' + Boolean(file) + '">插入 HTML</button></div>' +
            '<div class="url-source">' + field('app_url', '页面地址', block.url, 2048, 0, 'https://…') +
            '<p class="hint">粘贴应用的访问网址。需要后端或多个文件的项目适合用这种方式。</p></div>' +
            '<div class="file-source"><div class="page-file" data-token="' + esc(file?.token) + '">' +
            '<input type="file" class="document-input" hidden accept=".html,.htm,text/html">' +
            '<strong>' + esc(file?.name || '将 HTML 文件拖到这里') + '</strong>' +
            '<div class="upload"><button type="button" data-op="select-page" class="btn secondary small">' +
            (file ? '替换文件' : '选择文件') + '</button>' +
            '<button type="button" class="plain" data-op="clear-page"' + (file ? '' : ' hidden') + '>移除</button></div></div>' +
            '<p class="hint">选择能独立打开的单个 HTML 文件，最多 8 MB。图片、脚本和数据需包含在文件内。保存后保留当前版本。</p></div>' +
            translations('heading', '页面标题（选填）', block.heading, 160) +
            '<div class="fields multi viz-mode"><label class="field">展示方式<select name="mode">' +
            '<option value="embed">页面内嵌</option><option value="external"' + (external ? ' selected' : '') +
            '>独立打开</option></select></label><label class="field inline-option">高度（px）' +
            '<input type="number" name="height" min="240" max="1440" value="' + (block.height ?? 520) + '"></label></div>' +
            '<div class="viz-settings inline-option"><label class="choice"><input type="checkbox" name="fullscreen"' +
            (block.fullscreen === false ? '' : ' checked') + '>允许全屏查看</label>' +
            '<label class="choice"><input type="checkbox" name="embed_param"' +
            (block.embed_param ? ' checked' : '') + '>使用原页面的嵌入模式（?embed=1）</label></div>' +
            '<details class="viz-extra"><summary>封面与备用截图</summary><div class="fields">' +
            '<div class="viz-image" data-image="poster">预览封面' + picture(block.poster) + '</div>' +
            '<div class="viz-image inline-option" data-image="fallback">备用截图' +
            '<span class="hint">加载失败或访客切回静态画面时显示。留空则沿用封面。</span>' +
            picture(block.fallback) + '</div></div></details>' +
            '<div class="viz-settings inline-option url-source"><details><summary>高级加载设置</summary>' +
            '<label class="choice"><input type="checkbox" name="wait_ready"' +
            (block.wait_ready ? ' checked' : '') + '>等待应用就绪信号</label>' +
            '<span class="hint">仅在应用已支持时开启。首屏可用后由应用发送下方信号。12 秒内未收到就显示备用截图。' +
            '<code>parent.postMessage("jiannan:ready", "*")</code></span></details></div>';
    }
    function logFields(log = {}) {
        return '<div class="log" data-id="' + (log.id || '') + '"><div class="field-tools"><span>' +
            (log.date || '新日志') + '</span><button type="button" class="icon remove" data-op="remove-log" aria-label="删除日志">' +
            ico('trash') + '</button></div>' + field('content', '日志内容', log.content, 16000, 3) + '</div>';
    }
    function fields(block) {
        const page = editing.page;
        switch (block.type) {
        case 'summary':
            return translations('summary', '首页和详情页简介', [editing.description, page.description_en], 5000, 3);
        case 'cover': return picture(editing.image_url, true);
        case 'stack': return field('stack', '技术名称，用逗号分隔', page.stack.join(', '), 2000, 2, 'Python, Flask, SQLite');
        case 'links':
            return field('source_link', '源仓库链接（选填）', editing.source_link, 256, 0, 'https://github.com/…') +
                field('demo_link', '演示链接（选填）', editing.demo_link, 256, 0, 'https://…');
        case 'feature':
            return translations('heading', '小标题', block.heading, 160) + translations('body', '功能正文', block.body, 16000, 5);
        case 'screenshot': return picture(block.src, false) + translations('caption', '图片说明', block.caption, 500);
        case 'visualization': return visualizationFields(block);
        case 'credit':
            return translations('text', '致谢说明', block.text, 1000, 2) + field('name', '致谢对象', block.name, 256) +
                field('url', '相关链接（选填）', block.url, 256);
        case 'logs':
            return '<button type="button" class="btn secondary small" data-op="add-log">＋ 写开发日志</button>' +
                '<div class="log-list">' + editing.logs.map(logFields).join('') + '</div>';
        }
    }
    function iconButton(op, icon, title) {
        return '<button type="button" class="icon" title="' + title + '" aria-label="' + title +
            '" data-op="' + op + '">' + ico(icon) + '</button>';
    }
    function moduleHTML(block, expanded) {
        const kind = block.type, label = labels[kind];
        const optional = ['feature', 'credit', 'screenshot', 'visualization'].includes(kind);
        return '<div class="module" data-kind="' + kind + '" data-hidden="' + Boolean(block.hidden) + '"' +
            (block.github_key ? ' data-github-key="' + esc(block.github_key) + '"' : '') + '>' +
            '<div class="module-row">' + grip() +
            '<button type="button" class="expand" data-op="expand" aria-expanded="' + expanded + '">' +
            ico('down') + '<span>' + label + '</span><small></small></button>' +
            iconButton('visibility', 'eye', '隐藏' + label) + iconButton('up', 'up', '上移' + label) +
            iconButton('down', 'down', '下移' + label) + '</div><div class="module-body fields" ' +
            (expanded ? '' : 'hidden') + '>' + fields(block) + (optional ?
                '<button type="button" class="remove" data-op="remove-module">删除此模块</button>' : '') + '</div></div>';
    }
    function refreshModules() {
        for (const block of modules.children) {
            const hidden = block.dataset.hidden === 'true';
            const button = block.querySelector('[data-op=visibility]');
            button.title = (hidden ? '显示' : '隐藏') + labels[block.dataset.kind];
            button.setAttribute('aria-label', button.title);
            button.innerHTML = ico(hidden ? 'off' : 'eye');
            block.querySelector('[data-op=up]').disabled = !block.previousElementSibling;
            block.querySelector('[data-op=down]').disabled = !block.nextElementSibling;
            refreshLabel(block);
        }
    }
    function refreshLabel(block) {
        const hint = block.querySelector('.expand small');
        const name = block.querySelector('[name=heading0], [name=caption0], [name=name]')?.value;
        const pageFile = block.querySelector('.page-file');
        const source = block.querySelector('[data-source=file][aria-pressed=true]') ?
            (pageFile?.pending?.name || (pageFile?.dataset.token && pageFile.querySelector('strong').textContent))
            : block.querySelector('[name=app_url]')?.value;
        hint.textContent = block.dataset.hidden === 'true' ? '已隐藏' : (name || source || '');
    }
    function moveModule(a, b) {
        const from = modules.children[a], to = modules.children[b];
        if (!from || !to) return;
        if (a > b) to.before(from); else to.after(from);
        refreshModules();
        from.querySelector('.module-row').scrollIntoView({block: 'nearest'});
        dirty = true;
    }
    function language(i) {
        sheet.dataset.lang = i;
        for (const button of $$('[data-lang]')) {
            if (button.matches('button')) button.setAttribute('aria-pressed', String(button.dataset.lang === String(i)));
        }
        for (const pane of $$('[data-locale]')) pane.hidden = pane.dataset.locale !== String(i);
    }
    function edit(project) {
        editing = project || {page: defaults, logs: [], progress: 0};
        const imported = Boolean(project && !project.id);
        dirty = imported;
        pendingUpdate = null;
        $('#check-source').hidden = !canUpdateRepository(editing);
        $('#update-pending').hidden = true;
        form.reset();
        error();
        $('#editor-title').textContent = imported ? '编辑导入草稿' : project ? '编辑项目' : '新建项目';
        for (const name of ['title', 'progress', 'slug']) form.elements[name].value = editing[name] ?? '';
        form.elements.stage.value = editing.stage || 'developing';
        if (!editing.progress) form.elements.progress.value = '';
        form.elements.progress.dataset.previous = editing.progress === 100 ? '' : form.elements.progress.value;
        for (const name of ['title_en', 'edition']) form.elements[name].value = editing.page[name] || '';
        form.elements.slug.readOnly = Boolean(editing.id);
        if (editing.id && !editing.slug) form.elements.slug.value = 'id/' + editing.id;
        $('#shown').checked = Boolean(editing.is_published);
        modules.innerHTML = editing.page.modules.map(b => moduleHTML(b, b.type === 'summary')).join('');
        if (imported) editing.page.modules.forEach((block, index) => {
            if (block.document?.content) modules.children[index].querySelector('.page-file').pending = block.document;
        });
        refreshModules();
        language(0);
        updateSave();
        sheet.showModal();
        form.scrollTop = 0;
        if (!project) form.elements.title.focus({preventScroll: true});
    }
    function updateSave() {
        $('#save').textContent = $('#shown').checked ? (editing.is_published ? '保存修改' : '发布项目') :
            (editing.is_published ? '转为草稿' : '保存草稿');
    }
    function closeEditor() {
        sheet.close();
        editing = null;
        pendingUpdate = null;
        dirty = false;
        modules.replaceChildren();
    }
    function dismiss() {
        if (busy) return;
        if (dirty) confirmAction('放弃未保存的修改？', '关闭后会丢失本次编辑。', '放弃修改', closeEditor, true);
        else closeEditor();
    }

    function collect() {
        const data = new FormData(form);
        const draft = {
            github_snapshot: editing.github_snapshot, ...pendingUpdate,
            id: editing.id, revision: editing.revision, title: data.get('title').trim(),
            slug: data.get('slug'), stage: data.get('stage'), progress: Number(data.get('progress')),
            description: data.get('summary0'), is_published: $('#shown').checked,
            source_link: data.get('source_link'), demo_link: data.get('demo_link'),
            page: {edition: data.get('edition'), title_en: data.get('title_en'),
                description_en: data.get('summary1'),
                stack: data.get('stack').split(/[，,\n]/).map(s => s.trim()).filter(Boolean), modules: []},
            logs: $$('.log').map(row => ({
                id: Number(row.dataset.id) || null, content: row.querySelector('textarea').value
            }))
        };
        draft.removed_logs = editing.logs.filter(old => !draft.logs.some(row => row.id === old.id)).map(log => log.id);
        for (const block of modules.children) {
            const module = {type: block.dataset.kind, hidden: block.dataset.hidden === 'true'};
            if (block.dataset.githubKey) module.github_key = block.dataset.githubKey;
            const get = key => block.querySelector('[name="' + key + '"]').value;
            const pair = key => [get(key + '0'), get(key + '1')];
            const src = block.querySelector('.thumb')?.getAttribute('src') || '';
            if (module.type === 'cover') draft.image_url = src;
            if (module.type === 'feature') Object.assign(module, {heading: pair('heading'), body: pair('body')});
            if (module.type === 'screenshot') Object.assign(module, {src, caption: pair('caption')});
            if (module.type === 'visualization') {
                const image = name => block.querySelector('[data-image="' + name + '"] .thumb').getAttribute('src') || '';
                const useFile = block.querySelector('[data-source=file][aria-pressed=true]');
                const file = block.querySelector('.page-file');
                const ref = file.pending || (file.dataset.token ? {token:file.dataset.token} : null);
                Object.assign(module, {heading: pair('heading'), url: useFile ? '' : get('app_url'),
                    document: useFile ? ref : null, mode: get('mode'),
                    height: Number(get('height') || 520), poster: image('poster'), fallback: image('fallback'),
                    fullscreen: block.querySelector('[name=fullscreen]').checked,
                    embed_param: block.querySelector('[name=embed_param]').checked,
                    wait_ready: !useFile && block.querySelector('[name=wait_ready]').checked});
            }
            if (module.type === 'credit') Object.assign(module, {name: get('name'), url: get('url'), text: pair('text')});
            draft.page.modules.push(module);
        }
        return draft;
    }

    async function submit(action, data) {
        if (busy) return;
        if (sheet.open && form.querySelector('[data-loading]')) return error('文件正在读取，请稍候。');
        if (sheet.open) {
            for (const block of modules.querySelectorAll('[data-kind=visualization]')) {
                const useFile = block.querySelector('[data-source=file][aria-pressed=true]');
                const file = block.querySelector('.page-file');
                const hasFile = file.pending || file.dataset.token;
                const url = block.querySelector('[name=app_url]').value.trim();
                if (useFile && !hasFile && url) return error('请选择 HTML 文件，或切回原来的网址。');
                if (!useFile && !url && hasFile) return error('请填写页面地址，或切回原来的 HTML 文件。');
            }
        }
        error();
        busy = true;
        const host = sheet.open ? sheet : $('#desk');
        host.setAttribute('aria-busy', 'true');
        form.inert = true;
        $('#save').disabled = $('#try').disabled = $('#shown').disabled = true;
        try {
            const response = await fetch('/admin/projects/' + action, {
                method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf},
                body: JSON.stringify(data)
            });
            if (!response.ok) {
                const problem = await response.json().catch(() => ({}));
                throw new Error(problem.error || (response.status === 413 ? '文件过大，请分批保存。' : '操作未完成，请稍后重试。'));
            }
            if (action === 'preview') {
                $('#preview').srcdoc = await response.text();
                $('#preview-label').textContent = data.is_published ? '项目预览' : '草稿预览';
                $('#return-label').textContent = sheet.open ? '返回编辑' : '返回管理';
                showcase.showModal();
                return;
            }
            const result = await response.json();
            projects.splice(0, projects.length, ...result.projects);
            suggestions.splice(0, suggestions.length, ...(result.suggestions || []));
            if (action === 'save') {
                closeEditor();
                search.value = '';
                $('.bar').classList.remove('searching');
                if (filter !== 'all') filter = data.is_published ? 'live' : 'draft';
            }
            render();
            notify({sort: '已更新项目顺序', delete: '已删除项目',
                publish: data.is_published ? '已发布项目' : '已转为草稿',
                save: data.is_published ? '已保存并展示' : '已保存草稿'}[action]);
        } catch (err) {
            const message = err instanceof TypeError ? '暂时无法连接，修改尚未确认，请重试。' : err.message;
            if (sheet.open) error(message); else notify(message);
        } finally {
            host.removeAttribute('aria-busy');
            form.inert = false;
            $('#save').disabled = $('#try').disabled = $('#shown').disabled = false;
            busy = false;
        }
    }

    function setImage(block, src) {
        const img = block.querySelector('.thumb');
        if (src) img.src = src; else img.removeAttribute('src');
        img.hidden = !src;
        dirty = true;
    }

    async function upload(input) {
        const file = input.files[0], block = input.closest('.picture');
        if (!file) return;
        input.value = '';
        error();
        if (file.size > 4 * 1024 * 1024) return error('单张图片不能超过 4 MB。');
        if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) return error('请使用 PNG、JPEG 或 WebP 图片。');
        block.dataset.loading = 'true';
        try {
            const src = await new Promise((resolve, reject) => {
                const reader = new FileReader();
                reader.onerror = reject;
                reader.onload = () => resolve(reader.result);
                reader.readAsDataURL(file);
            });
            const test = new Image();
            test.src = src;
            await test.decode();
            if (block.isConnected) setImage(block, src);
        } catch {
            error('无法读取图片，请更换文件。');
        } finally {
            delete block.dataset.loading;
        }
    }

    function setDocument(box, file) {
        box.dataset.token = '';
        box.pending = file;
        box.querySelector('strong').textContent = file ? file.name : '将 HTML 文件拖到这里';
        box.querySelector('[data-op=select-page]').textContent = file ? '替换文件' : '选择文件';
        box.querySelector('[data-op=clear-page]').hidden = !file;
        refreshLabel(box.closest('.module'));
        dirty = true;
    }
    async function uploadDocument(box, file) {
        if (!file || box.dataset.loading) return;
        error();
        if (!/\.html?$/i.test(file.name)) return error('请选择单个 .html 或 .htm 文件。');
        if (file.size > 8 * 1024 * 1024) return error('单个 HTML 页面不能超过 8 MB。');
        box.dataset.loading = 'true';
        box.inert = true;
        try {
            const content = await new Promise((resolve, reject) => {
                const reader = new FileReader();
                reader.onload = () => resolve(reader.result.split(',')[1]);
                reader.onerror = reject;
                reader.readAsDataURL(file);
            });
            if (box.isConnected) setDocument(box, {name:file.name, content});
        } catch { error('无法读取页面文件，请重新选择。'); }
        finally { delete box.dataset.loading; box.inert = false; }
    }
    for (const type of ['dragover', 'dragleave', 'drop']) form.addEventListener(type, e => {
        const box = e.target.closest('.page-file');
        if (!box || !e.dataTransfer.types.includes('Files')) return;
        e.preventDefault();
        box.classList.toggle('over', type === 'dragover');
        if (type === 'drop') {
            if (e.dataTransfer.files.length !== 1) return error('每个模块请选择一个 HTML 页面。');
            uploadDocument(box, e.dataTransfer.files[0]);
        }
    });
    form.addEventListener('click', event => {
        const button = event.target.closest('button');
        if (!button) return;
        const {lang, insert, op, preset} = button.dataset;
        if (lang !== undefined) return language(lang);
        if (insert) {
            const block = {type: insert};
            modules.insertAdjacentHTML('beforeend', moduleHTML(block, true));
            language(sheet.dataset.lang);
            refreshModules();
            dirty = true;
            modules.lastChild.scrollIntoView({block: 'nearest'});
            return;
        }
        const block = button.closest('.module');
        if (!block) return;
        const i = [...modules.children].indexOf(block);
        if (button.dataset.source) {
            for (const choice of block.querySelectorAll('[data-source]')) {
                choice.setAttribute('aria-pressed', String(choice === button));
            }
            dirty = true;
            refreshLabel(block);
            error();
            return;
        }
        if (op === 'select-page') block.querySelector('.document-input').click();
        if (op === 'clear-page') setDocument(block.querySelector('.page-file'), null);
        if (preset) setImage(block, preset);
        if (op === 'choose') button.closest('.picture').querySelector('[type=file]').click();
        if (op === 'clear') setImage(button.closest('.picture'), '');
        if (op === 'up' || op === 'down') moveModule(i, i + (op === 'up' ? -1 : 1));
        if (op === 'expand') {
            const body = block.querySelector('.module-body');
            body.hidden = !body.hidden;
            button.setAttribute('aria-expanded', String(!body.hidden));
            if (!body.hidden) block.scrollIntoView({block: 'nearest'});
        }
        if (op === 'visibility') {
            block.dataset.hidden = String(block.dataset.hidden !== 'true');
            refreshModules();
            dirty = true;
        }
        if (op === 'remove-module') {
            confirmAction('删除这个模块？', '保存后将移除此模块，也可以先隐藏内容。', '删除模块', () => {
                block.remove();
                refreshModules();
                dirty = true;
            }, true);
        }
        if (op === 'add-log') {
            const list = block.querySelector('.log-list');
            list.insertAdjacentHTML('afterbegin', logFields());
            list.querySelector('textarea').focus();
            dirty = true;
        }
        if (op === 'remove-log') {
            const row = button.closest('.log');
            const remove = () => { row.remove(); dirty = true; };
            if (row.dataset.id) confirmAction('删除这条日志？', '保存后会一并删除该日志的互动记录。', '删除日志', remove, true);
            else remove();
        }
    });
    form.addEventListener('input', event => {
        dirty = true;
        const {stage, progress} = form.elements;
        if (event.target === stage) {
            progress.value = stage.value === 'completed' ? '100' : progress.dataset.previous;
        } else if (event.target === progress) {
            stage.value = Number(progress.value) === 100 ? 'completed' : 'developing';
            if (Number(progress.value) < 100) progress.dataset.previous = progress.value;
        }
        const block = event.target.closest('.module');
        if (block) refreshLabel(block);
    });
    form.addEventListener('change', e => {
        if (e.target.matches('.document-input')) {
            uploadDocument(e.target.closest('.page-file'), e.target.files[0]);
            e.target.value = '';
        } else if (e.target.type === 'file') upload(e.target);
    });
    form.onsubmit = e => {
        e.preventDefault();
        const draft = collect();
        if (!draft.title) {
            language(0);
            form.elements.title.focus();
            return error('请填写项目名称。');
        }
        if (editing.is_published && !draft.is_published) {
            confirmAction('转为草稿？', '保存后访客将无法打开本项目。', '转为草稿', () => submit('save', draft));
        } else submit('save', draft);
    };
    $('#shown').onchange = () => { dirty = true; updateSave(); };
    $('#try').onclick = () => submit('preview', collect());
    $('#add').onclick = () => edit();
    $('#suggestions').onclick = event => {
        const button = event.target.closest('[data-load]');
        if (button && !busy) edit(suggestions[button.dataset.load]);
    };
    setupGitHubImport(csrf, edit);
    const checkSource = setupGitHubUpdate(csrf, () => {
        if (busy || !sheet.open || pendingUpdate) return;
        if (form.querySelector('[data-loading]')) return error('文件正在读取，请稍候。');
        error();
        return collect();
    }, (changes, snapshot) => {
        // Patch only the chosen inputs. Keep unsaved translations, file handles, logs and display order.
        const before = [...modules.children];
        for (const change of changes) {
            const {key, incoming, index, attachment} = change;
            if (key === 'title') form.elements.title.value = incoming;
            else if (key === 'description') form.elements.summary0.value = incoming;
            else if (key === 'stack') form.elements.stack.value = incoming.join(', ');
            else if (index === null) {
                const block = attachment ? repositoryPage(attachment) : {
                    type:'feature', github_key:key, heading:[change.heading,''], body:[incoming,'']
                };
                const logs = modules.querySelector('[data-kind=logs]');
                logs.insertAdjacentHTML('beforebegin', moduleHTML(block, false));
                if (block.document) setDocument(logs.previousElementSibling.querySelector('.page-file'), block.document);
            } else {
                const block = before[index];
                block.dataset.githubKey = key;
                if (attachment?.document) setDocument(block.querySelector('.page-file'), attachment.document);
                else block.querySelector(attachment ? '[name=app_url]' : '[name=body0]').value = incoming;
            }
        }
        pendingUpdate = {github_snapshot:snapshot, github_selected:changes.map(item => item.key)};
        dirty = true;
        language(0);
        refreshModules();
        $('#check-source').hidden = true;
        $('#update-pending').textContent = '已应用 ' + changes.length + ' 项，待保存';
        $('#update-pending').hidden = false;
    });
    $('#check-source').onclick = checkSource;
    $('#close-editor').onclick = dismiss;
    sheet.oncancel = e => { e.preventDefault(); dismiss(); };
    window.addEventListener('beforeunload', event => {
        if (dirty) { event.preventDefault(); event.returnValue = ''; }
    });

    $('.filters').onclick = e => {
        const key = e.target.closest('[data-filter]')?.dataset.filter;
        if (key) { filter = key; render(); $('.filters [aria-pressed=true]').focus({preventScroll: true}); }
    };
    search.oninput = render;
    $('#find').onclick = () => { $('.bar').classList.add('searching'); search.focus(); };
    $('#hide-search').onclick = () => { $('.bar').classList.remove('searching'); search.value = ''; render(); };
    search.onkeydown = e => { if (e.key === 'Escape' && !search.value) $('#hide-search').click(); };
    shelf.onclick = e => {
        const b = e.target.closest('[data-action]');
        if (!b || busy) return;
        if (b.dataset.action === 'empty') {
            if (!search.value && filter === 'all') return edit();
            if (search.value) search.value = ''; else filter = 'all';
            return render();
        }
        const project = projects.find(p => p.id === Number(b.closest('.row').dataset.id));
        if (b.dataset.action === 'more') openMenu(b, project); else edit(project);
    };
    document.addEventListener('pointerdown', e => {
        if (menuButton && !menu.contains(e.target) && !menuButton.contains(e.target)) closeMenu();
    });
    document.addEventListener('focusin', e => {
        if (menuButton && !menu.contains(e.target) && menuButton !== e.target) closeMenu();
    });
    document.addEventListener('keydown', e => {
        if (e.key === 'Escape' && menuButton) { e.preventDefault(); closeMenu(true); }
    });
    window.addEventListener('scroll', () => closeMenu(), {passive: true});
    window.addEventListener('resize', () => closeMenu());
    sortable(shelf, '.row', sortProjects);
    sortable(modules, '.module', moveModule);
    $('#exit-preview').onclick = () => showcase.close();
    showcase.onclose = () => $('#preview').removeAttribute('srcdoc');
    for (const control of $$('[data-size]')) control.onclick = () => {
        showcase.toggleAttribute('data-mobile', control.dataset.size === 'phone');
        for (const b of $$('[data-size]')) b.setAttribute('aria-pressed', String(control === b));
    };
    render();
    const target = new URLSearchParams(location.search).get('edit');
    if (target && !$('#github-import').open) {
        const project = projects.find(p => p.slug === target);
        if (project) edit(project);
        history.replaceState(null, '', location.pathname);
    }
})();
