from __future__ import annotations

import json
from pathlib import Path

from aram_helper.game.lcu import LcuCredentials, LcuError
from aram_helper.game.watcher import DISCOVERY_RETRY_S, LOCALE_RETRY_S, ChampSelectWatcher

FIXTURES = Path(__file__).parent / "fixtures" / "lcu"
SESSION = json.loads((FIXTURES / "champ_select_session.json").read_text(encoding="utf-8"))
GAMEFLOW = json.loads((FIXTURES / "gameflow_session_mayhem.json").read_text(encoding="utf-8"))


class FakeLcu:
    def __init__(self, phase="ChampSelect", fail=False, locale="zh_CN"):
        self.phase, self.fail, self.closed, self.locale = phase, fail, False, locale
        self.locale_calls = 0

    def region_locale(self):
        if self.fail:
            raise LcuError("gone")
        self.locale_calls += 1
        return self.locale

    def gameflow_phase(self):
        if self.fail:
            raise LcuError("gone")
        return self.phase

    def gameflow_session(self):
        return GAMEFLOW

    def champ_select_session(self):
        return SESSION if self.phase == "ChampSelect" else None

    def close(self):
        self.closed = True


def make(fake, lcu=None, creds=True):
    now = [0.0]
    finds = []

    def find():
        finds.append(now[0])
        return LcuCredentials(port=1, password="x") if creds else None

    lcu = lcu or FakeLcu()
    watcher = ChampSelectWatcher(fake.client(), find=find, make_client=lambda c: lcu, clock=lambda: now[0])
    return watcher, now, finds, lcu


def test_champ_select_snapshot(fake):
    watcher, *_ = make(fake)
    snap = watcher.poll()
    assert snap.connected and snap.in_champ_select
    assert snap.queue.is_mayhem
    assert snap.data_version == "16.23"
    assert snap.rows[0].champion_id == 25 and snap.rows[0].source == "mine"


def test_not_in_champ_select(fake):
    watcher, *_ = make(fake, lcu=FakeLcu(phase="InProgress"))
    snap = watcher.poll()
    assert snap.connected and not snap.rows and snap.status == "对局进行中"


def test_discovery_is_throttled_when_client_missing(fake):
    watcher, now, finds, _ = make(fake, creds=False)
    assert not watcher.poll().connected
    now[0] += 1
    watcher.poll()
    assert len(finds) == 1
    now[0] += DISCOVERY_RETRY_S
    watcher.poll()
    assert len(finds) == 2


def test_reconnects_after_client_disappears(fake):
    lcu = FakeLcu(fail=True)
    watcher, now, finds, _ = make(fake, lcu=lcu)
    snap = watcher.poll()
    assert not snap.connected and lcu.closed
    lcu.fail = False
    snap = watcher.poll()  # 断开后立刻重新查找，不等节流
    assert snap.connected and len(finds) == 2


def test_aramkit_failure_reported(fake):
    fake.offline = True
    watcher, *_ = make(fake)
    snap = watcher.poll()
    assert snap.connected and not snap.rows and "ARAMKit" in snap.status
    assert "data.aramkit.cn：连不上" in snap.data_error


def test_data_status_known_before_champ_select(fake):
    # 一启动就去取数据版本，主窗口不用等到选人才知道数据连没连上、用的哪个地址
    watcher, *_ = make(fake, lcu=FakeLcu(phase="Lobby"))
    snap = watcher.poll()
    assert (snap.data_version, snap.data_source, snap.data_error) == ("16.23", "data.aramkit.cn", "")
    watcher, *_ = make(fake, creds=False)
    snap = watcher.poll()
    assert not snap.connected and snap.data_version == "16.23"


def test_data_recovers_without_restarting(fake):
    from conftest import CN, COM

    fake.broken = {"data.aramkit.cn": "connect", "data.aramkit.com": "403"}
    now = [1000.0]
    client = fake.client(origins=(CN, COM), clock=lambda: now[0])
    watcher = ChampSelectWatcher(client, find=lambda: LcuCredentials(port=1, password="x"),
                                 make_client=lambda c: FakeLcu(), clock=lambda: now[0])
    snap = watcher.poll()
    assert not snap.rows and "data.aramkit.com：HTTP 403" in snap.data_error
    fake.broken = {"data.aramkit.cn": "connect"}   # 英文站的数据地址好了
    now[0] += 31
    snap = watcher.poll()
    assert snap.rows and snap.data_source == "data.aramkit.com" and snap.data_error == ""


def test_locale_read_once_and_reported(fake):
    watcher, now, _, lcu = make(fake, lcu=FakeLcu(phase="InProgress", locale="en_US"))
    assert watcher.poll().locale == "en_US"
    watcher.poll()
    assert lcu.locale_calls == 1 and watcher.locale == "en_US"


def test_locale_retried_when_client_not_ready(fake):
    lcu = FakeLcu(phase="Lobby", locale=None)
    watcher, now, _, _ = make(fake, lcu=lcu)
    assert watcher.poll().locale == ""
    now[0] += 1
    watcher.poll()
    assert lcu.locale_calls == 1  # 不会每秒都问
    lcu.locale = "zh_TW"
    now[0] += LOCALE_RETRY_S
    assert watcher.poll().locale == "zh_TW"
