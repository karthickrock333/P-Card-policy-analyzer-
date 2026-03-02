"""
conftest.py — global pytest configuration for HD SKYE multi-agent tests.
Sets up environment variables and patches GCP service initialization
so tests can run without real credentials.
"""
import os
import sys
import pytest
from unittest.mock import MagicMock, patch

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ── Patch GCP clients at import time so config.py doesn't fail ───────────────
os.environ.setdefault("PROJECT_ID",         "test-project-local")
os.environ.setdefault("REGION",             "us-central1")
os.environ.setdefault("TENANT",             "hd-skye")
os.environ.setdefault("REDIS_HOST",         "localhost")
os.environ.setdefault("REDIS_PORT",         "6379")
os.environ.setdefault("MODEL_ARMOR_ENABLED","false")

# Patch vertexai.init globally so any module-level call won't fail
_vertexai_mock = MagicMock()
sys.modules.setdefault("vertexai", _vertexai_mock)
sys.modules.setdefault("vertexai.generative_models", MagicMock())
sys.modules.setdefault("vertexai.language_models",   MagicMock())

# Patch google.cloud modules if not installed
for mod in [
    "google.cloud.aiplatform",
    "google.cloud.firestore",
    "google.cloud.storage",
    "google.cloud.translate_v2",
    "google.cloud.discoveryengine_v1",
    "google.cloud.documentai",
    "google.cloud.logging",
    "google.cloud.bigquery",
    "google.oauth2.service_account",
]:
    if mod not in sys.modules:
        sys.modules[mod] = MagicMock()

# Patch redis to avoid needing a real Redis server in unit tests
import unittest.mock as _mock
_fake_redis = _mock.MagicMock()
_fake_redis.ping.return_value = True
_fake_redis.get.return_value = None
_fake_redis.set.return_value = True
_fake_redis.delete.return_value = 1
_fake_redis.lpush.return_value = 1
_fake_redis.lrange.return_value = []
_fake_redis.ltrim.return_value = True

with _mock.patch("redis.Redis", return_value=_fake_redis):
    pass  # lazy; actual patches happen per test module


@pytest.fixture(autouse=True)
def suppress_gcp_logging(caplog):
    """Suppress verbose GCP SDK warnings in test output."""
    import logging
    logging.getLogger("google").setLevel(logging.ERROR)
    logging.getLogger("urllib3").setLevel(logging.ERROR)
