<h1 align="center">Cloud Memory Hub</h1>

<p align="center">
  <img src="assets/brand/banner.svg" alt="Cloud Memory Hub — プロジェクトの記憶を共有し、次のターンへ引き継ぐ。Docker・MCP・セッション引き継ぎ。" width="1280">
</p>

<p align="center"><strong>プロジェクトの記憶を共有し、次のターンへ引き継ぐ。</strong></p>

<p align="center">
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest"><img src="https://img.shields.io/github/v/release/Tsou92/Cloud-Memory-Hub?style=flat-square&amp;color=5644cb" alt="最新リリース"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache--2.0-64748b?style=flat-square" alt="Apache-2.0"></a>
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml"><img src="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml/badge.svg?branch=main" alt="Tests / CI"></a>
  <a href="docs/agent-access.md"><img src="https://img.shields.io/badge/MCP-Ready-106e88?style=flat-square" alt="MCP Ready"></a>
  <a href="https://memoryhub.tsounas.cn/index-en.html"><img src="https://img.shields.io/badge/Website-Cloud_Memory_Hub-5644cb?style=flat-square" alt="製品サイト"></a>
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.es.md">Español</a> ·
  <strong>日本語</strong> ·
  <a href="README.ko.md">한국어</a> ·
  <a href="README.fr.md">Français</a> ·
  <a href="README.de.md">Deutsch</a>
</p>

Cloud Memory Hub は、**NAS またはローカル Docker** にセルフホストできるオープンソースのプロジェクトメモリ共有サービスです。各PCを一度ペアリングするだけで、対応エージェントが通常セッションから許可された可視メッセージを同期し、次のターンで関連メモリを想起します。共有プロジェクトは Git リポジトリに紐づけることも、単独でペアリングすることもできます。詳細が必要な場合は、MCP ツールを使って元の Markdown 会話履歴の参照、メモリの書き込み、明示的なタスク引き継ぎを行えます。

<p align="center">
  <a href="https://memoryhub.tsounas.cn/index-en.html">製品サイト</a> ·
  <a href="AGENT_INSTALL.md">エージェント自動導入</a> ·
  <a href="#初回デプロイ">初回デプロイ</a> ·
  <a href="#mcp-setup">MCP 設定</a> ·
  <a href="docs/client-installation.md">接続ガイド</a> ·
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/issues">Issue 報告</a>
</p>

## 選ばれる理由

| よくある場面 | 単一デバイス／単一エージェント | Cloud Memory Hub |
| --- | --- | --- |
| Claude Code で方針を決め、別PCの Codex に切り替える | 目的と完了済み作業を最初から説明し直す必要がある | 同じプロジェクトでフックを有効にした Codex が次のターンで関連セッション要約を想起 |
| ターン終了時に一時的なネットワーク障害が発生 | 現在のデバイスのローカル状態・記録に依存 | フィルタ済みイベントをローカルの送信待ちキューに保存し、再接続時に自動再送 |
| 別デバイスでそのまま作業の続きから再開したい | 次のステップやブロッカーを手動でコピー | MCP で構造化ハンドオフを保存し、同一プロジェクトの認可済み端末から `handoff_id` で読み込み |

## セッション引き継ぎの仕組み

[![Cloud Memory Hub セッション引き継ぎアーキテクチャ図](assets/brand/architecture-handoff.svg)](assets/brand/architecture-handoff.svg)

1. **ローカルキューへの蓄積。** Claude Code などのプロジェクトフックが許可された可視プロンプトと最終回答を取得し、ローカルで認証情報をフィルタした上で `LocalOutbox` に書き込みます。
2. **Hub への受理。** コネクタがイベントを送信すると、Hub がデバイス・プロジェクト・ソースの認可を検証し、安定したイベント ID で重複再送を処理して永続レシートを返します。
3. **次ターンの想起。** 別端末の Codex が有効化されたプロジェクトフック経由で関連する `session_briefs` を想起します。詳細が必要な場合は `session_markdown` で原文をページ取得します。
4. **非同期の長期メモリ抽出。** モデルプロバイダを設定すると、MemHub Core キューがバックグラウンドで長期メモリを抽出し、`memory_search` で検索可能になります。セッション要約は原文受理後すぐに参照できます。
5. **明示的な MCP ハンドオフ。** 指定した引き継ぎには、端末 A から `handoff_save` で目標・進捗・次の手順を保存し、端末 B から返却された `handoff_id` で `handoff_load` を呼び出します。

> **実験的リリース。** メモリ用の独立したバックアップ・元ソースを保持してください。完全な履歴自動インポートは現在 Claude Code／Codex／DSH セッションに対する明示的な `source_root` 指定で対応しています。添付ファイル解析は履歴インポート時のオプションであるローカル PDF テキスト層およびプレーンテキスト抽出に限定されます。オフライン時の明示的読み取りは前回の成功読み取りキャッシュのみ利用可能で、端末間の自動想起にはネットワーク接続が必要です。外部モデルへのデータ送信については[データとプライバシー](docs/data-and-privacy.md)をご確認ください。

<a id="初回デプロイ"></a>

## 初回デプロイ

**AI エージェントによる自動デプロイ（推奨）。** 本リポジトリの URL または [AGENT_INSTALL.md](AGENT_INSTALL.md) を Claude Code / Codex / OpenCode / Antigravity / DeepSeek Harness / WorkBuddy / Hermes に共有するだけで、エージェントがローカル OS・Docker・SSH NAS エイリアスを読み取り専用で確認し、1回のユーザー確認後に公式の固定スクリプトでデプロイ・ペアリング・リポジトリ紐づけを完了します。

**Apple Silicon Mac セットアップウィザード。** ウィザード資産を含むリリースから `cloud-memory-hub-setup-<tag>-macos-arm64.zip` をダウンロードし、チェックサム検証後に解凍して `Cloud Memory Hub.command` を開き、ローカル Docker または NAS を選択します。Python を同梱しており、選択パスの事前確認と不足環境の案内を行います。 [最新リリース資産](https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest) · [使い方とローカルビルド](docs/nas-installation.md#从干净电脑启动安装向导)

**Windows NAS セットアップウィザード。** PowerShell で以下のコマンドを実行し、案内に従って NAS の SSH 情報入力と事前チェックを行います。Windows 側に Docker や Python を事前インストールする必要はありません。 [ウィザード手順](docs/nas-installation.md#windows-nas-安装向导)

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Wizard
```

既存の Hub はそのままアップグレードできます。管理型バックグラウンド更新に対応したリリースでは **システム設定 → バージョン更新** に利用可能なバージョンが表示されます。 [GitHub Releases](https://github.com/Tsou92/Cloud-Memory-Hub/releases) · [アップグレード手順](docs/development-runtime.md#已有实例升级保持配置和身份)

<a id="在-nas-安装发行版"></a>

## 🚀 ワンコマンド NAS デプロイ

NAS で Docker Compose と SSH を有効化し、ログイン済みの Tailscale または到達可能な HTTPS エントリーポイントを用意してください。NAS 側には `curl`、`sha256sum`、`tar`、`flock`、`python3` が必要です（インストーラは確認のみで自動導入は行いません）。任意のディレクトリで PC の OS に合わせたコマンドを実行し、`USER@NAS` を NAS の SSH ユーザー名・アドレスまたは SSH エイリアスに置き換えてください。

コマンドは [v0.1.30 の公式リリース資産](https://github.com/Tsou92/Cloud-Memory-Hub/releases/tag/v0.1.30) を使用します。

**Mac / Linux ターミナル**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --nas USER@NAS --nas-only)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Nas 'USER@NAS'
```

NAS アドレスを埋めたコマンドをターミナル実行可能なエージェントに渡し、そのまま1回実行して管理画面 URL またはエラー内容を報告させることもできます。インストーラが環境チェック・ダウンロード・検証・起動を一括で行います。

1. インストーラが管理画面の URL を出力するまで待ちます。初回はコンテナイメージのダウンロードと読み込みを行います。
2. インストーラが開く初期設定ページで `admin` を入力し、独自の新しいパスワードを設定して管理画面に入ります。
3. 管理画面の **デバイスと接続** を開き、**PC を接続** をクリックして表示されたコマンドで端末をペアリングします。

インストーラは NAS 上のネイティブ Tailscale または単一の公式 Tailscale コンテナを検出します。[初回オプションと手動デプロイ](docs/nas-installation.md) · [既存インスタンスのアップグレード](docs/development-runtime.md#已有实例升级保持配置和身份)

<details>
<summary>NAS がない場合：ローカル Docker にデプロイ</summary>

Linux コンテナモードで Docker Engine または Docker Desktop を起動してください。デフォルトの管理画面アドレスは `http://127.0.0.1:8800/hub` で、このPCからのみアクセスできます。

**Mac / Linux ターミナル**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --local)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Local
```

</details>

## 🔌 3ステップで利用開始

1. **接続リンクを生成。** Hub の **デバイスと接続** で **PC を接続** をクリックし、各PCごとにリンクを生成します。
2. **接続をインストール。** 対象PCで生成されたワンラインコマンドを実行します。インストーラは対応エージェントを自動検出し、ホストの案内に従ってフックの確認やプラグインの再読み込みを行います。
3. **セッションを開始。** 対応エージェントで任意のディレクトリまたは空のセッションを開きます。Hub が現在のプロンプトに関連する記憶を想起し、回答完了後に可視メッセージを同期します。管理画面で直近のフックと Hub レシートを確認できます。詳細は[接続ガイド](docs/client-installation.md)をご覧ください。

セッション引き継ぎによりタスクコンテキストが引き継がれます。汎用 MCP でも明示的な読み取り・ハンドオフツールを提供しています。ローカル履歴インポートやホストごとの取得範囲は[接続ガイド](docs/client-installation.md)をご参照ください。

<a id="mcp-setup"></a>

## Claude Code と Codex の MCP 設定

Hub の **デバイスと接続** で Claude Code または Codex 用の接続を生成し、表示されたインストールコマンドを対象PCで実行してから MCP を再読み込みします。ツール一覧に `session_briefs` と `handoff_save` が表示されることを確認してください。デバイス単位の自動記憶を使う場合、Codex では初回表示時にユーザーレベルフックを審査・信頼してください。

<details>
<summary>Mac クライアントの手動設定（JSON / TOML）</summary>

先に Mac クライアントをインストールし、Hub から端末用ペアリングファイルをダウンロードします。以下のプレースホルダーパスを置き換え、`import` が返した `config_file` で設定を生成して既存の設定にマージしてください。

```sh
"/path/to/installed/bin/cloud-memory-setup" import --pairing-file "/path/to/downloaded-pairing.json"
"/path/to/installed/bin/cloud-memory-setup" mcp-config --config-file "/path/to/private/agent.json"
"/path/to/installed/bin/cloud-memory-setup" mcp-config --config-file "/path/to/private/agent.json" --format codex
```

**Claude Code（JSON）**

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

**Codex（TOML）**

```toml
[mcp_servers.cloud-memory-hub]
command = "/path/to/installed/bin/cloud-memory-mcp"
args = ["--config-file", "/path/to/private/agent.json"]
```

接続認証情報はペアリング済みのプライベート設定で管理されます。設定後に MCP を再読み込みするか新しいセッションを開始してください。リモート HTTP MCP・Linux／Windows 接続・ローカル再送については[クライアント文書](docs/client-installation.md)、ツール引数と認可については [Agent アクセス文書](docs/agent-access.md)をご覧ください。

</details>

## ✅ 現在の対応範囲

| 機能 | 実装・検証済みの範囲 |
| --- | --- |
| デバイス間の共有と引き継ぎ | 実機 NAS と Mac 2台での MCP 読み書きおよびタスク引き継ぎを検証済み。バージョン別の再検証範囲は[受け入れ記録](docs/reviews/2026-11-10-final-artifact-acceptance.md)を参照。 |
| デバイス単位の自動記憶 | PC ごとに1回ペアリングすると、通常ディレクトリや空セッションも引き継ぎ対象になります。Claude Code・Codex・OpenCode・Hermes・WorkBuddy の実測範囲は[検証記録](docs/verification.md)を参照。 |
| Claude Code CLI / Codex デスクトップ | Apple Silicon Mac でプロジェクトフックに対応。Codex デスクトップは NAS 上の2つの実チャットで自動アップロード・引き継ぎを検証済み（新規プロジェクトでは初回フック信頼が必要）。 |
| その他の接続方法 | DeepSeek Harness はユーザーレベルプラグインに対応。T3 Code はプロジェクト単位接続とソース増分取得に対応。汎用エージェントは MCP / Skill でオンデマンド読み書きが可能。詳細は[接続ガイド](docs/client-installation.md)を参照。 |
| Web コンソールとバックアップ | プロジェクト・メモリ・原文・デバイス接続・バックアップを管理。復元手順と訓練範囲は[バックアップと復元](docs/backup-and-recovery.md)を参照。 |

メモリ抽出には利用可能なモデル API が必要です。外部 API を使用する場合、フィルタ済みのプロジェクト内容が設定先プロバイダへ送信されます。API キーは必ず自身の Hub 設定ページにのみ入力し、共有メモリや公開リポジトリには含めないでください。

## 📚 ドキュメント一覧

> 注記：`docs/` 配下の詳細ドキュメントおよび `AGENT_INSTALL.md` は現在中国語で維持されています。

| やりたいこと | 参照先 |
| --- | --- |
| 初回導入・アップグレード・NAS トラブル対応 | [Agent / NAS インストールガイド](docs/nas-installation.md) · [運用ガイド](docs/development-runtime.md) |
| エージェント接続・高度なローカル取得設定 | [デバイス・Agent 接続ガイド](docs/client-installation.md) · [自動想起](docs/agent-recall.md) |
| バックアップ設定・履歴バージョンの復元 | [バックアップと復元](docs/backup-and-recovery.md) |
| データの保存先と外部モデル送信範囲の確認 | [データの行き先とプライバシー](docs/data-and-privacy.md) |
| 管理者パスワードを忘れた場合 | [管理者パスワードのリセット](docs/development-runtime.md#忘记管理员密码) |
| 完了済み機能と今後の計画の確認 | [リリース計画](docs/release-plan.md) · [要件定義](docs/requirements.md) |
| 開発への参加・セキュリティ問題の報告 | [コントリビュートガイド](CONTRIBUTING.md) · [エンジニアリング規範](docs/engineering.md) · [セキュリティ](SECURITY.md) |

<details>
<summary>実測エビデンス・アーキテクチャ・開発チェック</summary>

過去の検証記録には当時のバージョンおよびテスト境界が保持されており、すべての新リリースで全シナリオが再検証されていることを意味するものではありません。

| 内容 | リンク |
| --- | --- |
| 公式成果物と実機受け入れ | [最終成果物受け入れ](docs/reviews/2026-11-10-final-artifact-acceptance.md) · [ワンリンク導入](docs/reviews/2026-11-10-one-link-onboarding.md) |
| 2台検証・Claude CLI・自動想起 | [クライアント実測](docs/reviews/2026-11-10-self-service-clients.md) · [次ターンと再接続](docs/reviews/2026-11-10-next-turn-and-reconnect.md) |
| Web UI・モデル・バックアップ | [初回 Web 利用](docs/reviews/2026-11-10-browser-first-use.md) · [モデル設定](docs/reviews/2026-11-10-model-catalog.md) · [自動バックアップ](docs/reviews/2026-11-10-managed-backup.md) |
| アーキテクチャとアップストリーム再利用 | [アーキテクチャ](docs/architecture/overview.md) · [Hy-Memory / MemHub 再利用評価](docs/research/upstream-assessment.md) |
| 公式サイトとブランド素材 | [製品サイト](https://memoryhub.tsounas.cn/index-en.html) · [ブランドガイドライン](docs/brand/BRAND_GUIDELINES.md) |
| 監査と修正 | [2026-11-16 監査修正](docs/reviews/2026-11-16-audit-fixes.md) |
| 全テスト計画・設計記録 | [検証計画](docs/verification.md) · [再現可能なチェック](docs/development-runtime.md#可复现验证) |

開発前に[コントリビュートガイド](CONTRIBUTING.md)をお読みください。基本チェックは `make check` です。ランタイム・アップストリーム・コンテナ・実エージェント検証は変更に応じて個別に実行され、基本チェックの通過のみをもって全製品機能の検証完了とはみなしません。

</details>

## ライセンスと謝辞

独自ソースコードは **Apache-2.0** で公開されています（[LICENSE](LICENSE) および [NOTICE](NOTICE) を参照）。メモリコアには [Hy-Memory / MemHub](https://github.com/Tencent-Hunyuan/Hy-Memory) を再利用しており、固定されたアップストリーム版、パッチ、サードパーティライセンスはリリースに含まれています。
