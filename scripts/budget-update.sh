#!/bin/sh
# Update the budget app on the NAS: pull the new image, check its Sigstore signature, and only
# then restart the container. A failed check leaves the running app as it was.
#
#   sudo sh /volume1/Docker/scripts/budget-update.sh [FOLDER] [COMPOSE_FILE]
#
#   FOLDER        where the compose file lives (default /volume1/Docker/finance)
#   COMPOSE_FILE  default docker-compose.yaml
set -eu

DIR="${1:-/volume1/Docker/finance}"
FILE="${2:-docker-compose.yaml}"
COSIGN="ghcr.io/sigstore/cosign/cosign:v3.1.6"
IDENTITY='^https://github\.com/the-best-Knight/budget/\.github/workflows/image\.yml@'
ISSUER='https://token.actions.githubusercontent.com'

# The GHCR login lives in the home folder of whoever ran sudo, not root's.
USER_HOME=$(getent passwd "${SUDO_USER:-$(id -un)}" | cut -d: -f6)
export DOCKER_CONFIG="$USER_HOME/.docker"
cd "$DIR"

docker compose -f "$FILE" pull budget
IMAGE=$(docker compose -f "$FILE" config --images budget | head -n 1)
DIGEST=$(docker image inspect --format '{{index .RepoDigests 0}}' "$IMAGE")
echo "Checking the signature on $DIGEST"

# cosign runs from its own container, so nothing gets installed on the NAS.
if ! docker run --rm -e DOCKER_CONFIG=/docker -v "$DOCKER_CONFIG:/docker:ro" "$COSIGN" \
     verify "$DIGEST" --certificate-identity-regexp "$IDENTITY" --certificate-oidc-issuer "$ISSUER" > /dev/null; then
  echo "The signature check FAILED. The app was not restarted and keeps running the old image." >&2
  exit 1
fi

echo "Signature OK: built by this repo's image workflow on GitHub."
docker compose -f "$FILE" up -d budget
docker ps --filter name=budget --format '{{.Names}}  {{.Status}}  {{.Image}}'
