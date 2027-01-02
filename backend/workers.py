"""Light Celery worker and durable Oracle/SQLite outbox dispatcher."""

from importlib import import_module
import argparse
import logging
import re
import time

from services.public_corpus import PUBLIC_CORPUS, list_public_files
from services.redis_roles import RedisRoles

TASK_NAME = "vidhoor.public_corpus_inventory"
QUEUE_NAME = "vidhoor.light"
_REDELIVERY_SECONDS = 120
logger = logging.getLogger(__name__)


def configure_celery(celery_class, roles: RedisRoles):
    if not roles.broker:
        raise RuntimeError("The isolated Celery broker must be configured")
    app = celery_class("vidhoor", broker=roles.broker)
    app.conf.update(
        task_default_queue=QUEUE_NAME,
        task_routes={TASK_NAME: {"queue": QUEUE_NAME}},
        accept_content=["json"],
        task_serializer="json",
        task_ignore_result=True,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        worker_concurrency=1,
        task_soft_time_limit=20,
        task_time_limit=30,
        broker_connection_retry_on_startup=True,
        broker_pool_limit=2,
        broker_connection_timeout=2,
        broker_transport_options={
            "visibility_timeout": _REDELIVERY_SECONDS, "socket_connect_timeout": 2, "socket_timeout": 2,
        },
        task_create_missing_queues=False,
    )
    return app


def run_inventory(repo, job_id: str, inventory, *, clock=time.time) -> bool:
    if not isinstance(job_id, str) or not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise ValueError("Invalid inventory job identifier")
    lease = repo.lease_inventory(job_id, int(clock()), lease_seconds=60)
    if lease is None:
        return False
    try:
        count = inventory()
    except Exception:
        count = None
    return repo.finish_inventory(lease, count, int(clock()))


def create_celery():
    from database import get_chat_repo

    app = configure_celery(import_module("celery").Celery, RedisRoles.from_environment())

    @app.task(name=TASK_NAME)
    def public_corpus_inventory(job_id: str):
        return run_inventory(get_chat_repo(), job_id, lambda: len(list_public_files(PUBLIC_CORPUS)))

    return app


def dispatch_inventory(repo, publisher, *, now: int, limit: int = 20) -> int:
    dispatched = 0
    for job_id in repo.pending_inventory(now, limit):
        publisher.send_task(TASK_NAME, args=[job_id], queue=QUEUE_NAME, retry=False, ignore_result=True)
        # Keep the durable outbox row until completion in case Redis loses a task.
        repo.record_inventory_publication(job_id, now + _REDELIVERY_SECONDS)
        dispatched += 1
    return dispatched


def main() -> int:
    from database import get_chat_repo

    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--dispatch", action="store_true")
    action.add_argument("--enqueue-inventory", action="store_true")
    action.add_argument("--inventory-status")
    parser.add_argument("--owner")
    parser.add_argument("--request-id")
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    if args.enqueue_inventory or args.inventory_status:
        if not args.owner or len(args.owner) > 256:
            parser.error("A valid --owner is required")
        if args.enqueue_inventory:
            if not args.request_id or len(args.request_id) > 128:
                parser.error("A valid --request-id is required")
            print(get_chat_repo().enqueue_inventory(args.owner, args.request_id))
            return 0
        result = get_chat_repo().inventory_status(args.owner, args.inventory_status, int(time.time()))
        print(result["state"] if result else "not found")
        return 0 if result else 1
    app = create_celery()
    while True:
        try:
            dispatch_inventory(get_chat_repo(), app, now=int(time.time()))
        except Exception:
            logger.warning("Inventory outbox dispatch unavailable")
            if not args.watch:
                return 1
        if not args.watch:
            return 0
        time.sleep(5)


if __name__ == "__main__":
    raise SystemExit(main())
