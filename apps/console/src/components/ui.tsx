import { Check, ChevronDown, Copy, Loader2, X } from "lucide-react";
import {
  type ButtonHTMLAttributes,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { getActiveLocale, t } from "../i18n";

export type Tone =
  | "indigo"
  | "emerald"
  | "amber"
  | "danger"
  | "blue"
  | "neutral";

export const MEMORY_LAYER_META: Record<
  string,
  { label: string; tone: Tone }
> = {
  l0_basic_info: { label: "基本信息", tone: "blue" },
  l1_raw: { label: "原始对话", tone: "neutral" },
  l2_fact: { label: "事实记忆", tone: "indigo" },
  l3_summary: { label: "会话摘要", tone: "blue" },
  l4_identity: { label: "个人画像", tone: "emerald" },
  l5_knowledge: { label: "关联知识", tone: "indigo" },
  l6_schema: { label: "经验模式", tone: "amber" },
  l7_intention: { label: "计划与意图", tone: "emerald" },
};

export function layerMeta(layer: string | null | undefined): {
  label: string;
  tone: Tone;
} {
  if (!layer) return { label: t("ui.layer.default"), tone: "indigo" };
  const entry = MEMORY_LAYER_META[layer];
  if (!entry) return { label: layer, tone: "neutral" };
  return { label: t(`ui.layer.${layer}`), tone: entry.tone };
}

export function formatTimestamp(
  secondsOrIso: number | string | null | undefined,
): string {
  if (secondsOrIso === null || secondsOrIso === undefined || secondsOrIso === "")
    return t("ui.time.unknown");
  const date =
    typeof secondsOrIso === "number"
      ? new Date(secondsOrIso * 1000)
      : new Date(secondsOrIso);
  if (!Number.isFinite(date.getTime())) return t("ui.time.unknown");
  return date.toLocaleString(getActiveLocale() === "en" ? "en-US" : "zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatFullTimestamp(
  secondsOrIso: number | string | null | undefined,
): string {
  if (secondsOrIso === null || secondsOrIso === undefined || secondsOrIso === "")
    return t("ui.time.none");
  const date =
    typeof secondsOrIso === "number"
      ? new Date(secondsOrIso * 1000)
      : new Date(secondsOrIso);
  if (!Number.isFinite(date.getTime())) return t("ui.time.none");
  return date.toLocaleString(getActiveLocale() === "en" ? "en-US" : "zh-CN");
}

export function Button({
  variant = "secondary",
  size = "md",
  loading = false,
  disabled,
  className = "",
  children,
  type = "button",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md";
  loading?: boolean;
}) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`cmh-btn cmh-btn--${variant} cmh-btn--${size}${className ? ` ${className}` : ""}`}
      {...rest}
    >
      {loading ? <Loader2 size={15} className="cmh-spin" aria-hidden="true" /> : null}
      {children}
    </button>
  );
}

export function Badge({
  tone = "neutral",
  dot = false,
  children,
  className = "",
}: {
  tone?: Tone;
  dot?: boolean;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={`cmh-badge cmh-badge--${tone}${className ? ` ${className}` : ""}`}
    >
      {dot ? <i className="cmh-badge__dot" aria-hidden="true" /> : null}
      {children}
    </span>
  );
}

export function Switch({
  checked,
  onChange,
  disabled = false,
  label,
}: {
  checked: boolean;
  onChange(next: boolean): void;
  disabled?: boolean;
  label: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      className={`cmh-switch${checked ? " is-checked" : ""}`}
      onClick={() => onChange(!checked)}
    >
      <span className="cmh-switch__thumb" />
    </button>
  );
}

export interface SelectOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export function Select({
  id,
  value,
  options,
  onChange,
  disabled = false,
  placeholder,
  emptyMessage,
  ariaLabel,
  listboxLabel,
  className = "",
}: {
  id?: string;
  value: string;
  options: SelectOption[];
  onChange(value: string): void;
  disabled?: boolean;
  placeholder?: string;
  emptyMessage?: string;
  ariaLabel?: string;
  listboxLabel?: string;
  className?: string;
}) {
  const resolvedPlaceholder = placeholder ?? t("ui.select.placeholder");
  const resolvedEmptyMessage = emptyMessage ?? t("ui.select.empty");
  const generatedId = useId();
  const listboxId = `${generatedId}-listbox`;
  const optionId = (index: number) => `${generatedId}-opt-${index}`;
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [popoverStyle, setPopoverStyle] = useState<CSSProperties | null>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const selectedIndex = options.findIndex((item) => item.value === value);
  const selectedOption = selectedIndex >= 0 ? options[selectedIndex] : null;

  useEffect(() => {
    if (disabled && open) setOpen(false);
  }, [disabled, open]);

  useEffect(() => {
    if (open && activeIndex >= options.length) {
      setActiveIndex(options.length > 0 ? options.length - 1 : -1);
    }
  }, [open, activeIndex, options.length]);

  const findEnabledIndex = useCallback(
    (start: number, step: 1 | -1): number => {
      if (options.length === 0) return -1;
      let idx = start;
      for (let i = 0; i < options.length; i += 1) {
        if (idx < 0) idx = options.length - 1;
        else if (idx >= options.length) idx = 0;
        if (!options[idx]?.disabled) return idx;
        idx += step;
      }
      return -1;
    },
    [options],
  );

  const openMenu = useCallback(
    (preferLast = false) => {
      if (disabled) return;
      let initial = -1;
      if (selectedIndex >= 0 && !options[selectedIndex]?.disabled) {
        initial = selectedIndex;
      } else if (options.length > 0) {
        initial = preferLast
          ? findEnabledIndex(options.length - 1, -1)
          : findEnabledIndex(0, 1);
      }
      setActiveIndex(initial);
      setOpen(true);
    },
    [disabled, findEnabledIndex, options, selectedIndex],
  );

  const updatePosition = useCallback(() => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) {
      setPopoverStyle({});
      return;
    }
    const viewportHeight = window.innerHeight;
    const viewportWidth = window.innerWidth;
    const margin = 8;
    const gap = 6;
    const estimatedHeight = Math.min(268, Math.max(options.length, 1) * 38 + 16);
    const spaceBelow = viewportHeight - rect.bottom - margin;
    const spaceAbove = rect.top - margin;
    const openUpward = spaceBelow < estimatedHeight && spaceAbove > spaceBelow;
    const width = Math.min(rect.width, viewportWidth - margin * 2);
    const left = Math.max(
      margin,
      Math.min(rect.left, viewportWidth - width - margin),
    );
    if (openUpward) {
      const maxHeight = Math.min(260, Math.max(120, spaceAbove - gap));
      setPopoverStyle({
        position: "fixed",
        left,
        width,
        bottom: viewportHeight - rect.top + gap,
        maxHeight,
      });
    } else {
      const maxHeight = Math.min(260, Math.max(120, spaceBelow - gap));
      setPopoverStyle({
        position: "fixed",
        left,
        width,
        top: rect.bottom + gap,
        maxHeight,
      });
    }
  }, [options.length]);

  useLayoutEffect(() => {
    if (!open) {
      setPopoverStyle(null);
      return;
    }
    updatePosition();
    const handleScroll = (event: Event) => {
      if (popoverRef.current?.contains(event.target as Node)) return;
      const trigger = triggerRef.current;
      if (trigger) {
        const rect = trigger.getBoundingClientRect();
        if (
          (rect.width > 0 || rect.height > 0) &&
          (rect.bottom <= 0 || rect.top >= window.innerHeight)
        ) {
          setOpen(false);
          return;
        }
      }
      updatePosition();
    };
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", handleScroll, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", handleScroll, true);
    };
  }, [open, updatePosition]);

  useEffect(() => {
    if (!open || activeIndex < 0) return;
    const list = listRef.current;
    if (!list) return;
    const el = list.querySelector<HTMLElement>(
      `[data-option-index="${activeIndex}"]`,
    );
    if (el && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ block: "nearest" });
    }
  }, [open, activeIndex]);

  useEffect(() => {
    if (!open) return;
    const onMouseDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (
        triggerRef.current?.contains(target) ||
        popoverRef.current?.contains(target)
      ) {
        return;
      }
      setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        event.stopImmediatePropagation();
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener("mousedown", onMouseDown);
    document.addEventListener("keydown", onKeyDown, true);
    return () => {
      document.removeEventListener("mousedown", onMouseDown);
      document.removeEventListener("keydown", onKeyDown, true);
    };
  }, [open]);

  const commitSelection = useCallback(
    (option: SelectOption) => {
      if (option.disabled) return;
      setOpen(false);
      if (option.value !== value) {
        onChange(option.value);
      }
      triggerRef.current?.focus();
    },
    [onChange, value],
  );

  const handleKeyDown = (event: ReactKeyboardEvent<HTMLElement>) => {
    if (disabled) return;
    if (!open) {
      if (
        event.key === "ArrowDown" ||
        event.key === "Enter" ||
        event.key === " "
      ) {
        event.preventDefault();
        openMenu(false);
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        openMenu(true);
      }
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((current) =>
        findEnabledIndex(current < 0 ? 0 : current + 1, 1),
      );
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((current) =>
        findEnabledIndex(
          current < 0 ? options.length - 1 : current - 1,
          -1,
        ),
      );
    } else if (event.key === "Home") {
      event.preventDefault();
      setActiveIndex(findEnabledIndex(0, 1));
    } else if (event.key === "End") {
      event.preventDefault();
      setActiveIndex(findEnabledIndex(options.length - 1, -1));
    } else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      const opt = options[activeIndex];
      if (opt && !opt.disabled) commitSelection(opt);
    } else if (event.key === "Tab") {
      setOpen(false);
    }
  };

  const popover =
    open && typeof document !== "undefined"
      ? createPortal(
          <div
            ref={popoverRef}
            className="cmh-select__popover"
            style={popoverStyle ?? undefined}
            onKeyDown={handleKeyDown}
          >
            <div
              ref={listRef}
              id={listboxId}
              role="listbox"
              aria-label={listboxLabel ?? ariaLabel}
              className="cmh-select__list"
            >
              {options.length > 0 ? (
                options.map((option, index) => {
                  const selected = option.value === value;
                  const active = index === activeIndex;
                  return (
                    <button
                      key={`${option.value}-${index}`}
                      id={optionId(index)}
                      type="button"
                      role="option"
                      aria-selected={selected}
                      disabled={option.disabled}
                      data-option-index={index}
                      className={`cmh-select__option${selected ? " is-selected" : ""}${active ? " is-active" : ""}`}
                      onMouseEnter={() => {
                        if (!option.disabled) setActiveIndex(index);
                      }}
                      onClick={() => commitSelection(option)}
                    >
                      <span title={option.label}>{option.label}</span>
                      {selected ? (
                        <Check
                          size={14}
                          className="cmh-select__check"
                          aria-hidden="true"
                        />
                      ) : null}
                    </button>
                  );
                })
              ) : (
                <p className="cmh-select__empty">{resolvedEmptyMessage}</p>
              )}
            </div>
          </div>,
          document.body,
        )
      : null;

  return (
    <div className={`cmh-select-field${className ? ` ${className}` : ""}`}>
      <button
        ref={triggerRef}
        id={id}
        type="button"
        role="combobox"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listboxId : undefined}
        aria-activedescendant={
          open && activeIndex >= 0 ? optionId(activeIndex) : undefined
        }
        aria-label={ariaLabel}
        disabled={disabled}
        data-value={value}
        className={`cmh-select__trigger${open ? " is-open" : ""}`}
        onClick={() => {
          if (open) setOpen(false);
          else openMenu(false);
        }}
        onKeyDown={handleKeyDown}
      >
        <span
          className={`cmh-select__value${selectedOption ? "" : " is-placeholder"}`}
          title={selectedOption ? selectedOption.label : resolvedPlaceholder}
        >
          {selectedOption ? selectedOption.label : resolvedPlaceholder}
        </span>
        <ChevronDown
          size={15}
          className="cmh-select__chevron"
          aria-hidden="true"
        />
      </button>
      {popover}
    </div>
  );
}

export function Modal({
  open,
  title,
  subtitle,
  onClose,
  busy = false,
  width = "md",
  footer,
  children,
}: {
  open: boolean;
  title: string;
  subtitle?: string;
  onClose(): void;
  busy?: boolean;
  width?: "sm" | "md" | "lg";
  footer?: ReactNode;
  children: ReactNode;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) {
        event.stopPropagation();
        onClose();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      if (previous?.isConnected) previous.focus();
    };
  }, [open, busy, onClose]);

  if (!open) return null;
  return (
    <div
      className="cmh-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !busy) onClose();
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={`cmh-modal cmh-modal--${width}`}
      >
        <header className="cmh-modal__header">
          <div>
            <h2>{title}</h2>
            {subtitle ? <p>{subtitle}</p> : null}
          </div>
          <button
            type="button"
            className="cmh-icon-btn"
            aria-label={t("ui.modal.close")}
            disabled={busy}
            onClick={onClose}
          >
            <X size={18} />
          </button>
        </header>
        <div className="cmh-modal__body">{children}</div>
        {footer ? <footer className="cmh-modal__footer">{footer}</footer> : null}
      </div>
    </div>
  );
}

export function Drawer({
  open,
  title,
  subtitle,
  onClose,
  actions,
  children,
}: {
  open: boolean;
  title: string;
  subtitle?: string;
  onClose(): void;
  actions?: ReactNode;
  children: ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onClose();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      if (previous?.isConnected) previous.focus();
    };
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="cmh-drawer-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="cmh-drawer"
      >
        <header className="cmh-drawer__header">
          <div className="cmh-drawer__titles">
            <h2>{title}</h2>
            {subtitle ? <p>{subtitle}</p> : null}
          </div>
          <div className="cmh-drawer__header-actions">
            {actions}
            <button
              type="button"
              className="cmh-icon-btn"
              aria-label={t("ui.drawer.close")}
              onClick={onClose}
            >
              <X size={18} />
            </button>
          </div>
        </header>
        <div className="cmh-drawer__body">{children}</div>
      </aside>
    </div>
  );
}

export function CopyBlock({
  label,
  code,
  copyLabel,
  onCopied,
}: {
  label?: string;
  code: string;
  copyLabel?: string;
  onCopied?(ok: boolean): void;
}) {
  const resolvedCopyLabel = copyLabel ?? t("ui.copy.label");
  const [copied, setCopied] = useState(false);
  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      onCopied?.(true);
      window.setTimeout(() => setCopied(false), 2200);
    } catch {
      setCopied(false);
      onCopied?.(false);
    }
  }
  return (
    <div className="cmh-codeblock">
      <div className="cmh-codeblock__bar">
        <span>{label ?? t("ui.copy.defaultTitle")}</span>
        <button
          type="button"
          className="cmh-btn cmh-btn--ghost cmh-btn--sm"
          onClick={() => void handleCopy()}
        >
          {copied ? <Check size={14} /> : <Copy size={14} />}
          {copied ? t("ui.copy.copied") : resolvedCopyLabel}
        </button>
      </div>
      <pre>
        <code>{code}</code>
      </pre>
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  actions,
  children,
}: {
  icon?: ReactNode;
  title: string;
  description: string;
  actions?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="cmh-empty" role="note">
      {icon ? <div className="cmh-empty__icon">{icon}</div> : null}
      <h3>{title}</h3>
      <p>{description}</p>
      {children}
      {actions ? <div className="cmh-empty__actions">{actions}</div> : null}
    </div>
  );
}
