<h1 align="center">Cloud Memory Hub</h1>

<p align="center">
  <img src="assets/brand/banner.svg" alt="Cloud Memory Hub — 프로젝트 기억을 공유하고 다음 턴에서 이어가세요. Docker, MCP, 세션 핸드오프." width="1280">
</p>

<p align="center"><strong>프로젝트 기억을 공유하고 다음 턴에서 이어가세요.</strong></p>

<p align="center">
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest"><img src="https://img.shields.io/github/v/release/Tsou92/Cloud-Memory-Hub?style=flat-square&amp;color=5644cb" alt="최신 릴리스"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache--2.0-64748b?style=flat-square" alt="Apache-2.0"></a>
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml"><img src="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml/badge.svg?branch=main" alt="Tests / CI"></a>
  <a href="docs/agent-access.md"><img src="https://img.shields.io/badge/MCP-Ready-106e88?style=flat-square" alt="MCP Ready"></a>
  <a href="https://memoryhub.tsounas.cn/index-en.html"><img src="https://img.shields.io/badge/Website-Cloud_Memory_Hub-5644cb?style=flat-square" alt="제품 홈페이지"></a>
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.es.md">Español</a> ·
  <a href="README.ja.md">日本語</a> ·
  <strong>한국어</strong> ·
  <a href="README.fr.md">Français</a> ·
  <a href="README.de.md">Deutsch</a>
</p>

Cloud Memory Hub는 **NAS 또는 로컬 Docker**에 직접 배포할 수 있는 오픈소스 셀프 호스팅 서비스입니다. 각 컴퓨터를 한 번만 페어링하면 지원되는 에이전트가 일반 세션의 허용된 가시 메시지를 동기화하고 다음 턴에 관련 기억을 불러옵니다. 공유 프로젝트는 Git 저장소에 연결하거나 독립적으로 페어링할 수 있습니다. 세부 내용이 필요할 때는 MCP 도구를 통해 Markdown 원본을 읽거나 기억을 작성하고 명시적 작업 핸드오프를 저장할 수 있습니다.

<p align="center">
  <a href="https://memoryhub.tsounas.cn/index-en.html">제품 홈페이지</a> ·
  <a href="AGENT_INSTALL.md">에이전트 자동 배포</a> ·
  <a href="#초기-배포">초기 배포</a> ·
  <a href="#mcp-setup">MCP 설정</a> ·
  <a href="docs/client-installation.md">클라이언트 가이드</a> ·
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/issues">이슈 제보</a>
</p>

## 왜 사용하나요

| 상황 | 단일 기기 / 단일 에이전트 | Cloud Memory Hub |
| --- | --- | --- |
| Claude Code에서 계획을 세운 뒤 다른 PC의 Codex로 전환 | 목표와 완료된 작업을 다시 설명해야 함 | 같은 프로젝트에서 훅이 활성화된 Codex가 다음 턴에 관련 세션 요약을 회상 |
| 턴 종료 시점에 네트워크가 일시적으로 끊김 | 현재 기기의 로컬 상태와 로그에만 의존 | 필터링된 이벤트가 로컬 대기 큐에 저장되었다가 재연결 시 자동 재전송 |
| 다른 기기에서 진행하던 지점부터 바로 이어서 작업 | 다음 단계와 차단 요소를 수동으로 복사 | MCP로 구조화된 핸드오프를 저장하고 동일 프로젝트의 인가된 기기에서 `handoff_id`로 로드 |

## 세션 연속성 동작 방식

[![Cloud Memory Hub 세션 핸드오프 아키텍처](assets/brand/architecture-handoff.svg)](assets/brand/architecture-handoff.svg)

1. **로컬 대기열 저장.** Claude Code 같은 프로젝트 훅이 허용된 가시 프롬프트와 최종 응답을 캡처해 로컬에서 자격 증명을 필터링한 뒤 `LocalOutbox`에 기록합니다.
2. **Hub 수락.** 커넥터가 이벤트를 전송하면 Hub는 기기·프로젝트·소스 권한을 확인하고 안정적인 이벤트 ID 기준으로 중복 재전송을 처리한 뒤 영구 영수증을 반환합니다.
3. **다음 턴 회상.** 다른 기기의 Codex가 활성화된 프로젝트 훅을 통해 관련 `session_briefs`를 불러옵니다. 세부 맥락이 필요하면 `session_markdown`으로 원본을 페이지 단위로 읽습니다.
4. **비동기 장기 기억 추출.** 모델 제공자가 설정되면 MemHub Core 큐가 백그라운드에서 장기 기억을 추출하며 `memory_search`로 조회할 수 있습니다. 세션 요약은 원본 수락 즉시 읽을 수 있습니다.
5. **명시적 MCP 핸드오프.** 지정된 인계가 필요할 때 기기 A가 `handoff_save`로 목표·진행·다음 단계를 저장하고, 기기 B는 반환된 `handoff_id`로 `handoff_load`를 호출합니다.

> **실험적 릴리스.** 기억에 대한 별도의 독립 소스를 유지하세요. 전체 기록 자동 가져오기는 현재 Claude Code / Codex / DSH 세션에 대해 `source_root`를 명시적으로 지정해야 지원됩니다. 첨부 파일 파싱은 현재 기록 가져오기 시 선택 가능한 로컬 PDF 텍스트 레이어 및 일반 텍스트 추출로 제한됩니다. 오프라인 상태에서는 명시적 읽기가 마지막으로 성공한 로컬 캐시만 사용할 수 있으며, 기기 간 자동 회상은 네트워크 연결이 필요합니다. 외부 모델로의 데이터 흐름은 [데이터 및 개인정보 보호](docs/data-and-privacy.md)를 참고하세요.

<a id="초기-배포"></a>

## 초기 배포

**AI 에이전트 자동 배포 (권장).** 이 저장소 URL 또는 [AGENT_INSTALL.md](AGENT_INSTALL.md)를 Claude Code / Codex / OpenCode / Antigravity / DeepSeek Harness / WorkBuddy / Hermes에 전달하세요. 에이전트가 로컬 OS, Docker, SSH NAS 별칭을 읽기 전용으로 점검한 뒤 사용자 확인을 한 번 받고 공식 고정 스크립트로 배포·페어링·저장소 등록을 완료합니다.

**Apple Silicon Mac 설치 마법사.** 마법사 자산이 포함된 릴리스에서 `cloud-memory-hub-setup-<tag>-macos-arm64.zip`을 다운로드해 체크섬을 검증하고 압축을 푼 뒤 `Cloud Memory Hub.command`를 열어 로컬 Docker 또는 NAS를 선택하세요. 내장 Python이 포함되어 있어 선택한 경로를 먼저 점검하고 누락된 환경을 안내합니다. [최신 릴리스 자산](https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest) · [사용 및 로컬 빌드](docs/nas-installation.md#从干净电脑启动安装向导)

**Windows NAS 설치 마법사.** PowerShell에서 아래 명령을 실행하고 안내에 따라 NAS SSH 정보를 입력해 환경을 점검하세요. Windows에 Docker나 Python을 미리 설치할 필요가 없습니다. [마법사 안내](docs/nas-installation.md#windows-nas-安装向导)

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Wizard
```

기존 Hub는 기존 인스턴스 위에서 업그레이드할 수 있습니다. 백그라운드 업데이트를 지원하는 릴리스는 **시스템 설정 → 버전 업데이트**에서 사용 가능한 버전을 표시합니다. [GitHub Releases](https://github.com/Tsou92/Cloud-Memory-Hub/releases) · [업그레이드 가이드](docs/development-runtime.md#已有实例升级保持配置和身份)

<a id="在-nas-安装发行版"></a>

## 🚀 한 줄 명령으로 NAS 배포

NAS에서 Docker Compose와 SSH를 활성화하고, 로그인된 Tailscale 또는 접근 가능한 HTTPS 진입점을 준비하세요. NAS에는 `curl`, `sha256sum`, `tar`, `flock`, `python3`도 필요합니다(설치 스크립트는 확인만 수행하며 대신 설치하지 않습니다). 아무 디렉터리에서나 사용 중인 OS에 맞는 명령을 실행하고 `USER@NAS`를 NAS SSH 사용자·주소 또는 기존 SSH 별칭으로 바꾸세요.

이 명령은 [v0.1.30 공식 릴리스 자산](https://github.com/Tsou92/Cloud-Memory-Hub/releases/tag/v0.1.30)을 사용합니다.

**Mac / Linux 터미널**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --nas USER@NAS --nas-only)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Nas 'USER@NAS'
```

NAS 주소를 채운 명령을 터미널 실행이 가능한 에이전트에게 보내 그대로 한 번 실행하고 관리자 URL 또는 오류를 보고하도록 요청할 수도 있습니다. 설치 스크립트가 환경 검사, 다운로드, 검증, 시작을 처리합니다.

1. 설치 스크립트가 관리자 콘솔 URL을 출력할 때까지 기다립니다. 최초 실행 시 이미지를 다운로드하고 가져옵니다.
2. 설치 스크립트가 여는 초기 설정 페이지에서 `admin`을 입력하고 새 비밀번호를 설정해 콘솔에 진입합니다.
3. 콘솔의 **기기 및 연결**에서 **컴퓨터 연결**을 클릭해 생성된 명령으로 현재 기기를 페어링합니다.

설치 스크립트는 NAS의 네이티브 Tailscale 또는 단일 공식 Tailscale 컨테이너를 인식합니다. [초기 옵션 및 수동 배포](docs/nas-installation.md) · [기존 인스턴스 업그레이드](docs/development-runtime.md#已有实例升级保持配置和身份)

<details>
<summary>NAS가 없나요? 로컬 Docker에 배포하기</summary>

Linux 컨테이너 모드로 Docker Engine 또는 Docker Desktop을 실행하세요. 기본 관리자 콘솔 주소는 `http://127.0.0.1:8800/hub`이며 현재 컴퓨터에서만 접근할 수 있습니다.

**Mac / Linux 터미널**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --local)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Local
```

</details>

## 🔌 3단계 시작하기

1. **연결 생성.** Hub의 **기기 및 연결**에서 **컴퓨터 연결**을 눌러 각 컴퓨터용 페어링 링크를 생성합니다.
2. **연결 설치.** 대상 컴퓨터에서 생성된 한 줄 명령을 실행합니다. 설치 스크립트가 지원되는 로컬 에이전트를 자동 감지하며, 호스트 안내에 따라 훅을 검토하거나 플러그인을 다시 불러옵니다.
3. **세션 시작.** 지원되는 에이전트에서 임의의 디렉터리나 빈 세션을 엽니다. Hub가 현재 질문과 관련된 기억을 불러오고 응답이 끝난 뒤 가시 내용을 동기화합니다. 콘솔에서 최근 훅과 Hub 영수증을 확인할 수 있습니다. 자세한 내용은 [클라이언트 가이드](docs/client-installation.md)를 참조하세요.

세션 연속성은 턴 간 작업 맥락을 전달합니다. 범용 MCP도 명시적 읽기 및 핸드오프 도구를 제공하며, 로컬 기록 가져오기 및 호스트별 수집 범위는 [클라이언트 가이드](docs/client-installation.md)를 참조하세요.

<a id="mcp-setup"></a>

## Claude Code 및 Codex용 MCP 설정

Hub의 **기기 및 연결**에서 Claude Code 또는 Codex용 연결을 생성하고, 표시된 설치 명령을 대상 컴퓨터에서 실행한 뒤 MCP를 다시 불러오세요. 도구 목록에 `session_briefs`와 `handoff_save`가 포함되어 있는지 확인합니다. 기기 단위 자동 기억을 사용할 때 Codex는 첫 실행 시 호스트 프롬프트에 따라 사용자 수준 훅을 검토하고 신뢰해야 합니다.

<details>
<summary>수동 Mac 클라이언트 구성 (JSON / TOML)</summary>

먼저 Mac 클라이언트를 설치하고 Hub에서 해당 기기의 페어링 파일을 다운로드하세요. 아래 예시 경로를 실제 경로로 바꾸고 `import`가 반환한 `config_file` 경로로 설정을 생성한 뒤 기존 클라이언트 설정에 병합하세요.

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

연결 자격 증명은 페어링된 비공개 설정 파일에서 관리합니다. 설정 후 MCP를 다시 불러오거나 새 세션을 시작하세요. 원격 HTTP MCP, Linux/Windows 연결, 백그라운드 재전송은 [클라이언트 문서](docs/client-installation.md)에서, 도구 매개변수와 권한은 [에이전트 접근 문서](docs/agent-access.md)에서 확인할 수 있습니다.

</details>

## ✅ 현재 지원 범위

| 기능 | 구현 및 검증 범위 |
| --- | --- |
| 기기 간 공유 및 핸드오프 | 실제 NAS와 Mac 2대에서 MCP 읽기/쓰기 및 작업 인계를 검증했습니다. 버전별 재검증 범위는 [인수 기록](docs/reviews/2026-11-10-final-artifact-acceptance.md)을 참조하세요. |
| 기기 수준 자동 기억 | 컴퓨터당 한 번 페어링하면 일반 디렉터리와 빈 세션도 연속성에 참여할 수 있습니다. Claude Code, Codex, OpenCode, Hermes, WorkBuddy의 실제 검증 범위는 [검증 기록](docs/verification.md)을 참조하세요. |
| Claude Code CLI / Codex 데스크톱 | Apple Silicon Mac에서 프로젝트 훅을 설치할 수 있습니다. Codex 데스크톱은 NAS에서 두 개의 실제 채팅으로 자동 업로드 및 연속성을 검증했습니다(새 프로젝트에서는 첫 실행 시 훅 신뢰 필요). |
| 기타 연동 방식 | DeepSeek Harness는 사용자 수준 플러그인을 지원합니다. T3 Code는 프로젝트별 연결과 소스 증분 수집을 지원합니다. 범용 에이전트는 MCP / Skill로 필요 시 읽고 쓸 수 있습니다. [클라이언트 가이드](docs/client-installation.md) 참조. |
| 웹 콘솔 및 백업 | 프로젝트, 기억, 원본, 기기 연결, 백업을 관리합니다. 복원 절차와 훈련 범위는 [백업 및 복원](docs/backup-and-recovery.md)을 참조하세요. |

기억 추출에는 사용 가능한 모델 API가 필요합니다. 외부 API를 사용할 경우 필터링된 프로젝트 내용이 설정한 제공업체로 전송됩니다. API 키는 반드시 개인 Hub 설정 페이지에만 입력하고 공유 기억이나 공개 저장소에 넣지 마세요.

## 📚 주요 문서

> 참고: `docs/` 아래 세부 문서와 `AGENT_INSTALL.md`는 현재 중국어로 유지 관리되고 있습니다.

| 하려는 작업 | 바로가기 |
| --- | --- |
| 초기 배포, 업그레이드 또는 NAS 점검 | [에이전트 및 NAS 설치](docs/nas-installation.md) · [운영 가이드](docs/development-runtime.md) |
| 에이전트 연결 또는 고급 로컬 수집 활성화 | [기기 및 에이전트 연결](docs/client-installation.md) · [자동 회상](docs/agent-recall.md) |
| 백업 구성 또는 이전 버전 복원 | [백업 및 복원](docs/backup-and-recovery.md) |
| 데이터 저장 위치 및 외부 모델 전송 확인 | [데이터 흐름 및 개인정보](docs/data-and-privacy.md) |
| 관리자 비밀번호 분실 시 | [관리자 비밀번호 재설정](docs/development-runtime.md#忘记管理员密码) |
| 완료 및 예정 기능 확인 | [릴리스 계획](docs/release-plan.md) · [요구사항 명세](docs/requirements.md) |
| 기여 또는 보안 취약점 제보 | [기여 가이드](CONTRIBUTING.md) · [엔지니어링 표준](docs/engineering.md) · [보안 안내](SECURITY.md) |

<details>
<summary>실측 증거, 아키텍처 및 개발 체크</summary>

과거 기록은 해당 시점의 버전과 테스트 경계를 유지하며, 모든 새 릴리스가 전체 시나리오를 재검증했음을 의미하지는 않습니다.

| 항목 | 경로 |
| --- | --- |
| 공식 아티팩트 및 실기기 인수 | [최종 아티팩트 인수](docs/reviews/2026-11-10-final-artifact-acceptance.md) · [원링크 온보딩](docs/reviews/2026-11-10-one-link-onboarding.md) |
| 양기기, Claude CLI 및 자동 회상 | [클라이언트 실측](docs/reviews/2026-11-10-self-service-clients.md) · [다음 턴 및 재연결](docs/reviews/2026-11-10-next-turn-and-reconnect.md) |
| 웹 콘솔, 모델 및 관리 백업 | [첫 웹 사용](docs/reviews/2026-11-10-browser-first-use.md) · [모델 카탈로그](docs/reviews/2026-11-10-model-catalog.md) · [자동 백업](docs/reviews/2026-11-10-managed-backup.md) |
| 아키텍처 및 업스트림 재사용 | [아키텍처 개요](docs/architecture/overview.md) · [Hy-Memory / MemHub 평가](docs/research/upstream-assessment.md) |
| 공식 사이트 및 브랜드 자료 | [제품 홈페이지](https://memoryhub.tsounas.cn/index-en.html) · [브랜드 가이드라인](docs/brand/BRAND_GUIDELINES.md) |
| 감사 및 수정 내역 | [2026-11-16 감사 수정](docs/reviews/2026-11-16-audit-fixes.md) |
| 전체 테스트 계획 및 설계 기록 | [검증 계획](docs/verification.md) · [재현 가능한 검증](docs/development-runtime.md#可复现验证) |

개발 전 [기여 가이드](CONTRIBUTING.md)를 읽어주세요. 기본 저장소 검사는 `make check`이며, 런타임·업스트림·컨테이너·실제 에이전트 검증은 변경 내용에 따라 별도로 실행됩니다.

</details>

## 라이선스 및 감사

자체 소스 코드는 **Apache-2.0**을 따릅니다([LICENSE](LICENSE) 및 [NOTICE](NOTICE) 참고). 기억 코어는 [Hy-Memory / MemHub](https://github.com/Tencent-Hunyuan/Hy-Memory)를 재사용하며 고정 업스트림 버전, 패치 및 서드파티 라이선스가 릴리스에 함께 포함됩니다.
