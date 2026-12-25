"""Tests for fields that clients are not allowed to control."""
import pytest
from pydantic import ValidationError

from app.models.document import Document, DocumentCreate, DocumentUpdate
from app.models.project import Project, ProjectCreate, ProjectUpdate


@pytest.mark.parametrize(
    ("model", "payload"),
    [
        (ProjectCreate, {"name": "Project", "slug": "project", "status": "archived"}),
        (ProjectUpdate, {"status": "archived"}),
        (DocumentCreate, {"project_id": "project-id", "title": "Document", "status": "approved"}),
        (DocumentUpdate, {"status": "approved"}),
    ],
)
def test_request_models_reject_client_controlled_status(model, payload):
    with pytest.raises(ValidationError):
        model.model_validate(payload)


def test_document_create_rejects_invalid_project_id():
    with pytest.raises(ValidationError):
        DocumentCreate.model_validate(
            {"project_id": "project-id", "title": "Document"}
        )


def test_response_models_keep_server_managed_status():
    assert "status" in Project.model_fields
    assert "status" in Document.model_fields
