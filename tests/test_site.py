"""下载页（site/ + tools/build_site.py + .github/ISSUE_TEMPLATE）的测试。不联网。"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
TEMPLATES = ROOT / ".github" / "ISSUE_TEMPLATE"

_spec = importlib.util.spec_from_file_location("build_site", ROOT / "tools" / "build_site.py")
build_site = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_site)

INDEX = (SITE / "index.html").read_text(encoding="utf-8")
APP_JS = (SITE / "app.js").read_text(encoding="utf-8")

ZIP = "AramHexHelper-v9.9.9-win64.zip"
LATEST = {
    "tag_name": "v9.9.9",
    "published_at": "2026-12-20T10:00:00Z",
    "html_url": "https://github.com/HHCreator/aram-hextech-helper/releases/tag/v9.9.9",
    "body_html": "<p>新版本</p></script><script>alert(1)</script>\u2028",
    "assets": [
        {"name": ZIP, "size": 116501250, "digest": "sha256:" + "ab" * 32,
         "browser_download_url": f"https://github.com/HHCreator/aram-hextech-helper/releases/download/v9.9.9/{ZIP}"},
        {"name": ZIP + ".sha256", "size": 97, "browser_download_url": "https://example.invalid/sha"},
    ],
}


def embedded(html: str):
    match = build_site.DATA_RE.search(html)
    assert match, "index.html 里没有 release-data"
    return json.loads(match.group(2))


def test_build_offline(tmp_path: Path):
    out = tmp_path / "site"
    assert build_site.main(["--offline", "--out", str(out)]) == 0
    html = (out / "index.html").read_text(encoding="utf-8")
    assert embedded(html) is None
    for name in ("app.js", "style.css", "icon.png"):
        assert (out / name).is_file(), name
    images = build_site.referenced_images(html)
    assert "augment-overlay-preview.png" in images and "augment-overlay-preview-en.png" in images
    for name in images:
        assert (out / "images" / name).is_file(), name
    # 再生成一次：上次生成的文件夹可以覆盖
    assert build_site.main(["--offline", "--out", str(out)]) == 0


def test_build_with_release(tmp_path: Path):
    saved = tmp_path / "latest.json"
    saved.write_text(json.dumps(LATEST), encoding="utf-8")
    out = tmp_path / "site"
    build_site.main(["--release-json", str(saved), "--out", str(out)])
    html = (out / "index.html").read_text(encoding="utf-8")
    script = build_site.DATA_RE.search(html).group(2)
    assert "</" not in script and "\u2028" not in script   # 发布说明里的 </script> 不会提前结束 <script>
    info = embedded(html)
    assert info["tag"] == "v9.9.9"
    assert info["asset"] == {"name": ZIP, "url": LATEST["assets"][0]["browser_download_url"],
                             "size": 116501250, "sha256": "ab" * 32}
    assert info["notes_html"] == LATEST["body_html"]
    assert info["versions"] == ["v9.9.9"]


def test_release_info_uses_sha256_file_without_digest():
    latest = json.loads(json.dumps(LATEST))
    del latest["assets"][0]["digest"]
    asked = []

    def sha256_file(url):
        asked.append(url)
        return "cd" * 32

    info = build_site.release_info(latest, ["v9.9.8", "v9.9.9"], sha256_file=sha256_file)
    assert asked == ["https://example.invalid/sha"]
    assert info["asset"]["sha256"] == "cd" * 32
    assert info["versions"] == ["v9.9.9", "v9.9.8"]


def test_release_info_without_zip_or_release():
    assert build_site.release_info(None) is None
    latest = dict(LATEST, assets=[{"name": "Source.zip", "browser_download_url": "x", "size": 1}])
    assert build_site.release_info(latest)["asset"] is None


def test_refuses_to_replace_other_folders(tmp_path: Path):
    (tmp_path / "keep.txt").write_text("别删我", encoding="utf-8")
    with pytest.raises(SystemExit):
        build_site.main(["--offline", "--out", str(tmp_path)])
    assert (tmp_path / "keep.txt").exists()
    # 仓库本身、它的上级和源文件夹永远不删（只问一下，不真的去试）
    for folder in (ROOT, ROOT.parent, build_site.SITE, build_site.IMAGES):
        assert not build_site._safe_to_replace(folder)


def _template_fields(path: Path) -> dict[str, str]:
    """issue 表单里每一项的 id → 类型（input / textarea / dropdown …）。"""
    fields, kind = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        if m := re.match(r"\s*- type: (\w+)", line):
            kind = m.group(1)
        elif m := re.match(r"\s*id: ([\w-]+)", line):
            fields[m.group(1)] = kind
    return fields


def test_bug_form_matches_issue_template():
    form = re.search(r'<form[^>]*id="bug-form".*?</form>', INDEX, re.S).group(0)
    names = re.findall(r'<(?:input|select|textarea)\b[^>]*\bname="([\w-]+)"', form)
    template = re.search(r'name="template" value="([\w.-]+)"', form).group(1)
    fields = _template_fields(TEMPLATES / template)
    for name in names:
        if name in ("template", "title"):
            continue
        # 只有 input / textarea 能用链接参数预先填好
        assert fields.get(name) in ("input", "textarea"), f"表单里的 {name} 在 {template} 里不是 input / textarea"
    for required in ("version", "what-happened", "diagnostics"):
        assert required in fields


def test_links_point_to_existing_files():
    for path in set(re.findall(r"aram-hextech-helper/blob/main/([\w./-]+)", INDEX)):
        assert (ROOT / path).is_file(), path
    for name in set(re.findall(r"[?&]template=([\w.-]+)", INDEX)):
        assert (TEMPLATES / name).is_file(), name


def test_both_languages_everywhere():
    assert INDEX.count('data-lang="zh"') == INDEX.count('data-lang="en"')
    for attr in ("placeholder", "alt", "src", "href"):
        for tag in re.findall(rf"<[^>]*\bdata-en-{attr}=[^>]*>", INDEX):
            assert re.search(rf'\s{attr}="', tag), tag
    for option in re.findall(r"<option\b[^>]*>", INDEX):
        assert "data-en=" in option, option


def test_script_text_has_both_languages():
    def keys(block: str) -> list[str]:
        return re.findall(r"^\s{6}(\w+):", block, re.M)

    zh = re.search(r"\n    zh: \{(.*?)\n    \},", APP_JS, re.S).group(1)
    en = re.search(r"\n    en: \{(.*?)\n    \},", APP_JS, re.S).group(1)
    assert keys(zh) and keys(zh) == keys(en)
