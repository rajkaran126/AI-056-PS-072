"""Pure Python enums for deterministic calculation engines (PS-072)."""
import enum

class ResponseStatus(str, enum.Enum):
    OPTION_SELECTED = "OPTION_SELECTED"
    ANSWERED = "ANSWERED"
    NOT_ATTEMPTED = "NOT_ATTEMPTED"
    MARKED_FOR_REVIEW = "MARKED_FOR_REVIEW"
    ANSWERED_AND_MARKED_FOR_REVIEW = "ANSWERED_AND_MARKED_FOR_REVIEW"

class QualificationStatus(str, enum.Enum):
    QUALIFIED = "QUALIFIED"
    NOT_QUALIFIED_MIN_ATTEMPT = "NOT_QUALIFIED_MIN_ATTEMPT"
    NOT_QUALIFIED_SECTIONAL = "NOT_QUALIFIED_SECTIONAL"
    NOT_QUALIFIED_OVERALL = "NOT_QUALIFIED_OVERALL"
    DISQUALIFIED = "DISQUALIFIED"

class CandidateCategory(str, enum.Enum):
    GEN = "GEN"
    GENERAL = "GENERAL"
    OBC = "OBC"
    SC = "SC"
    ST = "ST"
    EWS = "EWS"

class ChallengeDecision(str, enum.Enum):
    KEY_CHANGE = "KEY_CHANGE"
    DROP = "DROP"
    REJECTED = "REJECTED"
