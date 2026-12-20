#!/usr/bin/env bash
# SSHのパスワードを、入れた文字の数が * で見える小窓で聞く（setup.sh が使う）。一緒にコピーした空白や改行は除く
/mingw64/bin/git-askpass.exe "$1" | tr -d '[:space:]'
