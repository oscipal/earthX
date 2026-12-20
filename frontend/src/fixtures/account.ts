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

// The counts of `GET /account` as `jobs.limits.Usage.to_json` writes them, with the limits of `earthx_account_limits`.
export function usageDocument(used: Partial<Record<string, number>> = {}): Record<string, unknown> {
  const counter = (key: string, limit: number, days?: number) => ({ used: used[key] ?? 0, limit, ...(days ? { days } : {}) });
  return {
    running_jobs: counter('running_jobs', 1),
    waiting_jobs: counter('waiting_jobs', 3),
    slot_seconds_today: counter('slot_seconds_today', 3600),
    slot_seconds_window: counter('slot_seconds_window', 36000, 30),
    result_bytes: counter('result_bytes', 10e9),
    egress_bytes_window: counter('egress_bytes_window', 50e9, 30),
    permalinks: counter('permalinks', 50),
  };
}

// One status of `GET /keys` as `identity/keys.py` `KeyStatus.to_json` writes it (M5-45), never a value of a key.
export function keyDocument(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    provider: 'example',
    title: 'Example Space Agency',
    status: 'valid',
    expires_on: '2027-03-31',
    checked_at: '2026-12-19T10:00:00+00:00',
    stored: '2026-12-19T10:00:00+00:00',
    rejected: false,
    ...overrides,
  };
}
