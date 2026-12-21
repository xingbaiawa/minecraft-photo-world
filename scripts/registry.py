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
Lanterns = {k for k in BlockRegistry if k == "lantern" or k.endswith(("soul_lantern", "copper_lantern"))}


def IsHalfSlab(name):
	return name.endswith("_slab") and "double_" not in name


def BlockInfo(name):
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


def main():
	roles = sorted({role for info in BlockRegistry.values() for role in info.get("roles", [])})
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("keyword", nargs="?", default="", help="按方块短名片段筛选")
	parser.add_argument("--role", choices=roles, help="按建筑用途筛选")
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
	if not (args.role or args.keyword or args.all):
		print("建筑用途", "、".join(roles))
		return
	for name, info in BlockRegistry.items():
		if args.role and args.role not in info.get("roles", []):
			continue
		if info.get("usage") and not args.all:
			continue
		if args.keyword.removeprefix("minecraft:") in name:
			print(name, info.get("usage", ""), " ".join(info.get("roles", [])))


if __name__ == "__main__":
	main()
