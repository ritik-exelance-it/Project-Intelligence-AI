const { test, describe } = require('node:test');
const assert = require('node:assert');
const { isValidLocalhost, isSafeCloudSupabase, getAllowedTests } = require('./env-guard.js');

describe('isValidLocalhost', () => {
  test('returns true for localhost', () => {
    assert.strictEqual(isValidLocalhost('http://localhost'), true);
    assert.strictEqual(isValidLocalhost('http://localhost:3000'), true);
  });

  test('returns true for 127.0.0.1', () => {
    assert.strictEqual(isValidLocalhost('http://127.0.0.1'), true);
    assert.strictEqual(isValidLocalhost('http://127.0.0.1:8000'), true);
  });

  test('returns false for cloud URLs', () => {
    assert.strictEqual(isValidLocalhost('https://supabase.co'), false);
    assert.strictEqual(isValidLocalhost('https://user.supabase.co'), false);
  });

  test('returns false for look-alike hosts', () => {
    assert.strictEqual(isValidLocalhost('http://localhost.evil.com'), false);
    assert.strictEqual(isValidLocalhost('http://127.0.0.1.evil.com'), false);
  });

  test('returns false for invalid URLs', () => {
    assert.strictEqual(isValidLocalhost('not-a-url'), false);
  });
});

describe('isSafeCloudSupabase', () => {
  test('returns true for supabase.co', () => {
    assert.strictEqual(isSafeCloudSupabase('https://supabase.co'), true);
  });

  test('returns true for *.supabase.co', () => {
    assert.strictEqual(isSafeCloudSupabase('https://user.supabase.co'), true);
    assert.strictEqual(isSafeCloudSupabase('https://zhuctnxinfqrkhxqyzhb.supabase.co'), true);
  });

  test('returns false for localhost', () => {
    assert.strictEqual(isSafeCloudSupabase('http://localhost'), false);
    assert.strictEqual(isSafeCloudSupabase('http://127.0.0.1'), false);
  });

  test('returns false for look-alike hosts', () => {
    assert.strictEqual(isSafeCloudSupabase('https://supabase.co.evil.com'), false);
    assert.strictEqual(isSafeCloudSupabase('http://supabase-evil.com'), false);
  });
});

describe('getAllowedTests', () => {
  test('in default mode (E2E_READONLY empty) runs all specs EXCEPT phase4-readonly', () => {
    process.env.E2E_READONLY = '';
    delete require.cache[require.resolve('./env-guard.js')];
    const { getAllowedTests } = require('./env-guard.js');
    const tests = getAllowedTests();
    assert.deepStrictEqual(tests, ['phase1-3.spec.ts', 'phase4-search.spec.ts']);
    assert.strictEqual(tests.includes('phase4-readonly.spec.ts'), false);
  });

  test('in E2E_READONLY=1 mode runs ONLY phase4-readonly.spec.ts', () => {
    process.env.E2E_READONLY = '1';
    delete require.cache[require.resolve('./env-guard.js')];
    const { getAllowedTests } = require('./env-guard.js');
    const tests = getAllowedTests();
    assert.deepStrictEqual(tests, ['phase4-readonly.spec.ts']);
  });

  test('throws for invalid E2E_READONLY values', () => {
    process.env.E2E_READONLY = 'invalid';
    delete require.cache[require.resolve('./env-guard.js')];
    const { getAllowedTests } = require('./env-guard.js');
    assert.throws(() => getAllowedTests(), /E2E_READONLY must be empty or "1"/);
  });

  test('throws for E2E_READONLY=0', () => {
    process.env.E2E_READONLY = '0';
    delete require.cache[require.resolve('./env-guard.js')];
    const { getAllowedTests } = require('./env-guard.js');
    assert.throws(() => getAllowedTests(), /E2E_READONLY must be empty or "1"/);
  });

  test('throws for any non-"1" string value', () => {
    process.env.E2E_READONLY = 'true';
    delete require.cache[require.resolve('./env-guard.js')];
    const { getAllowedTests } = require('./env-guard.js');
    assert.throws(() => getAllowedTests(), /E2E_READONLY must be empty or "1"/);
  });
});
