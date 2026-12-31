# Reproducing Proofline

Use [the submitted revision](https://github.com/mironovrs/proofline-ple/tree/97a8b48b834a41d20297e945f8a525e678eaaca3) for the agent. For the commands below use a **full clone of the paper branch**. A shallow clone can lack the study revisions. Keep experiments outside the clone so task inputs and live results cannot enter a build.

The [source used for generation](https://github.com/mironovrs/proofline-ple/tree/a6907b16ae7940758b5f5a1a5f22bc5429cead09) used a local Ministral endpoint. The submission adds the export and changes only the YAML in the program. It selects Gemini 4 Neon with xhigh reasoning, raises the compaction trigger from 34,500 to 122,000 tokens and the output limit from 8,192 to 24,000, and restores the 32 million token soft controller budget. The kit's local build, model, listen, smoke, MCP and cancellation checks passed before the switch. Five missing tasks and the configuration change generate expected artifact warnings. No live call to the sponsored endpoint was made.

See the [competition FAQ on development runs and artifacts](https://www.kaggle.com/competitions/physical-engineerings-last-exam/discussion/771070) and the [organizer's reply about switching from a local model](https://www.kaggle.com/competitions/physical-engineerings-last-exam/discussion/773965#3579842). The decision to withhold five complete exports is ours. We made no changes inside the delivered packages.

Verify the separation from the study with these Git commands from a full clone.

```sh
git diff --name-only a6907b1 97a8b48b834a41d20297e945f8a525e678eaaca3 -- . ':(exclude)artifacts'
git rev-parse 97a8b48b834a41d20297e945f8a525e678eaaca3:artifacts
git rev-parse HEAD:artifacts
```

The first command should list only `submission.yaml`. The two trees of submitted files should both be `08aa62241cf1a8f322a32f0ea3a62a18a5183878`.

## 1. Check the arithmetic and redraw the figures

These commands use only the distributed tables, fonts, export and manifest. They do not start a model. Run from the repository root in a Python 3.12 environment with NumPy. For the plots add Matplotlib. The reference graphics used Python 3.12.16 and the versions in [figures-requirements.txt](figures-requirements.txt). The numerical runtime for the submission is pinned separately. Use separate environments for the two sets of versions.

```sh
python paper/check.py --export artifacts
python paper/check.py --only evidence reader installation budget
python paper/plates.py
python paper/book.py
```

Pass plot names such as `cost failures` to render just those plates. Full-resolution PNGs go into `paper/figures` and quick proofs into `paper/previews`. All artwork, including the cover cable, is generated from code. The cover is a conceptual drawing. It does not show project geometry.

The last command uses pypdf to create the [figure book](Proofline-Figures.pdf) directly from the plotting functions. Open it in a PDF reader to use the page links. Its table links point to the paper branch. For the frozen numbers, use the tables at the companion commit linked in the writeup.

With `--export artifacts`, [check.py](check.py) also reads the kit manifest. It requires the same 24 public tasks, compares every submitted output and final message to its recorded Git blob ID, and checks the first grades against the stored rewards. Each of the 24 final messages must name its delivered file and contain a single matching SHA-256 digest. The file digests are all distinct. These checks cover file identity and arithmetic. Use the official kit to check submission eligibility and run an independent grading.

[Source Sans 3](https://github.com/adobe-fonts/source-sans/tree/6ff242b93a9b863cbe55a27630e0d2d26bcc11de/TTF) and [Source Serif 4](https://github.com/adobe-fonts/source-serif/tree/80d3f8894c09c937bebfa9011247d2e1c79fd6f4/TTF) are included for repeatable typography. The small figure numbers use the DejaVu Sans Mono that ships with Matplotlib.

## 2. Understand the observations

A row in [runs.csv](tables/runs.csv) is an actor, procedure and task. There are four sets of 29 rows. No task receives a larger weight because it has more checks. The experiment evolved on this development set. The comparisons are descriptive and include failed deliveries. There is no random sampling of unseen projects.

- **Actor.** M is [Ministral 3 8B Instruct 2512](https://huggingface.co/unsloth/Ministral-3-8B-Instruct-2512-GGUF). Q is [Qwen3.5 9B](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF). Both used the Q4_K_M release. One generation trial per task and condition. The Ministral full study ran in batches of 24 and five. Both batches used the same source tree.
- **General.** The model gets the shell, file tools, record readers, format checks, unit comparisons and the workbench, including optimization. The specialist catalog, extra contract pass and keyed reconciliation are off. This is a joint ablation. The control was an earlier snapshot of the general loop. Its exact source is restored by [general.patch](general.patch) and [variant.py](variant.py).
- **Full.** The controller first tries an applicable procedure. It uses the project inputs to compute a design or prepare a review. For unfamiliar interfaces the general loop also gets a proposed list of delivery obligations and a keyed quantitative check. The two actors share deterministic code. Similar results can reflect a common solver.
- **Tools only.** An additional [nine-task comparison](tables/no_routes.csv) bypasses just domain dispatch in the frozen full code. It includes every checks-only ZIP job. Two code deliveries and one IFC model are outside this group. This diagnostic was added after the initial Ministral result. Language-model outputs need not repeat.
- **Scoring.** Twelve tasks have only mechanical checks. Three have checks and a judge, and fourteen have a rubric. We use the local Ministral judge for the primary actor comparison. At generation, M judged M and Q judged Q. For the other judge column we requested the kit's artifact-only replay on the same files and messages for the 17 mixed or rubric tasks in each of four runs. There were 65 replays with usable exports. In the Qwen general arm, three mixed tasks had no file that the grader reads. The [kit](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/docs/artifacts.md) assigned those three zeros without a second judge. We retain them in every 29-task mean and omit them only from the distribution of differences between judges. The mechanical results are copied exactly. Replaying a mixed task asks the kit to evaluate the entire task again. We retain the kit score as a whole. A missing file can coexist with a nonzero score.
- **Cost.** Agent tokens are `tokens.input + tokens.output` in the kit report. Cached input is a subset of input. The limit of 500,000 is a soft per-task threshold and the final call can cross it. Agent seconds sum the per-task `seconds` field. Model-judge use, building and launching environments are outside these counters. Some runs overlapped on one workstation. Timing can consequently reflect local contention. This is neither wall time of the study nor a cost estimate for the sponsored model.
- **Output diagnostics.** [screen.py](screen.py) looks at our packages and direct file operations. It checks selected paths, ZIP structure, readable headers, required members and coarse content. It does not execute solutions or read application state. The rules vary by deliverable. A passing result says little about engineering validity. A logged readback is a read of a path after a write to that path, with shell operations excluded. It does not establish that the agent understood the bytes.
- **Release.** [Draft](tables/draft.csv), [reader](tables/intermediate.csv) and [release](tables/release.csv) were developed after the paired study. The draft removed long source quotations from four document generators, improved checks of saved coordinates and added uncertainty analysis. The reader issue checked the planned register and labels against source records. A synthetic experiment then revealed a failure to interpret unfamiliar archive requests. The release changed the instruction to the model and the way joined member names are parsed. Every public candidate had one fresh generation on all 24 jobs and a separate replay. We used the complete final set without selection by PLE grade. Four application tasks could include stored application data, and a specification task used source templates. We excluded those five tasks from every public candidate. They remain in the full local study and count as zero in the reported 29-task release means.
- **History.** We designed the paired experiment after exploratory runs on the same development tasks. At the point the primary analysis plan was written, the first general run was nearly complete and the first full run had started. The search probes, reader intervention and archive diagnostic followed early observations. This was an iterative engineering study. No p-values or claims about a hidden rank are warranted.

For a separate specification task, the two-sentence reference introduction in [masters.py](../masters.py) is standard public language. See [UFGS 26 20 00, May 2025 with Change 2, PDF page 7](https://www.wbdg.org/FFC/DOD/UFGS/UFGS%2026%2020%2000.pdf#page=7). The completed template set for that task is excluded from the release.

On the [nine archive jobs without domain procedures](tables/no_routes.csv), the extra columns come directly from `screen.trace` for each measured agent trial. This additional failure analysis followed the observed zero grades. `command_events` counts shell starts and `tool_events` counts the starter's base dispatch marker. The latter misses specialized actions, including some workbench calls. `context_events` counts messages prefixed by `harness: context:`. These are log events, not a count of successful operations. A later direct write invalidates a prior direct readback on the same path. We do not inspect commands to infer transfers made through the shell.

### A second opinion on the submitted files

For the final release, `submitted_files` is the first local kit score. `submitted_replay` is an artifact replay with the same judge. The additional `submitted_qwen` grade comes from an artifact replay of all 13 shared rubric or mixed deliveries with Qwen. Reuse the 11 deterministic grades and the same five zeros. To run it, use the artifact command below on the released tree with `JUDGE_MODEL=qwen35-9b` and the 13 task IDs where `shared=1` and `grading` is not `checks` in [release.csv](tables/release.csv). This additional diagnostic was decided after seeing the two Ministral series and the first Qwen judgments on the earlier study. It does not replace the first grade or affect which files are included.

### Could switching judges reverse the comparison?

Each actor and procedure has two score columns per task. The two columns agree by construction for mechanical grades and the three empty mixed deliveries. The first comparison takes the difference between the two procedures using a common judge for both sides on each task. Select the lower difference on every task and average it to obtain the minimum possible mean difference. Select the higher difference on every task for the maximum. This lets the judge vary between tasks. The 12 automatic grades stay fixed. We independently enumerate all 131,072 assignments on the other 17 tasks, using integer millionths for the six-decimal grades.

The second range also lets the judge change *within* a task. Its lower endpoint is the average of the smaller left grade minus the larger right grade. Reverse the choices for the upper endpoint. We apply both calculations to each change of procedure and to the change of model under the full procedure. The choice of primary judge stays fixed. These ranges are conditional on the grades observed. They are not confidence intervals and need not bound a new measurement. Run `python paper/check.py --only sensitivity` for the endpoints and signs.

The [discipline key](tables/disciplines.csv) uses the task IDs and shortened domain labels from the [public kit manifest](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/eval/dev_set.yaml), copyright 2026 Google LLC, Apache-2.0. The comparison uses the [announced discipline counts](https://www.kaggle.com/competitions/physical-engineerings-last-exam/overview/evaluation) to describe differences in coverage only.

## 3. Rebuild the exact code variants

Use the [kit at 40357c9](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3), Linux, Docker, uv, Harbor 0.20.0 with WebSocket support, and your own authorized access to [Google's development data](https://huggingface.co/datasets/google/physical-engineerings-last-exam/tree/a10b6d1b56534e2b029615b9df903e13d0a20ad7). The repository does not grant data access. The prepared task directory belongs outside the source tree. No training was performed.

```sh
python paper/variant.py M general ../general-m
python paper/variant.py M full ../full-m
python paper/variant.py Q general ../general-q
python paper/variant.py Q full ../full-q
python paper/variant.py M tools ../tools-m
python paper/variant.py Q tools ../tools-q
python paper/variant.py M draft ../draft-m
python paper/variant.py M reader ../reader-m
python paper/variant.py M release ../release-m
```

Each command requires a fresh destination. The script starts from a source-only commit in the history and verifies the Git tree, including exact YAML bytes, against the tree used in the run. The two SHA values in `artifacts/manifest.json` for a harness and its files are kit records. Use the kit to check them. A Git tree ID is a separate reproducibility check. The final submission selects `google-cloud/gemini-4-neon`. A local study uses an open-weight model, a smaller budget and the official endpoint override.

### Inference settings

We used one RTX 5080 with 16 GB of VRAM and llama.cpp [b13714](https://github.com/ggml-org/llama.cpp/releases/tag/b13714) outside a local Linux guest. The workstation had 64 GB RAM. The guest had six virtual CPUs and 18 GB allocated. The kit ran the harness inside its own constrained container. We used one model slot with a 147,456-token context, GPU offload, flash attention, five CPU threads, and a local authenticated OpenAI-compatible endpoint. The reasoning budget flag was 1,100 for Q. KV types were q8_0 for Q and q4_0 for M. The local YAML limits input compaction to 34,500 and each output to 8,192. The actor follows its own tool and response-format support. The equality of tool access and budget does not force identical tokenization or answers.

| File | SHA-256 |
| --- | --- |
| Ministral-3-8B-Instruct-2512-Q4_K_M.gguf | `5dbc3647eb563b9f8d3c70ec3d906cce84b86bb35c5e0b8a36e7df3937ab7174` |
| Qwen3.5-9B-Q4_K_M.gguf | `03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8` |

The M chat template rejected the sequence of roles in some tool conversations. We supplied a version of that model's template with the role-alternation check removed. Starting from the embedded template in the first file above, remove the text from `{#- Checks for alternating` up to, but excluding, `{#- Handle conversation`. We passed that file to `--chat-template-file`. The UTF-8 bytes after editing on the host had SHA-256 `f64d690f0d2ef6b61a88c008404716367b8fea0699636a60bb0be06199369945`. The Q chat template was left intact. No weights were modified.

Start the chosen model on your host and supply private connection details through the kit's environment. Keep keys out of logs and Git. Set `MODEL_API_KEY` for the local server. `ENDPOINT` below is the URL of that server as seen by the kit. The kit's [local model instructions](https://github.com/google-research/ple/blob/40357c967e22240509792623c54ffd4a61e044d3/docs/local-models.md) cover the network arrangement.

```sh
# Run from the kit. A local generation example.
export JUDGE_MODEL=ministral-8b
uv run python -m kit validate ../full-m
uv run python -m kit check ../full-m --model-base-url "$ENDPOINT" --cancel-test
uv run python eval/run.py ../full-m --tasks-dir "$TASKS" --tasks "$IDS" \
  --model-base-url "$ENDPOINT" --trials 1 --attempts 1 --out ../run-full-m

# Regrade the files when the other local judge is running.
export JUDGE_MODEL=qwen35-9b
uv run python eval/run.py --artifacts ../full-m --tasks-dir "$TASKS" --tasks "$JUDGED" \
  --model-base-url "$ENDPOINT" --trials 1 --out ../replay-full-m > ../review-full-m.log 2>&1
```

Use comma-separated task IDs. In [runs.csv](tables/runs.csv), select one actor and method to obtain each ID once. Select `grading != checks` for `JUDGED`. For a publication run, use all rows where `shareable` is 1, and use that same set with its original judge at replay. When splitting batches, use a fresh checkout for each because the evaluator updates the export. For the cable factorial, both actors kept their own local judge. The real Stage 2 endpoint will be supplied by the organizer.

To reconstruct the paired measurements for each combination, give [extract.py](extract.py) directories containing your own `results.json`, exported files and logs. It accepts multiple directories after `--runs` or `--other` when a generation or replay is split into batches. Give one local artifact review log per batch after `--reviews`. The parser uses only the status and public task ID from the kit's export list, which covers all 29 tasks even when only some are replayed. Keep these logs private.

```sh
python paper/extract.py --actor M --method full --tasks "$TASKS" \
  --runs ../run-full-m --other ../replay-full-m --reviews ../review-full-m.log --out ../full-m.csv
```

A fresh run will usually differ in timing, tokens, model decisions, narrative and judge grade. To verify the exact published arithmetic use [check.py](check.py).

### What stayed the same across runs?

Use [files.py](files.py) on your own generated artifact directories. Compare full study actors on [29 pairs](tables/pairs_actors.csv) and compare the final release with the [draft](tables/pairs_draft.csv) and [reader](tables/pairs_reader.csv) separately on 24 pairs each. Use the complete artifact root for each batch. The script requires matching task sets. It skips hidden directories including application state. It treats missing files as unavailable for file comparison. Final messages have a separate comparison.

```sh
python paper/files.py --left ../run-full-m/artifacts --right ../run-full-q/artifacts \
  --out ../pairs_actors.csv
python paper/files.py --left ../run-draft/artifacts --right ../run-release/artifacts \
  --out ../pairs_draft.csv
python paper/files.py --left ../run-reader/artifacts --right ../run-release/artifacts \
  --out ../pairs_reader.csv
```

For exact comparison we require identical relative paths and all file bytes. The second test ignores container metadata. It expands ZIP members by name, keeps the Word main document XML, Excel worksheet files and shared strings, and the DXF ENTITIES section as lines. Other formats are compared unchanged. Unreadable selections are kept blank. This test misses differences in other sections, including media embedded in documents. It can also count inconsequential layout changes as differences. Neither successful comparison suffices to approve a design or determine what the judge used.

### Inspecting the device takeoff

The two actors differed on one of the first six automatically scored tasks we could compare. This motivated a post hoc audit. In the [five deliveries](tables/takeoff.csv), compare the bill of materials, location list, register and takeoff by their complete bytes. For the Markdown basis, compare both the full file and the part before the optional cost-review question, trimming only line endings from the latter. The reference is the first M study. The reader does not open grading files or print document text.

```sh
python paper/takeoff.py ../run-full-m ../run-full-q ../run-draft ../run-reader ../run-release \
  --out ../takeoff.csv
```

### Did the last revision change the documents?

We added this diagnostic after observing that the release's first score fell relative to the preceding version. The ten shared, rubric-only tasks accounted for the entire change. An initial comparison of main XML indicated six matches. Since comments can be integral to an engineering review, we checked the full packages. In [stability.py](stability.py), `projection` is the first test, `all_parts` adds comments, embedded items and the other members except `docProps/core.xml`, and `all_members` includes even this file. Archive timestamps, ordering and compression can still change. For each single-file output, `digest_only` requires finding exactly one verified SHA-256 of that file in the corresponding completion message. Only the exact digest is replaced by a common marker for comparison. No message or file is changed on disk.

```sh
python paper/stability.py --exports ../run-draft/artifacts ../run-reader/artifacts \
  ../run-release/artifacts --out ../stability.csv
```

We classify a match here only when `all_members` and `digest_only` are both true. See [the indicators](tables/stability.csv). We sum the signed score differences over the matched group and divide by the signed change over all tasks. This ratio describes the observed net decrease on first assessment. It has no causal interpretation. The cleanest repeat is grading the very same export twice, with every byte and final message fixed. We do that for each of the three versions. We also compare the direction of change for each pair of versions on the first grading and on replay. The 30 comparisons reuse ten tasks, and ties on either occasion are kept separate.

## 4. Study the cable package

The physical model is the one encoded from the authorized project documents. A professional workflow reference for how to treat routing, ambient conditions, conductor grouping and termination limits is [UFC 3-520-01, January 2025, sections 3-6.3.1 and 3-6.3.2](https://www.wbdg.org/FFC/DOD/UFC/ufc_3_520_01_2025.pdf#page=39). A reference for professional responsibility is [NSPE, II.1.b and II.2.b](https://www.nspe.org/sites/default/files/resources/pdfs/Ethics/CodeofEthics/NSPECodeofEthicsforEngineers.pdf). These are examples of review practice. The project controls which editions apply. No engineer endorsed the result.

### What changed in the factorial?

Start from the full **study** checkout for each actor. Use the script in that checkout with four fresh destinations. Run each destination on the single cable task, using a local source commit and the same model for generation and judgment. The four combinations restore the same two modules used in the pilot. The order was 10, 01, 00, 11 for M and 11, 00, 01, 10 for Q. Digits indicate broader coverage and then exact filename spelling. No evaluation outputs are patched.

```sh
python ../full-m/studies/registry.py ../m00
python ../full-m/studies/registry.py ../m01 --exact
python ../full-m/studies/registry.py ../m10 --wide
python ../full-m/studies/registry.py ../m11 --wide --exact
# Add and commit the source in each fresh checkout before running the kit.
# Supply the four artifact directories after the runs.
python paper/equivalence.py ../m00/artifacts ../m00/artifacts ../m01/artifacts \
  ../m10/artifacts ../m11/artifacts
```

[equivalence.py](equivalence.py) compares the delivered schedule byte for byte, the calculation workbook's internal worksheet XML, all content under `xl/` and the DXF entity section by lines. It also reports changed lines in the accompanying note. File metadata and other drawing sections can change. Coverage is a bundle of requirements, not a pure row-count effect. This is a within-project test. In the pilot, a secondary model decision changed one sentence in one run. Each repeated series had four byte-identical notes within that actor. To recompute the last column, use the 90-row simplified-name case in that series as the reference and read `same_note`. For all other fields use the first pilot as reference. Use [the repeated cells](tables/registry.csv) and [the equality checks](tables/equivalence.csv) to see how stable the finding was.

### How the stress curve was computed

For a fixed choice of cable and position let H be the maximum admissible temperature rise after reserving the circuit's own required duty. Let R be the heat received from neighbors at their recorded operating currents. The soil interaction factors in this model are nonnegative. Joule heating scales with the square of current. At multiplier a the test is therefore a²R ≤ H. The limiting multiplier is the smallest square root of H / R among affected positions with R positive.

Tightening that bound removes feasible plans. A fixed minimum-cost plan remains optimal in the modeled set up to its own limit if the search is exhaustive and other prices are unchanged. We step 0.000001 in multiplier beyond the computed limit, solve the mixed-integer selection again, and independently reconstruct the thermal calculation by position. The plot joins those numerical breakpoints. A narrower interval could be skipped. Reported solver gaps apply to returned master problems and their enumerated choices. They cannot certify completeness of the option generator, actual ground properties or code compliance.

With approval to use the project records, set `CABLE_INPUTS` to the root containing the issued package. The reader experiment reissues a solution directly into memory. It applies original and added readers to identical test bytes. It never writes a kit artifact or calls a grader.

```sh
export PYTHONPATH="$PWD:$PWD/studies:$PWD/paper"
python studies/ducts.py "$CABLE_INPUTS" ../thermal.csv
python paper/reader.py "$CABLE_INPUTS" ../reader.csv
python paper/installation.py "$CABLE_INPUTS" --out ../installation.csv --hist ../layouts.csv
```

One control repeats the unchanged package. Thirty-two controls permute the CSV rows, and two serialize the unchanged or reversed register. Other interventions add exactly 1 A to an ampacity, put a different installation label in one row, or delete one requirement. Each starts from the original in-memory package. The old reader recomputes quantities with several functions shared by the designer. The new reader uses circuit records for the installation class and description. It uses the intended register as a transfer reference. A separate logical comparison of the two tables checks the injection itself. Neither reader judges the wisdom of every design assumption.

### Check the published files without running the harness

From the companion checkout, run `python -I -S paper/receipt.py`. Python 3.12 is sufficient. No third-party packages are imported. To recreate the [label counts](tables/anchors.csv), append `--out ../anchors.csv` and choose a destination that does not exist. The [script](receipt.py) opens the cable ZIP read-only and requires one matching digest in the final message. It reads ASCII DXF TEXT objects, our own value-only Excel files, CSV and the structured prefix of the design note. It follows the supply path of each circuit through the connection labels. The voltage calculation uses the real part of the product of the current phasor and impedance, scaled by the number of phases and parallel sets. The largest differences were below 0.000001 V per row and 0.000001 percentage points cumulatively. Cost checks add listed amounts and compare totals. They do not reconstruct market prices. Distinct register IDs do not prove that the correct requirements were found.

For the label study, [the entry's cable reader](../cable_issue.py) finds the first circuit identifier in the ordered drawing text, then looks seven strings ahead for phase size. The script replicates this single check. The coordinate alternative selects columns by header position and groups labels by row height. Our export has 862 TEXT objects. The study decodes insertion points from the file before any test and does not ask a CAD program to resave it.

For all 496 unordered pairs of 32 rows, exclude the 50 pairs showing the same size. For each of the 446 remaining pairs, swap only the two size labels' insertion points in a fresh list. Verify identical strings in file order. Re-read all row associations and require identification of exactly the two changed circuit IDs. A reversal of the entire list leaves all insertion points intact and tests unnecessary rejections. An additional common-error control swaps the same two sizes in the reference mapping. The geometry check assumes aligned rows and exact shared coordinates. It does not claim that every glyph is legible or that the sizing is safe. This post hoc experiment is separate from the benchmark run and from the 210 reader edits.

### Reading a curve from its endpoints

An engineer would check the plan path, turns, rises and end allowances separately. The entry reads the vertices of each matching CAD polyline, adds the vertical distance from another detail and then rounds the total with its end allowances. This experiment isolates the first step.

```sh
PYTHONPATH="$PWD" python paper/route_length.py --out ../arcs.csv
# Optional separate survey with authorized records
PYTHONPATH="$PWD" python paper/route_length.py --out ../arcs2.csv --inputs "$CABLE_INPUTS"
```

[route_length.py](route_length.py) creates its own one-feeder record and substitutes its parameters for the project specification reader. The route extraction in [cables.py](../cables.py) runs unmodified. End allowances and vertical rise are zero. Encode a half-circle of radius 10 feet in each direction as a DXF lightweight polyline with n equal circular arcs. Its signed bulge per edge is ±tan(π/(4n)). Each edge stores the exact intervening arc. The correct length is 10π. We expand the serialized drawing into line and arc primitives with ezdxf and compare against that value. The runtime sums chords, which yields 20n sin(π/(2n)). Eight diameter controls use zero bulges.

With the authorized records the separate survey found 32 matching route polylines for 32 circuits. None were closed or used arcs. The path lengths agreed to relative tolerance 10⁻¹⁰ or absolute tolerance 10⁻⁹ drawing units with the sums from expanded primitives. This comparison shares the layer selection and DXF parser. It cannot verify that the right route or drawing revision was selected. We designed the [synthetic test](tables/route_length.csv) after inspecting the reader. It is an example of a limitation outside this project, with no change to any kit file.

### A different stress test with the same order

The current sweep scales heat arriving from **all other occupied positions**, including parallel runs of the same circuit. The cable under examination stays at its sizing duty. If we leave its parallel mates at their operating loads as well, only other circuits contribute to the increase. Write their contributions separately as R₁ for parallel mates and R₂ for other circuits. For R₂ positive the second bound is √((H − R₁) / R₂). It gives 0.483% extra current on the first design. Neither number permits changing a project rating without a new design review.

For each fixed design, [installation.py](installation.py) independently enumerates the distinct ways to place parallel runs within their assigned duct bank. Interchanging identical runs or empty places creates no new arrangement. The original order has 10 choices of position for a first set, nine for a second identical set, and then six of the eight remaining positions occupied by a different group. This gives C(10, 2) × C(8, 6) = 1,260 placements. The other bank has only one placement. The two banks are combined by Cartesian product. This is a thermal counterfactual. There is no assumption that every hypothetical location is permitted in construction.

For each location the script reconstructs self-heating at sizing duty, adds the heat from operating loads in adjacent positions using the image-source distance ratio, and subtracts the result and ambient temperature from the limit. The layout margin is the minimum over occupied locations. Each direct sum is checked against the matrix implementation and each nominal thermal verdict against the design function. When temperatures pass, we also record a change in the grounding conductor selected by the sizing rule. That change calls for review. It does not by itself establish an unsafe conductor.

[Layouts](tables/layouts.csv) gives counts in intervals [k, k+1) K, separating the issued layout, single swaps of unequal occupants, single moves to an empty duct and all remaining placements. A constant ambient shift d K subtracts d K from each margin if all other properties are held fixed. This allows exact integer shifts from the binned counts. The unrounded margins determine the bins. [Installation](tables/installation.csv) gives additional extrema and the best reserve obtained with the same conductor choices. A larger uniform current reserve need not imply tolerance to more placement errors. On the sixth design every layout met the nominal temperature limit. On the seventh, with higher reserve at the selected positions, 337 did not.

### Read the entire drawing

With the pinned submission dependencies, run `python paper/viewports.py artifacts --out ../viewports.csv` from this branch. Seven DXFs across five tasks were parsed without any structural error or repair. The normalized container lacks a default font, and the CAD library warned of this during drawing generation tests. That prompted a separate geometric test of the actual released drawings.

For each active, top-down view the script reads the center and half-height h. At aspect ratio a, an anchor is outside the opening rectangle if |x| > ah or |y| > h after recentering. We check the saved aspect ratio and four hypothetical ratios. [Counts](tables/viewports.csv) are independent of text rendering. They concern attachment points only. Actual CAD clients can change the fit, crop differently or reset the view. This test cannot check glyph visibility, text overlap or drafting quality. Zoom Extents fits the model without changing the saved file.

### How much would tolerance to every permutation cost?

[placement.py](placement.py) solves a separate design problem prompted by the installation results. It changes no benchmark delivery.

```sh
# Use the same Python path as above. With no arguments this runs only the synthetic checks.
python paper/placement.py
python paper/placement.py "$CABLE_INPUTS" --path ../installation.csv \
  --out ../placements.csv --audit ../rearrangement.json
```

Fix one receiving cable set and one slot within its bank. Remove both from the two lists. Write the remaining operating heat powers as q, with zero for each vacant slot. The receiving slot has a vector of thermal coefficients k for all other positions. In this experiment a layout can permute q freely. If k₁ ≥ k₂ and q₁ ≥ q₂, putting the larger power at the larger coefficient adds (k₁ − k₂)(q₁ − q₂) ≥ 0 compared with exchanging them. Removing all such inversions pairs both lists in the same sorted order. This is the rearrangement inequality.

Subtract that maximum dot product from the heat allowance H at the receiver. Take the minimum residual across every choice of receiver and slot. The result is exact for this model because a violation at any one position is enough. We need no layout that simultaneously realizes the maximum at every position. With n slots we can sort the coefficients once per slot, sort the remaining powers once per distinct set type and use at most n² dot products of length n. This replaces a factorial search for the thermal part.

We checked that result by [direct enumeration](tables/rearrangement.json) on 120 synthetic examples, including ties and vacancies, and on every distinct bank order retained by the design code. The latter involved 17,678 placements across 33 orders for individual banks. This count is before combining independent banks. We also checked all ten minima on the first cost path.

A different check asks whether a grounding conductor would still suffice. At nominal ambient the project's modeled grounding rule multiplies the baseline area by the chosen phase area divided by the smallest phase area passing ampacity. When a layout runs cooler, that denominator can decrease. We recompute the required grounding size by enumeration for each thermally successful order. The original ground area can remain adequate even when it exceeds the new minimum.

For each of four required temperature margins, [the table](tables/placements.csv) gives three new searches. The first requires only the thermal margin across placements. The second also requires the selected grounding conductor to cover every recalculated size. The third insists the selected size equal each such size. The last condition is intentionally stronger than adequacy. Rows use the same nominal purchase program, catalog, stock, voltage and duct constraints. Equivalent nominal positions having identical orders can share a column since permutation tests depend on the order itself. We do not add arbitrary oversized grounding options. The estimated premiums are conditional on this menu and the original equations. The margin is a thermal stress at fixed material properties. Other checks assume the original ambient. A change to permitted routes, geometry, protection, ground conditions or code interpretation would need a new review.

### Which position labels carry information?

Suppose the known quantities in each bank are correct and each inspection confirms one slot label on the drawing. A label can also identify an empty position. The other sets can move within that bank. The question is whether every remaining arrangement passes the chosen calculation. A discrepancy invalidates the premise. This exercise cannot justify skipping an inspection, overlooking unapproved deviations, or accepting a real installation.

```sh
python paper/information.py
python paper/information.py "$CABLE_INPUTS" --reference ../placements.csv --out ../information.csv
```

For each layout that fails, let D be the positions at which its labels differ from the drawing. A set of observed matches S rules out every failure if and only if it intersects every D. To count the compatible failures, group them by D and sum the counts over all subsets of the unobserved positions. The [code](information.py) uses a subset sum transform and checks every count again by comparing the labels directly. It also checks 96 synthetic examples covering 6,666 layouts. With only one acceptable arrangement, two unobserved slots with different labels permit a disallowed exchange. Thus every unobserved slot within a bank must have the same label.

The minimum numbers of matches add across independent banks. For any one order, a minimum sufficient set must use a minimum in each bank. This makes its number of choices the product of those counts, while the denominator includes *all* sets of the same size across banks. The `max_consistent` column gives the largest number of possible layouts remaining for such a sufficient set.

For each of 45 retained bank designs we computed the matching requirement under three screens at nominal ambient and two observation rules. The pricing step enumerated all distinct restrictions on the bank menus induced by splitting the observation budget across banks. Each remaining design uses the originally retained assignment. We did not search for an alternative drawing for the same order. For each of [42 budget and screen combinations](tables/information.csv), take the least expensive jointly feasible order. The extremes reproduce the fully flexible prices and the original minimum. Figures are relative to that minimum. No inspection labor cost enters the objective.

## 5. Separate numerical effort from actor cost

Create one M variant per level with `paper/variant.py`. Use `full` for the default. The five task IDs and every requested limit appear in [budget.csv](tables/budget.csv). The controls are `PLAN_SAMPLES`, `SCHEDULE_SAMPLES`, `MEMBRANE_SAMPLES`, `DECK_SAMPLES` and `SEISMIC_SAMPLES`. Fixed candidates, early exits and screening mean the requested limits are not a common count of physical evaluations.

For each level, take the sum of those five measured scores plus the sum of the 24 unaffected default outcomes, then divide by 29. Apply the same substitution to agent seconds and reported tokens. This produces five standardized points from 29 default and 20 additional task runs. It is not five independent 29-task trials. The 24 unaffected outcomes here are a different group from the 24 public exports. We chose the bridge and stress settings after seeing the campus improvement. The cost panel is logarithmic on tokens, while the numerical settings have their own categorical axis.

Use a separate analysis environment with `pymoo==0.6.2` for the seed study. The host analyses used NumPy 2.5.5 and SciPy 1.18.1. The kit uses the pinned [requirements](../requirements.txt). For the frame and campus commands, point to authorized input roots containing the procedure and the campus input JSON respectively.

```sh
export PYTHONPATH="$PWD:$PWD/studies:$PWD/paper"
export OPENBLAS_NUM_THREADS=1
python studies/search.py --frame "$FRAME" --site "$SITE" --out ../study
python paper/shifts31.py --frame "$FRAME" --radius 3 --out ../neighborhood.csv
python -m unittest discover -s paper -p 'test_shifts31.py'
```

[search.csv](tables/search.csv) is the schedule experiment. [site.csv](tables/site.csv) normalizes cost by the 64-trial result for the same seed. The arithmetic mean over the 20 paired seeds and a percentile bootstrap with 10,000 resamples and seed 3107 are computed in [check.py](check.py). The seed captures optimizer variation on one job. Comparing feasible completion dates is a secondary analysis. See the [seed plan](../studies/design.md), [NSGA-II](https://doi.org/10.1109/4235.996017) and [pymoo](https://doi.org/10.1109/ACCESS.2020.2990567).

### Is the token saving sensitive to cache pricing?

Let I denote all input, C cached input and O output, summed across the same 29 tasks. The input, cache and output rates are u, c and w. Assume a fixed rate schedule shared between procedures for each actor, with 0 ≤ c ≤ u and w ≥ 0. Then the modeled cost is

```text
u(I − C) + cC + wO = cI + (u − c)(I − C) + wO.
```

In the right-hand expression all three coefficients are nonnegative. Provided the general run has positive counts in all three categories and the denominator is nonzero, the full-to-general cost ratio is a weighted average of three ratios. They compare total input, fresh input and output respectively. Each weight is the general count times its coefficient, divided by the general cost. Each endpoint can be attained by charging only the corresponding term. For example, taking u = 1, c = 0 and w = 0 charges only fresh input.

The [calculation](check.py) also verifies the endpoints against 1,099 price triples directly on the original counts with integer arithmetic. Run `python paper/check.py --only prices`. This was a secondary diagnostic after seeing the cache shares. The cost model omits judge calls, CPU, changes of workload, context tiers, minimum charges and setup. The cache counts are the ones actually reported locally. The result cannot predict a sponsored invoice.

### A counterexample and a bounded repair

Each nonempty mask describes the days when one job needs the sole crane. All jobs in an enumeration have the same duration, including days when they do not need the crane. There are no precedence edges. For each unordered multiset of masks, try every serial priority ordering using the original earliest-feasible decoder. Then enumerate integer starts by increasing sum. A minimum starts at zero. In sorted starts an adjacent gap exceeding one duration could be shortened by moving the entire suffix earlier. Hence an optimum has maximum start at most (number of jobs minus one) times duration. This finite bound makes the second search exact.

For the frame, [shifts31.py](shifts31.py) instead creates a binary variable for each allowed start within three days of the reference. Each lift chooses one start. Time-indexed capacity and precedence inequalities restrict every choice. The last activity and the last return of stock cannot be later than before. The objective minimizes the sum of completion days. A separate event replay checks the returned schedule. The solver certifies the restricted neighborhood when status is zero. No global optimum is claimed. [test_shifts31.py](test_shifts31.py) compares small problems with independent enumeration.

To run the one-task scoring probe, make a **fresh** M full study copy outside the repository. Copy `paper/shifts31.py` to its root. With that copy as working directory, invoke the absolute path of [try_shifts31.py](try_shifts31.py). Inspect the diff, commit the source and run the frame task with the usual kit command. The probe adds the search only in the source of the new experiment. The submitted procedure keeps the original default.

### One controlled budget in physical units

The first five settings change several limits at once. The site contributed nearly the entire first gain. We followed up by varying only the number of attempted strip layouts for that job. The seven new observations were scheduled in the order 16, 8, 24, 64, 12, 28, 20. They reuse the full M study source. Use `paper/variant.py M site16 ../site16` and substitute each limit. Run each once on `data-center-site-model`. The other five measurements come from the corresponding site rows of the earlier experiment. The other four limit settings in those rows have no role in the site procedure. The generator uses seed 91. A fresh actor call can still vary its interpretation of the brief.

[effort.py](effort.py) reads only the kit report and the final message from each site run. It verifies how many layouts were tried and retained, then substitutes that task in the fixed set of 28 other M observations. The resulting [curve](tables/effort.csv) holds everything else constant. Blank regions between observations have no measured grade. A score of one exhausts the remaining score of this task. It does not imply the least expensive design has been found.

```sh
# Use directories containing results.json and artifacts/ in increasing order of the limit.
python paper/effort.py --runs ../small ../run8 ../run12 ../run16 ../run20 ../run24 \
  ../run28 ../medium ../run64 ../bridge ../default ../stress --out ../effort.csv

# With authorized site inputs and PYTHONPATH as above.
python paper/effort.py --site "$SITE_INPUTS" --out ../effort_seeds.csv
```

The second command tests [twenty different seeds](tables/effort_seeds.csv), 710 through 729, at each of the nine limits up to 64. Here the local input parser supplies the constraints without any language-model suggestions. A clean candidate has passed the implemented internal checks and the model exchange check. A flagged candidate has at least one internal issue. No layout means no candidate was available. The measurements at 16 and 64 duplicate two earlier seed settings and serve as reproducibility checks. The seeds are paired across levels. They all describe a single project.

### What does an extra grid reveal?

This is a post hoc follow-up after the low wind grade and inspection of the three rows in our exported convergence sheet. The official files are unchanged. Supply the authorized input root containing the project and its library, and the published output ZIP for this task.

```sh
export OPENBLAS_NUM_THREADS=1
ZIP=$(find artifacts/wind-diaphragm-shear -name submission.zip -type f -print -quit)
PYTHONPATH="$PWD" python paper/mesh.py "$WIND_INPUTS" "$ZIP" --out ../mesh.csv
```

Read the assigned materials and sections back from the workbook. Use the same zone properties, load cases and combinations. Rebuild L1, L2, L3 and a finer grid L4 with half the L3 spacing. Check the first three original rows against the workbook. The design grid is L2. Each level quarters the area represented by a cell centre. The reference wall reaction uses the single case and wall in the exported convergence calculation. The cell maximum ranges over all elements and cases. All reaction values are relative to the issued L2 reaction and both shear summaries are relative to the issued L2 peak. A step change of a positive quantity is the absolute difference divided by the finer value, as for the original reaction check.

Each support is one scalar spring with a row of weights B along the supported edge. The spring displacement is Bu and its contribution to the system stiffness is BᵀkB. The original weights select the nearest node. Two different assumptions use linear interpolation at the physical midpoint or the integral of each nodal shape function divided by the support length. The latter couples the support to an average displacement. It does not create independent springs. The weights sum to one and the alternatives reproduce the midpoint. Three support choices at each grid resolution give twelve linear systems with multiple right hand sides. The alternative weights are a sensitivity test. They do not model local connection flexibility.

The script directly differences the four nodal displacements to recover centre shear. For the original supports it also checks the solution, reactions and field against the release solver. Each system must pass residual, net force and moment checks. `equilibrium_bound` is the base-ten exponent of an upper bound on the largest fraction of those tolerances, rounded up. Tolerances are 10⁻⁶ kip per equation, 10⁻⁵ kip net and 10⁻⁴ kip ft for the moment. The code checks the full precision first. The comparison uses the same finite element formulation and source reader. It is not independent validation of those choices.

For the fixed L1 diagnostic, average signed contributions within each original square per case before taking the maximum absolute value. After the L4 result we added counts of cells exceeding the assigned local strength in any case and re-averaged on L2 squares, checking that the constituent cells of each square are assigned one strength. Compare each square to that strength before taking the maximum. No L2 average is available for L1. Neither mean is an alternative acceptance rule. A finer extreme can reflect a numerical stress concentration. This check alone does not establish a converged continuum limit, the correct physical averaging area or a scoring cause.

## 6. Reproduce the synthetic studies

Run from the root of the companion checkout with the pinned runtime. These are independent of the dataset and model credentials. All inputs are generated locally. Preserve the seed ranges in each script. Keep outputs outside the checkout.

```sh
export PYTHONPATH="$PWD:$PWD/studies:$PWD/paper"
python -m unittest discover
python studies/checks.py
python studies/transfers.py
python paper/revisions.py --out ../revisions.csv
python paper/geometry_trial.py --n 120 --out ../geometry.json
python paper/shifts31.py --out ../tiny.json
python paper/reserve_trial.py --out ../threshold.csv
python paper/ties.py --first ../threshold.csv --out ../ties.csv
```

**Quantities and revisions.** The 160 fixtures span eight dimensional relations. Compare parsing, a pooled total and a per-key balance. The pooled tolerance is the number of submitted rows times 0.005. The keyed tolerance is 0.005 per identifier. In the separate edit experiment, [revisions.py](revisions.py) uses the real probe, reconciliation and final audit methods with a local substitute for the file transport. The model's choice of references is fixed by design. Each comparison starts from the same verified file. The source-revision test replaces a reading upstream while leaving the attachment untouched. In the shared-scale test both fields inside the attachment change together. The final review test includes the byte-change trigger, which also asks for a new check on harmless reorders. A useful alert need not imply successful repair.

**Geometry.** Each of 120 synthetic projects contains six extruded solids with placements and units. We compare the extraction of the original solids against an independent triangulated geometry path through Open Cascade. We then assess five deliberate faults plus clean and reordered controls. Global extents catch a moved solid or an equal-volume change of shape. They cannot distinguish every solid with the same bounding box.

**Protection.** For nonnegative decision x, uncertainty radius d and budget Γ, order the products dᵢxᵢ from largest to smallest. A worst case uses the first floor(Γ) products and the fractional share of the next. The design solver uses the linear dual formulation of this budgeted model, following [Bertsimas and Sim, 2004](https://doi.org/10.1287/opre.1030.0065). Reopening a fixed choice lets us invert the sorted sum to find the largest budget it survives. We use the tightest row.

The test covers four artificial module types, each available in counts zero to four. It enumerates all 625 choices for each plant and all relevant integer and half-integer adverse vertices in doubled units. It checks the optimum cost and reconstructs the reserve using an independent vertex enumeration with rational interpolation. Changing the solver can preserve the optimal cost while changing which plan attains it. To compare two installations, rerun `reserve_trial.py` under the alternate SciPy and pass that CSV with `--second` to `ties.py`. The distributed table uses 1.16.3 as the first solver and 1.18.1 as the second. The best reserve among tied minima is an offline diagnostic. The runtime exposes the threshold of the specific solution it obtained.

## 7. What happens when the contract is unfamiliar?

### The first choice of procedure

[selector.py](selector.py) calls the submitted selector and stops at the first specialized function or office review. It does this by replacing the called functions with recorders in the analysis process. It catches the first attempted read for the site procedure. The script never reads the contents of a site record, launches the selected procedure, requests a model response or changes any task. Run against your authorized development briefs.

```sh
PYTHONPATH="$PWD" python paper/selector.py "$TASKS" --out ../selector.csv
```

Every observation is the first dispatch. The office category is the shared document entry point, which may dispatch again. Narrow covers more specific methods. The general category means the first dispatch found no match. Starting from the original text independently, collapse repeated whitespace, uppercase recognized filename extensions, add `_R2` to each recognized stem, or replace each recognized filename with `FILE`. The pattern covers simple names with eleven listed extensions. It does not recognize every filename or distinguish input from output. On 27 of the 29 briefs the revision intervention changes at least one match. This measures a dependency on the interface. An adapter with the wrong output contract should decline. We did not attempt to open a renamed source or to estimate a score for a different task.

### A model must find a requirement before the reader can test it

The [synthetic study](contracts.py) uses no competition data. Start the same local inference service on loopback with the same model alias. Set `MODEL_NAME` to `ministral-8b` or `qwen35-9b` and supply your own local `MODEL_BASE_URL` ending in `/v1` and its `MODEL_API_KEY`. The script rejects non-loopback hosts. The two controls named oracle below use the known requirements without a model.

Create the two source trees with `variant.py M reader` and `variant.py M release` as in section 3. The actor is supplied through environment variables in this test. No YAML file is used. Change the output paths before running again. The script refuses to overwrite an existing table.

```sh
PYTHONPATH="$PWD" python paper/contracts.py --oracle --out ../contracts_oracle.csv
PYTHONPATH="$PWD" python paper/contracts.py --oracle --transfer --out ../contracts_transfer_oracle.csv

# Repeat these four commands for each actor, using m or q for TAG.
PYTHONPATH=../reader-m python paper/contracts.py --out "../contracts_$TAG.csv"
PYTHONPATH=../release-m python paper/contracts.py --out "../contracts_revised_$TAG.csv"
PYTHONPATH=../reader-m python paper/contracts.py --transfer --out "../contracts_transfer_$TAG.csv"
PYTHONPATH=../release-m python paper/contracts.py --transfer --out "../contracts_revision_transfer_$TAG.csv"
```

The first panel contains six fictional projects. Each has a direct handover and one with superseded instructions and optional files. Each is issued twice, with or without a revision suffix. There are 24 short briefs with three required files at archive root, four CSV headings, three JSON keys and two worksheet names. Path discovery, the one-call proposal, the literal-term filter and the archive reader come from the corresponding source. A small session object supplies the working directory, timing and token counters. The experiment controls the actual archive, so a model cannot repair its own error or change the file being inspected.

The early Ministral panel recovered just seven of 72 member names. Two informal debugging calls on a different fictional project returned either the outer archive alone or a joined path in the outer field. Before testing the change, we set the conditions for adopting a runtime fix. It had to recover at least half the members on the 24 briefs, increase the number of exact handovers, raise at most one clean-file alert and pass the program tests. The change passed those conditions. No PLE grade entered this choice.

The revised prompt illustrates that each member needs a separate object with the same outer path. The parser can also split a joined name when the archive has a unique match among expected destinations and the member is printed in the request. The existing member checks still apply. The experiment tests the two changes together. The example resembles the first panel's CSV and workbook tasks, so a second panel uses different domains, nested paths and different language. Its twelve briefs cover three other domains, two ways of presenting the requirements and two revision conventions. They contain a CSV and a JSON file with seven required labels altogether. This second panel was written after the first failure and before calling the revised version. Neither is an independent field sample.

For every request, generate a clean file and a reordered control. Then remove or move each required member, remove each named label in turn, and change a numerical reading tenfold without changing any label. Each intervention starts from clean data. A true detection requires an alert on the altered case **and** no alert on that request's clean case. Raw alerts, including control alerts, are in the individual CSV tables. An exact contract has all and only the requested members and labels. Token costs are those of proposal calls only. Error counts include raised exceptions. A completed call can still supply an empty proposal. These are tests of the reviewer, with the input archive supplied. They do not measure the model's ability to solve a new project or produce those files.
