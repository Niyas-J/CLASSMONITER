"""HTTP client wrapper communicating with the FastAPI backend."""

import os
from typing import Any
import requests


def get_backend_url() -> str:
    """Resolve FastAPI backend base URL."""
    return os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")


class BackendAPIError(RuntimeError):
    """Raised when the FastAPI backend is unreachable or returns an error."""


def api_get(path: str, params: dict[str, Any] | None = None) -> dict[str, Any] | list[Any]:
    """Perform a GET request returning JSON."""
    url = f"{get_backend_url()}{path}"
    try:
        resp = requests.get(url, params=params, timeout=8)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        raise BackendAPIError(f"GET {path} failed: {exc}") from exc


def api_get_bytes(path: str, params: dict[str, Any] | None = None) -> bytes:
    """Perform a GET request returning raw bytes (e.g., PDF or CSV report)."""
    url = f"{get_backend_url()}{path}"
    try:
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        return resp.content
    except requests.RequestException as exc:
        raise BackendAPIError(f"GET {path} failed: {exc}") from exc


def api_post(path: str, payload: dict[str, Any] | None = None, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Perform a POST request against the backend API."""
    url = f"{get_backend_url()}{path}"
    try:
        resp = requests.post(url, json=payload, params=params, timeout=10)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        raise BackendAPIError(f"POST {path} failed: {exc}") from exc


def api_put(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Perform a PUT request against the backend API."""
    url = f"{get_backend_url()}{path}"
    try:
        resp = requests.put(url, json=payload, timeout=10)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        raise BackendAPIError(f"PUT {path} failed: {exc}") from exc


def api_delete(path: str) -> dict[str, Any]:
    """Perform a DELETE request against the backend API."""
    url = f"{get_backend_url()}{path}"
    try:
        resp = requests.delete(url, timeout=10)
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        raise BackendAPIError(f"DELETE {path} failed: {exc}") from exc
