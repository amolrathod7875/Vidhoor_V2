from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from services import llm_gateway
from services.llm_gateway import QuotaExceeded, QuotaLimits, QuotaUnavailable, RedisAdmission
from services.redis_roles import RedisRoles
from workers import QUEUE_NAME, TASK_NAME, configure_celery, dispatch_inventory, run_inventory


def test_redis_roles_require_authentication_and_different_processes(monkeypatch):
    monkeypatch.setenv("VIDHOOR_REDIS_COORDINATION_URL", "redis://:synthetic@redis-one:6379/0")
    monkeypatch.setenv("VIDHOOR_REDIS_CACHE_URL", "redis://:other@redis-one/0")
    with pytest.raises(ValueError, match="separate"):
        RedisRoles.from_environment()
    monkeypatch.setenv("VIDHOOR_REDIS_CACHE_URL", "redis://:other@redis-cache/1")
    with pytest.raises(ValueError, match="database zero"):
        RedisRoles.from_environment()
    monkeypatch.setenv("VIDHOOR_REDIS_CACHE_URL", "redis://:other@redis-cache/0")
    assert RedisRoles.from_environment().broker is None


def test_redis_reservation_is_atomic_and_has_no_private_payload():
    client = Mock()
    client.eval.return_value = 1
    gate = RedisAdmission(client, "synthetic-project", QuotaLimits(5, 200, 50, 2000))
    reservation = gate.reserve(60)
    script, numkeys, scope, record, *limits = client.eval.call_args.args
    assert numkeys == 2
    assert scope == "vidhoor:llm:synthetic-project"
    assert record == reservation
    assert limits == [60, 5, 200, 50, 2000]
    assert "redis.call('TIME')" in script
    gate.settle(reservation, 48)
    assert client.eval.call_args.args[1:] == (1, reservation, 48)
    client.eval.return_value = 0
    with pytest.raises(QuotaExceeded):
        gate.reserve(50)
    client.eval.side_effect = OSError("synthetic connection error")
    with pytest.raises(QuotaUnavailable) as error:
        gate.reserve(50)
    assert "synthetic connection error" not in str(error.value)


def test_model_boundary_refuses_outage_and_reconciles_reported_usage(monkeypatch):
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_core.runnables import RunnableLambda
    from services.egress_policy import guard_chat_model

    provider = Mock(return_value=SimpleNamespace(usage_metadata={"total_tokens": 35}))
    chain = ChatPromptTemplate.from_template("{query}") | guard_chat_model(RunnableLambda(provider))
    with pytest.raises(QuotaUnavailable):
        chain.invoke({"query": "Synthetic request"})
    provider.assert_not_called()

    admission = Mock()
    admission.reserve.side_effect = QuotaExceeded("synthetic")
    monkeypatch.setattr(llm_gateway, "groq_admission", lambda: admission)
    monkeypatch.setenv("GROQ_COMPLETION_TOKEN_BUDGET", "200")
    with pytest.raises(QuotaExceeded):
        chain.invoke({"query": "Synthetic request"})
    provider.assert_not_called()

    admission.reserve.side_effect = None
    admission.reserve.return_value = "synthetic-reservation"
    chain.invoke({"query": "Contact alice@example.invalid"})
    assert "alice@example.invalid" not in str(provider.call_args.args[0])
    admission.settle.assert_called_once_with("synthetic-reservation", 35)


def test_celery_publisher_uses_only_isolated_broker_and_json():
    factory = Mock()
    roles = RedisRoles(broker="redis://:synthetic@broker/0")
    app = configure_celery(factory, roles)
    factory.assert_called_once_with("vidhoor", broker=roles.broker)
    options = app.conf.update.call_args.kwargs
    assert options["accept_content"] == ["json"]
    assert options["task_ignore_result"]
    assert options["task_acks_late"]
    assert options["worker_prefetch_multiplier"] == 1
    assert options["broker_pool_limit"] == 2
    assert options["broker_transport_options"]["socket_timeout"] == 2
    assert options["broker_transport_options"]["visibility_timeout"] > options["task_time_limit"]


def test_durable_outbox_retries_transport_failures_and_ignores_duplicate_delivery(sqlite_repo):
    repo = sqlite_repo
    job_id = repo.enqueue_inventory("alice", "synthetic-request", now=10)
    assert repo.enqueue_inventory("alice", "synthetic-request", now=10) == job_id
    assert repo.inventory_status("bob", job_id, now=10) is None
    publisher = Mock()
    publisher.send_task.side_effect = OSError("synthetic broker loss")

    with pytest.raises(OSError):
        dispatch_inventory(repo, publisher, now=10)
    assert repo.pending_inventory(11, 20) == [job_id]

    publisher.send_task.side_effect = None
    assert dispatch_inventory(repo, publisher, now=20) == 1
    publisher.send_task.assert_called_with(TASK_NAME, args=[job_id], queue=QUEUE_NAME, retry=False, ignore_result=True)
    assert repo.pending_inventory(30, 20) == []
    assert repo.pending_inventory(140, 20) == [job_id]

    inventory = Mock(return_value=7)
    assert run_inventory(repo, job_id, inventory, clock=lambda: 140)
    assert not run_inventory(repo, job_id, inventory, clock=lambda: 141)
    inventory.assert_called_once()
    assert repo.inventory_status("alice", job_id, 141)["document_count"] == 7
    assert repo.pending_inventory(300, 20) == []


def test_expired_worker_cannot_overwrite_new_lease(sqlite_repo):
    job = sqlite_repo.enqueue_inventory("alice", "synthetic-lease", now=2)
    old = sqlite_repo.lease_inventory(job, 2, 10)
    assert sqlite_repo.lease_inventory(job, 11, 10) is None
    new = sqlite_repo.lease_inventory(job, 12, 10)
    assert old is not None and new is not None
    assert not sqlite_repo.finish_inventory(old, 17, 12)
    assert sqlite_repo.finish_inventory(new, None, 13)
    assert sqlite_repo.inventory_status("alice", job, 13)["state"] == "failed"


def test_expiry_releases_outbox_capacity(sqlite_repo):
    job_id = sqlite_repo.enqueue_inventory("alice", "synthetic-expiry", now=0)
    assert sqlite_repo.pending_inventory(3600, 20) == []
    assert sqlite_repo.inventory_status("alice", job_id, 3600)["state"] == "expired"
    assert not run_inventory(sqlite_repo, job_id, Mock(), clock=lambda: 3600)


def test_optional_compose_isolates_redis_roles():
    from pathlib import Path
    import yaml

    path = Path(__file__).resolve().parents[1] / "deploy" / "docker-compose.distributed.yml"
    deployment = yaml.safe_load(path.read_text(encoding="utf-8"))
    for role in ("cache", "coordination", "broker"):
        service = deployment["services"][f"redis-{role}"]
        assert service["networks"] == [role]
        assert "ports" not in service
        assert deployment["networks"][role]["internal"]
        assert service["command"][1] == "--aclfile"
    assert "noeviction" in deployment["services"]["redis-coordination"]["command"]
    assert "noeviction" in deployment["services"]["redis-broker"]["command"]
    assert "coordination" not in deployment["services"]["worker-light"]["networks"]
