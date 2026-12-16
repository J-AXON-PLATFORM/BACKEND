# Estrategia de observabilidad

> **Clasificación:** CONDICIONAL  
> **Instancia J-AXON:** CKP-JAXON-005 | 2026-09-29.

## Propósito

Permitir responder qué está ocurriendo, por qué y qué capacidades están afectadas, sin convertir observabilidad en dependencia crítica del core.

## Stack inicial on-premise

- **Prometheus** para métricas;
- **Loki** para logs;
- **Tempo** para trazas;
- **Grafana** para dashboards/consulta;
- sin HA inicial obligatoria;
- PostgreSQL de negocio no se usa como backend de telemetría.

La aplicación produce estándares/desacoplamiento: Micrometer/Prometheus-compatible metrics, OpenTelemetry y logs JSON estructurados.

## Estado implementado en backend -- TEC-OPS-002a, TEC-OPS-003a y TEC-OPS-004a

El backend produce logs JSON estructurados, expone métricas Prometheus mediante Actuator e instrumenta trazas con OpenTelemetry y propagación W3C. La aplicación no instala ni requiere Loki, Prometheus, Grafana, Tempo u otro collector para arrancar; la pérdida del destino de telemetría no es una dependencia crítica del core.

En Local, la exportación OTLP está desactivada por defecto. Solo la exportación de trazas puede habilitarse mediante configuración explícita; los exportadores OTLP de logs y métricas permanecen desactivados. No se implementan dashboards, alertas, retención centralizada ni infraestructura de observabilidad en este bloque.

## Estado implementado en QA local -- OLA7-OBS-001a, AC-JAXON-112

`backend/deploy/qa/observability/` despliega en la QA local un plano separado (Grafana OSS 13.3.3, Prometheus 3.17.0, Loki 3.7.11, Tempo 3.1.2, Grafana Alloy 1.23.0, por digest, versiones actualizadas por `AC-JAXON-113`). Solo Grafana publica `127.0.0.1:3001`; el resto vive en una red interna a la que únicamente se une `backend`. Alloy lee read-only un fichero JSON rotado y limitado (10 MB, 14 ficheros, 256 MB) además del stdout que se conserva, y recibe trazas OTLP/HTTP con sampling 10 % que reenvía solo a Tempo. Sin Docker socket, PostgreSQL, plugins, SaaS ni canal externo.

- Retención QA 14 días probada efectivamente en métricas, logs y trazas.
- Cinco dashboards provisionados que distinguen cero, error y `SIN SEÑAL`.
- Alertas locales sobre métricas reales, con duración, severidad, mínimo de tráfico en ratios/percentiles y runbook (`deploy/qa/observability/RUNBOOK.md`); `NoData` no equivale a OK.
- La caída total del plano no afecta readiness ni operaciones del core.
- Excepciones de vulnerabilidad exclusivamente QA, exactas por digest, con plazo máximo de 30 días y vencimiento actual 2027-01-14 para las cinco imágenes (ola Go stdlib/`x/net` del 2026-12-16 en todas, además de las CVE propias de Grafana y Tempo). Documentadas en el manifiesto y el runbook.

Limitación aceptada por LUIS el 2026-12-01: el backend actual no emite líneas de log por petición ordinaria, por lo que en QA real no es posible localizar un log por `correlationId` de una petición normal; la cadena log→traza está probada en aislamiento y funcionará sin cambios de observabilidad cuando el backend registre peticiones, lo que requiere una tarea posterior y autorización propia.

Production, canal externo de alertas, SLO, métricas de host/backup/PostgreSQL nativo y tail sampling siguen pendientes.

## Señales

- logs;
- métricas;
- trazas;
- health;
- alertas;
- eventos/estado operativo relevantes.

## Dashboards iniciales

1. J-AXON Overview;
2. Collector / Agents;
3. Backend / PostgreSQL;
4. Integrations (IA, n8n, SFTPGo, DocumentStorage);
5. Operations (backups, disk, restore/deployment/version, alertas).

## Correlación

- `correlationId` operativo end-to-end;
- `traceId` para tracing;
- `taskId`, `jobId`, `executionId` siguen siendo identidades de negocio/flujo separadas;
- no convertir IDs de alta cardinalidad en labels de Prometheus.

## Retención

- Production: logs 30 d, métricas 90 d, trazas 7 d;
- Development: 7 d;
- Test: efímero;
- QA: 14 d;
- Local: sin centralización obligatoria;
- auditoría de negocio/seguridad permanece separada con retención propia de 5 años.

## Sampling

- errores: aspiración de 100 % cuando sea técnicamente posible/seguro; el head sampling inicial no lo garantiza;
- operaciones normales: 10 % inicial, configurable;
- no registrar contenido sensible indiscriminadamente.

## Regla de fallo

Grafana/Prometheus/Loki/Tempo caídos degradan diagnóstico/alertas pero no deben tumbar Identity, Inventory, Collector o Support.

## Privacidad y coste

- redactar secretos;
- minimizar PII;
- controlar acceso;
- limitar cardinalidad;
- usar sampling/retención/niveles de log;
- no guardar telemetría ilimitada.
