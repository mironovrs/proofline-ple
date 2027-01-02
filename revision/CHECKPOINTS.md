# Two checks for seven loads

On one synthetic roof a pair of checks at the ends of the edge revealed as little as **15.3%** of a load change. Moving both checks inward raised the guaranteed share to **63.9%**. The solved movements told us where to look before we knew what had changed.

![Signed changes on the first roof and the distributions across 240 new roofs. The medians are 14.4%, 27.3% and 62.1%.](figures/checkpoints.png)

[Inspect all 21 choices offline](explore.html) · [Displacements](tables/strips.csv) · [Physical measurements](tables/pairs.csv) · [Analysis plan](PLAN.md) · [Exploratory follow-up](FOLLOWUP.md)

To use the interactive figure, save the HTML file from GitHub and open it locally. All data and calculations are contained in the file.

## What stays fixed

The first exercise, [Figure H](figures/mechanics.png), uses 360 synthetic roof models. A horizontal load acts at each of seven positions on one straight horizontal edge. We alter the listed loads for the first of four load cases **after** the solve. The original nodal displacements, supports, material parameters and all reactions stay fixed. Only the seven recorded force components can change. One kip is one thousand pounds-force.

Each model has one unchanged record and three controlled edits. Each edit has Euclidean norm one kip. The table counts records that **pass** each test. A pass in an edited row is an error that escaped detection.

| Record | Force and moment | Also work and reciprocity | Independent nodal equilibrium |
| --- | ---: | ---: | ---: |
| Unchanged | 360 | 360 | 360 |
| Change one force | 0 | 0 | 0 |
| Equal and opposite changes | 360 | 0 | 0 |
| Changes that also preserve cross-work | 360 | 360 | 0 |

For the last row, the edit does zero total work against every one of the four solved displacement fields. Positive and negative contributions cancel. An arbitrarily accurate test of those totals can miss the edit. The local calculation recovers forces from the corner displacements of each incident element, then includes axial members and springs. The largest imbalance on the 332,184 clean components was below 5.2 × 10⁻¹³ kip.

The solver already checks its linear-system residual when it solves. That protects the original solve. Here we test what a reviewer can learn from a **later** record. The two-point procedure is a research diagnostic. Use the full comparison whenever all components are available.

## Which changes are invisible?

Call the seven signed changes $q$ and the seven horizontal displacements in case $k$ the vector $u_k$. A zero net horizontal force also gives zero change in moment because the line of action is common. Unchanged work against all four displacement fields is sufficient to preserve the diagonal work and the symmetry of the cross-work matrix. Thus we study edits satisfying

$$
Aq=0,\qquad A=\begin{bmatrix}\mathbf{1}^{T}\\u_1^{T}\\u_2^{T}\\u_3^{T}\\u_4^{T}\end{bmatrix}.
$$

With five independent rows there are two free directions. One scalar reading always misses at least one of them. Let $Z$ be a seven by two matrix with orthonormal columns spanning these directions. The choice of basis has no effect on the result.

For a pair of indices $S$, the guarantee is the smallest fraction of the full edit size that appears in the two readings, over **all** nonzero edits in the specified subspace.

$$
g(S)=\min_{q\ne0,\ Aq=0}\frac{\lVert q_S\rVert_2}{\lVert q\rVert_2}=\sigma_{\min}(Z_S).
$$

We compute $g$ for all 21 pairs and choose the largest value. A pair with positive gain can detect every such edit with ideal measurements. A larger value protects against a weak signal. For example, a 0.62 guarantee and an edit of size 1 kip imply at least 0.62 kip **across the two readings in quadrature**. With an additive error vector of norm at most 0.02 kip, the lower bound becomes 0.60 kip. It says nothing about the frequency of mistakes.

### A bound that does not need a simulation

By the Cauchy–Binet formula the sum of the 21 squared determinants of the two-row submatrices of $Z$ equals $\det(Z^TZ)=1$. At least one absolute determinant is at least $1/\sqrt{21}$. The largest singular value of any restriction is at most one, so that pair has smallest singular value at least $1/\sqrt{21}$, about 0.218. This conservative guarantee requires full row rank. It applies even before testing the 600 models.

## Checking the prediction against recovered forces

We first took seven consecutive points on the bottom edge of each of the 360 models above. For a second set of 240 new models we spread the seven readings across the top edge. The generator is shared. Geometry, openings, stiffness and supports vary. Neither set contains competition inputs.

For each of two policies, we constructed a separate least-visible edit after choosing the pair. We recovered the two forces directly from nearby elements, axial members and springs. The prediction matched the residual norm to within 1.8 × 10⁻¹³ kip across 1,200 comparisons. All 1,200 edits passed force, moment and work tests. Full nodal recovery detected every one.

| Placement | Earlier 360 median | New 240 median | New 240 minimum |
| --- | ---: | ---: | ---: |
| Ends A and G | 13.58% | 14.44% | 0.15% |
| Fixed B and D, exploratory | 32.60% | 27.29% | 0.43% |
| Recompute for each roof | 61.74% | 62.08% | 48.38% |

The adaptive method searches a set that includes both other choices. Its advantage by construction is nonnegative. The size of that advantage is the measurement of interest. On the 240 new roofs the median **paired** increase over the ends was 48.52 percentage points. The end pair itself was optimal twice. The fixed pair comes from a second analysis. We maximized the median on the first set, then used the same two letter positions on every new roof. We had already inspected the endpoint and adaptive results when we added this comparison. The fixed-pair column uses the analytical formula.

### Two ways to lose the guarantee

**Repeat a loading.** Replacing the fourth displacement field with the first left only four independent constraints on every new roof. There were three hidden directions. Every two-component reading then missed some nonzero edit. Searching all 35 triples restored a positive guarantee, with a minimum of 46.25% on these examples.

**Round the drawings.** We selected the pair using rounded displacements and evaluated it on the original fields. The force readback retained full precision. Choices made from rounded fields can perform poorly even when the displayed matrix still has full row rank.

| Rounding step, inches | Lost rank out of 240 | Remaining | Median on remaining | Minimum on remaining |
| --- | ---: | ---: | ---: | ---: |
| Full precision | 0 | 240 | 62.08% | 48.38% |
| 0.001 | 67 | 173 | 47.05% | 0.12% |
| 0.01 | 204 | 36 | 44.63% | 0.72% |
| 0.1 | 240 | 0 | — | — |

The surviving sets differ, so their medians alone cannot rank the rounding steps. Preserve the unrounded displacement fields and check rank before allocating a review budget. If the geometry changed, a new loading was omitted, a shared material assumption is wrong, or edits extend beyond the seven specified components, this argument provides no coverage. A design review still needs independent evidence for the inputs.

## Reproduce the results

From the repository root on the research branch, this command uses the standard library only. It builds an orthogonal projector by two passes of row orthogonalization and computes the eigenvalues of its small principal submatrices. The generation code uses a singular value decomposition. The two approaches agreed to within 1.7 × 10⁻¹³ on the measured gains.

~~~sh
python -I -S revision/edge_checks.py revision/tables
~~~

For a fresh experiment, set MAIN to a separate checkout of the submitted agent. Use Python with NumPy and SciPy installed. The recorded CPU run used Python 3.13.18, NumPy 2.1.3 and SciPy 1.16.3. No task access, model key or network is needed for these exercises once the dependencies are available.

~~~sh
mkdir -p rebuilt
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
PYTHONPATH="$MAIN" python revision/work_trial.py rebuilt/work.csv
PYTHONPATH="$MAIN" python revision/checkpoints.py rebuilt
python -I -S revision/edge_checks.py rebuilt
~~~

Different numerical libraries may choose a different basis or sign for a singular vector. The minimum visible fraction is invariant under either change. The audit uses a relative singular-value cutoff of 10⁻¹¹ during generation and a residual length cutoff of 10⁻¹⁰ in the independent row calculation after normalization. A discrepancy above 10⁻⁸ triggers review. Figure J uses the original positions on the first lower edge and all 240 upper edges.
