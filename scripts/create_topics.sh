#!/usr/bin/env bash
# Run by the kafka-init service: creates the project topics, then exits.
# Topic names, partition count and broker address come from .env.
set -euo pipefail

KAFKA_BIN=/opt/kafka/bin

for topic in "$TOPIC_RAW" "$TOPIC_METRICS" "$TOPIC_CONTROL" "$TOPIC_EVENTS"; do
  "$KAFKA_BIN/kafka-topics.sh" --bootstrap-server "$KAFKA_BOOTSTRAP" \
    --create --if-not-exists \
    --topic "$topic" \
    --partitions "$TOPIC_PARTITIONS" \
    --replication-factor 1
done

echo "Topics:"
"$KAFKA_BIN/kafka-topics.sh" --bootstrap-server "$KAFKA_BOOTSTRAP" --list
