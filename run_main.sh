#!/bin/bash

DATASET_ROOT=./Dataset
BIRD_ROOT=./Bird
PROCESS_ROOT=$BIRD_ROOT/retrieval_process
KNOW_FOLDER=$BIRD_ROOT/knowledge_process
DEV_DATABASES_PATH=$BIRD_ROOT/dev/dev_databases
TEST_FILE_PATH=$DATASET_ROOT/bird_history.json
OUTPUT_FILE_PATH=$PROCESS_ROOT/retrieval_results.json
MODULE="ori_nlq kw_ext"
RERANK_MODEL_NAME=qwen-plus
TOP_N=10
SIM_THRES=0.0

python main.py $TEST_FILE_PATH $OUTPUT_FILE_PATH \
-m $MODULE \
--databases-path $DEV_DATABASES_PATH \
--debug-folder $PROCESS_ROOT \
--know-folder $KNOW_FOLDER \
--rerank-model-name $RERANK_MODEL_NAME \
--top-n $TOP_N \
--sim-thres $SIM_THRES \
--output-fullsql-only \
--consider-skeleton