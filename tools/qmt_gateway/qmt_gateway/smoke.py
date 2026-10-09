"""Windows local XtData smoke; exits after unsubscribe and never trades."""

from __future__ import annotations

import time

from .config import GatewayConfig
from .runtime import XtDataRuntime


def main() -> int:
    config = GatewayConfig.from_environment()
    runtime = XtDataRuntime(config)
    try:
        runtime.start()
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and runtime.ready()["status"] != "ready":
            time.sleep(0.25)
        ready = runtime.ready()["status"] == "ready"
        print("XtData import: PASS")
        print("Market-data connection: PASS")
        print(f"Required subscriptions: {'PASS' if ready else 'FAIL'}")
        print(f"Fresh quote/bar: {'PASS' if ready else 'FAIL'}")
        print("Trading calls: 0")
        return 0 if ready else 1
    except Exception:
        print("QMT read-only smoke: FAIL")
        print("Trading calls: 0")
        return 1
    finally:
        runtime.stop()


if __name__ == "__main__":
    raise SystemExit(main())
