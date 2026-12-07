# -*- coding: utf-8 -*-
import sqlite3
import sys
import pandas as pd

db = sys.argv[1]
con = sqlite3.connect(db)
tabs = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
print("TABLES:", tabs)
for t in tabs:
    print("\n===", t)
    cols = [d[1] for d in con.execute('PRAGMA table_info("%s")' % t).fetchall()]
    print("COLS:", cols)
    try:
        df = pd.read_sql_query('SELECT * FROM "%s"' % t, con)
        print(df.head(6).to_string())
        print("rows:", len(df))
    except Exception as e:
        print("ERR", e)
