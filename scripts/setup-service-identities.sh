#!/usr/bin/env bash
# Lets the services call each other with their managed identities (ADR-027). Run once by the owner, before the deployment:
# it needs directory permissions the deployment identity must not have. Running it again changes nothing.
#
#   scripts/setup-service-identities.sh <resource-group> <identity-prefix>
#
# Creates one Entra application for each service that is called, with the role `viewer` that must be assigned, and assigns it
# to the callers. No password or key is created. Prints the two client ids to store as GitHub secrets.
# Uses AZURE_CONFIG_DIR from the environment when it is set.
set -euo pipefail

if [ $# -ne 2 ]; then
	echo "usage: $0 <resource-group> <identity-prefix>" >&2
	exit 2
fi
group="$1"
prefix="$2"

setup() { # <called service> <caller>...
	local service="mmi-$1-service" app sp role caller principal url granted
	local uri="api://$service"
	shift
	app="$(az ad app list --identifier-uri "$uri" --query '[0].appId' -o tsv)"
	if [ -z "$app" ]; then
		role="$(uuidgen | tr '[:upper:]' '[:lower:]')"
		# version 2 tokens: the services validate the v2.0 issuer
		app="$(az ad app create --display-name "$service" --sign-in-audience AzureADMyOrg --identifier-uris "$uri" --requested-access-token-version 2 \
			--app-roles "[{\"id\":\"$role\",\"value\":\"viewer\",\"displayName\":\"viewer\",\"description\":\"Read calls between services\",\"allowedMemberTypes\":[\"Application\"],\"isEnabled\":true}]" \
			--query appId -o tsv)"
	fi
	role="$(az ad app show --id "$app" --query "appRoles[?value=='viewer'].id | [0]" -o tsv)"
	sp="$(az ad sp list --filter "appId eq '$app'" --query '[0].id' -o tsv)"
	if [ -z "$sp" ]; then
		sp="$(az ad sp create --id "$app" --query id -o tsv)"
	fi
	if [ "$(az ad sp show --id "$sp" --query appRoleAssignmentRequired -o tsv)" != "true" ]; then
		az ad sp update --id "$sp" --set appRoleAssignmentRequired=true --output none
	fi
	url="https://graph.microsoft.com/v1.0/servicePrincipals/$sp/appRoleAssignedTo"
	for caller in "$@"; do
		principal="$(az identity show --resource-group "$group" --name "$prefix-$caller" --query principalId -o tsv)"
		granted="$(az rest --method GET --url "$url" --query "value[?principalId=='$principal' && appRoleId=='$role'].id | [0]" -o tsv)"
		if [ -z "$granted" ]; then
			az rest --method POST --url "$url" --body "{\"principalId\":\"$principal\",\"resourceId\":\"$sp\",\"appRoleId\":\"$role\"}" --output none
		fi
	done
	client_id="$app"
}

setup inventory forecast procurement
echo "INVENTORY_API_CLIENT_ID=$client_id"
setup forecast inventory procurement
echo "FORECAST_API_CLIENT_ID=$client_id"
