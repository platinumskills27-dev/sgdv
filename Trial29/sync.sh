#!/bin/bash
set -euo pipefail
tar cf - "$@" | wellocean 'cd ~/mingqi_workspace/VDGS/Trial29 && tar -mxf -'
