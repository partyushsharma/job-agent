"""Finds known skills in text. One pass per text, so scoring stays quick."""
import re

# canonical name -> other spellings (matched in any letter case)
VOCAB = {
    "Python": [], "Java": [], "JavaScript": ["js", "es6"], "TypeScript": [], "C++": ["cpp"],
    "C#": ["csharp"], ".NET": ["dotnet", "asp.net", "asp.net core", ".net core", "asp .net core", "asp .net"], "Blazor": [], "Entity Framework": ["ef core"], "Golang": [], "Kotlin": [], "Scala": [],
    "Ruby": [], "Ruby on Rails": ["rails"], "PHP": [], "Laravel": [], "Perl": [], "Dart": [],
    "Flutter": [], "React Native": [], "React": ["react.js", "reactjs"], "Next.js": ["nextjs"],
    "Vue": ["vue.js", "vuejs"], "Angular": ["angularjs"], "Svelte": [], "Redux": [], "MERN": ["mern-stack"],
    "Node.js": ["nodejs", "node js"], "Express.js": ["expressjs"], "NestJS": ["nest.js"],
    "Django": [], "Flask": [], "FastAPI": [], "Spring Boot": ["springboot"], "Hibernate": [],
    "HTML": ["html5"], "CSS": ["css3"], "Tailwind CSS": ["tailwind"], "Bootstrap": [], "Sass": ["scss"],
    "GraphQL": [], "gRPC": [], "REST APIs": ["rest api", "restful", "restful api", "restful apis"],
    "Microservices": ["micro-services"], "System Design": [], "Distributed Systems": [],
    "SQL": [], "SQL Server": ["mssql", "ms sql", "microsoft sql server", "t-sql"], "PostgreSQL": ["postgres"], "MySQL": [], "MongoDB": [], "Redis": [], "SQLite": [],
    "Cassandra": [], "DynamoDB": [], "Elasticsearch": ["elastic search"], "Oracle": [],
    "Kafka": ["apache kafka"], "RabbitMQ": [], "Airflow": ["apache airflow"], "dbt": [],
    "Snowflake": [], "BigQuery": [], "Redshift": [], "Databricks": [], "Hadoop": [], "PySpark": [],
    "ETL": ["elt"], "Data Modeling": ["data modelling"], "AWS": ["amazon web services"],
    "GCP": ["google cloud", "google cloud platform"], "Azure": ["microsoft azure"], "Azure Functions": [], "Azure DevOps": [], "Serverless": ["aws lambda"], "Docker": [],
    "Kubernetes": ["k8s"], "Terraform": [], "Ansible": [], "Jenkins": [], "CI/CD": ["cicd"],
    "GitHub Actions": [], "Git": [], "Linux": [], "Bash": ["shell scripting"], "Nginx": [],
    "Prometheus": [], "Grafana": [], "Datadog": [], "Machine Learning": ["ml"],
    "Deep Learning": [], "NLP": ["natural language processing"], "Computer Vision": [],
    "LLMs": ["llm", "large language models"], "Generative AI": ["genai", "gen ai"], "RAG": ["retrieval-augmented generation", "retrieval augmented generation"], "Vector Databases": ["vector database", "vector db", "vector search", "vector stores", "faiss", "chromadb", "pinecone", "pgvector", "weaviate", "qdrant"],
    "Semantic Search": ["hybrid search"], "Embeddings": [], "OCR": ["tesseract"], "Prompt Engineering": [],
    "LangChain": [], "LangGraph": [], "PyTorch": [], "TensorFlow": [], "Keras": [],
    "scikit-learn": ["sklearn"], "Pandas": [], "NumPy": [], "Statistics": [], "A/B Testing": ["ab testing"],
    "Tableau": [], "Power BI": ["powerbi"], "Looker": [], "SAP": [], "Salesforce": [], "HubSpot": [],
    "Selenium": [], "Cypress": [], "Playwright": [], "Jest": [], "JUnit": [], "xUnit": [], "Unit Testing": ["unit tests"], "ELK Stack": ["elk"], "Observability": [], "JWT": [], "RBAC": ["role-based access control"], "Test Automation": ["automation testing"],
    "Manual Testing": [], "Postman": [], "Jira": [], "Agile": ["scrum"], "Android": [], "iOS": [],
    "SwiftUI": [], "Jetpack Compose": [], "Firebase": [], "Supabase": [], "Figma": [], "Adobe XD": [],
    "Photoshop": [], "Illustrator": [], "UX Research": ["user research"], "Wireframing": [],
    "Product Management": [], "Product Strategy": [], "Project Management": [], "Roadmapping": [],
    "SEO": [], "SEM": [], "Google Ads": [], "Google Analytics": [], "Content Marketing": [],
    "Digital Marketing": [], "Copywriting": [], "Email Marketing": [], "Lead Generation": [],
    "Account Management": [], "Business Development": [], "Financial Modeling": ["financial modelling"],
    "Accounting": [], "Tally": [], "GST": [], "Recruitment": ["talent acquisition"], "Payroll": [],
    "Blockchain": [], "Solidity": [], "Penetration Testing": [], "Network Security": [], "OAuth": [],
}
# Everyday words: only counted when written as a proper noun.
CASED = {"Excel": "Excel(?! (?:at|in)\\b)", "Rust": "Rust", "Swift": "Swift", "Spring Boot": "Spring(?= (?:MVC|Framework))",
         "Express.js": "Express(?=[,/)])", "Spark": "(?:Apache )?Spark", "REST APIs": "REST", "Unity": "Unity"}
# One-letter or tiny names: only counted inside a list, such as "Python, Go, Rust".
LISTED = {"Golang": "Go", "R": "R", "C": "C"}

_L, _R = r"(?<![A-Za-z0-9+#.@/_-])", r"(?![A-Za-z0-9+#@_]|-[a-z]|\.[a-z])"
_alias = {}
for _name, _others in VOCAB.items():
    for _a in [_name, *_others]:
        _alias[_a.lower()] = _name
_any = re.compile(r"(?<![A-Za-z0-9+#.@_-])(" + "|".join(re.escape(a) for a in sorted(_alias, key=len, reverse=True)) + ")" + _R, re.I)
_cased = [(n, re.compile(_L + "(?:" + p + ")" + _R)) for n, p in CASED.items()]
_listed = [(n, re.compile(r"(?:[,/(:•|]\s*|\b(?:in|with|using|and|or)\s)" + p + r"(?=\s*[,/);|]|\s+(?:and|or)\b|\s*$)", re.M))
           for n, p in LISTED.items()]


def find(text: str) -> list[str]:
    found = {}
    for m in _any.finditer(text):
        found.setdefault(_alias[m.group(1).lower()], m.start())
    for name, rx in _cased + _listed:
        m = rx.search(text)
        if m:
            found.setdefault(name, m.start())
    return sorted(found, key=found.get)


def known(skill: str) -> bool:
    return skill.strip().lower() in _alias or skill.strip() in CASED or skill.strip() in LISTED


def canonical(skill: str) -> str:
    return _alias.get(skill.strip().lower(), skill.strip())


def mentions(text_lower: str, skill: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(skill.lower()) + r"(?![a-z0-9])", text_lower) is not None
