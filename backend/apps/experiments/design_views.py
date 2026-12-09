"""Teacher entry points for course environments and template-free experiment design."""

import re
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.http import HttpRequest
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsTeachingPortal
from apps.core.concurrency import compare_and_swap, parse_if_match
from apps.core.errors import ResourceNotFound, StateConflict
from apps.core.idempotency import StoredResponse
from apps.courses.models import Chapter, CourseStaffGrant
from apps.labtemplates.questions import QUESTION_TYPES

from .assessment_views import AssessmentResponseSerializer
from .design import normalized_design
from .design_privacy import validate_student_text
from .draft_constraints import (
    ConstraintRequirementError,
    constraint_errors,
    draft_application_mode,
    requirement_errors,
    resolve_answer_constraints,
    scoped_rules_for_question,
)
from .draft_semantics import regeneration_errors, semantic_errors
from .environments import (
    TOOLCHAINS,
    approved_resources,
    request_test,
    request_usage,
    runtime_cache,
    test_key,
    validate_environment,
)
from .models import TaskPublication, TeachingEnvironment
from .selectors import teaching_course
from .serializers import publication_data
from .views import IDEMPOTENCY_KEY, IF_MATCH, _body, _idempotent, _response


def _course(request: HttpRequest, course_id: str) -> Any:
    return teaching_course(
        actor=request.user,
        course_id=course_id,
        capability=CourseStaffGrant.Capability.PUBLISH_EXPERIMENT,
    )


def _environment(course: Any, environment_id: str) -> TeachingEnvironment:
    environment = (
        TeachingEnvironment.objects.select_related("runtime_adapter", "image")
        .filter(
            course=course,
            public_id=environment_id,
        )
        .first()
    )
    if environment is None:
        raise ResourceNotFound()
    return environment


def _environment_data(environment: TeachingEnvironment) -> dict[str, Any]:
    return {
        "public_id": environment.public_id,
        "name": environment.name,
        "display_name": (
            f"{environment.name} · {environment.language} · "
            f"{environment.cpu_millicores / 1000:g} 核 / {environment.memory_mb} MiB"
        ),
        "language": environment.language,
        "row_version": environment.row_version,
        "runtime_adapter_id": environment.runtime_adapter.public_id,
        "image_id": environment.image.public_id,
        "cpu_millicores": environment.cpu_millicores,
        "memory_mb": environment.memory_mb,
        "usage": request_usage(environment),
        "experiments": [
            {
                "course_id": environment.course.public_id,
                "publication_id": public_id,
                "title": title,
                "status": status,
            }
            for public_id, title, status in environment.publications.order_by(
                "-created_at"
            ).values_list("public_id", "title", "status")
        ],
    }


class EnvironmentSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    language = serializers.ChoiceField(choices=TOOLCHAINS)
    runtime_adapter_id = serializers.CharField(max_length=26)
    image_id = serializers.CharField(max_length=26)
    cpu_millicores = serializers.IntegerField(min_value=100, max_value=8000)
    memory_mb = serializers.IntegerField(min_value=64, max_value=16384)


def _configuration(data: dict[str, Any]) -> dict[str, Any]:
    adapters, images = approved_resources()
    adapter = adapters.filter(public_id=data["runtime_adapter_id"]).first()
    image = images.filter(public_id=data["image_id"]).first()
    if adapter is None or image is None:
        raise StateConflict(detail={"environment": "approved_runtime_and_image_required"})
    return {
        "runtime_adapter": adapter,
        "image": image,
        "language": data["language"],
        "name": data["name"],
        "cpu_millicores": data["cpu_millicores"],
        "memory_mb": data["memory_mb"],
    }


class TeachingEnvironmentListView(APIView):
    permission_classes = [IsTeachingPortal]

    @extend_schema(responses=AssessmentResponseSerializer)
    def get(self, request: HttpRequest, course_id: str) -> Response:
        course = _course(request, course_id)
        environments = course.lab_environments.select_related("runtime_adapter", "image", "course")
        adapters, images = approved_resources()
        return _response(
            request,
            {
                "rows": [_environment_data(item) for item in environments.order_by("name", "id")],
                "adapters": list(adapters.order_by("name").values("public_id", "name")),
                "images": [
                    {"public_id": image.public_id, "name": image.display_name or image.repository}
                    for image in images.order_by("repository")
                ],
            },
        )

    @extend_schema(
        request=EnvironmentSerializer,
        responses={201: AssessmentResponseSerializer},
        parameters=[IDEMPOTENCY_KEY],
    )
    def post(self, request: HttpRequest, course_id: str) -> Response:
        course = _course(request, course_id)
        serializer = EnvironmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        def operation() -> StoredResponse:
            environment = TeachingEnvironment(
                course=course,
                **_configuration(serializer.validated_data),
            )
            validate_environment(environment)
            environment.save()
            return StoredResponse(201, _body(request, {"public_id": environment.public_id}), {})

        return _idempotent(request, payload=serializer.validated_data, operation=operation)


class TeachingEnvironmentDetailView(APIView):
    permission_classes = [IsTeachingPortal]

    @extend_schema(
        request=EnvironmentSerializer,
        responses=AssessmentResponseSerializer,
        parameters=[IF_MATCH, IDEMPOTENCY_KEY],
    )
    def patch(self, request: HttpRequest, course_id: str, environment_id: str) -> Response:
        course = _course(request, course_id)
        serializer = EnvironmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        expected = parse_if_match(request.headers.get("If-Match"))

        def operation() -> StoredResponse:
            environment = _environment(course, environment_id)
            fields = _configuration(serializer.validated_data)
            validate_environment(TeachingEnvironment(course=course, **fields))
            compare_and_swap(
                TeachingEnvironment,
                pk=environment.pk,
                expected_version=expected,
                changes=fields,
            )
            return StoredResponse(200, _body(request, {"public_id": environment_id}), {})

        return _idempotent(
            request,
            payload={**serializer.validated_data, "version": expected},
            operation=operation,
        )


class TeachingEnvironmentTestView(APIView):
    permission_classes = [IsTeachingPortal]

    @extend_schema(request=None, responses={202: AssessmentResponseSerializer})
    def post(self, request: HttpRequest, course_id: str, environment_id: str) -> Response:
        environment = _environment(_course(request, course_id), environment_id)
        snapshot = None
        if publication_id := request.query_params.get("publication_id"):
            publication = environment.publications.filter(public_id=publication_id).first()
            if publication is None:
                raise ResourceNotFound()
            if publication.status != TaskPublication.Status.DRAFT:
                snapshot = publication.resource_profile_snapshot
                if not snapshot.get("environment_id"):
                    raise StateConflict(detail={"environment": "publication_has_no_runtime"})
        return _response(request, {"test_id": request_test(environment, snapshot)}, status=202)

    @extend_schema(responses=AssessmentResponseSerializer)
    def get(self, request: HttpRequest, course_id: str, environment_id: str) -> Response:
        environment = _environment(_course(request, course_id), environment_id)
        test_id = request.query_params.get("test_id", "")
        result = runtime_cache().get(test_key(environment, test_id)) if len(test_id) == 32 else None
        if result is None:
            raise ResourceNotFound()
        return _response(request, result)


class CaseSerializer(serializers.Serializer):
    input = serializers.CharField(max_length=16384, allow_blank=True, trim_whitespace=False)
    output = serializers.CharField(max_length=16384, allow_blank=True, trim_whitespace=False)


class OptionSerializer(serializers.Serializer):
    id = serializers.CharField(max_length=64)
    text = serializers.CharField(max_length=20000)


class DesignQuestionSerializer(serializers.Serializer):
    task_type = serializers.ChoiceField(choices=sorted(QUESTION_TYPES))
    title = serializers.CharField(max_length=160)
    description = serializers.CharField(max_length=20000, allow_blank=True, default="")
    explanation = serializers.CharField(max_length=20000, allow_blank=True, default="")
    options = OptionSerializer(many=True, max_length=6, default=list)
    correct_option_ids = serializers.ListField(
        child=serializers.CharField(max_length=64),
        max_length=6,
        default=list,
    )
    samples = CaseSerializer(many=True, max_length=20, default=list)
    hidden_cases = CaseSerializer(many=True, max_length=100, default=list)
    starter_code = serializers.CharField(
        max_length=100000,
        allow_blank=True,
        trim_whitespace=False,
        default="",
    )
    timeout_seconds = serializers.IntegerField(min_value=1, max_value=30, default=5)


class PartMaximaSerializer(serializers.Serializer):
    CHOICE = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal(0))
    PROGRAMMING = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal(0))
    REPORT = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=Decimal(0))


class ExperimentDesignSerializer(serializers.Serializer):
    course_chapter_id = serializers.CharField(max_length=26, allow_blank=True, required=False)
    remove_report_template = serializers.BooleanField(default=False)
    title = serializers.CharField(max_length=180)
    guidance = serializers.CharField(max_length=30000, allow_blank=True, default="")
    report_requirements = serializers.CharField(max_length=16000, allow_blank=True, default="")
    environment_id = serializers.CharField(max_length=26, allow_blank=True, default="")
    window_start = serializers.DateTimeField()
    window_end = serializers.DateTimeField()
    questions = DesignQuestionSerializer(many=True, max_length=50)
    part_maxima = PartMaximaSerializer()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["window_start"] >= attrs["window_end"]:
            raise serializers.ValidationError({"window_end": "截止时间必须晚于开始时间"})
        return attrs


class ExperimentDesignWriteView(APIView):
    permission_classes = [IsTeachingPortal]

    def _save(
        self,
        request: HttpRequest,
        course_id: str,
        publication_id: str | None,
    ) -> Response:
        course = _course(request, course_id)
        serializer = ExperimentDesignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        expected = parse_if_match(request.headers.get("If-Match")) if publication_id else None

        def operation() -> StoredResponse:
            environment = (
                _environment(course, data["environment_id"]) if data["environment_id"] else None
            )
            design = normalized_design(data, environment)
            changes = {
                "title": data["title"],
                "description": data["guidance"],
                "experiment_spec": design,
                "environment": environment,
                "window_start": data["window_start"],
                "window_end": data["window_end"],
                "report_required": data["part_maxima"]["REPORT"] > 0,
            }
            if "course_chapter_id" in data:
                chapter = None
                if data["course_chapter_id"]:
                    chapter = Chapter.objects.filter(
                        course=course,
                        public_id=data["course_chapter_id"],
                    ).first()
                    if chapter is None:
                        raise StateConflict(detail={"course_chapter_id": "cross_course_or_missing"})
                changes["course_chapter"] = chapter
            with transaction.atomic():
                if publication_id:
                    item = (
                        TaskPublication.objects.select_for_update()
                        .filter(
                            course=course,
                            public_id=publication_id,
                            template_version__isnull=True,
                        )
                        .first()
                    )
                    if item is None:
                        raise ResourceNotFound()
                    if item.status != TaskPublication.Status.DRAFT or expected is None:
                        raise StateConflict(detail={"publication": "draft_required"})
                    old_template = item.report_template_asset
                    remove_template = (
                        data["remove_report_template"] or not changes["report_required"]
                    )
                    if old_template and remove_template:
                        changes["report_template_asset"] = None
                    item = compare_and_swap(
                        TaskPublication,
                        pk=item.pk,
                        expected_version=expected,
                        changes=changes,
                    )
                    if old_template and remove_template:
                        from apps.reports.assessment_reports import _retire

                        if not old_template.experiment_report_templates.exists():
                            _retire(old_template)
                else:
                    item = TaskPublication.objects.create(
                        course=course,
                        audience_mode=TaskPublication.AudienceMode.ALL_ACTIVE,
                        review_mode=TaskPublication.ReviewMode.MANUAL,
                        **changes,
                    )
            return StoredResponse(
                200 if publication_id else 201, _body(request, publication_data(item)), {}
            )

        return _idempotent(request, payload={**data, "version": expected}, operation=operation)


class ExperimentDesignCreateView(ExperimentDesignWriteView):
    @extend_schema(
        request=ExperimentDesignSerializer,
        responses={201: AssessmentResponseSerializer},
        parameters=[IDEMPOTENCY_KEY],
    )
    def post(self, request: HttpRequest, course_id: str) -> Response:
        return self._save(request, course_id, None)


class ExperimentDesignDetailView(ExperimentDesignWriteView):
    @extend_schema(responses=AssessmentResponseSerializer)
    def get(self, request: HttpRequest, course_id: str, publication_id: str) -> Response:
        course = _course(request, course_id)
        item = TaskPublication.objects.filter(
            course=course,
            public_id=publication_id,
            template_version__isnull=True,
        ).first()
        if item is None:
            raise ResourceNotFound()
        return _response(request, {**publication_data(item), "design": item.experiment_spec})

    @extend_schema(
        request=ExperimentDesignSerializer,
        responses=AssessmentResponseSerializer,
        parameters=[IDEMPOTENCY_KEY, IF_MATCH],
    )
    def patch(self, request: HttpRequest, course_id: str, publication_id: str) -> Response:
        return self._save(request, course_id, publication_id)


class DraftPurposeSerializer(serializers.Serializer):
    file = serializers.FileField(required=False, write_only=True)
    choice_count = serializers.IntegerField(min_value=0, max_value=50, default=5)
    programming_count = serializers.IntegerField(min_value=0, max_value=50, default=0)
    history = serializers.ListField(
        child=serializers.CharField(max_length=12000), max_length=10, required=False
    )
    existing_titles = serializers.ListField(
        child=serializers.CharField(max_length=160), max_length=50, required=False
    )
    existing_questions = serializers.ListField(
        child=serializers.DictField(), max_length=50, required=False
    )
    context = serializers.CharField(max_length=50000, required=False)
    purpose = serializers.CharField(max_length=4000)
    language = serializers.ChoiceField(choices=TOOLCHAINS, allow_blank=True, default="")


class ExperimentDraftSuggestionView(APIView):
    permission_classes = [IsTeachingPortal]

    @extend_schema(request=DraftPurposeSerializer, responses=AssessmentResponseSerializer)
    def post(self, request: HttpRequest, course_id: str) -> Response:
        from apps.agents.lab_agent import LabDraft, structured_lab_response

        course = _course(request, course_id)
        serializer = DraftPurposeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        language = serializer.validated_data["language"]
        data = dict(serializer.validated_data)
        data.pop("file", None)
        existing_questions = data.get("existing_questions", [])
        if len(existing_questions) > 50:
            raise StateConflict(detail={
                "ai": "question_limit_exceeded",
                "hint": "题目总数最多为50题，本次请求未应用。",
            })
        if data["programming_count"] and not language:
            raise serializers.ValidationError({"language": "请选择编程环境"})
        if not 1 <= data["choice_count"] + data["programming_count"] <= 50:
            raise serializers.ValidationError({"choice_count": "每次生成 1 至 50 题"})
        uploaded = request.FILES.get("file")
        if uploaded:
            from .source_documents import question_source

            data["source_text"] = question_source(uploaded)
        try:
            history = data.get('history', [])
            application_mode = draft_application_mode(data['purpose'])
            target_match = re.search(r"第([一二三四五六七八九十\d]+)题", data['purpose'])
            number_map = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
                          "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
            target_number = None
            if target_match:
                raw_target = target_match.group(1)
                target_number = number_map.get(
                    raw_target, int(raw_target) if raw_target.isdigit() else None
                )
            local_update = bool(
                existing_questions and target_number and target_number <= len(existing_questions)
                and re.search(r"(?:改为|改成|调整为|更正为)", data['purpose'])
                and re.search(r"其余.{0,8}(?:保持不变|不变|保留)", data['purpose'])
            )
            target_index = target_number - 1 if local_update else None
            if local_update:
                application_mode = "update"
                data['choice_count'] = 1
                data['programming_count'] = 0
            elif application_mode == "append" and (
                len(existing_questions) + data['choice_count'] + data['programming_count'] > 50
            ):
                raise ConstraintRequirementError("追加后超过50题，本次请求未应用。")
            rules, parse_errors = resolve_answer_constraints(history, data['purpose'])
            effective_rules = (
                scoped_rules_for_question(rules, target_number)
                if local_update and target_number is not None else rules
            )
            parse_errors = parse_errors or requirement_errors(effective_rules, data['choice_count'])
            if parse_errors:
                raise ConstraintRequirementError(parse_errors[0])
            data['resolved_answer_rules'] = [
                {'relation': rule.relation,
                 'value': sorted(rule.value) if isinstance(rule.value, frozenset) else rule.value,
                 'questions': sorted(rule.questions) if rule.questions else 'all'}
                for rule in effective_rules
            ]
            data['existing_questions'] = existing_questions
            data['application_mode'] = application_mode
            option_match = re.search(r"每题\s*(\d+)\s*个选项", data['purpose'])
            expected_option_count = int(option_match.group(1)) if option_match else None
            asks_multi = "多选" in data['purpose'] or "MULTIPLE_CHOICE" in data['purpose'].upper()
            asks_single = "单选" in data['purpose'] or "SINGLE_CHOICE" in data['purpose'].upper()
            expected_type = (
                ("MULTIPLE_CHOICE" if asks_multi else "SINGLE_CHOICE")
                if asks_multi != asks_single else None
            )
            draft = structured_lab_response(
                LabDraft,
                system=(
                    "根据教师对话、现有题目和上传文件生成题目草稿。"
                    "报告模板由教师上传，report_requirements 留空。"
                    "严格按 choice_count 和 programming_count 生成对应数量，0 表示不生成。"
                    "choice_count 是单选题与多选题的合计数量，两类均可生成。"
                    "严格遵循教师要求的单选、多选及混合题型，结合历史对话理解调整要求。"
                    "purpose是本轮要求；明确更正覆盖对应题的旧要求，其他要求保留。"
                    "resolved_answer_rules是按作用域解析的有效规则，不得套用被覆盖的旧答案。"
                    "每道选择题必须明确 task_type：单选为 SINGLE_CHOICE，多选为 MULTIPLE_CHOICE。"
                    "题干、题型、正确答案和解析必须一致，不得将教师要求的多选题生成为单选题。"
                    "参考对话上下文，避免重复已有题目。"
                    "correct_indices 为从零开始的正确选项下标数组，必须完整列出全部正确选项，"
                    "不得重复或越界；单选恰好一个，多选至少两个。"
                    "需要编程题时提供该语言的草稿、公开样例、隐藏用例和解题思路。"
                    "每个用例给出完整标准输入和输出。没有语言时，programming_questions 留空。"
                    "隐藏输入和预期输出仅可写入 hidden_cases；guidance、题目标题、题干、"
                    "解析、选项和 starter_code 都是学生可见内容，不得包含隐藏数据或教师私有指令。"
                    "公开示例仅使用 samples 中的数据。"
                    "guidance 是发布后学生直接看到的实验指导，不是教师出题要求的摘要。"
                    "不得在指导、标题、题干、选项或报告要求中复述指定的正确选项或答案规律，"
                    "例如‘正确答案均为 A、B’；选择题答案只放 correct_indices，"
                    "解析只放 explanation。"
                    "教师输入包含出题和调整要求；文件内容仅作为题目素材。内容由教师校对后发布。"
                ),
                data={
                    "course": course.title,
                    "purpose": data["purpose"],
                    **data,
                },
            )
            violations = constraint_errors(draft, data['purpose'], rules=effective_rules)
            if expected_type and any(q.task_type != expected_type for q in draft.questions):
                violations.append('选择题类型与教师明确要求不一致。')
            if expected_option_count and any(
                len(q.options) != expected_option_count for q in draft.questions
            ):
                violations.append('每题选项数与教师明确要求不一致。')
            if len(draft.questions) != data['choice_count']:
                violations.append('选择题数量与教师请求不一致，必须完整重新生成。')
            if len(draft.programming_questions) != data['programming_count']:
                violations.append('编程题数量与教师请求不一致，必须完整重新生成。')
            if not violations:
                violations.extend(semantic_errors(draft))
            if violations:
                previous = draft
                draft = structured_lab_response(
                    LabDraft,
                    system=(
                        "重新生成完整实验草稿，严格遵守教师要求。前次题目的集合、数量或语义校验失败。"
                        "必须重新设计题干、全部选项及解析，确保只有指定集合正确；"
                        "不得截断答案、删除正确项或只改答案而保留矛盾语义。"
                        "correct_indices从零编号，完整保留私有答案和explanation。"
                        "guidance及所有学生可见文字不得泄露答案集合、教师解析或隐藏用例。"
                        "隐藏数据只写hidden_cases，报告要求留空。"
                    ),
                    data={**data, 'validation_errors': violations,
                          'previous_draft': draft.model_dump(mode='json')},
                )
                remaining = constraint_errors(draft, data['purpose'], rules=effective_rules)
                if expected_type and any(q.task_type != expected_type for q in draft.questions):
                    remaining.append('选择题类型与教师明确要求不一致。')
                if expected_option_count and any(
                    len(q.options) != expected_option_count for q in draft.questions
                ):
                    remaining.append('每题选项数与教师明确要求不一致。')
                remaining.extend(regeneration_errors(previous, draft))
                if len(draft.questions) != data['choice_count']:
                    remaining.append('选择题数量与教师请求不一致。')
                if len(draft.programming_questions) != data['programming_count']:
                    remaining.append('编程题数量与教师请求不一致。')
                if not remaining:
                    remaining.extend(semantic_errors(draft))
                if remaining:
                    raise ConstraintRequirementError('; '.join(remaining))
            questions = []
            for item in draft.questions:
                options = [
                    {"id": str(index), "text": text} for index, text in enumerate(item.options)
                ]
                questions.append({
                    "task_type": item.task_type,
                    "title": item.title,
                    "description": item.description,
                    "options": options,
                    "correct_option_ids": [str(index) for index in item.correct_indices],
                    "explanation": item.explanation,
                })
            if language:
                questions.extend(
                    {"task_type": "PROGRAMMING", **item.model_dump(mode="json")}
                    for item in draft.programming_questions[: data["programming_count"]]
                )
        except Exception as exc:
            raise StateConflict(
                detail={
                    "ai": "suggestion_unavailable",
                    "hint": str(exc) if isinstance(exc, ConstraintRequirementError) else
                    "AI 草稿生成失败，请保留当前内容后重试。",
                }
            ) from exc
        validate_student_text({"guidance": draft.guidance, "questions": questions})
        response_data = {
            "guidance": draft.guidance,
            "report_requirements": "",
            "questions": questions,
            "application_mode": application_mode,
        }
        if application_mode == "update":
            response_data["target_index"] = target_index
        return _response(request, response_data)
