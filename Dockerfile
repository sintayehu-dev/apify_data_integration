FROM python:3.11-slim

WORKDIR /app

# Copy requirements and install
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Set environment variable for logging/identification
ENV INTEGRATION_NAME=apify-facebook-ads-scraper

# Default command (can be overridden with docker-compose run)
# Use ENTRYPOINT to allow passing arguments
ENTRYPOINT ["python", "run_scraper.py"]

# Default arguments (used if none provided)
CMD []
