import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFExporter } from "three/addons/exporters/GLTFExporter.js";
import { CATALOG, getActiveFloor, projectBounds, wallLength, getRoomPolygon } from "./model.js";

const MATERIALS = {
  wall: new THREE.MeshStandardMaterial({ color: 0xe6e0d5, roughness: 0.9 }),
  floor: new THREE.MeshStandardMaterial({ color: 0xd7c8b1, roughness: 0.84 }),
  glass: new THREE.MeshPhysicalMaterial({ color: 0x9cc5d0, roughness: 0.14, metalness: 0.05, transmission: 0.12, transparent: true, opacity: 0.72 }),
  wood: new THREE.MeshStandardMaterial({ color: 0x9a7654, roughness: 0.72 }),
  furniture: new THREE.MeshStandardMaterial({ color: 0x9b8873, roughness: 0.82 }),
  selected: new THREE.MeshStandardMaterial({ color: 0xc69b65, roughness: 0.6, emissive: 0x3c2410, emissiveIntensity: 0.15 }),
  metal: new THREE.MeshStandardMaterial({ color: 0x68767a, metalness: 0.55, roughness: 0.42 }),
  white: new THREE.MeshStandardMaterial({ color: 0xf2eee7, roughness: 0.7 }),
  dark: new THREE.MeshStandardMaterial({ color: 0x34434a, roughness: 0.75 }),
  green: new THREE.MeshStandardMaterial({ color: 0x73866c, roughness: 0.88 })
};

function makeMaterial(hex, selected = false) {
  return new THREE.MeshStandardMaterial({
    color: selected ? 0xc69b65 : (hex || 0xe6e0d5),
    roughness: 0.84,
    metalness: 0.02,
    emissive: selected ? 0x3b2410 : 0x000000,
    emissiveIntensity: selected ? 0.16 : 0
  });
}

function addBox(parent, width, height, depth, position, material, elementId) {
  const geometry = new THREE.BoxGeometry(Math.max(0.01, width), Math.max(0.01, height), Math.max(0.01, depth));
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.set(position.x, position.y, position.z);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  if (elementId) mesh.userData.elementId = elementId;
  parent.add(mesh);
  return mesh;
}

function getCatalogSize(item) {
  const spec = CATALOG[item.catalogId] || { width: 50, depth: 50, height: 50 };
  return {
    width: (Number(item.width) || spec.width) / 100,
    depth: (Number(item.depth) || spec.depth) / 100,
    height: (Number(item.height) || spec.height) / 100
  };
}

function openingRects(wall, floor) {
  const len = wallLength(wall);
  const list = [];
  floor.doors.filter((item) => item.wallId === wall.id).forEach((item) => {
    const center = item.position * len;
    list.push({ a: Math.max(0, center - item.width / 2), b: Math.min(len, center + item.width / 2), low: 0, high: item.height, kind: "door", item });
  });
  floor.windows.filter((item) => item.wallId === wall.id).forEach((item) => {
    const center = item.position * len;
    list.push({ a: Math.max(0, center - item.width / 2), b: Math.min(len, center + item.width / 2), low: item.sillHeight || 90, high: (item.sillHeight || 90) + item.height, kind: "window", item });
  });
  return list;
}

function buildWall(parent, wall, floor, selectedId) {
  const dx = wall.end.x - wall.start.x;
  const dy = wall.end.y - wall.start.y;
  const lenCm = wallLength(wall);
  if (lenCm < 1) return;
  const len = lenCm / 100;
  const height = (wall.height || 270) / 100;
  const thickness = wall.thickness / 100;
  const openings = openingRects(wall, floor);
  const uCuts = [0, lenCm];
  const yCuts = [0, wall.height || 270];
  openings.forEach((opening) => {
    uCuts.push(opening.a, opening.b);
    yCuts.push(Math.max(0, opening.low), Math.min(wall.height || 270, opening.high));
  });
  const uniqueSorted = (values) => [...new Set(values.map((value) => Math.round(value * 100) / 100))].sort((a, b) => a - b);
  const us = uniqueSorted(uCuts);
  const ys = uniqueSorted(yCuts);
  const group = new THREE.Group();
  const midX = (wall.start.x + wall.end.x) / 200;
  const midZ = (wall.start.y + wall.end.y) / 200;
  group.position.set(midX, (floor.elevation || 0) / 100, midZ);
  group.rotation.y = -Math.atan2(dy, dx);
  group.userData.elementId = wall.id;
  const selected = wall.id === selectedId;
  const material = makeMaterial(selected ? 0xc69b65 : (wall.color || "#e6e0d5"), selected);
  for (let i = 0; i < us.length - 1; i += 1) {
    for (let j = 0; j < ys.length - 1; j += 1) {
      const u0 = us[i], u1 = us[i + 1], y0 = ys[j], y1 = ys[j + 1];
      if (u1 - u0 < 0.1 || y1 - y0 < 0.1) continue;
      const centerU = (u0 + u1) / 2;
      const centerY = (y0 + y1) / 2;
      const inOpening = openings.some((opening) => centerU > opening.a && centerU < opening.b && centerY > opening.low && centerY < opening.high);
      if (inOpening) continue;
      addBox(group, (u1 - u0) / 100, (y1 - y0) / 100, thickness, {
        x: (centerU - lenCm / 2) / 100, y: centerY / 100, z: 0
      }, material, wall.id);
    }
  }
  // Door leaves and window glazing sit inside the openings; the surrounding wall remains real geometry.
  openings.forEach((opening) => {
    const centerU = (opening.a + opening.b) / 2;
    const openingWidth = (opening.b - opening.a) / 100;
    if (opening.kind === "door") {
      const doorMaterial = opening.item.type === "opening" ? null : (opening.item.type === "sliding" ? MATERIALS.glass : MATERIALS.wood);
      if (doorMaterial) {
        addBox(group, openingWidth * 0.94, opening.item.height / 100 * 0.96, 0.035, {
          x: (centerU - lenCm / 2) / 100, y: opening.item.height / 200, z: thickness * 0.54
        }, doorMaterial, opening.item.id);
      }
    } else {
      const sill = opening.item.sillHeight || 90;
      const windowHeight = opening.item.height / 100;
      const zOffset = thickness * 0.55;
      addBox(group, openingWidth * 0.97, windowHeight * 0.94, 0.025, {
        x: (centerU - lenCm / 2) / 100, y: (sill + opening.item.height / 2) / 100, z: zOffset
      }, MATERIALS.glass, opening.item.id);
      const frame = MATERIALS.white;
      addBox(group, openingWidth, 0.035, 0.045, {
        x: (centerU - lenCm / 2) / 100, y: (sill + opening.item.height) / 100, z: zOffset
      }, frame, opening.item.id);
      addBox(group, openingWidth, 0.035, 0.045, {
        x: (centerU - lenCm / 2) / 100, y: sill / 100, z: zOffset
      }, frame, opening.item.id);
    }
  });
  parent.add(group);
}

function buildFurniture(parent, item, floor, selectedId) {
  const size = getCatalogSize(item);
  const group = new THREE.Group();
  group.position.set(item.position.x / 100, ((floor.elevation || 0) / 100) + (Number(item.elevation) || 0) / 100, item.position.y / 100);
  group.rotation.y = -((Number(item.rotation) || 0) * Math.PI / 180);
  group.userData.elementId = item.id;
  const selected = item.id === selectedId;
  const baseMat = selected ? MATERIALS.selected : (item.color ? makeMaterial(item.color) : MATERIALS.furniture);
  const bodyY = size.height / 2;
  const id = item.id;
  const add = (w, h, d, x, y, z, material = baseMat) => addBox(group, w, h, d, { x, y, z }, material, id);
  const c = item.catalogId;

  if (c.includes("bed")) {
    add(size.width, Math.min(0.18, size.height * 0.32), size.depth, 0, Math.min(0.12, size.height * 0.25), 0, MATERIALS.wood);
    add(size.width * 0.94, Math.min(0.2, size.height * 0.4), size.depth * 0.9, 0, bodyY, 0, MATERIALS.white);
    add(size.width, 0.55, 0.06, 0, Math.max(0.3, size.height), -size.depth / 2 + 0.03, MATERIALS.wood);
  } else if (c.includes("sofa") || c === "loveseat") {
    add(size.width, size.height * 0.55, size.depth, 0, bodyY, 0);
    add(size.width, size.height * 0.42, size.depth * 0.18, 0, size.height * 0.74, -size.depth * 0.41);
    add(size.width * 0.12, size.height * 0.72, size.depth, -size.width * 0.44, size.height * 0.4, 0);
    add(size.width * 0.12, size.height * 0.72, size.depth, size.width * 0.44, size.height * 0.4, 0);
  } else if (c.includes("table") || c === "desk" || c === "counter" || c === "workbench") {
    add(size.width, Math.max(0.045, size.height * 0.09), size.depth, 0, size.height * 0.91, 0, MATERIALS.wood);
    const legH = size.height * 0.88;
    [[-1,-1],[1,-1],[-1,1],[1,1]].forEach(([sx,sz]) => add(0.055, legH, 0.055, sx * (size.width / 2 - 0.06), legH / 2, sz * (size.depth / 2 - 0.06), MATERIALS.metal));
  } else if (c === "potted_plant" || c === "floor_plant") {
    add(size.width * 0.62, size.height * 0.34, size.depth * 0.62, 0, size.height * 0.17, 0, MATERIALS.wood);
    const leaves = new THREE.Mesh(new THREE.SphereGeometry(Math.max(size.width, size.depth) * 0.42, 12, 10), MATERIALS.green);
    leaves.position.set(0, size.height * 0.66, 0);
    leaves.castShadow = true;
    leaves.userData.elementId = id;
    group.add(leaves);
  } else if (c === "car_suv" || c === "car_sedan") {
    add(size.width, size.height * 0.42, size.depth, 0, size.height * 0.28, 0, MATERIALS.metal);
    add(size.width * 0.78, size.height * 0.34, size.depth * 0.5, 0, size.height * 0.64, -size.depth * 0.04, MATERIALS.glass);
    for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
      const wheel = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.12, 0.08, 12), MATERIALS.dark);
      wheel.rotation.z = Math.PI / 2;
      wheel.position.set(sx * size.width * 0.48, 0.12, sz * size.depth * 0.3);
      wheel.castShadow = true;
      wheel.userData.elementId = id;
      group.add(wheel);
    }
  } else {
    add(size.width, size.height, size.depth, 0, bodyY, 0, baseMat);
  }
  parent.add(group);
}

function floorShape(parent, points, elevation, material, name) {
  if (!Array.isArray(points) || points.length < 3) return;
  const shape = new THREE.Shape();
  points.forEach((point, index) => {
    const x = point.x / 100;
    const y = -point.y / 100;
    if (index === 0) shape.moveTo(x, y);
    else shape.lineTo(x, y);
  });
  shape.closePath();
  const geometry = new THREE.ShapeGeometry(shape);
  geometry.rotateX(-Math.PI / 2);
  const mesh = new THREE.Mesh(geometry, material);
  mesh.position.y = (elevation || 0) / 100 + 0.008;
  mesh.receiveShadow = true;
  mesh.userData.roomName = name || "";
  parent.add(mesh);
}

export class HouseViewport {
  constructor(container, onSelect) {
    this.container = container;
    this.onSelect = onSelect || (() => {});
    this.project = null;
    this.selectedId = null;
    this.showRoof = false;
    this.disposed = false;
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0xe7e9e5);
    this.scene.fog = new THREE.Fog(0xe7e9e5, 32, 90);
    this.camera = new THREE.PerspectiveCamera(42, 1, 0.1, 300);
    this.camera.position.set(20, 17, 20);
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: "high-performance" });
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
    this.renderer.domElement.className = "scene-canvas";
    this.renderer.domElement.setAttribute("aria-label", "სახლის ინტერაქტიული 3D მოდელი. მაუსით დაატრიალე, გაადიდე ან დააპატარავე.");
    this.container.replaceChildren(this.renderer.domElement);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.065;
    this.controls.minDistance = 4;
    this.controls.maxDistance = 80;
    this.controls.maxPolarAngle = Math.PI * 0.49;
    this.scene.add(new THREE.HemisphereLight(0xfaf7f0, 0x87928f, 2.0));
    const sun = new THREE.DirectionalLight(0xfff0d8, 3.2);
    sun.position.set(-12, 23, -7);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.camera.left = -30;
    sun.shadow.camera.right = 30;
    sun.shadow.camera.top = 30;
    sun.shadow.camera.bottom = -30;
    this.scene.add(sun);
    const fill = new THREE.DirectionalLight(0xd6e8f1, 1.15);
    fill.position.set(15, 10, 12);
    this.scene.add(fill);
    this.modelRoot = new THREE.Group();
    this.scene.add(this.modelRoot);
    this.grid = new THREE.GridHelper(100, 100, 0xa7b0ac, 0xcfd4ce);
    this.grid.position.y = -0.012;
    this.scene.add(this.grid);
    this.raycaster = new THREE.Raycaster();
    this.pointer = new THREE.Vector2();
    this.renderer.domElement.addEventListener("pointerup", (event) => this.pick(event));
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(this.container);
    this.resize();
    this.animate = this.animate.bind(this);
    this.frame = requestAnimationFrame(this.animate);
  }

  resize() {
    const width = Math.max(1, this.container.clientWidth);
    const height = Math.max(1, this.container.clientHeight);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height, false);
  }

  clearModel() {
    const sharedMaterials = new Set(Object.values(MATERIALS));
    while (this.modelRoot.children.length) {
      const child = this.modelRoot.children[0];
      this.modelRoot.remove(child);
      child.traverse((object) => {
        if (object.geometry) object.geometry.dispose();
        if (object.material) {
          const mats = Array.isArray(object.material) ? object.material : [object.material];
          mats.forEach((material) => { if (!sharedMaterials.has(material)) material.dispose(); });
        }
      });
    }
  }

  setProject(project, selectedId = this.selectedId) {
    this.project = project;
    this.selectedId = selectedId;
    this.build();
  }

  setRoof(value) {
    this.showRoof = Boolean(value);
    this.build();
  }

  build() {
    if (!this.project) return;
    this.clearModel();
    const floor = getActiveFloor(this.project);
    const bounds = projectBounds(floor);
    const cx = (bounds.minX + bounds.maxX) / 200;
    const cz = (bounds.minY + bounds.maxY) / 200;
    const width = bounds.width / 100;
    const depth = bounds.height / 100;
    const floorElevation = (floor.elevation || 0) / 100;
    const base = new THREE.Mesh(new THREE.PlaneGeometry(width, depth), MATERIALS.floor);
    base.rotation.x = -Math.PI / 2;
    base.position.set(cx, floorElevation, cz);
    base.receiveShadow = true;
    this.modelRoot.add(base);

    const polygons = this.project.ridgeStudio?.roomPolygons || [];
    const roomMaterials = ["#e8dfd1", "#ddd4c4", "#e5ddcf", "#e7e4dd", "#dce5e4"];
    floor.rooms.forEach((room, index) => {
      const polygon = getRoomPolygon(this.project, room);
      if (!polygon) return;
      const material = new THREE.MeshStandardMaterial({
        color: room.color || roomMaterials[index % roomMaterials.length],
        roughness: 0.9,
        side: THREE.DoubleSide
      });
      floorShape(this.modelRoot, polygon, floor.elevation || 0, material, room.name);
    });

    floor.walls.forEach((wall) => buildWall(this.modelRoot, wall, floor, this.selectedId));
    floor.furniture.forEach((item) => buildFurniture(this.modelRoot, item, floor, this.selectedId));

    if (this.showRoof) {
      const roof = new THREE.Mesh(
        new THREE.BoxGeometry(width + 0.25, 0.16, depth + 0.25),
        new THREE.MeshStandardMaterial({ color: 0x435159, roughness: 0.72, transparent: true, opacity: 0.72 })
      );
      roof.position.set(cx, floorElevation + 2.95, cz);
      roof.castShadow = true;
      roof.userData.isRoof = true;
      this.modelRoot.add(roof);
    }
    this.controls.target.set(cx, floorElevation + 1, cz);
    this.controls.update();
    this.grid.position.set(cx, floorElevation - 0.012, cz);
  }

  pick(event) {
    if (!this.project || event.button !== 0 || this.controls.state !== -1) return;
    const rect = this.renderer.domElement.getBoundingClientRect();
    this.pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
    this.raycaster.setFromCamera(this.pointer, this.camera);
    const hits = this.raycaster.intersectObjects(this.modelRoot.children, true);
    for (const hit of hits) {
      let node = hit.object;
      while (node && node !== this.modelRoot && !node.userData.elementId) node = node.parent;
      if (node?.userData?.elementId) {
        this.onSelect(node.userData.elementId);
        return;
      }
    }
    this.onSelect(null);
  }

  async exportGlb() {
    const exporter = new GLTFExporter();
    return exporter.parseAsync(this.modelRoot, { binary: true, onlyVisible: true, trs: true, maxTextureSize: 2048 });
  }

  animate() {
    if (this.disposed) return;
    this.frame = requestAnimationFrame(this.animate);
    this.controls.update();
    this.renderer.render(this.scene, this.camera);
  }

  dispose() {
    this.disposed = true;
    cancelAnimationFrame(this.frame);
    this.resizeObserver?.disconnect();
    this.controls.dispose();
    this.clearModel();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }
}
