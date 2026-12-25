"""net_check.py 的纯函数部分：netstat 解析、监听地址判定。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from net_check import parse_listening  # noqa: E402

SAMPLE = """\n活动连接\r
  协议  本地地址          外部地址        状态           PID\r
  TCP    127.0.0.1:1883         0.0.0.0:0              LISTENING       23212\r
  TCP    127.0.0.1:1883         127.0.0.1:50077        TIME_WAIT       0\r
  TCP    0.0.0.0:1883           0.0.0.0:0              LISTENING       9001\r
  TCP    0.0.0.0:8000           0.0.0.0:0              LISTENING       30260\r
  TCP    [::1]:1883             [::]:0                 LISTENING       23212\r
  UDP    0.0.0.0:1883           *:*                                    9001\r
"""


def test_parse_listening_only_listening_lines() -> None:
    # TIME_WAIT 的连出去的行不算监听，UDP 也不算
    assert parse_listening(SAMPLE, 1883) == ["127.0.0.1", "0.0.0.0", "[::1]"]


def test_parse_listening_other_port_not_mixed() -> None:
    assert parse_listening(SAMPLE, 8000) == ["0.0.0.0"]


def test_parse_listening_empty_or_garbage() -> None:
    assert parse_listening("", 1883) == []
    assert parse_listening("TCP  127.0.0.1:1883  0.0.0.0:0  TIME_WAIT  0", 1883) == []


def test_parse_listening_dedup() -> None:
    text = "TCP 0.0.0.0:1883 0.0.0.0:0 LISTENING 1\nTCP 0.0.0.0:1883 0.0.0.0:0 LISTENING 1"
    assert parse_listening(text, 1883) == ["0.0.0.0"]
