#!/usr/bin/env bash
# Runs the JMeter plan headless against a running API (start it with scripts/start_load_mode.sh) while sampling API memory.
# Usage: SUS_S=180 END_S=600 tests/load/run_jmeter.sh      (endurance can be hours: END_S=7200)
set -euo pipefail
cd "$(dirname "$0")/../.."
R=tests/load/results; mkdir -p $R; rm -f $R/jmeter.jtl
echo "t,rss_mb" > $R/api_rss.csv
( while true; do
    kb=$(ps -eo rss,cmd | awk '/[u]vicorn src.api.app|multiprocessing.spawn/ {s+=$1} END {print s+0}')
    echo "$(date +%s),$((kb/1024))" >> $R/api_rss.csv; sleep 5; done ) &
SAMPLER=$!; trap 'kill $SAMPLER 2>/dev/null' EXIT
.local/jmeter/bin/jmeter -n -t tests/load/jmeter_plan.jmx -l $R/jmeter.jtl -Jsus_s="${SUS_S:-180}" -Jend_s="${END_S:-600}" -Jsus_users="${SUS_USERS:-200}" -Jend_users="${END_USERS:-60}" \
  -Jjmeter.save.saveservice.output_format=csv -Jjmeter.save.saveservice.timestamp_format=ms
.venv/bin/python tests/load/summarize_jtl.py $R/jmeter.jtl $R/api_rss.csv
rm -rf $R/jmeter_html && .local/jmeter/bin/jmeter -g $R/jmeter.jtl -o $R/jmeter_html -Jjmeter.save.saveservice.timestamp_format=ms >/dev/null 2>&1
echo "HTML dashboard: $R/jmeter_html/index.html"
