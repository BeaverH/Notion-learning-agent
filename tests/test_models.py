from chiron.models import LearningCheckpoint, LearningVerification


def test_checkpoint_json_parses_lists() -> None:
    checkpoint = LearningCheckpoint.model_validate(
        {
            "concept": "Anemia and oxygen transport",
            "teach_back_question": "Why does anemia cause fatigue?",
            "pass_criteria": ["mentions hemoglobin"],
            "sub_checkpoints": "oxygen delivery",
            "todos": ["draw the chain"],
            "common_misconceptions": None,
        }
    )

    assert checkpoint.sub_checkpoints == ["oxygen delivery"]
    assert checkpoint.common_misconceptions == []


def test_verification_alias() -> None:
    verification = LearningVerification(
        passed=True,
        mastery_score=0.91,
        missing_key_points=[],
        feedback="Good answer.",
    )

    assert verification.pass_checkpoint is True


def test_verification_accepts_nullable_llm_fields() -> None:
    verification = LearningVerification.model_validate(
        {
            "passed": True,
            "mastery_score": 0.85,
            "missing_key_points": None,
            "misconception_detected": False,
            "misconception_type": None,
            "feedback": None,
        }
    )

    assert verification.misconception_type == "none"
    assert verification.feedback == ""
    assert verification.missing_key_points == []
