"""Durable single-conductor queue. Native calls run in isolated subprocesses."""

from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path

from .schema import canonical


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS jobs(
                id TEXT PRIMARY KEY, rank INTEGER NOT NULL, task TEXT NOT NULL,
                condition TEXT NOT NULL, repeat INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
                planner TEXT NOT NULL, coder TEXT NOT NULL, result TEXT);
            CREATE TABLE IF NOT EXISTS phases(
                job TEXT NOT NULL, stage TEXT NOT NULL, model TEXT NOT NULL,
                state TEXT NOT NULL DEFAULT 'pending', value TEXT, PRIMARY KEY(job,stage));
            CREATE TABLE IF NOT EXISTS attempts(
                id TEXT PRIMARY KEY, job TEXT NOT NULL, stage TEXT NOT NULL, provider TEXT NOT NULL,
                day TEXT NOT NULL, folder TEXT NOT NULL, state TEXT NOT NULL,
                reservation INTEGER NOT NULL, charge INTEGER NOT NULL DEFAULT 0,
                requests INTEGER NOT NULL DEFAULT 0, known_tokens INTEGER NOT NULL DEFAULT 0,
                unknown INTEGER NOT NULL DEFAULT 0, pid INTEGER, created REAL,
                started TEXT, finished TEXT, result TEXT);
            CREATE TABLE IF NOT EXISTS providers(
                id TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'ready', until REAL NOT NULL DEFAULT 0,
                reason TEXT, pin TEXT, consecutive_policy INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS events(
                seq INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL);
            CREATE UNIQUE INDEX IF NOT EXISTS one_active_call_per_provider ON attempts(provider) WHERE state='running';
        """)
        self.db.commit()

    def close(self):
        self.db.close()

    def get(self, key, default=None):
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, key, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, canonical(value)))

    def initialize(self, plan):
        if self.get("plan_hash"):
            if self.get("plan_hash") != plan["plan_hash"]:
                raise ValueError("Queue belongs to another frozen plan")
            return
        with self.db:
            for rank, job in enumerate(plan["rows"]):
                self.db.execute(
                    "INSERT INTO jobs(id,rank,task,condition,repeat,planner,coder) VALUES(?,?,?,?,?,?,?)",
                    (
                        job["id"],
                        rank,
                        job["task"],
                        job["condition"],
                        job["repeat"],
                        job["planner"],
                        job["coder"],
                    ),
                )
                for stage, key in [("plan", "planner"), ("code", "coder")]:
                    # A direct (no-plan) workflow has a permanently skipped plan stage.
                    skipped = stage == "plan" and job[key] == "none"
                    self.db.execute(
                        "INSERT INTO phases(job,stage,model,state) VALUES(?,?,?,?)",
                        (job["id"], stage, job[key], "skipped" if skipped else "pending"),
                    )
            for provider in {m["provider"] for m in plan["models"]}:
                self.db.execute("INSERT INTO providers(id) VALUES(?)", (provider,))
            self.db.execute("INSERT INTO meta VALUES(?,?)", ("plan_hash", canonical(plan["plan_hash"])))

    def rows(self, query, args=()):
        return [dict(row) for row in self.db.execute(query, args)]

    def provider(self, provider):
        return dict(self.db.execute("SELECT * FROM providers WHERE id=?", (provider,)).fetchone())

    def defer(self, provider, until, reason, attention=False):
        with self.db:
            self.db.execute(
                "UPDATE providers SET state=?,until=?,reason=? WHERE id=?",
                ("attention" if attention else "deferred", until, reason, provider),
            )

    def ready(self, provider, pin=None):
        with self.db:
            if pin is None:
                self.db.execute(
                    "UPDATE providers SET state='ready',until=0,reason=NULL WHERE id=?", (provider,)
                )
            else:
                self.db.execute(
                    "UPDATE providers SET state='ready',until=0,reason=NULL,pin=? WHERE id=?",
                    (canonical(pin), provider),
                )

    def usage(self, provider, day=None):
        where, args = "provider=?", [provider]
        if day:
            where += " AND day=?"
            args.append(day)
        row = self.db.execute(
            f"""SELECT COALESCE(SUM(known_tokens),0) known,
            COALESCE(SUM(CASE WHEN state='running' THEN reservation ELSE charge END),0) charged,
            COALESCE(SUM(CASE WHEN state='running' THEN 1 ELSE requests END),0) requests,
            COALESCE(SUM(unknown),0) unknown FROM attempts WHERE {where}""",
            args,
        ).fetchone()
        return dict(row)

    def candidates(self):
        return self.rows("""SELECT j.*,p.stage,p.model,p.state phase_state FROM jobs j
            JOIN phases p ON p.job=j.id WHERE j.state='pending' AND p.state='pending'
            AND (p.stage='plan' OR EXISTS(SELECT 1 FROM phases q WHERE q.job=j.id AND q.stage='plan' AND q.state IN ('complete','skipped')))
            ORDER BY j.rank,p.stage""")

    def allocate(self, job, stage, provider, day, folder, reservation, started):
        identifier = uuid.uuid4().hex
        with self.db:
            if self.db.execute("SELECT COUNT(*) FROM attempts WHERE state='running'").fetchone()[0] >= 2:
                raise ValueError("At most two native calls may be active")
            changed = self.db.execute(
                "UPDATE phases SET state='running' WHERE job=? AND stage=? AND state='pending'", (job, stage)
            ).rowcount
            if changed != 1:
                raise ValueError("Phase was already claimed; no duplicate dispatch")
            self.db.execute(
                """INSERT INTO attempts(id,job,stage,provider,day,folder,state,reservation,started)
                VALUES(?,?,?,?,?,?,'running',?,?)""",
                (identifier, job, stage, provider, day, str(folder), reservation, started),
            )
        return identifier

    def process(self, attempt, pid, created):
        with self.db:
            self.db.execute("UPDATE attempts SET pid=?,created=? WHERE id=?", (pid, created, attempt))

    def phase_value(self, job, stage):
        row = self.db.execute("SELECT value FROM phases WHERE job=? AND stage=?", (job, stage)).fetchone()
        return json.loads(row[0]) if row and row[0] is not None else None

    def settle(self, attempt, result, finished):
        with self.db:
            row = self.db.execute("SELECT * FROM attempts WHERE id=?", (attempt,)).fetchone()
            if row["state"] != "running":
                return False  # Accounting and phase completion are idempotent.
            self.db.execute(
                """UPDATE attempts SET state='settled',charge=?,known_tokens=?,requests=?,unknown=?,finished=?,result=? WHERE id=?""",
                (
                    result["charge"],
                    result["known_tokens"],
                    result["requests"],
                    int(result["unknown"]),
                    finished,
                    canonical(result),
                    attempt,
                ),
            )
            if result["status"] == "complete":
                self.db.execute(
                    "UPDATE phases SET state='complete',value=? WHERE job=? AND stage=?",
                    (canonical(result["value"]), row["job"], row["stage"]),
                )
            elif result["status"] == "not_sent":
                self.db.execute(
                    "UPDATE phases SET state='pending' WHERE job=? AND stage=?", (row["job"], row["stage"])
                )
            else:
                self.db.execute(
                    "UPDATE phases SET state='failed' WHERE job=? AND stage=?", (row["job"], row["stage"])
                )
        return True

    def finish(self, job, result):
        with self.db:
            self.db.execute("UPDATE jobs SET state='done',result=? WHERE id=?", (canonical(result), job))

    def event(self, timestamp, kind, data):
        with self.db:
            self.db.execute(
                "INSERT INTO events(timestamp,kind,data) VALUES(?,?,?)", (timestamp, kind, canonical(data))
            )
