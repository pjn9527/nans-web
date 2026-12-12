// Both first import and later additions use the original artifact and the same display defaults.
function repositoryPage(item) {
    return {type:'visualization', github_key:item.github_key, url:item.url || '', document:item.document || null,
        heading:['',''], mode:item.kind === 'url' ? 'external' : 'embed', height:760, fullscreen:true,
        wait_ready:false, embed_param:false, poster:'', fallback:''};
}

/* This dialog reads only. The normal project editor owns preview, saving and publication. */
function setupGitHubImport(csrf, edit) {
    'use strict';
    const dialog = $('#github-import'), input = $('#repo-url'), next = $('#read-repo');
    const form = $('#repo-form'), message = $('#repo-message'), result = $('#repo-result');
    let selection, controller;

    function reset() {
        controller?.abort();
        selection = controller = null;
        message.hidden = result.hidden = true;
        $('#repo-help').hidden = false;
        result.replaceChildren();
        form.removeAttribute('aria-busy');
        next.disabled = false;
        next.textContent = '读取仓库';
    }
    function status(text, warning = false) {
        message.textContent = text;
        message.hidden = !text;
        message.classList.toggle('warning', warning);
    }
    function summarize(data) {
        selection = data;
        const project = data.existing || data.draft;
        $('#repo-help').hidden = true;
        result.hidden = false;
        const tags = project.page.stack.map(item => '<li>' + esc(item) + '</li>').join('');
        const label = data.existing ? (project.is_published ? '展示中' : '草稿') :
            (data.repository + (data.commit ? ' · ' + data.commit.slice(0, 7) : ''));
        result.innerHTML = '<section class="repo-info"><small>' + esc(label) + '</small><h3>' +
            esc(project.title) + '</h3>' + (project.description ? '<p>' + esc(project.description) + '</p>' : '') +
            (tags ? '<ul>' + tags + '</ul>' : '') + '</section>';
        if (data.existing) {
            status('这个仓库已有项目。原有内容已保留。');
            next.textContent = '打开已有项目';
            return;
        }
        status(data.notes.join(' '), data.unavailable);
        if (data.pages.length) {
            const choices = data.pages.map((item, i) => '<label class="repo-choice"><input type="radio" name="page" value="' +
                i + '"><span>' + esc(item.label) + '<small>' + (item.kind === 'file' ?
                    '单文件 HTML · ' + Math.ceil(item.size / 1024) + ' KB' : '仓库提供的网址 · 独立打开') +
                '</small></span></label>').join('');
            result.insertAdjacentHTML('beforeend', '<fieldset><legend>附带已有页面</legend>' + choices +
                '<label class="repo-choice"><input type="radio" name="page" value="" checked>暂不插入</label>' +
                '<p class="hint">只选可信页面。可在编辑器里预览、隐藏或替换。</p></fieldset>');
        }
        if (data.readme) {
            result.insertAdjacentHTML('beforeend', '<details><summary>查看 README 摘录</summary><pre></pre></details>');
            result.querySelector('pre').textContent = data.readme;
        }
        next.textContent = data.unavailable ? '手动填写' : '编辑草稿';
    }
    function proceed() {
        const project = selection.existing || selection.draft;
        const chosen = result.querySelector('[name=page]:checked')?.value;
        if (chosen) {
            const item = selection.pages[Number(chosen)];
            const blocks = project.page.modules;
            blocks.splice(blocks.findIndex(b => b.type === 'summary') + 1, 0, repositoryPage(item));
        }
        dialog.close();
        edit(project);
    }

    $('#github').onclick = () => {
        reset();
        input.value = '';
        dialog.showModal();
        input.focus();
    };
    $('#cancel-import').onclick = $('#close-import').onclick = () => dialog.close();
    dialog.onclose = () => {
        reset();
        if (new URLSearchParams(location.search).get('import') === 'github') {
            history.replaceState(null, '', location.pathname);
        }
    };
    input.oninput = reset;
    form.onsubmit = async event => {
        event.preventDefault();
        if (controller) return;
        if (selection) return proceed();
        if (!input.value.trim()) {
            status('请先填写公开仓库地址。', true);
            return input.focus();
        }
        const active = controller = new AbortController();
        next.disabled = true;
        next.textContent = '读取中…';
        form.setAttribute('aria-busy', 'true');
        status('正在检查仓库和可用页面…');
        try {
            const response = await fetch('/admin/projects/github', {
                method:'POST', signal:active.signal, headers:{'Content-Type':'application/json', 'X-CSRFToken':csrf},
                body:JSON.stringify({url:input.value.trim()})
            });
            const data = await response.json();
            if (controller !== active) return;
            if (response.ok) summarize(data);
            else status(data.error || '读取失败，请检查地址。', true);
        } catch {
            if (controller === active) status('暂时无法连接，请稍后重试。', true);
        } finally {
            if (controller === active) {
                controller = null;
                form.removeAttribute('aria-busy');
                next.disabled = false;
                if (!selection) next.textContent = '重新读取';
                form.scrollTop = 0;
            }
        }
    };
    if (new URLSearchParams(location.search).get('import') === 'github') $('#github').click();
}
