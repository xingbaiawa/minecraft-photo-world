"""展开建筑方案，按图元顺序落块并统计分区。"""

import re

from build_helper import AddPos, BlockPos, DrawPart
from features import ExpandFeature, FeatureTypes
from materials import NewBlockMixer, ParseBlock
from plan_io import Check
from preview import PreviewColors
from site_scale import MeasureGroups
from vegetation import PlantTrees


def ResolveMaterial(key, palette):
	v = palette.get(key, key) if isinstance(key, str) else key
	v = ParseBlock(v) if isinstance(v, str) else v
	name = v["name"].removeprefix("minecraft:")
	states = v.get("states", {})
	Check(
		re.fullmatch("[a-z0-9_]+", name)
		and isinstance(states, dict)
		and all(type(x) in (bool, int, str) for x in states.values()),
		f"材质 {key} 的名称或状态无效",
	)
	Check(
		name in PreviewColors or (isinstance(key, str) and key in palette),
		f"未收录方块 {name}，请核对基岩版名称并在 palette 中声明",
	)
	return name, tuple(sorted(states.items()))


class buildTask:
	def __init__(self, plan, targets):
		self.blocks = {}
		self.planting = []
		self.palette = plan.get("palette", {})
		self.targets = targets
		self.owners = {}
		self.label = None

	def resolveBlock(self, key):
		return ResolveMaterial(key, self.palette)

	def newBlockWriter(self, p):
		if "mix" in p and "block" in p:
			raise ValueError("mix 和 block 只能选一项")
		blend = NewBlockMixer(p["mix"], p.get("seed", 0), self.resolveBlock) if "mix" in p else None
		single = None if blend else self.resolveBlock(p["block"])
		blocks, targets, owners, label = self.blocks, self.targets, self.owners, self.label

		def setBlock(pos):
			b = blend(pos) if blend else single
			x, y, z = pos
			Check(-64 <= y <= 319 and max(abs(x), abs(z)) < 30000000, f"坐标 {pos} 超出主世界范围")
			if b[0] == "air":
				blocks.pop(pos, None)
			else:
				blocks[pos] = b
			if targets:
				if label in targets and b[0] != "air":
					owners[pos] = label
				else:
					owners.pop(pos, None)
			Check(len(blocks) <= 8000000, "非空气方块数量超过 800 万")

		return setBlock

	def expandGroup(self, p, offset):
		offset = AddPos(offset, BlockPos(p.get("offset", [0, 0, 0])))
		count = p.get("count", 1)
		step = BlockPos(p.get("step", [0, 0, 0]))
		Check(type(count) is int and 1 <= count <= 10000, "阵列重复次数无效")
		children = p.get("parts") or [p["part"]]
		for i in range(count):
			for child in children:
				self.expandPart(child, AddPos(offset, tuple(i * t for t in step)))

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
		kind = p.get("type", "box")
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
		for row in plan.get("quality", {}).get("passages", []):
			planting.append(({"type": "plant_clearance"}, BlockPos(row["from"]), BlockPos(row["to"])))
		protected = {(x, y + j, z) for x, y, z in map(BlockPos, stops) for j in range(-1, 3)}
		PlantTrees(self.blocks, planting, protected, self.resolveBlock, vegetationReport)


def CompilePlan(plan, vegetationReport=None, groupReport=None):
	"""CompilePlan 展开方案并按最终占用位置统计各分区的尺寸。"""
	targets = plan.get("group_targets", {}) if groupReport is not None else {}
	task = buildTask(plan, targets)
	tracked = set()
	for part in plan.get("parts", []) + plan.get("blocks", []):
		label = part.get("label") if part.get("type") == "group" else None
		if targets and label in targets:
			Check(label not in tracked, f"分区名称 {label} 重复")
			tracked.add(label)
		task.label = label
		task.expandPart(part)
	if targets:
		groupReport.update(MeasureGroups(task.owners, targets))
		task.owners.clear()
	if task.planting:
		task.plant(plan, vegetationReport)
	Check(task.blocks, "方案内没有非空气方块")
	return task.blocks
