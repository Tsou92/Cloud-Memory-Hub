<h1 align="center">Cloud Memory Hub</h1>

<p align="center">
  <img src="assets/brand/banner.svg" alt="Cloud Memory Hub — Partagez la mémoire du projet. Reprenez au tour suivant. Docker, MCP et transfert de session." width="1280">
</p>

<p align="center"><strong>Partagez la mémoire du projet. Reprenez au tour suivant.</strong></p>

<p align="center">
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest"><img src="https://img.shields.io/github/v/release/Tsou92/Cloud-Memory-Hub?style=flat-square&amp;color=5644cb" alt="Dernière version"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache--2.0-64748b?style=flat-square" alt="Apache-2.0"></a>
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml"><img src="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml/badge.svg?branch=main" alt="Tests / CI"></a>
  <a href="docs/agent-access.md"><img src="https://img.shields.io/badge/MCP-Ready-106e88?style=flat-square" alt="MCP Ready"></a>
  <a href="https://memoryhub.tsounas.cn/index-en.html"><img src="https://img.shields.io/badge/Website-Cloud_Memory_Hub-5644cb?style=flat-square" alt="Site web"></a>
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.es.md">Español</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a> ·
  <strong>Français</strong> ·
  <a href="README.de.md">Deutsch</a>
</p>

Cloud Memory Hub est un service open source auto-hébergé déployable sur un **NAS ou Docker local**. Appairez chaque ordinateur une seule fois : les agents compatibles synchronisent les messages visibles depuis les sessions ordinaires et rappellent le contexte pertinent au tour suivant. Les projets partagés peuvent être associés à un dépôt Git ou appairés séparément. Lorsque davantage de détails sont nécessaires, les outils MCP permettent de lire les transcriptions Markdown d'origine, d'écrire des mémoires ou d'enregistrer des transferts explicites.

<p align="center">
  <a href="https://memoryhub.tsounas.cn/index-en.html">Site web</a> ·
  <a href="AGENT_INSTALL.md">Déploiement par agent</a> ·
  <a href="#premier-deploiement">Premier déploiement</a> ·
  <a href="#mcp-setup">Configuration MCP</a> ·
  <a href="docs/client-installation.md">Guide client</a> ·
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/issues">Signaler un bug</a>
</p>

## Pourquoi l'utiliser

| Scénario courant | Appareil unique / agent unique | Cloud Memory Hub |
| --- | --- | --- |
| Valider un plan dans Claude Code puis passer à Codex sur un autre ordinateur | Obligation de réexpliquer les objectifs et le travail déjà effectué | Codex dans le même projet avec hooks activés rappelle les résumés de session pertinents au tour suivant |
| Réseau temporairement indisponible en fin de tour | Dépend de l'état et des journaux locaux de l'appareil actuel | Les événements filtrés restent dans la file d'envoi locale et sont renvoyés dès la reconnexion |
| Reprendre exactement là où la tâche s'est arrêtée sur un autre poste | Copier manuellement les prochaines étapes et blocages | Enregistrez un transfert structuré via MCP et chargez-le avec `handoff_id` sur un appareil autorisé |

## Fonctionnement de la continuité de session

[![Architecture de continuité de session Cloud Memory Hub](assets/brand/architecture-handoff.svg)](assets/brand/architecture-handoff.svg)

1. **Mise en file locale.** Les hooks de projet (comme Claude Code) capturent les prompts visibles autorisés et les réponses finales, filtrent localement les identifiants puis écrivent dans `LocalOutbox`.
2. **Admission par le Hub.** Le connecteur transmet les événements ; le Hub vérifie l'autorisation de l'appareil, du projet et de la source, gère la déduplication par identité d'événement stable et renvoie un accusé persistant.
3. **Rappel au tour suivant.** Codex sur un autre appareil rappelle les `session_briefs` pertinents via les hooks de projet activés. Pour plus de détails, `session_markdown` pagine la transcription originale.
4. **Extraction asynchrone de mémoire à long terme.** Lorsqu'un fournisseur de modèle est configuré, la file MemHub Core extrait la mémoire à long terme en arrière-plan, interrogeable via `memory_search`. Les résumés de session sont disponibles dès l'admission des originaux.
5. **Transferts MCP explicites.** Pour un passage de relais ciblé, l'appareil A appelle `handoff_save` pour enregistrer objectif, avancée et prochaines étapes, et l'appareil B appelle `handoff_load` avec le `handoff_id` renvoyé.

> **Version expérimentale.** Conservez des sources indépendantes pour vos mémoires. L'importation automatique complète de l'historique exige actuellement une configuration explicite de `source_root` pour les sessions Claude Code, Codex et DSH. L'analyse des pièces jointes est actuellement limitée à l'extraction locale optionnelle de texte PDF et texte brut lors de l'importation historique. Hors ligne, les lectures explicites n'utilisent que le cache local de la dernière lecture réussie ; le rappel automatique inter-appareils nécessite une connexion réseau. Voir [Données et confidentialité](docs/data-and-privacy.md) pour les flux vers les modèles externes.

<a id="premier-deploiement"></a>

## Premier déploiement

**Déploiement automatique par agent IA (recommandé).** Partagez directement l'URL de ce dépôt ou [AGENT_INSTALL.md](AGENT_INSTALL.md) avec Claude Code / Codex / OpenCode / Antigravity / DeepSeek Harness / WorkBuddy / Hermes. L'agent effectue une détection en lecture seule du système, de Docker et des alias SSH NAS, vous demande confirmation une fois, puis exécute les scripts officiels verrouillés pour terminer le déploiement, l'appairage et l'association du dépôt.

**Assistant d'installation Mac Apple Silicon.** Téléchargez `cloud-memory-hub-setup-<tag>-macos-arm64.zip` depuis une release incluant l'assistant. Vérifiez son empreinte, décompressez-le, ouvrez `Cloud Memory Hub.command` et choisissez Docker local ou NAS. L'assistant embarque Python, vérifie le chemin choisi et signale les prérequis manquants. [Derniers artefacts](https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest) · [Utilisation et build local](docs/nas-installation.md#从干净电脑启动安装向导)

**Assistant NAS Windows.** Exécutez la commande ci-dessous dans PowerShell et suivez les invites pour saisir les informations SSH du NAS et vérifier l'environnement. Docker et Python n'ont pas besoin d'être préinstallés sur Windows. [Guide de l'assistant](docs/nas-installation.md#windows-nas-安装向导)

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Wizard
```

Les instances Hub existantes peuvent être mises à niveau sur place. Les releases prenant en charge les mises à jour en arrière-plan affichent les versions disponibles dans **Paramètres système → Mises à jour de version**. [GitHub Releases](https://github.com/Tsou92/Cloud-Memory-Hub/releases) · [Guide de mise à niveau](docs/development-runtime.md#已有实例升级保持配置和身份)

<a id="在-nas-安装发行版"></a>

## 🚀 Déploiement NAS en une commande

Activez Docker Compose et SSH sur votre NAS, et préparez un accès Tailscale connecté ou une entrée HTTPS accessible. Le NAS doit également disposer de `curl`, `sha256sum`, `tar`, `flock` et `python3` (l'installateur vérifie leur présence sans les installer). Exécutez depuis n'importe quel répertoire la commande adaptée à votre ordinateur en remplaçant `USER@NAS` par l'utilisateur et l'adresse SSH du NAS, ou un alias SSH existant.

Ces commandes utilisent les [artefacts officiels v0.1.30](https://github.com/Tsou92/Cloud-Memory-Hub/releases/tag/v0.1.30).

**Terminal Mac / Linux**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --nas USER@NAS --nas-only)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Nas 'USER@NAS'
```

Vous pouvez aussi transmettre la commande complétée avec l'adresse du NAS à un agent disposant d'un terminal en lui demandant de l'exécuter telle quelle une fois et de vous renvoyer l'adresse d'administration ou l'erreur éventuelle. L'installateur gère les contrôles, le téléchargement, la vérification et le démarrage.

1. Attendez que l'installateur affiche l'URL de la console d'administration. Le premier lancement télécharge et importe l'image.
2. Sur la page d'initialisation ouverte par l'installateur, saisissez `admin` et définissez votre propre mot de passe.
3. Dans la console, ouvrez **Appareils et connexions**, cliquez sur **Connecter un ordinateur**, puis exécutez la commande affichée pour appairer cet appareil.

L'installateur détecte Tailscale natif sur le NAS ou un conteneur officiel Tailscale unique. [Options initiales et déploiement manuel](docs/nas-installation.md) · [Mise à niveau d'une instance existante](docs/development-runtime.md#已有实例升级保持配置和身份)

<details>
<summary>Pas de NAS ? Déployer sur Docker local</summary>

Démarrez Docker Engine ou Docker Desktop en mode conteneurs Linux. L'adresse par défaut de la console est `http://127.0.0.1:8800/hub`, accessible uniquement depuis cette machine.

**Terminal Mac / Linux**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --local)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Local
```

</details>

## 🔌 Mise en route en trois étapes

1. **Générer une connexion.** Dans le Hub sous **Appareils et connexions**, cliquez sur **Connecter un ordinateur** afin de générer un lien pour chaque ordinateur.
2. **Installer la connexion.** Exécutez la commande générée sur l'ordinateur cible. L'installateur détecte automatiquement les agents pris en charge. Suivez les invites de l'hôte pour valider les hooks ou recharger les plugins.
3. **Démarrer une session.** Ouvrez n'importe quel dossier ou session vide dans un agent compatible. Le Hub rappelle les mémoires pertinentes pour la requête courante et synchronise les messages visibles après la réponse. Consultez les hooks récents et accusés dans la console. Voir le [Guide client](docs/client-installation.md).

La continuité de session transmet le contexte de tâche d'un tour à l'autre. Le serveur MCP générique fournit aussi des outils explicites de lecture et de transfert ; voir le [Guide client](docs/client-installation.md) pour l'importation locale et la portée par hôte.

<a id="mcp-setup"></a>

## Configurer MCP pour Claude Code et Codex

Générez une connexion pour Claude Code ou Codex dans **Appareils et connexions** de votre Hub, exécutez la commande d'installation sur la machine cible, puis rechargez MCP. Vérifiez la présence de `session_briefs` et `handoff_save` dans la liste des outils. Avec la mémoire automatique au niveau de l'appareil, examinez et approuvez les hooks utilisateur dans Codex lors de la première invite.

<details>
<summary>Configuration manuelle du client Mac (JSON / TOML)</summary>

Installez d'abord le client Mac et téléchargez le fichier d'appairage de cet appareil depuis le Hub. Remplacez les chemins d'exemple ci-dessous, puis utilisez le chemin `config_file` renvoyé par `import` pour générer et fusionner la configuration dans votre client existant.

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

Les identifiants de connexion sont gérés par la configuration privée appairée. Rechargez MCP ou ouvrez une nouvelle session après modification. Voir la [documentation client](docs/client-installation.md) pour MCP HTTP distant, Linux/Windows et la file locale, et [Accès des agents](docs/agent-access.md) pour les paramètres et autorisations des outils.

</details>

## ✅ Périmètre actuel de prise en charge

| Capacité | Ce qui est implémenté et vérifié |
| --- | --- |
| Partage et transfert inter-appareils | Validé sur NAS réel et deux Mac pour la lecture/écriture MCP et le transfert de tâches ; voir la portée par version dans le [Registre d'acceptation](docs/reviews/2026-11-10-final-artifact-acceptance.md). |
| Mémoire automatique par appareil | Un seul appairage par ordinateur permet aux dossiers ordinaires et sessions vides de participer à la continuité. Voir la couverture réelle pour Claude Code, Codex, OpenCode, Hermes et WorkBuddy dans [Vérification](docs/verification.md). |
| Claude Code CLI / Codex Desktop | Hooks de projet pris en charge sur Mac Apple Silicon. Codex Desktop vérifié sur NAS avec de vraies conversations pour l'envoi auto et la reprise ; approuvez les hooks à l'ouverture de nouveaux projets. |
| Autres intégrations | DeepSeek Harness prend en charge les plugins utilisateur. T3 Code prend en charge les hooks par projet et la capture incrémentielle des sources. Les agents génériques utilisent MCP / Skill à la demande. Voir le [Guide client](docs/client-installation.md). |
| Console web et sauvegardes | Gestion des projets, mémoires, originaux, connexions et sauvegardes ; voir les procédures et limites d'exercice dans [Sauvegarde et restauration](docs/backup-and-recovery.md). |

L'extraction de mémoire requiert une API de modèle opérationnelle. Lors de l'utilisation d'un fournisseur externe, le contenu filtré du projet est envoyé au fournisseur configuré ; saisissez vos clés uniquement dans les paramètres de votre Hub privé, jamais dans les mémoires partagées ou dépôts publics.

## 📚 Documentation

> Remarque : la documentation détaillée sous `docs/` et `AGENT_INSTALL.md` est actuellement maintenue en chinois simplifié.

| Objectif | Lien |
| --- | --- |
| Déploiement initial, mise à niveau ou dépannage NAS | [Installation NAS et agent](docs/nas-installation.md) · [Guide d'exécution](docs/development-runtime.md) |
| Connecter des agents ou activer la capture locale | [Appareils et agents](docs/client-installation.md) · [Rappel automatique](docs/agent-recall.md) |
| Configurer les sauvegardes ou restaurer une version | [Sauvegarde et restauration](docs/backup-and-recovery.md) |
| Où vivent les données et quand elles sortent vers un modèle externe | [Données et confidentialité](docs/data-and-privacy.md) |
| Mot de passe administrateur oublié | [Réinitialiser le mot de passe](docs/development-runtime.md#忘记管理员密码) |
| Capacités livrées et prévues | [Plan de publication](docs/release-plan.md) · [Spécifications](docs/requirements.md) |
| Contribuer ou signaler un problème de sécurité | [Contribuer](CONTRIBUTING.md) · [Ingénierie](docs/engineering.md) · [Sécurité](SECURITY.md) |

<details>
<summary>Preuves de vérification, architecture et contrôles développeur</summary>

Les rapports historiques conservent leur version et périmètre d'essai d'origine et ne garantissent pas que chaque nouvelle version a ré-exécuté tous les scénarios.

| Sujet | Lien |
| --- | --- |
| Artefacts officiels et validation sur appareils réels | [Acceptation finale](docs/reviews/2026-11-10-final-artifact-acceptance.md) · [Onboarding par lien unique](docs/reviews/2026-11-10-one-link-onboarding.md) |
| Deux machines, Claude CLI et rappel automatique | [Clients en libre-service](docs/reviews/2026-11-10-self-service-clients.md) · [Tour suivant et reconnexion](docs/reviews/2026-11-10-next-turn-and-reconnect.md) |
| Console web, modèles et sauvegarde gérée | [Premier usage web](docs/reviews/2026-11-10-browser-first-use.md) · [Catalogue de modèles](docs/reviews/2026-11-10-model-catalog.md) · [Sauvegarde gérée](docs/reviews/2026-11-10-managed-backup.md) |
| Architecture et réutilisation upstream | [Vue d'architecture](docs/architecture/overview.md) · [Évaluation Hy-Memory / MemHub](docs/research/upstream-assessment.md) |
| Site web et charte graphique | [Site produit](https://memoryhub.tsounas.cn/index-en.html) · [Charte et ressources](docs/brand/BRAND_GUIDELINES.md) |
| Audits et correctifs | [Correctifs d'audit 2026-11-16](docs/reviews/2026-11-16-audit-fixes.md) |
| Plan de test complet et conception | [Plan de vérification](docs/verification.md) · [Contrôles reproductibles](docs/development-runtime.md#可复现验证) |

Lisez [Contribuer](CONTRIBUTING.md) avant de développer. La vérification de base du dépôt est `make check` ; les suites runtime, upstream, conteneur et agents réels sont exécutées séparément selon chaque modification.

</details>

## Licence et remerciements

Le code source original est sous licence **Apache-2.0** (voir [LICENSE](LICENSE) et [NOTICE](NOTICE)). Le cœur mémoire réutilise [Hy-Memory / MemHub](https://github.com/Tencent-Hunyuan/Hy-Memory) ; la révision épinglée, les correctifs et les licences tierces sont conservés dans chaque version.
