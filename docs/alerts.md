# Alerts and runbooks

The generator writes five rule files under `prometheus/rules/`:

| File | Group | Alerts |
|---|---|---|
| `gpu.yml` | `gpu` | exporter down, temperature, memory pressure/exhaustion, XID, power |
| `host.yml` | `host` | node-exporter down, disk space |
| `inference.yml` | `inference` | runtime down, p95 latency, queue depth, Triton failure ratio |
| `gateway.yml` | `gateway` | exporter down, failure ratio, p95 latency, upstream down |
| `platform.yml` | `platform` | Prometheus config reload, rule evaluation, OTel Collector |

Every rule has:

- `expr` — a PromQL expression with no unbound variables.
- `for` — a duration greater than zero.
- `labels.severity` — `critical` or `warning`.
- `labels.component` — `gpu`, `host`, `inference`, `gateway`, or `platform`.
- `annotations.summary`, `annotations.description`, and `annotations.runbook_url`.

Thresholds come from `spec.alerts`; see [configuration.md](configuration.md).
The annotations below show the default threshold. Alerts are evaluated by
Prometheus; this package does not implement an alerting engine. Alertmanager is
optional in the full profile and routes to the logging sink with retries rather
than dropping notifications.

## Severity policy

- **critical** — the observability or serving path is down or a hardware fault is
  likely. Page a human.
- **warning** — a sustained capacity, latency, or error-rate condition. Triage
  during business hours unless it is already causing customer impact.

## GPU rules

### <a id="gpu-exporter-down"></a>GpuExporterDown

- Severity: critical
- For: 5m
- Expression: `up{job="dcgm-exporter"} == 0`
- Meaning: Prometheus cannot scrape a configured DCGM Exporter.
- Runbook:
  1. Check `docker compose ps dcgm-exporter` (or the systemd unit on the node).
  2. Verify the NVIDIA driver and `nvidia-smi` on the host.
  3. Verify the NVIDIA Container Toolkit and the Compose GPU reservation.
  4. Check that the DCGM port 9400 is reachable from the monitoring host and
     allowed by the firewall.
  5. Check the exporter logs for field/collector errors, especially if a custom
     counters file is mounted.
  6. Confirm `up{job="dcgm-exporter"}` returns 1 after recovery.

### <a id="gpu-temperature-high"></a>GpuTemperatureHigh

- Severity: warning
- For: 5m
- Expression: `max by (node_id, gpu, instance) (DCGM_FI_DEV_GPU_TEMP) > 85`
- Meaning: sustained GPU temperature above `spec.alerts.gpu_temperature_c`.
- Runbook:
  1. Check airflow, fan curves, inlet temperature, and adjacent GPU load.
  2. Compare `DCGM_FI_DEV_MEMORY_TEMP` and power draw.
  3. Reduce or migrate workload if temperature is still rising.
  4. Do not raise the threshold above 100; the validator rejects that.
  5. Check for a failed fan or thermal event in BMC/host logs.

### <a id="gpu-memory-exhausted"></a>GpuMemoryExhausted

- Severity: warning
- For: 10m
- Expression: `FB_FREE / clamp_min(FB_FREE + FB_USED, 1) < 0.05`
- Meaning: less than `spec.alerts.gpu_memory_free_ratio` of framebuffer memory
  is free.
- Runbook:
  1. Check `vllm:kv_cache_usage_perc` / `sglang:token_usage` and running request
     counts.
  2. Inspect admission rejections, preemptions, and runtime logs.
  3. Reduce concurrency, tensor parallel size, max model length, or batch size.
  4. Confirm no other process is holding GPU memory.
  5. Do not use `FB_TOTAL`; the ratio uses `FB_FREE + FB_USED`.

### <a id="gpu-memory-pressure-high"></a>GpuMemoryPressureHigh

- Severity: warning
- For: 10m
- Expression: `FB_USED / clamp_min(FB_USED + FB_FREE, 1) > 0.90`
- Meaning: GPU framebuffer usage is above
  `spec.alerts.gpu_memory_used_ratio` for 10 minutes. This is the earlier warning
  before `GpuMemoryExhausted`: pressure at 90% leaves little headroom, while
  exhaustion fires when free memory remains below
  `spec.alerts.gpu_memory_free_ratio` (5% by default).
- Runbook:
  1. Open the **GPU hardware** dashboard and compare the **GPU memory pressure**
     panel with request rate, KV cache usage, and queue depth.
  2. Check for memory fragmentation, a long-context request, or a model reload
     that is holding on to memory.
  3. Reduce concurrency, KV cache size, max model length, or batch size, or move
     workloads to another GPU.
  4. Confirm no other process is using the device (`nvidia-smi`).
  5. Raise `spec.alerts.gpu_memory_used_ratio` only after verifying that the
     runtime can safely sustain less headroom; the validator caps it at `0.99`.

### <a id="gpu-xid-errors"></a>GpuXidErrors

- Severity: warning
- For: 1m
- Expression: `max by (node_id, gpu, instance) (DCGM_FI_DEV_XID_ERRORS) > 0`
- Meaning: DCGM reports a non-zero last XID code.
- Runbook:
  1. Note the XID code in the alert value or DCGM logs.
  2. Correlate with kernel `NVRM` messages and application errors.
  3. Some XIDs are benign or recovered (for example graphics/context errors);
     do not drain automatically on a single benign code.
  4. For bus-fall-off, uncorrectable memory, or repeated fatal XIDs, drain the
     node and open an NVIDIA support case.
  5. Reset the condition only through driver reload/reboot or a cleared device;
     the gauge reports the last code.

### <a id="gpu-power-abnormal"></a>GpuPowerAbnormal

- Severity: warning
- For: 10m
- Expression: `POWER_USAGE / clamp_min(POWER_MGMT_LIMIT, 1) > 1.1`
- Meaning: draw exceeds `spec.alerts.gpu_power_ratio` times the configured limit.
- Runbook:
  1. Check whether the limit is configured correctly (`nvidia-smi -q -d POWER`).
  2. Verify PSU capacity and rack power headroom.
  3. Check cooling and thermal throttling.
  4. If `DCGM_FI_DEV_POWER_MGMT_LIMIT` is absent, the rule cannot evaluate;
     enable the generated custom counters file or the driver's limit fields.
  5. Brief boost excursions are normal; the 10-minute `for` reduces noise.

## Host rules

### <a id="node-exporter-down"></a>NodeExporterDown

- Severity: critical
- For: 5m
- Expression: `up{job="node-exporter"} == 0`
- Runbook:
  1. Check the node exporter container/systemd unit on the host.
  2. Verify port 9100 reachability and firewall rules from the monitoring host.
  3. Check host disk, OOM, and kernel state; the whole host may be down.
  4. Verify the `/:/host:ro,rslave` mount and `--path.rootfs=/host` on Linux.
  5. Confirm `up{job="node-exporter"}` recovers.

### <a id="disk-space-low"></a>DiskSpaceLow

- Severity: warning
- For: 15m
- Expression: `node_filesystem_avail_bytes / node_filesystem_size_bytes < 0.10`
  for real filesystems with a non-zero size.
- Meaning: less than `spec.alerts.disk_free_ratio` free.
- Runbook:
  1. Identify the mountpoint in the alert labels.
  2. Check model caches, container logs, Prometheus TSDB, and Loki/Tempo data.
  3. Remove stale model artifacts only after verifying no runtime is using them.
  4. Grow the filesystem or set retention limits.
  5. `tmpfs`, `overlay`, `squashfs`, and boot partitions are excluded.

## Inference rules

### <a id="inference-runtime-down"></a>InferenceRuntimeDown

- Severity: critical
- For: 3m
- Expression: `up{job=~"inference-.+"} == 0`
- Meaning: a configured vLLM/SGLang/Triton target cannot be scraped.
- Runbook:
  1. Check the runtime process/container and its port.
  2. Verify `metrics_path` in the configuration.
  3. Check GPU availability and model-load errors in runtime logs.
  4. Confirm the target's `instance` and `job` labels in Prometheus.
  5. Fail over traffic if another replica is healthy.

### <a id="inference-p95-latency-high"></a>InferenceP95LatencyHigh

- Severity: warning
- For: 10m
- Expression: p95 of `vllm:e2e_request_latency_seconds_bucket` or
  `sglang:e2e_request_latency_seconds_bucket` above
  `spec.alerts.p95_latency_seconds`.
- Meaning: sustained end-to-end latency above the configured target.
- Runbook:
  1. Check TTFT and ITL panels to separate prefill from decode pressure.
  2. Check queue depth, KV cache usage, and GPU utilization.
  3. Look for thermal throttling, ECC/XID events, and power limits.
  4. Check gateway retries and upstream timeouts.
  5. Scale replicas or reduce max context/batch size if capacity-bound.
  6. Triton has no e2e histogram in the selected metric set; this rule covers
     vLLM and SGLang only.

### <a id="inference-queue-depth-high"></a>InferenceQueueDepthHigh

- Severity: warning
- For: 10m
- Expression: `max by (instance) (vllm:num_requests_waiting) > 32` or
  `max by (instance) (sglang:num_queue_reqs) > 32`
- Meaning: sustained waiting queue above `spec.alerts.queue_depth`.
- Runbook:
  1. Confirm the queue is not draining and latency is rising.
  2. Check whether a small number of long prompts is monopolizing decode.
  3. Check runtime admission/concurrency limits.
  4. Add replicas or reduce per-request token budgets.
  5. Investigate a stalled GPU or model backend.

### <a id="triton-request-failure-ratio-high"></a>TritonRequestFailureRatioHigh

- Severity: warning
- For: 5m
- Expression: `rate(nv_inference_request_failure[5m])` divided by
  success + failure, above `spec.alerts.request_failure_ratio`.
- Meaning: a sustained Triton failure ratio.
- Runbook:
  1. Inspect Triton server and backend logs for the failure reason.
  2. Check model repository/version, GPU memory, and input validation.
  3. Check whether a specific model dominates failures.
  4. Roll back the model or configuration if failures started after a deploy.
  5. Triton failure counters may have reason labels; use them for triage.

## Gateway rules

### <a id="gateway-exporter-down"></a>GatewayExporterDown

- Severity: critical
- For: 3m
- Expression: `up{job=~"gateway-.+"} == 0`
- Meaning: the gateway metrics endpoint is unreachable.
- Runbook:
  1. Check the gateway process/container and its metrics port.
  2. Verify `metrics_path` and network policy.
  3. Check gateway logs for listener or auth failures.
  4. Confirm traffic failover; the data plane may be serving while metrics are
     down.

### <a id="gateway-request-failure-ratio-high"></a>GatewayRequestFailureRatioHigh

- Severity: warning
- For: 5m
- Expression: `rate(pai_gateway_upstream_errors_total[5m])` divided by
  `rate(pai_gateway_requests_total[5m])`, above
  `spec.alerts.request_failure_ratio`.
- Meaning: sustained upstream error ratio.
- Runbook:
  1. Check which upstream is failing (`pai_gateway_upstream_up`).
  2. Check inference runtime health and latency.
  3. Check gateway timeout/retry settings and connection reuse.
  4. Check network/DNS between gateway and upstreams.
  5. Roll back a bad upstream deployment if correlated.

### <a id="gateway-p95-latency-high"></a>GatewayP95LatencyHigh

- Severity: warning
- For: 10m
- Expression: p95 of `pai_gateway_request_duration_seconds_bucket` above
  `spec.alerts.p95_latency_seconds`.
- Meaning: sustained gateway p95 latency.
- Runbook:
  1. Separate gateway overhead from inference latency using both dashboards.
  2. Check active/streaming request counts and upstream health.
  3. Check gateway CPU, connection pools, and retry storms.
  4. Confirm the gateway emits a histogram. If it emits only a summary, this
     rule has no series; use the average latency panel and investigate the
     gateway instrumentation.
  5. Scale the gateway or upstream capacity.

### <a id="gateway-upstream-down"></a>GatewayUpstreamDown

- Severity: critical
- For: 5m
- Expression: `pai_gateway_upstream_up == 0`
- Meaning: the gateway marks an upstream unhealthy.
- Runbook:
  1. Check the upstream runtime directly.
  2. Check DNS, network policy, TLS, and auth between gateway and upstream.
  3. Confirm the gateway's health-check path and timeout.
  4. Fail over or restart the affected upstream.
  5. Verify `pai_gateway_upstream_up` returns 1.

## Platform rules

### <a id="prometheus-config-reload-failed"></a>PrometheusConfigReloadFailed

- Severity: warning
- For: 10m
- Expression: `prometheus_config_last_reload_successful == 0`
- Meaning: Prometheus rejected its last configuration reload and may be running
  stale configuration.
- Runbook:
  1. Run `promtool check config /etc/prometheus/prometheus.yml` in the
     Prometheus container or against the rendered file.
  2. Check Prometheus logs for the parse error.
  3. Fix the generated YAML or extension and reload.
  4. This package writes valid YAML, but manual mounts or extra files can break
     it.

### <a id="prometheus-rule-evaluation-failures"></a>PrometheusRuleEvaluationFailures

- Severity: warning
- For: 5m
- Expression: `increase(prometheus_rule_evaluation_failures_total[10m]) > 0`
- Meaning: one or more rule groups failed to evaluate.
- Runbook:
  1. Check Prometheus logs for the rule name/group.
  2. Run `promtool check rules` on the generated files.
  3. Check remote-read/query dependencies and memory limits.
  4. Restore the last known-good rules and re-render.

### <a id="otel-collector-down"></a>OtelCollectorDown

- Severity: warning
- For: 5m
- Expression: `up{job="otel-collector"} == 0`
- Meaning: OTLP metrics/logs/traces ingestion is unavailable.
- Runbook:
  1. Check the collector container and its config.
  2. Check OTLP receiver ports 4317/4318 and firewall.
  3. Check exporter failures to Loki/Tempo (collector logs).
  4. Core mode without Loki/Tempo produces expected export errors for log/trace
     pipelines; disable those pipelines or use the full profile.
  5. Verify `up{job="otel-collector"}` returns 1.

## Validation notes

- Every generated rule is checked for required fields, severity, runbook URL,
  duration, and a non-empty expression.
- The repository's conservative PromQL validator catches unbalanced delimiters,
  dangling operators, empty aggregations, and malformed range selectors. It is
  not a full parser.
- If `promtool` is installed, the test suite runs `promtool check rules` against
  all generated files. Otherwise that test is skipped with a clear message. The
  default verification report states which happened.
- The package does not claim full PromQL validation without `promtool`.
- Runbook URLs point at anchors on this page, for example
  `#gpu-exporter-down`.