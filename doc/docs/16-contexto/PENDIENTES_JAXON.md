# Pendientes y orden de continuación -- J-AXON

> **Clasificación:** CONDICIONAL, activa para continuidad.  
> **Checkpoint externo:** CKP-JAXON-005 | 2026-09-29.  
> **Estado:** baseline `DESIGN_READY`; implementación técnica de OLA 0 cerrada con supply-chain multirepo; `PRODUCTION_READY = NO`.

## Punto de reanudación

No reabrir AC-JAXON-001..110 ni los Lotes 30--54 salvo instrucción expresa o contradicción documental real.

La baseline técnica de OLA 0 fue completada y verificada. `OLA1-IAM-001a` incorpora la primera funcionalidad: tablas exclusivamente en `identity`, login, `/auth/me`, sesión opaca, bootstrap, límites de intentos, outbox productor, UI mínima y Playwright real. El bloque fue completado, integrado y verificado el 2026-10-11.

La baseline técnica planificada para OLA 0 queda cerrada. `OLA1-INV-001a` completó, integró y verificó el corte mínimo de Inventory: correcciones acotadas de sesión, alta y consulta por ID para `IT_OPERATOR`, persistencia y outbox `ASSET_CREATED`, UI y E2E real. Los incrementos posteriores avanzaron Agent, SFTP, Collector y SSE solo en los cortes descritos a continuación; el resto no autorizado continúa pendiente.

`OLA2-AGT-001a` implementó pre-registro, identidad técnica y clave Ed25519; `OLA2-SFTP-001a` añadió después SFTPGo Local/Test, activación y verificación de conexión; `OLA2-SNP-001a` completó el primer snapshot técnico puntual y su transferencia atómica.

`OLA2-SFTP-001a` está completado, integrado y verificado. Añade únicamente imagen SFTPGo Local/Test reproducible, cuenta y buzón lógico aislados, activación idempotente a `ACTIVE`, host key Ed25519 preprovisionada, configuración/verificación Paramiko y UI/E2E multirepo. No añade snapshots, transferencia funcional, polling, tareas, spool, procesamiento Collector, SSE, revocación, rotación ni Production.

`OLA2-SNP-001a` está completado, integrado y verificado. Añade solo recolección mínima POSIX/Linux, validación Agent 1.0 offline y transferencia `/snapshots/{messageId}.json.part -> .json`, más el virtual folder/perfil SFTPGo requerido. No procesa ni persiste el snapshot en Collector y no añade migraciones, contratos, frontend, workflows, polling, retries, spool, tareas, SSE, revocación, rotación o Production.

`OLA2-COL-001a` está completado, integrado y verificado. Añade montaje read-only del volumen SFTPGo, reconciliación acotada, validación Agent 1.0/identidad, ledger y observaciones en `collector`, deduplicación/conflictos, `GET /assets/{assetId}/technical-state` y UI técnica separada de Inventory. No modifica contratos ni `automation-collector`, y no añade polling Agent, tareas/respuestas, spool, SSE, cuarentena, borrado/purga, revocación, rotación, Discovery o Production.

`OLA2-SSE-001a` está completado, integrado y verificado. Añade el aviso selectivo `ASSET_TECHNICAL_STATE_UPDATED` posterior al commit, stream autenticado por activo, límites/heartbeat/timeout, correlación asíncrona y métricas, más invalidación exacta y refetch REST en frontend. Añade OpenAPI 2.1 compatible y mantiene inmutables 1.0/1.1/2.0 y Agent 1.0. No añade replay, broker, polling Agent, tareas/respuestas, spool, otros eventos SSE, migraciones, cambios en `automation-collector` o Production.

`OLA2-STA-001a` está completado, integrado y verificado. Añade `UNKNOWN|ONLINE|OFFLINE` derivado al consultar un Agent, evidencia `lastSeenAt`/`lastSnapshotAt` solo desde snapshots aceptados, umbral configurable de cinco minutos, gauges agregados y UI estricta segmentada por usuario. Añade OpenAPI 2.2 compatible y mantiene inmutables 1.0/1.1/2.0/2.1 y Agent 1.0. No añade migración, scheduler, polling, heartbeat, evento SSE, cambios en `automation-collector` o Production.

`OLA2-TSK-001a` está completado, integrado y verificado en los tres repositorios. `AUTOMATION-COLLECTOR#7`, `FRONTEND#11` y `BACKEND#23` tienen CI de PR/post-merge verde. El corte añade solo la vertical explícita `COLLECT_SNAPSHOT`: ejecución de los contratos Task/Result Agent 1.0 existentes, migración y lifecycle Collector, `/tasks` y `/responses` SFTP aislados, runner foreground con ledger/reinicio, REST/UI manual y OpenAPI 2.3 compatible. No añade otros tipos, retries burst, spool general, periodicidad, daemon, nuevo SSE, Discovery o Production.

`OLA2-RSL-001a` está completado, integrado y verificado. `AUTOMATION-COLLECTOR#8`, squash `bc508336af7c2082a2a36e20c1dd180d4507c169`, tiene CI de PR `39254574671` y post-merge `39254685186` verde. El corte añade solo cinco intentos máximos por episodio para entregar un Result terminal durable, con primer intento inmediato, exponential full jitter base 5 s/cap 300 s, clasificación cerrada y reinicio sin reejecutar `COLLECT_SNAPSHOT`. No modifica contratos, dependencias o workflows y no añade spool general, retries de polling/snapshots/capabilities, periodicidad, daemon, otros tipos, nuevos SSE, Discovery o Production.

`OLA3-SUP-001a` está completado, integrado y verificado en `frontend` y `backend`. `FRONTEND#12`, squash `aa1995484e1ce7b45eae2ad4bbccf7847a9547e5`, tuvo CI verde `39309591894` de PR y `39309969666` post-merge; `BACKEND#26`, squash `10883a944377cc97a8ec2fec34a5d13574f76a40`, tuvo CI verde `39341186082` de PR y `39343168032` post-merge. El corte añade solo alta y consulta individual de tickets propios para `IT_OPERATOR`, validación opcional de activo por contrato Inventory, persistencia/outbox Support, UI estricta y OpenAPI 2.4 compatible. No añade listado, lifecycle, asignación, comentarios, adjuntos, SSE, IA, Automation, consumidor outbox, cambios en `automation-collector` o Production.

`OLA3-SUP-002a` está completado, integrado y verificado en `frontend` y `backend`. `FRONTEND#13`, squash `82ac1bead85a0b660cbbc51ffbd9981bf96c1f31`, tuvo CI verde `39472237415` de PR y `39472574612` post-merge; `BACKEND#28`, squash `f641e4abcdedc9f332072759489fadd61d91af1d`, tuvo CI verde `39472965325` de PR y `39475825907` post-merge. El corte añade listado paginado de tickets propios y conversación `PUBLIC` append-only, ownership sin enumeración, outbox `TICKET_COMMENT_ADDED` mínimo, UI estricta y OpenAPI 2.5 compatible. No añade búsqueda/listado global, notas internas, lifecycle, asignación, adjuntos, edición/borrado, SSE, IA, Automation, consumidor outbox, cambios en `automation-collector` o Production.

`OLA3-SUP-002b` está completado, integrado y verificado en `frontend` y `backend`. `FRONTEND#14`, squash `e4f27bc765ee1446ba0b915c6c94618072b8f820`, tuvo CI verde `39508796592` de PR y `39509165232` post-merge; `BACKEND#30`, squash `fb0a726725796d7b367567458023fce030d2f305`, tuvo CI verde `39509548841` de PR y `39511809204` post-merge. Corrige el defecto histórico del listado de `OLA3-SUP-002a`: devuelve resúmenes cerrados sin `description`, no selecciona esa columna, conserva el detalle individual completo y publica OpenAPI 3.0. No añade migraciones, datos, dependencias, cambios de ownership/paginación/comentarios/outbox, lifecycle, búsqueda global, notas internas, `automation-collector` o Production.

`OLA1-IAM-002a` está completado, integrado y verificado en `frontend` y `backend`. `FRONTEND#15`, squash `1347f7f4006dbcbef0eff5d9c03b50ec410f2e76`, tuvo CI verde `39537607523` de PR y `39537884458` post-merge; `BACKEND#32`, squash `b8c9f354c82a7bc849e112512e7ea2746752ba7f`, tuvo CI verde `39539823211` de PR y `39541562446` post-merge. Añade logout aislado de la sesión actual, alta de usuarios `ACTIVE` exclusiva de `SYSTEM_ADMIN`, roles v1 explícitos, outbox Identity, UI estricta y OpenAPI 3.1 compatible. No añade gestión posterior de usuarios, reset de contraseña, revocación global, MFA, SSO, cambios en `automation-collector` o Production. La fixture SFTPGo conserva 2.7.6 y actualiza únicamente su builder a Go 1.26.10 para cerrar `GO-2026-6809`.

`OLA3-SUP-003a` está completado, integrado y verificado en `frontend` y `backend`. `FRONTEND#16`, squash `d39fcbdd38ebdddf04d3a143909e43cc6fb72fdc`, tuvo CI verde `39589547411` de PR y `39589902859` post-merge; `BACKEND#34`, squash `4fd0137edec6247e2c208cd93b180d5009925527`, tuvo CI verde `39590317308` de PR y `39593017095` post-merge. Añade bandeja paginada para `SUPPORT_TECHNICIAN`, detalle y conversación `PUBLIC` de solo lectura, claim concurrente/idempotente con `expectedVersion`, outbox `TICKET_ASSIGNED`, UI estricta y OpenAPI 4.0. No añade comentarios técnicos, notas internas, cambios de estado/prioridad, reasignación, resolución/cierre/reapertura, adjuntos, búsqueda global, SSE, IA, Automation, consumidor outbox, cambios en `automation-collector` o Production.

`OLA3-SUP-004a` está completado, integrado y verificado en `frontend` y `backend`. `FRONTEND#17`, squash `32db50cce9933d69b0b6ad7c12e871c491c99243`, tuvo CI verde `39681656581` de PR y `39682015289` post-merge; `BACKEND#36`, squash `ecc497f1b7ab097730efeb80f12aa16aaaea0717`, tuvo CI definitiva verde `39682421438` de PR y `39688305298` post-merge. Añade conversación combinada `PUBLIC|INTERNAL` solo para el técnico actualmente asignado, mantiene requester y lectura pre-claim exclusivamente `PUBLIC`, persiste `TICKET_COMMENT_ADDED` con payload mínimo, incorpora migración segura, UI estricta y OpenAPI 4.1 compatible. No añade cambios de estado/prioridad, reasignación, resolución/cierre/reapertura, adjuntos, búsqueda global, SSE, IA, Automation, consumidor outbox, cambios en `automation-collector` o Production.

`OLA3-SUP-004b` + `TEC-QLT-005a` está completado, integrado y verificado exclusivamente en `backend`. `BACKEND#38`, squash `f46ba60ba6f5f276e630309958656e07369f2c31`, tuvo CI verde `39716165236` de PR y `39718160097` post-merge. Corrige `TICKET_COMMENT_ADDED.resource_version` requester mediante lectura bloqueante de la versión vigente sin mutar el ticket, y estabiliza solo la prueba SSE con una espera observable acotada; 20/20 repeticiones SSE y 101/101 pruebas de `clean verify` quedaron verdes. No cambia contratos, migraciones, payloads, dependencias, lógica productiva SSE, `frontend`, `automation-collector` o Production.

`TEC-QLT-006a` está completado, integrado y verificado bajo `AC-JAXON-076`. `BACKEND#41`, squash `7c3233b5efd8242ac42222154e99070728957422`, tuvo run definitivo de PR `39874341640` y post-merge `39876819453` verdes; la rama local y remota fue eliminada. Añade exclusivamente una caché BuildKit exacta para SFTPGo Local/Test y conserva pruebas upstream, `govulncheck`, runtime, Trivy, SBOM y gates posteriores. No cambia producto, contratos, datos, otros repositorios o Production.

`OLA3-SUP-005a` está completado, integrado y verificado. `FRONTEND#18`, squash `64dee5fede9f9d7d1abf13e2f115c87b7e2f9260`, tuvo runs verdes `39924355831` y `39924662623`; `BACKEND#42`, squash `cad9f30849d745ca88651c0bc9d8bb618f3d33f9`, tuvo runs verdes `39955461750` y `39958345344`. Añade prioridad oficial y solo las tres transiciones no terminales autorizadas, concurrencia optimista/no-op, eventos mínimos, OpenAPI 4.2 y UI estricta.

`OLA3-SUP-006a` + `TEC-QLT-007a` está completado, integrado y verificado. `FRONTEND#19`, squash `65c9a5ecd3b78cd4306ecc281f2f4f65a2b6f5c8`, tuvo runs verdes `40004926261` y `40005341450`; `BACKEND#43`, squash `8593e02c4a9b69be5121d953a24834ba93e10dd1`, tuvo runs verdes `40005994234` y `40008967710`. Los cuatro runs se clasificaron `PLATFORM_FULL`.

`OLA4-DIS-001a` + `TEC-QLT-008a` está completado, integrado y verificado. `FRONTEND#21`, squash `3624adab3bf8f418e6c1e46e5820b83fc73f7b07`, tuvo runs verdes `40050022669` y `40050263740`; `BACKEND#44`, squash `72a1deab9a0fd7685fdc9da266c7cb4d68bdb5fc`, tuvo runs verdes `40061731474` y `40063098808`. Los cuatro runs definitivos se clasificaron `PLATFORM_FULL`.

`OLA4-DIS-002a` está completado, integrado y verificado. `AUTOMATION-COLLECTOR#9`, squash `ba98aa904ce6d3deaaa91d27ec7752828f641ac3`, tuvo runs verdes `40113410669`/`40113466098`; `FRONTEND#22`, squash `800554785970c262eaee3effde7a8d34888c5ae1`, `40133522732`/`40133626229`; y `BACKEND#45`, squash `920cefbff0977d886a2447796846adf076556955`, `40133928890`/`40134154144`.

`OLA4-DIS-003a` está completado, integrado y verificado. `AUTOMATION-COLLECTOR#10`, `FRONTEND#23` y `BACKEND#46` tienen CI de PR/post-merge verde y `AC-JAXON-081` está cerrado.

`OLA4-DIS-004a` está completado, integrado y verificado. `AUTOMATION-COLLECTOR#11`, `FRONTEND#24` y `BACKEND#47` tienen CI de PR/post-merge verde; el squash backend es `086ddb8340b3cb861fa5aa7fc2e435a137385c53` y sus runs definitivos son `40344101014`/`40347343505`. Añade solo creación/consulta de jobs `BASIC`, persistencia/outbox Discovery, TTL y exclusión no terminal, publicación/reconciliación `/jobs`, OpenAPI 5.1 y UI `IT_OPERATOR`.

`OLA4-DIS-005a` está completado, integrado y verificado. `AUTOMATION-COLLECTOR#12`, squash `3dac71ca95442e4f50e77dd2a172b561ca49face`, tuvo runs verdes `40398561696`/`40398712766`; `BACKEND#48`, squash `1e01e7774e1446ae2aadab0320654d82186f7a90`, tuvo runs verdes `40398914418`/`40402246330`. Añade solo `run-once`, ejecución `BASIC`, Discovery Result 1.0 y entrega atómica `/results`.

`OLA4-DIS-006a` está completado, integrado y verificado. `BACKEND#49`, squash `93e313172b013652a9b289bc3207716fa8d8aa1d`, tuvo runs verdes `40541202943`/`40544632304`; `FRONTEND#25`, squash `2aa8131aae52dcbe381eee115fa6b821ade8e2e5`, `40603866441`/`40604192213`. Añade ingestión, terminalización, dispositivos `UNREVIEWED`, OpenAPI 5.2 y consulta/UI paginada.

`OLA4-DIS-007a` está completado, integrado y verificado. `BACKEND#50`, `BACKEND#51` y `FRONTEND#26` tienen CI de PR/post-merge verde; añade únicamente transición individual `UNREVIEWED -> IGNORED`, revisión interna, outbox y OpenAPI 6.0.

`OLA4-DIS-008a` está completado, integrado y verificado. `BACKEND#52`, squash `c4b512cb0e33a741b8f642bdc729470268a67dbe`, tuvo runs verdes `40910433400`/`40911013824`; `FRONTEND#27`, squash `3020c61a9955ae1522d06993d1f44555ac3a4768`, `40956938534`/`40957203933`, todos `APPLICATION`.

`OLA4-DIS-008b` está completado, integrado y verificado. `BACKEND#53`, squash `d4bedc3d0a41fbc1c01906ea7fc982471f1e1296`, tuvo runs verdes `40991703548`/`40992009318`; `FRONTEND#28`, squash `149639bd7ac0d99cbf3e89e29623cbddbf6eeecd`, `40995034437`/`40995224824`, todos `APPLICATION`. `AC-JAXON-087` registra este cierre retrospectivo.

`OLA5-AI-001a` está implementado, integrado y verificado. `BACKEND#54`, squash `313d9f73cc49961f4e42142cff1fce689e6b9009`, tuvo runs verdes `41149877754`/`41170449520`; `FRONTEND#29`, squash `7da1aad9f7e170047f0766433b0a7da330c885d3`, tuvo run definitivo de PR verde `41176507353`; y el correctivo `FRONTEND#30`, squash `398f378623e2a7344b3d12735db3fa230f687415`, tuvo runs verdes `41178622529`/`41178932736`. El post-merge inicial `41176823480` falló cerrado y quedó corregido por `FRONTEND#30`.

`OLA5-AI-002a` está implementado, integrado y verificado. `BACKEND#55`, squash `6c3af48adc6d5e47300e0f0594c12b6446ba727b`, tuvo runs verdes `41793828114`/`41796603333`; `FRONTEND#31`, squash `492f6489e0fab9710c90b3ec649087dca86ebfcb`, `41838139926`/`41871072289`, todos `PLATFORM_FULL`. `AC-JAXON-089` está cerrado.

`OLA5-AI-003a` está implementado, integrado y verificado. `BACKEND#56`, squash `a7b0e7b6f4272cc789fa665c82bedcb48d0d3773`, tuvo runs verdes `44970942336`/`44971217429` `APPLICATION`; `BACKEND#57`, squash `d9c683d8cb7cf2bed2c2aaaaf4ca16a8c73dbecd`, tuvo un run inicial fallido no relanzado `45063540936` y runs verdes `45070162465`/`45072019867`; `FRONTEND#33`, squash `7753720ca00c95e752eddc9597b732658721889b`, `45081609985`/`45081921049`, todos los definitivos `PLATFORM_FULL` salvo `BACKEND#56`. `AC-JAXON-090` está cerrado.

`OLA5-AI-006a` está implementado, integrado y verificado. `BACKEND#58`, squash `023dfb1013fa990503d1391ad8ad4e3eb5fcdcc0`, runs `45716546345`/`45716961280` `APPLICATION`; `BACKEND#59` (excepción SFTPGo `otel v1.47.0`, `GO-2026-6974`), squash `906ce26402466a92773505c211006b86b6a0474d`, runs `45724721314`/`45726737596` `PLATFORM_FULL`; `FRONTEND#34`, squash `22bf56b0c71f1017eb2eda6d06dfa32285c5d3f7`, runs `45728468655`/`45728741818` `APPLICATION`; todos verdes. `AC-JAXON-091` está cerrado.

`OLA6-AUD-001a` está implementado, integrado y verificado. `BACKEND#60`, squash `39c7e3e8421df5fdf2e9351ece6cc84ea7838e93`, tuvo runs verdes `45737955090`/`45738252868`; `FRONTEND#35`, squash `258ad71b7231a10c7745dc525d642cab7049ef81`, tuvo runs verdes `45738687328`/`45738890038`, todos `APPLICATION`. El run frontend `45738637595` fue cancelado deliberadamente para corregir `git diff --check`, no por fallo de pruebas. `AC-JAXON-092` está cerrado.

`OLA6-AUD-001b` está implementado, integrado y verificado exclusivamente en backend. `BACKEND#61`, squash `118f03c6e59d0191209a5236c1e6267ae83244aa`, tuvo runs verdes `45750761024`/`45751069123` `APPLICATION`; la rama técnica fue eliminada. `AC-JAXON-094` ratifica retrospectivamente `roles` como una única cadena canónica separada por `|` y registra que la implementación precedió a la ratificación formal. 1.0 histórico, OpenAPI 8.3, frontend y `automation-collector` permanecieron intactos. Otros eventos, backfill, reportes, purga, reproceso de `FAILED` y Production siguen pendientes.

Su cierre documental quedó integrado mediante `BACKEND#62`, squash `ad65931b731bc7e610c34de6cdc34f2584cf06d6`, con runs verdes `45752656382`/`45752745809` `DOCS_ONLY`. `OLA6-AUD-001c`--`001g` quedaron integrados mediante `BACKEND#63..67`; `001h` mediante `BACKEND#68`; `001i` mediante `BACKEND#69`; y `001j` mediante `BACKEND#70`, squash `abafd2accecdbf6d232a5e435e5a529819e5e7a4`, con runs verdes `45952762447`/`45953995149` `APPLICATION`, ambos `run_attempt=1`.

`OLA6-RPT-001a/001b` están implementados, integrados y verificados bajo `AC-JAXON-103/104`. `BACKEND#71`, squash `609dc8d79ba269223cfbf1c181e2edc571934f69`, tuvo runs verdes `46026385315`/`46027850765`; `FRONTEND#36`, squash `3901ca74c9dad4d0084cabcea29b7b548df6f89e`, tuvo runs verdes `46066833059`/`46067103819`. Los cuatro clasificaron `APPLICATION`, finalizaron en `run_attempt=1` y las ramas remotas fueron eliminadas.

`OLA6-AUT-001a` está implementado, integrado y verificado bajo `AC-JAXON-105`. `BACKEND#73`, squash `fba8cd5747015424a8bfeb66a4f09afb3caba0c7`, tuvo runs verdes `46107806758`/`46108784813`; `FRONTEND#37`, squash `829534145329c9f93fb32d14b7c35012e30e0a63`, tuvo runs verdes `46111702406`/`46111890677`. Los cuatro clasificaron `APPLICATION`, finalizaron en `run_attempt=1` y las ramas funcionales fueron eliminadas. El corte se limita a una regla interna, notificación in-app propia, Audit terminal y OpenAPI 8.5; n8n, SSE, polling, reproceso, otros canales y Production siguen pendientes y no autorizados.

`AC-JAXON-106` cierra funcionalmente OLA 6 sin n8n. `RF-AUT-006|007` y `HU-AUT-006` quedan `DIFERIDO_CONDICIONAL`, no implementados, cancelados, `DONE` ni verificados. `SPIKE-OLA7-READINESS-001` quedó completado como análisis y propuso `OLA7-PKG-001a`; el bloque fue autorizado después por `AC-JAXON-107`, integrado y verificado.

`OLA7-PKG-001a` está implementado, integrado y verificado exclusivamente en `automation-collector`. `AUTOMATION-COLLECTOR#13`, squash `adf91d0433f48859ae3b9ae3a279efca39b987c6`, tuvo runs verdes `46233490795`/`46233571193`, ambos en primer intento. PyInstaller 6.22.3 genera bundles Linux x86_64 `onedir` separados, con contratos segregados, manifests SHA-256 cerrados, pruebas negativas y smoke externo sin entorno editable. La rama remota fue eliminada y no se publicaron artefactos.

`OLA7-SC-001a` está implementado, integrado y verificado exclusivamente en `automation-collector`. `AUTOMATION-COLLECTOR#14`, squash `50f6be1fe328d48bf3c5ba4121adcbce6e41533b`, tuvo PR verde `46273552084`; su post-merge `46273705752` falló antes de crear release porque el token de integración no podía leer `/immutable-releases`. El correctivo mínimo autorizado `AUTOMATION-COLLECTOR#15`, squash `57af1e06e04a131a2f3eed95bbf1525099883c4b`, tuvo runs verdes `46274223800`/`46274349001`. Este último publicó exactamente ocho assets con SBOM CycloneDX, SHA-256 y provenance en la prerelease inmutable `automation-collector-dev-57af1e06e04a131a2f3eed95bbf1525099883c4b`; tag y release apuntan al SHA exacto. No existen Packages, registry, release estable, promoción efectiva, QA o Production.

`OLA7-SC-002a` está implementado, integrado y verificado en `backend` y `frontend`. `BACKEND#78`, squash `606271d6b63eb89a4d7ca5048646d6d19fd121cf`, tuvo runs verdes `46284566039`/`46287068485` y publicó `backend@sha256:7bd471a71bbc3ed636e940de678b80facc9df44dde7b985ab02d86be2f21c932`. `FRONTEND#38`, squash `dc069e9189fdefc49f7b331bbe25749c0616a3e7`, tuvo runs verdes `46290430950`/`46290784817` y publicó `frontend@sha256:7e8a139895294bf67384a5c7a7195aacaa5df74eb489087a7deb3dce01dfdaa8`. Ambas imágenes `linux/amd64` fueron descargadas por digest, verificadas no-root/read-only, escaneadas con 0 HIGH/CRITICAL y atestiguadas con provenance/SBOM CycloneDX. Los Packages son privados; no se cambió visibilidad o retención.

`SPIKE-AUDIT-001` quedó registrado como análisis previo adoptado por `AC-JAXON-092`.

`SPIKE-AI-GENERATION-001` quedó registrado solo como análisis: comparó generación local, proveedor externo y lifecycle de fuentes; su recomendación de generación local requiere decisiones abiertas de hardware, latencia, pesos, runtime, datos y calidad y no está aprobada.

## Decisiones cerradas adicionales en CKP-JAXON-005

- Lote 49: Support/Tickets lifecycle, prioridades, asignación, conversación, adjuntos, cierre/reapertura, permisos e integración IA/Automation.
- Lote 50: Inventory administrativo, tipos, responsable/ubicación, baseline técnica aceptada, Discovery create/link y concurrencia.
- Lote 51: catálogo read-only de tareas Collector, capabilities, lifecycle, límites y permisos.
- Lote 52: AuditEvent, catálogo auditable, acceso/filtros, reportes Assets/Agents/Tickets y CSV.
- Lote 53: contratos públicos in-process + Transactional Outbox PostgreSQL, `at-least-once`, idempotencia y separación SSE/n8n/AI.
- Lote 54: readiness, UUIDv4, baseline v1 controlada y clasificación de pendientes.

## Pendientes legítimos antes de Production

- hardware Production definitivo y dimensionamiento real;
- medio físico definitivo de `DocumentStorage` (disco/volumen/NAS) y storage real de backups;
- reverse proxy, DNS, PKI/certificados y secret storage concretos;
- owner operativo nominal por instalación y ventana real de soporte;
- política/infra final de deployment según la instalación.
- rulesets/branch protection y Secret Scanning/Push Protection para los repositorios públicos, sujetos a autorización GitHub independiente;
- packaging PyInstaller e imágenes para otros SO/arquitecturas, y promoción efectiva por digest; Linux x86_64/amd64 ya tiene publicación Development inmutable, SBOM CycloneDX y provenance verificadas;
- integración remota y cierre de la baseline QA local; observabilidad centralizada y runbooks operativos Production siguen pendientes;
- base backup+WAL/PITR, backup documental, cifrado y restore integral representativo.
- matriz cerrada de `JAXON_*|PG*|NEXT_PUBLIC_*` por entorno/owner/secreto/default y verificación por owner de políticas Actions; runners estándar públicos no consumen cómputo incluido, pero storage, Packages, caché excedente y larger runners conservan límites/coste.

## Pendientes `EVIDENCE_DRIVEN`

- tuning PostgreSQL/JVM/pools;
- thresholds adicionales de circuit breaker/bulkhead/rate limiting;
- necesidad real de cache/Redis, réplicas o particionamiento;
- capacidad certificada para ~1000 Agents;
- ajustes de límites/defaults de Agent/SFTP/outbox después de pruebas;
- frecuencia operativa final de ciertos drills.
- carga, soak, resiliencia y RTO/RPO representativos para declarar los targets cumplidos.

## Capacidades v1 no cerradas por hardening

- gestión posterior de usuarios/roles y revocación/rotación Agent;
- mutaciones e historial administrativo Inventory;
- tareas Collector distintas de `COLLECT_SNAPSHOT`, spool y servicio operativo completo;
- reasignación, adjuntos y búsqueda Support;
- generación/asistencia RAG y lifecycle de fuentes aún pendiente;
- otros triggers/reglas/acciones/canales Automation.

Estas capacidades requieren implementación o cambio de alcance explícito antes de declarar completo todo el catálogo v1. n8n es `DIFERIDO_CONDICIONAL` y no bloquea el cierre funcional actual de OLA 6.

## Secuencia recomendada de OLA 7

1. `OLA7-PKG-001a` completado: PyInstaller `onedir` Linux x86_64 para ambos programas Python, contratos incluidos, manifests/checksums y smoke desde bundle.
2. `OLA7-SC-001a` completado: publicación Development inmutable, ocho assets, SBOM CycloneDX, SHA-256 y provenance; la promoción futura reutilizará los mismos bytes/digests.
3. `OLA7-SC-002a` completado: imágenes runtime backend/frontend Development en GHCR por digest, SBOM CycloneDX y provenance.
4. `OLA7-QA-001a` completado: Fases A/B integradas y verificadas; `BACKEND#80`/`#81`.
5. `OLA7-DR-001a` completado: mecánica local sintética pgBackRest/restic/manifiesto y restore aislado, integrada mediante `BACKEND#82`; copia externa y restore representativo continúan pendientes.
6. `OLA7-OBS-001a` completado: plano QA local de observabilidad, dashboards, alertas y runbooks integrado mediante `BACKEND#83`; `OLA7-SEC-001a` (`AC-JAXON-113`) renueva/retira sus excepciones CVE; canal externo de alertas, SLO, métricas de host/backup y logging de peticiones con `correlationId` en el backend continúan pendientes. La imagen PostgreSQL/pgvector publicada usada por QA tiene `CVE-2026-124709`/`CVE-2026-107494` en OpenSSL y requiere una tarea separada; las excepciones vigentes (Grafana, Prometheus, Loki, Tempo, Alloy y restic, incluida la ola Go del 2026-12-16) vencen el 2027-01-14; deben retirarse en cuanto existan imágenes oficiales recompiladas con Go 1.26.12/1.27.5 y `x/net` v0.64.0. La imagen SFTPGo publicada (`docker/sftpgo-runtime.Dockerfile`) conserva Go 1.26.11, `x/net` v0.62.0 y `pkg/sftp` v1.13.11 (`GO-2026-7037/7039/7049/7051/7052/7077`) y requiere una tarea separada con publicación autorizada. Riesgo operativo: las revisiones Alpine fijadas por versión exacta (`apk add pkg=x-rN`) dejan de compilar cuando Alpine las retira (ocurrió con busybox r32 en menos de 24 horas); conviene definir una estrategia de mantenimiento. La imagen backend Development publicada por `AC-JAXON-113` no se despliega en QA sin autorización aparte; QA sigue con `backend@sha256:7bd471a7…`, que tiene la misma glibc vulnerable.
7. Evidencia de seguridad, resiliencia, capacidad, soak y RTO/RPO.

Los tres primeros bloques no incluyeron daemon/servicio, nuevas capacidades, otros sistemas operativos, promoción efectiva, QA o Production. El bloque 4 fue completado bajo `AC-JAXON-110`; el bloque 5 fue completado bajo `AC-JAXON-111` y el corte QA local del bloque 6 fue completado bajo `AC-JAXON-112`; su mantenimiento de excepciones está autorizado por `AC-JAXON-113`. La operación DR sobre QA activa, copia externa, Production y el bloque 7 permanecen sin autorización.

## Producto/organización todavía abierto

- stakeholders nominales, fecha objetivo, presupuesto y restricciones regulatorias/proveedor concretas;
- SLA comercial solo si existe contrato/necesidad;
- legal hold/retenciones regulatorias específicas si una organización las exige.

## IA/infra futura abierta sin bloquear core

- proveedor/modelo LLM y embeddings, local vs externo y hardware IA;
- OCR avanzado, reranker, búsqueda híbrida, fine-tuning/agentes autónomos;
- futuro object storage/cloud;
- Vault/OpenBao/otro secret manager empresarial si se requiere;
- Terraform/OpenTofu/otra IaC real cuando se conozca infraestructura.

## Implementación y Git

- Estado remoto histórico verificado el 2026-10-07: organización `J-AXON-PLATFORM` creada y repositorios inicialmente privados `BACKEND`, `FRONTEND` y `AUTOMATION-COLLECTOR`. Estado actual confirmado el 2026-11-28: los tres son públicos por decisión de LUIS. Los nombres lógicos canónicos siguen siendo `backend`, `frontend` y `automation-collector`.
- GitHub trata estos identificadores sin distinción efectiva entre mayúsculas y minúsculas. La organización histórica distinta `j-axon` y sus repositorios preexistentes no fueron modificados y no forman parte del nuevo inicio oficial.
- Los tres repositorios fueron inicializados y publicados en sus alcances autorizados. En `backend`, `develop` apunta al squash de contenedores `90c550714b861beb7d6388cf571744efcda4af8d`; en `frontend`, `main` conserva `ffec9bdd39d5168ed5f7d3bbaa68d5d4bc5860ab` y `develop` apunta al squash `94d8ce2e8dd3309b7683f09041785c000f6fe21d`. En `automation-collector`, `main` apunta a `a1079d8d5bac0d0436daae844e0b1ba9e42a9d12` y `develop` a `a040c5fba34fae22903088b82191e8355deaab26`.
- Estado remoto con el cierre de `TEC-PLT-003a` verificado el 2026-10-08: `Backend CI` fue integrado en `develop` mediante el Pull Request `#1`, fusionado con `Squash and merge` tras verificar en verde la última revisión. El workflow corre en PR hacia `develop/main`, push a `develop` y manualmente; usa Java 25, Maven Wrapper, acciones fijadas por SHA completo y permisos `contents: read`, sin secretos ni despliegues. `main` no fue modificado y puede quedar temporalmente detrás de `develop`.
- Estado remoto frontend verificado el 2026-10-08: `Frontend CI` fue integrado en `develop` mediante el Pull Request `#1`, squash `0a34d6dadacc95351544996235faf6bcb0b21b65`; el run de PR `37849248403` y el post-merge `37849379045` quedaron verdes. Ejecuta `npm ci`, lint, typecheck, Vitest/RTL, build y auditorías bloqueantes, con acciones fijadas por SHA, permisos `contents: read`, sin secretos ni despliegues.
- Estado remoto Python verificado el 2026-10-08: `Python CI` fue integrado en `develop` mediante el Pull Request `#1`, squash `a040c5fba34fae22903088b82191e8355deaab26`; el run de PR `37852626079` y el post-merge `37852683236` quedaron verdes. Ejecuta sync/lock, Ruff, seis pruebas, build, auditoría y ambos entrypoints, con acciones fijadas por SHA, permisos `contents: read`, sin secretos ni despliegues.
- Estado remoto de health/contenedores verificado el 2026-10-08: `BACKEND#5`, squash `90c550714b861beb7d6388cf571744efcda4af8d`, tuvo runs verdes `37879426717` y `37879749721`; `FRONTEND#2`, squash `94d8ce2e8dd3309b7683f09041785c000f6fe21d`, tuvo runs verdes `37879426584` y `37880065517`. Backend valida health/probes, fixture PostgreSQL/pgvector, build/smoke y scans; frontend valida standalone, runtime sin gestores JavaScript, smoke y scan. No se publicaron imágenes, Packages ni artefactos.
- Estado Compose Local verificado el 2026-10-09: `compose.yaml`, `.env.example` y `scripts/verify-compose.sh` implementan PostgreSQL/pgvector predeterminado y backend opcional, puertos loopback, volumen/red dedicados, configuración ficticia y smoke aislado. `Backend CI` conserva sus gates y añade validación/smoke Compose sin publicación ni despliegue.
- Riesgo temporal frontend: la auditoría npm de producción está limpia; la auditoría completa acepta solo `GHSA-g3hv-75wg-m249` / `CVE-2026-118764` en `minimatch`, transitiva de desarrollo, hasta versión oficial corregida compatible. ESLint 9.39.5 sigue EOL y debe migrarse cuando la cadena oficial sea compatible con ESLint 10.
- OpenAPI 8.5 es el contrato web actual; OpenAPI 1.0--8.4, Discovery Job/Result 1.0 y Agent 1.0 permanecen históricos e inmutables. PDF/XLSX, BI/report builder, exports programados/asíncronos, warehouse/proyecciones, otras mutaciones de activos, gestión posterior de usuarios, MFA/SSO, reasignación/adjuntos/búsqueda/SSE de Support, generación RAG/chat, reactivación/purga/reindexación de fuentes, otros triggers/reglas/acciones/canales Automation, otros tipos de tarea, spool general, retries y packaging para otros SO/arquitecturas siguen pendientes. n8n permanece específicamente `DIFERIDO_CONDICIONAL`.
- La observabilidad base backend produce logs JSON con correlación, métricas Prometheus y trazas W3C/OpenTelemetry opcionales; `OLA7-OBS-001a` añade el plano QA local con dashboards y alertas locales. Continúan pendientes la infraestructura Production, canales externos de alerta, validación operativa de SLI/SLO y una estrategia que pueda aproximar la aspiración de conservar trazas de error sin prometerla mediante head sampling.
- La reconciliación Collector genera un `correlationId` UUIDv4 explícito por candidato, lo instala de forma acotada en MDC y lo transporta al aviso SSE posterior al commit; no reutiliza contexto servlet ni asume propagación implícita entre hilos.
- La baseline de `TEC-OPS-005a`/`TEC-OPS-006a` crea dumps custom y manifests verificables, restaura únicamente sobre un destino vacío y separado, y prueba escenarios positivos/negativos en recursos efímeros. Backup/DR Production continúa pendiente.
- La baseline supply-chain final de OLA 0 usa `develop` como default branch sin cambiar el rol productivo de `main`; habilita Dependency Graph, Dependabot alerts y security updates agrupados; deshabilita version updates ordinarios; y añade Gitleaks bloqueante con historial completo y redacción a los tres jobs existentes. No habilita auto-merge, Secret Protection, CodeQL, SBOM, firma o publicación.
- `TEC-QLT-006a` cerró `BACKEND#41` y no requiere acción remota adicional. La corrección documental retrospectiva queda incluida en el alcance backend de `OLA3-SUP-005a`.
- Las autorizaciones anteriores fueron consumidas. `AC-JAXON-111` fue consumida tras `BACKEND#82`; `AC-JAXON-112` fue consumida tras `BACKEND#83`; `AC-JAXON-113` cubre únicamente `OLA7-SEC-001a` en backend; la excepción `AUTOMATION-COLLECTOR#16` fue consumida y no habilita otros cambios Python. No operar Issues/Projects, crear workflows, rulesets, branch protection, Secret Scanning, nuevas tags/releases/imágenes/artefactos, ni desplegar fuera de este alcance.
- No asumir autorización general para nuevas tareas de implementación a partir de los incrementos ya verificados; cada incremento requiere alcance concreto.
- Siguiente paso remoto pendiente: integrar y verificar el único Pull Request backend de `AC-JAXON-114` (`OLA7-SEC-001b`), que añade `CVE-2026-97050` y `CVE-2026-150246` a excepciones exactas e introduce la excepción de la imagen backend; la publicación Development de la imagen backend autorizada en `AC-JAXON-113` sigue sin producirse; confirmar que el gating no publica imágenes y que el job OBS bloqueante queda verde.
- Próxima acción posterior: emitir el reporte final autorizado únicamente tras post-merge, eliminación de rama y limpieza de los tres repositorios. No existe autorización para el siguiente incremento.
- La primera vertical E2E ya fue alcanzada mediante incrementos autorizados; la continuación mantiene el mismo enfoque incremental y no implementa “todo J-AXON de una vez”.

## Reglas de continuidad

- Registro de Acuerdos es la primera autoridad.
- Mantener cinco entornos: Local, Development, Test efímero, QA, Production.
- SFTP sigue siendo canal Agent/Discovery; no sustituir por HTTP/HTTPS sin nueva decisión.
- Inventory conserva ficha oficial; Collector conserva observaciones; aceptación oficial es explícita.
- Support conserva reglas de tickets; IA/n8n/Automation no las saltan.
- Eventos internos durables no convierten al sistema en arquitectura event-driven ni introducen broker.
- Diseño aprobado != implementado/verificado.
- Documentación español; código/identificadores inglés.

## Referencias

- [Acuerdos](../00-gobierno/REGISTRO_ACUERDOS_JAXON.md)
- [Proyecto Maestro](../../PROYECTO_MAESTRO.md)
- [Trabajo actual](TRABAJO_ACTUAL.md)
- [Enrutador documental](ENRUTADOR_DOCUMENTACION.md)
