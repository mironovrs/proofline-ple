# Proofline · Did the check survive the last edit?

Two calculations of a roof agreed on the bending moment at every grid line. One **underestimated peak shear by as much as 5.68%**. The first calculation had passed its own consistency checks.

[Read the study](revision) · [Open the twelve figures](https://github.com/mironovrs/proofline-ple/blob/paper/revision/Proofline-Figures.pdf) · [View the submitted code](https://github.com/mironovrs/proofline-ple/tree/bc614802586927aef719253c3f88134744f5676a) · [Check the numbers](revision/METHODS.md)

![A ten-metre teaching beam and the separate measurements on six load cases. The reactions agree even when the peak is missed.](revision/figures/positions.png)

## Three ways to explore the evidence

- **Try the mechanics.** [Choose two points on a roof](revision/CHECKPOINTS.md) and see which load changes the pair could miss. The [interactive file](revision/explore.html) runs offline after download.
- **Compare the controllers.** [Review the paired measurements](revision/RESULTS.md). Separate the agent writing the file from the model judging it. See which conclusions depend on that choice.
- **Audit the entry.** [Match the submitted files to their receipts](revision/METHODS.md#start-with-the-tables). The study and the submission have separate commits. The official evaluator receives the agent and its development exports.

The [earlier study](paper) stays available with its own code, measurements and 19 figures. Its original companion is pinned at [90b5c34](https://github.com/mironovrs/proofline-ple/tree/90b5c34eadcd404205d54917525e5e49f2fe98df). All grades here are local development observations. They cannot establish a competition rank.

## Attribution and use

Roman Mironov · [Physical Engineering’s Last Exam](https://www.kaggle.com/competitions/physical-engineerings-last-exam). I used AI assistance with software, analysis and writing. The agent adapts Google's [custom-openai example](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3/sample_submissions/custom-openai).

Code is [Apache 2.0](LICENSE). Original writing and figures are [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Third-party fonts and software retain their original licenses. The examples describe research on benchmark problems and synthetic structures. They have no engineering approval for construction.
