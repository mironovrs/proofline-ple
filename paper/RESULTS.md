# Proofline measurements

Computed from the public tables by paper/check.py. File checks and local grades cannot establish a Kaggle rank.

## Two models and two ways to work

These local means retain every measured zero. The first grade column always uses Ministral when the kit calls for judgment. The other column uses Qwen on those same outputs. Input includes cache. Total counts input plus output once. Seconds are summed agent time.

| Actor | Procedure | M grade | Q grade | Input | Cached | Output | Total | Seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ministral | general | 0.033395 | 0.010553 | 14,600,131 | 13,216,869 | 210,745 | 14,810,876 | 3,545 |
| Ministral | full | 0.558381 | 0.616862 | 304,445 | 7,461 | 20,826 | 325,271 | 727 |
| Qwen | general | 0.067715 | 0.031679 | 15,354,277 | 10,762,090 | 412,828 | 15,767,105 | 5,412 |
| Qwen | full | 0.552241 | 0.573504 | 311,635 | 2,313 | 47,677 | 359,312 | 1,123 |

### Same task IDs as the later delivery

The study and the submission used different versions. This table partitions the study by the release decision. The five omitted tasks have real local observations here. In the release they always count as zero. Equal IDs do not imply equal files.


| Actor | Procedure | Judge | Mean on 24 | Mean on 5 | Five zeros, mean on 29 |
| --- | --- | --- | --- | --- | --- |
| Ministral | general | Ministral | 0.03550 | 0.02331 | 0.02938 |
| Ministral | general | Qwen | 0.01112 | 0.00782 | 0.00920 |
| Ministral | full | Ministral | 0.53591 | 0.66623 | 0.44351 |
| Ministral | full | Qwen | 0.60495 | 0.67402 | 0.50065 |
| Qwen | general | Ministral | 0.08182 | 0.00000 | 0.06771 |
| Qwen | general | Qwen | 0.03828 | 0.00000 | 0.03168 |
| Qwen | full | Ministral | 0.53083 | 0.65501 | 0.43931 |
| Qwen | full | Qwen | 0.54854 | 0.69335 | 0.45396 |

### Paired gains by grade type

Changes are full minus general. Counts in parentheses give gains, ties and losses on paired tasks. Each task carries the same weight.

| Actor | Scoring | n | General M | Full M | Change M | Median change M | Change Q |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Ministral | all | 29 | 0.03339 | 0.55838 | +0.52499 (29/0/0) | +0.49180 | +0.60631 (29/0/0) |
| Ministral | checks | 12 | 0.00000 | 0.50771 | +0.50771 (12/0/0) | +0.34130 | +0.50771 (12/0/0) |
| Ministral | checks-judge | 3 | 0.00000 | 0.56975 | +0.56975 (3/0/0) | +0.49364 | +0.57356 (3/0/0) |
| Ministral | rubric | 14 | 0.06917 | 0.59938 | +0.53020 (14/0/0) | +0.54730 | +0.69784 (14/0/0) |
| Qwen | all | 29 | 0.06771 | 0.55224 | +0.48453 (28/0/1) | +0.38571 | +0.54182 (29/0/0) |
| Qwen | checks | 12 | 0.00000 | 0.50938 | +0.50938 (12/0/0) | +0.35000 | +0.50938 (12/0/0) |
| Qwen | checks-judge | 3 | 0.00000 | 0.56975 | +0.56975 (3/0/0) | +0.49364 | +0.56975 (3/0/0) |
| Qwen | rubric | 14 | 0.14027 | 0.58523 | +0.44496 (13/0/1) | +0.41994 | +0.56365 (14/0/0) |

The minimum screen inspects our own outputs. A readback is a logged file API read after the last write to at least one path. Shell operations are outside the readback count. The 0.35 cut is descriptive.

| Actor | Procedure | Open | Missing | Parts | Format | Readback | Open below 0.35 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Ministral | general | 8 | 6 | 4 | 11 | 4 | 8 |
| Ministral | full | 29 | 0 | 0 | 0 | 29 | 9 |
| Qwen | general | 7 | 20 | 0 | 2 | 1 | 5 |
| Qwen | full | 29 | 0 | 0 | 0 | 29 | 10 |

### Which tasks improved?

Signs below refer to the primary grade. Each row describes a change within each model.

| Ministral | Qwen | Tasks |
| --- | --- | --- |
| higher | lower | 1 |
| higher | higher | 28 |

Sensitivity of full-procedure grades to replacing the local judge. The two evaluations also differ in time and sampling.

| Scoring | Pairs | Mean Q minus M | Mean absolute | Median absolute |
| --- | --- | --- | --- | --- |
| checks-judge | 6 | +0.00190 | 0.00190 | 0.00000 |
| rubric | 28 | +0.08218 | 0.22515 | 0.17567 |

Among the 65 mixed and rubric pairs sent through replay scoring, the median absolute gap was 0.03658. The mean was 0.12731. For three mixed tasks the Qwen control supplied no file the grader could read. The kit assigned zero on replay before calling a judge. Those zeros remain in the 29-task means.

### Where did the gains come from?

Group each pair by the general procedure’s delivery. Empty means the kit found nothing the grader reads. The other two groups separate usable exports by our own stricter file screen. The last column divides the group’s summed change by 29. It is an accounting identity, not a causal attribution. All full deliveries passed both screens.


| Actor | General delivery | Pairs | Positive general | General M | Full M | Contribution |
| --- | --- | --- | --- | --- | --- | --- |
| Ministral | Empty | 4 | 0 | 0.00000 | 0.30488 | +0.04205 |
| Ministral | Screen failed | 17 | 5 | 0.04734 | 0.54344 | +0.29081 |
| Ministral | Opened | 8 | 3 | 0.02045 | 0.71688 | +0.19212 |
| Qwen | Empty | 12 | 0 | 0.00000 | 0.46365 | +0.19185 |
| Qwen | Screen failed | 10 | 2 | 0.05141 | 0.55662 | +0.17421 |
| Qwen | Opened | 7 | 4 | 0.20709 | 0.69787 | +0.11846 |

## Removing the numerical routes

All nine archive tasks with check-only scoring. The middle arm leaves the contract pass, guidance and keyed checks enabled.

| Actor | Procedure | Open | Positive | Mean | Tokens | Seconds |
| --- | --- | --- | --- | --- | --- | --- |
| Ministral | general | 0 | 0 | 0.000000 | 4,835,139 | 752 |
| Ministral | extra tools only | 0 | 0 | 0.000000 | 4,953,793 | 1099 |
| Ministral | full | 9 | 9 | 0.354071 | 44,792 | 187 |
| Qwen | general | 1 | 0 | 0.000000 | 4,987,699 | 1574 |
| Qwen | extra tools only | 0 | 0 | 0.000000 | 4,905,448 | 2056 |
| Qwen | full | 9 | 9 | 0.356296 | 52,879 | 333 |

Extra tools without dispatch, nine tasks per actor. The job counts in the first two columns indicate use of at least the soft token budget and at least one command start. Reads and writes count direct API events, including temporary files. Shell transfers are outside those counters. A final readback job has a read after the last direct write to at least one path. Events do not establish success.

| Actor | At budget | Any command | Commands | Reads | Writes | Any write | Final readback |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Ministral | 9 | 9 | 163 | 97 | 41 | 9 | 0 |
| Qwen | 9 | 9 | 127 | 196 | 5 | 4 | 0 |

## Does the sign depend on which local grade we use?

Shared uses the same local judge column on both sides of each task. Separate lets the column change between the two sides too. Mechanical grades and the three empty mixed exports stay fixed. The range is over all assignments of these observed grades. It says nothing about another judge or a fresh run. The shared endpoints were cross-checked against all 131,072 assignments in each contrast.

| Difference | Judges | Minimum mean | Maximum mean | Always higher | Always lower | Always tied | Other | Higher on checks |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Ministral full minus general | shared | +0.50195 | +0.62935 | 29 | 0 | 0 | 0 | 12/12 |
| Ministral full minus general | separate | +0.49597 | +0.63533 | 29 | 0 | 0 | 0 | 12/12 |
| Qwen full minus general | shared | +0.44908 | +0.57727 | 28 | 0 | 0 | 1 | 12/12 |
| Qwen full minus general | separate | +0.44018 | +0.58617 | 28 | 0 | 0 | 1 | 12/12 |
| Qwen minus Ministral, full | shared | -0.08681 | +0.03731 | 3 | 3 | 13 | 10 | 2/12 |
| Qwen minus Ministral, full | separate | -0.13364 | +0.08414 | 2 | 3 | 12 | 12 | 2/12 |

The last column counts strict gains among the twelve automatic tasks already included in the other counts. Other includes any change of sign or movement into or out of a tie.

## Coverage by engineering discipline

The coverage column counts files shared from the later release. The grades use all tasks in each discipline in the earlier controlled study. M is Ministral and Q is Qwen. Both columns use the local Ministral judge where needed.

| Discipline | Tasks | Checks | Mixed | Rubric | Coverage | M general | M full | M change | Q general | Q full | Q change |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Civil | 9 | 2 | 1 | 6 | 9 | 0.0938 | 0.6496 | +0.5558 | 0.2141 | 0.7128 | +0.4987 |
| Electrical | 9 | 3 | 1 | 5 | 4 | 0.0129 | 0.5937 | +0.5808 | 0.0000 | 0.5692 | +0.5692 |
| Mechanical | 7 | 4 | 0 | 3 | 7 | 0.0011 | 0.5588 | +0.5577 | 0.0052 | 0.4836 | +0.4783 |
| Structural | 4 | 3 | 1 | 0 | 4 | 0.0000 | 0.2730 | +0.2730 | 0.0000 | 0.2730 | +0.2730 |

The discipline mix itself changes. Mechanical engineering represents 7 of the 29 development tasks and 23 of the 56 announced hidden tasks. The task types and wording within each discipline can also change. No score is projected from these proportions.

## Files in the submission

The kit manifest identifies a clean run of `a6907b16ae7940758b5f5a1a5f22bc5429cead09`. All 24 output files and 24 final messages matched their Git blob IDs. Every message contains the actual filename and one matching SHA-256 digest. The 24 digests are different. The first grades matched the manifest. The submission switches the YAML to the sponsored model.

Original is the full local study. The next line excludes the five withheld exports. The final three lines cover a fresh generation for the release, a Ministral replay and a Qwen replay of the same delivered files. Each uses the same five zeros. Qwen regraded the 13 mixed and rubric jobs only.

| Series | Mean over 29 | Mean on 24 | Positive over 29 |
| --- | --- | --- | --- |
| original | 0.558381 | 0.535912 | 29 |
| study_on_shared | 0.443513 | 0.535912 | 24 |
| submitted_files | 0.391419 | 0.472965 | 24 |
| submitted_replay | 0.463134 | 0.559621 | 24 |
| submitted_qwen | 0.462307 | 0.558620 | 23 |

Generating the 24 saved packages took 180,233 reported tokens and 444 agent seconds. Replay does not generate any new files.

Same files at Ministral replay. Counts give increases, ties and decreases relative to the first grades.

| Scoring | Pairs | Change | Mean absolute | Max absolute |
| --- | --- | --- | --- | --- |
| checks | 11 | +0.00000 (0/11/0) | 0.000000 | 0.000000 |
| checks-judge | 3 | +0.00000 (0/3/0) | 0.000000 | 0.000000 |
| rubric | 10 | +0.20797 (9/0/1) | 0.222608 | 0.480520 |

A second local judge on the same release. The Qwen column reuses the 11 check-only grades. All differences are relative to the first Ministral grades. There was no regeneration or selection by judge.

| Scoring | Pairs | Change | Mean absolute | Max absolute |
| --- | --- | --- | --- | --- |
| checks | 11 | +0.00000 (0/11/0) | 0.000000 | 0.000000 |
| checks-judge | 3 | +0.00381 (1/2/0) | 0.003809 | 0.011428 |
| rubric | 10 | +0.20443 (7/0/3) | 0.326380 | 0.968992 |

### Do close release averages imply close grades?

Compare the two replays of the same delivered work, Qwen minus Ministral. The 11 automatic grades and five zeros are fixed.


| Scoring | Pairs | Signed mean | Mean absolute | Sum of differences |
| --- | --- | --- | --- | --- |
| rubric | 10 | -0.00354 (5/0/5) | 0.318586 | -0.035430 |
| checks-judge | 3 | +0.00381 (1/2/0) | 0.003809 | +0.011428 |

The sums divided by 29 give -0.000828 across the entire development set. Opposing differences can cancel.

### Two preceding issues with the same publication filter

The reader revision added checks on cable identities and the intended register. The final change dealt with unfamiliar archive instructions. Every version was run from a clean checkout. Only the complete last set of 24 exports enters the submission. Both earlier versions are included for sensitivity.

| Run | First grading over 29 | Replay over 29 | Generation tokens | Agent seconds |
| --- | --- | --- | --- | --- |
| Draft | 0.464023 | 0.472006 | 179,598 | 463 |
| Reader | 0.464342 | 0.460107 | 181,171 | 509 |
| Release | 0.391419 | 0.463134 | 180,233 | 444 |

### Four rewritten documents

The draft replaced lengthy source quotations in these four workflows. The release ran them again. The replay columns measure the same generated packages a second time. These changes confound language, numerical work, the generation trial and the judgment itself.

| Task | Study | Draft | Draft replay | Release | Release replay |
| --- | --- | --- | --- | --- | --- |
| eor-review-corrections | 0.301569 | 0.301569 | 0.301569 | 0.301569 | 0.301569 |
| foundation-strategy | 0.493644 | 0.493644 | 0.493644 | 0.493644 | 0.493644 |
| emergency-spillway-check | 0.702703 | 0.972973 | 0.675676 | 0.432432 | 0.675676 |
| fire-solve-convergence | 0.418605 | 0.209302 | 0.612403 | 0.031008 | 0.48062 |

## Repeated judgments of the same files

Ten shared rubric tasks in each of three generation runs. Within a row the same files and final messages are judged again. A change is the replay minus the first measurement. Parentheses show increases, ties and decreases.

| Run | First | Replay | Mean absolute | Max absolute | Mean change |
| --- | --- | --- | --- | --- | --- |
| draft | 0.5901 | 0.6133 | 0.3133 | 0.5000 | +0.02315 (6/0/4) |
| reader | 0.5911 | 0.5788 | 0.2843 | 0.5481 | -0.01228 (5/0/5) |
| release | 0.3796 | 0.5876 | 0.2226 | 0.4805 | +0.20797 (9/0/1) |

Across all 30 regrades the mean absolute difference was 0.27340. These are repeated measurements on ten projects.

Each pair of versions gets a direction of change at generation and a second direction on replay. A tie on either occasion has its own column. Matched means every uncompressed Office member agreed, with only the verified output digest changing in the final message. The last two columns give the contribution of the matched subset to the difference over all 29, aggregated separately at each grading.

| Earlier | Later | Same direction | Tie | Reversal | Matched | First / 29 | Replay / 29 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| draft | reader | 3 | 1 | 6 | 6 | +0.007273 | -0.016268 |
| draft | release | 7 | 1 | 2 | 5 | -0.046800 | -0.031017 |
| reader | release | 5 | 0 | 5 | 6 | -0.060248 | -0.002785 |

There were 13 reversals, 2 comparisons with at least one tie and 15 agreeing directions. Each version participates in two pairs.

### Which changes involved different document contents?


| Task | Matched | Reader first | Reader replay | Release first | Release replay |
| --- | --- | --- | --- | --- | --- |
| emergency-spillway-check | no | 0.9730 | 0.7027 | 0.4324 | 0.6757 |
| engineers-estimate-check | yes | 0.5652 | 0.3261 | 0.5435 | 0.5652 |
| fill-compaction-acceptance | yes | 0.5000 | 0.9074 | 0.4444 | 0.6944 |
| fire-solve-convergence | yes | 0.5271 | 0.4264 | 0.0310 | 0.4806 |
| fire-test-validation-memo | yes | 0.5673 | 0.0192 | 0.1683 | 0.4760 |
| footing-settlement-verification | yes | 0.5161 | 0.5968 | 0.2742 | 0.2903 |
| landscape-sheet-revision | no | 0.7273 | 0.4026 | 0.5195 | 0.6494 |
| les-mesh-resolution | no | 0.3171 | 0.7927 | 0.8537 | 0.7805 |
| shoring-design-verification | yes | 0.8279 | 0.8607 | 0.2951 | 0.5492 |
| solar-supplemental-review | no | 0.3896 | 0.7532 | 0.2338 | 0.7143 |

The matched group accounted for 82.6% of the net change at first grading. Version comparisons include generation variability, container metadata, file digests and judgment. The cleaner comparison is the same export graded twice. No cause is assigned to a change in a single document.

## Which files actually changed?

M and Q denote actors. The first comparison uses the full study procedures. The other comparisons use the three later publication candidates. Each fraction is the number of matches among comparable pairs. A missing file or an unreadable projection is excluded from that particular denominator. Application snapshots are excluded throughout.

| Pair | Tasks | Exact files | Selected contents | Final message |
| --- | --- | --- | --- | --- |
| M vs Q | 29 | 3/29 | 8/29 | 2/29 |
| Draft vs release | 24 | 4/24 | 13/24 | 3/24 |
| Reader vs release | 24 | 4/24 | 13/24 | 2/24 |


| Pair | Scoring | Tasks | Exact files | Selected contents | Final message |
| --- | --- | --- | --- | --- | --- |
| M vs Q | checks | 12 | 3/12 | 3/12 | 2/12 |
| M vs Q | checks-judge | 3 | 0/3 | 0/3 | 0/3 |
| M vs Q | rubric | 14 | 0/14 | 5/14 | 0/14 |
| Draft vs release | checks | 11 | 4/11 | 6/11 | 3/11 |
| Draft vs release | checks-judge | 3 | 0/3 | 2/3 | 0/3 |
| Draft vs release | rubric | 10 | 0/10 | 5/10 | 0/10 |
| Reader vs release | checks | 11 | 4/11 | 5/11 | 2/11 |
| Reader vs release | checks-judge | 3 | 0/3 | 2/3 | 0/3 |
| Reader vs release | rubric | 10 | 0/10 | 6/10 | 0/10 |

Exact compares paths and all file bytes. Selected compares named ZIP contents, Word document XML, workbook worksheets and shared strings, and DXF entity lines. Other formats retain their bytes. These projections can miss meaningful differences. Matching them does not certify design equivalence.

## First routing decision under text changes

Only the first function call is traced. This is an offline text test on 29 briefs. A changed decision can be appropriate when a filename changes. No task is solved or scored in this diagnostic.

| Trial | Texts changed | Narrow | Office | General | Same narrow /16 | Same call /29 |
| --- | --- | --- | --- | --- | --- | --- |
| original | 0 | 16 | 13 | 0 | 16 | 29 |
| whitespace | 26 | 16 | 13 | 0 | 16 | 29 |
| upper_suffix | 27 | 2 | 15 | 12 | 2 | 15 |
| revision | 27 | 2 | 15 | 12 | 2 | 15 |
| mask | 27 | 1 | 10 | 18 | 1 | 9 |

### A check-only difference in the device takeoff

This is a post hoc comparison of five first generations with the M study files as reference. The question is an optional cost-review section added to the basis. A change in the recorded grade cannot by itself establish the cause.

| Generation | Grade | Exact CSVs | Same main text | Question present | Same full note |
| --- | --- | --- | --- | --- | --- |
| study_M | 0.330435 | 4/4 | Yes | Yes | Yes |
| study_Q | 0.347826 | 4/4 | Yes | Yes | No |
| draft_M | 0.330435 | 4/4 | Yes | No | No |
| reader_M | 0.330435 | 4/4 | Yes | No | No |
| release_M | 0.330435 | 4/4 | Yes | No | No |

## Reviewing an unfamiliar archive request

Synthetic review only. Each actor proposes requirements once per brief. For each proposal we test a clean archive, a reordered one, and one fault at a time. An alert counts as a detection only if the corresponding clean archive was accepted. Exact requires every requested inner path and label, without additions. The oracle control supplies the intended requirements directly.

| Panel | Actor | Version | Exact | Members | Labels | Extra members | Extra labels | Calls | Tokens | Errors |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| root | Oracle | given | 24/24 | 72/72 | 216/216 | 0 | 0 | 0 | 0 | 0 |
| root | Ministral | before | 1/24 | 7/72 | 19/216 | 0 | 0 | 24 | 18015 | 0 |
| root | Ministral | after | 12/24 | 55/72 | 166/216 | 0 | 0 | 24 | 19891 | 0 |
| root | Qwen | before | 7/24 | 24/72 | 63/216 | 0 | 9 | 24 | 34383 | 0 |
| root | Qwen | after | 17/24 | 51/72 | 153/216 | 0 | 0 | 24 | 41372 | 0 |
| nested | Oracle | given | 12/12 | 24/24 | 84/84 | 0 | 0 | 0 | 0 | 0 |
| nested | Ministral | before | 0/12 | 0/24 | 0/84 | 0 | 0 | 12 | 7788 | 0 |
| nested | Ministral | after | 10/12 | 22/24 | 74/84 | 0 | 0 | 12 | 9230 | 0 |
| nested | Qwen | before | 3/12 | 6/24 | 21/84 | 0 | 0 | 12 | 14927 | 0 |
| nested | Qwen | after | 8/12 | 18/24 | 63/84 | 1 | 0 | 12 | 18212 | 0 |

Paired changes in whether the entire contract was recovered.

| Panel | Actor | Gained | Unchanged | Lost |
| --- | --- | --- | --- | --- |
| root | Ministral | 11 | 13 | 0 |
| root | Qwen | 13 | 8 | 3 |
| nested | Ministral | 10 | 2 | 0 |
| nested | Qwen | 6 | 5 | 1 |

Control alerts are undesirable. The other columns report detections. The last fault changes a data value while preserving every required label.

| Panel | Actor | Version | Control alerts | Missing | Misplaced | CSV column | JSON key | Excel tab | Wrong value |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| root | Oracle | given | 0/48 | 72/72 | 72/72 | 96/96 | 72/72 | 48/48 | 0/24 |
| root | Ministral | before | 0/48 | 7/72 | 7/72 | 4/96 | 9/72 | 6/48 | 0/24 |
| root | Ministral | after | 0/48 | 55/72 | 55/72 | 96/96 | 42/72 | 28/48 | 0/24 |
| root | Qwen | before | 2/48 | 21/72 | 21/72 | 28/96 | 21/72 | 14/48 | 0/24 |
| root | Qwen | after | 0/48 | 51/72 | 51/72 | 68/96 | 51/72 | 34/48 | 0/24 |
| nested | Oracle | given | 0/24 | 24/24 | 24/24 | 48/48 | 36/36 | n/a | 0/12 |
| nested | Ministral | before | 0/24 | 0/24 | 0/24 | 0/48 | 0/36 | n/a | 0/12 |
| nested | Ministral | after | 0/24 | 22/24 | 22/24 | 44/48 | 30/36 | n/a | 0/12 |
| nested | Qwen | before | 0/24 | 6/24 | 6/24 | 12/48 | 9/36 | n/a | 0/12 |
| nested | Qwen | after | 2/24 | 16/24 | 16/24 | 32/48 | 24/36 | n/a | 0/12 |

## Five search limits

Twenty-four tasks stay at their default outcome. The other five are independently evaluated at each limit vector. Bridge and stress are follow-up probes.

| Level | Mean on five | Mean on 29 | Tokens | Agent seconds |
| --- | --- | --- | --- | --- |
| small | 0.402377 | 0.538975 | 325,747 | 727 |
| medium | 0.517521 | 0.558827 | 325,478 | 734 |
| bridge | 0.513911 | 0.558205 | 325,268 | 739 |
| default | 0.514934 | 0.558381 | 325,271 | 727 |
| stress | 0.516134 | 0.558588 | 325,963 | 770 |

The campus project contributed 0.019276 of the 0.019852 initial increase (97.1%). Default minus medium was -0.000446. Stress minus default was +0.000207.

At default the distance to 1 was 0.441619. Perfecting only the five varied tasks could add at most 0.083632 to the 29-task mean. These are arithmetic ceilings.

## What if cached input is free?

Full divided by general over the same 29 tasks. Within each actor the two procedures face the same fixed rates. Cached input can cost anything from zero to the fresh rate. Output can have any nonnegative rate. At least one charged category must have a positive rate.

| Actor | All input ratio | Fresh input ratio | Output ratio | Low cost ratio | High cost ratio |
| --- | --- | --- | --- | --- | --- |
| Ministral | 0.02085 | 0.21470 | 0.09882 | 0.02085 | 0.21470 |
| Qwen | 0.02030 | 0.06736 | 0.11549 | 0.02030 | 0.11549 |

The first count is how often full cannot be more expensive for any such rates on an individual task. The next count also requires a strictly higher full grade at each of the two measured common judges.

| Actor | General fresh | Full fresh | No higher cost | And higher grade |
| --- | --- | --- | --- | --- |
| Ministral | 1,383,262 | 296,984 | 25 | 25 |
| Qwen | 4,592,187 | 309,322 | 28 | 27 |

Only reported actor tokens enter this sensitivity check. Caching depends on the local serving conditions. The calculation does not predict actual charges or a hidden run.

## What changes on a finer wind mesh?

One fixed order, four grids, three support treatments. Reaction and shear use different units. Each has its own normalization to the issued L2 value. L1 mean is the largest absolute signed shear after averaging on L1 patches, relative to the L2 cell peak. Demand ratios use the strength assigned in each zone.


| Support | Mesh | Elements | Reaction | Cell peak | L1 mean | Cell ratio | L2 mean ratio | Zones over | Cells over |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| snap | L1 | 396 | 0.99648 | 0.78777 | 0.78777 | 0.68629 | — | 0 | 0 |
| snap | L2 | 1584 | 1.00000 | 1.00000 | 0.80307 | 0.78902 | 0.78902 | 0 | 0 |
| snap | L3 | 6336 | 1.00179 | 1.24384 | 0.81285 | 0.97924 | 0.78816 | 0 | 0 |
| snap | L4 | 25344 | 1.00268 | 1.58583 | 0.81533 | 1.34564 | 0.77386 | 2 | 4 |
| point | L1 | 396 | 0.99679 | 0.79736 | 0.79736 | 0.70457 | — | 0 | 0 |
| point | L2 | 1584 | 1.00026 | 0.99849 | 0.80195 | 0.78419 | 0.78419 | 0 | 0 |
| point | L3 | 6336 | 1.00192 | 1.24117 | 0.81167 | 0.97090 | 0.77935 | 0 | 0 |
| point | L4 | 25344 | 1.00270 | 1.58867 | 0.81586 | 1.34805 | 0.77664 | 2 | 4 |
| width | L1 | 396 | 0.99672 | 0.79806 | 0.79806 | 0.70517 | — | 0 | 0 |
| width | L2 | 1584 | 1.00013 | 1.00004 | 0.80346 | 0.78219 | 0.78219 | 0 | 0 |
| width | L3 | 6336 | 1.00190 | 1.24589 | 0.81347 | 0.97610 | 0.77886 | 0 | 0 |
| width | L4 | 25344 | 1.00277 | 1.60545 | 0.81795 | 1.36229 | 0.77907 | 2 | 4 |

L2 to L3, relative to the finer grid. Wall reaction 0.178%, largest cell shear 19.604%, largest L1 mean 1.204%.

L3 to L4, relative to the finer grid. Wall reaction 0.089%, largest cell shear 21.565%, largest L1 mean 0.303%.

The L4 cell ratio and the ratio after averaging back to L2 answer different questions. Neither establishes the physical contact model, a permissible averaging rule or the reason for a grade.

## How many candidate layouts are enough?

One campus task, kit score and measured actor costs. Each 29-task column substitutes that row for the site task and holds 28 observations fixed at the full Ministral setting. Seven intermediate settings were added after seeing the joint search curve.

| Attempts | Retained | Internal pass | Site grade | Seconds | Tokens | Mean (29) | Seconds (29) | Tokens (29) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4 | 3 | 0 | 0.441 | 13 | 3203 | 0.539105276 | 731 | 325724 |
| 8 | 4 | 0 | 0.441 | 12 | 3212 | 0.539105276 | 730 | 325733 |
| 12 | 5 | 0 | 0.441 | 27 | 2784 | 0.539105276 | 745 | 325305 |
| 16 | 6 | 0 | 0.441 | 7 | 2546 | 0.539105276 | 725 | 325067 |
| 20 | 8 | 0 | 0.441 | 20 | 2941 | 0.539105276 | 738 | 325462 |
| 24 | 9 | 0 | 0.441 | 10 | 2916 | 0.539105276 | 728 | 325437 |
| 28 | 9 | 0 | 0.441 | 7 | 2555 | 0.539105276 | 725 | 325076 |
| 32 | 10 | 1 | 1.0 | 11 | 2945 | 0.558381138 | 729 | 325466 |
| 64 | 19 | 1 | 1.0 | 12 | 2967 | 0.558381138 | 730 | 325488 |
| 256 | 77 | 1 | 1.0 | 15 | 2664 | 0.558381138 | 733 | 325185 |
| 3000 | 925 | 1 | 1.0 | 9 | 2750 | 0.558381138 | 727 | 325271 |
| 12000 | 3562 | 1 | 1.0 | 39 | 3315 | 0.558381138 | 757 | 325836 |

The site score equals 1 at every measured level from 32 through 12,000. In these single trials the observed room to improve just this score falls to zero.

A separate search with fixed parsed limits uses twenty seeds of the same generator. Counts reflect internal checks. No grade or model call enters these observations.

| Attempts | Clean | Flagged | No layout | Median retained |
| --- | --- | --- | --- | --- |
| 4 | 2 | 15 | 3 | 1.0 |
| 8 | 3 | 17 | 0 | 3.0 |
| 12 | 5 | 15 | 0 | 3.0 |
| 16 | 5 | 15 | 0 | 4.0 |
| 20 | 9 | 11 | 0 | 5.5 |
| 24 | 11 | 9 | 0 | 7.0 |
| 28 | 12 | 8 | 0 | 8.0 |
| 32 | 14 | 6 | 0 | 10.0 |
| 64 | 20 | 0 | 0 | 18.0 |

## Cable register

Columns give register length and whether filenames are simplified or exact. Coverage changes are wide minus narrow. Interaction is the difference of those two changes.

| Series | Actor | 90 short | 90 exact | 146 short | 146 exact | Change short | Change exact | Interaction |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| pilot | ministral-8b | 0.274286 | 0.274286 | 0.914045 | 0.914045 | 0.639759 | 0.639759 | 0.000000 |
| repeat | ministral-8b | 0.274286 | 0.274286 | 0.914045 | 0.914045 | 0.639759 | 0.639759 | 0.000000 |
| repeat | qwen35-9b | 0.274286 | 0.274286 | 0.914045 | 0.914045 | 0.639759 | 0.639759 | 0.000000 |

Each comparison uses the first pilot as reference, including its self-comparison. Workbook content refers only to the xl/ tree. Drawing equality refers only to the ENTITIES section.

| Compared bytes | Matches | Files |
| --- | --- | --- |
| same_schedule | 12 | 12 |
| same_worksheets | 12 | 12 |
| same_workbook_content | 12 | 12 |
| same_drawing_entities | 12 | 12 |

Design note lines changed relative to the first pilot.

| Changed lines | Runs |
| --- | --- |
| 0 | 7 |
| 1 | 5 |

The next comparison uses the short-name, 90-row file in each four-run series as its own reference, including its self-comparison.

| Series | Actor | Identical note files | Files |
| --- | --- | --- | --- |
| pilot | ministral-8b | 3 | 4 |
| repeat | ministral-8b | 4 | 4 |
| repeat | qwen35-9b | 4 | 4 |

At nominal duty the first solution had 0.387943% neighboring-current reserve. The reported gaps were at most 0.

| Extra neighbor current (%) | Cost premium (%) | Resized | Reassigned |
| --- | --- | --- | --- |
| 0 | 0.000000 | 0 | 0 |
| 1 | 1.635216 | 3 | 2 |
| 5 | 2.267509 | 2 | 2 |
| 10 | 2.473417 | 2 | 2 |
| 15 | 4.345127 | 1 | 2 |
| 20 | 8.900302 | 3 | 1 |

## Repeated grading pilot


| Memo | Generation | Replay 1 | Replay 2 | Mean |
| --- | --- | --- | --- | --- |
| original | 0.782946 | 0.705426 | 0.364341 | 0.617571 |
| revised | 0.333333 | 0.790698 | 0.542636 | 0.555556 |

## What the duct positions change

The first two columns identify a fixed order on the heat stress path. Within each order the three temperature columns count placements within the thermal limit when the ground is 1 K cooler, at the assumed temperature and 1 K warmer. The grounding column counts thermally acceptable placements at nominal ambient where the recalculated grounding choice differs. The final two columns show thermal failures over all single exchanges of different circuits or moves into an empty duct.

| Premium % | Reserve % | Layouts | Cooler | Nominal | Warmer | Grounding differs | Swaps | Moves |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0.0000 | 0.388 | 1260 | 15 | 1 | 0 | 0 | 12/12 | 16/16 |
| 1.6352 | 4.050 | 2520 | 332 | 112 | 12 | 0 | 3/10 | 14/21 |
| 2.2675 | 5.298 | 2520 | 697 | 310 | 104 | 73 | 0/10 | 9/21 |
| 2.4734 | 10.228 | 1260 | 1114 | 923 | 726 | 104 | 0/12 | 2/16 |
| 2.4734 | 10.800 | 1260 | 1114 | 923 | 726 | 104 | 0/12 | 2/16 |
| 3.1057 | 11.300 | 1260 | 1260 | 1260 | 1258 | 448 | 0/12 | 0/16 |
| 3.7128 | 11.800 | 1260 | 1114 | 923 | 726 | 819 | 0/12 | 2/16 |
| 4.3451 | 15.316 | 1260 | 1260 | 1260 | 1258 | 1074 | 0/12 | 0/16 |
| 5.9596 | 18.648 | 1260 | 1260 | 1260 | 1260 | 848 | 0/12 | 0/16 |
| 8.9003 | 20.441 | 1260 | 1260 | 1260 | 1253 | 316 | 0/12 | 0/16 |

The first layout has +0.1829 K margin. The best alternative has -0.0400 K. Scaling operating heat from other circuits alone gives 0.4825% current reserve. The plot uses all other ducts including parallel runs, giving 0.3879%.

### Pricing an order for all placements

The sorted bound was checked on 120 synthetic banks (37,838 layouts) and on 33 order choices across 2 project banks (17,678 layouts). It matched all 10 worst-case margins on the original cost path to the recorded precision.
The three filters successively require thermal compliance, grounding area at least as large as recalculated, or exactly the recalculated size in every layout. Ground sizing uses the original ambient in all cases. These are separate optimized orders from a fixed menu.

| Required K | Filter | Premium % | Worst K | Resized | Layouts | Ground changes | Larger needed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | thermal | 3.00406 | 0.89050 | 1 | 1260 | 1035 | 1035 |
| 0 | no_larger | 4.34513 | 0.89050 | 1 | 1260 | 1074 | 0 |
| 0 | exact | 11.14710 | 10.15356 | 2 | 1260 | 0 | 0 |
| 1 | thermal | 4.59236 | 2.94819 | 1 | 1260 | 1189 | 1189 |
| 1 | no_larger | 5.95963 | 2.94819 | 1 | 1260 | 848 | 0 |
| 1 | exact | 11.14710 | 10.15356 | 2 | 1260 | 0 | 0 |
| 2 | thermal | 4.59236 | 2.94819 | 1 | 1260 | 1189 | 1189 |
| 2 | no_larger | 5.95963 | 2.94819 | 1 | 1260 | 848 | 0 |
| 2 | exact | 11.14710 | 10.15356 | 2 | 1260 | 0 | 0 |
| 5 | thermal | 11.14710 | 10.15356 | 2 | 1260 | 0 | 0 |
| 5 | no_larger | 11.14710 | 10.15356 | 2 | 1260 | 0 | 0 |
| 5 | exact | 11.14710 | 10.15356 | 2 | 1260 | 0 | 0 |

## Certifying a placement with partial information

Each column of prices uses its own optimized order from the retained menu. An observation fixes a position to its assigned label after the quantities have been confirmed. Only the last three columns refer to the middle price. They count the minimum necessary observations for that order, the sufficient subsets among all subsets of that minimum size, and the largest number of compatible layouts left by a sufficient subset of that size.

| Eligible slots | Budget | Heat % | Adequate ground % | Exact ground % | Used | Sufficient sets | Layouts left |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | 0 | 3.0041 | 4.3451 | 11.1471 | 0 | 1 of 1 | 1260 |
| all | 1 | 3.0041 | 4.3451 | 9.5326 | 0 | 1 of 1 | 1260 |
| all | 2 | 2.4734 | 3.7128 | 3.7128 | 2 | 5 of 78 | 168 |
| all | 3 | 2.4734 | 2.4734 | 2.4734 | 3 | 3 of 286 | 21 |
| all | 4 | 0.0000 | 0.0000 | 0.0000 | 4 | 1 of 715 | 1 |
| occupied | 0 | 3.0041 | 4.3451 | 11.1471 | 0 | 1 of 1 | 1260 |
| occupied | 1 | 3.0041 | 4.3451 | 11.1471 | 0 | 1 of 1 | 1260 |
| occupied | 2 | 2.4734 | 3.7128 | 9.5326 | 2 | 1 of 55 | 28 |
| occupied | 3 | 2.4734 | 2.4734 | 2.4734 | 3 | 1 of 165 | 21 |
| occupied | 4 | 2.4734 | 2.4734 | 2.4734 | 3 | 1 of 165 | 21 |
| occupied | 5 | 2.2675 | 2.2675 | 2.4734 | 5 | 1 of 252 | 10 |
| occupied | 6 | 1.6352 | 1.6352 | 1.6352 | 6 | 1 of 210 | 4 |
| occupied | 7 | 1.6352 | 1.6352 | 1.6352 | 6 | 1 of 210 | 4 |
| occupied | 8 | 0.0000 | 0.0000 | 0.0000 | 8 | 1 of 165 | 1 |

The cheapest order admits one thermally acceptable arrangement. If the assigned labels are known in four specific positions including vacancies, all the other positions follow by elimination. Restricting observations to occupied slots doubles the minimum. These are conditional statements about information, with no allowance for counting or identification errors. They cannot establish compliance in the field.

## Which circuit does the label describe?

Only the last row introduces an error. For that row, a coordinate detection requires naming exactly both affected circuits. These checks cover one file style. The final row tests every pair of unlike phase sizes among 32 circuits. Run `python -I -S paper/receipt.py` to reproduce this on the submission without model calls or access to the task data.

| Test | Cases | Rejected by text order | Rejected by coordinates |
| --- | --- | --- | --- |
| issued | 1 | 0 | 0 |
| reverse_text_list | 1 | 1 | 0 |
| swap_anchor_pair | 446 | 0 | 446 |

## One semicircle, eight DXF representations

Invented drawing. Every row encodes the same radius 10 ft half-circle with true arcs. The two directions agree. The straight diameter controls all returned 20 ft. Rounding hides the discrepancy from eight subdivisions onward. The rounded arc length should be 32 ft.

| Arc segments | True ft | Read ft | Shortfall | Rounded up ft |
| --- | --- | --- | --- | --- |
| 1 | 31.4159 | 20.0000 | 36.338% | 20 |
| 2 | 31.4159 | 28.2843 | 9.968% | 29 |
| 4 | 31.4159 | 30.6147 | 2.550% | 31 |
| 8 | 31.4159 | 31.2145 | 0.641% | 32 |
| 16 | 31.4159 | 31.3655 | 0.161% | 32 |
| 32 | 31.4159 | 31.4033 | 0.040% | 32 |
| 64 | 31.4159 | 31.4128 | 0.010% | 32 |
| 128 | 31.4159 | 31.4151 | 0.003% | 32 |

## Opening the CAD drawings

Text attachment points outside a rectangle at the saved center and height. Actual clients may fit the drawing differently. Counts do not measure text width, overlap or the visibility of individual glyphs.

| Task | Drawing | Labels | Saved | 4 by 3 | 16 by 10 | 16 by 9 | 2 by 1 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| heat-rejection-life-cycle-cost | 1 | 70 | 14 | 14 | 0 | 0 | 0 |
| heat-rejection-life-cycle-cost | 2 | 70 | 14 | 14 | 0 | 0 | 0 |
| heat-rejection-life-cycle-cost | 3 | 58 | 14 | 14 | 0 | 0 | 0 |
| lv-cable-sizing | 1 | 862 | 270 | 270 | 138 | 39 | 0 |
| roof-deck-design | 1 | 23 | 0 | 0 | 0 | 0 | 0 |
| seismic-diaphragm-shear | 1 | 154 | 49 | 49 | 8 | 2 | 0 |
| wind-diaphragm-shear | 1 | 126 | 35 | 37 | 13 | 2 | 0 |

## Offline cable reader test

Rejections per edit type. Fresh in-memory packages for one design, with neither official exports nor a judge involved. The first check recomputes quantities. The new one compares installation labels to circuit records and requirement IDs and cells to the pre-issue plan.

| Edit | Cases | Original | Added | Both active |
| --- | --- | --- | --- | --- |
| unchanged | 1 | 0 | 0 | 0 |
| sort_rows | 32 | 0 | 0 | 0 |
| ampacity | 32 | 32 | 0 | 32 |
| installation | 32 | 0 | 32 | 32 |
| roundtrip | 1 | 0 | 0 | 0 |
| reverse | 1 | 0 | 0 | 0 |
| remove | 146 | 0 | 146 | 146 |

For 210 deliberate defects, the rejection count went from 32 to 210.

For 35 controls, the rejection count went from 0 to 0.

## Scheduling and site studies

Mean sum of completion days at four checkpoints. The last column subtracts the local-search value from each method at 1,024 decodes. Bootstrap over 20 paired seeds with 10,000 resamples, generator seed 3107. Intervals describe seed variation on this project.

| Method | 32 | 128 | 512 | 1,024 | Excess over local, 95% interval |
| --- | --- | --- | --- | --- | --- |
| local | 4278.80 | 4087.65 | 3951.30 | 3919.50 | 0.00 [0.00, 0.00] |
| restart | 4278.80 | 4207.45 | 4171.70 | 4144.00 | 224.50 [207.55, 239.90] |
| nsga2 | 4257.80 | 4139.45 | 3990.55 | 3932.95 | 13.45 [-8.30, 35.40] |

The fixed starting order gave 4368 summed days, completion day 197 and release day 219. The table below reports means at 1,024 decodes. Larger two-objective hypervolume is better. The normalized reference corner is the common deadline on both axes.

| Method | Feasible | Finish | Release | Hypervolume | Finish vs local, 95% interval |
| --- | --- | --- | --- | --- | --- |
| local | 1002.20 | 199.10 | 218.10 | 0.137396 | 0.00 [0.00, 0.00] |
| restart | 880.45 | 209.60 | 228.85 | 0.133710 | 10.50 [6.85, 14.40] |
| nsga2 | 1015.05 | 197.30 | 216.85 | 0.137465 | -1.80 [-3.60, 0.00] |

Extra work after the matched search. The bounded integer problem holds final completion and stock release no later than their prior dates. The first row sums completion days across 42 lifts.

| Outcome | Before | After | Improved | Reduction, 95% interval |
| --- | --- | --- | --- | --- |
| new | 3919.50 | 3903.45 | 20 | 16.05 [10.75, 21.70] |
| finish | 199.10 | 198.20 | 9 | 0.90 [0.40, 1.45] |
| release | 218.10 | 217.20 | 9 | 0.90 [0.40, 1.45] |

A separate seed-13 kit rerun moved the sum from 3940 to 3918. Final completion remained day 198. The local grade changed by +0.000900.

Exhaustive enumeration found 9 misses by every serial priority among 9,196 multisets of nonempty masks.

Site cost is normalized per seed by the clean layout at 64 trials. Medians include clean layouts only. Flags reflect internal checks.

| Planned trials | Seeds | Clean | Flags | No layout | Median cost index |
| --- | --- | --- | --- | --- | --- |
| 16 | 20 | 5 | 15 | 0 | 1.00000 |
| 64 | 20 | 20 | 0 | 0 | 1.00000 |
| 256 | 20 | 20 | 0 | 0 | 0.96656 |
| 1024 | 20 | 20 | 0 | 0 | 0.93081 |
| 3000 | 20 | 20 | 0 | 0 | 0.92086 |

## Synthetic transfers and edits


| Study | Check | Accepted | Clean controls | Caught | Defects |
| --- | --- | --- | --- | --- | --- |
| tables | parsed | 320 | 320 | 0 | 1120 |
| tables | pooled | 320 | 320 | 480 | 1120 |
| tables | keyed | 320 | 320 | 960 | 1120 |


| Study | Check | Accepted | Clean controls | Caught | Defects |
| --- | --- | --- | --- | --- | --- |
| geometry | table | 240 | 240 | 120 | 600 |
| geometry | volume | 240 | 240 | 240 | 600 |
| geometry | extent | 240 | 240 | 480 | 600 |

The mesh comparison involved 720 original solids. Largest corner discrepancy 1.42e-14 m.

The next experiment starts with a checked file. A new measurement can replace the source with the old output left untouched. The last two controls use the real review logic with preassigned relations. Reopening a reordered file is a conservative extra review.

| Review signal | Flagged | Defects | Extra flags | Controls |
| --- | --- | --- | --- | --- |
| changed_file | 1120 | 1280 | 160 | 320 |
| internal_relation | 960 | 1280 | 0 | 320 |
| current_source_relation | 1280 | 1280 | 0 | 320 |
| audit_with_internal | 1120 | 1280 | 160 | 320 |
| audit_with_source | 1280 | 1280 | 160 | 320 |

## Synthetic minimum-price designs

Each row covers 128 plants. Premiums are percentages over nominal. The last columns count survivors of a common test at budget 1.5, using the chosen design, every optimum or any optimum.

| Budget | Median | P10 | P90 | Selected | Every | Any |
| --- | --- | --- | --- | --- | --- | --- |
| 0 | 0.000 | 0.000 | 0.000 | 0 | 0 | 0 |
| 0.5 | 5.005 | 2.597 | 7.460 | 1 | 1 | 1 |
| 1 | 8.265 | 4.957 | 12.133 | 14 | 13 | 14 |
| 1.5 | 11.086 | 6.299 | 16.630 | 128 | 128 | 128 |
| 2 | 14.049 | 7.598 | 20.334 | 128 | 128 | 128 |
| 3 | 18.218 | 9.514 | 26.325 | 128 | 128 | 128 |
| 4 | 18.329 | 9.514 | 28.463 | 128 | 128 | 128 |

Among 896 choices, 53 had multiple minimum-price plans. In 43 the plans differed in reserve. The pinned solver left reserve available for free in 15, with a median such gain of 0.33333 shocks.

The alternate solver version changed 14 selections and 12 thresholds. Every minimum cost was independently checked by enumeration.

