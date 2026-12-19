#!/usr/bin/env bash
# ロリポップの web フォルダの中で、命令を1つ実行する。パソコンの Git Bash で、このリポジトリのフォルダから使う。
#   bash release/server/ssh.sh <SSHのアカウント> '<命令>'
exec ssh -i ~/.ssh/rink-deploy -p 2222 -o UserKnownHostsFile=release/server/known_hosts -o StrictHostKeyChecking=yes \
  -o BatchMode=yes -o ConnectTimeout=20 "$1@ssh.lolipop.jp" "cd web && { $2; }"
