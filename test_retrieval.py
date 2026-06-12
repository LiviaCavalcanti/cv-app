from retrieval import JobRetriever
from pathlib import Path
BASE_DIR = Path(__file__).parent
JOBS_CSV = BASE_DIR / "data" / "jobs.csv"
retriever = JobRetriever(JOBS_CSV)

retriever._load()
print(retriever._matrix)