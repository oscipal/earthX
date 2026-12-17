// A document of `GET /account` as `api` answers it (M6-17b `identity/accounts.py` `profile`), with made-up values only.

export const LOGIN = '/account/login?return_to=/account&action=';

export function accountDocument(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    role: 'user',
    email: 'someone@example.invalid',
    email_verified: true,
    created: '2026-12-01T10:00:00+00:00',
    last_login: '2026-12-17T09:00:00+00:00',
    access: 'accounts',
    passkeys: [{ name: 'Laptop', created: '2026-12-02T10:00:00+00:00', remove: `${LOGIN}delete_credential:key-1` }],
    links: {
      change_email: `${LOGIN}UPDATE_EMAIL`,
      change_password: `${LOGIN}UPDATE_PASSWORD`,
      add_passkey: `${LOGIN}webauthn-register-passwordless`,
      delete_account: '/account/login?return_to=/account&fresh=1',
    },
    usage: null,
    ...overrides,
  };
}
