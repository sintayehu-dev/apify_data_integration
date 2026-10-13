# Facebook Ads Library Scraper

Automated Facebook Ads scraper using Apify integration with Docker support.

## Prerequisites

- Docker and Docker Compose installed
- Apify account with API token
- Valid Apify Actor ID

## Setup

1. **Configure your credentials** in `.env` file:
   ```env
   APIFY_API_TOKEN="your_token_here"
   APIFY_ACTOR_ID="brilliant_gum~facebook-ads-library-scraper"
   ```

   **Important:** Use `~` (tilde) not `/` (slash) in the Actor ID format: `username~actor-name`

## How to Run

### Interactive Mode (Recommended)

Run the scraper with step-by-step prompts:

```powershell
docker-compose run --rm apify-integration
```

You will be prompted to enter:
- Search keyword (e.g., "coffee maker")
- Country code (e.g., US, CA, UK)
- Ad status (Active/Inactive/All)
- Ad type (All/Image/Video)
- Maximum number of ads to retrieve
- Optional date range filters

### Non-Interactive Mode

Run with command-line arguments:

```powershell
docker-compose run --rm apify-integration --no-interactive --search "kitchen organizer" --country US --max-ads 20
```

## What Happens

1. **Input Collection**: The script prompts for your search parameters
2. **Actor Execution**: Starts the Apify Actor with your configuration
3. **Wait & Poll**: Monitors the Actor run status every 5 seconds
4. **Data Retrieval**: Fetches all results from the dataset when complete
5. **Save Results**: Saves data as JSON files

## Where to Find Results

Results are saved in the `data/` folder:

### 1. Timestamped File
```
data/ads_<keyword>_<YYYYMMDD_HHMMSS_UTC>.json
```
Example: `data/ads_coffee_maker_20261012_175501_UTC.json`

### 2. Latest Results
```
data/latest.json
```
Always contains the most recent scraping results.

## Output Format

Each ad record includes:

- **Ad Information**: `adArchiveId`, `adActiveStatus`, `pageId`, `pageName`
- **Content**: `adCreatives` array with body text, title, images, videos
- **Targeting**: `countries`, `publisherPlatforms`
- **Metadata**: `scrapedAt`, `snapshotUrl`, delivery data

Example structure:
```json
[
  {
    "adArchiveId": "123456789",
    "pageName": "Company Name",
    "adCreatives": [
      {
        "body": "Ad text here",
        "title": "Ad title",
        "imageUrls": ["https://..."],
        "ctaText": "Shop Now"
      }
    ],
    "countries": ["US"],
    "adActiveStatus": "ACTIVE",
    "scrapedAt": "2026-10-12T17:55:01.000Z"
  }
]
```

## Troubleshooting

### Error: 404 Not Found
- Check that your Actor ID uses `~` (tilde): `username~actor-name`
- Verify the Actor ID exists on Apify platform

### Error: Missing environment variables
- Make sure `.env` file exists with both `APIFY_API_TOKEN` and `APIFY_ACTOR_ID`

### Container exits immediately
- Run with `docker-compose run` (not `docker-compose up`)
- Check Docker logs for detailed error messages

## Command Reference

```powershell
# Run interactively
docker-compose run --rm apify-integration

# Run with specific parameters
docker-compose run --rm apify-integration --search "product name" --country US --max-ads 50

# Rebuild after code changes
docker-compose build

# Stop and remove containers
docker-compose down
```

## File Structure

```
apify_integration/
├── data/                           # Output folder (JSON results)
│   ├── ads_keyword_timestamp.json  # Timestamped results
│   └── latest.json                 # Most recent results
├── apify_client.py                 # Apify API client
├── run_scraper.py                  # Main script
├── requirements.txt                # Python dependencies
├── Dockerfile                      # Docker image definition
├── docker-compose.yml              # Docker Compose config
├── .env                            # Credentials (DO NOT COMMIT)
└── README.md                       # This file
```

## Notes

- The script automatically handles pagination for large datasets
- Maximum wait time for Actor completion: 30 minutes
- Polling interval: 5 seconds
- Results are saved with UTF-8 encoding
- Empty results are saved as empty arrays for record-keeping
