#!/usr/bin/env bash
# Starts one execution of the connector job by hand (feature 023, docs/runbooks/first-erp-connection.md).
#
#   scripts/start-connector-job.sh <resource-group> <job-name> check | accept <kind> | sync
#
# check: compare the ERP answers with what we expect. accept: accept a kind that could not be verified. sync: collect now,
# outside the night window; the hourly allowance and the pending check still apply.
# Needed because `az containerapp job start --command` is ignored without --image, and with it the settings are lost.
# Exit 2: wrong usage. Exit 3: an execution is already running, nothing started. Uses AZURE_CONFIG_DIR when it is set.
set -euo pipefail

usage() {
	echo "usage: $0 <resource-group> <job-name> check | accept <kind> | sync" >&2
	exit 2
}

case "${3:-}:$#" in
check:3) command='["check"]' extra='[]' ;;
accept:4) command="$(jq -nc --arg kind "$4" '["check", "--accept", $kind]')" extra='[]' ;;
sync:3) command='["all"]' extra='[{"name": "MMI_IGNORE_NIGHT_WINDOW", "value": "1"}]' ;;
*) usage ;;
esac
target=(--resource-group "$1" --name "$2")

running="$(az containerapp job execution list "${target[@]}" --query "length([?properties.status=='Running' || properties.status=='Processing'])" -o tsv)"
if [ "$running" != "0" ]; then
	echo "an execution is already running; nothing started" >&2
	exit 3
fi

umask 077
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

az containerapp job show "${target[@]}" --query 'properties.template.containers[0]' -o json |
	jq --argjson command "$command" --argjson extra "$extra" \
		'{containers: [{name, image, command: (["python", "-m", "job"] + $command), env: (.env + $extra), resources: (.resources | {cpu, memory})}]}' >"$work/execution.yaml"
az containerapp job start "${target[@]}" --yaml "$work/execution.yaml" --query name -o tsv
