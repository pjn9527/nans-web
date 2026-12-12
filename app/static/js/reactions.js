// The existing endpoint accepts each reaction once per visitor.
document.querySelectorAll('.reactions').forEach(group => {
    group.addEventListener('click', async event => {
        const button = event.target.closest('button');
        if (!button || button.disabled) return;
        button.disabled = true;
        group.querySelector('small').hidden = true;
        try {
            const response = await fetch(group.dataset.url, {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({type: button.dataset.type})
            });
            if (!response.ok) throw new Error('Reaction failed');
            const data = await response.json();
            button.querySelector('span').textContent = data.reactions_summary[button.dataset.type];
        } catch {
            button.disabled = false;
            group.querySelector('small').hidden = false;
        }
    });
});
