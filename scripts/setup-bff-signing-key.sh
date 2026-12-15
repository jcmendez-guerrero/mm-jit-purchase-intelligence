#!/usr/bin/env bash
# Creates (or rotates) the key pair the gateway signs user tokens with (ADR-025, feature 021) and stores it in Key Vault.
# Prints only secret names and the key id; the private key never leaves a 0600 temporary file that is deleted on exit.
#
#   scripts/setup-bff-signing-key.sh <key-vault-name> [--prefix mmi] [--rotate]
#
# --rotate first copies the current public key to <prefix>-bff-signing-pub-prev. Then deploy with
# bffSigningPubPrevSecretName = '<prefix>-bff-signing-pub-prev' so tokens signed just before the change still validate,
# and clear that parameter at the next deploy. Uses AZURE_CONFIG_DIR from the environment when it is set.
set -euo pipefail

vault="${1:?usage: $0 <key-vault-name> [--prefix mmi] [--rotate]}"
shift
prefix="mmi"
rotate=0
while [ $# -gt 0 ]; do
	case "$1" in
	--prefix)
		prefix="${2:?--prefix needs a value}"
		shift 2
		;;
	--rotate)
		rotate=1
		shift
		;;
	*)
		echo "unknown argument: $1" >&2
		exit 2
		;;
	esac
done

priv_name="${prefix}-bff-signing-key"
pub_name="${prefix}-bff-signing-pub"
prev_name="${prefix}-bff-signing-pub-prev"

umask 077
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if [ "$rotate" -eq 1 ]; then
	az keyvault secret show --vault-name "$vault" --name "$pub_name" --query value -o tsv >"$work/prev.pem"
	az keyvault secret set --vault-name "$vault" --name "$prev_name" --file "$work/prev.pem" --output none
	echo "copied the current public key to ${prev_name}"
fi

openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$work/key.pem" 2>/dev/null
openssl pkey -in "$work/key.pem" -pubout -out "$work/pub.pem"
kid="$(openssl pkey -pubin -in "$work/pub.pem" -outform DER | openssl dgst -sha256 -binary | base64 | tr '+/' '-_' | tr -d '=')"

az keyvault secret set --vault-name "$vault" --name "$priv_name" --file "$work/key.pem" --output none
az keyvault secret set --vault-name "$vault" --name "$pub_name" --file "$work/pub.pem" --output none

echo "stored ${priv_name} (gateway only) and ${pub_name}; kid ${kid}"
echo "redeploy so the gateway and the services pick up the new key"
