"""Evaluation & Result Schemas."""
from typing import Optional
from decimal import Decimal
from pydantic import BaseModel, ConfigDict

class SectionResultSchema(BaseModel):
    sectionId: str
    sectionName: str
    totalQuestions: int
    attempted: int
    correct: int
    incorrect: int
    notAttempted: int = 0
    markedForReview: int = 0
    rawMarks: float = 0.0
    negativeMarks: float = 0.0
    totalMarks: float = 0.0
    marksObtained: float
    cutoff: float
    isQualified: bool
    cutoffCleared: bool = False
    disqualificationReason: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)

class EvaluationResultSchema(BaseModel):
    id: Optional[str] = None
    candidateId: str
    candidateName: Optional[str] = None
    rollNumber: Optional[str] = None
    examinationId: str
    shiftId: Optional[str] = None
    sectionResults: list[SectionResultSchema] = []
    sectionalResults: list[SectionResultSchema] = []
    totalQuestions: int
    attemptedQuestions: int
    correctAnswers: int
    incorrectAnswers: int
    totalPositiveMarks: float
    totalRawMarks: float = 0.0
    totalNegativeMarks: float
    totalMarks: float
    proctoringPenalty: float = 0.0
    finalMarks: float
    normalisedScore: Optional[float] = None
    qualificationStatus: str
    failureReasons: list[str] = []
    resultVersion: int = 1
    evaluatedAt: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)
