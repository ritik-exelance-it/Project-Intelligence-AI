"""Tests for project endpoints."""
import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_list_projects_without_auth():
    """Test that project list requires authentication."""
    response = client.get("/api/v1/projects")
    assert response.status_code == 401


def test_create_project_without_auth():
    """Test that project creation requires authentication."""
    response = client.post(
        "/api/v1/projects",
        json={
            "name": "Test Project",
            "slug": "test-project",
            "description": "A test project",
        }
    )
    assert response.status_code == 401


# Note: Tests with authentication will be added after Supabase setup
# These tests verify the authentication middleware is working
