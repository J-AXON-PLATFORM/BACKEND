# QA configuration catalog

This directory is the only executable deployment definition for installation
`jaxon-qa-local-001`. It is intentionally installation-specific.

| Setting | Value/source | Secret |
|---|---|---|
| environment | `qa` | no |
| root | `/home/usuario/Documentos/J-AXON-QA` | no |
| web origin | `https://localhost` / `127.0.0.1:443` | no |
| SFTP | `127.0.0.1:2022` | no |
| image identities | `manifest.json`, immutable digests | no |
| PostgreSQL owner password | `secrets/postgres-owner-password` | yes |
| PostgreSQL migrator password | `secrets/migrator/JAXON_DB_PASSWORD` | yes |
| PostgreSQL runtime password | `secrets/runtime/JAXON_DB_PASSWORD` | yes |
| SFTPGo administrator password | `secrets/runtime/JAXON_SFTPGO_ADMIN_PASSWORD` | yes |
| initial system administrator password | `secrets/runtime/JAXON_IDENTITY_BOOTSTRAP_PASSWORD` | yes |
| laboratory CA private key | `secrets/tls/ca.key` | yes |
| HTTPS private key | `secrets/tls/tls.key` | yes |
| public SFTP host key | `config/installation.json` after bootstrap | no |

Secrets are generated locally with mode `0400`, below a `0700` tree, and are
never accepted through a repository `.env` file. Spring consumes its files
through mandatory `configtree`; PostgreSQL uses its upstream `_FILE` contract.
The SFTPGo password is submitted to its private bootstrap form and subsequently
mounted only into backend.

The laboratory CA is explicit at
`/home/usuario/Documentos/J-AXON-QA/secrets/tls/ca.crt`. The operator passes it
to clients; the deployment never installs it into the system trust store.
