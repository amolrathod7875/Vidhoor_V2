"""Durable state for the read-only public corpus inventory worker."""

from dataclasses import dataclass
import time
from uuid import uuid4


@dataclass(frozen=True)
class JobLease:
    job_id: str
    token: str


class JobRepository:
    """Uses named binds and the repository's existing transaction boundary."""

    def enqueue_inventory(self, owner_id: str, request_id: str, *, now: int | None = None) -> str:
        now = int(time.time()) if now is None else now
        job_id = uuid4().hex
        identity = {"owner_id": owner_id, "request_id": request_id}
        insert = {**identity, "job_id": job_id, "deadline": now + 3600}
        try:
            with self._transaction() as cursor:
                cursor.execute(
                    """INSERT INTO vidhoor_jobs (job_id, owner_id, request_id, state, deadline)
                       VALUES (:job_id, :owner_id, :request_id, 'accepted', :deadline)""", insert,
                )
                cursor.execute(
                    "INSERT INTO vidhoor_job_outbox (job_id, publish_after) VALUES (:job_id, :due)",
                    {"job_id": job_id, "due": now},
                )
            return job_id
        except Exception:
            # A concurrent duplicate returns the already committed job. Other
            # failures propagate when no durable row exists for that owner/key.
            with self._transaction() as cursor:
                cursor.execute(
                    "SELECT job_id FROM vidhoor_jobs WHERE owner_id = :owner_id AND request_id = :request_id",
                    identity,
                )
                existing = cursor.fetchone()
            if existing:
                return str(existing[0])
            raise

    @staticmethod
    def _expire_jobs(cursor, now: int) -> None:
        cursor.execute(
            """UPDATE vidhoor_jobs SET state = 'expired', lease_token = NULL, lease_until = NULL
               WHERE deadline <= :now AND state IN ('accepted', 'running')""", {"now": now},
        )
        cursor.execute(
            """DELETE FROM vidhoor_job_outbox WHERE job_id IN
               (SELECT job_id FROM vidhoor_jobs WHERE state = 'expired')"""
        )

    def pending_inventory(self, now: int, limit: int) -> list[str]:
        if limit <= 0:
            return []
        with self._transaction() as cursor:
            self._expire_jobs(cursor, now)
            cursor.execute(
                """SELECT queue.job_id FROM vidhoor_job_outbox queue
                   JOIN vidhoor_jobs job ON job.job_id = queue.job_id
                   WHERE queue.publish_after <= :now
                     AND (job.state = 'accepted' OR (job.state = 'running' AND job.lease_until <= :now))
                   ORDER BY queue.publish_after, queue.job_id""", {"now": now},
            )
            return [str(row[0]) for row in cursor.fetchmany(limit)]

    def record_inventory_publication(self, job_id: str, retry_after: int) -> None:
        with self._transaction() as cursor:
            cursor.execute(
                """UPDATE vidhoor_job_outbox SET publish_after = :due
                   WHERE job_id = :job_id AND publish_after < :due""",
                {"due": retry_after, "job_id": job_id},
            )

    def lease_inventory(self, job_id: str, now: int, lease_seconds: int) -> JobLease | None:
        lease = JobLease(job_id, uuid4().hex)
        with self._transaction() as cursor:
            cursor.execute(
                """UPDATE vidhoor_jobs SET state = 'running', lease_token = :token, lease_until = :until
                   WHERE job_id = :job_id AND deadline > :now
                     AND (state = 'accepted' OR (state = 'running' AND lease_until <= :now))""",
                {"token": lease.token, "until": now + lease_seconds, "job_id": job_id, "now": now},
            )
            return lease if cursor.rowcount == 1 else None

    def finish_inventory(self, lease: JobLease, count: int | None, now: int) -> bool:
        if count is not None and count < 0:
            raise ValueError("The document count cannot be negative")
        with self._transaction() as cursor:
            cursor.execute(
                """UPDATE vidhoor_jobs SET state = :state, document_count = :count,
                       lease_token = NULL, lease_until = NULL
                   WHERE job_id = :job_id AND lease_token = :token AND state = 'running'
                     AND lease_until > :now AND deadline > :now""",
                {
                    "state": "failed" if count is None else "succeeded",
                    "count": count, "job_id": lease.job_id, "token": lease.token, "now": now,
                },
            )
            if cursor.rowcount != 1:
                return False
            cursor.execute("DELETE FROM vidhoor_job_outbox WHERE job_id = :job_id", {"job_id": lease.job_id})
            return True

    def inventory_status(self, owner_id: str, job_id: str, now: int) -> dict | None:
        with self._transaction() as cursor:
            cursor.execute(
                """SELECT state, document_count, deadline FROM vidhoor_jobs
                   WHERE owner_id = :owner_id AND job_id = :job_id""",
                {"owner_id": owner_id, "job_id": job_id},
            )
            row = cursor.fetchone()
        if not row:
            return None
        state = "expired" if row[0] in {"accepted", "running"} and row[2] <= now else row[0]
        return {"job_id": job_id, "state": state, "document_count": row[1]}
