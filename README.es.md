<h1 align="center">Cloud Memory Hub</h1>

<p align="center">
  <img src="assets/brand/banner.svg" alt="Cloud Memory Hub — Comparte la memoria del proyecto. Continúa en el siguiente turno. Docker, MCP y transferencia de sesiones." width="1280">
</p>

<p align="center"><strong>Comparte la memoria del proyecto. Continúa en el siguiente turno.</strong></p>

<p align="center">
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest"><img src="https://img.shields.io/github/v/release/Tsou92/Cloud-Memory-Hub?style=flat-square&amp;color=5644cb" alt="Última versión"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache--2.0-64748b?style=flat-square" alt="Apache-2.0"></a>
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml"><img src="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml/badge.svg?branch=main" alt="Tests / CI"></a>
  <a href="docs/agent-access.md"><img src="https://img.shields.io/badge/MCP-Ready-106e88?style=flat-square" alt="MCP Ready"></a>
  <a href="https://memoryhub.tsounas.cn/index-en.html"><img src="https://img.shields.io/badge/Website-Cloud_Memory_Hub-5644cb?style=flat-square" alt="Sitio web"></a>
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <strong>Español</strong> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a> ·
  <a href="README.fr.md">Français</a> ·
  <a href="README.de.md">Deutsch</a>
</p>

Cloud Memory Hub es un servicio de código abierto y autoalojado que se puede desplegar en un **NAS o en Docker local**. Empareja cada equipo una sola vez y los agentes compatibles podrán sincronizar mensajes visibles desde sesiones normales y recuperar el contexto relevante en el siguiente turno. Los proyectos compartidos pueden vincularse a un repositorio Git o emparejarse de forma independiente. Cuando se necesiten más detalles, las herramientas MCP permiten leer las transcripciones originales en Markdown, escribir memorias o guardar transferencias explícitas de tareas.

<p align="center">
  <a href="https://memoryhub.tsounas.cn/index-en.html">Sitio web</a> ·
  <a href="AGENT_INSTALL.md">Instalación con agente</a> ·
  <a href="#primer-despliegue">Primer despliegue</a> ·
  <a href="#mcp-setup">Configuración MCP</a> ·
  <a href="docs/client-installation.md">Guía de clientes</a> ·
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/issues">Incidencias</a>
</p>

## Por qué usarlo

| Escenario | Un solo equipo / un solo agente | Cloud Memory Hub |
| --- | --- | --- |
| Defines un plan en Claude Code y cambias a Codex en otro equipo | Hay que volver a explicar los objetivos y el trabajo ya realizado | Codex en el mismo proyecto con hooks habilitados recupera los resúmenes relevantes en el siguiente turno |
| La red falla temporalmente al final de un turno | Depende del estado y los registros locales del equipo actual | Los eventos filtrados esperan en la cola local de salida y se reintentan al reconectar |
| Retomar el trabajo justo donde se dejó en otro dispositivo | Copiar manualmente los próximos pasos y bloqueos | Guarda una transferencia estructurada por MCP y cárgala mediante `handoff_id` en un equipo autorizado |

## Cómo funciona la continuidad de sesiones

[![Arquitectura de continuidad de sesiones de Cloud Memory Hub](assets/brand/architecture-handoff.svg)](assets/brand/architecture-handoff.svg)

1. **Cola local.** Los hooks de proyecto (como Claude Code) capturan los prompts visibles aprobados y las respuestas finales, filtran credenciales localmente y escriben en `LocalOutbox`.
2. **Admisión en el Hub.** El conector envía los eventos; el Hub verifica la autorización del dispositivo, proyecto y fuente, deduplica reenvíos por identidad estable de evento y devuelve un recibo persistente.
3. **Recuperación en el siguiente turno.** Codex en otro dispositivo recupera los `session_briefs` relevantes mediante hooks habilitados. Cuando hace falta más detalle, `session_markdown` pagina la transcripción original.
4. **Extracción asíncrona de memoria a largo plazo.** Una vez configurado un proveedor de modelos, la cola de MemHub Core extrae memorias a largo plazo en segundo plano, consultables con `memory_search`. Los resúmenes de sesión están disponibles de inmediato tras aceptarse el original.
5. **Transferencia explícita por MCP.** Para entregas dirigidas, el Dispositivo A llama a `handoff_save` para guardar objetivos, progreso y siguientes pasos, y el Dispositivo B llama a `handoff_load` usando el `handoff_id` devuelto.

> **Versión experimental.** Conserva fuentes independientes de tus memorias. La importación automática completa del historial requiere configurar explícitamente `source_root` para sesiones de Claude Code, Codex y DSH. El análisis de adjuntos se limita actualmente a la extracción local opcional de capas de texto PDF y texto plano durante la importación histórica. Sin conexión, las lecturas explícitas solo usan la caché local de la última lectura exitosa; la recuperación automática entre dispositivos requiere conexión de red. Consulta [Datos y Privacidad](docs/data-and-privacy.md) para el flujo hacia modelos externos.

<a id="primer-despliegue"></a>

## Primer despliegue

**Despliegue automático mediante agente IA (recomendado).** Comparte la URL de este repositorio o [AGENT_INSTALL.md](AGENT_INSTALL.md) con Claude Code / Codex / OpenCode / Antigravity / DeepSeek Harness / WorkBuddy / Hermes. El agente realizará comprobaciones de solo lectura sobre tu sistema, Docker y alias SSH del NAS, te pedirá confirmación una vez y ejecutará los scripts oficiales fijados para completar el despliegue, el emparejamiento y el registro del repositorio.

**Asistente para Mac con Apple Silicon.** Descarga `cloud-memory-hub-setup-<tag>-macos-arm64.zip` desde una versión que incluya el asistente. Verifica su suma de comprobación, descomprímelo, abre `Cloud Memory Hub.command` y elige Docker local o NAS. El asistente incluye Python integrado, comprueba primero la ruta elegida y guía para completar requisitos faltantes. [Última versión](https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest) · [Uso y compilación local](docs/nas-installation.md#从干净电脑启动安装向导)

**Asistente NAS para Windows.** Ejecuta el siguiente comando en PowerShell e introduce los datos SSH de tu NAS según las indicaciones. No es necesario tener Docker ni Python instalados previamente en Windows. [Guía del asistente](docs/nas-installation.md#windows-nas-安装向导)

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Wizard
```

Las instancias existentes del Hub pueden actualizarse manteniendo su configuración. Las versiones con actualización gestionada en segundo plano muestran las nuevas versiones en **Ajustes del sistema → Actualizaciones de versión**. [GitHub Releases](https://github.com/Tsou92/Cloud-Memory-Hub/releases) · [Guía de actualización](docs/development-runtime.md#已有实例升级保持配置和身份)

<a id="在-nas-安装发行版"></a>

## 🚀 Despliegue en NAS en un solo comando

Habilita Docker Compose y SSH en tu NAS y prepara una red Tailscale autenticada o una entrada HTTPS accesible. El NAS también necesita `curl`, `sha256sum`, `tar`, `flock` y `python3` (el instalador los comprueba pero no los instala). Ejecuta el comando para el terminal de tu equipo desde cualquier directorio, reemplazando `USER@NAS` por el usuario y host SSH de tu NAS o un alias SSH existente.

Estos comandos utilizan los [artefactos oficiales de v0.1.30](https://github.com/Tsou92/Cloud-Memory-Hub/releases/tag/v0.1.30).

**Terminal Mac / Linux**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --nas USER@NAS --nas-only)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Nas 'USER@NAS'
```

También puedes enviar el comando con la dirección de tu NAS completada a un agente capaz de ejecutar terminal y pedirle que lo ejecute literalmente una vez y te devuelva la URL de administración o cualquier error. El instalador gestiona las comprobaciones, descarga, verificación e inicio.

1. Espera a que el instalador muestre la URL de la consola. La primera ejecución descarga e importa la imagen.
2. En la página inicial abierta por el instalador, introduce `admin` y establece tu propia contraseña para acceder a la consola.
3. Abre **Dispositivos y conexiones** en la consola, pulsa **Conectar equipo** y ejecuta el comando generado para emparejar tu dispositivo.

El instalador detecta Tailscale nativo en el NAS o un único contenedor oficial de Tailscale. [Opciones iniciales y despliegue manual](docs/nas-installation.md) · [Actualizar instancias existentes](docs/development-runtime.md#已有实例升级保持配置和身份)

<details>
<summary>¿Sin NAS? Despliega en Docker local</summary>

Inicia Docker Engine o Docker Desktop usando contenedores Linux. La dirección predeterminada de la consola es `http://127.0.0.1:8800/hub`, accesible solo desde este equipo.

**Terminal Mac / Linux**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --local)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Local
```

</details>

## 🔌 Configuración en tres pasos

1. **Genera un enlace de emparejamiento.** En el Hub, ve a **Dispositivos y conexiones** y pulsa **Conectar equipo** para generar un comando para cada ordenador.
2. **Instala el conector.** Ejecuta el comando generado en el equipo destino. El instalador detecta automáticamente los agentes compatibles. Sigue las indicaciones del cliente para revisar hooks o recargar complementos.
3. **Inicia una sesión.** Abre cualquier directorio o sesión en blanco en un agente compatible. El Hub recupera memorias relevantes para tu consulta y sincroniza los mensajes visibles al terminar la respuesta. Consulta los hooks recientes y recibos en la consola. Más detalles en la [Guía de clientes](docs/client-installation.md).

La continuidad transfiere el contexto de la tarea entre turnos. El MCP genérico también expone herramientas explícitas de lectura y transferencia; consulta el alcance de importación histórica y captura por cliente en la [Guía de clientes](docs/client-installation.md).

<a id="mcp-setup"></a>

## Configurar MCP para Claude Code y Codex

Genera una conexión para Claude Code o Codex en **Dispositivos y conexiones** dentro de tu Hub, ejecuta el comando generado en el equipo destino y recarga el MCP. Comprueba que `session_briefs` y `handoff_save` aparezcan en la lista de herramientas. Al usar memoria automática por dispositivo, revisa y confía en los hooks de usuario en Codex cuando se solicite.

<details>
<summary>Configuración manual del cliente Mac (JSON / TOML)</summary>

Instala primero el cliente Mac y descarga el archivo de emparejamiento del dispositivo desde el Hub. Sustituye las rutas de ejemplo a continuación y usa la ruta `config_file` devuelta por `import` para generar la configuración y combinarla en tu cliente existente.

```sh
"/path/to/installed/bin/cloud-memory-setup" import --pairing-file "/path/to/downloaded-pairing.json"
"/path/to/installed/bin/cloud-memory-setup" mcp-config --config-file "/path/to/private/agent.json"
"/path/to/installed/bin/cloud-memory-setup" mcp-config --config-file "/path/to/private/agent.json" --format codex
```

**Claude Code (JSON)**

```json
{
  "mcpServers": {
    "cloud-memory-hub": {
      "command": "/path/to/installed/bin/cloud-memory-mcp",
      "args": ["--config-file", "/path/to/private/agent.json"]
    }
  }
}
```

**Codex (TOML)**

```toml
[mcp_servers.cloud-memory-hub]
command = "/path/to/installed/bin/cloud-memory-mcp"
args = ["--config-file", "/path/to/private/agent.json"]
```

Las credenciales se gestionan mediante la configuración privada emparejada. Recarga el MCP o abre una nueva sesión al finalizar. Consulta la [Guía de clientes](docs/client-installation.md) para HTTP MCP remoto, Linux/Windows y reintentos en segundo plano, y [Acceso de agentes](docs/agent-access.md) para parámetros y permisos.

</details>

## ✅ Alcance actual de soporte

| Capacidad | Estado implementado y verificado |
| --- | --- |
| Compartición y entrega entre dispositivos | Verificado con NAS real y dos Macs para lectura/escritura MCP y entrega de tareas; consulta el alcance por versión en el [Registro de aceptación](docs/reviews/2026-11-10-final-artifact-acceptance.md). |
| Memoria automática por dispositivo | Empareja cada ordenador una vez para que directorios normales y sesiones en blanco participen en la continuidad. Consulta la cobertura real de Claude Code, Codex, OpenCode, Hermes y WorkBuddy en [Verificación](docs/verification.md). |
| Claude Code CLI / Codex Desktop | Hooks de proyecto compatibles en Apple Silicon Mac. Codex Desktop verificado en NAS con chats reales para subida y continuidad automática; confía en los hooks en nuevos proyectos cuando se solicite. |
| Otras integraciones | DeepSeek Harness soporta complementos a nivel de usuario. T3 Code soporta hooks por proyecto y captura incremental de fuentes. Los agentes genéricos operan bajo demanda vía MCP / Skill. Consulta la [Guía de clientes](docs/client-installation.md). |
| Consola web y copias de seguridad | Gestiona proyectos, memorias, transcripciones originales, dispositivos y copias de seguridad; consulta procedimientos y alcance en [Copias de seguridad y recuperación](docs/backup-and-recovery.md). |

La extracción de memoria requiere una API de modelo operativa. Al usar un proveedor externo, el contenido filtrado del proyecto se envía al proveedor configurado; guarda las claves API únicamente en los ajustes de tu Hub privado, nunca en memorias compartidas ni repositorios públicos.

## 📚 Documentación

> Nota: La documentación detallada en `docs/` y `AGENT_INSTALL.md` se mantiene actualmente en chino simplificado.

| Qué deseas hacer | Dónde ir |
| --- | --- |
| Despliegue inicial, actualización o diagnóstico del NAS | [Instalación asistida y NAS](docs/nas-installation.md) · [Guía de ejecución](docs/development-runtime.md) |
| Conectar agentes o activar captura local avanzada | [Clientes y agentes](docs/client-installation.md) · [Recuperación automática](docs/agent-recall.md) |
| Configurar copias de seguridad o restaurar versiones | [Copias de seguridad y recuperación](docs/backup-and-recovery.md) |
| Saber dónde viven los datos y cuándo salen a modelos externos | [Datos y privacidad](docs/data-and-privacy.md) |
| Restablecer la contraseña de administrador | [Restablecer contraseña](docs/development-runtime.md#忘记管理员密码) |
| Consultar capacidades entregadas y pendientes | [Plan de lanzamiento](docs/release-plan.md) · [Requisitos](docs/requirements.md) |
| Contribuir o reportar fallos de seguridad | [Contribuir](CONTRIBUTING.md) · [Ingeniería](docs/engineering.md) · [Seguridad](SECURITY.md) |

<details>
<summary>Evidencia de pruebas, arquitectura y comprobaciones de desarrollo</summary>

Los registros históricos conservan la versión y los límites de prueba de su momento y no implican que cada nueva versión haya vuelto a verificar todos los escenarios.

| Tema | Enlace |
| --- | --- |
| Artefactos y aceptación en dispositivos reales | [Aceptación final](docs/reviews/2026-11-10-final-artifact-acceptance.md) · [Onboarding con un enlace](docs/reviews/2026-11-10-one-link-onboarding.md) |
| Dos equipos, Claude CLI y recuperación automática | [Clientes autoservicio](docs/reviews/2026-11-10-self-service-clients.md) · [Siguiente turno y reconexión](docs/reviews/2026-11-10-next-turn-and-reconnect.md) |
| Consola web, modelos y respaldo gestionado | [Primer uso web](docs/reviews/2026-11-10-browser-first-use.md) · [Catálogo de modelos](docs/reviews/2026-11-10-model-catalog.md) · [Copias gestionadas](docs/reviews/2026-11-10-managed-backup.md) |
| Arquitectura y reutilización upstream | [Arquitectura](docs/architecture/overview.md) · [Evaluación Hy-Memory / MemHub](docs/research/upstream-assessment.md) |
| Sitio web y materiales de marca | [Sitio web del producto](https://memoryhub.tsounas.cn/index-en.html) · [Guía de marca](docs/brand/BRAND_GUIDELINES.md) |
| Auditoría y correcciones | [Correcciones de auditoría 2026-11-16](docs/reviews/2026-11-16-audit-fixes.md) |
| Plan completo de pruebas y diseño | [Plan de verificación](docs/verification.md) · [Comprobaciones reproducibles](docs/development-runtime.md#可复现验证) |

Lee [Contribuir](CONTRIBUTING.md) antes de desarrollar. La comprobación base del repositorio es `make check`; las pruebas de entorno de ejecución, upstream, contenedor y agentes reales se ejecutan por separado según cada cambio.

</details>

## Licencia y agradecimientos

El código propio se publica bajo **Apache-2.0**; consulta [LICENSE](LICENSE) y [NOTICE](NOTICE). El núcleo de memoria reutiliza [Hy-Memory / MemHub](https://github.com/Tencent-Hunyuan/Hy-Memory), conservando en las versiones la revisión fijada, los parches y las licencias de terceros.
