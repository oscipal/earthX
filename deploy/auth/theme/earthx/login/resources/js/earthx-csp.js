// The scripts of the login pages that carry a value of the session, the request or the domain (M6-34,
// docs/plans/m6/m6-34-csp-auth.md §2.2). Keycloak writes them inline; under the enforced CSP of /auth/ no hash can
// match them, so the copies of the templates in this theme hold the values as data- attributes and this file runs
// what the inline scripts ran, with Keycloak's own modules. Loaded as a module by template.ftl on every page; the
// modules for WebAuthn, which need rfc4648 from the import map, only on the pages that use them.
import { checkAuthSession, startSessionPolling } from './authChecker.js';
import { validatePassword } from './password-policy.js';

const body = document.body;

// template.ftl: the polling for a login in another tab and the check of the auth session.
startSessionPolling(body.dataset.earthxSsoUrl);
if (body.dataset.earthxAuthSession !== undefined) {
  checkAuthSession(body.dataset.earthxAuthSession);
}

// template.ftl: Keycloak's script for the history after a form was sent, caught in a comment of the head (M6-34 §1.5):
// the address of the step goes into the history, as the script would have done, so a reload asks for that step and
// does not send the form again.
for (const node of document.head.childNodes) {
  const match = node.nodeType === Node.COMMENT_NODE
    && node.data.match(/history\.replaceState\(\{\}, "some title", "([^"]+)"\);/);
  if (match) {
    const address = new URL(match[1], location.href);
    if (address.origin === location.origin) {
      history.replaceState({}, '', address);
    }
  }
}

// template.ftl: the restart button, the language select and the links that submit a form.
for (const button of document.querySelectorAll('[data-earthx-href]')) {
  button.addEventListener('click', () => {
    location.href = button.dataset.earthxHref;
  });
}
for (const select of document.querySelectorAll('select[data-earthx-navigate]')) {
  select.addEventListener('change', () => {
    if (select.value) {
      window.location.href = select.value;
    }
  });
}
for (const link of document.querySelectorAll('a[data-earthx-submit]')) {
  link.addEventListener('click', (event) => {
    event.preventDefault();
    document.forms[link.dataset.earthxSubmit].requestSubmit();
  });
}

// password-validation.ftl: the rules of the password policy, checked when the field changes.
const policy = document.getElementById('earthx-password-policy');
const field = policy && document.getElementById(policy.dataset.field);
if (field) {
  const data = policy.dataset;
  const activePolicies = ['length', 'maxLength', 'lowerCase', 'upperCase', 'digits', 'specialChars']
    .map((name) => ({ name, policy: { value: Number(data[name]), error: data[`${name}Error`] } }))
    .filter((entry) => entry.policy.value !== -1);

  field.addEventListener('change', (event) => {
    const errorContainer = document.getElementById(`input-error-container-${policy.dataset.field}`);
    const template = document.querySelector('#errorTemplate').content.cloneNode(true);
    const errors = validatePassword(event.target.value, activePolicies);

    if (errors.length === 0) {
      errorContainer.replaceChildren();
      return;
    }

    const errorList = template.querySelector('ul');
    for (const error of errors) {
      const row = document.querySelector('#errorItemTemplate').content.cloneNode(true);
      const item = row.querySelector('li');
      item.textContent = error;
      errorList.appendChild(item);
    }
    errorContainer.replaceChildren(template);
  });
}

function webauthnInput(data) {
  return {
    isUserIdentified: data.isUserIdentified === 'true',
    challenge: data.challenge,
    userVerification: data.userVerification,
    rpId: data.rpId,
    createTimeout: Number(data.createTimeout),
  };
}

// passkeys.ftl: passkeys on the login page, by autofill and by the button.
const passkeys = document.querySelector('form[data-earthx-passkeys]');
if (passkeys) {
  const { initAuthenticate } = await import('./passkeysConditionalAuth.js');
  const { authenticateByWebAuthn } = await import('./webauthnAuthenticate.js');
  const data = passkeys.dataset;
  const args = {
    ...webauthnInput(data),
    mediation: data.mediation,
    authenticatorAttachment: data.authenticatorAttachment,
  };
  initAuthenticate({ errmsg: data.passkeyErrmsg, ...args });
  const button = document.getElementById('authenticateWebAuthnButton');
  if (button) {
    button.addEventListener('click', (event) => {
      event.preventDefault();
      authenticateByWebAuthn({ errmsg: data.webauthnErrmsg, ...args });
    }, { once: true });
  }
}

// webauthn-authenticate.ftl: the security key or passkey as a second factor.
const authenticate = document.querySelector('form[data-earthx-webauthn-authenticate]');
if (authenticate) {
  const { authenticateByWebAuthn } = await import('./webauthnAuthenticate.js');
  const data = authenticate.dataset;
  document.getElementById('authenticateWebAuthnButton').addEventListener('click', () => {
    authenticateByWebAuthn({ ...webauthnInput(data), errmsg: data.errmsg });
  }, { once: true });
}

// webauthn-register.ftl: a new passkey or security key.
const register = document.querySelector('form[data-earthx-webauthn-register]');
if (register) {
  const { registerByWebAuthn } = await import('./webauthnRegister.js');
  const data = register.dataset;
  document.getElementById('registerWebAuthn').addEventListener('click', () => {
    registerByWebAuthn({
      challenge: data.challenge,
      userid: data.userid,
      username: data.username,
      signatureAlgorithms: data.signatureAlgorithms ? data.signatureAlgorithms.split(',').map(Number) : [],
      rpEntityName: data.rpEntityName,
      rpId: data.rpId,
      attestationConveyancePreference: data.attestationConveyancePreference,
      authenticatorAttachment: data.authenticatorAttachment,
      requireResidentKey: data.requireResidentKey,
      residentKey: data.residentKey,
      userVerificationRequirement: data.userVerificationRequirement,
      createTimeout: Number(data.createTimeout),
      excludeCredentialIds: data.excludeCredentialIds,
      initLabel: data.initLabel,
      initLabelPrompt: data.initLabelPrompt,
      errmsg: data.errmsg,
    });
  }, { once: true });
}

// webauthn-error.ftl: "Try again" sends the execution back.
const retry = document.querySelector('form[data-earthx-execution]');
if (retry) {
  document.getElementById('kc-try-again').addEventListener('click', (event) => {
    event.preventDefault();
    document.getElementById('isSetRetry').value = 'retry';
    document.getElementById('executionValue').value = retry.dataset.earthxExecution;
    retry.requestSubmit();
  });
}
