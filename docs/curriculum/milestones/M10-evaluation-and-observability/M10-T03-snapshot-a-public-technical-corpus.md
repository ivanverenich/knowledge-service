---
id: M10-T03
title: "Snapshot a public technical corpus"
milestone: M10
track: critical
depends_on: ["M10-T02"]
estimate: 90m
topics: ["evaluation","opentelemetry","load-testing"]
deliverables: ["public corpus manifest","license inventory"]
status: completed
---

# M10-T03 — Snapshot a public technical corpus

## Outcome

Select English/Ukrainian software documentation with clear licenses, store a reproducible acquisition manifest, and avoid copying prohibited material.

## Why

Quality, security, latency, and cost become engineering constraints only when reproducible runs and telemetry make regressions visible. Complete one observable capability and preserve a clean interface for later adapters.

## Read

- [Task execution guide](../../TASK-GUIDE.md)
- [Architecture](../../../architecture.md)
- [Security model](../../../security.md)
- [Evaluation strategy](../../../evaluation.md)
- [Operations model](../../../operations.md)
- [Primary-source research](../../../research/primary-sources.md)

## Implement

1. Inspect prerequisite evidence and state the invariant, expected failure, and owner of retries/authorization before editing.
2. Select English/Ukrainian software documentation with clear licenses, store a reproducible acquisition manifest, and avoid copying prohibited material.
3. Test the module interface with success, boundary, and typed failure or denial cases; use real infrastructure when its semantics are under test.
4. Capture reproducible evidence, cost/latency metadata where relevant, and update only affected documentation.

## Verify and accept

- A checksum-based fetch/import process reconstructs the approved snapshot and license inventory.
- Run the narrow check, then formatting, lint, types, deterministic tests, and the relevant integration/contract/evaluation slice.
- Confirm artifacts are versioned and redacted, external calls are bounded, and replay or cancellation behavior is explicit.
- Explain what would falsify the chosen design.

## Failure modes and progressive hints

1. Reproduce with the smallest fixture and one request/job before increasing concurrency.
2. Identify which system owns durable truth; Redis messages and provider responses are not business state.
3. Inspect captured protocol/SQL/trace evidence at the seam, then repair the invariant rather than adding an outer retry.

## Reflection

- Which failure can occur after the caller believes this work succeeded?
- How does the design behave under replay, cancellation, or authorization change?
- Which metric or contract test protects future refactoring?

## Agent workflow

**Implementation prompt:** Inspect M10-T03, its dependencies, and current evidence. Propose a bounded plan for: “Select English/Ukrainian software documentation with clear licenses, store a reproducible acquisition manifest, and avoid copying prohibited material.” Wait for approval, then make only task-scoped changes and report exact checks and external spend.

**Review prompt:** Review M10-T03 for contract drift, authorization, idempotency, async cleanup, observability, test determinism, and hidden paid/network dependency. Lead with reproducible findings.

## Git checkpoint

Commit only with complete evidence, using intent: `m10-t03: snapshot a public technical corpus`.
