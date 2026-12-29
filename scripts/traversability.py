"""检查站位、踏步、短跳和竖梯。"""

from collections import deque

from materials import FlowerColors
from plan_io import Check
from registry import BlockRegistry, IsHalfSlab, Lanterns

moveDirs = ((1, 0), (-1, 0), (0, 1), (0, -1))
ladderDirs = {2: (0, 1), 3: (0, -1), 4: (1, 0), 5: (-1, 0)}
clearBlocks = set(FlowerColors) | {
	"air", "structure_void", "tall_grass", "large_fern", "short_dry_grass", "tall_dry_grass",
	"blue_orchid", "lily_of_the_valley", "pale_hanging_moss", "deadbush", "pink_petals",
	"peony", "rose_bush", "lilac", "sunflower", "torchflower", "wildflowers",
}
gapBlocks = clearBlocks | {"water", "flowing_water", "lava", "flowing_lava", "bubble_column"}
invalidFloors = gapBlocks | Lanterns | {
	"ladder", "trapdoor", "torch", "fence_gate", "lever", "scaffolding", "rail", "redstone_wire",
	"fire", "soul_fire", "campfire", "soul_campfire", "powder_snow", "snow_layer", "vine", "web",
	"candle", "cake", "flower_pot", "sea_pickle", "glow_lichen", "trip_wire", "tripwire_hook",
	"frame", "glow_frame", "pointed_dripstone", "bamboo", "hanging_roots", "waterlily",
	"wheat", "carrots", "potatoes", "beetroot", "nether_wart", "kelp", "seagrass", "reeds",
	"twisting_vines", "weeping_vines", "bush", "sweet_berry_bush", "cactus_flower", "wither_rose",
	"portal", "end_portal", "end_gateway", "frog_spawn", "leaf_litter", "sculk_vein", "resin_clump",
}
floorBlocks = {
	name for name in BlockRegistry
	if name not in invalidFloors and not name.startswith(("light_block", "colored_torch_"))
	and not name.endswith((
		"_fence", "_wall", "_pane", "_door", "_trapdoor", "_carpet", "_fence_gate", "_bars",
		"_chain", "_torch", "_sign", "_button", "_rod", "_rail", "_banner", "_pressure_plate",
		"_candle", "_cake", "_sapling", "_tulip", "_mushroom", "_fungus", "_coral",
		"_crop", "_skull", "_head", "_coral_fan", "_coral_wall_fan", "_repeater", "_comparator",
	))
}


def InRegion(pos, box):
	"""判断坐标是否落在闭区间内。"""
	x, y, z = pos
	(a, b, c), (u, v, w) = box
	return a <= x <= u and b <= y <= v and c <= z <= w


def HasSupport(blocks, pos):
	"""检查脚下方块能否用作落脚面。"""
	return blocks.get(pos, ("air",))[0] in floorBlocks


def IsClear(blocks, pos):
	"""检查通道净空，门扇和竖梯另行判断。"""
	return blocks.get(pos, ("air",))[0] in clearBlocks


def LadderBack(pos, states):
	"""按梯面朝向返回背板坐标。"""
	step = ladderDirs.get(dict(states).get("facing_direction"))
	if step:
		x, y, z = pos
		return x + step[0], y, z + step[1]


def HasLadderBack(blocks, pos):
	"""只认有完整侧面的常规背板。"""
	if not HasSupport(blocks, pos):
		return False
	name = blocks[pos][0]
	return not IsHalfSlab(name) and not name.endswith("_stairs")


def ladderFace(blocks, pos):
	name, states = blocks.get(pos, ("air", ()))
	if name == "ladder":
		back = LadderBack(pos, states)
		if back and HasLadderBack(blocks, back):
			return dict(states)["facing_direction"]


def bodyFits(blocks, pos):
	x, y, z = pos
	head = x, y + 1, z
	return (
		-63 <= y <= 318
		and (IsClear(blocks, pos) or ladderFace(blocks, pos) is not None)
		and (IsClear(blocks, head) or ladderFace(blocks, head) is not None)
	)


def CanStand(blocks, pos):
	"""检查立足面和两格净空。"""
	x, y, z = pos
	return HasSupport(blocks, (x, y - 1, z)) and bodyFits(blocks, pos)


def openDoor(blocks, x, y, z, dx):
	"""沿门洞法线直穿打开且上下配对的门。"""
	name, states = blocks[x, y, z]
	other, upper = blocks.get((x, y + 1, z), ("air", ()))
	if name != other or not HasSupport(blocks, (x, y - 1, z)):
		return False
	base = dict(states)
	faces = ("east", "west") if dx else ("north", "south")
	return (
		base.get("open_bit") and base.get("upper_block_bit") is False
		and base.get("minecraft:cardinal_direction") in faces
		and dict(upper).get("upper_block_bit") is True
	)


def bottomSlab(block):
	name, states = block
	return IsHalfSlab(name) and ("minecraft:vertical_half", "top") not in states


def canStep(blocks, low, high, direction, walk, descending=False):
	"""升降共用低侧净空，方向指向高处。"""
	x, y, z = low
	a, _, c = high
	if not IsClear(blocks, (x, y + 2, z)):
		return False
	lower = blocks[x, y - 1, z]
	upper = blocks[a, y, c]
	half = bottomSlab(lower)
	if descending and not walk:
		return not half or bottomSlab(upper)
	if bottomSlab(upper):
		return not half or not walk
	if not walk and not half and lower[0] != "honey_block":
		return True
	if walk and half:
		return False
	name, states = upper
	if not name.endswith("_stairs"):
		return False
	props = dict(states)
	return not props.get("upside_down_bit") and props.get("weirdo_direction") == direction


def canJump(blocks, start, middle, landing):
	"""同高跨一格缺口。两端留三格，弧顶按四格净高检查。"""
	x, y, z = start
	a, _, c = middle
	u, _, w = landing
	return (
		y <= 316
		and IsClear(blocks, (x, y + 2, z))
		and IsClear(blocks, (a, y + 1, c))
		and IsClear(blocks, (a, y + 2, c))
		and IsClear(blocks, (a, y + 3, c))
		and IsClear(blocks, (u, y + 2, w))
		and blocks[x, y - 1, z][0] != "honey_block"
		and not bottomSlab(blocks[x, y - 1, z])
		and not bottomSlab(blocks[u, y - 1, w])
	)


def FindUnreachable(blocks, start, goals, strict=None, avoid=(), *, movement="normal", within=None):
	"""返回未到达的站位。旧参数 strict 仅保留调用兼容性。"""
	Check(movement in ("normal", "walk"), "路线 movement 应为 normal 或 walk")
	walk = movement == "walk"
	limited = within is not None or bool(avoid)

	def allowed(pos):
		return (within is None or InRegion(pos, within)) and not any(InRegion(pos, box) for box in avoid)

	pending = set(goals)
	if not pending or not CanStand(blocks, start) or not allowed(start):
		return pending
	queue = deque([start])
	seen = {start}

	def visit(pos):
		if not limited or allowed(pos):
			seen.add(pos)
			queue.append(pos)

	while pending and queue:
		current = queue.popleft()
		x, y, z = current
		face = ladderFace(blocks, current) if not walk and current in blocks else None
		# 梯上的悬空位置只供攀爬，不能算作站立目标。
		grounded = face is None or HasSupport(blocks, (x, y - 1, z))
		if grounded:
			pending.discard(current)
			if not pending:
				break
		if face:
			for dy in (1, -1):
				rung = x, y + dy, z
				if rung not in seen and ladderFace(blocks, rung) == face and bodyFits(blocks, rung):
					visit(rung)
		for direction, (dx, dz) in enumerate(moveDirs):
			a, c = x + dx, z + dz
			side = a, y, c
			if side in seen:
				continue
			if CanStand(blocks, side):
				visit(side)
				continue
			block = blocks.get(side)
			if block and block[0] == "ladder":
				if not walk and ladderFace(blocks, side) and bodyFits(blocks, side):
					visit(side)
				continue
			if block and block[0].endswith("_door"):
				end = a + dx, y, c + dz
				if (
					grounded and end not in seen and openDoor(blocks, a, y, c, dx)
					and CanStand(blocks, end) and (not limited or allowed(side))
				):
					visit(end)
				continue
			if block and block[0] in floorBlocks:
				up = a, y + 1, c
				if up in seen or not bodyFits(blocks, up) or (limited and not allowed((x, y + 1, z))):
					continue
				if face:
					if IsClear(blocks, (x, y + 1, z)) and IsClear(blocks, (x, y + 2, z)):
						visit(up)
				elif canStep(blocks, current, up, direction, walk):
					visit(up)
				continue
			if not grounded or (block and block[0] not in clearBlocks) or (limited and not allowed(side)):
				continue
			down = a, y - 1, c
			if down not in seen and IsClear(blocks, (a, y + 1, c)):
				if not walk and down in blocks and ladderFace(blocks, down) and bodyFits(blocks, down):
					visit(down)
				elif CanStand(blocks, down) and canStep(blocks, down, current, direction ^ 1, walk, descending=True):
					visit(down)
			if walk or blocks.get(down, ("air",))[0] not in gapBlocks:
				continue
			end = a + dx, y, c + dz
			if end in seen or not CanStand(blocks, end) or not canJump(blocks, current, side, end):
				continue
			if limited and not all(allowed((i, y + 1, j)) for i, _, j in (current, side, end)):
				continue
			visit(end)
	return pending
