"""
Apify API Client for Facebook Ads Library Scraper Integration

Handles Actor execution, polling, and dataset retrieval.
"""

import os
import time
import json
import logging
from typing import Optional, Dict, Any, List
from dataclasses import dataclass
from datetime import datetime

import requests

logger = logging.getLogger(__name__)


@dataclass
class ActorConfig:
    """Configuration for Apify Actor execution."""
    api_token: str
    actor_id: str
    api_base_url: str = "https://api.apify.com/v2"
    timeout: int = 300  # 5 minutes default timeout
    poll_interval: int = 5  # seconds between status checks
    max_wait_time: int = 1800  # 30 minutes max wait


class ApifyClientError(Exception):
    """Base exception for Apify API errors."""
    pass


class ActorRunFailed(ApifyClientError):
    """Raised when Actor run fails."""
    pass


class ActorTimeout(ApifyClientError):
    """Raised when Actor run times out."""
    pass


class ApifyClient:
    """
    Client for interacting with Apify API.
    
    Supports asynchronous Actor execution with polling,
    dataset retrieval, and error handling.
    """

    def __init__(self, config: ActorConfig):
        self.config = config
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {config.api_token}",
            "Content-Type": "application/json",
        })

    def _make_request(
        self,
        method: str,
        endpoint: str,
        json_data: Optional[Dict[str, Any]] = None,
        timeout: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Make HTTP request to Apify API.
        
        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint path (without base URL)
            json_data: JSON body data
            timeout: Request timeout in seconds
            
        Returns:
            Parsed JSON response
            
        Raises:
            ApifyClientError: On HTTP or JSON parse errors
        """
        url = f"{self.config.api_base_url}{endpoint}"
        timeout = timeout or self.config.timeout

        try:
            logger.debug(f"{method} {endpoint}")
            response = self.session.request(
                method,
                url,
                json=json_data,
                timeout=timeout,
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            logger.error(f"Request failed: {method} {endpoint} - {str(e)}")
            raise ApifyClientError(f"API request failed: {str(e)}") from e
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON response from {endpoint}")
            raise ApifyClientError(f"Invalid JSON response: {str(e)}") from e

    def start_actor_run(self, input_data: Dict[str, Any]) -> str:
        """
        Start an Actor run with the given input.
        
        Args:
            input_data: Input parameters for the Actor
            
        Returns:
            Run ID
            
        Raises:
            ApifyClientError: On API or validation errors
        """
        endpoint = f"/actors/{self.config.actor_id}/runs"
        
        try:
            response = self._make_request("POST", endpoint, json_data=input_data)
            run_id = response.get("data", {}).get("id")
            
            if not run_id:
                raise ApifyClientError("No run ID in response")
            
            logger.info(f"Actor run started: {run_id}")
            return run_id
        except ApifyClientError:
            raise
        except Exception as e:
            logger.error(f"Failed to start Actor run: {str(e)}")
            raise ApifyClientError(f"Failed to start Actor run: {str(e)}") from e

    def wait_for_run_completion(self, run_id: str) -> Dict[str, Any]:
        """
        Poll for Actor run completion.
        
        Args:
            run_id: Actor run ID
            
        Returns:
            Final run status object
            
        Raises:
            ActorTimeout: If run exceeds max wait time
            ActorRunFailed: If run fails
            ApifyClientError: On API errors
        """
        endpoint = f"/actor-runs/{run_id}"
        elapsed = 0

        while elapsed < self.config.max_wait_time:
            try:
                response = self._make_request("GET", endpoint)
                run_status = response.get("data", {})
                status = run_status.get("status")

                logger.info(f"Run {run_id}: status={status}")

                if status == "SUCCEEDED":
                    logger.info(f"Run {run_id} completed successfully")
                    return run_status

                if status in ("FAILED", "ABORTED"):
                    error_msg = run_status.get("statusMessage", "Unknown error")
                    logger.error(f"Run {run_id} failed: {error_msg}")
                    raise ActorRunFailed(f"Actor run failed: {error_msg}")

                # Still running, wait and retry
                time.sleep(self.config.poll_interval)
                elapsed += self.config.poll_interval

            except (ActorRunFailed, ActorTimeout):
                raise
            except ApifyClientError:
                raise
            except Exception as e:
                logger.error(f"Error polling run status: {str(e)}")
                raise ApifyClientError(f"Error polling run status: {str(e)}") from e

        logger.error(f"Run {run_id} exceeded max wait time of {self.config.max_wait_time}s")
        raise ActorTimeout(f"Actor run timed out after {self.config.max_wait_time} seconds")

    def get_dataset_items(self, dataset_id: str) -> List[Dict[str, Any]]:
        """
        Retrieve all items from an Actor's output dataset.
        
        Handles pagination automatically.
        
        Args:
            dataset_id: Dataset ID from completed Actor run
            
        Returns:
            List of dataset items
            
        Raises:
            ApifyClientError: On API or parsing errors
        """
        all_items = []
        offset = 0
        limit = 1000  # Items per request

        try:
            while True:
                endpoint = f"/datasets/{dataset_id}/items"
                params = f"?limit={limit}&offset={offset}"
                
                response = self._make_request("GET", f"{endpoint}{params}")
                
                # API returns a list directly, not wrapped in {"data": [...]}
                items = response if isinstance(response, list) else response.get("data", [])

                if not items:
                    break

                all_items.extend(items)
                logger.info(f"Retrieved {len(items)} items (offset: {offset})")

                if len(items) < limit:
                    break

                offset += limit

            logger.info(f"Total dataset items retrieved: {len(all_items)}")
            return all_items

        except ApifyClientError:
            raise
        except Exception as e:
            logger.error(f"Error retrieving dataset items: {str(e)}")
            raise ApifyClientError(f"Error retrieving dataset items: {str(e)}") from e

    def run_actor(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute complete Actor workflow: start, wait, retrieve results.
        
        Args:
            input_data: Input parameters for the Actor
            
        Returns:
            Dictionary with run info and dataset items:
            {
                "run_id": str,
                "status": str,
                "dataset_id": str,
                "items": list,
                "item_count": int,
            }
            
        Raises:
            ActorTimeout: If run times out
            ActorRunFailed: If run fails
            ApifyClientError: On API errors
        """
        # Start the run
        run_id = self.start_actor_run(input_data)

        # Wait for completion
        run_status = self.wait_for_run_completion(run_id)

        # Extract dataset ID
        dataset_id = run_status.get("defaultDatasetId")
        if not dataset_id:
            raise ApifyClientError("No dataset ID in completed run")

        # Retrieve dataset items
        items = self.get_dataset_items(dataset_id)

        return {
            "run_id": run_id,
            "status": run_status.get("status"),
            "dataset_id": dataset_id,
            "items": items,
            "item_count": len(items),
        }
