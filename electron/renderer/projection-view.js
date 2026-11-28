// Builder Projection System (2026-10-29, Nutzer-Auftrag) — die Viewer der Bühne im Display.
//
// Jede Projektion (WS-Typ `projection`, backend/services/projection_service.py) bekommt einen eigenen Viewer:
// image, screenshot, model_3d, sketch, chart, map, code_graph, markdown, video (+ webpage für den älteren
// `stage`-Typ). Der alte Inhalt blendet in 200 ms aus, danach der neue in 400 ms ein.
//
// Sicherheit:
// - Bibliotheken nur bei Bedarf, mitgeliefert unter vendor/ (2026-11-11, Eigenbau vor Fremddienst 5.6: das Display
//   lädt nichts mehr von cdnjs/jsDelivr). Jede Datei mit Integritäts-Hash (SRI) des Originals vom CDN — stimmt der
//   Hash nicht, führt der Browser die Datei nicht aus; electron/test/trinity-display.test.js prüft die Hashes.
// - Markdown und SVG gehen nur durch DOMPurify ins DOM (RETURN_DOM_FRAGMENT), nie über innerHTML. Ohne DOMPurify
//   (Datei fehlt) zeigt das Display Markdown als reinen Text und SVG als <img> (dort laufen keine Skripte).
// - Vega läuft mit dem Ausdrucks-Interpreter (ast + expressionInterpreter) — kein eval, die CSP bleibt ohne
//   'unsafe-eval'. Links in Markdown navigieren nie (das Display-Fenster bliebe sonst auf der fremden Seite).
(() => {
  const LIBS = {
    three: [
      { src: "vendor/three-r128/three.min.js",
        integrity: "sha384-CI3ELBVUz9XQO+97x6nwMDPosPR5XvsxW2ua7N1Xeygeh1IxtgqtCkGfQY9WWdHu" },
      { src: "vendor/three-r128/GLTFLoader.js",
        integrity: "sha384-fljlqkjWlmSFjkESkQvm77heIZpoWmXEOzlCA7kOpGUH+95Zk0yGfQieWM2q136E" },
      { src: "vendor/three-r128/OrbitControls.js",
        integrity: "sha384-wagZhIFgY4hD+7awjQjR4e2E294y6J2HSnd8eTNc15ZubTeQeVRZwhQJ+W6hnBsf" },
    ],
    vega: [
      { src: "vendor/vega-5.30.0/vega.min.js",
        integrity: "sha384-em7CHpJd+SsMugVFf6TY7AKQcLWMcbPhD84hmNK8o6WFDkK+2uHSUQRVQV1/w827" },
      { src: "vendor/vega-interpreter-1.0.5/vega-interpreter.min.js",
        integrity: "sha384-9LanOUB60Mnbvh+fwRI/G5STHUPkO7uZitLePc1jEQdjQWSQy34Oc+TzpdvXTIh2" },
      { src: "vendor/vega-lite-5.21.0/vega-lite.min.js",
        integrity: "sha384-GhkD6ks9/zgY1m5EFOUZWz/vMVMUFF/92DL61RZc+B42J8osL+jNufKv68bNHHZ2" },
      { src: "vendor/vega-embed-6.26.0/vega-embed.min.js",
        integrity: "sha384-TqXb8su49m5OnEpKGO8m+VrgHesrUxyP22HgpXi4hnh1Hm43dXroiSYemNf5D8lv" },
    ],
    leaflet: [
      { css: "vendor/leaflet-1.9.4/leaflet.min.css",
        integrity: "sha384-c6Rcwz4e4CITMbu/NBmnNS8yN2sC3cUElMEMfP3vqqKFp7GOYaaBBCqmaWBjmkjb" },
      { src: "vendor/leaflet-1.9.4/leaflet.min.js",
        integrity: "sha384-NElt3Op+9NBMCYaef5HxeJmU4Xeard/Lku8ek6hoPTvYkQPh3zLIrJP7KiRocsxO" },
    ],
    purify: [
      { src: "vendor/dompurify-3.1.6/purify.min.js",
        integrity: "sha384-+VfUPEb0PdtChMwmBcBmykRMDd+v6D/oFmB3rZM/puCMDYcIvF968OimRh4KQY9a" },
    ],
    markdown: [
      { src: "vendor/dompurify-3.1.6/purify.min.js",
        integrity: "sha384-+VfUPEb0PdtChMwmBcBmykRMDd+v6D/oFmB3rZM/puCMDYcIvF968OimRh4KQY9a" },
      { src: "vendor/marked-12.0.2/marked.min.js",
        integrity: "sha384-/TQbtLCAerC3jgaim+N78RZSDYV7ryeoBCVqTuzRrFec2akfBkHS7ACQ3PQhvMVi" },
      { src: "vendor/highlight.js-11.9.0/highlight.min.js",
        integrity: "sha384-F/bZzf7p3Joyp5psL90p/p89AZJsndkSoGwRpXcZhleCWhd8SnRuoYo4d0yirjJp" },
      { css: "vendor/highlight.js-11.9.0/atom-one-dark.min.css",
        integrity: "sha384-oaMLBGEzBOJx3UHwac0cVndtX5fxGQIfnAeFZ35RTgqPcYlbprH9o9PUV/F8Le07" },
    ],
  };

  const TYPE_LABEL = {
    image: "Bild", screenshot: "Screenshot", model_3d: "3D-Modell", sketch: "Skizze", chart: "Statistik",
    map: "Karte", code_graph: "Code-Graph", markdown: "Dokument", video: "Video", webpage: "Webseite",
  };
  const TYPE_ICON = {
    image: "▣", screenshot: "⧉", model_3d: "◈", sketch: "✎", chart: "▥", map: "⌖", code_graph: "⋔",
    markdown: "¶", video: "▶", webpage: "⧉",
  };
  const SAFE_IMAGE_RE = /^data:image\/(png|jpeg|webp|gif|svg\+xml);base64,[A-Za-z0-9+/=]+$/;
  // Erlaubte Adressen in Markdown/SVG (DOMPurify): nur http(s) und Sprungmarken, Bilder zusätzlich als data:.
  // Relative Adressen fliegen raus — „//server/share/x.png“ würde in dieser file://-Seite zum UNC-Pfad, und Windows
  // schickte beim Laden die Anmeldung (NTLM) an den Server (Sicherheitsprüfung 2026-10-29).
  const SAFE_URI_RE = /^(?:https?:|#)/i;
  const SKETCHFAB_RE = /^https:\/\/sketchfab\.com\/models\/[0-9a-f]{32}\/embed(\?[\w=&.%-]*)?$/;
  // Marketplace Schritt 3c: keine Popups, keine Navigation des Displays, kein Download aus dem iframe
  const FRAME_SANDBOX = "allow-scripts allow-same-origin allow-forms";
  const TILE_HOSTS = {
    "https://tile.openstreetmap.org/": "© OpenStreetMap-Mitwirkende",
    "https://tiles.stadiamaps.com/": "© Stadia Maps © OpenMapTiles © OpenStreetMap-Mitwirkende",
  };
  const CHART_CONFIG = {
    background: "#1C1E2B",
    view: { stroke: "transparent" },
    font: "Inter, Segoe UI, sans-serif", // Titanium Copper (2026-11-09), Nocturne/Inter (2026-11-16)
    axis: {
      labelColor: "#A3A7BA", titleColor: "#A3A7BA", gridColor: "rgba(233,233,237,0.08)",
      domainColor: "rgba(233,233,237,0.25)", tickColor: "rgba(233,233,237,0.25)",
      labelFontSize: 14, titleFontSize: 14, titleFontWeight: 500,
    },
    legend: { labelColor: "#A3A7BA", titleColor: "#A3A7BA", labelFontSize: 13 },
    title: { color: "#E9E9ED", font: "Inter, Segoe UI, sans-serif", fontWeight: 500 },
    mark: { color: "#9184D9" },
    bar: { color: "#9184D9", cornerRadiusEnd: 3 },
    line: { color: "#9184D9", strokeWidth: 2 },
    point: { color: "#E9E9ED", filled: true },
    arc: { stroke: "#1C1E2B" },
    // Akzent zuerst, dann Grau- und Text-Stufen (PDF: Akzent nur für das Wichtigste; Nocturne 2026-11-16)
    range: { category: ["#9184D9", "#E9E9ED", "#A3A7BA", "#A79DE1", "#6E7287", "#8A8EA3", "#423A6A", "#D98A7A"] },
  };

  // ------------------------------------------------------------------
  // Bibliotheken laden (einmal je Datei, mit SRI)
  // ------------------------------------------------------------------
  const loaded = new Map();

  function loadEntry(entry) {
    const key = entry.src || entry.css;
    if (loaded.has(key)) return loaded.get(key);
    const promise = new Promise((resolve, reject) => {
      const node = document.createElement(entry.css ? "link" : "script");
      if (entry.css) {
        node.rel = "stylesheet";
        node.href = entry.css;
      } else {
        node.src = entry.src;
        node.async = false;
      }
      node.integrity = entry.integrity;
      node.onload = () => resolve();
      node.onerror = () => {
        loaded.delete(key);
        reject(new Error(`Bibliothek nicht geladen (Datei fehlt oder Hash falsch): ${key.split("/").pop()}`));
      };
      document.head.appendChild(node);
    });
    loaded.set(key, promise);
    return promise;
  }

  async function loadLib(name) {
    for (const entry of LIBS[name]) await loadEntry(entry);
  }

  // ------------------------------------------------------------------
  // Hilfen
  // ------------------------------------------------------------------
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function svgEl(tag, attrs) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, String(value));
    return node;
  }

  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  function base64ToBuffer(b64) {
    const binary = atob(String(b64 || ""));
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
    return bytes.buffer;
  }

  function utf8ToBase64(text) {
    const bytes = new TextEncoder().encode(String(text || ""));
    let binary = "";
    for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    return btoa(binary);
  }

  // Zoom (Mausrad, 0.5×–8×) und Verschieben (Ziehen) für Bild, Screenshot und Code-Graph; Doppelklick setzt zurück.
  function attachPanZoom(wrap, target) {
    const view = { scale: 1, x: 0, y: 0 };
    let drag = null;
    const apply = () => {
      target.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.scale})`;
    };
    wrap.addEventListener("wheel", (event) => {
      event.preventDefault();
      const rect = wrap.getBoundingClientRect();
      const cx = event.clientX - rect.left - rect.width / 2;
      const cy = event.clientY - rect.top - rect.height / 2;
      const next = Math.min(8, Math.max(0.5, view.scale * Math.exp(-event.deltaY * 0.0015)));
      const k = next / view.scale;
      view.x = cx - (cx - view.x) * k;
      view.y = cy - (cy - view.y) * k;
      view.scale = next;
      apply();
    }, { passive: false });
    wrap.addEventListener("pointerdown", (event) => {
      drag = { x: event.clientX, y: event.clientY };
      wrap.setPointerCapture(event.pointerId);
      wrap.classList.add("dragging");
    });
    wrap.addEventListener("pointermove", (event) => {
      if (!drag) return;
      view.x += event.clientX - drag.x;
      view.y += event.clientY - drag.y;
      drag = { x: event.clientX, y: event.clientY };
      apply();
    });
    const stop = () => {
      drag = null;
      wrap.classList.remove("dragging");
    };
    wrap.addEventListener("pointerup", stop);
    wrap.addEventListener("pointercancel", stop);
    wrap.addEventListener("dblclick", () => {
      view.scale = 1;
      view.x = 0;
      view.y = 0;
      apply();
    });
  }

  // ------------------------------------------------------------------
  // Viewer — jeder bekommt den leeren Körper und liefert optional { dispose }
  // ------------------------------------------------------------------
  function imageViewer(body, src) {
    // nur Data-URLs: das Backend liest jede Datei selbst (nie ein file:/UNC-Pfad im Renderer)
    if (!SAFE_IMAGE_RE.test(String(src || ""))) {
      throw new Error("Bildquelle ungültig");
    }
    const wrap = el("div", "pz-wrap");
    const img = el("img", "pz-target");
    img.draggable = false;
    img.alt = "";
    img.src = src;
    wrap.appendChild(img);
    body.appendChild(wrap);
    attachPanZoom(wrap, img);
  }

  const VIEWERS = {
    image(body, data) {
      imageViewer(body, data);
    },

    screenshot(body, data) {
      body.classList.add("with-url");
      body.appendChild(el("div", "proj-url", (data && data.url) || ""));
      const frame = el("div", "proj-fill");
      body.appendChild(frame);
      imageViewer(frame, data && data.image);
    },

    webpage(body, data) {
      const url = String((data && data.url) || "");
      // Marketplace Schritt 3c: nur https (display.html frame-src https:), fremde Seiten in der iframe-Sandbox
      if (!/^https:\/\//i.test(url)) throw new Error("Adresse ungültig (nur https)");
      body.classList.add("with-url");
      body.appendChild(el("div", "proj-url", url));
      const frame = document.createElement("iframe");
      frame.className = "proj-frame";
      frame.sandbox = FRAME_SANDBOX;
      frame.referrerPolicy = "no-referrer";
      frame.src = url;
      body.appendChild(frame);
    },

    async model_3d(body, data) {
      if (data && data.embed_url) {
        if (!SKETCHFAB_RE.test(data.embed_url)) throw new Error("Einbettung nicht erlaubt");
        const frame = document.createElement("iframe");
        frame.className = "proj-frame proj-embed";
        frame.sandbox = FRAME_SANDBOX;
        frame.referrerPolicy = "no-referrer";
        frame.src = data.embed_url;
        frame.allow = "autoplay; fullscreen; xr-spatial-tracking";
        frame.referrerPolicy = "no-referrer";
        body.appendChild(frame);
        return null;
      }
      await loadLib("three");
      const THREE = window.THREE;
      const host = el("div", "proj-3d");
      body.appendChild(host);
      const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.outputEncoding = THREE.sRGBEncoding;
      renderer.shadowMap.enabled = true;
      renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      host.appendChild(renderer.domElement);
      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(45, 1, 0.01, 1000);
      scene.add(new THREE.AmbientLight(0xe9e9ed, 0.55));
      scene.add(new THREE.HemisphereLight(0xffffff, 0x161826, 0.35));
      const sun = new THREE.DirectionalLight(0xffffff, 1.1);
      sun.position.set(3, 6, 4);
      sun.castShadow = true;
      sun.shadow.mapSize.set(2048, 2048);
      Object.assign(sun.shadow.camera, { left: -4, right: 4, top: 4, bottom: -4, near: 0.5, far: 20 });
      scene.add(sun);
      const ground = new THREE.Mesh(new THREE.PlaneGeometry(30, 30), new THREE.ShadowMaterial({ opacity: 0.35 }));
      ground.rotation.x = -Math.PI / 2;
      ground.receiveShadow = true;
      scene.add(ground);

      const gltf = await new Promise((resolve, reject) => {
        new THREE.GLTFLoader().parse(base64ToBuffer(data && data.data), "", resolve, reject);
      });
      const model = gltf.scene || (gltf.scenes && gltf.scenes[0]);
      if (!model) throw new Error("Modell ist leer");
      model.traverse((node) => {
        if (node.isMesh) {
          node.castShadow = true;
          node.receiveShadow = true;
        }
      });
      // zentrieren und auf ~2 Einheiten skalieren, auf den Boden stellen
      let box = new THREE.Box3().setFromObject(model);
      const size = box.getSize(new THREE.Vector3());
      const maxDim = Math.max(size.x, size.y, size.z) || 1;
      model.scale.setScalar(2 / maxDim);
      box = new THREE.Box3().setFromObject(model);
      const center = box.getCenter(new THREE.Vector3());
      model.position.sub(center);
      box = new THREE.Box3().setFromObject(model);
      model.position.y -= box.min.y;
      scene.add(model);
      const fitted = new THREE.Box3().setFromObject(model);
      const height = fitted.getSize(new THREE.Vector3()).y;
      // Abstand aus der Hüllkugel, damit das ganze Modell ins Bild passt (Live-Test: der Würfel war abgeschnitten)
      const radius = fitted.getBoundingSphere(new THREE.Sphere()).radius || 1;
      const distance = (radius / Math.sin((camera.fov * Math.PI) / 360)) * 1.15;
      const target = new THREE.Vector3(0, height / 2, 0);
      camera.position.copy(target).add(new THREE.Vector3(1, 0.55, 1.2).normalize().multiplyScalar(distance));
      camera.far = distance * 20;

      const controls = new THREE.OrbitControls(camera, renderer.domElement);
      controls.target.copy(target);
      controls.enableDamping = true;
      controls.autoRotateSpeed = 1.2;
      let lastInteraction = performance.now();
      controls.addEventListener("start", () => { lastInteraction = performance.now(); });
      controls.addEventListener("end", () => { lastInteraction = performance.now(); });
      controls.update();

      const resize = () => {
        const w = host.clientWidth || 1;
        const h = host.clientHeight || 1;
        renderer.setSize(w, h, false);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
      };
      const observer = new ResizeObserver(resize);
      observer.observe(host);
      resize();
      let frame = 0;
      const tick = () => {
        // Auto-Rotation, wenn länger als 3 s niemand dreht oder zoomt
        controls.autoRotate = performance.now() - lastInteraction > 3000;
        controls.update();
        renderer.render(scene, camera);
        frame = requestAnimationFrame(tick);
      };
      tick();
      return {
        dispose() {
          cancelAnimationFrame(frame);
          observer.disconnect();
          controls.dispose();
          scene.traverse((node) => {
            if (node.geometry) node.geometry.dispose();
            const materials = Array.isArray(node.material) ? node.material : node.material ? [node.material] : [];
            for (const material of materials) {
              for (const value of Object.values(material)) if (value && value.isTexture) value.dispose();
              material.dispose();
            }
          });
          renderer.dispose();
        },
      };
    },

    async sketch(body, svgText) {
      const wrap = el("div", "pz-wrap proj-sketch");
      body.appendChild(wrap);
      try {
        await loadLib("purify");
        const fragment = window.DOMPurify.sanitize(String(svgText || ""), {
          USE_PROFILES: { svg: true, svgFilters: true }, RETURN_DOM_FRAGMENT: true, ALLOWED_URI_REGEXP: SAFE_URI_RE,
        });
        const svg = fragment.querySelector("svg");
        if (!svg) throw new Error("kein SVG");
        svg.setAttribute("width", "100%");
        svg.setAttribute("height", "100%");
        svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
        svg.classList.add("pz-target");
        wrap.appendChild(svg);
      } catch (_err) {
        // ohne DOMPurify: als Bild — dort führt der Browser nichts aus, interaktiv ist es dann nicht
        const img = el("img", "pz-target");
        img.src = `data:image/svg+xml;base64,${utf8ToBase64(svgText)}`;
        wrap.appendChild(img);
      }
      attachPanZoom(wrap, wrap.lastElementChild);
    },

    async chart(body, spec, msg) {
      await loadLib("vega");
      // vega-embed setzt auf sein Ziel display:inline-block — direkt im absolut gesetzten Rahmen war es 0 px breit
      // (Live-Test 2026-10-29: leeres Diagramm), deshalb ein eigenes inneres Ziel mit voller Größe
      const frame = el("div", "proj-chart");
      const chart = el("div", "proj-chart-target");
      frame.appendChild(chart);
      body.appendChild(frame);
      const copy = JSON.parse(JSON.stringify(spec || {}));
      if (msg && msg.title) delete copy.title;
      copy.width = "container";
      copy.height = "container";
      copy.autosize = { type: "fit", contains: "padding" };
      const result = await window.vegaEmbed(chart, copy, {
        actions: false, renderer: "svg", ast: true, expr: window.vega.expressionInterpreter,
        config: CHART_CONFIG, tooltip: { theme: "dark" },
      });
      return { dispose: () => result.finalize() };
    },

    async map(body, data) {
      const lat = Number(data && data.lat);
      const lon = Number(data && data.lon);
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) throw new Error("Koordinaten fehlen");
      const tiles = (data && data.tiles) || {};
      const host = Object.keys(TILE_HOSTS).find((prefix) => String(tiles.url || "").startsWith(prefix));
      if (!host) throw new Error("Kartenquelle nicht erlaubt");
      await loadLib("leaflet");
      const L = window.L;
      const mapDiv = el("div", "proj-map");
      if (tiles.dark_filter) mapDiv.classList.add("dark-tiles");
      body.appendChild(mapDiv);
      const zoom = Math.max(1, Math.min(18, Number(data.zoom) || 11));
      const map = L.map(mapDiv, { zoomControl: true, attributionControl: true }).setView([lat, lon], Math.min(zoom, 4));
      // Zuordnung fest im Code (Leaflet setzt Attributionen als HTML) — nie Text vom Backend
      L.tileLayer(tiles.url, { maxZoom: 19, attribution: TILE_HOSTS[host] }).addTo(map);
      const marker = L.circleMarker([lat, lon], {
        radius: 9, color: "#9184D9", weight: 2, fillColor: "#9184D9", fillOpacity: 0.55,
      }).addTo(map);
      if (data.label) {
        marker.bindTooltip(el("span", null, data.label), { permanent: true, direction: "top", offset: [0, -10],
          className: "proj-map-label" });
      }
      const observer = new ResizeObserver(() => map.invalidateSize());
      observer.observe(mapDiv);
      setTimeout(() => {
        map.invalidateSize();
        map.flyTo([lat, lon], zoom, { duration: 1.4 });   // Auto-Zoom auf den Marker
      }, 450);
      return {
        dispose() {
          observer.disconnect();
          map.remove();
        },
      };
    },

    code_graph(body, data) {
      const nodes = ((data && data.nodes) || []).slice(0, 60);
      const ids = new Set(nodes.map((n) => n.id));
      const edges = ((data && data.edges) || []).filter((e) => ids.has(e.from) && ids.has(e.to));
      if (!nodes.length) throw new Error("Graph ist leer");
      // Ebenen: längster Weg von den Quellen (Kanten rückwärts in Zyklen werden ignoriert)
      const layer = new Map(nodes.map((n) => [n.id, 0]));
      for (let pass = 0; pass < nodes.length; pass += 1) {
        let changed = false;
        for (const edge of edges) {
          const next = layer.get(edge.from) + 1;
          if (next > layer.get(edge.to) && next < nodes.length) {
            layer.set(edge.to, next);
            changed = true;
          }
        }
        if (!changed) break;
      }
      const columns = [];
      for (const node of nodes) {
        const col = layer.get(node.id);
        (columns[col] = columns[col] || []).push(node);
      }
      const nodeW = (node) => Math.min(260, Math.max(90, String(node.label || node.id).length * 8.5 + 28));
      const colW = 300;
      const rowH = 56;
      const rows = Math.max(...columns.map((c) => (c ? c.length : 0)));
      const width = Math.max(1, columns.length) * colW;
      const height = Math.max(1, rows) * rowH + 40;
      const pos = new Map();
      columns.forEach((column, ci) => {
        (column || []).forEach((node, ri) => {
          const offset = (rows - column.length) * rowH / 2;
          pos.set(node.id, { x: ci * colW + 20, y: 20 + offset + ri * rowH, w: nodeW(node) });
        });
      });
      const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, width: "100%", height: "100%",
        preserveAspectRatio: "xMidYMid meet", class: "pz-target proj-graph" });
      const defs = svgEl("defs");
      const marker = svgEl("marker", { id: "proj-arrow", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7,
        markerHeight: 7, orient: "auto-start-reverse" });
      marker.appendChild(svgEl("path", { d: "M0,0 L10,5 L0,10 z", fill: "#9184D9" }));
      defs.appendChild(marker);
      svg.appendChild(defs);
      for (const edge of edges) {
        const a = pos.get(edge.from);
        const b = pos.get(edge.to);
        const x1 = a.x + a.w;
        const y1 = a.y + 18;
        const x2 = b.x;
        const y2 = b.y + 18;
        const bend = Math.max(40, Math.abs(x2 - x1) / 2);
        svg.appendChild(svgEl("path", { d: `M${x1},${y1} C${x1 + bend},${y1} ${x2 - bend},${y2} ${x2},${y2}`,
          fill: "none", stroke: "rgba(145,132,217,0.55)", "stroke-width": 1.4, "marker-end": "url(#proj-arrow)" }));
      }
      for (const node of nodes) {
        const p = pos.get(node.id);
        const group = svgEl("g", { class: node.focus ? "graph-node focus" : "graph-node" });
        group.appendChild(svgEl("rect", { x: p.x, y: p.y, width: p.w, height: 36, rx: 8 }));
        const label = svgEl("text", { x: p.x + p.w / 2, y: p.y + 23, "text-anchor": "middle" });
        label.textContent = String(node.label || node.id);
        group.appendChild(label);
        const title = svgEl("title");
        title.textContent = String(node.id);
        group.appendChild(title);
        svg.appendChild(group);
      }
      const wrap = el("div", "pz-wrap");
      wrap.appendChild(svg);
      body.appendChild(wrap);
      attachPanZoom(wrap, svg);
    },

    async markdown(body, text) {
      const article = el("article", "proj-md");
      body.appendChild(article);
      try {
        await loadLib("markdown");
        const html = window.marked.parse(String(text || ""), { gfm: true, breaks: false });
        const fragment = window.DOMPurify.sanitize(html, {
          RETURN_DOM_FRAGMENT: true, FORBID_TAGS: ["style", "form", "input", "button", "iframe"],
          FORBID_ATTR: ["style"], ALLOWED_URI_REGEXP: SAFE_URI_RE,
        });
        article.appendChild(fragment);
        for (const block of article.querySelectorAll("pre code")) window.hljs.highlightElement(block);
      } catch (_err) {
        article.textContent = "";
        article.appendChild(el("pre", "proj-md-plain", text));
      }
      // Links nie im Display-Fenster öffnen
      article.addEventListener("click", (event) => {
        if (event.target.closest && event.target.closest("a")) event.preventDefault();
      });
    },

    video(body, data) {
      const src = String((data && data.src) || "");
      // lokale Videos nur mit Laufwerksbuchstabe (file:///C:/…) — nie ein Netzwerkpfad (file:////server/…)
      if (!/^https:\/\/\S+\.(mp4|webm)(\?\S*)?$/i.test(src) && !/^file:\/\/\/[A-Za-z]:\/[^?#]+\.(mp4|webm)$/i.test(src)) {
        throw new Error("Videoquelle ungültig");
      }
      const video = document.createElement("video");
      video.className = "proj-video";
      video.controls = true;
      video.autoplay = true;
      video.playsInline = true;
      video.src = src;
      body.appendChild(video);
      return { dispose: () => { video.pause(); video.removeAttribute("src"); video.load(); } };
    },
  };

  // ------------------------------------------------------------------
  // Bühne: Überblendung, Kopfzeile, Fehleranzeige, Leerlauf
  // ------------------------------------------------------------------
  // queueList/queueNext/queueCount sind optional: der Workspace im HUD (workspace-view.js, Anhang E.6) hat keine
  // Warteschlange. idleText ersetzt dort „Kein Inhalt.“ je Modul.
  function create({ stage, queueList, queueNext, queueCount, send, idleText }) {
    let current = null;      // { el, dispose, id }
    let token = 0;

    function showIdle(text) {
      stage.textContent = "";
      stage.appendChild(el("div", "stage-empty", text || idleText || "Kein Inhalt."));
    }

    async function fadeOutCurrent() {
      const old = current;
      current = null;
      if (!old) {
        const idle = stage.querySelector(".stage-empty");
        if (idle) idle.remove();
        return;
      }
      old.el.classList.remove("visible");
      old.el.classList.add("leaving");
      await sleep(200);
      try {
        if (old.dispose) old.dispose();
      } catch (_err) {
        // Aufräumen darf den nächsten Inhalt nie blockieren
      }
      old.el.remove();
    }

    async function show(msg) {
      const mine = ++token;
      await fadeOutCurrent();
      if (mine !== token) return;   // inzwischen kam schon die nächste Projektion
      const type = msg.content_type;
      const view = el("section", "proj-view");
      view.dataset.type = type;
      const head = el("header", "proj-head");
      head.appendChild(el("span", "proj-kind", `${TYPE_ICON[type] || "•"} ${TYPE_LABEL[type] || type}`));
      if (msg.title) head.appendChild(el("h2", "proj-title", msg.title));
      if (msg.caption) head.appendChild(el("div", "proj-caption", msg.caption));
      const body = el("div", "proj-body");
      view.appendChild(head);
      view.appendChild(body);
      stage.appendChild(view);
      current = { el: view, dispose: null, id: msg.projection_id };
      requestAnimationFrame(() => requestAnimationFrame(() => view.classList.add("visible")));
      const viewer = VIEWERS[type];
      try {
        if (!viewer) throw new Error(`Typ „${type}“ wird nicht unterstützt`);
        const handle = await viewer(body, msg.data, msg);
        if (mine !== token || !current || current.el !== view) {
          if (handle && handle.dispose) handle.dispose();
          return;
        }
        current.dispose = handle && handle.dispose ? handle.dispose : null;
      } catch (err) {
        body.textContent = "";
        body.appendChild(el("div", "proj-error", `Konnte nicht angezeigt werden: ${(err && err.message) || err}`));
      }
    }

    async function clear(text) {
      token += 1;
      await fadeOutCurrent();
      showIdle(text);
    }

    function renderQueue(state) {
      if (!queueList) return;
      const items = (state && state.items) || [];
      queueList.textContent = "";
      for (const item of items) {
        const row = el("div", "q-item");
        row.setAttribute("role", "button");
        row.tabIndex = 0;
        row.appendChild(el("span", "q-icon", TYPE_ICON[item.content_type] || "•"));
        const text = el("span", "q-text");
        text.appendChild(el("span", "q-title", item.title || TYPE_LABEL[item.content_type] || item.content_type));
        text.appendChild(el("span", "q-type", TYPE_LABEL[item.content_type] || item.content_type));
        row.appendChild(text);
        const remove = el("button", "q-remove", "✕");
        remove.title = "Aus der Warteschlange entfernen";
        remove.addEventListener("click", (event) => {
          event.stopPropagation();
          send({ type: "projection_remove", projection_id: item.projection_id });
        });
        row.appendChild(remove);
        row.addEventListener("click", () => send({ type: "projection_show", projection_id: item.projection_id }));
        queueList.appendChild(row);
      }
      if (!items.length) queueList.appendChild(el("div", "q-empty", "Nichts in der Warteschlange."));
      if (queueNext) queueNext.disabled = !items.length;
      if (queueCount) queueCount.textContent = items.length ? String(items.length) : "";
    }

    if (queueNext) queueNext.addEventListener("click", () => send({ type: "projection_next" }));
    showIdle();
    return { show, clear, renderQueue, currentId: () => (current ? current.id : null) };
  }

  window.TrinityProjection = { create, TYPE_LABEL, TYPE_ICON, LIBS };
})();
