#!/system/bin/sh
MODDIR=${0%/*}

[ -d "$MODDIR/data" ] || exit 0
[ ! -f /data/adb/nomount/disable ] || exit 0

find_nm() {
  for cand in \
    /data/adb/modules/nomount/bin/nm \
    /data/adb/ksu/bin/nm \
    /data/adb/ap/bin/nm; do
    if [ -x "$cand" ]; then
      echo "$cand"
      return 0
    fi
  done
  if command -v nm >/dev/null 2>&1; then
    command -v nm
    return 0
  fi
  return 1
}

NM_BIN=$(find_nm) || exit 0
"$NM_BIN" version >/dev/null 2>&1 || exit 0

if "$NM_BIN" module load "$MODDIR" --targets="data"; then
  echo "<6>DarIconComplete: NoMount injected /data/oplus/uxicons rules" > /dev/kmsg
else
  rc=$?
  echo "<3>DarIconComplete: NoMount failed to inject /data/oplus/uxicons rules (rc=$rc)" > /dev/kmsg
fi

exit 0
