---
name: evenstep-verification
description: Specify and prove Evenstep runtime properties in Rattle and AnTT. Use for requires, ensures, totality, loop invariants, failed compiler proof goals, contract coverage reports, and negative proof tests.
---

# Verify an Evenstep property

Start with the [verification guide](../../../docs/verification.md). Work from
the smallest function whose result establishes the requested property.
Distinguish a local guarantee from a claim about every world step.

## Trace or add a contract

1. State the rule in physical units and raw integers. Test the boundary
   cases on paper first. For example, [`advance_axis`](../../../engine/src/motion.rt)
   truncates velocity divided by 60 toward zero **before** saturated addition.
   Velocity −59 produces zero displacement even when position is positive.
2. Define shared mathematical meaning in [`engine/specs/Lib.antt`](../../../engine/specs/Lib.antt).
   Specify the desired result independently of implementation shortcuts.
   Account for signed bounds, rounding, equality and exceptional paths.
3. Write the contract next to the function in `engine/src/*.rt`. Check
   `requires` at every caller. Use named `ensures` clauses for distinct
   facts on return. Use `#[total]` to also check termination and absence of
   panics under the preconditions.
4. Try the library proof build. For remaining goals, use
   [`engine/proofs/Lib.antt`](../../../engine/proofs/Lib.antt) for lemmas and
   explicit answers, and [`Invariants.antt`](../../../engine/proofs/Invariants.antt)
   for loop reasoning. Check initialization, preservation, exit and progress.

## Diagnose a compiler failure

- Read the first Rattle diagnostic above the Bazel summary. Fix parsing and
  name resolution first. Multiline AnTT text starts on the line **below**
  the opening `{`. See `ensures time` in [`ccd.rt`](../../../engine/src/ccd.rt).
- For an unproved goal, locate the exact function, branch, goal and available
  facts. Try to falsify the claim. For a narrowing cast, establish both
  limits for that value. For a search, try adjacent endpoints and a zero
  first probe. Correct a false claim or implementation before adding tactics.
- For a valid goal, use the current compiler's generated goal name and
  signature from `Rattle.evenstep.crate.needs`. Follow the `known` context
  in the existing answers. See `world-span-returns-clause-ordered` for
  integer reasoning and `zero_tangent` for a lemma shared by two branches.
  Preserve the intended guarantee when refactoring.
- For friction, check the impulse against the **returned** normal loads.
  Carry the accepted impulse and its supporting loads through the search.
  A proof for one projection alone leaves convergence of a stack open.

## Check and report

Run the relevant commands from the repository root.

```sh
docker compose run --rm -T rattle bazel --batch build //evenstep:evenstep
python3 tools/verification.py engine
docker compose run --rm -T rattle python3 -B /tests/check_verification.py
docker compose run --rm -T rattle
```

- The first command checks the library. The second inventories explicit
  contracts. For required coverage, review `REQUIRED` and `REQUIRED_ENSURES`
  in [`tools/verification.py`](../../../tools/verification.py).
- The third builds a clean temporary copy, then checks deliberately wrong
  implementations. When extending [`MUTATIONS`](../../../tests/check_verification.py),
  make one well-typed change with a unique match. Require rejection at the
  intended proof goal. A syntax or dependency failure invalidates the check.
- The last command exercises full replays. Report the exact property, its
  assumptions, the proof build, the inventory and any negative or replay
  tests run. Identify remaining gaps explicitly.
