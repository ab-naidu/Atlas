# Atlas Caliper deployment and risk review

**Decision — the isolated batch image passed synthetic acceptance on one Linux host under WSL.** Real customer workloads still require independent approval and the deployment controls below. The browser workspace is scoped to one trusted operator. The competition harness has different permissions.

## Validation record for 28 December 2026

The [batch acceptance command](../deploy/README.md#verify-a-frozen-batch-image) exercised Docker image `sha256:71a089eeeb5e40d1d60da8b8fd161b8c0935be1a7b676d5e95f04f93fea60550`. The image ran with Python 3.12.16. The local inventory contained 15 Python distributions and 87 system packages. `pip check` passed. This checks dependency consistency only. The package inventory remains outside the repository with the local test records.

| Test area | Observed result |
| --- | --- |
| Isolation | Non-root image user 10001, no effective capabilities, no privilege escalation, read-only root and loopback only. The batch image omitted the PLE harness and workspace server. |
| Input integrity | An independent computation reproduced the fingerprint. The approved example passed. A different project ID, changed plan, extra file, symbolic link or changed source held before evaluation. |
| Decision integrity | A valid fingerprint with an incorrect quantity produced a mismatch of −990 cm. Requested advice without a configured service held. Both outcomes required human review. |
| Recovery | A repeated output path was refused. A fresh review after restoring the original bytes reproduced the evidence. Earlier evidence remained unchanged. |

The 12 cases ran against synthetic inputs. Initial builds exposed a non-root startup failure with private source permissions, followed by inaccessible destination directories. The Dockerfile explicitly sets the file and directory modes. [Reproduce the checks](../scripts/check_batch.py) on the actual deployment host and validate newly built images by ID. Do not assume an identical image ID across builders.

The [bound review](../deploy/README.md#bind-a-batch-job-to-an-approved-snapshot) compares an independently supplied digest before processing a private copy of the project. The JSON file is published last. The caller owns the trusted approval channel, read-only mounts, unique output directory and decision to promote completed evidence. Existing unbound reviews are still available for demonstrations. A production supervisor must require the approved digest. The tool cannot authenticate an approver, sign a release or independently establish the correctness of a plan.

## Scope and trust boundaries

### Engineering workspace

`python Atlas.py` starts a local review interface for a single trusted operator. Treat its random loopback URL as a session secret. Anyone with local access and that URL can access the same history. Keep it off shared servers, tunnels and reverse proxies. The six workspace roles can inspect bounded files and propose CSV changes. They have no competition shell, app credentials or authority to release a design.

Use synthetic data during onboarding. The document worker has a separate process, a reduced environment and a timeout. Native readers still run with the operator's OS permissions. Before accepting untrusted documents, isolate workers with filesystem, resource and network restrictions. Validate and scan inputs in a quarantine service. Before hosting customers, require authenticated tenant isolation, encrypted per-tenant storage, enforced expiration with backup deletion, protected audit events and a signed release step. Test restore, incident response and access revocation with the customer. SQLite history is a convenience cache.

Assisted mode sends the brief and selected file evidence to an operator-selected gateway with each user's explicit consent. Require approved destinations and retention terms, provider-enforced spending limits, monitoring and a redaction policy before enabling it. Local prices estimate cost. A model can add a hold, never clear one. Document and model content remain untrusted. See the [operator guide](../deploy/workspace/README.md) for retained fields and the specific configuration. The competition harness and batch review image keep their existing trust boundaries.

The optional `web` command is a local synthetic walkthrough. It accepts three numbers and uses the same deterministic calculation on temporary CSVs. It has no customer file import or account system. Keep it on loopback and outside the production image. Closing a tab does not stop the process. End it in the terminal and manage downloads and browser history under local policy. The controls below apply to the batch review job.

The customer runs a batch check of a single project revision. For example, a civil engineer can reconcile survey lengths in metres against an issued quantity in centimetres using an approved conversion and tolerance. The engineer owns the plan, its assumptions, source columns, units and tolerances. A second qualified reviewer checks source revisions, recalculates quantities independently and records the final disposition in the customer's existing system. Atlas cannot authorize construction, certify a design or issue a package.

| Boundary | What the repository implements | What the operator must provide |
| --- | --- | --- |
| Intake | [Verifier](../deploy/verify.py) reads a separate plan up to 64 KiB with 1–24 table specifications and 1–12 calculations. It limits referenced project files to 48, each at most 16 MiB. | Authenticate the requester, check project access, scan files in quarantine, reject links and special files, and stage an immutable snapshot. Bind its version and expected file manifest to a separately approved and signed plan. Verify signatures and hashes before execution. |
| Local checks | [Table checks](../engineering_tools.py) and [reconciliation](../reconciliation.py) validate declared structures, restrict arithmetic and compare dimensioned values. The [container](../deploy/Dockerfile) sets a non-root user. The CLI exposes no listener, command tool or benchmark agent. | Enforce read-only inputs, process isolation, a deadline, disk and memory quotas and denied network access. The CLI does not authenticate plan authors or enforce immutability. |
| Optional advice | [Advisor](../deploy/advisor.py) selects two to four locally worded review steps. Only status, table count and ordered calculation verdicts enter the model prompt as project data. The model also receives fixed instructions and configuration such as its model ID. | Approve the gateway, provider, region, retention, data use and budget. The verdicts themselves may be sensitive. HTTPS URL validation alone cannot restrict where the administrator sends them. |
| Evidence | The [review CLI](../deploy/__main__.py) creates a new output directory with JSON and HTML. Reports can contain paths, input fingerprints, expected and observed numbers, units and tolerances. Standard output gives a short summary on a completed run. | Encrypt reports, restrict access by project, set a retention period with the data owner, log access and verify deletion including backups. Keep reports out of general logs. Hashes identify bytes. Authenticity requires an independently trusted manifest. |

**Limits that matter in review.** Two consistent files can share a wrong assumption. A complete-looking table can omit an important record. Complex spreadsheet formulas can rely on stale caches beyond the simple arithmetic cross-check. Recalculate workbooks in a controlled environment with external connections and macros disabled, then freeze that revision. Check critical results against independent source records. Escalate unresolved provenance, coverage, tolerance or recalculation concerns to the responsible engineer, even for a `checked` report.

The competition harness and its tools, task files, judge, credentials and unrestricted model actions stay outside this deployment. The customer CLI runs the deterministic checks directly. Default local review needs **no API keys**. Never mount a competition environment file, Hugging Face token, Kaggle token or personal provider credentials in a customer job. See the [operator guide](../deploy/README.md) for the CLI.

## Customer-local pilot

1. **Release engineer** builds the digest-pinned base and hash-locked dependencies in isolated CI, records the source revision, produces a software bill of materials, scans it, signs the resulting image and stores its immutable digest. Verify the signature on the customer's host. Keep the last accepted digest and matching plan versions available.
2. **Project administrator** stages one approved snapshot and a separate read-only policy directory. Use job-specific, encrypted storage and a new private output location outside both. Restrict the worker to these mounts and bounded temporary storage. Never mount a container engine socket, home directory or unrelated project.
3. **Operator** runs one non-root job with a read-only root filesystem, all capabilities dropped, privilege escalation disabled, no network, and CPU, memory, process, disk and wall-clock limits. Set limits from measurements on the largest approved fixtures. An external supervisor must kill overdue jobs and record the outcome. Use a fresh worker per attempt.
4. **Supervisor** accepts a report for normal human review only on exit 0, a complete matching JSON and HTML pair, `checked`, all planned calculations present and passing, `human_review_required` true, and expected plan and input digests. Validate JSON against a versioned schema and reconcile the manifest outside the worker. Treat exit 1, exit 2, any other failure, missing output, stale evidence, timeout or inconsistent fields as a hold. A failed job may leave partial files. Publish only validated artifacts to the review queue.
5. **Independent reviewer** records a signed decision, scope, exceptions and evidence references. A hold requires investigation and a new run against an approved revision. Preserve the earlier evidence. Remove ephemeral storage after secure archival.

**Optional connected pilot.** Require separate approval before enabling both `--advise` and `ATLAS_ADVISOR_ENABLED=1`. An administrator sets `ATLAS_MODEL_BASE_URL` to an approved HTTPS endpoint ending in `/v1`, sets `ATLAS_MODEL_NAME` and injects a short-lived, model-scoped `ATLAS_MODEL_KEY` from a secret manager. Allow only that gateway, which should validate the request schema, disable body logging and enforce tenant quotas. The current process can read project files and the advisor key together. For sensitive deployments keep advice off until a separate process with no file access accepts only validated summaries. If requested advice fails, the CLI places the package on hold. Preserve that run and obtain approval for any new offline run.

## OWASP review

The following controls apply the [OWASP Top 10 for LLM Applications, 2025 edition](https://genai.owasp.org/llm-top-10/). Evidence in the middle column is limited to the repository. The final column defines additional work and tests before enabling the relevant feature.

| Risk | Present control or exposure | Owner and acceptance check |
| --- | --- | --- |
| LLM01 Prompt Injection | The advisor rebuilds the diagnostic payload from validated counts and enumerated outcomes. It ignores file text and arbitrary fields. | Security inserts synthetic instructions into filenames, cells and diagnostic extras. Inspect a mock request and confirm none cross the boundary or change the verdict. |
| LLM02 Sensitive Information Disclosure | Local reports contain sensitive data. The advisor excludes filenames, values and hashes from the prompt. | Privacy verifies tenant isolation, log redaction, retention and provider terms. Place unique markers in input and secrets, then check logs and request bodies for leaks. |
| LLM03 Supply Chain | The image pins its base digest and requires wheel hashes. The external model can change independently. | Release engineering verifies image signatures, dependency inventory, patch status and gateway model version. Block unapproved images and model substitutions. Repeat acceptance tests on changes. |
| LLM04 Data and Model Poisoning | Caliper performs no model training. Input fingerprints support comparison. A replaced plan or corrupted source can still produce a pass. | Engineering verifies signed provenance and independent reference values. Change one revision or tolerance after approval and require the supervisor to reject it before execution. |
| LLM05 Improper Output Handling | The advisor rejects tool requests, unknown step IDs and inconsistent issue selections. HTML escapes report fields and sets a restrictive content security policy. | QA tests malformed, oversized and instruction-bearing replies plus HTML-like filenames. Require no active content, raw reply display or downstream execution. |
| LLM06 Excessive Agency | The model only prioritizes checklist items. It has no tools, publication route or approval authority. | Platform denies write access to inputs, general egress and release credentials. Test these restrictions under the actual worker identity and verify that sign-off cannot be bypassed. |
| LLM07 System Prompt Leakage | Fixed instructions include no credential or authorization rule relied upon for enforcement. Requests carry the key in the authorization header. | Security reviews prompts and gateway traces. Verify authorization independently of instructions and redact headers, environment dumps and crash reports. |
| LLM08 Vector and Embedding Weaknesses | No embedding store, retrieval pipeline or shared memory is present. | Architecture records this exclusion. Require a new review, source deletion tests and cross-tenant retrieval denial tests before adding an index. |
| LLM09 Misinformation | Deterministic calculations supply the evidence. Advice selects fixed text and can still direct attention away from a material issue. | Engineering compares with independently labeled cases, including stale spreadsheets and incorrect assumptions. Require the full manual checklist regardless of suggested priorities. |
| LLM10 Unbounded Consumption | Input and expression limits, one advisory request, HTTP timeouts, a 16 KiB response limit and a 192-token request cap reduce exposure. | Operations enforces job deadlines, aggregate storage and concurrency limits, gateway rate and spend ceilings. Exercise large valid fixtures, resource exhaustion and unavailable providers under isolation. |

## NIST operating responsibilities

These selected outcomes map the [AI RMF 1.0 Core](https://airc.nist.gov/airmf-resources/airmf/5-sec-core/) and [Generative AI Profile, NIST AI 600-1](https://doi.org/10.6028/NIST.AI.600-1) to evidence the operator should collect. Profile actions concern the optional model. Assign named owners before a pilot.

| AI RMF outcomes | GenAI Profile actions | Accountable owner and evidence |
| --- | --- | --- |
| GOVERN 1.5, 1.6, 2.1, 3.2, 6.1 | GV-1.5-001, GV-1.6-001 | Risk lead maintains an inventory of versions, model suppliers, data flows, oversight roles and accepted risks. Review quarterly and on changes or incidents. |
| MAP 1.1, 2.2, 5.1 | MP-5.1-003, MP-5.1-005 | Engineering lead documents intended users, affected parties, advisory disclosure, excluded decisions, plausible harms, severity, likelihood and failure scenarios for each plan. |
| MEASURE 2.1, 2.3, 2.5, 2.7, 2.10 | MS-2.7-001, MS-2.7-007 | Independent QA records test provenance, expected outcomes, deployment conditions, errors by file type, malicious-input simulations and privacy test evidence. |
| MANAGE 4.1 | MG-3.2-008, MG-4.1-002 | Service owner records human dispositions, feedback, monitoring effectiveness, incidents and rollback drills. Withdraw the model or plan when residual risk exceeds approval. |

Use the [NIST Cybersecurity Framework 2.0](https://www.nist.gov/publications/nist-cybersecurity-framework-csf-20) for the supporting platform. Each function needs an operational record.

| Function and category | Record to retain |
| --- | --- |
| Govern · GV.RR | Named service, risk, privacy, engineering and incident owners with authority to stop processing. |
| Identify · ID.AM | Inventory of hosts, workloads, gateways, keys, data stores, image versions and approved plans. |
| Protect · PR.PS | Signed release manifest, verified hardening settings, patch history and access review. |
| Detect · DE.CM | Alert routing, egress-denial evidence, job reconciliation and monitoring test results. |
| Respond · RS.MI | Incident timeline, containment decisions, affected revisions, key revocation and corrective actions. |
| Recover · RC.RP | Tested restore procedure, approved rollback digest, rerun reconciliation and recovery sign-off. |

## Release gates and observability

These are **proposed acceptance criteria**. The repository includes [verifier tests](../tests/test_deployment.py), [mock advisor tests](../tests/test_advisor.py) and [calculation tests](../tests/test_reconciliation.py). A passing unit test suite alone supplies no evidence of host isolation, real provider behavior or customer accuracy.

1. **Before a pilot**, QA freezes an independently labeled test set covering each supported plan, file type, conversion, tolerance boundary, missing input, stale cache and malformed document. Require every known critical discrepancy in scope to produce a hold and every approved clean fixture to produce its expected result. Include examples of out-of-scope defects for reviewer training. Record counts, failures and uncertainty by category.
2. **Before customer data**, security verifies denial of unauthorized reads, writes and egress, key rotation, kill-on-timeout, report isolation, retention and recovery on the target host. Require zero observed data leaks, unsigned artifacts accepted or unreviewed releases. Block unresolved critical findings. Rehearse rollback and record time to recovery.
3. **Before enabling advice**, repeat with a mock gateway and then an authorized synthetic canary against the pinned provider. Verify payload minimization, cost ceilings, invalid-response holds and identical calculation evidence with advice on and off. Disable advice if any check fails.
4. **Before wider rollout**, run in parallel with the existing manual process for one approved project. Review every discrepancy and every passing package. Expand only after the risk owner and independent engineer sign the recorded results against pre-agreed sample sizes and latency, cost and error thresholds. Repeat after material plan, parser, image or model changes.

The operator must add monitoring. Record an opaque run ID, timestamps, approved release and plan IDs, exit class, verdict counts, advisor state, elapsed time, peak resources and gateway usage. Keep reviewer identity and report digests in a restricted audit store. Exclude project paths, filenames, quantities, raw prompts, responses and credentials from shared telemetry.

Reconcile scheduled jobs against terminal records daily. Track holds per completed run, missing reports per attempted run, advisor failures per requested call, p95 duration and total spend. Track false passes per independently confirmed defective package and false holds per confirmed clean package, with denominators and unreviewed counts. A zero denominator means no estimate. Alert immediately on a confirmed critical false pass, missing approval, signature failure, unexpected egress, tenant boundary violation or credential exposure. Pause the affected route pending investigation.

## Incident response and rollback

1. **Contain.** The incident lead stops new jobs for the affected scope, isolates workers, blocks gateway traffic and revokes exposed credentials. Mark affected reports and decisions for review. Escalate any package already issued to the responsible engineer.
2. **Preserve and assess.** Retain access-controlled snapshots, plan versions, evidence hashes, gateway audit metadata and timestamps. Identify affected tenants, jobs and recipients since the last known good run. Privacy and legal owners assess notification duties under applicable contracts and law.
3. **Recover.** Restore the last approved signed image and compatible plan for the correct source revision. Keep advice disabled. If no trusted combination exists, continue manual review. Run clean, discrepant and isolation canaries, then reprocess affected snapshots into fresh output directories. Compare results and require independent reapproval.
4. **Resume.** Security and engineering sign the recovery record. The service owner reopens one project first, monitors it and records corrective actions, owners and due dates. Add the failure case to regression tests. Re-enable advice only through its separate gate.

## Future managed Kubernetes option

This is a design for a later service. It requires an authenticated intake service, authorization, scheduler, isolated storage, admission policies, external monitoring and a review system. None is supplied by the batch CLI.

- Issue one [Kubernetes Job](https://kubernetes.io/docs/concepts/workloads/controllers/job/) per authorized snapshot. Deduplicate requests using tenant, snapshot, plan and image versions. Use `restartPolicy: Never`, `backoffLimit: 0`, `activeDeadlineSeconds` and resource requests and limits including ephemeral storage. Publish at most one accepted result per request. Preserve evidence before job cleanup.
- Enforce [Restricted Pod Security](https://kubernetes.io/docs/concepts/security/pod-security-standards/), signed images by digest, non-root UID, read-only root, bounded temporary storage, `RuntimeDefault` seccomp, dropped capabilities and no privilege escalation. Use separate tenant storage and keys, no host mounts, and [disable automatic service account token mounting](https://kubernetes.io/docs/concepts/security/service-accounts/) for workers.
- Apply [default-deny network policies](https://kubernetes.io/docs/concepts/services-networking/network-policies/) for ingress and egress using a network plugin that enforces them. Test denial from an actual worker. Stage read-only inputs and a unique output volume outside the worker. A separately authorized collector validates reports before archiving them. Enforce project authorization again on every report read.
- Keep verification offline. A future separate advisor job would receive only validated diagnostics, with gateway-only egress and a dedicated identity. Exercise tenant isolation, node loss, duplicate execution, interrupted output, gateway failure and rollback in staging before any managed rollout.
