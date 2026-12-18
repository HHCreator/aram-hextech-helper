#!/usr/bin/env python3
"""组装下载页（GitHub Pages）：把 site/ 复制到 _site/，配上截图和程序图标，把最新版本的信息写进 index.html。

    python tools/build_site.py                 # 问 GitHub 最新发布的版本（有 GITHUB_TOKEN 时带上）
    python tools/build_site.py --offline       # 不联网：下载按钮先指向 Releases 页，网页打开后自己去问 GitHub
    python -m http.server 8000 -d _site        # 本地预览：http://localhost:8000

写进网页的是：版本号、zip 的下载地址、大小、SHA256、发布时间、发布说明（GitHub 转好的 HTML）和最近几个版本号。
网页打开后 site/app.js 还会再问一次 GitHub，所以这里的旧了也不要紧，只是多一次请求。

只用标准库，GitHub Actions（.github/workflows/pages.yml）里不用另外装东西。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
IMAGES = ROOT / "docs" / "images"
ICON = ROOT / "src" / "aram_helper" / "assets" / "icon.png"
DEFAULT_REPO = "HHCreator/aram-hextech-helper"
API = "https://api.github.com"

ZIP_RE = re.compile(r"^AramHexHelper-.+-win64\.zip$")
DATA_RE = re.compile(r'(<script id="release-data" type="application/json">)(.*?)(</script>)', re.S)
IMAGE_RE = re.compile(r"\bimages/([\w.-]+\.(?:png|jpe?g|webp|gif))")
MAX_VERSIONS = 10


def _get(url: str, token: str | None, accept: str = "application/vnd.github+json", timeout: float = 30):
    request = urllib.request.Request(url, headers={
        "Accept": accept,
        "User-Agent": "aram-hextech-helper-site-build",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_latest(repo: str, token: str | None) -> dict | None:
    """GitHub API 的 releases/latest（带 GitHub 转好的发布说明 HTML）。还没有发布过版本时返回 None。"""
    try:
        data = _get(f"{API}/repos/{repo}/releases/latest", token, accept="application/vnd.github.full+json")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    return json.loads(data)


def fetch_versions(repo: str, token: str | None) -> list[str]:
    data = json.loads(_get(f"{API}/repos/{repo}/releases?per_page=30", token))
    return [r["tag_name"] for r in data if not r.get("draft") and not r.get("prerelease")][:MAX_VERSIONS]


def fetch_sha256_file(url: str) -> str:
    """没有 digest 时读发布附带的 <zip>.sha256（“哈希  文件名”）。"""
    text = _get(url, None, accept="application/octet-stream").decode("utf-8", "replace")
    value = text.split()[0].lower() if text.split() else ""
    return value if re.fullmatch(r"[0-9a-f]{64}", value) else ""


def release_info(latest: dict | None, versions: list[str] | None = None,
                 sha256_file=None) -> dict | None:
    """releases/latest 的回复 → 网页用的几项（和 site/app.js 的 fromApi() 一样）。"""
    if not latest or not latest.get("tag_name"):
        return None
    assets = latest.get("assets") or []
    zip_asset = next((a for a in assets if ZIP_RE.match(a.get("name", ""))), None)
    asset = None
    if zip_asset:
        digest = zip_asset.get("digest") or ""
        sha = digest[len("sha256:"):] if digest.startswith("sha256:") else ""
        if not sha and sha256_file:
            side = next((a for a in assets if a.get("name") == zip_asset["name"] + ".sha256"), None)
            if side:
                sha = sha256_file(side["browser_download_url"])
        asset = {
            "name": zip_asset["name"],
            "url": zip_asset["browser_download_url"],
            "size": zip_asset.get("size") or 0,
            "sha256": sha,
        }
    tag = latest["tag_name"]
    versions = [tag] + [v for v in (versions or []) if v != tag]
    return {
        "tag": tag,
        "published_at": latest.get("published_at") or "",
        "html_url": latest.get("html_url") or "",
        "notes_html": latest.get("body_html") or "",
        "asset": asset,
        "versions": versions[:MAX_VERSIONS],
    }


def embed_release(html: str, info: dict | None) -> str:
    """把版本信息写进 index.html 的 <script id="release-data" type="application/json">。"""
    if not DATA_RE.search(html):
        raise SystemExit('site/index.html 里找不到 <script id="release-data" type="application/json">')
    # 放在 <script> 里的 JSON 不能出现 "</"（会被当成 </script>），也顺手转义 U+2028/2029
    data = (json.dumps(info, ensure_ascii=False, separators=(",", ":"))
            .replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
    return DATA_RE.sub(lambda m: m.group(1) + data + m.group(3), html, count=1)


def referenced_images(html: str) -> list[str]:
    return sorted(set(IMAGE_RE.findall(html)))


def _safe_to_replace(out: Path) -> bool:
    out = out.resolve()
    if out in (SITE, IMAGES) or ROOT.is_relative_to(out):   # 不能是仓库本身、它的上级或源文件夹
        return False
    return not out.exists() or not any(out.iterdir()) or (out / "index.html").exists()


def build(out: Path, info: dict | None) -> list[Path]:
    """生成网页文件夹，返回写出的文件。"""
    if not _safe_to_replace(out):
        raise SystemExit(f"{out} 不是空文件夹，也不像是上次生成的网页，不覆盖它")
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(SITE, out)
    shutil.copy2(ICON, out / "icon.png")

    index = out / "index.html"
    html = index.read_text(encoding="utf-8")
    missing = []
    (out / "images").mkdir(exist_ok=True)
    for name in referenced_images(html):
        source = IMAGES / name
        if source.is_file():
            shutil.copy2(source, out / "images" / name)
        else:
            missing.append(name)
    if missing:
        raise SystemExit("网页用到的图片在 docs/images 里找不到：" + "、".join(missing))
    index.write_text(embed_release(html, info), encoding="utf-8", newline="\n")
    return sorted(p for p in out.rglob("*") if p.is_file())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="组装下载页（GitHub Pages）")
    parser.add_argument("--out", type=Path, default=ROOT / "_site", help="输出文件夹（默认 _site）")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY") or DEFAULT_REPO)
    parser.add_argument("--offline", action="store_true", help="不问 GitHub，网页里不写版本信息")
    parser.add_argument("--release-json", type=Path,
                        help="用保存好的 releases/latest 回复（JSON 文件），不联网；测试用")
    args = parser.parse_args(argv)

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if args.release_json:
        info = release_info(json.loads(args.release_json.read_text(encoding="utf-8")))
    elif args.offline:
        info = None
    else:
        latest = fetch_latest(args.repo, token)
        versions = fetch_versions(args.repo, token) if latest else []
        info = release_info(latest, versions, sha256_file=fetch_sha256_file)

    files = build(args.out, info)
    if info:
        asset = info["asset"] or {}
        print(f"最新版本 {info['tag']}：{asset.get('name', '（没有 zip）')}，"
              f"{asset.get('size', 0) / 1048576:.0f} MB，SHA256 {asset.get('sha256') or '（没有）'}")
    else:
        print("网页里没写版本信息（下载按钮指向 Releases 页）")
    print(f"已生成 {args.out}：{len(files)} 个文件")
    return 0


if __name__ == "__main__":
    sys.exit(main())
