import csv
import io
import json
from datetime import UTC, datetime
from unittest import mock

import pytest
from django.core.cache import cache
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from wind_for_life.apps.anemometers.filters import ReadingFilterSet
from wind_for_life.apps.anemometers.models import Reading
from wind_for_life.apps.anemometers.tests.factories import (
    AnemometerFactory,
    ReadingFactory,
)
from wind_for_life.apps.users.models import User


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


@pytest.fixture
def user(db):
    return User.objects.create_user(username="testuser", password="testpass")  # noqa: S106


@pytest.fixture
def auth_client(api_client, user):
    api_client.force_authenticate(user)
    return api_client


@pytest.fixture
def export_timestamp():
    return datetime(2026, 4, 13, 12, 0, tzinfo=UTC)


def _get_response_body(response) -> str:
    if getattr(response, "streaming", False):
        return b"".join(response.streaming_content).decode("utf-8")
    return response.content.decode("utf-8")


# ----------------------------
# 🔍 ANEMOMETER VIEWSET TESTS
# ----------------------------


def test_anemometer_detail(auth_client):
    anemometer_with_readings = AnemometerFactory(readings=5)
    url = reverse(
        "api:anemometers-detail",
        kwargs={"pk": anemometer_with_readings.pk},
    )
    response = auth_client.get(url)

    assert response.status_code == status.HTTP_200_OK
    assert response.data["id"] == str(anemometer_with_readings.pk)


def test_recent_readings_view(auth_client):
    num_anemometers = 5
    multiple_anemometers = AnemometerFactory.create_batch(num_anemometers)
    url = reverse("api:anemometers-recent-readings")
    response = auth_client.get(url)

    assert response.status_code == status.HTTP_200_OK
    assert len(response.data["results"]) == len(multiple_anemometers)
    first_result = response.data["results"][0]
    assert "recent_readings" in first_result
    assert "average_daily_speed" in first_result
    assert "average_weekly_speed" in first_result


def test_anemometer_detail_not_found(auth_client):
    url = reverse(
        "api:anemometers-detail",
        kwargs={"pk": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"},
    )
    response = auth_client.get(url)

    assert response.status_code == status.HTTP_404_NOT_FOUND


# ------------------------
# 📈 READING VIEWSET TESTS
# ------------------------


def test_reading_list(auth_client):
    number_of_readings = 5
    ReadingFactory.create_batch(number_of_readings)
    url = reverse("api:readings-list")
    response = auth_client.get(url)

    assert response.status_code == status.HTTP_200_OK
    assert len(response.data["results"]) >= number_of_readings


def test_create_reading(auth_client):
    anemometer = AnemometerFactory()
    url = reverse("api:readings-list")
    payload = {
        "speed": 14.2,
        "recorded_at": "2025-06-21T10:00:00Z",
        "anemometer": str(anemometer.pk),
        "tags": ["gusty", "chilly"],
    }
    response = auth_client.post(url, data=payload, format="json")

    assert response.status_code == status.HTTP_201_CREATED
    assert Reading.objects.filter(anemometer=anemometer.pk).exists()


def test_patch_reading(auth_client):
    reading = ReadingFactory(speed=5.0)
    new_speed = 8.9
    url = reverse("api:readings-detail", kwargs={"pk": reading.pk})
    response = auth_client.patch(url, {"speed": new_speed}, format="json")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["speed"] == new_speed


# -------------------------------------
# 📌 NESTED ANEMOMETER READING VIEWSET
# -------------------------------------


def test_nested_reading_list(auth_client):
    number_of_readings = 5
    anemometer_with_readings = AnemometerFactory(readings=number_of_readings)
    url = reverse(
        "api:anemometers-readings-list",
        kwargs={"anemometer_pk": anemometer_with_readings.pk},
    )
    response = auth_client.get(url)

    assert response.status_code == status.HTTP_200_OK
    assert len(response.data["results"]) == number_of_readings


def test_nested_reading_detail(auth_client):
    anemometer_with_readings = AnemometerFactory(readings=5)
    reading = anemometer_with_readings.readings.first()
    url = reverse(
        "api:anemometers-readings-detail",
        kwargs={
            "anemometer_pk": anemometer_with_readings.pk,
            "pk": reading.pk,
        },
    )
    response = auth_client.get(url)

    assert response.status_code == status.HTTP_200_OK
    assert response.data["id"] == str(reading.pk)


def test_nested_reading_not_found(auth_client):
    anemometer_with_readings = AnemometerFactory(readings=5)
    url = reverse(
        "api:anemometers-readings-detail",
        kwargs={
            "anemometer_pk": anemometer_with_readings.pk,
            "pk": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        },
    )
    response = auth_client.get(url)

    assert response.status_code == status.HTTP_404_NOT_FOUND


# PERMISSIONS


@pytest.mark.django_db(transaction=True)
def test_unauthenticated_user_cannot_access_anemometers(api_client):
    url = reverse("api:anemometers-list")
    response = api_client.get(url)
    assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db(transaction=True)
def test_unauthenticated_user_cannot_create_reading(api_client):
    anemometer = AnemometerFactory()
    url = reverse("api:readings-list")
    payload = {
        "speed": 12.0,
        "recorded_at": "2025-06-21T10:00:00Z",
        "anemometer": str(anemometer.pk),
        "tags": ["gusty"],
    }
    response = api_client.post(url, payload, format="json")
    assert response.status_code == status.HTTP_403_FORBIDDEN


# INVALID INPUT


def test_create_reading_with_missing_fields(auth_client):
    url = reverse("api:readings-list")
    payload = {"speed": 10.5}  # missing anemometer and recorded_at
    response = auth_client.post(url, payload, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "anemometer" in response.data


def test_create_reading_with_invalid_speed(auth_client):
    anemometer = AnemometerFactory()
    url = reverse("api:readings-list")
    payload = {
        "speed": "invalid",  # not a float
        "recorded_at": "2025-06-21T10:00:00Z",
        "anemometer": str(anemometer.pk),
    }
    response = auth_client.post(url, payload, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "speed" in response.data


# POST, PUT, PATCH validations


def test_update_anemometer_name(auth_client):
    anemometer = AnemometerFactory(name="Old Name")
    url = reverse("api:anemometers-detail", kwargs={"pk": anemometer.pk})
    response = auth_client.patch(url, {"name": "Updated Name"}, format="json")

    assert response.status_code == status.HTTP_200_OK
    assert response.data["name"] == "Updated Name"


def test_create_reading_with_tags(auth_client):
    anemometer = AnemometerFactory()
    url = reverse("api:readings-list")
    payload = {
        "speed": 9.8,
        "recorded_at": "2025-06-21T08:00:00Z",
        "anemometer": str(anemometer.pk),
        "tags": ["gusty", "steady"],
    }
    response = auth_client.post(url, payload, format="json")

    assert response.status_code == status.HTTP_201_CREATED
    assert set(response.data["tags"]) == {"gusty", "steady"}


# INVALID ID


def test_reading_creation_fails_for_invalid_anemometer(auth_client):
    url = reverse("api:readings-list")
    payload = {
        "speed": 15.0,
        "recorded_at": "2025-06-21T12:00:00Z",
        "anemometer": "invalid-uuid",
    }
    response = auth_client.post(url, payload, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "anemometer" in response.data


# TAGS


@pytest.fixture
def anemometer():
    return AnemometerFactory.create()


@pytest.fixture
def readings(anemometer):
    reading_gusty = ReadingFactory.create(anemometer=anemometer, tags=["gusty"])
    reading_gusty_drafty = ReadingFactory.create(
        anemometer=anemometer,
        tags=["gusty", "drafty"],
    )
    reading_drafty_stormy = ReadingFactory.create(
        anemometer=anemometer,
        tags=["drafty", "stormy"],
    )
    reading_calm = ReadingFactory.create(anemometer=anemometer, tags=["calm"])
    return {
        "gusty": reading_gusty,
        "gusty_drafty": reading_gusty_drafty,
        "drafty_stormy": reading_drafty_stormy,
        "calm": reading_calm,
    }


@pytest.mark.django_db
def test_filter_tags_any(readings):
    qs = Reading.objects.all()
    filterset = ReadingFilterSet(data={"tags_any": "gusty,drafty"}, queryset=qs)
    filtered_qs = filterset.qs

    assert readings["gusty"] in filtered_qs
    assert readings["gusty_drafty"] in filtered_qs
    assert readings["drafty_stormy"] in filtered_qs
    assert readings["calm"] not in filtered_qs


@pytest.mark.django_db
def test_filter_tags_exact_single_tag(readings):
    qs = Reading.objects.all()
    filterset = ReadingFilterSet(data={"tags_exact": "gusty"}, queryset=qs)
    filtered_qs = filterset.qs

    assert readings["gusty"] in filtered_qs
    assert readings["gusty_drafty"] not in filtered_qs
    assert readings["drafty_stormy"] not in filtered_qs
    assert readings["calm"] not in filtered_qs


@pytest.mark.django_db
def test_filter_tags_exact_multiple_tags(readings):
    qs = Reading.objects.all()
    filterset = ReadingFilterSet(
        data={"tags_exact": "gusty,drafty"},
        queryset=qs,
    )
    filtered_qs = filterset.qs

    assert readings["gusty_drafty"] in filtered_qs
    assert readings["gusty"] not in filtered_qs
    assert readings["drafty_stormy"] not in filtered_qs
    assert readings["calm"] not in filtered_qs


@pytest.mark.django_db
def test_filter_recorded_at_after(anemometer):
    older_reading = ReadingFactory.create(
        anemometer=anemometer,
        recorded_at=datetime(2025, 1, 1, 8, 0, tzinfo=UTC),
    )
    newer_reading = ReadingFactory.create(
        anemometer=anemometer,
        recorded_at=datetime(2025, 1, 3, 8, 0, tzinfo=UTC),
    )
    qs = Reading.objects.all()
    filterset = ReadingFilterSet(
        data={"recorded_at_after": "2025-01-02T00:00:00Z"},
        queryset=qs,
    )
    filtered_qs = filterset.qs

    assert newer_reading in filtered_qs
    assert older_reading not in filtered_qs


@pytest.mark.django_db
def test_filter_recorded_at_before(anemometer):
    older_reading = ReadingFactory.create(
        anemometer=anemometer,
        recorded_at=datetime(2025, 1, 1, 8, 0, tzinfo=UTC),
    )
    newer_reading = ReadingFactory.create(
        anemometer=anemometer,
        recorded_at=datetime(2025, 1, 3, 8, 0, tzinfo=UTC),
    )
    qs = Reading.objects.all()
    filterset = ReadingFilterSet(
        data={"recorded_at_before": "2025-01-02T00:00:00Z"},
        queryset=qs,
    )
    filtered_qs = filterset.qs

    assert older_reading in filtered_qs
    assert newer_reading not in filtered_qs


def test_readings_export_json(auth_client, export_timestamp):
    anemometer = AnemometerFactory(
        name="Coastal Station",
        longitude="2.352222",
        latitude="48.856613",
    )
    matching_reading = ReadingFactory.create(
        anemometer=anemometer,
        speed=14.2,
        recorded_at=datetime(2025, 6, 21, 10, 0, tzinfo=UTC),
        tags=["steady", "gusty"],
    )
    ReadingFactory.create(
        anemometer=anemometer,
        speed=8.1,
        recorded_at=datetime(2024, 6, 21, 10, 0, tzinfo=UTC),
        tags=["calm"],
    )

    url = reverse("api:readings-export")
    with mock.patch(
        "wind_for_life.apps.anemometers.api.views.now",
        return_value=export_timestamp,
    ):
        response = auth_client.get(
            url,
            {
                "file_format": "json",
                "tags_any": "gusty",
                "recorded_at_after": "2025-01-01T00:00:00Z",
            },
        )

    assert response.status_code == status.HTTP_200_OK
    assert response.streaming is True
    assert response["Content-Type"].startswith("application/json")
    assert (
        response["Content-Disposition"]
        == 'attachment; filename="readings-2026-04-13T120000Z.json"'
    )

    payload = json.loads(_get_response_body(response))

    assert payload["resource"] == "readings"
    assert payload["exported_at"] == "2026-04-13T12:00:00Z"
    assert payload["filters"] == {
        "tags_any": "gusty",
        "recorded_at_after": "2025-01-01T00:00:00Z",
    }
    assert payload["results"] == [
        {
            "id": str(matching_reading.id),
            "speed": 14.2,
            "recorded_at": "2025-06-21T10:00:00Z",
            "tags": ["gusty", "steady"],
            "anemometer": {
                "id": str(anemometer.id),
                "name": "Coastal Station",
                "longitude": "2.352222",
                "latitude": "48.856613",
            },
        },
    ]


def test_readings_export_csv(auth_client, export_timestamp):
    anemometer = AnemometerFactory(
        name="Harbor Station",
        longitude="1.010101",
        latitude="45.454545",
    )
    first_reading = ReadingFactory.create(
        anemometer=anemometer,
        speed=11.5,
        recorded_at=datetime(2025, 1, 5, 9, 0, tzinfo=UTC),
        tags=["drafty", "gusty"],
    )
    second_reading = ReadingFactory.create(
        anemometer=anemometer,
        speed=7.4,
        recorded_at=datetime(2025, 1, 4, 9, 0, tzinfo=UTC),
        tags=["steady"],
    )

    url = reverse("api:readings-export")
    with mock.patch(
        "wind_for_life.apps.anemometers.api.views.now",
        return_value=export_timestamp,
    ):
        response = auth_client.get(
            url,
            {
                "file_format": "csv",
                "recorded_at_before": "2025-12-31T23:59:59Z",
            },
        )

    assert response.status_code == status.HTTP_200_OK
    assert response.streaming is True
    assert response["Content-Type"].startswith("text/csv")
    assert (
        response["Content-Disposition"]
        == 'attachment; filename="readings-2026-04-13T120000Z.csv"'
    )

    rows = list(csv.DictReader(io.StringIO(_get_response_body(response))))

    assert rows == [
        {
            "id": str(first_reading.id),
            "speed": "11.5",
            "recorded_at": "2025-01-05T09:00:00Z",
            "tags": "drafty|gusty",
            "anemometer_id": str(anemometer.id),
            "anemometer_name": "Harbor Station",
            "anemometer_longitude": "1.010101",
            "anemometer_latitude": "45.454545",
        },
        {
            "id": str(second_reading.id),
            "speed": "7.4",
            "recorded_at": "2025-01-04T09:00:00Z",
            "tags": "steady",
            "anemometer_id": str(anemometer.id),
            "anemometer_name": "Harbor Station",
            "anemometer_longitude": "1.010101",
            "anemometer_latitude": "45.454545",
        },
    ]


def test_readings_export_csv_sanitizes_formula_injection(auth_client, export_timestamp):
    anemometer = AnemometerFactory(
        name="=CMD()",
        longitude="-1.010101",
        latitude="45.454545",
    )
    reading = ReadingFactory.create(
        anemometer=anemometer,
        speed=11.5,
        recorded_at=datetime(2025, 1, 5, 9, 0, tzinfo=UTC),
        tags=["=HYPERLINK(\"https://example.com\")"],
    )

    url = reverse("api:readings-export")
    with mock.patch(
        "wind_for_life.apps.anemometers.api.views.now",
        return_value=export_timestamp,
    ):
        response = auth_client.get(url, {"file_format": "csv"})

    assert response.status_code == status.HTTP_200_OK

    rows = list(csv.DictReader(io.StringIO(_get_response_body(response))))

    assert rows == [
        {
            "id": str(reading.id),
            "speed": "11.5",
            "recorded_at": "2025-01-05T09:00:00Z",
            "tags": '\'=HYPERLINK("https://example.com")',
            "anemometer_id": str(anemometer.id),
            "anemometer_name": "'=CMD()",
            "anemometer_longitude": "-1.010101",
            "anemometer_latitude": "45.454545",
        },
    ]


def test_readings_export_json_with_tags_exact(auth_client, export_timestamp):
    anemometer = AnemometerFactory(name="Exact Match Station")
    exact_match = ReadingFactory.create(
        anemometer=anemometer,
        speed=10.5,
        recorded_at=datetime(2025, 1, 5, 9, 0, tzinfo=UTC),
        tags=["gusty", "drafty"],
    )
    ReadingFactory.create(
        anemometer=anemometer,
        speed=7.1,
        recorded_at=datetime(2025, 1, 4, 9, 0, tzinfo=UTC),
        tags=["gusty"],
    )
    ReadingFactory.create(
        anemometer=anemometer,
        speed=8.3,
        recorded_at=datetime(2025, 1, 3, 9, 0, tzinfo=UTC),
        tags=["gusty", "drafty", "stormy"],
    )

    url = reverse("api:readings-export")
    with mock.patch(
        "wind_for_life.apps.anemometers.api.views.now",
        return_value=export_timestamp,
    ):
        response = auth_client.get(
            url,
            {
                "file_format": "json",
                "tags_exact": "gusty,drafty",
            },
        )

    assert response.status_code == status.HTTP_200_OK
    assert response.streaming is True

    payload = json.loads(_get_response_body(response))

    assert payload["filters"] == {
        "tags_exact": "gusty,drafty",
    }
    assert payload["results"] == [
        {
            "id": str(exact_match.id),
            "speed": 10.5,
            "recorded_at": "2025-01-05T09:00:00Z",
            "tags": ["drafty", "gusty"],
            "anemometer": {
                "id": str(anemometer.id),
                "name": "Exact Match Station",
                "longitude": str(anemometer.longitude),
                "latitude": str(anemometer.latitude),
            },
        },
    ]


def test_readings_export_csv_with_tags_exact(auth_client, export_timestamp):
    anemometer = AnemometerFactory(name="Exact Match Station")
    exact_match = ReadingFactory.create(
        anemometer=anemometer,
        speed=10.5,
        recorded_at=datetime(2025, 1, 5, 9, 0, tzinfo=UTC),
        tags=["gusty", "drafty"],
    )
    ReadingFactory.create(
        anemometer=anemometer,
        speed=7.1,
        recorded_at=datetime(2025, 1, 4, 9, 0, tzinfo=UTC),
        tags=["gusty"],
    )

    url = reverse("api:readings-export")
    with mock.patch(
        "wind_for_life.apps.anemometers.api.views.now",
        return_value=export_timestamp,
    ):
        response = auth_client.get(
            url,
            {
                "file_format": "csv",
                "tags_exact": "gusty,drafty",
            },
        )

    assert response.status_code == status.HTTP_200_OK
    assert response.streaming is True

    rows = list(csv.DictReader(io.StringIO(_get_response_body(response))))

    assert rows == [
        {
            "id": str(exact_match.id),
            "speed": "10.5",
            "recorded_at": "2025-01-05T09:00:00Z",
            "tags": "drafty|gusty",
            "anemometer_id": str(anemometer.id),
            "anemometer_name": "Exact Match Station",
            "anemometer_longitude": str(anemometer.longitude),
            "anemometer_latitude": str(anemometer.latitude),
        },
    ]


def test_anemometers_export_json(auth_client, export_timestamp):
    first_anemometer = AnemometerFactory(
        name="Alpha",
        longitude="2.000000",
        latitude="48.000000",
    )
    second_anemometer = AnemometerFactory(
        name="Bravo",
        longitude="3.000000",
        latitude="49.000000",
    )

    url = reverse("api:anemometers-export")
    with mock.patch(
        "wind_for_life.apps.anemometers.api.views.now",
        return_value=export_timestamp,
    ):
        response = auth_client.get(url, {"file_format": "json"})

    assert response.status_code == status.HTTP_200_OK
    assert response.streaming is True
    assert response["Content-Type"].startswith("application/json")
    assert (
        response["Content-Disposition"]
        == 'attachment; filename="anemometers-2026-04-13T120000Z.json"'
    )

    payload = json.loads(_get_response_body(response))

    assert payload == {
        "resource": "anemometers",
        "exported_at": "2026-04-13T12:00:00Z",
        "filters": {},
        "results": [
            {
                "id": str(first_anemometer.id),
                "name": "Alpha",
                "longitude": "2.000000",
                "latitude": "48.000000",
            },
            {
                "id": str(second_anemometer.id),
                "name": "Bravo",
                "longitude": "3.000000",
                "latitude": "49.000000",
            },
        ],
    }


def test_anemometers_export_csv(auth_client, export_timestamp):
    first_anemometer = AnemometerFactory(
        name="Alpha",
        longitude="2.000000",
        latitude="48.000000",
    )
    second_anemometer = AnemometerFactory(
        name="Bravo",
        longitude="3.000000",
        latitude="49.000000",
    )

    url = reverse("api:anemometers-export")
    with mock.patch(
        "wind_for_life.apps.anemometers.api.views.now",
        return_value=export_timestamp,
    ):
        response = auth_client.get(url, {"file_format": "csv"})

    assert response.status_code == status.HTTP_200_OK
    assert response.streaming is True
    assert response["Content-Type"].startswith("text/csv")
    assert (
        response["Content-Disposition"]
        == 'attachment; filename="anemometers-2026-04-13T120000Z.csv"'
    )

    rows = list(csv.DictReader(io.StringIO(_get_response_body(response))))

    assert rows == [
        {
            "id": str(first_anemometer.id),
            "name": "Alpha",
            "longitude": "2.000000",
            "latitude": "48.000000",
        },
        {
            "id": str(second_anemometer.id),
            "name": "Bravo",
            "longitude": "3.000000",
            "latitude": "49.000000",
        },
    ]


def test_anemometers_export_csv_sanitizes_formula_injection(
    auth_client,
    export_timestamp,
):
    anemometer = AnemometerFactory(
        name="@SUM(1,1)",
        longitude="-3.000000",
        latitude="49.000000",
    )

    url = reverse("api:anemometers-export")
    with mock.patch(
        "wind_for_life.apps.anemometers.api.views.now",
        return_value=export_timestamp,
    ):
        response = auth_client.get(url, {"file_format": "csv"})

    assert response.status_code == status.HTTP_200_OK

    rows = list(csv.DictReader(io.StringIO(_get_response_body(response))))

    assert rows == [
        {
            "id": str(anemometer.id),
            "name": "'@SUM(1,1)",
            "longitude": "-3.000000",
            "latitude": "49.000000",
        },
    ]


def test_export_requires_file_format(auth_client):
    url = reverse("api:readings-export")
    response = auth_client.get(url)

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data == {
        "file_format": [
            "This query parameter is required. Supported values: json, csv.",
        ],
    }


def test_export_rejects_unsupported_file_format(auth_client):
    url = reverse("api:readings-export")
    response = auth_client.get(url, {"file_format": "xml"})

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert response.data == {
        "file_format": [
            "Unsupported export format. Supported values: json, csv.",
        ],
    }


def test_export_is_throttled_across_both_endpoints(
    auth_client,
    export_timestamp,
):
    readings_url = reverse("api:readings-export")
    anemometers_url = reverse("api:anemometers-export")

    with mock.patch(
        "wind_for_life.apps.anemometers.api.views.now",
        return_value=export_timestamp,
    ):
        first_response = auth_client.get(readings_url, {"file_format": "json"})
        throttled_response = auth_client.get(
            anemometers_url,
            {"file_format": "json"},
        )

    assert first_response.status_code == status.HTTP_200_OK
    assert throttled_response.status_code == status.HTTP_429_TOO_MANY_REQUESTS


@pytest.mark.django_db(transaction=True)
def test_unauthenticated_user_cannot_export_readings(api_client):
    url = reverse("api:readings-export")
    response = api_client.get(url, {"file_format": "json"})

    assert response.status_code == status.HTTP_403_FORBIDDEN
