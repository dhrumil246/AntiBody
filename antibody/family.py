"""Run a project's tests so that nothing they start is left running afterwards.

Stopping a process does not stop the servers and workers it started. Those would keep using the
processor and slow down every later check.
"""
import asyncio
import os
import signal
import sys

KILL_ON_CLOSE = 0x2000
EXTENDED_LIMITS = 9


def _job(handle: int):
    """A Windows job that holds the process and all it starts from now on."""
    import ctypes
    from ctypes import wintypes as w

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", w.DWORD),
                    ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", w.DWORD),
                    ("f", ctypes.c_size_t), ("g", w.DWORD), ("h", w.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = w.HANDLE
    k.CreateJobObjectW.argtypes = [w.LPVOID, w.LPCWSTR]
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD]
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    k.CloseHandle.argtypes = [w.HANDLE]
    job = k.CreateJobObjectW(None, None)
    limits = Extended()
    limits.basic.flags = KILL_ON_CLOSE
    k.SetInformationJobObject(job, EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits))
    k.AssignProcessToJobObject(job, handle)
    return lambda: k.CloseHandle(job)


async def run_family(*args: str, timeout: float, **options) -> bool:
    """Run a command and wait. Returns True if it took too long. Either way, all of it is gone."""
    proc = await asyncio.create_subprocess_exec(
        *args, stdin=asyncio.subprocess.DEVNULL, start_new_session=sys.platform != "win32", **options)
    if sys.platform == "win32":
        popen = proc._transport.get_extra_info("subprocess")
        end = _job(int(popen._handle))
    else:
        def end() -> None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    try:
        await asyncio.wait_for(proc.wait(), timeout=timeout)
        return False
    except asyncio.TimeoutError:
        return True
    finally:
        end()
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
