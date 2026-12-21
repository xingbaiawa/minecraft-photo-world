"""Estimate a level-roll camera from image lines and independent world landmarks."""
import argparse
import json
import math
import sys
from itertools import combinations
from pathlib import Path
from statistics import median
sys.path.insert(0, str(Path(__file__).resolve().parent))
from fuse import numeric, require


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def delta(a, b):
    return [x-y for x, y in zip(a, b)]


def basis(cam):
    w, h = cam["size"]
    yaw, pitch = map(math.radians, (cam["yaw"], cam["down"]))
    s, c = math.sin(yaw), math.cos(yaw)
    a, b = math.sin(pitch), math.cos(pitch)
    return (w/2, h/2, w/2/math.tan(math.radians(cam["hfov"])/2),
            (c, 0, -s), (-s*a, -b, -c*a), (s*b, -a, c*b))


def project(cam, point):
    u, v, f, right, down, forward = basis(cam)
    rel = delta(point, cam["eye"])
    depth = dot(forward, rel)
    if depth <= 1e-7:
        return None
    return [u+f*dot(right, rel)/depth, v+f*dot(down, rel)/depth]


def ray(cam, uv):
    u, v, f, right, down, forward = basis(cam)
    return [z + (uv[0]-u)*x/f + (uv[1]-v)*y/f
            for x, y, z in zip(right, down, forward)]


def on_plane(cam, uv, axis, value):
    i = "xyz".index(axis)
    r = ray(cam, uv)
    require(abs(r[i]) > 1e-7, "Ray parallel to plane")
    t = (value-cam["eye"][i])/r[i]
    require(t > 0, "Plane behind camera")
    return [x+t*y for x, y in zip(cam["eye"], r)]


def pixel(p, size):
    require(numeric(p, 2) and all(0 <= x <= lim for x, lim in zip(p, size)), "Invalid pixel")
    return p


def vanishing(segments, size, tolerance):
    # Lines have unit normals. Residuals measure angular misalignment across
    # the marked length in pixels, even for very distant vanishing points.
    lines = []
    for start, end in segments:
        x, y = pixel(start, size)
        dx, dy = delta(pixel(end, size), start)
        length = math.hypot(dx, dy)
        require(length >= max(6, 4*tolerance), "Use longer axis segments")
        a, b = -dy/length, dx/length
        c = -a*x-b*y
        for d, e, g, *_ in lines:
            require(abs(a*e-b*d) > 1e-7 or abs(d*x+e*y+g) > .1,
                    "Repeated collinear segment")
        lines.append((a, b, c, length, x+dx/2, y+dy/2))
    require(2 <= len(lines) <= 64, "Use 2 to 64 lines per axis")
    def residuals(x, y):
        return [abs(a*x+b*y+c)*length/max(1, math.hypot(x-u, y-v))
                for a, b, c, length, u, v in lines]
    fits = []
    for first, second in combinations(lines, 2):
        a, b, c = first[:3]
        d, e, g = second[:3]
        det = a*e-b*d
        if abs(det) < .01:
            continue
        x, y = (b*g-c*e)/det, (c*d-a*g)/det
        err = residuals(x, y)
        fits.append((sum(r > tolerance for r in err), median(err), x, y))
    require(fits, "Nearly parallel lines. Supply measured yaw, down and hfov instead.")
    bad, _, x, y = min(fits)
    require(bad*2 < len(lines), "No majority vanishing point")
    for _ in range(3):
        aa = ab = bb = ac = bc = 0.
        for row, err in zip(lines, residuals(x, y)):
            a, b, c, length, u, v = row
            if err > tolerance:
                continue
            w = length**2 / max(1, (x-u)**2+(y-v)**2)
            aa += w*a*a
            ab += w*a*b
            bb += w*b*b
            ac += w*a*c
            bc += w*b*c
        det = aa*bb-ab*ab
        require(det > 1e-10*(aa+bb)**2, "Unstable vanishing point")
        x, y = (ab*bc-bb*ac)/det, (ab*ac-aa*bc)/det
    errors = residuals(x, y)
    require(sum(e <= tolerance for e in errors)*2 > len(lines), "Inconsistent vanishing lines")
    return dict(uv=[x, y], errors_px=errors, inliers=sum(e <= tolerance for e in errors))


def orientation(data, tolerance):
    size = data["size"]
    require(numeric(size, 2) and all(type(v) is int and v > 0 for v in size), "Image size in pixels required")
    if "angles" in data:
        ang = data["angles"]
        values = [ang[k] for k in ("yaw", "down", "hfov")]
        require(numeric(values, 3) and abs(values[1]) < 90 and 1 < values[2] < 178, "Invalid angles")
        return dict(size=size, yaw=values[0], down=values[1], hfov=values[2]), {}
    vp = {axis: vanishing(data["lines"][axis], size, tolerance) for axis in ("x", "z")}
    x, y1 = vp["x"]["uv"]
    z, y2 = vp["z"]["uv"]
    w, h = size
    require(abs(y1-y2) <= max(4*tolerance, h*.035), "Horizons disagree. Check roll and axis labels.")
    horizon = (y1+y2-h)/2
    f2 = -(x-w/2)*(z-w/2)-horizon**2
    require(f2 > 0, "Horizontal axes must be perpendicular")
    f = math.sqrt(f2)
    down = math.atan2(-horizon, f)
    yaw = math.degrees(math.atan2((w/2-z)*math.cos(down), f))
    sign = data.get("forward_z", 1)
    require(sign in (-1, 1), "forward_z must be 1 or -1")
    if sign < 0:
        yaw += 180
    hfov = math.degrees(2*math.atan2(w/2, f))
    require(1 < hfov < 178, "Implausible field of view")
    return dict(size=size, yaw=yaw, down=math.degrees(down), hfov=hfov), vp


def intersection(cam, rows):
    # Least squares intersection of the lines through known 3D controls.
    matrix = [[0.]*4 for _ in range(3)]
    for row in rows:
        r = ray(cam, row["uv"])
        n = dot(r, r)
        for i in range(3):
            for j in range(3):
                w = (i == j)-r[i]*r[j]/n
                matrix[i][j] += w
                matrix[i][3] += w*row["xyz"][j]
    for i in range(3):
        k = max(range(i, 3), key=lambda j: abs(matrix[j][i]))
        matrix[i], matrix[k] = matrix[k], matrix[i]
        d = matrix[i][i]
        if abs(d) < len(rows)*1e-5:
            return None
        matrix[i] = [v/d for v in matrix[i]]
        for j in range(3):
            if i != j:
                matrix[j] = [x-y*matrix[j][i] for x, y in zip(matrix[j], matrix[i])]
    return [row[3] for row in matrix]


def fit(data):
    tol = data.get("tolerance_px", 4)
    require(numeric([tol], 1) and tol > 0, "Positive pixel tolerance required")
    cam, vp = orientation(data, tol)
    controls = data["controls"]
    checks = data.get("checks", [])
    require(2 <= len(controls) <= 64, "Use 2 to 64 world controls")
    ids, points, pixels = set(), set(), set()
    for r in controls+checks:
        pixel(r["uv"], cam["size"])
        require(numeric(r["xyz"], 3) and r["id"] and r["id"] not in ids and
                tuple(r["xyz"]) not in points and tuple(r["uv"]) not in pixels,
                "Reuse of a control or check point")
        ids.add(r["id"])
        points.add(tuple(r["xyz"]))
        pixels.add(tuple(r["uv"]))

    def errors(eye, rows):
        cam["eye"] = eye
        results = []
        for r in rows:
            p = project(cam, r["xyz"])
            results.append(math.dist(p, r["uv"]) if p else math.inf)
        return results

    candidates = []
    for pair in combinations(controls, 2):
        eye = intersection(cam, pair)
        if eye is not None:
            e = errors(eye, controls)
            candidates.append((sum(x > tol for x in e), median(e), eye))
    require(candidates, "Need spread-out controls")
    _, _, eye = min(candidates)
    e = errors(eye, controls)
    good = [r for r, x in zip(controls, e) if x <= tol]
    require(len(good) >= 2 and 2*len(good) > len(controls), "No consistent camera position")
    eye = intersection(cam, good)
    require(eye is not None, "Degenerate camera position")
    e, test = errors(eye, controls), errors(eye, checks)
    require(sum(x <= tol for x in e)*2 > len(e), "Unstable position")
    def report(rows, values):
        return {r["id"]: round(v, 4) if math.isfinite(v) else None for r, v in zip(rows, values)}
    status = "unchecked" if not checks else ("passed" if max(test) <= tol else "failed")
    cam["fit"] = dict(status=status, vanishing=vp, controls_px=report(controls, e),
                      checks_px=report(checks, test), tolerance_px=tol,
                      outliers=[r["id"] for r, v in zip(controls, e) if v > tol])
    queries = {}
    for name, q in data.get("queries", {}).items():
        u, v = pixel(q["uv"], cam["size"])
        axis, at = q["plane"]
        require(axis in ("x", "y", "z") and numeric([at], 1), "Expected plane axis and coordinate")
        try:
            point = on_plane(cam, (u, v), axis, at)
            spread = max(math.dist(point, on_plane(cam, (u+i, v+j), axis, at))
                         for i in (-tol, tol) for j in (-tol, tol))
            queries[name] = dict(xyz=[round(x, 4) for x in point], sensitivity=round(spread, 4))
        except ValueError:
            queries[name] = {"reason": "unstable_ray"}
    cam["queries"] = queries
    return cam


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = fit(json.loads(args.input.read_text(encoding="utf-8-sig")))
    with args.output.open("x", encoding="utf8") as file:
        json.dump(result, file, indent=2, ensure_ascii=False, allow_nan=False)
    print(result["fit"]["status"], result["fit"]["checks_px"])
