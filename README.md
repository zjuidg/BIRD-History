# BIRD-History: A Benchmark for History-Driven Text-to-SQL with Fine-Grained Knowledge Annotations

BIRD-History is a benchmark with 1,393 tasks across 11 databases for evaluating text-to-SQL systems on underspecified queries that require domain-specific knowledge. It tests systems' ability to leverage historical SQL query logs to resolve ambiguous natural language questions.

We also propose a plug-in retriever (as shown in the following figure) that extracts and reranks five types of knowledge from historical SQL scripts, seamlessly integrating into existing few-shot text-to-SQL pipelines.

<img src="./assets/SystemWorkflow_v1.svg" style="zoom:500%;" />

## Dataset Description

The benchmark dataset is located at `Dataset/bird_history.json`. Explanation of each field:
- `question_id`: A unique integer identifier for each task.
- `db_id`: The database ID.
- `question`: The natural language query.
- `SQL`: The ground-truth SQL query that correctly answers the question.
- `history_knowledge`: The external knowledge required to generate the target SQL query, while the corresponding value is a list of `question_id`s indicating which historical queries in BIRD dev set contain this knowledge.

We also provide `Dataset/bird_history_annotate.json` with the SQL clause that encodes the knowledge. The `question_id`, `db_id`, `question`, and `SQL` are the same as that of `Dataset/bird_history.json`, while `retr_ground_truth` is a list where each element has the following attributes:
- `idx`: The index in the `retr_ground_truth` array, always start from 0.
- `clause_puz`: The clause in the task SQL where the knowledge is located.
- `sql_substring_puz`: The SQL substring in the task SQL.
- `sql_substring_retr`: The SQL substring in one of the historical SQL in the BIRD dev set. Since there could be multiple historical SQL queries that contains the similar knowledge, we only show one example here for brevity.
- `question_id`: The question ID of the example historical query.


## Project Structure

```
BIRD-History/
├── main.py                         # Test script
├── requirements.txt                # Dependencies list
├── README.md
├── Dataset/
│   ├── bird_history.json           # Benchmark dataset
│   └── bird_history_annotate.json  # Benchmark dataset with detailed SQL clause annotation
├── RetrieveModel/                  # Retrieval models
│   └── ...                         # Pre-trained embedding models
├── src/
│   ├── dbApi.py                    # Database API interface
│   ├── debugger.py                 # Debugging tools
│   ├── retriever.py                # Core retrieval module
│   ├── auxiliary/
│   │   ├── constant.py             # Constants definition
│   │   ├── dataType.py             # Data types definition
│   │   └── utils.py                # Utility functions
│   ├── codeManager/
│   │   ├── knowMerge.py            # Knowledge merging
│   │   ├── scriptManager.py        # Script management
│   │   └── ...
│   ├── prompts/
│   │   ├── client.py               # LLM client
│   │   ├── extractNLKnow.py        # The prompt template for extracting knowledge in NL form
│   │   └── retrPrompt.py           # The prompt template for retrieval
```

## Getting Started

1. Install required packages:

```sh
# Require python >= 3.10
conda create -n bird-history python=3.10
conda activate bird-history
pip install -r requirements.txt

# If there is an error about twine. Like: `twine 4.0.2 requires importlib-metadata>=3.6, rfc3986>=1.4.0, rich>=12.0.0, which is not installed.` Try:
pip install --upgrade pip
pip install --upgrade twine
```

2. Download [BIRD development set](https://bird-bench.github.io/) and place the unzipped folder in `./Bird`, organizing the structure like:

```
Bird/
├── dev/
│   ├── dev_databases
│   ├── dev.json
...
```

3. Download the embedding model `all-mpnet-base-v2` to `./RetrieveModel`:

```sh
hf download sentence-transformers/all-mpnet-base-v2 --local-dir ./RetrieveModel/all-mpnet-base-v2`
```

4. Create a `.env` file in the root directory and configure your API keys. You can reference `.env_example` for the required format.

5. Preprocess the historical query file (BIRD dev set). This step will produce 6 files in `./Bird/knowledge_process` as an intermediate result:

- `LLMRespKnowledge_backup.json`: A backup of LLM responses for knowledge extraction
- `knowledge_base.json`: Extracted knowledge base in JSON format
- `knowledge_dict.json`: Knowledge base index
- `sentence_embeddings.npy`: Query-level (i.e., sentence-level) embedding vectors
- `phrase_embeddings.npy`: Component-level (i.e., phrase-level) embedding vectors
- `prompt&Resp.txt`: Log file of prompts and LLM responses during knowledge extraction

```sh
# If using Windows cmd
run_preprocess.cmd

# If using Linux sh
run_preprocess.sh
```

6. Run the retrieval process. This step will produce 2 files in `./Bird/retrieval_process`:

- `retrieval_results.json`: Retrieved historical knowledge for each task in BIRD-History
- `prompt&Resp.txt`: Log file of prompts and LLM responses during LLM filter and reranking

```sh
# If using Windows cmd
run_main.cmd

# If using Linux sh
run_main.sh
```

7. Evaluate the retrieval results. This step will output the final evaluation metrics `./Bird/retrieval_process/retrieval_metrics.json`:

```sh
# If using Windows cmd
run_eval.cmd

# If using Linux sh
run_eval.sh
```