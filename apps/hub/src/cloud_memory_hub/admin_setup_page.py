"""Trusted static assets for the first-use administrator form."""

from __future__ import annotations

import base64
import hashlib
import html
import json

from cloud_memory_hub.web_i18n import DEFAULT_LOCALE, translate


def render_setup_form(locale: str = DEFAULT_LOCALE) -> str:
    t = lambda key: translate(locale, key)  # noqa: E731
    esc = html.escape
    return (
        f"<h1>{esc(t('setup.heading'))}</h1>\n"
        f"<p>{t('setup.intro_html')}</p>\n"
        '<p id="setup-message" role="alert" hidden></p>\n'
        '<form id="setup-form" method="post" action="/hub/setup">\n'
        f'<label for="initial-password">{esc(t("setup.initial_label"))}</label>\n'
        f'<input id="initial-password" type="password" autocomplete="current-password"\n'
        f'placeholder="{esc(t("setup.initial_placeholder"))}" required>\n'
        f'<label for="new-password">{esc(t("setup.new_label"))}</label>\n'
        f'<input id="new-password" type="password" autocomplete="new-password"\n'
        f'placeholder="{esc(t("setup.new_placeholder"))}" required>\n'
        f'<label for="confirm-password">{esc(t("setup.confirm_label"))}</label>\n'
        f'<input id="confirm-password" type="password" autocomplete="new-password"\n'
        f'placeholder="{esc(t("setup.confirm_placeholder"))}" required>\n'
        f'<button id="generate-password" class="secondary" type="button" hidden>'
        f"{esc(t('setup.generate_btn'))}</button>\n"
        f'<button id="finish-setup" type="submit" disabled>'
        f"{esc(t('setup.submit_btn'))}</button>\n"
        "</form>\n"
        f'<hr><small><a href="/hub/login">{esc(t("setup.back_to_login"))}</a></small>\n'
        f"<noscript><p>{esc(t('setup.noscript'))}</p></noscript>"
    )


def render_setup_script(locale: str = DEFAULT_LOCALE) -> tuple[str, str]:
    messages = {
        "missing_proof": translate(locale, "setup.js.missing_proof"),
        "generated_notice": translate(locale, "setup.js.generated_notice"),
        "mismatch": translate(locale, "setup.js.mismatch"),
        "fallback": translate(locale, "setup.js.err.fallback"),
        "network": translate(locale, "setup.js.err.network"),
        "errors": {
            "invalid_initial_credential": translate(
                locale, "setup.js.err.invalid_initial_credential"
            ),
            "initial_setup_not_pending": translate(
                locale, "setup.js.err.initial_setup_not_pending"
            ),
            "invalid_new_credential": translate(locale, "setup.js.err.invalid_new_credential"),
            "login_rate_limited": translate(locale, "setup.js.err.login_rate_limited"),
        },
    }
    serialized = json.dumps(messages, ensure_ascii=False).replace("<", "\\u003c")
    script = (
        """(() => {
  const MSG = __MESSAGES__;
  const params = new URLSearchParams(location.hash.slice(1));
  const proofs = params.getAll('proof');
  const proof = proofs.length === 1 ? proofs[0] : '';
  const validProof = /^[0-9a-f]{64}$/.test(proof);
  if (location.hash || location.search) history.replaceState(null, '', location.pathname);
  if (validProof) {
    document.querySelectorAll('[data-lang-link]').forEach((el) => {
      el.addEventListener('click', (event) => {
        event.preventDefault();
        location.assign(el.getAttribute('href') + '#proof=' + proof);
      });
    });
  }
  const form = document.getElementById('setup-form');
  const message = document.getElementById('setup-message');
  const initial = document.getElementById('initial-password');
  const next = document.getElementById('new-password');
  const confirmation = document.getElementById('confirm-password');
  const submit = document.getElementById('finish-setup');
  const generate = document.getElementById('generate-password');
  const show = (text) => {
    message.textContent = text;
    message.hidden = !text;
  };
  if (!validProof) {
    form.hidden = true;
    show(MSG.missing_proof);
    return;
  }
  submit.disabled = false;
  if (window.crypto && window.crypto.getRandomValues) {
    generate.hidden = false;
    generate.addEventListener('click', () => {
      const bytes = crypto.getRandomValues(new Uint8Array(24));
      const generated = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
      next.type = confirmation.type = 'text';
      next.value = confirmation.value = generated;
      next.select();
      show(MSG.generated_notice);
    });
  }
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    if (next.value !== confirmation.value) {
      show(MSG.mismatch);
      confirmation.focus();
      return;
    }
    submit.disabled = true;
    show('');
    try {
      const response = await fetch('/hub/setup', {
        method: 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        redirect: 'error',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          password: initial.value, proof, new_credential: next.value,
          confirm_credential: confirmation.value,
        }),
      });
      if (response.ok) {
        form.reset();
        location.replace('/');
        return;
      }
      const {detail} = await response.json();
      const errors = MSG.errors;
      show(Object.hasOwn(errors, detail) ? errors[detail] : MSG.fallback);
    } catch (_) {
      show(MSG.network);
    } finally {
      submit.disabled = false;
    }
  });
})();"""
    ).replace("__MESSAGES__", serialized)
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode("ascii")
    return script, digest


SETUP_FORM = render_setup_form(DEFAULT_LOCALE)
SETUP_SCRIPT, SETUP_SCRIPT_HASH = render_setup_script(DEFAULT_LOCALE)
