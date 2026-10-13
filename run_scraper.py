"""
Apify Facebook Ads Library Scraper Integration

Automates the execution of a Facebook Ads scraper Actor on Apify,
retrieves dataset records, and persists results as JSON files.

Output Structure:
Each ad record contains rich metadata including:
- adArchiveId, pageId, pageName, adActiveStatus
- publisherPlatforms, mediaType, displayFormat
- creatives array with body, title, caption, description, ctaText, imageUrls, videoUrl
- snapshotUrl, scrapedAt timestamp
- Full ad delivery and demographic data
"""

import os
import sys
import json
import logging
import argparse
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any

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
    # Suppress verbose debug logs from urllib3
    logging.getLogger("urllib3").setLevel(logging.WARNING)


logger = logging.getLogger(__name__)


# ============================================================================
# Command-Line Argument Parser
# ============================================================================

def parse_arguments():
    """
    Parse command-line arguments for scraper configuration.
    
    Returns:
        argparse.Namespace with parsed arguments
    """
    parser = argparse.ArgumentParser(
        description="Apify Facebook Ads Library Scraper - Automate ad data collection",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Interactive mode (prompts for each parameter)
  python run_scraper.py
  
  # Non-interactive mode with command-line arguments
  python run_scraper.py --search "kitchen organizer" --country US --max-ads 10
        """
    )
    
    parser.add_argument(
        "--search",
        "-s",
        type=str,
        help="Search keyword or phrase"
    )
    
    parser.add_argument(
        "--country",
        "-c",
        type=str,
        help="Country code: US, CA, UK, etc."
    )
    
    parser.add_argument(
        "--status",
        type=str,
        choices=["ACTIVE", "INACTIVE", "ALL"],
        help="Ad status filter"
    )
    
    parser.add_argument(
        "--type",
        "-t",
        type=str,
        choices=["ALL", "IMAGE", "VIDEO"],
        help="Ad type filter"
    )
    
    parser.add_argument(
        "--max-ads",
        "-m",
        type=int,
        help="Maximum number of ads to retrieve"
    )
    
    parser.add_argument(
        "--start-date",
        type=str,
        help="Filter ads from this date (YYYY-MM-DD format, optional)"
    )
    
    parser.add_argument(
        "--end-date",
        type=str,
        help="Filter ads until this date (YYYY-MM-DD format, optional)"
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
    print("FACEBOOK ADS SCRAPER - INTERACTIVE CONFIGURATION")
    print("=" * 70 + "\n")
    
    # Search keyword
    search = input("Enter search keyword or phrase: ").strip()
    while not search:
        print("⚠️  Search keyword cannot be empty.")
        search = input("Enter search keyword or phrase: ").strip()
    
    # Country
    country = input("Enter country code (e.g., US, CA, UK) [default: US]: ").strip().upper()
    if not country:
        country = "US"
    
    # Ad status
    print("\nAd status options:")
    print("  1. ACTIVE   - Only active ads")
    print("  2. INACTIVE - Only inactive ads")
    print("  3. ALL      - Both active and inactive")
    status_choice = input("Choose ad status (1-3) [default: 1]: ").strip()
    status_map = {"1": "ACTIVE", "2": "INACTIVE", "3": "ALL", "": "ACTIVE"}
    status = status_map.get(status_choice, "ACTIVE")
    
    # Ad type
    print("\nAd type options:")
    print("  1. ALL   - All ad types")
    print("  2. IMAGE - Image ads only")
    print("  3. VIDEO - Video ads only")
    type_choice = input("Choose ad type (1-3) [default: 1]: ").strip()
    type_map = {"1": "ALL", "2": "IMAGE", "3": "VIDEO", "": "ALL"}
    ad_type = type_map.get(type_choice, "ALL")
    
    # Max ads
    max_ads_input = input("\nMaximum number of ads to retrieve [default: 5]: ").strip()
    try:
        max_ads = int(max_ads_input) if max_ads_input else 5
        if max_ads <= 0:
            print("⚠️  Using default value of 5")
            max_ads = 5
    except ValueError:
        print("⚠️  Invalid number, using default value of 5")
        max_ads = 5
    
    # Date range (optional)
    print("\nDate range filter (optional - press Enter to skip):")
    start_date = input("Start date (YYYY-MM-DD): ").strip()
    end_date = input("End date (YYYY-MM-DD): ").strip()
    
    # Confirmation
    print("\n" + "=" * 70)
    print("CONFIGURATION SUMMARY")
    print("=" * 70)
    print(f"Search keyword: {search}")
    print(f"Country: {country}")
    print(f"Ad status: {status}")
    print(f"Ad type: {ad_type}")
    print(f"Max ads: {max_ads}")
    if start_date:
        print(f"Start date: {start_date}")
    if end_date:
        print(f"End date: {end_date}")
    print("=" * 70 + "\n")
    
    confirm = input("Proceed with this configuration? (y/n) [default: y]: ").strip().lower()
    if confirm and confirm != 'y':
        print("\n❌ Operation cancelled by user.")
        sys.exit(0)
    
    return {
        "search": search,
        "country": country,
        "status": status,
        "type": ad_type,
        "max_ads": max_ads,
        "start_date": start_date,
        "end_date": end_date,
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
        
        Keys:
        - api_token: Apify API token (from APIFY_API_TOKEN)
        - actor_id: Apify Actor ID (from APIFY_ACTOR_ID)
        - search_keyword: Search keyword (from --search argument or interactive)
        - country: Country code (from --country argument or interactive)
        - ad_status: Ad status filter (from --status argument or interactive)
        - ad_type: Ad type filter (from --type argument or interactive)
        - max_ads: Maximum number of ads (from --max-ads argument or interactive)
        - start_date: Start date filter (from --start-date argument or interactive)
        - end_date: End date filter (from --end-date argument or interactive)
        - data_dir: Output directory for JSON files
    """
    api_token = os.getenv("APIFY_API_TOKEN", "").strip()
    actor_id = os.getenv("APIFY_ACTOR_ID", "").strip()

    if not api_token or not actor_id:
        raise ValueError(
            "Missing required environment variables: APIFY_API_TOKEN and APIFY_ACTOR_ID"
        )

    # Use command-line arguments if provided
    if args is None:
        args = parse_arguments()
    
    # Check if we need interactive mode
    needs_interactive = (
        args.interactive and 
        (args.search is None or args.country is None or 
         args.status is None or args.type is None or 
         args.max_ads is None)
    )
    
    if needs_interactive:
        # Get input interactively
        interactive_config = get_interactive_input()
        return {
            "api_token": api_token,
            "actor_id": actor_id,
            "search_keyword": interactive_config["search"],
            "country": interactive_config["country"],
            "ad_status": interactive_config["status"],
            "ad_type": interactive_config["type"],
            "max_ads": interactive_config["max_ads"],
            "start_date": interactive_config["start_date"],
            "end_date": interactive_config["end_date"],
            "data_dir": Path(__file__).parent / "data",
        }
    else:
        # Use command-line arguments
        return {
            "api_token": api_token,
            "actor_id": actor_id,
            "search_keyword": args.search,
            "country": args.country,
            "ad_status": args.status,
            "ad_type": args.type,
            "max_ads": args.max_ads,
            "start_date": args.start_date or "",
            "end_date": args.end_date or "",
            "data_dir": Path(__file__).parent / "data",
        }


# ============================================================================
# JSON File Management
# ============================================================================

def get_output_filename(keyword: str, timestamp: Optional[datetime] = None) -> str:
    """
    Generate output filename with keyword and timestamp.
    
    Args:
        keyword: Search keyword
        timestamp: Datetime for filename (defaults to now, UTC)
        
    Returns:
        Filename in format: ads_<keyword>_<YYYYMMDD_HHMMSS_UTC>.json
    """
    if timestamp is None:
        timestamp = datetime.utcnow()

    # Sanitize keyword for filename
    safe_keyword = keyword.lower().replace(" ", "_")[:30]
    time_str = timestamp.strftime("%Y%m%d_%H%M%S_UTC")
    return f"ads_{safe_keyword}_{time_str}.json"


def save_json_file(
    filepath: Path,
    data: list,
    ensure_ascii: bool = False,
    indent: int = 2,
) -> None:
    """
    Save data to JSON file with UTF-8 encoding.
    
    Args:
        filepath: Output file path
        data: Data to serialize (typically list of records)
        ensure_ascii: Whether to escape non-ASCII characters
        indent: JSON indentation level
        
    Raises:
        IOError: On file write errors
    """
    filepath.parent.mkdir(parents=True, exist_ok=True)

    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=ensure_ascii, indent=indent)
        logger.info(f"Saved {len(data)} records to {filepath}")
    except IOError as e:
        logger.error(f"Failed to write JSON file {filepath}: {str(e)}")
        raise


def update_latest_json(data_dir: Path, latest_data: list) -> None:
    """
    Update data/latest.json with the most recent results.
    
    Only updates if the new data was successfully retrieved and
    written to a timestamped file.
    
    Args:
        data_dir: Data directory path
        latest_data: Latest dataset items
    """
    latest_path = data_dir / "latest.json"
    try:
        save_json_file(latest_path, latest_data)
        logger.info(f"Updated latest.json with {len(latest_data)} records")
    except IOError as e:
        logger.warning(f"Failed to update latest.json: {str(e)}")


# ============================================================================
# Actor Input Builder
# ============================================================================

def build_actor_input(config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Build input payload for the Facebook Ads Library scraper Actor.
    
    Matches the exact schema from your manually tested Actor configuration.
    
    Args:
        config: Configuration dictionary
        
    Returns:
        Input dictionary for Actor execution
    """
    return {
        "adActiveStatus": config["ad_status"],
        "adType": config["ad_type"],
        "countries": [config["country"]],
        "maxAds": config["max_ads"],
        "resolveSnapshotUrls": False,  # Skip heavy snapshot downloads
        "searchTerms": [config["search_keyword"]],
        "startDate": config.get("start_date", ""),
        "endDate": config.get("end_date", ""),
    }


# ============================================================================
# Main Execution
# ============================================================================

def main() -> int:
    """
    Main entry point for scraper automation.
    
    Returns:
        Exit code (0 on success, 1 on error)
    """
    setup_logging()
    
    # Parse arguments first (allows --help without credentials)
    args = parse_arguments()
    
    logger.info("=" * 70)
    logger.info("Apify Facebook Ads Scraper Integration Starting")
    logger.info("=" * 70)

    try:
        # Load configuration with parsed arguments
        logger.info("Loading configuration from environment...")
        config = load_config(args)
        logger.info(f"Actor ID: {config['actor_id']}")
        logger.info(f"Search keyword: {config['search_keyword']}")
        logger.info(f"Max ads: {config['max_ads']}")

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
        logger.info("Starting Actor run...")
        result = client.run_actor(input_data)

        run_id = result["run_id"]
        item_count = result["item_count"]
        items = result["items"]

        logger.info(f"Actor run completed: {run_id}")
        logger.info(f"Retrieved {item_count} ads from dataset")

        # Handle empty dataset
        if item_count == 0:
            logger.warning("No ads found in dataset")
            # Don't update latest.json on empty results

            # Still save the run (with empty array) for record-keeping
            output_filename = get_output_filename(config["search_keyword"])
            output_path = config["data_dir"] / output_filename
            save_json_file(output_path, [])
            logger.info(f"Saved empty result to {output_path}")
            return 0

        # Save results to timestamped file
        output_filename = get_output_filename(config["search_keyword"])
        output_path = config["data_dir"] / output_filename
        save_json_file(output_path, items)

        # Update latest.json
        update_latest_json(config["data_dir"], items)

        logger.info("=" * 70)
        logger.info(f"✓ Scraper execution completed successfully")
        logger.info(f"  Run ID: {run_id}")
        logger.info(f"  Records: {item_count}")
        logger.info(f"  Output: {output_path}")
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
