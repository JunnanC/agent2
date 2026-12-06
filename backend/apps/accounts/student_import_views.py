from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.idempotency import StoredResponse

from .permissions import IsPlatformPortal
from .student_imports import (
    activation_excel,
    import_students,
    student_file_csv,
    student_file_preview,
)
from .views import _context, _idempotent_response, _meta


@extend_schema_field(OpenApiTypes.BINARY)
class StudentImportFileField(serializers.FileField):
    pass


class StudentImportPreviewInputSerializer(serializers.Serializer):
    file = StudentImportFileField(write_only=True)
    sheet_index = serializers.IntegerField(min_value=0, default=0)
    header_row = serializers.IntegerField(min_value=1, required=False)


class StudentImportPreviewColumnSerializer(serializers.Serializer):
    index = serializers.IntegerField()
    label = serializers.CharField()


class StudentImportPreviewRowSerializer(serializers.Serializer):
    row_number = serializers.IntegerField()
    values = serializers.ListField(child=serializers.CharField(allow_blank=True))


class StudentImportSheetSerializer(serializers.Serializer):
    index = serializers.IntegerField()
    name = serializers.CharField()


class StudentImportPreviewDataSerializer(serializers.Serializer):
    sheets = StudentImportSheetSerializer(many=True)
    sheet_index = serializers.IntegerField()
    header_row = serializers.IntegerField()
    total_rows = serializers.IntegerField()
    row_count = serializers.IntegerField()
    columns = StudentImportPreviewColumnSerializer(many=True)
    preview_rows = StudentImportPreviewRowSerializer(many=True)
    suggested_mapping = serializers.DictField(child=serializers.IntegerField())


class StudentImportPreviewResponseSerializer(serializers.Serializer):
    data = StudentImportPreviewDataSerializer()
    meta = serializers.DictField()


class PlatformStudentImportPreviewView(APIView):
    permission_classes = [IsPlatformPortal]

    @extend_schema(
        request=StudentImportPreviewInputSerializer,
        responses={200: StudentImportPreviewResponseSerializer},
        tags=["platform-accounts"],
        extensions={"x-portals": ["PLATFORM"]},
    )
    def post(self, request):
        serializer = StudentImportPreviewInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        data = student_file_preview(
            values["file"], sheet_index=values["sheet_index"], header_row=values.get("header_row")
        )
        return Response({"data": data, "meta": _meta(request)})


class StudentImportInputSerializer(serializers.Serializer):
    csv = serializers.CharField(
        max_length=1024 * 1024, trim_whitespace=False, write_only=True, required=False
    )
    file = StudentImportFileField(write_only=True, required=False)
    initial_password = serializers.CharField(
        max_length=256, trim_whitespace=False, write_only=True, required=False
    )
    sheet_index = serializers.IntegerField(min_value=0, default=0)
    header_row = serializers.IntegerField(min_value=1, required=False)
    column_mapping = serializers.JSONField(required=False)
    activation_required = serializers.BooleanField(default=False)

    def validate(self, attrs):
        if ("csv" in attrs) == ("file" in attrs):
            raise serializers.ValidationError("请上传文件或提供 CSV 内容，二选一")
        if "file" in attrs:
            attrs["csv"] = student_file_csv(
                attrs.pop("file"),
                sheet_index=attrs["sheet_index"],
                header_row=attrs.get("header_row"),
                column_mapping=attrs.get("column_mapping"),
            )
        elif "column_mapping" in attrs:
            raise serializers.ValidationError({"column_mapping": "字段映射需要上传原始文件"})
        return attrs


class StudentImportRowSerializer(serializers.Serializer):
    row_number = serializers.IntegerField()
    student_number = serializers.CharField()
    display_name = serializers.CharField(required=False, allow_blank=True)
    class_name = serializers.CharField(required=False, allow_blank=True)
    activation_code = serializers.CharField(required=False)
    activation_expires_at = serializers.DateTimeField(required=False)
    status = serializers.ChoiceField(choices=["CREATED", "FAILED"])
    user_id = serializers.CharField(required=False)
    error = serializers.CharField(required=False)


class StudentActivationExcelSerializer(serializers.Serializer):
    filename = serializers.CharField()
    content_base64 = serializers.CharField()


class StudentImportDataSerializer(serializers.Serializer):
    rows = StudentImportRowSerializer(many=True)
    activation_excel = StudentActivationExcelSerializer(allow_null=True)


class StudentImportResponseSerializer(serializers.Serializer):
    data = StudentImportDataSerializer()
    meta = serializers.DictField()


class PlatformStudentImportView(APIView):
    permission_classes = [IsPlatformPortal]

    @extend_schema(
        operation_id="platform_student_import",
        request=StudentImportInputSerializer,
        responses={200: StudentImportResponseSerializer},
        tags=["platform-accounts"],
        extensions={"x-portals": ["PLATFORM"]},
    )
    def post(self, request):
        serializer = StudentImportInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        def operation():
            rows = import_students(
                csv_payload=serializer.validated_data["csv"],
                context=_context(request),
                initial_password=serializer.validated_data.get("initial_password"),
                activation_required=serializer.validated_data["activation_required"],
            )
            return StoredResponse(
                200,
                {
                    "data": {
                        "rows": rows,
                        "activation_excel": activation_excel(rows),
                    },
                    "meta": _meta(request),
                },
                {},
            )

        return _idempotent_response(request, payload=serializer.validated_data, operation=operation)
