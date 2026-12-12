# OutbreakIQ Streamlit Dashboard

A visualization and monitoring interface for the OutbreakIQ disease surveillance system.

## Features

- **Health Overview**: Real-time database connectivity status
- **Outbreak Records**: Browse and filter outbreak data
- **Trend Analysis**: Visualize disease trends over time
- **Anomaly Alerts**: View and investigate anomaly detection alerts

## Setup

1. Install dependencies:
   ```bash
   pip install streamlit requests pandas
   ```

2. Configure the API endpoint in `.streamlit/secrets.toml`:
   ```toml
   api_base_url = "http://localhost:8000"
   ```

## Running the Dashboard

```bash
cd dashboard
streamlit run app.py
```

The dashboard will be available at `http://localhost:8501`.

## Pages

| Page | Description |
|------|-------------|
| Overview | Key metrics and recent activity summary |
| Outbreaks | Browse and search outbreak records |
| Trends | Disease trend visualizations |
| Alerts | Anomaly detection alerts |

## Integration

The dashboard connects to the OutbreakIQ FastAPI backend at `/{endpoint}` and displays:
- Database health status
- Live outbreak data
- Trending disease patterns
- Anomaly detection alerts