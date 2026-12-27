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
from registry import BlockRegistry, Lanterns, Leaves
from rooms import RoomAccess
from site_scale import CheckSiteSize, DistrictReport
from support import CheckSupport

moveDirs = ((1, 0), (-1, 0), (0, 1), (0, -1))
invalidFloors = set(FlowerColors) | Lanterns | {
	"water", "flowing_water", "lava", "flowing_lava", "ladder", "trapdoor", "torch",
	"fence_gate", "standing_sign", "wall_sign", "lever", "scaffolding",
}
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
	a, b = map(checkPos, (spec["from"], spec["to"]))
	Check(all(x <= y for x, y in zip(a, b)), "区域角点应按各轴从小到大排列")
	return a, b


def InRegion(pos, box):
	"""判断坐标是否落在指定闭区间内。"""
	return all(a <= x <= b for a, x, b in zip(box[0], pos, box[1]))


def isSolid(blocks, pos):
	return pos in blocks and blocks[pos][0] not in FlowerColors


def hasSupport(blocks, pos):
	name = blocks.get(pos, ("air",))[0]
	return (
		name not in invalidFloors
		and name not in ("air", "structure_void")
		and not (
			name.endswith((
				"_fence", "_wall", "_pane", "_door", "_trapdoor", "_carpet", "_fence_gate",
				"_bars", "_chain", "_torch", "_sign", "_button", "_rod",
			))
			or name.startswith("light_block")
		)
	)


def canStand(blocks, pos, strict=True):
	x, y, z = pos
	return (
		y <= 318
		and not isSolid(blocks, pos)
		and not isSolid(blocks, (x, y + 1, z))
		and (hasSupport if strict else isSolid)(blocks, (x, y - 1, z))
	)


def openDoor(blocks, x, y, z, dx):
	"""只允许沿门洞法线直穿已打开且上下配对的门。"""
	name, states = blocks[x, y, z]
	other, upper = blocks.get((x, y + 1, z), ("air", ()))
	if name != other or not hasSupport(blocks, (x, y - 1, z)):
		return False
	base = dict(states)
	faces = ("east", "west") if dx else ("north", "south")
	return (
		base.get("open_bit") and base.get("upper_block_bit") is False
		and base.get("minecraft:cardinal_direction") in faces
		and dict(upper).get("upper_block_bit") is True
	)


def FindUnreachable(blocks, start, goals, strict, avoid=()):
	"""返回未到达的目标。升降都按高处踏步的方向判断。"""
	pending = set(goals)
	if not canStand(blocks, start, strict) or any(InRegion(start, r) for r in avoid):
		return pending
	queue = deque([start])
	seen = {start}
	while pending and queue:
		x, y, z = queue.popleft()
		pending.discard((x, y, z))
		for direction, (dx, dz) in enumerate(moveDirs):
			a, c = x + dx, z + dz
			# 同高已走过时，相邻上下格分别被脚下支撑和净空排除。
			if (a, y, c) in seen:
				continue
			door = blocks.get((a, y, c))
			if door and door[0].endswith("_door") and openDoor(blocks, a, y, c, dx):
				exitPos = (a + dx, y, c + dz)
				if exitPos in seen or not canStand(blocks, exitPos, strict):
					continue
				if avoid and any(InRegion((a, y, c), r) or InRegion(exitPos, r) for r in avoid):
					continue
				seen.add(exitPos)
				queue.append(exitPos)
				continue
			for dy in (0, 1, -1):
				pos = (a, y + dy, c)
				if pos in seen or not canStand(blocks, pos, strict) or (avoid and any(InRegion(pos, r) for r in avoid)):
					continue
				if dy:
					if isSolid(blocks, (x, y + 2, z) if dy > 0 else (a, y + 1, c)):
						continue
					if strict:
						upper = (a, y, c) if dy > 0 else (x, y - 1, z)
						name, states = blocks[upper]
						if not name.endswith("_stairs"):
							continue
						state = dict(states)
						if state.get("upside_down_bit") or state.get("weirdo_direction") != (
							direction if dy > 0 else direction ^ 1
						):
							continue
				seen.add(pos)
				queue.append(pos)
				if not dy:
					break
	return pending


def ResolveSpawn(blocks, plan):
	"""选择并校验可站立的出生点。"""
	if "spawn" in plan:
		start = checkPos(plan["spawn"])
	else:
		start = next(((x, y + 1, z) for x, y, z in blocks if canStand(blocks, (x, y + 1, z))), None)
		if start is None:
			start = next(
				((x, y + 1, z) for x, y, z in blocks if canStand(blocks, (x, y + 1, z), False)), None
			)
	Check(start and canStand(blocks, start, False), f"出生点 {start} 无法安全站立")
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


def checkRooms(blocks, spec, start, unreachable):
	results = []
	rooms = [RoomAccess(blocks, row, checkPos, canStand) for row in spec.get("rooms", [])]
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
				if not hasSupport(blocks, p) if y < lo[1] else isSolid(blocks, p):
					count += 1
					if len(faults) < 8:
						faults.append({"pos": p, "block": blocks.get(p, ("air",))[0]})
		results.append(
			{"kind": "passage", "id": row["id"], "passed": not count, "issues": count, "examples": faults}
		)
	for row in spec.get("routes", []):
		source = checkPos(row.get("start", start))
		goals = list(map(checkPos, row["goals"]))
		Check(goals, "路线缺少目标点")
		avoid = [CheckRegion(r) for r in row.get("avoid", [])]
		if source == start and not avoid:
			missed = unreachable.intersection(goals)
		else:
			missed = FindUnreachable(blocks, source, goals, True, avoid)
		results.append({"kind": "route", "id": row["id"], "passed": not missed, "missed": sorted(missed)})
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
	# 同一出生点的无禁区路线和各房间入口共享一次搜索。
	targets = goals.union(checkPos(row["entry"]) for row in spec.get("rooms", []))
	for row in spec.get("routes", []):
		if not row.get("avoid") and checkPos(row.get("start", start)) == start:
			targets.update(map(checkPos, row["goals"]))
	unreachable = FindUnreachable(blocks, start, targets, True)
	missed = goals & unreachable
	checks = checkRooms(blocks, spec, start, unreachable)
	health = CheckSupport(blocks) if structure is None else structure
	issues = [r["id"] for r in checks if not r["passed"]]
	good = canStand(blocks, start)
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
		("no_jump", missed),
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
		"strict_spawn": good,
		"structure": health,
		"no_jump": {"tested": len(goals), "reached": len(goals) - len(missed), "missed": sorted(missed)},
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
		Check(
			report["strict_spawn"]
			and not report["no_jump"]["missed"]
			and not report["failed"]
			and not report["structure"]["missing_supports"],
			f"验收未通过，免跳未达点 {report['no_jump']['missed'][:10]}，失败项 {report['failed']}。详情见 quality.py 的报告",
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
	print(result["status"], result["no_jump"], result["failed"])
	Check("dimensions" not in result["warnings"], "场地或分区尺寸不符")
	ValidateQuality(plan, result)


if __name__ == "__main__":
	main()
