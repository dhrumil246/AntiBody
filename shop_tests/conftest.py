import importlib
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SHOP_DIR = os.environ.get("SHOP_DIR")
if SHOP_DIR:
    sys.path.insert(0, str(Path(SHOP_DIR).resolve()))


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOP_DB", str(tmp_path / "shop.db"))
    db = importlib.import_module("shop.db")
    app_mod = importlib.import_module("shop.app")
    db.init(os.environ["SHOP_DB"])
    return TestClient(app_mod.app)
