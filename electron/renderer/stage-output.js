// TRINITY Stage-Output — zeigt auf Bildschirm 2 an, was per Sprachbefehl
// ("zeig mir ... auf Bildschirm 2") oder Datei-Drop ausgewaehlt wurde.
// Reine Ausgabeflaeche, kein Chrome/Eingabefeld, kein Timeout (Inhalt
// bleibt stehen bis zum naechsten Befehl, siehe Spec §8).

const emptyEl = document.getElementById('empty');
const mediaWrap = document.getElementById('media-wrap');

function clearStage() {
  mediaWrap.style.display = 'none';
  mediaWrap.innerHTML = '';
  emptyEl.style.display = 'flex';
}

function toFileUrl(src) {
  if (src.startsWith('file://') || src.startsWith('http')) return src;
  return `file:///${src.replace(/\\/g, '/')}`;
}

function showContent(data) {
  emptyEl.style.display = 'none';
  mediaWrap.style.display = 'flex';
  mediaWrap.innerHTML = '';

  if (data.kind === 'image' || data.kind === 'file') {
    const img = document.createElement('img');
    img.src = toFileUrl(data.src || '');
    img.onerror = () => {
      mediaWrap.innerHTML = '';
      const note = document.createElement('div');
      note.id = 'note-wrap';
      note.textContent = `Konnte "${data.src}" nicht laden.`;
      mediaWrap.appendChild(note);
    };
    mediaWrap.appendChild(img);
  } else if (data.kind === 'url') {
    // Bewusste Voice-/Text-gesteuerte Browser-Anzeige: der Nutzer selbst
    // sagt "zeig mir X auf Bildschirm 2" — kein externer/injizierter Inhalt.
    const webview = document.createElement('webview');
    webview.setAttribute('src', data.src || 'about:blank');
    mediaWrap.appendChild(webview);
  } else if (data.kind === 'note') {
    const wrap = document.createElement('div');
    wrap.id = 'note-wrap';
    wrap.textContent = data.noteContent || `(Notiz "${data.src}" konnte nicht geladen werden)`;
    mediaWrap.appendChild(wrap);
  }
}

window.trinityStageAPI.onCommand((data) => {
  if (data.action === 'clear') {
    clearStage();
  } else if (data.action === 'show') {
    showContent(data);
  }
});
