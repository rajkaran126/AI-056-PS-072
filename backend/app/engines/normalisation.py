"""Shift Normalisation Engine (BR-06, BR-07, BR-12).

Official PS-072 formula (not a Z-score / standard-deviation normalisation):

    normalised = ((GT - GA) / (ST - SA)) * (raw - SA) + GA

Where, for the candidate's pooled shift-group:
    SA = mean score of all candidates in the shift-group
    ST = mean score of the top 0.1% (ceil, minimum 1) of candidates in the shift-group
And globally, across every candidate in the examination:
    GA = mean score of all candidates
    GT = mean score of the top 0.1% (ceil, minimum 1) of all candidates

Small-shift pooling (BR-06): a shift with fewer than 100 candidates is pooled
with the next shift of the same day (cascading forward until the pooled group
reaches >= 100 candidates or the day's shifts are exhausted).

Normalisation guard (BR-07): if a shift-group's denominator (ST - SA) is zero
or negative, the group is flagged NO_NORMALISATION and every candidate in it
keeps their raw (post-penalty) score as their "normalised" score — processing
continues rather than raising an exception.

Disqualified candidates are excluded entirely (BR-07): they contribute to no
mean and receive no normalised score.
"""
import math
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_CEILING, getcontext

# Rule 12: Maintain high precision for normalisation calculations
getcontext().prec = 28


def calculate_top_percentile_count(
    total_candidates: int,
    percentile: Decimal = Decimal("0.1"),
) -> int:
    """Ceil count for the top-percentile selection (e.g. top 0.1% of 1500 -> 2), minimum 1."""
    if total_candidates <= 0:
        return 0
    exact = (Decimal(total_candidates) * percentile) / Decimal("100")
    return max(1, int(exact.to_integral_value(rounding=ROUND_CEILING)))


def _mean(scores: list[Decimal]) -> Decimal:
    if not scores:
        return Decimal("0.00")
    return sum(scores) / Decimal(len(scores))


def _group_mean_and_top_mean(scores: list[Decimal]) -> tuple[Decimal, Decimal]:
    """Returns (mean of all scores, mean of the top 0.1% of scores)."""
    avg = _mean(scores)
    n_top = calculate_top_percentile_count(len(scores))
    top_scores = sorted(scores, reverse=True)[:n_top]
    top_avg = _mean(top_scores)
    return avg, top_avg


def pool_shifts_by_same_day(
    shift_order: list[tuple[str, str, int]],  # (shift_id, date, slot_order) in intended day order
    shift_sizes: dict[str, int],
) -> dict[str, str]:
    """
    BR-06: shifts with < 100 candidates are pooled with the next shift of the
    same day (cascading forward until the group reaches >= 100 or the day's
    shifts are exhausted). Returns {shift_id: pool_group_id}.
    """
    by_date: dict[str, list[str]] = {}
    for shift_id, date, _slot in sorted(shift_order, key=lambda t: (t[1], t[2])):
        by_date.setdefault(date, []).append(shift_id)

    assignment: dict[str, str] = {}
    for date, shifts in by_date.items():
        i = 0
        group_idx = 0
        while i < len(shifts):
            group = [shifts[i]]
            total = shift_sizes.get(shifts[i], 0)
            j = i
            while total < 100 and j + 1 < len(shifts):
                j += 1
                group.append(shifts[j])
                total += shift_sizes.get(shifts[j], 0)
            group_id = f"{date}-pool-{group_idx}"
            for sid in group:
                assignment[sid] = group_id
            group_idx += 1
            i = j + 1
    return assignment


@dataclass
class ShiftStats:
    shift_id: str
    shift_name: str
    candidate_count: int
    group_candidate_count: int
    group_mean: Decimal
    group_top_mean: Decimal
    is_pooled: bool
    no_normalisation: bool = False


@dataclass
class NormalisationOutput:
    candidate_id: str
    shift_id: str
    raw_or_penalized_score: Decimal
    normalised_score: Decimal
    no_normalisation: bool = False


def normalise_examination_scores(
    shifts_candidate_scores: dict[str, list[tuple[str, Decimal]]],  # shift_id -> [(candidate_id, score)]
    shift_order: list[tuple[str, str, int]],                        # (shift_id, date, slot_order)
    shift_names: dict[str, str] = None,
) -> tuple[dict[str, ShiftStats], list[NormalisationOutput]]:
    """Implements BR-06 (formula & pooling) and BR-07 (guard)."""
    shift_names = shift_names or {}

    shift_sizes = {sid: len(cands) for sid, cands in shifts_candidate_scores.items()}
    pool_assignment = pool_shifts_by_same_day(shift_order, shift_sizes)

    # Group candidates by pooled shift-group
    group_scores: dict[str, list[Decimal]] = {}
    group_shift_ids: dict[str, list[str]] = {}
    for s_id, cand_list in shifts_candidate_scores.items():
        group_id = pool_assignment.get(s_id, s_id)
        group_scores.setdefault(group_id, []).extend(score for _, score in cand_list)
        group_shift_ids.setdefault(group_id, []).append(s_id)

    group_stats: dict[str, tuple[Decimal, Decimal, bool]] = {}  # group_id -> (SA, ST, no_norm)
    for group_id, scores in group_scores.items():
        sa, st = _group_mean_and_top_mean(scores)
        no_norm = (st - sa) <= Decimal("0.00")
        group_stats[group_id] = (sa, st, no_norm)

    all_scores = [score for cands in shifts_candidate_scores.values() for _, score in cands]
    if not all_scores:
        return {}, []
    ga, gt = _group_mean_and_top_mean(all_scores)

    shift_stats: dict[str, ShiftStats] = {}
    for s_id, cand_list in shifts_candidate_scores.items():
        group_id = pool_assignment.get(s_id, s_id)
        sa, st, no_norm = group_stats[group_id]
        is_pooled = len(group_shift_ids[group_id]) > 1
        shift_stats[s_id] = ShiftStats(
            shift_id=s_id,
            shift_name=shift_names.get(s_id, s_id) + (" (Pooled)" if is_pooled else ""),
            candidate_count=len(cand_list),
            group_candidate_count=len(group_scores[group_id]),
            group_mean=sa,
            group_top_mean=st,
            is_pooled=is_pooled,
            no_normalisation=no_norm,
        )

    normalised_results: list[NormalisationOutput] = []
    for s_id, cand_list in shifts_candidate_scores.items():
        group_id = pool_assignment.get(s_id, s_id)
        sa, st, no_norm = group_stats[group_id]

        for c_id, raw_sc in cand_list:
            if no_norm:
                # BR-07 guard: fall back to the raw score, flag the group, keep going.
                normalised_results.append(NormalisationOutput(
                    candidate_id=c_id,
                    shift_id=s_id,
                    raw_or_penalized_score=raw_sc,
                    normalised_score=raw_sc,
                    no_normalisation=True,
                ))
                continue

            # normalised = ((GT - GA) / (ST - SA)) * (raw - SA) + GA
            norm_score = ((gt - ga) / (st - sa)) * (raw_sc - sa) + ga
            normalised_results.append(NormalisationOutput(
                candidate_id=c_id,
                shift_id=s_id,
                raw_or_penalized_score=raw_sc,
                normalised_score=norm_score,
                no_normalisation=False,
            ))

    return shift_stats, normalised_results
