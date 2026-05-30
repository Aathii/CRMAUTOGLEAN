# CRMAUTOGLEAN

Fitness Connection AI follow-up assistant for generating lead messages and automating Gleantap SMS, email, notes, task completion, and next follow-up tasks.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
streamlit run app.py
```

Fill `.env` with your own OpenAI and Gleantap credentials. Do not commit `.env`.
