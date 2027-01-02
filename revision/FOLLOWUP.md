# Additional sensitivity checks

These are exploratory. Specified on January 1, 2027 at 15:45 UTC after inspecting the first placement results. The seven positions, four original displacements and generated models stay fixed.

* Choose a single pair by the highest median minimum gain on the 360 lower edges. Use it without adaptation on the 240 upper edges. Report medians and minima. The fresh upper edges share the same generator, and their endpoint and adaptive results were already known before adding this contrast.
* Round translations to 0.001, 0.01 or 0.1 inch before choosing the pair. Evaluate that choice on the original, unrounded problem. Count strips that lose rank and need additional checks. Give conditional results for the remaining strips. This stress test affects placement only. Rounding the force recovery itself would be a different experiment.
* Recompute each two-point guarantee independently from a projection formed by orthogonalizing the five rows. Recompute the three-point controls by the same method. Compare to the numerical solver and measured force residuals. Use a discrepancy threshold of 1e-8.
