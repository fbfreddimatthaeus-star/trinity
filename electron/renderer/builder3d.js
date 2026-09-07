// TRINITY — Builder-Modus: echter 3D-Node-Graph (Three.js).
//
// Ersetzt die bisherige 2D-DOM/SVG-Darstellung (Phase 4 des Interface-
// Redesigns, siehe app.js-Historie) durch einen echten 3D-Raum, wie in
// TRINITY_Capabilities.docx Vision-Punkt 6 beschrieben ("Strukturen als
// 3D-Graphen im Raum"). Datenquelle bleibt exakt dieselbe: der
// 'graph_state'-Broadcast aus graph_state_service.py — keine erfundenen
// Positionen, nur ein anderes Rendering derselben echten Nodes/Kanten.
//
// Architektur: Three.js wird nur noch als ES-Module ausgeliefert (kein
// UMD-/Global-Build mehr seit ~r150) — dieses Skript importiert daher aus
// 'three'/npm ganz normal per ESM-Syntax. ABER: Electron laedt index.html
// per loadFile() ueber file://, und Chromium blockiert <script type="module">
// samt seinen Imports von file:// mit einem CORS-Fehler (verifiziert:
// "Access to script ... blocked by CORS policy ... file://" beim ersten
// Testlauf) — ein bekanntes Electron/Chromium-Verhalten, kein Bug in
// diesem Code. Umgangen ohne main.js/CSP anzufassen (webSecurity:false
// waere die schlechtere Abkuerzung: schwaecht die <webview>-Isolation, die
// fuer die Projektions-Funktion bewusst hart abgesichert ist): dieses
// Modul wird per esbuild zu einem klassischen Script ohne import/export
// gebuendelt (renderer/builder3d.bundle.js, IIFE) — genau das laedt
// index.html per normalem <script src>, exakt wie app.js selbst.
// Nach jeder Aenderung an diesem File: `npm run build:builder3d` im
// electron/-Ordner, dann Backend/Electron neu starten. Three.js selbst
// kommt aus node_modules/ (npm install three, siehe package.json) — kein
// CDN, Projekt ist bewusst local-first (siehe TRINITY_DISPLAY_SPEC.md).
//
// Oeffentliche API (window.TrinityBuilder3D):
//   init({ onSelect })   — einmalig beim Laden, baut Szene/Renderer/Controls.
//   render(nodes, edges, selectedId) — kompletter Rebuild aus einem frischen
//                           graph_state-Snapshot (kommt alle 12s/60s).
//   setSelected(id)       — leichte Highlight-Aktualisierung ohne Rebuild
//                           (Klick in der Bibliothek/im Graphen selbst).
//   setActive(isActive)   — startet/stoppt die Render-Loop; wird von
//                           switchMode() in app.js aufgerufen, damit die
//                           GPU nicht im Voice-Modus weiterrechnet.
//   resize()              — Canvas/Camera neu vermessen (Aufruf noetig
//                           nachdem der Builder-Modus sichtbar wird, siehe
//                           app.js switchMode() — vorher hat der Container
//                           display:none und Breite/Hoehe 0).

import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { CSS2DRenderer, CSS2DObject } from 'three/examples/jsm/renderers/CSS2DRenderer.js';

// Gleiche Design-Token-Werte wie styles.css (:root) — Three.js-Materialien
// brauchen echte Farbwerte, koennen CSS-Variablen nicht selbst aufloesen.
// Bei einer Token-Aenderung in styles.css bitte hier mitziehen (selten,
// beide Stellen sind als "Design-Token" kommentiert).
const TYPE_COLOR = {
  agent: 0x00d4ff, // --accent-cyan
  service: 0x0088aa, // --color-service
  mcp: 0xff6b35, // --color-warning
  model: 0xaa88ff, // --color-model
  store: 0x00ff88, // --color-ok (SPEICHER faellt layoutmaessig in die MODELLE-Spalte)
  // Memory-Graph (Zieldatei Block 4, GATE) — eigene VAULT-Spalte, siehe
  // layoutNodes(). Akzentfarbe an Ambient Display angelehnt (#9184d9,
  // CLAUDE.md "Ambient Display" — thematisch dieselbe "Erinnerung"-Ecke).
  folder: 0x6b6f9e,
  note: 0x9184d9,
};
const COLOR_CRITICAL = 0xff2244;
const COLOR_IDLE_EDGE = 0x0a3040; // --border-subtle
const COLOR_ACTIVE_EDGE = 0x00d4ff; // --accent-cyan

let scene, camera, renderer, labelRenderer, controls, raycaster, pointer;
let canvasEl, wrapEl, labelsEl;
let onSelectCallback = null;
let active = false;
let rafHandle = null;
const clock = new THREE.Clock();

// id -> { group, mesh, label, node, baseScale }
const nodeRegistry = new Map();
// { curve, line, flowMesh, edge, phase }
let edgeEntries = [];
let selectionRing = null;

let pointerDownPos = null;
const DRAG_CLICK_THRESHOLD_PX = 6;

function init({ onSelect }) {
  onSelectCallback = onSelect || null;

  canvasEl = document.getElementById('builder-3d-canvas');
  labelsEl = document.getElementById('builder-3d-labels');
  wrapEl = document.getElementById('builder-canvas');
  if (!canvasEl || !labelsEl || !wrapEl) {
    console.error('[builder3d] Canvas/Labels-Container fehlt im DOM.');
    return;
  }

  scene = new THREE.Scene();
  scene.background = null; // transparent — das CSS-Gitter im Hintergrund bleibt sichtbar

  camera = new THREE.PerspectiveCamera(45, 1, 0.1, 200);
  camera.position.set(0, 6, 34);

  renderer = new THREE.WebGLRenderer({ canvas: canvasEl, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));

  labelRenderer = new CSS2DRenderer({ element: labelsEl });
  labelsEl.style.position = 'absolute';
  labelsEl.style.inset = '0';
  labelsEl.style.pointerEvents = 'none';
  labelsEl.style.overflow = 'hidden';

  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.minDistance = 10;
  controls.maxDistance = 70;
  controls.target.set(0, -0.5, 0);

  // Dezentes Beleuchtungs-Setup — Materialien bleiben flach/leuchtend
  // (Hologramm-Look), Licht dient nur der 3D-Tiefenwahrnehmung beim Drehen.
  scene.add(new THREE.AmbientLight(0x223344, 1.4));
  const key = new THREE.PointLight(0x8fd3e6, 1.1, 0, 0);
  key.position.set(10, 16, 20);
  scene.add(key);

  // Dezentes Boden-Gitter als raeumliche Referenz (ersetzt das flache
  // CSS-Punktraster der alten 2D-Ansicht durch ein echtes 3D-Pendant).
  const grid = new THREE.GridHelper(48, 24, 0x0a3040, 0x0a3040);
  grid.position.y = -10;
  grid.material.transparent = true;
  grid.material.opacity = 0.35;
  scene.add(grid);

  raycaster = new THREE.Raycaster();
  pointer = new THREE.Vector2();

  canvasEl.addEventListener('pointerdown', onPointerDown);
  canvasEl.addEventListener('pointerup', onPointerUp);
  window.addEventListener('resize', resize);
  new ResizeObserver(resize).observe(wrapEl);

  resize();
}

function onPointerDown(e) {
  pointerDownPos = { x: e.clientX, y: e.clientY };
}

function onPointerUp(e) {
  if (!pointerDownPos) return;
  const dx = e.clientX - pointerDownPos.x;
  const dy = e.clientY - pointerDownPos.y;
  pointerDownPos = null;
  // Nur als Klick werten wenn die Maus sich kaum bewegt hat — sonst war es
  // ein OrbitControls-Drag (Kamera drehen), keine Node-Auswahl.
  if (Math.hypot(dx, dy) > DRAG_CLICK_THRESHOLD_PX) return;

  const rect = canvasEl.getBoundingClientRect();
  pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
  pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(pointer, camera);

  const meshes = [...nodeRegistry.values()].map((r) => r.mesh);
  const hits = raycaster.intersectObjects(meshes, false);
  if (hits.length && onSelectCallback) {
    onSelectCallback(hits[0].object.userData.nodeId);
  }
}

function resize() {
  if (!wrapEl || !renderer) return;
  const w = wrapEl.clientWidth || 1;
  const h = wrapEl.clientHeight || 1;
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  renderer.setSize(w, h, false);
  labelRenderer.setSize(w, h);
}

// --- Layout: gleiche Spalten-Logik wie die alte layoutNodes() (app.js),
// nur in 3D erweitert — die mittlere SERVICES-Spalte faechert zusaetzlich
// in die Tiefe (Z-Achse) auf statt nur in drei X-Unterspalten, damit
// wirklich ein Raum entsteht statt einer nur breiteren Flaeche. -----------
function layoutNodes(nodes) {
  const byBucket = {};
  nodes.forEach((n) => {
    const key = n.bucket === 'SPEICHER' ? 'MODELLE' : n.bucket;
    (byBucket[key] = byBucket[key] || []).push(n);
  });

  const positions = {};
  function placeColumn(list, x, z, yFrom = 7.5, yTo = -8) {
    if (!list.length) return;
    const step = list.length > 1 ? (yTo - yFrom) / (list.length - 1) : 0;
    list.forEach((n, i) => {
      positions[n.id] = {
        x,
        z,
        y: list.length > 1 ? yFrom + step * i : (yFrom + yTo) / 2,
      };
    });
  }

  placeColumn(byBucket.AGENTEN || [], -15, 0);

  const services = byBucket.SERVICES || [];
  const subCols = 3;
  const perCol = Math.ceil(services.length / subCols) || 1;
  const subX = [-6, 2, 10];
  const subZ = [-7, 0, 7]; // echte Tiefenstaffelung statt einer flachen Reihe
  for (let c = 0; c < subCols; c++) {
    placeColumn(services.slice(c * perCol, (c + 1) * perCol), subX[c], subZ[c]);
  }

  placeColumn(byBucket.MODELLE || [], 15, 0);

  // Memory-Graph (Zieldatei Block 4, GATE): eigene radiale Baum-Ansicht
  // statt starrer Spalten — vault_root im Zentrum, Ordner im Kreis darum,
  // Dateien je Ordner nochmal einen Ring weiter außen. Eine Wurzel/Ordner/
  // Dateien-Hierarchie passt schlecht in die AGENTEN/SERVICES/MODELLE-
  // Spaltenlogik, die für unabhängige Services gedacht ist. Läuft nur,
  // wenn wirklich VAULT-Knoten da sind (Builder im Memory-Modus, siehe
  // builder.js) — im Services-Modus ist byBucket.VAULT leer, kein Effekt.
  placeVaultTree(byBucket.VAULT || []);

  function placeVaultTree(list) {
    if (!list.length) return;
    const byId = {};
    list.forEach((n) => { byId[n.id] = n; });
    const root = list.find((n) => n.type !== 'note' && n.type !== 'folder') || list[0];
    const folders = list.filter((n) => n.type === 'folder');
    const notesByFolder = {};
    list.filter((n) => n.type === 'note').forEach((n) => {
      const folderId = (n.connections || []).find((id) => byId[id] && byId[id].type === 'folder');
      const key = folderId || '__root__';
      (notesByFolder[key] = notesByFolder[key] || []).push(n);
    });

    positions[root.id] = { x: 0, y: 0, z: 0 };

    const folderCount = folders.length || 1;
    const folderRadius = 9;
    folders.forEach((folder, i) => {
      const angle = (i / folderCount) * Math.PI * 2;
      const fx = Math.cos(angle) * folderRadius;
      const fz = Math.sin(angle) * folderRadius;
      positions[folder.id] = { x: fx, y: 2, z: fz };

      const notes = notesByFolder[folder.id] || [];
      const noteRadius = folderRadius + 6;
      const spread = 0.6; // Radiant-Fächer um die Ordner-Richtung
      notes.forEach((note, j) => {
        const noteAngle = angle + (notes.length > 1 ? (j / (notes.length - 1) - 0.5) * spread : 0);
        positions[note.id] = {
          x: Math.cos(noteAngle) * noteRadius,
          y: -3 - (j % 4) * 2.2,
          z: Math.sin(noteAngle) * noteRadius,
        };
      });
    });

    // Notizen ohne Ordner (z.B. identity.md, direkt an der Vault-Wurzel)
    // locker über der Wurzel verteilt.
    const rootNotes = notesByFolder.__root__ || [];
    rootNotes.forEach((n, i) => {
      positions[n.id] = { x: (i - (rootNotes.length - 1) / 2) * 3, y: 6, z: 0 };
    });
  }

  return positions;
}

// --- Geometrie pro Node-Typ — bewusst dieselbe Formsprache wie die alte
// 2D-CSS-clip-path-Version (Sechseck/Kreis/Raute/Dreieck/Wuerfel), nur als
// echte 3D-Koerper. -------------------------------------------------------
function geometryForType(type) {
  switch (type) {
    case 'agent':
      return new THREE.CylinderGeometry(1.05, 1.05, 0.9, 6); // Sechseck-Prisma
    case 'service':
      return new THREE.SphereGeometry(0.95, 24, 16);
    case 'mcp':
      return new THREE.OctahedronGeometry(1.05, 0); // Raute
    case 'model':
      return new THREE.ConeGeometry(1.05, 1.7, 3); // Dreieck/Pyramide
    case 'folder':
      return new THREE.BoxGeometry(1.6, 0.35, 1.6); // flache Platte
    case 'note':
      return new THREE.TetrahedronGeometry(0.85, 0); // Notiz-Ecke-Optik
    case 'store':
    default:
      return new THREE.BoxGeometry(1.5, 1.5, 1.5);
  }
}

function disposeScene() {
  nodeRegistry.forEach(({ group, mesh, label }) => {
    mesh.geometry.dispose();
    mesh.material.dispose();
    label.element.remove();
    scene.remove(group);
  });
  nodeRegistry.clear();

  edgeEntries.forEach(({ line, flowMesh }) => {
    line.geometry.dispose();
    line.material.dispose();
    scene.remove(line);
    if (flowMesh) {
      flowMesh.geometry.dispose();
      flowMesh.material.dispose();
      scene.remove(flowMesh);
    }
  });
  edgeEntries = [];

  if (selectionRing) {
    scene.remove(selectionRing);
    selectionRing.geometry.dispose();
    selectionRing.material.dispose();
    selectionRing = null;
  }
}

function buildNode(node, pos) {
  const color = TYPE_COLOR[node.type] || 0xffffff;
  const geometry = geometryForType(node.type);
  const material = new THREE.MeshStandardMaterial({
    color,
    emissive: color,
    emissiveIntensity: 0.35,
    roughness: 0.45,
    metalness: 0.15,
    transparent: true,
    opacity: node.state === 'idle' ? 0.4 : 1,
  });
  const mesh = new THREE.Mesh(geometry, material);
  mesh.userData.nodeId = node.id;

  const group = new THREE.Group();
  group.position.set(pos.x, pos.y, pos.z);
  group.add(mesh);

  const el = document.createElement('div');
  el.className = `node3d-label state-${node.state}`;
  el.innerHTML = `
    <div class="node3d-label-title">${node.label}</div>
    <div class="node3d-label-meta">${node.meta || ''}</div>
  `;
  const label = new CSS2DObject(el);
  label.position.set(0, -1.6, 0);
  group.add(label);

  scene.add(group);
  nodeRegistry.set(node.id, { group, mesh, label, node });
}

function buildEdge(edge, positions) {
  const a = positions[edge.from];
  const b = positions[edge.to];
  if (!a || !b) return;

  const start = new THREE.Vector3(a.x, a.y, a.z);
  const end = new THREE.Vector3(b.x, b.y, b.z);
  const mid = new THREE.Vector3().addVectors(start, end).multiplyScalar(0.5);
  mid.y += 1.6; // leichter Bogen ueber die Nodes hinweg statt gerader Linien durch sie hindurch
  const curve = new THREE.QuadraticBezierCurve3(start, mid, end);

  const isIdle = edge.state === 'idle';
  const isError = edge.state === 'error';
  const color = isError ? COLOR_CRITICAL : isIdle ? COLOR_IDLE_EDGE : COLOR_ACTIVE_EDGE;
  const points = curve.getPoints(24);
  const geometry = new THREE.BufferGeometry().setFromPoints(points);

  let line;
  if (isIdle) {
    const material = new THREE.LineDashedMaterial({ color, dashSize: 0.5, gapSize: 0.4, transparent: true, opacity: 0.55 });
    line = new THREE.Line(geometry, material);
    line.computeLineDistances();
  } else {
    const material = new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.85 });
    line = new THREE.Line(geometry, material);
  }
  scene.add(line);

  let flowMesh = null;
  if (!isIdle) {
    // Kleine leuchtende Kugel wandert die Kante entlang — zeigt "Fluss"
    // an, ersetzt die alte SVG-stroke-dashoffset-Animation. Eigene
    // Zufalls-Phase pro Kante, damit nicht alle synchron pulsieren.
    const flowGeom = new THREE.SphereGeometry(0.16, 10, 8);
    const flowMat = new THREE.MeshBasicMaterial({ color });
    flowMesh = new THREE.Mesh(flowGeom, flowMat);
    scene.add(flowMesh);
  }

  edgeEntries.push({
    curve,
    line,
    flowMesh,
    edge,
    phase: Math.random(),
    speed: isError ? 1.25 : 0.42, // schnellerer Puls bei Fehlerkanten, analog altem animate-error (0.8s vs 2.4s)
  });
}

function render(nodes, edges, selectedId) {
  if (!scene) return; // init() noch nicht gelaufen (sollte nicht vorkommen)
  disposeScene();

  const positions = layoutNodes(nodes);
  nodes.forEach((n) => {
    const pos = positions[n.id];
    if (pos) buildNode(n, pos);
  });
  edges.forEach((e) => buildEdge(e, positions));

  setSelected(selectedId);
}

function setSelected(id) {
  nodeRegistry.forEach((entry, nodeId) => {
    entry.label.element.classList.toggle('selected', nodeId === id);
  });

  if (selectionRing) {
    scene.remove(selectionRing);
    selectionRing.geometry.dispose();
    selectionRing.material.dispose();
    selectionRing = null;
  }
  const entry = id && nodeRegistry.get(id);
  if (!entry) return;

  // Torus liegt per Default schon in der XY-Ebene (zeigt Richtung +Z) — das
  // ist die richtige Ausgangslage fuer einen kamerazugewandten Auswahl-Ring.
  // Ausrichtung wird jeden Frame auf die Kamera nachgefuehrt (siehe animate()),
  // sonst wirkt der Ring aus der Seitenansicht nach einem Orbit-Dreh nur wie
  // ein duenner Strich statt ein Kreis.
  const ringGeom = new THREE.TorusGeometry(1.7, 0.05, 8, 40);
  const ringMat = new THREE.MeshBasicMaterial({ color: 0x00d4ff, transparent: true, opacity: 0.8 });
  selectionRing = new THREE.Mesh(ringGeom, ringMat);
  selectionRing.position.copy(entry.group.position);
  scene.add(selectionRing);
}

function animate() {
  if (!active) return;
  rafHandle = requestAnimationFrame(animate);

  const t = clock.getElapsedTime();
  controls.update();

  nodeRegistry.forEach(({ group, mesh, node }) => {
    if (node.state === 'active') {
      const s = 1 + Math.sin(t * 2.2 + group.position.x) * 0.05;
      mesh.scale.setScalar(s);
      mesh.material.emissiveIntensity = 0.35 + Math.sin(t * 2.2) * 0.15;
    } else if (node.state === 'error') {
      mesh.material.emissiveIntensity = 0.4 + Math.abs(Math.sin(t * 4.5)) * 0.5;
    }
  });

  edgeEntries.forEach(({ curve, flowMesh, phase, speed }) => {
    if (!flowMesh) return;
    const tt = (t * speed + phase) % 1;
    flowMesh.position.copy(curve.getPointAt(tt));
  });

  if (selectionRing) {
    // Immer zur Kamera ausgerichtet (Billboard) + langsame Eigenrotation um
    // die Blickachse als kleiner "Scan"-Effekt.
    selectionRing.quaternion.copy(camera.quaternion);
    selectionRing.rotateZ(t * 0.6);
  }

  renderer.render(scene, camera);
  labelRenderer.render(scene, camera);
}

function setActive(isActive) {
  active = isActive;
  if (active) {
    resize();
    if (!rafHandle) animate();
  } else if (rafHandle) {
    cancelAnimationFrame(rafHandle);
    rafHandle = null;
  }
}

window.TrinityBuilder3D = { init, render, setSelected, setActive, resize };
