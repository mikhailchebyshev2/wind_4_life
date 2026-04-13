import json
from http import HTTPStatus

import pytest
from django.urls import reverse


def test_api_docs_accessible_by_admin(admin_client):
    url = reverse("api-docs")
    response = admin_client.get(url)
    assert response.status_code == HTTPStatus.OK


@pytest.mark.django_db
def test_api_docs_not_accessible_by_anonymous_users(client):
    url = reverse("api-docs")
    response = client.get(url)
    assert response.status_code == HTTPStatus.FORBIDDEN


def test_api_schema_generated_successfully(admin_client):
    url = reverse("api-schema")
    response = admin_client.get(url)
    assert response.status_code == HTTPStatus.OK


def test_anemometer_export_schema_documented(admin_client):
    url = reverse("api-schema")
    response = admin_client.get(url, HTTP_ACCEPT="application/json")

    assert response.status_code == HTTPStatus.OK

    schema = json.loads(response.content)
    export_operation = schema["paths"]["/api/anemometers/export/"]["get"]
    parameters = {item["name"]: item for item in export_operation["parameters"]}
    response_content = export_operation["responses"]["200"]["content"]

    assert "file_format" in parameters
    assert parameters["file_format"]["required"] is True
    assert set(parameters["file_format"]["schema"]["enum"]) == {"json", "csv"}
    assert "application/json" in response_content
    assert "text/csv" in response_content


def test_readings_export_schema_documented(admin_client):
    url = reverse("api-schema")
    response = admin_client.get(url, HTTP_ACCEPT="application/json")

    assert response.status_code == HTTPStatus.OK

    schema = json.loads(response.content)
    export_operation = schema["paths"]["/api/readings/export/"]["get"]
    parameters = {item["name"]: item for item in export_operation["parameters"]}
    response_content = export_operation["responses"]["200"]["content"]

    assert "file_format" in parameters
    assert parameters["file_format"]["required"] is True
    assert set(parameters["file_format"]["schema"]["enum"]) == {"json", "csv"}
    assert "tags_any" in parameters
    assert "tags_exact" in parameters
    assert "recorded_at_after" in parameters
    assert "recorded_at_before" in parameters
    assert "application/json" in response_content
    assert "text/csv" in response_content
