"""Merit List, Tie-Breaking and Category Cut-off Engine (BR-09, BR-10, BR-12)."""
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional
from app.engines.enums import CandidateCategory


@dataclass
class CandidateMeritRecord:
    candidate_id: str
    name: str
    roll_number: str
    category: str
    shift_name: str
    date_of_birth: str  # YYYY-MM-DD
    raw_score: Decimal
    normalised_score: Decimal
    tie_breaker_section_score: Decimal  # the exam's TIE_BREAKER_1-flagged section's raw score
    wrong_count: int                    # incorrect answers, overall (BR-09)
    qualified: bool


@dataclass
class RankedMeritEntry:
    rank: int
    category_rank: Optional[int]
    candidate_id: str
    name: str
    roll_number: str
    category: str
    shift_name: str
    total_marks: Decimal
    normalised_score: Decimal
    qualification_status: str
    is_selected: bool
    tie_unresolved: bool
    allocated_under_gen: bool


def compare_merit_records(c1: CandidateMeritRecord, c2: CandidateMeritRecord) -> int:
    """
    Rule 9 – Merit list ordering tie-breaker:
    1. Higher normalised score (descending)
    2. Higher TIE_BREAKER_1-flagged section score (descending)
    3. Fewer incorrect answers overall (ascending)
    4. Older date of birth (ascending - older person has earlier date)
    5. Alphabetical name (ascending)
    Returns: -1 if c1 ranks better, 1 if c2 ranks better, 0 if a full tie.
    """
    if c1.normalised_score != c2.normalised_score:
        return -1 if c1.normalised_score > c2.normalised_score else 1

    if c1.tie_breaker_section_score != c2.tie_breaker_section_score:
        return -1 if c1.tie_breaker_section_score > c2.tie_breaker_section_score else 1

    if c1.wrong_count != c2.wrong_count:
        return -1 if c1.wrong_count < c2.wrong_count else 1

    if c1.date_of_birth != c2.date_of_birth:
        return -1 if c1.date_of_birth < c2.date_of_birth else 1

    if c1.name.lower() != c2.name.lower():
        return -1 if c1.name.lower() < c2.name.lower() else 1

    return 0


def generate_merit_list_entries(
    records: list[CandidateMeritRecord],
    vacancies: int = 100,
    category_vacancies: dict[str, int] = None,
) -> list[RankedMeritEntry]:
    """
    Generates deterministic rankings applying all tie-breakers, handles
    unresolved ties, and allocates reserved-category candidates scoring above
    the GEN threshold against the GEN quota (Rule 10).
    """
    from functools import cmp_to_key

    category_vacancies = category_vacancies or {}

    qualified_records = [r for r in records if r.qualified]
    unqualified_records = [r for r in records if not r.qualified]

    sorted_qualified = sorted(qualified_records, key=cmp_to_key(compare_merit_records))
    sorted_unqualified = sorted(unqualified_records, key=cmp_to_key(compare_merit_records))

    entries: list[RankedMeritEntry] = []
    category_counters: dict[str, int] = {}
    gen_filled = 0
    gen_quota = category_vacancies.get("GEN", vacancies)

    current_rank = 1
    for i, rec in enumerate(sorted_qualified):
        is_tied = False
        if i + 1 < len(sorted_qualified) and compare_merit_records(rec, sorted_qualified[i + 1]) == 0:
            is_tied = True
        elif i > 0 and compare_merit_records(rec, sorted_qualified[i - 1]) == 0:
            is_tied = True

        # Rule 10: reserved-category candidates scoring at or above the GEN
        # cut-off are allocated against the GEN quota and do NOT consume
        # reserved-category vacancies.
        allocated_gen = False
        selected = False
        cat_rank: Optional[int] = None

        if gen_filled < gen_quota:
            selected = True
            allocated_gen = True
            gen_filled += 1
        else:
            cat_key = "GEN" if rec.category in ("GEN", "GENERAL") else rec.category
            if cat_key != "GEN":
                cat_rank = category_counters.get(cat_key, 0) + 1
                category_counters[cat_key] = cat_rank
                cat_vac = category_vacancies.get(cat_key, 0)
                if cat_rank <= cat_vac:
                    selected = True

        entries.append(RankedMeritEntry(
            rank=current_rank,
            category_rank=cat_rank,
            candidate_id=rec.candidate_id,
            name=rec.name,
            roll_number=rec.roll_number,
            category=rec.category,
            shift_name=rec.shift_name,
            total_marks=rec.raw_score,
            normalised_score=rec.normalised_score,
            qualification_status="QUALIFIED",
            is_selected=selected,
            tie_unresolved=is_tied,
            allocated_under_gen=allocated_gen,
        ))
        current_rank += 1

    for rec in sorted_unqualified:
        entries.append(RankedMeritEntry(
            rank=current_rank,
            category_rank=None,
            candidate_id=rec.candidate_id,
            name=rec.name,
            roll_number=rec.roll_number,
            category=rec.category,
            shift_name=rec.shift_name,
            total_marks=rec.raw_score,
            normalised_score=rec.normalised_score,
            qualification_status="NOT_QUALIFIED",
            is_selected=False,
            tie_unresolved=False,
            allocated_under_gen=False,
        ))
        current_rank += 1

    return entries


def build_category_merit_list(entries: list[RankedMeritEntry], category: str) -> list[RankedMeritEntry]:
    """BR-09: a category merit list is the same overall ordering filtered to
    candidates of that category (this naturally includes members of the
    category who were allocated under the GEN quota, since their `category`
    field is unchanged by GEN allocation)."""
    cat = "GEN" if category in ("GEN", "GENERAL") else category
    if cat == "GEN":
        return [e for e in entries if e.qualification_status == "QUALIFIED"]
    return [e for e in entries if e.category == cat and e.qualification_status == "QUALIFIED"]


def compute_category_cutoffs(
    entries: list[RankedMeritEntry],
    category_vacancies: dict[str, int],
) -> dict[str, Decimal]:
    """
    Rule 10 – Category cut-off: the normalised score of the last candidate
    within (vacancies x 10) for that category; the GEN cut-off is computed
    the same way but over the pool of ALL qualified candidates.
    """
    cutoffs: dict[str, Decimal] = {}
    qualified = [e for e in entries if e.qualification_status == "QUALIFIED"]

    for cat, vac in category_vacancies.items():
        cat_key = "GEN" if cat in ("GEN", "GENERAL") else cat
        pool = qualified if cat_key == "GEN" else build_category_merit_list(entries, cat_key)
        if not pool:
            continue
        window = max(1, vac * 10)
        idx = min(window, len(pool)) - 1
        cutoffs[cat_key] = pool[idx].normalised_score

    return cutoffs
