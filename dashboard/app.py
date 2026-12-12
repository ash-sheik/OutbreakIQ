"""OutbreakIQ Streamlit Dashboard.

A dashboard for exploring outbreak data, trends, and anomaly alerts
with a focus on disease surveillance and early warning intelligence.
"""

import streamlit as st
import pandas as pd
import requests
from datetime import datetime
from typing import Optional

# Configuration
API_BASE_URL = st.secrets.get("api_base_url", "http://localhost:8000")


def get_api_data(endpoint: str) -> Optional[pd.DataFrame]:
    """Fetch data from the FastAPI backend."""
    try:
        response = requests.get(f"{API_BASE_URL}/{endpoint}", timeout=10)
        if response.status_code == 200:
            return pd.DataFrame(response.json())
        elif response.status_code == 503:
            st.warning("Database is currently unavailable. Some data may be missing.")
            return None
        return pd.DataFrame()
    except requests.exceptions.RequestException as e:
        st.error(f"Failed to connect to API: {e}")
        return None


def health_check() -> dict:
    """Check the health of the API and database."""
    try:
        response = requests.get(f"{API_BASE_URL}/health", timeout=5)
        return response.json()
    except requests.exceptions.RequestException:
        return {"status": "unreachable", "database": "unknown"}


# Page configuration
st.set_page_config(
    page_title="OutbreakIQ Dashboard",
    page_icon="🦠",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Sidebar
with st.sidebar:
    st.title("🦠 OutbreakIQ")
    st.caption("Disease Surveillance & Early Warning Intelligence System")

    # Health check indicator
    health = health_check()
    db_status = health.get("database", "unknown")
    if db_status == "up":
        st.success("🟢 Database: Connected")
    elif db_status == "down":
        st.error("🔴 Database: Disconnected")
    else:
        st.warning("🟡 Database: Checking...")

    st.markdown("---")
    st.markdown("### Navigation")
    page = st.radio(
        "Pages",
        ["Overview", "Outbreaks", "Trends", "Alerts"],
        index=0,
    )

# Main content based on selected page
if page == "Overview":
    st.title("📊 Outbreak Surveillance Overview")

    # Key metrics
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        st.metric("Total Outbreaks", "—")
    with col2:
        st.metric("Active Alerts", "—")
    with col3:
        st.metric("Last Import", "—")
    with col4:
        st.metric("Data Quality Issues", "—")

    st.markdown("---")
    st.subheader("Recent Activity")
    st.dataframe(pd.DataFrame({"No data": []}), use_container_width=True)

elif page == "Outbreaks":
    st.title("📁 Outbreak Records")

    # Search and filters
    with st.expander("Filters", expanded=True):
        col1, col2 = st.columns(2)
        with col1:
            disease = st.text_input("Disease", "")
        with col2:
            state = st.text_input("State", "")

    # Fetch and display data
    outbreaks_df = get_api_data("outbreaks")
    if outbreaks_df is not None and not outbreaks_df.empty:
        st.dataframe(outbreaks_df, use_container_width=True)
    else:
        st.info("No outbreak records to display. Connect to a populated database.")

elif page == "Trends":
    st.title("📈 Disease Trends")

    trends_df = get_api_data("analytics/trends")
    if trends_df is not None and not trends_df.empty:
        st.line_chart(trends_df)
        st.dataframe(trends_df, use_container_width=True)
    else:
        st.info("No trend data available yet.")

elif page == "Alerts":
    st.title("🚨 Anomaly Alerts")

    alerts_df = get_api_data("alerts")
    if alerts_df is not None and not alerts_df.empty:
        st.dataframe(alerts_df, use_container_width=True)
    else:
        st.info("No anomaly alerts at this time.")

# Footer
st.markdown("---")
st.caption(
    "OutbreakIQ - Data-driven disease surveillance. "
    "Alerts are analytical signals, not medical diagnoses."
)