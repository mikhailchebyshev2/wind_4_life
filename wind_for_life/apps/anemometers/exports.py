import csv
import json
from collections.abc import Iterable, Iterator, Mapping
from datetime import UTC, datetime
from typing import Any

from django.http import HttpResponseBase, StreamingHttpResponse
from rest_framework.exceptions import ValidationError

EXPORT_FORMAT_JSON = "json"
EXPORT_FORMAT_CSV = "csv"
SUPPORTED_EXPORT_FORMATS = (EXPORT_FORMAT_JSON, EXPORT_FORMAT_CSV)
READING_EXPORT_FILTERS = (
    "tags_any",
    "tags_exact",
    "recorded_at_after",
    "recorded_at_before",
)
ANEMOMETER_CSV_FIELDNAMES = ("id", "name", "longitude", "latitude")
READING_CSV_FIELDNAMES = (
    "id",
    "speed",
    "recorded_at",
    "tags",
    "anemometer_id",
    "anemometer_name",
    "anemometer_longitude",
    "anemometer_latitude",
)
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@")
EXPORT_BATCH_SIZE = 1000


def get_export_format(value: str | None) -> str:
    if value is None:
        msg = "This query parameter is required. Supported values: json, csv."
        raise ValidationError({"file_format": [msg]})

    if value not in SUPPORTED_EXPORT_FORMATS:
        msg = "Unsupported export format. Supported values: json, csv."
        raise ValidationError({"file_format": [msg]})

    return value


def get_export_filters(
    query_params: Mapping[str, Any],
    *,
    allowed_filters: tuple[str, ...],
) -> dict[str, str]:
    return {
        filter_name: query_params[filter_name]
        for filter_name in allowed_filters
        if query_params.get(filter_name)
    }


def build_export_filename(
    resource_name: str,
    export_format: str,
    exported_at: datetime,
) -> str:
    timestamp = exported_at.astimezone(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    return f"{resource_name}-{timestamp}.{export_format}"


def build_anemometer_export_response(
    queryset,
    *,
    export_format: str,
    exported_at: datetime,
) -> HttpResponseBase:
    filename = build_export_filename("anemometers", export_format, exported_at)

    if export_format == EXPORT_FORMAT_JSON:
        return _build_streaming_json_response(
            resource_name="anemometers",
            applied_filters={},
            row_iterable=_iter_anemometer_export_rows(queryset),
            filename=filename,
            exported_at=exported_at,
        )

    return _build_streaming_csv_response(
        fieldnames=ANEMOMETER_CSV_FIELDNAMES,
        row_iterable=_iter_anemometer_csv_rows(queryset),
        filename=filename,
    )


def build_reading_export_response(
    queryset,
    *,
    export_format: str,
    exported_at: datetime,
    applied_filters: dict[str, str],
) -> HttpResponseBase:
    filename = build_export_filename("readings", export_format, exported_at)

    if export_format == EXPORT_FORMAT_JSON:
        return _build_streaming_json_response(
            resource_name="readings",
            applied_filters=applied_filters,
            row_iterable=_iter_reading_export_rows(queryset),
            filename=filename,
            exported_at=exported_at,
        )

    return _build_streaming_csv_response(
        fieldnames=READING_CSV_FIELDNAMES,
        row_iterable=_iter_reading_csv_rows(queryset),
        filename=filename,
    )


def _build_streaming_csv_response(
    *,
    fieldnames: tuple[str, ...],
    row_iterable: Iterable[tuple[Any, ...]],
    filename: str,
) -> StreamingHttpResponse:
    writer = csv.writer(
        _CSVBuffer(),
        lineterminator="\n",
    )

    def csv_chunks() -> Iterator[str]:
        yield writer.writerow(fieldnames)
        for row in row_iterable:
            yield writer.writerow(row)

    response = StreamingHttpResponse(
        csv_chunks(),
        content_type="text/csv; charset=utf-8",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _build_streaming_json_response(
    *,
    resource_name: str,
    applied_filters: dict[str, str],
    row_iterable: Iterable[dict[str, Any]],
    filename: str,
    exported_at: datetime,
) -> StreamingHttpResponse:
    encoder = json.JSONEncoder(
        ensure_ascii=False,
        separators=(",", ":"),
    )

    def json_chunks() -> Iterator[str]:
        yield '{"resource":'
        yield encoder.encode(resource_name)
        yield ',"exported_at":'
        yield encoder.encode(_serialize_exported_at(exported_at))
        yield ',"filters":'
        yield encoder.encode(applied_filters)
        yield ',"results":['

        first_row = True
        for row in row_iterable:
            if not first_row:
                yield ","
            first_row = False
            yield encoder.encode(row)

        yield "]}"

    response = StreamingHttpResponse(
        json_chunks(),
        content_type="application/json; charset=utf-8",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _iter_anemometer_export_rows(queryset) -> Iterator[dict[str, str]]:
    for anemometer in queryset.iterator(chunk_size=EXPORT_BATCH_SIZE):
        yield _serialize_anemometer_export_row(anemometer)


def _iter_reading_export_rows(queryset) -> Iterator[dict[str, Any]]:
    for reading in queryset.iterator(chunk_size=EXPORT_BATCH_SIZE):
        yield _serialize_reading_export_row(reading)


def _iter_anemometer_csv_rows(
    queryset,
) -> Iterator[tuple[str, str, str, str]]:
    for anemometer in _iter_anemometer_export_rows(queryset):
        yield (
            anemometer["id"],
            _sanitize_csv_text_cell(anemometer["name"]),
            anemometer["longitude"],
            anemometer["latitude"],
        )


def _iter_reading_csv_rows(
    queryset,
) -> Iterator[tuple[str, float, str, str, str, str, str, str]]:
    for reading in _iter_reading_export_rows(queryset):
        anemometer = reading["anemometer"]
        yield (
            reading["id"],
            reading["speed"],
            reading["recorded_at"],
            _sanitize_csv_text_cell("|".join(reading["tags"])),
            anemometer["id"],
            _sanitize_csv_text_cell(anemometer["name"]),
            anemometer["longitude"],
            anemometer["latitude"],
        )


def _serialize_anemometer_export_row(anemometer) -> dict[str, str]:
    return {
        "id": str(anemometer.id),
        "name": anemometer.name,
        "longitude": str(anemometer.longitude),
        "latitude": str(anemometer.latitude),
    }


def _serialize_reading_export_row(reading) -> dict[str, Any]:
    return {
        "id": str(reading.id),
        "speed": reading.speed,
        "recorded_at": _serialize_exported_at(reading.recorded_at),
        "tags": sorted(tag.name for tag in reading.tags.all()),
        "anemometer": _serialize_anemometer_export_row(reading.anemometer),
    }


class _CSVBuffer:
    def write(self, value: str) -> str:
        return value


def _serialize_exported_at(exported_at: datetime) -> str:
    return exported_at.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _sanitize_csv_text_cell(value: str) -> str:
    if value.startswith(CSV_FORMULA_PREFIXES):
        return f"'{value}"
    return value
