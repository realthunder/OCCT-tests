#!/bin/bash
# det.sh <outdir> [runs]: every operation of det.py on every shape of
# ../draft/sweep/shapes, each in <runs> processes of its own (default 3; the
# address space randomised as it is by default), JOBS at a time; then every
# case whose runs differ, and the counts. A check: it changes nothing.
# env: FCBUILD (the FreeCAD build tree), RUN (the wrapper that puts a command
#      in the build's environment; default ~/works/sw/fcad/.conda/run.sh when
#      it is there, else none), TMO (seconds for one process, default 180),
#      JOBS (processes at a time, default 6).
# FreeCADCmd runs on a profile of its own, <outdir>/home, made first.
# Written for the bash and the tools of all three platforms: no `timeout`
# (macOS has none: a perl alarm stands in) and no `wait -n` (macOS's bash is
# 3.2).
O=$1; N=${2:-3}; H=$(cd $(dirname $0) && pwd)
[ -n "$O" ] || { echo "usage: det.sh <outdir> [runs]" >&2; exit 2; }
S=$H/../draft/sweep/shapes
FCBUILD=${FCBUILD:-$HOME/works/sw/fcad/build/conda-relwithdebinfo-801}
if [ -z "${RUN+x}" ]; then RUN=$HOME/works/sw/fcad/.conda/run.sh; [ -x "$RUN" ] || RUN=; fi
FC=$FCBUILD/bin/FreeCADCmd
[ -x "$FC" ] || { echo "no FreeCADCmd in $FCBUILD/bin" >&2; exit 2; }
mkdir -p $O/home; O=$(cd $O && pwd)
export FREECAD_USER_HOME=$O/home MALLOC_ARENA_MAX=8 OPENBLAS_NUM_THREADS=1
# limited <seconds> <command...>: the command, ended after that long (with
# its children: it is made a process group of its own).
limited() {
  perl -e 'my $t = shift; my $pid = fork(); if (!$pid) { setpgrp(0, 0); exec @ARGV; exit 127; }
           $SIG{ALRM} = sub { kill("KILL", -$pid); }; alarm $t; waitpid($pid, 0); exit($? >> 8);' "$@"
}
OPS="fillet chamfer thickness thickness_out offset offset_in cut fuse common section gfa"
OPS="$OPS fuse_refined common_box gfa_solid slice mirror_fuse draft_like_extrude"
for f in $S/*.brep $S/*.brp; do
  [ -f "$f" ] || continue
  b=$(basename $f | sed 's/\.br.*//')
  for op in $OPS; do for k in $(seq $N); do
    while [ $(jobs -r | wc -l) -ge ${JOBS:-6} ]; do sleep 0.2; done
    ( ulimit -v 12000000 2>/dev/null
      SHAPE=$f OP=$op OUT=$O/$b.$op.$k limited ${TMO:-180} $RUN $FC $H/det.py > /dev/null 2>&1
      [ -f $O/$b.$op.$k ] || echo "no answer (timeout or crash)" > $O/$b.$op.$k ) &
  done; done
done
wait
cd $O; nd=0; nt=0
for a in *.1; do
  c=${a%.1}; nt=$((nt+1))
  if [ $(cat $c.* | sort -u | wc -l) -ne 1 ]; then nd=$((nd+1)); echo "DIFFER $c"; cat $c.* | sort | uniq -c; fi
done
grep -l "^no answer" *.1 2>/dev/null | sed 's/\.1$//; s/^/NO ANSWER /'
echo "cases $nt differing $nd; refused $(cat *.1 | grep -c '^refused'), no answer $(cat *.1 | grep -c '^no answer')"
