#!/bin/bash
# run.sh <work dir> <name> <environment> [<lib dir>]
#
# Every case of brep-bench (https://github.com/bmander/brep-bench, at the
# commit pinned below) on one OCCT, each under a limit of time and of memory;
# the table of what each case came to; and, against a table made before, only
# the lines that changed. See README.md.
#
#   <work dir>     kept between runs: the bench is fetched into it (it is not
#                  part of this repository), and the copies and outputs made.
#   <name>         names this run: <work dir>/<name>.tsv is its table.
#   <environment>  a conda environment with python3 and the OCP bindings of
#                  OCCT 8.0.1 (conda-forge: ocp). As it is, it is upstream's
#                  kernel.
#   <lib dir>      a kernel's lib directory: its libTK*.so.8.0.1 take the place
#                  of the environment's, in a copy of the environment
#                  (libTKIVtk is left: it wants VTK as the environment has it).
#
# From the caller's environment: BASE=<table> to compare with; JOBS (1) groups
# run at once; CASE_SECONDS (300) and CASE_KB (6000000, the address space) for
# each case; ONLY=<regular expression> runs the groups it matches and no
# others ("^offset/", "^fillet/r"), for a look at a few: the table then says
# "not ended" for every other case. Wanted on PATH: git, a Rust toolchain (the bench's harness builds
# its measurers with cargo) and, with a <lib dir>, patchelf.
#
# Exit status: 0; 1 where, against BASE, a case that passed does not pass or a
# case turned into "wrong, called valid"; 2 for a run that could not be made.
PIN=51575ef83dc79ba821b6573cb047c7fdb0d3e07c
URL=https://github.com/bmander/brep-bench
HERE=$(cd "$(dirname "$0")" && pwd)
[ $# -ge 3 ] || { sed -n '2,28p' "$0"; exit 2; }
mkdir -p "$1" || exit 2
W=$(cd "$1" && pwd); NAME=$2; ENVDIR=$(cd "$3" && pwd) || exit 2; LIBS=$4
[ -x "$ENVDIR/bin/python3" ] || { echo "no python3 in $ENVDIR/bin"; exit 2; }

# the bench, at its commit
if [ ! -d "$W/bench/.git" ]; then git clone -q "$URL" "$W/bench" || exit 2; fi
if [ "$(git -C "$W/bench" rev-parse HEAD)" != $PIN ]; then
  git -C "$W/bench" checkout -q --detach $PIN 2>/dev/null \
    || { git -C "$W/bench" fetch -q origin && git -C "$W/bench" checkout -q --detach $PIN; } || exit 2
fi
[ -z "$(git -C "$W/bench" status --porcelain --untracked-files=no)" ] \
  || { echo "$W/bench is not as its commit has it"; exit 2; }
# its two measurers, built here once: the runs below have no network
for m in measure mass; do
  cargo build -q --release --manifest-path "$W/bench/harness/$m/Cargo.toml" || exit 2
done

# the environment with the kernel's libraries in it
E=$ENVDIR
if [ -n "$LIBS" ]; then
  LIBS=$(cd "$LIBS" && pwd) || exit 2
  E=$W/env-$NAME
  rm -rf "${E:?}"; cp -al "$ENVDIR" "$E" || exit 2
  k=0
  for f in "$ENVDIR"/lib/libTK*.so.8.0.1; do
    b=$(basename "$f"); [ "$b" = libTKIVtk.so.8.0.1 ] && continue
    [ -e "$LIBS/$b" ] || { echo "not in $LIBS: $b"; continue; }
    # (removed first: the copy is of hard links, and writing into one would
    # write into the environment itself)
    rm "$E/lib/$b" && cp "$LIBS/$b" "$E/lib/$b" && patchelf --set-rpath '$ORIGIN' "$E/lib/$b" || exit 2
    k=$((k + 1))
  done
  echo "$NAME: $k libraries of $LIBS"
fi

# the harness writes into its tree: a copy of it for this run
B=$W/bench-$NAME; O=$W/out/$NAME
rm -rf "${B:?}" "${O:?}"; cp -a "$W/bench" "$B" || exit 2
mkdir -p "$O" "$W/tmp/$NAME" "$W/home"
export CARGO_HOME=${CARGO_HOME:-$HOME/.cargo} RUSTUP_HOME=${RUSTUP_HOME:-$HOME/.rustup}
# no network for the bench's code, where the system lets us take it away
NONET=; unshare -rn true 2>/dev/null && NONET="unshare -rn"
export B O E W NAME NONET CASE_SECONDS=${CASE_SECONDS:-300} CASE_KB=${CASE_KB:-6000000}
group() {
  cd "$B" || exit
  ulimit -v "$CASE_KB"
  env -u PYTHONPATH -u LD_LIBRARY_PATH -u LD_PRELOAD TMPDIR="$W/tmp/$NAME" HOME="$W/home" OMP_NUM_THREADS=2 \
    PATH="$E/bin:$PATH" nice $NONET python3 harness/run.py --kernel occt --case "$1" \
    --timeout "$CASE_SECONDS" --jobs 1 > "$O/$(echo "$1" | tr / _).txt" 2>&1
}
export -f group
START=$(date +%s)
(cd "$W/bench/cases" && ls */*.md) | sed 's|\(/.\).*|\1|' | sort -u | grep -E "${ONLY:-.}" | xargs -P "${JOBS:-1}" -I{} bash -c 'group {}'
echo "$NAME: the bench through in $(($(date +%s) - START)) s"

# the table; a wrong answer is asked of the kernel's own check
ulimit -v "$CASE_KB"
"$E/bin/python3" -I "$HERE/table.py" make "$B" "$O" "$W/$NAME.tsv" "$CASE_SECONDS" || exit 2
if [ -n "$BASE" ]; then "$E/bin/python3" -I "$HERE/table.py" compare "$BASE" "$W/$NAME.tsv"; exit $?; fi
