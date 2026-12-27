"""展开建筑方案，按图元顺序落块并统计分区。"""

from build_helper import AddPos, BlockPos, DrawPart, GroupParts
from features import ExpandFeature, FeatureTypes
from materials import NewBlockMixer, ParseBlock
from plan_io import Check
from rooms import FurnishRoom
from site_scale import BuildingTargets, MeasureDistrict, MeasureGroups
from vegetation import PlantTrees


def ResolveMaterial(key, palette):
	"""解析方块别名并规范化其状态。"""
	v = palette.get(key, key) if isinstance(key, str) else key
	block = ParseBlock(v)
	return block["name"], tuple(sorted(block.get("states", {}).items()))


def WalkParts(parts, prefix=""):
	"""按方案顺序列出可选部件，自动生成的细节归属原图元。"""
	for index, part in enumerate(parts, 1):
		Check(isinstance(part, dict), "部件应为对象")
		kind = part.get("type", "box")
		name = str(part.get("label") or part.get("id") or f"{kind}-{index}")
		path = f"{prefix}/{name}" if prefix else name
		yield part, path, name
		if kind in ("group", "repeat"):
			children = part.get("parts") or ([part["part"]] if "part" in part else [])
			yield from WalkParts(children, path)


class BuildTask:
	"""维护一次方案编译中的方块、分区与种植状态。"""

	def __init__(self, plan, targets, sourceMap=None, selection=None):
		self.blocks = {}
		self.sourceMap = sourceMap
		self.sourcePath = ""
		self.paths = {}
		if sourceMap is not None or selection:
			parts = plan.get("parts", []) + plan.get("blocks", [])
			for part, path, _ in WalkParts(parts):
				include = not selection or path == selection or path.startswith(selection + "/") or selection.startswith(path + "/")
				self.paths[id(part)] = path if include else None
		self.planting = []
		self.palette = plan.get("palette", {})
		self.layout = plan.get("building_layout")
		if plan.get("exact_size"):
			Check("site_target" in plan, "精确尺寸缺少 site_target")
		self.targets = BuildingTargets(plan, targets)
		self.owners = {}
		self.label = None
		self.materials = {}

	def resolveBlock(self, key):
		if not isinstance(key, str):
			return ResolveMaterial(key, self.palette)
		if key not in self.materials:
			self.materials[key] = ResolveMaterial(key, self.palette)
		return self.materials[key]

	def newBlockWriter(self, p):
		if "mix" in p and "block" in p:
			raise ValueError("mix 和 block 只能选一项")
		blend = NewBlockMixer(p["mix"], p.get("seed", 0), self.resolveBlock) if "mix" in p else None
		single = None if blend else self.resolveBlock(p["block"])
		blocks, targets, owners, label = self.blocks, self.targets, self.owners, self.label
		sourceMap = self.sourceMap
		source = self.sourcePath

		def setBlock(pos):
			b = blend(pos) if blend else single
			x, y, z = pos
			if not (-64 <= y <= 319 and -30000000 < x < 30000000 and -30000000 < z < 30000000):
				raise ValueError(f"坐标 {pos} 超出主世界范围")
			if b[0] == "air":
				blocks.pop(pos, None)
				if sourceMap is not None:
					sourceMap.pop(pos, None)
			else:
				blocks[pos] = b
				if sourceMap is not None:
					sourceMap[pos] = source
			if targets:
				if label in targets and b[0] != "air":
					owners[pos] = label
				else:
					owners.pop(pos, None)
			if len(blocks) > 8000000:
				raise ValueError("非空气方块数量超过 800 万")

		return setBlock

	def expandGroup(self, p, offset):
		for shift, children in GroupParts(p, offset):
			for child in children:
				self.expandPart(child, shift)

	def queuePlanting(self, p, offset):
		kind = p["type"]
		Check(
			"mix" not in p and ("block" not in p or kind == "greenbelt"),
			"树种用 species 指定，绿篱方块用 block 指定",
		)
		if kind in ("tree", "custom_tree"):
			a = c = AddPos(BlockPos(p["pos"]), offset)
		else:
			a = AddPos(BlockPos(p["from"]), offset)
			c = AddPos(BlockPos(p["to"]), offset)
		self.planting.append((p, tuple(map(min, a, c)), tuple(map(max, a, c))))

	def expandPart(self, p, offset=(0, 0, 0)):
		if not self.paths:
			return self.drawPart(p, offset)
		previous = self.sourcePath
		path = self.paths.get(id(p), previous)
		if path is None:
			return
		self.sourcePath = path
		try:
			self.drawPart(p, offset)
		finally:
			self.sourcePath = previous

	def drawPart(self, p, offset):
		kind = p.get("type", "box")
		if kind == "room":
			if self.layout:
				Check(self.label in self.layout, "自动布置的房间应归入对应建筑")
				Check(not self.layout[self.label].get("interior_views"), f"{self.label} 有室内参考图，需按图逐件布置")
			FurnishRoom(self, p, offset)
			return
		if kind in FeatureTypes:
			for child in ExpandFeature(p):
				self.expandPart(child, offset)
			return
		if kind in ("repeat", "group"):
			self.expandGroup(p, offset)
			return
		if kind in ("tree", "custom_tree", "grove", "greenbelt", "plant_clearance"):
			self.queuePlanting(p, offset)
			return
		DrawPart(self, p, offset, self.newBlockWriter(p))

	def plant(self, plan, vegetationReport):
		planting = self.planting
		stops = list(plan.get("checkpoints", []))
		if "spawn" in plan:
			stops.append(plan["spawn"])
		for route in plan.get("quality", {}).get("routes", []):
			stops.extend(route["goals"])
			if "start" in route:
				stops.append(route["start"])
		for row in plan.get("quality", {}).get("rooms", []):
			stops.append(row["entry"])
			planting.append(({"type": "plant_clearance"}, BlockPos(row["from"]), BlockPos(row["to"])))
		for row in plan.get("quality", {}).get("passages", []):
			planting.append(({"type": "plant_clearance"}, BlockPos(row["from"]), BlockPos(row["to"])))
		protected = {(x, y + j, z) for x, y, z in map(BlockPos, stops) for j in range(-1, 3)}
		PlantTrees(self.blocks, planting, protected, self.resolveBlock, vegetationReport, self.sourceMap, self.paths)


def expandParts(task, parts, tracked):
	for part in parts:
		label = part.get("label") if part.get("type") == "group" else None
		if task.layout and part.get("type") == "group":
			role = part.get("role")
			Check(role in ("building", "site"), "有建筑清单时，请标记顶层分组用途")
			Check((label in task.layout) == (role == "building"), f"{label} 与建筑清单不符")
			if role == "building":
				Check(part.get("count", 1) == 1, f"{label} 应逐栋登记")
				Check(part.get("front") == task.layout[label]["front"], f"{label} 主立面方向与清单不符")
		if task.targets and label in task.targets:
			Check(label not in tracked, f"分区名称 {label} 重复")
			tracked.add(label)
		task.label = label
		task.expandPart(part)


def finishPlan(task, plan, vegetationReport, groupReport):
	targets = task.targets
	if targets:
		measured = MeasureGroups(task.owners, targets, task.layout)
		if groupReport is not None:
			if "district" in plan:
				MeasureDistrict(task.owners, task.layout, measured)
			groupReport.update(measured)
		task.owners.clear()
	if task.planting:
		task.plant(plan, vegetationReport)
	Check(len(task.blocks) <= 8000000, "非空气方块数量超过 800 万")
	Check(task.blocks, "方案内没有非空气方块")
	return task.blocks


def CompilePlan(plan, vegetationReport=None, groupReport=None, sourceMap=None, selection=None):
	"""展开方案并按最终占用位置统计各分区的尺寸。"""
	targets = plan.get("group_targets", {}) if groupReport is not None else {}
	task = BuildTask(plan, targets, sourceMap, selection)
	expandParts(task, plan.get("parts", []) + plan.get("blocks", []), set())
	return finishPlan(task, plan, vegetationReport, groupReport)


def NewGroupCompiler(plan, index):
	"""固定前段，候选组及之后的覆盖、挖空和种植按原顺序重放。"""
	targets = plan.get("group_targets", {})
	prefix = BuildTask(plan, targets)
	tracked = set()
	expandParts(prefix, plan["parts"][:index], tracked)
	suffix = plan["parts"][index + 1 :] + plan.get("blocks", [])

	def compileGroup(group, report):
		task = BuildTask(plan, targets)
		task.blocks = prefix.blocks.copy()
		task.owners = prefix.owners.copy()
		task.planting = prefix.planting.copy()
		task.materials = prefix.materials.copy()
		expandParts(task, [group, *suffix], tracked.copy())
		return finishPlan(task, plan, None, report)

	return compileGroup
