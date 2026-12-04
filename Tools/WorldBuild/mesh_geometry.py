"""Pure-Python geospatial polygon and road mesh builders for RIDGE.

All inputs use local projected metres. Returned vertices use centimetres,
with X=east, Y=north and Z=absolute elevation.
"""

from __future__ import annotations

import math
from typing import Iterable, Sequence

Point2 = tuple[float, float]
Point3 = tuple[float, float, float]


def _clean_ring_with_indices(
    points: Sequence[Sequence[float]],
) -> tuple[list[Point2], list[int]]:
    """Clean a ring and retain source indices for elevation-sample alignment."""
    cleaned: list[Point2] = []
    source_indices: list[int] = []
    for index, point in enumerate(points):
        if len(point) < 2:
            continue
        p = (float(point[0]), float(point[1]))
        if not all(math.isfinite(value) for value in p):
            continue
        if not cleaned or math.dist(cleaned[-1], p) > 1e-6:
            cleaned.append(p)
            source_indices.append(index)

    if len(cleaned) > 1 and math.dist(cleaned[0], cleaned[-1]) <= 1e-6:
        cleaned.pop()
        source_indices.pop()

    # OSM frequently includes intermediate vertices along straight building
    # edges. Remove only points that lie between their neighbours; retaining
    # them creates zero-area ears and can make otherwise valid polygons fail.
    changed = True
    while changed and len(cleaned) > 3:
        changed = False
        for index in range(len(cleaned)):
            previous = cleaned[(index - 1) % len(cleaned)]
            current = cleaned[index]
            following = cleaned[(index + 1) % len(cleaned)]
            cross = _cross(previous, current, following)
            scale = max(1.0, math.dist(previous, current) + math.dist(current, following))
            between = (
                (current[0] - previous[0]) * (current[0] - following[0])
                + (current[1] - previous[1]) * (current[1] - following[1])
            ) <= 1e-12
            if abs(cross) <= 1e-8 * scale and between:
                cleaned.pop(index)
                source_indices.pop(index)
                changed = True
                break

    if len(cleaned) < 3:
        raise ValueError("A polygon ring needs at least three distinct finite points")
    return cleaned, source_indices


def clean_ring(points: Sequence[Sequence[float]]) -> list[Point2]:
    """Return a finite ring without duplicate or redundant collinear vertices."""
    return _clean_ring_with_indices(points)[0]


def signed_area(points: Sequence[Point2]) -> float:
    return 0.5 * sum(
        points[i][0] * points[(i + 1) % len(points)][1]
        - points[(i + 1) % len(points)][0] * points[i][1]
        for i in range(len(points))
    )


def _cross(a: Point2, b: Point2, c: Point2) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _inside_triangle(p: Point2, a: Point2, b: Point2, c: Point2, eps: float = 1e-9) -> bool:
    c1, c2, c3 = _cross(a, b, p), _cross(b, c, p), _cross(c, a, p)
    return c1 >= -eps and c2 >= -eps and c3 >= -eps


def triangulate_ring(points: Sequence[Sequence[float]]) -> tuple[list[Point2], list[int]]:
    """Ear-clip a simple polygon. Returns cleaned CCW ring and triangle indices."""
    ring = clean_ring(points)
    if signed_area(ring) < 0:
        ring.reverse()
    indices = list(range(len(ring)))
    triangles: list[int] = []
    guard = 0
    max_iterations = len(indices) * len(indices)

    while len(indices) > 3 and guard < max_iterations:
        guard += 1
        ear_found = False
        for cursor in range(len(indices)):
            prev_i = indices[(cursor - 1) % len(indices)]
            curr_i = indices[cursor]
            next_i = indices[(cursor + 1) % len(indices)]
            a, b, c = ring[prev_i], ring[curr_i], ring[next_i]

            # Strictly convex ear; collinear edges are removed without emitting a triangle.
            area = _cross(a, b, c)
            if area <= 1e-8:
                if abs(area) <= 1e-8:
                    indices.pop(cursor)
                    ear_found = True
                    break
                continue

            contains_vertex = False
            for other_i in indices:
                if other_i in (prev_i, curr_i, next_i):
                    continue
                if _inside_triangle(ring[other_i], a, b, c):
                    contains_vertex = True
                    break
            if contains_vertex:
                continue

            triangles.extend((prev_i, curr_i, next_i))
            indices.pop(cursor)
            ear_found = True
            break

        if not ear_found:
            raise ValueError("Polygon could not be triangulated; it may self-intersect or be malformed")

    if len(indices) == 3:
        if _cross(ring[indices[0]], ring[indices[1]], ring[indices[2]]) > 1e-8:
            triangles.extend(indices)
        else:
            raise ValueError("Polygon collapsed to a degenerate final triangle")

    if len(triangles) != (len(ring) - 2) * 3:
        raise ValueError("Triangulation did not produce n-2 triangles")
    return ring, triangles


def _height_samples(points: Sequence[Point2], elevations_m: Sequence[float | None] | None, fallback_m: float) -> list[float]:
    if not elevations_m:
        return [float(fallback_m)] * len(points)
    values = list(elevations_m)
    if len(values) == len(points) + 1:
        values = values[:-1]
    if len(values) != len(points):
        return [float(fallback_m)] * len(points)
    result = []
    for value in values:
        if value is None or not math.isfinite(float(value)):
            result.append(float(fallback_m))
        else:
            result.append(float(value))
    return result


def _aligned_polygon_heights(
    source_points: Sequence[Sequence[float]],
    normalized_points: Sequence[Point2],
    elevations_m: Sequence[float | None] | None,
    fallback_m: float,
) -> list[float]:
    source_ring, source_indices = _clean_ring_with_indices(source_points)
    values = list(elevations_m or [])
    if not values:
        return [float(fallback_m)] * len(normalized_points)

    # Samples may correspond either to the original input (including a closing
    # duplicate) or to the already de-duplicated ring. Use source indices when
    # possible, then key by coordinate so CCW normalization cannot misalign Z.
    if len(values) == len(source_points):
        samples = {
            point: values[index]
            for point, index in zip(source_ring, source_indices)
            if index < len(values)
        }
    elif len(values) == len(source_ring):
        samples = dict(zip(source_ring, values))
    else:
        return [float(fallback_m)] * len(normalized_points)

    result: list[float] = []
    for point in normalized_points:
        value = samples.get(point)
        try:
            height = float(value) if value is not None else float(fallback_m)
        except (TypeError, ValueError):
            height = float(fallback_m)
        result.append(height if math.isfinite(height) else float(fallback_m))
    return result


def point_in_polygon(point: Point2, points: Sequence[Sequence[float]]) -> bool:
    """Boundary-inclusive point-in-polygon test for a simple ring."""
    ring = clean_ring(points)
    x, y = float(point[0]), float(point[1])
    inside = False
    previous = ring[-1]
    for current in ring:
        dx, dy = current[0] - previous[0], current[1] - previous[1]
        length_sq = dx * dx + dy * dy
        if length_sq <= 1e-12:
            distance = math.dist((x, y), previous)
        else:
            t = max(0.0, min(1.0, ((x - previous[0]) * dx + (y - previous[1]) * dy) / length_sq))
            nearest = (previous[0] + dx * t, previous[1] + dy * t)
            distance = math.dist((x, y), nearest)
        if distance <= 1e-7:
            return True
        x1, y1 = previous
        x2, y2 = current
        if (y1 > y) != (y2 > y):
            intersection_x = (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1
            if x < intersection_x:
                inside = not inside
        previous = current
    return inside


def oriented_rectangle_fits(
    points: Sequence[Sequence[float]],
    center_xy: Point2,
    length_m: float,
    width_m: float,
    yaw_degrees: float,
    sample_step_m: float = 0.35,
) -> bool:
    """Conservatively verify an oriented rectangle lies within a footprint."""
    values = (center_xy[0], center_xy[1], length_m, width_m, yaw_degrees, sample_step_m)
    if not all(math.isfinite(float(value)) for value in values):
        return False
    if length_m <= 0 or width_m <= 0 or sample_step_m <= 0:
        return False
    ring = clean_ring(points)
    angle = math.radians(yaw_degrees)
    cs, sn = math.cos(angle), math.sin(angle)
    half_length, half_width = length_m * 0.5, width_m * 0.5
    local_corners = [
        (-half_length, -half_width),
        (half_length, -half_width),
        (half_length, half_width),
        (-half_length, half_width),
    ]
    corners = [
        (
            center_xy[0] + x * cs - y * sn,
            center_xy[1] + x * sn + y * cs,
        )
        for x, y in local_corners
    ]
    if not point_in_polygon(center_xy, ring):
        return False
    for edge_index, a in enumerate(corners):
        b = corners[(edge_index + 1) % len(corners)]
        distance = math.dist(a, b)
        sample_count = max(1, int(math.ceil(distance / sample_step_m)))
        for sample_index in range(sample_count + 1):
            t = sample_index / sample_count
            sample = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            if not point_in_polygon(sample, ring):
                return False
    return True


def polygon_anchor(points: Sequence[Sequence[float]]) -> Point2:
    """Return a point inside a polygon, preferring its area centroid.

    A concave polygon's area centroid can fall outside the footprint. When that
    happens, use the centroid of the largest ear-clipped triangle, which is
    guaranteed to lie within the simple polygon.
    """
    ring, triangles = triangulate_ring(points)
    twice_area = 0.0
    centroid_x = 0.0
    centroid_y = 0.0
    for index, point in enumerate(ring):
        nxt = ring[(index + 1) % len(ring)]
        cross = point[0] * nxt[1] - nxt[0] * point[1]
        twice_area += cross
        centroid_x += (point[0] + nxt[0]) * cross
        centroid_y += (point[1] + nxt[1]) * cross

    if abs(twice_area) > 1e-9:
        candidate = (centroid_x / (3.0 * twice_area), centroid_y / (3.0 * twice_area))
        inside = False
        x, y = candidate
        previous = ring[-1]
        for current in ring:
            x1, y1 = previous
            x2, y2 = current
            if (y1 > y) != (y2 > y):
                intersection_x = (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-12) + x1
                if x < intersection_x:
                    inside = not inside
            previous = current
        if inside:
            return candidate

    largest: tuple[float, Point2] | None = None
    for index in range(0, len(triangles), 3):
        a = ring[triangles[index]]
        b = ring[triangles[index + 1]]
        c = ring[triangles[index + 2]]
        area = abs(_cross(a, b, c)) * 0.5
        candidate = ((a[0] + b[0] + c[0]) / 3.0, (a[1] + b[1] + c[1]) / 3.0)
        if largest is None or area > largest[0]:
            largest = (area, candidate)
    if largest is None:
        raise ValueError("Could not find an interior anchor for polygon")
    return largest[1]


def polygon_surface_mesh(
    points: Sequence[Sequence[float]],
    elevations_m: Sequence[float | None] | None,
    tile_origin_m: Point2,
    fallback_elevation_m: float = 0.0,
    elevation_offset_m: float = 0.0,
) -> tuple[list[Point3], list[int]]:
    ring, triangles = triangulate_ring(points)
    heights = _aligned_polygon_heights(points, ring, elevations_m, fallback_elevation_m)
    vertices = [
        (
            (point[0] - tile_origin_m[0]) * 100.0,
            (point[1] - tile_origin_m[1]) * 100.0,
            (height + elevation_offset_m) * 100.0,
        )
        for point, height in zip(ring, heights)
    ]
    return vertices, triangles


def extruded_building_mesh(
    points: Sequence[Sequence[float]],
    elevations_m: Sequence[float | None] | None,
    height_m: float,
    tile_origin_m: Point2,
    fallback_elevation_m: float = 0.0,
    doorway_edges: Sequence[tuple[int, float, float, float]] | None = None,
) -> tuple[list[Point3], list[int]]:
    """Extrude a footprint and optionally cut ground-floor doorway openings.

    doorway_edges entries are (edge_index, centre_t, width_m, height_m) on the
    normalized CCW ring. Door openings remove the wall from ground to header
    while preserving side jambs and the wall above the door.
    """
    if not math.isfinite(height_m) or height_m <= 0:
        raise ValueError("Building height must be positive and finite")
    ring, roof_triangles = triangulate_ring(points)
    heights = _aligned_polygon_heights(points, ring, elevations_m, fallback_elevation_m)
    count = len(ring)
    bottom: list[Point3] = []
    top: list[Point3] = []

    for point, elevation in zip(ring, heights):
        x = (point[0] - tile_origin_m[0]) * 100.0
        y = (point[1] - tile_origin_m[1]) * 100.0
        z = elevation * 100.0
        bottom.append((x, y, z))
        top.append((x, y, z + height_m * 100.0))

    vertices = bottom + top
    triangles: list[int] = []

    # Roof and underside caps.
    triangles.extend(index + count for index in roof_triangles)
    for index in range(0, len(roof_triangles), 3):
        a, b, c = roof_triangles[index:index + 3]
        triangles.extend((c, b, a))

    def append_quad(quad: Sequence[Point3]) -> None:
        base = len(vertices)
        vertices.extend(quad)
        triangles.extend((base, base + 1, base + 2, base, base + 2, base + 3))

    opening_map: dict[int, list[tuple[float, float, float]]] = {}
    for edge_index, center_t, width, opening_height in doorway_edges or []:
        if edge_index < 0 or edge_index >= count:
            continue
        if not all(math.isfinite(float(v)) for v in (center_t, width, opening_height)):
            continue
        if width <= 0 or opening_height <= 0:
            continue
        opening_map.setdefault(int(edge_index), []).append(
            (float(center_t), float(width), min(float(opening_height), height_m - 0.25))
        )

    # Vertical façade walls. Openings are cut at selected entrance edges.
    for index in range(count):
        nxt = (index + 1) % count
        b0, b1 = bottom[index], bottom[nxt]
        t0, t1 = top[index], top[nxt]
        edge_length = math.dist(ring[index], ring[nxt])
        openings = []
        for center_t, width, opening_height in opening_map.get(index, []):
            if edge_length <= 0.01:
                continue
            half = width / (2.0 * edge_length)
            left_t = max(0.0, center_t - half)
            right_t = min(1.0, center_t + half)
            if right_t - left_t < 0.08:
                continue
            openings.append((left_t, right_t, opening_height))
        openings.sort(key=lambda item: item[0])

        if not openings:
            triangles.extend((index, nxt, nxt + count, index, nxt + count, index + count))
            continue

        def lerp3(a: Point3, b: Point3, t: float) -> Point3:
            return (
                a[0] + (b[0] - a[0]) * t,
                a[1] + (b[1] - a[1]) * t,
                a[2] + (b[2] - a[2]) * t,
            )

        cursor = 0.0
        for left_t, right_t, opening_height in openings:
            left_t = max(cursor, left_t)
            right_t = max(left_t, right_t)
            if right_t - left_t < 0.08:
                continue
            left_bottom = lerp3(b0, b1, left_t)
            right_bottom = lerp3(b0, b1, right_t)
            left_top = lerp3(t0, t1, left_t)
            right_top = lerp3(t0, t1, right_t)
            left_door_top = (left_bottom[0], left_bottom[1], left_bottom[2] + opening_height * 100.0)
            right_door_top = (right_bottom[0], right_bottom[1], right_bottom[2] + opening_height * 100.0)

            if left_t > cursor + 1e-6:
                cursor_bottom = lerp3(b0, b1, cursor)
                cursor_top = lerp3(t0, t1, cursor)
                append_quad((cursor_bottom, left_bottom, left_top, cursor_top))

            append_quad((left_door_top, right_door_top, right_top, left_top))
            cursor = right_t

        if cursor < 1.0 - 1e-6:
            cursor_bottom = lerp3(b0, b1, cursor)
            cursor_top = lerp3(t0, t1, cursor)
            append_quad((cursor_bottom, b1, t1, cursor_top))

    return vertices, triangles


def staircase_mesh(
    center_xy_m: Point2,
    base_elevation_m: float,
    floor_height_m: float,
    run_m: float,
    width_m: float,
    steps: int,
    yaw_degrees: float,
    tile_origin_m: Point2,
) -> tuple[list[Point3], list[int]]:
    """Create one walkable stair flight, including horizontal treads and vertical risers."""
    if steps < 2 or min(floor_height_m, run_m, width_m) <= 0:
        raise ValueError("Stair dimensions and step count must be positive")
    if not all(math.isfinite(float(v)) for v in (
        *center_xy_m, base_elevation_m, floor_height_m, run_m, width_m, yaw_degrees
    )):
        raise ValueError("Stair geometry must be finite")

    vertices: list[Point3] = []
    triangles: list[int] = []
    tread = run_m / steps
    rise = floor_height_m / steps
    angle = math.radians(yaw_degrees)
    cs, sn = math.cos(angle), math.sin(angle)
    cx, cy = float(center_xy_m[0]), float(center_xy_m[1])

    def world_point(local_x: float, local_y: float, z_m: float) -> Point3:
        x = cx + local_x * cs - local_y * sn
        y = cy + local_x * sn + local_y * cs
        return (
            (x - tile_origin_m[0]) * 100.0,
            (y - tile_origin_m[1]) * 100.0,
            z_m * 100.0,
        )

    def append_quad(quad: Sequence[Point3]) -> None:
        base = len(vertices)
        vertices.extend(quad)
        triangles.extend((base, base + 1, base + 2, base, base + 2, base + 3))

    x_start = -run_m * 0.5
    half_width = width_m * 0.5
    for step_index in range(steps):
        x0 = x_start + step_index * tread
        x1 = x0 + tread
        z0 = base_elevation_m + step_index * rise
        z1 = z0 + rise

        # Horizontal tread; CCW as viewed from above.
        append_quad((
            world_point(x0, -half_width, z1),
            world_point(x1, -half_width, z1),
            world_point(x1, half_width, z1),
            world_point(x0, half_width, z1),
        ))

        # Vertical riser at the next step edge.
        append_quad((
            world_point(x1, -half_width, z0),
            world_point(x1, half_width, z0),
            world_point(x1, half_width, z1),
            world_point(x1, -half_width, z1),
        ))

    return vertices, triangles


def road_strip_mesh(
    path: Sequence[Sequence[float]],
    elevations_m: Sequence[float | None] | None,
    width_m: float,
    tile_origin_m: Point2,
    fallback_elevation_m: float = 0.0,
    lateral_offset_m: float = 0.0,
    vertical_offset_m: float = 0.04,
) -> tuple[list[Point3], list[int]]:
    if not math.isfinite(width_m) or width_m <= 0:
        raise ValueError("Road width must be positive and finite")
    points = [(float(p[0]), float(p[1])) for p in path if len(p) >= 2]
    if len(points) < 2:
        return [], []
    if elevations_m and len(elevations_m) == len(points) + 1:
        elevations_m = elevations_m[:-1]
    heights = _height_samples(points, elevations_m, fallback_elevation_m)

    vertices: list[Point3] = []
    triangles: list[int] = []
    half_width = width_m * 0.5
    for i in range(len(points) - 1):
        a, b = points[i], points[i + 1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if length < 0.25:
            continue
        px, py = -dy / length, dx / length
        ox, oy = px * lateral_offset_m, py * lateral_offset_m
        p1l = (a[0] + ox + px * half_width, a[1] + oy + py * half_width)
        p1r = (a[0] + ox - px * half_width, a[1] + oy - py * half_width)
        p2l = (b[0] + ox + px * half_width, b[1] + oy + py * half_width)
        p2r = (b[0] + ox - px * half_width, b[1] + oy - py * half_width)
        z1 = heights[i] + vertical_offset_m
        z2 = heights[i + 1] + vertical_offset_m
        base = len(vertices)
        vertices.extend([
            ((p1l[0] - tile_origin_m[0]) * 100.0, (p1l[1] - tile_origin_m[1]) * 100.0, z1 * 100.0),
            ((p1r[0] - tile_origin_m[0]) * 100.0, (p1r[1] - tile_origin_m[1]) * 100.0, z1 * 100.0),
            ((p2r[0] - tile_origin_m[0]) * 100.0, (p2r[1] - tile_origin_m[1]) * 100.0, z2 * 100.0),
            ((p2l[0] - tile_origin_m[0]) * 100.0, (p2l[1] - tile_origin_m[1]) * 100.0, z2 * 100.0),
        ])
        triangles.extend((base, base + 1, base + 2, base, base + 2, base + 3))
    return vertices, triangles


def tile_key(x_m: float, y_m: float, tile_size_m: float = 256.0) -> tuple[int, int]:
    if tile_size_m <= 0:
        raise ValueError("Tile size must be positive")
    return math.floor(x_m / tile_size_m), math.floor(y_m / tile_size_m)



def _clip_triangle_polygon_to_tile(
    polygon: Sequence[Point3],
    left: float,
    bottom: float,
    right: float,
    top: float,
    epsilon: float = 1e-9,
) -> list[Point3]:
    """Clip a triangle polygon in XY while linearly interpolating its Z values."""
    result = list(polygon)
    planes = (
        (0, left, True),
        (0, right, False),
        (1, bottom, True),
        (1, top, False),
    )
    for axis, boundary, keep_greater in planes:
        if not result:
            break
        clipped: list[Point3] = []
        previous = result[-1]
        previous_inside = (
            previous[axis] >= boundary - epsilon
            if keep_greater
            else previous[axis] <= boundary + epsilon
        )
        for current in result:
            current_inside = (
                current[axis] >= boundary - epsilon
                if keep_greater
                else current[axis] <= boundary + epsilon
            )
            if current_inside != previous_inside:
                delta = current[axis] - previous[axis]
                if abs(delta) > 1e-15:
                    t = (boundary - previous[axis]) / delta
                    clipped.append((
                        previous[0] + (current[0] - previous[0]) * t,
                        previous[1] + (current[1] - previous[1]) * t,
                        previous[2] + (current[2] - previous[2]) * t,
                    ))
            if current_inside:
                clipped.append(current)
            previous = current
            previous_inside = current_inside

        result = []
        for point in clipped:
            if not result or math.dist(result[-1], point) > 1e-8:
                result.append(point)
        if len(result) > 1 and math.dist(result[0], result[-1]) <= 1e-8:
            result.pop()
    return result


def _max_intersected_tile(value: float, minimum: float, tile_size_m: float) -> int:
    """Avoid creating a duplicate zero-width neighbor when a bbox ends on a grid line."""
    scaled = value / tile_size_m
    nearest = round(scaled)
    if value > minimum + 1e-9 and abs(scaled - nearest) <= 1e-10:
        return int(nearest) - 1
    return math.floor(scaled)


def _triangle_area_3d_m2(a: Point3, b: Point3, c: Point3) -> float:
    ux, uy, uz = b[0] - a[0], b[1] - a[1], (b[2] - a[2]) / 100.0
    vx, vy, vz = c[0] - a[0], c[1] - a[1], (c[2] - a[2]) / 100.0
    cross_x = uy * vz - uz * vy
    cross_y = uz * vx - ux * vz
    cross_z = ux * vy - uy * vx
    return 0.5 * math.sqrt(cross_x * cross_x + cross_y * cross_y + cross_z * cross_z)


def clip_triangle_mesh_to_bounds(
    vertices: Sequence[Point3],
    triangles: Sequence[int],
    source_tile_origin_m: Point2,
    bounds_m: dict[str, float],
) -> tuple[list[Point3], list[int], dict[str, int]]:
    """Clip a tile-local triangle mesh to a projected-metre rectangle.

    Input XY vertices are centimetres relative to source_tile_origin_m; Z is
    absolute centimetres. The output keeps the same coordinate frame. Clipping
    interpolates Z on every new boundary vertex, including vertical surfaces.
    """
    if len(source_tile_origin_m) < 2 or not all(
        math.isfinite(float(value)) for value in source_tile_origin_m[:2]
    ):
        raise ValueError("Source tile origin must contain finite XY coordinates")
    if not isinstance(bounds_m, dict):
        raise ValueError("World clip bounds must be a bounds object")
    keys = ("min_x_m", "min_y_m", "max_x_m", "max_y_m")
    if not all(key in bounds_m and math.isfinite(float(bounds_m[key])) for key in keys):
        raise ValueError("World clip bounds must contain four finite values")
    left, bottom, right, top = (float(bounds_m[key]) for key in keys)
    if left >= right or bottom >= top:
        raise ValueError("World clip bounds must have positive width and height")
    if len(triangles) % 3:
        raise ValueError("Triangle index array length must be divisible by three")

    source_x, source_y = float(source_tile_origin_m[0]), float(source_tile_origin_m[1])
    world_vertices: list[Point3] = []
    for vertex in vertices:
        if len(vertex) < 3 or not all(math.isfinite(float(value)) for value in vertex[:3]):
            raise ValueError("Mesh vertices must contain finite XYZ coordinates")
        world_vertices.append((
            source_x + float(vertex[0]) / 100.0,
            source_y + float(vertex[1]) / 100.0,
            float(vertex[2]),
        ))

    output_vertices: list[Point3] = []
    output_triangles: list[int] = []
    lookup: dict[tuple[float, float, float], int] = {}
    stats = {
        "input_triangles": len(triangles) // 3,
        "output_triangles": 0,
        "clipped_input_triangles": 0,
        "dropped_outside_triangles": 0,
        "dropped_degenerate_triangles": 0,
    }

    def append_vertex(point: Point3) -> int:
        x = min(max(point[0], left), right)
        y = min(max(point[1], bottom), top)
        local = ((x - source_x) * 100.0, (y - source_y) * 100.0, point[2])
        key = tuple(round(value, 4) for value in local)
        if key not in lookup:
            lookup[key] = len(output_vertices)
            output_vertices.append(local)
        return lookup[key]

    for offset in range(0, len(triangles), 3):
        try:
            indices = [int(triangles[offset + index]) for index in range(3)]
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Triangle indices must be integers") from exc
        if any(index < 0 or index >= len(world_vertices) for index in indices):
            raise ValueError("Triangle index references a missing mesh vertex")

        triangle = [world_vertices[index] for index in indices]
        clipped = _clip_triangle_polygon_to_tile(triangle, left, bottom, right, top)
        if len(clipped) < 3:
            stats["dropped_outside_triangles"] += 1
            continue

        changed = len(clipped) != 3 or any(
            math.dist(clipped[index], triangle[index]) > 1e-7 for index in range(3)
        )
        if changed:
            stats["clipped_input_triangles"] += 1

        anchor = clipped[0]
        emitted = 0
        for point_index in range(1, len(clipped) - 1):
            b, c = clipped[point_index], clipped[point_index + 1]
            if _triangle_area_3d_m2(anchor, b, c) <= 1e-10:
                continue
            output_triangles.extend((append_vertex(anchor), append_vertex(b), append_vertex(c)))
            emitted += 1
            stats["output_triangles"] += 1
        if emitted == 0:
            stats["dropped_degenerate_triangles"] += 1

    return output_vertices, output_triangles, stats


def split_triangle_mesh_by_tiles(
    vertices: Sequence[Point3],
    triangles: Sequence[int],
    tile_size_m: float,
    source_tile_origin_m: Point2,
    max_tiles_per_triangle: int = 4096,
) -> tuple[dict[tuple[int, int], dict[str, list]], dict[str, int]]:
    """Split a tile-local triangle mesh into strictly bounded World Partition cells.

    Input XY vertices are centimetres relative to source_tile_origin_m; Z is
    absolute centimetres. Output XY is centimetres relative to each destination
    tile origin. Clipping is performed in projected metres and interpolates Z,
    so roads, roofs, vertical walls, stairs and props share one safe path.
    """
    if not math.isfinite(float(tile_size_m)) or tile_size_m <= 0:
        raise ValueError("Tile size must be positive and finite")
    if len(source_tile_origin_m) < 2 or not all(
        math.isfinite(float(value)) for value in source_tile_origin_m[:2]
    ):
        raise ValueError("Source tile origin must contain finite XY coordinates")
    if len(triangles) % 3:
        raise ValueError("Triangle index array length must be divisible by three")
    if max_tiles_per_triangle < 1:
        raise ValueError("max_tiles_per_triangle must be positive")

    source_x, source_y = float(source_tile_origin_m[0]), float(source_tile_origin_m[1])
    world_vertices: list[Point3] = []
    for vertex in vertices:
        if len(vertex) < 3 or not all(math.isfinite(float(value)) for value in vertex[:3]):
            raise ValueError("Mesh vertices must contain finite XYZ coordinates")
        world_vertices.append((
            source_x + float(vertex[0]) / 100.0,
            source_y + float(vertex[1]) / 100.0,
            float(vertex[2]),
        ))

    output: dict[tuple[int, int], dict[str, list]] = {}
    lookup: dict[tuple[int, int], dict[tuple[float, float, float], int]] = {}
    stats = {
        "input_triangles": len(triangles) // 3,
        "output_triangles": 0,
        "split_input_triangles": 0,
        "dropped_degenerate_triangles": 0,
        "max_tiles_per_triangle": 0,
    }

    def append_vertex(tile_key_value: tuple[int, int], point: Point3) -> int:
        tx, ty = tile_key_value
        origin_x, origin_y = tx * tile_size_m, ty * tile_size_m
        local = (
            (min(max(point[0], origin_x), origin_x + tile_size_m) - origin_x) * 100.0,
            (min(max(point[1], origin_y), origin_y + tile_size_m) - origin_y) * 100.0,
            point[2],
        )
        key = tuple(round(value, 4) for value in local)
        bucket = output.setdefault(tile_key_value, {"vertices": [], "triangles": []})
        indices = lookup.setdefault(tile_key_value, {})
        if key not in indices:
            indices[key] = len(bucket["vertices"])
            bucket["vertices"].append(local)
        return indices[key]

    for offset in range(0, len(triangles), 3):
        try:
            indices = [int(triangles[offset + index]) for index in range(3)]
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("Triangle indices must be integers") from exc
        if any(index < 0 or index >= len(world_vertices) for index in indices):
            raise ValueError("Triangle index references a missing mesh vertex")

        triangle = [world_vertices[index] for index in indices]
        min_x = min(point[0] for point in triangle)
        max_x = max(point[0] for point in triangle)
        min_y = min(point[1] for point in triangle)
        max_y = max(point[1] for point in triangle)
        tx_min = math.floor(min_x / tile_size_m)
        ty_min = math.floor(min_y / tile_size_m)
        tx_max = _max_intersected_tile(max_x, min_x, tile_size_m)
        ty_max = _max_intersected_tile(max_y, min_y, tile_size_m)
        tile_count = (tx_max - tx_min + 1) * (ty_max - ty_min + 1)
        if tile_count < 1:
            raise ValueError("Mesh triangle produced an invalid tile range")
        if tile_count > max_tiles_per_triangle:
            raise ValueError(
                "Mesh triangle spans too many World Partition tiles: "
                + str(tile_count)
            )
        stats["max_tiles_per_triangle"] = max(stats["max_tiles_per_triangle"], tile_count)

        touched_tiles = 0
        for tx in range(tx_min, tx_max + 1):
            for ty in range(ty_min, ty_max + 1):
                left, bottom = tx * tile_size_m, ty * tile_size_m
                right, top = left + tile_size_m, bottom + tile_size_m
                clipped = _clip_triangle_polygon_to_tile(
                    triangle, left, bottom, right, top
                )
                if len(clipped) < 3:
                    continue

                tile_key_value = (tx, ty)
                emitted_here = 0
                anchor = clipped[0]
                for point_index in range(1, len(clipped) - 1):
                    b, c = clipped[point_index], clipped[point_index + 1]
                    if _triangle_area_3d_m2(anchor, b, c) <= 1e-10:
                        continue
                    out = output.setdefault(
                        tile_key_value, {"vertices": [], "triangles": []}
                    )
                    triangle_indices = (
                        append_vertex(tile_key_value, anchor),
                        append_vertex(tile_key_value, b),
                        append_vertex(tile_key_value, c),
                    )
                    out["triangles"].extend(triangle_indices)
                    emitted_here += 1
                    stats["output_triangles"] += 1
                if emitted_here:
                    touched_tiles += 1

        if touched_tiles > 1:
            stats["split_input_triangles"] += 1
        if touched_tiles == 0:
            stats["dropped_degenerate_triangles"] += 1

    # Drop empty buckets defensively; their absence is useful to the caller.
    output = {
        key: value for key, value in output.items()
        if len(value["vertices"]) >= 3 and len(value["triangles"]) >= 3
    }
    return output, stats


def split_mesh_into_batches(
    vertices: Sequence[Point3],
    triangles: Sequence[int],
    max_vertices: int = 120_000,
    max_triangles: int = 100_000,
) -> list[tuple[list[Point3], list[int]]]:
    """Split a mesh into bounded triangle batches without changing topology/order.

    Vertices are remapped per batch, so every emitted batch is self-contained
    and can be submitted as one ProceduralMeshComponent section/actor.
    """
    if max_vertices < 3 or max_triangles < 1:
        raise ValueError("Mesh batch limits must allow at least one triangle")
    if len(triangles) % 3:
        raise ValueError("Triangle index array length must be divisible by three")

    batches: list[tuple[list[Point3], list[int]]] = []
    batch_vertices: list[Point3] = []
    batch_triangles: list[int] = []
    remap: dict[int, int] = {}

    def flush() -> None:
        nonlocal batch_vertices, batch_triangles, remap
        if batch_triangles:
            batches.append((batch_vertices, batch_triangles))
        batch_vertices = []
        batch_triangles = []
        remap = {}

    for offset in range(0, len(triangles), 3):
        source_indices = []
        for position in range(3):
            raw_index = triangles[offset + position]
            try:
                index = int(raw_index)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("Triangle indices must be integers") from exc
            if index < 0 or index >= len(vertices):
                raise ValueError("Triangle index references a missing mesh vertex")
            source_indices.append(index)

        unique_new = {index for index in source_indices if index not in remap}
        if len(unique_new) > max_vertices:
            raise ValueError("A single triangle exceeds the mesh vertex batch limit")
        if batch_triangles and (
            len(batch_triangles) // 3 >= max_triangles
            or len(batch_vertices) + len(unique_new) > max_vertices
        ):
            flush()

        for source_index in source_indices:
            if source_index not in remap:
                point = vertices[source_index]
                if len(point) < 3 or not all(
                    math.isfinite(float(value)) for value in point[:3]
                ):
                    raise ValueError("Mesh vertices must contain finite XYZ coordinates")
                remap[source_index] = len(batch_vertices)
                batch_vertices.append((
                    float(point[0]), float(point[1]), float(point[2])
                ))
            batch_triangles.append(remap[source_index])

    flush()
    return batches

def merge_mesh(
    target_vertices: list[Point3],
    target_triangles: list[int],
    vertices: Iterable[Point3],
    triangles: Sequence[int],
) -> None:
    base = len(target_vertices)
    incoming = list(vertices)
    target_vertices.extend(incoming)
    target_triangles.extend(base + int(index) for index in triangles)
