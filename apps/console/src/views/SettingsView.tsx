import { Coins, Cpu, Download, HardDrive, ShieldCheck } from "lucide-react";
import { useI18n } from "../i18n/I18nContext";
import type { SettingsTab } from "../router";
import { BackupsSettingsTab } from "./settings/BackupsSettingsTab";
import { ModelSettingsTab } from "./settings/ModelSettingsTab";
import { SecuritySettingsTab } from "./settings/SecuritySettingsTab";
import { UsageSettingsTab } from "./settings/UsageSettingsTab";
import { UpdatesSettingsTab, type useUpdateStatus } from "./settings/UpdatesSettingsTab";

const TABS: {
  id: SettingsTab;
  labelKey: string;
  Icon: typeof Cpu;
}[] = [
  { id: "model", labelKey: "settings.tab.model", Icon: Cpu },
  { id: "usage", labelKey: "settings.tab.usage", Icon: Coins },
  { id: "backups", labelKey: "settings.tab.backups", Icon: HardDrive },
  { id: "security", labelKey: "settings.tab.security", Icon: ShieldCheck },
  { id: "updates", labelKey: "settings.tab.updates", Icon: Download },
];

export function SettingsView({
  tab,
  onSelectTab,
  updates,
}: {
  tab: SettingsTab;
  onSelectTab(next: SettingsTab): void;
  updates: ReturnType<typeof useUpdateStatus>;
}) {
  const { t } = useI18n();
  return (
    <div className="cmh-page">
      <header className="cmh-page-header">
        <div>
          <h1>{t("settings.title")}</h1>
          <p>{t("settings.subtitle")}</p>
        </div>
      </header>

      <nav className="cmh-tabs cmh-tabs--bar" aria-label={t("settings.tabsAria")}>
        {TABS.map(({ id, labelKey, Icon }) => {
          const active = tab === id;
          return (
            <button
              key={id}
              type="button"
              aria-current={active ? "page" : undefined}
              className={active ? "is-active" : ""}
              onClick={() => onSelectTab(id)}
            >
              <Icon size={15} />
              <span>{t(labelKey)}</span>
            </button>
          );
        })}
      </nav>

      <div className="cmh-settings-stage">
        {tab === "model" ? <ModelSettingsTab /> : null}
        {tab === "usage" ? <UsageSettingsTab /> : null}
        {tab === "backups" ? <BackupsSettingsTab /> : null}
        {tab === "security" ? <SecuritySettingsTab /> : null}
        {tab === "updates" ? <UpdatesSettingsTab updates={updates} /> : null}
      </div>
    </div>
  );
}
