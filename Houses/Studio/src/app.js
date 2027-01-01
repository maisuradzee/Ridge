import {
  CATALOG, addDoor, addFurniture, addWall, addWindow, deepClone, escapeXml,
  exportFloorSvg, findElement, getActiveFloor, makeId, nearestWall,
  normalizeProject, projectBounds, projectStats, roomCenter, wallLength, createStarterProject
} from "./model.js";
import { HouseViewport } from "./viewport3d.js";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const STORAGE_KEY = "ridge-house-studio:project:v1";
const SVG_NS = "http://www.w3.org/2000/svg";

let project = null;
let viewport3d = null;
let selectedId = null;
let activeTool = "select";
let viewMode = "3d";
let selectedCatalogId = "sofa";
let wallStart = null;
let measureStart = null;
let undoStack = [];
let redoStack = [];
let saveTimer = 0;
let dragState = null;
let dirty = false;

function toast(message, kind = "success") {
  const node = $("#toast");
  node.textContent = message;
  node.dataset.kind = kind;
  node.classList.add("visible");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => node.classList.remove("visible"), 3200);
}

function setStatus(message, state = "saved") {
  const node = $("#save-state");
  node.innerHTML = '<span class="save-dot"></span><span>' + escapeXml(message) + '</span>';
  node.dataset.state = state;
}

function saveLocal() {
  try {
    project.updatedAt = new Date().toISOString();
    localStorage.setItem(STORAGE_KEY, JSON.stringify(project));
    dirty = false;
    setStatus("შენახულია ამ მოწყობილობაზე", "saved");
    $("#last-saved").textContent = new Date().toLocaleTimeString("ka-GE", { hour: "2-digit", minute: "2-digit" });
  } catch (error) {
    setStatus("ლოკალური შენახვა ვერ მოხერხდა", "error");
    toast("შენახვის სივრცე მიუწვდომელია. ჩამოტვირთე JSON სარეზერვო ასლი.", "error");
  }
}

function scheduleSave() {
  dirty = true;
  setStatus("ცვლილებები ინახება…", "saving");
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveLocal, 450);
}

function transact(label, operation) {
  undoStack.push(deepClone(project));
  if (undoStack.length > 50) undoStack.shift();
  redoStack = [];
  try {
    operation();
    project.updatedAt = new Date().toISOString();
    scheduleSave();
    renderAll();
    $("#history-label").textContent = label;
  } catch (error) {
    project = undoStack.pop();
    toast(error.message || "ცვლილება ვერ შესრულდა.", "error");
    renderAll();
  }
}

function undo() {
  if (!undoStack.length) return toast("გასაუქმებელი მოქმედება არ არის.", "info");
  redoStack.push(deepClone(project));
  project = undoStack.pop();
  selectedId = null;
  scheduleSave();
  renderAll();
  $("#history-label").textContent = "ცვლილება გაუქმდა";
}

function redo() {
  if (!redoStack.length) return toast("გასამეორებელი მოქმედება არ არის.", "info");
  undoStack.push(deepClone(project));
  project = redoStack.pop();
  selectedId = null;
  scheduleSave();
  renderAll();
  $("#history-label").textContent = "ცვლილება აღდგა";
}

function download(name, content, mime = "application/json") {
  const blob = content instanceof Blob ? content : new Blob([content], { type: mime + ";charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = name;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}

function currentFloor() {
  return getActiveFloor(project);
}

function getSelected() {
  return findElement(project, selectedId);
}

function formatNumber(value, digits = 1) {
  return Number(value || 0).toLocaleString("ka-GE", { maximumFractionDigits: digits });
}

function bounds() {
  return projectBounds(currentFloor());
}

function roomColor(index, room) {
  return room.color || ["#e7dccb", "#dfe7e4", "#e6e0d5", "#e8e4dc", "#ded8ca"][index % 5];
}

function planMarkup() {
  const floor = currentFloor();
  const b = bounds();
  const pad = 100;
  const viewBox = [b.minX - pad, b.minY - pad, b.width + pad * 2, b.height + pad * 2].join(" ");
  const p = [];
  p.push('<svg id="plan-svg" xmlns="' + SVG_NS + '" viewBox="' + viewBox + '" role="img" aria-label="სახლის 2D გეგმა">');
  p.push('<defs><pattern id="plan-grid" width="25" height="25" patternUnits="userSpaceOnUse"><path d="M 25 0 L 0 0 0 25" fill="none" stroke="#d8ddd7" stroke-width="1"/></pattern></defs>');
  p.push('<rect x="' + (b.minX - pad) + '" y="' + (b.minY - pad) + '" width="' + (b.width + pad * 2) + '" height="' + (b.height + pad * 2) + '" fill="#faf9f6"/>');
  p.push('<rect x="' + (b.minX - pad) + '" y="' + (b.minY - pad) + '" width="' + (b.width + pad * 2) + '" height="' + (b.height + pad * 2) + '" fill="url(#plan-grid)"/>');
  (project.ridgeStudio?.roomPolygons || []).forEach((item, index) => {
    const points = item.points.map((point) => point.x + "," + point.y).join(" ");
    p.push('<polygon points="' + points + '" fill="' + roomColor(index, { color: item.color }) + '" fill-opacity=".78" stroke="#d8cec0" stroke-width="3"/>');
  });
  floor.walls.forEach((wall) => {
    const selected = wall.id === selectedId ? " selected" : "";
    p.push('<g class="plan-item' + selected + '" data-id="' + escapeXml(wall.id) + '" data-kind="walls" tabindex="0" role="button" aria-label="კედელი, ' + formatNumber(wallLength(wall) / 100) + ' მეტრი">');
    p.push('<line x1="' + wall.start.x + '" y1="' + wall.start.y + '" x2="' + wall.end.x + '" y2="' + wall.end.y + '" stroke="transparent" stroke-width="' + Math.max(30, wall.thickness + 24) + '" stroke-linecap="round"/>');
    p.push('<line class="wall-line" x1="' + wall.start.x + '" y1="' + wall.start.y + '" x2="' + wall.end.x + '" y2="' + wall.end.y + '" stroke="#35434a" stroke-width="' + wall.thickness + '" stroke-linecap="square"/>');
    const dx = wall.end.x - wall.start.x, dy = wall.end.y - wall.start.y, len = Math.max(1, wallLength(wall));
    const mx = (wall.start.x + wall.end.x) / 2 + (dy / len) * 36;
    const my = (wall.start.y + wall.end.y) / 2 - (dx / len) * 36;
    p.push('<text class="dimension-label" x="' + mx + '" y="' + my + '" text-anchor="middle">' + formatNumber(len / 100, 2) + ' მ</text></g>');
  });
  floor.doors.forEach((door) => {
    const wall = floor.walls.find((item) => item.id === door.wallId);
    if (!wall) return;
    const len = wallLength(wall), dx = (wall.end.x - wall.start.x) / len, dy = (wall.end.y - wall.start.y) / len;
    const cx = wall.start.x + (wall.end.x - wall.start.x) * door.position, cy = wall.start.y + (wall.end.y - wall.start.y) * door.position;
    const a = door.width / 2;
    const x1 = cx - dx * a, y1 = cy - dy * a, x2 = cx + dx * a, y2 = cy + dy * a;
    const selected = door.id === selectedId ? " selected" : "";
    p.push('<g class="plan-item opening-item' + selected + '" data-id="' + escapeXml(door.id) + '" data-kind="doors" tabindex="0" role="button" aria-label="კარი">');
    p.push('<line x1="' + x1 + '" y1="' + y1 + '" x2="' + x2 + '" y2="' + y2 + '" stroke="#faf9f6" stroke-width="' + (wall.thickness + 10) + '"/>');
    if (door.type !== "opening" && door.type !== "sliding" && door.type !== "pocket") {
      p.push('<line x1="' + x1 + '" y1="' + y1 + '" x2="' + x1 + '" y2="' + (y1 - door.width) + '" stroke="#bd9565" stroke-width="5"/>');
      p.push('<path d="M ' + x2 + ' ' + y2 + ' A ' + door.width + ' ' + door.width + ' 0 0 0 ' + x1 + ' ' + (y1 - door.width) + '" fill="none" stroke="#bd9565" stroke-width="2" stroke-dasharray="7 5"/>');
    } else if (door.type === "sliding") {
      p.push('<line x1="' + x1 + '" y1="' + y1 + '" x2="' + x2 + '" y2="' + y2 + '" stroke="#70a7b2" stroke-width="5"/>');
    }
    p.push('</g>');
  });
  floor.windows.forEach((item) => {
    const wall = floor.walls.find((entry) => entry.id === item.wallId);
    if (!wall) return;
    const len = wallLength(wall), dx = (wall.end.x - wall.start.x) / len, dy = (wall.end.y - wall.start.y) / len;
    const cx = wall.start.x + (wall.end.x - wall.start.x) * item.position, cy = wall.start.y + (wall.end.y - wall.start.y) * item.position, a = item.width / 2;
    const selected = item.id === selectedId ? " selected" : "";
    p.push('<g class="plan-item opening-item' + selected + '" data-id="' + escapeXml(item.id) + '" data-kind="windows" tabindex="0" role="button" aria-label="ფანჯარა">');
    p.push('<line x1="' + (cx - dx * a) + '" y1="' + (cy - dy * a) + '" x2="' + (cx + dx * a) + '" y2="' + (cy + dy * a) + '" stroke="#faf9f6" stroke-width="' + (wall.thickness + 10) + '"/>');
    p.push('<line x1="' + (cx - dx * a) + '" y1="' + (cy - dy * a) + '" x2="' + (cx + dx * a) + '" y2="' + (cy + dy * a) + '" stroke="#75aeb9" stroke-width="7"/>');
    p.push('</g>');
  });
  floor.furniture.forEach((item) => {
    const spec = CATALOG[item.catalogId] || { label: item.catalogId, width: 50, depth: 50 };
    const w = Number(item.width) || spec.width, d = Number(item.depth) || spec.depth;
    const selected = item.id === selectedId ? " selected" : "";
    p.push('<g class="plan-item furniture-item' + selected + '" data-id="' + escapeXml(item.id) + '" data-kind="furniture" transform="translate(' + item.position.x + ' ' + item.position.y + ') rotate(' + (Number(item.rotation) || 0) + ')" tabindex="0" role="button" aria-label="' + escapeXml(spec.label || item.catalogId) + '">');
    p.push('<rect x="' + (-w / 2) + '" y="' + (-d / 2) + '" width="' + w + '" height="' + d + '" rx="10" fill="' + (item.id === selectedId ? "#d8b88e" : "#b9b1a3") + '" fill-opacity=".72" stroke="#695f52" stroke-width="4"/>');
    p.push('<text x="0" y="6" text-anchor="middle" class="furniture-label">' + escapeXml(spec.label || item.catalogId) + '</text></g>');
  });
  floor.rooms.forEach((room) => {
    const center = roomCenter(project, floor, room);
    p.push('<g class="plan-room-label" data-id="' + escapeXml(room.id) + '" data-kind="rooms" tabindex="0" role="button">');
    p.push('<text x="' + center.x + '" y="' + center.y + '" text-anchor="middle" class="room-label">' + escapeXml(room.name) + '</text>');
    p.push('<text x="' + center.x + '" y="' + (center.y + 38) + '" text-anchor="middle" class="room-area">' + formatNumber(room.area, 1) + ' მ²</text></g>');
  });
  if (wallStart) p.push('<circle cx="' + wallStart.x + '" cy="' + wallStart.y + '" r="13" fill="#c49b69" stroke="#fff" stroke-width="5"/>');
  p.push('</svg>');
  return p.join("");
}

function setView(mode) {
  viewMode = mode;
  $("#three-view").classList.toggle("hidden", mode !== "3d");
  $("#plan-view").classList.toggle("hidden", mode !== "2d");
  $("#btn-view-3d").classList.toggle("active", mode === "3d");
  $("#btn-view-2d").classList.toggle("active", mode === "2d");
  $("#view-caption").textContent = mode === "3d" ? "სამგანზომილებიანი დათვალიერება" : "ზუსტი 2D გეგმა";
  if (mode === "2d") $("#plan-view").innerHTML = planMarkup();
}

function renderToolState() {
  $$("[data-tool]").forEach((button) => button.classList.toggle("active", button.dataset.tool === activeTool));
  $("#tool-hint").textContent = ({
    select: "აირჩიე ელემენტი, რომ შეცვალო მისი პარამეტრები.",
    wall: wallStart ? "მიუთითე კედლის ბოლო წერტილი. Esc — გაუქმება." : "მიუთითე კედლის საწყისი წერტილი, შემდეგ ბოლო.",
    door: "დააწკაპუნე კედელთან ახლოს, რომ დაამატო კარი.",
    window: "დააწკაპუნე კედელთან ახლოს, რომ დაამატო ფანჯარა.",
    furniture: "დააწკაპუნე გეგმაზე, რომ განათავსო არჩეული ავეჯი.",
    measure: measureStart ? "მიუთითე გაზომვის მეორე წერტილი." : "აირჩიე ორი წერტილი მანძილის გასაზომად."
  })[activeTool] || "";
  $("#tool-hint").classList.toggle("warning", Boolean(wallStart || measureStart));
}

function renderSummary() {
  const stats = projectStats(project);
  $("#stat-area").textContent = formatNumber(stats.interiorArea) + " მ²";
  $("#stat-rooms").textContent = String(stats.rooms);
  $("#stat-walls").textContent = formatNumber(stats.wallMeters) + " მ";
  $("#stat-objects").textContent = String(stats.furniture);
  $("#project-floor").textContent = project.floors.length + (project.floors.length === 1 ? " სართული" : " სართული");
  $("#project-name").value = project.name;
  $("#project-description").textContent = project.description || "კონცეფციური პროექტი";
  $("#room-list").innerHTML = currentFloor().rooms.map((room) =>
    '<button class="room-list-item ' + (room.id === selectedId ? "active" : "") + '" data-select-id="' + escapeXml(room.id) + '"><span class="room-dot"></span><span>' + escapeXml(room.name) + '</span><small>' + formatNumber(room.area) + ' მ²</small></button>'
  ).join("");
}

function fieldMarkup(label, property, value, options = {}) {
  const type = options.type || "number";
  const step = options.step || "1";
  const min = options.min === undefined ? "" : ' min="' + options.min + '"';
  const max = options.max === undefined ? "" : ' max="' + options.max + '"';
  const unit = options.unit || "";
  return '<label class="field"><span>' + label + '</span><span class="input-wrap"><input type="' + type + '" data-property="' + property + '" value="' + escapeXml(value ?? "") + '" step="' + step + '"' + min + max + '><small>' + unit + '</small></span></label>';
}

function renderInspector() {
  const selected = getSelected();
  const body = $("#inspector-body");
  if (!selected) {
    const stats = projectStats(project);
    body.innerHTML =
      '<div class="inspector-intro"><div class="inspector-icon">⌂</div><strong>პროექტის პარამეტრები</strong><p>აირჩიე კედელი, კარი, ფანჯარა, ოთახი ან ავეჯი დეტალური პარამეტრების შესაცვლელად.</p></div>' +
      '<div class="inspector-section"><h4>პროექტის შეჯამება</h4>' +
      '<div class="summary-row"><span>საცხოვრებელი ფართობი</span><b>' + formatNumber(stats.interiorArea) + ' მ²</b></div>' +
      '<div class="summary-row"><span>ოთახები</span><b>' + stats.rooms + '</b></div>' +
      '<div class="summary-row"><span>კარები</span><b>' + stats.doors + '</b></div>' +
      '<div class="summary-row"><span>ფანჯრები</span><b>' + stats.windows + '</b></div>' +
      '<div class="summary-row"><span>ავეჯის ობიექტები</span><b>' + stats.furniture + '</b></div></div>' +
      '<div class="notice-card"><strong>ზუსტი ზომები</strong><p>ყველა ზომა შეინახება სანტიმეტრებში. კონცეფციური პროექტი სამშენებლო დოკუმენტაციას არ ცვლის.</p></div>';
    $("#inspector-title").textContent = "პარამეტრები";
    return;
  }
  const item = selected.item;
  const list = selected.list;
  $("#inspector-title").textContent = ({
    walls: "კედლის პარამეტრები", doors: "კარის პარამეტრები", windows: "ფანჯრის პარამეტრები",
    furniture: "ავეჯის პარამეტრები", rooms: "ოთახის პარამეტრები"
  })[list] || "ელემენტის პარამეტრები";
  let html = '<div class="selected-meta"><span class="selected-type">' + escapeXml(list) + '</span><small>' + escapeXml(item.id) + '</small></div>';
  if (list === "walls") {
    html += '<div class="inspector-section"><h4>საწყისი წერტილი</h4>' +
      fieldMarkup("X", "start.x", item.start.x, { unit: "სმ" }) +
      fieldMarkup("Y", "start.y", item.start.y, { unit: "სმ" }) +
      '</div><div class="inspector-section"><h4>ბოლო წერტილი</h4>' +
      fieldMarkup("X", "end.x", item.end.x, { unit: "სმ" }) +
      fieldMarkup("Y", "end.y", item.end.y, { unit: "სმ" }) +
      '</div><div class="inspector-section"><h4>კონსტრუქცია</h4>' +
      fieldMarkup("სისქე", "thickness", item.thickness, { unit: "სმ", min: 1 }) +
      fieldMarkup("სიმაღლე", "height", item.height || 270, { unit: "სმ", min: 1 }) +
      '<div class="summary-row"><span>სიგრძე</span><b>' + formatNumber(wallLength(item) / 100, 2) + ' მ</b></div></div>';
  } else if (list === "doors") {
    html += '<div class="inspector-section"><h4>ზომა და მდებარეობა</h4>' +
      fieldMarkup("სიგანე", "width", item.width, { unit: "სმ", min: 50, max: 500 }) +
      fieldMarkup("სიმაღლე", "height", item.height || 210, { unit: "სმ", min: 150, max: 300 }) +
      fieldMarkup("კედლის გასწვრივ", "position", item.position, { step: ".01", min: 0, max: 1 }) +
      '<label class="field"><span>ტიპი</span><select data-property="type">' + ["single","double","sliding","french","pocket","bifold","opening","garage"].map((type) => '<option value="' + type + '"' + (item.type === type ? " selected" : "") + '>' + type + '</option>').join("") + '</select></label></div>';
  } else if (list === "windows") {
    html += '<div class="inspector-section"><h4>ზომა და მდებარეობა</h4>' +
      fieldMarkup("სიგანე", "width", item.width, { unit: "სმ", min: 30, max: 500 }) +
      fieldMarkup("სიმაღლე", "height", item.height || 120, { unit: "სმ", min: 30, max: 300 }) +
      fieldMarkup("რაფის სიმაღლე", "sillHeight", item.sillHeight || 90, { unit: "სმ", min: 0, max: 250 }) +
      fieldMarkup("კედლის გასწვრივ", "position", item.position, { step: ".01", min: 0, max: 1 }) +
      '<label class="field"><span>ტიპი</span><select data-property="type">' + ["standard","fixed","casement","sliding","bay"].map((type) => '<option value="' + type + '"' + (item.type === type ? " selected" : "") + '>' + type + '</option>').join("") + '</select></label></div>';
  } else if (list === "furniture") {
    const spec = CATALOG[item.catalogId] || { label: item.catalogId };
    html += '<div class="selected-product"><div class="object-preview">▦</div><div><strong>' + escapeXml(spec.label || item.catalogId) + '</strong><small>' + escapeXml(item.catalogId) + '</small></div></div>' +
      '<div class="inspector-section"><h4>ზომები</h4>' +
      fieldMarkup("სიგანე", "width", item.width || spec.width || 50, { unit: "სმ", min: 1 }) +
      fieldMarkup("სიღრმე", "depth", item.depth || spec.depth || 50, { unit: "სმ", min: 1 }) +
      fieldMarkup("სიმაღლე", "height", item.height || spec.height || 50, { unit: "სმ", min: 1 }) +
      fieldMarkup("ბრუნვა", "rotation", item.rotation || 0, { unit: "°", step: "5" }) +
      fieldMarkup("X მდებარეობა", "position.x", item.position.x, { unit: "სმ" }) +
      fieldMarkup("Y მდებარეობა", "position.y", item.position.y, { unit: "სმ" }) + '</div>';
  } else if (list === "rooms") {
    html += '<div class="inspector-section"><h4>ოთახის იდენტობა</h4>' +
      fieldMarkup("დასახელება", "name", item.name, { type: "text" }) +
      fieldMarkup("ფართობი", "area", item.area, { unit: "მ²", step: ".1", min: 0 }) +
      '<label class="field"><span>იატაკის მასალა</span><select data-property="floorTexture">' + ["light-oak","walnut","ceramic-gray","ceramic-white","porcelain","marble-white","carpet-beige","concrete","vinyl"].map((type) => '<option value="' + type + '"' + (item.floorTexture === type ? " selected" : "") + '>' + type + '</option>').join("") + '</select></label></div>';
  }
  html += '<div class="inspector-actions"><button class="button button-danger" data-action="delete-selected">წაშლა</button><button class="button button-quiet" data-action="deselect">მოხსნა</button></div>';
  body.innerHTML = html;
}

function renderAll() {
  if (!project) return;
  renderSummary();
  renderToolState();
  renderInspector();
  if (viewMode === "2d") $("#plan-view").innerHTML = planMarkup();
  if (viewport3d) viewport3d.setProject(project, selectedId);
  $("#btn-undo").disabled = undoStack.length === 0;
  $("#btn-redo").disabled = redoStack.length === 0;
  $("#project-health").textContent = project.floors.length + " სართული • " + projectStats(project).rooms + " სივრცე";
  $("#active-floor-label").textContent = currentFloor().name || "სართული";
  $("#view-tip").innerHTML = viewMode === "3d" ? "<b>3D მართვა</b><span>დატრიალება — მაუსის დაჭერა • მასშტაბი — ბორბალი</span>" : "<b>2D რედაქტირება</b><span>მიბმა 25 სმ ბადეზე • Esc — ხელსაწყოს დასრულება</span>";
}

function chooseTool(tool) {
  activeTool = tool;
  wallStart = null;
  measureStart = null;
  renderToolState();
}

function pointFromPointer(event) {
  const svg = $("#plan-svg");
  const point = svg.createSVGPoint();
  point.x = event.clientX;
  point.y = event.clientY;
  const matrix = svg.getScreenCTM();
  if (!matrix) return { x: 0, y: 0 };
  const local = point.matrixTransform(matrix.inverse());
  const snap = $("#snap-toggle").checked ? 25 : 1;
  return { x: Math.round(local.x / snap) * snap, y: Math.round(local.y / snap) * snap };
}

function commitDrag() {
  if (!dragState) return;
  if (dragState.changed) {
    undoStack.push(dragState.before);
    if (undoStack.length > 50) undoStack.shift();
    redoStack = [];
    project.updatedAt = new Date().toISOString();
    scheduleSave();
    renderAll();
  }
  dragState = null;
}

function handlePlanPointerDown(event) {
  if (viewMode !== "2d" || event.button !== 0) return;
  const target = event.target.closest("[data-id]");
  const point = pointFromPointer(event);
  if (activeTool === "select") {
    if (target?.dataset.id) {
      selectedId = target.dataset.id;
      if (target.dataset.kind === "furniture") {
        const found = getSelected();
        if (found) dragState = { id: selectedId, before: deepClone(project), changed: false };
      }
      renderAll();
    } else {
      selectedId = null;
      renderAll();
    }
    return;
  }
  if (activeTool === "wall") {
    if (!wallStart) {
      wallStart = point;
      renderToolState();
      if (viewMode === "2d") $("#plan-view").innerHTML = planMarkup();
      return;
    }
    const start = wallStart;
    const end = point;
    transact("კედლის დამატება", () => {
      const created = addWall(project, start, end, { thickness: $("#wall-thickness").value, height: $("#wall-height").value });
      selectedId = created.id;
    });
    wallStart = point;
    renderToolState();
    return;
  }
  if (activeTool === "door" || activeTool === "window") {
    const nearest = nearestWall(currentFloor(), point.x, point.y, 100);
    if (!nearest) return toast("კედელი ვერ მოიძებნა. დააწკაპუნე კედელთან ახლოს.", "error");
    transact(activeTool === "door" ? "კარის დამატება" : "ფანჯრის დამატება", () => {
      const created = activeTool === "door" ? addDoor(project, nearest.wall.id, nearest.position) : addWindow(project, nearest.wall.id, nearest.position);
      selectedId = created.id;
    });
    return;
  }
  if (activeTool === "furniture") {
    transact("ავეჯის განთავსება", () => {
      const created = addFurniture(project, selectedCatalogId, point);
      selectedId = created.id;
    });
    return;
  }
  if (activeTool === "measure") {
    if (!measureStart) {
      measureStart = point;
      renderToolState();
      return;
    }
    const start = measureStart, end = point;
    transact("გაზომვის დამატება", () => {
      currentFloor().measurements.push({ id: makeId("measure"), x1: start.x, y1: start.y, x2: end.x, y2: end.y });
    });
    measureStart = null;
    renderToolState();
  }
}

function handlePlanPointerMove(event) {
  if (viewMode !== "2d") return;
  if (dragState) {
    const point = pointFromPointer(event);
    const found = findElement(project, dragState.id);
    if (found?.list === "furniture") {
      found.item.position.x = point.x;
      found.item.position.y = point.y;
      dragState.changed = true;
      $("#plan-view").innerHTML = planMarkup();
    }
  }
  const point = pointFromPointer(event);
  $("#cursor-position").textContent = Math.round(point.x) + ", " + Math.round(point.y) + " სმ";
}

function handlePropertyChange(event) {
  const input = event.target.closest("[data-property]");
  if (!input || !selectedId) return;
  const selected = getSelected();
  if (!selected) return;
  const property = input.dataset.property;
  const numeric = input.type === "number";
  const value = numeric ? Number(input.value) : input.value;
  if (numeric && !Number.isFinite(value)) return toast("შეიყვანე სწორი რიცხვი.", "error");
  transact("პარამეტრის შეცვლა", () => {
    const parts = property.split(".");
    if (parts.length === 1) selected.item[property] = value;
    else {
      selected.item[parts[0]] = selected.item[parts[0]] || {};
      selected.item[parts[0]][parts[1]] = value;
    }
    const errors = normalizeAndValidateSoft();
    if (errors.length) throw new Error(errors[0]);
  });
}

function normalizeAndValidateSoft() {
  try { normalizeProject(project); return []; }
  catch (error) { return [error.message]; }
}

function deleteSelected() {
  if (!selectedId) return;
  const label = selectedId;
  transact("ელემენტის წაშლა", () => {
    const found = getSelected();
    if (found?.list === "walls") {
      const id = found.item.id;
      currentFloor().doors = currentFloor().doors.filter((item) => item.wallId !== id);
      currentFloor().windows = currentFloor().windows.filter((item) => item.wallId !== id);
      currentFloor().rooms = currentFloor().rooms.map((room) => ({ ...room, walls: room.walls.filter((wallId) => wallId !== id) })).filter((room) => room.walls.length >= 3);
    }
    for (const floor of project.floors) {
      for (const key of ["walls", "doors", "windows", "furniture", "rooms", "stairs", "columns", "textAnnotations", "annotations", "measurements"]) {
        floor[key] = (floor[key] || []).filter((item) => item.id !== selectedId);
      }
    }
    selectedId = null;
  });
  toast("ელემენტი წაიშალა: " + label);
}

async function loadProjectFile(file) {
  if (!file) return;
  try {
    const raw = JSON.parse(await file.text());
    const next = normalizeProject(raw);
    transact("პროექტის იმპორტი", () => {
      project = next;
      selectedId = null;
    });
    toast("პროექტი წარმატებით ჩაიტვირთა.");
  } catch (error) {
    toast("იმპორტი ვერ შესრულდა: " + error.message, "error");
  }
}

function exportJson() {
  const payload = JSON.stringify(project, null, 2);
  const name = (project.name || "ridge-house").replace(/[^\p{L}\p{N}_-]+/gu, "-").toLowerCase();
  download(name + ".openplan.json", payload, "application/json");
  setStatus("JSON ფაილი ჩამოიტვირთა", "saved");
}

function exportSvg() {
  const payload = exportFloorSvg(project);
  const name = (project.name || "ridge-house").replace(/[^\p{L}\p{N}_-]+/gu, "-").toLowerCase();
  download(name + ".svg", payload, "image/svg+xml");
  toast("2D გეგმა SVG ფორმატში ჩამოიტვირთა.");
}

async function exportGlb() {
  try {
    setStatus("3D მოდელი მზადდება…", "saving");
    const buffer = await viewport3d.exportGlb();
    download((project.name || "ridge-house").replace(/[^\p{L}\p{N}_-]+/gu, "-").toLowerCase() + ".glb", new Blob([buffer], { type: "model/gltf-binary" }), "model/gltf-binary");
    setStatus("GLB მოდელი ჩამოიტვირთა", "saved");
    toast("3D მოდელი GLB ფორმატში მომზადდა.");
  } catch (error) {
    setStatus("3D ექსპორტი ვერ შესრულდა", "error");
    toast("GLB ექსპორტი ვერ შესრულდა: " + error.message, "error");
  }
}

function renderFloorSelector() {
  const select = $("#floor-select");
  select.innerHTML = project.floors.map((floor) => '<option value="' + escapeXml(floor.id) + '"' + (floor.id === project.activeFloorId ? " selected" : "") + '>' + escapeXml(floor.name) + '</option>').join("");
}

function setupEvents() {
  $$("[data-tool]").forEach((button) => button.addEventListener("click", () => chooseTool(button.dataset.tool)));
  $$("[data-action]").forEach((button) => button.addEventListener("click", async () => {
    const action = button.dataset.action;
    if (action === "undo") undo();
    else if (action === "redo") redo();
    else if (action === "new") {
      if (!confirm("ახალი ცარიელი პროექტი შეიქმნას? არსებული ცვლილებები ლოკალურად შენახულია.")) return;
      transact("ახალი პროექტი", () => { project = createStarterProject(); selectedId = null; });
    } else if (action === "open") $("#file-input").click();
    else if (action === "save-json") exportJson();
    else if (action === "export-svg") exportSvg();
    else if (action === "export-glb") await exportGlb();
    else if (action === "print") window.print();
    else if (action === "roof") {
      const next = !button.classList.contains("active");
      button.classList.toggle("active", next);
      viewport3d.setRoof(next);
      button.querySelector("span").textContent = next ? "სახურავი დამალვა" : "სახურავის ჩვენება";
    } else if (action === "delete-selected") deleteSelected();
    else if (action === "deselect") { selectedId = null; renderAll(); }
    else if (action === "open-openplan") window.open("https://app.openplan3d.com/", "_blank", "noopener,noreferrer");
    else if (action === "help") $("#help-dialog").showModal();
    else if (action === "close-help") $("#help-dialog").close();
    else if (action === "fit") { setView("3d"); viewport3d?.build(); }
  }));
  $("#file-input").addEventListener("change", (event) => loadProjectFile(event.target.files?.[0]));
  $("#btn-view-2d").addEventListener("click", () => setView("2d"));
  $("#btn-view-3d").addEventListener("click", () => setView("3d"));
  $("#plan-view").addEventListener("pointerdown", handlePlanPointerDown);
  $("#plan-view").addEventListener("pointermove", handlePlanPointerMove);
  $("#plan-view").addEventListener("pointerup", commitDrag);
  $("#plan-view").addEventListener("pointercancel", commitDrag);
  $("#inspector-body").addEventListener("change", handlePropertyChange);
  $("#inspector-body").addEventListener("click", (event) => {
    const button = event.target.closest("[data-action]");
    if (button?.dataset.action === "delete-selected") deleteSelected();
    if (button?.dataset.action === "deselect") { selectedId = null; renderAll(); }
  });
  $("#room-list").addEventListener("click", (event) => {
    const button = event.target.closest("[data-select-id]");
    if (button) { selectedId = button.dataset.selectId; renderAll(); }
  });
  $("#library-grid").addEventListener("click", (event) => {
    const button = event.target.closest("[data-catalog]");
    if (!button) return;
    selectedCatalogId = button.dataset.catalog;
    chooseTool("furniture");
    $$(".library-item").forEach((item) => item.classList.toggle("selected", item === button));
    toast(CATALOG[selectedCatalogId].label + " არჩეულია. განათავსე გეგმაზე.", "info");
  });
  $("#project-name").addEventListener("change", () => {
    transact("პროექტის სახელის შეცვლა", () => { project.name = $("#project-name").value.trim() || "ახალი სახლის პროექტი"; });
  });
  $("#floor-select").addEventListener("change", () => {
    project.activeFloorId = $("#floor-select").value;
    selectedId = null;
    renderAll();
  });
  $("#help-dialog").addEventListener("click", (event) => {
    if (event.target === $("#help-dialog")) $("#help-dialog").close();
  });
  window.addEventListener("keydown", (event) => {
    const isTyping = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
    if (event.key === "Escape") {
      wallStart = null; measureStart = null; chooseTool("select");
      return;
    }
    if (isTyping) return;
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") { event.preventDefault(); event.shiftKey ? redo() : undo(); }
    else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "y") { event.preventDefault(); redo(); }
    else if (event.key === "Delete" || event.key === "Backspace") deleteSelected();
    else if (event.key.toLowerCase() === "w") chooseTool("wall");
    else if (event.key.toLowerCase() === "v") chooseTool("select");
    else if (event.key === "2") setView("2d");
    else if (event.key === "3") setView("3d");
  });
}

function installServiceWorker() {
  if (!("serviceWorker" in navigator) || location.protocol === "file:") return;
  navigator.serviceWorker.register("./sw.js").catch(() => setStatus("ოფლაინ რეჟიმი მიუწვდომელია", "info"));
}

async function initialise() {
  setStatus("პროექტი იტვირთება…", "saving");
  let initial = null;
  try {
    const response = await fetch(new URL("../../House-2/House_2_OpenPlan3D_Trial.openplan.json", import.meta.url), { cache: "no-store" });
    if (response.ok) initial = normalizeProject(await response.json());
  } catch (_) { /* Offline or starter install: use the local recovery copy below. */ }
  try {
    const local = localStorage.getItem(STORAGE_KEY);
    if (local) initial = normalizeProject(JSON.parse(local));
  } catch (_) {
    localStorage.removeItem(STORAGE_KEY);
  }
  project = initial || createStarterProject();
  viewport3d = new HouseViewport($("#three-view"), (id) => { selectedId = id; renderAll(); });
  setupEvents();
  renderFloorSelector();
  renderAll();
  setView("3d");
  saveLocal();
  installServiceWorker();
  $("#loading-screen").classList.add("hidden");
}

initialise().catch((error) => {
  $("#loading-screen").innerHTML = '<div class="loading-card"><strong>პროექტი ვერ ჩაიტვირთა</strong><p>' + escapeXml(error.message) + '</p><button class="button button-primary" onclick="location.reload()">ხელახლა ცდა</button></div>';
  setStatus("შეცდომა", "error");
});
