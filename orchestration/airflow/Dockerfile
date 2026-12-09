# Airflow image with the project's Python dependencies baked in.
FROM apache/airflow:2.10.5-python3.11

COPY orchestration/airflow/requirements-airflow.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
