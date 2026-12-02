"""把 OCR 读出来的文字对回 ARAMKit 的海克斯名称。

OCR 会出现错字、漏字、多出标点或空格，所以先做归一化再精确匹配，
匹配不上再用编辑相似度找最接近的名称。像「属性！」「属性叠属性！」这种互相包含的
名称，整体相似度比子串匹配更可靠，所以这里不做子串匹配。

注意有极少数海克斯只差一个标点（16.23 版本里「罪恶快感」和「罪恶快感！」是两张
不同的卡）。去掉标点后会撞名，这时先按保留标点的写法比对；仍分不清就返回第一个，
并把所有候选放在 candidates 里，交给界面或图标比对去区分。
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Iterable

from aram_helper.data.models import AugmentInfo

# 归一化时去掉的字符：空白和常见中英文标点。名称里的「：」「！」在游戏里有时被 OCR 漏掉。
_DROP = set(" \t\r\n　:：·・!！?？,，.。、-—–_'\"“”‘’()（）[]【】「」")

DEFAULT_MIN_SCORE = 0.6
# 两个字以内的文字只接受完全一致：界面上的「伤害」「防御」「升级」这类短词
# 和很多海克斯名称只差一两个字，模糊匹配会误认。
EXACT_ONLY_MAX_LEN = 2


def normalize_name(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    return "".join(ch for ch in text if ch not in _DROP).lower()


def _loose(text: str) -> str:
    """只去空白、统一全半角，保留标点，用来区分只差标点的名称。"""
    text = unicodedata.normalize("NFKC", text or "")
    return "".join(ch for ch in text if not ch.isspace()).lower()


@dataclass(frozen=True)
class AugmentMatch:
    augment: AugmentInfo
    score: float  # 1.0 表示归一化后完全一致
    text: str
    candidates: tuple[AugmentInfo, ...] = ()  # 只差标点、无法区分时的全部候选

    @property
    def ambiguous(self) -> bool:
        return len(self.candidates) > 1


class AugmentIndex:
    def __init__(self, augments: Iterable[AugmentInfo]) -> None:
        self._by_norm: dict[str, list[AugmentInfo]] = {}
        self._count = 0
        for info in augments:
            key = normalize_name(info.name)
            if key:
                self._by_norm.setdefault(key, []).append(info)
                self._count += 1

    def __len__(self) -> int:
        return self._count

    def _resolve(self, key: str, text: str, score: float) -> AugmentMatch:
        group = self._by_norm[key]
        if len(group) == 1:
            return AugmentMatch(group[0], score, text)
        loose = _loose(text)
        chosen = next((info for info in group if _loose(info.name) == loose), group[0])
        return AugmentMatch(chosen, score, text, tuple(group))

    def match(self, text: str, *, min_score: float = DEFAULT_MIN_SCORE) -> AugmentMatch | None:
        key = normalize_name(text)
        if not key:
            return None
        if key in self._by_norm:
            return self._resolve(key, text, 1.0)
        if len(key) <= EXACT_ONLY_MAX_LEN:
            return None
        best: tuple[float, int, str] | None = None
        for norm in self._by_norm:
            score = SequenceMatcher(None, key, norm, autojunk=False).ratio()
            # 分数相同时，选长度更接近的名称
            tie = -abs(len(norm) - len(key))
            if best is None or (score, tie) > (best[0], best[1]):
                best = (score, tie, norm)
        if best is None or best[0] < min_score:
            return None
        return self._resolve(best[2], text, round(best[0], 3))
