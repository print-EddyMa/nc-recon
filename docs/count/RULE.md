# The rule, written before scoring

Written 2026-12-25, after development on half of the disasters and before the
other half was opened. `pipeline/scripts/count_backtest.py holdout` runs once and
then refuses to run again.

**Held out:** every disaster whose name hashes to an odd number, plus
Hurricane Helene in North Carolina (DR-4827) and the Eaton fire, which were put
there on purpose. Palisades was put in development.

**What is scored:** the way crews would use it. A first wave of 40 stops, then
waves of 20, a look after every wave, stopping when the range is within 30% of
the estimate or at 400 stops. Stops of 4 neighbouring homes. No homes
unreachable unless stated.

The product may state "the range holds the true number 9 times in 10" and "at
least X homes, 19 times in 20" only if, on the held-out disasters:

1. The final range holds the truth in at least 90% of runs, for counties and for
   fires, under every imagery setting (none, flood, fire).
2. The low end is at or below the truth in at least 95% of runs, in the same cells.
3. Over all runs, no group by share of homes damaged falls under 88%.
4. The median error of the estimate is 20% or less where at least 50 homes are
   badly damaged.

If 1, 2 or 3 fails, the range is not shipped with those words. If 4 fails, the
single estimate is not shown, only the range.

**About imagery:** the product may say imagery saves visits only if the median
number of homes visited is at least 20% lower than with no imagery, for the same
stopping rule. Development says it will probably fail this for floods.

**Known before scoring:** where under 1% of homes are badly damaged the range is
too wide to be useful, and unreachable homes widen it a lot. Both are properties
of the problem and will be shown, not hidden.
