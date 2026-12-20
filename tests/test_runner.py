import asyncio
import time
from pathlib import Path

import httpx
import pytest

from antibody.runner import AppProcess, StartupError
from antibody.versions import make_version

ROOT = Path(__file__).resolve().parent.parent


def test_start_serves_health(tmp_path):
    version = make_version(ROOT, [], f"runner-health-{time.time_ns()}")
    proc = AppProcess(version, 18191, tmp_path / "shop.db")

    async def go():
        await proc.start()
        try:
            async with httpx.AsyncClient() as c:
                r = await c.get("http://127.0.0.1:18191/health")
            assert r.status_code == 200 and r.json() == {"ok": True}
        finally:
            await proc.stop()

    asyncio.run(go())


def test_startup_timeout_kills_and_raises(tmp_path):
    version = tmp_path / "hang"
    (version / "shop").mkdir(parents=True)
    (version / "shop" / "__init__.py").write_text("")
    (version / "shop" / "app.py").write_text("while True:\n    pass\n")
    proc = AppProcess(version, 18192, tmp_path / "shop.db")

    async def go():
        t0 = time.perf_counter()
        with pytest.raises(StartupError):
            await proc.start(timeout=1.0)
        assert time.perf_counter() - t0 < 3.0
        assert proc.proc is not None and proc.proc.returncode is not None

    asyncio.run(go())


def test_import_error_raises_with_traceback_in_tail(tmp_path):
    version = tmp_path / "broken"
    (version / "shop").mkdir(parents=True)
    (version / "shop" / "__init__.py").write_text("")
    (version / "shop" / "app.py").write_text("raise RuntimeError('boom at import')\n")
    proc = AppProcess(version, 18193, tmp_path / "shop.db")

    async def go():
        with pytest.raises(StartupError) as ei:
            await proc.start(timeout=5.0)
        assert "Traceback" in ei.value.log_tail
        assert "boom at import" in ei.value.log_tail

    asyncio.run(go())
