from datetime import timedelta

from django.db.models import Avg
from django.db.models.query import QuerySet
from django.db.models.query_utils import Q
from django.utils.timezone import now
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from django_filters import rest_framework as filters
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from wind_for_life.apps.anemometers.api.serializers import (
    AnemometerExportResponseSerializer,
    ExportQuerySerializer,
    RecentReadingsAnemometerSerializer,
    ReadingExportQuerySerializer,
    ReadingExportResponseSerializer,
)
from wind_for_life.apps.anemometers.exports import (
    READING_EXPORT_FILTERS,
    build_anemometer_export_response,
    build_reading_export_response,
    get_export_filters,
    get_export_format,
)
from wind_for_life.apps.anemometers.filters import ReadingFilterSet
from wind_for_life.apps.anemometers.models import Anemometer, Reading
from wind_for_life.apps.anemometers.serializers import (
    AnemometerDetailSerializer,
    AnemometerMinimalSerializer,
    ReadingDetailSerializer,
    ReadingMinimalSerializer,
    ReadReadingMinimalSerializer,
    WriteReadingMinimalSerializer,
)
from wind_for_life.apps.anemometers.throttles import ExportUserRateThrottle
from wind_for_life.apps.base.mixins import ReadWriteSerializerMixin


class AnemometerViewSet(viewsets.ModelViewSet):
    """Anemometers API"""

    serializer_class = AnemometerMinimalSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self) -> QuerySet:
        return Anemometer.objects.all()

    def retrieve(self, request, pk=None):
        """Detail anemometer shows readings values as well"""
        try:
            anemometer = Anemometer.objects.prefetch_related("readings").get(
                pk=pk,
            )
        except Anemometer.DoesNotExist as exc:
            raise NotFound from exc

        serializer = AnemometerDetailSerializer(anemometer)
        return Response(serializer.data)

    @extend_schema(
        summary="Export anemometers",
        description="Download anemometers as a JSON or CSV export file.",
        parameters=[ExportQuerySerializer],
        responses={
            (200, "application/json"): AnemometerExportResponseSerializer,
            (200, "text/csv"): OpenApiResponse(
                response=OpenApiTypes.BINARY,
                description="CSV export file.",
            ),
        },
    )
    @action(
        detail=False,
        methods=["GET"],
        url_path="export",
        throttle_classes=[ExportUserRateThrottle],
    )
    def export(self, request):
        export_format = get_export_format(request.query_params.get("file_format"))
        queryset = self.filter_queryset(
            self.get_queryset().order_by("name", "id"),
        )
        return build_anemometer_export_response(
            queryset,
            export_format=export_format,
            exported_at=now(),
        )

    @action(
        detail=False,
        methods=["GET"],
    )
    def recent_readings(self, request):
        """
        Anemometers with average daily & weekly speed as well as their 5 most
        recent readings.
        """
        _now = now()
        day_ago = _now - timedelta(days=1)
        week_ago = _now - timedelta(days=7)

        anemometers = Anemometer.objects.prefetch_related("readings").annotate(
            average_daily_speed=Avg(
                "readings__speed",
                filter=Q(readings__recorded_at__gte=day_ago),
            ),
            average_weekly_speed=Avg(
                "readings__speed",
                filter=Q(readings__recorded_at__gte=week_ago),
            ),
        )

        page = self.paginate_queryset(anemometers)
        if page is not None:
            serializer = RecentReadingsAnemometerSerializer(page, many=True)
            return self.get_paginated_response(serializer.data)

        serializer = RecentReadingsAnemometerSerializer(anemometers, many=True)
        return Response(serializer.data)


class ReadingViewSet(ReadWriteSerializerMixin, viewsets.ModelViewSet):
    """Readings API"""

    queryset = Reading.objects.all()
    read_serializer_class = ReadReadingMinimalSerializer
    write_serializer_class = WriteReadingMinimalSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [filters.DjangoFilterBackend]
    filterset_class = ReadingFilterSet

    def retrieve(self, request, pk=None):
        """Detailed reading shows anemometer value as well"""
        try:
            reading = Reading.objects.select_related("anemometer").get(
                pk=pk,
            )
        except Reading.DoesNotExist as exc:
            raise NotFound from exc

        serializer = ReadingDetailSerializer(reading)
        return Response(serializer.data)

    @extend_schema(
        summary="Export readings",
        description="Download readings as a JSON or CSV export file.",
        parameters=[ReadingExportQuerySerializer],
        responses={
            (200, "application/json"): ReadingExportResponseSerializer,
            (200, "text/csv"): OpenApiResponse(
                response=OpenApiTypes.BINARY,
                description="CSV export file.",
            ),
        },
    )
    @action(
        detail=False,
        methods=["GET"],
        url_path="export",
        throttle_classes=[ExportUserRateThrottle],
    )
    def export(self, request):
        export_format = get_export_format(request.query_params.get("file_format"))
        queryset = self.filter_queryset(
            self.get_queryset()
            .select_related("anemometer")
            .prefetch_related("tags")
            .order_by("-recorded_at", "id"),
        )
        return build_reading_export_response(
            queryset,
            export_format=export_format,
            exported_at=now(),
            applied_filters=get_export_filters(
                request.query_params,
                allowed_filters=READING_EXPORT_FILTERS,
            ),
        )


class AnemometerReadingViewSet(viewsets.ModelViewSet):
    """Readings nested into anemometers

    Allows to get anemometer specific readings operations.
    Optimized for getting anemometer data coupled with reading's.
    """

    serializer_class = ReadingMinimalSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self) -> QuerySet:
        return Reading.objects.select_related("anemometer").filter(
            anemometer=self.kwargs["anemometer_pk"],
        )

    def retrieve(self, request, anemometer_pk, pk=None):
        """Detailed reading shows anemometer value as well"""
        try:
            reading = Reading.objects.select_related("anemometer").get(
                pk=pk,
            )
        except Reading.DoesNotExist as exc:
            raise NotFound from exc

        serializer = ReadingDetailSerializer(reading)
        return Response(serializer.data)
