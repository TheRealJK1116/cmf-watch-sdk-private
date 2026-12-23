#!/usr/bin/env bash
# Waits for the heartbeat workflow of HEAD and prints each job's result and annotations.
repo=${REPO:-$(git remote get-url origin | sed -E 's#.*github.com[:/]##; s#\.git$##')}
export WF=${WF:-heartbeat}
sha=$(git rev-parse HEAD)
for _ in $(seq 100); do
    id=$(gh api "repos/$repo/actions/runs?head_sha=$sha" --jq '[.workflow_runs[]|select(.name==env.WF and .status=="completed")][0].id // empty')
    [ -n "$id" ] && break
    sleep 10
done
gh api "repos/$repo/actions/runs/$id/jobs" --jq '.jobs[]|"\(.id) \(.name) \(.conclusion)"' | while read -r job name result; do
    echo "== $name: $result"
    gh api "repos/$repo/check-runs/$job/annotations" --jq '.[]|"[\(.annotation_level)] \(.title): \(.message)"' | grep -v "Node.js 20"
done
