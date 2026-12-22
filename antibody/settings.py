"""Every setting in one place. Set any of them in .env; the values here are only the defaults.

.env.example explains each one. Keys and sign-in details are read where they are used, so that they
are never kept here.
"""
import os
import re
import subprocess
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def text(name: str, default: str) -> str:
    return os.environ.get(name) or default


def number(name: str, default: int, least: int = 1) -> int:
    value = text(name, str(default)).replace("_", "")
    if not value.isdigit() or int(value) < least:
        raise SystemExit(f"{name} in .env must be a whole number, {least} or more")
    return int(value)


# AI models
# The chain of models every AI call goes through, in order, as service:model. A model that runs out
# of its free quota rests and the next one answers. Services without a key in .env are left out.
MODELS = text("ANTIBODY_MODELS", ",".join([
    "groq:openai/gpt-oss-120b", "cerebras:gpt-oss-120b", "gemini:gemini-2.5-flash",
    "openrouter:openai/gpt-oss-120b:free", "groq:llama-3.3-70b-versatile",
    "mistral:mistral-small-latest", "github:openai/gpt-4.1-mini", "groq:openai/gpt-oss-20b"]))
# When every model is resting, how long a call waits for one to be free again.
CHAIN_WAIT_S = number("ANTIBODY_CHAIN_WAIT_SECONDS", 60, 0)
AGENTS = number("ANTIBODY_SWARM_N", 8)
# A second agent reads each bug that passed testing and drops the ones it can't back up.
DOUBLE_CHECK = number("ANTIBODY_DOUBLE_CHECK", 1, 0) > 0
MAX_TOKENS = number("ANTIBODY_MAX_TOKENS", 4096)
AGENT_TRIES = number("ANTIBODY_AGENT_TRIES", 4)
FIRST_WORD_S = number("ANTIBODY_FIRST_WORD_SECONDS", 8)
REPLY_S = number("ANTIBODY_REPLY_SECONDS", 25)

# Addresses on this PC. The shop and its test copies use the 17 ports from SHOP_PORT.
PORT = number("ANTIBODY_PORT", 8000)
SHOP_PORT = number("ANTIBODY_SHOP_PORT", 8100)
DEV_PORT = number("ANTIBODY_DEV_PORT", 5173)

# The demo shop
TRAFFIC_RPS = number("ANTIBODY_TRAFFIC_RPS", 40)
DETECT_S = number("ANTIBODY_DETECT_SECONDS", 20)
GATES_AT_ONCE = number("ANTIBODY_GATES_AT_ONCE", 3)

# Checks of a workspace
PART_SIZE = number("ANTIBODY_PART_SIZE", 30_000, 1000)
MAX_PARTS = number("ANTIBODY_MAX_PARTS", 20)
MAX_FILE_SIZE = number("ANTIBODY_MAX_FILE_SIZE", 120_000, 1000)
FIXES_PER_BUG = number("ANTIBODY_FIXES_PER_BUG", 3)
TESTS_AT_ONCE = number("ANTIBODY_TESTS_AT_ONCE", min(6, max(2, (os.cpu_count() or 4) // 2)))
# Each test an agent wrote may take this long; a busy machine makes timers slow.
AGENT_TEST_S = number("ANTIBODY_AGENT_TEST_SECONDS", 30)
TEST_S = number("ANTIBODY_TEST_SECONDS", 300)
INSTALL_S = number("ANTIBODY_INSTALL_SECONDS", 600)
RECENT_COMMITS = number("ANTIBODY_RECENT_COMMITS", 5)
MAX_COMMITS = number("ANTIBODY_MAX_COMMITS", 100)
# How often watched workspaces look for new pushes. Every check of a push uses AI credits.
WATCH_MINUTES = number("ANTIBODY_WATCH_MINUTES", 10)
CHECKS_KEPT = number("ANTIBODY_CHECKS_KEPT", 30)
PYTHON_IMAGE = text("ANTIBODY_PYTHON_IMAGE", "python:3.12-slim")
NODE_IMAGE = text("ANTIBODY_NODE_IMAGE", "node:22-slim")
NPM_REGISTRY = text("ANTIBODY_NPM_REGISTRY", "https://registry.npmjs.org/")

# Limits for each account when hosted
ACCOUNT_WORKSPACES = number("ANTIBODY_ACCOUNT_WORKSPACES", 10)
ACCOUNT_CHECKS = number("ANTIBODY_ACCOUNT_CHECKS_PER_DAY", 20)
ACCOUNT_REPO_MB = number("ANTIBODY_ACCOUNT_REPO_MB", 200)
SESSION_HOURS = number("ANTIBODY_SESSION_HOURS", 8)


def source_url() -> str:
    """Where this Antibody's own code lives: from .env, or the GitHub repo it was cloned from."""
    url = os.environ.get("ANTIBODY_SOURCE_URL", "")
    if not url:
        try:
            url = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True,
                                 timeout=5, cwd=Path(__file__).parent).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    # Rebuilt from its parts, so a password inside the address is never shown.
    m = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
    return f"https://github.com/{m.group(1)}" if m else ""


SOURCE_URL = source_url()
