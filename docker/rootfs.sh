#!/bin/sh
# What a runtime image gets, gathered into $1 (run in a build stage of the Dockerfile, after
# `uv sync`): Python without what a server never uses, the app and its packages (/app), and
# the shared libraries those link to that the distroless base (copied to /base) hasn't got.
# Nothing else: the image has no shell, no package manager and no coreutils.
set -eu
out=$1
py=$(python3 -c 'import sys; print(f"python{sys.version_info[0]}.{sys.version_info[1]}")')

# Python: the interpreter, its library and the standard library, compiled ahead (the images'
# file systems are read-only, so nothing could be cached at run time).
mkdir -p "$out/usr/local/bin" "$out/usr/local/lib"
cp -a /usr/local/bin/python3 "/usr/local/bin/$py" "$out/usr/local/bin/"
cp -a /usr/local/lib/libpython3*.so* "$out/usr/local/lib/"
cp -a "/usr/local/lib/$py" "$out/usr/local/lib/"
stdlib="$out/usr/local/lib/$py"
rm -rf "$stdlib"/ensurepip "$stdlib"/idlelib "$stdlib"/tkinter "$stdlib"/turtledemo \
    "$stdlib"/turtle.py "$stdlib"/pydoc_data "$stdlib"/__phello__ "$stdlib"/site-packages/* \
    "$stdlib"/config-* "$stdlib"/lib-dynload/_tkinter* "$stdlib"/lib-dynload/_test* \
    "$stdlib"/lib-dynload/xxlimited* "$stdlib"/lib-dynload/_xxtestfuzz* \
    "$stdlib"/curses "$stdlib"/lib-dynload/_curses* "$stdlib"/lib-dynload/readline* \
    "$stdlib"/lib-dynload/_dbm* "$stdlib"/lib-dynload/_gdbm*
find "$stdlib" -depth -type d \( -name test -o -name tests -o -name idle_test \) \
    -exec rm -rf {} +

# The app: its packages (the venv), its code, and what migrations read.
mkdir -p "$out/app"
cp -a /app/.venv /app/src "$out/app/"
for f in README.md alembic.ini; do
    if [ -e "/app/$f" ]; then cp -a "/app/$f" "$out/app/"; fi
done
venv="$out/app/.venv"
find "$venv" -depth -type d -name tests -exec rm -rf {} +
find "$venv" -type f \( -name '*.pyi' -o -name '*.c' -o -name '*.h' -o -name '*.pxd' \) -delete
rm -f "$venv"/bin/activate* "$venv"/bin/deactivate*

# Bytecode for all of it, trusted as it is (no source dates checked at each start).
python3 -m compileall -q -j0 --invalidation-mode unchecked-hash \
    -s "$out" "$stdlib" "$out/app" > /dev/null

# Debug symbols out of every shared library (uvloop's alone are 14 MB).
find "$out" -type f \( -name '*.so' -o -name '*.so.*' \) \
    -exec strip --strip-unneeded {} + 2>/dev/null || true

# The libraries they link to, where the base hasn't got them, at the paths the base keeps
# its own (/usr/lib/<triplet>: /lib is a link to it there).
find "$out" -type f \( -name '*.so' -o -name '*.so.*' -o -perm -u+x \) \
    -exec sh -c 'for f; do ldd "$f" 2>/dev/null || true; done' sh {} + \
    | awk '$2 == "=>" && $3 ~ /^\// { print $3 }' | sort -u \
    | while read -r lib; do
        name=$(basename "$lib")
        dir=$(dirname "$(readlink -f "$lib")")
        # Python's own and the packages' bundled ones (found where they're gathered) are
        # there already.
        case "$dir" in /usr/local/* | /app/* | "$out"/*) continue ;; esac
        if [ -e "/base$dir/$name" ]; then continue; fi
        mkdir -p "$out$dir"
        cp -L "$lib" "$out$dir/$name"
        echo "rootfs.sh: added $dir/$name"
    done
