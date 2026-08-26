import json
import copy
import argparse
import traceback
from tqdm import tqdm
from pathlib import Path
from typing import List, Dict, Any, Tuple, Literal, Set, Optional, Union
from typeguard import typechecked
from dotenv import load_dotenv

from src.auxiliary import dataType as dt
from src.auxiliary import utils
from src.prompts.client import LLMClient
from src.retriever import CodeRetriever, retrievalCore
from src.dbApi import DBApi
from src.debugger import debugger

@typechecked
def loadTestData(test_file_path: str) -> List[dt.BirdHistoryItem]:
    with open(test_file_path, 'r', encoding='utf-8') as f:
        puzzles = json.load(f)
        f.close()
    return puzzles

@typechecked
def getAvailableDBDescrips(databases_path: str) -> Dict[str, List[dt.TableDescrip]]:
    db_infos: List[dt.DBInfo] = DBApi.listDB(databases_path)
    db_descrips_dict: Dict[str, List[dt.TableDescrip]] = {}
    for db_info in tqdm(db_infos, desc="Loading DB descriptions"):
        db_api = DBApi()
        db_api.setDBPath(db_info["db_filepath"])
        db_descrips_dict[db_info["name"]] = db_api.getAllDescriptions()
    return db_descrips_dict

@typechecked
def configsMatch(cfg1: dt.ModuleConfig, cfg2: dt.ModuleConfig) -> bool:
    """Check if two ModuleConfig objects are identical. We ignore debug_folder field."""
    return (cfg1["kw_ext"] == cfg2["kw_ext"] and 
            cfg1["ori_nlq"] == cfg2["ori_nlq"] and 
            cfg1["top_n"] == cfg2["top_n"] and
            cfg1["sim_thres"] == cfg2["sim_thres"] and
            cfg1["retrieval_model_name"] == cfg2["retrieval_model_name"] and
            cfg1["rerank_model_name"] == cfg2["rerank_model_name"] and
            cfg1["output_fullsql_only"] == cfg2["output_fullsql_only"] and
            cfg1["consider_skeleton"] == cfg2["consider_skeleton"])

@typechecked
def loadRetrInterRes(inter_res_file: Path) -> Dict[int, dt.RetrInterRes]:
    """Load intermediate results from JSON file"""
    inter_results: Dict[int, dt.RetrInterRes] = {}
    if inter_res_file.exists():
        debugger.info(f"[loadRetrInterRes] Loading existing intermediate results from {inter_res_file.as_posix()}")
        with open(inter_res_file, 'r', encoding='utf-8') as f:
            inter_data = json.load(f)
            inter_results = {item["question_id"]: dt.RetrInterRes(item) for item in inter_data}
    else:
        debugger.info(f"[loadRetrInterRes] No existing intermediate results found. Starting from scratch.")
    return inter_results

@typechecked
def saveRetrInterRes(inter_results_map: Dict[int, dt.RetrInterRes], inter_res_file: Path) -> None:
    """Save intermediate results to JSON file"""
    with open(inter_res_file, 'w', encoding='utf-8') as f:
        json.dump(list(inter_results_map.values()), f, indent=4, ensure_ascii=False)
        f.close()    

@typechecked
def prepareRetrInterRes(puzzles: List[dt.BirdHistoryItem], all_db_descrips: Dict[str, List[dt.TableDescrip]], output_file_path: str, model_name: str, cfg: dt.ModuleConfig) -> Dict[int, dt.RetrInterRes]:
    """
    Prepare intermediate results for retrieval, including keyword extraction and cached retrieval results.
    Loads existing results and updates based on the configuration.
    """
    inter_res_file = Path(output_file_path)    
    inter_results = loadRetrInterRes(inter_res_file)
    client = LLMClient()
    client.changeModelName(model_name)
    debugger.info(f"[prepareRetrInterRes] Starting preprocessing for {len(puzzles)} puzzles")
    
    for puz in puzzles:
        question_id = puz["question_id"]        
        if question_id not in inter_results:
            inter_results[question_id] = dt.RetrInterRes(
                question_id=question_id,
                db_id=puz["db_id"],
                question=puz["question"],
                kwext_res=None,
                retr_res_cache_list=None
            )
        
        current_item: dt.RetrInterRes = inter_results[question_id]
        needs_save: bool = False
        
        # Process keyword extraction if needed
        if cfg["kw_ext"] and current_item["kwext_res"] is None:
            try:
                db_descrips: List[dt.TableDescrip] = all_db_descrips[puz["db_id"]]
                current_item["kwext_res"] = client.getKeywordsFromNLQ(puz["question"], db_descrips, cfg["debug_folder"])
                needs_save = True
            except Exception as e:
                debugger.error(f"[prepareRetrInterRes] Error in keyword extraction for puzzle {question_id}: {e}\n{traceback.format_exc()}")
                continue
        
        # Save after each successful processing
        if needs_save:
            saveRetrInterRes(inter_results, inter_res_file)
    
    debugger.info(f"[prepareRetrInterRes] Preprocessing completed. Total puzzles: {len(inter_results)}")
    return inter_results

@typechecked
def getCachedRetrRes(inter_res: Optional[dt.RetrInterRes], cfg: dt.ModuleConfig, question_id: int) -> Tuple[Union[List[dt.FRQueryLLMResp], List[dt.RerankRec], None], Dict[str, Any]]:
    cached_retr_res: Union[List[dt.FRQueryLLMResp], List[dt.RerankRec], None] = None
    cached_details: Dict[str, Any] = {}
    if inter_res and inter_res["retr_res_cache_list"]:
        for cache_item in inter_res["retr_res_cache_list"]:
            if configsMatch(cache_item["cfg"], cfg):
                cached_retr_res = cache_item["retr_res"]
                cached_details = cache_item["module_detail"]
                debugger.info(f"[testModules] Using cached retr_res for puzzle {question_id} with matching cfg")
                break
    return cached_retr_res, cached_details

@typechecked
def retrievalWrapper(puzzles: List[dt.BirdHistoryItem], all_db_descrips: Dict[str, List[dt.TableDescrip]], output_file_path: str, cfg: dt.ModuleConfig, know_folder: str, inter_results_map: Optional[Dict[int, dt.RetrInterRes]] = None) -> None:
    inter_res_file = Path(output_file_path)
    
    # Load or initialize intermediate results for caching
    if inter_results_map is None:
        inter_results_map = loadRetrInterRes(inter_res_file)
    
    debugger.info(f"[retrievalWrapper] Starting retrieval-only mode for {len(puzzles)} puzzles")
    processed_count = 0
    cached_count = 0
    code_retr = CodeRetriever(cfg["retrieval_model_name"]) # To avoid re-initialize and repeatedly load embedding models
    client = LLMClient()
    client.changeModelName(cfg["rerank_model_name"])
    
    for puz in puzzles:
        # Get intermediate results for this puzzle
        inter_res = inter_results_map.get(puz["question_id"]) if inter_results_map else None
        kwext_res: Optional[List[str]] = inter_res["kwext_res"] if inter_res else None
        
        # Check cache for retr_res with matching cfg
        retr_res, details = getCachedRetrRes(inter_res, cfg, puz["question_id"])
        
        # If not cached, perform retrieval
        if retr_res is None:
            try:
                db_descrips: List[dt.TableDescrip] = all_db_descrips[puz["db_id"]]
                retr_res, details = retrievalCore(puz["db_id"], puz["question"], db_descrips, cfg, kwext_res, know_folder, code_retr, client)
                
                # Save to cache
                if inter_res:
                    if inter_res["retr_res_cache_list"] is None:
                        inter_res["retr_res_cache_list"] = []
                    
                    # Add new cache item
                    new_cache_item = dt.RetrResCacheItem(
                        cfg=copy.deepcopy(cfg),
                        retr_res=retr_res,
                        module_detail=details
                    )
                    inter_res["retr_res_cache_list"].append(new_cache_item)
                    
                    # Save updated cache to file
                    if inter_results_map:
                        saveRetrInterRes(inter_results_map, inter_res_file)
                        debugger.info(f"[retrievalWrapper] Saved retr_res and module_detail to cache for puzzle {puz['question_id']}")
                
                processed_count += 1
            except Exception as e:
                debugger.error(f"[retrievalWrapper] Error during retrieval for puzzle id {puz['question_id']}: {e}\n{traceback.format_exc()}")
                continue
        else:
            cached_count += 1
    
    debugger.info(f"[retrievalWrapper] Completed. Processed: {processed_count}, Already cached: {cached_count}, Total: {len(puzzles)}")


if __name__ == "__main__":
    load_dotenv()
    parser = argparse.ArgumentParser(description='SQL Puzzle Benchmarking and Creation')
    parser.add_argument("test_file_path", help='Path to the test file (JSON format)')
    parser.add_argument("output_file_path", help='Path to the output benchmark file (JSON format)')
    parser.add_argument('-m', '--module', nargs='*', choices=["kw_ext", "ori_nlq"], default=[], help='Modules to enable: "kw_ext", "ori_nlq". Can specify multiple or none.')
    parser.add_argument('-b', '--benchmark-type', choices=['i', 'c'], default="c", help='"i" for creating a new benchmark file, "c" for continuing the most recent benchmark file')
    parser.add_argument("--databases-path", type=str, required=True, help="Path to the development databases")
    parser.add_argument("--rerank-model-name", type=str, default="qwen-plus", help="Retriever model name to use (default: qwen-plus)")
    parser.add_argument("--retrieval-model-name", type=str, default="./RetrieveModel/all-mpnet-base-v2", help="Path to the retrieval model for encoding knowledge")
    parser.add_argument("--top-n", type=int, default=10, help="Number of top documents to retrieve during RAG")
    parser.add_argument("--sim-thres", type=float, default=0.0, help="Similarity threshold for retrieval stage")
    parser.add_argument("--debug-folder", type=str, required=True, help="Path to the debug folder for intermediate results")
    parser.add_argument("--know-folder", type=str, required=True, help="Folder path for external knowledge")
    parser.add_argument("--output-fullsql-only", action='store_true', help="Whether to output only the full SQL without intermediate steps")
    parser.add_argument("--consider-skeleton", action='store_true', help="Whether to consider skeleton SQL during processing")
    args = parser.parse_args()

    cfg = dt.ModuleConfig(
        retrieval_model_name=args.retrieval_model_name,
        rerank_model_name=args.rerank_model_name,
        output_fullsql_only=args.output_fullsql_only,
        consider_skeleton=args.consider_skeleton,
        debug_folder=args.debug_folder,
        kw_ext="kw_ext" in args.module,
        ori_nlq="ori_nlq" in args.module,
        top_n=args.top_n,
        sim_thres=args.sim_thres
    )
    debugger.info(f"Starting module testing with config:\n{json.dumps(cfg, indent=2)}")

    puzzles = loadTestData(args.test_file_path)
    all_db_descrips: Dict[str, List[dt.TableDescrip]] = getAvailableDBDescrips(args.databases_path)

    # Prepare intermediate results (kwext and cached retrieval results)
    inter_results_map: Optional[Dict[int, dt.RetrInterRes]] = None
    if cfg["kw_ext"]:
        inter_results_map = prepareRetrInterRes(puzzles, all_db_descrips, args.output_file_path, args.rerank_model_name, cfg)

    retrievalWrapper(puzzles, all_db_descrips, args.output_file_path, cfg, args.know_folder, inter_results_map)
    