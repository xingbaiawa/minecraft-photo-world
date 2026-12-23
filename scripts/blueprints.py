"""按通用物件名查询 GrabCraft 的公开标题、尺寸与材料表。"""

import argparse
import json
import re
import sys
from html import unescape
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

if __name__ == "__main__":
	sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_io import Check, WriteJSON

site = "https://www.grabcraft.com"
modelID = re.compile(r"[a-z0-9][a-z0-9_-]{0,159}")


class SiteRedirect(HTTPRedirectHandler):
	"""限制公开蓝图库请求的跳转目标。"""

	def redirect_request(self, req, fp, code, msg, headers, newurl):
		dest = urlsplit(newurl)
		Check(dest.scheme == "https" and dest.netloc == "www.grabcraft.com", "外站重定向已停止")
		return super().redirect_request(req, fp, code, msg, headers, newurl)


def readPage(path):
	req = Request(site + path, headers={"Accept": "text/html", "User-Agent": "minecraft-photo-world"})
	with build_opener(SiteRedirect()).open(req, timeout=12) as response:
		Check(response.headers.get_content_type() == "text/html", "未取得公开页面")
		data = response.read(2097153)
		Check(len(data) <= 2097152, "页面过大，请直接阅读来源")
		return data.decode("utf-8", errors="replace")


def plainText(value):
	return " ".join(unescape(re.sub(r"<[^>]+>", " ", value)).split())[:180]


def searchRows(page):
	results = {}
	for key, title in re.findall(r'<h3 class="name">\s*<a href="/minecraft/([^"]+)"[^>]*>(.*?)</a>', page, re.S):
		if modelID.fullmatch(key):
			results[key] = {"id": key, "title": plainText(title), "url": site + "/minecraft/" + key}
	return list(results.values())


def modelInfo(page):
	title = re.search(r'<h1 id="content-title"[^>]*>(.*?)</h1>', page, re.S)
	size = dict(re.findall(r'class="value dimension-([xyz])">\s*(\d+)\s*</td>', page))
	Check(title and set(size) == set("xyz"), "没有可核对的标题和尺寸")
	rows = {}
	for label, amount in re.findall(
		r'<td class="parameter">\s*([^<>]+?)\s*</td>\s*<td class="value">\s*(\d+)\s*(?=<)', page
	):
		if plainText(label) not in ("Skill level", "Block Count"):
			rows[plainText(label)] = int(amount)
	Check(rows, "未读到材料表")
	return {
		"title": plainText(title[1]), "size_xyz": [int(size[k]) for k in "xyz"],
		"materials": rows,
	}


def SearchModels(term):
	"""只发送公开物件关键词，不接受图片、网址或本地路径。"""
	Check(isinstance(term, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 '-]{0,63}", term),
		"请使用简短的英文物件名称")
	path = "/search?" + urlencode({"search": term})
	rows = searchRows(readPage(path))
	Check(rows, "没有可读结果，请更换关键词或来源")
	return {"url": site + path, "results": rows}


def ReadModel(key):
	"""读取并解析公开目录中的指定建造资料。"""
	Check(isinstance(key, str) and modelID.fullmatch(key), "请使用搜索结果中的物件编号")
	path = "/minecraft/" + key
	return {"id": key, "url": site + path, **modelInfo(readPage(path))}


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	group = parser.add_mutually_exclusive_group(required=True)
	group.add_argument("--search", help="英文物件名称")
	group.add_argument("--model", help="结果中的物件编号")
	parser.add_argument("--output", type=Path, help="可选的项目记录路径")
	args = parser.parse_args()
	try:
		if args.output:
			Check(not args.output.exists(), "请使用新的输出文件")
		result = SearchModels(args.search) if args.search is not None else ReadModel(args.model)
		if args.output:
			WriteJSON(args.output, result)
		else:
			print(json.dumps(result, ensure_ascii=False, indent=2))
	except (ValueError, OSError) as exc:
		parser.error(f"资料查询失败，{exc}")


if __name__ == "__main__":
	main()
