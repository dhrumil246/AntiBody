"""Which files of a project the agents read, and what language each one is.

Every text file is reviewed except three kinds: files that may hold secrets, files a tool wrote,
and plain data. Code comes first, so it is never pushed out of a check by settings or documents.
"""
import re
from pathlib import PurePosixPath

SKIP_DIRS = {"node_modules", "site-packages", "venv", ".venv", "env", "vendor", "build", "dist",
             ".git", ".next", ".nuxt", "out", "target", "coverage", "__pycache__", ".idea"}
JS = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
TS = {".ts", ".tsx", ".mts", ".cts"}
# extension -> name for the code fence in the prompt
CODE = {".py": "python", ".js": "javascript", ".jsx": "jsx", ".mjs": "javascript",
        ".cjs": "javascript", ".ts": "typescript", ".tsx": "tsx", ".mts": "typescript",
        ".cts": "typescript", ".vue": "vue", ".svelte": "svelte", ".java": "java",
        ".kt": "kotlin", ".kts": "kotlin", ".go": "go", ".rs": "rust", ".c": "c", ".h": "c",
        ".cc": "cpp", ".cpp": "cpp", ".hpp": "cpp", ".cs": "csharp", ".php": "php",
        ".rb": "ruby", ".swift": "swift", ".dart": "dart", ".scala": "scala", ".lua": "lua",
        ".r": "r", ".pl": "perl", ".ex": "elixir", ".exs": "elixir", ".sol": "solidity",
        ".sql": "sql", ".sh": "bash", ".bash": "bash", ".ps1": "powershell", ".bat": "bat",
        ".html": "html", ".htm": "html", ".css": "css", ".scss": "scss", ".less": "less",
        ".graphql": "graphql", ".proto": "protobuf", ".prisma": "prisma", ".tf": "hcl"}
NAMES = {"csharp": "C#", "cpp": "C++", "php": "PHP", "sql": "SQL", "html": "HTML", "css": "CSS",
         "scss": "SCSS", "less": "Less", "bash": "shell", "powershell": "PowerShell", "bat": "batch",
         "graphql": "GraphQL", "hcl": "Terraform", "protobuf": "Protocol Buffers"}
# Languages whose fixes can't be tested yet, for the landing page
READ_ONLY = list(dict.fromkeys(NAMES.get(n, n.capitalize()) for e, n in CODE.items()
                               if e != ".py" and e not in JS))
DOCS = {".md", ".mdx", ".rst", ".txt", ".adoc"}
# Written by a tool, or data rather than something a person programs.
NOT_REVIEWED = {".lock", ".map", ".snap", ".svg", ".csv", ".tsv", ".log", ".jsonl", ".ipynb",
                ".patch", ".diff", ".geojson", ".po"}
LOCK_FILES = {"package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "go.sum"}
SECRET_ENDS = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".ppk", ".asc", ".gpg", ".tfvars",
               ".tfstate"}
SECRET_NAME = re.compile(
    r"^(\.env(?!\.(example|sample|template)$).*|\.npmrc|\.pypirc|\.netrc|\.pgpass|\.htpasswd"
    r"|id_(rsa|dsa|ecdsa|ed25519).*|(credentials?|secrets?|service[-_]?account.*)\.(json|ya?ml|toml|ini|txt))$",
    re.IGNORECASE)


def ext(path: str) -> str:
    return PurePosixPath(path).suffix.lower()


def is_js(path: str) -> bool:
    return ext(path) in JS


def is_code(path: str) -> bool:
    return ext(path) in CODE


def fence(path: str) -> str:
    return CODE.get(ext(path), ext(path).lstrip("."))


def reviewable(path: str) -> bool:
    """Decided by the name alone; readable() then looks at the content."""
    p = PurePosixPath(path)
    return not (SKIP_DIRS.intersection(p.parts[:-1]) or ext(path) in NOT_REVIEWED | SECRET_ENDS
                or p.name.lower() in LOCK_FILES or SECRET_NAME.match(p.name)
                or re.search(r"\.min\.(js|css)$", p.name))


def readable(data: bytes) -> str | None:
    """The text of a file, or None for pictures and the like, private keys and squeezed code."""
    if b"\0" in data:
        return None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if re.search(r"-----BEGIN [A-Z ]*PRIVATE KEY", text):
        return None
    if len(text) > 5000 and len(text) / (text.count("\n") + 1) > 400:
        return None
    return text.replace("\r\n", "\n")


def rank(path: str) -> int:
    """0 code, 1 settings and other text, 2 documents."""
    return 0 if is_code(path) else 2 if ext(path) in DOCS else 1


def is_test_file(path: str) -> bool:
    p = PurePosixPath(path)
    return (p.name.startswith("test_") or p.name.endswith("_test.py") or p.name == "conftest.py"
            or bool(re.search(r"\.(test|spec)\.\w+$", p.name))
            or bool({"tests", "test", "__tests__", "__mocks__"}.intersection(p.parts[:-1])))
