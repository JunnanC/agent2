from typing import Any

from rest_framework import serializers

from .academic_calendar import AcademicCalendarSerializer


class TimetableUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    term_id = serializers.CharField(max_length=26, required=False, allow_blank=True)
    academic_term = AcademicCalendarSerializer(required=False)


class TimetableMappingSerializer(serializers.Serializer):
    mapping = serializers.DictField(child=serializers.CharField())
    academic_term = AcademicCalendarSerializer(required=False)


class AdministrativeClassWriteSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=64)
    name = serializers.CharField(max_length=160)
    department = serializers.CharField(max_length=160, required=False, allow_blank=True)
    year_of_entry = serializers.IntegerField(min_value=1900, max_value=2200, required=False)


class AdministrativeClassMemberWriteSerializer(serializers.Serializer):
    student_id = serializers.CharField(max_length=26)


class GenericTimetableResponseSerializer(serializers.Serializer):
    data = serializers.JSONField()
    meta = serializers.DictField(child=serializers.JSONField(), required=False)


class TimetableCalendarSerializer(serializers.Serializer):
    starts_on = serializers.DateField()
    ends_on = serializers.DateField()


class TimetableTermSerializer(serializers.Serializer):
    public_id = serializers.CharField()
    code = serializers.CharField()
    name = serializers.CharField()
    calendar = TimetableCalendarSerializer(allow_null=True)


class TimetableClassSerializer(serializers.Serializer):
    course_id = serializers.CharField()
    course_code = serializers.CharField()
    course_title = serializers.CharField()
    instructor_name = serializers.CharField(allow_blank=True)


class TimetableScheduleSerializer(TimetableClassSerializer):
    public_id = serializers.CharField()
    row_version = serializers.IntegerField()
    starts_on = serializers.DateField(allow_null=True)
    ends_on = serializers.DateField(allow_null=True)
    source = serializers.ChoiceField(choices=["PLATFORM"])
    class_type = serializers.ChoiceField(choices=["TEACHING"])
    term_id = serializers.CharField()
    weekday = serializers.IntegerField()
    start_period = serializers.IntegerField()
    end_period = serializers.IntegerField()
    week_start = serializers.IntegerField(allow_null=True)
    week_end = serializers.IntegerField(allow_null=True)
    week_parity = serializers.ChoiceField(choices=["ALL", "ODD", "EVEN"])
    classroom = serializers.CharField(allow_blank=True)


class CourseScheduleWeeksSerializer(serializers.Serializer):
    week_start = serializers.IntegerField(min_value=1, max_value=60)
    week_end = serializers.IntegerField(min_value=1, max_value=60)
    week_parity = serializers.ChoiceField(choices=["ALL", "ODD", "EVEN"])
    classroom = serializers.CharField(max_length=128, allow_blank=True, required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        start, end, parity = attrs["week_start"], attrs["week_end"], attrs["week_parity"]
        if end < start:
            raise serializers.ValidationError({"week_end": "结束周不能早于开始周"})
        if start == end and parity != "ALL" and (start % 2 == 1) != (parity == "ODD"):
            raise serializers.ValidationError({"week_parity": "周次范围内没有符合单双周的教学周"})
        return attrs


class CourseScheduleAddSerializer(serializers.Serializer):
    weekday = serializers.IntegerField(min_value=1, max_value=7)
    start_period = serializers.IntegerField(min_value=1, max_value=24)
    end_period = serializers.IntegerField(min_value=1, max_value=24)
    week_start = serializers.IntegerField(min_value=1, max_value=60, default=1)
    week_end = serializers.IntegerField(min_value=1, max_value=60, default=16)
    week_parity = serializers.ChoiceField(choices=["ALL", "ODD", "EVEN"], default="ALL")
    classroom = serializers.CharField(max_length=128, allow_blank=True, default="")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["end_period"] < attrs["start_period"]:
            raise serializers.ValidationError({"end_period": "结束节次不能早于开始节次"})
        if attrs["week_end"] < attrs["week_start"]:
            raise serializers.ValidationError({"week_end": "结束周不能早于开始周"})
        if attrs["week_start"] == attrs["week_end"] and attrs["week_parity"] != "ALL" and (
            (attrs["week_start"] % 2 == 1) != (attrs["week_parity"] == "ODD")
        ):
            raise serializers.ValidationError({"week_parity": "周次范围内没有符合单双周的教学周"})
        return attrs


class CourseScheduleCollectionSerializer(serializers.Serializer):
    schedules = CourseScheduleAddSerializer(many=True, min_length=1, max_length=20)


class TermTimetableDataSerializer(serializers.Serializer):
    term = TimetableTermSerializer()
    terms = TimetableTermSerializer(many=True)
    classes = TimetableClassSerializer(many=True)
    total = serializers.IntegerField(required=False)
    schedules = TimetableScheduleSerializer(many=True)


class TermTimetableResponseSerializer(GenericTimetableResponseSerializer):
    data = TermTimetableDataSerializer()


class TeachingCourseTimetableDataSerializer(serializers.Serializer):
    can_edit = serializers.BooleanField()
    course_id = serializers.CharField()
    class_type = serializers.ChoiceField(choices=["TEACHING"])
    term = TimetableTermSerializer()
    schedules = TimetableScheduleSerializer(many=True)


class TeachingCourseTimetableResponseSerializer(GenericTimetableResponseSerializer):
    data = TeachingCourseTimetableDataSerializer()


class TimetableScheduleResponseSerializer(GenericTimetableResponseSerializer):
    data = TimetableScheduleSerializer()
