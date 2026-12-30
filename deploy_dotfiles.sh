#!/usr/bin/env bash
#
# Symlink the dotfiles and dot-directories in this repository into $HOME.
#
# Anything already in the way is moved to <name>.bak (or <name>.bak.1, .bak.2,
# ... if earlier backups exist).  Links that are already correct are left alone,
# so this is safe to run repeatedly.  Works with the bash 3.2 shipped by macOS.

# Switch to bash if started with another shell (e.g., "sh deploy_dotfiles.sh",
# where sh is dash on Debian).  This must stay above any bash-only syntax.
if [ -z "${BASH_VERSION:-}" ]; then
  exec bash "$0" "$@"
fi

set -euo pipefail

usage() {
  cat <<EOF
Usage: ${0##*/} [-n] [-S] [-h]
  -n  Dry run: show what would be done without changing anything.
  -S  Skip initializing git submodules (oh-my-zsh, zsh and vim plugins).
  -h  Show this help.
EOF
}

dry_run=0
submodules=1
while getopts 'nSh' opt; do
  case $opt in
    n) dry_run=1 ;;
    S) submodules=0 ;;
    h) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
shift $((OPTIND - 1))
if [ $# -gt 0 ]; then
  usage >&2
  exit 2
fi

repo=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)

# Dot entries that belong to the repository or to tools, not to $HOME.
is_excluded() {
  case $1 in
    .git|.gitignore|.gitmodules|.gitattributes|.github) return 0 ;;
    .claude|.idea|.vscode|.DS_Store|._*|*.swp|*.swo|*~|*.bak) return 0 ;;
  esac
  # .Xmodmap uses macOS key codes; on Linux it would turn F1 into Control and
  # break Num Lock.
  if [ "$1" = .Xmodmap ] && [ "$(uname -s)" = Linux ]; then
    return 0
  fi
  return 1
}

run() {
  if [ "$dry_run" -eq 0 ]; then
    "$@"
  fi
}

# Print the first unused backup name for $1.
backup_name() {
  local candidate=$1.bak n=1
  while [ -e "$candidate" ] || [ -L "$candidate" ]; do
    candidate=$1.bak.$n
    n=$((n + 1))
  done
  printf '%s\n' "$candidate"
}

if [ "$dry_run" -eq 1 ]; then
  echo "Dry run: nothing will be changed."
fi

# .zshrc.local needs oh-my-zsh and the zsh plugins, which are submodules.  Only
# uninitialized ones (marked "-") are fetched, so local checkouts are untouched.
if [ "$submodules" -eq 1 ]; then
  if status=$(git -C "$repo" submodule status 2> /dev/null); then
    while read -r sha path _; do
      case $sha in
        -*)
          echo "submodule  $path"
          run git -C "$repo" submodule update --init -- "$path" < /dev/null \
            || echo "WARNING: could not fetch $path; rerun when online." >&2
          ;;
      esac
    done <<< "$status"
  else
    echo "WARNING: could not read submodule status; skipping submodules." >&2
  fi
fi

for src in "$repo"/.[!.]*; do
  name=${src##*/}
  if is_excluded "$name"; then
    continue
  fi
  dest=$HOME/$name

  if [ -L "$dest" ] && [ "$(readlink "$dest")" = "$src" ]; then
    echo "ok         $dest"
    continue
  fi

  if [ -e "$dest" ] || [ -L "$dest" ]; then
    backup=$(backup_name "$dest")
    echo "backup     $dest -> $backup"
    run mv "$dest" "$backup"
  fi

  echo "link       $dest -> $src"
  run ln -s "$src" "$dest"
done
