from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.accounts.permissions import IsTeachingPortal

from .class_grades import analyze_released_grades, current_released_results
from .grade_exports import grade_workbook
from .selectors import teaching_course
from .views import AnalyticsAPIView, _response


class GradeSummarySerializer(serializers.Serializer):
    expected = serializers.IntegerField()
    completed = serializers.IntegerField()
    completion_rate = serializers.FloatField(allow_null=True)
    score = serializers.FloatField()
    max_score = serializers.FloatField()
    percent = serializers.FloatField(allow_null=True)


class ClassGradeSummarySerializer(GradeSummarySerializer):
    failure_rate = serializers.FloatField(allow_null=True)


class ExperimentGradeSummarySerializer(GradeSummarySerializer):
    publication_id = serializers.CharField()
    title = serializers.CharField()
    deadline = serializers.DateTimeField()
    released_at = serializers.DateTimeField()


class StudentGradeSummarySerializer(GradeSummarySerializer):
    student_id = serializers.CharField()
    student_name = serializers.CharField()
    rank = serializers.IntegerField(allow_null=True)
    failed = serializers.BooleanField(allow_null=True)


class GradePartSummarySerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["CHOICE", "PROGRAMMING", "REPORT"])
    label = serializers.CharField()
    percent = serializers.FloatField(allow_null=True)
    suggestion = serializers.CharField(allow_blank=True)


class ReleasedResultSerializer(serializers.Serializer):
    publication_id = serializers.CharField()
    task_id = serializers.CharField(allow_null=True)
    student_id = serializers.CharField()
    student_name = serializers.CharField()
    status = serializers.ChoiceField(choices=["SUBMITTED", "PARTIAL", "NOT_SUBMITTED"])
    score = serializers.FloatField()
    max_score = serializers.FloatField()


class UnconfirmedGradeSerializer(serializers.Serializer):
    publication_id = serializers.CharField(required=False)
    task_id = serializers.CharField(allow_blank=True)
    reason = serializers.CharField()


class ReleasedGradeReportSerializer(serializers.Serializer):
    summary = ClassGradeSummarySerializer()
    experiments = ExperimentGradeSummarySerializer(many=True)
    students = StudentGradeSummarySerializer(many=True)
    parts = GradePartSummarySerializer(many=True)
    results = ReleasedResultSerializer(many=True)
    awaiting_confirmation = UnconfirmedGradeSerializer(many=True)


class ReleasedGradeResponseSerializer(serializers.Serializer):
    data = ReleasedGradeReportSerializer()
    meta = serializers.DictField()


class GradeExportDataSerializer(serializers.Serializer):
    filename = serializers.CharField()
    content_base64 = serializers.CharField()


class GradeExportResponseSerializer(serializers.Serializer):
    data = GradeExportDataSerializer()
    meta = serializers.DictField()


def _report(request, course_id, *, course=None):
    if course is None:
        course = teaching_course(actor=request.user, course_id=course_id)
    experiments, results, awaiting = current_released_results(course)
    selected = {key for key in request.query_params.get("publication_ids", "").split(",") if key}
    if selected - {experiment.publication_id for experiment in experiments}:
        raise ValidationError({"publication_ids": "选择本班已发布成绩的实验"})
    return analyze_released_grades(experiments, results, selected, awaiting)


class TeachingClassGradesView(AnalyticsAPIView):
    permission_classes = [IsTeachingPortal]

    @extend_schema(
        parameters=[OpenApiParameter("publication_ids", str)],
        responses=ReleasedGradeResponseSerializer,
        tags=["teaching-analytics"],
        extensions={"x-portals": ["TEACHING"]},
    )
    def get(self, request, course_id):
        return _response(request, _report(request, course_id))


class TeachingClassGradesExportView(AnalyticsAPIView):
    permission_classes = [IsTeachingPortal]

    @extend_schema(
        parameters=[OpenApiParameter("publication_ids", str)],
        responses=GradeExportResponseSerializer,
        tags=["teaching-analytics"],
        extensions={"x-portals": ["TEACHING"]},
    )
    def get(self, request, course_id):
        course = teaching_course(actor=request.user, course_id=course_id)
        report = _report(request, course_id, course=course)
        student_numbers = dict(
            User.objects.filter(
                public_id__in=[student["student_id"] for student in report["students"]]
            ).values_list("public_id", "student_number")
        )
        return _response(
            request, grade_workbook(course=course, report=report, student_numbers=student_numbers)
        )
