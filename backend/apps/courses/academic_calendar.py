"""Immutable academic calendars, reusable without changing other teachers' courses."""

from datetime import datetime, time
from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers

from .models import AcademicTerm


class AcademicCalendarSerializer(serializers.Serializer):
    academic_year = serializers.IntegerField(min_value=1900, max_value=2200)
    semester = serializers.ChoiceField(choices=("第一学期", "第二学期", "短学期"))
    starts_on = serializers.DateField()
    ends_on = serializers.DateField()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["ends_on"] < attrs["starts_on"]:
            raise serializers.ValidationError({"ends_on": "结束日期不能早于开始日期"})
        if (attrs["ends_on"] - attrs["starts_on"]).days > 420:
            raise serializers.ValidationError({"ends_on": "学期不能超过 60 周"})
        return attrs


def calendar_term(data: dict[str, Any]) -> AcademicTerm:
    start, end = data["starts_on"], data["ends_on"]
    year, semester = data["academic_year"], data["semester"]
    index = ("第一学期", "第二学期", "短学期").index(semester) + 1
    code = f"CAL-{year}-{index}-{start:%Y%m%d}-{end:%Y%m%d}"
    zone = timezone.get_default_timezone()
    try:
        with transaction.atomic():
            term, _ = AcademicTerm.objects.get_or_create(
                code=code,
                defaults={
                    "name": f"{year}-{year + 1} 学年{semester}",
                    "starts_at": timezone.make_aware(datetime.combine(start, time.min), zone),
                    "ends_at": timezone.make_aware(datetime.combine(end, time.max), zone),
                },
            )
            return term
    except IntegrityError:
        return AcademicTerm.objects.get(code=code)
