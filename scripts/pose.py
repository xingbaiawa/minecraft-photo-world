"""通过两组水平线和控制点估计相机位置及视角。"""

import argparse
import math
import sys
from itertools import combinations
from pathlib import Path
from statistics import median

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_io import Check, IsNumberList, ReadJSON, WriteJSON


def dotProduct(a, b):
	return sum(x * y for x, y in zip(a, b))


def vectorDelta(a, b):
	return [x - y for x, y in zip(a, b)]


def HorizontalSign(cam):
	"""返回相机画面水平轴的镜像符号。"""
	mirror = cam.get("mirror_x", False)
	Check(type(mirror) is bool, "水平镜像标志应为布尔值")
	return -1 if mirror else 1


def OrthoWidth(cam):
	"""读取可选的正交画面宽度。"""
	if "ortho_width" not in cam:
		return None
	width = cam["ortho_width"]
	Check(IsNumberList([width], 1) and width > 0 and "hfov" not in cam, "正交宽度应为正数，不能同时指定视场角")
	return width


def ImageFrame(cam):
	"""图像主点用画幅比例表示，横滚按画面顺时针计。"""
	u, v = cam.get("principal", [0.5, 0.5])
	angle = cam.get("roll", 0)
	Check(IsNumberList([u, v, angle], 3) and abs(angle) <= 180, "主点或横滚角无效")
	w, h = cam["size"]
	r = math.radians(angle)
	return u * w, v * h, math.cos(r), math.sin(r)


def cameraAxes(cam):
	w, h = cam["size"]
	yaw, pitch = map(math.radians, (cam["yaw"], cam["down"]))
	s, c = math.sin(yaw), math.cos(yaw)
	a, b = math.sin(pitch), math.cos(pitch)
	sign = HorizontalSign(cam)
	span = OrthoWidth(cam)
	u, v, cr, sr = ImageFrame(cam)
	return (
		u,
		v,
		w / span if span else w / 2 / math.tan(math.radians(cam["hfov"]) / 2),
		(cr * sign * c + sr * s * a, sr * b, -cr * sign * s + sr * c * a),
		(sr * sign * c - cr * s * a, -cr * b, -sr * sign * s - cr * c * a),
		(s * b, -a, c * b),
	)


def ProjectPoint(cam, point):
	"""将世界坐标投影到相机像素坐标。"""
	u, v, f, right, down, forward = cameraAxes(cam)
	rel = vectorDelta(point, cam["eye"])
	depth = dotProduct(forward, rel)
	if depth <= 1e-7:
		return None
	scale = f if OrthoWidth(cam) else f / depth
	return [u + scale * dotProduct(right, rel), v + scale * dotProduct(down, rel)]


def CameraRay(cam, uv):
	"""返回像素对应的世界射线原点和方向。"""
	if not OrthoWidth(cam):
		return cam["eye"], pixelRay(cam, uv)
	u, v, f, right, down, forward = cameraAxes(cam)
	dx, dy = (uv[0] - u) / f, (uv[1] - v) / f
	origin = [z + dx * x + dy * y for x, y, z in zip(right, down, cam["eye"])]
	return origin, forward


def pixelRay(cam, uv):
	u, v, f, right, down, forward = cameraAxes(cam)
	if OrthoWidth(cam):
		return forward
	return [z + (uv[0] - u) * x / f + (uv[1] - v) * y / f for x, y, z in zip(right, down, forward)]


def Calibrated(cam):
	"""判断相机是否通过独立控制点校准。"""
	if "fit" in cam:
		return cam["fit"].get("status") == "passed"
	return cam.get("calibrated") is True


def intersectPlane(cam, uv, axis, value):
	i = "xyz".index(axis)
	eye, r = CameraRay(cam, uv)
	Check(abs(r[i]) > 1e-7, "射线与平面平行")
	t = (value - eye[i]) / r[i]
	Check(t > 0, "平面位于相机后方")
	return [x + t * y for x, y in zip(eye, r)]


def PixelPos(p, size):
	"""检查像素坐标是否位于原图范围内。"""
	Check(IsNumberList(p, 2) and all(0 <= x <= lim for x, lim in zip(p, size)), "像素坐标无效")
	return p


def vanishingPoint(segments, size, tolerance):
	# 直线法向量已归一化，残差按标注线段的像素长度换算。
	lines = []
	for start, end in segments:
		x, y = PixelPos(start, size)
		dx, dy = vectorDelta(PixelPos(end, size), start)
		length = math.hypot(dx, dy)
		Check(length >= max(6, 4 * tolerance), "用于定轴的线段过短")
		a, b = -dy / length, dx / length
		c = -a * x - b * y
		for d, e, g, *_ in lines:
			Check(abs(a * e - b * d) > 1e-7 or abs(d * x + e * y + g) > 0.1, "存在重复的共线线段")
		lines.append((a, b, c, length, x + dx / 2, y + dy / 2))
	Check(2 <= len(lines) <= 64, "每个轴需要 2 到 64 条线段")

	def lineErrors(x, y):
		return [
			abs(a * x + b * y + c) * length / max(1, math.hypot(x - u, y - v))
			for a, b, c, length, u, v in lines
		]

	fits = []
	for first, second in combinations(lines, 2):
		a, b, c = first[:3]
		d, e, g = second[:3]
		det = a * e - b * d
		if abs(det) < 0.01:
			continue
		x, y = (b * g - c * e) / det, (c * d - a * g) / det
		err = lineErrors(x, y)
		fits.append((sum(r > tolerance for r in err), median(err), x, y))
	Check(fits, "线段近乎平行，请提供实测 yaw、down 和 hfov")
	bad, _, x, y = min(fits)
	Check(bad * 2 < len(lines), "消失点未获得多数线段支持")
	for _ in range(3):
		aa = ab = bb = ac = bc = 0.0
		for row, err in zip(lines, lineErrors(x, y)):
			a, b, c, length, u, v = row
			if err > tolerance:
				continue
			w = length**2 / max(1, (x - u) ** 2 + (y - v) ** 2)
			aa += w * a * a
			ab += w * a * b
			bb += w * b * b
			ac += w * a * c
			bc += w * b * c
		det = aa * bb - ab * ab
		Check(det > 1e-10 * (aa + bb) ** 2, "消失点不稳定")
		x, y = (ab * bc - bb * ac) / det, (ab * ac - aa * bc) / det
	errors = lineErrors(x, y)
	Check(sum(e <= tolerance for e in errors) * 2 > len(lines), "消失线方向不一致")
	return {"uv": [x, y], "errors_px": errors, "inliers": sum(e <= tolerance for e in errors)}


def resolveAngles(data, tolerance):
	size = data["size"]
	Check(IsNumberList(size, 2) and all(type(v) is int and v > 0 for v in size), "缺少有效的图像像素尺寸")
	frame = {k: data[k] for k in ("principal", "roll") if k in data}
	u, v, cr, sr = ImageFrame(data)
	if "angles" in data:
		ang = data["angles"]
		values = [ang[k] for k in ("yaw", "down", "hfov")]
		Check(IsNumberList(values, 3) and abs(values[1]) < 90 and 1 < values[2] < 178, "相机角度无效")
		return {"size": size, "yaw": values[0], "down": values[1], "hfov": values[2], **frame}, {}
	vp = {axis: vanishingPoint(data["lines"][axis], size, tolerance) for axis in ("x", "z")}
	x, y1 = vp["x"]["uv"]
	z, y2 = vp["z"]["uv"]
	w, h = size
	if data.get("fit_roll"):
		Check("roll" not in data and abs(x - z) > tolerance, "自动横滚需要两个分离的消失点")
		frame["roll"] = math.degrees(math.atan((y1 - y2) / (x - z)))
		_, _, cr, sr = ImageFrame(dict(data, **frame))
	x, y1 = cr * (x - u) + sr * (y1 - v), cr * (y1 - v) - sr * (x - u)
	z, y2 = cr * (z - u) + sr * (y2 - v), cr * (y2 - v) - sr * (z - u)
	Check(abs(y1 - y2) <= max(4 * tolerance, h * 0.035), "两组地平线不一致，请核对横滚角和坐标轴")
	horizon = (y1 + y2) / 2
	f2 = -x * z - horizon**2
	Check(f2 > 0, "两条水平轴应互相垂直")
	f = math.sqrt(f2)
	down = math.atan2(-horizon, f)
	yaw = math.degrees(math.atan2(HorizontalSign(data) * -z * math.cos(down), f))
	sign = data.get("forward_z", 1)
	Check(sign in (-1, 1), "forward_z 只能是 1 或 -1")
	if sign < 0:
		yaw += 180
	hfov = math.degrees(2 * math.atan2(w / 2, f))
	Check(1 < hfov < 178, "视场角超出合理范围")
	return {"size": size, "yaw": yaw, "down": math.degrees(down), "hfov": hfov, **frame}, vp


def intersectRays(cam, rows):
	return RayIntersection([(row["xyz"], pixelRay(cam, row["uv"])) for row in rows])


def RayIntersection(rays):
	"""最小化交点到各条直线的距离平方和，退化时返回空值。"""
	matrix = [[0.0] * 4 for _ in range(3)]
	for point, r in rays:
		n = dotProduct(r, r)
		for i in range(3):
			for j in range(3):
				w = (i == j) - r[i] * r[j] / n
				matrix[i][j] += w
				matrix[i][3] += w * point[j]
	for i in range(3):
		k = max(range(i, 3), key=lambda j: abs(matrix[j][i]))
		matrix[i], matrix[k] = matrix[k], matrix[i]
		d = matrix[i][i]
		if abs(d) < max(1, len(rays)) * 1e-5:
			return None
		matrix[i] = [v / d for v in matrix[i]]
		for j in range(3):
			if i != j:
				matrix[j] = [x - y * matrix[j][i] for x, y in zip(matrix[j], matrix[i])]
	return [row[3] for row in matrix]


def FitCamera(data):
	"""从消失线、控制点和预留点估算相机。"""
	tol = data.get("tolerance_px", 4)
	Check(IsNumberList([tol], 1) and tol > 0, "像素容差必须为正数")
	Check(OrthoWidth(data) is None, "正交图请用已知跨度和朝向配置相机")
	cam, vp = resolveAngles(data, tol)
	if HorizontalSign(data) < 0:
		cam["mirror_x"] = True
	controls = data["controls"]
	checks = data.get("checks", [])
	Check(2 <= len(controls) <= 64, "需要 2 到 64 个世界坐标控制点")
	ids, points, pixels = set(), set(), set()
	for r in controls + checks:
		PixelPos(r["uv"], cam["size"])
		Check(
			IsNumberList(r["xyz"], 3)
			and r["id"]
			and r["id"] not in ids
			and tuple(r["xyz"]) not in points
			and tuple(r["uv"]) not in pixels,
			"控制点或检查点重复",
		)
		ids.add(r["id"])
		points.add(tuple(r["xyz"]))
		pixels.add(tuple(r["uv"]))

	def errors(eye, rows):
		cam["eye"] = eye
		results = []
		for r in rows:
			p = ProjectPoint(cam, r["xyz"])
			results.append(math.dist(p, r["uv"]) if p else math.inf)
		return results

	candidates = []
	for pair in combinations(controls, 2):
		eye = intersectRays(cam, pair)
		if eye is not None:
			e = errors(eye, controls)
			candidates.append((sum(x > tol for x in e), median(e), eye))
	Check(candidates, "控制点过于集中")
	_, _, eye = min(candidates)
	e = errors(eye, controls)
	good = [r for r, x in zip(controls, e) if x <= tol]
	Check(len(good) >= 2 and 2 * len(good) > len(controls), "无法确定一致的相机位置")
	eye = intersectRays(cam, good)
	Check(eye is not None, "相机位置退化")
	e, checkErrors = errors(eye, controls), errors(eye, checks)
	Check(sum(x <= tol for x in e) * 2 > len(e), "相机位置不稳定")

	def errorReport(rows, values):
		return {r["id"]: round(v, 4) if math.isfinite(v) else None for r, v in zip(rows, values)}

	status = "unchecked" if not checks else ("passed" if max(checkErrors) <= tol else "failed")
	cam["fit"] = {
		"status": status,
		"vanishing": vp,
		"controls_px": errorReport(controls, e),
		"checks_px": errorReport(checks, checkErrors),
		"check_rms_px": round(math.sqrt(sum(v * v for v in checkErrors) / len(checks)), 4)
		if checks and all(map(math.isfinite, checkErrors)) else None,
		"tolerance_px": tol,
		"outliers": [r["id"] for r, v in zip(controls, e) if v > tol],
	}
	queries = {}
	for name, q in data.get("queries", {}).items():
		u, v = PixelPos(q["uv"], cam["size"])
		axis, at = q["plane"]
		Check(axis in ("x", "y", "z") and IsNumberList([at], 1), "缺少目标平面的轴和坐标")
		try:
			point = intersectPlane(cam, (u, v), axis, at)
			spread = max(
				math.dist(point, intersectPlane(cam, (u + i, v + j), axis, at))
				for i in (-tol, tol)
				for j in (-tol, tol)
			)
			queries[name] = {"xyz": [round(x, 4) for x in point], "sensitivity": round(spread, 4)}
		except ValueError:
			queries[name] = {"reason": "unstable_ray"}
	cam["queries"] = queries
	return cam


# 兼容旧方案脚本的导入名。
project = ProjectPoint


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("input", type=Path)
	parser.add_argument("output", type=Path)
	args = parser.parse_args()
	result = FitCamera(ReadJSON(args.input))
	WriteJSON(args.output, result, allowNaN=False)
	print(result["fit"]["status"], result["fit"]["checks_px"])


if __name__ == "__main__":
	main()
