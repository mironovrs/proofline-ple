# Proofline

**Which check still holds for the file we are about to send?**

Proofline is an engineering agent for [Physical Engineering’s Last Exam](https://ple-bench.com/competition/guide). A calculation can be right and still disappear when an estimate is copied to a workbook, a drawing is revised, or a specification is issued. Proofline tries to detect the break at the point of delivery.

The [companion study](https://github.com/mironovrs/proofline-ple/tree/paper/revision) contains figures, aggregate tables and reproduction steps. It distinguishes the earlier experiment, the paired evaluation and the fresh export. Plots and grades stay outside the harness build.

## Start with a failure you can reproduce

Run these commands from this folder in a Python 3.12 environment with the pinned requirements. They use synthetic inputs and mocked model calls. The transport test binds loopback. The purchasing example runs with the standard library alone.

```sh
python -m unittest discover -v
python studies/order.py
python studies/transfers.py
python studies/checks.py
```

**What is a more precise measurement worth?** In `studies/order.py` three bids must supply 32 L/s at a shared operating head on a 24 kW circuit. South is cheapest but exceeds the circuit rating by 200 W. West offers two pumps rated 16.4 L/s each. With ±0.8 L/s uncertainty per pump, the low end is 31.2 L/s. Only East clears both checks. A documented bound of ±0.4 brings West exactly to 32 L/s and changes the award by $1,300. That is the most the unresolved choice can cost in this small example. For a real plant, establish the common operating point from the curves and piping first.

`studies/transfers.py` changes two line items while preserving their sum. Try checking the archive, the total and the quantity for each key. Then give both exports the same wrong scale. Even the keyed test now needs a third source. `studies/checks.py` compares analytical bounds and optimizers with independently enumerated or integrated cases.

## How a run works

1. **Read the commission.** The kit supplies one model, a WebSocket task and the available tools. `engineering.py` selects procedures by brief, output schema and available records. A procedure can decline. These are domain adapters developed on the dev set. They encode assumptions about particular formats, and may miss a changed interface.
2. **Build the calculation.** The agent reads project records at run time, constructs candidate designs and evaluates constraints. A model can reconcile a conflict, choose a sensitivity or review a draft. Deterministic calculations supply the numerical schedules. Where practical the agent saves a checked draft before optional review.
3. **Reopen the issue.** Different procedures read back the bytes they wrote, including selected IFC solids, spreadsheet cells, ZIP members, drawing labels and report text. Some replays use a different numerical formulation. Others reuse the solver and can only detect transfer errors. Many checks are partial.
4. **Handle unfamiliar work.** The general loop in `harness.py` can use shell and file tools in the task, MCP where available, a small workbench and an isolated review. It can compare units, reconcile keyed tables, and run a check against named files. It tracks fingerprints over edits and allows up to two return passes. The model still chooses relations and sources. A job may finish with unresolved defects.

| Question | Code to inspect | Remaining risk |
| --- | --- | --- |
| Can a cheaper plan survive the specified cases? | `cables.py`, `support.py`, `periods.py`, `robust.py` | Missing physical effects and finite option sets |
| What if the inputs move together? | `wind.py`, `lattice.py`, `seismic.py`, `survey.py` | Assumed uncertainty ranges, support conditions and survey occlusions |
| Are the geometry and records consistent? | `extrusions.py`, `corridor.py`, `viewgraph.py`, `balance.py` | A shared mistake can survive two checks |
| Was the right record used? | `key_search.py`, `document_status.py`, `source_clips.py`, `evidence.py` | Retrieval, optical recognition and judgment can fail |
| Did another edit invalidate the test? | `staged.py`, `edition.py`, `replacement.py`, `handover.py` | An undeclared dependency can escape observation |
| Can we prove the quoted model's lower bound? | `proof_bound.py`, `enclosure.py`, `shortlist.py` | A tight bound on a mistaken model still misleads |
| Did two views show a single device? | `coincidence.py`, `symbols.py`, `plot_tokens.py`, `pageviews.py` | Different devices can be visually indistinguishable |
| Which pair of control settings gives the lowest annual cost? | `reset_grid.py`, `reset_scan.py`, `lifecycle.py` | Finite grid at fixed hardware and flow, weather coverage and declared numerical reserve |
| Do two columns state the same load? | `column_pair.py`, `deck_sources.py` | Printed units, column alignment and rounding intervals cannot establish legal applicability |
| Does one station identify a single result? | `wall_criteria.py`, `membrane.py` | Equally near elements can differ. The report states the choice and measures the spread |
| Can we issue this revision? | `review_history.py`, `issueproof.py`, `signature_room.py` | Prior closure requires an explicit reopening. The exact packing reserve assumes the declared sizes |
| Can two bad forces cancel? | `virtual_work.py`, `membrane.py`, `wall_balance.py` | Shared load cases, attachment coordinates and material properties |
| Can equal roof areas give different torsion? | `roof_load.py`, `inertia.py`, `section_envelope.py` | A short extrapolation across a stepped edge assumes the actual seat is framed |

This software produces review drafts. A qualified engineer must determine safety and suitability for construction.

**A small allocation example.** Three disciplines supply files of sizes 6, 5 and 2. The middle discipline has four sheets and the others have one each. With two bundles of capacity 10, packing 6 and 7 looks balanced. Five sheets share the second bundle, so each may grow by only 0.6. Packing 8 and 5 allows growth of 1 per sheet on both sides. A signing stage can therefore affect the optimal grouping even when total size and file count stay fixed. `test_signature_room.py` compares the search with complete enumeration on 84 small sets, including infeasible ones.

## What the controller can establish

* **A source.** `search_records` retains short identifiers such as `M-101` and can add more files on a later search without renumbering the current folder's citations. Explicit issue lists can distinguish an active copy from a withdrawn one. Coverage is partial and cached. The model must establish which record controls and reopen anything that changed.
* **A calculation.** `workbench` includes declared network models and robust linear or integer design. For example, a voltage check can follow one radial path from source to load. A steady balanced model omits transients and phase imbalance. For a single span, [beam_box.py](beam_box.py) bounds moment peaks between stations under common load factors. The maximizing load case is checked again by a direct section cut. `reconcile_tables` accepts keyed balances, bounded equations and a shortlist of independent bids. The optional second reading sees a quoted limit and the column definitions. Both readers can agree on the wrong boundary.
* **A file.** On a supported ZIP request the controller can propose a calculation early, emit typed members, reopen the archive and revise one section of the program. It can preserve a previous readable draft if a replacement loses required fields or breaks a registered relation. The program runs in the isolated task workspace. Keep that isolation in any replication.
* **A revision.** With `verify_delivery` supply all outputs, a read-only command that tests the engineering claim, and the decisive source paths. The controller checks identities around the test and checks again at the end when time permits. An edited note can invalidate a fingerprint even when no number moves. A command may still test too little. In simulated project apps a missing acknowledgement calls for a fresh read before another action.

Specialist procedures record which project files they actually read. Before a successful file handover returns, `file_versions.py` compares the observed versions with the saved edition and the source files. A warning keeps the draft provisional when a record has changed or the comparison cannot finish. The check is sequential. It covers neither later revisions nor changes in the simulated applications.

For long jobs, `recall_reading` can look up an exact term in an earlier tool result that has left the conversation. The buffer holds up to 48 observations and 480,000 characters within the current session. It excludes application calls and shell output. The text may have been clipped on first display. Treat it as a lead and check the current source.

## What survives a change?

Consider a constraint with four units of slack. Two uncertain coefficients could consume three units each. A third has no effect. If one full deviation is allowed, one unit of slack remains. How far can that assumption move? The next shock can consume only one third of its allowance. The limiting uncertainty budget is therefore 1⅓, even though three coefficients were declared.

The workbench solves the linear or mixed-integer design with a dual formulation. For each uncertain row, `robust.verify` then sorts the products of the chosen values and the coefficient radii, spends the available margin and identifies the next limiting coefficient. It distinguishes full coverage from a fractional limit. `test_issuance.py` checks the resulting threshold against 120 independently solved linear programs. These bounds apply to the stated linear model and the particular decision vector. They give no probabilities.

The same tests perturb DXF primitives while keeping their type and layer. The reader compares the actual vertices in a common coordinate system. A second set checks differences between absolute temperature and temperature rise, power and energy, mass and force, and columns with the same sum but different identifiers.

The electrical procedure also freezes the intended requirement register before it writes a workbook. On reopening, `recordguard.py` compares entries by requirement ID and compares each cable's description and installation class with the corresponding circuit record. Reordering rows is harmless. A disappeared entry requires a new review. This test catches loss in transfer, but cannot recover an obligation that was absent from the plan in the first place.

On an unfamiliar project the model can request the same kind of comparison through `reconcile_tables`. For example, this plan checks the installation class of each asset against a separately issued source. The controller reads the two selected files again at final review when time and review budget permit.

```json
{
  "mode": "labels",
  "left": {"file": "approved.csv", "by": ["tag"], "labels": ["class"]},
  "right": {"file": "delivery.zip", "member": "schedule.csv", "by": ["id"], "labels": ["installation"]}
}
```

Labels are non-empty text or integers. Identifier strings retain leading zeros. Each key must appear exactly once per table. Quantities use the separate dimension-aware mode.

The general loop can also check an unfamiliar archive layout. A model sometimes returns a member as part of a path, for example `output/set.zip/pumps.csv`. The reader can split that notation into an already expected outer file and the exact printed inner name. It rejects ambiguous destinations and nonliteral members. It reads a known file and compares the member list without extracting the archive or opening a new path supplied by the model. The same check can report missing worksheet names or columns. It cannot certify values merely because their column names survived.

## Run with the official kit

Use [Google's kit](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3) on Linux with Docker, uv, Harbor 0.20.0 with websockets and approved access to the [dataset](https://huggingface.co/datasets/google/physical-engineerings-last-exam). Keep tokens, project records, logs and experimental copies outside this checkout. Use a disposable working copy for new runs. Export updates the working copy.

```sh
uv run python -m kit validate ../proofline
uv run python -m kit check ../proofline --cancel-test
uv run python eval/run.py ../proofline --trials 1
uv run python -m kit artifacts ../proofline
```

The submission requests Gemini 4 Neon with xhigh reasoning. The general controller has a soft cap of 32M reported or estimated tokens and 480 counted calls, and leaves room for finalization. It starts compacting near 122k tokens. No training or external retrieval is needed during a solve. Configure credentials only through the kit. The kit excludes saved artifacts from the running harness.

**Local protocol.** Use a local OpenAI-compatible endpoint for both generation and evaluation. Set the entry's `model_api` to `openai-compatible/<local alias>`, configure the kit's `--model-base-url`, set `JUDGE_MODEL` to the desired local alias and remove `REASONING_EFFORT`. Our local settings in the YAML env map are `PROOF_BUDGET=500000`, `COMPACT_AT_TOKENS=34500`, `MAX_OUTPUT_TOKENS=8192`. Local results depend on the judge, hardware, sampling and model. They cannot establish a hidden-set rank. Restore the target YAML and repeat validation and artifact review before submitting. See [staff guidance](https://www.kaggle.com/competitions/physical-engineerings-last-exam/discussion/771070).

The historical control sets `PROOF_LIBRARY=off`. It keeps the general loop, workbench, file checks, unit comparisons and budget. It removes the specialist routes and the extra contract and reconciliation tools together. The separate nine-task experiment bypasses only the call to `engineering.route` in `harness.py`. The library stays enabled, including the general contract and reconciliation tools. See the [experiment builder](https://github.com/mironovrs/proofline-ple/blob/paper/revision/variants.py) for exact settings.

To vary numerical search alone, leave dispatch enabled and set the following limits. Counts are requested budgets. Screening, early exits and fixed candidates affect actual evaluations.

| Limit | Small | Medium | Bridge | Default | Stress |
| --- | ---: | ---: | ---: | ---: | ---: |
| PLAN_SAMPLES | 4 | 32 | 256 | 3,000 | 12,000 |
| SCHEDULE_SAMPLES | 2 | 64 | 256 | 1,024 | 4,096 |
| MEMBRANE_SAMPLES | 30 | 105 | 190 | 320 | 1,000 |
| DECK_SAMPLES | 3 | 45 | 90 | 180 | 720 |
| SEISMIC_SAMPLES | 90 | 120 | 180 | 240 | 600 |

## Replicate the targeted studies

The submitted export omits four application tasks and a specification task because of the material their exports can include. Missing tasks count as zero. Optional trajectories are excluded. The code creates its own deliverables at runtime. Do not copy the dataset or private application state into a public checkout.

For the historical results use [the earlier controller](https://github.com/mironovrs/proofline-ple/tree/97a8b48b834a41d20297e945f8a525e678eaaca3) and [the matching measurements](https://github.com/mironovrs/proofline-ple/tree/90b5c34eadcd404205d54917525e5e49f2fe98df/paper). New calculations can change the designs.

- `python studies/registry.py ../study-a` creates a **new** study tree from the historical commit in a full local clone. Repeat with fresh paths for `--exact`, `--wide` and both flags. This restores the two cable modules used in the factorial, toggling filename spelling and requirement coverage. Configure each copy before evaluation, commit it locally, and run the cable task afresh. Compare the schedule and narrative bytewise and inspect any changes in drawing and workbook metadata. Never patch graded output.
- `python studies/ducts.py INPUTS OUT.csv` repeats the mutual-heating sensitivity with authorized project records. The perturbation increases neighboring currents only. Each solution is checked at the issued duty as well as against the chosen stress.
- In an isolated study environment also install `pymoo==0.6.2`. Run `python studies/search.py --frame FRAME --site SITE --out RESULTS` with authorized input directories. See [design and estimands](studies/design.md). Do not publish the raw project files or study directories.

## Attribution and license

Based on Google LLC's Apache-2.0 [custom-openai starter](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3/sample_submissions/custom-openai). The controller adapts the upstream model loop and uses its transport. Dependencies are extended for calculation and export. Benchmark reference [Han et al., PLE, 2026](https://arxiv.org/abs/2610.30537).

Code is [Apache-2.0](LICENSE). Original documentation is [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Rights to third-party materials remain with their owners.
