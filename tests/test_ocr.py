"""文字识别引擎的省 CPU 设置。CI 上装的 RapidOCR 版本和本地可能不一样（1.2.x / 1.4.x），两种都要管用。"""

from __future__ import annotations

import sys

import pytest
from PIL import Image, ImageDraw, ImageFont

from aram_helper.vision.ocr import DET_MAX_SIDE, OCR_THREADS, tune_rapid_config


def test_tune_config_new_layout():
    # 1.4.x 的 config.yaml
    config = {
        "Global": {"use_cls": True, "width_height_ratio": 8, "intra_op_num_threads": -1, "inter_op_num_threads": -1},
        "Det": {"limit_side_len": 736, "limit_type": "min", "intra_op_num_threads": -1, "inter_op_num_threads": -1},
        "Cls": {"intra_op_num_threads": -1, "inter_op_num_threads": -1},
        "Rec": {"intra_op_num_threads": -1, "inter_op_num_threads": -1},
    }
    tuned = tune_rapid_config(config)
    assert tuned["Global"]["use_cls"] is False and tuned["Global"]["width_height_ratio"] == -1
    assert tuned["Det"]["limit_type"] == "max" and tuned["Det"]["limit_side_len"] == DET_MAX_SIDE
    for section in ("Global", "Det", "Cls", "Rec"):
        assert tuned[section]["intra_op_num_threads"] == OCR_THREADS
        assert tuned[section]["inter_op_num_threads"] == 1


def test_tune_config_old_layout():
    # 1.2.x 的 config.yaml：没有线程设置，方向分类叫 use_angle_cls
    config = {"Global": {"use_angle_cls": True, "width_height_ratio": 8}, "Det": {"limit_side_len": 736}}
    tuned = tune_rapid_config(config)
    assert tuned["Global"]["use_angle_cls"] is False and "use_cls" not in tuned["Global"]
    assert tuned["Det"]["limit_side_len"] == DET_MAX_SIDE


def _walk(obj, found, seen, depth=0):
    """在 RapidOCR 对象里找推理会话和几个关键设置（不同版本藏的位置不一样）。"""
    import onnxruntime as ort

    if id(obj) in seen or depth > 6:
        return
    seen.add(id(obj))
    if isinstance(obj, ort.InferenceSession):
        found["sessions"].append(obj)
        return
    attrs = getattr(obj, "__dict__", None)
    if not attrs:
        return
    for key, value in attrs.items():
        if key in ("limit_side_len", "limit_type", "use_cls", "use_angle_cls", "width_height_ratio"):
            found.setdefault(key, set()).add(value)
        if isinstance(value, (int, float, str, bytes, bool, type(None))):
            continue
        children = value.values() if isinstance(value, dict) else value if isinstance(value, (list, tuple)) else [value]
        for child in children:
            _walk(child, found, seen, depth + 1)


@pytest.fixture(scope="module")
def engine():
    pytest.importorskip("rapidocr_onnxruntime", reason="没装 RapidOCR", exc_type=ImportError)
    from aram_helper.vision.ocr import RapidOcrEngine

    return RapidOcrEngine()


def test_real_engine_is_tuned(engine):
    import onnxruntime as ort

    found = {"sessions": []}
    _walk(engine._ocr, found, set())
    assert len(found["sessions"]) >= 2  # 至少有检测和识别
    for session in found["sessions"]:
        options = session.get_session_options()
        assert options.intra_op_num_threads == OCR_THREADS
        assert options.inter_op_num_threads == 1
    assert found.get("limit_side_len") == {DET_MAX_SIDE} and found.get("limit_type") == {"max"}
    assert found.get("width_height_ratio") == {-1}
    assert not ({True} & (found.get("use_cls", set()) | found.get("use_angle_cls", set())))
    # 创建完就把替换的函数还原了，不影响别的代码
    for name, module in list(sys.modules.items()):
        if name.startswith("rapidocr_onnxruntime") and hasattr(module, "InferenceSession"):
            assert module.InferenceSession is ort.InferenceSession


def test_real_engine_reads_a_wide_band(engine):
    # 和游戏里截的横带差不多扁：1600×130
    image = Image.new("RGB", (1600, 130), (20, 24, 36))
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=34)
    draw.text((160, 45), "Bouncing Bees", font=font, fill=(240, 230, 210))
    draw.text((900, 45), "Glass Cannon", font=font, fill=(240, 230, 210))
    lines = engine.recognize(image)
    texts = " | ".join(line.text for line in lines).lower()
    assert "bouncing" in texts and "cannon" in texts
    bees = next(line for line in lines if "bouncing" in line.text.lower())
    assert 100 < bees.cx < 600 and 30 < bees.cy < 100  # 坐标是原图上的
