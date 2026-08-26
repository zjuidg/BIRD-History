#!/bin/bash

BIRD_ROOT=./Bird
DEV_DATABASES_PATH=$BIRD_ROOT/dev/dev_databases
HISTORY_FILE=$BIRD_ROOT/dev/dev.json
PROCESS_ROOT=$BIRD_ROOT/knowledge_process
KNOW_BASE_PATH=$PROCESS_ROOT/knowledge_base.json
LLM_MODEL=qwen-plus
MODE=c

python preprocessKnowledge.py $KNOW_BASE_PATH \
--databases-path $DEV_DATABASES_PATH \
--history-file $HISTORY_FILE \
--process-folder $PROCESS_ROOT \
--llm-model $LLM_MODEL \
--mode $MODE