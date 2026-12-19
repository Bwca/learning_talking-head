#!/bin/sh
# Download the Inochi2D example puppets (CC-BY-4.0, by seagetch) into web/puppets/.
# They are 18-21 MB each, so they're not in git. Checksums are the Git LFS object ids.
set -e
cd "$(dirname "$0")/../web/puppets"
URL=https://media.githubusercontent.com/media/Inochi2D/example-models/main
fetch() {
  [ -f "$1" ] && echo "$2  $1" | sha256sum -c --quiet && { echo "$1: present"; return; }
  curl -fL --progress-bar -o "$1.part" "$URL/$1"
  echo "$2  $1.part" | sha256sum -c --quiet
  mv "$1.part" "$1"
  echo "$1: downloaded"
}
fetch Aka.inx    dbf82ffb86d1c761bca883ad37ec1c47487a447f8104290b459ce60aaee81e0f
fetch Midori.inx bfa33997dad3b7b94bca3a0dc61241fd5f2464ed9e3d28381bafc8ad5fcc870a
