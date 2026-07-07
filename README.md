# Homework Assignment — Senior Python Engineer

## Background

You're looking at an early version of a **configuration pipeline service**. It manages computation pipelines modeled as directed acyclic graphs (DAGs). Each pipeline consists of **nodes** (processing steps) connected by **edges** (dependencies).

Example: a pricing model pipeline where raw data flows through normalization, feature extraction, and scoring nodes. Each node has a JSON configuration that determines its behavior. The service tracks a **content hash** per node so that downstream systems can detect when a node's output needs recomputation.

A junior engineer built this service. It runs and has some tests, but it has real problems. Your job is to fix it and extend it.

## Tasks

### Task 1 — Fix the existing issues (core)

The test suite contains failing tests. Make them pass. Do not rewrite the service from scratch — understand and fix the actual problems.

### Task 2 — Implement result invalidation (core)

The service has a basic "compute" endpoint that stores a result for a node. However, results become **stale** when the node's configuration changes — or when any upstream node's configuration changes.

Currently, the service has two problems that make result invalidation impossible:

1. **`effective_hash` ignores upstream dependencies** — it's set to `config_hash` (the node's own config hash only). A node's effective hash should represent its complete input signature: its own config hash combined with the effective hashes of all upstream (parent) nodes.
2. **Results don't track staleness** — computed results store an `input_hash` but the results endpoint doesn't compare it against the node's current effective hash to detect staleness.

Implement:

1. **Correct effective hash computation** — a node's effective hash must incorporate its upstream nodes' effective hashes, not just its own config
2. **Propagation on config change** — when a node's config is updated via PATCH, recompute effective hashes for the changed node and all downstream nodes
3. **Staleness detection** — the results endpoint should indicate whether each result is stale (its `input_hash` no longer matches the node's current effective hash)

The skipped tests in `tests/test_propagation.py` and `tests/test_results.py` define the acceptance criteria.

### Task 3 — Improve the codebase (stretch)

If you notice things beyond the failing tests that you'd fix before merging to main, go ahead — but only if time allows. Note what you changed and why in this README. Note what you noticed but didn't fix and why.

## Constraints

- Do not change test file structure or the names of the skipped tests
- Do not remove or skip the currently failing tests — fix them
- You may add new tests
- The service must start cleanly with `docker compose up`
- All application code must be async

## Time expectation

Tasks 1 and 2 are the **core deliverable** — scoped for **2–3 hours**. Task 3 is a stretch goal. **Stop at 4 hours total** regardless of where you are. Use this README to describe what you'd do next and why you stopped where you did.

Commit at natural checkpoints. We'll walk through the git history together in the review.

## Deliverable

Your solution delivered as either:
- A **zip file** sent back to us, or
- A **link to a private GitHub repository**

We'll run `docker compose up` and `pytest` before the review call.

## What we look at

| Area | What we look at |
|---|---|
| Bug identification | Root cause fixed, not symptom patched |
| Layer discipline | Right logic in the right place |
| Graph correctness | Cycle detection, diamond handling, traversal without duplicates |
| Hash propagation | Topological ordering, deterministic hashing, correct dependency inclusion |
| Result invalidation | Staleness detection, correct input_hash tracking, end-to-end invalidation chain |
| Test quality | Scenarios over internals; deterministic; regression coverage |
| Communication | README explains decisions, trade-offs, and what's left |

## Getting started

```bash
docker compose up -d db   # start postgres
docker compose up app     # start the service (http://localhost:8000)

# run tests (requires postgres running)
pip install -e ".[dev]"
pytest
```

## Task 3 — Notes

### Fixed

- **`create_node`: validate before mutating the session.** Limit/config/type
  checks ran *after* `session.add()`, and the limit count autoflushed the
  pending node (off-by-one). Moved all checks ahead of the insert.
- **`add_edge`: same ordering fix** for the `MAX_EDGES_PER_PIPELINE` check.
- **`add_edge`: check both endpoints exist in the pipeline.** Edges to a
  missing or foreign node used to create a dangling row / FK 500 — now a 404.
- **`add_edge`: reject self-loops.** `A -> A` slipped past cycle detection
  (`_get_downstream_nodes` skips its start node), so added a `from == to` guard
  → 409.

New tests for the three edge cases live in `tests/test_edges.py`.

### Noticed, not fixed

Things I'd address before merging to `main`, left out to stay inside the
timebox:

- **Layer discipline: everything is in the router.** Hashing, graph traversal,
  validation, limits and transaction handling all live in the endpoint
  functions. The graph/hash helpers also take a `session` and query mid-
  algorithm, so they can't be unit-tested without Postgres. I'd extract a
  service layer (use-cases + transaction boundary) and a repository layer
  (queries), and make the graph/hash logic pure. Left as-is — it's a larger
  refactor than the task scope and I didn't want to destabilise a green suite.
- **N+1 queries in graph traversal.** `_get_downstream_nodes` runs one query
  per node, and `_compute_effective_hash` runs two per node inside the
  propagation loop — so one PATCH on a deep graph is O(N) round-trips. Correct
  but not scalable; I'd load edges/nodes once and traverse in memory.
- **`print()` instead of logging.** Left from the original code; would move to
  the standard `logging` module.
