#!/bin/bash
# models.sh <outdir> [runs]: every .FCStd of ../occ-issues/models opened and
# recomputed whole (models.py), each in <runs> processes of its own (default
# 3), JOBS at a time; then every model whose runs differ, object by object,
# and the counts. The determinism a user's file sees: a document recomputed
# twice has to come to the same shapes. A check: it changes nothing (the
# models are opened, never saved).
# env: FCBUILD, RUN as det.sh; TMO (seconds for one model, default 1800),
#      JOBS (default 4: a recompute can take gigabytes).
# Each process on a profile of its own, <outdir>/home/<model>.<run>, made first.
O=$1; N=${2:-3}; H=$(cd $(dirname $0) && pwd)
[ -n "$O" ] || { echo "usage: models.sh <outdir> [runs]" >&2; exit 2; }
S=$H/../occ-issues/models
FCBUILD=${FCBUILD:-$HOME/works/sw/fcad/build/conda-relwithdebinfo-801}
if [ -z "${RUN+x}" ]; then RUN=$HOME/works/sw/fcad/.conda/run.sh; [ -x "$RUN" ] || RUN=; fi
FC=$FCBUILD/bin/FreeCADCmd
[ -x "$FC" ] || { echo "no FreeCADCmd in $FCBUILD/bin" >&2; exit 2; }
mkdir -p $O; O=$(cd $O && pwd)
export MALLOC_ARENA_MAX=8 OPENBLAS_NUM_THREADS=1
limited() {
  perl -e 'my $t = shift; my $pid = fork(); if (!$pid) { setpgrp(0, 0); exec @ARGV; exit 127; }
           $SIG{ALRM} = sub { kill("KILL", -$pid); }; alarm $t; waitpid($pid, 0); exit($? >> 8);' "$@"
}
for f in $S/*.FCStd; do
  [ -f "$f" ] || continue
  b=$(basename "$f" .FCStd)
  for k in $(seq $N); do
    while [ $(jobs -r | wc -l) -ge ${JOBS:-4} ]; do sleep 0.5; done
    ( mkdir -p $O/home/$b.$k
      FREECAD_USER_HOME=$O/home/$b.$k MODEL=$f OUT=$O/$b.$k limited ${TMO:-1800} $RUN $FC $H/models.py > $O/$b.$k.log 2>&1
      grep -q "^done\|^FAILED" $O/$b.$k 2>/dev/null || echo "no answer (timeout or crash)" >> $O/$b.$k ) &
  done
done
wait
cd $O; nd=0; nt=0; no=0
for a in *.1; do
  c=${a%.1}; nt=$((nt+1)); no=$((no + $(grep -vc "^done\|^no answer\|^FAILED" $a)))
  same=1; for k in $(seq 2 $N); do cmp -s $c.1 $c.$k || same=0; done
  if [ $same = 0 ]; then nd=$((nd+1)); echo "DIFFER $c"; for k in $(seq 2 $N); do diff $c.1 $c.$k | head -6; done; fi
done
grep -l "^no answer\|^FAILED" *.1 2>/dev/null | sed 's/\.1$//; s/^/NO ANSWER OR FAILED /'
echo "models $nt, objects with a shape $no, models differing $nd"
