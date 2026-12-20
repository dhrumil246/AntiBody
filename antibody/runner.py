import asyncio
import os
import sys
from pathlib import Path

import httpx

# Environment passed to candidate code: never API keys. The Windows entries are required for
# Python's socket layer to load (without SYSTEMROOT, asyncio fails with WinError 10106).
ENV_ALLOWLIST = ("PATH", "HOME", "LANG", "TMPDIR",
                 "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP")


class StartupError(Exception):
    def __init__(self, log_tail: str):
        super().__init__(f"app failed to start:\n{log_tail[-2000:]}")
        self.log_tail = log_tail


class AppProcess:
    """One uvicorn process serving a version directory's shop app."""

    def __init__(self, version_dir: Path, port: int, db_path: Path):
        self.version_dir = Path(version_dir)
        self.port = port
        self.db_path = Path(db_path)
        self.proc: asyncio.subprocess.Process | None = None
        self.log_path = self.version_dir / f"app-{port}.log"

    async def start(self, timeout: float = 5.0) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        log = open(self.log_path, "ab")
        env = {k: os.environ[k] for k in ENV_ALLOWLIST if k in os.environ}
        env.update(SHOP_DB=str(self.db_path.resolve()),
                   PYTHONPATH=str(self.version_dir.resolve()))
        self.proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "uvicorn", "shop.app:app",
            "--host", "127.0.0.1", "--port", str(self.port), "--log-level", "warning",
            cwd=str(self.version_dir), env=env, stdout=log, stderr=log,
        )
        log.close()
        url = f"http://127.0.0.1:{self.port}/health"
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        async with httpx.AsyncClient(timeout=1.0) as client:
            while loop.time() < deadline:
                if self.proc.returncode is not None:
                    raise StartupError(self.log_tail())
                try:
                    r = await client.get(url)
                    if r.status_code == 200:
                        # Make sure the server answering is the process we just spawned,
                        # not a stale process already holding the port.
                        await asyncio.sleep(0.05)
                        if self.proc.returncode is not None:
                            raise StartupError(self.log_tail())
                        return
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.05)
        self._kill()
        await self.proc.wait()
        raise StartupError(self.log_tail())

    def _kill(self) -> None:
        if self.proc is not None and self.proc.returncode is None:
            self.proc.kill()

    async def stop(self) -> None:
        if self.proc is None or self.proc.returncode is not None:
            return
        self.proc.terminate()
        try:
            await asyncio.wait_for(self.proc.wait(), timeout=2.0)
        except asyncio.TimeoutError:
            self.proc.kill()
            await self.proc.wait()

    def log_tail(self, lines: int = 60) -> str:
        if not self.log_path.exists():
            return ""
        return "\n".join(self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
