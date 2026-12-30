#!/usr/bin/env bash
set -eu
cd ~/mingqi_workspace/VDGS
q=07_QA/Blind10B
while true;do
  counts=$(wellocean 'cd ~/mingqi_workspace/VDGS; q=07_QA/Blind10B; echo "$(df --output=avail -BM . |tail -1) $(ls $q/??/rgb.ok 2>/dev/null|wc -l) $(ls $q/??/layer.ok 2>/dev/null|wc -l) $(ls -d 08_Exports/Blind10B/?? 2>/dev/null|wc -l) $(ls $q/??/frames/*.jpg 2>/dev/null |wc -l) $(cat $q/*.exit|grep -c -v "^0$")"') || { sleep 15; continue; }
  read -r free rgb layer published frames failed <<<"$counts"
  sent=$(grep -c '^sent' "$q/receive.log" || :)
  echo "$(date +%T) remote_free=$free rgb=$rgb layer=$layer accepted=$published frames=$frames fail=$failed sent=$sent"
  if (( failed || ${free%M}<5000 ));then exit 1;fi
  if [[ -e "$q/delivery.exit" ]];then exit "$(cat "$q/delivery.exit")";fi
  sleep 55
done
