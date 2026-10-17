FROM python:3.11-slim

WORKDIR /app

# Copy requirements and install
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Set environment variable for logging/identification
ENV INTEGRATION_NAME=apify-facebook-ads-scraper

# Default entrypoint allows selecting run_scraper.py or tiktok_scraper.py
ENTRYPOINT ["python"]

# Default command runs Facebook scraper if no script is specified
CMD ["run_scraper.py"]
