# Can a wrong table agree with its own summary?

Across 32 synthetic jobs on Ministral, 22 summaries could be reconciled with the numbers in their tables. **Twenty of these 22 contained a wrong value.** The other ten jobs never supplied a table in the required form. The agent produced 13 internally consistent tables after revision, up from nine. Only two met every requirement. This is a useful check for contradictions and a weak test of the underlying calculation.

I noticed this problem after looking at the earlier Ministral trials and the first few new ones. These exercises use Ministral on both versions of the controller. The original task conditions, saved archives, acceptance rule and scores stay fixed. All inputs are [invented](commissions.py). This study uses no benchmark files or grading routines.

## What can a reviewer infer from the printed values?

Each commission requests seven keyed rows, a total across one column and the identifier of the largest entry in a specified column. The columns may coincide. The requested precision is 0.001 in each field's stated units. A reviewer with the summary and the table can ask whether *some* underlying values within that precision would reconcile both claims.

I give every displayed number its own interval, including the total. I allow ties and ignore integrality, physical constraints and the stated tie-breaking rule. This deliberately weak test can reject an internally impossible statement. A reader needs the source measurements to establish correctness.

For $n$ rows let $x_i$ be the column to sum, $y_i$ the column to rank, $S$ the printed total and $g$ the row named as largest. Write $T=\sum_i x_i$ and $d=\max_i y_i-y_g$. All quantities in these equations are expressed in the prescribed units of the corresponding field. The common radius $r$ specifies the numerical precision in each field separately.

**Different fields.** The sum can move by $nr$ and the printed total by $r$. The largest gap can shrink by $2r$. These corrections can be made independently. The least feasible radius is

$$
r_*=\max\left(\frac{|S-T|}{n+1},\frac{d}{2}\right).
$$

**One shared field.** Let $E=\sum_i\max(0,x_i-x_g)$. Provided $2r\ge d$, the smallest compatible sum is $T-nr+d$. Start at the lower endpoints and lift the nominated winner to the largest lower endpoint. The largest sum is $T+nr-E$. Start at the upper endpoints and clip every reading above the winner's upper endpoint. The feasible set is convex, so all intermediate sums are attainable. Requiring overlap with the interval from $S-r$ to $S+r$ gives

$$
r_*=\max\left(\frac d2,\frac{T+d-S}{n+1},\frac{S-T+E}{n+1}\right).
$$

For a two-row example take 1 and 7, name the first row as the winner, and print 18 as the total. With separate fields the least radius is $10/3$. With a shared field the winner must absorb both constraints and the least radius rises to $16/3$.

## A table with fourteen wrong numbers

![Mixer 048 and the residuals on all seven rows measured against the allowance for printing the results.](figures/mixing.png)

The revised Ministral controller delivered two mixing schedules with the right filenames, headings and identifiers. Both summaries agreed exactly with the corresponding seven displayed rows. Both schedules missed all fourteen numerical targets.

In the split-file case, let $T$ be the reported outlet temperature, $Q$ the reported loss of heat flow on the hot side and $L$ the stated heat loss to the room. Our invented problem assumes water at 1 kg/L and a fixed heat capacity $c=4.186$ kJ/(kg·K). Each duty should be recoverable in two ways.

$$
Q=c\,m_h(T_h-T),\qquad Q=c\,m_c(T-T_c)+L.
$$

A 0.001 K error in temperature and a 0.001 kW error in duty can explain at most $0.001(1+c\,m)$ kW of discrepancy on a side with mass flow $m$ in kg/s. This is a necessary check on each relation separately. Neither inlet is uncertain in this test.

**Row 048.** The file reported 34.9294 °C and 2,930.6 kW. With 58 kg/s at 47 °C the hot-side residual was −0.0032 kW. It passed. With 27 kg/s at 9 °C and 676 kW lost to the room, the cold-side residual was **675.9926 kW**, against an allowance of 0.1140 kW. The exact solution gives about 33.0295 °C and 3,391.865 kW.

The hot check passed on all seven rows. Every cold check failed. On all seven rows the cold residual became small enough when I deliberately removed the specified loss term. This pattern is consistent with omitting the loss. It cannot establish how the model arrived at the numbers. The single-file version missed both checks on all seven rows, so this explanation has a clear limit.

I supplied the two equations to the submitted [table checker](https://github.com/mironovrs/proofline-ple/blob/bc614802586927aef719253c3f88134744f5676a/balance.py) after the experiment. It reproduced the direct calculation on the saved values. The controller had already issued the wrong tables. This replay tests whether the tool could detect a specified error. It gives the model no credit for selecting that check.

## How to check it

[Summary checks](tables/receipts.csv) · [Recorded numbers](tables/receipt_values.csv) · [Task scores](tables/transfer_sample.csv) · [Screen](receipt_check.py) · [Energy check](thermal_receipts.py) · [Tests](test_receipt_check.py)

The reader checks the named files, headings and identifiers first. Missing or invalid rows appear as `table`, invalid numerical data as `numeric`, and an unavailable or incorrectly formatted summary as `summary`. Read equipment IDs as text to preserve leading zeroes. The last two columns of the summary table give $r_*/0.001$ and the decision. A ratio above one indicates a conflict. The independent exercise answer enters only in the comparison with the recorded task scores.

The calculation uses rational arithmetic on the printed decimals. A second implementation chooses the highest feasible winning value and checks the resulting interval of totals. The tests compare both procedures with explicit enumeration on 220 bounded examples. Treat the cases as dependent observations. Each family uses the same underlying problem twice per controller.

From the research branch root, the first three commands use only the included files. For the fourth, point `MAIN` to the submitted agent checkout. The final command requires both sets of locally regenerated synthetic archives, as described in [Methods](METHODS.md#fresh-commissions-with-known-answers).

```sh
python revision/receipt_check.py
python revision/thermal_receipts.py
python -m unittest discover -s revision -p 'test_receipt_check.py'
python revision/thermal_receipts.py --agent "$MAIN"
python revision/receipt_check.py --archives "$OUT" --tables "$T"
```
