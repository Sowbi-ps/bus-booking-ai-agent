#!/usr/bin/env bash
# Puts the app on Azure. Run it in Azure Cloud Shell (Bash):  bash azure.sh
# Safe to run again, for example to use a newer image. It keeps the database.
set -euo pipefail

GROUP=bus-booking
APP=bus-booking
ENVIRONMENT=bus-booking-env

echo "Your image is ghcr.io/YOUR-GITHUB-NAME/bus-booking-ai-agent:latest"
read -rp "GitHub name: " GITHUB_NAME
IMAGE="ghcr.io/${GITHUB_NAME,,}/bus-booking-ai-agent:latest"
read -rp "Azure region [centralindia]: " REGION
REGION=${REGION:-centralindia}
read -rsp "OpenAI API key (hidden while you paste): " OPENAI_KEY; echo
read -rsp "Choose a password for the demo page, 8 or more characters (hidden): " PAGE_PASSWORD; echo
[[ -n "$GITHUB_NAME" && -n "$OPENAI_KEY" ]] || { echo "The GitHub name and OpenAI key are needed."; exit 1; }
(( ${#PAGE_PASSWORD} >= 8 )) || { echo "The page password is too short."; exit 1; }

echo "1/5 Preparing Azure..."
az config set extension.use_dynamic_install=yes_without_prompt --only-show-errors
az provider register --namespace Microsoft.App --wait
az provider register --namespace Microsoft.DBforPostgreSQL --wait
az group create --name "$GROUP" --location "$REGION" --output none

# A long random password that only the app needs to know.
DB_PASSWORD="Db1$(openssl rand -hex 20)"
SERVER=$(az postgres flexible-server list --resource-group "$GROUP" --query "[0].name" --output tsv)
if [[ -z "$SERVER" ]]; then
    echo "2/5 Creating the database. This can take 10 minutes..."
    SERVER="bus-booking-$(openssl rand -hex 4)"
    # B1ms and 32 GB are the sizes in Azure's 12-month free offer.
    # 0.0.0.0 lets programs inside Azure try to connect. They still need the password.
    az postgres flexible-server create --resource-group "$GROUP" --name "$SERVER" --location "$REGION" \
        --tier Burstable --sku-name Standard_B1ms --storage-size 32 --version 17 \
        --admin-user busadmin --admin-password "$DB_PASSWORD" \
        --public-access 0.0.0.0 --yes --output none
else
    echo "2/5 Using the existing database, with a new password..."
    az postgres flexible-server update --resource-group "$GROUP" --name "$SERVER" \
        --admin-password "$DB_PASSWORD" --yes --output none
fi

echo "3/5 Allowing pgvector..."
az postgres flexible-server parameter set --resource-group "$GROUP" --server-name "$SERVER" \
    --name azure.extensions --value vector --output none

HOST=$(az postgres flexible-server show --resource-group "$GROUP" --name "$SERVER" \
    --query fullyQualifiedDomainName --output tsv)
SECRETS=(
    "database-url=postgresql://busadmin:${DB_PASSWORD}@${HOST}/postgres?sslmode=require"
    "openai-key=${OPENAI_KEY}"
    "page-password=${PAGE_PASSWORD}"
)
SETTINGS=(
    DATABASE_URL=secretref:database-url
    OPENAI_API_KEY=secretref:openai-key
    APP_PASSWORD=secretref:page-password
    DAILY_MESSAGE_LIMIT=100
    "DEPLOYED_AT=$(date +%s)"  # a changed setting makes Azure fetch the newest image
)

echo "4/5 Preparing a place for the app..."
if ! az containerapp env show --resource-group "$GROUP" --name "$ENVIRONMENT" --output none 2>/dev/null; then
    az containerapp env create --resource-group "$GROUP" --name "$ENVIRONMENT" --location "$REGION" \
        --logs-destination none --output none
fi

echo "5/5 Starting the app..."
if az containerapp show --resource-group "$GROUP" --name "$APP" --output none 2>/dev/null; then
    az containerapp secret set --resource-group "$GROUP" --name "$APP" --secrets "${SECRETS[@]}" --output none
    az containerapp update --resource-group "$GROUP" --name "$APP" --image "$IMAGE" \
        --set-env-vars "${SETTINGS[@]}" --output none
else
    # No copies run (and none are billed) when nobody is using it. Never more than one runs.
    az containerapp create --resource-group "$GROUP" --name "$APP" --environment "$ENVIRONMENT" \
        --image "$IMAGE" --ingress external --target-port 8501 \
        --cpu 0.5 --memory 1.0Gi --min-replicas 0 --max-replicas 1 \
        --secrets "${SECRETS[@]}" --env-vars "${SETTINGS[@]}" --output none
fi

ADDRESS=$(az containerapp show --resource-group "$GROUP" --name "$APP" \
    --query properties.configuration.ingress.fqdn --output tsv)
echo
echo "Done. Open https://$ADDRESS"
echo "The first visit can take a minute or two."
echo "To delete everything and stop all charges:  az group delete --name $GROUP"
