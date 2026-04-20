#!/usr/bin/env bash
# figma-export.sh — Export Figma frames as PNG baselines for Visual QA
# Usage: ./figma-export.sh <fileKey> <nodeIds...>
# Example: ./figma-export.sh kDl6mhgraF9MJZo82LztMr 618:19737 154:3440

set -euo pipefail

FIGMA_TOKEN="${FIGMA_API_KEY:-$FIGMA_TOKEN}"
if [ -z "$FIGMA_TOKEN" ]; then
  echo "FATAL: FIGMA_TOKEN or FIGMA_API_KEY not set"
  exit 1
fi

FILE_KEY="$1"
shift
NODE_IDS=("$@")

if [ ${#NODE_IDS[@]} -eq 0 ]; then
  echo "Usage: $0 <fileKey> <nodeId1> [nodeId2] ..."
  exit 1
fi

OUTPUT_DIR="${FIGMA_EXPORT_DIR:-.visual-qa}"
mkdir -p "$OUTPUT_DIR"

echo "[figma-export] Exporting ${#NODE_IDS[@]} frames from $FILE_KEY..."

# Build comma-separated IDs
IDS=""
for id in "${NODE_IDS[@]}"; do
  if [ -n "$IDS" ]; then
    IDS="$IDS,$id"
  else
    IDS="$id"
  fi
done

# Get image URLs from Figma API
URL="https://api.figma.com/v1/images/$FILE_KEY?ids=$(echo "$IDS" | tr ' ' ',')&format=png&scale=2"
RESPONSE=$(curl -s "$URL" -H "X-Figma-Token: $FIGMA_TOKEN")

# Check for error
if echo "$RESPONSE" | python3 -c "import sys,json; d=json.load(sys.stdin); sys.exit(0 if 'images' in d else 1)" 2>/dev/null; then
  echo "[figma-export] Got image URLs from Figma API"
else
  echo "[figma-export] ERROR: $RESPONSE"
  exit 1
fi

# Download each image
for node_id in "${NODE_IDS[@]}"; do
  img_url=$(echo "$RESPONSE" | python3 -c "import sys,json; print(json.load(sys.stdin)['images']['$node_id'])")
  if [ "$img_url" != "null" ] && [ -n "$img_url" ]; then
    output_file="$OUTPUT_DIR/figma-${node_id//:/-}.png"
    echo "[figma-export] Downloading $node_id → $output_file"
    curl -sL "$img_url" -o "$output_file"
    if [ -f "$output_file" ] && [ -s "$output_file" ]; then
      size=$(wc -c < "$output_file")
      echo "[figma-export] ✓ $output_file (${size} bytes)"
    else
      echo "[figma-export] ✗ Failed to download $node_id"
    fi
  else
    echo "[figma-export] ⚠ No image URL for $node_id"
  fi
done

echo "[figma-export] Done. Files saved to $OUTPUT_DIR/"
