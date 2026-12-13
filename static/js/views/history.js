/* History View - displays past workout sessions and session details */

window.views = window.views || {};

window.views['history'] = {
    async render(container, params) {
        container.innerHTML = '<div class="loading"><div class="spinner"></div>Loading...</div>';

        try {
            const data = await api.getHistory();
            const sessions = data.sessions || [];

            if (sessions.length === 0) {
                container.innerHTML = `
                    <div class="empty-state">
                        <p>No workout history available.</p>
                        <a href="#/" class="btn btn-secondary">Go to Workouts</a>
                    </div>
                `;
                return;
            }

            this.renderSessionList(container, sessions);
        } catch (err) {
            container.innerHTML = `
                <div class="error-banner">
                    Cannot connect to server. Please check that the server is running.
                </div>
                <div class="empty-state">
                    <button class="btn btn-primary" onclick="window.views['history'].render(document.getElementById('app'), {})">Retry</button>
                </div>
            `;
        }
    },

    renderSessionList(container, sessions) {
        let html = `
            <div class="history-header">
                <h1>Workout History</h1>
                <div class="history-actions">
                    <a class="btn btn-secondary" href="#/exercises">Manage Exercises</a>
                    <a class="btn btn-secondary" href="${api.exportHistoryUrl()}" download>Export History</a>
                </div>
            </div>
        `;

        sessions.forEach(session => {
            const dateStr = this.formatDate(session.completed_at);
            html += `
                <a class="history-item" href="#/history/${session.id}">
                    <div class="history-item-info">
                        <div class="history-item-title">Week ${session.week}, Day ${session.day}</div>
                        <div class="history-item-date">${this.escapeHtml(dateStr)}</div>
                    </div>
                    <span class="history-item-arrow">&#8250;</span>
                </a>
            `;
        });

        container.innerHTML = html;
    },

    formatDate(isoStr) {
        if (!isoStr) return '';
        try {
            const date = new Date(isoStr);
            if (isNaN(date.getTime())) return isoStr;
            return date.toLocaleDateString(undefined, {
                weekday: 'short',
                year: 'numeric',
                month: 'short',
                day: 'numeric',
                hour: '2-digit',
                minute: '2-digit'
            });
        } catch (e) {
            return isoStr;
        }
    },

    escapeHtml(str) {
        if (!str) return '';
        const div = document.createElement('div');
        div.textContent = str;
        return div.innerHTML;
    }
};

window.views['history-detail'] = {
    async render(container, params) {
        const { id } = params;
        container.innerHTML = '<div class="loading"><div class="spinner"></div>Loading...</div>';

        try {
            const session = await api.getSession(id);

            if (session.error === 'not_found') {
                container.innerHTML = `
                    <div class="empty-state">
                        <p>Session not found.</p>
                        <a href="#/history" class="btn btn-secondary">Back to History</a>
                    </div>
                `;
                return;
            }

            this.renderSessionDetail(container, session);
        } catch (err) {
            container.innerHTML = `
                <div class="error-banner">
                    Cannot connect to server. Please check that the server is running.
                </div>
                <div class="empty-state">
                    <button class="btn btn-primary" onclick="window.views['history-detail'].render(document.getElementById('app'), { id: '${id}' })">Retry</button>
                </div>
            `;
        }
    },

    renderSessionDetail(container, session) {
        const dateStr = this.formatDate(session.completed_at);
        const exercises = session.exercises || {};

        let html = `
            <a href="#/history" class="btn btn-secondary mb-16">&larr; Back to History</a>
            <div class="card">
                <div class="card-header">
                    <div>
                        <div class="card-title">Week ${session.week}, Day ${session.day}</div>
                        <div class="card-subtitle">${this.escapeHtml(dateStr)}</div>
                    </div>
                </div>
            </div>
        `;

        // Use exercise_order from API if available, otherwise fall back to Object.keys
        const exerciseNames = session.exercise_order || Object.keys(exercises);

        if (exerciseNames.length === 0) {
            html += '<div class="empty-state"><p>No exercises recorded in this session.</p></div>';
        } else {
            exerciseNames.forEach(name => {
                const exercise = exercises[name];
                if (!exercise) return; // Skip exercises with no recorded data
                const sets = exercise.sets || [];
                const note = exercise.note || '';

                html += `<div class="exercise-card">`;
                html += `<div class="exercise-name">${this.escapeHtml(name)}</div>`;

                if (sets.length > 0) {
                    html += '<div class="sets-container">';
                    sets.forEach(set => {
                        html += `
                            <div class="set-row">
                                <span class="set-label">${set.set_number}</span>
                                <div class="input-group">
                                    <span>${set.weight} lb</span>
                                </div>
                                <div class="input-group">
                                    <span>${set.reps} reps</span>
                                </div>
                            </div>
                        `;
                    });
                    html += '</div>';
                } else {
                    html += '<p class="text-muted text-small">No sets recorded</p>';
                }

                if (note) {
                    html += `<div class="notes-section">`;
                    html += `<span class="notes-label">Notes</span>`;
                    html += `<p class="text-small mt-8">${this.escapeHtml(note)}</p>`;
                    html += `</div>`;
                }

                html += `</div>`;
            });
        }

        container.innerHTML = html;
    },

    formatDate(isoStr) {
        if (!isoStr) return '';
        try {
            const date = new Date(isoStr);
            if (isNaN(date.getTime())) return isoStr;
            return date.toLocaleDateString(undefined, {
                weekday: 'short',
                year: 'numeric',
                month: 'short',
                day: 'numeric',
                hour: '2-digit',
                minute: '2-digit'
            });
        } catch (e) {
            return isoStr;
        }
    },

    escapeHtml(str) {
        if (!str) return '';
        const div = document.createElement('div');
        div.textContent = str;
        return div.innerHTML;
    }
};

/* Manage Exercises - hide names from the exercise dropdown, or rename/merge them in saved workouts */
window.views['manage-exercises'] = {
    container: null,
    data: null,          // { exercises: [...], suggestions: [...] } from the server
    notice: null,        // { type: 'success' | 'error', text }
    renameFor: null,     // name whose inline rename form is open
    formError: '',

    async render(container, params) {
        this.container = container;
        this.notice = null;
        this.renameFor = null;
        this.formError = '';
        container.innerHTML = '<div class="loading"><div class="spinner"></div>Loading...</div>';

        try {
            this.data = await api.getManagedExercises();
        } catch (err) {
            container.innerHTML = `
                <div class="error-banner">
                    Cannot connect to server. Please check that the server is running.
                </div>
                <div class="empty-state">
                    <button class="btn btn-primary" onclick="window.views['manage-exercises'].render(document.getElementById('app'), {})">Retry</button>
                </div>
            `;
            return;
        }
        this.renderList();
    },

    renderList() {
        const exercises = (this.data && this.data.exercises) || [];
        const suggestions = (this.data && this.data.suggestions) || [];

        let html = `
            <a href="#/history" class="btn btn-secondary mb-16">&larr; Back to History</a>
            <h1>Manage Exercises</h1>
            <p class="text-small text-muted mb-12">
                Exercise names from your saved workouts.
                <strong>Hide</strong> removes a name from the exercise dropdown and keeps its history.
                <strong>Rename</strong> changes the name in every saved workout, and combines the two
                histories if the new name already exists. Tap Export History first if you want a backup.
            </p>
        `;

        if (this.notice) {
            html += `<div class="notice-banner ${this.notice.type}" role="status">${this.escapeHtml(this.notice.text)}</div>`;
        }

        if (exercises.length === 0) {
            html += '<div class="empty-state"><p>No exercises in saved workouts yet.</p></div>';
        } else {
            exercises.forEach(ex => { html += this.renderItem(ex); });
        }

        html += '<datalist id="exercise-suggestions">';
        suggestions.forEach(name => { html += `<option value="${this.escapeAttr(name)}"></option>`; });
        html += '</datalist>';

        this.container.innerHTML = html;
        this.container.onclick = (e) => this.handleClick(e);

        const input = this.container.querySelector('.rename-input');
        if (input) {
            input.addEventListener('keydown', (e) => {
                if (e.key === 'Enter') {
                    e.preventDefault();
                    this.requestRename(input.dataset.name, input.value);
                }
            });
            input.focus();
            input.select();
        }
    },

    renderItem(ex) {
        const name = ex.name;
        const attr = this.escapeAttr(name);
        const workouts = `${ex.sessions} workout${ex.sessions === 1 ? '' : 's'}`;
        const last = ex.last_used ? ` &middot; last used ${this.escapeHtml(this.formatDate(ex.last_used))}` : '';

        let html = `<div class="card manage-item${ex.hidden ? ' is-hidden' : ''}">`;
        html += `<div class="manage-name">${this.escapeHtml(name)}`;
        if (ex.in_program) html += ' <span class="badge">In your program</span>';
        if (ex.hidden) html += ' <span class="badge badge-muted">Hidden</span>';
        html += '</div>';
        html += `<div class="manage-meta">${workouts}${last}</div>`;

        if (ex.in_program) {
            html += '<div class="manage-meta">Edit the program sheet to change this one.</div>';
        } else if (this.renameFor === name) {
            html += `<div class="rename-form">
                <label class="manage-meta" for="rename-input">New name</label>
                <input type="text" id="rename-input" class="rename-input" list="exercise-suggestions"
                    maxlength="100" value="${attr}" data-name="${attr}" autocomplete="off">`;
            if (this.formError) html += `<div class="error-message" style="display:block">${this.escapeHtml(this.formError)}</div>`;
            html += `<div class="manage-actions">
                    <button class="btn btn-secondary" data-action="rename-cancel">Cancel</button>
                    <button class="btn btn-primary" data-action="rename-submit" data-name="${attr}">Rename</button>
                </div></div>`;
        } else {
            html += `<div class="manage-actions">
                <button class="btn btn-secondary" data-action="rename-open" data-name="${attr}">Rename</button>
                <button class="btn btn-secondary" data-action="${ex.hidden ? 'unhide' : 'hide'}" data-name="${attr}">${ex.hidden ? 'Unhide' : 'Hide'}</button>
            </div>`;
        }
        html += '</div>';
        return html;
    },

    handleClick(e) {
        const el = e.target.closest('[data-action]');
        if (!el) return;
        const name = el.dataset.name;
        switch (el.dataset.action) {
            case 'hide': this.setHidden(name, true); break;
            case 'unhide': this.setHidden(name, false); break;
            case 'rename-open':
                this.renameFor = name;
                this.formError = '';
                this.notice = null;
                this.renderList();
                break;
            case 'rename-cancel':
                this.renameFor = null;
                this.formError = '';
                this.renderList();
                break;
            case 'rename-submit': {
                const input = this.container.querySelector('.rename-input');
                this.requestRename(name, input ? input.value : '');
                break;
            }
        }
    },

    async setHidden(name, hidden) {
        let res;
        try {
            res = await api.setExerciseHidden(name, hidden);
        } catch (err) {
            this.notice = { type: 'error', text: 'Could not reach the server. Please try again.' };
            this.renderList();
            return;
        }
        if (res._status === 200) {
            const ex = this.data.exercises.find(item => item.name === name);
            if (ex) ex.hidden = hidden;
            this.notice = {
                type: 'success',
                text: hidden ? `"${name}" is hidden from the dropdown.` : `"${name}" is back in the dropdown.`
            };
        } else {
            this.notice = { type: 'error', text: res.message || 'Could not update this exercise.' };
        }
        this.renderList();
    },

    // Preview the rename first, then ask for confirmation before changing anything
    async requestRename(name, newName) {
        this.formError = '';
        newName = (newName || '').trim();
        if (!newName) {
            this.formError = 'Enter the new name.';
            this.renderList();
            return;
        }

        let preview;
        try {
            preview = await api.renameExercise(name, newName, true);
        } catch (err) {
            this.formError = 'Could not reach the server. Please try again.';
            this.renderList();
            return;
        }

        if (preview._status === 409) {
            const list = (preview.sessions || []).map(s => `Week ${s.week}, Day ${s.day} (${this.formatDate(s.completed_at)})`).join('; ');
            this.formError = `${preview.message} Affected: ${list}.`;
            this.renderList();
            return;
        }
        if (preview._status !== 200) {
            this.formError = preview.message || 'Could not rename this exercise.';
            this.renderList();
            return;
        }

        this.showConfirm(
            'Rename exercise?',
            this.describeRename(preview),
            'Rename',
            () => this.performRename(preview)
        );
    },

    describeRename(p) {
        const n = p.sessions_affected;
        const workouts = (count) => `${count} saved workout${count === 1 ? '' : 's'}`;
        if (p.merge) {
            return `"${p.to}" already has history in ${workouts(p.target_sessions)}. ` +
                `"${p.from}" (${workouts(n)}) will be combined with it, so Previous Performance ` +
                `will use both. This can't be undone.`;
        }
        return `"${p.from}" will be renamed to "${p.to}" in ${workouts(n)}. ` +
            `Your sets and notes are kept. This can't be undone.`;
    },

    async performRename(preview) {
        this.dismissModal();
        let res;
        try {
            res = await api.renameExercise(preview.from, preview.to, false);
        } catch (err) {
            this.formError = 'Could not reach the server. Please try again.';
            this.renderList();
            return;
        }
        if (res._status !== 200) {
            this.formError = res.message || 'Could not rename this exercise.';
            this.renderList();
            return;
        }
        this.renameFor = null;
        this.formError = '';
        try {
            this.data = await api.getManagedExercises();
        } catch (err) {
            // Keep the old list; the rename itself succeeded
        }
        this.notice = {
            type: 'success',
            text: res.merge
                ? `Combined "${res.from}" into "${res.to}".`
                : `Renamed "${res.from}" to "${res.to}".`
        };
        this.renderList();
    },

    showConfirm(title, body, confirmText, onConfirm) {
        this.dismissModal();
        const overlay = document.createElement('div');
        overlay.className = 'modal-overlay';
        overlay.id = 'manage-modal';
        overlay.innerHTML = `
            <div class="modal" role="dialog" aria-modal="true" aria-labelledby="manage-modal-title">
                <div class="modal-title" id="manage-modal-title">${this.escapeHtml(title)}</div>
                <div class="modal-body">${this.escapeHtml(body)}</div>
                <div class="modal-actions">
                    <button class="btn btn-secondary" id="manage-modal-cancel">Cancel</button>
                    <button class="btn btn-primary" id="manage-modal-confirm">${this.escapeHtml(confirmText)}</button>
                </div>
            </div>
        `;
        document.body.appendChild(overlay);
        document.getElementById('manage-modal-cancel').addEventListener('click', () => this.dismissModal());
        document.getElementById('manage-modal-confirm').addEventListener('click', () => onConfirm());
    },

    dismissModal() {
        const existing = document.getElementById('manage-modal');
        if (existing) existing.remove();
    },

    formatDate(isoStr) {
        if (!isoStr) return '';
        const date = new Date(isoStr);
        if (isNaN(date.getTime())) return isoStr;
        return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
    },

    escapeHtml(str) {
        if (str === null || str === undefined) return '';
        const div = document.createElement('div');
        div.textContent = String(str);
        return div.innerHTML;
    },

    escapeAttr(str) {
        if (str === null || str === undefined) return '';
        return String(str).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/'/g, '&#39;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }
};
