import sqlite3

from antibody.heal import RESTOCK_TO, _fresh_db, _restock


def _db(path, stocks):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE products (id INTEGER PRIMARY KEY, stock INTEGER NOT NULL)")
    conn.executemany("INSERT INTO products (stock) VALUES (?)", [(s,) for s in stocks])
    conn.commit()
    conn.close()


def test_restock_tops_up_only_low_shelves(tmp_path):
    db = tmp_path / "live.db"
    _db(db, [0, 14, 15, 49])
    _restock(db)
    conn = sqlite3.connect(db)
    got = [r[0] for r in conn.execute("SELECT stock FROM products ORDER BY id")]
    conn.close()
    assert got == [RESTOCK_TO, RESTOCK_TO, 15, 49]


def test_fresh_db_removes_old_database(tmp_path):
    db = tmp_path / "broken.db"
    _db(db, [0])
    (tmp_path / "broken.db-wal").write_text("x")
    _fresh_db(db)
    assert not db.exists() and not (tmp_path / "broken.db-wal").exists()
    _fresh_db(db)  # missing is fine
