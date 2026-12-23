"""已知水平坐标和相机参数时，估算标记点的高度。"""

import argparse
import json
import math
import sys
from pathlib import Path
from statistics import median

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_io import Check, ReadJSON, WriteJSON
from pose import HorizontalSign, OrthoWidth


def cameraFrame(cfg, x, z):
	Check(OrthoWidth(cfg) is None, "正交图请按标尺测量高度")
	w, h = cfg["size"]
	Check(w > 0 and h > 0 and 1 < cfg["hfov"] < 178, "图像尺寸或视场角无效")
	X, Y, Z = cfg["eye"]
	transform = cfg.get("alignment", {})
	sx, sz = transform.get("sign", [1, 1])
	dx, dy, dz = transform.get("offset", [0, 0, 0])
	Check(sx in (-1, 1) and sz in (-1, 1), "镜像方向无效")
	swap = transform.get("swap_xz", False)
	# 方块索引按整数翻转，连续坐标以 0.5 为镜面。
	if cfg.get("inverse", False):
		x, z = (x - dx - 0.5) * sx + 0.5, (z - dz - 0.5) * sz + 0.5
		if swap:
			x, z = z, x
		Y += dy
	else:
		if swap:
			x, z = z, x
		x, z = (x - 0.5) * sx + 0.5 + dx, (z - 0.5) * sz + 0.5 + dz
		Y -= dy
	yaw = math.radians(cfg["yaw"])
	pitch = math.radians(cfg["down"])
	along = (x - X) * math.sin(yaw) + (z - Z) * math.cos(yaw)
	cross = (x - X) * math.cos(yaw) - (z - Z) * math.sin(yaw)
	return (
		w,
		h,
		Y,
		along,
		cross * HorizontalSign(cfg),
		math.sin(pitch),
		math.cos(pitch),
		w * 0.5 / math.tan(math.radians(cfg["hfov"]) / 2),
	)


def measureHeight(cfg, xz, uv, error, planError):
	x, z = xz
	u, v = uv
	w, h, eye, b, a, s, c, f = cameraFrame(cfg, x, z)
	if not (0 <= u <= w and 0 <= v <= h):
		return {"reason": "outside"}
	if b <= 1e-6:
		return {"reason": "near_vertical_or_behind"}
	u -= w / 2
	v -= h / 2
	# 把标点投影到该水平位置对应的竖线上。
	k = a * s / b
	dist = (u + k * v - a * f * c / b) / (1 + k * k)
	residual = abs(dist) * math.hypot(1, k)
	v -= dist * k

	def height(t, depth):
		return eye - depth * (t * c + f * s) / (f * c - t * s)

	if f * c - v * s <= error * abs(s) + 1e-6 or b <= planError:
		return {"reason": "unstable"}
	y = height(v, b)
	sensitivity = max(
		abs(height(v + de, b + db) - y) for de in (-error, error) for db in (-planError, planError)
	)
	# 水平定位误差也会引入垂直于投影线的偏差。
	limit = error + planError * math.hypot(a, b) * (f * c - v * s) / (
		b * (b - planError) * math.hypot(1, k)
	)
	return {
		"surface": round(y, 5),
		"sensitivity": round(sensitivity, 5),
		"residual_px": round(residual, 3),
		"reason": "off_axis" if residual > limit else None,
	}


def EstimateLevels(data):
	"""依据已知立面与楼层线估算标高。"""
	cameras = data["cameras"]
	tol = data.get("tolerance", 1.25)
	pe = data.get("pixel_error", 2)
	he = data.get("plan_error", 0)
	Check(tol > 0 and pe > 0 and he >= 0, "容差无效")
	results = {}
	for name, point in data["points"].items():
		obs = {}
		groups = {}
		for view, uv in point["pixels"].items():
			cfg = cameras[view]
			err = cfg.get("pixel_error", pe)
			radius = point.get("plan_error", he)
			Check(err > 0 and radius >= 0, "观测误差范围无效")
			one = measureHeight(cfg, point["xz"], uv, err, radius)
			obs[view] = one
			if one["reason"]:
				continue
			if one["sensitivity"] > tol:
				one["reason"] = "uncertain"
				continue
			# 相同机位及等比缩放后的副本共用一组。
			key = cfg.get(
				"group",
				json.dumps(
					[cfg[x] for x in ("eye", "yaw", "down", "hfov")]
					+ [cfg.get("alignment"), cfg.get("inverse", False)],
					sort_keys=True,
				),
			)
			old = groups.get(key)
			if old is None or obs[old]["sensitivity"] > one["sensitivity"]:
				if old is not None:
					obs[old]["reason"] = "duplicate"
				groups[key] = view
			else:
				one["reason"] = "duplicate"
		rows = sorted((obs[v]["surface"], v) for v in groups.values())
		entry = results[name] = {"status": "unusable", "observations": obs, "independent": len(rows)}
		if not rows:
			continue
		clusters = {tuple(v for y, v in rows if base <= y <= base + tol) for base, _ in rows}
		best = max(map(len, clusters))
		winners = [q for q in clusters if len(q) == best]
		if len(winners) != 1 or 2 * best <= len(rows):
			entry["status"] = "conflict"
			continue
		chosen = winners[0]
		for _, view in rows:
			if view not in chosen:
				obs[view]["reason"] = "outlier"
		y = median(obs[v]["surface"] for v in chosen)
		entry.update(
			status="consensus" if best >= 2 else "single",
			sources=chosen,
			surface=round(y, 4),
			full_block_y=round(y) - 1,
			spread=round(
				max(obs[v]["surface"] for v in chosen) - min(obs[v]["surface"] for v in chosen), 4
			),
		)
		if "check_surface" in point:
			entry["holdout_error"] = round(abs(y - point["check_surface"]), 4)
	return results


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("input", type=Path)
	parser.add_argument("output", type=Path)
	args = parser.parse_args()
	result = EstimateLevels(ReadJSON(args.input))
	WriteJSON(args.output, result)


if __name__ == "__main__":
	main()
