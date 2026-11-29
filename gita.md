**GitaRamayan setup and study data**

The maintained setup, corpus coverage, deployment, and evaluation instructions are in [README.md](README.md). Implementation progress is in [plan.md](plan.md).

Both Gita CSV files and the Ramayana JSON/TXT/CSV collections are in [attached_assets](attached_assets). Active ingestion sources are registered in [services/sources.py](services/sources.py).

The Gita data combines 700 translations with related questions and commentary. The configured Ramayana verse sources cover six kandas. Exact verse lookup uses scripture and reference metadata. Semantic retrieval uses the selected local or API embedding provider, and generated answers cite retrieved passage IDs.
