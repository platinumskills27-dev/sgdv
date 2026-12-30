set -euo pipefail
U=vdgs-zhec-lateral-1200-1228
B=ZHEC_Lateral_20261228
old=$(systemctl --user show "$U" -p MainPID --value)
test "$old" = 1810961
for ((j=0;j<180;j++));do
 systemctl --user is-active --quiet "$U-bridge-1011"
 if journalctl --user -u "$U" -o cat -n 14 --no-pager | grep -F 'running 1010 {}' >/dev/null; then
    journalctl --user -u "$U-bridge-1011" -o cat -n 20 --no-pager | grep 'begin 1011 rgb'
    wellocean "set -eu; cd /dev/shm/$B; test -f 1011/ready;test ! -f 1011/rgb.ok;test ! -d work/1010;tail -c 100 1011/render.log;test -f 1011.lock; if flock -n 1011.lock true; then exit 1; else test \$? = 1;fi" || { sleep 1;continue; }
    test "$(systemctl --user show "$U" -p MainPID --value)" = "$old"
    systemctl --user is-active --quiet "$U-bridge-1011"
    date
    systemctl --user restart "$U"
    systemctl --user show "$U" -p MainPID -p ActiveState
    exit 0
 fi
 sleep 1
done
exit 1
