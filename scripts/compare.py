"""在同一坐标系下对比两个基岩版存档。"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import median

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from archive import ReadMCWorld
from plan_io import Check, ReadJSON
from preview import WritePNG
from registry import IsHalfSlab


def blockBounds(blocks):
	return [[fn(p[i] for p in blocks) for i in range(3)] for fn in (min, max)]


def isPartialBlock(m):
	return IsHalfSlab(m) or m.endswith(("_stairs", "_wall", "_trapdoor", "_pane", "_carpet"))


def worldStats(blocks, selection):
	c = Counter(v[0] for v in blocks.values())
	variants = Counter(blocks.values())
	samples = {}
	for (name, props), count in variants.most_common():
		if props and name not in samples:
			samples[name] = dict(props)
	return {
		"selection": selection,
		"occupied": blockBounds(blocks),
		"count": len(blocks),
		"types": len(c),
		"states": len(variants),
		"common_states": samples,
		"detail_count": sum(n for m, n in c.items() if isPartialBlock(m)),
		"materials": dict(c.most_common()),
		"layers": dict(sorted(Counter(p[1] for p in blocks).items())),
	}


def topBlocks(blocks):
	out = {}
	for (x, y, z), v in blocks.items():
		if (x, z) not in out or out[x, z][0] < y:
			out[x, z] = y, v[0]
	return out


def projectionScore(a, b, axis):
	# 逐行位图在紧凑建筑上节省空间，稀疏远端坐标以 64 格为一段。
	def project(blocks):
		rows = {}
		for p in blocks:
			x = p[axis]
			key = p[1], x // 64
			rows[key] = rows.get(key, 0) | (1 << (x & 63))
		return rows

	left, right = project(a), project(b)
	same = sum(bin(bits & right.get(key, 0)).count("1") for key, bits in left.items())
	total = sum(bin(bits).count("1") for rows in (left, right) for bits in rows.values())
	return round(same / (total - same), 9) if total else None


def compareBlocks(a, b):
	common = same = equal = 0
	changes = Counter()
	for pos, block in a.items():
		other = b.get(pos)
		if other is None:
			continue
		common += 1
		if block[0] == other[0]:
			same += 1
			equal += block == other
		else:
			changes[block[0], other[0]] += 1
	ha, hb = topBlocks(a), topBlocks(b)
	errors = [abs(y - hb[p][0]) for p, (y, _) in ha.items() if p in hb]
	union = len(a) + len(b) - common
	return {
		"raw_state_match_on_union": round(equal / union, 9) if union else None,
		"raw_state_mismatches": same - equal,
		"xy_iou": projectionScore(a, b, 0),
		"zy_iou": projectionScore(a, b, 2),
		"xz_iou": round(len(errors) / (len(ha) + len(hb) - len(errors)), 9) if union else None,
		"reference_count": len(a),
		"model_count": len(b),
		"missing": len(a) - common,
		"extra": len(b) - common,
		"shared_positions": common,
		"matching_names": same,
		"name_match_on_union": round(same / union, 9) if union else None,
		"most_changed": [{"reference": i, "model": j, "count": n} for (i, j), n in changes.most_common(8)],
		"height_within_one_on_union": round(
			sum(e <= 1 for e in errors) / (len(ha) + len(hb) - len(errors)), 9
		)
		if union
		else None,
		"occupancy_iou": round(common / union, 9) if union else None,
		"name_match_on_shared": round(same / common, 9) if common else None,
		"shared_columns": len(errors),
		"mean_height_error": round(sum(errors) / len(errors), 3) if errors else None,
		"median_height_error": median(errors) if errors else None,
	}


def compareByGrade(ref, model, grade):
	"""两个存档共用一份地坪标高，比较时固定对齐参数。"""
	base = grade["default"]
	zones = grade.get("patches", [])
	Check(type(base) is int, "地坪 Y 坐标应为整数")
	for zone in zones:
		Check(
			len(zone) == 5
			and all(type(v) is int for v in zone)
			and zone[0] <= zone[2]
			and zone[1] <= zone[3],
			"局部地坪范围无效",
		)

	def splitByFloor(src):
		groups = [{}, {}, {}]
		for p, m in src.items():
			x, y, z = p
			floor = base
			for left, front, right, back, top in zones:
				if left <= x <= right and front <= z <= back:
					floor = top
			groups[1 + (y > floor) - (y < floor)][p] = m
		return groups

	return {
		label: compareBlocks(a, b)
		for label, a, b in zip(("below", "floor", "above"), splitByFloor(ref), splitByFloor(model))
	}


def writeHeightMap(out, a, b, lo, hi):
	w, h = hi[0] - lo[0] + 1, hi[2] - lo[2] + 1
	Check(w * h <= 8000000, "高度图范围过大，请缩小选区")
	size = max(1, min(6, 1400 // max(w * 3, h)))
	left, right = topBlocks(a), topBlocks(b)

	def shade(item):
		if not item:
			return bytes.fromhex("101c2d")
		t = (item[0] - lo[1] + 1) / (hi[1] - lo[1] + 1)
		return bytes((int(35 + 216 * t), int(95 + 155 * t), int(130 + 122 * t)))

	def heightColor(x, y):
		if x and y:
			t = y[0] - x[0]
			if abs(t) <= 1:
				return bytes.fromhex("37786c")
			return bytes.fromhex("fc9c58" if t > 0 else "73b8ff")
		return bytes.fromhex("fa5d76" if y else "3b80de" if x else "101c2d")

	buf = bytearray()
	for z in range(lo[2], hi[2] + 1):
		row = [bytearray(), bytearray(), bytearray()]
		for x in range(lo[0], hi[0] + 1):
			u, v = left.get((x, z)), right.get((x, z))
			for r, color in zip(row, (shade(u), shade(v), heightColor(u, v))):
				r.extend(color * size)
		buf.extend((bytes(1) + b"".join(row)) * size)
	WritePNG(out / "height.png", w * 3 * size, h * size, buf)


def CompareWorlds(ref, model, config, out):
	"""在对齐区域内比较两份基岩版存档。"""
	out = Path(out)
	out.mkdir(parents=True, exist_ok=True)
	ref, sel = ReadMCWorld(ref)
	model, msel = ReadMCWorld(model)
	result = {"reference": worldStats(ref, sel), "model": worldStats(model, msel), "alignment": config}
	(a, c, d), (e, f, g) = config.get("roi", result["reference"]["occupied"])
	Check(all(type(n) is int for n in (a, c, d, e, f, g)) and a <= e and c <= f and d <= g, "对比区域无效")
	u, v, w = config.get("offset", [0, 0, 0])
	sx, sz = config.get("sign", [1, 1])
	Check(
		all(type(n) is int for n in (u, v, w, sx, sz)) and sx in (1, -1) and sz in (1, -1)
		and type(config.get("swap_xz", False)) is bool, "偏移应为整数，轴方向只能为 1 或 -1",
	)
	skip = set(config.get("exclude", []))

	def clipBlocks(src, move):
		if move and not (config.get("swap_xz", False) or (u, v, w) != (0, 0, 0) or (sx, sz) != (1, 1)):
			move = False
		if not move and not skip and all(
			a <= x <= e and c <= y <= f and d <= z <= g for x, y, z in src
		):
			return src
		cropped = {}
		for pos, b in src.items():
			x, y, z = pos
			if move:
				if config.get("swap_xz", False):
					x, z = z, x
				x, y, z = sx * x + u, y + v, sz * z + w
			if a <= x <= e and c <= y <= f and d <= z <= g and b[0] not in skip:
				cropped[(x, y, z) if move else pos] = b
		return cropped

	ref = clipBlocks(ref, False)
	model = clipBlocks(model, True)
	Check(ref and model, "对齐后选区为空")
	result["outside_or_excluded"] = {
		"reference": result["reference"]["count"] - len(ref),
		"model": result["model"]["count"] - len(model),
	}
	result["roi_reference"] = worldStats(ref, None)
	result["roi_model"] = worldStats(model, None)
	result["metrics"] = compareBlocks(ref, model)
	if "grade" in config:
		result["by_grade"] = compareByGrade(ref, model, config["grade"])
	print({k: v for k, v in result["metrics"].items() if k != "most_changed"})
	for label, region in config.get("regions", {}).items():
		(a, c, d), (e, f, g) = region
		ra, rb = clipBlocks(ref, False), clipBlocks(model, False)
		Check(a <= e and c <= f and d <= g, "分区范围无效")
		entry = compareBlocks(ra, rb)
		if "grade" in config:
			entry["by_grade"] = compareByGrade(ra, rb, config["grade"])
		result.setdefault("regions", {})[label] = entry
	lo, hi = config.get("roi", result["reference"]["occupied"])
	writeHeightMap(out, ref, model, lo, hi)
	(out / "comparison.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
	return result


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("reference")
	parser.add_argument("model")
	parser.add_argument("config")
	parser.add_argument("output")
	args = parser.parse_args()
	CompareWorlds(args.reference, args.model, ReadJSON(args.config), args.output)


if __name__ == "__main__":
	main()
