"""方块名称、状态简写和预览色。"""

from registry import BlockInfo, BlockRegistry, BlockStates, IsHalfSlab, Lanterns

BlockColors = {name: info["color"] for name, info in BlockRegistry.items()}
FlowerColors = {
	name: BlockColors[name]
	for name in ("short_grass", "fern", "poppy", "dandelion", "oxeye_daisy", "cornflower", "allium", "azure_bluet")
}


def parseMode(name, mode):
	fields = BlockInfo(name).get("states", {})
	if not mode:
		return {}
	if name.endswith("_stairs"):
		face, sep, half = mode.partition(":")
		faces = ("east", "west", "south", "north")
		if face not in faces or sep and half not in ("bottom", "top"):
			raise ValueError("楼梯方向应为 @east、@west、@north 或 @south，可附加 :top 或 :bottom")
		props = {"weirdo_direction": faces.index(face)}
		if sep:
			props["upside_down_bit"] = half == "top"
		return props
	if IsHalfSlab(name):
		return {"minecraft:vertical_half": mode}
	if "pillar_axis" in fields:
		return {"pillar_axis": mode}
	if "torch_facing_direction" in fields and mode != "unknown":
		return {"torch_facing_direction": mode}
	if name in Lanterns and mode in ("hanging", "standing"):
		return {"hanging": mode == "hanging"}
	if "liquid_depth" in fields and mode == "source":
		return {"liquid_depth": 0}
	faces = ("down", "up", "north", "south", "west", "east")
	if mode in faces:
		for key in ("minecraft:cardinal_direction", "minecraft:facing_direction", "minecraft:block_face"):
			if key in fields:
				return {key: mode}
		if "facing_direction" in fields and (name != "ladder" or mode in faces[2:]):
			return {"facing_direction": faces.index(mode)}
	raise ValueError(f"未知的方块简写 {name}@{mode}")


def ParseBlock(spec, explicit=False):
	"""识图时仅返回观测到的状态，建造时补全默认值。"""
	if isinstance(spec, str):
		name, sep, mode = spec.partition("@")
		if sep and not mode:
			raise ValueError("方块简写不完整")
		name = name.removeprefix("minecraft:")
		props = parseMode(name, mode)
	elif isinstance(spec, dict) and isinstance(spec.get("name"), str):
		name = spec["name"].removeprefix("minecraft:")
		props = spec.get("states", {})
	else:
		raise ValueError("需要方块简写或含 name 的材质对象")
	states = BlockStates(name, props)
	result = {"name": name}
	if explicit:
		states = props.copy()
	if states:
		result["states"] = states
	return result


def NewBlockMixer(weights, seed, resolve):
	"""创建按坐标和固定种子选材的混合器。"""
	if not weights or not all(type(w) is int and w > 0 for w in weights.values()):
		raise ValueError("mix 的材质权重必须为正整数")
	choices = [resolve(name) for name in weights]
	ends = []
	total = 0
	for weight in weights.values():
		total += weight
		ends.append(total)

	def selectBlock(pos):
		x, y, z = pos
		n = (x * 73856093 ^ y * 19349663 ^ z * 83492791 ^ seed) & 0xFFFFFFFF
		n = ((n ^ (n >> 16)) * 0x7FEB352D) & 0xFFFFFFFF
		n = ((n ^ (n >> 15)) * 0x846CA68B) & 0xFFFFFFFF
		n = (n ^ (n >> 16)) % total
		for end, b in zip(ends, choices):
			if n < end:
				return b

	return selectBlock
