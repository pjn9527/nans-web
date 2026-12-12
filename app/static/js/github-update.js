/* An explicit comparison never writes to the project. Changes go back to the open editor. */
function canUpdateRepository(project) {
    return Boolean(project.id && /^https?:\/\/(?:www\.)?github\.com\/[^/?#]+\/[^/?#]+\/?(?:[?#].*)?$/i.test(project.source_link));
}

function setupGitHubUpdate(csrf, collect, apply) {
    'use strict';
    const dialog = $('#github-update'), changes = $('#update-changes'), status = $('#update-status');
    const next = $('#apply-update'), cancel = $('#cancel-update'), notes = $('#update-notes');
    const count = $('#update-count');
    const labels = {incoming:'仓库有更新', edited:'本地已改写', first:'首次比对', new:'新增模块'};
    let active, result;
    const selected = () => Array.from(changes.querySelectorAll('input:checked'), box => result.changes[box.value]);

    function value(text, other) {
        if (Array.isArray(text)) return text.map(tag => '<span class="diff-tag' +
            (other.includes(tag) ? '' : ' changed') + '">' + esc(tag) + '</span>').join('') || '未填写';
        return esc(text || '未填写');
    }
    function row(change, index) {
        const {key, label, current, incoming, checked, status, attachment} = change;
        return '<label class="diff-row" data-key="' + esc(key) + '">' +
            '<span class="diff-header"><input type="checkbox" value="' + index + '"' + (checked ? ' checked' : '') +
            '><strong>' + esc(label) + '</strong><small>' + labels[status] + '</small></span>' +
            '<span class="diff-pair">' + (status === 'new' ? '' :
                '<span class="diff-local"><b>当前页面</b>' + value(current, incoming) + '</span>') +
            '<span class="diff-incoming"><b>仓库版本</b>' + value(incoming, current) + '</span></span>' +
            (attachment ? '<span class="hint">仅采用可信页面。' + (status === 'new' ?
                '将插入新的可视化模块。' : '保留原有展示设置。') + '</span>' : '') + '</label>';
    }
    function recount() {
        const n = selected().length;
        next.disabled = n === 0;
        count.textContent = '已选 ' + n + ' / ' + result.changes.length;
    }
    changes.onchange = recount;
    cancel.onclick = $('#close-update').onclick = () => dialog.close();
    next.onclick = () => {
        if (!result) return;
        const items = selected();
        if (items.length) {
            apply(items, result.github_snapshot);
            dialog.close();
        }
    };
    dialog.onclose = () => {
        active?.abort();
        active = result = null;
        changes.replaceChildren();
    };
    return async function checkSource() {
        const draft = collect();
        if (!draft || active) return;
        const controller = active = new AbortController();
        next.disabled = true;
        next.hidden = notes.hidden = true;
        cancel.textContent = '取消';
        count.textContent = '';
        status.classList.remove('warning');
        status.textContent = '正在读取公开仓库，核对当前编辑内容…';
        $('#update-repo').textContent = draft.title;
        dialog.showModal();
        $('#update-body').scrollTop = 0;
        dialog.setAttribute('aria-busy','true');
        try {
            const response = await fetch('/admin/projects/github-update', {
                method:'POST', signal:controller.signal,
                headers:{'Content-Type':'application/json', 'X-CSRFToken':csrf},
                body:JSON.stringify(draft)
            });
            const data = await response.json().catch(() => ({}));
            if (controller !== active) return;
            if (!response.ok || !data.changes) throw new Error(data.error || '暂时无法比对，请稍后重试。');
            result = data;
            $('#update-repo').textContent = data.repository + (data.commit ? ' · ' + data.commit.slice(0,7) : '');
            notes.hidden = !data.notes.length;
            notes.textContent = data.notes.join(' ');
            if (!data.changes.length) {
                status.textContent = data.notes.length ? '已读取的内容没有变化。' : '已是最新。';
                cancel.textContent = '返回编辑';
                return;
            }
            status.textContent = '勾选要采用的仓库内容。未选项保持原样，保存项目后才生效。';
            changes.innerHTML = data.changes.map(row).join('');
            next.hidden = false;
            recount();
        } catch (err) {
            if (controller !== active || err.name === 'AbortError') return;
            status.textContent = err instanceof TypeError ? '暂时无法连接，当前编辑内容已保留。' : err.message;
            status.classList.add('warning');
            cancel.textContent = '返回编辑';
        } finally {
            if (controller === active) dialog.removeAttribute('aria-busy');
        }
    };
}
