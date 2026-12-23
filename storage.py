import os,sqlite3,hashlib,hmac,secrets,math
from pathlib import Path
from contextlib import contextmanager
import pandas as pd
ROOT=Path(__file__).resolve().parent
DATA=Path(os.getenv('WATT_DATA_DIR',str(ROOT/'data'))); DATA.mkdir(parents=True,exist_ok=True)
MODEL=DATA/'models'; MODEL.mkdir(exist_ok=True)

def password(p):
    salt=secrets.token_hex(16); return salt+':'+hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),260000).hex()
def verify(p,value):
    salt,digest=value.split(':'); return hmac.compare_digest(digest,hashlib.pbkdf2_hmac('sha256',p.encode(),bytes.fromhex(salt),260000).hex())
@contextmanager
def db():
    c=sqlite3.connect(DATA/'wattledger.db',timeout=30); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); c.execute('PRAGMA journal_mode=WAL')
    try:
        yield c; c.commit()
    except Exception: c.rollback(); raise
    finally: c.close()
def init():
    with db() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, name TEXT NOT NULL, password TEXT NOT NULL, role TEXT NOT NULL, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS buildings(id INTEGER PRIMARY KEY,name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS assets(id INTEGER PRIMARY KEY,building_id INTEGER REFERENCES buildings(id),name TEXT NOT NULL,kind TEXT NOT NULL,source TEXT NOT NULL,UNIQUE(building_id,name));
CREATE TABLE IF NOT EXISTS datasets(id INTEGER PRIMARY KEY,name TEXT,source TEXT,rows INTEGER,created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS readings(asset_id INTEGER REFERENCES assets(id),timestamp TEXT,energy_kwh REAL NOT NULL,temperature REAL,occupancy REAL,PRIMARY KEY(asset_id,timestamp));
CREATE TABLE IF NOT EXISTS models(asset_id INTEGER PRIMARY KEY REFERENCES assets(id),best TEXT,metrics TEXT,trained TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS forecasts(id INTEGER PRIMARY KEY,asset_id INTEGER REFERENCES assets(id),user_id INTEGER REFERENCES users(id),horizon INTEGER,total REAL,points TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,asset_id INTEGER REFERENCES assets(id),timestamp TEXT,actual REAL,expected REAL,severity TEXT,details TEXT,mode TEXT, status TEXT DEFAULT 'Open',notes TEXT DEFAULT '',created TEXT DEFAULT CURRENT_TIMESTAMP,UNIQUE(asset_id,timestamp));
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY,event_id INTEGER UNIQUE REFERENCES events(id),message TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS notification_reads(notification_id INTEGER REFERENCES notifications(id),user_id INTEGER REFERENCES users(id),PRIMARY KEY(notification_id,user_id));
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,user_id INTEGER,action TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);''')
        if not c.execute("SELECT 1 FROM users WHERE username='admin'").fetchone(): c.execute('INSERT INTO users(username,name,password,role) VALUES (?,?,?,?)',('admin','Administrator',password(os.getenv('WATT_ADMIN_PASSWORD','admin')),'admin'))
        for k,v in [('low','2'),('medium','3'),('high','5')]: c.execute('INSERT OR IGNORE INTO settings VALUES (?,?)',(k,v))
def rows(sql,args=()):
    with db() as c:return [dict(r) for r in c.execute(sql,args).fetchall()]
def one(sql,args=()):
    r=rows(sql,args);return r[0] if r else None
def audit(uid,action):
    with db() as c:c.execute('INSERT INTO audit(user_id,action) VALUES (?,?)',(uid,action))
def asset_frame(aid):
    return pd.DataFrame(rows('SELECT timestamp,energy_kwh,temperature,occupancy FROM readings WHERE asset_id=? ORDER BY timestamp',(aid,)),columns=['timestamp','energy_kwh','temperature','occupancy'])
def asset_for(c,building,name,kind,source):
    c.execute('INSERT OR IGNORE INTO buildings(name) VALUES (?)',(building,)); b=c.execute('SELECT id FROM buildings WHERE name=?',(building,)).fetchone()[0]
    c.execute('INSERT OR IGNORE INTO assets(building_id,name,kind,source) VALUES (?,?,?,?)',(b,name,kind,source)); a=c.execute('SELECT id,source FROM assets WHERE building_id=? AND name=?',(b,name)).fetchone()
    if a['source']!=source: raise ValueError('Equipment already exists with different data source; use a different name.')
    return a['id']
def store_frame(c,aid,f):
    records=[]
    for t,e,temp,occ in f[['timestamp','energy_kwh','temperature','occupancy']].itertuples(index=False,name=None):
        records.append((aid,str(pd.Timestamp(t)),float(e),None if pd.isna(temp) else float(temp),None if pd.isna(occ) else float(occ)))
    c.executemany('INSERT OR IGNORE INTO readings VALUES (?,?,?,?,?)',records)
    return len(records)
