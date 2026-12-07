import pytest
from pydantic import ValidationError

from apps.agents.lab_agent import DraftChoice


def choice(**changes: object) -> dict:
    return {
        "task_type": "MULTIPLE_CHOICE",
        "title": "稳定排序算法",
        "description": "下列哪些排序算法是稳定的？",
        "options": ["插入排序", "快速排序", "冒泡排序"],
        "correct_indices": [0, 2],
        "explanation": "插入排序和冒泡排序稳定，快速排序不稳定。",
        **changes,
    }


@pytest.mark.parametrize(("task_type", "indices"), [
    ("SINGLE_CHOICE", [1]),
    ("MULTIPLE_CHOICE", [0, 2]),
    ("MULTIPLE_CHOICE", [0, 1, 2]),
])
def test_choice_preserves_type_and_all_answers(task_type: str, indices: list[int]) -> None:
    draft = DraftChoice.model_validate(choice(task_type=task_type, correct_indices=indices))
    assert draft.task_type == task_type
    assert draft.correct_indices == indices


@pytest.mark.parametrize("changes", [
    {"task_type": "SINGLE_CHOICE", "correct_indices": [0, 2]},
    {"correct_indices": [0]},
    {"correct_indices": []},
    {"correct_indices": [0, 0]},
    {"correct_indices": [-1, 0]},
    {"correct_indices": [0, 3]},
    {"options": ["插入排序", "  ", "冒泡排序"]},
    {"task_type": "PROGRAMMING"},
])
def test_choice_rejects_invalid_type_or_answers(changes: dict) -> None:
    with pytest.raises(ValidationError):
        DraftChoice.model_validate(choice(**changes))


def test_choice_requires_explicit_type_and_answer_array() -> None:
    data = choice()
    del data["task_type"]
    with pytest.raises(ValidationError):
        DraftChoice.model_validate(data)
    data = choice()
    del data["correct_indices"]
    data["correct_index"] = 0
    with pytest.raises(ValidationError):
        DraftChoice.model_validate(data)
