import json
import argparse
from typing import Set, Dict, List
from src.auxiliary.utils import parseFileName
from src.debugger import debugger

def load_json_file(filepath: str):
    data = None
    with open(filepath, 'r', encoding='utf-8') as f:
        data = json.load(f)
        f.close()
    return data

def extract_retrieved_question_ids(retr_inter_data: List[dict]) -> Dict[int, Set[str]]:
    """
    Extract question_ids from retrieval_results.json for each task
    Returns a dict mapping task_question_id -> set of retrieved skeleton keys
    """
    task_retrieved_skeletons = {}
    
    for task in retr_inter_data:
        task_qid = task["question_id"]
        retrieved_qids = set()
        
        # Extract filenames from retr_res_cache_list
        retr_res_cache_list = task["retr_res_cache_list"]
        cache_item = retr_res_cache_list[0]
        retr_res = cache_item["retr_res"]
        for res_item in retr_res:
            filename = res_item["filename"]
            try:
                qid = parseFileName(filename)
                retrieved_qids.add(qid)
            except ValueError as e:
                debugger.warning(f"Failed to parse filename {filename}: {e}")
        
        task_retrieved_skeletons[task_qid] = retrieved_qids
    
    return task_retrieved_skeletons


def build_qid_to_skeletons_mapping(bird_history_data: List[dict]) -> Dict[int, Set[str]]:
    qid_to_skeletons = {}
    
    for item in bird_history_data:
        history_knowledge = item["history_knowledge"]
        
        # For each skeleton key in history_knowledge
        for skeleton_key, qid_list in history_knowledge.items():
            # For each question_id in the list
            for qid in qid_list:
                if qid not in qid_to_skeletons:
                    qid_to_skeletons[qid] = set()
                qid_to_skeletons[qid].add(skeleton_key)
    
    return qid_to_skeletons


def calculate_metrics_per_task(
    task_qid: int,
    retrieved_qids: Set[int],
    qid_to_skeletons: Dict[int, Set[str]],
    bird_history_data: List[dict]
) -> tuple:
    """
    Calculate TP, FP, FN for a single task
    
    TP: Number of ground truth skeletons that were found (at least one retrieved qid matches)
    FP: Number of retrieved skeletons that are not in ground truth
    FN: Number of ground truth skeletons that were not found
    """
    # Find the ground truth entry for this task
    ground_truth_skeletons = set()
    for item in bird_history_data:
        if item["question_id"] == task_qid:
            ground_truth_skeletons = set(item["history_knowledge"].keys())
            break
    
    # Find which skeletons were retrieved
    retrieved_skeletons = set()
    for qid in retrieved_qids:
        if qid in qid_to_skeletons:
            retrieved_skeletons.update(qid_to_skeletons[qid])
        else:
            debugger.warning(f"Retrieved question_id {qid} not found in qid_to_skeletons mapping")
    
    # Calculate metrics
    tp = len(ground_truth_skeletons & retrieved_skeletons)  # Intersection
    fp = len(retrieved_skeletons - ground_truth_skeletons)  # Retrieved but not in GT
    fn = len(ground_truth_skeletons - retrieved_skeletons)  # In GT but not retrieved
    
    return tp, fp, fn, ground_truth_skeletons, retrieved_skeletons


def calculate_overall_metrics(
    retr_inter_data: List[dict],
    bird_history_data: List[dict]
) -> dict:
    # Step 1: Extract retrieved question_ids for each task
    task_retrieved_qids = extract_retrieved_question_ids(retr_inter_data)
    debugger.info(f"Found {len(task_retrieved_qids)} tasks with retrieval results")
    
    # Step 2: Build qid -> skeletons mapping
    qid_to_skeletons = build_qid_to_skeletons_mapping(bird_history_data)
    debugger.info(f"Built mapping for {len(qid_to_skeletons)} question_ids")
    
    # Step 3: Calculate metrics for each task
    debugger.info("Step 3: Calculating metrics for each task...")
    total_tp = 0
    total_fp = 0
    total_fn = 0
    
    task_details = []
    
    for task_qid, retrieved_qids in task_retrieved_qids.items():
        tp, fp, fn, gt_skeletons, retr_skeletons = calculate_metrics_per_task(
            task_qid, retrieved_qids, qid_to_skeletons, bird_history_data
        )
        
        total_tp += tp
        total_fp += fp
        total_fn += fn
        
        # Calculate per-task metrics
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0
        
        task_details.append({
            "task_qid": task_qid,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "num_gt_skeletons": len(gt_skeletons),
            "num_retrieved_skeletons": len(retr_skeletons),
            "num_retrieved_qids": len(retrieved_qids)
        })
    
    # Step 4: Calculate overall metrics
    overall_precision = total_tp / (total_tp + total_fp) if (total_tp + total_fp) > 0 else 0
    overall_recall = total_tp / (total_tp + total_fn) if (total_tp + total_fn) > 0 else 0
    overall_f1 = 2 * overall_precision * overall_recall / (overall_precision + overall_recall) \
        if (overall_precision + overall_recall) > 0 else 0
    
    results = {
        "overall": {
            "total_tp": total_tp,
            "total_fp": total_fp,
            "total_fn": total_fn,
            "precision": overall_precision,
            "recall": overall_recall,
            "f1": overall_f1,
            "num_tasks": len(task_retrieved_qids)
        },
        "per_task": task_details
    }
    
    return results


def print_results(results: dict):
    """Print results in a readable format"""
    debugger.info("=" * 60)
    debugger.info("OVERALL METRICS")
    debugger.info("=" * 60)
    overall = results["overall"]
    debugger.info(f"Number of tasks: {overall['num_tasks']}")
    debugger.info(f"Total TP: {overall['total_tp']}")
    debugger.info(f"Total FP: {overall['total_fp']}")
    debugger.info(f"Total FN: {overall['total_fn']}")
    debugger.info(f"Precision: {overall['precision']:.4f}")
    debugger.info(f"Recall: {overall['recall']:.4f}")
    debugger.info(f"F1 Score: {overall['f1']:.4f}")
    debugger.info("=" * 60)
    
    # Print some example task details
    debugger.info("\nSample Task Details (first 10):")
    for task in results["per_task"][:10]:
        debugger.info(f"\nTask {task['task_qid']}:")
        debugger.info(f"  Retrieved QIDs: {task['num_retrieved_qids']}")
        debugger.info(f"  GT Skeletons: {task['num_gt_skeletons']}, Retrieved Skeletons: {task['num_retrieved_skeletons']}")
        debugger.info(f"  TP: {task['tp']}, FP: {task['fp']}, FN: {task['fn']}")
        debugger.info(f"  Precision: {task['precision']:.4f}, Recall: {task['recall']:.4f}, F1: {task['f1']:.4f}")


def main():
    # Parse command line arguments
    parser = argparse.ArgumentParser(description='Calculate retrieval metrics for bird history data')
    parser.add_argument('--retrieval-results', type=str, required=True,
                        help='Path to retrieval results JSON file')
    parser.add_argument('--bird-history', type=str, required=True,
                        help='Path to bird history JSON file')
    parser.add_argument('--output', type=str, required=True,
                        help='Path to output metrics JSON file')
    args = parser.parse_args()
    
    # Load data
    retr_inter_data = load_json_file(args.retrieval_results)
    bird_history_data = load_json_file(args.bird_history)
    debugger.info(f"Loaded {len(retr_inter_data)} tasks from {args.retrieval_results}")
    debugger.info(f"Loaded {len(bird_history_data)} entries from {args.bird_history}")
    
    # Filter out entries without history_knowledge
    original_bird_count = len(bird_history_data)
    bird_history_data_filtered = [
        item for item in bird_history_data 
        if "history_knowledge" in item and item["history_knowledge"]
    ]
    filtered_count = original_bird_count - len(bird_history_data_filtered)
    
    if filtered_count > 0:
        debugger.warning(f"Filtered out {filtered_count} questions without history_knowledge from {args.bird_history}")
    
    # Get valid question_ids
    valid_question_ids = {item["question_id"] for item in bird_history_data_filtered}
    
    # Filter retr_inter_data to only include valid question_ids
    pronoia_inter_data_filtered = [
        item for item in retr_inter_data 
        if item["question_id"] in valid_question_ids
    ]
    pronoia_filtered_count = len(retr_inter_data) - len(pronoia_inter_data_filtered)
    
    if pronoia_filtered_count > 0:
        debugger.warning(f"Filtered out {pronoia_filtered_count} tasks from {args.retrieval_results} due to missing history_knowledge")
    
    debugger.info(f"After filtering: {len(bird_history_data_filtered)} valid questions, {len(pronoia_inter_data_filtered)} valid tasks")
    
    # Calculate metrics
    results = calculate_overall_metrics(pronoia_inter_data_filtered, bird_history_data_filtered)
    
    # Print results
    print_results(results)
    
    # Save results to file
    with open(args.output, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    debugger.info(f"Results saved to {args.output}")


if __name__ == "__main__":
    main()
