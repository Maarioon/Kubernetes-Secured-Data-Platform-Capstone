# Architecture

![Architecture](architecture.svg)

Only signed, pinned, resource-limited, non-root images are admitted into `data-platform`. Network traffic is denied by default and opened per workload. Workloads emit OTLP to a collector that fans out to Loki and Prometheus, visualised in Grafana.
