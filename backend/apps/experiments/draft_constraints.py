"""Parse a bounded answer-constraint language; ambiguous requirements fail explicitly."""

import re
from dataclasses import dataclass
from typing import Any

_NUMBERS = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6}
_LETTERS = r"[A-F](?:\s*[,，、和及+]?\s*[A-F])*"
_NUMBER = r"(?:\d+|[一二两三四五六])"
_RELATION = r"至少|不低于|至多|最多|不超过|恰好|正好|仅有|只有"
_SUBJECT = r"正确答案|正确选项|答案集合|答案"
_ADJUST = r"改为|改成|调整为|更正为|现在(?:改|是|为)|以.{1,24}为准"
_SAFE_HINT = "无法可靠解释答案约束，请使用明确题号或每题，并明确完整集合、至少、至多或恰好数量。"


class ConstraintRequirementError(ValueError):
    """Only application authored messages from constraint validation are exposed."""


@dataclass(frozen=True)
class AnswerRule:
    relation: str
    value: frozenset[int] | int
    questions: frozenset[int] | None = None
    explicit_all: bool = False


def _number(value: str) -> int:
    return int(value) if value.isdigit() else _NUMBERS[value]


def _indices(value: str) -> frozenset[int]:
    return frozenset(ord(letter.upper()) - ord("A") for letter in re.findall(r"[A-F]", value, re.I))


def _clauses(purpose: str) -> list[str]:
    clauses = [part for clause in re.split(r"[。；;\n]+", purpose) for part in re.split(
        r"[,，](?=\s*(?:第|本次|现在|改为|改成|调整为|更正为|每题|各题|正确答案|正确选项|答案集合))",
        clause,
    )]
    clauses = [clause for clause in clauses if not re.search(
        r"(?:不要|禁止|勿|避免|不能|不应|不得).{0,24}(?:正确答案|正确选项|答案集合)", clause,
    )]
    return clauses


def answer_constraints(purpose: str) -> tuple[list[AnswerRule], list[str]]:
    rules: list[AnswerRule] = []
    errors: list[str] = []
    for clause in _clauses(purpose):
        clause = clause.strip()
        if not clause:
            continue
        if re.search(r"(?:例如|示例|比如|举例).{0,12}(?:" + _SUBJECT + r")", clause):
            continue
        scope_matches = list(re.finditer(r"第(" + _NUMBER + r")题", clause))
        scope = frozenset(_number(match[1]) for match in scope_matches) or None
        if scope and len(scope) != 1 or re.search(r"第[^，。；]*[至到—–-][^，。；]*题", clause):
            errors.append(_SAFE_HINT)
            continue
        all_questions = bool(re.search(r"每题|各题|全部|所有|均|都", clause))
        found: list[tuple[int, int, AnswerRule]] = []

        set_pattern = (
            r"(?:" + _SUBJECT + r")\s*(?:均|都)?\s*(?:只能|仅|只)?\s*"
            r"(?:为|是|选|=|：|:)\s*(" + _LETTERS + r")"
        )
        for match in re.finditer(set_pattern, clause, re.I):
            found.append((match.start(), match.end(), AnswerRule(
                "set", _indices(match[1]), scope, all_questions,
            )))

        correct = list(re.finditer(r"(" + _LETTERS + r")\s*(?:均|都)?\s*正确", clause, re.I))
        incorrect = list(re.finditer(r"(" + _LETTERS + r")\s*(?:均|都)?\s*错误", clause, re.I))
        if correct:
            yes = frozenset().union(*(_indices(match[1]) for match in correct))
            no = frozenset().union(*(_indices(match[1]) for match in incorrect))
            if yes & no:
                errors.append("教师指定的正确与错误选项重叠，请更正答案要求。")
            if incorrect or re.search(r"均|都|仅|只有", clause):
                found.append((correct[0].start(), correct[-1].end(), AnswerRule(
                    "set", yes, scope, all_questions,
                )))
            else:
                errors.append(_SAFE_HINT)

        quantity = re.compile(
            r"(" + _RELATION + r")\s*(" + _NUMBER + r")\s*个?\s*"
            r"(?:正确(?:选项|答案)?|(?=且|并))",
        )
        for match in quantity.finditer(clause):
            relation = ("minimum" if match[1] in {"至少", "不低于"} else
                        "maximum" if match[1] in {"至多", "最多", "不超过"} else "exact")
            found.append((match.start(), match.end(), AnswerRule(
                relation, _number(match[2]), scope, all_questions,
            )))

        remainder = clause
        for start, end, _rule in sorted(found, reverse=True):
            remainder = remainder[:start] + " " * (end - start) + remainder[end:]
        for match in incorrect:
            remainder = remainder[:match.start()] + " " * len(match[0]) + remainder[match.end():]
        suspicious = (
            re.search(r"(?:" + _RELATION + r")\s*" + _NUMBER + r"\s*个?.{0,12}正确", remainder)
            or re.search(r"(?:" + _SUBJECT + r")\s*(?:均|都)?\s*(?:为|是|=|：|:)", remainder)
            or re.search(r"[A-Z](?:[、,，][A-Z])+.{0,6}(?:正确|错误)", remainder)
        )
        if suspicious:
            errors.append(_SAFE_HINT)

        new_rules = [rule for _start, _end, rule in sorted(found, key=lambda item: item[0])]
        if re.search(_ADJUST, clause) and not new_rules:
            replacement = re.search(
                r"(?:改为|改成|调整为|更正为)\s*(" + _LETTERS + r")", clause, re.I,
            )
            if replacement:
                new_rules.append(AnswerRule("set", _indices(replacement[1]), scope, all_questions))
            elif rules:
                errors.append(_SAFE_HINT)
        if re.search(_ADJUST, clause) and new_rules:
            if scope:
                new_rules = [AnswerRule("override_" + rule.relation, rule.value, scope,
                                        rule.explicit_all) for rule in new_rules]
            rules = [rule for rule in rules if rule.questions != scope]
        rules.extend(rule for rule in new_rules if rule not in rules)
    return rules, list(dict.fromkeys(errors))


def _relation(rule: AnswerRule) -> str:
    return rule.relation.removeprefix("override_")


def _applies(rules: list[AnswerRule], index: int) -> list[AnswerRule]:
    local_override = any(rule.relation.startswith("override_") and rule.questions
                         and index in rule.questions for rule in rules)
    return [rule for rule in rules if (rule.questions and index in rule.questions)
            or rule.questions is None and not local_override]


def requirement_errors(rules: list[AnswerRule], question_count: int) -> list[str]:
    if any(rule.questions and (min(rule.questions) < 1 or max(rule.questions) > question_count)
           for rule in rules):
        return ["教师约束引用了不存在的题号，请核对题目数量。"]
    if (question_count > 1
            and any(rule.questions is None and not rule.explicit_all for rule in rules)):
        return ["无法确定答案约束适用哪些题目，请标明题号或明确“每题/均”。"]
    for index in range(1, question_count + 1):
        applicable = _applies(rules, index)
        sets = [rule.value for rule in applicable if _relation(rule) == "set"]
        minimum = max([rule.value for rule in applicable if _relation(rule) == "minimum"] + [1])
        maximum = min([rule.value for rule in applicable if _relation(rule) == "maximum"] + [6])
        exact = {rule.value for rule in applicable if _relation(rule) == "exact"}
        if len(exact) > 1 or any(target != sets[0] for target in sets):
            return ["教师答案约束相互矛盾，请明确保留的要求。"]
        if exact:
            minimum = max(minimum, next(iter(exact)))
            maximum = min(maximum, next(iter(exact)))
        if minimum > maximum or sets and not minimum <= len(sets[0]) <= maximum:
            return ["教师答案集合与数量要求相互矛盾，请更正后重试。"]
    return []


def answer_constraint(purpose: str) -> tuple[set[int] | None, int | None]:
    rules, errors = answer_constraints(purpose)
    if errors or len(rules) != 1:
        return None, None
    rule = rules[0]
    if _relation(rule) == "set":
        return set(rule.value), None
    return None, rule.value if _relation(rule) == "exact" else None


def constraint_errors(draft: Any, purpose: str) -> list[str]:
    rules, errors = answer_constraints(purpose)
    errors = errors or requirement_errors(rules, len(draft.questions))
    if errors:
        return errors
    for index, question in enumerate(draft.questions, 1):
        actual = set(question.correct_indices)
        for rule in _applies(rules, index):
            relation = _relation(rule)
            valid = (actual == rule.value if relation == "set" else
                     len(actual) >= rule.value if relation == "minimum" else
                     len(actual) <= rule.value if relation == "maximum" else
                     len(actual) == rule.value)
            if not valid:
                return [f"第{index}题未满足教师明确的完整答案集合或数量约束。"]
    return []
