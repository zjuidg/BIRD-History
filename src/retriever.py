import traceback
import numpy as np
from typing import List, Optional, Dict, Any, Literal, Set, Tuple, Union
from typeguard import typechecked
from pathlib import Path

from .prompts.client import LLMClient
from .dbApi import DBApi
from .codeManager import knowMerge as km
from .debugger import debugger
from .auxiliary import constant as const
from .auxiliary import dataType as dt
from .auxiliary import utils as utils

# Global variables for lazy loading
SentenceTransformer = None
cosine_similarity = None

@typechecked
def _load_dependencies():
    """Lazy load dependencies"""
    global SentenceTransformer, cosine_similarity
    if SentenceTransformer is None:
        debugger.info("Loading SentenceTransformer...")
        from sentence_transformers import SentenceTransformer as ST
        SentenceTransformer = ST
    if cosine_similarity is None:
        debugger.info("Loading cosine_similarity...")
        from sklearn.metrics.pairwise import cosine_similarity as cs
        cosine_similarity = cs

@typechecked
class CodeRetriever:
    def __init__(self, model_path: str):
        debugger.info(f"Initializing SentenceTransformer model '{model_path}' ...")
        _load_dependencies()
        self.model = SentenceTransformer(model_path)
        self.sentence_embed: Optional[np.ndarray] = None
        self.phrase_embed: Optional[np.ndarray] = None
        debugger.info("SentenceTransformer Model initialized successfully.")

    def encodeQuery(self, know_dict: dt.KnowledgeDict) -> None:
        debugger.info("[encodeQuery] Computing new embeddings for concepts...")
        sentences: List[str] = know_dict["sentence_lv_keys"]
        phrases: List[str] = know_dict["phrase_lv_keys"]

        self.sentence_embed = self.model.encode(sentences, show_progress_bar=True)
        self.phrase_embed = self.model.encode(phrases, show_progress_bar=True)

        debugger.info(f"[encodeQuery] Computed embeddings shape:\nSentence: {self.sentence_embed.shape}\nPhrase: {self.phrase_embed.shape}")

    def loadEmbeddings(self, know_folder_path: str) -> None:
        sen_path = Path(know_folder_path, f'sentence_embeddings.npy')
        phrase_path = Path(know_folder_path, f'phrase_embeddings.npy')
        self.sentence_embed = np.load(sen_path)
        self.phrase_embed = np.load(phrase_path)

    def saveEmbeddings(self, know_folder_path: str) -> None:
        if self.sentence_embed is None or self.phrase_embed is None:
            raise ValueError("[saveEmbeddings] Embeddings not computed yet.")

        sen_path = Path(know_folder_path, f'sentence_embeddings.npy')
        phrase_path = Path(know_folder_path, f'phrase_embeddings.npy')
        np.save(sen_path, self.sentence_embed)
        np.save(phrase_path, self.phrase_embed)
        debugger.info(f"[saveEmbeddings] Saved sentence embeddings to {sen_path} and phrase embeddings to {phrase_path}")
    
    def retrieveForSentence_v2(
        self,
        sentences: List[str],
        know_base: Union[List[dt.SQLStmtKnow], List[dt.SQLStmtKnowV2]],
        db_id: str,
        know_dict: dt.KnowledgeDict,
        top_n: int,
        oversample_k: int = 20,
        merge_strategy: Literal['CombSUM', 'CombMNZ', 'CombMAX', 'RRF'] = 'CombSUM',
        sentence_labels: Optional[List[str]] = None,
        sim_thres: float = 0.0
    ) -> Tuple[List[str], Dict[str, List[str]]]:
        """
        Retrieve filenames using multiple sentences with score merging and label tracking.
        
        Args:
            sentences: List of sentences to search for
            know_dict: Knowledge dictionary containing sentence-level information
            top_n: Number of top filenames to return
            oversample_k: Number of candidates to retrieve for each sentence (default: 20)
            merge_strategy: Score merging strategy - 'CombSUM', 'CombMNZ', 'CombMAX', or 'RRF' (default: 'CombSUM')
            sentence_labels: Optional labels for each sentence to track their sources (e.g., 'ori_nlq')
            sim_thres: Minimum similarity threshold (default: 0.0)
        
        Returns:
            Tuple of:
            - List of top-n filenames ordered by merged scores
            - Dict mapping each label to the list of filenames retrieved by sentences with that label
        """
        # Initialize sentence labels if not provided
        if sentence_labels is None:
            sentence_labels = ['default'] * len(sentences)
        
        # Dictionary to store filename -> (total_score, num_sentences_matched, max_score)
        filename_scores: Dict[str, Dict[str, float]] = {}
        
        # Dictionary to store label -> set of filenames retrieved by that label
        label_filenames: Dict[str, Set[str]] = {}
        
        # For RRF: store ranked lists for each sentence
        ranked_lists: List[List[str]] = []
        
        for i, sentence in enumerate(sentences):
            label = sentence_labels[i]
            if label not in label_filenames:
                label_filenames[label] = set()
            
            # Semantic search for this sentence
            query_embedding = self.model.encode([sentence], show_progress_bar=True)[0]
            sim_scores = cosine_similarity([query_embedding], self.sentence_embed)[0]
            
            # Get top candidates
            semantic_candidates = np.argsort(-sim_scores)
            
            # Collect filename scores for this sentence
            sentence_filename_scores: Dict[str, float] = {}
            filenames_found = 0
            
            for idx in semantic_candidates:
                if filenames_found >= oversample_k:
                    break
                    
                sen_key: str = know_dict['sentence_lv_keys'][idx]
                sen_know_dict_idx: List[dt.KnowledgeDictIdx] = know_dict['sentence_lv'][sen_key]
                
                for skdi in sen_know_dict_idx:
                    filename = skdi['filename']
                    score = float(sim_scores[idx])
                    if not utils.checkValidDB(know_base, db_id, filename):
                        continue
                    
                    # Apply similarity threshold
                    if score < sim_thres:
                        continue
                    
                    # Store the score for this filename for this sentence
                    if filename not in sentence_filename_scores:
                        sentence_filename_scores[filename] = score
                        filenames_found += 1
                        # Track this filename for the current label
                        label_filenames[label].add(filename)
                        # debugger.info(f"""[CodeRetriever.retrieveForSentence_v2] Sentence (label: {label}): Found "{filename}" with score {score:.4f}""")
                        
                        if filenames_found >= oversample_k:
                            break
            
            # For RRF: create ranked list for this sentence
            if merge_strategy == 'RRF':
                # Sort by score descending
                ranked_list = sorted(sentence_filename_scores.items(), key=lambda x: x[1], reverse=True)
                ranked_filenames = [fn for fn, _ in ranked_list]
                ranked_lists.append(ranked_filenames)
            else:
                # Merge scores into global filename_scores
                for filename, score in sentence_filename_scores.items():
                    if filename not in filename_scores:
                        filename_scores[filename] = {'sum': 0.0, 'count': 0, 'max': 0.0}
                    
                    filename_scores[filename]['sum'] += score
                    filename_scores[filename]['count'] += 1
                    filename_scores[filename]['max'] = max(filename_scores[filename]['max'], score)
        
        # Merge scores and rank filenames
        if merge_strategy == 'RRF':
            filtered_filenames = CodeRetriever.reciprocalRankFusion(ranked_lists, top_n)
        else:
            filtered_filenames = CodeRetriever._merge_and_rank_scores(
                filename_scores, merge_strategy, top_n, 'CodeRetriever.retrieveForSentence_v2'
            )
        
        # Convert sets to lists and filter to only include filenames in top-n results
        filtered_filenames_set = set(filtered_filenames)
        label_filenames_list = {
            label: [fn for fn in filenames if fn in filtered_filenames_set]
            for label, filenames in label_filenames.items()
        }
        
        # debugger.info(f"[CodeRetriever.retrieveForSentence_v2] Returning top {len(filtered_filenames)} filenames using {merge_strategy} strategy")
        debugger.info(f"[CodeRetriever.retrieveForSentence_v2] Label breakdown in top-{top_n}: {dict((k, len(v)) for k, v in label_filenames_list.items())}")
        
        return filtered_filenames, label_filenames_list
    
    def retrieveForPhrase_v1(self, keywords: List[str], know_base: Union[List[dt.SQLStmtKnow], List[dt.SQLStmtKnowV2]], db_id: str, know_dict: dt.KnowledgeDict, top_n: int, sim_thres: float = 0.0) -> Tuple[List[str], Dict[str, List[str]]]:
        """
        Retrieve filenames using keywords, ensuring each keyword retrieves top_n filenames independently.
        
        Args:
            keywords: List of keywords to search for
            know_dict: Knowledge dictionary containing phrase-level information
            top_n: Number of top filenames each keyword should retrieve independently
            sim_thres: Minimum similarity threshold (default: 0.0)
        
        Returns:
            Tuple of:
            - List of all unique filenames after deduplication
            - Dict mapping 'kw_ext' to the list of filenames
        """
        # Semantic search on keywords
        keywords_embeddings = self.model.encode(keywords, show_progress_bar=True)
        all_filenames_set: Set[str] = set()

        for i, kw in enumerate(keywords):
            # Keep two-dimensional shape of query_embedding
            query_embedding = keywords_embeddings[i:i+1]
            sim_scores = cosine_similarity(query_embedding, self.phrase_embed)[0]
            # Get top candidates
            semantic_candidates = np.argsort(-sim_scores)

            # Each keyword retrieves top_n filenames independently
            kw_filenames_count = 0
            for idx in semantic_candidates:
                if kw_filenames_count >= top_n:
                    break
                    
                phr_key: str = know_dict["phrase_lv_keys"][idx]  # Get the phrase key
                phr_know_dict_idx: List[dt.KnowledgeDictIdx] = know_dict["phrase_lv"][phr_key]
                for pkdi in phr_know_dict_idx:
                    if kw_filenames_count >= top_n:
                        break
                    if not utils.checkValidDB(know_base, db_id, pkdi['filename']):
                        continue
                    
                    # Apply similarity threshold
                    score = float(sim_scores[idx])
                    if score < sim_thres:
                        continue
                    
                    all_filenames_set.add(pkdi['filename'])
                    # debugger.info(f"""[CodeRetriever.retrieveForPhrase_v1] Checking candidate "{pkdi['filename']}" for keyword "{kw}": The score is {score:.4f}""")
                    kw_filenames_count += 1

        all_filenames = list(all_filenames_set)
        label_filenames_list: Dict[str, List[str]] = {'kw_ext': all_filenames.copy()}

        return all_filenames, label_filenames_list
    
    @staticmethod
    def reciprocalRankFusion(
        ranked_lists: List[List[str]],
        top_n: int,
        k: int = 60
    ) -> List[str]:
        """
        Reciprocal Rank Fusion (RRF) to merge multiple ranked lists.
        RRF formula: score = 1 / (k + rank)
        
        Args:
            ranked_lists: List of ranked filename lists (each list should be ordered by relevance)
            top_n: Number of top filenames to return
            k: RRF constant (default: 60)
        
        Returns:
            List of top-n filenames after RRF fusion, ordered by RRF score
        """
        # Dictionary to store filename -> RRF score
        rrf_scores: Dict[str, float] = {}
        
        for ranked_list in ranked_lists:
            for rank, filename in enumerate(ranked_list, start=1):
                if filename not in rrf_scores:
                    rrf_scores[filename] = 0.0
                rrf_scores[filename] += 1.0 / (k + rank)
        
        # Sort by RRF score (descending) and take top-n
        sorted_filenames = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)
        result = [filename for filename, _ in sorted_filenames[:top_n]]
        
        debugger.info(f"[CodeRetriever.reciprocalRankFusion] RRF merged {len(ranked_lists)} lists into top {len(result)} filenames")
        debugger.info(f"[CodeRetriever.reciprocalRankFusion] Top 5 RRF scores: {sorted_filenames[:5]}")
        
        return result
    
    @staticmethod
    def _merge_and_rank_scores(
        filename_scores: Dict[str, Dict[str, float]],
        merge_strategy: Literal['CombSUM', 'CombMNZ', 'CombMAX'],
        top_n: int,
        log_prefix: str
    ) -> List[str]:
        """
        Helper method to merge scores and rank filenames.
        
        Args:
            filename_scores: Dict mapping filename to score info (with 'sum', 'count', and 'max' keys)
            merge_strategy: Score merging strategy - 'CombSUM', 'CombMNZ', or 'CombMAX'
            top_n: Number of top filenames to return
            log_prefix: Prefix for debug log messages
        
        Returns:
            List of top-n filenames ordered by merged scores
        """
        # Calculate final scores based on merge strategy
        final_scores: List[Tuple[str, float]] = []
        
        for filename, score_info in filename_scores.items():
            if merge_strategy == 'CombSUM':
                # CombSUM: sum of all scores
                final_score = score_info['sum']
            elif merge_strategy == 'CombMNZ':
                # CombMNZ: sum of scores * number of queries that matched
                final_score = score_info['sum'] * score_info['count']
            elif merge_strategy == 'CombMAX':
                # CombMAX: maximum score across all queries
                final_score = score_info['max']
            else:
                raise ValueError(f"Unknown merge strategy: {merge_strategy}")
            
            final_scores.append((filename, final_score))
            debugger.info(f"""[{log_prefix}] {merge_strategy} - "{filename}": score={final_score:.4f} (sum={score_info['sum']:.4f}, count={score_info['count']}, max={score_info.get('max', 0.0):.4f})""")
        
        # Sort by final score (descending) and take top-n
        final_scores.sort(key=lambda x: x[1], reverse=True)
        filtered_filenames = [filename for filename, _ in final_scores[:top_n]]
        
        return filtered_filenames

@typechecked
def collectKeywordsAndSentences(
    module_cfg: dt.ModuleConfig,
    nl_query: str,
    kwext_res: Optional[List[str]]
) -> Tuple[List[str], List[str], List[str], List[str]]:
    """
    Collect keywords and sentences from different modules.
    Returns: (all_keywords, keyword_labels, all_sentences, sentence_labels)
    """
    all_keywords: List[str] = []
    keyword_labels: List[str] = []
    all_sentences: List[str] = []
    sentence_labels: List[str] = []
    
    # Keyword extraction module
    if module_cfg["kw_ext"]:
        if kwext_res is None:
            raise ValueError("Keyword Extraction module is enabled but no precomputed keywords are provided.")
        if len(kwext_res) > 0:
            all_keywords.extend(kwext_res)
            keyword_labels.extend(['kw_ext'] * len(kwext_res))
    
    # Original NL query module
    if module_cfg["ori_nlq"]:
        all_sentences.append(nl_query)
        sentence_labels.append('ori_nlq')
    
    return all_keywords, keyword_labels, all_sentences, sentence_labels

@typechecked
def performRetrieval(
    code_retr: CodeRetriever,
    db_id: str,
    all_keywords: List[str],
    all_sentences: List[str],
    sentence_labels: List[str],
    know_base: List[dt.SQLStmtKnowV2],
    know_dict: dt.KnowledgeDict,
    base_top_n: int,
    has_sentence: bool,
    has_phrase: bool,
    sim_thres: float
) -> Tuple[List[str], List[str], List[str]]:
    """
    Perform phrase-level and sentence-level retrieval.
    Returns: (all_filenames, phr_filenames_kw_ext, sen_filenames_kw_ext)
    """
    is_mix = has_sentence and has_phrase
    sentence_retr_top_n = base_top_n * 2 if not is_mix else base_top_n
    phrase_retr_top_n = base_top_n // 2
    
    phr_filenames_merged: List[str] = []
    sen_filenames_merged: List[str] = []
    phr_filenames_kw_ext: List[str] = []
    sen_filenames_kw_ext: List[str] = []
    
    # Unified phrase-level retrieval for all keywords
    if len(all_keywords) > 0:
        phr_filenames_merged, phr_label_results = code_retr.retrieveForPhrase_v1(
            all_keywords,
            know_base,
            db_id,
            know_dict,
            top_n=phrase_retr_top_n,
            sim_thres=sim_thres
        )
        phr_filenames_kw_ext = phr_label_results.get('kw_ext', [])
    
    # Unified sentence-level retrieval for all sentences
    if len(all_sentences) > 0:
        sen_filenames_merged, sen_label_results = code_retr.retrieveForSentence_v2(
            all_sentences,
            know_base,
            db_id,
            know_dict,
            top_n=sentence_retr_top_n,
            oversample_k=sentence_retr_top_n,
            sentence_labels=sentence_labels,
            sim_thres=sim_thres
        )
        sen_filenames_kw_ext = sen_label_results.get('ori_nlq', [])
    
    all_filenames: List[str] = sen_filenames_merged + phr_filenames_merged
    return all_filenames, phr_filenames_kw_ext, sen_filenames_kw_ext

@typechecked
def retrievalCore(
    db_id: str,
    nl_query: str,
    db_descrips: List[dt.TableDescrip],
    module_cfg: dt.ModuleConfig,
    kwext_res: Optional[List[str]],
    know_folder: str,
    code_retr: CodeRetriever,
    llm_client: LLMClient,
) -> Tuple[List[dt.RerankRec], Dict[str, Any]]:
    """
    Core retrieval logic.
    
    Args:
        db_id: Database identifier
        nl_query: Natural language query
        db_descrips: List of table descriptions for the database
        module_cfg: Module configuration
        kwext_res: Optional precomputed keyword extraction result
        know_folder: Optional knowledge folder path
        code_retr: Optional CodeRetriever instance (for reuse)
        llm_client: Optional LLMClient instance (for reuse)
    
    Returns:
        Tuple of (rerank_result, details)
    """
    try:
        # Load embeddings and knowledge base
        code_retr.loadEmbeddings(know_folder)
        know_base: List[dt.SQLStmtKnowV2] = km.readLLMRespKnowledgeFileV2(know_folder)
        know_dict: dt.KnowledgeDict = km.readKnowledgeDict(know_folder)
        
        # Collect keywords and sentences
        all_keywords, keyword_labels, all_sentences, sentence_labels = collectKeywordsAndSentences(
            module_cfg, nl_query, kwext_res
        )
        
        # Perform retrieval
        all_filenames, phr_filenames_kw_ext, sen_filenames_kw_ext = performRetrieval(
            code_retr, db_id, all_keywords, all_sentences, sentence_labels,
            know_base, know_dict, module_cfg["top_n"], module_cfg["ori_nlq"],
            module_cfg["kw_ext"], module_cfg["sim_thres"]
        )
        
        # Map filenames to candidates
        candidates: List[dt.SQLStmtKnowV2] = km.filename2SQLStmtKnow(all_filenames, know_base)
        rerank_result: List[dt.RerankRec] = []
        
        # Rerank candidates
        if len(candidates) > 0:
            frq_res: List[dt.FRQueryLLMResp] = llm_client.filterRerankQuery(candidates, nl_query, db_descrips, module_cfg["debug_folder"])
            rerank_result = km.FRQuery2RerankRec(frq_res, candidates, module_cfg["output_fullsql_only"], module_cfg["consider_skeleton"])
        
        debugger.info(f"[retrievalCore] Retrieved {len(candidates)} candidates before reranking, got {len(rerank_result)} after reranking")
        
        # Prepare details
        results_filenames: List[str] = [item["filename"] for item in rerank_result]
        details = {
            "kw_ext": {
                "phr_filenames_in_results": list(set(phr_filenames_kw_ext) & set(results_filenames))
            },
            "ori_nlq": {
                "sen_filenames_in_results": list(set(sen_filenames_kw_ext) & set(results_filenames))
            }
        }
        
        return rerank_result, details
        
    except Exception as e:
        debugger.error(f"[retrievalCore] Error: {str(e)}\n{traceback.format_exc()}")
        raise e