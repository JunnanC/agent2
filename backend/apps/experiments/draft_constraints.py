"""Parse a bounded answer-constraint language; ambiguous requirements fail explicitly."""

import re
from dataclasses import dataclass
from typing import Any

_NUMBERS = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6}
_LETTERS = r"[A-F](?:\s*[,，、和及+]?\s*[A-F])*"
_NUMBER = r"(?:\d+|[一二两三四五六])"
_RELATION = r"至少|不低于|至多|最多|不超过|恰好|正好|仅有|只有"
_SUBJECT = r"正确答案|正确选项|答案集合|答案"
_ADJUST = (r"改为|改成|调整为|更正为|现在(?:改|是|为)|以.{1,24}为准|"
           r"(?:明确)?(?:调整|更正|修改)(?=第" + _NUMBER + r"题|[:：])")
_SAFE_HINT = "无法可靠解释答案约束，请使用明确题号或每题，并明确完整集合、至少、至多或恰好数量。"
_EXAMPLE = (r"例如|示例|比如|举例|(?:以下|这)(?:只是|是|仅是)?(?:一个)?反例|"
            r"作为(?:一个)?反例|(?<![\u4e00-\u9fff])反例(?=\s*[:：])")
_NEGATION = r"不要|禁止|勿|避免|不能|不应|不得"
_WORDING = (r"(?:" + _NEGATION + r")[^。；;\n，,]{0,32}?"
            r"(?:写|出现|包含|透露|泄露|展示|公开|显示|提及|标注)")
_RESUME = r"实际(?:上)?|本次|现在|但是|但|而是|不过"
_CLAUSE_START = (r"其余|其他|第|每题|各题|全部|所有|正确答案|正确选项|答案集合|答案|"
                 + _RELATION + r"|改为|改成|调整为|更正为|要求|必须|应当|需要|生成|" + _RESUME)
_SCOPE_TOKENS = re.compile(
    r'(?P<group>“[^”]*”|「[^」]*」|"[^"\n]*"|‘[^’]*’|（[^（）]*）|\([^()]*\))'
    r'|(?P<hard>[。；;\n]+)'
    r'|(?P<soft>[,，](?=\s*(?:' + _CLAUSE_START + r'|' + _EXAMPLE + r'|' + _NEGATION + r')))'
    r'|(?P<wording>' + _WORDING + r')'
    r'|(?P<example>' + _EXAMPLE + r')'
    r'|(?P<resume>' + _RESUME + r')',
)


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


def _clauses(purpose: str, *, keep_boundaries: bool = False) -> tuple[list[str], list[str]]:
    """Separate requirements from examples/forbidden wording, outside quoted spans.

    Commas in A,B,C stay inside a clause. An example ends at a closing quote,
    sentence boundary or new requirement clause; an explicit '实际/但/本次'
    can resume requirements without punctuation. Unknown negations are left
    for explicit rejection, rather than interpreted as positive constraints.
    """
    clauses: list[str] = []
    errors: list[str] = []
    current = ''
    active = True
    ignored_content = False
    offset = 0
    for token in _SCOPE_TOKENS.finditer(purpose):
        text = purpose[offset:token.start()]
        if active:
            current += text
        else:
            ignored_content |= bool(text.strip(' ，,:：'))
        kind = token.lastgroup
        value = token[0]
        if kind == 'group':
            if active:
                inner = value[1:-1]
                if re.search(_EXAMPLE + r'|' + _WORDING, inner):
                    # Parenthetical examples have their own scope.
                    if (not re.match(r'\s*(?:' + _EXAMPLE + r'|' + _WORDING + r')', inner)
                            or re.search(_RESUME, inner)):
                        errors.append(_SAFE_HINT)
                else:
                    current += inner
            else:
                active = True
                ignored_content = False
        else:
            # '每题实际答案为AC' keeps the scope prefix with its requirement.
            keep_prefix = (kind == 'resume' and active
                           and not re.search(_SUBJECT + r'|正确|' + _RELATION, current))
            if current.strip() and not keep_prefix:
                clauses.append(current)
            if not keep_prefix:
                current = ''
            if kind in {'example', 'wording'}:
                active = False
                ignored_content = False
            elif kind in {'hard', 'resume'} or ignored_content:
                active = True
                ignored_content = False
            if kind == 'hard' and keep_boundaries:
                clauses.append('\n')
            if kind == 'resume':
                current += value
        offset = token.end()
    if active:
        current += purpose[offset:]
    if current.strip():
        clauses.append(current)
    # Unclosed groups make the boundary of an ignored answer example unknown.
    ungrouped = _SCOPE_TOKENS.sub(lambda m: '' if m.lastgroup == 'group' else m[0], purpose)
    if re.search(r'[“”「」"‘’（）()]', ungrouped) and re.search(_SUBJECT, purpose):
        errors.append(_SAFE_HINT)
    return clauses, errors


def answer_constraints(purpose: str) -> tuple[list[AnswerRule], list[str]]:
    rules: list[AnswerRule] = []
    clauses, errors = _clauses(purpose, keep_boundaries=True)
    each_scope = False
    for clause in clauses:
        if clause == '\n':
            each_scope = False
            continue
        clause = clause.strip()
        if not clause:
            continue
        # A preservation clause is not a new answer rule. In particular, a
        # range of untouched questions must not invalidate a local correction.
        if (re.match(r"(?:其余|其他)", clause)
                and re.search(r"不变|保持|保留|不改", clause)
                and not re.search(_SUBJECT + r"|正确|错误", clause)):
            continue
        if re.search(r'(?:' + _NEGATION + r').{0,24}(?:' + _SUBJECT + r'|正确)', clause):
            errors.append(_SAFE_HINT)
            continue
        if re.search(r'(?:' + _SUBJECT + r').{0,6}(?:' + _NEGATION + r')', clause):
            errors.append(_SAFE_HINT)
            continue
        # In "答案均A、B，C、D错误", the comma introduces an incorrect set;
        # it is not another separator inside the positive answer set.
        clause = re.sub(r'[,，](?=\s*' + _LETTERS + r'\s*(?:均|都)?错误)',
                        '且', clause, flags=re.I)
        ordered = re.search(
            r'(?:正确)?答案(?:分别|依次)(?:为|是)?\s*[:：]?\s*'
            r'([A-F]{2,6}(?:\s*[,，、/]\s*[A-F]{2,6})+)', clause, re.I,
        )
        if ordered:
            rules.extend(AnswerRule('set', _indices(value), frozenset({index}))
                         for index, value in enumerate(
                             re.findall(r'[A-F]{2,6}', ordered[1], re.I), 1))
            clause = clause[:ordered.start()] + clause[ordered.end():]
        scope_matches = list(re.finditer(r"第(" + _NUMBER + r")题", clause))
        scope = frozenset(_number(match[1]) for match in scope_matches) or None
        if scope and len(scope) != 1 or re.search(r"第[^，。；]*[至到—–-][^，。；]*题", clause):
            errors.append(_SAFE_HINT)
            continue
        # An explicit "每题4个选项，正确答案AB" keeps its subject across commas,
        # but never carries it across a sentence or an explicit local question.
        if scope:
            each_scope = False
        elif re.search(r"每题|每道(?:新增)?题|各题|所有(?:新增)?题|全部(?:新增)?题", clause):
            each_scope = True
        all_questions = each_scope or bool(re.search(r"全部|所有|均|都", clause))
        found: list[tuple[int, int, AnswerRule]] = []

        set_pattern = (
            r"(?:教师\s*)?(?:" + _SUBJECT + r")\s*(?:均|都)?\s*(?:必须|只能|仅|只)?\s*"
            r"(?:(?:调整|更正|修改)?为|是|选|=|：|:)?\s*(" + _LETTERS + r")"
        )
        for match in re.finditer(set_pattern, clause, re.I):
            if re.match(r'\s*[、,，]\s*[G-Z](?=$|[、,，。\s；;])',
                        clause[match.end():], re.I):
                errors.append(_SAFE_HINT)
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
            or re.search(r'(?:' + _RELATION + r').{0,8}(?:正确答案|正确选项)', remainder)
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
            elif rules and re.search(_SUBJECT + r'|正确', clause):
                errors.append(_SAFE_HINT)
        if re.search(_ADJUST, clause) and new_rules:
            if scope:
                new_rules = [AnswerRule("override_" + rule.relation, rule.value, scope,
                                        rule.explicit_all) for rule in new_rules]
            replaced = {_relation(rule) for rule in new_rules}
            rules = [rule for rule in rules
                     if rule.questions != scope or _relation(rule) not in replaced]
        rules.extend(rule for rule in new_rules if rule not in rules)
    return rules, list(dict.fromkeys(errors))


def _relation(rule: AnswerRule) -> str:
    return rule.relation.removeprefix("override_")


def _applies(rules: list[AnswerRule], index: int) -> list[AnswerRule]:
    local_overrides = {_relation(rule) for rule in rules
                       if rule.relation.startswith("override_") and rule.questions
                       and index in rule.questions}
    return [rule for rule in rules if (rule.questions and index in rule.questions)
            or rule.questions is None and _relation(rule) not in local_overrides]


def resolve_answer_constraints(
    history: list[str], purpose: str,
) -> tuple[list[AnswerRule], list[str]]:
    """A correction replaces historical rules in its stated scope and relation only.

    Parse this turn independently so two incompatible new rules still fail.
    Explicitly correcting all listed questions applies to each listed rule, not
    to unrelated historical questions or quantity limits.
    """
    previous: list[AnswerRule] = []
    previous_errors: list[str] = []
    for turn in history:
        previous, previous_errors = resolve_answer_constraints([], turn) if not previous else (
            resolve_answer_constraints_from_rules(previous, turn))
        if previous_errors:
            break
    current, errors = answer_constraints(purpose)
    if previous_errors or errors:
        return [], previous_errors or errors
    merged = list(previous)
    for rule in current:
        # A new explicit requirement supersedes historical requirements in its scope.
        # Conflicts *within* this turn are still checked against all current rules below.
        merged = [old for old in merged if _relation(old) != _relation(rule)
                  or old.questions != rule.questions
                  and not (rule.questions is None and rule.explicit_all)]
        if rule.questions:
            rule = AnswerRule('override_' + _relation(rule), rule.value,
                              rule.questions, rule.explicit_all)
        if rule not in merged:
            merged.append(rule)
    # Don't resolve contradictions within this new turn by order of iteration.
    current_errors = requirement_errors(current, max(
        [max(rule.questions) for rule in current if rule.questions] + [1]))
    return merged, current_errors


def resolve_answer_constraints_from_rules(
    previous: list[AnswerRule], purpose: str,
) -> tuple[list[AnswerRule], list[str]]:
    """Apply one historical turn in order, without concatenating incompatible old turns."""
    current, errors = resolve_answer_constraints([], purpose)
    if errors:
        return [], errors
    merged = list(previous)
    for rule in current:
        merged = [old for old in merged if _relation(old) != _relation(rule)
                  or old.questions != rule.questions
                  and not (rule.questions is None and rule.explicit_all)]
        if rule.questions:
            rule = AnswerRule('override_' + _relation(rule), rule.value,
                              rule.questions, rule.explicit_all)
        merged.append(rule)
    return merged, []


def draft_application_mode(purpose: str) -> str:
    """Interpret the latest teacher instruction, never the historical request."""
    text = re.sub(r'(?:不要|不得|不能|禁止|无需).{0,4}(?:追加|覆盖|替换)', '', purpose)
    if re.search(r'覆盖|替换|明确更正|明确调整|调整第\d+题|'
                 r'第\d+题.{0,18}(?:改为|调整为|更正为)', text):
        return 'replace'
    if re.search(r'追加|补充|新增', text):
        return 'append'
    if re.search(r'重新生成|重生成', text):
        return 'replace'
    return 'append'


def requirement_errors(rules: list[AnswerRule], question_count: int) -> list[str]:
    if any((_relation(rule) == 'set') != isinstance(rule.value, frozenset) for rule in rules):
        return [_SAFE_HINT]
    if any(rule.questions and (min(rule.questions) < 1 or max(rule.questions) > question_count)
           for rule in rules):
        return ["教师约束引用了不存在的题号，请核对题目数量。"]
    if (question_count > 1
            and any(rule.questions is None and not rule.explicit_all for rule in rules)):
        return ["无法确定答案约束适用哪些题目，请标明题号或明确“每题/均”。"]
    for index in range(1, question_count + 1):
        applicable = _applies(rules, index)
        sets = [rule.value for rule in applicable if _relation(rule) == "set"
                and isinstance(rule.value, frozenset)]
        minimum = max([rule.value for rule in applicable if _relation(rule) == "minimum"
                       and isinstance(rule.value, int)] + [1])
        maximum = min([rule.value for rule in applicable if _relation(rule) == "maximum"
                       and isinstance(rule.value, int)] + [6])
        exact = {rule.value for rule in applicable if _relation(rule) == "exact"
                 and isinstance(rule.value, int)}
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
    if _relation(rule) == "set" and isinstance(rule.value, frozenset):
        return set(rule.value), None
    return None, rule.value if _relation(rule) == "exact" and isinstance(rule.value, int) else None


def constraint_errors(draft: Any, purpose: str, *,
                      rules: list[AnswerRule] | None = None) -> list[str]:
    rules, errors = answer_constraints(purpose) if rules is None else (rules, [])
    errors = errors or requirement_errors(rules, len(draft.questions))
    if errors:
        return errors
    if re.search(r'保持(?:这些|上述|以下)选项|保持(?:所有)?选项(?:不变|原文)|'
                 r'选项.{0,12}(?:不要改写|不(?:能|得)改写|保持不变)', purpose):
        specified = re.findall(
            r'(?<![A-Za-z])([A-F])\s*(?:选项)?\s*(?:写|为|是|[:：])\s*'
            r'(.+?)(?=[，,；;。]\s*[A-F]\s*(?:选项)?\s*(?:写|为|是|[:：])|[。；;]|$)',
            purpose,
        )
        if len(specified) < 2 or len(draft.questions) != 1:
            return ['无法可靠核对教师要求保持不变的选项，请逐项列明固定文本。']
        for letter, text in specified:
            index = ord(letter) - ord('A')
            if (index >= len(draft.questions[0].options)
                    or draft.questions[0].options[index] != text):
                return ['教师指定的固定选项不可改写；矛盾要求必须拒绝，不能更换答案或选项。']
    for index, question in enumerate(draft.questions, 1):
        actual = set(question.correct_indices)
        for rule in _applies(rules, index):
            relation = _relation(rule)
            if isinstance(rule.value, frozenset):
                valid = relation == 'set' and actual == rule.value
            else:
                valid = (len(actual) >= rule.value if relation == "minimum" else
                         len(actual) <= rule.value if relation == "maximum" else
                         len(actual) == rule.value)
            if not valid:
                return [f"第{index}题未满足教师明确的完整答案集合或数量约束。"]
    return []


def scoped_rules_for_question(rules: list[AnswerRule], question_number: int) -> list[AnswerRule]:
    """Project historical answer rules onto a one-question local update draft."""
    return [
        AnswerRule(rule.relation, rule.value, frozenset({1}), rule.explicit_all)
        for rule in _applies(rules, question_number)
    ]
