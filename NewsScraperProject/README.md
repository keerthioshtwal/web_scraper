# News Scraper for News Headlines

## Project Overview
This project is a professional Flask-based news scraping dashboard that collects and displays headlines from multiple news sources such as BBC News, Reuters, NPR, The Guardian, and AP News. It is designed as an internship-level web application with a polished UI, modular architecture, and robust error handling.

## Installation
1. Navigate to the project folder.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Run the app:
   ```bash
   python app.py
   ```
4. Open your browser at `http://127.0.0.1:5000`.

## Features
- Multi-source scraping with BeautifulSoup and Requests
- Responsive Bootstrap 5 dashboard
- Search, filtering, and headline export
- Caching for five minutes
- Custom 404 page and polished about page
- Graceful fallback handling for network or scraping failures

## Folder Structure
```text
NewsScraperProject/
├── app.py
├── scraper.py
├── utils.py
├── config.py
├── requirements.txt
├── README.md
├── templates/
├── static/
├── cache/
├── exports/
├── screenshots/
└── report/
```

## How to Run
```bash
pip install -r requirements.txt
python app.py
```

## Docker
Build and run the application in a container:
```bash
docker build -t newspulse .
docker run --rm -p 5000:5000 newspulse
```

## Testing
Install test dependencies and run the suite:
```bash
pip install -r requirements.txt
pytest
```

## Future Improvements
- Add more news providers
- Improve parser selectors for dynamic websites
- Add user authentication and saved preferences
- Support scheduled background refreshing
- Add a scheduled scrape worker for automatic updates
