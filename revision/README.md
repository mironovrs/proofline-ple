# Proofline · What could the check see?

[Figures with linked data](https://github.com/mironovrs/proofline-ple/blob/paper/revision/Proofline-Figures.pdf) · [Results](RESULTS.md) · [Methods](METHODS.md) · [Evaluated source](https://github.com/mironovrs/proofline-ple/tree/bc614802586927aef719253c3f88134744f5676a) · [Earlier study](../paper)

On the seismic design task I checked reactions and bending moments at the nodes of a grid. The check passed in two directions and three construction or service states. It left a blind spot. The projected forces understated peak shear by **2.87% to 5.68%** when compared with continuous integration of the same loads.

![The ten-metre beam illustrates how a good support check can miss the critical section. Six separate measurements on the roof appear at right.](figures/positions.png)

On the teaching beam a 20 kN point load acts at three metres alongside a uniform load of 2 kN per metre. The three stations are at 0, 5 and 10 metres. Moving the point load to five metres raises the calculated maximum from 63 to 75 kN·m. Sharing the load as 8 kN at zero and 12 kN at five metres fixes the reactions. A peak taken only at these stations drops to 55 kN·m. Both shortcuts produce plausible answers. The turning point in the continuous diagram lies under the load.

**What changed in the agent?** It keeps the original point positions, integrates the net deck area separately from the stiffness grid, and checks sections on both sides of each load. It tests stationary points between them. The [six-row comparison](tables/application.csv) separates movement of equipment from error in the shape of the openings and error from projecting the loads to grid stations. The rows use a single project. The difference in peak forces precedes combination and member sizing. A finer calculation can leave a design decision unchanged.

For context, [NIST GCR 17-917-46v1, §§3.6.5–6](https://nvlpubs.nist.gov/nistpubs/gcr/2017/NIST.GCR.17-917-46v1.pdf#page=60) discusses mesh sensitivity, section cuts and the connections that complete the load path. The model here idealizes the roof and the supports. In particular, transferring a load from the lip of an opening depends on how that edge is framed. These experiments establish no approval for construction.

## What changes the result?

Each actor tackled all 29 development tasks. The two local models used the same controller settings. Specialist procedures can do most of the arithmetic without the model. The same 12 automatic grades appeared for both actors under the revision. Their mean rose from 0.5077 to 0.5128 for Ministral and from 0.5094 to 0.5128 for Qwen. The gains were small and uneven. Both improved on the two roof tasks for wind and decking, the cooling procedure and the specification. One routing grade fell by 0.000176.

| Actor | Judge | Earlier mean | Revised mean | Change |
| --- | --- | ---: | ---: | ---: |
| Ministral | Ministral | 0.5584 | 0.5763 | +0.0179 |
| Ministral | Qwen | 0.6169 | 0.5694 | −0.0474 |
| Qwen | Ministral | 0.5522 | 0.5938 | +0.0415 |
| Qwen | Qwen | 0.5735 | 0.5322 | −0.0413 |

**How much of a grade gap reflects different engineering?** In three Word reports the actors returned identical [uncompressed components](tables/reissue.csv), including property files. The final messages agreed once each delivery's verified digest was replaced by a single marker. The original ZIP streams differed. In the compaction case Qwen awarded the Ministral delivery 0.5278 and its own delivery 0.0185. One grade came from replay and one during generation. These files alone cannot identify what drove the difference.

With Qwen judging, subtract its own actor's grade from the Ministral actor's grade on each of the 29 tasks. The three reports account for 95.5% of the signed sum and 52.5% of the sum of absolute differences. Positive and negative differences elsewhere mostly offset one another. The gap in means changes from 0.0372 to 0.0019 if these three are set aside. With Ministral judging, the direction reverses. Qwen leads by 0.0175 overall and 0.0356 on the other 26. This is an exploratory decomposition. Both main scores keep all 29 tasks.

[Recount the grades](RESULTS.md) · [Task differences](tables/paired_dev.csv) · [File checks](tables/output_files.csv) · [Token prices](tables/price_range.csv)

![Paired local grades and the effect of holding the judge fixed.](figures/paired.png)

## How well does the method travel?

In the earlier study, removing the procedure library also took away some general tools. To isolate dispatch I kept those tools and bypassed the switch into the domain procedure. I ran both controllers this way on Ministral on nine automatically graded ZIP tasks. Both scored zero. The earlier one produced one archive that passed a basic format check, the revision two. With dispatch restored the revised method earned a positive score on each task and averaged 0.3609. It used 49,164 tokens instead of 4,473,476 and 219 agent seconds instead of 2,556. These are familiar tasks. [Review the paired trials](tables/general_archives.csv).

I then wrote eight small [new exercises](commissions.py). Each has two ways to arrange the source files and the requested archive. The revised Ministral controller delivered all required identifiers in 13 of 16 attempts, up from nine. Only two met every requirement. One computed pump energy on split inputs. The other planned truck dispatch on one input. Neither worked in both forms. The earlier controller solved none completely. The gain ranges from 1/14 to 2/14 when one family is omitted. Agent time increased from 760 to 1,401 seconds.

![Every stage of the eight new jobs, repeated with two layouts.](figures/transfer.png)

Of 22 tables whose summaries reconciled, **20 contained wrong numbers**. In the split mixing case a check of heat leaving the hot stream passed all seven rows, while a second equation for the cold side missed by roughly the heat lost to the room on every row. The [calculation and its limits](RECEIPTS.md) show how to recover the discrepancy with the submitted agent's equation tool. I supplied both equations after generation. The original trial earned no pass.

A changed destination is a smaller intervention than a new engineering problem. I changed a revision suffix in each brief where that change applied. The controller kept its original first procedure on **27 of 27** affected briefs, up from 13. Replacing the filenames with a generic word left 7 of 27 unchanged in both versions. Selection alone says nothing about the values inside a delivered package.

I then varied the names in 11 earlier packages while preserving the original member bytes. The controller made the exact change in [169 of 173 rename cases](tables/bindings_current.csv). Four cases had internal links to review. It held back all 119 ambiguous or out-of-scope controls. These cases reuse the same 11 sources.

## Where can an independent check fail?

**After a file changes.** Suppose a bill's source changes after the last review. The output can have the same digest and still rely on an obsolete input. Under controlled edits at three different points, warnings increased from 144 to 288 of the 288 relevant cases. All 72 controls stayed quiet. Checking more often costs reads. The revised controller also caught all 108 edits that preserved the arithmetic. In those cases the user needs a new check, even though the number can stay.

[Warnings by timing](figures/stamps.png) · [Initial trials](tables/stamp_initial.csv) · [Revised trials](tables/stamp_candidate.csv)

**When many errors cancel.** I altered the load record after solving 360 invented roofs. Force and moment checks missed 720 of 1,080 edits. Work and reciprocity still missed 360. The element calculation caught every planted edit and raised no alert on intact examples. With only two readings available on a seven-point edge, how should a reviewer choose them? [Derive the bound](CHECKPOINTS.md) or save [the interactive experiment](explore.html) locally and try all 21 pairs in your browser. The agent can examine all seven points. The two-reading study describes a reviewer with a smaller budget.

![The edge measurements and the visibility of the hardest edit, across 240 new examples.](figures/checkpoints.png)

**When several loads move together.** The same weather or occupancy assumption can affect multiple forces. Independently maximizing each force can produce an impossible combination. In [480 invented spans](tables/factors.csv), an interval calculation and independent enumeration of 13,784 extreme load cases agreed on every decision. These tests cover the specified linear models and finite domain. The [procedure](METHODS.md#common-load-factors-across-a-span) identifies the assumptions needed for this comparison.

## What does extra computation buy?

The revised agents used 295,133 tokens for Ministral and 319,027 for Qwen across the 29 tasks, including cache hits. On the earlier full controller the corresponding totals were 325,271 and 359,312. A token count can overstate the cost of a long but highly cached session. The [price sensitivity calculation](tables/price_range.csv) lets input, cached input and output carry different weights.

In a separate experiment, five search caps changed together for five tasks. The other 24 observations remain fixed. On Ministral, increasing the search from small to medium raised the 29-task mean from 0.5568 to 0.5766, for 13 extra agent seconds. The site problem accounts for 97.6% of that increase. The four larger budgets stayed within 0.0006 of one another. If I could pick the best of the five observed settings for each task after seeing the results, I would add just 0.00075 over the default. This is a bound on the recorded choices, with no promise about a new trial or a new algorithm.

**A different kind of saving.** The cooling control is the larger of a floor temperature and the outdoor wet-bulb temperature plus an offset. In sorted weather data the floor controls the first block and the offset controls the rest. Reuse those two blocks and take the larger of the two peaks before applying a demand charge. The development experiment evaluated 17,052 setting pairs using 744 annual profiles. The median time ratio across twelve comparisons was **7.915×**. We found no changed eligibility decision or minimum cost to half a cent in the comparison. The timing covers that calculation alone.

On a larger discrete search, 14,306 profiles covered [15,214,303 settings](tables/reset_schedule.csv) across three plants. All 27 minima at nine reserve levels per plant were recomputed directly. Continuous settings, alternative hardware and different flows can admit better solutions.

[Cooling calculation](figures/reset.png) · [Controller costs](figures/efficiency.png) · [Search limits](tables/cost_caps.csv)

## Which results travel with the submission?

[The submitted agent](https://github.com/mironovrs/proofline-ple/tree/bc614802586927aef719253c3f88134744f5676a) includes 24 packages from a separate Ministral generation. The [manifest](https://github.com/mironovrs/proofline-ple/blob/bc614802586927aef719253c3f88134744f5676a/artifacts/manifest.json) identifies the [generating commit](https://github.com/mironovrs/proofline-ple/tree/ba1d09144f20edb14f643a6fcb486f6e3abad577). The serving configuration changed to Google’s sponsored Gemini 4 Neon model. I kept four application deliveries and one specification out of both public exports to avoid disclosing application histories or source templates. The five absent tasks score zero. Both judges saw the same supplied files. Qwen's release mean is 0.4904, compared with 0.4623 on the previous export. Automatic grades are reused for the second model.

![The grades before and after the same judge reads the original files again.](figures/readings.png)

**A stable average can hide a moving judge.** In the new export the same local judge read the same files twice. Its two overall means were 0.4603 and 0.4610. The mean absolute change on 13 tasks with a rubric was **0.1415**. Six grades rose and four fell. The movements [cancelled by 98.9% in aggregate](METHODS.md#how-can-the-same-mean-hide-different-readings). A comparison against the earlier export favoured this version by 0.0689 at first reading. On replay the earlier files led by 0.0021. I would want fresh tasks and a more reliable judge before drawing a conclusion about that difference.

The [generation settings](tables/trees.csv) make the local model, ablation and search changes reproducible. The [methods](METHODS.md) separate replay from regeneration and identify software, models, partial runs and failure criteria. New generations can vary. The benchmark tasks, application states, evaluator code, raw logs and credentials are outside this research branch.

Roman Mironov · I used AI assistance with software, analysis and writing. Code is [Apache 2.0](../LICENSE). Original writing and figures are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See [attribution](../README.md#attribution-and-use).
