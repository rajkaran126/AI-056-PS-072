"""Answer-Key Challenge Engine (Requirement #3, BR-02).

Processes answer-key challenges and their key-change / question-drop
decisions, producing an *effective* answer key and dropped-question set that
the scoring engine uses for every candidate of the affected paper. Because
the CLI always (re-)scores the full candidate set from the current input on
each run, applying challenges before scoring naturally re-scores every
candidate of the affected paper and supersedes the prior result — the audit
log below is the record of what changed and why.
"""
from dataclasses import dataclass
from typing import Any, Optional
from app.engines.enums import ChallengeDecision
from app.engines.exceptions import ChallengeError


@dataclass
class ChallengeAuditEntry:
    challenge_id: str
    question_id: str
    paper_id: Optional[str]
    decision: str
    old_key: Optional[list[str]] = None
    new_key: Optional[list[str]] = None


def apply_challenges(
    base_answer_keys: dict[str, list[str]],
    challenges: list[dict[str, Any]],
) -> tuple[dict[str, list[str]], set[str], list[ChallengeAuditEntry]]:
    """
    Applies each challenge's decision on top of the original answer key.

    - KEY_CHANGE: overrides the correct option(s) for that question; every
      candidate of the affected paper is re-scored against the corrected key.
    - DROP: removes the question from scoring (BR-02: full marks if the
      candidate attempted it, else 0).
    - REJECTED (or any other/missing decision): no change, recorded for audit.

    Returns (effective_answer_keys, dropped_question_ids, audit_log).
    """
    effective_keys: dict[str, list[str]] = dict(base_answer_keys)
    dropped: set[str] = set()
    audit: list[ChallengeAuditEntry] = []

    for ch in challenges:
        qid = str(ch["question_id"])
        decision = str(ch.get("decision", ChallengeDecision.REJECTED.value)).upper()
        challenge_id = str(ch.get("challenge_id", qid))
        paper_id = ch.get("paper_id")

        if decision == ChallengeDecision.KEY_CHANGE.value:
            new_opts = ch.get("new_correct_options")
            if not new_opts:
                raise ChallengeError(
                    f"KEY_CHANGE challenge '{challenge_id}' for question '{qid}' is missing new_correct_options."
                )
            old_opts = effective_keys.get(qid)
            effective_keys[qid] = list(new_opts)
            audit.append(ChallengeAuditEntry(
                challenge_id=challenge_id, question_id=qid, paper_id=paper_id,
                decision=decision, old_key=old_opts, new_key=list(new_opts),
            ))
        elif decision == ChallengeDecision.DROP.value:
            dropped.add(qid)
            audit.append(ChallengeAuditEntry(
                challenge_id=challenge_id, question_id=qid, paper_id=paper_id, decision=decision,
            ))
        else:
            audit.append(ChallengeAuditEntry(
                challenge_id=challenge_id, question_id=qid, paper_id=paper_id,
                decision=ChallengeDecision.REJECTED.value,
            ))

    return effective_keys, dropped, audit
