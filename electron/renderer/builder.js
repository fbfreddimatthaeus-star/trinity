// TRINITY Builder — Renderer (TrinityOS Phase D)
// Zeigt Quick-Access-Leiste (editierbar), Routing-Regeln, Obsidian-Vault-
// Status und die aktuelle Stimmdatei (nur Anzeige + Anleitung, kein
// Datei-Browser — bewusst so laut Phasenvorgabe).

const listEl = document.getElementById('quick-access-list');
const inputEl = document.getElementById('quick-access-input');
const addBtn = document.getElementById('quick-access-add-btn');
const statusEl = document.getElementById('quick-access-status');
const routingEl = document.getElementById('routing-info');
const vaultEl = document.getElementById('vault-info');
const voiceEl = document.getElementById('voice-info');

let currentApps = [];

// Haelt das 60s-Auto-Close-Fenster im Main-Prozess am Leben, solange der
// Nutzer tatsaechlich mit dem Fenster interagiert (throttled, kein IPC-Spam).
let lastActivityPing = 0;
function reportActivity() {
  const now = Date.now();
  if (now - lastActivityPing > 4000) {
    lastActivityPing = now;
    window.trinityBuilderAPI.reportActivity();
  }
}
['mousemove', 'mousedown', 'keydown'].forEach((evt) => {
  window.addEventListener(evt, reportActivity);
});

function renderInfoGrid(el, rows) {
  el.innerHTML = '';
  rows.forEach(([key, value]) => {
    const row = document.createElement('div');
    row.className = 'info-row';
    const k = document.createElement('span');
    k.className = 'info-key';
    k.textContent = key;
    const v = document.createElement('span');
    v.className = 'info-value';
    v.textContent = value;
    row.appendChild(k);
    row.appendChild(v);
    el.appendChild(row);
  });
}

function renderQuickAccessList() {
  listEl.innerHTML = '';
  currentApps.forEach((name, idx) => {
    const chip = document.createElement('div');
    chip.className = 'qa-chip';

    const label = document.createElement('span');
    label.textContent = name;

    const removeBtn = document.createElement('span');
    removeBtn.className = 'qa-remove';
    removeBtn.textContent = '×';
    removeBtn.addEventListener('click', () => {
      currentApps.splice(idx, 1);
      saveQuickAccess();
    });

    chip.appendChild(label);
    chip.appendChild(removeBtn);
    listEl.appendChild(chip);
  });
}

async function saveQuickAccess() {
  renderQuickAccessList();
  const result = await window.trinityBuilderAPI.updateQuickAccess(currentApps);
  statusEl.textContent = result.ok
    ? 'Gespeichert — die Shell übernimmt es beim nächsten Start.'
    : `Fehler beim Speichern: ${result.error}`;
  statusEl.classList.toggle('error', !result.ok);
}

addBtn.addEventListener('click', () => {
  const name = inputEl.value.trim();
  if (!name) return;
  currentApps.push(name);
  inputEl.value = '';
  saveQuickAccess();
});

inputEl.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') addBtn.click();
});

window.addEventListener('DOMContentLoaded', async () => {
  const overview = await window.trinityBuilderAPI.getOverview();
  if (!overview.ok) {
    statusEl.textContent = `Konnte settings.json nicht lesen: ${overview.error}`;
    statusEl.classList.add('error');
    return;
  }

  currentApps = overview.quickAccessApps.slice();
  renderQuickAccessList();

  renderInfoGrid(routingEl, [
    ['Lokales Modell (Standard)', overview.routing.localModelDefault || '—'],
    ['Lokales Modell (Fallback)', overview.routing.localModelFallback || '—'],
    ['Coding-Modell', overview.routing.coderModel || '—'],
    ['Lokales LLM aktiv', overview.routing.localEnabled ? 'Ja' : 'Nein'],
    ['Windows-Steuerung aktiv', overview.routing.windowsAgentEnabled ? 'Ja' : 'Nein'],
    ['Shell aktiv', overview.routing.shellEnabled ? 'Ja' : 'Nein'],
  ]);

  renderInfoGrid(vaultEl, [
    ['Vault-Pfad', overview.obsidianVaultPath || '(nicht gesetzt)'],
  ]);

  renderInfoGrid(voiceEl, [
    ['Aktuelle Stimmdatei', overview.voiceFile || '(Standardstimme aktiv)'],
  ]);
});
