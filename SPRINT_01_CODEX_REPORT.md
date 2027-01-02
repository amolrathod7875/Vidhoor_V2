# Vidhoor 2.0 Sprint 1

**Target** 7 January 2027 for a synthetic interview demo. **Baseline** 1ce5dc6 on local main. Implementation and tests used the existing Windows vidhoor Conda environment.

| Stage | Delivered |
| --- | --- |
| A | Verified the committed C1–C4, C6 and C7 remediation from a 53-file source-only Git export. The existing targeted approval covers the same remediation that landed in 1ce5dc6. Claude Code's earlier review covered the preceding baseline. No new independent Claude sign-off was received. [Verification](STAGE_A_VERIFICATION.md) |
| B | Firebase Admin verification is mandatory for credentialed requests, with revocation checking. Missing credentials stay guest only on explicitly guest-enabled routes. Invalid, expired, revoked and wrong-audience tokens return 401. An unavailable or disabled verifier returns sanitized 503. The backend ignores client identity headers and uses only the current verified Firebase email for draft delivery. |
| C | SQLite and Oracle enforce session ownership inside writes. Existing titles survive subsequent turns. Draft and FIR associations commit with the history turn in one transaction when both are requested. A failed write rolls back and returns a sanitized error. Temporary FIR analysis saves neither history nor evidence. |
| D | Chat and FIR distinguish index outages, insufficient evidence and verification failures. The evidence judge rejects malformed output. Critical generation and judging stay on GPT-OSS 120B even after a general task uses the configured fallback. Vehicle names alone no longer trigger theft guidance. Frontend label removal is pending coordination. |

## Offline verification

| Boundary | Result |
| --- | --- |
| A canonical from clean export | 133 passed, 6 deselected, 1 expected failure, exit 0. Zero bytecode artifacts before and after. The expected failure covered the old identity header behavior. |
| B targeted authentication and route suite | 24 passed, exit 0. Covers the route policy inventory, synthetic verifier rejections, guest behavior, verifier outage and scoped draft delivery. |
| B canonical | 154 passed, 6 deselected, exit 0. The former expected failure is a passing regression. |
| C targeted persistence and FIR suite | 11 passed, 3 deselected, exit 0. Covers concurrent SQLite connections, forced rollback, title preservation, cross-user associations, temporary FIR and mocked Oracle rollback. |
| C canonical | 162 passed, 6 deselected, exit 0. |
| D targeted legal, parser, model and route suites | 48 passed, exit 0. Both chat retrieval paths exercise the real evidence-judge parser with synthetic model output. Also covers outage handling, FIR summary preservation and critical model isolation. |
| Final canonical | **182 passed, 6 deselected, exit 0**. Three existing framework deprecation warnings. Includes the collision regression and the updated backend-agnostic test adapter. |

Run the canonical suite from the repository root with python -B -m backend.tests.run_offline. Targeted pytest runs disabled third-party plugin autoload. The source-only export excluded tracked feedback. An initial broader local Git archive included that file by path. The tests did not use it, and the temporary copies were removed.

## Integration handoff for Claude Code

| Boundary | Contract |
| --- | --- |
| Guest and public routes | Chat, prompt enhancement and feedback accept requests without credentials. A supplied invalid bearer token returns 401. Health, corpus and signed share consumption retain separate public policies. Share creation requires authentication. |
| Authenticated routes | FIR upload, evidence, drafts, delivery and all history routes require the Firebase ID token in Authorization. Remove X-User-Email from the frontend requests in Index.tsx and VidhoorSidebar.tsx. Prompt for sign-in before FIR upload. Signed-in requests must surface 401 and allow sign-in or token refresh. A 503 from the verifier means retry. |
| Delivery | Use the current verified email. The optional recipient field may match that address. A missing verified email or different address returns 403. A delivery result can report that sending succeeded and status recording failed if storage became unavailable after the send. |
| Persistence | A new session ID can be claimed by its first authenticated write. Foreign session IDs return 404. A failed atomic save returns 503 and must not appear in the UI as saved. An authenticated temporary FIR response never returns a persisted evidence ID. |
| Legal results | Chat and FIR expose legal_status with grounded, insufficient_evidence, retrieval_unavailable and verification_unavailable. General chat returns null. Show the response text and the supplied citations. Keep source links, section references and supporting text. Remove confidence labels and percentages in ChatArea.tsx, including for older history. Previous score fields remain available for client compatibility. |

## Remaining release gates

- Claude Code file ownership and review are pending. Integrate the frontend header and citation changes after coordination. Run the synthetic end-to-end demo after integration.
- Reconcile the separate privacy worktree where it overlaps backend routing, SQLite path configuration and frontend requests. Public corpus isolation, PII masking and outbound privacy remain release gates for this checkout.
- Verify the transaction contract against an authorized disposable Oracle instance. Review legacy cross-owner rows and orphaned evidence or draft associations before any migration or real-data use.
- Verify an approved Firebase configuration and legal quality on the held-out benchmark before deployment. The code now withholds unsupported answers. The suite measures the withholding behavior and does not measure real-world answer quality. The offline suite uses synthetic tokens and controlled service stubs.

No additional spend, dependencies, live provider or production credential use in tests, commits, pushes or deployments.

[Master plan](plans/Vidhoor_2.0_Final_13_Module_Implementation_Plan.txt) · [Repository audit](VIDHOOR_2_AUDIT.md) · [Independent audit](VIDHOOR_2_INDEPENDENT_AUDIT.md) · [Offline implementation](PHASE_0A_0_REPORT.md) · [Conditional Stage A review](PHASE_0A_0_INDEPENDENT_REVIEW.md) · [Stage A remediation](PHASE_0A_0_REMEDIATION_REPORT.md)
