"""多机位共用的方块索引。"""

from array import array


class BlockVolume:
	"""持有局部边界内的调色板索引方块体。"""

	def __init__(self, bounds, cells, palette):
		self.low, self.high = bounds
		self.cells = cells
		self.palette = palette
		self.width = self.high[0] - self.low[0] + 1
		self.layer = self.width * (self.high[2] - self.low[2] + 1)

	def get(self, pos, default=None):
		x, y, z = pos
		a, b, c = self.low
		d, e, f = self.high
		if a <= x <= d and b <= y <= e and c <= z <= f:
			idx = (x - a) + (z - c) * self.width + (y - b) * self.layer
			return self.palette[self.cells[idx]] or default
		return default


def NewBlockVolume(blocks, bounds):
	"""NewBlockVolume 用局部坐标索引调色板。稀疏或过大的选区沿用坐标表。"""
	(a, b, c), (d, e, f) = bounds
	width = d - a + 1
	layer = width * (f - c + 1)
	size = layer * (e - b + 1)
	if size > min(16 * 1024 * 1024, len(blocks) * 96):
		return blocks
	indices = {}
	cells = bytearray(size)
	for (x, y, z), block in blocks.items():
		key = indices.get(block)
		if key is None:
			key = len(indices) + 1
			if key == 256:
				cells = array("H", iter(cells))
			if key > 65535:
				return blocks
			indices[block] = key
		cells[(x - a) + (z - c) * width + (y - b) * layer] = key
	return BlockVolume(bounds, cells, [None, *indices])
