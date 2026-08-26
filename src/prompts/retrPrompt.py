import json
import copy
from typing import Dict, List, Literal, Optional, Union, TypedDict, Tuple
from typeguard import typechecked

from ..auxiliary import constant as const
from ..auxiliary import dataType as dt
from ..auxiliary import utils as utils
from ..debugger import debugger

@typechecked
def filteredCandidatesNote() -> str:
    return f"""The items of "filtered_candidates" below should be reordered by the relevance (put the most relevant candidates first). If there are no relevant candidates, you should make "filtered_candidates" an empty list. You should try to avoid selecting semantically duplicate concepts (E.g. If query A has the concept A.X, A.Y, and query B has the concept B.Y, B.Z, and you only want to reuse the concept Y. In that case, you should only select either A.Y or B.Y, but not both)."""

@typechecked
def rerankQueryPrompt() -> str:
    # inst = f"""You are given some {const.PH_CANDIDATES} which consist of SQL code snippets enclosed in triple backticks and the natural language description. Retrieve semantically similar candidates that can help you build new SQL queries according to the given {const.PH_NLQ}"""
    inst = f"""Retrieve semantically similar text that can help you build SQL queries according to the given {const.PH_NLQ}."""
    return inst

@typechecked
def filterRerankQueryPrompt(nl_query: str, schema_str: str, candidates: Union[List[dt.SQLStmtKnow], List[dt.SQLStmtKnowV2]]) -> str:
    inst = f"""You are an expert in SQL who wants to reuse some code segments from existing SQL scripts to build new queries. You are given a **{const.PH_NLQ}**, **{const.PH_SCHEMAS}** and some **{const.PH_CANDIDATES}**. The explanation of each field in the **{const.PH_CANDIDATES}** is:
- sql: The SQL script
- filename: The filename of the SQL script
- nl_description: The natural language description of the SQL script
- concepts: A list of concepts. Each concept has an index, a name, a type ("relation", "calculation", "condition", "dimension", "output"), and a SQL substring to which the concept refers. The concepts serve as domain knowledge that is important for understanding/writing the SQL script, so even if you do not use the whole SQL script, you can still use some of the concepts.

You need to select relevant SQL scripts and/or relevant concepts from the following **{const.PH_CANDIDATES}**. Output in JSON format. {filteredCandidatesNote()}"""

    json_format = """## Output Format

```json
{
    "filtered_candidates": [
        {
            "filename": <String. The filename of the SQL candidate>,
            "use_all": <Bool. Whether to use the entire SQL script>,
            "indices": <List[int]. The list of concept indices that are relevant to the query. You can refer to the `idx` attribute of the each concept item. If use_all is True, this list should be empty.>
        },
        {...},
        ...
    ]
}
```"""
    # Shorten candidates to save tokens
    shorten_candidates = [{
        "sql": c["sql"],
        "filename": c["filename"],
        "nl_description": c["nl_description"],
        "concepts": [{
            "idx": c_cncpt["idx"],
            "name": c_cncpt["name"],
            "type": c_cncpt["type"],
            "sql_substring": c_cncpt["sql_substring"]
        } for c_cncpt in c["concepts"]]
    } for c in candidates]

    candidate_str: str = f"## {const.PH_CANDIDATES}\n\n```json\n" + json.dumps(shorten_candidates, indent=2, ensure_ascii=False) + "\n```"
    nl_query_str: str = f"## {const.PH_NLQ}\n\n{nl_query}"
    prompt_list: List[str] = [inst, json_format, nl_query_str, schema_str, candidate_str, "## Your output"]
    prompt = "\n\n".join(prompt_list)
    return prompt

@typechecked
def filterRerankQueryResp(txt: str) -> List[dt.FRQueryLLMResp]:
    final_res: List[dt.FRQueryLLMResp] = []
    resp: dict = json.loads(txt)
    filtered_candidates: Optional[List[dict]] = resp.get("filtered_candidates")
    if filtered_candidates is None:
        raise ValueError("[filterRerankQueryResp] Response does not contain 'filtered_candidates' field")
    
    for fc in filtered_candidates:
        fc_filename: Optional[str] = fc.get("filename")
        fc_use_all: Optional[bool] = fc.get("use_all")
        fc_indices: Optional[List[int]] = fc.get("indices")
        if fc_filename is None or fc_use_all is None or fc_indices is None:
            debugger.error("[filterRerankQueryResp] Filtered candidates do not contain all required fields: 'filename', 'use_all', and 'indices'")
            continue
        final_res.append(dt.FRQueryLLMResp(
            filename=fc_filename,
            use_all=fc_use_all,
            indices=fc_indices
        ))
    return final_res

@typechecked
def getKeywordsFromNLQPrompt(nl_query: str, schema_str: str) -> str:
    inst = f"""You are an expert SQL writer. Now you need to extract some keywords from the natural language query written by users: "{nl_query}". Focus on extracting meaningful phrases/concepts rather than individual words. For example, you can prioritize these types of phrases/concepts:
- Complete noun phrases
- Important conditions or constraints
- Key relationships between entities
- Specific measures or attributes
      
You should not extract more than 8 keywords, usually 1-5 keywords are enough. Output in JSON format like:"""

    json_format = """```json
{
    "keywords": <List[str]. The list of keywords extracted from the natural language query. Each keyword should be a single word or a short phrase.>
}
```"""
    prompt = f"{inst}\n\n{json_format}\n\n{schema_str}\n\n## Your output"
    return prompt

@typechecked
def getKeywordsFromNLQResp(txt: str) -> List[str]:
    response_json = json.loads(txt)
    keywords: Optional[List[str]] = response_json.get("keywords")
    if keywords is None:
        raise ValueError("[getKeywordsFromNLQResp] Response does not contain 'keywords' field")
    return keywords
