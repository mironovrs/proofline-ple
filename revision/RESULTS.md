# Paired local measurements

M denotes Ministral 8B and Q denotes Qwen 3.5 9B. Both generated work. Each local judge read the same output where the task called for judgment. Twelve automatic tasks have one score recorded twice. The general and initial rows come from the earlier study. The revision is a later pass on the same roster. A row is an average of 29 grades. Usage is summed once.

| Actor | Procedure | M grade | Q grade | Fresh input | Cache | Output | Tokens | Seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| M | general | 0.033395 | 0.010553 | 1383262 | 13216869 | 210745 | 14810876 | 3545 |
| M | initial | 0.558381 | 0.616862 | 296984 | 7461 | 20826 | 325271 | 727 |
| M | revised | 0.576298 | 0.569421 | 272920 | 1904 | 20309 | 295133 | 722 |
| Q | general | 0.067715 | 0.031679 | 4592187 | 10762090 | 412828 | 15767105 | 5412 |
| Q | initial | 0.552241 | 0.573504 | 309322 | 2313 | 47677 | 359312 | 1123 |
| Q | revised | 0.593766 | 0.532199 | 278371 | 0 | 40656 | 319027 | 814 |

## How much changes with the judge?

Each entry below is a mean change from initial to revised on the same task and actor. A common judge reads both versions per task. The last row averages actors within task before choosing a judge. Summing the smaller of the two differences on each task gives the lowest possible mean over these choices. Taking the larger gives the highest. The two endpoints describe observed judgments only. They give no estimate of uncertainty on new tasks.

| Actor | M change | Q change | Lowest | Highest |
| --- | --- | --- | --- | --- |
| M | 0.017916 | -0.047441 | -0.071426 | 0.041901 |
| Q | 0.041525 | -0.041305 | -0.083148 | 0.083368 |
| MQ | 0.029721 | -0.044373 | -0.069187 | 0.054535 |

For a fixed judge, omit each of the 29 tasks in turn. The ranges below bound the mean change on the remaining 28. Each omission removes both versions and, for MQ, both actors.

| Actor | M minimum | M maximum | Q minimum | Q maximum |
| --- | --- | --- | --- | --- |
| M | -0.001643 | 0.037787 | -0.062309 | -0.027329 |
| Q | 0.023091 | 0.060599 | -0.055486 | -0.015664 |
| MQ | 0.017632 | 0.043042 | -0.053423 | -0.025951 |

## Whose grade increased?

A positive change is a gain. A tie counts as no increase. In the last row each actor must have the same direction under both judges, including ties. Any disagreement for either actor puts the task in the sensitive column.

| Judge | Both actors | Only M | Only Q | Neither | Sensitive |
| --- | --- | --- | --- | --- | --- |
| M | 10 | 5 | 3 | 11 | 0 |
| Q | 6 | 1 | 6 | 16 | 0 |
| both | 5 | 1 | 0 | 8 | 15 |

## Do the largest grade gaps imply different work?

Subtract the current Q actor grade from the M actor grade on each task under one judge. On three report tasks the two actors and the M export have identical document members. The recorded messages differ only by a file digest. The binary wrappers differ and one grade per actor came from generation, the other from replay. See the [matching rule](METHODS.md#do-two-reports-say-the-same-thing).

| Task | M actor, M judge | Q actor, M judge | M actor, Q judge | Q actor, Q judge |
| --- | --- | --- | --- | --- |
| fill-compaction-acceptance | 0.916667 | 0.675926 | 0.527778 | 0.018519 |
| footing-settlement-verification | 0.725806 | 0.645161 | 0.403226 | 0.741935 |
| shoring-design-verification | 0.811475 | 0.713115 | 0.975410 | 0.114754 |

The signed share divides the group sum by the 29-task sum. It can exceed one or fall below zero when effects offset. The absolute share uses sums of absolute gaps instead. The remaining rows show sensitivity to the three records. All 29 stay in the reported means.

| Judge | Subset | Tasks | Sum | Mean | Signed share | Absolute share |
| --- | --- | --- | --- | --- | --- | --- |
| M | All | 29 | -0.506592 | -0.017469 | 1.000000 | 1.000000 |
| M | Matching reports | 3 | 0.419746 | 0.139915 | -0.828568 | 0.182880 |
| M | Remaining | 26 | -0.926338 | -0.035628 | 1.828568 | 0.817120 |
| Q | All | 29 | 1.079449 | 0.037222 | 1.000000 | 1.000000 |
| Q | Matching reports | 3 | 1.031206 | 0.343735 | 0.955308 | 0.525162 |
| Q | Remaining | 26 | 0.048243 | 0.001856 | 0.044692 | 0.474838 |

## Nine archive tasks with automatic scores

The first two conditions keep each controller and its tools but bypass domain dispatch. The third uses the same nine observations from the revised full run. Each comparison uses the same model on the same nine tasks. The last two columns of the second table show the smallest and largest mean change when leaving one task out.

| Actor | Procedure | Tasks | Above zero | Mean | Tokens | Seconds |
| --- | --- | --- | --- | --- | --- | --- |
| M | First controller | 9 | 0 | 0.000000 | 4892367 | 958 |
| M | Revised controller | 9 | 0 | 0.000000 | 4473476 | 2556 |
| M | Revised with dispatch | 9 | 9 | 0.360924 | 49164 | 219 |

| Actor | Intervention | Higher | Equal | Lower | Change | Low | High |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M | Change controller | 0 | 9 | 0 | 0.000000 | 0.000000 | 0.000000 |
| M | Restore dispatch | 9 | 0 | 0 | 0.360924 | 0.308028 | 0.378262 |

The archive screen counts deliveries that passed basic format checks. The last column counts scores of zero among these readable deliveries. Both controllers ran with specialist dispatch off.

| Actor | Controller | No named ZIP | Other format issue | Readable | Readable with zero |
| --- | --- | --- | --- | --- | --- |
| M | earlier | 4 | 4 | 1 | 1 |
| M | candidate | 4 | 3 | 2 | 2 |

## Separately generated release files

Both exports use identical eligibility masks. All three means include five fixed zeros. The last two columns measure the absolute change from the original M grade to another M reading of the very same files, on shared tasks requiring judgment.

| Export | First M | Replay M | Replay Q | Mean movement | Largest movement |
| --- | --- | --- | --- | --- | --- |
| Initial | 0.391419 | 0.463134 | 0.462307 | 0.171237 | 0.480520 |
| Revised | 0.460323 | 0.460998 | 0.490446 | 0.141498 | 0.297297 |
