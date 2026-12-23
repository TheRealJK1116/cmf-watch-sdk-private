"""End to end: the built application, headless, against the fake BlueZ on a private bus.
uv run --locked python heartbeat/e2e/run.py heartbeat/desktop/app/build/compose/jars/<jar>"""

import asyncio
import json
import os
import signal
import subprocess
import sys
import tempfile
import urllib.request

from fake_bluez import ADDRESS, serve

PORT = 18765


def get(path):
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=2) as r:
        return json.load(r)


async def until(what, seconds=30):
    last = None
    for _ in range(int(seconds * 10)):
        try:
            last = await asyncio.to_thread(get, "/api/v1/heart-rate")
            if what(last):
                return last
        except OSError:
            pass
        await asyncio.sleep(0.1)
    raise AssertionError(f"timed out; last status: {last}")


async def main(jar):
    daemon = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"], stdout=subprocess.PIPE, text=True)
    address = daemon.stdout.readline().strip()
    bus, watch, device = await serve(address)
    ticker = asyncio.create_task(watch.run())
    home = tempfile.mkdtemp()
    log = open(os.path.join(home, "app.log"), "w+")
    app = await asyncio.create_subprocess_exec(
        "java", "-jar", jar, "--headless", "--port", str(PORT),
        env={**os.environ, "FMC_HEARTBEAT_DBUS": address, "XDG_CONFIG_HOME": home}, stdout=log, stderr=log)
    try:
        status = await until(lambda s: s["valid"])
        assert (status["bpm"], status["battery"], status["source"], status["sensor"]) == (82, 64, "watch", "measuring"), status
        print("ok: found the watch, read the secret, leased the sensor, reading on the API")

        await asyncio.sleep(3)
        history = get("/api/v1/history?seconds=60")["samples"]
        assert len(history) >= 3 and {s["bpm"] for s in history} == {82}, history
        assert watch.leases >= 1

        watch.bpm = 0
        status = await until(lambda s: not s["valid"])
        assert status["bpm"] is None and status["connected"], status
        print("ok: no reading is null, not 0")
        watch.bpm = 91

        await until(lambda s: s["bpm"] == 91)
        connects, epoch = watch.connects, watch.epoch
        device.set(False)
        status = await until(lambda s: not s["connected"])
        assert status["bpm"] is None and not status["valid"], status
        status = await until(lambda s: s["valid"] and watch.connects > connects)
        assert watch.epoch != epoch, "a new connection needs a new epoch"
        print("ok: dropped link reported, reconnected with a new epoch")

        app.send_signal(signal.SIGINT)
        await asyncio.wait_for(app.wait(), 15)
        await asyncio.sleep(0.5)
        assert watch.stops == 1 and not watch.connected, (watch.stops, watch.connected)
        print("ok: shutdown told the watch to stop and disconnected")

        log.seek(0)
        text = log.read()
        assert "000102030405060708090a0b0c0d0e0f" not in text and ADDRESS not in text, "secret or address in the log"
    except BaseException:
        log.seek(0)
        print("---- application log ----\n" + log.read()[-4000:])
        raise
    finally:
        if app.returncode is None:
            app.kill()
        ticker.cancel()
        bus.disconnect()
        daemon.kill()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
