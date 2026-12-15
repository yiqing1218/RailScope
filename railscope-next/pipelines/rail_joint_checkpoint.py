"""Persist joint-span search decisions without treating candidate legs as accepted routes."""
from contextlib import closing
import hashlib
import json
import sqlite3

POLICY = "joint-sole-v1-fixed-deep-search"

def signature(pack_digest, positions):
    stable = json.dumps(sorted((key,*xy) for key,xy in positions.items()),
                        separators=(',',':'), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256((POLICY+":"+pack_digest+":"+stable).encode()).hexdigest()

def freeze(value):
    if isinstance(value,list):
        return tuple(freeze(x) for x in value)
    return value

class JointCheckpoint:
    def __init__(self,path,scope):
        self.path=path
        self.scope=scope
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS attempt(
                scope TEXT NOT NULL, request TEXT NOT NULL, passed INTEGER NOT NULL,
                candidates TEXT NOT NULL, PRIMARY KEY(scope,request)) WITHOUT ROWID""")

    def rows(self):
        with closing(sqlite3.connect(self.path)) as db:
            return [(freeze(json.loads(req)),bool(ok),json.loads(results))
                    for req,ok,results in db.execute(
                        "SELECT request,passed,candidates FROM attempt WHERE scope=? ORDER BY request",
                        (self.scope,))]

    def save(self,request,accepted,candidates):
        req=json.dumps(request,separators=(',',':'),allow_nan=False)
        data=json.dumps(candidates,separators=(',',':'),allow_nan=False)
        with closing(sqlite3.connect(self.path,timeout=30)) as db, db:
            db.execute("""INSERT INTO attempt VALUES(?,?,?,?) ON CONFLICT(scope,request)
                  DO UPDATE SET passed=excluded.passed,candidates=excluded.candidates
                  WHERE excluded.passed>=attempt.passed""",(self.scope,req,int(accepted),data))
