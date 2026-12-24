import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update(DATA_DIR=tempfile.mkdtemp(prefix="job-agent-test-"), LLM_BASE_URL="http://127.0.0.1:9/v1", LLM_MODEL="", MAX_DAILY_LIMIT="", AUTO_SEND="", LLM_API_KEY="",
                  GOOGLE_CLIENT_ID="test-id", GOOGLE_CLIENT_SECRET="test-secret", PORT="8765")
RESUME = """ASHA VERMA
Backend Engineer
asha.verma@example.org | +91 98765 43210 | linkedin.com/in/asha-verma-sample
Summary
Backend engineer who enjoys payment systems.
Experience
Backend Engineer, Acme Payments, Bengaluru    Jan 2023 - Present
• Built a refunds service in Python and FastAPI that handles 40,000 requests a day
• Reduced PostgreSQL query time by 35% by adding indexes and
rewriting slow reports
Software Engineer Intern, Beta Labs    Jul 2022 - Dec 2022
• Wrote Django REST APIs and Docker images for the internal tools team
Skills
Python, FastAPI, Django, PostgreSQL, Redis, Docker, AWS, Kafka, Git
Education
B.Tech Computer Science, 2018 - 2022
"""
