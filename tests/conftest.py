"""单元测试只使用本地样本和显式构造的网关响应。"""

import socket

import pytest


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    def denied(*args, **kwargs):
        pytest.fail("单元测试意外请求网络，请模拟 HTTP 响应")

    monkeypatch.setattr(socket, "create_connection", denied)
    monkeypatch.setattr(socket.socket, "connect", denied)
