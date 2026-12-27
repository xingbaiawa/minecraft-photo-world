"""查询基岩版方块及建造用途，核对存档状态。"""

import argparse
import json
from pathlib import Path

source = Path(__file__).resolve().parents[1] / "references" / "bedrock-1.21.130.json"
catalog = json.loads(source.read_text(encoding="utf-8"))
GameVersion = catalog["version"]
ClientVersion = list(map(int, GameVersion.split("."))) + [0, 0]
NetworkVersion = catalog["protocol"]
BlockVersion = catalog["block_version"]
BlockRegistry = catalog["blocks"]
Leaves = {k for k, info in BlockRegistry.items() if "persistent_bit" in info.get("states", {})}
Lanterns = {k for k in BlockRegistry if k == "lantern" or k.endswith(("soul_lantern", "copper_lantern"))}


def IsHalfSlab(name):
	"""判断方块名是否属于单片半砖。"""
	return name.endswith("_slab") and "double_" not in name


def BlockInfo(name):
	"""返回基岩版方块目录中的条目。"""
	if not isinstance(name, str) or name not in BlockRegistry:
		raise ValueError(f"基岩版 {GameVersion} 未收录方块 {name}")
	return BlockRegistry[name]


def BlockStates(name, props):
	"""按建造默认值补全状态，区分 NBT 布尔值和整数。"""
	info = BlockInfo(name)
	if not isinstance(props, dict):
		raise ValueError(f"{name} 的 states 应为对象")
	result = info.get("default", {}).copy()
	for key, val in props.items():
		options = info.get("states", {}).get(key)
		if not options:
			raise ValueError(f"{name} 没有状态 {key}")
		if type(val) is not type(options[0]) or val not in options:
			raise ValueError(f"{name}.{key} 的取值 {val!r} 无效，可选 {options}")
		result[key] = val
	return result


shapeSuffixes = (
	"fence_gate", "trapdoor", "door", "stairs", "slab", "wall", "pane", "fence", "chain",
	"bars", "leaves", "log", "carpet", "lantern", "grate", "button", "sign", "torch",
)
copperStages = ("fresh", "exposed", "weathered", "oxidized")


def blockShape(name):
	if "double_" in name and name.endswith("_slab"):
		return "double_slab"
	for shape in shapeSuffixes:
		if name == shape or name.endswith("_" + shape):
			return shape
	return "other"


def blockFamily(name):
	if name == "stone_stairs":
		return "cobblestone"
	if "copper" in name.split("_") and not name.endswith("_ore"):
		return "copper"
	base = name.removesuffix("_" + blockShape(name)).removesuffix("_planks")
	if base.endswith(("_bricks", "_tiles")) or base == "bricks":
		base = base[:-1]
	return {
		"quartz_block": "quartz", "wooden": "oak", "stone_block": "stone",
		"normal_stone": "stone", "purpur_block": "purpur",
	}.get(base, base)


def findFacing(info, facing):
	fields = info.get("states", {})
	for key in ("minecraft:cardinal_direction", "minecraft:facing_direction"):
		if facing in fields.get(key, []):
			return {key: facing}
	for key, order in (
		("weirdo_direction", ("east", "west", "south", "north")),
		("facing_direction", ("down", "up", "north", "south", "west", "east")),
	):
		if facing in order and order.index(facing) in fields.get(key, []):
			return {key: order.index(facing)}
	return None


def FindBlocks(role=None, shape=None, family=None, stage=None, facing=None, waxed=None, special=False):
	"""按构件特征筛选，朝向仅给出有明确映射的状态。"""
	if stage is not None and stage not in copperStages:
		raise ValueError("铜锈阶段无效")
	if waxed is not None and type(waxed) is not bool:
		raise ValueError("waxed 应为布尔值")
	if family in BlockRegistry:
		family = blockFamily(family)
	for name, info in BlockRegistry.items():
		if (info.get("usage") and not special) or (role and role not in info.get("roles", [])):
			continue
		if shape and blockShape(name) != shape:
			continue
		if family and blockFamily(name) != family:
			continue
		if stage is not None or waxed is not None:
			if blockFamily(name) != "copper":
				continue
			if waxed is not None and waxed != name.startswith("waxed_"):
				continue
			level = next((s for s in copperStages[1:] if s in name.split("_")), "fresh")
			if stage and level != stage:
				continue
		states = findFacing(info, facing) if facing else {}
		if states is not None:
			yield {"name": name, "states": states}


def main():
	roles = sorted({role for info in BlockRegistry.values() for role in info.get("roles", [])})
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("keyword", nargs="?", default="", help="按方块短名片段筛选")
	parser.add_argument("--role", choices=roles, help="按建筑用途筛选")
	parser.add_argument("--shape", choices=sorted({blockShape(n) for n in BlockRegistry}))
	parser.add_argument("--family", help="同系列主材或系列名")
	parser.add_argument("--stage", choices=copperStages)
	parser.add_argument("--waxed", action=argparse.BooleanOptionalAction)
	parser.add_argument("--facing", choices=("east", "west", "south", "north", "up", "down"))
	parser.add_argument("--show", help="查一个方块的全部状态、默认值和用途")
	parser.add_argument("--all", action="store_true", help="列出全部匹配项，含特殊方块")
	args = parser.parse_args()
	if args.show:
		name = args.show.removeprefix("minecraft:")
		if name not in BlockRegistry:
			parser.error(f"基岩版 {GameVersion} 未收录方块 {name}")
		print(json.dumps(dict(name=name, **BlockInfo(name)), ensure_ascii=False, indent=2))
		return
	print(f"基岩版 {GameVersion}，{len(BlockRegistry)} 种方块，{catalog['states']} 种状态组合")
	filters = args.role, args.keyword, args.all, args.shape, args.family, args.stage, args.facing
	if not any(filters) and args.waxed is None:
		print("建筑用途", "、".join(roles))
		return
	for row in FindBlocks(args.role, args.shape, args.family, args.stage, args.facing, args.waxed, args.all):
		name = row["name"]
		if args.keyword.removeprefix("minecraft:") in name:
			info = BlockInfo(name)
			fields = [name, info.get("usage", ""), *info.get("roles", [])]
			if row["states"]:
				fields.append(str(row["states"]))
			print(*fields)


if __name__ == "__main__":
	main()
