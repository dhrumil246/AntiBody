"""Tests must behave the same on every PC, whatever its .env says, and never use its keys."""
import os
import re
from pathlib import Path

import pytest

# An empty value means the normal one, and stops .env from filling it in.
for _name in re.findall(r'"(ANTIBODY_[A-Z_]+)"', (Path(__file__).resolve().parent.parent / "antibody"
                                                  / "settings.py").read_text("utf-8")):
    os.environ[_name] = ""
os.environ["ANTIBODY_SHOP_PORT"] = "18100"  # so the app can stay open while tests run

PERSONAL = ("GITHUB_CLIENT_ID", "GITHUB_CLIENT_SECRET", "ANTIBODY_PUBLIC_URL", "ANTIBODY_ALLOWED_USERS",
            "ANTIBODY_PR_REPO", "ANTIBODY_SANDBOX", "BACKUP_API_KEY", "BACKUP_BASE_URL", "BACKUP_MODEL")


def _ai_keys() -> list[str]:
    """Every key and address of an AI service, so no test can ever reach a real one."""
    from antibody import llm

    names = {key for _, key in llm.SERVICES.values() if key}
    prefixes = {n.upper() for n in llm.SERVICES} | {"BACKUP"}
    return sorted(names | {f"{p}_{end}" for p in prefixes for end in ("API_KEY", "BASE_URL")}
                  | {n for n in os.environ if n.endswith(("_API_KEY", "_BASE_URL"))})


@pytest.fixture(autouse=True)
def no_personal_settings(monkeypatch):
    import antibody.llm  # noqa: F401 - loads .env now, so it can't come back later

    for name in PERSONAL + tuple(_ai_keys()):
        monkeypatch.delenv(name, raising=False)
    antibody.llm._models.clear()  # rests from one test must not carry over
