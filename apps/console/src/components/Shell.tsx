import {
  ArrowUpRight,
  Check,
  ChevronDown,
  Database,
  FolderKanban,
  Globe2,
  Info,
  Laptop,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  RefreshCw,
  Settings2,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { isAuthExpiredError } from "../api/hub-api";
import { useHub } from "../context/HubContext";
import { LanguageSwitch, useI18n } from "../i18n/I18nContext";
import type { ConsoleView, SettingsTab } from "../router";
import { CreateProjectModal } from "./CreateProjectModal";
import { Badge, Button, Modal } from "./ui";

const MOBILE_NAV_QUERY = "(max-width: 820px)";

function readMobileNavMatches(): boolean {
  if (typeof window === "undefined") return false;
  if (typeof window.matchMedia === "function") {
    return window.matchMedia(MOBILE_NAV_QUERY).matches;
  }
  return window.innerWidth <= 820;
}

const NAV_ITEMS: {
  id: ConsoleView;
  labelKey: string;
  subtitleKey: string;
  Icon: typeof LayoutDashboard;
  projectScoped: boolean;
}[] = [
  {
    id: "overview",
    labelKey: "shell.nav.overview",
    subtitleKey: "shell.nav.overviewSub",
    Icon: LayoutDashboard,
    projectScoped: true,
  },
  {
    id: "memories",
    labelKey: "shell.nav.memories",
    subtitleKey: "shell.nav.memoriesSub",
    Icon: Database,
    projectScoped: true,
  },
  {
    id: "history",
    labelKey: "shell.nav.history",
    subtitleKey: "shell.nav.historySub",
    Icon: MessageSquareText,
    projectScoped: true,
  },
  {
    id: "ask",
    labelKey: "shell.nav.ask",
    subtitleKey: "shell.nav.askSub",
    Icon: Sparkles,
    projectScoped: true,
  },
  {
    id: "devices",
    labelKey: "shell.nav.devices",
    subtitleKey: "shell.nav.devicesSub",
    Icon: Laptop,
    projectScoped: false,
  },
  {
    id: "settings",
    labelKey: "shell.nav.settings",
    subtitleKey: "shell.nav.settingsSub",
    Icon: Settings2,
    projectScoped: false,
  },
];

export function Shell({
  view,
  onNavigate,
  children,
  newVersion,
}: {
  view: ConsoleView;
  onNavigate(next: ConsoleView, tab?: SettingsTab): void;
  children(props: { openCreateProject(): void }): ReactNode;
  newVersion?: string | null;
}) {
  const {
    bootstrap,
    project,
    select,
    addProject,
    moreProjects,
    refresh,
    loading,
    error,
  } = useHub();
  const { locale, t } = useI18n();

  const [isMobileNav, setIsMobileNav] = useState<boolean>(readMobileNavMatches);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [projectFilter, setProjectFilter] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [noticeOpen, setNoticeOpen] = useState(false);
  const switcherRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    document.title = project
      ? `${project.display_name} · Cloud Memory Hub`
      : "Cloud Memory Hub";
  }, [project]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const syncViewport = () => {
      const matches = readMobileNavMatches();
      setIsMobileNav(matches);
      if (!matches) setMobileMenuOpen(false);
    };
    syncViewport();
    if (typeof window.matchMedia === "function") {
      const mql = window.matchMedia(MOBILE_NAV_QUERY);
      if (typeof mql.addEventListener === "function") {
        mql.addEventListener("change", syncViewport);
        return () => mql.removeEventListener("change", syncViewport);
      }
    }
    window.addEventListener("resize", syncViewport);
    return () => window.removeEventListener("resize", syncViewport);
  }, []);

  useEffect(() => {
    if (!mobileMenuOpen) return;
    const onEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMobileMenuOpen(false);
    };
    document.addEventListener("keydown", onEscape);
    return () => document.removeEventListener("keydown", onEscape);
  }, [mobileMenuOpen]);

  useEffect(() => {
    if (!switcherOpen) return;
    const close = (event: MouseEvent) => {
      if (
        switcherRef.current &&
        !switcherRef.current.contains(event.target as Node)
      ) {
        setSwitcherOpen(false);
      }
    };
    const onEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setSwitcherOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", onEscape);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", onEscape);
    };
  }, [switcherOpen]);

  const currentNav = NAV_ITEMS.find((item) => item.id === view) ?? NAV_ITEMS[0];
  const needsLogin = error ? isAuthExpiredError(error) : false;
  const currentVersion = bootstrap.version
    ? `v${bootstrap.version.replace(/^v/, "")}`
    : "dev";

  const filteredProjects = bootstrap.projects.filter((item) =>
    item.display_name.toLowerCase().includes(projectFilter.trim().toLowerCase()),
  );

  async function handleLogout() {
    const response = await fetch("/api/v1/ui/session/logout", {
      method: "POST",
      credentials: "same-origin",
    });
    if (response.ok) window.location.assign("/hub/login");
  }

  function handleSidebarToggle() {
    if (readMobileNavMatches()) {
      setIsMobileNav(true);
      setMobileMenuOpen((open) => !open);
      return;
    }
    setIsMobileNav(false);
    setMobileMenuOpen(false);
    setSidebarCollapsed((collapsed) => !collapsed);
  }

  const navToggleLabel = isMobileNav
    ? mobileMenuOpen
      ? t("shell.closeNavMenu")
      : t("shell.openNavMenu")
    : sidebarCollapsed
      ? t("shell.expandSidebar")
      : t("shell.collapseSidebar");

  const docsUrl =
    locale === "en"
      ? "https://github.com/Tsou92/Cloud-Memory-Hub#readme"
      : "https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/README.zh-CN.md";

  return (
    <div
      className={`cmh-shell${!isMobileNav && sidebarCollapsed ? " is-sidebar-collapsed" : ""}`}
    >
      <a className="cmh-skip-link" href="#main-content">
        {t("shell.skipToContent")}
      </a>

      {isMobileNav && mobileMenuOpen ? (
        <button
          type="button"
          className="cmh-sidebar-backdrop"
          aria-label={t("shell.closeSidebarBackdrop")}
          onClick={() => setMobileMenuOpen(false)}
        />
      ) : null}

      <aside
        className={`cmh-sidebar${isMobileNav && mobileMenuOpen ? " is-open" : ""}`}
        aria-label={t("shell.sidebarAria")}
        hidden={!isMobileNav && sidebarCollapsed}
      >
        <div className="cmh-sidebar__brand">
          <button
            type="button"
            className="cmh-brand-btn"
            onClick={() => {
              onNavigate("overview");
              setMobileMenuOpen(false);
            }}
          >
            <img className="cmh-brand-glyph" src="/brand-icon.svg" alt="" />
            <span className="cmh-brand-text">
              <strong>Cloud Memory Hub</strong>
              <small>{t("shell.brandSubtitle")}</small>
            </span>
          </button>
          {isMobileNav ? (
            <button
              type="button"
              className="cmh-icon-btn cmh-sidebar__close"
              aria-label={t("shell.closeNav")}
              onClick={() => setMobileMenuOpen(false)}
            >
              <X size={18} />
            </button>
          ) : null}
        </div>

        {/* Prominent Project / Scope Switcher */}
        <div className="cmh-switcher" ref={switcherRef}>
          <div className="cmh-switcher__label">{t("shell.currentSpace")}</div>
          <button
            type="button"
            className="cmh-switcher__trigger"
            aria-haspopup="listbox"
            aria-expanded={switcherOpen}
            aria-label={t("shell.switchProject")}
            onClick={() => setSwitcherOpen((open) => !open)}
          >
            <span className="cmh-switcher__icon" aria-hidden="true">
              {project?.scope_id === "global" ? (
                <Globe2 size={16} />
              ) : (
                <FolderKanban size={16} />
              )}
            </span>
            <span className="cmh-switcher__current">
              {project ? project.display_name : t("shell.selectOrCreateProject")}
            </span>
            <ChevronDown size={15} className="cmh-switcher__chevron" />
          </button>

          {switcherOpen ? (
            <div
              className="cmh-switcher__popover"
              role="listbox"
              aria-label={t("shell.projectList")}
            >
              {bootstrap.projects.length > 4 ? (
                <div className="cmh-switcher__search">
                  <input
                    className="cmh-input cmh-input--sm"
                    placeholder={t("shell.filterProjects")}
                    value={projectFilter}
                    onChange={(event) => setProjectFilter(event.target.value)}
                  />
                </div>
              ) : null}

              <div className="cmh-switcher__list">
                <div className="cmh-switcher__group-title">
                  {t("shell.sharedProjects")}
                </div>
                {filteredProjects.length > 0 ? (
                  filteredProjects.map((row) => {
                    const selected = project?.scope_id === row.scope_id;
                    return (
                      <button
                        key={row.scope_id}
                        type="button"
                        role="option"
                        aria-selected={selected}
                        className={`cmh-switcher__option${selected ? " is-selected" : ""}`}
                        onClick={() => {
                          select(row.scope_id);
                          setSwitcherOpen(false);
                        }}
                      >
                        <FolderKanban size={15} />
                        <span>{row.display_name}</span>
                        {selected ? <Check size={14} /> : null}
                      </button>
                    );
                  })
                ) : (
                  <p className="cmh-switcher__empty">
                    {bootstrap.projects.length === 0
                      ? t("shell.noProjects")
                      : t("shell.noMatchingProjects")}
                  </p>
                )}

                {bootstrap.next_offset !== null ? (
                  <button
                    type="button"
                    className="cmh-switcher__more"
                    disabled={loading}
                    onClick={moreProjects}
                  >
                    {t("shell.loadMoreProjects")}
                  </button>
                ) : null}

                <div className="cmh-switcher__divider" />
                <div className="cmh-switcher__group-title">
                  {t("shell.specialScopes")}
                </div>
                <button
                  type="button"
                  role="option"
                  aria-selected={project?.scope_id === "global"}
                  className={`cmh-switcher__option${project?.scope_id === "global" ? " is-selected" : ""}`}
                  onClick={() => {
                    select("global");
                    setSwitcherOpen(false);
                  }}
                >
                  <Globe2 size={15} />
                  <span>{t("shell.globalPreference")}</span>
                  {project?.scope_id === "global" ? <Check size={14} /> : null}
                </button>
              </div>

              <div className="cmh-switcher__footer">
                <button
                  type="button"
                  className="cmh-switcher__create"
                  onClick={() => {
                    setSwitcherOpen(false);
                    setCreateOpen(true);
                  }}
                >
                  <Plus size={15} />
                  {t("shell.createProject")}
                </button>
              </div>
            </div>
          ) : null}
        </div>

        <nav className="cmh-nav" aria-label={t("shell.mainNavAria")}>
          {NAV_ITEMS.map(({ id, labelKey, Icon }) => {
            const active = view === id;
            return (
              <button
                key={id}
                type="button"
                className={`cmh-nav__item${active ? " is-active" : ""}`}
                aria-current={active ? "page" : undefined}
                onClick={() => {
                  onNavigate(id);
                  setMobileMenuOpen(false);
                }}
              >
                <Icon size={18} strokeWidth={1.85} />
                <span>{t(labelKey)}</span>
              </button>
            );
          })}
        </nav>

        {/* Single consolidated status pod (eliminates triple duplication) */}
        <div className="cmh-sidebar__footer">
          <div className="cmh-service-pod" aria-label={t("shell.servicePodAria")}>
            <div className="cmh-service-pod__row">
              <span className="cmh-service-pod__status">
                <i
                  className={`cmh-dot${error ? " is-offline" : loading ? " is-loading" : " is-online"}`}
                />
                {error
                  ? t("shell.statusOffline")
                  : loading
                    ? t("shell.statusLoading")
                    : t("shell.statusOnline")}
              </span>
              {newVersion ? (
                <button
                  type="button"
                  className="cmh-service-pod__update"
                  aria-label={t("shell.updateAria", {
                    current: currentVersion,
                    latest: newVersion,
                  })}
                  title={t("shell.updateTitle", {
                    current: currentVersion,
                    latest: newVersion,
                  })}
                  onClick={() => {
                    onNavigate("settings", "updates");
                    setMobileMenuOpen(false);
                  }}
                >
                  <span className="cmh-mono cmh-service-pod__ver">{currentVersion}</span>
                  <span className="cmh-service-pod__update-label">
                    {t("shell.updateBadge")}
                  </span>
                </button>
              ) : (
                <span className="cmh-mono cmh-service-pod__ver" title={currentVersion}>
                  {currentVersion}
                </span>
              )}
            </div>
          </div>

          <div className="cmh-sidebar__links">
            <a
              href={docsUrl}
              target="_blank"
              rel="noreferrer"
              className="cmh-sidebar__link"
            >
              {t("shell.docs")} <ArrowUpRight size={13} />
            </a>
            <button
              type="button"
              className="cmh-sidebar__link"
              onClick={() => void handleLogout()}
            >
              <LogOut size={13} /> {t("shell.logout")}
            </button>
          </div>
        </div>
      </aside>

      <div className="cmh-main-area">
        <header className="cmh-topbar">
          <div className="cmh-topbar__left">
            <button
              type="button"
              className="cmh-icon-btn cmh-topbar__menu"
              aria-label={navToggleLabel}
              aria-expanded={isMobileNav ? mobileMenuOpen : !sidebarCollapsed}
              title={navToggleLabel}
              onClick={handleSidebarToggle}
            >
              {isMobileNav ? (
                <Menu size={19} />
              ) : sidebarCollapsed ? (
                <PanelLeftOpen size={18} />
              ) : (
                <PanelLeftClose size={18} />
              )}
            </button>
            <div className="cmh-breadcrumbs">
              <span className="cmh-breadcrumbs__scope">
                {project ? project.display_name : t("shell.noProjectSelected")}
              </span>
              <span className="cmh-breadcrumbs__sep">/</span>
              <span className="cmh-breadcrumbs__view">{t(currentNav.labelKey)}</span>
            </div>
          </div>

          <div className="cmh-topbar__right">
            <LanguageSwitch />
            <button
              type="button"
              className="cmh-exp-pill"
              onClick={() => setNoticeOpen(true)}
              title={t("shell.expPillTitle")}
            >
              <Info size={13} />
              <span>{t("shell.expPill")}</span>
            </button>
            <Button
              variant="ghost"
              size="sm"
              disabled={loading}
              onClick={refresh}
              aria-label={t("shell.refreshAria")}
              title={t("shell.refreshAria")}
            >
              <RefreshCw size={15} className={loading ? "cmh-spin" : ""} />
              <span className="cmh-hide-sm">{t("shell.refresh")}</span>
            </Button>
          </div>
        </header>

        <main id="main-content" className="cmh-viewport">
          {error ? (
            <div role="alert" className="cmh-alert cmh-alert--danger cmh-mb-4">
              <ShieldAlert size={16} />
              <span>{error}</span>
              {needsLogin ? (
                <a className="cmh-btn cmh-btn--secondary cmh-btn--sm" href="/hub/login">
                  {t("shell.relogin")}
                </a>
              ) : null}
            </div>
          ) : null}

          {currentNav.projectScoped && !project ? (
            <WorkspaceOnboardingEmpty
              projects={bootstrap.projects}
              onSelect={select}
              onCreate={() => setCreateOpen(true)}
              onNavigate={onNavigate}
            />
          ) : (
            children({ openCreateProject: () => setCreateOpen(true) })
          )}
        </main>
      </div>

      <CreateProjectModal
        open={createOpen}
        instance={bootstrap.instance_id}
        currentProject={project}
        onClose={() => setCreateOpen(false)}
        onCreated={addProject}
        onRefreshProjects={refresh}
      />

      <Modal
        open={noticeOpen}
        title={t("shell.noticeModalTitle")}
        subtitle={t("shell.noticeModalSub")}
        onClose={() => setNoticeOpen(false)}
        footer={
          <div className="cmh-inline-actions">
            <a
              className="cmh-btn cmh-btn--secondary"
              href="https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/docs/data-and-privacy.md"
              target="_blank"
              rel="noreferrer"
            >
              {t("shell.noticeReadFull")} <ArrowUpRight size={14} />
            </a>
            <Button variant="primary" onClick={() => setNoticeOpen(false)}>
              {t("shell.noticeAck")}
            </Button>
          </div>
        }
      >
        <div className="cmh-stack cmh-prose-sm">
          <p>
            <strong>{t("shell.noticeLeadStrong")}</strong>{" "}
            {t("shell.noticeLeadBody")}
          </p>
          <ul className="cmh-bullet-list">
            <li>
              <strong>{t("shell.noticeStoreTitle")}</strong>
              {t("shell.noticeStoreBody")}
            </li>
            <li>
              <strong>{t("shell.noticeModelTitle")}</strong>
              {t("shell.noticeModelBody")}
            </li>
            <li>
              <strong>{t("shell.noticeCacheTitle")}</strong>
              {t("shell.noticeCacheBody")}
            </li>
          </ul>
        </div>
      </Modal>
    </div>
  );
}

function WorkspaceOnboardingEmpty({
  projects,
  onSelect,
  onCreate,
  onNavigate,
}: {
  projects: { scope_id: string; display_name: string }[];
  onSelect(scope: string): void;
  onCreate(): void;
  onNavigate(view: ConsoleView, tab?: SettingsTab): void;
}) {
  const { t } = useI18n();
  return (
    <section className="cmh-onboarding-hero" aria-label={t("shell.heroAria")}>
      <div className="cmh-onboarding-hero__head">
        <Badge tone="indigo">{t("shell.heroBadge")}</Badge>
        <h1>
          {projects.length > 0
            ? t("shell.heroSelectTitle")
            : t("shell.heroEmptyTitle")}
        </h1>
        <p>{t("shell.heroDesc")}</p>
      </div>

      {projects.length > 0 ? (
        <div className="cmh-project-picker-grid">
          {projects.map((item) => (
            <button
              key={item.scope_id}
              type="button"
              className="cmh-project-card"
              onClick={() => onSelect(item.scope_id)}
            >
              <FolderKanban size={20} />
              <div>
                <strong>{item.display_name}</strong>
                <span>{t("shell.heroEnterProject")}</span>
              </div>
            </button>
          ))}
          <button
            type="button"
            className="cmh-project-card cmh-project-card--new"
            onClick={onCreate}
          >
            <Plus size={20} />
            <div>
              <strong>{t("shell.heroNewProject")}</strong>
              <span>{t("shell.heroNewProjectSub")}</span>
            </div>
          </button>
        </div>
      ) : (
        <div className="cmh-steps-grid">
          <div className="cmh-step-card">
            <h3>{t("shell.heroStep1Title")}</h3>
            <p>{t("shell.heroStep1Desc")}</p>
            <Button variant="primary" onClick={() => onNavigate("devices")}>
              {t("shell.heroStep1Btn")}
            </Button>
          </div>
          <div className="cmh-step-card">
            <h3>{t("shell.heroStep2Title")}</h3>
            <p>{t("shell.heroStep2Desc")}</p>
            <Button variant="secondary" onClick={onCreate}>
              <Plus size={15} /> {t("shell.heroStep2Btn")}
            </Button>
          </div>
          <div className="cmh-step-card">
            <h3>{t("shell.heroStep3Title")}</h3>
            <p>{t("shell.heroStep3Desc")}</p>
            <Button
              variant="secondary"
              onClick={() => onNavigate("settings", "model")}
            >
              {t("shell.heroStep3Btn")}
            </Button>
          </div>
        </div>
      )}
    </section>
  );
}
