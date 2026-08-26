# Constants for the LLMs
MAX_CPU_COUNT = 8
DB_API_TIMEOUT = 120  # seconds

# Paths
DB_ROOT = "./Bird/dev/dev_databases"
SCRIPT_FILE = "Bird-Scripts.json"
ST_MODEL_DIR = "./RetrieveModel"
DFT_DBG_FOLDER = "./"

# Placeholder for prompts
PH_SQL = "SQL script"
PH_NLQ = "Natural language query"
PH_SCHEMAS = "Schemas"
PH_CONCEPTS = "Concepts"
PH_CANDIDATES = "Candidates"
PH_ANNOTATIONS = "Annotations"
PH_SUBQUERY = "Subquery"
PH_DOWNSTREAM_SUBQUERIES = "Downstream Subqueries"
PH_DELETED_ANNOTATIONS = "Deleted Annotations"
PH_YOUR_OUTPUT = "Your output"

# Debug SQL snippets
LIMIT_NUM = 50 # Show only the first 50 items
DATA_TYPE_MAP = {
	"NULL": "categorical",
	"INTEGER": "numerical",
	"REAL": "numerical",
	"TEXT": "categorical",
	"BLOB": "unknown",
	"DATE": "categorical"
}

# RAG
TOP_N = 5
EMBEDDING_MODEL = "local_all-MiniLM-L6-v2" # "all-mpnet-base-v2" # 'local_all-MiniLM-L6-v2'

# Query name
MAIN_QUERY = "main query"
