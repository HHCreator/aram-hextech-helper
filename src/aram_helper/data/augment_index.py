"""把 OCR 读出来的文字对回 ARAMKit 的海克斯名称。

OCR 会出现错字、漏字、多出标点或空格，所以先做归一化再精确匹配，
匹配不上再用编辑相似度找最接近的名称。像「属性！」「属性叠属性！」这种互相包含的
名称，整体相似度比子串匹配更可靠，所以这里不做子串匹配。

同一个海克斯可以登记多种语言的名称（游戏是英文或繁体时，卡片上显示的就是那种语言），
匹配结果统一指向同一个海克斯。英文文字只和英文名称做模糊比较，中文只和中文比较。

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
# 两个字以内的中文只接受完全一致：界面上的「伤害」「防御」「升级」这类短词
# 和很多海克斯名称只差一两个字，模糊匹配会误认。
EXACT_ONLY_MAX_LEN = 2
# 英文字母多、每个字母信息量小，门槛要更高：四个字母以内只认完全一致，
# 模糊匹配至少要 0.75（界面上的 Reroll 和海克斯 Recoil 相似度就有 0.67）。
LATIN_EXACT_ONLY_MAX_LEN = 4
LATIN_MIN_SCORE = 0.75
# 同一段文字在连续几帧里会反复出现，记住最近的匹配结果，省得每秒都重新算一遍相似度
_MEMO_SIZE = 4096
# 对局画面上的文字（玩家名、数字、提示）大多和哪个海克斯都不像：先用两个很便宜的上限（只看长度、
# 只看用了哪些字）筛掉不可能比当前最好的还像的名称，只给剩下的算准确的相似度。结果和挨个算完全一样。


def normalize_name(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    return "".join(ch for ch in text if ch not in _DROP).lower()


def _loose(text: str) -> str:
    """只去空白、统一全半角，保留标点，用来区分只差标点的名称。"""
    text = unicodedata.normalize("NFKC", text or "")
    return "".join(ch for ch in text if not ch.isspace()).lower()


def is_latin(key: str) -> bool:
    """归一化后的文字是否全是英文字母和数字。"""
    return key.isascii()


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
    def __init__(
        self,
        augments: Iterable[AugmentInfo],
        extra_names: Iterable[tuple[str, AugmentInfo]] = (),
    ) -> None:
        """augments 用自己的 name 登记；extra_names 是同一批海克斯在其他语言里的名称。"""
        self._by_norm: dict[str, list[tuple[str, AugmentInfo]]] = {}
        self._ids: set[int] = set()
        for info in augments:
            self._add(info.name, info)
        for name, info in extra_names:
            self._add(name, info)
        self._latin = [k for k in self._by_norm if is_latin(k)]
        self._other = [k for k in self._by_norm if not is_latin(k)]
        self._memo: dict[tuple[str, float], AugmentMatch | None] = {}
        # 每个名称一个比较器：名称那一侧的预处理只做一次
        self._matchers = {k: SequenceMatcher(None, "", k, autojunk=False) for k in self._by_norm}

    def _add(self, name: str, info: AugmentInfo) -> None:
        key = normalize_name(name)
        if not key:
            return
        group = self._by_norm.setdefault(key, [])
        if all(existing.id != info.id for _, existing in group):
            group.append((name, info))
        self._ids.add(info.id)

    def __len__(self) -> int:
        """登记了多少个不同的海克斯。"""
        return len(self._ids)

    def _resolve(self, key: str, text: str, score: float) -> AugmentMatch:
        group = self._by_norm[key]
        if len(group) == 1:
            return AugmentMatch(group[0][1], score, text)
        loose = _loose(text)
        chosen = next((info for name, info in group if _loose(name) == loose), group[0][1])
        return AugmentMatch(chosen, score, text, tuple(info for _, info in group))

    def match(self, text: str, *, min_score: float = DEFAULT_MIN_SCORE) -> AugmentMatch | None:
        memo_key = (text, min_score)
        if memo_key in self._memo:
            return self._memo[memo_key]
        result = self._match(text, min_score)
        if len(self._memo) >= _MEMO_SIZE:
            self._memo.clear()
        self._memo[memo_key] = result
        return result

    def _match(self, text: str, min_score: float) -> AugmentMatch | None:
        key = normalize_name(text)
        if not key:
            return None
        if key in self._by_norm:
            return self._resolve(key, text, 1.0)
        if is_latin(key):
            if len(key) <= LATIN_EXACT_ONLY_MAX_LEN:
                return None
            pool, min_score = self._latin, max(min_score, LATIN_MIN_SCORE)
        else:
            if len(key) <= EXACT_ONLY_MAX_LEN:
                return None
            pool = self._other
        best: tuple[float, int, str] | None = None
        for norm in pool:
            matcher = self._matchers[norm]
            matcher.set_seq1(key)
            floor = min_score if best is None else max(min_score, best[0])
            if matcher.real_quick_ratio() < floor or matcher.quick_ratio() < floor:
                continue   # 再像也比不过当前最好的（或者够不上门槛）
            score = matcher.ratio()
            # 分数相同时，选长度更接近的名称
            tie = -abs(len(norm) - len(key))
            if best is None or (score, tie) > (best[0], best[1]):
                best = (score, tie, norm)
        if best is None or best[0] < min_score:
            return None
        return self._resolve(best[2], text, round(best[0], 3))
