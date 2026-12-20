import asyncio
import sys
import time

import pytest

from antibody.family import run_family

# Starts a helper that keeps writing the time, as a forgotten test server would.
HELPER = "import sys,time\nwhile True:\n open(sys.argv[1],'w').write(str(time.time())); time.sleep(.05)"
PARENT = ("import subprocess,sys,time; time.sleep(.3); "
          "subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2]]); time.sleep(float(sys.argv[3]))")


@pytest.mark.parametrize("seconds,timeout,late", [(2, 30, False), (60, 3, True)])
def test_nothing_is_left_running(tmp_path, seconds, timeout, late):
    beat = tmp_path / "beat"
    took_too_long = asyncio.run(run_family(
        sys.executable, "-c", PARENT, HELPER, str(beat), str(seconds), timeout=timeout))
    assert took_too_long is late
    assert beat.exists()  # the helper really ran
    time.sleep(0.3)
    last = beat.read_text()
    time.sleep(0.6)
    assert beat.read_text() == last
