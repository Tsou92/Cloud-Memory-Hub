import { ArrowUpRight, Eye, EyeOff, KeyRound, ShieldCheck, Wand2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import {
  CredentialChangeError,
  changeAdminCredential,
  credentialChangeMessage,
  generateAdminCredential,
} from "../../api/hub-admin-credential";
import { Button } from "../../components/ui";
import { useHub } from "../../context/HubContext";
import { useI18n } from "../../i18n/I18nContext";

export function SecuritySettingsTab({
  onCredentialChanged = () => window.location.assign("/hub/login"),
}: {
  onCredentialChanged?(): void;
}) {
  const { bootstrap } = useHub();
  const { t } = useI18n();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [visible, setVisible] = useState(false);
  const [disableBearer, setDisableBearer] = useState(false);
  const [saved, setSaved] = useState(false);
  const [pending, setPending] = useState(false);
  const [unknown, setUnknown] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  function updateNext(val: string) {
    setNext(val);
    setSaved(false);
    setMessage("");
  }

  function handleGenerate() {
    try {
      const generated = generateAdminCredential();
      updateNext(generated);
      setConfirmation(generated);
      setVisible(true);
      setError("");
      setMessage(t("security.genOk"));
    } catch {
      setError(t("security.genErr"));
    }
  }

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(next);
      setMessage(t("security.copyOk"));
    } catch {
      setVisible(true);
      setMessage(t("security.copyFallback"));
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (pending || unknown) return;
    setError("");
    setMessage("");
    if (!current) {
      setError(t("security.errCur"));
      return;
    }
    if (!next) {
      setError(t("security.errNext"));
      return;
    }
    if (next !== confirmation) {
      setError(t("security.errMismatch"));
      return;
    }
    if (!saved) {
      setError(t("security.errConfirm"));
      return;
    }
    setPending(true);
    try {
      await changeAdminCredential(current, next, disableBearer);
      setCurrent("");
      setNext("");
      setConfirmation("");
      setVisible(false);
      setSaved(false);
      setDisableBearer(false);
      onCredentialChanged();
    } catch (caught) {
      setError(credentialChangeMessage(caught));
      if (caught instanceof CredentialChangeError && caught.outcomeUnknown) {
        setUnknown(true);
      }
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="cmh-two-col">
      {/* Admin Password Rotation */}
      <section className="cmh-panel cmh-stack" aria-label={t("security.cardAria")}>
        <div className="cmh-panel__header">
          <div>
            <h2>{t("security.title")}</h2>
            <p>{t("security.subtitle")}</p>
          </div>
          <KeyRound size={18} className="cmh-muted" />
        </div>

        <form
          className="cmh-stack"
          noValidate
          onSubmit={(e) => void handleSubmit(e)}
        >
          <div className="cmh-field">
            <label htmlFor="cmh-cur-pwd">{t("security.currentLabel")}</label>
            <input
              id="cmh-cur-pwd"
              type="password"
              autoComplete="current-password"
              className="cmh-input"
              value={current}
              disabled={pending || unknown}
              onChange={(e) => setCurrent(e.target.value)}
            />
          </div>

          <div className="cmh-field">
            <div className="cmh-field__row">
              <label htmlFor="cmh-new-pwd">{t("security.newLabel")}</label>
              <div className="cmh-inline-actions">
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={pending || unknown}
                  onClick={handleGenerate}
                >
                  <Wand2 size={13} /> {t("security.generateBtn")}
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={!next || pending}
                  onClick={() => setVisible((v) => !v)}
                >
                  {visible ? <EyeOff size={13} /> : <Eye size={13} />}
                  {visible ? t("security.hide") : t("security.show")}
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={!next || pending}
                  onClick={() => void handleCopy()}
                >
                  {t("security.copyBtn")}
                </Button>
              </div>
            </div>
            <input
              id="cmh-new-pwd"
              type={visible ? "text" : "password"}
              autoComplete="new-password"
              className="cmh-input cmh-mono"
              value={next}
              disabled={pending || unknown}
              onChange={(e) => updateNext(e.target.value)}
            />
          </div>

          <div className="cmh-field">
            <label htmlFor="cmh-confirm-pwd">{t("security.confirmLabel")}</label>
            <input
              id="cmh-confirm-pwd"
              type={visible ? "text" : "password"}
              autoComplete="new-password"
              className="cmh-input cmh-mono"
              value={confirmation}
              disabled={pending || unknown}
              onChange={(e) => setConfirmation(e.target.value)}
            />
          </div>

          <label className="cmh-checkbox">
            <input
              type="checkbox"
              checked={disableBearer}
              disabled={pending || unknown}
              aria-describedby="cmh-bearer-help"
              onChange={(e) => setDisableBearer(e.target.checked)}
            />
            <span>{t("security.disableBearer")}</span>
          </label>
          <p id="cmh-bearer-help" className="cmh-prose-sm cmh-muted">
            {t("security.bearerHelp")}
          </p>

          <label className="cmh-checkbox">
            <input
              type="checkbox"
              checked={saved}
              disabled={pending || unknown}
              onChange={(e) => setSaved(e.target.checked)}
            />
            <span>{t("security.savedCheck")}</span>
          </label>

          {message ? (
            <p role="status" className="cmh-alert cmh-alert--emerald">
              {message}
            </p>
          ) : null}
          {error ? (
            <p role="alert" className="cmh-alert cmh-alert--danger">
              {error}
            </p>
          ) : null}

          <div className="cmh-inline-actions">
            <Button
              type="submit"
              variant="primary"
              loading={pending}
              disabled={unknown}
            >
              {t("security.submitBtn")}
            </Button>
            {unknown ? (
              <a className="cmh-btn cmh-btn--secondary" href="/hub/login">
                {t("security.goVerifyLogin")}
              </a>
            ) : null}
          </div>
        </form>
      </section>

      {/* Privacy & Instance Information */}
      <div className="cmh-stack">
        <section className="cmh-panel cmh-stack" aria-label={t("security.privacyAria")}>
          <div className="cmh-panel__header">
            <div>
              <h2>{t("security.privacyTitle")}</h2>
              <p>{t("security.privacySub")}</p>
            </div>
            <ShieldCheck size={18} className="cmh-muted" />
          </div>

          <ul className="cmh-bullet-list cmh-prose-sm">
            <li>
              <strong>{t("security.filterTitle")}</strong>
              {t("security.filterBody")}
            </li>
            <li>
              <strong>{t("security.resetTitle")}</strong>
              {t("security.resetBodyBefore")}{" "}
              <code className="cmh-mono">reset-admin-password --writers-stopped</code>{" "}
              {t("security.resetBodyAfter")}
            </li>
          </ul>

          <div className="cmh-inline-actions">
            <a
              className="cmh-link-inline"
              href="https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/docs/data-and-privacy.md"
              target="_blank"
              rel="noreferrer"
            >
              {t("security.privacyLink")} <ArrowUpRight size={14} />
            </a>
            <a
              className="cmh-link-inline"
              href="https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/docs/development-runtime.md"
              target="_blank"
              rel="noreferrer"
            >
              {t("security.opsLink")} <ArrowUpRight size={14} />
            </a>
          </div>
        </section>

        <section className="cmh-panel cmh-stack" aria-label={t("security.versionAria")}>
          <h2>{t("security.versionTitle")}</h2>
          <div className="cmh-meta-grid">
            <div>
              <span>{t("security.productVer")}</span>
              <strong className="cmh-mono">
                {bootstrap.version ?? "development"}
              </strong>
            </div>
            <div>
              <span>{t("security.buildRev")}</span>
              <strong className="cmh-mono">
                {bootstrap.build_revision
                  ? bootstrap.build_revision.slice(0, 12)
                  : t("security.unbound")}
              </strong>
            </div>
            <div>
              <span>{t("security.instanceUuid")}</span>
              <strong className="cmh-mono">{bootstrap.instance_id}</strong>
            </div>
            <div>
              <span>{t("security.license")}</span>
              <strong>{t("security.licenseVal")}</strong>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
