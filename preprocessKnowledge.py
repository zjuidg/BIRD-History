import json
import copy
import argparse
from tqdm import tqdm
from pathlib import Path
from dotenv import load_dotenv
from typeguard import typechecked
from typing import Optional, Tuple, List, Dict, Any, Literal, Set, Union

from src.dbApi import DBApi
from src.codeManager.scriptManager import ScriptManager
import src.codeManager.knowMerge as km
from src.retriever import CodeRetriever
from src.prompts.client import LLMClient
from src.debugger import debugger
import src.auxiliary.constant as const
import src.auxiliary.dataType as dt
import src.auxiliary.utils as utils

def extractAllKnowledge(option: Literal["i", "c"], sql_statements: List[dt.QueryInfo], db_descrips: Dict[str, List[dt.TableDescrip]], debug_folder_path: str, llm_model: str) -> Dict[Literal["sql_statements"], List[dt.SQLStmtKnow]]:
    client = LLMClient()
    client.changeModelName(llm_model)
    res: Dict[Literal["sql_statements"], List[dt.SQLStmtKnow]] = {
        "sql_statements": []
    }
    Path(debug_folder_path).mkdir(parents=True, exist_ok=True)
    debugFile = str(Path(debug_folder_path, "LLMRespKnowledge_backup.json"))
    if option == "c":
        if Path(debugFile).exists():
            with open(debugFile, 'r', encoding='utf-8') as f:
                res = json.load(f)
                f.close()
            debugger.info(f"[extractAllKnowledge] Continuing knowledge extraction from existing debug file: {debugFile}")
        else:
            raise RuntimeError(f"[extractAllKnowledge] Debug file {debugFile} does not exist.")
    else:
        debugger.info(f"[extractAllKnowledge] Initializing new knowledge extraction, debug file: {debugFile}")
    for ss in tqdm(sql_statements, desc="Extracting knowledge for SQL statements"):
        if option == "c" and utils.findInArray(res["sql_statements"], "filename", ss["filename"]):
            continue
        formatted = utils.formatSQLStr(ss["content"], pretty=False)
        db_descrips_use: List[dt.TableDescrip] = db_descrips[ss["db_id"]]
        resp = client.extractKnowledge(formatted, db_descrips_use, ss["parsed_cncpts"], debug_folder_path)
        res_stmt = dt.SQLStmtKnow(
            sql=formatted,
            filename=ss["filename"],
            db_id=ss["db_id"],
            **resp
        )
        res["sql_statements"].append(res_stmt)
        # Write to file in time
        with open(debugFile, 'w', encoding='utf-8') as f:
            json.dump(res, f, indent=4, ensure_ascii=False)
            f.close()
    return res

@typechecked
def extractKnowledgeWrapper(know_base_path: str, process_folder: str, databases_path: str, history_file: str, llm_model: str, mode: Literal["i", "c"]) -> None:
    db_infos: List[dt.DBInfo] = DBApi.listDB(databases_path)
    db_descrips_dict: Dict[str, List[dt.TableDescrip]] = {}
    db_schemas: Dict[str, Dict[str, dt.TableLvProfile]] = {}

    for db_info in tqdm(db_infos, desc="Processing databases"):
        db_api = DBApi()
        db_api.setDBPath(db_info["db_filepath"])
        db_schemas[db_info["name"]] = db_api.getOriginSchema()
        db_descrips_dict[db_info["name"]] = db_api.getAllDescriptions()

    manager = ScriptManager(enable_debug=False)
    manager.loadHistoryFile(history_file)
    manager.parseAllQueryConcepts(parse_in_order=True)
    know: Dict[Literal["sql_statements"], List[dt.SQLStmtKnow]] = extractAllKnowledge(mode, copy.deepcopy(manager.queries), db_descrips_dict, process_folder, llm_model)
    km.saveLLMRespKnowFileV2(know, db_schemas, know_base_path, reorder=True)
    
@typechecked
def encodeKnow(know_folder: str, retr_model_path: str):
    code_retr = CodeRetriever(retr_model_path)
    know: List[dt.SQLStmtKnowV2] = km.readLLMRespKnowledgeFileV2(know_folder)
    know_dict: dt.KnowledgeDict = km.buildKnowledgeDict(know)
    km.saveKnowledgeDict(know_dict, know_folder)
    code_retr.encodeQuery(know_dict)
    code_retr.saveEmbeddings(know_folder)

if __name__ == "__main__":
    load_dotenv()
    
    parser = argparse.ArgumentParser(description="Extract knowledge using LLM")
    parser.add_argument("know_base_path", type=str, help="Path to the knowledge base file")
    parser.add_argument("--databases-path", type=str, required=True, help="Path to the development databases")
    parser.add_argument("--history-file", type=str, required=True, help="Path to the history file containing SQL queries")
    parser.add_argument("--process-folder", type=str, required=True, help="Path to the folder containing cached intermediate results")
    parser.add_argument("--retrieval-model", type=str, default="./RetrieveModel/all-mpnet-base-v2", help="Path to the retrieval model for encoding knowledge")
    parser.add_argument("--llm-model", type=str, default="qwen-plus", help="LLM model name to use for knowledge extraction")
    parser.add_argument("--mode", type=str, choices=["i", "c"], required=True, help="Extraction mode: 'i' for initializing a new knowledge base, 'c' for continuing to build upon an existing knowledge base")
    args = parser.parse_args()
    extractKnowledgeWrapper(args.know_base_path, args.process_folder, args.databases_path, args.history_file, args.llm_model, args.mode)
    encodeKnow(args.process_folder, args.retrieval_model)