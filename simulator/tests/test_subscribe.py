"""MQTT 订阅查看工具（手动联调用，不是 pytest 用例）。

之所以放在 tests/ 里还加 ``if __name__ == "__main__"``：pytest 会导入 tests/ 下所有
``test_*.py``，如果连接写在模块顶层（之前那版就是），收集阶段就会一直卡在
``loop_forever()``，导致整个测试目录跑不动。

用法：

    python simulator/tests/test_subscribe.py                    # 订阅 pet/# 看所有报文
    python simulator/tests/test_subscribe.py -t "pet/device/#"  # 只看智能设备
    python simulator/tests/test_subscribe.py -C 5               # 收满 5 条自动退出
"""

import argparse
import json


def main() -> int:
    parser = argparse.ArgumentParser(description="MQTT 订阅查看工具")
    parser.add_argument("-H", "--host", default="127.0.0.1")
    parser.add_argument("-P", "--port", type=int, default=1883)
    parser.add_argument("-t", "--topic", default="pet/#")
    parser.add_argument("-C", "--count", type=int, default=0, help="收满 N 条后退出，0 表示一直收")
    args = parser.parse_args()

    try:
        import paho.mqtt.client as mqtt
    except ImportError:
        print('缺少依赖：python -m pip install "paho-mqtt>=2.1"')
        return 1

    received = 0
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="purrwatch-sub-tool")

    def on_connect(client, userdata, flags, reason_code, properties=None):
        if reason_code == 0:
            print(f"已连接 {args.host}:{args.port}，订阅 {args.topic}，等待消息...", flush=True)
            client.subscribe(args.topic)
        else:
            print(f"连接失败：{reason_code}", flush=True)

    def on_message(client, userdata, message):
        nonlocal received
        received += 1
        raw = message.payload.decode("utf-8", errors="replace")
        try:
            payload = json.dumps(json.loads(raw), ensure_ascii=False)
        except json.JSONDecodeError:
            payload = f"<非 JSON> {raw}"
        print(f"{message.topic} {payload}", flush=True)
        if args.count and received >= args.count:
            client.disconnect()

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(args.host, args.port, keepalive=30)
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        pass
    finally:
        client.disconnect()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
