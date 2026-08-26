#!/bin/bash

RETR_ROOT=./Bird/retrieval_process
DATASET_ROOT=./Dataset
RETR_PATH=$RETR_ROOT/retrieval_results.json
BIRD_HISTORY_PATH=$DATASET_ROOT/bird_history.json
OUTPUT_PATH=$RETR_ROOT/retrieval_metrics.json

python calRetrRes.py \
--retrieval-results $RETR_PATH \
--bird-history $BIRD_HISTORY_PATH \
--output $OUTPUT_PATH