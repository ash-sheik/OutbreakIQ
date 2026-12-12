# OutbreakIQ — Disease Surveillance & Early Warning Intelligence System

**OutbreakIQ** is a Python-based disease surveillance and early warning backend designed to transform NCDC/IDSP outbreak reports into structured, traceable and actionable analytical insights.

The system ingests outbreak records, validates and stores them in MySQL, analyses weekly disease trends, detects unusual increases and generates AI-assisted investigation briefs supported by historical evidence.

An anomaly is an analytical signal for investigation — **not confirmation of an outbreak or a medical diagnosis**.

## Project Overview

| Area | Technology |
|---|---|
| Programming language | Python |
| Backend API | FastAPI |
| Database | MySQL |
| Data validation | Pydantic |
| PDF extraction | pdfplumber |
| AI integration | Groq API |
| AI model | `openai/gpt-oss-120b` |
| Testing | Pytest |
| Source domain | NCDC / IDSP weekly outbreak reports |

## Problem Statement

Disease surveillance reports contain valuable information about disease occurrence, geographical distribution and changes in reported cases.

However, extracting, organizing and analysing these reports can involve substantial manual effort. Data inconsistencies, incomplete reporting periods and limited traceability can make it difficult to identify unusual disease trends and investigate them efficiently.

OutbreakIQ addresses these challenges through a structured pipeline for:

- Outbreak data ingestion and validation.
- Source-level traceability and data lineage.
- Weekly disease trend analysis.
- Rule-based anomaly detection.
- Evidence-backed investigation brief generation.

## Core Features

- **Data ingestion:** Normalize, validate and import outbreak records from CSV sources.
- **Data quality management:** Validate identifiers, disease and location fields, case counts, deaths, dates and status.
- **Source traceability:** Preserve source PDF metadata and extraction references where available.
- **Import auditing:** Maintain ingestion-run records and data-quality outcomes.
- **Weekly trend analysis:** Calculate historical observations and baseline comparisons.
- **Anomaly detection:** Identify unusual increases using explainable deterministic rules.
- **Evidence lineage:** Link investigation evidence to historical source records.
- **AI-assisted investigation briefs:** Generate structured investigation briefs using Groq, with validation and stored generation metadata.
- **REST API:** Expose ingestion, analytical and investigation-brief operations through FastAPI.

## System Architecture

```mermaid
flowchart TD
    A["NCDC / IDSP Reports"] --> B["PDF / CSV Extraction"]
    B --> C["Normalization and Validation"]
    C --> D["Ingestion Audit"]
    D --> E[("MySQL Database")]

    E --> F["Weekly Trend Analysis"]
    E --> G["Anomaly Detection"]

    G --> H[("Alerts and Evidence")]
    H --> I["Evidence Assembly"]
    E --> I

    I --> J["Investigation Brief Generator"]
    J --> K["Groq API"]
    K --> L["Brief Validation"]
    L --> M[("Investigation Brief Storage")]

    F --> N["FastAPI"]
    H --> N
    M --> N
```

## Project Modules

| Module | Functionality |
|---|---|
| 01 — Ingestion Audit | Tracks CSV ingestion runs and import outcomes. |
| 02 — Database Lineage | Maintains source traceability and data-quality information. |
| 03 — Trend Analysis | Calculates weekly observations and historical trends. |
| 04 — Anomaly Alerts | Detects unusual increases using deterministic rules and stores supporting evidence. |
| 05 — API and Query Layer | Exposes outbreak records and analytical functionality through FastAPI. |
| 06 — Investigation Briefs | Assembles historical evidence and generates validated AI-assisted investigation briefs. |

## Anomaly Detection Methodology

The current deterministic anomaly rule is `case_increase_v1`.

| Parameter | Configuration |
|---|---|
| Default increase threshold | 50% |
| Minimum historical observations | 4 |
| Maximum lookback | 8 available previous observations |
| Baseline | Arithmetic mean of previous observations |
| Current observation | Excluded from baseline calculation |

The system compares the current observation against the historical baseline and generates an alert when the configured increase condition is satisfied.

When the baseline is zero, percentage change is undefined and the increase rule does not generate an alert.

**Important:** The baseline uses available observations, which are not necessarily consecutive calendar weeks. Alerts should therefore be treated as signals requiring further investigation.

## Module 06 — AI-Assisted Investigation Briefs

Module 06 extends anomaly detection by providing structured investigation briefs for generated alerts.

The workflow includes:

1. Retrieve the selected anomaly alert.
2. Assemble relevant historical observations and supporting evidence.
3. Preserve evidence lineage and source-record references.
4. Construct a structured investigation prompt.
5. Generate an investigation brief through the Groq API.
6. Validate the generated response.
7. Store the brief and its generation metadata in MySQL.

### AI Configuration

- Provider: Groq
- Model: `openai/gpt-oss-120b`
- Prompt version: Maintained in the application configuration.
- Generation records include model and prompt metadata.

Investigation briefs are decision-support documents. They do not independently establish an outbreak, causality or a public-health diagnosis.

### Investigation Brief API

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/alerts/{alert_id}/investigation-brief` | Generate an investigation brief for an alert |
| GET | `/investigation-briefs/{brief_id}` | Retrieve a stored investigation brief |
| POST | `/investigation-briefs/{brief_id}/retry` | Retry a previously failed brief |

Historical briefs remain retrievable even when they were generated using a different model or prompt version. Retry eligibility is restricted to failed briefs using the active configuration.

## API Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/` | Service welcome/status |
| GET | `/health` | Health check |
| POST | `/ingestion-runs/csv` | Start an audited CSV ingestion run |
| GET | `/ingestion-runs/{run_id}` | Retrieve an ingestion run |
| POST | `/outbreaks` | Create an outbreak record |
| GET | `/outbreaks` | List outbreak records |
| GET | `/outbreaks/{unique_id}` | Retrieve an outbreak record |
| POST | `/outbreaks/upload-csv` | Validate and preview a CSV |
| POST | `/outbreaks/upload-and-import` | Validate and import a CSV |
| GET | `/analytics/trends` | Retrieve weekly trend observations |
| POST | `/analysis/run` | Run anomaly analysis |
| GET | `/alerts` | List anomaly alerts |
| GET | `/alerts/{alert_id}` | Retrieve an alert and its evidence |
| POST | `/alerts/{alert_id}/investigation-brief` | Generate an investigation brief |
| GET | `/investigation-briefs/{brief_id}` | Retrieve an investigation brief |
| POST | `/investigation-briefs/{brief_id}/retry` | Retry a failed investigation brief |

Interactive API documentation is available at `/docs` when the application is running.

## Database Migrations

The SQL migrations are maintained in the `sql/` directory.

```text
sql/
├── 001_ingestion_audit.sql
├── 002_database_lineage.sql
├── 003_anomaly_alerts.sql
└── 004_investigation_briefs.sql
```

Apply the migrations in numerical order to a configured MySQL database.

## Installation and Setup

### 1. Clone the repository

```bash
git clone https://github.com/ash-sheik/OutbreakIQ.git
cd OutbreakIQ
```

### 2. Create a Python environment

Using Conda:

```bash
conda create -n outbreakiq python=3.11
conda activate outbreakiq
```

Alternatively, use a Python virtual environment.

### 3. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root.

```env
# MySQL configuration
DB_HOST=localhost
DB_PORT=3306
DB_USER=your_mysql_username
DB_PASSWORD=your_mysql_password
DB_NAME=your_database_name

# Groq AI configuration
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
```

The application loads database credentials from environment variables using `python-dotenv`.

`DB_PORT` defaults to `3306` if not specified. The Groq model defaults to `openai/gpt-oss-120b`.

**Security:** Never commit `.env` files, database passwords or API keys to GitHub. The repository's `.gitignore` excludes `.env`.

### 5. Configure MySQL

Create the application database and apply all four SQL migrations in numerical order.

Ensure that the configured database credentials have the required permissions.

### 6. Start the API and Dashboard

**One command (Windows):** double-click `start.bat` — it starts the API and the Streamlit dashboard in separate windows and opens the dashboard in your browser.

**One command (Git Bash / Linux / Mac):**

```bash
./start.sh
```

Or start only the API manually:

```bash
uvicorn app.main:app --reload
```

Open the following URL to explore the interactive API documentation:

```text
http://127.0.0.1:8000/docs
```

## Testing

Run the automated test suite from the repository root:

```bash
python -m pytest --ignore=backups -q
```

### Latest Local Verification

- **232 tests passed**
- **0 failed**
- **1 non-blocking Starlette deprecation warning**

This is a local development verification result, not a claim of production deployment or live Groq integration testing.

## Current Limitations and Future Improvements

- Consecutive calendar-week validation is not yet enforced for all historical baselines.
- Disease and location naming inconsistencies can split equivalent groups.
- Sparse and missing reporting periods require more robust treatment.
- The current anomaly rule is a percentage-increase heuristic, not a seasonal statistical model.
- Alert acknowledgement and review workflows are not implemented.
- Live AI-generated briefs require valid Groq credentials and a configured database.
- Real-world performance and reliability require further integration and deployment testing.

## Quick Deployment

```bash
# Clone and setup
git clone https://github.com/ash-sheik/OutbreakIQ.git
cd OutbreakIQ

# Create environment file
cp .env.example .env
# Configure variables (DB_USER, DB_PASSWORD, GROQ_API_KEY)

# Start with Docker
docker-compose up -d

# Apply migrations
docker-compose exec api python scripts/apply_migration.py

# API: http://localhost:8000
# Docs: http://localhost:8000/docs
# Dashboard: http://localhost:8501
```

See [DEPLOYMENT.md](DEPLOYMENT.md) for detailed deployment instructions.

## Screenshots

*API Health Endpoint*
```
{
  "status": "healthy",
  "service": "OutbreakIQ API",
  "database": "up",
  "database_error": null
}
```

## Author

## Author

**Ashiba B**

Data Analytics | Python | SQL | Public Health Analytics

[LinkedIn](https://www.linkedin.com/in/ashiba-data-analyst) · [GitHub](https://github.com/ash-sheik) · [Project Repository](https://github.com/ash-sheik/OutbreakIQ)
