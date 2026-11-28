web: uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
worker: python -m app.services.telegram.worker
dashboard: streamlit run dashboard/streamlit_app.py --server.port ${PORT:-8501} --server.address 0.0.0.0 --server.headless true
