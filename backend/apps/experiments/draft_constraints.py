"""Conservatively parse explicit answer constraints without rewriting question meaning."""

import re
from dataclasses import dataclass
from typing import Any

_NUMBER = {'一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6}
_COUNT = r'([1-6一二两三四五六])'
_LETTERS = r'([A-F](?:\s*[,，、和及+]?\s*[A-F])*)'


@dataclass(frozen=True)
class AnswerRule:
    relation: str
    value: set[int] | int
    questions: set[int] | None = None


def _count(value: str) -> int:
    return int(value) if value.isdigit() else _NUMBER[value]


def _target(clause: str) -> set[int] | None:
    match = re.search(rf'(?:本次|每题|各题|正确选项|正确答案|答案集合|答案)\s*'
                      rf'(?:均|都)?\s*(?:只能|仅|只)?\s*(?:为|是|选|=|：|:)\s*{_LETTERS}',
                      clause, re.I)
    if match:
        return {ord(letter.upper()) - ord('A') for letter in re.findall(r'[A-F]', match[1], re.I)}
    # Compact R8 syntax: “本次均 A、B 正确，C、D 错误”.
    correct = re.search(rf'(?:本次|每题|各题|选项)?\s*均?\s*{_LETTERS}\s*正确', clause, re.I)
    if correct:
        yes = {ord(letter.upper()) - 65 for letter in re.findall(r'[A-F]', correct[1], re.I)}
        wrong = re.search(rf'{_LETTERS}\s*(?:均)?\s*错误', clause, re.I)
        if wrong:
            no = {ord(letter.upper()) - 65 for letter in re.findall(r'[A-F]', wrong[1], re.I)}
            if yes & no:
                return set()
            return yes
    return None


def answer_constraints(purpose: str) -> tuple[list[AnswerRule], list[str]]:
    rules: list[AnswerRule] = []
    errors: list[str] = []
    for raw in re.split(r'[。；;\n]+', purpose):
        clause = raw.strip()
        if not clause:
            continue
        if re.search(r'(?:不要|禁止|勿|避免|不能|不应|不得).{0,24}(?:正确答案|正确选项|答案集合)',
                     clause):
            continue
        scope_match = re.search(r'第([1-9]\d*)题', clause)
        scope = {int(scope_match[1])} if scope_match else None
        target = _target(clause)
        clause_rules: list[AnswerRule] = []
        if target is not None:
            clause_rules.append(AnswerRule('set', target, scope))
        relations = (
            ('minimum', rf'至少\s*{_COUNT}\s*个?(?:正确选项|正确答案|正确|选项|答案|(?=且|并))'),
            ('maximum', rf'(?:至多|最多|不超过)\s*{_COUNT}\s*个?'
             r'(?:正确选项|正确答案|正确|选项|答案)'),
            ('exact', rf'(?:恰好|正好|仅有|只有)\s*{_COUNT}\s*个?正确(?:选项|答案)'),
        )
        for relation, pattern in relations:
            match = re.search(pattern, clause)
            if match:
                clause_rules.append(AnswerRule(relation, _count(match[1]), scope))
        adjusts = bool(re.search(r'改为|改成|调整为|更正为|现在(?:改|是|为)|以.{1,24}为准', clause))
        if adjusts:
            rules = [existing for existing in rules if existing.questions != scope]
        for rule in clause_rules:
            conflicts = [existing for existing in rules if existing.questions == scope and (
                existing.relation == rule.relation == 'set' and existing.value != rule.value
                or existing.relation == rule.relation == 'exact' and existing.value != rule.value
            )]
            if conflicts:
                errors.append('教师答案约束相互矛盾，请明确保留的要求。')
            if rule not in rules:
                rules.append(rule)
    return rules, list(dict.fromkeys(errors))


def answer_constraint(purpose: str) -> tuple[set[int] | None, int | None]:
    """Compatibility accessor for existing callers and diagnostics."""
    rules, errors = answer_constraints(purpose)
    if errors or len(rules) != 1 or rules[0].relation not in {'set', 'exact'}:
        return None, None
    rule = rules[0]
    return (rule.value, None) if rule.relation == 'set' else (None, rule.value)


def constraint_errors(draft: Any, purpose: str) -> list[str]:
    rules, errors = answer_constraints(purpose)
    if errors:
        return errors
    if any(rule.questions and max(rule.questions) > len(draft.questions) for rule in rules):
        return ['教师约束引用了不存在的题号，请核对题目数量。']
    unscoped = [rule for rule in rules if rule.questions is None]
    if (len(draft.questions) > 1 and unscoped
            and not re.search(r'每题|各题|均|全部|所有', purpose)):
        return ['无法确定答案约束适用哪些题目，请为约束标明题号或明确“每题/均”。']
    for left_index, left in enumerate(rules):
        for right in rules[left_index + 1:]:
            if left.questions != right.questions:
                continue
            exact = (left if left.relation == 'exact' else
                     right if right.relation == 'exact' else None)
            minimum = next((rule for rule in (left, right) if rule.relation == 'minimum'), None)
            maximum = next((rule for rule in (left, right) if rule.relation == 'maximum'), None)
            if (minimum and maximum and minimum.value > maximum.value
                    or exact and minimum and exact.value < minimum.value
                    or exact and maximum and exact.value > maximum.value):
                return ['教师答案数量要求相互矛盾，请明确保留的数量关系。']
    messages = []
    for index, question in enumerate(draft.questions, 1):
        actual = set(question.correct_indices)
        applicable = [rule for rule in rules if rule.questions is None or index in rule.questions]
        for rule in applicable:
            valid = (
                actual == rule.value if rule.relation == 'set' else
                len(actual) >= rule.value if rule.relation == 'minimum' else
                len(actual) <= rule.value if rule.relation == 'maximum' else
                len(actual) == rule.value
            )
            if not valid:
                messages.append(f'第{index}题未满足教师明确的完整答案集合或数量约束。')
                break
    return messages
