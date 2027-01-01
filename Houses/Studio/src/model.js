export const CATALOG = {
  sofa: { label: "დივანი", width: 200, depth: 90, height: 80, kind: "living" },
  loveseat: { label: "ორადგილიანი დივანი", width: 140, depth: 85, height: 80, kind: "living" },
  sofa_l: { label: "კუთხის დივანი", width: 240, depth: 160, height: 80, kind: "living" },
  chair: { label: "სავარძელი", width: 80, depth: 80, height: 90, kind: "living" },
  coffee_table: { label: "ჟურნალის მაგიდა", width: 120, depth: 60, height: 45, kind: "living" },
  tv_stand: { label: "ტელევიზორის ტუმბო", width: 150, depth: 45, height: 50, kind: "living" },
  bed_queen: { label: "ორმაგი საწოლი", width: 200, depth: 150, height: 50, kind: "bedroom" },
  bed_twin: { label: "ერთადგილიანი საწოლი", width: 190, depth: 100, height: 50, kind: "bedroom" },
  nightstand: { label: "ტუმბო", width: 50, depth: 40, height: 55, kind: "bedroom" },
  dresser: { label: "კომოდი", width: 120, depth: 50, height: 80, kind: "bedroom" },
  wardrobe: { label: "კარადა", width: 120, depth: 60, height: 200, kind: "bedroom" },
  desk: { label: "სამუშაო მაგიდა", width: 140, depth: 70, height: 75, kind: "office" },
  office_chair: { label: "სამუშაო სკამი", width: 45, depth: 45, height: 90, kind: "office" },
  dining_table: { label: "სასადილო მაგიდა", width: 180, depth: 90, height: 75, kind: "dining" },
  dining_chair: { label: "სასადილო სკამი", width: 45, depth: 45, height: 90, kind: "dining" },
  counter: { label: "სამზარეულოს ზედაპირი", width: 120, depth: 60, height: 85, kind: "kitchen" },
  stove: { label: "ქურა", width: 60, depth: 60, height: 85, kind: "kitchen" },
  fridge: { label: "მაცივარი", width: 70, depth: 70, height: 180, kind: "kitchen" },
  sink_k: { label: "სამზარეულოს ნიჟარა", width: 60, depth: 45, height: 85, kind: "kitchen" },
  toilet: { label: "უნიტაზი", width: 40, depth: 65, height: 40, kind: "bathroom" },
  shower: { label: "საშხაპე", width: 90, depth: 90, height: 210, kind: "bathroom" },
  sink_b: { label: "აბაზანის ხელსაბანი", width: 60, depth: 45, height: 85, kind: "bathroom" },
  washer_dryer: { label: "სარეცხი მანქანა", width: 60, depth: 65, height: 85, kind: "utility" },
  patio_table: { label: "გარე მაგიდა", width: 120, depth: 120, height: 75, kind: "outdoor" },
  patio_chair: { label: "გარე სკამი", width: 55, depth: 55, height: 85, kind: "outdoor" },
  pergola: { label: "პერგოლა", width: 300, depth: 300, height: 250, kind: "outdoor" },
  potted_plant: { label: "ქოთნის მცენარე", width: 40, depth: 40, height: 60, kind: "decor" },
  car_suv: { label: "SUV ავტომობილი", width: 190, depth: 480, height: 170, kind: "garage" },
  workbench: { label: "სამუშაო მაგიდა", width: 180, depth: 60, height: 90, kind: "garage" },
  bookshelf: { label: "წიგნების თარო", width: 80, depth: 30, height: 180, kind: "living" },
  floor_lamp: { label: "ტორშერი", width: 40, depth: 40, height: 160, kind: "lighting" },
  rug: { label: "ხალიჩა", width: 200, depth: 300, height: 1, kind: "decor" }
};

const ELEMENT_LISTS = ["doors", "windows", "furniture", "rooms", "stairs", "columns", "textAnnotations", "annotations", "measurements", "guides", "groups", "entourage"];
const DOOR_TYPES = new Set(["single", "double", "sliding", "french", "pocket", "bifold", "opening", "garage"]);
const WINDOW_TYPES = new Set(["standard", "fixed", "casement", "sliding", "bay"]);
const ROOM_TEXTURES = new Set(["none", "light-oak", "walnut", "bamboo", "laminate", "ceramic-white", "ceramic-gray", "porcelain", "marble-white", "marble-dark", "carpet-beige", "carpet-gray", "concrete", "slate", "vinyl"]);

export function deepClone(value) {
  return JSON.parse(JSON.stringify(value));
}

export function makeId(prefix = "el") {
  const token = globalThis.crypto?.randomUUID?.() || (Date.now().toString(36) + Math.random().toString(36).slice(2, 9));
  return prefix + "-" + token.replaceAll("-", "").slice(0, 12);
}

export function getActiveFloor(project) {
  return project.floors.find((floor) => floor.id === project.activeFloorId) || project.floors[0];
}

function finite(value) {
  return typeof value === "number" && Number.isFinite(value);
}

export function validateProject(input) {
  const errors = [];
  if (!input || typeof input !== "object" || Array.isArray(input)) return ["პროექტი უნდა იყოს JSON ობიექტი."];
  if (typeof input.id !== "string" || !input.id.trim()) errors.push("პროექტს აკლია უნიკალური id.");
  if (!Array.isArray(input.floors) || input.floors.length === 0) return errors.concat("პროექტს უნდა ჰქონდეს მინიმუმ ერთი სართული.");
  const floorIds = new Set();
  input.floors.forEach((floor, floorIndex) => {
    const prefix = "სართული " + (floorIndex + 1) + ": ";
    if (!floor || typeof floor !== "object") {
      errors.push(prefix + "არასწორი ჩანაწერი.");
      return;
    }
    if (typeof floor.id !== "string" || !floor.id.trim() || floorIds.has(floor.id)) errors.push(prefix + "სართულის id ცარიელია ან მეორდება.");
    floorIds.add(floor.id);
    if (!Array.isArray(floor.walls)) {
      errors.push(prefix + "walls უნდა იყოს მასივი.");
      return;
    }
    const ids = new Set();
    const addId = (item, listName, itemIndex) => {
      if (!item || typeof item !== "object") {
        errors.push(prefix + listName + "[" + itemIndex + "] არასწორია.");
        return false;
      }
      if (typeof item.id !== "string" || !item.id.trim() || ids.has(item.id)) {
        errors.push(prefix + listName + "[" + itemIndex + "] id ცარიელია ან მეორდება.");
        return false;
      }
      ids.add(item.id);
      return true;
    };
    floor.walls.forEach((wall, index) => {
      if (!addId(wall, "walls", index)) return;
      if (!wall.start || !wall.end || !finite(wall.start.x) || !finite(wall.start.y) || !finite(wall.end.x) || !finite(wall.end.y)) {
        errors.push(prefix + "კედლის კოორდინატები არასწორია.");
      } else if (Math.hypot(wall.end.x - wall.start.x, wall.end.y - wall.start.y) < 1) {
        errors.push(prefix + "კედლის სიგრძე მინიმუმ 1 სმ უნდა იყოს.");
      }
      if (!finite(wall.thickness) || wall.thickness <= 0) errors.push(prefix + "კედლის სისქე დადებითი უნდა იყოს.");
      if (wall.height !== undefined && (!finite(wall.height) || wall.height < 0)) errors.push(prefix + "კედლის სიმაღლე არასწორია.");
    });
    const wallIds = new Set(floor.walls.map((wall) => wall.id));
    for (const listName of ELEMENT_LISTS) {
      const list = floor[listName] ?? [];
      if (!Array.isArray(list)) {
        errors.push(prefix + listName + " უნდა იყოს მასივი.");
        continue;
      }
      list.forEach((item, index) => {
        if (!addId(item, listName, index)) return;
        if (["doors", "windows"].includes(listName) && !wallIds.has(item.wallId)) errors.push(prefix + listName + "[" + index + "] მიუთითებს უცნობ კედელზე.");
        if (["doors", "windows"].includes(listName) && (!finite(item.position) || item.position < 0 || item.position > 1)) errors.push(prefix + listName + "[" + index + "] პოზიცია უნდა იყოს 0-დან 1-მდე.");
        if (listName === "doors" && (!finite(item.width) || item.width <= 0 || (item.type && !DOOR_TYPES.has(item.type)))) errors.push(prefix + "კარის ტიპი ან სიგანე არასწორია.");
        if (listName === "windows" && (!finite(item.width) || item.width <= 0 || (item.type && !WINDOW_TYPES.has(item.type)))) errors.push(prefix + "ფანჯრის ტიპი ან სიგანე არასწორია.");
        if (listName === "furniture" && (!item.position || !finite(item.position.x) || !finite(item.position.y) || typeof item.catalogId !== "string")) errors.push(prefix + "ავეჯის პოზიცია ან catalogId არასწორია.");
        if (listName === "rooms" && (!Array.isArray(item.walls) || item.walls.some((id) => !wallIds.has(id)))) errors.push(prefix + "ოთახის კედლების სია არასწორია.");
      });
    }
  });
  return errors;
}

export function normalizeProject(input) {
  const project = deepClone(input);
  if (!Array.isArray(project.floors) || project.floors.length === 0) throw new Error("პროექტში სართულები ვერ მოიძებნა.");
  project.floors.forEach((floor) => {
    floor.walls = Array.isArray(floor.walls) ? floor.walls : [];
    ELEMENT_LISTS.forEach((key) => { floor[key] = Array.isArray(floor[key]) ? floor[key] : []; });
  });
  project.activeFloorId = project.floors.some((floor) => floor.id === project.activeFloorId) ? project.activeFloorId : project.floors[0].id;
  project.name = typeof project.name === "string" && project.name.trim() ? project.name : "ახალი სახლის პროექტი";
  project.description = typeof project.description === "string" ? project.description : "";
  const errors = validateProject(project);
  if (errors.length) throw new Error(errors.slice(0, 5).join("\n"));
  return project;
}

export function wallLength(wall) {
  return Math.hypot(wall.end.x - wall.start.x, wall.end.y - wall.start.y);
}

export function projectBounds(floor) {
  const points = [];
  floor.walls.forEach((wall) => points.push(wall.start, wall.end));
  floor.furniture.forEach((item) => points.push(item.position));
  if (!points.length) return { minX: 0, minY: 0, maxX: 900, maxY: 700, width: 900, height: 700 };
  const xs = points.map((point) => point.x);
  const ys = points.map((point) => point.y);
  const pad = 100;
  const minX = Math.min(...xs) - pad;
  const minY = Math.min(...ys) - pad;
  const maxX = Math.max(...xs) + pad;
  const maxY = Math.max(...ys) + pad;
  return { minX, minY, maxX, maxY, width: Math.max(400, maxX - minX), height: Math.max(400, maxY - minY) };
}

export function nearestWall(floor, x, y, maxDistance = 90) {
  let best = null;
  floor.walls.forEach((wall) => {
    const dx = wall.end.x - wall.start.x;
    const dy = wall.end.y - wall.start.y;
    const lengthSquared = dx * dx + dy * dy;
    if (!lengthSquared) return;
    const rawT = ((x - wall.start.x) * dx + (y - wall.start.y) * dy) / lengthSquared;
    const t = Math.max(0.03, Math.min(0.97, rawT));
    const px = wall.start.x + t * dx;
    const py = wall.start.y + t * dy;
    const distance = Math.hypot(x - px, y - py);
    if (distance <= maxDistance && (!best || distance < best.distance)) best = { wall, position: t, x: px, y: py, distance };
  });
  return best;
}

export function makeWall(start, end, options = {}) {
  return {
    id: makeId("wall"),
    start: { x: Math.round(start.x), y: Math.round(start.y) },
    end: { x: Math.round(end.x), y: Math.round(end.y) },
    thickness: Number(options.thickness) || 12,
    height: Number(options.height) || 270,
    color: options.color || "#59666b",
    details: { material: options.material || "brick" }
  };
}

export function addWall(project, start, end, options = {}) {
  const floor = getActiveFloor(project);
  if (Math.hypot(end.x - start.x, end.y - start.y) < 30) throw new Error("კედელი მინიმუმ 30 სმ უნდა იყოს.");
  floor.walls.push(makeWall(start, end, options));
  return floor.walls[floor.walls.length - 1];
}

function openingIsClear(floor, wall, position, width) {
  const length = wallLength(wall);
  const edge = width / 2 + 10;
  const centre = position * length;
  if (centre < edge || length - centre < edge) return false;
  return ![...floor.doors, ...floor.windows].some((item) => {
    if (item.wallId !== wall.id) return false;
    return Math.abs(item.position * length - centre) < (item.width + width) / 2 + 10;
  });
}

export function addDoor(project, wallId, position, options = {}) {
  const floor = getActiveFloor(project);
  const wall = floor.walls.find((item) => item.id === wallId);
  if (!wall) throw new Error("კედელი ვერ მოიძებნა.");
  const width = Number(options.width) || 90;
  if (!openingIsClear(floor, wall, position, width)) throw new Error("კარისთვის კედელზე საკმარისი თავისუფალი სივრცე არ არის.");
  const item = { id: makeId("door"), wallId, position, width, height: Number(options.height) || 210, type: options.type || "single", swingDirection: options.swingDirection || "left", flipSide: Boolean(options.flipSide) };
  floor.doors.push(item);
  return item;
}

export function addWindow(project, wallId, position, options = {}) {
  const floor = getActiveFloor(project);
  const wall = floor.walls.find((item) => item.id === wallId);
  if (!wall) throw new Error("კედელი ვერ მოიძებნა.");
  const width = Number(options.width) || 120;
  if (!openingIsClear(floor, wall, position, width)) throw new Error("ფანჯრისთვის კედელზე საკმარისი თავისუფალი სივრცე არ არის.");
  const height = Number(options.height) || 120;
  const sillHeight = Number(options.sillHeight) || 90;
  if (sillHeight + height > (wall.height || 270)) throw new Error("ფანჯრის სიმაღლე კედლის სიმაღლეს აჭარბებს.");
  const item = { id: makeId("window"), wallId, position, width, height, sillHeight, type: options.type || "standard" };
  floor.windows.push(item);
  return item;
}

export function addFurniture(project, catalogId, position, options = {}) {
  const floor = getActiveFloor(project);
  const spec = CATALOG[catalogId];
  if (!spec) throw new Error("არჩეული ავეჯის მოდელი კატალოგში არ არის.");
  const item = {
    id: makeId("furniture"),
    catalogId,
    position: { x: Math.round(position.x), y: Math.round(position.y) },
    rotation: Number(options.rotation) || 0,
    scale: { x: 1, y: 1, z: 1 },
    width: options.width || spec.width,
    depth: options.depth || spec.depth,
    height: options.height || spec.height,
    details: { note: "RIDGE House Studio-ში დამატებული ობიექტი." }
  };
  floor.furniture.push(item);
  return item;
}

export function findElement(project, id) {
  if (!id) return null;
  for (const floor of project.floors) {
    for (const key of ["walls", ...ELEMENT_LISTS]) {
      const item = (floor[key] || []).find((entry) => entry.id === id);
      if (item) return { floor, list: key, item };
    }
  }
  return null;
}

export function removeElement(project, id) {
  for (const floor of project.floors) {
    for (const key of ["walls", ...ELEMENT_LISTS]) {
      const list = floor[key] || [];
      const index = list.findIndex((entry) => entry.id === id);
      if (index < 0) continue;
      if (key === "walls") {
        floor.doors = floor.doors.filter((entry) => entry.wallId !== id);
        floor.windows = floor.windows.filter((entry) => entry.wallId !== id);
        floor.rooms = floor.rooms.map((room) => ({ ...room, walls: room.walls.filter((wallId) => wallId !== id) })).filter((room) => room.walls.length >= 3);
      }
      list.splice(index, 1);
      return true;
    }
  }
  return false;
}

export function roomCenter(project, floor, room) {
  const saved = project.ridgeStudio?.roomPolygons?.find((entry) => entry.roomId === room.id);
  if (saved?.points?.length) {
    return {
      x: saved.points.reduce((sum, point) => sum + point.x, 0) / saved.points.length,
      y: saved.points.reduce((sum, point) => sum + point.y, 0) / saved.points.length
    };
  }
  const walls = floor.walls.filter((wall) => room.walls.includes(wall.id));
  const points = walls.flatMap((wall) => [wall.start, wall.end]);
  if (!points.length) return { x: 0, y: 0 };
  return { x: points.reduce((sum, point) => sum + point.x, 0) / points.length, y: points.reduce((sum, point) => sum + point.y, 0) / points.length };
}

export function getRoomPolygon(project, room) {
  return project.ridgeStudio?.roomPolygons?.find((entry) => entry.roomId === room.id)?.points || null;
}

export function projectStats(project) {
  const floor = getActiveFloor(project);
  const wallMeters = floor.walls.reduce((sum, wall) => sum + wallLength(wall), 0) / 100;
  const interiorArea = floor.rooms.filter((room) => !["garage", "outdoor"].includes(room.roomType)).reduce((sum, room) => sum + (Number(room.area) || 0), 0);
  return {
    floors: project.floors.length,
    rooms: floor.rooms.length,
    wallMeters: Math.round(wallMeters * 10) / 10,
    interiorArea: Math.round(interiorArea * 10) / 10,
    doors: floor.doors.length,
    windows: floor.windows.length,
    furniture: floor.furniture.length
  };
}

export function escapeXml(value) {
  return String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&apos;");
}

export function exportFloorSvg(project) {
  const floor = getActiveFloor(project);
  const bounds = projectBounds(floor);
  const margin = 120;
  const width = bounds.width + margin * 2;
  const height = bounds.height + margin * 2;
  const px = (value) => value - bounds.minX + margin;
  const py = (value) => value - bounds.minY + margin;
  const parts = [];
  parts.push('<svg xmlns="http://www.w3.org/2000/svg" width="' + width + '" height="' + height + '" viewBox="0 0 ' + width + ' ' + height + '">');
  parts.push('<rect width="100%" height="100%" fill="#fbfaf7"/>');
  for (const room of floor.rooms) {
    const polygon = getRoomPolygon(project, room);
    if (!polygon) continue;
    parts.push('<polygon points="' + polygon.map((point) => px(point.x) + "," + py(point.y)).join(" ") + '" fill="' + escapeXml(room.color || "#e9e1d3") + '" fill-opacity=".62"/>');
  }
  for (const wall of floor.walls) {
    parts.push('<line x1="' + px(wall.start.x) + '" y1="' + py(wall.start.y) + '" x2="' + px(wall.end.x) + '" y2="' + py(wall.end.y) + '" stroke="#34434a" stroke-width="' + wall.thickness + '" stroke-linecap="square"/>');
  }
  for (const item of floor.doors) {
    const wall = floor.walls.find((entry) => entry.id === item.wallId);
    if (!wall) continue;
    const dx = wall.end.x - wall.start.x, dy = wall.end.y - wall.start.y, length = wallLength(wall);
    const cx = wall.start.x + dx * item.position, cy = wall.start.y + dy * item.position;
    const a = item.width / 2;
    const ux = dx / length, uy = dy / length;
    parts.push('<line x1="' + px(cx - ux * a) + '" y1="' + py(cy - uy * a) + '" x2="' + px(cx + ux * a) + '" y2="' + py(cy + uy * a) + '" stroke="#fbfaf7" stroke-width="' + (wall.thickness + 5) + '"/>');
    parts.push('<line x1="' + px(cx - ux * a) + '" y1="' + py(cy - uy * a) + '" x2="' + px(cx - ux * a) + '" y2="' + py(cy - uy * a - item.width) + '" stroke="#b48a5a" stroke-width="4"/>');
  }
  for (const item of floor.windows) {
    const wall = floor.walls.find((entry) => entry.id === item.wallId);
    if (!wall) continue;
    const dx = wall.end.x - wall.start.x, dy = wall.end.y - wall.start.y, length = wallLength(wall);
    const cx = wall.start.x + dx * item.position, cy = wall.start.y + dy * item.position;
    const ux = dx / length, uy = dy / length, a = item.width / 2;
    parts.push('<line x1="' + px(cx - ux * a) + '" y1="' + py(cy - uy * a) + '" x2="' + px(cx + ux * a) + '" y2="' + py(cy + uy * a) + '" stroke="#fbfaf7" stroke-width="' + (wall.thickness + 6) + '"/>');
    parts.push('<line x1="' + px(cx - ux * a) + '" y1="' + py(cy - uy * a) + '" x2="' + px(cx + ux * a) + '" y2="' + py(cy + uy * a) + '" stroke="#70a7b2" stroke-width="5"/>');
  }
  for (const room of floor.rooms) {
    const center = roomCenter(project, floor, room);
    parts.push('<text x="' + px(center.x) + '" y="' + py(center.y) + '" text-anchor="middle" font-family="Arial,sans-serif" font-size="34" font-weight="700" fill="#33434a">' + escapeXml(room.name) + '</text>');
    parts.push('<text x="' + px(center.x) + '" y="' + (py(center.y) + 38) + '" text-anchor="middle" font-family="Arial,sans-serif" font-size="26" fill="#69767b">' + (Number(room.area) || 0).toFixed(1) + ' m²</text>');
  }
  parts.push('<text x="30" y="' + (height - 30) + '" font-family="Arial,sans-serif" font-size="18" fill="#879197">RIDGE HOUSE STUDIO • Concept plan • Verify dimensions before construction</text>');
  parts.push("</svg>");
  return parts.join("");
}

export function createStarterProject() {
  const walls = [
    { id: "w-north", start: { x: 0, y: 0 }, end: { x: 800, y: 0 }, thickness: 20, height: 270, color: "#444444" },
    { id: "w-east", start: { x: 800, y: 0 }, end: { x: 800, y: 600 }, thickness: 20, height: 270, color: "#444444" },
    { id: "w-south", start: { x: 800, y: 600 }, end: { x: 0, y: 600 }, thickness: 20, height: 270, color: "#444444" },
    { id: "w-west", start: { x: 0, y: 600 }, end: { x: 0, y: 0 }, thickness: 20, height: 270, color: "#444444" },
    { id: "w-middle", start: { x: 480, y: 0 }, end: { x: 480, y: 600 }, thickness: 12, height: 270, color: "#59666b" }
  ];
  return normalizeProject({
    id: "ridge-starter-project",
    name: "ახალი საცდელი სახლი",
    description: "RIDGE House Studio starter project. Dimensions are conceptual.",
    activeFloorId: "ground",
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
    floors: [{
      id: "ground", name: "პირველი სართული", level: 0, elevation: 0, slabThickness: 15,
      walls,
      doors: [
        { id: "d-entry", wallId: "w-south", position: 0.2, width: 100, height: 210, type: "single", swingDirection: "left", flipSide: false },
        { id: "d-room", wallId: "w-middle", position: 0.7, width: 85, height: 210, type: "single", swingDirection: "right", flipSide: true }
      ],
      windows: [
        { id: "win-living", wallId: "w-north", position: 0.25, width: 160, height: 140, sillHeight: 80, type: "sliding" },
        { id: "win-bedroom", wallId: "w-east", position: 0.5, width: 140, height: 120, sillHeight: 90, type: "standard" }
      ],
      furniture: [
        { id: "f-sofa", catalogId: "sofa", position: { x: 230, y: 270 }, rotation: 0, scale: { x: 1, y: 1, z: 1 } },
        { id: "f-bed", catalogId: "bed_queen", position: { x: 640, y: 280 }, rotation: 0, scale: { x: 1, y: 1, z: 1 } }
      ],
      rooms: [
        { id: "r-living", name: "მისაღები", walls: ["w-north", "w-west", "w-south", "w-middle"], floorTexture: "light-oak", area: 28.8, roomType: "indoor", color: "#e9dcc8" },
        { id: "r-bedroom", name: "საძინებელი", walls: ["w-north", "w-east", "w-south", "w-middle"], floorTexture: "carpet-beige", area: 19.2, roomType: "indoor", color: "#e6ddce" }
      ],
      stairs: [], columns: [], guides: [], measurements: [], annotations: [], textAnnotations: [], groups: [], entourage: []
    }]
  });
}
