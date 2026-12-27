"""工作台本地 HTTP 服务。"""

import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from plan_io import Check, ReadJSON
from registry import FindBlocks
from studio_task import (
	BindMaterial, EvaluatePlan, IsPlanData, ListParts, ListPlans, PickPlan, RenderPlan, ResolvePlan, SavePlan,
)


class StudioHandler(BaseHTTPRequestHandler):
	def log_message(self, format, *args):
		return

	def respond(self, status, body, contentType="application/json; charset=utf-8"):
		data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
		self.send_response(status)
		self.send_header("Content-Type", contentType)
		self.send_header("Content-Length", str(len(data)))
		self.send_header("Cache-Control", "no-store")
		self.end_headers()
		self.wfile.write(data)

	def do_GET(self):
		self.handleRequest(self.readPage)

	def do_POST(self):
		self.handleRequest(self.editPlan)

	def handleRequest(self, action):
		try:
			host = self.headers.get("Host")
			Check(host == self.server.address, "工作台地址不符")
			Check(self.headers.get("Origin", "http://" + host) == "http://" + host, "请求来源不符")
			action(self.server.root)
		except (ValueError, OSError, LookupError, TypeError, AttributeError, ArithmeticError, RecursionError) as error:
			self.respond(400, {"error": str(error)})

	def readPage(self, root):
		url = urlparse(self.path)
		query = parse_qs(url.query)
		if url.path == "/":
			page = Path(__file__).with_name("studio.html")
			return self.respond(200, page.read_bytes(), "text/html; charset=utf-8")
		if url.path == "/api/projects":
			rows = [{"path": str(p.relative_to(root)), "name": ReadJSON(p).get("name", p.stem)} for p in ListPlans(root)]
			return self.respond(200, rows)
		if url.path == "/api/plan":
			path = ResolvePlan(root, query.get("path", [""])[0])
			plan = ReadJSON(path)
			return self.respond(200, {"path": str(path.relative_to(root)), "plan": plan, "parts": ListParts(plan)})
		if url.path == "/api/blocks":
			keyword = query.get("q", [""])[0].lower()
			blocks = FindBlocks(role=query.get("role", [None])[0], shape=query.get("shape", [None])[0])
			return self.respond(200, [row for row in blocks if keyword in row["name"].lower()][:100])
		self.respond(404, {"error": "找不到页面"})

	def editPlan(self, root):
		Check(self.headers.get_content_type() == "application/json", "需要 JSON 请求")
		length = int(self.headers.get("Content-Length", "0"))
		Check(0 < length <= 16 * 1024 * 1024, "请求内容为空或超过 16 MiB")
		payload = json.loads(self.rfile.read(length))
		Check(isinstance(payload, dict) and payload.get("path"), "缺少方案路径")
		path = ResolvePlan(root, payload["path"])
		plan = payload["plan"] if "plan" in payload else ReadJSON(path)
		Check(IsPlanData(plan), "无效方案")
		part = payload.get("part")
		overrides = payload.get("overrides", [])
		camera = payload.get("camera")
		Check(part is None or isinstance(part, str), "部件路径无效")
		Check(isinstance(overrides, list) and all(isinstance(v, str) for v in overrides), "覆盖项无效")
		Check(camera is None or isinstance(camera, dict), "相机应为对象")
		if self.path == "/api/evaluate":
			return self.respond(200, EvaluatePlan(plan, part, overrides))
		if self.path == "/api/render":
			data, _ = RenderPlan(plan, camera, part, overrides)
			return self.respond(200, data, "image/png")
		if self.path == "/api/pick":
			return self.respond(200, PickPlan(plan, camera, payload["u"], payload["v"], part, overrides))
		if self.path == "/api/save":
			Check("plan" in payload, "没有待保存的方案")
			parts = ListParts(plan)
			SavePlan(path, plan)
			return self.respond(200, {"saved": str(path.relative_to(root)), "parts": parts})
		if self.path == "/api/bind":
			alias = payload["alias"]
			parsed = BindMaterial(plan, alias, payload["spec"])
			return self.respond(200, {"alias": alias, "spec": parsed, "plan": plan})
		self.respond(404, {"error": "未知操作"})


def NewStudioServer(root, host="127.0.0.1", port=0):
	"""仅服务本机项目目录。"""
	root = Path(root).resolve()
	Check(root.is_dir(), f"项目目录不存在：{root}")
	Check(host in ("127.0.0.1", "localhost"), "工作台仅可监听本机")
	server = ThreadingHTTPServer(("127.0.0.1", port), StudioHandler)
	server.root = root
	server.address = f"{host}:{server.server_port}"
	return server


def StartStudio(root, host="127.0.0.1", port=0, openBrowser=True):
	"""启动工作台并按需打开浏览器。"""
	server = NewStudioServer(root, host, port)
	url = f"http://{server.address}/"
	print(f"建筑工作台已启动：{url}")
	if openBrowser:
		threading.Timer(.5, lambda: webbrowser.open(url)).start()
	try:
		server.serve_forever()
	except KeyboardInterrupt:
		print("\n工作台已停止")
	finally:
		server.server_close()
