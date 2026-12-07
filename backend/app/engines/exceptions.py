"""Engine Exceptions."""

class ExamEngineError(Exception):
    """Base exception for examination engine."""
    pass

class ScoringError(ExamEngineError):
    """Raised when an error occurs during scoring."""
    pass

class NormalisationError(ExamEngineError):
    """Raised when normalisation calculations fail or encounter invalid states."""
    pass

class NormalisationGuardError(NormalisationError):
    """Legacy exception for zero or negative normalisation denominator (BR-07).

    Under BR-07, a zero spread no longer raises; the shift group keeps raw
    scores with ``no_normalisation=True``.
    """
    pass

class QualificationError(ExamEngineError):
    """Raised when qualification logic encounters invalid inputs."""
    pass

class ReEvaluationError(ExamEngineError):
    """Raised when a candidate is not eligible for re-evaluation (BR-11)."""
    pass

class ChallengeError(ExamEngineError):
    """Raised when a challenge/key-change decision references invalid data."""
    pass
