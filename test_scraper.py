"""
Unit tests for Apify scraper integration.

Tests API client, workflow, JSON persistence, and error handling
using mocked HTTP responses without making live API calls.
"""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock

from apify_client import (
    ApifyClient,
    ActorConfig,
    ApifyClientError,
    ActorTimeout,
    ActorRunFailed,
)
import run_scraper


# ============================================================================
# Test Fixtures & Helpers
# ============================================================================

class MockResponse:
    """Mock HTTP response for requests library."""

    def __init__(self, json_data, status_code=200):
        self.json_data = json_data
        self.status_code = status_code

    def json(self):
        return self.json_data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise Exception(f"HTTP {self.status_code}")


def create_mock_run_response(run_id="test-run-123", status="SUCCEEDED"):
    """Create a mock Actor run status response."""
    return {
        "data": {
            "id": run_id,
            "status": status,
            "statusMessage": "Run completed",
            "defaultDatasetId": "test-dataset-456",
        }
    }


def create_mock_dataset_response(items=None):
    """Create a mock dataset items response."""
    if items is None:
        items = [
            {"id": "ad_1", "title": "Product Ad 1", "impressions": 1000},
            {"id": "ad_2", "title": "Product Ad 2", "impressions": 500},
        ]
    return {"data": items}


# ============================================================================
# ApifyClient Tests
# ============================================================================

class TestApifyClientInitialization(unittest.TestCase):
    """Test ApifyClient initialization and configuration."""

    def test_client_initialization(self):
        """Client should initialize with valid config."""
        config = ActorConfig(
            api_token="test-token",
            actor_id="test-actor",
        )
        client = ApifyClient(config)

        self.assertEqual(client.config.api_token, "test-token")
        self.assertEqual(client.config.actor_id, "test-actor")
        self.assertIsNotNone(client.session)

    def test_client_headers(self):
        """Client should set authorization header."""
        config = ActorConfig(
            api_token="test-token",
            actor_id="test-actor",
        )
        client = ApifyClient(config)

        self.assertEqual(
            client.session.headers["Authorization"],
            "Bearer test-token",
        )
        self.assertEqual(
            client.session.headers["Content-Type"],
            "application/json",
        )


class TestApifyClientMakeRequest(unittest.TestCase):
    """Test HTTP request handling."""

    def setUp(self):
        self.config = ActorConfig(
            api_token="test-token",
            actor_id="test-actor",
        )
        self.client = ApifyClient(self.config)

    @patch("apify_client.requests.Session.request")
    def test_make_request_success(self, mock_request):
        """Successfully make HTTP request."""
        mock_response = MockResponse({"data": "test"})
        mock_request.return_value = mock_response

        result = self.client._make_request("GET", "/test")

        self.assertEqual(result, {"data": "test"})
        mock_request.assert_called_once()

    @patch("apify_client.requests.Session.request")
    def test_make_request_http_error(self, mock_request):
        """HTTP error should raise ApifyClientError."""
        import requests
        mock_request.side_effect = requests.exceptions.ConnectionError("Connection failed")

        with self.assertRaises(ApifyClientError):
            self.client._make_request("GET", "/test")

    @patch("apify_client.requests.Session.request")
    def test_make_request_json_error(self, mock_request):
        """Invalid JSON response should raise ApifyClientError."""
        mock_response = Mock()
        mock_response.json.side_effect = json.JSONDecodeError("msg", "doc", 0)
        mock_request.return_value = mock_response

        with self.assertRaises(ApifyClientError):
            self.client._make_request("GET", "/test")


class TestApifyClientStartActorRun(unittest.TestCase):
    """Test Actor run initialization."""

    def setUp(self):
        self.config = ActorConfig(
            api_token="test-token",
            actor_id="test-actor",
        )
        self.client = ApifyClient(self.config)

    @patch.object(ApifyClient, "_make_request")
    def test_start_actor_run_success(self, mock_request):
        """Successfully start Actor run."""
        mock_request.return_value = create_mock_run_response("run-123")

        run_id = self.client.start_actor_run({"searchTerms": ["test"]})

        self.assertEqual(run_id, "run-123")
        mock_request.assert_called_once()

    @patch.object(ApifyClient, "_make_request")
    def test_start_actor_run_no_id(self, mock_request):
        """Should raise error if no run ID in response."""
        mock_request.return_value = {"data": {}}

        with self.assertRaises(ApifyClientError):
            self.client.start_actor_run({"searchTerms": ["test"]})

    @patch.object(ApifyClient, "_make_request")
    def test_start_actor_run_api_error(self, mock_request):
        """Should raise error on API failure."""
        mock_request.side_effect = ApifyClientError("API error")

        with self.assertRaises(ApifyClientError):
            self.client.start_actor_run({"searchTerms": ["test"]})


class TestApifyClientWaitForCompletion(unittest.TestCase):
    """Test Actor run completion polling."""

    def setUp(self):
        self.config = ActorConfig(
            api_token="test-token",
            actor_id="test-actor",
            poll_interval=0,  # No delay for tests
            max_wait_time=10,
        )
        self.client = ApifyClient(self.config)

    @patch.object(ApifyClient, "_make_request")
    def test_wait_for_completion_success(self, mock_request):
        """Successfully wait for completed run."""
        mock_request.return_value = create_mock_run_response(status="SUCCEEDED")

        result = self.client.wait_for_run_completion("run-123")

        self.assertEqual(result["status"], "SUCCEEDED")

    @patch.object(ApifyClient, "_make_request")
    def test_wait_for_completion_polling(self, mock_request):
        """Poll multiple times until completion."""
        mock_request.side_effect = [
            create_mock_run_response(status="RUNNING"),
            create_mock_run_response(status="RUNNING"),
            create_mock_run_response(status="SUCCEEDED"),
        ]

        result = self.client.wait_for_run_completion("run-123")

        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(mock_request.call_count, 3)

    @patch.object(ApifyClient, "_make_request")
    def test_wait_for_completion_failed(self, mock_request):
        """Should raise ActorRunFailed on failed run."""
        mock_request.return_value = create_mock_run_response(status="FAILED")

        with self.assertRaises(ActorRunFailed):
            self.client.wait_for_run_completion("run-123")

    @patch.object(ApifyClient, "_make_request")
    def test_wait_for_completion_aborted(self, mock_request):
        """Should raise ActorRunFailed on aborted run."""
        mock_request.return_value = create_mock_run_response(status="ABORTED")

        with self.assertRaises(ActorRunFailed):
            self.client.wait_for_run_completion("run-123")

    @patch.object(ApifyClient, "_make_request")
    def test_wait_for_completion_timeout(self, mock_request):
        """Should raise ActorTimeout after max wait time."""
        # Create a config with very short max_wait_time to avoid actual waiting
        config = ActorConfig(
            api_token="test-token",
            actor_id="test-actor",
            poll_interval=0,
            max_wait_time=1,  # 1 second only
        )
        client = ApifyClient(config)
        mock_request.return_value = create_mock_run_response(status="RUNNING")

        with self.assertRaises(ActorTimeout):
            client.wait_for_run_completion("run-123")


class TestApifyClientGetDatasetItems(unittest.TestCase):
    """Test dataset item retrieval."""

    def setUp(self):
        self.config = ActorConfig(
            api_token="test-token",
            actor_id="test-actor",
        )
        self.client = ApifyClient(self.config)

    @patch.object(ApifyClient, "_make_request")
    def test_get_dataset_items_single_page(self, mock_request):
        """Retrieve all items in single request."""
        items = [
            {"id": "1", "title": "Ad 1"},
            {"id": "2", "title": "Ad 2"},
        ]
        mock_request.return_value = create_mock_dataset_response(items)

        result = self.client.get_dataset_items("dataset-123")

        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["id"], "1")

    @patch.object(ApifyClient, "_make_request")
    def test_get_dataset_items_pagination(self, mock_request):
        """Handle paginated dataset retrieval."""
        items_page_1 = [{"id": str(i), "title": f"Ad {i}"} for i in range(1, 1001)]
        items_page_2 = [{"id": str(i), "title": f"Ad {i}"} for i in range(1001, 1101)]

        mock_request.side_effect = [
            create_mock_dataset_response(items_page_1),
            create_mock_dataset_response(items_page_2),
            create_mock_dataset_response([]),  # Empty page signals end
        ]

        result = self.client.get_dataset_items("dataset-123")

        self.assertEqual(len(result), 1100)
        self.assertEqual(mock_request.call_count, 3)

    @patch.object(ApifyClient, "_make_request")
    def test_get_dataset_items_empty(self, mock_request):
        """Handle empty dataset."""
        mock_request.return_value = create_mock_dataset_response([])

        result = self.client.get_dataset_items("dataset-123")

        self.assertEqual(len(result), 0)


class TestApifyClientRunActor(unittest.TestCase):
    """Test complete Actor workflow."""

    def setUp(self):
        self.config = ActorConfig(
            api_token="test-token",
            actor_id="test-actor",
        )
        self.client = ApifyClient(self.config)

    @patch.object(ApifyClient, "_make_request")
    def test_run_actor_success(self, mock_request):
        """Successfully run complete Actor workflow."""
        items = [
            {"id": "ad_1", "title": "Ad 1", "impressions": 1000},
            {"id": "ad_2", "title": "Ad 2", "impressions": 500},
        ]

        mock_request.side_effect = [
            create_mock_run_response("run-123"),  # start_actor_run
            create_mock_run_response(status="SUCCEEDED"),  # wait_for_run_completion
            create_mock_dataset_response(items),  # get_dataset_items
        ]

        result = self.client.run_actor({"searchTerms": ["test"]})

        self.assertEqual(result["run_id"], "run-123")
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(result["item_count"], 2)
        self.assertEqual(len(result["items"]), 2)

    @patch.object(ApifyClient, "_make_request")
    def test_run_actor_no_dataset_id(self, mock_request):
        """Should raise error if no dataset ID in completed run."""
        mock_request.side_effect = [
            create_mock_run_response("run-123"),
            {"data": {"status": "SUCCEEDED"}},  # No dataset ID
        ]

        with self.assertRaises(ApifyClientError):
            self.client.run_actor({"searchTerms": ["test"]})


# ============================================================================
# run_scraper.py Tests
# ============================================================================

class TestConfigLoadConfig(unittest.TestCase):
    """Test configuration loading."""

    @patch.dict("os.environ", {
        "APIFY_API_TOKEN": "test-token",
        "APIFY_ACTOR_ID": "test-actor",
    })
    def test_load_config_success(self):
        """Load config from environment."""
        config = run_scraper.load_config()

        self.assertEqual(config["api_token"], "test-token")
        self.assertEqual(config["actor_id"], "test-actor")
        self.assertEqual(config["search_keyword"], "under sink organizer")
        self.assertEqual(config["country"], "US")

    @patch.dict("os.environ", {}, clear=True)
    def test_load_config_missing_token(self):
        """Should raise error if API token missing."""
        with self.assertRaises(ValueError):
            run_scraper.load_config()

    @patch.dict("os.environ", {"APIFY_API_TOKEN": "test"}, clear=True)
    def test_load_config_missing_actor_id(self):
        """Should raise error if Actor ID missing."""
        with self.assertRaises(ValueError):
            run_scraper.load_config()


class TestGetOutputFilename(unittest.TestCase):
    """Test output filename generation."""

    def test_get_output_filename_default_time(self):
        """Generate filename with current time."""
        filename = run_scraper.get_output_filename("test keyword")

        self.assertTrue(filename.startswith("ads_test_keyword_"))
        self.assertTrue(filename.endswith(".json"))
        self.assertIn("_UTC", filename)

    def test_get_output_filename_custom_time(self):
        """Generate filename with specified timestamp."""
        dt = datetime(2024, 1, 15, 10, 30, 45)
        filename = run_scraper.get_output_filename("test", dt)

        self.assertEqual(filename, "ads_test_20240115_103045_UTC.json")

    def test_get_output_filename_sanitizes_keyword(self):
        """Sanitize special characters in keyword."""
        filename = run_scraper.get_output_filename("test@keyword#with$special")

        # Should be lowercase and space-replaced
        self.assertIn("test", filename)
        self.assertNotIn("@", filename)
        self.assertNotIn("#", filename)


class TestSaveJsonFile(unittest.TestCase):
    """Test JSON file persistence."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.temp_path = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_save_json_file_success(self):
        """Successfully save JSON file."""
        filepath = self.temp_path / "test.json"
        data = [{"id": 1}, {"id": 2}]

        run_scraper.save_json_file(filepath, data)

        self.assertTrue(filepath.exists())
        with open(filepath, "r", encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved, data)

    def test_save_json_file_utf8_encoding(self):
        """Save JSON with UTF-8 encoding."""
        filepath = self.temp_path / "test.json"
        data = [{"title": "café ☕"}]

        run_scraper.save_json_file(filepath, data)

        with open(filepath, "r", encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved[0]["title"], "café ☕")

    def test_save_json_file_creates_parent_dir(self):
        """Create parent directory if it doesn't exist."""
        filepath = self.temp_path / "subdir" / "test.json"
        data = [{"id": 1}]

        run_scraper.save_json_file(filepath, data)

        self.assertTrue(filepath.exists())

    def test_save_json_file_invalid_path(self):
        """Should raise IOError on invalid path."""
        # Use a path that cannot be created
        filepath = Path("/invalid/path/that/cannot/exist/test.json")

        with self.assertRaises(IOError):
            run_scraper.save_json_file(filepath, [])


class TestUpdateLatestJson(unittest.TestCase):
    """Test latest.json management."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_update_latest_json_success(self):
        """Successfully update latest.json."""
        data = [{"id": 1}, {"id": 2}]

        run_scraper.update_latest_json(self.data_dir, data)

        latest_path = self.data_dir / "latest.json"
        self.assertTrue(latest_path.exists())
        with open(latest_path, "r") as f:
            saved = json.load(f)
        self.assertEqual(saved, data)

    def test_update_latest_json_overwrites(self):
        """Overwrite existing latest.json."""
        old_data = [{"id": 1}]
        new_data = [{"id": 2}, {"id": 3}]

        run_scraper.update_latest_json(self.data_dir, old_data)
        run_scraper.update_latest_json(self.data_dir, new_data)

        latest_path = self.data_dir / "latest.json"
        with open(latest_path, "r") as f:
            saved = json.load(f)
        self.assertEqual(saved, new_data)


class TestBuildActorInput(unittest.TestCase):
    """Test Actor input construction."""

    def test_build_actor_input(self):
        """Build valid Actor input."""
        config = {
            "search_keyword": "test product",
            "country": "US",
            "ad_status": "ACTIVE",
            "ad_type": "ALL",
            "max_ads": 10,
        }

        input_data = run_scraper.build_actor_input(config)

        self.assertEqual(input_data["searchTerms"], ["test product"])
        self.assertEqual(input_data["countries"], ["US"])
        self.assertEqual(input_data["adActiveStatus"], "ACTIVE")
        self.assertEqual(input_data["maxAds"], 10)


class TestMainExecution(unittest.TestCase):
    """Test main execution flow."""

    @patch.dict("os.environ", {
        "APIFY_API_TOKEN": "test-token",
        "APIFY_ACTOR_ID": "test-actor",
    })
    @patch("run_scraper.ApifyClient")
    def test_main_success(self, mock_client_class):
        """Successfully execute main flow."""
        mock_client = Mock()
        mock_client.run_actor.return_value = {
            "run_id": "run-123",
            "status": "SUCCEEDED",
            "dataset_id": "dataset-123",
            "items": [{"id": "ad_1"}, {"id": "ad_2"}],
            "item_count": 2,
        }
        mock_client_class.return_value = mock_client

        with tempfile.TemporaryDirectory() as temp_dir:
            with patch("run_scraper.Path") as mock_path:
                mock_path.return_value = Path(temp_dir)

                # Create data directory
                data_dir = Path(temp_dir)
                data_dir.mkdir(exist_ok=True)

                # Patch config to use temp dir
                with patch("run_scraper.load_config") as mock_config:
                    mock_config.return_value = {
                        "api_token": "test-token",
                        "actor_id": "test-actor",
                        "search_keyword": "test",
                        "country": "US",
                        "ad_status": "ACTIVE",
                        "ad_type": "ALL",
                        "max_ads": 5,
                        "data_dir": data_dir,
                    }

                    exit_code = run_scraper.main()

                    self.assertEqual(exit_code, 0)

    @patch.dict("os.environ", {}, clear=True)
    def test_main_config_error(self):
        """Handle configuration error."""
        exit_code = run_scraper.main()
        self.assertEqual(exit_code, 1)

    @patch.dict("os.environ", {
        "APIFY_API_TOKEN": "test-token",
        "APIFY_ACTOR_ID": "test-actor",
    })
    @patch("run_scraper.ApifyClient")
    def test_main_actor_timeout(self, mock_client_class):
        """Handle Actor timeout."""
        mock_client = Mock()
        mock_client.run_actor.side_effect = ActorTimeout("Timeout")
        mock_client_class.return_value = mock_client

        exit_code = run_scraper.main()
        self.assertEqual(exit_code, 1)

    @patch.dict("os.environ", {
        "APIFY_API_TOKEN": "test-token",
        "APIFY_ACTOR_ID": "test-actor",
    })
    @patch("run_scraper.ApifyClient")
    def test_main_empty_results(self, mock_client_class):
        """Handle empty dataset."""
        mock_client = Mock()
        mock_client.run_actor.return_value = {
            "run_id": "run-123",
            "status": "SUCCEEDED",
            "dataset_id": "dataset-123",
            "items": [],
            "item_count": 0,
        }
        mock_client_class.return_value = mock_client

        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            data_dir.mkdir(exist_ok=True)

            with patch("run_scraper.load_config") as mock_config:
                mock_config.return_value = {
                    "api_token": "test-token",
                    "actor_id": "test-actor",
                    "search_keyword": "test",
                    "country": "US",
                    "ad_status": "ACTIVE",
                    "ad_type": "ALL",
                    "max_ads": 5,
                    "data_dir": data_dir,
                }

                exit_code = run_scraper.main()

                self.assertEqual(exit_code, 0)


# ============================================================================
# Test Suite
# ============================================================================

if __name__ == "__main__":
    unittest.main(verbosity=2)
