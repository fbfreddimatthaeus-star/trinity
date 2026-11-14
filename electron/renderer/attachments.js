(function (root, factory) {
  // Läuft im Browser (window.TrinityAttachments) UND in Node (require) — Prüfung und
  // Umwandlung sind so ohne Browser testbar (electron/test/attachments.test.js).
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityAttachments = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  // 2026-10-27 (Nutzer-Auftrag) — Dateien im Chat. Der Renderer liest die Datei selbst
  // (File.arrayBuffer, kein Node, kein Pfad nötig) und schickt sie als Base64 mit der
  // Nachricht: {type: "text", text, attachments: [{name, size, data}]}. Was Trinity damit
  // macht (lokal lesen, große Dateien über Gemini, Bilder, Audio), entscheidet das Backend,
  // siehe backend/services/attachments.py. Die Grenzen hier spiegeln dessen Standardwerte,
  // damit eine zu große Datei gar nicht erst über die Leitung geht.
  const LIMITS = { maxFileMb: 20, maxTotalMb: 30, maxFiles: 3 };
  const MB = 1024 * 1024;

  function formatSize(bytes) {
    const size = Number(bytes) || 0;
    if (size < 1024) return `${size} B`;
    if (size < MB) return `${Math.round(size / 1024)} KB`;
    return `${(size / MB).toFixed(1).replace(".", ",")} MB`;
  }

  function chipLabel(name, size) {
    return `📎 ${String(name || "Datei")} (${formatSize(size)})`;
  }

  // Welche der neuen Dateien zu den schon angehängten passen — der Rest mit Grund.
  function checkFiles(pending, incoming, limits) {
    const lim = Object.assign({}, LIMITS, limits || {});
    const accepted = [];
    const rejected = [];
    let count = (pending || []).length;
    let total = (pending || []).reduce((sum, file) => sum + (Number(file.size) || 0), 0);
    for (const file of incoming || []) {
      const name = String((file && file.name) || "Datei");
      const size = Number(file && file.size) || 0;
      if (size === 0) {
        rejected.push({ name, reason: "die Datei ist leer." });
      } else if (count >= lim.maxFiles) {
        rejected.push({ name, reason: `höchstens ${lim.maxFiles} Dateien pro Nachricht.` });
      } else if (size > lim.maxFileMb * MB) {
        rejected.push({ name, reason: `zu groß (${formatSize(size)}, höchstens ${lim.maxFileMb} MB).` });
      } else if (total + size > lim.maxTotalMb * MB) {
        rejected.push({ name, reason: `zusammen mit den anderen Dateien zu groß (höchstens ${lim.maxTotalMb} MB).` });
      } else {
        accepted.push(file);
        count += 1;
        total += size;
      }
    }
    return { accepted, rejected };
  }

  // ArrayBuffer -> Base64, stückweise (String.fromCharCode mit Millionen Argumenten sprengt den Stack).
  function toBase64(buffer) {
    const bytes = buffer instanceof Uint8Array ? buffer : new Uint8Array(buffer);
    if (typeof btoa !== "function" && typeof Buffer !== "undefined") {
      return Buffer.from(bytes).toString("base64");
    }
    let binary = "";
    const step = 0x8000;
    for (let i = 0; i < bytes.length; i += step) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + step));
    }
    return btoa(binary);
  }

  function payloadFor(name, size, data) {
    return { name: String(name || "Datei"), size: Number(size) || 0, data: String(data || "") };
  }

  // Nur echte Datei-Drags (aus dem Explorer) — interne Drags im HUD bleiben unberührt.
  function hasFiles(dataTransfer) {
    if (!dataTransfer) return false;
    const types = Array.from(dataTransfer.types || []);
    return types.includes("Files") || Boolean(dataTransfer.files && dataTransfer.files.length);
  }

  return { LIMITS, formatSize, chipLabel, checkFiles, toBase64, payloadFor, hasFiles };
});
