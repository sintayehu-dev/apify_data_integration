"""
Apify TikTok Scraper Integration

Automates the execution of a TikTok scraper Actor on Apify,
retrieves video metrics, captions, and creator details, and persists
results as JSON files.

Output Structure:
Each record contains rich video & virality metadata including:
- id, webVideoUrl, createTimeISO
- playCount (views), diggCount (likes), commentCount, shareCount
- text (caption, hashtags)
- authorMeta (name, nickName, avatar)
- isSponsored / paid content flags
"""

import os
import sys
import re
import json
import logging
import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Dict, Any, List

from apify_client import (
    ApifyClient,
    ActorConfig,
    ApifyClientError,
    ActorTimeout,
    ActorRunFailed,
)

# ============================================================================
# Logging Configuration
# ============================================================================

def setup_logging() -> None:
    """Configure structured logging."""
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] %(levelname)s - %(name)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)


logger = logging.getLogger(__name__)


# ============================================================================
# Command-Line Argument Parser
# ============================================================================

def parse_arguments():
    """
    Parse command-line arguments for TikTok scraper configuration.
    
    Returns:
        argparse.Namespace with parsed arguments
    """
    parser = argparse.ArgumentParser(
        description="Apify TikTok Scraper - Automate TikTok product video & trend collection",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Interactive mode
  python tiktok_scraper.py
  
  # Non-interactive mode
  python tiktok_scraper.py --search "coffee grinder" --max-videos 5
        """
    )
    
    parser.add_argument(
        "--search",
        "-s",
        type=str,
        help="Search keyword or product name"
    )
    
    parser.add_argument(
        "--max-videos",
        "-m",
        type=int,
        default=5,
        help="Maximum number of videos to retrieve (default: 5)"
    )
    
    parser.add_argument(
        "--interactive",
        "-i",
        action="store_true",
        default=True,
        help="Run in interactive mode (default)"
    )
    
    parser.add_argument(
        "--no-interactive",
        dest="interactive",
        action="store_false",
        help="Disable interactive mode"
    )
    
    return parser.parse_args()


def get_interactive_input() -> Dict[str, Any]:
    """
    Prompt user for input parameters step by step.
    
    Returns:
        Dictionary with user-provided configuration
    """
    print("\n" + "=" * 70)
    print("TIKTOK PRODUCT SCRAPER - INTERACTIVE CONFIGURATION")
    print("=" * 70 + "\n")
    
    # Search keyword
    search = input("Enter product keyword or search query: ").strip()
    while not search:
        print("⚠️  Search keyword cannot be empty.")
        search = input("Enter product keyword or search query: ").strip()
    
    # Max videos
    max_videos_input = input("\nMaximum number of videos to retrieve [default: 5]: ").strip()
    try:
        max_videos = int(max_videos_input) if max_videos_input else 5
        if max_videos <= 0:
            print("⚠️  Using default value of 5")
            max_videos = 5
    except ValueError:
        print("⚠️  Invalid number, using default value of 5")
        max_videos = 5
    
    # Confirmation
    print("\n" + "=" * 70)
    print("CONFIGURATION SUMMARY")
    print("=" * 70)
    print(f"Product Search: {search}")
    print(f"Max Videos:     {max_videos}")
    print("=" * 70 + "\n")
    
    confirm = input("Proceed with this configuration? (y/n) [default: y]: ").strip().lower()
    if confirm and confirm != 'y':
        print("\n❌ Operation cancelled by user.")
        sys.exit(0)
    
    return {
        "search": search,
        "max_videos": max_videos,
    }


# ============================================================================
# Configuration
# ============================================================================

def load_config(args=None) -> Dict[str, Any]:
    """
    Load configuration from environment variables and command-line arguments.
    
    Args:
        args: Parsed command-line arguments (optional)
    
    Returns:
        Configuration dictionary
    """
    api_token = os.getenv("APIFY_API_TOKEN", "").strip()
    # Support either APIFY_TIKTOK_ACTOR_ID or fallback to default TikTok actor
    actor_id = os.getenv("APIFY_TIKTOK_ACTOR_ID", "").strip() or os.getenv("APIFY_ACTOR_ID", "").strip()
    
    # Default to clockworks~tiktok-scraper if not specified or set to facebook scraper
    if not actor_id or "facebook" in actor_id:
        actor_id = "clockworks~tiktok-scraper"

    if not api_token:
        raise ValueError(
            "Missing required environment variable: APIFY_API_TOKEN"
        )

    if args is None:
        args = parse_arguments()
    
    needs_interactive = args.interactive and (args.search is None)
    
    if needs_interactive:
        interactive_config = get_interactive_input()
        return {
            "api_token": api_token,
            "actor_id": actor_id,
            "search_keyword": interactive_config["search"],
            "max_videos": interactive_config["max_videos"],
            "data_dir": Path(__file__).parent / "data",
        }
    else:
        return {
            "api_token": api_token,
            "actor_id": actor_id,
            "search_keyword": args.search or "trending product",
            "max_videos": args.max_videos or 5,
            "data_dir": Path(__file__).parent / "data",
        }


# ============================================================================
# JSON File Management
# ============================================================================

def get_output_filename(keyword: str, timestamp: Optional[datetime] = None) -> str:
    """Generate output filename for TikTok scrape."""
    if timestamp is None:
        timestamp = datetime.now(timezone.utc)

    safe_keyword = re.sub(r"[^a-zA-Z0-9_-]", "_", keyword.lower())[:30]
    time_str = timestamp.strftime("%Y%m%d_%H%M%S_UTC")
    return f"tiktok_{safe_keyword}_{time_str}.json"


def save_json_file(
    filepath: Path,
    data: list,
    ensure_ascii: bool = False,
    indent: int = 2,
) -> None:
    """Save data to JSON file with UTF-8 encoding."""
    filepath.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=ensure_ascii, indent=indent)
        logger.info(f"Saved {len(data)} records to {filepath}")
    except IOError as e:
        logger.error(f"Failed to write JSON file {filepath}: {str(e)}")
        raise


def update_latest_json(data_dir: Path, latest_data: list) -> None:
    """Update data/tiktok_latest.json with the most recent results."""
    latest_path = data_dir / "tiktok_latest.json"
    try:
        save_json_file(latest_path, latest_data)
        logger.info(f"Updated tiktok_latest.json with {len(latest_data)} records")
    except IOError as e:
        logger.warning(f"Failed to update tiktok_latest.json: {str(e)}")


# ============================================================================
# Actor Input Builder
# ============================================================================

def build_actor_input(config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Build input payload for the TikTok Scraper Actor.
    
    Args:
        config: Configuration dictionary
        
    Returns:
        Input dictionary for Actor execution
    """
    return {
        "searchQueries": [config["search_keyword"]],
        "searchSection": "/video",
        "maxItems": config.get("max_videos", 5),
    }


# ============================================================================
# Main Execution
# ============================================================================

def main() -> int:
    """
    Main entry point for TikTok scraper automation.
    
    Returns:
        Exit code (0 on success, 1 on error)
    """
    setup_logging()
    args = parse_arguments()
    
    logger.info("=" * 70)
    logger.info("Apify TikTok Scraper Integration Starting")
    logger.info("=" * 70)

    try:
        logger.info("Loading configuration from environment...")
        config = load_config(args)
        logger.info(f"Actor ID: {config['actor_id']}")
        logger.info(f"Search keyword: {config['search_keyword']}")
        logger.info(f"Max videos: {config['max_videos']}")

        # Initialize API client
        actor_config = ActorConfig(
            api_token=config["api_token"],
            actor_id=config["actor_id"],
        )
        client = ApifyClient(actor_config)

        # Build Actor input
        input_data = build_actor_input(config)
        logger.info(f"Actor input prepared: {json.dumps(input_data, indent=2)}")

        # Execute Actor
        logger.info("Starting Actor run on Apify...")
        result = client.run_actor(input_data)

        run_id = result["run_id"]
        item_count = result["item_count"]
        items = result["items"]

        logger.info(f"Actor run completed: {run_id}")
        logger.info(f"Retrieved {item_count} TikTok items from dataset")

        # Handle empty dataset
        if item_count == 0:
            logger.warning("No TikTok videos found for query")
            output_filename = get_output_filename(config["search_keyword"])
            output_path = config["data_dir"] / output_filename
            save_json_file(output_path, [])
            return 0

        # Save results to timestamped file
        output_filename = get_output_filename(config["search_keyword"])
        output_path = config["data_dir"] / output_filename
        save_json_file(output_path, items)

        # Update tiktok_latest.json
        update_latest_json(config["data_dir"], items)

        logger.info("=" * 70)
        logger.info("✓ TikTok scraper execution completed successfully")
        logger.info(f"  Run ID:   {run_id}")
        logger.info(f"  Videos:   {item_count}")
        logger.info(f"  Output:   {output_path}")
        logger.info(f"  Latest:   {config['data_dir'] / 'tiktok_latest.json'}")
        logger.info("=" * 70)

        return 0

    except ValueError as e:
        logger.error(f"Configuration error: {str(e)}")
        return 1
    except ActorTimeout as e:
        logger.error(f"Actor execution timeout: {str(e)}")
        return 1
    except ActorRunFailed as e:
        logger.error(f"Actor execution failed: {str(e)}")
        return 1
    except ApifyClientError as e:
        logger.error(f"Apify API error: {str(e)}")
        return 1
    except IOError as e:
        logger.error(f"File I/O error: {str(e)}")
        return 1
    except Exception as e:
        logger.exception(f"Unexpected error: {str(e)}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
