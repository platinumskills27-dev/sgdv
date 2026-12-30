set -e
cd ~/mingqi_workspace/VDGS/08_Exports/Dock30
mkdir -p receipts
for id in $(seq -w "$1" "$2"); do
 name=$(wellocean "cd mingqi_workspace/VDGS/08_Exports/Dock30; basename ${id}_*")
 [[ -f receipts/$name.json ]] && continue
 until wellocean "test -s mingqi_workspace/VDGS/08_Exports/Dock30/$name/rgb.mp4"; do sleep 4; done
 wellocean "cd mingqi_workspace/VDGS/08_Exports/Dock30/$name; tar cf - rgb.mp4 rgb899.png" | tar xf -
 mv rgb.mp4 "$name.mp4"; mv rgb899.png "$name.png"
 lark-cli im +messages-send --as bot --user-id "${VDGS_FEISHU_USER_ID:?}" --video "$name.mp4" --video-cover "$name.png" --idempotency-key "vdgs-20261222-video-$id" >receipts/$name.tmp
 grep -q '"ok": true' receipts/$name.tmp
 mv receipts/$name.tmp receipts/$name.json
done
