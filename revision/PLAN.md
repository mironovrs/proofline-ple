# Which two forces should a reviewer check?

Analysis plan fixed before the new runs, 1 January 2027, 15:42 UTC. The earlier 360-model fault study informed the design. These exercises use generated geometry, loads and materials. No development-set cases enter the measurements.

## Question

A drawing lists seven horizontal forces on one straight horizontal edge. Someone edits those entries for load case 1 after the calculation. The four displacement fields and reactions stay fixed. Suppose the edit preserves resultant, moment, work and reciprocity. Can a reviewer pick two components to recompute *before* seeing the edit?

## Protocol

1. Reproduce the earlier four fault conditions on 360 generated roofs (seed 6372201). For the placement comparison take the first seven consecutive nodes on the lower edge. This set is exploratory.
2. Generate 240 additional roofs using seed 2027010101. On each, spread the seven positions across the upper edge, rounding equally spaced indices to grid nodes. Keep the existing geometry and material generator. Report each set separately.
3. At each roof form a matrix with a row of ones and four rows of horizontal displacements at the seven positions. Normalize each row to unit Euclidean norm. Let Z have orthonormal columns spanning its null space. Report the rank. Evaluate each pair of rows of Z using the least gain on a unit vector. Choose the largest such guarantee without consulting the edited loads. Compare with checking the two ends of the seven positions. Record the median and minimum for each policy, and count improvements and ties to 1e-10.
4. For each policy construct a unit-norm load edit attaining its minimum. Check the preserved global quantities and recover the force residual at the two selected nodes directly from displacements, material properties, springs and bars. Compare its norm with the predicted guarantee. Check clean controls. Report disagreement above 1e-8 kip. Retain all cases.
5. For a negative control on the 240 additional roofs replace the fourth displacement row with a repeat of the first. Test whether any pair still suffices and whether adding a third position restores a positive guarantee.
6. Rerun the three existing tests on analytical force recovery. Report numerical failures and protocol changes. A reproducibility failure is grounds to correct and rerun the analysis with the same seeds.

A favorable comparison on these two generated families is a statement about worst-case visibility of an edit under specified constraints. It does not estimate error prevalence, predict Kaggle scores or validate a structure for construction.
