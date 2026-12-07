# Glossary — Online Exam Proctoring Result Engine (AI-056 / PS-072)

| Term | Definition |
| :--- | :--- |
| **Raw Score** | A candidate's marks for one section or the full exam, computed directly from positive and negative marking, before any proctoring penalty or shift normalisation is applied. |
| **Negative Marking** | A fixed deduction applied to an incorrect response, configured per section as `negative_marks_per_wrong`. Not-attempted questions never incur negative marking. |
| **Dropped Question** | A question removed from scoring after the exam (e.g. due to an error in the question or answer key), scored under one of three configured rules: `AWARD_ALL`, `AWARD_NONE`, or `AWARD_CORRECT_ONLY`. |
| **Answer-Key Challenge** | A post-exam challenge resolved with one of three outcomes: `KEY_CHANGE` re-scores everyone against the revised key, `DROP` gives full marks if attempted and `0` otherwise, and `REJECTED` changes nothing (BR-02). |
| **Sectional Cut-off** | The minimum raw section score a candidate must reach to be considered qualified in that section, before category relaxation. |
| **Category Relaxation** | A reduction (in percentage points) applied to a cut-off for candidates in a reserved category (`OBC`/`EWS`: 5pp, `SC`/`ST`: 10pp, `PwD`: +5pp cumulative), making the effective cut-off easier to reach. |
| **Attempt Threshold** | The minimum percentage of total exam questions a candidate must attempt (`>= 10.00%`) to remain eligible for qualification, regardless of score. |
| **Proctoring Severity** | A cumulative numeric score (summed across all confirmed proctoring flags/events for a candidate) used to determine whether a score deduction or disqualification applies. |
| **Malpractice** | A confirmed proctoring finding that results in immediate disqualification, independent of the cumulative severity score. |
| **Shift** | A distinct exam session (e.g. a time slot or day) in which a subset of candidates attempt the same exam under potentially different conditions, requiring score normalisation across shifts. |
| **Shift Normalisation** | The statistical adjustment of a candidate's score to account for difficulty/performance differences between shifts, using the shift's mean and standard deviation mapped onto the global mean and standard deviation. |
| **Small-Shift Pooling** | The rule that shifts with `< 100` candidates pool with the next shift on the same day only, cascading forward until the pooled group reaches 100 candidates or that day's shifts are exhausted (BR-06). |
| **Ratio Normalisation** | The normalisation formula used across shifts: `normalised = ((GT - GA) / (ST - SA)) x (raw - SA) + GA`, where `GA` and `GT` are the exam-wide mean and top-0.1% mean, and `SA` and `ST` are the same for the candidate's pooled shift group (BR-06). |
| **Normalisation Denominator Guard** | A safety check that prevents division by zero or inversion: if `ST - SA <= 0`, the raw scores are kept and the group is flagged `no_normalisation` (BR-07). |
| **Merit List** | The ranked list of qualified candidates ordered by normalised score (with tie-breakers), used to determine selection against available vacancies. |
| **Tie-Breaker** | The deterministic 5-tier sequence used to separate candidates with an identical normalised score: relevant sectional score, fewer wrong answers, older date of birth, alphabetical name, and finally an explicit `tie_unresolved` flag if all five match. |
| **GEN Allocation** | The rule that a reserved-category candidate scoring at or above the unreserved (GEN) cut-off is selected against the GEN quota rather than their own reserved quota, so they do not consume a reserved vacancy. |
| **Category Cut-off** | The normalised score at rank `(vacancies x 10)` in that category's qualified pool, or the last candidate if the pool is smaller (BR-10). |
| **Re-evaluation** | A single, one-time-only recalculation of a candidate's result (e.g. after a manual review), which increments the result version and regenerates all downstream dependent results. |
| **Result Version** | An integer that increments each time a candidate's result is regenerated (e.g. after a re-evaluation or an answer-key change), preserving the prior version for audit purposes. |
| **`Decimal` Precision** | The use of Python's `decimal.Decimal` type (28 significant digits) throughout all scoring, penalty, and normalisation arithmetic, instead of binary floating point, to avoid rounding drift before final display rounding (2 dp raw, 5 dp normalised). |
| **Qualification Status** | The final per-candidate outcome of the evaluation pipeline: `QUALIFIED`, `NOT_QUALIFIED`, or `DISQUALIFIED`, along with the specific `failure_reasons` when not qualified. |
