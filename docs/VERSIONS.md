# Sürümler

## Araçlar

Ekipteki herkesin bilgisayarında aynı sürümler kurulu olmalı.

| Araç | Sürüm | Kontrol komutu |
|---|---|---|
| Docker Desktop | 4.99.0 (245822) | `docker version --format "{{.Server.Platform.Name}}"` |
| Git | 2.55.0 | `git --version` |
| SUMO | 1.28.0 | `sumo --version` |
| Python | 3.12.10 | `python --version` |

Docker Desktop ayarları: otomatik güncelleme kapalı; 8 GB bellek ve 4 CPU (WSL 2 kullanıldığı için `%UserProfile%\.wslconfig` dosyasında `memory=8GB`, `processors=4`).

## Docker imajları

`docker images --digests` çıktısı (2026-12-11). Ekipteki herkesin çıktısındaki DIGEST sütunu birebir aynı olmalı.

`python:3.12-slim` etiketi zamanla yeni sürüme taşınıyor; aynı imajı almak için digest ile indirin:

```
docker pull python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
docker tag python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 python:3.12-slim
```

```
REPOSITORY                     TAG                                     DIGEST                                                                    IMAGE ID       CREATED         SIZE
python                         3.12-slim                               sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016   5b5fe805d367   2 weeks ago     179MB
clickhouse/clickhouse-server   25.8                                    sha256:0152dd511befe6a2c2ef53e930726179669b08116da78500b37c51c96ff5ee77   0152dd511bef   3 months ago    1.05GB
apache/spark                   4.0.2-scala2.13-java17-python3-ubuntu   sha256:87e5d6062e955a045b68376bbf97487d5057ecd8f4f896fb0590339981645de3   87e5d6062e95   10 months ago   2.11GB
apache/kafka                   4.1.1                                   sha256:0bc1bb2478f45b6cea78864df86acdc11e8df2c5172477819a4d12942cbe5d40   0bc1bb2478f4   13 months ago   667MB
grafana/grafana                12.2.0                                  sha256:74144189b38447facf737dfd0f3906e42e0776212bf575dc3334c3609183adf7   74144189b384   14 months ago   974MB
```

## Grafana eklentisi

`grafana-clickhouse-datasource` 4.23.5 (`docker-compose.yml` içinde `GF_PLUGINS_PREINSTALL_SYNC` ile sabitlendi).
