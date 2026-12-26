<h1 align="center">Cloud Memory Hub</h1>

<p align="center">
  <img src="assets/brand/banner.svg" alt="Cloud Memory Hub — Projektgedächtnis teilen. Im nächsten Zug weitermachen. Docker, MCP und Session-Übergabe." width="1280">
</p>

<p align="center"><strong>Projektgedächtnis teilen. Im nächsten Zug weitermachen.</strong></p>

<p align="center">
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest"><img src="https://img.shields.io/github/v/release/Tsou92/Cloud-Memory-Hub?style=flat-square&amp;color=5644cb" alt="Neueste Version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache--2.0-64748b?style=flat-square" alt="Apache-2.0"></a>
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml"><img src="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml/badge.svg?branch=main" alt="Tests / CI"></a>
  <a href="docs/agent-access.md"><img src="https://img.shields.io/badge/MCP-Ready-106e88?style=flat-square" alt="MCP Ready"></a>
  <a href="https://memoryhub.tsounas.cn/index-en.html"><img src="https://img.shields.io/badge/Website-Cloud_Memory_Hub-5644cb?style=flat-square" alt="Produkt-Website"></a>
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.es.md">Español</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a> ·
  <a href="README.fr.md">Français</a> ·
  <strong>Deutsch</strong>
</p>

Cloud Memory Hub ist ein selbst gehosteter Open-Source-Dienst für **NAS oder lokales Docker**. Koppeln Sie jeden Computer einmalig, damit unterstützte Agents sichtbare Nachrichten aus regulären Sitzungen synchronisieren und relevanten Kontext im nächsten Zug abrufen können. Geteilte Projekte können mit einem Git-Repository verknüpft oder eigenständig gekoppelt werden. Bei Bedarf lassen sich über MCP-Tools Original-Markdown-Transkripte lesen, Erinnerungen schreiben oder explizite Aufgabenübergaben speichern.

<p align="center">
  <a href="https://memoryhub.tsounas.cn/index-en.html">Produkt-Website</a> ·
  <a href="AGENT_INSTALL.md">Agent-gestützte Einrichtung</a> ·
  <a href="#erste-bereitstellung">Erste Bereitstellung</a> ·
  <a href="#mcp-setup">MCP-Einrichtung</a> ·
  <a href="docs/client-installation.md">Client-Leitfaden</a> ·
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/issues">Issues</a>
</p>

## Warum Cloud Memory Hub

| Häufiges Szenario | Einzelgerät / einzelner Agent | Cloud Memory Hub |
| --- | --- | --- |
| Plan in Claude Code festlegen und auf einem anderen Rechner zu Codex wechseln | Ziele und erledigte Arbeit müssen erneut erklärt werden | Codex im selben Projekt mit aktivierten Hooks ruft im nächsten Zug relevante Sitzungskurzfassungen ab |
| Netzwerk am Ende eines Zugs vorübergehend nicht erreichbar | Abhängig vom lokalen Zustand und den Protokollen des Geräts | Gefilterte Ereignisse bleiben in der lokalen Ausgangswarteschlange und werden bei Wiederverbindung erneut gesendet |
| Auf einem anderen Gerät genau am letzten Stand weitermachen | Nächste Schritte und Blocker manuell kopieren | Strukturierte Übergabe per MCP speichern und auf einem autorisierten Gerät über `handoff_id` laden |

## So funktioniert die Sitzungsübergabe

[![Architektur der Sitzungsübergabe von Cloud Memory Hub](assets/brand/architecture-handoff.svg)](assets/brand/architecture-handoff.svg)

1. **Lokale Warteschlange.** Projekt-Hooks (wie bei Claude Code) erfassen freigegebene sichtbare Eingaben und finale Antworten, filtern Zugangsdaten lokal heraus und schreiben in `LocalOutbox`.
2. **Aufnahme durch den Hub.** Der Connector übermittelt Ereignisse; der Hub prüft Geräte-, Projekt- und Quellautorisierung, dedupliziert anhand stabiler Ereignis-IDs und liefert eine dauerhafte Quittung zurück.
3. **Abruf im nächsten Zug.** Codex auf einem anderen Gerät ruft relevante `session_briefs` über aktivierte Projekt-Hooks ab. Bei Detailbedarf blättert `session_markdown` seitenweise durch das Originaltranskript.
4. **Asynchrone Langzeiterinnerungs-Extraktion.** Nach Konfiguration eines Modells extrahiert die MemHub-Core-Warteschlange im Hintergrund Langzeiterinnerungen, durchsuchbar per `memory_search`. Sitzungskurzfassungen stehen direkt nach Annahme der Originale bereit.
5. **Explizite MCP-Übergabe.** Für gezielte Übergaben speichert Gerät A Ziele, Fortschritt und nächste Schritte mit `handoff_save`, und Gerät B lädt sie über die zurückgegebene `handoff_id` per `handoff_load`.

> **Experimentelle Version.** Behalten Sie unabhängige Sicherungen bzw. Quellen Ihrer Erinnerungen. Der vollständige automatische Verlaufsimport erfordert derzeit eine explizite `source_root`-Konfiguration für Claude-Code-, Codex- und DSH-Sitzungen. Die Anhangsanalyse ist aktuell auf die optionale lokale PDF-Textschicht- und Klartext-Extraktion beim Verlaufsimport beschränkt. Offline greifen explizite Lesevorgänge nur auf den lokalen Cache des letzten erfolgreichen Abrufs zu; der geräteübergreifende automatische Abruf erfordert eine Netzwerkverbindung. Details zum Datenfluss an externe Modelle siehe [Daten & Datenschutz](docs/data-and-privacy.md).

<a id="erste-bereitstellung"></a>

## Erste Bereitstellung

**Automatische Bereitstellung durch einen KI-Agenten (empfohlen).** Teilen Sie die URL dieses Repositories oder [AGENT_INSTALL.md](AGENT_INSTALL.md) direkt mit Claude Code / Codex / OpenCode / Antigravity / DeepSeek Harness / WorkBuddy / Hermes. Der Agent prüft System, Docker und SSH-NAS-Aliase schreibgeschützt, holt einmalig Ihre Bestätigung ein und führt die offiziellen gesperrten Skripte für Bereitstellung, Kopplung und Repository-Zuordnung aus.

**Apple-Silicon-Mac-Installationsassistent.** Laden Sie `cloud-memory-hub-setup-<tag>-macos-arm64.zip` aus einem Release mit Assistenten-Artefakt herunter. Prüfen Sie die Prüfsumme, entpacken Sie das Archiv, öffnen Sie `Cloud Memory Hub.command` und wählen Sie Lokales Docker oder NAS. Der Assistent bringt eigenes Python mit, prüft zuerst den gewählten Pfad und weist auf fehlende Voraussetzungen hin. [Neueste Release-Artefakte](https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest) · [Nutzung & lokaler Build](docs/nas-installation.md#从干净电脑启动安装向导)

**Windows-NAS-Installationsassistent.** Führen Sie den folgenden Befehl in PowerShell aus und folgen Sie den Eingabeaufforderungen für NAS-SSH-Daten und Vorabprüfungen. Docker und Python müssen unter Windows nicht vorinstalliert sein. [Assistenten-Anleitung](docs/nas-installation.md#windows-nas-安装向导)

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Wizard
```

Bestehende Hub-Instanzen lassen sich direkt aktualisieren. Releases mit verwalteten Hintergrund-Updates zeigen verfügbare Versionen unter **Systemeinstellungen → Versionsupdates**. [GitHub Releases](https://github.com/Tsou92/Cloud-Memory-Hub/releases) · [Upgrade-Leitfaden](docs/development-runtime.md#已有实例升级保持配置和身份)

<a id="在-nas-安装发行版"></a>

## 🚀 Ein-Befehl-NAS-Bereitstellung

Aktivieren Sie Docker Compose und SSH auf Ihrem NAS und halten Sie ein angemeldetes Tailscale-Netzwerk oder einen erreichbaren HTTPS-Endpunkt bereit. Auf dem NAS werden außerdem `curl`, `sha256sum`, `tar`, `flock` und `python3` benötigt (der Installer prüft diese, installiert sie aber nicht automatisch). Führen Sie den passenden Befehl aus einem beliebigen Verzeichnis aus und ersetzen Sie `USER@NAS` durch SSH-Benutzer und Host Ihres NAS oder einen vorhandenen SSH-Alias.

Die Befehle verwenden die [offiziellen v0.1.30-Release-Artefakte](https://github.com/Tsou92/Cloud-Memory-Hub/releases/tag/v0.1.30).

**Mac / Linux Terminal**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --nas USER@NAS --nas-only)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Nas 'USER@NAS'
```

Alternativ können Sie den Befehl mit eingetragener NAS-Adresse an einen terminal-fähigen Agenten senden und ihn bitten, den Befehl exakt einmal auszuführen und die Admin-URL oder eventuelle Fehler zurückzumelden. Der Installer übernimmt Umgebungsprüfung, Download, Prüfsummenverifikation und Start.

1. Warten Sie, bis der Installer die Admin-URL ausgibt. Beim ersten Lauf wird das Container-Image heruntergeladen und importiert.
2. Geben Sie auf der vom Installer geöffneten Initialisierungsseite `admin` ein und vergeben Sie ein eigenes Passwort.
3. Öffnen Sie in der Konsole **Geräte & Verbindungen**, klicken Sie auf **Computer verbinden** und führen Sie den angezeigten Befehl zur Gerätekopplung aus.

Der Installer erkennt natives Tailscale auf dem NAS oder einen einzelnen offiziellen Tailscale-Container. [Erstinstallations-Parameter & manuelle Bereitstellung](docs/nas-installation.md) · [Bestehende Instanzen aktualisieren](docs/development-runtime.md#已有实例升级保持配置和身份)

<details>
<summary>Kein NAS? Auf lokalem Docker bereitstellen</summary>

Starten Sie Docker Engine oder Docker Desktop mit Linux-Containern. Die Standardadresse der Verwaltungsoberfläche lautet `http://127.0.0.1:8800/hub` und ist nur lokal erreichbar.

**Mac / Linux Terminal**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --local)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Local
```

</details>

## 🔌 In drei Schritten einsatzbereit

1. **Verbindung erzeugen.** Klicken Sie im Hub unter **Geräte & Verbindungen** auf **Computer verbinden**, um für jeden Computer einen eigenen Link zu erzeugen.
2. **Verbindung installieren.** Führen Sie den erzeugten Einzeiler auf dem Zielrechner aus. Der Installer erkennt unterstützte lokale Agents automatisch. Folgen Sie den Host-Hinweisen zum Prüfen von Hooks oder Neuladen von Plugins.
3. **Sitzung starten.** Öffnen Sie ein beliebiges Verzeichnis oder eine leere Sitzung in einem unterstützten Agenten. Der Hub ruft passende Erinnerungen ab und synchronisiert sichtbare Nachrichten nach Abschluss der Antwort. Prüfen Sie aktuelle Hooks und Hub-Quittungen in der Konsole. Siehe [Client-Leitfaden](docs/client-installation.md).

Die Sitzungsübergabe überträgt Aufgabenkontext zwischen Zügen. Generisches MCP stellt zudem explizite Lese- und Übergabe-Tools bereit; Details zu lokalem Verlaufsimport und Host-Umfang finden Sie im [Client-Leitfaden](docs/client-installation.md).

<a id="mcp-setup"></a>

## MCP für Claude Code und Codex einrichten

Erzeugen Sie im Hub unter **Geräte & Verbindungen** eine Verbindung für Claude Code oder Codex, führen Sie den angezeigten Installationsbefehl auf dem Zielcomputer aus und laden Sie MCP neu. Prüfen Sie, ob `session_briefs` und `handoff_save` in der Tool-Liste erscheinen. Bei geräteweiter automatischer Erinnerung prüfen und bestätigen Sie beim ersten Mal die Benutzer-Hooks in Codex.

<details>
<summary>Manuelle Konfiguration des Mac-Clients (JSON / TOML)</summary>

Installieren Sie zuerst den Mac-Client und laden Sie die Kopplungsdatei für Ihr Gerät aus dem Hub herunter. Ersetzen Sie die Platzhalterpfade unten, erzeugen Sie die Konfiguration mit dem von `import` zurückgegebenen `config_file` und führen Sie diese mit Ihrer bestehenden Client-Konfiguration zusammen.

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

Verbindungszugangsdaten werden über die gekoppelte private Konfiguration verwaltet. Laden Sie MCP danach neu oder starten Sie eine neue Sitzung. Siehe [Client-Dokumentation](docs/client-installation.md) für Remote-HTTP-MCP, Linux/Windows und Hintergrund-Wiederholungen sowie [Agent-Zugriff](docs/agent-access.md) für Parameter und Berechtigungen.

</details>

## ✅ Aktueller Unterstützungsbereich

| Funktion | Implementierter & verifizierter Stand |
| --- | --- |
| Geräteübergreifendes Teilen & Übergeben | Verifiziert auf realem NAS und zwei Macs für MCP-Lese-/Schreibvorgänge und Aufgabenübergabe; versionsbezogener Umfang im [Abnahmeprotokoll](docs/reviews/2026-11-10-final-artifact-acceptance.md). |
| Geräteweite automatische Erinnerung | Einmalige Kopplung pro Computer bezieht reguläre Verzeichnisse und leere Sitzungen in die Kontinuität ein. Tatsächliche Testabdeckung für Claude Code, Codex, OpenCode, Hermes und WorkBuddy unter [Verifizierung](docs/verification.md). |
| Claude Code CLI / Codex Desktop | Projekt-Hooks auf Apple Silicon Mac unterstützt. Codex Desktop am NAS mit zwei realen Chats für Auto-Upload und Fortsetzung verifiziert; Hooks in neuen Projekten bei Aufforderung vertrauen. |
| Weitere Integrationen | DeepSeek Harness unterstützt Benutzer-Plugins. T3 Code unterstützt projektbezogene Hooks und inkrementelle Quellenerfassung. Generische Agents nutzen MCP / Skill nach Bedarf. Siehe [Client-Leitfaden](docs/client-installation.md). |
| Web-Konsole & Backups | Verwaltung von Projekten, Erinnerungen, Originalen, Geräteverbindungen und Backups; Wiederherstellung und Testumfang unter [Backup & Wiederherstellung](docs/backup-and-recovery.md). |

Die Erinnerungsextraktion erfordert eine funktionierende Modell-API. Bei externen Anbietern werden gefilterte Projektinhalte an Ihren konfigurierten Anbieter gesendet; hinterlegen Sie API-Schlüssel ausschließlich in den privaten Hub-Einstellungen und niemals in geteilten Erinnerungen oder öffentlichen Repositories.

## 📚 Dokumentation

> Hinweis: Die detaillierte Dokumentation unter `docs/` sowie `AGENT_INSTALL.md` wird derzeit auf vereinfachtem Chinesisch gepflegt.

| Ziel | Einstieg |
| --- | --- |
| Erstinstallation, Upgrade oder NAS-Fehlerbehebung | [Agent- & NAS-Installation](docs/nas-installation.md) · [Betriebsleitfaden](docs/development-runtime.md) |
| Agents verbinden oder lokale Quellenerfassung aktivieren | [Geräte- & Agent-Anbindung](docs/client-installation.md) · [Automatischer Abruf](docs/agent-recall.md) |
| Backups konfigurieren oder historische Stände wiederherstellen | [Backup & Wiederherstellung](docs/backup-and-recovery.md) |
| Speicherorte & Versand an externe Modelle prüfen | [Daten & Datenschutz](docs/data-and-privacy.md) |
| Admin-Passwort vergessen | [Admin-Passwort zurücksetzen](docs/development-runtime.md#忘记管理员密码) |
| Gelieferte vs. geplante Funktionen ansehen | [Release-Plan](docs/release-plan.md) · [Anforderungen](docs/requirements.md) |
| Mitwirken oder Sicherheitslücken melden | [Mitwirken](CONTRIBUTING.md) · [Engineering](docs/engineering.md) · [Sicherheit](SECURITY.md) |

<details>
<summary>Testnachweise, Architektur & Entwicklerprüfungen</summary>

Historische Berichte behalten ihre jeweiligen Versions- und Testgrenzen bei und bedeuten nicht, dass jedes neue Release sämtliche Szenarien erneut abgedeckt hat.

| Thema | Einstieg |
| --- | --- |
| Offizielle Artefakte & Realgeräte-Abnahme | [Finale Artefakt-Abnahme](docs/reviews/2026-11-10-final-artifact-acceptance.md) · [Ein-Link-Onboarding](docs/reviews/2026-11-10-one-link-onboarding.md) |
| Zwei Hosts, Claude CLI & automatischer Abruf | [Client-Praxistests](docs/reviews/2026-11-10-self-service-clients.md) · [Nächster Zug & Wiederverbindung](docs/reviews/2026-11-10-next-turn-and-reconnect.md) |
| Web-Konsole, Modelle & verwaltete Backups | [Erste Web-Nutzung](docs/reviews/2026-11-10-browser-first-use.md) · [Modellkatalog](docs/reviews/2026-11-10-model-catalog.md) · [Verwaltete Backups](docs/reviews/2026-11-10-managed-backup.md) |
| Architektur & Upstream-Wiederverwendung | [Architekturübersicht](docs/architecture/overview.md) · [Hy-Memory / MemHub-Bewertung](docs/research/upstream-assessment.md) |
| Website & Markenrichtlinien | [Produkt-Website](https://memoryhub.tsounas.cn/index-en.html) · [Brand Guidelines](docs/brand/BRAND_GUIDELINES.md) |
| Audits & Korrekturen | [Audit-Fixes 2026-11-16](docs/reviews/2026-11-16-audit-fixes.md) |
| Vollständiger Testplan & Entwürfe | [Verifizierungsplan](docs/verification.md) · [Reproduzierbare Prüfungen](docs/development-runtime.md#可复现验证) |

Lesen Sie vor Änderungen [Mitwirken](CONTRIBUTING.md). Die Basisprüfung des Repositories ist `make check`; Laufzeit-, Upstream-, Container- und Live-Agent-Tests werden je nach Änderung getrennt ausgeführt.

</details>

## Lizenz & Danksagung

Eigener Quellcode steht unter **Apache-2.0** (siehe [LICENSE](LICENSE) und [NOTICE](NOTICE)). Der Speicherkern nutzt [Hy-Memory / MemHub](https://github.com/Tencent-Hunyuan/Hy-Memory); fixierte Upstream-Versionen, Patches und Drittanbieterlizenzen sind in den Releases enthalten.
