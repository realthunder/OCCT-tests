#!/bin/bash
# judge.sh <work dir>  -- the table of ../../README.md, "The outline of a round
# on a left-handed torus": the solids of shapes.py written to STEP by the
# kernel as it is installed (before/) and with another TKDESTEP preloaded
# (after/); each file judged by a measurer that goes by ISO 10303-42 and by
# steploops.py, and the files compared.
# env: PY     a python with OCP on the kernel (its bin/python3)
#      MASS   brep-bench's measurer (harness/mass/target/release/mass), built
#      MEND   the libTKDESTEP.so.8.0.1 to preload for "after"
#      TRACE  optional: a twin of it that says under STEP_TRACE=1 what the
#             order of each wire did ("ORDER ..." lines)
HERE=$(cd $(dirname $0) && pwd)
W=${1:?a work dir}; mkdir -p $W; cd $W || exit 2
: "${PY:?}" "${MASS:?}" "${MEND:?}"
ulimit -v 8000000
rm -rf before after trace
timeout 1800 env -u PYTHONPATH $PY -I $HERE/shapes.py $PWD/before > before.log 2>&1
timeout 1800 env -u PYTHONPATH LD_PRELOAD=$MEND $PY -I $HERE/shapes.py $PWD/after > after.log 2>&1
if [ -n "$TRACE" ]; then
  # the trace on its own stream: mixed into the writer's own lines, some of it is lost to the count
  timeout 1800 env -u PYTHONPATH STEP_TRACE=1 LD_PRELOAD=$TRACE $PY -I $HERE/shapes.py $PWD/trace > trace.log 2> trace.err
  echo "the order, over all shapes:"; grep -a '^ORDER' trace.err | sort | uniq -c
fi
mass() { MASS_THREADS=1 timeout 300 $MASS $1 2>&1 | python3 -c "
import sys, json
try:
    j = json.loads(sys.stdin.read().strip().splitlines()[-1])
    print('%.4f' % j['volume'] if 'volume' in j else 'none (%s)' % str(j.get('invalid', j.get('error')))[:40])
except Exception as x:
    print('none (%s)' % str(x)[:30])"; }
echo "shape | faces: kind/placement/seam/face | in memory | file before, by the standard | wrong outlines before | file after | wrong outlines after | files | read back before / after"
while IFS='|' read -r name sorts mem back; do
  n=$(echo $name | sed 's/^SHAPE //; s/ *$//'); v=$(echo "$mem" | grep -oE 'volume [0-9.]+' | cut -d' ' -f2)
  b=$(mass before/$n.step); a=$(mass after/$n.step)
  wb=$(python3 $HERE/steploops.py before/$n.step 2>/dev/null | grep -c RIGHT)
  wa=$(python3 $HERE/steploops.py after/$n.step 2>/dev/null | grep -c RIGHT)
  cmp -s <(grep -av FILE_NAME before/$n.step) <(grep -av FILE_NAME after/$n.step) && same=same || same=DIFFER
  rb=$(echo "$back" | grep -oE 'volume [0-9.]+' | cut -d' ' -f2)
  ra=$(grep -a "^SHAPE $n |" after/table.txt | sed 's/.*read back: //' | grep -oE 'volume [0-9.]+' | cut -d' ' -f2)
  printf '%s |%s| %.4f | %s | %s | %s | %s | %s | %.4f / %.4f\n' "$n" "$sorts" "$v" "$b" "$wb" "$a" "$wa" "$same" "$rb" "$ra"
done < before/table.txt
