from rest_framework import serializers

from wind_for_life.apps.anemometers.exports import SUPPORTED_EXPORT_FORMATS
from wind_for_life.apps.anemometers.models import Anemometer
from wind_for_life.apps.anemometers.serializers import ReadingMinimalSerializer


# Endpoint Specific
class RecentReadingsAnemometerSerializer(serializers.ModelSerializer):
    average_daily_speed = serializers.FloatField()
    average_weekly_speed = serializers.FloatField()
    recent_readings = serializers.SerializerMethodField()

    class Meta:  # type: ignore  # noqa: PGH003
        model = Anemometer
        fields = [
            "id",
            "name",
            "longitude",
            "latitude",
            "average_daily_speed",
            "average_weekly_speed",
            "recent_readings",
        ]
        read_only_fields = ["id"]

    def get_recent_readings(self, anemometer):
        recent = anemometer.readings.order_by("-recorded_at")[:5]
        return ReadingMinimalSerializer(recent, many=True).data


class ExportQuerySerializer(serializers.Serializer):
    file_format = serializers.ChoiceField(
        choices=SUPPORTED_EXPORT_FORMATS,
        help_text="Export file format. Supported values: json, csv.",
    )


class ReadingExportQuerySerializer(ExportQuerySerializer):
    tags_any = serializers.CharField(
        required=False,
        help_text="Comma-separated tag list, any of these tags (OR).",
    )
    tags_exact = serializers.CharField(
        required=False,
        help_text="Comma-separated tag list, exactly these tags (AND).",
    )
    recorded_at_after = serializers.DateTimeField(
        required=False,
        help_text="Only include readings recorded at or after this timestamp.",
    )
    recorded_at_before = serializers.DateTimeField(
        required=False,
        help_text="Only include readings recorded at or before this timestamp.",
    )


class AnemometerExportItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    longitude = serializers.DecimalField(max_digits=9, decimal_places=6)
    latitude = serializers.DecimalField(max_digits=9, decimal_places=6)


class ReadingExportItemSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    speed = serializers.FloatField()
    recorded_at = serializers.DateTimeField()
    tags = serializers.ListField(child=serializers.CharField())
    anemometer = AnemometerExportItemSerializer()


class AnemometerExportResponseSerializer(serializers.Serializer):
    resource = serializers.CharField()
    exported_at = serializers.DateTimeField()
    filters = serializers.DictField(child=serializers.CharField())
    results = AnemometerExportItemSerializer(many=True)


class ReadingExportResponseSerializer(serializers.Serializer):
    resource = serializers.CharField()
    exported_at = serializers.DateTimeField()
    filters = serializers.DictField(child=serializers.CharField())
    results = ReadingExportItemSerializer(many=True)
