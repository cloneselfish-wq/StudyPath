#!/bin/bash
cd /y/project/studypath || exit 1
for b in 660_gs 660_xd 408_ds 408_os 408_co; do
  echo "== $b retry start $(date +%H:%M:%S)"
  .venv-ocr/Scripts/python.exe -X utf8 -u tools/ocr_ai_review.py --work ocr/work/$b --stage run --concurrency 2 2>&1 | grep -a "^\[ai\]"
  echo "== $b retry done $(date +%H:%M:%S)"
done
