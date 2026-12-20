# C6 (MicroPython) から Tapo P110M の状態を読むだけの試験 (on/off は切り替えない)。
# 必要なファイル: /tapo_klap.py /wifi.json {"ssid", "password"} /tapo.json {"host", "auth_hash"}
#   auth_hash は SHA256(SHA1(メール) + SHA1(パスワード)) の 16 進 (host/tapo_auth_hash.py で作る)
import gc
import json
import time

import network
import tapo_klap as tk


def log(*a):
    print("%7d" % time.ticks_ms(), *a)


def wifi_connect(cfg, timeout_ms=20000):
    w = network.WLAN(network.STA_IF)
    w.active(True)
    if not w.isconnected():
        w.connect(cfg["ssid"], cfg["password"])
        t0 = time.ticks_ms()
        while not w.isconnected():
            if time.ticks_diff(time.ticks_ms(), t0) > timeout_ms:
                raise OSError("Wi-Fi に接続できない (status=%s)" % w.status())
            time.sleep_ms(200)
    return w


def main():
    wifi = json.load(open("/wifi.json"))
    tapo = json.load(open("/tapo.json"))
    t0 = time.ticks_ms()
    w = wifi_connect(wifi)
    log("Wi-Fi 接続 %d ms, ip=%s, rssi=%s" % (time.ticks_diff(time.ticks_ms(), t0),
                                            w.ifconfig()[0], w.status("rssi")))

    t = tk.TapoKlap(tapo["host"], bytes.fromhex(tapo["auth_hash"]))
    gc.collect()
    t0 = time.ticks_ms()
    t.handshake()
    log("handshake %d ms" % time.ticks_diff(time.ticks_ms(), t0))

    for i in range(3):
        t0 = time.ticks_ms()
        info = t.request("get_device_info")
        power = t.request("get_current_power")
        log("#%d %d ms model=%s fw=%s device_on=%s rssi=%s current_power=%s W free=%d"
            % (i, time.ticks_diff(time.ticks_ms(), t0), info.get("model"), info.get("fw_ver"),
               info.get("device_on"), info.get("rssi"), power.get("current_power"), gc.mem_free()))
        time.sleep(2)
    t.close()


main()
