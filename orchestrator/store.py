"""SQLite persistence: requests, reservations, services, events, run manifests.

The double-assignment guard (plan §7.2 step 8, §7.5) is the UNIQUE constraint on
(link_id, slot_index) in ``reservations``. It is declared as a PARTIAL unique
index over non-released states so a released reservation frees its slot while
the audit row is retained:

    CREATE UNIQUE INDEX ux_reservation_live
      ON reservations(link_id, slot_index)
      WHERE state IN ('reserved', 'active', 'quarantined');

Two concurrent transactions can BOTH observe a free slot (the §7.5 race); the
constraint is the authoritative guard — the second INSERT fails with
SQLITE_CONSTRAINT and the request is rejected BLOCKED_SPECTRUM before it can
ever reach ONOS. The availability pre-check only produces a cleaner reason; the
constraint closes the race (proven by the contention test).

Concurrency model: one SQLite connection per thread (thread-local), WAL journal
mode, foreign keys on. Reservation transactions are short and bounded; SQLite
serialises writers (busy timeout retries). This matches the lab scale and the
adapter's single-lightpath serialization.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

SCHEMA_VERSION = 1

# Reservation states. 'released' rows are retained for audit but do NOT block
# re-reservation (partial unique index excludes them).
RES_RESERVED = "reserved"
RES_ACTIVE = "active"
RES_RELEASED = "released"
RES_QUARANTINED = "quarantined"
_LIVE_STATES = (RES_RESERVED, RES_ACTIVE, RES_QUARANTINED)

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    request_id          TEXT PRIMARY KEY,
    run_id              TEXT NOT NULL,
    source              TEXT NOT NULL,
    destination         TEXT NOT NULL,
    mode                TEXT NOT NULL,
    directionality      TEXT NOT NULL,
    bit_rate_bps        INTEGER,
    state               TEXT NOT NULL,
    slot                INTEGER,
    center_frequency_hz REAL,
    correlation_id      TEXT,
    candidate_path_json TEXT,
    reason              TEXT DEFAULT '',
    created_utc         TEXT NOT NULL,
    updated_utc         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reservations (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id          TEXT NOT NULL REFERENCES requests(request_id),
    link_id             TEXT NOT NULL,
    slot_index          INTEGER NOT NULL,
    center_frequency_hz REAL NOT NULL,
    mode                TEXT NOT NULL,
    state               TEXT NOT NULL,
    created_utc         TEXT NOT NULL,
    updated_utc         TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_reservation_live
    ON reservations(link_id, slot_index)
    WHERE state IN ('reserved', 'active', 'quarantined');
CREATE INDEX IF NOT EXISTS ix_reservation_request ON reservations(request_id);

CREATE TABLE IF NOT EXISTS services (
    request_id          TEXT PRIMARY KEY REFERENCES requests(request_id),
    source              TEXT NOT NULL,
    destination         TEXT NOT NULL,
    slot                INTEGER NOT NULL,
    center_frequency_hz REAL NOT NULL,
    mode                TEXT NOT NULL,
    correlation_id      TEXT,
    state               TEXT NOT NULL,
    provisioned_utc     TEXT,
    released_utc        TEXT
);

CREATE TABLE IF NOT EXISTS events (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id              TEXT NOT NULL,
    request_id          TEXT NOT NULL,
    previous_state      TEXT,
    new_state           TEXT NOT NULL,
    reason              TEXT DEFAULT '',
    utc_timestamp       TEXT NOT NULL,
    monotonic_timestamp REAL NOT NULL,
    correlation_id      TEXT
);
CREATE INDEX IF NOT EXISTS ix_events_request ON events(request_id);
CREATE INDEX IF NOT EXISTS ix_events_run ON events(run_id);

CREATE TABLE IF NOT EXISTS run_manifests (
    run_id              TEXT PRIMARY KEY,
    algorithm_version   TEXT NOT NULL,
    config_json         TEXT NOT NULL,
    topology_sha256     TEXT,
    model_sha256        TEXT,
    inventory_sha256    TEXT,
    created_utc         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS qot_evaluations (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id          TEXT NOT NULL,
    run_id              TEXT NOT NULL,
    candidate_path_json TEXT NOT NULL,
    mode                TEXT NOT NULL,
    slot                INTEGER,
    center_frequency_hz REAL,
    feasible            INTEGER,
    rejection_reasons_json TEXT,
    metrics_json        TEXT,
    snapshot_sha256     TEXT,
    created_utc         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_qot_request ON qot_evaluations(request_id);

CREATE TABLE IF NOT EXISTS failed_resources (
    resource_id         TEXT NOT NULL,
    fault_id            TEXT NOT NULL,
    marked_utc          TEXT NOT NULL,
    cleared_utc         TEXT,
    reason              TEXT,
    PRIMARY KEY (resource_id, fault_id)
);
"""


class SlotTaken(Exception):
    """Raised when a (link, slot) reservation cannot be committed."""

    def __init__(
        self, link_id: str, slot_index: int, holder: Optional[str], via_constraint: bool
    ):
        self.link_id = link_id
        self.slot_index = slot_index
        self.holder = holder
        self.via_constraint = via_constraint
        super().__init__(
            f"slot {slot_index} on link {link_id} already "
            f"{'reserved by ' + holder if holder else 'committed (constraint)'}"
        )


class Store:
    """Thread-safe SQLite store (one connection per thread)."""

    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._init_lock = threading.Lock()
        self._initialized = False
        self._ensure_schema()

    # -- connection / schema ------------------------------------------------- #

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.db_path, timeout=10.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=10000")
            self._local.conn = conn
        return conn

    def _ensure_schema(self) -> None:
        with self._init_lock:
            if self._initialized:
                return
            conn = self._conn()
            conn.executescript(SCHEMA)
            conn.execute(
                "INSERT OR IGNORE INTO run_manifests(run_id, algorithm_version, config_json, created_utc) "
                "VALUES (?, ?, ?, ?)",
                ("__schema__", str(SCHEMA_VERSION), "{}", _now_utc()),
            )
            conn.commit()
            self._initialized = True

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    # -- requests ------------------------------------------------------------ #

    def create_request(
        self,
        request_id: str,
        run_id: str,
        source: str,
        destination: str,
        mode: str,
        directionality: str,
        bit_rate_bps: Optional[int],
        state: str,
    ) -> None:
        now = _now_utc()
        self._conn().execute(
            "INSERT INTO requests(request_id, run_id, source, destination, mode, directionality,"
            " bit_rate_bps, state, created_utc, updated_utc) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                request_id,
                run_id,
                source,
                destination,
                mode,
                directionality,
                bit_rate_bps,
                state,
                now,
                now,
            ),
        )
        self._conn().commit()

    def update_request(self, request_id: str, **fields: Any) -> None:
        if not fields:
            return
        fields["updated_utc"] = _now_utc()
        sets = ", ".join(f"{k}=?" for k in fields)
        self._conn().execute(
            f"UPDATE requests SET {sets} WHERE request_id=?",
            (*fields.values(), request_id),
        )
        self._conn().commit()

    def get_request(self, request_id: str) -> Optional[dict]:
        row = (
            self._conn()
            .execute("SELECT * FROM requests WHERE request_id=?", (request_id,))
            .fetchone()
        )
        return dict(row) if row else None

    def list_requests(self, state: Optional[str] = None) -> list[dict]:
        if state:
            rows = (
                self._conn()
                .execute(
                    "SELECT * FROM requests WHERE state=? ORDER BY created_utc",
                    (state,),
                )
                .fetchall()
            )
        else:
            rows = (
                self._conn()
                .execute("SELECT * FROM requests ORDER BY created_utc")
                .fetchall()
            )
        return [dict(r) for r in rows]

    # -- events (mandated fields, plan §7.1) --------------------------------- #

    def record_event(
        self,
        run_id: str,
        request_id: str,
        previous_state: Optional[str],
        new_state: str,
        reason: str,
        correlation_id: Optional[str] = None,
    ) -> dict:
        ev = {
            "run_id": run_id,
            "request_id": request_id,
            "previous_state": previous_state,
            "new_state": new_state,
            "reason": reason,
            "utc_timestamp": _now_utc(),
            "monotonic_timestamp": time.monotonic(),
            "correlation_id": correlation_id,
        }
        self._conn().execute(
            "INSERT INTO events(run_id, request_id, previous_state, new_state, reason,"
            " utc_timestamp, monotonic_timestamp, correlation_id) VALUES (?,?,?,?,?,?,?,?)",
            (
                ev["run_id"],
                ev["request_id"],
                ev["previous_state"],
                ev["new_state"],
                ev["reason"],
                ev["utc_timestamp"],
                ev["monotonic_timestamp"],
                ev["correlation_id"],
            ),
        )
        self._conn().commit()
        return ev

    def list_events(
        self, request_id: Optional[str] = None, run_id: Optional[str] = None
    ) -> list[dict]:
        q = "SELECT * FROM events"
        clauses, args = [], []
        if request_id:
            clauses.append("request_id=?")
            args.append(request_id)
        if run_id:
            clauses.append("run_id=?")
            args.append(run_id)
        if clauses:
            q += " WHERE " + " AND ".join(clauses)
        q += " ORDER BY id"
        return [dict(r) for r in self._conn().execute(q, args).fetchall()]

    # -- reservations (the double-assignment guard) -------------------------- #

    def reserve_slots(
        self,
        request_id: str,
        links: list[str],
        slot: int,
        center_frequency_hz: float,
        mode: str,
    ) -> None:
        """Transactionally reserve ``slot`` on every link of the path.

        Availability pre-check yields a clean reason; the UNIQUE constraint is
        the authoritative guard (two transactions can both pass the check — the
        race — and the constraint rejects the second). Raises SlotTaken.

        BEGIN IMMEDIATE (not deferred BEGIN): with a deferred transaction the
        read-then-write upgrade can fail with SQLITE_BUSY the moment a
        concurrent writer commits (stale-snapshot upgrade, no busy-handler
        wait — measured). IMMEDIATE takes the write lock up front, so the
        loser waits via busy_timeout and its INSERT then trips the UNIQUE
        constraint cleanly (30/30 trials each way, 2026-12-17).
        """
        conn = self._conn()
        now = _now_utc()
        try:
            conn.execute("BEGIN IMMEDIATE")
            # Best-effort availability check (clean reason; NOT the guard).
            for link in links:
                row = conn.execute(
                    "SELECT request_id FROM reservations WHERE link_id=? AND slot_index=? "
                    "AND state IN (?,?,?)",
                    (link, slot, *_LIVE_STATES),
                ).fetchone()
                if row:
                    conn.execute("ROLLBACK")
                    raise SlotTaken(link, slot, row["request_id"], via_constraint=False)
            # Authoritative INSERT — the partial unique index closes the race.
            for link in links:
                conn.execute(
                    "INSERT INTO reservations(request_id, link_id, slot_index,"
                    " center_frequency_hz, mode, state, created_utc, updated_utc)"
                    " VALUES (?,?,?,?,?,?,?,?)",
                    (
                        request_id,
                        link,
                        slot,
                        center_frequency_hz,
                        mode,
                        RES_RESERVED,
                        now,
                        now,
                    ),
                )
            conn.execute("COMMIT")
        except sqlite3.IntegrityError as e:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            # Only a UNIQUE violation on the reservation index means "slot taken".
            # Other integrity errors (e.g. a foreign-key violation from reserving
            # an unknown request) are real bugs — surface them honestly.
            if "UNIQUE constraint failed" not in str(e):
                raise
            # Identify the holder for the reason (best-effort).
            holder = None
            for link in links:
                row = conn.execute(
                    "SELECT request_id FROM reservations WHERE link_id=? AND slot_index=? "
                    "AND state IN (?,?,?)",
                    (link, slot, *_LIVE_STATES),
                ).fetchone()
                if row:
                    holder = row["request_id"]
                    break
            raise SlotTaken(link, slot, holder, via_constraint=True) from e
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise

    def set_reservation_state(self, request_id: str, state: str) -> int:
        now = _now_utc()
        cur = self._conn().execute(
            "UPDATE reservations SET state=?, updated_utc=? WHERE request_id=?",
            (state, now, request_id),
        )
        self._conn().commit()
        return cur.rowcount

    def release_reservation(self, request_id: str) -> int:
        return self.set_reservation_state(request_id, RES_RELEASED)

    def activate_reservation(self, request_id: str) -> int:
        return self.set_reservation_state(request_id, RES_ACTIVE)

    def release_reservation_links(self, request_id: str, links: list[str]) -> int:
        """Release only the named links' reservations for a request (Phase 8b:
        restoration keeps ONE request owning the spectrum — the dead canonical
        links are released per-link while the live alternate reservation stays,
        so the Phase 7 release machinery needs no recovery-request knowledge)."""
        if not links:
            return 0
        now = _now_utc()
        marks = ",".join("?" * len(links))
        cur = self._conn().execute(
            f"UPDATE reservations SET state=?, updated_utc=? "
            f"WHERE request_id=? AND link_id IN ({marks}) AND state IN (?,?,?)",
            (RES_RELEASED, now, request_id, *links, *_LIVE_STATES),
        )
        self._conn().commit()
        return cur.rowcount

    def list_live_reservations(self) -> list[dict]:
        rows = (
            self._conn()
            .execute(
                "SELECT * FROM reservations WHERE state IN (?,?,?) ORDER BY link_id, slot_index",
                _LIVE_STATES,
            )
            .fetchall()
        )
        return [dict(r) for r in rows]

    def is_slot_free_on_links(self, links: list[str], slot: int) -> bool:
        conn = self._conn()
        for link in links:
            row = conn.execute(
                "SELECT 1 FROM reservations WHERE link_id=? AND slot_index=? AND state IN (?,?,?)",
                (link, slot, *_LIVE_STATES),
            ).fetchone()
            if row:
                return False
        return True

    # -- failed resources (Phase 8b, TASK-A5-002) ----------------------------- #
    # A resource (fibre link id) marked failed is excluded from candidate
    # recomputation until cleared. Additive table; Phase 7 flows never touch
    # it (an empty table = no exclusions, identical behaviour).

    def mark_resource_failed(
        self, resource_id: str, fault_id: str, reason: str = ""
    ) -> None:
        conn = self._conn()
        conn.execute(
            "INSERT INTO failed_resources(resource_id, fault_id, marked_utc, reason)"
            " VALUES (?,?,?,?)"
            " ON CONFLICT(resource_id, fault_id) DO UPDATE SET"
            " cleared_utc=NULL, reason=excluded.reason",
            (resource_id, fault_id, _now_utc(), reason),
        )
        conn.commit()

    def list_failed_resources(self, include_cleared: bool = False) -> list[dict]:
        q = "SELECT * FROM failed_resources"
        if not include_cleared:
            q += " WHERE cleared_utc IS NULL"
        return [dict(r) for r in self._conn().execute(q + " ORDER BY marked_utc")]

    def clear_resource_failed(
        self, resource_id: str, fault_id: Optional[str] = None
    ) -> int:
        conn = self._conn()
        if fault_id is None:
            cur = conn.execute(
                "UPDATE failed_resources SET cleared_utc=? WHERE resource_id=?"
                " AND cleared_utc IS NULL",
                (_now_utc(), resource_id),
            )
        else:
            cur = conn.execute(
                "UPDATE failed_resources SET cleared_utc=? WHERE resource_id=? AND fault_id=?"
                " AND cleared_utc IS NULL",
                (_now_utc(), resource_id, fault_id),
            )
        conn.commit()
        return cur.rowcount

    # -- services (active end-to-end services) ------------------------------- #

    def upsert_service(
        self,
        request_id: str,
        source: str,
        destination: str,
        slot: int,
        center_frequency_hz: float,
        mode: str,
        correlation_id: Optional[str],
        state: str,
    ) -> None:
        now = _now_utc()
        self._conn().execute(
            "INSERT INTO services(request_id, source, destination, slot, center_frequency_hz,"
            " mode, correlation_id, state, provisioned_utc) VALUES (?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(request_id) DO UPDATE SET state=excluded.state,"
            " released_utc=NULL",
            (
                request_id,
                source,
                destination,
                slot,
                center_frequency_hz,
                mode,
                correlation_id,
                state,
                now,
            ),
        )
        self._conn().commit()

    def release_service(self, request_id: str) -> None:
        self._conn().execute(
            "UPDATE services SET state='released', released_utc=? WHERE request_id=?",
            (_now_utc(), request_id),
        )
        self._conn().commit()

    def update_service_cid(self, request_id: str, correlation_id: str) -> None:
        """Reconciliation restore: point the service at its new adapter cid."""
        self._conn().execute(
            "UPDATE services SET correlation_id=?, provisioned_utc=? WHERE request_id=?",
            (correlation_id, _now_utc(), request_id),
        )
        self._conn().commit()

    def set_service_state(self, request_id: str, state: str) -> None:
        self._conn().execute(
            "UPDATE services SET state=? WHERE request_id=?", (state, request_id)
        )
        self._conn().commit()

    def get_service(self, request_id: str) -> Optional[dict]:
        row = (
            self._conn()
            .execute("SELECT * FROM services WHERE request_id=?", (request_id,))
            .fetchone()
        )
        return dict(row) if row else None

    def list_services(self, state: Optional[str] = None) -> list[dict]:
        if state:
            rows = (
                self._conn()
                .execute(
                    "SELECT * FROM services WHERE state=? ORDER BY provisioned_utc",
                    (state,),
                )
                .fetchall()
            )
        else:
            rows = (
                self._conn()
                .execute("SELECT * FROM services ORDER BY provisioned_utc")
                .fetchall()
            )
        return [dict(r) for r in rows]

    def active_services_snapshot(self) -> list[dict]:
        """The authoritative live-channel list for the QoT active_spectrum.

        One entry per active/degraded service (a service is one channel even
        though its reservation spans multiple links). Canonical serialisation +
        hashing is qot.contract.snapshot_sha256 (ADR-002 §14.2). tx_power_dbm
        defaults to the fixture launch power 0.0 (declared)."""
        from . import config

        rows = (
            self._conn()
            .execute(
                "SELECT * FROM services WHERE state IN ('active','degraded') ORDER BY provisioned_utc"
            )
            .fetchall()
        )
        snap = []
        for r in rows:
            trx_type, _, trx_mode = r["mode"].partition("/")
            snap.append(
                {
                    "frequency_hz": float(r["center_frequency_hz"]),
                    "slot_width_hz": float(config.GRID_SLOT_WIDTH_HZ),
                    "transceiver": {"trx_type": trx_type, "trx_mode": trx_mode},
                    "tx_power_dbm": 0.0,
                }
            )
        return snap

    def consistent_snapshot(self) -> tuple[list[dict], list[dict]]:
        """§7.2 step 2: read the active-services snapshot AND the live spectrum
        reservations inside ONE transaction (a consistent point-in-time view).

        Returns (active_spectrum, live_reservations). 'Failed resources' = the
        quarantined reservations (resources held after an incomplete cleanup),
        which are part of live_reservations and therefore of the snapshot."""
        conn = self._conn()
        try:
            conn.execute("BEGIN")
            services = conn.execute(
                "SELECT * FROM services WHERE state IN ('active','degraded') ORDER BY provisioned_utc"
            ).fetchall()
            reservations = conn.execute(
                "SELECT * FROM reservations WHERE state IN (?,?,?) ORDER BY link_id, slot_index",
                (RES_RESERVED, RES_ACTIVE, RES_QUARANTINED),
            ).fetchall()
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        from . import config

        snap = []
        for r in services:
            trx_type, _, trx_mode = r["mode"].partition("/")
            snap.append(
                {
                    "frequency_hz": float(r["center_frequency_hz"]),
                    "slot_width_hz": float(config.GRID_SLOT_WIDTH_HZ),
                    "transceiver": {"trx_type": trx_type, "trx_mode": trx_mode},
                    "tx_power_dbm": 0.0,
                }
            )
        return snap, [dict(r) for r in reservations]

    # -- QoT evaluations (evidence) ------------------------------------------ #

    def record_qot_evaluation(
        self,
        request_id: str,
        run_id: str,
        candidate_path: list[str],
        mode: str,
        slot: Optional[int],
        center_frequency_hz: Optional[float],
        feasible: Optional[bool],
        rejection_reasons: list[str],
        metrics: dict,
        snapshot_sha256: Optional[str],
    ) -> None:
        self._conn().execute(
            "INSERT INTO qot_evaluations(request_id, run_id, candidate_path_json, mode, slot,"
            " center_frequency_hz, feasible, rejection_reasons_json, metrics_json, snapshot_sha256,"
            " created_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                request_id,
                run_id,
                json.dumps(candidate_path),
                mode,
                slot,
                center_frequency_hz,
                None if feasible is None else int(feasible),
                json.dumps(rejection_reasons),
                json.dumps(metrics, default=str),
                snapshot_sha256,
                _now_utc(),
            ),
        )
        self._conn().commit()

    def list_qot_evaluations(self, request_id: str) -> list[dict]:
        rows = (
            self._conn()
            .execute(
                "SELECT * FROM qot_evaluations WHERE request_id=? ORDER BY id",
                (request_id,),
            )
            .fetchall()
        )
        return [dict(r) for r in rows]

    # -- run manifests ------------------------------------------------------- #

    def save_run_manifest(
        self,
        run_id: str,
        algorithm_version: str,
        config_dict: dict,
        topology_sha256: Optional[str] = None,
        model_sha256: Optional[str] = None,
        inventory_sha256: Optional[str] = None,
    ) -> None:
        self._conn().execute(
            "INSERT OR REPLACE INTO run_manifests(run_id, algorithm_version, config_json,"
            " topology_sha256, model_sha256, inventory_sha256, created_utc) VALUES (?,?,?,?,?,?,?)",
            (
                run_id,
                algorithm_version,
                json.dumps(config_dict, sort_keys=True),
                topology_sha256,
                model_sha256,
                inventory_sha256,
                _now_utc(),
            ),
        )
        self._conn().commit()

    def get_run_manifest(self, run_id: str) -> Optional[dict]:
        row = (
            self._conn()
            .execute("SELECT * FROM run_manifests WHERE run_id=?", (run_id,))
            .fetchone()
        )
        return dict(row) if row else None


def _now_utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
