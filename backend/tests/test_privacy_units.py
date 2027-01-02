"""Privacy modules in isolation. All identities and numbers are synthetic."""

from fnmatch import fnmatch
from pathlib import Path
import re
from unittest.mock import Mock

import pytest

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module", params=["local-rules", "presidio"])
def vault(request):
    from pii_vault import PIIVault

    instance = PIIVault()
    assert instance.detection_ready
    if request.param == "local-rules":
        instance._analyzer = None
    return instance


# (text, substrings that must not survive masking)
DIRECT = [
    ("Aadhaar 2345 6789 0123", ["2345", "6789", "0123"]),
    ("Aadhaar: 2345-6789-0123.", ["2345", "0123"]),
    ("आधार क्रमांक २३४५ ६७८९ ०१२३", ["२३४५", "०१२३"]),
    ("आधार नंबर 234567890123 है", ["234567890123"]),
    ("PAN ABCDE1234F", ["ABCDE1234F"]),
    ("pan abcde1234f", ["abcde1234f"]),
    ("Call +91 98765 43210 today", ["98765", "43210"]),
    ("Call 098765-43210 or 987-654-3210", ["98765", "43210", "3210"]),
    ("मोबाईल ९८७६५४३२१०", ["९८७६५४३२१०"]),
    ("दूरध्वनी 022-27571234", ["27571234"]),
    ("Mail asha.test@example.invalid now", ["asha.test", "example.invalid"]),
    ("ईमेल: asha@example.co.in", ["asha@"]),
    ("UPI asha@okaxis", ["asha@okaxis"]),
    ("Account 123456789012345", ["123456789012345"]),
    ("A/c no. 123456789", ["123456789"]),
    ("बँक खाते क्रमांक १२३४५६७८९०१", ["१२३४५६७८९०१"]),
    ("खाता संख्या: 12345678901", ["12345678901"]),
    ("IFSC SBIN0001234", ["SBIN0001234"]),
    ("Bike MH-12-AB-1234", ["AB-1234", "MH-12"]),
    ("वाहन क्रमांक mh 12 ab 1234", ["1234"]),
    ("Car MH12AB1234 and 22 BH 1234 AA", ["MH12AB1234", "BH 1234"]),
    ("GSTIN 27ABCDE1234F1Z5", ["ABCDE1234F"]),
]


@pytest.mark.parametrize(("text", "secrets"), DIRECT)
def test_direct_identifiers_never_survive(vault, text, secrets):
    context = vault.context()
    masked = context.mask(text)
    assert not [item for item in secrets if item in masked]
    assert context.restore(masked) == text


NAMES_AND_ADDRESSES = [
    ("Name: ASHA", "ASHA"),
    ("RAMESH VITTHAL PATIL was present", "PATIL"),
    ("my neighbour rahul sharma cheated me", "sharma"),
    ("Ramesh Vitthal Suresh Patil went home", "Patil"),
    ("Accused Zubin Contractor fled", "Zubin"),
    ("Complainant Ramesh Patil stated", "Ramesh"),
    ("W/o Dhondiba, age 40", "Dhondiba"),
    ("On Monday Zubin Contractor entered", "Zubin"),
    ("फिर्यादी: सुनंदा गोडबोले", "गोडबोले"),
    ("माझे नाव सुनंदा गोडबोले आहे", "सुनंदा"),
    ("मेरा नाम मोहन लाल है", "मोहन"),
    ("श्रीमती सुनंदा गोडबोले यांनी तक्रार दिली", "सुनंदा"),
    ("रमेश विठ्ठल पाटील यांनी तक्रार दिली", "विठ्ठल"),
    ("Flat 12, Shivneri Apartments, MG Road, Pune - 411001", "Shivneri"),
    ("Address: 14 Nehru Nagar, Nashik 422001", "Nehru"),
    ("पत्ता: १४ शिवाजी नगर, पुणे", "शिवाजी"),
    ("FIR No. 0123/2024", "0123/2024"),
]


@pytest.mark.parametrize(("text", "secret"), NAMES_AND_ADDRESSES)
def test_names_and_addresses_are_masked(vault, text, secret):
    assert secret not in vault.context().mask(text)


@pytest.mark.parametrize("text", [
    "Do you know what BNS Section 64 and Section 65 say?",
    "What is Anticipatory Bail under Section 482 BNSS?",
    "Supreme Court of India and Bombay High Court on Domestic Violence",
    "Hindu Marriage Act 1955 Section 13B mutual divorce",
    "Negotiable Instruments Act Section 138 Cheque Bounce",
    "What does Article 21 of the Constitution of India guarantee?",
    "Indian Penal Code 1860 and Indian Evidence Act 1872",
    "Punishment for theft on 12 May 2024, or 12 May 2023",
    "Dowry Death under Bharatiya Nyaya Sanhita",
    "Witness Protection Scheme 2018",
    "The tenant has to vacate within 30 days and pay Rs 2500000",
    "What should the address in a Legal Notice contain?",
    "कलम ३०३ नुसार चोरीची शिक्षा काय आहे?",
])
def test_legal_questions_are_not_altered(vault, text):
    assert vault.context().mask(text) == text


def test_unfamiliar_names_in_capitals_are_recognised():
    from pii_vault import PIIVault

    vault = PIIVault()
    assert "FERNANDES" not in vault.context().mask("STATEMENT OF MERLIN FERNANDES RECORDED")
    heading = "FIRST INFORMATION REPORT UNDER SECTION 173 BNSS"
    assert vault.context().mask(heading) == heading


def test_one_context_keeps_people_distinct_across_inputs(vault):
    context = vault.context()
    question = context.mask("Name: ASHA")
    document = context.mask("Name: BILAL\nWitness: asha")
    assert question == "Name: <PERSON_1>"
    assert document == "Name: <PERSON_2>\nWitness: <PERSON_1>"
    assert context.restore("<PERSON_2> met <PERSON_1>") == "BILAL met ASHA"


def test_contexts_do_not_share_identities(vault):
    first, second = vault.context(), vault.context()
    first.mask("Name: ASHA")
    assert second.mapping == {}


def test_placeholders_from_earlier_requests_stay_distinct_and_unrestorable(vault):
    context = vault.context()
    context.mask("Name: ASHA")
    first = context.mask("<PERSON_1> accused <PERSON_2>. <PERSON_1> left.")
    second = context.mask("<PERSON_1> signed")
    assert first == "[unresolved identity A] accused [unresolved identity B]. [unresolved identity A] left."
    assert second == "[unresolved identity C] signed"
    assert "ASHA" not in context.restore(first + second)


@pytest.mark.parametrize("token", [
    "<PERSON_2>", "<Person_1>", "<person 1>", "[PERSON_1]", "&lt;PERSON_1&gt;", "PERSON_1", "<PERSON\\_1>", "<ACCUSED_1>", "{{PERSON_1}}",
])
def test_unknown_or_altered_placeholders_are_rejected(vault, token):
    from pii_vault import UnresolvedPlaceholderError

    context = vault.context()
    context.mask("Name: ASHA")
    with pytest.raises(UnresolvedPlaceholderError):
        context.restore(f"The complainant is {token}.")


def test_generated_text_is_masked_again_without_losing_tokens(vault):
    context = vault.context()
    context.mask("Name: ASHA")
    assert context.mask_generated("<PERSON_1> called 9876543210") == "<PERSON_1> called <PHONE_NUMBER_1>"


def test_detector_failure_is_not_silently_ignored(vault):
    from pii_vault import PIIVault

    broken = PIIVault.__new__(PIIVault)
    broken._analyzer = Mock(analyze=Mock(side_effect=RuntimeError("synthetic failure")))
    with pytest.raises(RuntimeError):
        broken.context().mask("Name: ASHA")


def test_placeholder_names_do_not_influence_legal_routing():
    import main
    from pii_vault import ENTITY_TYPES

    for entity in ENTITY_TYPES:
        token = f"<{entity}_1>"
        assert not main.is_legal_query(token)
        assert main.infer_act_filters(token) == [None]
        assert not main._should_fetch_indian_kanoon_links(token)


# --- Outbound policy ---------------------------------------------------------------


def test_policy_defaults_and_kill_switch(monkeypatch):
    from services.egress_policy import DataClass, Destination, is_allowed

    allowed = {(d, c) for d in Destination for c in DataClass if is_allowed(d, c)}
    assert allowed == {(Destination.LLM, DataClass.MASKED_CHAT)}

    monkeypatch.setenv("EGRESS_LLM_CONFIDENTIAL_APPROVED", "true")
    assert is_allowed(Destination.LLM, DataClass.CONFIDENTIAL)
    monkeypatch.setenv("EGRESS_LLM_ENABLED", "false")
    assert not is_allowed(Destination.LLM, DataClass.CONFIDENTIAL)


def test_temporary_mode_blocks_every_destination_except_the_llm(monkeypatch):
    from services.egress_policy import DataClass, Destination, is_allowed

    for name in ("EGRESS_OCR_CONFIDENTIAL_APPROVED", "ENABLE_INDIAN_KANOON_LINKS", "EGRESS_EMAIL_APPROVED"):
        monkeypatch.setenv(name, "true")
    assert is_allowed(Destination.SEARCH, DataClass.MASKED_CHAT)
    assert not any(
        is_allowed(d, c, temporary=True) for d in Destination if d is not Destination.LLM for c in DataClass
    )


def test_every_llm_call_is_scrubbed_at_the_model_boundary(monkeypatch, synthetic_admission):
    from langchain_core.runnables import RunnableLambda
    from llm_engine import LLMEngine

    sent = []
    fallback_test = False

    def provider(messages, name):
        if fallback_test and name == "openai/gpt-oss-120b":
            raise RuntimeError("synthetic model_not_found")
        sent.append("\n".join(message.content for message in messages))
        return "Synthetic reply"

    monkeypatch.setenv("GROQ_API_KEY", "synthetic")
    monkeypatch.setattr(LLMEngine, "_create_llm", lambda self, name: RunnableLambda(lambda messages: provider(messages, name)))
    engine = LLMEngine()
    leak = "Reach 9876543210, asha@example.invalid, 2345 6789 0123 about <PERSON_1>"
    engine.generate_general_response(leak)
    engine.generate_general_response(leak, critical=True)
    engine.generate_legal_response(leak, [leak])
    engine.generate_enhanced_prompt(leak)
    engine.generate_session_title(leak, leak)
    engine.generate_follow_up_questions(leak, leak)
    fallback_test = True
    engine.generate_session_title(leak, leak)
    assert len(sent) == 7
    for prompt in sent:
        assert "<PERSON_1>" in prompt
        assert not re.search(r"9876543210|example\.invalid|6789", prompt)

    monkeypatch.setenv("EGRESS_LLM_ENABLED", "false")
    with pytest.raises(RuntimeError):
        engine.generate_general_response("Hello")
    assert len(sent) == 7


@pytest.mark.parametrize(("text", "expected"), [
    ("Do you know ASHA at 9876543210?", None),
    ("latest news please", None),
    ("Recent rape judgments under BNS Section 64 about Asha", "Bharatiya Nyaya Sanhita section 64 rape"),
    ("Was Zubin granted anticipatory bail for theft?", "anticipatory bail theft"),
])
def test_search_contains_only_fixed_legal_vocabulary(text, expected):
    from services.egress_policy import public_search_query

    assert public_search_query(text) == expected


# --- OCR and email adapters --------------------------------------------------------


def _pdf(tmp_path, *pages):
    from reportlab.pdfgen.canvas import Canvas

    path = tmp_path / "synthetic.pdf"
    canvas = Canvas(str(path))
    for text in pages:
        canvas.drawString(40, 720, text)
        canvas.showPage()
    canvas.save()
    return path.read_bytes()


@pytest.fixture
def ocr(monkeypatch):
    from services.ocr_vision import VisionOCRService

    service = VisionOCRService()
    service.api_key = "synthetic"
    provider = Mock(return_value={"ParsedResults": [{"ParsedText": "Synthetic text from the provider"}]})
    monkeypatch.setattr(service, "_request_ocr_with_fallback", provider)
    return service, provider


def test_text_pdf_is_read_locally_even_when_external_ocr_is_approved(ocr, monkeypatch, tmp_path):
    service, provider = ocr
    monkeypatch.setenv("EGRESS_OCR_CONFIDENTIAL_APPROVED", "true")
    pages = service.extract_pages_from_bytes("report.pdf", _pdf(tmp_path, "A fictional report about a missing bicycle"))
    assert pages == [{"page": 1, "text": "A fictional report about a missing bicycle"}]
    provider.assert_not_called()


@pytest.mark.parametrize("filename", ["asha-patil.png", "asha-patil.pdf"])
def test_scans_reach_external_ocr_only_when_approved(ocr, monkeypatch, tmp_path, filename):
    from services.ocr_vision import DocumentUnreadable

    service, provider = ocr
    content = _pdf(tmp_path, "") if filename.endswith("pdf") else b"\x89PNG\r\n\x1a\nsynthetic"
    with pytest.raises(DocumentUnreadable, match="not approved"):
        service.extract_pages_from_bytes(filename, content)
    monkeypatch.setenv("EGRESS_OCR_CONFIDENTIAL_APPROVED", "true")
    with pytest.raises(DocumentUnreadable, match="not approved"):
        service.extract_pages_from_bytes(filename, content, temporary=True)
    provider.assert_not_called()

    assert service.extract_pages_from_bytes(filename, content)[0]["text"] == "Synthetic text from the provider"
    assert "asha" not in provider.call_args.kwargs["filename"]


@pytest.mark.parametrize(("filename", "content"), [
    ("a.pdf", b"not a pdf"), ("a.pdf", b"%PDF-1.7 truncated"), ("a.png", b"%PDF-1.7"), ("a.exe", b"MZ"),
])
def test_malformed_uploads_are_refused_locally(ocr, filename, content):
    from services.ocr_vision import DocumentUnreadable

    service, provider = ocr
    with pytest.raises(DocumentUnreadable):
        service.extract_pages_from_bytes(filename, content)
    provider.assert_not_called()


def test_ocr_never_uses_the_public_demo_key():
    from services.ocr_vision import VisionOCRService

    with pytest.raises(RuntimeError, match="OCR_SPACE_API_KEY"):
        VisionOCRService()._request_ocr_from_bytes("document.png", b"synthetic")


def test_email_needs_approval_and_always_uses_tls(monkeypatch):
    from services import draft_mailer

    smtp = Mock()
    smtp.__enter__ = Mock(return_value=smtp)
    smtp.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(draft_mailer.smtplib, "SMTP", Mock(return_value=smtp))
    monkeypatch.setenv("SMTP_HOST", "smtp.example.invalid")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "sender@example.invalid")
    monkeypatch.setenv("SMTP_USE_TLS", "false")
    message = ("alice@example.invalid", "Subject", "Title", "Draft", "Disclaimer")

    assert draft_mailer.send_legal_draft_email(*message)[0] is False
    draft_mailer.smtplib.SMTP.assert_not_called()

    monkeypatch.setenv("EGRESS_EMAIL_APPROVED", "true")
    assert draft_mailer.send_legal_draft_email(*message)[0] is True
    smtp.starttls.assert_called_once()

    smtp.starttls.side_effect = OSError("synthetic internal host detail")
    smtp.send_message.reset_mock()
    assert draft_mailer.send_legal_draft_email(*message) == (False, "Email delivery failed.")
    smtp.send_message.assert_not_called()


# --- Prepared approval and sharing safeguards ---------------------------------------


def test_approval_is_bound_to_content_and_recipient_and_used_once():
    from services.approvals import ApprovalError, ApprovalRegistry

    now = [1000.0]
    registry = ApprovalRegistry(ttl_seconds=60, clock=lambda: now[0])
    request = dict(subject="alice", action="email", resource_id="draft-1", recipient="a@example.invalid", content="v1")

    approval = registry.issue(**request)
    registry.consume(approval.approval_id, **request)
    with pytest.raises(ApprovalError):
        registry.consume(approval.approval_id, **request)

    for change in ({"content": "v2"}, {"recipient": "b@example.invalid"}, {"subject": "bob"}, {"resource_id": "draft-2"}):
        approval = registry.issue(**request)
        with pytest.raises(ApprovalError):
            registry.consume(approval.approval_id, **{**request, **change})

    approval = registry.issue(**request)
    now[0] += 61
    with pytest.raises(ApprovalError):
        registry.consume(approval.approval_id, **request)
    with pytest.raises(ApprovalError):
        registry.consume("unknown", **request)


def test_share_snapshot_is_masked_frozen_revocable_and_expiring(vault):
    from services.share_snapshots import MemorySnapshotStore, ShareService, preview

    now = [1000.0]
    store = MemorySnapshotStore()
    shares = ShareService(store, clock=lambda: now[0])
    messages = [{"role": "user", "content": "Name: ASHA", "masked_entities": {"<PERSON_1>": "ASHA"}, "session_id": "s-1"}]
    token = shares.publish("owner-1", *preview("Case of ASHA", messages, vault), ttl_seconds=60)
    messages[0]["content"] = "later private message"

    opened = shares.open(token)
    assert opened["messages"] == [{"role": "user", "content": "Name: <PERSON_1>", "created_at": ""}]
    for secret in ("ASHA", "owner-1", "s-1", "masked_entities"):
        assert secret not in str(opened)
    assert token not in str(store._items)

    assert not shares.revoke("owner-2", token)
    assert shares.open(token)
    now[0] += 61
    assert shares.open(token) is None
    now[0] = 1000.0
    assert shares.revoke("owner-1", token)
    assert shares.open(token) is None


# --- Public corpus ------------------------------------------------------------------


@pytest.fixture
def corpus(tmp_path):
    root = tmp_path / "public"
    (root / "acts").mkdir(parents=True)
    for name in ("BNS.pdf", "unlisted.pdf", "chat.db", ".hidden.pdf", "acts/IT.pdf"):
        (root / name).write_bytes(b"synthetic")
    (tmp_path / "private.pdf").write_bytes(b"synthetic private")
    manifest = tmp_path / "manifest.txt"
    manifest.write_text("# comment\nBNS.pdf\nacts/IT.pdf\nchat.db\n.hidden.pdf\n../private.pdf\nmissing.pdf\n", encoding="utf-8")
    return root, manifest


def test_only_reviewed_public_files_are_listed_or_served(corpus):
    from fastapi import FastAPI
    from services.public_corpus import PublicCorpusFiles, list_public_files
    from starlette.datastructures import Headers

    root, manifest = corpus
    assert [name for name, _ in list_public_files(root, manifest)] == ["acts/IT.pdf", "BNS.pdf"]

    files = PublicCorpusFiles(root, manifest)
    assert files.lookup_path("BNS.pdf")[1] is not None
    assert files.lookup_path(str(Path("acts") / "IT.pdf"))[1] is not None
    for name in ("unlisted.pdf", "chat.db", ".hidden.pdf", "../private.pdf", "acts", ".", "", "bns.pdf", "BNS.pdf::$DATA", "acts/../BNS.pdf"):
        assert files.lookup_path(name) == ("", None), name


def test_missing_corpus_and_manifest_serve_nothing(tmp_path):
    from services.public_corpus import PublicCorpusFiles, list_public_files

    assert list_public_files(tmp_path / "absent", tmp_path / "absent.txt") == []
    assert PublicCorpusFiles(tmp_path / "absent", tmp_path / "absent.txt").lookup_path("BNS.pdf") == ("", None)


def test_sqlite_defaults_outside_the_public_and_source_directories(monkeypatch, tmp_path):
    import sqlite_chat_repo as repo
    from services.public_corpus import PUBLIC_CORPUS

    monkeypatch.setattr(repo, "_LEGACY_DB_PATH", tmp_path / "legacy.db")
    assert repo._default_db_path() == BACKEND / "private_data" / "vidhoor_local.db"
    assert not repo._default_db_path().is_relative_to(PUBLIC_CORPUS)
    (tmp_path / "legacy.db").write_bytes(b"")
    assert repo._default_db_path() == tmp_path / "legacy.db"
    monkeypatch.setenv("VIDHOOR_SQLITE_PATH", str(tmp_path / "configured.db"))
    assert repo._default_db_path() == tmp_path / "configured.db"


# --- Deployment configuration --------------------------------------------------------


def _ignored(path, patterns):
    parts = path.split("/")
    candidates = ["/".join(parts[:count]) for count in range(1, len(parts) + 1)]
    for pattern in patterns:
        pattern = pattern.rstrip("/")
        for candidate in candidates:
            if pattern.startswith("**/"):
                if fnmatch(candidate.rsplit("/", 1)[-1], pattern[3:]):
                    return True
            elif candidate.count("/") == pattern.count("/") and fnmatch(candidate, pattern):
                return True
    return False


def test_image_excludes_credentials_and_private_files():
    lines = (BACKEND / ".dockerignore").read_text(encoding="utf-8").splitlines()
    patterns = [line for line in lines if line and not line.startswith("#")]
    assert not any(line.startswith("!") for line in patterns)
    for path in (
        ".env", ".env.production", "deploy/.env", "vidhoor-0123456789ab.json", "vidhoor-1-firebase-adminsdk-x.json", "service-account.json",
        "wallet/tnsnames.ora", "data/vidhoor_local.db", "data/Case/private.pdf", "private_data/vidhoor_local.db", "stray.db", "stray.db-wal",
        "feedback/feedback.jsonl", "tls/privkey.pem", "services/a.key", "tests/conftest.py", "app.log",
    ):
        assert _ignored(path, patterns), path
    for path in ("main.py", "requirements.txt", "services/egress_policy.py", "public_corpus_manifest.txt", "pii_patterns.py"):
        assert not _ignored(path, patterns), path


def test_container_does_not_run_as_root():
    lines = (BACKEND / "Dockerfile").read_text(encoding="utf-8").splitlines()
    users = [line for line in lines if line.startswith("USER ")]
    assert users == ["USER app"] and lines.index("USER app") < next(i for i, line in enumerate(lines) if line.startswith("CMD"))


def test_deployment_exposes_only_https():
    yaml = pytest.importorskip("yaml")
    services = yaml.safe_load((BACKEND / "deploy/docker-compose.oci.yml").read_text(encoding="utf-8"))["services"]
    assert {name for name, item in services.items() if item.get("ports")} == {"nginx"}
    assert not any("../data" in volume for volume in services["backend"]["volumes"])
    local = yaml.safe_load((BACKEND / "docker-compose.qdrant.yml").read_text(encoding="utf-8"))
    assert all(port.startswith("127.0.0.1:") for port in local["services"]["qdrant"]["ports"])

    nginx = (BACKEND / "deploy/nginx.conf").read_text(encoding="utf-8")
    plain = nginx[nginx.index("listen 80;"):nginx.index("listen 443 ssl;")]
    assert "proxy_pass" not in plain and "return 403;" in plain

    vercel = (BACKEND.parent / "frontend/vercel.json").read_text(encoding="utf-8")
    assert "http://" not in vercel


def test_external_ocr_cannot_drop_a_page(ocr, monkeypatch, tmp_path):
    from services.ocr_vision import DocumentUnreadable

    service, provider = ocr
    monkeypatch.setenv("EGRESS_OCR_CONFIDENTIAL_APPROVED", "true")
    with pytest.raises(DocumentUnreadable, match="every page"):
        service.extract_pages_from_bytes("synthetic.pdf", _pdf(tmp_path, "", ""))
    provider.assert_called_once()


def test_short_devanagari_text_is_not_discarded(ocr, tmp_path):
    service, _ = ocr
    assert not service._looks_like_garbage("प्रथम माहिती अहवाल")
    assert not service._looks_like_garbage("Section 7")
    assert service._looks_like_garbage("%%%%%%% a")
    assert service.extract_pages_from_bytes("synthetic.pdf", _pdf(tmp_path, "Section 7")) == [
        {"page": 1, "text": "Section 7"},
    ]
