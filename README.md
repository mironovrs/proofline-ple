# Proofline

A PLE agent that ties its last engineering check to the version of the file actually delivered. Code is Apache-2.0. Documentation is CC BY 4.0.

## Runtime

The evaluator injects one model and a WebSocket task. The entry uses Gemini 4 Neon with xhigh reasoning. The model sees task-scoped shell and file tools, MCP when available, and two additional tools.

* `compare_units` checks a reported pair of readings against an explicit absolute tolerance in output units. A mismatch persists across context compression until the same reference is checked again. Reference selection and transcription still depend on the model.
* `verify_delivery` opens the supplied files in the task container, runs a model-authored independent check, and compares SHA-256 fingerprints before and after the check and again at proposed completion. Format checks are selective. A valid envelope does not prove a PDF renders correctly or an IFC design is feasible. A successful command can test a wrong assumption. Missing or stale checks trigger up to two return passes when time permits. The agent can finish with unresolved defects.

The server spends up to a soft 32M reported tokens or 480 counted calls, with a final answer reserve. The provider may omit usage, in which case the controller estimates cost. The submission does not need external retrieval or model training. Context compression begins near 122k tokens. Use Python 3.12 and the packages pinned in requirements.txt.

## Reproduction

Run `python -m unittest -v` in this directory after installing requirements. Tests use synthetic data and mocked model calls. The WebSocket transport test binds loopback only.

Use [Google's kit](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3) on Linux with local Docker, uv, Harbor 0.20.0 with websockets, and approved access to the Google PLE dataset. Keep credentials outside the entry. From the kit root run the following with a configured model proxy.

```sh
uv run python -m kit validate ../proofline
uv run python -m kit check ../proofline --cancel-test
uv run python eval/run.py ../proofline --trials 1
uv run python -m kit artifacts ../proofline
```

For a local model use the kit's openai-compatible settings, lower the context threshold and output cap to suit the server, and supply --model-base-url to check and eval. Record model, judge, commit, task revision and budget. Export through the kit only. Restore the target YAML and repeat validation and artifact review before submitting. See [staff guidance](https://www.kaggle.com/competitions/physical-engineerings-last-exam/discussion/771070).

## Attribution

Based on Google LLC's Apache-2.0 [custom-openai starter](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3/sample_submissions/custom-openai). taskbridge.py and requirements.txt are upstream. engine.py adapts serve.py with a review hook, budget exit and less verbose logging. The Proofline controller, probe, quantity checks and regression tests are specific to this entry. Benchmark reference [Han et al., PLE, 2026](https://arxiv.org/abs/2610.30537).
