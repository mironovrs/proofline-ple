> This is the earlier companion. Read the [new study](../revision) for the current entry. For the original instructions use [the complete earlier checkout](https://github.com/mironovrs/proofline-ple/tree/90b5c34eadcd404205d54917525e5e49f2fe98df).

# Proofline · Research companion

**A cable schedule earned 0.2743 and 0.9140 without changing a single byte in the schedule itself.** We changed which requirements the supporting workbook traced to the issued records. A separate calculation found that the least-cost design had less than 0.4% headroom against a particular increase in heating from adjacent cables. The grade and the engineering margin answer different questions.

[19 figures with links to the data (PDF)](Proofline-Figures.pdf) · [Measured results](RESULTS.md) · [Run instructions](METHODS.md) · [Analysis code](check.py) · [Numeric tables](tables) · [Exact submission](https://github.com/mironovrs/proofline-ple/tree/97a8b48b834a41d20297e945f8a525e678eaaca3)

These are local experiments on the 29 development tasks and separately identified synthetic tests. The code evolved on this set. Neither the local scores nor the synthetic tests measure performance on the hidden set. Use the commit supplied in the Kaggle Writeup for the entry. This companion branch has additional analysis files outside the submission.

## Two experiments with different denominators

**Submission.** The released agent made 24 [deliveries](tables/release.csv) with Ministral. Four application tasks could expose saved state. Another task used original specification templates. They are absent from the export and count as five zeros. The local mean over 29 was **0.3914**. Keeping the same files and repeating the grading gave 0.4631 with Ministral and 0.4623 with Qwen. The [release analysis](figures/differences.png) separates those means from the disagreement on individual tasks.

**Development study.** The earlier [controlled study](tables/runs.csv) used all 29 tasks, including the five withheld from the public export. Each cell below uses one generation per task. The judge is held common within each column. The twelve purely mechanical grades remain fixed. Tokens count input including cache, plus output once.

| Model running the agent | Procedure | Ministral judge | Qwen judge | Reported tokens |
| --- | --- | ---: | ---: | ---: |
| Ministral 3 8B | General | 0.0334 | 0.0106 | 14,810,876 |
| Ministral 3 8B | Full | 0.5584 | 0.6169 | 325,271 |
| Qwen3.5 9B | General | 0.0677 | 0.0317 | 15,767,105 |
| Qwen3.5 9B | Full | 0.5522 | 0.5735 | 359,312 |

**The exception.** Both actors improved on 28 tasks under either common judge. On the remaining settlement review, Ministral preferred Qwen's general output by 0.1452. Qwen preferred its own full output by 0.7097. Both files passed our structural screen. A single judgment would give opposite advice about this procedure.

The overall procedure comparison survived every assignment of one observed judge per task. Across 131,072 assignments, the smallest mean gains were 0.502 with Ministral and 0.449 with Qwen. The two actors' ranking within the full procedure could reverse. See the [complete calculation](RESULTS.md#does-the-sign-depend-on-which-local-grade-we-use).

## Try one result without a model

From the full `paper` checkout, run `python -I -S paper/receipt.py`. This [standalone check](receipt.py) uses the submitted ZIP with Python's standard library. It reads all five outputs. It checks 32 voltage paths, 11 duct assignments in three places, a four-line cost ledger and 146 distinct requirement IDs. It also checks the ZIP against the digest in the final message.

**A drawing can change while its text stays the same.** The released cable reader looks up a circuit's size by position in the sequence of text objects. It succeeds on the issued drawing. In memory, exchange the coordinates of two size labels without exchanging their strings. In the drawing the wrong sizes now sit beside two circuit IDs. In file order nothing appears to have changed.

| Parsed drawing test | Text order rule in the entry | Row coordinates in the companion |
| --- | ---: | ---: |
| Original schedule, 32 circuits | All matched | All matched |
| Exchange unlike size labels, all 446 eligible pairs | 0 detected | Both wrong IDs found in all 446 |
| Reverse the object list without moving a label | Rejected | Accepted |

![Moving two drawing labels preserves the text order. An arc drawn with more control points changes the measured length even when its geometry is constant.](figures/coordinates.png)

The companion reader locates the phase-size column by its header and groups objects by their vertical insertion coordinates. This works for our aligned schedule. It does not interpret arbitrary drawings. If the CSV is changed to agree with the displaced labels, cross-file agreement alone is uninformative. The test only changes parsed objects in memory. The entry and its outputs remain unchanged.

## Follow one delivery

An engineer needs to know which circuit a row describes, where the design assumption came from and which version of the drawing was checked. The agent can use a domain calculation or the general tool loop. Both can reopen files. What they validate depends on the route and the evidence available.

![A brief leads to a domain solver or general tool loop. The diagram includes file operations from two cable runs.](figures/architecture.png)

The initial register covered 90 requirements. The extended version recorded 146, including obligations about design inputs, service limits, methods and what needed to be handed over. Shortening a source filename and removing a requirement are separate interventions. The tested versions do not isolate which additional clause matters. See [the four cells](tables/registry.csv), [the equivalence audit](tables/equivalence.csv) and [the independent stress run](tables/reserve.csv).

![Local grades by register coverage and filename convention, alongside the computed cost of accommodating greater heat from neighboring cables.](figures/cables.png)

**Could the same order be installed differently?** Hold quantities and sizes fixed. In the least-cost design only the selected layout kept every occupied position within the temperature limit. The smallest margin was +0.183 K. The nearest alternative missed by just 0.040 K. A 1 K change in ground temperature is larger than either margin. This makes the position schedule and the assumed ambient temperature practical review items. In [ten designs](tables/installation.csv), paying for more current reserve in the intended arrangement did not always make the design more tolerant of a placement error.

![Histogram of all 1,260 arrangements for one fixed cable order. The number within the thermal limit changes from 15 to one to zero as the assumed ambient temperature increases by two kelvin.](figures/installation.png)

**What would it cost to protect every placement?** Fix a receiving duct. Pair the strongest thermal links with the largest remaining heat sources. This gives the worst temperature at that receiver without searching through permutations. Checking each receiver in turn gives an exact thermal test under this model.

The least expensive order passing that test added 3.00%. Moving a cable to a cooler spot can lower its minimum allowable conductor size. Under this project's sizing rule that makes the selected conductor more oversized, which can increase the grounding requirement. In 1,035 of 1,260 placements some grounding wire would be too small. Adding the condition that each selected ground is at least as large as the recalculated size raised the premium to 4.35%. These are [new portfolio solves](tables/placements.csv) over the same candidate menu. They are separate from the scored task.

![Sorting the remaining sources gives the worst possible heat. A table shows premiums for three constraints across four temperature margins.](figures/placement.png)

**What if only some positions are known?** With the quantities fixed, a single subset of four positions out of 715 possible subsets uniquely determines the original layout. This subset includes empty ducts. Restricting observations to occupied ducts doubles the minimum to eight. With a budget of three matches, the least expensive order in the menu that rules out overheating and an undersized ground costs 2.47% more. Up to 21 layouts can still agree with those observations. The [calculation](information.py) assumes perfect identification and an exact match to the drawing at each selected position. Any discrepancy requires review.

![Order premium versus the number of known position labels. A four-slot illustration shows why confirming a vacancy can eliminate several possibilities.](figures/information.png)

**What a passing readback missed.** The original reader recalculated current-carrying capacity, yet it accepted every single-row deletion in the planned register. We recovered a stronger test by preserving the intended entries before writing, reading the workbook again and matching each ID and field. The model can also request a categorical join on an unfamiliar pair of tables. The release includes this change.

| Offline intervention on a disposable working copy | Previous reader | Both checks in the release |
| --- | ---: | ---: |
| Add one ampere to a circuit rating | 32 of 32 | 32 of 32 |
| Substitute a different installation class | 0 of 32 | 32 of 32 |
| Remove one planned requirement | 0 of 146 | 146 of 146 |
| Flag an unchanged, reordered or re-saved control | 0 of 35 | 0 of 35 |

One design, one change at a time. These counts describe the tests we constructed. Even perfect transfer would leave a requirement missing if the agent failed to recognize it in the first place. [Reader experiment](reader.py) · [Counts](tables/reader.csv) · [Release check](../recordguard.py).

**When the source is misread.** On the cable project the reader found 32 open polylines. Each was made of straight segments. All 32 plan lengths agreed with an expansion of the CAD entities. A change of geometry breaks that agreement. We drew a fictional semicircle of radius 10 ft using true arcs. Its length stays at 31.416 ft however it is subdivided. The entry sums straight distances between the vertices. A workbook check against the same lengths cannot expose the error.

| Same semicircle in a DXF file | Length read | Shortfall | Rounded up to whole feet |
| --- | ---: | ---: | ---: |
| 1 arc | 20.000 ft | 36.34% | 20 |
| 2 arcs | 28.284 ft | 9.97% | 29 |
| 4 arcs | 30.615 ft | 2.55% | 31 |
| 8 arcs | 31.214 ft | 0.64% | 32 |

[Reproduce with no competition data](route_length.py) · [Both directions and straight controls](tables/route_length.csv). Even a correct rounded total can conceal a geometric error.

**Opening the drawings.** Use Zoom Extents or Fit All when reviewing the DXF files. The opening view depends on the client and window shape. All seven files passed a DXF structure audit. With the saved view parameters, 270 of the 862 cable drawing text anchors lie outside the initial rectangle. At a 16∶9 aspect ratio with the same center and height, 39 still lie outside it. All are present in model space. See the [view audit](tables/viewports.csv).

## Read the costs and failures together

The first panel counts all reported generation tokens, including cached input. The second isolates a change in numerical search on five tasks. Its vertical scale is enlarged. The initial jump is mainly a single campus model. Later points overlap in practical terms.

![Local grade against generation tokens and five settings for numerical search with requested limits and scores per task.](figures/cost.png)

**A score plateau and a planning decision.** The site accounted for most of the initial gain. We measured seven more limits for that one project. At 32 attempts, one kit run received full credit. In a separate examination with the parsed limits held fixed, six of twenty seeds still produced a flagged plan. At 64 all twenty had passed the internal screen. These checks cover only the geometry and physics we implemented. [Attempts and grades](tables/effort.csv) · [Paired seeds](tables/effort_seeds.csv).

![One measured curve alongside twenty searches on the same site, showing the distinction between a perfect grade and repeated internal passes.](figures/effort.png)

The kit found material it could grade on 25 of the 29 general Ministral deliveries and 17 of the 29 general Qwen deliveries. Our structural screen additionally asks whether selected files can be opened and whether essential parts are present. It passed eight and seven respectively. Both full runs passed both tests on all 29 tasks. A small score can survive a missing file when the evaluator also reads other evidence. A file can be readable and wrong. The [full table](tables/runs.csv) includes both local judges. The [submission table](tables/release.csv) records a later issue with five omissions counted as zero. See also the [draft](tables/draft.csv), the [reader revision](tables/intermediate.csv) and the [paired comparison of files](tables/pairs_actors.csv).

![All development tasks by model and method. The chart separates missing files, format problems, missing parts and readable packages.](figures/failures.png)

**A check-only grade can change while the count stays fixed.** On the device takeoff the two full agents earned 0.3304 and 0.3478. All four CSV files matched byte for byte, as did the explanatory note up to an optional review question. Each later delivery omitted that question and matched the four tables again. This [file comparison](tables/takeoff.csv) does not identify which input to the grading process changed the result. Across the 29 paired full runs the two models produced identical file trees outside application state on just three tasks. Ten of twelve automatic grades matched.

**Did the agents use their tools?** On all nine automatically scored archive tasks, we kept the extra checks and disabled domain dispatch. The first impression from eighteen zeros could be that the actors never called a tool. Every run started shell commands and reached at least 500,000 reported tokens. Ministral logged 41 direct file writes and Qwen logged five. Neither logged a read of a path after its final direct write. This count cannot see transfers inside the shell. In the full procedures all eighteen runs registered such a read and passed the minimum file screen. [Tool counts by task](tables/no_routes.csv).

### When a stable wall reaction misses a local peak

Both full agents earned 0.2032 on the wind task. Raising the search limit from 320 to 1,000 made no difference for Ministral. Instead of asking for more candidate designs, we returned to the final workbook. The program had checked how the force carried by one wall changed as it divided the roof into smaller squares. It had also saved the largest shear in any one square. The two quantities behaved very differently.

We recovered the design from the workbook, reproduced the three original rows and halved the cell width once more. Over the last step, the wall reaction changed by 0.089% relative to the finer grid. The peak cell shear changed by 21.6%. At the finest level, **four out of 25,344 cells** exceeded their assigned strength in at least one load case, across two of twelve zones. The maximum demand divided by strength reached 1.346. Averaging the signed field within each design square before checking it gave only 0.774.

![The reference wind reaction varies little. The peak cell utilization increases on successive grids and exceeds one on the fourth, for each of three support models.](figures/mesh.png)

This follow-up isolates a risk in the engineering argument. A reaction sums contributions over an entire wall. A cell peak samples a shrinking area. Two other support models gave the same count of over-limit cells. A reviewer still needs to decide how connections transfer the load and what scale the stated resistance applies to. A local concentration in a numerical model cannot by itself diagnose physical failure, justify averaging it away or explain the kit grade. [Procedure and limits](METHODS.md#what-does-an-extra-grid-reveal) · [All twelve calculations](tables/mesh.csv).

## Will the same procedure run on a new handover?

Of the 16 briefs that first selected a narrow procedure, only two retained that choice after a revision suffix was added to recognized filenames. Twelve went to the general loop, two to the shared document reader. A changed output contract can be a good reason to decline a procedure. This [sensitivity test](tables/selector.csv) stopped before any work on a task.

An ordinary archive request then exposed a problem in the fallback. In a synthetic example the model joined the member name to the outer archive path. The reader discarded the entry. We clarified the request and let the reader separate a joined name under the same restrictions on authorized paths and literal members. We repeated the test with subdirectories and different file types. A correct list of names still misses a changed reading. The model tests concern the requested structure of a handover, with the files supplied separately. [Study design and controls](METHODS.md#7-what-happens-when-the-contract-is-unfamiliar).

![Adding a revision suffix changes the first routing decision on 14 of 29 briefs. A second panel compares exact extraction of required files and labels in two synthetic experiments.](figures/interfaces.png)

**What got worse?** Qwen gained 19 exact lists and lost four across the 36 pairs. One added member in a nested request caused alerts on both a correct archive and a reordered copy. Ministral gained 21 exact lists and lost none. A larger count of perfect lists can coexist with fewer correct fields in total. On the first 24 requests the revised Qwen recovered 153 of the 216 labels, versus 166 for Ministral. Individual requests and fault types are counted separately in [the results](RESULTS.md#reviewing-an-unfamiliar-archive-request).

## Two ways to repeat a measurement

One experiment grades the same two memos again with the same model. Their order reverses. Another keeps the agent files fixed and changes judge. Of 68 mixed or rubric results, 65 had usable exports for scoring again. Three empty Qwen control packages received automatic zeros on replay. All 29 tasks count in each mean. The second contrast combines variability from repetition with the effect of replacing the judge. Neither identifies which judgment is correct.

**Who appeared to be the stronger actor?** When each judged its own full run, Qwen averaged 0.5735 and Ministral 0.5584. Qwen then graded the unchanged Ministral outputs. The mean became 0.6169. On one fire convergence review, the grades for the same work were 0.4186 and 1.0000. We use Ministral as the common judge for our primary contrast and publish the entire grid. The [sensitivity calculation](METHODS.md#could-switching-judges-reverse-the-comparison) allows either measured judge on each task and checks all 131,072 assignments.

![The memo preferred on the first read loses on the next two. Cross-grades on the complete study hold mechanical scores fixed.](figures/judges.png)

**Why keep a release with a lower first score?** The last change addressed the handling of unfamiliar ZIP requests and met the synthetic acceptance conditions. It was never selected by its benchmark grade. Its first mean over 29 fell from 0.4643 to 0.3914 compared with the reader revision. Every change came from ten rubric tasks. In six of those pairs, even the comments and attachments matched. Every uncompressed Word member was identical, and the final messages differed only in the verified file digest. These six pairs accounted for 82.6% of the net decrease. This does not isolate a cause. Replaying a fixed package holds even the digest constant. On replay the preceding version scored 0.4601 and the release 0.4631.

![First grades and replays for the ten shared rubric-only documents. Six have identical unpacked contents across the final two generations.](figures/stability.png)

### When the averages agree

Repeating the release with Ministral gave 0.46313 over 29 tasks. Switching to Qwen gave 0.46231. On the ten shared rubric-only assignments, five grades increased and five decreased. The signed average of the changes was −0.00354, but their mean absolute size was 0.31859. In the largest disagreement, the same solar review earned 0.714 and zero.

![Ten pairs of grades on the released files. Increases and decreases nearly cancel despite a mean absolute difference of 0.3186.](figures/differences.png)

The three mixed tasks added 0.01143 to the sum of differences. The eleven automatic grades and five zeros were fixed. Dividing the combined sum by 29 gives −0.00083. The first grade of 0.39142 remains the one associated with generation. Neither replay was used to replace a file or select a run. [Reproduction steps](METHODS.md#a-second-opinion-on-the-submitted-files).

## When attached evidence stops being independent

In one synthetic intervention the input record changes after a package has been checked. The package survives a byte comparison. The internal subtotals still agree. Comparing against the current outside source exposes the problem. In another intervention a simple row reorder changes the bytes and leaves the calculation correct. [All ten conditions](tables/revisions.csv).

![An updated meter reading changes the required energy total tenfold. The matching test uses a current source as a separate reference.](figures/revisions.png)

In a second simulation, the quantity, the volume and even the footprint area can agree while the model occupies the wrong space. The geometric reader checked global limits on rectangular extrusions. It cannot certify arbitrary geometry or a wrong depth inherited by every file. [Geometry trial](geometry_trial.py).

![The drawing compares two different rectangles of equal area. The table shows five defect types and the limitations of three checks.](figures/geometry.png)

## What the numerical studies explain

**Scheduling.** A serial decoder starts each lift at its earliest available time. Enumerating all priority lists still misses the best arrangement in nine small cases. Allowing a bounded delay can free a shared resource on a more valuable day. In a separate development rerun, the sum of completion dates improved by 22 days and the last day of the project stayed the same.

![Three synthetic occupancy patterns give a counterexample to earliest feasible start. A separate experiment uses a bounded integer neighborhood.](figures/delay.png)

**Search.** Each method received the same number of schedule decodes. Restart and local search share their first 32 orderings. NSGA-II searches for a set of tradeoffs. The intervals reflect 20 seeds on one frame. They do not measure variation across construction projects. [Design fixed for the seed study](../studies/design.md).

![Completion days by search effort and paired seed differences against independent restarts and NSGA-II.](figures/search.png)

**Robust planning.** A design should carry its own limit of validity. After solving a small mixed-integer model under a budget of simultaneous deviations, the workbench calculates the largest budget that particular design could survive. All 896 minimum costs and thresholds were checked by enumeration. Even designs of identical cost can have different reserves. [Alternative optima](tables/ties.csv).

![Median cost premium and performance under a common stress level for 128 synthetic plants.](figures/protection.png)

## Scope and credit

This study uses the [PLE kit](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3) and development tasks described by [Han et al.](https://arxiv.org/abs/2610.30537). The local harness inherits the Apache-2.0 starter as described in the [main README](../README.md). Code is [Apache-2.0](../LICENSE). Original writing and figures are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Adobe Source Sans and Source Serif are distributed under their [respective](fonts/source-sans-license.md) [licenses](fonts/source-serif-license.md).

No benchmark input files, original task statements, private transcripts or credentials are needed to reproduce the figures from the measurements. Fresh task runs require authorized access. This is a research prototype. An engineer responsible for the project must review any proposed design before use.
