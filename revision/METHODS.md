# Reproducing the study

The [results](RESULTS.md) describe conditional observations on the development set. The eight families of new commissions are separate synthetic exercises. The physical counterexample tests one precise implication. Each has a different denominator. No hidden results or sponsored-model outputs enter these tables.

## Start with the tables

Run from the root of a full checkout of the `paper` branch with Python 3.12. [recount.py](recount.py) uses the standard library. It reconstructs the grade table with decimal arithmetic, checks matching cases and token subtotals, and checks intervention counts, paired timings and the seven-node calculation. The checker reads the three [earlier tables](earlier) to keep the historical denominators visible.

```sh
python revision/recount.py --report revision/RESULTS.md
python revision/recount.py --only grades --artifacts "$MAIN/artifacts"
python revision/recount.py --only grades files costs
python revision/recount.py --only loads transfer energy edits sections factors
python revision/recount.py --only prices checkpoints receipts
python -I -S revision/embed_figure.py
python -m unittest discover -s revision -p 'test_*.py'
```

For the figures, install [the plotting dependencies](figures-requirements.txt) in a separate environment. [charts.py](charts.py) checks the source tables before drawing the corresponding figures. [book.py](book.py) adds vector graphics, page destinations, bookmarks and data URLs. It reopens the finished PDF and compares each destination with the plan. Use the first paper commit with the new tables for `SOURCE` and the separate competition commit for `RELEASE`. A paper commit identifies the research supplement. Kaggle evaluates the submitted main commit.

```sh
python revision/charts.py
python revision/charts.py --figures paired mechanics
python revision/cover.py
python revision/book.py "$SOURCE" "$RELEASE" --proof revision/previews
```

For the optional artifact check, point `MAIN` to a separate checkout at the exact submitted revision. Preserve Git line endings. The command compares every delivery, receipt and first grade with the local kit manifest. It also checks the SHA-256 reference in each final message.

Rebuilding a figure uses the supplied observations. New trials require the dependencies and inputs below. Exact model responses, choices at numerical ties, elapsed times and judge grades may differ.

The article cover plots the first synthetic roof in Figure H. Both colour and height encode the horizontal displacement under the first loading, in thousandths of a foot. Each of the 36 elements uses its own bilinear shape functions on the four corner readings in [field.csv](tables/field.csv). The seven marked positions coincide with [the edge experiment](tables/work_example.csv). The vertical scale shows a displacement component on a graph. The drawing does not predict out-of-plane deformation.

## What was paired

- **Development.** Each row of [paired_dev.csv](tables/paired_dev.csv) matches one task and actor across two revisions. M is [Ministral 3 8B Instruct 2512](https://huggingface.co/unsloth/Ministral-3-8B-Instruct-2512-GGUF). Q is [Qwen3.5 9B](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF). The earlier full and general observations come from [the earlier study](https://github.com/mironovrs/proofline-ple/tree/90b5c34eadcd404205d54917525e5e49f2fe98df/paper). The comparison with the earlier full method measures the effect of a group of changes plus run variability. It cannot attribute a score change to an individual tool. These problems informed development.
- **Scoring.** M is the primary common judge. During generation each model judged its own work where judgment was required. The other model judged the same files on replay. Twelve tasks have automatic checks only, three combine checks with judgment and fourteen use a rubric. We reuse an automatic grade in both columns. This yields 29 observations per condition. A second reading of one output does not create a second generation.
- **Judge sensitivity.** For each task subtract the earlier score from the new score with the same judge on both versions. The mean of the smaller of these two differences at each task is attainable by choosing that judge there. No assignment can go lower. The larger differences give the other endpoint. [comparison.py](comparison.py) also checks the effect of dropping each task in turn. These descriptive ranges condition on the observations. They cannot bound the grade from another run.
- **Public release.** Generate a separate M export on the fixed 24-task mask. Four application tasks could expose saved state. Another project required substantial source templates. We exclude entire deliveries for those five and count them as zero in the reported 29-task export means. A second M reading and a Q reading of the same files give the other columns in [public_issue.csv](tables/public_issue.csv). Keep the first grade, even if a replay is higher.
- **Visible delivery.** [read_outputs.py](read_outputs.py) reads ordinary files written by the actor. It skips hidden directories and application state, checks the requested container or format, and compares sorted relative paths, lengths and file digests across actors. A matching set says nothing about the final message. A readable document can contain wrong engineering. The 0.50 split in the failure chart is a descriptive choice.

## Local generation and replay

Use Linux with Docker, uv, Harbor 0.20.0 with WebSocket support, the [evaluation kit](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3) and your own authorized copy of the [development data](https://huggingface.co/datasets/google/physical-engineerings-last-exam/tree/a10b6d1b56534e2b029615b9df903e13d0a20ad7). Follow Google's terms. Keep task directories, local model credentials and raw outputs outside both clones. The paper does not distribute the tasks or provide dataset access. We trained no models.

Use a separate full clone of `main` at `MAIN`. [trees.csv](tables/trees.csv) records the source commit and exact local Git tree for each condition. [variants.py](variants.py) checks out the corresponding generation revision without artifacts, applies the study settings and requires an exact tree match before use. Each destination must be new.

```sh
P="$PWD/revision"
python "$P/variants.py" build "$MAIN" ../new-m M default
python "$P/variants.py" build "$MAIN" ../new-q Q default
python "$P/variants.py" build "$MAIN" ../control-m M earlier
python "$P/variants.py" build "$MAIN" ../test-m M isolated
python "$P/variants.py" build "$MAIN" ../bridge-m M bridge
IDS=$(python "$P/variants.py" ids all)
JUDGED=$(python "$P/variants.py" ids judged)
```

Use the [recorded inference settings and template adjustment](https://github.com/mironovrs/proofline-ple/blob/90b5c34eadcd404205d54917525e5e49f2fe98df/paper/METHODS.md#inference-settings). Both models used Q4_K_M weights, a single local llama.cpp slot, a 147,456-token context and an RTX 5080. M needed an adjustment to the role-alternation check in its chat template. The compact trigger was 34,500 tokens, the output limit 8,192 and the soft controller budget 500,000 per task. The last call can cross that budget. For Stage 2 the agent uses the sponsored model and limits in the submitted YAML. The [organizer's reply](https://www.kaggle.com/competitions/physical-engineerings-last-exam/discussion/773965#3579842) covers the model switch.

Run the following from the kit. Use a private local endpoint visible to the kit and provide its own authentication via environment variables. Point `M_ENTRY` to the first study checkout. Restart with the other local model for the replay. For the Q generation exchange M and Q throughout. Retain the kit's ordinary reports. Do not select files by grade.

```sh
export JUDGE_MODEL=ministral-8b
uv run python -m kit validate "$M_ENTRY"
uv run python -m kit check "$M_ENTRY" --model-base-url "$ENDPOINT" --cancel-test
uv run python eval/run.py "$M_ENTRY" --tasks-dir "$TASKS" --tasks "$IDS" \
  --model-base-url "$ENDPOINT" --trials 1 --attempts 1 --out "$OUT/m"

export JUDGE_MODEL=qwen35-9b
uv run python eval/run.py --artifacts "$M_ENTRY" --tasks-dir "$TASKS" --tasks "$JUDGED" \
  --model-base-url "$ENDPOINT" --trials 1 --out "$OUT/mq"
```

Use `ids public` for the separate generation and same-model replay of 24. Use `ids public-judged` for the other replay of 13. For `ids archives` run the nine automatic archive tasks on M with `earlier` and `isolated`. Those two conditions disable the single domain dispatch call in the earlier and revised controllers respectively. Both retain access to general contract tools. The historical general condition also removed those tools. It answers a different question.

### From kit reports to tables

Two M runs span a pause. The earlier archive control had one completed case and eight remaining. The revised 29-task run had 23 completed cases and six remaining. An earlier interrupted start had no measured tasks. I kept the completed cases and ran only the remaining tasks in fresh directories using the same respective source trees. For the second run, the official `kit artifacts <entry> --from <run>` command recovered the saved outputs and combined the two parts in a separate checkout for replay. This study checkout is distinct from the 24-task publication.

The commands below show uninterrupted replication. To audit a split run, give the corresponding option both paths in order, e.g. `--m m1/results.json m2/results.json` for the scores and `--m m1 m2` for the file checks. The readers allow an empty `not run` row only if a later report supplies its one measurement. No completed trial was replaced.

The M judge initially returned an invalid response for the spillway review. The Q judge also returned an incomplete response on the mesh-resolution task during the release replay. In each case the kit automatically graded the captured delivery again and recorded its first completed measurement. The score reader accepts that specific recovery status when the task was measured successfully and the recorded reward matches the grade. These retries affect evaluation time. They add no new agent trial or agent tokens.

[archive_screen.py](archive_screen.py) reads the nine ZIP deliveries in each condition. It uses the official task capture when the interrupted batch has no final export. An open archive needs a single expected filename, a coherent ZIP directory, mandatory members or member groups and basic evidence of readable content. This screen can miss an incorrect path, an incomplete schedule or a bad physical model. The score always comes from the kit. [archive_screen.csv](tables/archive_screen.csv) records the 18 checks on two versions of the Ministral controller.

Here `OUT` is a private folder with each trial in a separate subdirectory. `T` is an empty local analysis directory. Pass individual `results.json` files to [kit_delta.py](kit_delta.py). If a cohort was split across runs, list the disjoint reports after the same flag. Missing, duplicate, incorrectly judged or unmeasured observations stop the computation. [read_outputs.py](read_outputs.py) takes the run directories. The statement directory is used only for expected document names.

```sh
R="$P/earlier/runs.csv"
python "$P/kit_delta.py" "$R" "$T" \
  --m "$OUT/m/results.json" --mq "$OUT/mq/results.json" \
  --q "$OUT/q/results.json" --qm "$OUT/qm/results.json"
python "$P/kit_delta.py" "$R" "$T" \
  --earlier-m "$OUT/control-m/results.json" \
  --candidate-m "$OUT/test-m/results.json"
python "$P/kit_delta.py" "$R" "$T" --submission "$OUT/public/results.json" \
  --same "$OUT/public-m/results.json" --other "$OUT/public-q/results.json"
python "$P/read_outputs.py" --tasks "$TASKS" --m "$OUT/m" --q "$OUT/q" --out "$T/output_files.csv"
python "$P/archive_screen.py" "$T/archive_screen.csv" \
  --earlier-m "$OUT/control-m" \
  --candidate-m "$OUT/test-m"
python "$P/comparison.py" "$P/earlier" "$T" --release --archives --write "$T/RESULTS.md"
```

### How can the same mean hide different readings?

Use the 13 rows in [public_issue.csv](tables/public_issue.csv) with `shared = 1` and `grading` different from `checks`. For each row subtract `initial` from `replay_M`. The two columns refer to the same files and local judge. Six grades rose, four fell and three stayed fixed. The mean signed difference was +0.00151. The mean absolute difference was 0.14150. Taking one minus the magnitude of the first quantity divided by the second shows that **98.9% of the movement cancelled** in the sum. The 11 automatic grades were unchanged. Adding these and five fixed zeros reduces the change in the full mean to +0.00068.

On the [earlier export](earlier/release.csv) the corresponding columns are `submitted_files` and `submitted_replay`. Nine of those 13 grades rose on replay and one fell. This time the difference between exports went from +0.06890 on first reading to −0.00214 on replay. The order of readings was not randomized. These are sensitivity checks on two saved exports, with no inference about future graders.

### Do two reports say the same thing?

[reissue.py](reissue.py) asks a narrower question about ten shareable rubric tasks. It compares binary files, then checks every named uncompressed member of the outer Office or ZIP container, including the document properties and any comment files. It compares the final messages first literally and then with a single matching SHA-256 reference replaced by a fixed marker. This last flag requires that each message contain its own file's verified digest exactly once. An empty comparison or an unverified claim does not count. The check omits hidden application state. Byte differences alone do not establish which engineering decisions changed.

The three blocks in [reissue.csv](tables/reissue.csv) compare two actors under the current controller, the development M generation with the separate M release generation, and the previous public release with the new one. The final block also changes the controller. All three are descriptive. A matched file can still fail a requirement.

~~~sh
python "$P/reissue.py" --roster "$P/earlier/release.csv" \
  --study_M "$OUT/m/artifacts" --study_Q "$OUT/q/artifacts" \
  --release_M "$MAIN/artifacts" --earlier_M "$EARLY/artifacts" --out "$T/reissue.csv"
~~~

On three of the ten tasks, all named document members matched between M and Q and between study M and release M. The messages differed only by their verified digests. I examined the actor gap with those three matches grouped separately in [Results](RESULTS.md). This comparison was motivated by a large difference on the compaction task. All three remain in the main analysis. The separate release replay compares completely fixed files, including their wrappers and original final messages.

### Cost of extra search

Vary five numerical search limits on the M actor. Use `ids caps` for the four additional sets. The default comes from the full run. Each row of [cost_caps.csv](tables/cost_caps.csv) records the variable and limit. They measure different operations, so adding the limits would have no physical meaning. The standardized 29-task mean holds the other 24 tasks fixed. This is a substitution estimate. Only five tasks are rerun per level. One trial per cell allows run noise. The peak observed value is a comparison point, with no claim of optimality.

Input tokens include cache hits. Output is separate. Agent seconds are summed from the kit. Judge tokens and replay time are excluded. [cost_trial.py](cost_trial.py) checks the cache partition and reuses the default trial exactly once. The figures show local usage. Hosted inference charges would require the sponsored endpoint's actual token counts and prices.

```sh
python "$P/cost_trial.py" "$R" "$T/paired_dev.csv" "$T" \
  --small "$OUT/small/results.json" --medium "$OUT/medium/results.json" \
  --bridge "$OUT/bridge/results.json" --stress "$OUT/stress/results.json"
```

### How much do the token prices matter?

The [price table](tables/price_range.csv) compares two generations on the same actor. Let cached input, fresh input and output prices per token be c, i and o, with 0 ≤ c ≤ i ≤ o. The total charge equals c times all tokens, plus (i − c) times fresh input and output together, plus (o − i) times output. Each weight is nonnegative. Provided all three earlier totals are positive, the ratio of the two charges is a weighted average of the corresponding three count ratios. Its endpoints are attained at price triples (1,1,1), (0,1,1) and (0,0,1). Any common multiplier cancels.

The [calculation](price_range.py) uses rational arithmetic. Within each scope it aggregates counts before dividing. Development grades use the two common judges above. Disabled procedures use automatic grades. The new commissions use binary acceptance. Omission checks remove one task or one entire commission family. Rates are fixed across a comparison. The bounds exclude setup, other usage charges, time, grading, context tiers and differences in tokenization on a sponsored model. They do not predict a bill.

~~~sh
python revision/price_range.py --tables "$T" --earlier revision/earlier --write
~~~

## Controlled experiments

### A weather sweep

With the revised generation checkout on `PYTHONPATH`, give [reset_trial.py](reset_trial.py) the authorized project directory for the cooling study. At fixed plant, hardware, water flow and chemistry, the control is the larger of a floor and the ambient wet-bulb temperature plus an offset. Sort weather observations by wet bulb. Up to their crossing the floor controls, so one prefix for each floor supplies those bins. Above the crossing the offset controls, so one suffix for each offset completes the year. Add annual quantities and take the maximum of peaks. The same split handles tied temperatures.

Compare each pair with direct evaluation under the same underlying physical model. We compare feasibility, permit margins and the minimum eligible cost to half a cent. Equal cost can occur at distinct settings. Each grid adds the incumbent to the equally spaced levels if needed. Surface coordinates are percentages of each explored range. The displayed plant has the smallest eligible fraction on the finest grid. Each procedure warms up once. Alternate timing order over three repeats and report the median ratio across grids of the within-grid medians. These timings exclude the initial design search and measure algorithmic reuse only.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
PYTHONPATH="$NEW" python "$P/reset_trial.py" "$COOLING_PROJECT" "$T" --repeat 3
PYTHONPATH="$NEW" python "$P/scan_trial.py" "$COOLING_PROJECT" "$T"
```

In the second experiment keep the equipment, chemistry and flow of the refined 0.1% reserve solution. [scan_trial.py](scan_trial.py) checks eligible counts and minimum costs against the 12 smaller direct grids. It then tests all pairs at 0.01 °F intervals within a finite rectangle. The floor spans the machine inlet temperature limits. The offset starts at zero and ends at the upper limit less the warmest binned wet bulb. The remaining correlation, electrical and water constraints still apply. The model loads the most demanding day separately from the annual bins.

The [schedule table](tables/reset_schedule.csv) reports nine minimum reserve levels against the same candidate set. The meter column is the highest fraction of annual makeup, peak power, peak day makeup or discharge capacity used. The increment is the added present cost in model USD compared with the best setting with no extra reserve. Price the components in each profile, apply the demand charge once to the larger peak and combine the two traces in blocks. Recompute every retained minimum with the full annual model. Count the grid once per plant. No finite grid proves a global optimum in flow, choice of hardware or continuous controls. The 0.1% reserve is a numerical design choice. It does not establish operational safety.

### An edit made after a calculation

[revision_assurance.py](revision_assurance.py) exercises the actual controller with an in-memory file channel and a mock shell. It starts with a valid keyed calculation on four rows. Each of twelve bills receives ten treatments at three points in the procedure. Two controls leave both relevant files unchanged. One of them edits an unrelated file. Other treatments change the source, the delivery or both. Some preserve the arithmetic. For a transfer between two rows the total is preserved but the keyed relation fails.

The three points are during verification, after success at ordinary finish, and after success with two feedback rounds already consumed. A warning means the earlier test cannot stand as current evidence. It need not mean the answer is wrong. The fixture measures notification, with no model, automated redesign or repair.

```sh
PYTHONPATH="$OLD" python "$P/revision_assurance.py" "$T/stamp_initial.csv"
PYTHONPATH="$NEW" python "$P/revision_assurance.py" "$T/stamp_candidate.csv"
python "$P/stamps.py" "$T"
```

### Loads at seven nodes

[work_trial.py](work_trial.py) makes 360 square-element models with varying dimensions, material properties, supports, edge members and openings. Each receives four load cases. The calculation is held fixed and one reported load vector changes. A single altered component changes the resultant. Two opposed forces along the same edge preserve force and moment. For the third perturbation restrict attention to seven collinear nodes and apply only longitudinal forces. The sum constraint and four scalar products with the solved translations impose at most five linear conditions on seven unknowns. A nonzero change exists. Normalize its Euclidean length to one kip.

Even a check with the original internal work as a reference cannot distinguish the last edit by energy and reciprocity alone. The entry independently integrates bilinear strains as polynomials, differentiates the strain energy and compares the assembled internal forces with the applied components. It shares the geometry, material assumptions and translations with the design. This construction demonstrates an ambiguity in global checks. It does not estimate field error rates. Singular vectors may change sign or basis across numerical libraries.

```sh
PYTHONPATH="$NEW" python "$P/work_trial.py" "$T/work.csv"
```

### Locating a change with two measurements

[Figure J and its derivation](CHECKPOINTS.md) extend the seven-node exercise. The [plan](PLAN.md) fixes the two layouts and negative control. The [follow-up](FOLLOWUP.md) separates the fixed-pair comparison and rounding study. [checkpoints.py](checkpoints.py) generates the two tables. [edge_checks.py](edge_checks.py) verifies the measurements without the solver. [explore.html](explore.html) contains only the positions and displacements of the generated examples, plus an offline reader. The reader numbers roofs from one and the files index them from zero.

### Fresh commissions with known answers

[commissions.py](commissions.py) defines eight small exercises covering pumps, voltage drop, filtration, support reactions, mixing, alarms, excavation and storage. Each has a one-file form and a second form with shuffled inputs, a superseded destination and nested archive members. The families and scoring code were prepared before the controller comparison. Both forms share the same underlying problem. The [independent checker](commissions_check.py) stays outside the agent's environment.

Use a local container image with Python 3, bash and `/usr/bin/env`, without data or credentials. [isolated.py](isolated.py) starts each job with an empty workspace, no network, no host mounts, a read-only system and an unprivileged user. The request service receives only the new brief's files. The controller runs outside the container. [controller_trial.py](controller_trial.py) requires a loopback model server. Set `MODEL_NAME`, `MODEL_API`, `MODEL_BASE_URL` and `MODEL_API_KEY` for that model. Use the same image and settings for both revisions. Here `OLD` and `NEW` point to the earlier and revised agent source roots without dispatch changes. The controller uses 600 seconds with a short shutdown allowance, a 90,000-token soft budget and a 6,500-token output limit.

```sh
# M active. Use a new directory for each condition.
mkdir -p "$OUT/rM" "$OUT/pM"
PYTHONPATH="$OLD" python "$P/controller_trial.py" "$IMAGE" "$OUT/rM/runs.csv" --keep "$OUT/rM/delivered"
PYTHONPATH="$NEW" python "$P/controller_trial.py" "$IMAGE" "$OUT/pM/runs.csv" --keep "$OUT/pM/delivered"

python "$P/controller_report.py" "$OUT" "$T" --readback
```

The pass criterion requires the exact two members, columns, equipment IDs, numerical cells, total and governing ID. Absolute tolerance is 0.001 in the specified units. A correct total alone earns no pass. The readback step rehashes the untouched synthetic packages and independently rescores each. Missing packages remain failures. Report gains and losses per actor and the change after omitting each complete family. These 32 calls use Ministral only. The two forms are dependent. Treat each of the eight families as one unit.

[Do the issued rows agree with their own summary?](RECEIPTS.md) This exploratory check uses the printed numbers in the synthetic commissions. It tests whether rounding alone can reconcile the stated total and the largest row. The original task score still requires the correct values from the independent solution. The [saved fields](tables/receipts.csv) let the reader recompute both the internal comparison and the independent numeric checks without an actor.

### Does the calculation use the right position?

The equilibrium experiment holds the solved displacement field fixed. A second question arises earlier. If a heavy unit is attached to the wrong node before solving, both the solver and an independent checker can agree on the wrong input. On the seismic task we found that the earlier controller moved units to their nearest active mesh nodes. The design instruction places them at their own coordinates.

[application_trial.py](application_trial.py) holds geometry, loads and end conditions fixed for each of the six direction and stage combinations. Vary equipment placement first, holding the deck fixed. Compare rounding each point to the nearest node with transferring its force at the actual position. The reported shift is the norm of the change in overall centre of weight divided by one mesh interval. The CSV also records the shift due to stepping the openings alone and the magnitude of the combined effect. The two displacements can partly cancel. The stiffness mesh removes elements by centroid as specified. Integrate the weight over the physical roof with tensor product Gauss quadrature. Where an opening edge cuts a removed element, extend the adjacent element field at most half a cell to its lip. Signed nodal contributions are an equivalent force and a short couple. A seat in a physical void requires a separate framing detail. Independently compute the change in first moment from the point weights and displacements. Then keep the corrected positions and compare a beam using nodal forces with a second calculation that cuts at each load, intensity change and interior zero of the shear. Integrate at mesh lines and changes in net width. Compare station moments with a linear projection of the same forces onto beam nodes. Check the end reactions against the membrane loading. Compare the maximum absolute shear and moment anywhere on the span before load combinations. Shortfall equals 100 times the difference divided by the continuous maximum. Round-off below the plotting threshold is displayed as zero. Global equilibrium alone cannot detect an erroneous source location.

The left panel is a separate teaching example. The uniform load totals 20 kN. Splitting the point load into 8 kN at zero and 12 kN at five metres gives the correct reactions of 24 and 16 kN. This representation preserves the moments at the stations. The real moment at three metres is 24 × 3 − 3² = 63 kN·m. The grid maximum is only 55 kN·m.

[inertia_trial.py](inertia_trial.py) checks 240 invented layouts. It uses two-point Gaussian quadrature in each coordinate and evaluates shape functions by distance. Its second beam calculation cuts the structure at a section and sums the forces on one side. It recovers local quadratics from moments at three points and checks peaks at their stationary points and boundaries. The 80 spans with two supports and the 160 cantilevers answer different questions. Their distribution was chosen by design. Neither experiment measures an isolated change in the task grade.

```sh
PYTHONPATH="$NEW" python "$P/application_trial.py" "$T" --project "$SEISMIC_PROJECT"
PYTHONPATH="$NEW" python "$P/inertia_trial.py" "$T/inertia.csv"
PYTHONPATH="$NEW" python "$P/lip_trial.py" "$T/lip.csv"
```

### Common load factors across a span

The [beam test](tables/factors.csv) uses the same idea in a form the general controller can call without knowing the project. Each line intensity and concentrated load is affine in up to 16 shared quantities. A factor can vary from −1 to +1. An optional budget limits the sum of absolute changes. For example, transferring weight between two supports is one change with opposite signs in the two loads. Treating them independently allows both to increase at once.

For a fixed cut let the action be `a + b · z`. Its maximum magnitude is the magnitude of `a` plus the sum of the largest coefficient magnitudes allowed by the budget, with a fractional part if necessary. To attain it, choose the signs to reinforce the constant and spend the budget in descending order of magnitude. Denote this bound by `H`. On an interval between load changes the shear is linear and its maximum magnitude occurs on an end face. The moment is quadratic.

Write the moment in the Bernstein basis with controls `A, B, C`. If the interval has length `d`, the first control is the moment at the left endpoint, the middle is that value plus `d/2` times the starting shear and the last is the right endpoint moment. For `0 ≤ t ≤ 1` the weights `(1−t)², 2t(1−t), t²` are nonnegative and sum to one. Replacing the three controls by `H(A), H(B), H(C)` gives an upper bound valid throughout the interval. Its peak is either an endpoint or a rational stationary point. The controls might require different factor vectors. At the predicted peak, evaluate the actual affine response, maximize it with a single common vector and check by cutting the beam there. This is an attainable lower bound. If a gap remains, bisect the interval with the highest bound and repeat. Comparisons use exact rational values of the decimal inputs. An unresolved interval straddling a limit requires review.

[factor_trial.py](factor_trial.py) generates 480 spans with one to five drivers and half-integer or integer budgets. It enumerates the sign and factor allocations at the extreme points and solves each resulting span by direct continuous integration. The enumeration required 13,784 complete load cases. The largest difference between the two methods on any of the four peak actions over all 480 spans was below 3 × 10⁻¹³ in the chosen units. On 38 spans the bound required refinement. The largest count was five bisections. The acceptance checks use limits deliberately close to the enumerated answer, alternating slightly above and below it. All 240 passes and 240 violations were recovered. This validates the implementation on the constructed family. It cannot establish that a model picked the appropriate supports, loads or limits.

```sh
PYTHONPATH="$NEW" python "$P/factor_trial.py" "$T/factors.csv"
python "$P/recount.py" --tables "$T" --only factors
```

### When area is right and the centre is wrong

[lip_trial.py](lip_trial.py) probes the edge assumption introduced after the physical roof exposed a missing cell. Shift a rectangular opening while keeping its dimensions equal to whole mesh intervals. Give it a seat on the true edge, then try a second point 0.001 cells inside the void. Use four sides and 36 offsets per side, ranging from 0.0125 to 0.45 cells. All 144 original mesh areas matched, yet the centre of deck weight moved by up to 0.0821 cells. All 144 void points were refused.

For each of 1, x, y and xy, compare work under the assembled horizontal and rotational loads against an integral over the full rectangle less the opening, with a separate point term. Divide translation errors by total weight and rotation errors by the reciprocal of the longer side, and divide both by that side raised to the polynomial degree. The largest dimensionless discrepancy in [lip.csv](tables/lip.csv) was below 3 × 10⁻¹⁴. This tests bilinear reproduction on a rectilinear domain. The edge framing still needs physical confirmation. The test gives no bound on local strain or stiffness errors.

## How much work survives a new file name?

Two tests deliberately separate the decision to start a procedure from the ability to write a valid deliverable. Use the submitted code as `MAIN`, the earlier main commit [97a8b48](https://github.com/mironovrs/proofline-ple/tree/97a8b48b834a41d20297e945f8a525e678eaaca3) as `EARLY` and authorized development task folders as `TASKS`. Run from the companion checkout, writing to a new directory.

```sh
PYTHONPATH="$MAIN" python paper/selector.py "$TASKS" --out "$OUT/calls_current.csv"
PYTHONPATH="$MAIN" python revision/bindings_trial.py "$TASKS" "$EARLY/artifacts" "$OUT/bindings_current.csv"
python revision/recount.py --only interfaces
```

[selector.py](../paper/selector.py) stops before the model or calculation begins. Compare the [earlier](earlier/selector.csv) and [current](tables/calls_current.csv) aggregate counts. Only 27 of 29 briefs changed under a revision suffix. On those 27, retention of the first named procedure went from 13 to 27. The extension case change gave the same counts. Replacing all recognized filenames by a generic word retained 7 of 27 under each version. Losing a destination or format can justify abstention. Whitespace changes affected 26 instructions and all 26 kept the same procedure both times.

[bindings_trial.py](bindings_trial.py) reads the earlier delivery bytes from all 11 ZIP outputs. Their contents remain unchanged. We ask the new controller to switch a literal name, preserve all per-member digests, then remap names for its usual internal check. [Results](tables/bindings_current.csv) cover 11 original deliveries, 54 single-label changes of each of three types, 11 changes of all matched labels and 119 controls with a competing live revision, a new directory or a second archive. The controller reproduced all 11 originals. It transformed 169 of 173 rename cases exactly, holding four for review because of internal links. It stopped or requested review on all 119 controls. The 303 probes reuse 11 inputs. They test a naming contract and say nothing about the engineering correctness of the contents.
