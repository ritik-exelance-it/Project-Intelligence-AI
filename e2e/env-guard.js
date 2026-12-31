/**
 * Environment guard for E2E tests.
 * Validates URLs and determines which test mode to run.
 *
 * Modes:
 * - Default: All URLs must be localhost/127.0.0.1. All specs EXCEPT phase4-readonly.spec.ts run.
 *   (phase4-readonly.spec.ts uses cloud Supabase credentials and must be excluded from local mode)
 * - E2E_READONLY=1: SUPABASE_URL may also be *.supabase.co, but API_URL and FRONTEND_URL stay local.
 *   ONLY phase4-readonly.spec.ts runs.
 * - Any other E2E_READONLY value: Tests are disabled/safety off (error).
 */

const { URL } = require('url');

const E2E_READONLY = process.env.E2E_READONLY;

function isValidLocalhost(url) {
  try {
    const parsed = new URL(url);
    return (parsed.hostname === 'localhost' || parsed.hostname === '127.0.0.1') && parsed.protocol === 'http:';
  } catch {
    return false;
  }
}

function isSafeCloudSupabase(url) {
  try {
    const parsed = new URL(url);
    const hostname = parsed.hostname;
    const isSupabaseCo = hostname === 'supabase.co' || hostname.endsWith('.supabase.co');
    const isHttps = parsed.protocol === 'https:';
    return isSupabaseCo && isHttps;
  } catch {
    return false;
  }
}

function validateLocalUrl(name, value) {
  if (!value) throw new Error(`${name} is required`);
  if (!isValidLocalhost(value)) {
    const parsed = new URL(value);
    const hostname = parsed.hostname;
    throw new Error(`${name} must be localhost or 127.0.0.1, got ${hostname}`);
  }
  return value.replace(/\/$/, '');
}

function validateSupabaseUrl(value) {
  if (!value) throw new Error('SUPABASE_URL is required');
  if (isValidLocalhost(value)) {
    return value.replace(/\/$/, '');
  }
  if (E2E_READONLY === '1' && isSafeCloudSupabase(value)) {
    return value.replace(/\/$/, '');
  }
  const parsed = new URL(value);
  const hostname = parsed.hostname;
  const isSupabaseCo = hostname === 'supabase.co' || hostname.endsWith('.supabase.co');
  if (isSupabaseCo) {
    if (parsed.protocol !== 'https:') {
      throw new Error(`SUPABASE_URL for *.supabase.co must use HTTPS, got ${parsed.protocol}`);
    }
    if (E2E_READONLY !== '1') {
      throw new Error(`SUPABASE_URL must be localhost or 127.0.0.1, got ${hostname}`);
    }
  }
  throw new Error(`SUPABASE_URL must be localhost or 127.0.0.1${E2E_READONLY === '1' ? ', or https://*.supabase.co' : ''}, got ${hostname}`);
}

function getAllowedTests() {
  if (E2E_READONLY === '1') {
    // In readonly mode, only the read-only spec runs
    return ['phase4-readonly.spec.ts'];
  }
  if (E2E_READONLY !== '' && E2E_READONLY !== undefined && E2E_READONLY !== '1') {
    throw new Error(
      'E2E_READONLY must be empty or "1". Other values enable tests against cloud databases.'
    );
  }
  // In default mode, all specs EXCEPT phase4-readonly.spec.ts run
  // phase4-readonly.spec.ts requires cloud Supabase credentials
  return ['phase1-3.spec.ts', 'phase4-search.spec.ts'];
}

function isReadonlyMode() {
  return E2E_READONLY === '1';
}

module.exports = {
  E2E_READONLY,
  isValidLocalhost,
  isSafeCloudSupabase,
  validateLocalUrl,
  validateSupabaseUrl,
  getAllowedTests,
  isReadonlyMode,
};
