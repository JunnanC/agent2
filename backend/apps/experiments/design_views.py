"""Teacher entry points for course environments and template-free experiment design."""

import json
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
    requirement_errors,
    resolve_answer_constraints,
    scoped_rules_for_question,
)
from .draft_regeneration import regenerate_failed_questions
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


class JSONListField(serializers.ListField):
    def get_value(self, dictionary: Any) -> Any:
        # ListField's HTML path wraps a multipart JSON string in another list
        # before to_internal_value can decode it. Keep the actual wire value.
        if hasattr(dictionary, "getlist") and self.field_name in dictionary:
            values = dictionary.getlist(self.field_name)
            if len(values) == 1:
                return values[0]
        return super().get_value(dictionary)

    def to_internal_value(self, data: Any) -> list[Any]:
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError as exc:
                raise serializers.ValidationError("Expected a JSON list") from exc
        return super().to_internal_value(data)


class DraftPurposeSerializer(serializers.Serializer):
    file = serializers.FileField(required=False, write_only=True)
    choice_count = serializers.IntegerField(min_value=0, max_value=50, default=5)
    programming_count = serializers.IntegerField(min_value=0, max_value=50, default=0)
    history = JSONListField(
        child=serializers.CharField(max_length=12000), max_length=10, required=False
    )
    existing_titles = JSONListField(
        child=serializers.CharField(max_length=160), max_length=50, required=False
    )
    existing_questions = JSONListField(
        child=serializers.DictField(), max_length=100, required=False
    )
    context = serializers.CharField(max_length=50000, required=False)
    purpose = serializers.CharField(max_length=4000)
    language = serializers.ChoiceField(choices=TOOLCHAINS, allow_blank=True, default="")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        context = attrs.pop("context", None)
        if context is not None:
            try:
                decoded = json.loads(context)
            except ValueError as exc:
                raise serializers.ValidationError({"context": "Expected a JSON object"}) from exc
            if not isinstance(decoded, dict):
                raise serializers.ValidationError({"context": "Expected a JSON object"})
            for field in ("history", "existing_titles"):
                if field in decoded and field not in attrs:
                    attrs[field] = self.fields[field].run_validation(decoded[field])
        return attrs


def _draft_intent(purpose: str, data: dict[str, Any]) -> dict[str, Any]:
    """Turn explicit teacher wording into constraints the candidate must satisfy."""
    from .draft_constraints import _clauses

    clauses, _ = _clauses(purpose)
    purpose = "；".join(clauses)
    purpose = re.sub(r"(?:不要|不得|不能|禁止|无需).{0,4}(?:追加|覆盖|替换)", "", purpose)
    text = purpose.upper().replace(" ", "")
    target = re.search(r"第\s*([一二三四五六七八九十\d]+)\s*题", purpose)
    number_words = {
        "一": 1,
        "二": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
        "十": 10,
    }
    target_index = None
    if target:
        raw_number = target.group(1)
        parsed_number = (
            number_words[raw_number]
            if raw_number in number_words
            else (int(raw_number) if raw_number.isdigit() else None)
        )
        target_index = parsed_number - 1 if parsed_number else None
    is_change = any(word in purpose for word in (
        "改为", "改成", "调整", "更正", "修改", "替换", "更新", "重新生成", "重生成",
    ))
    if (target_index is not None and is_change
            and not re.search(r"覆盖|替换.*(?:全部|所有)", purpose)):
        mode = "update"
    elif any(word in purpose for word in (
        "覆盖", "替换", "全部重做", "重做全部",
    )):
        mode = "replace"
    elif re.search(r"追加|新增|补充", purpose):
        mode = "append"
    elif re.search(r"重新生成|重生成", purpose):
        mode = "replace"
    else:
        mode = "append"

    required_type = None
    asks_multi = "MULTIPLE_CHOICE" in text or "多选" in purpose
    asks_single = "SINGLE_CHOICE" in text or "单选" in purpose
    if asks_multi != asks_single:
        required_type = "MULTIPLE_CHOICE" if asks_multi else "SINGLE_CHOICE"
    option_match = re.search(r"每题\s*(\d+)\s*个选项", purpose)
    quantity_matches = re.findall(
        r"(?:追加|新增|补充|(?:替换|覆盖)[^。；;\n]{0,20}?为|重做(?:全部)?(?:为)?)\s*"
        r"([一二三四五六七八九十\d]+)\s*(?:道|题)",
        purpose,
    )
    quantity_matches.extend(re.findall(
        r"(?:总共|一共|合计|总数(?:为|是)?)\s*(?:恰好|正好)?\s*(?:生成)?\s*"
        r"([一二三四五六七八九十\d]+)\s*(?:道题|题)", purpose,
    ))
    quantity_words = {
        "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
        "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
    }
    requested_count = None
    if quantity_matches:
        if len(set(quantity_matches)) != 1:
            raise StateConflict(detail={"ai": "contradictory_question_counts"})
        raw_count = quantity_matches[0]
        requested_count = (
            quantity_words.get(raw_count)
            if raw_count in quantity_words
            else int(raw_count)
        )
    option_count = None
    components: dict[str, int] = {}
    for raw, kind in re.findall(
        r'([一二三四五六七八九十\d]+)\s*道\s*'
        r'(?:(?:Python|Java|C\+\+|C|Go)\s*)?'
        r'(?:(?:SINGLE_CHOICE|MULTIPLE_CHOICE)\s*)?(单选|多选|选择|编程)题',
        purpose, re.I,
    ):
        value = quantity_words[raw] if raw in quantity_words else int(raw)
        if kind in components and components[kind] != value:
            raise StateConflict(detail={'ai': 'contradictory_component_counts'})
        components[kind] = value
    named_choice = components.get('选择')
    split_choice = sum(components.get(kind, 0) for kind in ('单选', '多选'))
    if named_choice is not None and split_choice and named_choice != split_choice:
        raise StateConflict(detail={'ai': 'contradictory_choice_counts'})
    named_counts = {}
    if named_choice is not None or split_choice:
        named_counts['choice_count'] = named_choice if named_choice is not None else split_choice
    if '编程' in components:
        named_counts['programming_count'] = components['编程']
    if requested_count is not None and (
        sum(named_counts.values()) > requested_count
        or len(named_counts) == 2 and sum(named_counts.values()) != requested_count
    ):
        raise StateConflict(detail={'ai': 'contradictory_total_and_component_counts'})
    if mode == "update":
        existing = data.get("existing_questions", [])
        if target_index is not None and target_index < len(existing):
            current = existing[target_index]
            required_type = required_type or current.get("task_type")
            option_count = len(current.get("options", [])) if current.get("options") else None
    return {
        "mode": mode,
        "target_index": target_index,
        "required_type": required_type,
        "option_count": int(option_match.group(1))
        if option_match
        else (option_count if mode == "update" else None),
        "requested_count": requested_count,
        "named_counts": named_counts,
    }


class ExperimentDraftSuggestionView(APIView):
    permission_classes = [IsTeachingPortal]

    @extend_schema(request=DraftPurposeSerializer, responses=AssessmentResponseSerializer)
    def post(self, request: HttpRequest, course_id: str) -> Response:
        from apps.agents.lab_agent import (
            LabDraft,
            structured_lab_response,
        )

        course = _course(request, course_id)
        serializer = DraftPurposeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        language = serializer.validated_data["language"]
        data = dict(serializer.validated_data)
        data.pop("file", None)
        intent = _draft_intent(data["purpose"], data)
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
            application_mode = intent['mode']
            if application_mode == 'update' and not existing_questions:
                application_mode = 'replace'
            target_index = intent['target_index'] if application_mode == 'update' else None
            local_update = application_mode == 'update'
            target_number = target_index + 1 if target_index is not None else None
            if local_update:
                if target_index is None or target_index >= len(existing_questions):
                    raise ConstraintRequirementError("找不到要修改的题目。")
                data['choice_count'] = int(
                    existing_questions[target_index]['task_type'] != 'PROGRAMMING')
                data['programming_count'] = 1 - data['choice_count']
            else:
                data.update(intent['named_counts'])
            if not local_update and intent['requested_count'] is not None:
                # Explicit natural-language quantity wins over both omitted defaults and UI fields.
                if data['programming_count'] == 0:
                    data['choice_count'] = intent['requested_count']
                elif data['choice_count'] == 0:
                    data['programming_count'] = intent['requested_count']
                elif data['choice_count'] + data['programming_count'] != intent['requested_count']:
                    raise ConstraintRequirementError("明确总数量与混合题型数量不一致。")
            total = data['choice_count'] + data['programming_count']
            if data['programming_count'] and not language:
                raise ConstraintRequirementError('请选择编程环境。')
            if total > 50 or application_mode == 'append' and len(existing_questions) + total > 50:
                raise ConstraintRequirementError("题目总数最多为50题，本次请求未应用。")
            if total < 1:
                raise ConstraintRequirementError("每次生成至少1题。")
            # Replacement establishes a complete set without obsolete per-question history.
            if ((application_mode == 'replace' and intent['mode'] != 'update')
                    or application_mode == 'append' and existing_questions):
                history = []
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
            # Only the requested output enters the generation context. Preserve the
            # original request for parsing; obsolete whole-paper instructions must
            # not compete with the projected one-question/new-question contract.
            data['history'] = [] if existing_questions else history
            data['existing_questions'] = ([existing_questions[target_index]]
                                          if local_update else [])
            data['existing_titles'] = ([existing_questions[target_index].get('title', '')]
                                       if local_update else data.get('existing_titles', []))
            data['application_mode'] = application_mode
            expected_option_count = intent['option_count']
            expected_type = intent['required_type']
            data['generation_contract'] = {
                'mode': application_mode, 'target_index': target_index,
                'existing_question_count': len(existing_questions),
                'choice_count': data['choice_count'],
                'programming_count': data['programming_count'],
                'task_type': expected_type, 'option_count': expected_option_count,
                'answer_rules': data['resolved_answer_rules'],
                'choice_questions': [
                    {'question': index, 'required_correct_indices': sorted(rule.value)}
                    for index in range(1, data['choice_count'] + 1)
                    for rule in effective_rules
                    if rule.relation.removeprefix('override_') == 'set'
                    and isinstance(rule.value, frozenset)
                    and (rule.questions is None or index in rule.questions)
                ],
            }
            draft = structured_lab_response(
                LabDraft,
                system=(
                    "根据教师对话、现有题目和上传文件生成题目草稿。"
                    "Python稳定排序中最后一趟决定主键，reverse=True的外部效果不等于比较器取反实现。"
                    "后一次排序只保留该次排序键相等的记录顺序，不要误写成保留前一次的等键组顺序。"
                    "报告模板由教师上传，report_requirements 留空。"
                    "严格按 choice_count 和 programming_count 生成对应数量，0 表示不生成。"
                    "choice_count 是单选题与多选题的合计数量，两类均可生成。"
                    "严格遵循教师要求的单选、多选及混合题型，结合历史对话理解调整要求。"
                    "purpose是本轮要求；明确更正覆盖对应题的旧要求，其他要求保留。"
                    "resolved_answer_rules是按作用域解析的有效规则，不得套用被覆盖的旧答案。"
                    "指定完整集合时，先独立构造真正成立和不成立的陈述，再按契约下标放置。"
                    "逐项求值或推理，确保未指定项确实不成立；不得只指定correct_indices。"
                    "update必须完整重新设计目标题的题干、全部选项和解析，旧题仅供理解主题。"
                    "解析只说明最终题目，禁止把修改方案、自我纠错过程或教师指定标准写入解析。"
                    "每道选择题必须明确 task_type：单选为 SINGLE_CHOICE，多选为 MULTIPLE_CHOICE。"
                    "题干、题型、正确答案和解析必须一致，不得将教师要求的多选题生成为单选题。"
                    "generation_contract是唯一有效生成契约。update只输出目标题完整版本；replace输出完整替换集；"
                    "append只输出新增题，数量按契约。历史和否定示例不得覆盖契约。"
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
                from hashlib import sha256

                from apps.agents.private_diagnostics import record_private_ai_diagnostic

                record_private_ai_diagnostic('draft', {
                    'trace_id': getattr(request, 'trace_id', ''), 'attempt': 1,
                    'candidate_sha256': sha256(
                        draft.model_dump_json().encode('utf8')).hexdigest(),
                    'candidate': draft.model_dump(mode='json'),
                    'contract': data['generation_contract'], 'failures': violations,
                })
                previous = draft
                draft = structured_lab_response(
                    LabDraft,
                    system=(
                        "重新生成完整实验草稿，严格遵守教师要求。前次题目的集合、数量或语义校验失败。"
                        "这是全新设计，不要引用或模仿旧题。先分别构造成立和不成立的陈述，"
                        "再按generation_contract.choice_questions的下标放置，逐项求值验证。"
                        "如果主题只是基本整数运算，可用简单加减算式，不要引入不必要的复杂运算。"
                        "解析只能解释最终选项，不得保留纠错过程、假设换选项或按教师标准判错的说法。"
                        "必须重新设计题干、全部选项及解析，确保只有指定集合正确；"
                        "不得截断答案、删除正确项或只改答案而保留矛盾语义。"
                        "correct_indices从零编号，完整保留私有答案和explanation。"
                        "guidance及所有学生可见文字不得泄露答案集合、教师解析或隐藏用例。"
                        "隐藏数据只写hidden_cases，报告要求留空。"
                    ),
                    # A rejected candidate is evidence, not a template: sending
                    # it back anchors the model to false options/key-only edits.
                    data={**data, 'existing_questions': [], 'existing_titles': [],
                          'history': [], 'validation_errors': violations},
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
                if remaining and any('选项语义' in error or '排序' in error for error in remaining):
                    from apps.agents.rubric_agent import RubricAgentConfigurationError

                    record_private_ai_diagnostic('draft', {
                        'trace_id': getattr(request, 'trace_id', ''), 'attempt': 2,
                        'stage': 'REGENERATION_REJECTED_BEFORE_REBUILD',
                        'candidate': draft.model_dump(mode='json'),
                        'candidate_sha256': sha256(
                            draft.model_dump_json().encode('utf8')).hexdigest(),
                        'failures': remaining, 'contract': data['generation_contract'],
                    })
                    try:
                        rebuilt = regenerate_failed_questions(draft, remaining, data)
                    except RubricAgentConfigurationError:
                        rebuilt = None
                    if rebuilt is not None:
                        rebuilt_errors = constraint_errors(
                            rebuilt, data['purpose'], rules=effective_rules,
                        )
                        if (len(rebuilt.questions) != data['choice_count']
                                or len(rebuilt.programming_questions) != data['programming_count']
                                or expected_type and any(
                                    q.task_type != expected_type for q in rebuilt.questions)
                                or expected_option_count and any(
                                    len(q.options) != expected_option_count
                                    for q in rebuilt.questions)):
                            rebuilt_errors.append('重建题目必须完整保留数量、类型及选项数。')
                        if not rebuilt_errors:
                            rebuilt_errors.extend(semantic_errors(rebuilt))
                        draft, remaining = rebuilt, rebuilt_errors
                if remaining:
                    record_private_ai_diagnostic('draft', {
                        'trace_id': getattr(request, 'trace_id', ''), 'attempt': 2,
                        'candidate_sha256': sha256(
                        draft.model_dump_json().encode('utf8')).hexdigest(),
                        'candidate': draft.model_dump(mode='json'),
                        'contract': data['generation_contract'], 'failures': remaining,
                    })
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
                    for item in draft.programming_questions
                )
        except StateConflict:
            raise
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
