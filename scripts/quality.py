"""检查出生点、楼层通行、照明及关键方块。"""

import argparse
import sys
from collections import Counter, deque
from itertools import product
from math import atan2, degrees, floor, hypot
from pathlib import Path

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from materials import FlowerColors
from build_helper import BlockBounds
from plan_io import Check, IsNumberList, ReadJSON, WriteJSON
from registry import BlockRegistry, Leaves
from rooms import RoomAccess
from site_scale import CheckSiteSize, DistrictReport
from support import CheckSupport
from traversability import CanStand, FindUnreachable, HasSupport, InRegion, IsClear

lightLevels = {name: info["light"] for name, info in BlockRegistry.items() if "light" in info}


def lightLevel(name, states):
	level = lightLevels.get(name, 0)
	if not level or not states:
		return level
	props = dict(states)
	if props.get("extinguished") or props.get("dead_bit") or props.get("lit") is False:
		return 0
	if name == "sea_pickle":
		return 6 + 3 * props.get("cluster_count", 0)
	return level * (1 + props.get("candles", 0))


def checkPos(p):
	Check(
		isinstance(p, (list, tuple)) and len(p) == 3 and all(type(n) is int for n in p),
		"坐标必须为三个整数",
	)
	return tuple(p)


def CheckRegion(spec):
	"""校验并规范化闭区间检查范围。"""
	Check(isinstance(spec, dict) and "from" in spec and "to" in spec, "检查范围需要 from 和 to")
	a, b = map(checkPos, (spec["from"], spec["to"]))
	Check(all(x <= y for x, y in zip(a, b)), "区域角点应按各轴从小到大排列")
	return a, b


def canStand(blocks, pos, strict=True):
	"""兼容已有方案的站位检查。"""
	return CanStand(blocks, pos)


def ResolveSpawn(blocks, plan):
	"""选择并校验可站立的出生点。"""
	if "spawn" in plan:
		start = checkPos(plan["spawn"])
	else:
		start = next(((x, y + 1, z) for x, y, z in blocks if CanStand(blocks, (x, y + 1, z))), None)
	Check(start and CanStand(blocks, start), f"出生点 {start} 无法安全站立")
	return start


def blockLightAt(blocks, start):
	"""从采样点沿六个相邻面回查可透光路径，只估算方块光。"""
	todo = deque([(start, 0)])
	seen = {start}
	best = 0
	while todo:
		(x, y, z), d = todo.popleft()
		if 15 - d <= best:
			break
		name, states = blocks.get((x, y, z), ("air", ()))
		best = max(best, lightLevel(name, states) - d)
		if (
			name not in FlowerColors and name != "air" and "glass" not in name
			and not name.endswith(("_bars", "_chain", "_grate"))
		):
			continue
		for pos in (
			(x + 1, y, z),
			(x - 1, y, z),
			(x, y + 1, z),
			(x, y - 1, z),
			(x, y, z + 1),
			(x, y, z - 1),
		):
			if pos not in seen:
				seen.add(pos)
				todo.append((pos, d + 1))
	return best


def landmarkSight(blocks, pos, eye):
	"""从指定视点检查目标格中心的首个命中，适用于灯片和标志正面。"""
	from camera import NewRayTracer

	Check(IsNumberList(eye, 3), "视点应为三个世界坐标")
	dx, dy, dz = [n + 0.5 - a for n, a in zip(pos, eye)]
	distance = hypot(dx, dy, dz)
	Check(0 < distance <= 2047, "可见性目标应在视点前方 2047 格内")
	Check(tuple(map(floor, eye)) not in blocks, "视点所在格应为空气")
	cam = {
		"eye": eye, "size": [1, 1], "hfov": 60, "far": distance + 1,
		"yaw": degrees(atan2(dx, dz)), "down": degrees(atan2(-dy, hypot(dx, dz))),
	}
	hit = NewRayTracer(blocks, cam)(0.5, 0.5)
	return {"eye": eye, "hit": hit[2] if hit else None, "block": hit[0] if hit else "air"}


def checkRoutes(blocks, spec, start, goals):
	"""相同起点、移动方式和范围共用一次搜索。"""
	default = start, "normal", (), None
	targets = {default: goals.union(checkPos(row["entry"]) for row in spec.get("rooms", []))}
	routes = []
	for row in spec.get("routes", []):
		Check(isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"].strip(), "路线缺少编号")
		source = checkPos(row.get("start", start))
		mode = row.get("movement", "normal")
		Check(mode in ("normal", "walk"), f"路线 {row['id']} 的 movement 应为 normal 或 walk")
		Check(
			isinstance(row.get("goals"), (list, tuple)) and row["goals"],
			f"路线 {row['id']} 缺少目标点",
		)
		stops = set(map(checkPos, row["goals"]))
		regions = row.get("avoid", [])
		Check(isinstance(regions, (list, tuple)), f"路线 {row['id']} 的 avoid 应为区域列表")
		avoid = tuple(map(CheckRegion, regions))
		within = CheckRegion(row["within"]) if "within" in row else None
		key = source, mode, avoid, within
		targets.setdefault(key, set()).update(stops)
		routes.append((row["id"], key, stops))

	unreachable = {}
	for key, points in targets.items():
		source, mode, avoid, within = key
		unreachable[key] = FindUnreachable(blocks, source, points, avoid=avoid, movement=mode, within=within)
	results = []
	for label, key, stops in routes:
		missed = sorted(unreachable[key] & stops)
		results.append({
			"kind": "route", "id": label, "movement": key[1], "passed": not missed, "missed": missed,
		})
	return unreachable[default], results


def checkRooms(blocks, spec, unreachable, routes):
	results = []
	rooms = [RoomAccess(blocks, row, checkPos, CanStand) for row in spec.get("rooms", [])]
	if rooms:
		for room in rooms:
			room["connected"] = room["entry"] not in unreachable
			room["passed"] &= room["connected"]
			results.append(room)
	for row in spec.get("passages", []):
		lo, hi = CheckRegion(row)
		size = [y - x + 1 for x, y in zip(lo, hi)]
		Check(size[0] * size[1] * size[2] <= 1000000 and size[1] >= 2, "检查区域过大或净高不足两格")
		faults = []
		count = 0
		for x, z in product(range(lo[0], hi[0] + 1), range(lo[2], hi[2] + 1)):
			for y in range(lo[1] - 1, hi[1] + 1):
				p = (x, y, z)
				if not (HasSupport(blocks, p) if y < lo[1] else IsClear(blocks, p)):
					count += 1
					if len(faults) < 8:
						faults.append({"pos": p, "block": blocks.get(p, ("air",))[0]})
		results.append(
			{"kind": "passage", "id": row["id"], "passed": not count, "issues": count, "examples": faults}
		)
	results.extend(routes)
	for row in spec.get("lights", []):
		limit = row.get("minimum", 1)
		Check(type(limit) is int and 1 <= limit <= 15, "照明阈值应在 1 到 15 之间")
		pos = checkPos(row["pos"])
		value = blockLightAt(blocks, pos)
		results.append(
			{
				"kind": "light",
				"id": row["id"],
				"pos": pos,
				"level": value,
				"minimum": limit,
				"passed": value >= limit,
			}
		)
	for row in spec.get("landmarks", []):
		p = checkPos(row["pos"])
		name, props = blocks.get(p, ("air", ()))
		Check(
			isinstance(row["expect"], list)
			and row["expect"]
			and all(isinstance(n, str) for n in row["expect"]),
			"缺少预期方块名称列表",
		)
		ok = name in row["expect"] and all(
			k in dict(props) and type(dict(props)[k]) is type(v) and dict(props)[k] == v
			for k, v in row.get("states", {}).items()
		)
		results.append(
			{
				"kind": "landmark",
				"id": row["id"],
				"pos": p,
				"actual": name,
				"states": dict(props),
				"expect": row["expect"],
				"expected_states": row.get("states", {}),
				"passed": ok,
			}
		)
		if "visible_from" in row:
			eyes = row["visible_from"]
			Check(isinstance(eyes, list) and 1 <= len(eyes) <= 64 and "air" not in row["expect"],
				"可见性核查需要 1 至 64 个视点和实体目标")
			sights = [landmarkSight(blocks, p, eye) for eye in eyes]
			results[-1]["sightlines"] = sights
			results[-1]["passed"] &= all(s["hit"] == p for s in sights)
	ids = [r["id"] for r in results]
	Check(
		all(isinstance(k, str) and k for k in ids) and len(set(ids)) == len(ids), "检查项编号不能为空或重复"
	)
	return results


def CheckQuality(blocks, plan, start=None, structure=None):
	"""检查通行、照明、构件与存档结构。"""
	start = start or ResolveSpawn(blocks, plan)
	spec = plan.get("quality", {})
	keys = {"passages", "routes", "lights", "landmarks", "rooms", "strict"}
	Check(
		isinstance(spec, dict) and set(spec) <= keys and type(spec.get("strict", False)) is bool,
		"存在未知或无效的质量检查参数",
	)
	goals = set(map(checkPos, plan.get("checkpoints", [])))
	unreachable, routes = checkRoutes(blocks, spec, start, goals)
	missed = goals & unreachable
	checks = checkRooms(blocks, spec, unreachable, routes)
	health = CheckSupport(blocks) if structure is None else structure
	issues = [r["id"] for r in checks if not r["passed"]]
	good = CanStand(blocks, start)
	evidence = plan.get("evidence_summary", {})
	survey = plan.get("survey_summary", {})
	names = Counter(m for m, states in blocks.values())
	foliage = sum(n for key, n in names.items() if key in Leaves)
	unknown = sorted(names.keys() - BlockRegistry.keys())
	special = {
		key: BlockRegistry[key]["usage"]
		for key in sorted(names) if "usage" in BlockRegistry.get(key, {})
	}
	warnings = []
	for flag, value in (
		("unsafe_spawn", not good),
		("traversability", missed),
		("failed_checks", issues),
		("attachments", health["missing_supports"]),
		("detached", health["detached_blocks"]),
		("material_review", survey.get("review")),
		("tree_review", survey.get("tree_review")),
		("component_conflict", evidence.get("conflict")),
		("unlisted", unknown),
		("special_blocks", special),
	):
		if value:
			warnings.append(flag)
	untested = [key for key in sorted(keys - {"strict"}) if not spec.get(key)]
	if not goals:
		untested.append("checkpoints")
	return {
		"status": "review" if warnings else "partial" if untested else "checked",
		"warnings": warnings,
		"untested": untested,
		"spawn": start,
		"strict": spec.get("strict", False),
		"strict_spawn": good,
		"structure": health,
		"traversability": {"tested": len(goals), "reached": len(goals) - len(missed), "missed": sorted(missed)},
		"checks": checks,
		"failed": issues,
		"evidence": evidence,
		"survey": survey,
		"blocks": len(blocks),
		"block_types": len(names),
		"leaf_blocks": foliage,
		"unlisted_blocks": unknown,
		"special_blocks": special,
		"assumptions": len(plan.get("inference_notes", [])),
	}


def ValidateQuality(plan, report):
	"""按方案的严格级别验证检查结果。"""
	if plan.get("quality", {}).get("strict"):
		missing = report["structure"]["missing_supports"]
		Check(
			report["strict_spawn"]
			and not report["traversability"]["missed"]
			and not report["failed"]
			and not missing,
			f"验收未通过，未达检查点 {report['traversability']['missed'][:10]}，"
			f"失败项 {report['failed']}，缺少支撑 {missing} 处。详情见 quality.py 的报告",
		)


def AuditPlan(blocks, plan, groups, verified=False):
	"""在已编译方块上汇总完整质量验收。"""
	plannedStart = ResolveSpawn(blocks, plan)
	result = CheckQuality(blocks, plan, plannedStart)
	if "building_layout" in plan:
		from layout import LayoutReport

		result["layout"] = LayoutReport(plan)
		if result["layout"]["overlaps"]:
			result["warnings"].append("footprint_overlap")
			result["status"] = "review"
	result["world_matches_plan"] = True if verified else None
	bounds = BlockBounds(blocks)
	result["bounds"] = bounds
	dimensions = [*groups.values()]
	if groups:
		result["group_sizes"] = groups
	if "district" in plan:
		result["district"] = DistrictReport(plan, groups)
	if "site_target" in plan:
		result["site_size"] = CheckSiteSize(bounds, plan["site_target"], plan.get("exact_size", False))
		dimensions.append(result["site_size"])
	if any(not item["passed"] for item in dimensions):
		result["warnings"].append("dimensions")
		result["status"] = "review"
	return result


def main():
	from archive import ReadMCWorld
	from build_task import CompilePlan

	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("plan", type=Path)
	parser.add_argument("report", type=Path)
	parser.add_argument("--world", type=Path)
	args = parser.parse_args()
	plan = ReadJSON(args.plan)
	groups = {}
	blocks = CompilePlan(plan, groupReport=groups)
	if args.world:
		decoded, _ = ReadMCWorld(args.world)
		Check(decoded == blocks, "存档选区与方案不一致")
		del decoded
	result = AuditPlan(blocks, plan, groups, bool(args.world))
	WriteJSON(args.report, result)
	print(result["status"], result["traversability"], result["failed"])
	Check("dimensions" not in result["warnings"], "场地或分区尺寸不符")
	ValidateQuality(plan, result)


if __name__ == "__main__":
	main()
